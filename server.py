#!/usr/bin/env python3
"""求职投递看板 · 本地 SQLite 版

只用 Python 标准库。启动后在 http://127.0.0.1:8765 提供看板页面，
所有记录存进同一文件夹里的 job_applications.db（SQLite）。
服务只监听本机，不联网、不上传。

用法：
    python3 server.py            # 启动并自动打开浏览器
    python3 server.py --no-open  # 只启动，不开浏览器

环境变量：
    JOB_TRACKER_DB    数据库文件路径（默认：本文件夹/job_applications.db）
    JOB_TRACKER_PORT  端口（默认 8765）
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import threading
import urllib.request
import webbrowser
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import jobinfo

HERE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("JOB_TRACKER_DB", HERE / "job_applications.db")).expanduser().resolve()
# 页面是 web/ 里的 React 源码构建出来的（npm run build），构建结果提交在 static/，运行时只要 Python
STATIC = HERE / "static"
INDEX = STATIC / "index.html"
ASSET_RE = re.compile(r"/assets/([A-Za-z0-9_-][A-Za-z0-9_.-]*)")
ASSET_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
}
HOST = "127.0.0.1"
PORT = int(os.environ.get("JOB_TRACKER_PORT", "8765"))

STATUSES = {
    "wish": "想投",
    "applied": "已投递",
    "review": "Review",          # 对方已查看简历
    "assess": "测评/笔试",
    "interview": "面试中",
    "offer": "Offer",
    "rejected": "未通过",
    "filled": "招聘已关闭",      # 公司关掉了这个职位的招聘（投了也可能就此没下文）
    "closed": "已放弃",
}
WORK_MODES = {
    "onsite": "On-site",
    "hybrid": "Hybrid",
    "remote": "Remote",
}
DEFAULT_WORK_MODE = "onsite"
JOB_TYPES = {
    "fulltime": "Full-time",
    "contract": "Contract",
}
DEFAULT_JOB_TYPE = "fulltime"
MAX_CONTRACT_MONTHS = 120
# 新增投递只能从这两个状态开始，后面的进度要靠编辑一步步推进
NEW_STATUSES = ("wish", "applied")
# 到了这些状态说明已经投出去了，投递日期应该有值
#（「想投」还没投；「已放弃」可能没投就放弃了；「招聘已关闭」可能还没来得及投就关了）
NOT_SENT = ("wish", "filled", "closed")
# (页面里的字段名, 数据库列名)
FIELDS = [
    ("company", "company"),
    ("role", "role"),
    ("location", "location"),
    ("channel", "channel"),
    ("salary", "salary"),
    ("appliedAt", "applied_at"),
    ("url", "url"),
    ("resume", "resume"),
    ("contact", "contact"),
    ("nextStep", "next_step"),
    ("nextDate", "next_date"),
    ("notes", "notes"),
    ("status", "status"),
    ("createdAt", "created_at"),
    ("updatedAt", "updated_at"),
    ("workMode", "work_mode"),
    ("jobType", "job_type"),
    ("contractMonths", "contract_months"),
]
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_VIEWS = 1000
ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,100}$")
MAX_TEXT = 20000

_status_list = ", ".join(f"'{k}'" for k in STATUSES)
_status_case = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in STATUSES.items())
_mode_list = ", ".join(f"'{k}'" for k in WORK_MODES)
_mode_case = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in WORK_MODES.items())
WORK_MODE_COLUMN = f"work_mode TEXT NOT NULL DEFAULT '{DEFAULT_WORK_MODE}' CHECK (work_mode IN ({_mode_list}))"
_type_list = ", ".join(f"'{k}'" for k in JOB_TYPES)
_type_case = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in JOB_TYPES.items())
JOB_TYPE_COLUMN = f"job_type TEXT NOT NULL DEFAULT '{DEFAULT_JOB_TYPE}' CHECK (job_type IN ({_type_list}))"
# 合同期几个月；只有 Contract 才有，不知道就留空（NULL）
CONTRACT_MONTHS_COLUMN = (
    f"contract_months INTEGER CHECK (contract_months IS NULL OR contract_months BETWEEN 1 AND {MAX_CONTRACT_MONTHS})"
)
STATUS_CHECK = f"CHECK (status IN ({_status_list}))"
APPLICATIONS_TABLE = f"""
CREATE TABLE IF NOT EXISTS applications (
    id          TEXT PRIMARY KEY,
    company     TEXT NOT NULL,
    role        TEXT NOT NULL,
    location    TEXT NOT NULL DEFAULT '',
    channel     TEXT NOT NULL DEFAULT '',
    salary      TEXT NOT NULL DEFAULT '',
    applied_at  TEXT NOT NULL DEFAULT '',   -- YYYY-MM-DD
    url         TEXT NOT NULL DEFAULT '',
    resume      TEXT NOT NULL DEFAULT '',
    contact     TEXT NOT NULL DEFAULT '',
    next_step   TEXT NOT NULL DEFAULT '',
    next_date   TEXT NOT NULL DEFAULT '',   -- YYYY-MM-DD
    notes       TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL {STATUS_CHECK},
    created_at  TEXT NOT NULL,              -- ISO 8601
    updated_at  TEXT NOT NULL,              -- ISO 8601
    {WORK_MODE_COLUMN},  -- 上班方式；这几列放最后，和旧库 ADD COLUMN 后的列顺序一致
    {JOB_TYPE_COLUMN},   -- 全职 / 合同
    {CONTRACT_MONTHS_COLUMN}
);
"""
SCHEMA = APPLICATIONS_TABLE + f"""
CREATE TABLE IF NOT EXISTS status_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    status          TEXT NOT NULL,
    changed_on      TEXT NOT NULL           -- YYYY-MM-DD
);
CREATE INDEX IF NOT EXISTS idx_history_app ON status_history(application_id);
-- 对方每查看一次简历记一行，次数 = 行数
CREATE TABLE IF NOT EXISTS profile_views (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    viewed_on       TEXT NOT NULL           -- YYYY-MM-DD
);
CREATE INDEX IF NOT EXISTS idx_views_app ON profile_views(application_id);
DROP VIEW IF EXISTS v_applications;
CREATE VIEW v_applications AS
SELECT
    company      AS 公司,
    role         AS 职位,
    CASE status {_status_case} ELSE status END AS 状态,
    CASE work_mode {_mode_case} ELSE work_mode END AS 工作方式,
    CASE job_type {_type_case} ELSE job_type END AS 工作类型,
    contract_months AS 合同月数,
    location     AS 地点,
    channel      AS 渠道,
    salary       AS 薪资,
    applied_at   AS 投递日期,
    (SELECT count(*) FROM profile_views p WHERE p.application_id = applications.id) AS 被查看次数,
    next_step    AS 下一步,
    next_date    AS 下一步日期,
    resume       AS 简历,
    contact      AS 联系人,
    notes        AS 备注,
    updated_at   AS 更新时间,
    id
FROM applications;
"""

SEED = {
    "id": "example-0001",
    "company": "示例科技有限公司（示例，可删除）",
    "role": "Frontend Developer",
    "location": "Kuala Lumpur",
    "workMode": "remote",
    "jobType": "contract",
    "contractMonths": 12,
    "channel": "LinkedIn",
    "appliedAt": "2026-01-05",
    "resume": "英文简历",
    "nextStep": "跟进 HR",
    "nextDate": "2026-01-12",
    "notes": "这是一条示例记录，用来展示看板的样子。打开后点「删除」即可移除。",
    "status": "review",
    "history": [{"status": "applied", "at": "2026-01-05"}, {"status": "review", "at": "2026-01-07"}],
    "views": ["2026-01-07", "2026-01-09"],
    "createdAt": "2026-01-05T09:00:00.000Z",
    "updatedAt": "2026-01-09T09:00:00.000Z",
}

write_lock = threading.Lock()

# 页面能看到的错误提示：code -> (中文, English)。页面用 X-Job-Tracker-Lang 头说要哪种语言，默认中文。
MESSAGES = {
    "bad_record": ("记录格式不对。", "The record is malformed."),
    "bad_id": ("记录 id 不合法。", "The record id is invalid."),
    "required": ("公司和职位必须填写。", "Company and role are required."),
    "bad_status": ("状态不在可选范围内。", "Unknown status."),
    "bad_work_mode": ("工作方式只能是 On-site / Hybrid / Remote。", "Work mode must be On-site, Hybrid or Remote."),
    "bad_job_type": ("工作类型只能是 Full-time / Contract。", "Job type must be Full-time or Contract."),
    "bad_months": ("合同月数要填 1–{max} 的整数。", "Contract length must be a whole number of months from 1 to {max}."),
    "no_created_at": ("缺少创建时间。", "The created time is missing."),
    "bad_history": ("状态记录格式不对。", "The status history is malformed."),
    "bad_views": ("查看记录格式不对。", "The profile views are malformed."),
    "new_status": ("新增投递只能选「想投」或「已投递」。", "A new application must start as Wishlist or Applied."),
    "bad_length": ("Content-Length 不合法。", "Invalid Content-Length."),
    "too_large": ("内容太大。", "The request is too large."),
    "bad_json": ("内容不是合法的 JSON。", "The request is not valid JSON."),
    "bad_base": ("baseUpdatedAt 格式不对。", "baseUpdatedAt is malformed."),
    "not_backup": ("请选择本看板导出的 .json 备份文件。", "Choose a .json backup exported from this board."),
    "local_only": ("只接受本机访问。", "Only local requests are accepted."),
    "no_header": ("请求缺少校验头。", "The request is missing the check header."),
    "not_found": ("找不到这个地址。", "Not found."),
    "reload": ("看板已更新，请刷新页面（Cmd+R / F5）后再保存。",
               "The board has been updated. Reload the page (Cmd+R / F5), then save again."),
    "deleted_elsewhere": ("这条记录已经在别的标签页删除了。", "This application was deleted in another tab."),
    "changed_elsewhere": ("这条记录刚在别的标签页改过。", "This application was just changed in another tab."),
    "bad_url": ("请填一个 http(s):// 开头的职位网址。", "Enter a job link that starts with http(s)://."),
    "blocked": ("这个网站不让程序读取页面（比如要先过人机验证或登录），其余信息请手动填写。",
                "This site doesn't let programs read the page (it asks for a human check or a sign-in). Fill in the rest by hand."),
    "busy": ("这个网站暂时拒绝了请求（一时访问太多），过一会儿再点「自动填写」试试。",
             "The site is turning requests away for now (too many at once). Try Auto-fill again in a moment."),
    "fetch_failed": ("没能打开这个网址，请检查链接或网络后再试。",
                     "Couldn't open this link. Check it and your connection, then try again."),
    "server_error": ("服务出错了，请看启动窗口里的报错。", "Something went wrong. Check the launcher window for the error."),
}


def message(code: str, lang: str = "zh", **params) -> str:
    zh, en = MESSAGES[code]
    return (en if lang == "en" else zh).format(**params)


class BadRequest(Exception):
    def __init__(self, code: str, **params):
        super().__init__(message(code, **params))
        self.code = code
        self.params = params


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    """打开连接，成功就提交、出错就回滚，最后一定关闭（sqlite3 自带的 with 只提交不关闭）。"""
    conn = connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def migrate_work_mode(conn: sqlite3.Connection) -> None:
    """旧库没有 work_mode 列时补上，并按地点里写的 Remote / Hybrid 猜一次。"""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(applications)")]
    if not cols or "work_mode" in cols:
        return
    with conn:
        conn.execute(f"ALTER TABLE applications ADD COLUMN {WORK_MODE_COLUMN}")
        conn.execute(
            "UPDATE applications SET work_mode = 'remote' "
            "WHERE lower(location) LIKE '%remote%' OR location LIKE '%远程%' OR lower(location) LIKE '%wfh%'"
        )
        conn.execute(
            "UPDATE applications SET work_mode = 'hybrid' "
            "WHERE work_mode = 'onsite' AND (lower(location) LIKE '%hybrid%' OR location LIKE '%混合%')"
        )


def migrate_job_type(conn: sqlite3.Connection) -> None:
    """旧库没有 job_type / contract_months 列时补上（旧记录都算全职）。要在 migrate_work_mode 之后跑，保证列顺序。"""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(applications)")]
    if not cols:
        return
    with conn:
        if "job_type" not in cols:
            conn.execute(f"ALTER TABLE applications ADD COLUMN {JOB_TYPE_COLUMN}")
        if "contract_months" not in cols:
            conn.execute(f"ALTER TABLE applications ADD COLUMN {CONTRACT_MONTHS_COLUMN}")


def migrate_status_check(conn: sqlite3.Connection) -> None:
    """旧库的 status CHECK 不含新状态时重建 applications 表（SQLite 不能直接改 CHECK）。"""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'applications'").fetchone()
    if not row or STATUS_CHECK in row["sql"]:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            "BEGIN;"
            "DROP VIEW IF EXISTS v_applications;"
            "DROP TABLE IF EXISTS applications_new;"
            + APPLICATIONS_TABLE.replace("IF NOT EXISTS applications (", "applications_new (") +
            "INSERT INTO applications_new SELECT * FROM applications;"
            "DROP TABLE applications;"
            "ALTER TABLE applications_new RENAME TO applications;"
            "COMMIT;"
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def repair_applied_dates(conn: sqlite3.Connection) -> int:
    """修复旧版页面留下的数据：拖到「测评 / 面试 / 未通过…」时会把投递日期清空，
    新增时「已投递」的状态记录记成录入当天而不是投递日期。

    - 已经投出去的记录投递日期为空：用状态记录里最早的「已投递 / Review」日期补回；
    - 有投递日期、但状态记录里没有「已投递」：在最前面补一条；
    - 第一条「已投递」的日期和投递日期对不上：改成投递日期。
    幂等，每次启动都跑一遍。返回改动的记录数。
    """
    with conn:
        hist: dict[str, list] = {}
        for h in conn.execute("SELECT id, application_id, status, changed_on FROM status_history ORDER BY id"):
            hist.setdefault(h["application_id"], []).append((h["status"], h["changed_on"]))
        fixed = 0
        for row in conn.execute("SELECT id, status, applied_at, created_at FROM applications").fetchall():
            rid, status, applied = row["id"], row["status"], row["applied_at"]
            old = hist.get(rid, [])
            entries = list(old)
            if status not in NOT_SENT and not DAY_RE.match(applied or ""):
                days = [at[:10] for st, at in entries if st in ("applied", "review")] \
                    or [at[:10] for st, at in entries if st != "wish"] or [row["created_at"][:10]]
                days = [d for d in days if DAY_RE.match(d)]
                applied = min(days) if days else applied
            if DAY_RE.match(applied or "") and status != "wish":
                i = next((i for i, (st, _) in enumerate(entries) if st == "applied"), None)
                if i is None:
                    # 按时间顺序插进去；同一天的排在「想投」之后、其他状态之前
                    j = next((j for j, (st, at) in enumerate(entries)
                              if at[:10] > applied or (at[:10] == applied and st != "wish")), len(entries))
                    entries.insert(j, ("applied", applied))
                elif (entries[i][1] != applied
                      and all(at[:10] <= applied for _, at in entries[:i])
                      and all(at[:10] >= applied for _, at in entries[i + 1:])):
                    entries[i] = ("applied", applied)
            if applied != row["applied_at"] or entries != old:
                conn.execute("UPDATE applications SET applied_at = ? WHERE id = ?", (applied, rid))
                conn.execute("DELETE FROM status_history WHERE application_id = ?", (rid,))
                conn.executemany(
                    "INSERT INTO status_history (application_id, status, changed_on) VALUES (?, ?, ?)",
                    [(rid, st, at) for st, at in entries],
                )
                fixed += 1
    return fixed


def init_db() -> None:
    is_new = not DB_PATH.exists()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        migrate_work_mode(conn)
        migrate_job_type(conn)
        migrate_status_check(conn)
        conn.executescript(SCHEMA)
        if is_new:
            upsert(conn, clean(SEED))
        repair_applied_dates(conn)


def clean(raw: object) -> dict:
    """校验并整理页面传来的一条记录。"""
    if not isinstance(raw, dict):
        raise BadRequest("bad_record")
    rid = str(raw.get("id") or "")
    if not ID_RE.match(rid):
        raise BadRequest("bad_id")
    rec = {"id": rid}
    for key, _ in FIELDS:
        val = raw.get(key)
        rec[key] = "" if val is None else str(val)[:MAX_TEXT].strip()
    if not rec["company"] or not rec["role"]:
        raise BadRequest("required")
    if rec["status"] not in STATUSES:
        raise BadRequest("bad_status")
    rec["workMode"] = rec["workMode"] or DEFAULT_WORK_MODE   # 旧备份没有这个字段
    if rec["workMode"] not in WORK_MODES:
        raise BadRequest("bad_work_mode")
    rec["jobType"] = rec["jobType"] or DEFAULT_JOB_TYPE
    if rec["jobType"] not in JOB_TYPES:
        raise BadRequest("bad_job_type")
    rec["contractMonths"] = contract_months(rec["contractMonths"]) if rec["jobType"] == "contract" else None
    if not rec["createdAt"]:
        raise BadRequest("no_created_at")
    rec["updatedAt"] = rec["updatedAt"] or rec["createdAt"]
    history = []
    raw_history = raw.get("history") or []
    if not isinstance(raw_history, list):
        raise BadRequest("bad_history")
    for h in raw_history:
        if isinstance(h, dict) and h.get("status") in STATUSES and h.get("at"):
            history.append({"status": h["status"], "at": str(h["at"])[:32]})
    rec["history"] = history
    views = raw.get("views") or []
    if not isinstance(views, list) or len(views) > MAX_VIEWS:
        raise BadRequest("bad_views")
    rec["views"] = [str(v) for v in views if isinstance(v, str) and DAY_RE.match(v)]
    return rec


def contract_months(text: str) -> int | None:
    """合同月数：空 = 还不知道；否则必须是 1–120 的整数。"""
    if not text:
        return None
    if not re.fullmatch(r"\d{1,3}", text) or not 1 <= int(text) <= MAX_CONTRACT_MONTHS:
        raise BadRequest("bad_months", max=MAX_CONTRACT_MONTHS)
    return int(text)


def upsert(conn: sqlite3.Connection, rec: dict) -> None:
    cols = ["id"] + [c for _, c in FIELDS]
    vals = [rec["id"]] + [rec[k] for k, _ in FIELDS]
    updates = ", ".join(f"{c} = excluded.{c}" for c in cols[1:])
    conn.execute(
        f"INSERT INTO applications ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT(id) DO UPDATE SET {updates}",
        vals,
    )
    conn.execute("DELETE FROM status_history WHERE application_id = ?", (rec["id"],))
    conn.executemany(
        "INSERT INTO status_history (application_id, status, changed_on) VALUES (?, ?, ?)",
        [(rec["id"], h["status"], h["at"]) for h in rec["history"]],
    )
    conn.execute("DELETE FROM profile_views WHERE application_id = ?", (rec["id"],))
    conn.executemany(
        "INSERT INTO profile_views (application_id, viewed_on) VALUES (?, ?)",
        [(rec["id"], v) for v in rec["views"]],
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def next_version(prev: str) -> str:
    """新的 updated_at：一般就是现在；时钟没走或者回拨时，比上一版晚 1 毫秒，保证每次保存都换版本号。"""
    now = now_iso()
    if now > prev:
        return now
    try:
        t = datetime.fromisoformat(prev.replace("Z", "+00:00")) + timedelta(milliseconds=1)
    except ValueError:
        return prev + "~"   # 导入的怪格式，至少保证字符串变大
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Conflict(Exception):
    def __init__(self, current: dict | None):
        super().__init__("conflict")
        self.current = current


def save_edit(conn: sqlite3.Connection, rec: dict, base: str | None) -> dict:
    """页面保存一条记录（乐观并发）。

    base 是页面打开这条记录时看到的 updatedAt；新增时是 None。
    库里的版本和 base 对不上（别的标签页先保存过、或者已经删掉）就抛 Conflict，不覆盖。
    """
    cur = get_one(conn, rec["id"])
    if base is None:
        if cur is not None:
            raise Conflict(cur)
        if rec["status"] not in NEW_STATUSES:
            raise BadRequest("new_status")
        prev = ""
    else:
        if cur is None or cur["updatedAt"] != base:
            raise Conflict(cur)
        rec["createdAt"] = cur["createdAt"]
        # 投递日期一旦有了就不会被清空（切到什么状态都一样）；要改只能改成别的日期
        if not rec["appliedAt"] and cur["appliedAt"]:
            rec["appliedAt"] = cur["appliedAt"]
        prev = cur["updatedAt"]
    rec["updatedAt"] = next_version(prev)
    upsert(conn, rec)
    return get_one(conn, rec["id"])


def row_to_dict(row: sqlite3.Row, history: list[dict], views: list[str]) -> dict:
    out = {"id": row["id"]}
    for key, col in FIELDS:
        out[key] = row[col]
    out["history"] = history
    out["views"] = views
    return out


def list_all(conn: sqlite3.Connection) -> list[dict]:
    hist: dict[str, list] = {}
    for h in conn.execute("SELECT application_id, status, changed_on FROM status_history ORDER BY id"):
        hist.setdefault(h["application_id"], []).append({"status": h["status"], "at": h["changed_on"]})
    views: dict[str, list] = {}
    for v in conn.execute("SELECT application_id, viewed_on FROM profile_views ORDER BY viewed_on, id"):
        views.setdefault(v["application_id"], []).append(v["viewed_on"])
    rows = conn.execute("SELECT * FROM applications ORDER BY updated_at DESC")
    return [row_to_dict(r, hist.get(r["id"], []), views.get(r["id"], [])) for r in rows]


def get_one(conn: sqlite3.Connection, rid: str) -> dict | None:
    row = conn.execute("SELECT * FROM applications WHERE id = ?", (rid,)).fetchone()
    if not row:
        return None
    hist = [
        {"status": h["status"], "at": h["changed_on"]}
        for h in conn.execute(
            "SELECT status, changed_on FROM status_history WHERE application_id = ? ORDER BY id", (rid,)
        )
    ]
    views = [
        v["viewed_on"]
        for v in conn.execute(
            "SELECT viewed_on FROM profile_views WHERE application_id = ? ORDER BY viewed_on, id", (rid,)
        )
    ]
    return row_to_dict(row, hist, views)


class Handler(BaseHTTPRequestHandler):
    server_version = "JobTracker/1.0"

    def log_message(self, fmt, *args):  # 安静一点
        pass

    # ---- helpers ----
    def send_json(self, status: int, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, content_type: str) -> None:
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # 文件名不带 hash：每次都重新取，升级后不会用到旧的脚本
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def lang(self) -> str:
        return "en" if self.headers.get("X-Job-Tracker-Lang") == "en" else "zh"

    def send_error_json(self, status: int, code: str, **extra) -> None:
        params = extra.pop("params", {})
        self.send_json(status, {"error": message(code, self.lang(), **params), "code": code, **extra})

    def host_ok(self) -> bool:
        # 只接受本机地址，防止其他网站借 DNS 重绑定访问
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def write_ok(self) -> bool:
        # 自定义请求头让浏览器对跨站请求先做预检，而本服务不响应预检，所以别的网站改不了数据
        return self.headers.get("X-Job-Tracker") == "1"

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise BadRequest("bad_length") from None
        if length < 0:
            raise BadRequest("bad_length")
        if length > 5 * 1024 * 1024:
            raise BadRequest("too_large")
        try:
            return json.loads(self.rfile.read(length) or b"null")
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise BadRequest("bad_json") from None

    def app_id(self) -> str | None:
        path = urlparse(self.path).path
        prefix = "/api/applications/"
        if path.startswith(prefix):
            rid = unquote(path[len(prefix):])
            return rid if ID_RE.match(rid) else None
        return None

    def guard(self, write: bool) -> bool:
        if not self.host_ok():
            self.send_error_json(403, "local_only")
            return False
        if write and not self.write_ok():
            self.send_error_json(403, "no_header")
            return False
        return True

    def safely(self, route) -> None:
        """出了没料到的错也回一个 JSON，而不是直接断开连接。"""
        try:
            route()
        except BadRequest as e:
            self.send_error_json(400, e.code, params=e.params)
        except Exception as e:
            sys.stderr.write(f"[job-tracker] {self.command} {self.path} 出错：{e!r}\n")
            with suppress(OSError):  # 浏览器已经断开就算了
                self.send_error_json(500, "server_error")

    def do_GET(self):
        self.safely(self.route_get)

    def do_PUT(self):
        self.safely(self.route_put)

    def do_DELETE(self):
        self.safely(self.route_delete)

    def do_POST(self):
        self.safely(self.route_post)

    # ---- routes ----
    def route_get(self):
        if not self.guard(False):
            return
        path = urlparse(self.path).path
        asset = ASSET_RE.fullmatch(path)
        if path in ("/", "/index.html"):
            self.send_file(INDEX, "text/html; charset=utf-8")
        elif asset and Path(asset[1]).suffix in ASSET_TYPES and (STATIC / "assets" / asset[1]).is_file():
            self.send_file(STATIC / "assets" / asset[1], ASSET_TYPES[Path(asset[1]).suffix])
        elif path == "/api/applications":
            with db() as conn:
                self.send_json(200, list_all(conn))
        elif path == "/api/info":
            self.send_json(200, {"app": "job-tracker", "dbPath": str(DB_PATH)})
        else:
            self.send_error_json(404, "not_found")

    def route_put(self):
        if not self.guard(True):
            return
        rid = self.app_id()
        if not rid:
            return self.send_error_json(404, "not_found")
        data = self.read_json()
        if isinstance(data, dict):
            data["id"] = rid
        if isinstance(data, dict) and "baseUpdatedAt" not in data:
            # 旧版页面不带版本号，放行的话会覆盖别的标签页的修改
            return self.send_error_json(428, "reload")
        base = data.get("baseUpdatedAt") if isinstance(data, dict) else None
        if base is not None and not isinstance(base, str):
            raise BadRequest("bad_base")
        rec = clean(data)
        try:
            with write_lock, db() as conn:
                saved = save_edit(conn, rec, base)
        except Conflict as c:
            code = "deleted_elsewhere" if c.current is None else "changed_elsewhere"
            return self.send_error_json(409, code, current=c.current)
        self.send_json(200, saved)

    def route_delete(self):
        if not self.guard(True):
            return
        rid = self.app_id()
        if not rid:
            return self.send_error_json(404, "not_found")
        with write_lock, db() as conn:
            conn.execute("DELETE FROM applications WHERE id = ?", (rid,))
        self.send_json(200, {"ok": True})

    def route_post(self):
        if not self.guard(True):
            return
        path = urlparse(self.path).path
        if path == "/api/job-info":
            return self.route_job_info()
        if path != "/api/import":
            return self.send_error_json(404, "not_found")
        data = self.read_json()
        items = data if isinstance(data, list) else data.get("applications") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise BadRequest("not_backup")
        added = updated = unchanged = skipped = 0
        with write_lock, db() as conn:
            for raw in items:
                try:
                    rec = clean(raw)
                except BadRequest:
                    skipped += 1
                    continue
                cur = conn.execute("SELECT updated_at FROM applications WHERE id = ?", (rec["id"],)).fetchone()
                if cur is None:
                    upsert(conn, rec)
                    added += 1
                elif rec["updatedAt"] > cur["updated_at"]:
                    upsert(conn, rec)
                    updated += 1
                elif rec["updatedAt"] == cur["updated_at"]:
                    unchanged += 1   # 同一个版本（比如刚导出的备份再导回来），不用重写
                else:
                    skipped += 1
        self.send_json(200, {"added": added, "updated": updated, "unchanged": unchanged, "skipped": skipped})


    def route_job_info(self):
        """读职位链接，返回能自动填写的字段。只读，不改数据库。"""
        data = self.read_json()
        url = data.get("url") if isinstance(data, dict) else None
        try:
            info = jobinfo.job_info(url, self.lang())
        except jobinfo.JobInfoError as e:
            status = 400 if e.code == "bad_url" else 502
            return self.send_error_json(status, e.code, channel=e.channel)
        self.send_json(200, info)


def already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/info", timeout=0.6) as r:
            return json.load(r).get("dbPath") == str(DB_PATH)
    except Exception:
        return False


def main() -> None:
    open_browser = "--no-open" not in sys.argv
    if already_running(PORT):
        url = f"http://{HOST}:{PORT}/"
        print(f"看板已经在运行：{url}")
        if open_browser:
            webbrowser.open(url)
        return

    init_db()
    server = None
    for port in range(PORT, PORT + 10):
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit(f"端口 {PORT}–{PORT + 9} 都被占用了，用 JOB_TRACKER_PORT=其他端口 再试。")

    url = f"http://{HOST}:{server.server_address[1]}/"
    print("求职投递看板已启动")
    print(f"  页面：{url}")
    print(f"  数据库：{DB_PATH}")
    print("  关闭这个窗口（或按 Ctrl+C）就会停止。")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
