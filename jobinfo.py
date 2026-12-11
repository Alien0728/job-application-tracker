"""从职位链接读出公司、职位、地点等，给「新增投递」自动填写用。只用 Python 标准库。

只在页面里点「自动填写」（或把链接粘贴进空表单）时才联网：用本机直接请求那个职位页面，
不经过任何第三方服务。读不到（网站拦截程序访问、要登录、网络不通）就只按网址认出渠道，其余手动填。

能认出的页面：
- 带 schema.org JobPosting 结构化数据（<script type="application/ld+json">）的页面：
  大多数公司招聘官网（Workday、Greenhouse、Lever、SmartRecruiters…）、Glassdoor、Indeed 等；
- LinkedIn 职位页（linkedin.com/jobs/view/…，不用登录就能看的那一版）；
- 其他页面退回 og:title / <title>，只拿来猜职位名。
"""
from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import urlparse

TIMEOUT = 10
MAX_BYTES = 3 * 1024 * 1024
MAX_URL = 2000
# 如实说明是谁在请求；不伪装成浏览器，也不去绕过网站的机器人验证
USER_AGENT = "JobTracker/1.0 (local job application tracker)"

# 网址 → 渠道（和表单里渠道的建议值写法一致）
CHANNELS = (
    ("linkedin.", "LinkedIn"),
    ("jobstreet.", "JobStreet"),
    ("mycareersfuture.", "MyCareersFuture"),
    ("glassdoor.", "Glassdoor"),
    ("indeed.", "Indeed"),
    ("hiredly.", "Hiredly"),
    ("jobsdb.", "JobsDB"),
    ("foundit.", "foundit"),
    ("nodeflair.", "NodeFlair"),
)
COUNTRIES = {"SG": "Singapore", "MY": "Malaysia", "SGP": "Singapore", "MYS": "Malaysia"}
REMOTE_RE = re.compile(r"\bremote\b|远程|\bwfh\b|work from home", re.I)
HYBRID_RE = re.compile(r"\bhybrid\b|混合", re.I)
CONTRACT_RE = re.compile(r"contract|temporary|temp\b|freelance|合同|临时", re.I)
FULLTIME_RE = re.compile(r"full[\s_-]?time|permanent|全职", re.I)
PERIODS = {
    "HOUR": ("小时", "hour"), "DAY": ("天", "day"), "WEEK": ("周", "week"),
    "MONTH": ("月", "month"), "YEAR": ("年", "year"),
}
LD_RE = re.compile(r"<script[^>]*type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")
CHALLENGE_RE = re.compile(r"<title>\s*(just a moment|attention required|access denied|verify you are human)", re.I)


class JobInfoError(Exception):
    """读不到页面。code 对应 server.MESSAGES 里的提示。"""

    def __init__(self, code: str, channel: str = ""):
        super().__init__(code)
        self.code = code
        self.channel = channel


# ---------- 网址 ----------
def normalize_url(raw: object) -> str:
    url = str(raw or "").strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and not re.match(r"^https?://", url, re.I):
        raise JobInfoError("bad_url")   # file://、ftp:// 之类
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    p = urlparse(url)
    try:
        _ = p.port   # 「javascript:alert(1)」补成 https:// 后端口不是数字
    except ValueError:
        raise JobInfoError("bad_url") from None
    host = p.hostname or ""
    if len(url) > MAX_URL or p.scheme.lower() not in ("http", "https") or ("." not in host and ":" not in host):
        raise JobInfoError("bad_url")
    return url


def channel_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for part, name in CHANNELS:
        if part in host + ".":
            return name
    return ""


def check_public(url: str) -> None:
    """只请求公网地址：这个接口不能被拿来访问本机或局域网里的服务。"""
    host = urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        raise JobInfoError("fetch_failed") from None
    for info in infos:
        addr = ipaddress.ip_address(info[4][0].split("%")[0])
        if not addr.is_global:
            raise JobInfoError("bad_url")


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme.lower() not in ("http", "https"):
            raise JobInfoError("bad_url")
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str) -> tuple[str, str]:
    """请求页面，返回 (最终网址, HTML)。"""
    check_public(url)
    opener = urllib.request.build_opener(_PublicRedirects)
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en,zh;q=0.8",
    })
    try:
        with opener.open(req, timeout=TIMEOUT) as r:
            body = r.read(MAX_BYTES + 1)[:MAX_BYTES]
            charset = r.headers.get_content_charset() or "utf-8"
            final = r.geturl()
    except urllib.error.HTTPError as e:
        # 429 / 999（LinkedIn）：一时访问太多，过一会儿就好；401 / 403 / 503 多半是网站拦了程序访问（Cloudflare 验证、要登录等）
        code = "busy" if e.code in (429, 999) else "blocked" if e.code in (401, 403, 503) else "fetch_failed"
        raise JobInfoError(code) from None
    except JobInfoError:
        raise
    except (urllib.error.URLError, OSError, ValueError):
        raise JobInfoError("fetch_failed") from None
    try:
        text = body.decode(charset, errors="replace")
    except LookupError:
        text = body.decode("utf-8", errors="replace")
    if CHALLENGE_RE.search(text[:5000]):
        raise JobInfoError("blocked")
    return final, text


# ---------- 解析 ----------
def clean_text(s: object) -> str:
    s = html.unescape(TAG_RE.sub(" ", str(s or "")))
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def _name(v: object) -> str:
    if isinstance(v, dict):
        v = v.get("name") or v.get("@id") or ""
    if isinstance(v, list):
        v = v[0] if v else ""
    return clean_text(v) if isinstance(v, str) else ""


def _walk(node: object):
    if isinstance(node, list):
        for x in node:
            yield from _walk(x)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                yield from _walk(node[key])


def _is_posting(d: dict) -> bool:
    t = d.get("@type")
    return "JobPosting" in (t if isinstance(t, list) else [t])


def find_posting(page: str) -> dict | None:
    for m in LD_RE.finditer(page):
        raw = m.group(1).strip().removeprefix("<!--").removesuffix("-->").strip()
        try:
            data = json.loads(raw, strict=False)
        except ValueError:
            continue
        for d in _walk(data):
            if _is_posting(d):
                return d
    return None


def join_places(parts: list[str]) -> str:
    """地点去重：「Singapore, Singapore」→「Singapore」。"""
    out: list[str] = []
    for p in parts:
        p = clean_text(p).strip(", ")
        p = COUNTRIES.get(p.upper(), p)
        if p and p.lower() not in (x.lower() for x in out):
            out.append(p)
    return ", ".join(out)


def _location(v: object) -> str:
    places = []
    for loc in v if isinstance(v, list) else [v]:
        addr = loc.get("address", loc) if isinstance(loc, dict) else loc
        if isinstance(addr, str):
            places.append(join_places(addr.split(",")))
        elif isinstance(addr, dict):
            places.append(join_places([
                addr.get("addressLocality") or "", addr.get("addressRegion") or "", _name(addr.get("addressCountry")),
            ]))
    return "; ".join(dict.fromkeys(p for p in places if p))


def _num(v: object) -> float | None:
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _money(n: float) -> str:
    return f"{n:,.0f}" if n == int(n) else f"{n:,.2f}"


def salary_text(base: object, lang: str) -> str:
    """baseSalary → 「SGD 5,000–6,500 / 月」（English：/ month）。"""
    if not isinstance(base, dict):
        return ""
    cur = clean_text(base.get("currency"))
    val = base.get("value")
    unit = base.get("unitText")
    if isinstance(val, dict):
        unit = val.get("unitText") or unit
        lo, hi = _num(val.get("minValue")), _num(val.get("maxValue"))
        if lo is None and hi is None:
            lo = _num(val.get("value"))
    else:
        lo, hi = _num(val), None
    if lo is None and hi is None:
        return ""
    one = lo if lo is not None else hi
    amount = f"{_money(lo)}–{_money(hi)}" if lo is not None and hi is not None and lo != hi else _money(one)   # type: ignore[arg-type]
    period = PERIODS.get(str(unit or "").upper())
    text = f"{cur} {amount}".strip()
    return f"{text} / {period[1] if lang == 'en' else period[0]}" if period else text


def job_type_of(text: str) -> str:
    if CONTRACT_RE.search(text):
        return "contract"
    if FULLTIME_RE.search(text):
        return "fulltime"
    return ""


def mode_of(*texts: str) -> str:
    t = " ".join(texts)
    return "remote" if REMOTE_RE.search(t) else "hybrid" if HYBRID_RE.search(t) else ""


def from_posting(d: dict, lang: str) -> dict:
    et = d.get("employmentType")
    et_text = " ".join(et) if isinstance(et, list) else str(et or "")
    role = clean_text(d.get("title"))
    location = _location(d.get("jobLocation"))
    remote = "TELECOMMUTE" in json.dumps(d.get("jobLocationType") or "").upper()
    return {
        "company": _name(d.get("hiringOrganization")),
        "role": role,
        "location": location or ("Remote" if remote else ""),
        "workMode": "remote" if remote else mode_of(role, location),
        "jobType": job_type_of(et_text),
        "salary": salary_text(d.get("baseSalary") or d.get("estimatedSalary"), lang),
    }


def _first(pattern: str, page: str) -> str:
    m = re.search(pattern, page, re.I | re.S)
    return clean_text(m.group(1)) if m else ""


def from_linkedin(page: str) -> dict:
    """LinkedIn 不用登录的职位页：顶部卡片 + 「Employment type」等条目。下面的「相似职位」不算。"""
    role = _first(r'class="[^"]*top-card-layout__title[^"]*"[^>]*>(.*?)</h[12]>', page)
    company = _first(r'class="[^"]*topcard__org-name-link[^"]*"[^>]*>(.*?)</a>', page) \
        or _first(r'class="[^"]*topcard__org-name[^"]*"[^>]*>(.*?)</span>', page)
    location = _first(r'class="[^"]*topcard__flavor--bullet[^"]*"[^>]*>(.*?)</span>', page)
    criteria = {
        clean_text(k).lower(): clean_text(v)
        for k, v in re.findall(
            r'description__job-criteria-subheader[^>]*>(.*?)</h3>\s*<span[^>]*>(.*?)</span>', page, re.I | re.S)
    }
    salary = _first(r'class="[^"]*compensation__salary[^"]*"[^>]*>(.*?)</div>', page)
    salary = re.sub(r"(\d)\.00\b", r"\1", salary).replace(" - ", "–")
    location = join_places(location.split(","))
    return {
        "company": company,
        "role": role,
        "location": location,
        "workMode": mode_of(role, location),
        "jobType": job_type_of(criteria.get("employment type", "")),
        "salary": salary,
    }


def _meta(page: str, prop: str) -> str:
    for pat in (rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]*content=["\']([^"\']*)',
                rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{prop}["\']'):
        m = re.search(pat, page, re.I)
        if m:
            return clean_text(m.group(1))
    return ""


def from_meta(page: str) -> dict:
    """没有结构化数据时只看标题：「Role at Company」「Role - Company | 网站名」。猜不准就只给职位。"""
    title = _meta(page, "og:title") or _first(r"<title[^>]*>(.*?)</title>", page)
    title = re.split(r"\s+[|｜]\s+", title)[0].strip()
    if not title:
        return {}
    m = re.match(r"(.+?)\s+(?:at|@)\s+(.+?)(?:\s+[—–-]\s+(.+))?$", title)
    if m:
        loc = join_places((m.group(3) or "").split(","))
        return {"role": m.group(1), "company": m.group(2), "location": loc, "workMode": mode_of(m.group(1), loc)}
    return {"role": title, "workMode": mode_of(title)}


def parse(url: str, page: str, lang: str = "zh") -> tuple[dict, str]:
    """返回 (字段, 来源)。来源：jsonld / linkedin / meta / none。"""
    posting = find_posting(page)
    if posting:
        fields, source = from_posting(posting, lang), "jsonld"
    elif "linkedin." in (urlparse(url).hostname or "") and "top-card-layout__title" in page:
        fields, source = from_linkedin(page), "linkedin"
    else:
        fields = from_meta(page)
        source = "meta" if fields.get("role") else "none"
    return {k: v for k, v in fields.items() if v}, source


def job_info(raw_url: object, lang: str = "zh", fetcher=None) -> dict:
    """接口 /api/job-info 的结果：{url, channel, fields, source}。读不到页面时抛 JobInfoError（带着渠道）。"""
    url = normalize_url(raw_url)
    channel = channel_of(url)
    try:
        final, page = (fetcher or fetch)(url)
    except JobInfoError as e:
        e.channel = channel
        raise
    fields, source = parse(final, page, lang)
    channel = channel or channel_of(final)
    if channel:
        fields["channel"] = channel
    return {"url": url, "channel": channel, "fields": fields, "source": source}
