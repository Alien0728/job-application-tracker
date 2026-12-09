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
        self.context = self.browser.new_context(viewport={"width": 1600, "height": 1000})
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
        self.assertEqual([e for e in self.errors if "net::ERR_FAILED" not in e], [], "页面不应有 JS 报错")

    def api_apps(self) -> dict:
        _, apps = call(self.port, "GET", "/api/applications")
        return {a["company"]: a for a in apps}

    def test_board_shows_seed_in_review_with_remote_tag(self):
        review = self.page.locator('section.col[data-st="review"]')
        card = review.locator(".card", has_text="示例科技")
        expect(card).to_be_visible()
        expect(card.locator(".mode-tag")).to_have_text("Remote")
        expect(card.locator(".views-tag")).to_have_text("被查看 2 次")

    def test_add_application_guesses_work_mode(self):
        page = self.page
        page.click("#addBtn")
        expect(page.locator("#f-company")).to_be_focused()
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

    def test_plus_one_view_moves_card_to_review(self):
        call(self.port, "PUT", "/api/applications/e2e-1", {
            "id": "e2e-1", "company": "Viewed Co", "role": "Dev", "status": "applied", "appliedAt": "2026-01-02",
            "createdAt": "2026-01-02T00:00:00Z", "updatedAt": "2026-01-02T00:00:00Z",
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
                "createdAt": "2026-01-02T00:00:00Z", "updatedAt": f"2026-01-0{i + 2}T00:00:00Z",
            })
        page = self.page
        page.evaluate("localStorage.clear()")
        page.reload()
        page.click("#viewList")

        def companies():
            return [c.strip() for c in page.locator("tbody tr td:first-child .co").all_inner_texts()]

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

    def test_filter_by_work_mode(self):
        page = self.page
        page.select_option("#modeFilter", "onsite")
        expect(page.locator(".card")).to_have_count(0)
        page.select_option("#modeFilter", "remote")
        expect(page.locator(".card")).to_have_count(1)


if __name__ == "__main__":
    unittest.main()
