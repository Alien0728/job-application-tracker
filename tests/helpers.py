"""测试共用：把 server.py 指到临时数据库，并在后台线程里起一个服务。"""
from __future__ import annotations

import http.client
import json
import shutil
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


@contextmanager
def temp_db(seed: bool = True):
    """临时数据库。seed=False 时只给路径，不初始化。"""
    tmp = Path(tempfile.mkdtemp(prefix="job-tracker-test-"))
    old = server.DB_PATH
    server.DB_PATH = tmp / "test.db"
    try:
        if seed:
            server.init_db()
        yield server.DB_PATH
    finally:
        server.DB_PATH = old
        # 连接都关掉了才删得掉（Windows 上尤其如此），删不掉说明有连接泄漏
        shutil.rmtree(tmp)


@contextmanager
def running_server():
    """在随机端口起服务，返回端口号。"""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(5)


def call(port: int, method: str, path: str, body=None, headers=None, raw: bytes | None = None):
    """发一个请求，返回 (状态码, 解析后的 JSON 或原文)。默认带本机 Host 和写入校验头。"""
    h = {"Host": f"127.0.0.1:{port}", "X-Job-Tracker": "1", "Content-Type": "application/json"}
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=data, headers=h)
        res = conn.getresponse()
        text = res.read().decode("utf-8")
        try:
            return res.status, json.loads(text)
        except json.JSONDecodeError:
            return res.status, text
    finally:
        conn.close()


def record(**over) -> dict:
    """一条合法的投递记录，可以覆盖任意字段。"""
    rec = {
        "id": "t-1",
        "company": "Acme",
        "role": "Developer",
        "status": "applied",
        "appliedAt": "2026-01-02",
        "history": [{"status": "applied", "at": "2026-01-02"}],
        "views": [],
        "createdAt": "2026-01-02T00:00:00.000Z",
        "updatedAt": "2026-01-02T00:00:00.000Z",
        "baseUpdatedAt": None,   # 页面保存时带的版本号；None = 新增
    }
    rec.update(over)
    return rec
