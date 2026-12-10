"""실행기(launcher.py) 테스트 — 콘솔 없는 실행, 상태 창 페이지, 서버 종료/시작프로그램.

핵심 약속:
  * 실행기가 서버를 띄우고, /status.html(상태 창)이 열린다.
  * 상태 창을 닫는 것(X)만으로는 서버가 꺼지지 않는다 → 종료는 /api/shutdown 으로만.
  * 오류는 data\\server.log 에 남는다.

실행: python3 tests/test_launcher.py
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
LAUNCHER = os.path.join(DESKTOP, "launcher.py")
sys.path.insert(0, DESKTOP)

import launcher        # noqa: E402
import server          # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_health(base: str, timeout: float = 20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


class LauncherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_launch_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        cls.proc = subprocess.Popen(
            [sys.executable, LAUNCHER, "--port", str(cls.port), "--data", cls.data,
             "--docs", os.path.join(ROOT, "docs"), "--host", "127.0.0.1",
             "--no-status-window", "--console"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        if not wait_health(cls.base):
            out = b""
            try:
                cls.proc.kill()
                out = cls.proc.communicate(timeout=5)[0]
            except Exception:
                pass
            raise RuntimeError("실행기가 서버를 띄우지 못했습니다: " + out.decode("utf-8", "replace")[-800:])

    @classmethod
    def tearDownClass(cls):
        if cls.proc.poll() is None:
            cls.proc.kill()
        try:
            cls.proc.communicate(timeout=5)
        except Exception:
            pass
        shutil.rmtree(cls.data, ignore_errors=True)

    # ------------------------------------------------------------ 기본 동작
    def test_01_status_page(self):
        with urllib.request.urlopen(self.base + "/status.html", timeout=5) as r:
            self.assertEqual(r.status, 200)
            html = r.read().decode("utf-8")
        self.assertIn("서버 상태", html)
        self.assertIn("닫아도 서버는 계속 실행", html)
        self.assertIn("서버 종료", html)
        self.assertIn("/api/shutdown", html)

    def test_02_health_and_status(self):
        with urllib.request.urlopen(self.base + "/api/health", timeout=5) as r:
            health = json.loads(r.read().decode("utf-8"))
        self.assertEqual(health["app"], "NewsDesk")
        self.assertEqual(health["version"], "1.2.0")
        with urllib.request.urlopen(self.base + "/api/status", timeout=5) as r:
            status = json.loads(r.read().decode("utf-8"))
        self.assertIn("local_url", status["server"]["lan"])
        for key in ("articles", "cuesheets", "notices", "users"):
            self.assertIn(key, status["stats"])

    def test_03_already_running_detected(self):
        # 두 번째 실행은 새 서버를 만들지 않고 "이미 실행 중"으로 판단해야 한다
        self.assertTrue(launcher.server_alive(self.port))
        self.assertEqual(launcher.find_running(self.port), self.port)
        self.assertIsNone(launcher.find_running(free_port()))

    def test_04_log_and_paths(self):
        log_path = launcher.setup_log(self.data)
        import io
        saved = sys.stdout
        try:
            print("[test] 로그 확인", flush=True)
        finally:
            sys.stdout = saved
        self.assertTrue(os.path.exists(log_path))
        self.assertTrue(log_path.endswith("server.log"))
        self.assertTrue(launcher.default_docs_dir().endswith("docs"))
        self.assertEqual(os.path.basename(launcher.default_data_dir()), "data")

    def test_05_local_ip_guard(self):
        self.assertTrue(server.is_local_ip("127.0.0.1"))
        self.assertTrue(server.is_local_ip("::1"))
        self.assertTrue(server.is_local_ip("::ffff:127.0.0.1"))
        self.assertFalse(server.is_local_ip("192.168.0.12"))

    def test_06_startup_state(self):
        state = server.startup_state()
        self.assertIn("supported", state)
        if os.name != "nt":
            self.assertFalse(state["supported"])
            with self.assertRaises(server.ApiError):
                server.set_startup(True)

    def test_07_open_status_window_fallback(self):
        # 브라우저를 찾지 못하면 기본 브라우저로 열린다(열기 시도 결과를 돌려준다)
        opened = []
        original = launcher.webbrowser.open
        launcher.webbrowser.open = lambda url, *a, **k: opened.append(url) or True
        try:
            self.assertTrue(launcher.open_status_window("http://127.0.0.1:1/status.html"))
        finally:
            launcher.webbrowser.open = original
        self.assertEqual(opened, ["http://127.0.0.1:1/status.html"])

    def test_99_shutdown_stops_server(self):
        """/api/shutdown 은 서버를 정상 종료한다(창 닫기와 다르다)."""
        req = urllib.request.Request(self.base + "/api/shutdown", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            body = json.loads(r.read().decode("utf-8"))
        self.assertTrue(body["ok"])
        for _ in range(60):
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        self.assertIsNotNone(self.proc.poll(), "종료 요청 뒤에도 실행기가 살아 있습니다")
        self.assertEqual(self.proc.poll(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
