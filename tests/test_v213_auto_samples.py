# -*- coding: utf-8 -*-
"""v2.2.2 — 예시 기사 50건 자동 채우기(1회성) · 상단 버튼 제거 · 옛 버전 서버 교체 기동 회귀 테스트.

확인 범위
  · 빈 DB 로 서버를 처음 기동하면 예시 기사 50건 + 오늘 모닝와이드 큐시트 10건 + CG 의뢰 7건이
    자동으로 들어가고 settings.sample_seeded_once 가 true 로 저장된다
  · 그 기사를 전부 삭제한 뒤 다시 기동해도 되살아나지 않는다(1회성)
  · 이미 기사가 있는 DB 로 열면 건드리지 않는다(기존 기사 보존, 이후 삭제해도 다시 안 채움)
  · docs/index.html: 상단 #demo-sample-seed · [data-sample="seed"] 제거, 캐시 버스팅 ?v=2.2.5
  · docs/sync.js: 정적·클라우드 로컬 엔진도 articles 0건 && !meta.sample_seeded_once 일 때만 1회 자동 채움
  · launcher.py: 포트에 옛 버전 서버가 떠 있으면 /api/shutdown 으로 내리고 새 버전으로 교체 기동
  · 버전 2.2.5 (Android versionCode 25)

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_v213_auto_samples.py -q
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
SERVER = os.path.join(DESKTOP, "server.py")
LAUNCHER = os.path.join(DESKTOP, "launcher.py")
sys.path.insert(0, DESKTOP)

import launcher  # noqa: E402
import server    # noqa: E402

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base, path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + urllib.parse.quote(path, safe="/?=&:%,."), data=data, method=method)
    req.add_header("Content-Type", "application/json")
    # v2.2.3 — 로컬 제어 API(/api/shutdown 등)는 실행기 헤더가 있어야 통과한다
    req.add_header("X-NewsDesk-Launcher", "newsdesk-desktop")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw or b"{}")


def start_server(data_dir, env_extra=None):
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
    env.pop("NEWSDESK_NO_SAMPLE_SEED", None)          # 기본 동작(자동 채우기 켬)으로 띄운다
    if env_extra:
        env.update(env_extra)
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data_dir, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    for _ in range(100):
        try:
            if call(base, "/api/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.15)
    return proc, base


def stop_server(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def login_admin(base, password="admin1234"):
    call(base, "/api/setup", "POST", {"password": password})
    return call(base, "/api/auth/login", "POST", {"mode": "admin", "password": password})[1]["token"]


class V213AutoSeedApiTest(unittest.TestCase):
    """서버 — 빈 DB 첫 기동 자동 50건, 지우고 재기동해도 되살아나지 않음, 기존 기사 보존."""

    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="nd_v213_api_")
        self.proc = None

    def tearDown(self):
        if self.proc is not None:
            stop_server(self.proc)
        shutil.rmtree(self.data, ignore_errors=True)

    def test_01_first_boot_auto_seeds_50_cue_cg_and_flag(self):
        self.proc, base = start_server(self.data)
        health = call(base, "/api/health")[1]
        self.assertEqual(health["version"], "2.2.5")
        adm = login_admin(base)
        arts = call(base, "/api/articles", token=adm)[1]["articles"]
        samples = [a for a in arts if a.get("is_sample")]
        self.assertEqual(len(arts), 50, "빈 DB 첫 기동 → 예시 기사 50건 자동")
        self.assertEqual(len(samples), 50)
        self.assertTrue(all(not a.get("is_demo") for a in samples))
        self.assertEqual({a["status"] for a in samples}, {"draft", "submitted", "approved"})
        # 오늘 모닝와이드(news1) 큐시트 10건
        sc = call(base, f"/api/cuesheets/{TODAY}/news1/script", token=adm)[1]["script"]
        self.assertEqual(len(sc["items"]), 10)
        for it in sc["items"]:
            self.assertTrue(it["title"] and it["anchor"] and it["body"])
            self.assertGreaterEqual(len(it["anchor"]), 150)
            self.assertGreaterEqual(len(it["body"]), 400)
        # CG 의뢰 7건
        cgs = call(base, "/api/cg-requests", token=adm)[1]
        self.assertEqual(cgs["counts"]["all"], 7)
        self.assertEqual({k: v for k, v in cgs["counts"].items() if k != "all"},
                         {"요청": 2, "작업중": 2, "완료": 2, "확인": 1})
        # 1회성 플래그 저장
        saved = json.load(open(os.path.join(self.data, "settings.json"), encoding="utf-8"))
        self.assertIs(saved.get("sample_seeded_once"), True)
        # 상단 예시 넣기 API 는 남아 있어도 두 번째 호출은 아무것도 더하지 않는다(멱등)
        st, r = call(base, "/api/demo/samples/seed", "POST", {}, adm)
        self.assertEqual(st, 200, r)
        self.assertEqual((r["added"], r["updated"], r["total"]), (0, 0, 50))

    def test_02_delete_all_then_restart_does_not_reseed(self):
        self.proc, base = start_server(self.data)
        adm = login_admin(base)
        arts = call(base, "/api/articles", token=adm)[1]["articles"]
        self.assertEqual(len(arts), 50)
        # 일반 삭제 버튼과 같은 DELETE 로 전부 지운다(예시 지우기 API 가 아니라 일반 삭제 경로)
        for a in arts:
            st, b = call(base, f"/api/articles/{a['id']}", "DELETE", None, adm)
            self.assertEqual(st, 200, (a["title"], b))
        left = call(base, "/api/articles", token=adm)[1]["articles"]
        self.assertGreaterEqual(len(left), 0)
        stop_server(self.proc)
        self.proc = None
        # 다시 기동 — 되살아나면 안 된다
        self.proc, base = start_server(self.data)
        adm = call(base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        arts2 = call(base, "/api/articles", token=adm)[1]["articles"]
        self.assertEqual(len(arts2), 0, "전부 삭제 후 재기동해도 예시 기사가 다시 생기지 않는다")
        left_cue = call(base, f"/api/cuesheets/{TODAY}/news1", token=adm)[1].get("cuesheet")
        self.assertEqual(len((left_cue or {}).get("items", [])), 0)

    def test_03_existing_articles_preserved_and_no_late_seed(self):
        # 이미 기사가 1건 있는 DB(옛 설치본) — 처음부터 덮어쓰지 않는다
        art_dir = os.path.join(self.data, "articles")
        os.makedirs(art_dir, exist_ok=True)
        doc = {"id": "existing_1", "title": "기존 실제 기사", "type": "리포트",
               "anchor": "기존 앵커", "body": "기존 본문", "keywords": ["기존"],
               "air_date": TODAY, "clip_id": "KEEP_01.mp4", "breaking": False,
               "duration_sec": 10, "duration_manual": False, "subtitles": [],
               "embargo_at": "", "memo": "", "outputs": {}, "status": "approved",
               "review_note": "", "author": "김기자", "author_id": "u1",
               "created_at": f"{TODAY}T09:00:00+09:00", "updated_at": f"{TODAY}T09:00:00+09:00", "rev": 1}
        with open(os.path.join(art_dir, "art_existing_1.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        self.proc, base = start_server(self.data)
        adm = login_admin(base)
        arts = call(base, "/api/articles", token=adm)[1]["articles"]
        self.assertEqual([a["id"] for a in arts], ["existing_1"], "기존 기사 보존 · 예시 자동 채우기 안 함")
        self.assertFalse(any(a.get("is_sample") for a in arts))
        saved = json.load(open(os.path.join(self.data, "settings.json"), encoding="utf-8"))
        self.assertIs(saved.get("sample_seeded_once"), True)
        # 이제 그 기사마저 지우고 재기동해도 뒤늦게 예시가 채워지지 않는다
        self.assertEqual(call(base, "/api/articles/existing_1", "DELETE", None, adm)[0], 200)
        stop_server(self.proc)
        self.proc = None
        self.proc, base = start_server(self.data)
        adm = call(base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        self.assertEqual(call(base, "/api/articles", token=adm)[1]["articles"], [])


class V213UiStaticCheckTest(unittest.TestCase):
    """상단 예시 기사 넣기 버튼 제거 · 설정 정리 · 캐시 버스팅 · 버전."""

    def test_01_header_button_removed_and_ui_clean(self):
        html = open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
        self.assertNotIn("demo-sample-seed", html, "상단 '#demo-sample-seed' 버튼 제거")
        self.assertNotIn('data-sample="seed"', html, "예시 기사 넣기 버튼 제거")
        self.assertNotIn("예시 기사 넣기", html)
        self.assertNotIn("sample-seed-btn", html)
        # 설정 맨 아래에 조용히 '예시 기사 지우기' + 건수만 남긴다
        self.assertEqual(html.count('data-sample="clear"'), 1)
        self.assertIn('id="panel-demo-samples"', html)
        self.assertLess(html.index('data-sample="clear"'), html.index('id="settings-reporter"'))
        self.assertGreater(html.index('id="panel-demo-samples"'), html.index('id="panel-icons"'))
        self.assertIn('id="sample-count"', html)
        # 드롭다운 메뉴에는 예시 관련 항목이 없다
        menu = html[html.index('id="demo-menu"'):html.index('</div>', html.index('id="demo-menu"'))]
        self.assertNotIn("data-sample", menu)
        # '시연'·'샘플' 딱지 없음
        self.assertNotIn("시연", html[html.index("<header"):html.index("</header>")])
        js = open(os.path.join(ROOT, "docs", "app.js"), encoding="utf-8").read()
        self.assertNotIn("demo-sample-seed", js)
        self.assertNotIn("runSampleSeed", js)
        css = open(os.path.join(ROOT, "docs", "styles_v2.css"), encoding="utf-8").read()
        self.assertNotIn(".sample-seed-btn", css)

    def test_02_cache_busting_version_2_1_3(self):
        html = open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
        for asset in ("styles_v2.css", "demo_samples.js", "sync.js", "app.js"):
            self.assertIn(f'{asset}?v=2.2.5', html, asset)
        self.assertEqual(server.VERSION, "2.2.5")
        appjs = open(os.path.join(ROOT, "docs", "app.js"), encoding="utf-8").read()
        self.assertNotIn("'2.1.2'", appjs)
        self.assertIn("'2.2.5'", appjs)
        sync = open(os.path.join(ROOT, "docs", "sync.js"), encoding="utf-8").read()
        self.assertNotIn("'2.1.2'", sync)
        self.assertIn("'2.2.5'", sync)
        for rel in ("build_pc.py", "build_setup.py"):
            src = open(os.path.join(DESKTOP, rel), encoding="utf-8").read()
            self.assertIn('default="2.2.5"', src, rel)
        apk = open(os.path.join(ROOT, "android", "build_apk.py"), encoding="utf-8").read()
        self.assertIn('ap.add_argument("--version", default="2.2.5")', apk)
        self.assertIn('ap.add_argument("--version-code", default="25")', apk)
        gradle = open(os.path.join(ROOT, "android", "app", "build.gradle.kts"), encoding="utf-8").read()
        self.assertIn('?: "2.2.5"', gradle)
        self.assertIn('?: "25"', gradle)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        self.assertIn("--version 2.2.5", readme)
        self.assertNotIn("--version 2.1.2", readme)

    def test_03_sync_js_local_engine_auto_seed_logic(self):
        sync = open(os.path.join(ROOT, "docs", "sync.js"), encoding="utf-8").read()
        self.assertIn("sample_seeded_once", sync)
        self.assertIn("function autoSeedSamplesOnce(d)", sync)
        self.assertIn("(d.articles || []).length === 0", sync)
        self.assertIn("autoSeedSamplesOnce(d)", sync)
        # 정적 데모 기본 시드는 기사 0건에서 시작(첫 로드에 자동 50건)
        self.assertIn("articles: [],", sync)
        self.assertIn("meta: { sample_seeded_once: false }", sync)


class _FakeOldHandler(BaseHTTPRequestHandler):
    version = "2.1.1"
    shutdown_hits = 0

    def log_message(self, *a):
        pass

    def _json(self, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/health"):
            self._json({"ok": True, "app": "NewsDesk", "version": self.version})
        else:
            self._json({"ok": True})

    def do_POST(self):
        if self.path.startswith("/api/shutdown"):
            type(self).shutdown_hits += 1
            self._json({"ok": True, "message": "서버를 종료합니다."})
            def _stop():
                self.server.shutdown()
                try:
                    self.server.server_close()
                except Exception:
                    pass
            threading.Thread(target=_stop, daemon=True).start()
        else:
            self._json({"ok": True})


def start_fake_old_server(version="2.1.1"):
    port = free_port()
    handler = type("FakeOldHandler", (_FakeOldHandler,), {"version": version, "shutdown_hits": 0})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port, handler


class V213LauncherVersionTest(unittest.TestCase):
    """launcher.py — 옛 버전 서버가 포트를 잡고 있으면 /api/shutdown 후 새 버전으로 교체 기동."""

    def test_01_find_running_compares_version(self):
        srv, port, _ = start_fake_old_server("2.1.1")
        try:
            self.assertTrue(launcher.server_alive(port))
            self.assertEqual(launcher.server_version(port), "2.1.1")
            # 버전이 다르면 '이미 실행 중(같은 버전)'으로 보지 않는다
            self.assertIsNone(launcher.find_running(port, version=server.VERSION))
            self.assertEqual(launcher.find_running(port, version="2.1.1"), port)
            self.assertEqual(launcher.find_running(port), port)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_02_replace_old_server_shutdown_and_wait_port_free(self):
        srv, port, handler = start_fake_old_server("2.1.1")
        self.assertTrue(launcher.replace_old_server(port, timeout=10.0))
        self.assertEqual(handler.shutdown_hits, 1)
        self.assertFalse(launcher.server_alive(port, timeout=0.4))
        # 이미 비어 있는 포트에 대해서는 False
        self.assertFalse(launcher.replace_old_server(port, timeout=0.5))
        srv.server_close()

    def test_03_run_replaces_old_version_with_current(self):
        data = tempfile.mkdtemp(prefix="nd_v213_launch_")
        srv, port, handler = start_fake_old_server("2.1.1")
        result = {}
        try:
            args = launcher.build_parser().parse_args([
                "--port", str(port), "--data", data, "--docs", os.path.join(ROOT, "docs"),
                "--host", "127.0.0.1", "--no-window", "--console"])
            t = threading.Thread(target=lambda: result.setdefault("rc", launcher.run(args)), daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            ver = None
            for _ in range(150):
                try:
                    ver = call(base, "/api/health")[1].get("version")
                    if ver == server.VERSION:
                        break
                except Exception:
                    pass
                time.sleep(0.15)
            self.assertEqual(ver, "2.2.5", "옛 서버(v2.1.1)를 내리고 같은 포트에 새 버전이 떠야 한다")
            self.assertEqual(handler.shutdown_hits, 1, "옛 서버에 /api/shutdown 을 보냈다")
            # 새 서버는 빈 DB 로 첫 기동이므로 예시 50건이 자동으로 들어 있다
            adm = login_admin(base)
            arts = call(base, "/api/articles", token=adm)[1]["articles"]
            self.assertEqual(len([a for a in arts if a.get("is_sample")]), 50)
            # 정상 종료
            call(base, "/api/shutdown", "POST", {})
            t.join(timeout=15)
            self.assertFalse(t.is_alive())
            self.assertEqual(result.get("rc"), 0)
        finally:
            if srv is not None:
                try:
                    srv.shutdown()
                    srv.server_close()
                except Exception:
                    pass
            shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
