"""실행기(launcher.py) 테스트 — 콘솔 없는 실행, 본 화면 전용 창, 서버 종료/시작프로그램.

핵심 약속(v1.2.2):
  * 실행기가 서버를 띄우고 **본 화면**(/)**을 전용 앱 창(--app)으로 연다(작은 상태 창 아님).
  * 이미 실행 중이면 중복 서버 없이 본 화면 창만 다시 연다.
  * 창을 닫는 것(X)만으로는 서버가 꺼지지 않는다 → 종료는 /api/shutdown 으로만.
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
import urllib.error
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
        env = dict(os.environ, PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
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
        self.assertEqual(health["version"], "2.2.4")
        with urllib.request.urlopen(self.base + "/api/status", timeout=5) as r:
            status = json.loads(r.read().decode("utf-8"))
        self.assertIn("local_url", status["server"]["lan"])
        for key in ("articles", "cuesheets", "notices", "users"):
            self.assertIn(key, status["stats"])
        # 실행기에서 열었으므로 이 PC 화면이고, 전용 창을 다시 열 수 있다
        self.assertTrue(status["local_client"])
        self.assertTrue(status["can_open_window"])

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

    # ------------------------------------------------------------ v1.2.1 본 화면 전용 창
    def test_08_app_window_command(self):
        """Edge/Chrome 를 주소창·탭 없는 앱 창(--app)으로 띄우는 명령줄."""
        args = launcher.app_window_command(
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            "http://127.0.0.1:8765/", screen=(1920, 1080))
        self.assertEqual(args[0], r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        self.assertIn("--app=http://127.0.0.1:8765/", args)
        self.assertNotIn("--app=http://127.0.0.1:8765/status.html", args)
        size = [a for a in args if a.startswith("--window-size=")]
        self.assertEqual(len(size), 1)
        width, height = (int(v) for v in size[0].split("=", 1)[1].split(","))
        self.assertGreaterEqual(width, 1024)
        self.assertGreaterEqual(height, 640)
        self.assertGreaterEqual(width, 1400)      # 큰 화면에서는 1440 근처의 큰 창

    def test_08b_local_url(self):
        """창을 열 주소 — 0.0.0.0 은 127.0.0.1, 특정 IP로 묶었으면 그 IP."""
        self.assertEqual(launcher.local_url("0.0.0.0", 8765), "http://127.0.0.1:8765/")
        self.assertEqual(launcher.local_url("127.0.0.1", 9000), "http://127.0.0.1:9000/")
        self.assertEqual(launcher.local_url("192.168.0.12", 8765), "http://192.168.0.12:8765/")
        self.assertEqual(launcher.local_url("", 8765), "http://127.0.0.1:8765/")

    def test_09_app_window_size_fits_screen(self):
        """화면이 작으면 화면 안에 들어오게 줄인다(작은 노트북 1366×768)."""
        width, height = launcher.app_window_size(screen=(1366, 768))
        self.assertLessEqual(width, 1366)
        self.assertLessEqual(height, 768)
        self.assertGreaterEqual(width, 1024)
        self.assertEqual(launcher.app_window_size(screen=(1920, 1080)), (1440, 900))
        if os.name != "nt":
            self.assertEqual(launcher.app_window_size(), launcher.APP_WINDOW_SIZE)

    def test_10_open_main_window_fallback(self):
        """본 화면(/)이 전용 창으로 열린다 — 브라우저가 없으면 기본 브라우저로."""
        opened = []
        original = launcher.webbrowser.open
        launcher.webbrowser.open = lambda url, *a, **k: opened.append(url) or True
        try:
            self.assertTrue(launcher.open_app_window("http://127.0.0.1:8765/"))
        finally:
            launcher.webbrowser.open = original
        self.assertEqual(opened, ["http://127.0.0.1:8765/"])

    def test_11_open_window_api(self):
        """/api/open-window 는 실행기에 연결된 창 열기를 부른다(이 PC에서만)."""
        req = urllib.request.Request(self.base + "/api/open-window", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json",
                                              "X-NewsDesk-Launcher": "newsdesk-desktop"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                body = json.loads(r.read().decode("utf-8"))
            self.assertTrue(body["ok"])
        except urllib.error.HTTPError as exc:
            # 헤드리스 환경이라 창을 못 띄워도 서버는 살아 있어야 한다(안내 메시지)
            self.assertEqual(exc.code, 500)
            self.assertEqual(json.loads(exc.read().decode("utf-8"))["error"], "open_failed")
        with urllib.request.urlopen(self.base + "/api/health", timeout=5) as r:
            self.assertEqual(json.loads(r.read().decode("utf-8"))["app"], "NewsDesk")

    def test_12_already_running_opens_main_screen(self):
        """이미 실행 중이면 중복 서버 없이 본 화면(/) 창만 다시 연다."""
        opened = []
        args = launcher.build_parser().parse_args(["--port", str(self.port), "--no-status-window"])
        args.no_window = False          # 창은 열도록(열기는 가로챈다)
        orig_find, orig_open = launcher.find_running, launcher.open_app_window
        launcher.find_running = lambda port, span=12, version=None: self.port
        launcher.open_app_window = lambda url, **kw: opened.append(url) or True
        try:
            rc = launcher.run(args)
        finally:
            launcher.find_running, launcher.open_app_window = orig_find, orig_open
        self.assertEqual(rc, 0)
        self.assertEqual(opened, [f"http://127.0.0.1:{self.port}/"])   # 상태 창이 아니라 본 화면

    def test_13_cold_scan_single_fast_pass(self):
        """닫힌 포트 12개 콜드 스캔 — 1초 미만, /api/health 는 열린 포트에만 호출."""
        # 연속 12개가 모두 닫힌 포트 구간을 찾는다
        base = None
        for cand in range(24000, 60000, 37):
            if all(not launcher.port_open(cand + i) for i in range(12)):
                base = cand
                break
        self.assertIsNotNone(base, "닫힌 포트 구간을 찾지 못했습니다")
        start = time.perf_counter()
        servers = launcher.scan_running_servers(base, 12)
        elapsed = time.perf_counter() - start
        self.assertEqual(servers, {})
        self.assertLess(elapsed, 1.0, f"콜드 스캔이 {elapsed:.2f}s 걸렸습니다")
        # Windows 처럼 닫힌 포트 health 호출이 1.2초씩 멈추는 상황을 흉내내도
        # 열린 포트가 없으면 health_info 는 한 번도 불리지 않는다(예전: 12 x 2 x 1.2 = 28.8초)
        calls = []
        orig = launcher.health_info

        def slow_health(port, timeout=1.2):
            calls.append(port)
            time.sleep(1.2)
            return None

        launcher.health_info = slow_health
        try:
            start = time.perf_counter()
            self.assertIsNone(launcher.find_running(base, 12, version="9.9.9"))
            self.assertIsNone(launcher.find_running(base, 12))
            elapsed2 = time.perf_counter() - start
        finally:
            launcher.health_info = orig
        self.assertEqual(calls, [])
        self.assertLess(elapsed2, 0.5, f"느린 환경 흉내에서도 {elapsed2:.2f}s")
        # 한 번 스캔한 결과를 recent_scan 이 그대로 재사용한다(run() 의 옛 버전 판정 — 두 번째 스캔 없음)
        self.assertEqual(launcher.recent_scan(base, 12), {})

    def test_14_scan_finds_open_server_with_version(self):
        """열린 포트의 /api/health 만 불러 버전까지 한 번에 판별한다."""
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"app": "NewsDesk", "version": "2.2.4"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        port = free_port()
        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            call = {"n": 0}
            orig = launcher.health_info

            def counting(port_, timeout=1.2):
                call["n"] += 1
                return orig(port_, timeout)

            launcher.health_info = counting
            try:
                servers = launcher.scan_running_servers(port, 3)
                self.assertIn(port, servers)
                self.assertEqual(servers[port]["version"], "2.2.4")
                self.assertEqual(call["n"], 1, "열린 포트 1개에만 health 를 불러야 한다")
                self.assertEqual(launcher.find_running(port, 3, version="2.2.4"), port)
                self.assertIsNone(launcher.find_running(port, 3, version="0.0.1"))
            finally:
                launcher.health_info = orig
        finally:
            srv.shutdown()
            srv.server_close()

    def test_99_shutdown_stops_server(self):
        """/api/shutdown 은 서버를 정상 종료한다(창 닫기와 다르다)."""
        req = urllib.request.Request(self.base + "/api/shutdown", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json",
                                              "X-NewsDesk-Launcher": "newsdesk-desktop"})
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
