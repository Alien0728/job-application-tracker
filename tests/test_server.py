"""server.py 的单元测试和接口测试。只用标准库：python3 -m unittest discover -s tests"""
from __future__ import annotations

import gc
import http.client
import sqlite3
import unittest
import warnings

from helpers import call, record, running_server, server, temp_db

import jobinfo

# 第一版数据库的表结构（没有 Review 状态、没有 work_mode、没有 profile_views），用来测迁移
V1_SCHEMA = """
CREATE TABLE applications (
    id TEXT PRIMARY KEY, company TEXT NOT NULL, role TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '', channel TEXT NOT NULL DEFAULT '', salary TEXT NOT NULL DEFAULT '',
    applied_at TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', resume TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '', next_step TEXT NOT NULL DEFAULT '', next_date TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('wish', 'applied', 'assess', 'interview', 'offer', 'rejected', 'closed')),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    status TEXT NOT NULL, changed_on TEXT NOT NULL
);
CREATE VIEW v_applications AS SELECT company AS 公司, id FROM applications;
"""


def v1_row(rid: str, location: str, status: str = "applied") -> tuple:
    return (rid, "Co " + rid, "Dev", location, status, "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")


class CleanTest(unittest.TestCase):
    def test_valid_record_gets_defaults(self):
        rec = server.clean(record())
        self.assertEqual(rec["workMode"], "onsite")
        self.assertEqual((rec["jobType"], rec["contractMonths"]), ("fulltime", None))
        self.assertEqual(rec["views"], [])
        self.assertEqual(rec["updatedAt"], "2026-01-02T00:00:00.000Z")

    def test_required_fields(self):
        for bad in (record(company=""), record(role="  "), record(id="bad id!"), record(createdAt="")):
            with self.subTest(bad=bad), self.assertRaises(server.BadRequest):
                server.clean(bad)

    def test_status_and_work_mode_must_be_known(self):
        with self.assertRaises(server.BadRequest):
            server.clean(record(status="ghosted"))
        with self.assertRaises(server.BadRequest):
            server.clean(record(workMode="mars"))
        for mode in ("onsite", "hybrid", "remote"):
            self.assertEqual(server.clean(record(workMode=mode))["workMode"], mode)

    def test_job_type_and_contract_months(self):
        with self.assertRaises(server.BadRequest):
            server.clean(record(jobType="parttime"))
        rec = server.clean(record(jobType="contract", contractMonths=6))
        self.assertEqual((rec["jobType"], rec["contractMonths"]), ("contract", 6))
        self.assertEqual(server.clean(record(jobType="contract", contractMonths="12"))["contractMonths"], 12)
        # 合同期还不知道可以空着
        for empty in ("", None, " "):
            with self.subTest(empty=empty):
                self.assertIsNone(server.clean(record(jobType="contract", contractMonths=empty))["contractMonths"])
        for bad in (0, -3, 121, 6.5, "six", "1e2"):
            with self.subTest(bad=bad), self.assertRaises(server.BadRequest):
                server.clean(record(jobType="contract", contractMonths=bad))
        # 全职没有合同期：带了月数也丢掉
        self.assertIsNone(server.clean(record(jobType="fulltime", contractMonths=6))["contractMonths"])

    def test_views_keep_only_dates(self):
        rec = server.clean(record(views=["2026-01-03", "yesterday", 5, "2026-01-04"]))
        self.assertEqual(rec["views"], ["2026-01-03", "2026-01-04"])
        with self.assertRaises(server.BadRequest):
            server.clean(record(views="2026-01-03"))
        with self.assertRaises(server.BadRequest):
            server.clean(record(views=["2026-01-03"] * (server.MAX_VIEWS + 1)))

    def test_history_must_be_a_list(self):
        rec = server.clean(record(history=[{"status": "applied", "at": "2026-01-02"}, {"status": "nope", "at": "x"}, "junk"]))
        self.assertEqual(rec["history"], [{"status": "applied", "at": "2026-01-02"}])
        for bad in (5, "applied", {"status": "applied"}):
            with self.subTest(bad=bad), self.assertRaises(server.BadRequest):
                server.clean(record(history=bad))

    def test_long_text_is_truncated(self):
        rec = server.clean(record(notes="x" * (server.MAX_TEXT + 50)))
        self.assertEqual(len(rec["notes"]), server.MAX_TEXT)


class DatabaseTest(unittest.TestCase):
    def test_new_database_has_seed_record(self):
        with temp_db(), server.db() as conn:
            apps = server.list_all(conn)
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0]["id"], server.SEED["id"])
        self.assertEqual(apps[0]["status"], "review")
        self.assertEqual(apps[0]["workMode"], "remote")
        self.assertEqual((apps[0]["jobType"], apps[0]["contractMonths"]), ("contract", 12))
        self.assertEqual(len(apps[0]["views"]), 2)

    def test_init_is_idempotent(self):
        with temp_db():
            server.init_db()
            server.init_db()
            with server.db() as conn:
                self.assertEqual(len(server.list_all(conn)), 1)

    def test_upsert_replaces_history_and_views_and_delete_cascades(self):
        with temp_db(), server.db() as conn:
            server.upsert(conn, server.clean(record(views=["2026-01-05", "2026-01-03"])))
            history = [{"status": "applied", "at": "2026-01-02"}, {"status": "review", "at": "2026-01-05"}]
            server.upsert(conn, server.clean(record(status="review", views=["2026-01-05"], history=history)))
            got = server.get_one(conn, "t-1")
            self.assertEqual(got["views"], ["2026-01-05"])
            self.assertEqual([h["status"] for h in got["history"]], ["applied", "review"])
            conn.execute("DELETE FROM applications WHERE id = 't-1'")
            self.assertEqual(conn.execute("SELECT count(*) FROM profile_views WHERE application_id = 't-1'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM status_history WHERE application_id = 't-1'").fetchone()[0], 0)

    def test_connections_are_closed(self):
        with temp_db(), warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with server.db() as conn:
                server.list_all(conn)
            gc.collect()
        self.assertFalse([w for w in caught if issubclass(w.category, ResourceWarning)])

    def test_migrates_v1_database(self):
        with temp_db(seed=False) as path:
            conn = sqlite3.connect(path)
            conn.executescript(V1_SCHEMA)
            conn.executemany(
                "INSERT INTO applications (id, company, role, location, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [v1_row("a", "Penang (Remote)"), v1_row("b", "Kuala Lumpur (Hybrid)", "interview"),
                 v1_row("c", "Singapore", "closed"), v1_row("d", "远程")],
            )
            conn.execute("INSERT INTO status_history (application_id, status, changed_on) VALUES ('b', 'interview', '2026-01-03')")
            conn.commit()
            conn.close()

            server.init_db()
            server.init_db()  # 第二次启动不能再动数据

            with server.db() as conn:
                apps = {a["id"]: a for a in server.list_all(conn)}
                self.assertEqual(set(apps), {"a", "b", "c", "d"}, "迁移不能丢记录，也不能给旧库加示例")
                self.assertEqual({k: a["workMode"] for k, a in apps.items()},
                                 {"a": "remote", "b": "hybrid", "c": "onsite", "d": "remote"})
                self.assertEqual({a["jobType"] for a in apps.values()}, {"fulltime"}, "旧记录都算全职")
                self.assertEqual(apps["b"]["status"], "interview")
                # 面试中却没有投递日期：按状态记录补回，并补上「已投递」
                self.assertEqual(apps["b"]["appliedAt"], "2026-01-03")
                self.assertEqual(apps["b"]["history"],
                                 [{"status": "applied", "at": "2026-01-03"}, {"status": "interview", "at": "2026-01-03"}])
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                # 新状态可以写进去，状态记录的外键仍然指向 applications
                server.upsert(conn, server.clean(record(id="a", status="review", views=["2026-01-04"],
                                                        jobType="contract", contractMonths=6)))
                conn.execute("DELETE FROM applications WHERE id = 'b'")
                self.assertEqual(conn.execute("SELECT count(*) FROM status_history WHERE application_id = 'b'").fetchone()[0], 0)
                row = conn.execute("SELECT 状态, 工作方式, 工作类型, 合同月数, 被查看次数 FROM v_applications WHERE id = 'a'").fetchone()
                self.assertEqual(tuple(row), ("Review", "On-site", "Contract", 6, 1))
                # 数据库本身也拦住不合法的值
                for sql in ("UPDATE applications SET job_type = 'gig' WHERE id = 'a'",
                            "UPDATE applications SET contract_months = 0 WHERE id = 'a'"):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(sql)

    def test_migrates_database_without_job_type(self):
        """有 work_mode、但还没有 job_type 的上一版数据库：补列后原来的数据不动，状态迁移也能接着跑。"""
        with temp_db(seed=False) as path:
            conn = sqlite3.connect(path)
            conn.executescript(V1_SCHEMA)
            conn.execute(f"ALTER TABLE applications ADD COLUMN {server.WORK_MODE_COLUMN}")
            conn.execute(
                "INSERT INTO applications (id, company, role, location, status, created_at, updated_at, work_mode) "
                "VALUES ('a', 'Co', 'Dev', 'KL', 'offer', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', 'hybrid')"
            )
            conn.commit()
            conn.close()

            server.init_db()
            server.init_db()

            with server.db() as conn:
                cols = [r["name"] for r in conn.execute("PRAGMA table_info(applications)")][-3:]
                self.assertEqual(cols, ["work_mode", "job_type", "contract_months"])
                a = server.get_one(conn, "a")
                self.assertEqual((a["status"], a["workMode"], a["jobType"], a["contractMonths"]),
                                 ("offer", "hybrid", "fulltime", None))


class RepairTest(unittest.TestCase):
    """旧版页面拖动卡片时清空了投递日期、状态记录对不上投递日期，启动时自动修好。"""

    def apps(self) -> dict:
        with server.db() as conn:
            return {a["id"]: a for a in server.list_all(conn)}

    def test_repairs_and_is_idempotent(self):
        with temp_db():
            with server.db() as conn:
                def add(rid, status, applied, hist, created="2026-03-01T09:00:00.000Z"):
                    server.upsert(conn, server.clean(record(
                        id=rid, status=status, appliedAt=applied, createdAt=created,
                        history=[{"status": s, "at": d} for s, d in hist])))
                # 拖到面试 → 投递日期被清空
                add("cleared", "interview", "", [("applied", "2026-03-02"), ("review", "2026-03-04"), ("interview", "2026-03-06")])
                # 只经过 Review 的也能补
                add("review-only", "rejected", "", [("review", "2026-03-05"), ("rejected", "2026-03-07")])
                # 新增时补录以前投的：状态记录是录入当天
                add("backdated", "applied", "2026-02-20", [("applied", "2026-03-01")])
                # 直接以「未通过」新增的：没有「已投递」记录
                add("no-applied", "rejected", "2026-02-25", [("rejected", "2026-03-01")])
                # 没线索的就用创建日期
                add("no-clue", "assess", "", [], created="2026-03-03T09:00:00.000Z")
                # 这些不该动
                add("wish", "wish", "", [("wish", "2026-03-01")])
                add("closed-unsent", "closed", "", [("closed", "2026-03-01")])
                add("fine", "review", "2026-03-01", [("applied", "2026-03-01"), ("review", "2026-03-02")])
                # 改了会打乱顺序的不动：想投在投递日期之后
                add("odd-order", "applied", "2026-02-01", [("wish", "2026-02-10"), ("applied", "2026-02-15")])
            before = self.apps()
            server.init_db()
            a = self.apps()
            hist = {k: [(h["status"], h["at"]) for h in v["history"]] for k, v in a.items()}
            self.assertEqual(a["cleared"]["appliedAt"], "2026-03-02")
            self.assertEqual(hist["cleared"], [("applied", "2026-03-02"), ("review", "2026-03-04"), ("interview", "2026-03-06")])
            self.assertEqual(a["review-only"]["appliedAt"], "2026-03-05")
            self.assertEqual(hist["review-only"], [("applied", "2026-03-05"), ("review", "2026-03-05"), ("rejected", "2026-03-07")])
            self.assertEqual(hist["backdated"], [("applied", "2026-02-20")])
            self.assertEqual(hist["no-applied"], [("applied", "2026-02-25"), ("rejected", "2026-03-01")])
            self.assertEqual(a["no-clue"]["appliedAt"], "2026-03-03")
            for rid in ("wish", "closed-unsent", "fine", "odd-order"):
                self.assertEqual(a[rid], before[rid], rid)
            # 更新时间不动（不然导入备份时会被当成更新过）
            self.assertEqual({k: v["updatedAt"] for k, v in a.items()}, {k: v["updatedAt"] for k, v in before.items()})
            with server.db() as conn:
                self.assertEqual(server.repair_applied_dates(conn), 0)


class ApiTest(unittest.TestCase):
    def setUp(self):
        self._db = temp_db()
        self._db.__enter__()
        self._srv = running_server()
        self.port = self._srv.__enter__()

    def tearDown(self):
        self._srv.__exit__(None, None, None)
        self._db.__exit__(None, None, None)

    def test_page_and_info(self):
        status, body = call(self.port, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("求职投递看板", body)
        status, info = call(self.port, "GET", "/api/info")
        self.assertEqual((status, info["app"]), (200, "job-tracker"))

    def test_page_assets(self):
        """React 构建出来的脚本和样式从 static/assets/ 提供；只认这个目录里的文件名，别的一律 404。"""
        _, page = call(self.port, "GET", "/")
        for path, ctype in (("/assets/app.js", "text/javascript"), ("/assets/index.css", "text/css")):
            with self.subTest(path=path):
                self.assertIn(f'"{path}"', page)
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
                try:
                    conn.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
                    res = conn.getresponse()
                    body = res.read()
                    self.assertEqual(res.status, 200)
                    self.assertTrue(res.getheader("Content-Type").startswith(ctype))
                    self.assertEqual(res.getheader("Cache-Control"), "no-store")
                    self.assertEqual(body, (server.STATIC / path.lstrip("/")).read_bytes())
                finally:
                    conn.close()
        for path in ("/assets/../server.py", "/assets/%2e%2e/server.py", "/assets/.hidden.js", "/assets/nope.js",
                     "/assets/app.txt", "/static/index.html", "/server.py", "/web/src/main.tsx"):
            with self.subTest(path=path):
                self.assertEqual(call(self.port, "GET", path)[0], 404)

    def test_crud(self):
        status, saved = call(self.port, "PUT", "/api/applications/t-1", record(workMode="hybrid", views=["2026-01-03"]))
        self.assertEqual(status, 200)
        self.assertEqual((saved["workMode"], saved["views"]), ("hybrid", ["2026-01-03"]))
        status, apps = call(self.port, "GET", "/api/applications")
        self.assertEqual(sorted(a["id"] for a in apps), sorted(["t-1", server.SEED["id"]]))
        status, _ = call(self.port, "DELETE", "/api/applications/t-1")
        self.assertEqual(status, 200)
        status, apps = call(self.port, "GET", "/api/applications")
        self.assertEqual([a["id"] for a in apps], [server.SEED["id"]])

    def test_contract_round_trip(self):
        status, saved = call(self.port, "PUT", "/api/applications/t-1", record(jobType="contract", contractMonths="9"))
        self.assertEqual((status, saved["jobType"], saved["contractMonths"]), (200, "contract", 9))
        # 改回全职：月数清掉
        edit = record(jobType="fulltime", contractMonths=9, baseUpdatedAt=saved["updatedAt"])
        status, saved = call(self.port, "PUT", "/api/applications/t-1", edit)
        self.assertEqual((status, saved["jobType"], saved["contractMonths"]), (200, "fulltime", None))
        status, body = call(self.port, "PUT", "/api/applications/t-2", record(jobType="contract", contractMonths=200))
        self.assertEqual(status, 400)
        self.assertIn("合同月数", body["error"])

    def test_errors_follow_page_language(self):
        status, body = call(self.port, "PUT", "/api/applications/t-1", record(jobType="contract", contractMonths=0),
                            headers={"X-Job-Tracker-Lang": "en"})
        self.assertEqual((status, body["code"]), (400, "bad_months"))
        self.assertEqual(body["error"], "Contract length must be a whole number of months from 1 to 120.")
        status, body = call(self.port, "GET", "/nope", headers={"X-Job-Tracker-Lang": "en"})
        self.assertEqual((status, body["code"], body["error"]), (404, "not_found", "Not found."))
        # 没说语言、或者是不认识的语言：中文
        for lang in (None, "fr"):
            with self.subTest(lang=lang):
                _, body = call(self.port, "GET", "/nope", headers={"X-Job-Tracker-Lang": lang})
                self.assertEqual(body["error"], "找不到这个地址。")

    def test_every_message_has_both_languages(self):
        for code, pair in server.MESSAGES.items():
            with self.subTest(code=code):
                self.assertEqual(len(pair), 2)
                self.assertTrue(all(pair), "中英文都要有")
                self.assertEqual(server.message(code, "zh", max=1), pair[0].format(max=1))

    def test_url_id_wins_over_body_id(self):
        status, saved = call(self.port, "PUT", "/api/applications/from-url", record(id="from-body"))
        self.assertEqual((status, saved["id"]), (200, "from-url"))

    def test_invalid_record_is_400(self):
        status, body = call(self.port, "PUT", "/api/applications/t-1", record(status="ghosted"))
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_bad_bodies_get_json_errors(self):
        cases = [
            ({"Content-Length": "abc"}, b"{}", 400),
            ({"Content-Length": "-1"}, b"", 400),
            (None, b"{not json", 400),
            (None, b"\xff\xfe", 400),
            (None, b"[1, 2]", 400),
            (None, b'{"id": "t-1", "company": "A", "role": "B", "status": "applied", "createdAt": "x", '
                   b'"history": 5, "baseUpdatedAt": null}', 400),
            (None, b'{"id": "t-1", "company": "A", "role": "B", "status": "applied", "createdAt": "x", "baseUpdatedAt": 5}', 400),
        ]
        for headers, raw, want in cases:
            with self.subTest(raw=raw, headers=headers):
                status, body = call(self.port, "PUT", "/api/applications/t-1", headers=headers, raw=raw)
                self.assertEqual(status, want)
                self.assertIsInstance(body, dict)

    def test_rejects_other_hosts_and_missing_header(self):
        status, _ = call(self.port, "GET", "/api/applications", headers={"Host": "evil.example:80"})
        self.assertEqual(status, 403)
        status, _ = call(self.port, "PUT", "/api/applications/t-1", record(), headers={"X-Job-Tracker": None})
        self.assertEqual(status, 403)
        status, _ = call(self.port, "DELETE", f"/api/applications/{server.SEED['id']}", headers={"X-Job-Tracker": None})
        self.assertEqual(status, 403)

    def test_unknown_paths_are_404(self):
        for method, path in (("GET", "/nope"), ("PUT", "/api/applications/"), ("POST", "/api/nope"), ("PUT", "/api/applications/bad%20id")):
            with self.subTest(path=path):
                status, _ = call(self.port, method, path, record())
                self.assertEqual(status, 404)

    def put(self, rid: str, **over):
        return call(self.port, "PUT", f"/api/applications/{rid}", record(id=rid, **over))

    def test_page_without_version_is_told_to_reload(self):
        rec = record()
        del rec["baseUpdatedAt"]
        status, body = call(self.port, "PUT", "/api/applications/t-1", rec)
        self.assertEqual(status, 428)
        self.assertIn("刷新", body["error"])

    def test_new_application_only_wish_or_applied(self):
        for st in ("review", "assess", "interview", "offer", "rejected", "filled", "closed"):
            with self.subTest(status=st):
                status, body = self.put("t-" + st, status=st)
                self.assertEqual(status, 400)
                self.assertIn("想投", body["error"])
        self.assertEqual(self.put("t-wish", status="wish", appliedAt="")[0], 200)
        self.assertEqual(self.put("t-applied", status="applied")[0], 200)

    def test_create_does_not_overwrite_existing(self):
        _, first = self.put("t-1", notes="first")
        status, body = self.put("t-1", notes="second")
        self.assertEqual(status, 409)
        self.assertEqual(body["current"]["notes"], "first")

    def test_stale_edit_is_rejected_not_overwritten(self):
        """两个标签页打开同一条：A 先保存，B 用旧版本保存会被拒，并拿到 A 的版本。"""
        _, v1 = self.put("t-1")
        status, v2 = self.put("t-1", notes="tab A", baseUpdatedAt=v1["updatedAt"])
        self.assertEqual(status, 200)
        self.assertGreater(v2["updatedAt"], v1["updatedAt"])
        status, body = self.put("t-1", notes="tab B", baseUpdatedAt=v1["updatedAt"])
        self.assertEqual(status, 409)
        self.assertEqual(body["current"], v2)
        _, apps = call(self.port, "GET", "/api/applications")
        self.assertEqual(next(a for a in apps if a["id"] == "t-1")["notes"], "tab A")
        # 拿最新版本再存就可以
        status, v3 = self.put("t-1", notes="tab B", baseUpdatedAt=v2["updatedAt"])
        self.assertEqual((status, v3["notes"]), (200, "tab B"))

    def test_edit_of_deleted_record_is_409_without_current(self):
        _, v1 = self.put("t-1")
        call(self.port, "DELETE", "/api/applications/t-1")
        status, body = self.put("t-1", baseUpdatedAt=v1["updatedAt"])
        self.assertEqual(status, 409)
        self.assertIsNone(body["current"])
        _, apps = call(self.port, "GET", "/api/applications")
        self.assertNotIn("t-1", [a["id"] for a in apps])

    def test_server_owns_versions_and_created_at(self):
        _, v1 = self.put("t-1", updatedAt="2099-01-01T00:00:00.000Z")
        self.assertLess(v1["updatedAt"], "2099")
        _, v2 = self.put("t-1", createdAt="2000-01-01T00:00:00.000Z", updatedAt="2000-01-01T00:00:00.000Z", baseUpdatedAt=v1["updatedAt"])
        self.assertEqual(v2["createdAt"], v1["createdAt"])
        self.assertGreater(v2["updatedAt"], v1["updatedAt"])

    def test_next_version_always_moves_forward(self):
        future = "2999-01-01T00:00:00.999Z"
        self.assertEqual(server.next_version(future), "2999-01-01T00:00:01.000Z")
        self.assertGreater(server.next_version("garbage"), "garbage")

    def test_applied_date_is_never_cleared(self):
        _, v = self.put("t-1", appliedAt="2026-01-02")
        for st in ("review", "assess", "interview", "offer", "rejected", "filled", "closed", "wish", "applied"):
            with self.subTest(status=st):
                # 旧版页面切状态时会发空的投递日期
                status, v = self.put("t-1", status=st, appliedAt="", baseUpdatedAt=v["updatedAt"])
                self.assertEqual((status, v["status"], v["appliedAt"]), (200, st, "2026-01-02"))
        # 手动改成别的日期是可以的
        _, v = self.put("t-1", appliedAt="2026-01-01", baseUpdatedAt=v["updatedAt"])
        self.assertEqual(v["appliedAt"], "2026-01-01")

    def test_import_merges_by_updated_at(self):
        call(self.port, "PUT", "/api/applications/t-1", record(updatedAt="2026-02-01T00:00:00Z", notes="current"))
        backup = {"applications": [
            record(id="t-1", updatedAt="2026-01-15T00:00:00Z", notes="older"),   # 比库里旧 → 跳过
            record(id="t-2", company="New Co"),                                  # 新的 → 新增
            {**record(id=server.SEED["id"]), "updatedAt": "2027-01-01T00:00:00Z"},  # 更新 → 覆盖
            {"id": "broken"},                                                    # 不合法 → 跳过
        ]}
        status, res = call(self.port, "POST", "/api/import", backup)
        self.assertEqual(status, 200)
        self.assertEqual(res, {"added": 1, "updated": 1, "unchanged": 0, "skipped": 2})
        _, apps = call(self.port, "GET", "/api/applications")
        notes = {a["id"]: a["notes"] for a in apps}
        self.assertEqual(notes["t-1"], "current")
        self.assertIn("t-2", notes)

    def test_reimporting_a_fresh_backup_changes_nothing(self):
        _, apps = call(self.port, "GET", "/api/applications")
        status, res = call(self.port, "POST", "/api/import", {"applications": apps})
        self.assertEqual(status, 200)
        self.assertEqual(res, {"added": 0, "updated": 0, "unchanged": len(apps), "skipped": 0})

    def test_import_rejects_non_backup(self):
        for body in ({"foo": 1}, "text", 5):
            with self.subTest(body=body):
                status, _ = call(self.port, "POST", "/api/import", body)
                self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()


class JobClosedStatusTest(unittest.TestCase):
    def test_database_without_job_closed_status_is_migrated(self):
        """上一版的库 status CHECK 里没有 filled：启动时重建表，数据不丢，之后能存「招聘已关闭」。"""
        with temp_db(seed=False) as path:
            old_table = server.APPLICATIONS_TABLE.replace("'filled', ", "")
            self.assertNotIn("filled", old_table)
            conn = sqlite3.connect(path)
            conn.executescript(old_table)
            conn.execute(
                "INSERT INTO applications (id, company, role, applied_at, status, created_at, updated_at) "
                "VALUES ('x', 'Old Co', 'Dev', '2026-02-01', 'applied', '2026-02-01T00:00:00Z', '2026-02-01T00:00:00Z')"
            )
            conn.commit()
            conn.close()
            server.init_db()
            with server.db() as c:
                c.execute("UPDATE applications SET status = 'filled' WHERE id = 'x'")
                row = c.execute("SELECT company, status, applied_at FROM applications WHERE id = 'x'").fetchone()
                self.assertEqual(tuple(row), ("Old Co", "filled", "2026-02-01"))
                self.assertEqual(c.execute("SELECT 状态 FROM v_applications WHERE id = 'x'").fetchone()[0], "招聘已关闭")

    def test_repair_does_not_invent_applied_date_for_closed_job(self):
        with temp_db() as path:
            conn = sqlite3.connect(path)
            conn.execute(
                "INSERT INTO applications (id, company, role, status, created_at, updated_at) "
                "VALUES ('f', 'Gone Co', 'Dev', 'filled', '2026-02-01T00:00:00Z', '2026-02-01T00:00:00Z')"
            )
            conn.commit()
            conn.close()
            with server.db() as c:
                server.repair_applied_dates(c)
                self.assertEqual(c.execute("SELECT applied_at FROM applications WHERE id = 'f'").fetchone()[0], "")


JSONLD_PAGE = """<html><head><title>Careers</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [
  {"@type": "Organization", "name": "Not this"},
  {"@type": ["JobPosting"], "title": "Senior Frontend Engineer &amp; Lead",
   "hiringOrganization": {"@type": "Organization", "name": "Acme Pte. Ltd."},
   "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Singapore", "addressRegion": "Singapore", "addressCountry": "SG"}}],
   "employmentType": ["CONTRACTOR"],
   "baseSalary": {"@type": "MonetaryAmount", "currency": "SGD",
                  "value": {"@type": "QuantitativeValue", "minValue": 6000, "maxValue": "8,500", "unitText": "MONTH"}}}
]}</script></head><body></body></html>"""

LINKEDIN_PAGE = """<html><head>
<meta property="og:title" content="Web Developer at StarHub — Singapore, Singapore | LinkedIn Jobs"></head><body>
<h1 class="top-card-layout__title font-sans">Web Developer</h1>
<a class="topcard__org-name-link topcard__flavor--black-link" href="#">
  StarHub
</a>
<span class="topcard__flavor topcard__flavor--bullet">
  Singapore, Singapore
</span>
<ul><li><h3 class="description__job-criteria-subheader">Employment type</h3>
<span class="description__job-criteria-text">Contract</span></li></ul>
<span class="main-job-card__salary-info">SGD 3,000.00 - SGD 4,500.00</span>
</body></html>"""


class JobInfoTest(unittest.TestCase):
    def test_reads_schema_org_job_posting(self):
        fields, source = jobinfo.parse("https://careers.acme.com/jobs/1", JSONLD_PAGE)
        self.assertEqual(source, "jsonld")
        self.assertEqual(fields, {
            "company": "Acme Pte. Ltd.", "role": "Senior Frontend Engineer & Lead", "location": "Singapore",
            "jobType": "contract", "salary": "SGD 6,000–8,500 / 月",
        })
        self.assertEqual(jobinfo.parse("https://x.com", JSONLD_PAGE, "en")[0]["salary"], "SGD 6,000–8,500 / month")

    def test_remote_posting(self):
        page = JSONLD_PAGE.replace('"employmentType"', '"jobLocationType": "TELECOMMUTE", "employmentType"')
        self.assertEqual(jobinfo.parse("https://x.com", page)[0]["workMode"], "remote")

    def test_reads_linkedin_top_card_not_similar_jobs(self):
        fields, source = jobinfo.parse("https://www.linkedin.com/jobs/view/1/", LINKEDIN_PAGE)
        self.assertEqual(source, "linkedin")
        self.assertEqual(fields, {"company": "StarHub", "role": "Web Developer", "location": "Singapore", "jobType": "contract"})

    def test_falls_back_to_page_title(self):
        page = '<title>Data Analyst at Foo Bank - Kuala Lumpur | Some Board</title>'
        self.assertEqual(jobinfo.parse("https://board.example/1", page),
                         ({"role": "Data Analyst", "company": "Foo Bank", "location": "Kuala Lumpur"}, "meta"))
        self.assertEqual(jobinfo.parse("https://x.example", "<p>nothing</p>"), ({}, "none"))

    def test_channel_from_url(self):
        self.assertEqual(jobinfo.channel_of("https://my.jobstreet.com/job/96234044?ref=applied"), "JobStreet")
        self.assertEqual(jobinfo.channel_of("https://sg.linkedin.com/jobs/view/1"), "LinkedIn")
        self.assertEqual(jobinfo.channel_of("https://www.mycareersfuture.gov.sg/job/x"), "MyCareersFuture")
        self.assertEqual(jobinfo.channel_of("https://careers.acme.com/"), "")

    def test_job_info_adds_channel_and_keeps_it_when_blocked(self):
        info = jobinfo.job_info("www.linkedin.com/jobs/view/1/", fetcher=lambda u: (u, LINKEDIN_PAGE))
        self.assertEqual((info["url"], info["channel"]), ("https://www.linkedin.com/jobs/view/1/", "LinkedIn"))
        self.assertEqual(info["fields"]["channel"], "LinkedIn")

        def blocked(url):
            raise jobinfo.JobInfoError("blocked")
        with self.assertRaises(jobinfo.JobInfoError) as e:
            jobinfo.job_info("https://my.jobstreet.com/job/1", fetcher=blocked)
        self.assertEqual((e.exception.code, e.exception.channel), ("blocked", "JobStreet"))

    def test_http_errors_map_to_messages(self):
        import urllib.error
        import urllib.request
        real = urllib.request.OpenerDirector.open
        for status, code in ((403, "blocked"), (503, "blocked"), (429, "busy"), (999, "busy"), (404, "fetch_failed")):
            def fake(self_, req, *a, status=status, **k):
                raise urllib.error.HTTPError(req.full_url, status, "x", {}, None)
            urllib.request.OpenerDirector.open = fake
            try:
                with self.subTest(status=status), self.assertRaises(jobinfo.JobInfoError) as e:
                    jobinfo.fetch("https://93.184.215.14/job")   # 写死公网 IP，不查 DNS
                self.assertEqual(e.exception.code, code)
            finally:
                urllib.request.OpenerDirector.open = real

    def test_only_public_web_addresses(self):
        """不能借这个接口访问本机或局域网的服务，也不能读本地文件。"""
        def no_request(url):
            raise AssertionError("不应该发请求")
        for url in ("", "   ", "file:///etc/passwd", "ftp://example.com/x", "javascript:alert(1)", "localhost:22",
                    "http://localhost/", "https://" + "a" * 3000 + ".com"):
            with self.subTest(url=url):
                with self.assertRaises(jobinfo.JobInfoError) as e:
                    jobinfo.job_info(url, fetcher=no_request)
                self.assertEqual(e.exception.code, "bad_url")
        # 地址是本机 / 局域网的，在发请求之前就拒绝（IP 直接写在网址里，不用查 DNS）
        for url in ("http://127.0.0.1:8765/api/info", "http://[::1]/", "http://10.0.0.5/", "http://192.168.1.1/",
                    "http://169.254.169.254/latest/meta-data/", "http://0.0.0.0/"):
            with self.subTest(url=url):
                with self.assertRaises(jobinfo.JobInfoError) as e:
                    jobinfo.fetch(jobinfo.normalize_url(url))
                self.assertEqual(e.exception.code, "bad_url")


class JobInfoApiTest(unittest.TestCase):
    def setUp(self):
        self._db = temp_db()
        self._db.__enter__()
        self._srv = running_server()
        self.port = self._srv.__enter__()
        self._fetch = jobinfo.fetch

    def tearDown(self):
        jobinfo.fetch = self._fetch
        self._srv.__exit__(None, None, None)
        self._db.__exit__(None, None, None)

    def test_endpoint(self):
        jobinfo.fetch = lambda u: (u, JSONLD_PAGE)
        status, body = call(self.port, "POST", "/api/job-info", {"url": "https://careers.acme.com/1"},
                            headers={"X-Job-Tracker-Lang": "en"})
        self.assertEqual(status, 200)
        self.assertEqual(body["source"], "jsonld")
        self.assertEqual(body["fields"]["company"], "Acme Pte. Ltd.")
        self.assertEqual(body["fields"]["salary"], "SGD 6,000–8,500 / month")

    def test_errors(self):
        status, body = call(self.port, "POST", "/api/job-info", {"url": "file:///etc/passwd"})
        self.assertEqual((status, body["code"]), (400, "bad_url"))
        status, body = call(self.port, "POST", "/api/job-info", {"url": "http://127.0.0.1/"}, headers={"X-Job-Tracker-Lang": "en"})
        self.assertEqual((status, body["code"]), (400, "bad_url"))
        self.assertIn("http", body["error"])
        # 和别的写接口一样，要本机 Host 和校验头
        self.assertEqual(call(self.port, "POST", "/api/job-info", {"url": "https://x.com"}, headers={"X-Job-Tracker": None})[0], 403)
