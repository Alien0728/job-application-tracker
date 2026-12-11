"""浏览器冒烟测试（Playwright + Chromium）。

没装 Playwright 时自动跳过，所以平时 `python3 -m unittest discover -s tests` 不需要任何依赖。
要跑：pip install -r requirements-dev.txt && python -m playwright install chromium
"""
from __future__ import annotations

import os
import re
import unittest

from helpers import ROOT, call, running_server, temp_db

# 设了 E2E_TRACE=1（CI 里会设）就给每个测试录 Playwright trace，失败时作为 artifact 上传
TRACE_DIR = ROOT / "tests" / "artifacts" if os.environ.get("E2E_TRACE") else None

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "没装 Playwright，跳过浏览器测试")
class BoardE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pw.stop()

    def setUp(self):
        self._db = temp_db()
        self._db.__enter__()
        self._srv = running_server()
        self.port = self._srv.__enter__()
        # 默认测中文界面；英文界面有单独的测试
        self.context = self.browser.new_context(viewport={"width": 1600, "height": 1000}, locale="zh-CN")
        if TRACE_DIR:
            self.context.tracing.start(screenshots=True, snapshots=True)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        # 外部字体在 CI 里不一定连得上，直接拦掉，不影响功能
        self.page.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        self.page.route("https://fonts.gstatic.com/**", lambda r: r.abort())
        self.page.goto(f"http://127.0.0.1:{self.port}/")
        expect(self.page.locator(".card").first).to_be_visible()

    def tearDown(self):
        if TRACE_DIR:
            TRACE_DIR.mkdir(parents=True, exist_ok=True)
            self.context.tracing.stop(path=str(TRACE_DIR / (re.sub(r"\W+", "_", self.id()) + ".zip")))
        self.context.close()
        self._srv.__exit__(None, None, None)
        self._db.__exit__(None, None, None)
        # 409（别的标签页改过）和 502（职位网站不让读）是预期内的接口回应，浏览器也会记成 console 错误
        expected = ("net::ERR_FAILED", "status of 409", "status of 502")
        self.assertEqual([e for e in self.errors if not any(x in e for x in expected)], [], "页面不应有 JS 报错")

    def api_apps(self) -> dict:
        _, apps = call(self.port, "GET", "/api/applications")
        return {a["company"]: a for a in apps}

    def today(self) -> str:
        # 页面用浏览器本地时区算「今天」，测试也一样
        return self.page.evaluate("new Date().toLocaleDateString('sv')")

    def open_card(self, company: str, page=None):
        page = page or self.page
        page.locator(".card", has_text=company).click()
        expect(page.locator("#dlg")).to_be_visible()

    def save(self, page=None):
        page = page or self.page
        page.click("#saveBtn")
        expect(page.locator("#dlg")).to_be_hidden()

    def drag(self, company: str, column: str):
        # 无头浏览器里鼠标拖放不稳定，直接派发 HTML5 拖放事件（页面走的是同一套处理逻辑）
        dt = self.page.evaluate_handle("new DataTransfer()")
        self.page.locator(".card", has_text=company).dispatch_event("dragstart", {"dataTransfer": dt})
        col = self.page.locator(f'section.col[data-st="{column}"]')
        col.dispatch_event("dragover", {"dataTransfer": dt})
        col.dispatch_event("drop", {"dataTransfer": dt})

    def test_add_then_edit_many_times_keeps_progress_and_applied_date(self):
        """新增投递 → 编辑 → 编辑 …：每次换状态，投递日期都不变，状态记录一条条往后加。"""
        page, applied = self.page, "2026-01-05"
        page.click("#addBtn")
        # 新增只能选「想投」「已投递」
        expect(page.locator("#statusPick button")).to_have_text(["想投", "已投递"])
        expect(page.locator("#statusPick [aria-pressed=true]")).to_have_text("已投递")
        page.fill("#f-company", "Flow Pte Ltd")
        page.fill("#f-role", "Engineer")
        page.fill("#f-appliedAt", applied)
        self.save()
        rec = self.api_apps()["Flow Pte Ltd"]
        self.assertEqual((rec["status"], rec["appliedAt"]), ("applied", applied))
        # 补录以前投的：「已投递」那条记在投递日期
        self.assertEqual(rec["history"], [{"status": "applied", "at": applied}])

        today = self.today()
        history = list(rec["history"])
        for st in ("review", "assess", "interview", "offer", "rejected", "filled", "closed", "wish", "applied", "interview"):
            with self.subTest(status=st):
                self.open_card("Flow Pte Ltd")
                expect(page.locator("#statusPick button")).to_have_count(9)
                page.click(f'#statusPick [data-st="{st}"]')
                expect(page.locator("#f-appliedAt")).to_have_value(applied)
                self.save()
                rec = self.api_apps()["Flow Pte Ltd"]
                history.append({"status": st, "at": today})
                self.assertEqual((rec["status"], rec["appliedAt"]), (st, applied))
                self.assertEqual(rec["history"], history)

        # 只改别的字段：状态、日期、状态记录都不动
        self.open_card("Flow Pte Ltd")
        page.fill("#f-notes", "二面过了")
        self.save()
        rec = self.api_apps()["Flow Pte Ltd"]
        self.assertEqual((rec["status"], rec["appliedAt"], rec["notes"]), ("interview", applied, "二面过了"))
        self.assertEqual(rec["history"], history)

        # 拖动卡片换状态也一样
        self.drag("Flow Pte Ltd", "offer")
        expect(page.locator('section.col[data-st="offer"] .card', has_text="Flow Pte Ltd")).to_be_visible()
        self.drag("Flow Pte Ltd", "closed")
        expect(page.locator('section.col[data-st="closed"] .card', has_text="Flow Pte Ltd")).to_be_visible()
        rec = self.api_apps()["Flow Pte Ltd"]
        self.assertEqual((rec["status"], rec["appliedAt"]), ("rejected", applied))
        self.assertEqual([h["status"] for h in rec["history"][-2:]], ["offer", "rejected"])

    def test_wish_gets_applied_date_only_when_sent(self):
        page = self.page
        page.click("#addBtn")
        page.click('#statusPick [data-st="wish"]')
        expect(page.locator("#f-appliedAt")).to_have_value("")
        page.fill("#f-company", "Wish Co")
        page.fill("#f-role", "Dev")
        self.save()
        self.assertEqual(self.api_apps()["Wish Co"]["appliedAt"], "")

        today = self.today()
        self.open_card("Wish Co")
        page.click('#statusPick [data-st="applied"]')
        expect(page.locator("#f-appliedAt")).to_have_value(today)
        page.click('#statusPick [data-st="wish"]')   # 改主意：自动补的日期撤回
        expect(page.locator("#f-appliedAt")).to_have_value("")
        page.click('#statusPick [data-st="applied"]')
        self.save()
        rec = self.api_apps()["Wish Co"]
        self.assertEqual((rec["status"], rec["appliedAt"]), ("applied", today))
        self.assertEqual([h["status"] for h in rec["history"]], ["wish", "applied"])

        self.open_card("Wish Co")
        page.click('#statusPick [data-st="assess"]')
        page.fill("#f-appliedAt", "")   # 手动清空也不会把日期清掉
        self.save()
        self.assertEqual(self.api_apps()["Wish Co"]["appliedAt"], today)

    def test_two_tabs_do_not_overwrite_each_other(self):
        a = self.page
        b = self.context.new_page()
        b.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        b.route("https://fonts.gstatic.com/**", lambda r: r.abort())
        b.goto(f"http://127.0.0.1:{self.port}/")
        name = "示例科技"

        # 两边同时打开同一条，各改各的字段 → 两边的修改都保留
        self.open_card(name, a)
        self.open_card(name, b)
        a.fill("#f-notes", "A 改的备注")
        b.fill("#f-salary", "B 改的薪资")
        self.save(a)
        expect(b.locator("#formErr")).to_contain_text("别的标签页改过")   # B 立刻收到提示
        self.save(b)
        expect(b.locator("#toast")).to_contain_text("保留了别的标签页的修改")
        rec = self.api_apps()["示例科技有限公司（示例，可删除）"]
        self.assertEqual((rec["notes"], rec["salary"]), ("A 改的备注", "B 改的薪资"))

        # 两边改同一个字段 → 后保存的那边不会直接覆盖，先看到对方的值
        self.open_card(name, a)
        self.open_card(name, b)
        a.fill("#f-notes", "A 第二次")
        b.fill("#f-notes", "B 第二次")
        b.fill("#f-contact", "B 的联系人")
        self.save(a)
        b.click("#saveBtn")
        expect(b.locator("#formErr")).to_contain_text("备注（那边是「A 第二次」）")
        expect(b.locator("#dlg")).to_be_visible()
        self.assertEqual(self.api_apps()["示例科技有限公司（示例，可删除）"]["notes"], "A 第二次")
        expect(b.locator("#f-notes")).to_have_value("B 第二次")
        self.save(b)   # 确认后再点一次才覆盖
        rec = self.api_apps()["示例科技有限公司（示例，可删除）"]
        self.assertEqual((rec["notes"], rec["contact"], rec["salary"]), ("B 第二次", "B 的联系人", "B 改的薪资"))

        # 一边改状态、另一边改备注：状态进度和投递日期都不受影响
        self.open_card(name, a)
        self.open_card(name, b)
        a.click('#statusPick [data-st="interview"]')
        b.fill("#f-notes", "B 第三次")
        self.save(a)
        self.save(b)
        rec = self.api_apps()["示例科技有限公司（示例，可删除）"]
        self.assertEqual((rec["status"], rec["appliedAt"], rec["notes"]), ("interview", "2026-01-05", "B 第三次"))
        self.assertEqual([h["status"] for h in rec["history"]], ["applied", "review", "interview"])
        b.close()

    def test_card_action_on_stale_page_does_not_overwrite(self):
        """页面上的数据旧了（别处改过但没通知到）：+1 查看会拿最新记录重算，不把别处的修改冲掉。"""
        _, cur = call(self.port, "GET", "/api/applications")
        seed = cur[0]
        status, _ = call(self.port, "PUT", f"/api/applications/{seed['id']}",
                         {**seed, "notes": "别处改的", "status": "interview", "baseUpdatedAt": seed["updatedAt"]})
        self.assertEqual(status, 200)
        self.page.locator(".card", has_text="示例科技").locator(".view-add").click()
        expect(self.page.locator("#toast")).to_contain_text("第 3 次")
        rec = self.api_apps()["示例科技有限公司（示例，可删除）"]
        self.assertEqual((rec["notes"], rec["status"], len(rec["views"])), ("别处改的", "interview", 3))

    def test_upcoming_and_data_live_in_drawers(self):
        page = self.page
        # 示例记录有「下一步」日期且已经过期：按钮上显示数量并标红
        expect(page.locator("#upCount")).to_have_text("1")
        expect(page.locator("#upBtn")).to_have_class(re.compile(r"\burgent\b"))
        expect(page.locator("#upPanel")).to_be_hidden()
        page.click("#upBtn")
        item = page.locator("#upcoming li", has_text="示例科技")
        expect(item).to_be_visible()
        item.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#dlg")).to_be_visible()
        expect(page.locator("#upPanel")).to_be_hidden()
        expect(page.locator("#f-company")).to_have_value(re.compile("示例科技"))
        page.click("#dlgClose")
        expect(page.locator("#dlg")).to_be_hidden()
        # 导入导出都在「数据与备份」里；从没备份过时按钮上有提醒
        expect(page.locator("#backupBtn")).to_be_hidden()
        expect(page.locator("#infoBtn")).to_have_class(re.compile(r"\bnudge\b"))
        page.click("#infoBtn")
        expect(page.locator("#backupBtn")).to_be_visible()
        expect(page.locator("#dbPath")).to_contain_text(".db")
        with page.expect_download():
            page.click("#backupBtn")
        expect(page.locator("#infoBtn")).not_to_have_class(re.compile(r"\bnudge\b"))
        page.keyboard.press("Escape")
        expect(page.locator("#infoPanel")).to_be_hidden()

    def test_keyboard_enter_opens_list_row_and_keeps_it_open(self):
        page = self.page
        page.click("#viewList")
        page.locator("tbody tr").first.focus()
        page.keyboard.press("Enter")
        page.wait_for_timeout(200)
        expect(page.locator("#dlg")).to_be_visible()   # 以前这次回车会落到 × 上，弹窗一闪就关
        expect(page.locator("#dlgTitle")).to_be_focused()
        page.keyboard.press("Escape")   # 没改过：Esc 直接关
        expect(page.locator("#dlg")).to_be_hidden()

    def test_closing_with_unsaved_changes_asks_first(self):
        page = self.page
        page.click("#addBtn")
        page.fill("#f-company", "半填的公司")
        page.click("#cancelBtn")
        expect(page.locator("#dlg")).to_be_visible()
        expect(page.locator("#cancelBtn")).to_have_text("放弃修改")
        expect(page.locator("#formErr")).to_contain_text("还没保存")
        page.keyboard.press("Escape")   # 第二次才关
        expect(page.locator("#dlg")).to_be_hidden()
        self.assertNotIn("半填的公司", self.api_apps())
        # 再打开时按钮恢复成「取消」
        page.click("#addBtn")
        expect(page.locator("#cancelBtn")).to_have_text("取消")
        page.click("#dlgClose")
        expect(page.locator("#dlg")).to_be_hidden()

    def test_phone_layout_fits_and_list_starts_on_first_screen(self):
        ctx = self.browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        try:
            page = ctx.new_page()
            page.route("https://fonts.googleapis.com/**", lambda r: r.abort())
            page.route("https://fonts.gstatic.com/**", lambda r: r.abort())
            page.goto(f"http://127.0.0.1:{self.port}/")
            expect(page.locator("tbody tr").first).to_be_visible()   # 手机默认列表视图
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390, "整页不能横向撑宽")
            self.assertLess(page.evaluate("document.querySelector('#content').getBoundingClientRect().top"), 844)
            expect(page.locator("#addBtn")).to_be_in_viewport()
        finally:
            ctx.close()

    def test_board_shows_seed_in_review_with_remote_tag(self):
        review = self.page.locator('section.col[data-st="review"]')
        card = review.locator(".card", has_text="示例科技")
        expect(card).to_be_visible()
        expect(card.locator(".mode-tag")).to_have_text("Remote")
        expect(card.locator(".type-tag")).to_have_text("Contract · 12 个月")
        expect(card.locator(".views-tag")).to_have_text("被查看 2 次")

    def test_add_application_guesses_work_mode(self):
        page = self.page
        page.click("#addBtn")
        # 职位链接在最上面，新增时先聚焦它（贴进链接就能自动填写）
        expect(page.locator("#f-url")).to_be_focused()
        expect(page.locator("#modePick [aria-pressed=true]")).to_have_text("On-site")
        for field, value in (("#f-company", "Playwright Pte Ltd"), ("#f-role", "QA Engineer"), ("#f-location", "Penang (Hybrid)")):
            page.fill(field, value)
            expect(page.locator(field)).to_have_value(value)
        expect(page.locator("#modePick [aria-pressed=true]")).to_have_text("Hybrid")
        page.click("#saveBtn")
        card = page.locator('section.col[data-st="applied"] .card', has_text="Playwright Pte Ltd")
        expect(card).to_be_visible()
        expect(card.locator(".mode-tag")).to_have_text("Hybrid")
        saved = self.api_apps()["Playwright Pte Ltd"]
        self.assertEqual((saved["workMode"], saved["status"]), ("hybrid", "applied"))

    def test_job_closed_status(self):
        """投了之后公司关掉了招聘：选「招聘已关闭」，卡片进「已结束」列，投递日期保留，不算进行中。"""
        page = self.page
        page.click("#addBtn")
        page.fill("#f-company", "Gone Co")
        page.fill("#f-role", "Dev")
        page.fill("#f-appliedAt", "2026-01-05")
        self.save()
        self.open_card("Gone Co")
        page.click('#statusPick [data-st="filled"]')
        expect(page.locator('#statusPick [aria-pressed=true]')).to_have_text("招聘已关闭")
        expect(page.locator("#f-appliedAt")).to_have_value("2026-01-05")
        self.save()
        card = page.locator('section.col[data-st="closed"] .card', has_text="Gone Co")
        expect(card.locator(".pill")).to_have_text("招聘已关闭")
        rec = self.api_apps()["Gone Co"]
        self.assertEqual((rec["status"], rec["appliedAt"]), ("filled", "2026-01-05"))
        # 阶段筛选里有它，点一下只看这一类
        chip = page.locator('.stage-chip[data-st="filled"]')
        expect(chip).to_contain_text("招聘已关闭")
        chip.click()
        expect(page.locator(".card")).to_have_count(1)

    def test_job_link_auto_fill(self):
        """贴职位链接 → 自动填写空着的格子；已经填了的不改；网站不让读时至少填上渠道。"""
        page = self.page
        seen = []

        def job_info(route):
            body = route.request.post_data_json
            seen.append(body["url"])
            if "jobstreet" in body["url"]:
                route.fulfill(status=502, json={"code": "blocked", "channel": "JobStreet",
                                                "error": "这个网站不让程序读取页面（比如要先过人机验证或登录），其余信息请手动填写。"})
            else:
                route.fulfill(json={"url": body["url"], "channel": "LinkedIn", "source": "linkedin", "fields": {
                    "company": "StarHub", "role": "Web Developer", "location": "Singapore", "channel": "LinkedIn",
                    "workMode": "hybrid", "jobType": "contract"}})
        page.route("**/api/job-info", job_info)

        page.click("#addBtn")
        expect(page.locator("#f-url")).to_be_focused()
        # 粘贴进空的链接框：直接读（合成的粘贴事件不会把文字放进输入框，所以这里只看读出来的内容）
        page.locator("#f-url").evaluate("""(el) => {
            const dt = new DataTransfer();
            dt.setData('text/plain', 'https://www.linkedin.com/jobs/view/4397495010/');
            el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true }));
        }""")
        expect(page.locator("#f-company")).to_have_value("StarHub")
        expect(page.locator("#f-role")).to_have_value("Web Developer")
        expect(page.locator("#f-location")).to_have_value("Singapore")
        expect(page.locator("#f-channel")).to_have_value("LinkedIn")
        expect(page.locator("#modePick [aria-pressed=true]")).to_have_text("Hybrid")
        expect(page.locator("#typePick [aria-pressed=true]")).to_have_text("Contract")
        expect(page.locator("#urlNote")).to_contain_text("已从链接填入：公司、职位、地点、渠道、工作方式、工作类型")
        self.assertEqual(seen, ["https://www.linkedin.com/jobs/view/4397495010/"])

        # 已经填了的格子不覆盖
        page.fill("#f-company", "我自己写的")
        page.fill("#f-location", "")
        page.fill("#f-url", "https://www.linkedin.com/jobs/view/4397495010/")
        page.click("#urlFill")
        expect(page.locator("#f-location")).to_have_value("Singapore")
        expect(page.locator("#f-company")).to_have_value("我自己写的")
        expect(page.locator("#urlNote")).to_have_text("已从链接填入：地点")
        self.save()
        saved = self.api_apps()["我自己写的"]
        self.assertEqual((saved["url"], saved["workMode"], saved["jobType"]),
                         ("https://www.linkedin.com/jobs/view/4397495010/", "hybrid", "contract"))

        # JobStreet 拦截程序访问：提示原因，渠道照样填上
        page.click("#addBtn")
        page.fill("#f-url", "https://my.jobstreet.com/job/96234044")
        page.press("#f-url", "Enter")
        expect(page.locator("#f-channel")).to_have_value("JobStreet")
        expect(page.locator("#urlNote")).to_contain_text("已填入渠道 JobStreet")
        expect(page.locator("#dlg")).to_be_visible()   # 在链接框里按回车是读链接，不是保存

    def test_plus_one_view_moves_card_to_review(self):
        call(self.port, "PUT", "/api/applications/e2e-1", {
            "id": "e2e-1", "company": "Viewed Co", "role": "Dev", "status": "applied", "appliedAt": "2026-01-02",
            "createdAt": "2026-01-02T00:00:00Z", "updatedAt": "2026-01-02T00:00:00Z", "baseUpdatedAt": None,
        })
        self.page.reload()
        card = self.page.locator(".card", has_text="Viewed Co")
        card.locator(".view-add").click()
        expect(self.page.locator('section.col[data-st="review"] .card', has_text="Viewed Co")).to_be_visible()
        card.locator(".view-add").click()
        expect(self.page.locator(".card", has_text="Viewed Co").locator(".views-tag")).to_have_text("被查看 2 次")
        saved = self.api_apps()["Viewed Co"]
        self.assertEqual(saved["status"], "review")
        self.assertEqual(len(saved["views"]), 2)

    def test_list_view_sorts_by_header(self):
        for i, (rid, company) in enumerate((("s-1", "Beta"), ("s-2", "Alpha"), ("s-3", "建筑"))):
            call(self.port, "PUT", f"/api/applications/{rid}", {
                "id": rid, "company": company, "role": "Dev", "status": "applied",
                "createdAt": "2026-01-02T00:00:00Z", "updatedAt": f"2026-01-0{i + 2}T00:00:00Z", "baseUpdatedAt": None,
            })
        page = self.page
        page.evaluate("localStorage.clear()")
        page.reload()
        page.click("#viewList")

        def companies():
            return [c.strip() for c in page.locator("tbody tr td:first-child .co").all_inner_texts()]

        # 下一步在「接下来」和卡片上看，列表里不放这一列
        expect(page.locator('th[data-k="nextDate"]')).to_have_count(0)
        header = page.locator('th[data-k="company"]')
        header.locator("button").click()
        expect(header).to_have_attribute("aria-sort", "ascending")
        self.assertEqual(companies()[0], "Alpha")
        self.assertLess(companies().index("Alpha"), companies().index("Beta"))
        self.assertLess(companies().index("Beta"), companies().index("建筑"), "英文名在前，中文在后")
        header.locator("button").click()
        expect(header).to_have_attribute("aria-sort", "descending")
        self.assertLess(companies().index("Beta"), companies().index("Alpha"))
        header.locator("button").click()
        expect(page.locator("th[aria-sort]")).to_have_count(0)

        # 排序方式会记住
        header.locator("button").click()
        page.reload()
        expect(page.locator('th[data-k="company"]')).to_have_attribute("aria-sort", "ascending")

    def test_list_sorts_by_created_time(self):
        """「想投」没有投递日期，按投递日期排都在最后；按创建时间排才分得出先后。"""
        rows = (("w-1", "Wish Old", "2026-03-01"), ("w-2", "Wish New", "2026-03-03"), ("w-3", "Wish Mid", "2026-03-02"))
        for rid, company, created in rows:
            call(self.port, "PUT", f"/api/applications/{rid}", {
                "id": rid, "company": company, "role": "Dev", "status": "wish",
                "createdAt": f"{created}T12:00:00.000Z", "updatedAt": f"{created}T12:00:00.000Z", "baseUpdatedAt": None,
            })
        page = self.page
        page.evaluate("localStorage.clear()")
        page.reload()
        page.click("#viewList")

        def companies():
            return [c.strip() for c in page.locator("tbody tr td:first-child .co").all_inner_texts()]

        header = page.locator('th[data-k="createdAt"]')
        expect(header).to_contain_text("创建时间")
        header.locator("button").click()
        expect(header).to_have_attribute("aria-sort", "ascending")
        # 示例记录创建于 2026-01-05，最早
        self.assertEqual(companies(), ["示例科技有限公司（示例，可删除）", "Wish Old", "Wish Mid", "Wish New"])
        expect(page.locator("tbody tr", has_text="Wish Mid").locator("td.mono").nth(1)).to_have_text("2026-03-02")
        header.locator("button").click()
        expect(header).to_have_attribute("aria-sort", "descending")
        self.assertEqual(companies()[:3], ["Wish New", "Wish Mid", "Wish Old"])

    def test_list_default_order_is_newest_created_first(self):
        rows = (("c-1", "Oldest Co", "2026-02-01"), ("c-2", "Middle Co", "2026-02-02"), ("c-3", "Newest Co", "2026-02-03"))
        for rid, company, created in rows:
            call(self.port, "PUT", f"/api/applications/{rid}", {
                "id": rid, "company": company, "role": "Dev", "status": "applied", "appliedAt": created,
                "createdAt": f"{created}T00:00:00.000Z", "updatedAt": f"{created}T00:00:00.000Z", "baseUpdatedAt": None,
            })
        page = self.page
        page.evaluate("localStorage.clear()")
        page.reload()
        page.click("#viewList")
        # 刚编辑过最旧的那条：默认排序按创建时间，它不应该跑到最上面
        page.locator("tbody tr", has_text="Oldest Co").click()
        page.fill("#f-notes", "刚改过")
        self.save()

        def companies():
            return [c.strip() for c in page.locator("tbody tr td:first-child .co").all_inner_texts()]

        order = companies()
        self.assertEqual(order[:3], ["Newest Co", "Middle Co", "Oldest Co"])
        self.assertEqual(order[-1], "示例科技有限公司（示例，可删除）")   # 示例记录创建于 2026-01-05，最旧
        expect(page.locator("th[aria-sort]")).to_have_count(0)
        # 点三次表头恢复默认后还是这个顺序
        header = page.locator('th[data-k="company"] button')
        for _ in range(3):
            header.click()
        self.assertEqual(companies(), order)

    def test_contract_with_months(self):
        page = self.page
        page.click("#addBtn")
        expect(page.locator("#typePick [aria-pressed=true]")).to_have_text("Full-time")
        expect(page.locator("#f-contractMonths")).to_be_hidden()
        page.fill("#f-company", "Contract Co")
        page.fill("#f-role", "Frontend Developer")
        page.click('#typePick button:has-text("Contract")')
        expect(page.locator("#f-contractMonths")).to_be_focused()
        page.fill("#f-contractMonths", "0")
        page.click("#saveBtn")
        expect(page.locator("#formErr")).to_contain_text("合同月数")
        page.fill("#f-contractMonths", "6")
        self.save()
        card = page.locator(".card", has_text="Contract Co")
        expect(card.locator(".type-tag")).to_have_text("Contract · 6 个月")
        saved = self.api_apps()["Contract Co"]
        self.assertEqual((saved["jobType"], saved["contractMonths"]), ("contract", 6))

        # 筛选：示例记录也是 Contract，新加的一条是 Contract，所以全职是 0 条
        page.select_option("#typeFilter", "fulltime")
        expect(page.locator(".card")).to_have_count(0)
        page.select_option("#typeFilter", "contract")
        expect(page.locator(".card")).to_have_count(2)
        page.select_option("#typeFilter", "")

        # 改回全职：月数输入框收起，保存后月数清空、卡片不再有类型标签
        self.open_card("Contract Co")
        expect(page.locator("#f-contractMonths")).to_have_value("6")
        page.click('#typePick button:has-text("Full-time")')
        expect(page.locator("#f-contractMonths")).to_be_hidden()
        self.save()
        expect(page.locator(".card", has_text="Contract Co").locator(".type-tag")).to_have_count(0)
        saved = self.api_apps()["Contract Co"]
        self.assertEqual((saved["jobType"], saved["contractMonths"]), ("fulltime", None))

    def test_english_interface(self):
        """切到英文：界面文字、阶段名、卡片标签、表头、服务器的错误提示都换成英文；选择会记住。"""
        page = self.page
        page.click("#langBtn")
        expect(page.locator("h1")).to_have_text("Job Application Tracker")
        expect(page.locator("html")).to_have_attribute("lang", "en")
        self.assertEqual(page.title(), "Job Application Tracker")
        expect(page.locator("#langBtn")).to_have_text("中文")
        expect(page.locator('section.col[data-st="review"] .col-head .name')).to_have_text("Review")
        expect(page.locator('section.col[data-st="wish"] .col-head .name')).to_have_text("Wishlist")
        card = page.locator(".card", has_text="示例科技")
        expect(card.locator(".type-tag")).to_have_text("Contract · 12 months")
        expect(card.locator(".views-tag")).to_have_text("Viewed 2×")
        expect(page.locator("#addBtn")).to_have_text("+ Add application")

        page.reload()   # 记住选择
        expect(page.locator("h1")).to_have_text("Job Application Tracker")
        page.click("#viewList")
        expect(page.locator('th[data-k="createdAt"]')).to_contain_text("Created")

        # 表单：标签、状态按钮、校验提示都是英文；存进去的值和中文界面一样
        page.click("#addBtn")
        expect(page.locator("#dlgTitle")).to_have_text("Add application")
        expect(page.locator("#statusPick button")).to_have_text(["Wishlist", "Applied"])
        page.click("#saveBtn")
        expect(page.locator("#formErr")).to_have_text("Company and role are required.")
        page.fill("#f-company", "English Co")
        page.fill("#f-role", "Dev")
        page.select_option("#f-resume", label="English resume")
        page.click('#typePick button:has-text("Contract")')
        page.fill("#f-contractMonths", "1")
        self.save()
        expect(page.locator("#toast")).to_have_text("Added: English Co")
        saved = self.api_apps()["English Co"]
        self.assertEqual((saved["resume"], saved["contractMonths"]), ("英文简历", 1))
        expect(page.locator("tbody tr", has_text="English Co")).to_contain_text("Contract · 1 month")

        # 切回中文
        page.click("#langBtn")
        expect(page.locator("h1")).to_have_text("求职投递看板")
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN")

    def test_language_follows_browser_on_first_visit(self):
        for locale, title in (("en-US", "Job Application Tracker"), ("zh-TW", "求职投递看板")):
            with self.subTest(locale=locale):
                ctx = self.browser.new_context(locale=locale)
                try:
                    page = ctx.new_page()
                    page.goto(f"http://127.0.0.1:{self.port}/")
                    expect(page.locator("h1")).to_have_text(title)
                finally:
                    ctx.close()

    def test_filter_by_work_mode(self):
        page = self.page
        page.select_option("#modeFilter", "onsite")
        expect(page.locator(".card")).to_have_count(0)
        page.select_option("#modeFilter", "remote")
        expect(page.locator(".card")).to_have_count(1)


if __name__ == "__main__":
    unittest.main()
