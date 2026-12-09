"""server.py 的单元测试和接口测试。只用标准库：python3 -m unittest discover -s tests"""
from __future__ import annotations

import gc
import sqlite3
import unittest
import warnings

from helpers import call, record, running_server, server, temp_db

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
                self.assertEqual(apps["b"]["status"], "interview")
                self.assertEqual(apps["b"]["history"], [{"status": "interview", "at": "2026-01-03"}])
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                # 新状态可以写进去，状态记录的外键仍然指向 applications
                server.upsert(conn, server.clean(record(id="a", status="review", views=["2026-01-04"])))
                conn.execute("DELETE FROM applications WHERE id = 'b'")
                self.assertEqual(conn.execute("SELECT count(*) FROM status_history WHERE application_id = 'b'").fetchone()[0], 0)
                row = conn.execute("SELECT 状态, 工作方式, 被查看次数 FROM v_applications WHERE id = 'a'").fetchone()
                self.assertEqual(tuple(row), ("Review", "On-site", 1))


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
            (None, b'{"id": "t-1", "company": "A", "role": "B", "status": "applied", "createdAt": "x", "history": 5}', 400),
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
        self.assertEqual(res, {"added": 1, "updated": 1, "skipped": 2})
        _, apps = call(self.port, "GET", "/api/applications")
        notes = {a["id"]: a["notes"] for a in apps}
        self.assertEqual(notes["t-1"], "current")
        self.assertIn("t-2", notes)

    def test_import_rejects_non_backup(self):
        for body in ({"foo": 1}, "text", 5):
            with self.subTest(body=body):
                status, _ = call(self.port, "POST", "/api/import", body)
                self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
