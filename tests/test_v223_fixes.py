# -*- coding: utf-8 -*-
"""v2.2.3 — 템플릿 메뉴 복구 · 로컬 제어 API CSRF 방어 · SSE/로그·정적 경로·공개 사용자 목록 보안 회귀 테스트.

  · M-1: `템플릿 ▾` 클릭 → 서버 기본 템플릿 5개([data-tpl]) 표시·선택 시 새 기사 열림, 실패 시 안내 문구
  · M-2/M-3: Android WebView 브리지 신뢰 오리진 가드 · installUpdate URL 검증 · 릴리즈 서명 설정(정적 검사)
  · M-4: text/plain·교차 출처 POST /api/shutdown·/api/startup·/api/open-window 차단 + 허용 경로(관리자 토큰/실행기 헤더/같은 출처)
  · L-3: 서버 로그 ?token= 가림 · 로그아웃 시 SSE 닫힘·재연결 스팸 없음
  · L-4: 같은 접두사의 형제 폴더(docs_backup) 경로 차단
  · L-5: /api/users/public 최소 필드(id·name·role·active)만 반환
  · L-7/L-9: 문서 제목 v2.2.5 · 빈 줄 CTA '더블클릭으로 기사 선택'

  LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_v223_fixes.py -q
"""
from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "desktop", "server.py")
DESKTOP = os.path.join(ROOT, "desktop")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
sys.path.insert(0, DESKTOP)

import server as server_mod  # noqa: E402

ADMIN_PW = "admin1234"
LAUNCHER_HEADERS = {"X-NewsDesk-Launcher": "newsdesk-desktop"}


def read_doc(name: str) -> str:
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(data_dir: str, docs_dir: str | None = None, quiet: bool = True,
                 log_path: str | None = None):
    port = free_port()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
    if quiet:
        env["NEWSDESK_QUIET"] = "1"
    else:
        env.pop("NEWSDESK_QUIET", None)
    cmd = [sys.executable, SERVER, "--port", str(port), "--no-browser",
           "--data", data_dir, "--host", "127.0.0.1"]
    if docs_dir:
        cmd += ["--docs", docs_dir]
    out = open(log_path, "w", encoding="utf-8") if log_path else subprocess.DEVNULL
    proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            c.request("GET", "/api/health")
            r = c.getresponse()
            r.read()
            c.close()
            if r.status == 200:
                break
        except Exception:
            time.sleep(0.15)
    else:
        proc.kill()
        raise RuntimeError("서버가 뜨지 않았습니다.")
    return proc, port, base, out


def stop_server(proc, out=None):
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    except Exception:
        pass
    try:
        if out and not out.closed:
            out.close()
    except Exception:
        pass


def http_call(port: int, method: str, path: str, body=None, headers: dict | None = None,
              raw: bytes | None = None, timeout: float = 20.0):
    """헤더를 그대로 제어하는 HTTP 호출(http.client). 경로는 인코딩·정규화하지 않고 그대로 보낸다."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    hdrs = dict(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
    if data is not None and not any(k.lower() == "content-type" for k in hdrs):
        hdrs["Content-Type"] = "application/json"
    conn.request(method, path, body=data, headers=hdrs)
    resp = conn.getresponse()
    rawb = resp.read()
    status = resp.status
    conn.close()
    try:
        parsed = json.loads(rawb.decode("utf-8")) if rawb else {}
    except Exception:
        parsed = rawb
    return status, parsed


def setup_and_login(port: int) -> str:
    http_call(port, "POST", "/api/setup", {"password": ADMIN_PW})
    s, b = http_call(port, "POST", "/api/auth/login", {"mode": "admin", "password": ADMIN_PW})
    assert s == 200 and b.get("token"), (s, b)
    return b["token"]


# ═══════════════════════════════════════════════════════════════════
# 1) 정적 검사 (M-1·M-2·M-3·L-3·L-4·L-5·L-7·L-9·버전)
# ═══════════════════════════════════════════════════════════════════
class StaticV223Test(unittest.TestCase):
    def test_01_m1_templates_wiring(self):
        app = read_doc("app.js")
        self.assertIn("API.listTemplates", app)
        self.assertNotIn("API.templatesList", app)
        self.assertIn("템플릿을 불러오지 못했습니다", app)
        # 서버·데모 API 모두 listTemplates 를 정의한다
        sync = read_doc("sync.js")
        self.assertGreaterEqual(sync.count("async listTemplates()"), 2)

    def test_02_l7_l9_texts(self):
        idx = read_doc("index.html")
        self.assertIn("통합 보도정보시스템 v2.2.5", idx)
        self.assertNotIn("통합 보도정보시스템 v2.1", idx)
        self.assertIn("<title>UBC 울산방송 통합 보도정보시스템 v2.2.5", idx)
        app = read_doc("app.js")
        self.assertIn('<span class="slot-cta">더블클릭으로 기사 선택</span>', app)
        self.assertNotIn("＋ 기사 선택", app)

    def test_03_l3_log_redaction_and_sse_cleanup(self):
        srv = open(SERVER, encoding="utf-8").read()
        self.assertIn("_TOKEN_QS_RX", srv)
        self.assertIn("[REDACTED]", srv)
        log_fn = srv[srv.index("def log_message"):srv.index("def _origin_matches_host")]
        self.assertIn("_TOKEN_QS_RX.sub", log_fn)
        sync = read_doc("sync.js")
        self.assertIn("function closeEventSource()", sync)
        self.assertIn("scheduleEventReconnect", sync)
        self.assertIn("EVENT_RETRY_MAX_TRIES", sync)
        self.assertIn("fetch('/api/me'", sync)
        clear = sync[sync.index("function clearSession()"):sync.index("function mmss(")]
        self.assertIn("closeEventSource();", clear)
        set_s = sync[sync.index("function setSession("):sync.index("function clearSession()")]
        self.assertIn("attachEventSource();", set_s)

    def test_04_l4_commonpath_static(self):
        srv = open(SERVER, encoding="utf-8").read()
        self.assertIn("os.path.commonpath(", srv)
        self.assertNotIn("target.startswith(self.app.docs_dir)", srv)

    def test_05_l5_public_users_trimmed_source(self):
        srv = open(SERVER, encoding="utf-8").read()
        body = srv[srv.index("def api_users_public"):srv.index("@route(\"GET\", r\"/api/programs\")")]
        for key in ('"id"', '"name"', '"role"', '"active"'):
            self.assertIn(key, body, key)
        for leaked in ("perms", "effective_perms", "created_at"):
            self.assertNotIn(leaked, body, leaked)

    def test_06_android_bridge_and_update_validation(self):
        base = os.path.join(ROOT, "android", "app", "src", "main", "java", "com", "newsdesk", "app")
        main_kt = open(os.path.join(base, "MainActivity.kt"), encoding="utf-8").read()
        bridge = open(os.path.join(base, "NativeBridge.kt"), encoding="utf-8").read()
        upd = open(os.path.join(base, "UpdateManager.kt"), encoding="utf-8").read()
        manifest = open(os.path.join(ROOT, "android", "app", "src", "main", "AndroidManifest.xml"),
                        encoding="utf-8").read()
        # M-2 — 신뢰 오리진 확인 + 브리지 가드
        self.assertIn("fun isTrustedPage()", main_kt)
        self.assertIn("fun isTrustedPageUrl(", main_kt)
        self.assertIn("/android_asset/", main_kt)
        self.assertIn("sameOrigin(", main_kt)
        self.assertIn("private fun trusted(", bridge)
        for fn_name in ("setServerUrl", "clearServerUrl", "restoreFromDrive", "installUpdate",
                        "backupToDrive", "googleSignIn", "checkUpdate"):
            seg = bridge[bridge.index(f"fun {fn_name}("):]
            seg = seg[:seg.index("@JavascriptInterface")] if "@JavascriptInterface" in seg else seg
            self.assertRegex(seg, r"trusted\(", f"{fn_name} 가 신뢰 오리진 가드를 쓰지 않습니다")
        # M-2 — installUpdate URL 엄격 검증
        self.assertIn('GITHUB_HOST = "github.com"', upd)
        self.assertIn("/ju78young/Auto-News/releases/download/", upd)
        self.assertIn("/ju78young/Auto-News/releases/", upd)
        self.assertIn("objects.githubusercontent.com", upd)
        self.assertIn("instanceFollowRedirects = false", upd)
        self.assertIn("validateRedirectTarget", upd)
        self.assertIn("https", upd)
        self.assertIn(".apk", upd)
        self.assertIn("MAX_APK_BYTES", upd)
        # L-6 — allowBackup=false
        self.assertIn('android:allowBackup="false"', manifest)
        self.assertNotIn('android:allowBackup="true"', manifest)

    def test_07_android_release_signing_config(self):
        gradle = open(os.path.join(ROOT, "android", "app", "build.gradle.kts"), encoding="utf-8").read()
        for key in ("NEWSDESK_KEYSTORE_PATH", "NEWSDESK_KEYSTORE_PASSWORD",
                    "NEWSDESK_KEY_ALIAS", "NEWSDESK_KEY_PASSWORD", "allowDebugSigning", "GradleException"):
            self.assertIn(key, gradle, key)
        self.assertIn("?: \"2.2.5\"", gradle)
        self.assertIn("?: \"25\"", gradle)
        # release 블록이 무조건 디버그 키를 쓰지 않는다
        rel = gradle[gradle.index("release {"):]
        rel = rel[:rel.index("proguardFiles")]
        self.assertNotIn('signingConfig = signingConfigs.getByName("debug")', rel.replace(
            "allowDebugSigning -> signingConfigs.getByName(\"debug\")", ""))
        self.assertIn("releaseSigningReady -> signingConfigs.getByName(\"release\")", rel)
        # 키스토어·비밀번호 파일이 저장소에 없다(추적 파일 기준)
        tracked = subprocess.check_output(["git", "-C", ROOT, "ls-files"], text=True).splitlines()
        bad = [p for p in tracked if p.lower().endswith((".jks", ".keystore", ".p12"))]
        self.assertEqual(bad, [], bad)
        readme = open(os.path.join(ROOT, "android", "README.md"), encoding="utf-8").read()
        for key in ("NEWSDESK_KEYSTORE_PATH", "NEWSDESK_KEYSTORE_PASSWORD",
                    "NEWSDESK_KEY_ALIAS", "NEWSDESK_KEY_PASSWORD", "allowDebugSigning"):
            self.assertIn(key, readme, key)
        apk = open(os.path.join(ROOT, "android", "build_apk.py"), encoding="utf-8").read()
        self.assertIn("--allow-debug-signing", apk)
        self.assertIn("-PallowDebugSigning=true", apk)
        launcher = open(os.path.join(DESKTOP, "launcher.py"), encoding="utf-8").read()
        self.assertIn('X-NewsDesk-Launcher', launcher)

    def test_08_version_2_2_3_consistent(self):
        self.assertEqual(server_mod.VERSION, "2.2.5")
        for rel, needle in (("desktop/build_pc.py", 'default="2.2.5"'),
                            ("desktop/build_setup.py", 'default="2.2.5"'),
                            ("android/build_apk.py", 'default="2.2.5"'),
                            ("android/build_apk.py", 'default="25"')):
            src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
            self.assertIn(needle, src, rel)
        idx = read_doc("index.html")
        for asset in ("styles_v2.css", "print.css", "print_v2.css", "sync.js", "app.js"):
            self.assertIn(f"{asset}?v=2.2.5", idx, asset)
        for doc in ("prompter.html", "viewer.html", "print.html"):
            self.assertIn("?v=2.2.5", read_doc(doc), doc)


# ═══════════════════════════════════════════════════════════════════
# 2) 실제 서버 — M-4(CSRF) · L-3(로그 가림) · L-5(공개 사용자 최소화)
# ═══════════════════════════════════════════════════════════════════
class LiveSecurityV223Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v223_sec_")
        cls.log_path = os.path.join(cls.data, "server_stdout.log")
        cls.proc, cls.port, cls.base, cls.out = start_server(
            cls.data, quiet=False, log_path=cls.log_path)
        cls.adm = setup_and_login(cls.port)
        # 일반 기자 계정(비관리자 토큰 검사용)
        s, r = http_call(cls.port, "POST", "/api/users",
                         {"name": "시험기자", "pin": "4321", "role": "reporter"},
                         headers={"Authorization": "Bearer " + cls.adm})
        assert s == 201, (s, r)
        s, r = http_call(cls.port, "POST", "/api/auth/login",
                         {"mode": "reporter", "name": "시험기자", "pin": "4321"})
        assert s == 200 and r.get("token"), (s, r)
        cls.rep = r["token"]

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.out)
        shutil.rmtree(cls.data, ignore_errors=True)

    def alive(self):
        s, b = http_call(self.port, "GET", "/api/health")
        return s == 200 and b.get("app") == "NewsDesk"

    def test_10_m4_text_plain_csrf_rejected(self):
        # 감사 보고서의 재현 그대로: Content-Type: text/plain + 인증/Origin 없음 → 거부, 서버 생존
        s, b = http_call(self.port, "POST", "/api/shutdown", raw=b"{}",
                         headers={"Content-Type": "text/plain"})
        self.assertEqual(s, 415, (s, b))
        self.assertEqual(b.get("error"), "unsupported_media_type")
        self.assertTrue(self.alive(), "text/plain CSRF 로 서버가 꺼졌습니다")
        # form urlencoded 도 거부
        s, b = http_call(self.port, "POST", "/api/shutdown", raw=b"x=1",
                         headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(s, 415, (s, b))
        self.assertTrue(self.alive())
        # Content-Type 없는 본문도 거부
        s, b = http_call(self.port, "POST", "/api/shutdown", raw=b"{}", headers={"Content-Type": ""})
        self.assertEqual(s, 415, (s, b))
        self.assertTrue(self.alive())
        # /api/startup · /api/open-window 도 text/plain 거부
        for path in ("/api/startup", "/api/open-window"):
            s, b = http_call(self.port, "POST", path, raw=b"{}",
                             headers={"Content-Type": "text/plain"})
            self.assertEqual(s, 415, (path, s, b))
        self.assertTrue(self.alive())

    def test_11_m4_cross_site_and_uncredentialed_json_rejected(self):
        # Origin 이 다른 사이트 → 403
        s, b = http_call(self.port, "POST", "/api/shutdown", {},
                         headers={"Origin": "http://evil.example"})
        self.assertEqual(s, 403, (s, b))
        self.assertEqual(b.get("error"), "forbidden_origin")
        self.assertTrue(self.alive())
        # Sec-Fetch-Site: cross-site → 403
        s, b = http_call(self.port, "POST", "/api/shutdown", {},
                         headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(s, 403, (s, b))
        self.assertEqual(b.get("error"), "cross_site")
        self.assertTrue(self.alive())
        # Origin + cross-site 조합도 403
        s, b = http_call(self.port, "POST", "/api/shutdown", {},
                         headers={"Origin": f"http://127.0.0.1:{self.port}",
                                  "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(s, 403, (s, b))
        self.assertTrue(self.alive())
        # 자격 증명(토큰·실행기 헤더·same-origin 표시) 없는 JSON 요청 → 403
        for path in ("/api/shutdown", "/api/startup", "/api/open-window"):
            s, b = http_call(self.port, "POST", path, {})
            self.assertEqual(s, 403, (path, s, b))
        # 같은 사이트지만 다른 포트(Origin 불일치) → 403
        s, b = http_call(self.port, "POST", "/api/open-window", {},
                         headers={"Origin": f"http://127.0.0.1:{self.port + 1}"})
        self.assertEqual(s, 403, (s, b))
        # 관리자가 아닌 토큰(기자) → 403
        s, b = http_call(self.port, "POST", "/api/open-window", {},
                         headers={"Authorization": "Bearer " + self.rep})
        self.assertEqual(s, 403, (s, b))
        self.assertEqual(b.get("error"), "forbidden")
        # 잘못된 토큰 → 401
        s, b = http_call(self.port, "POST", "/api/open-window", {},
                         headers={"Authorization": "Bearer not-a-token"})
        self.assertEqual(s, 401, (s, b))
        self.assertTrue(self.alive(), "차단되어야 할 요청으로 서버가 꺼졌습니다")

    def test_12_m4_allowed_token_launcher_and_same_origin(self):
        # 1) 관리자 토큰 → 허용(실행기 없음 → 400 no_launcher, 401/403/415 아님)
        s, b = http_call(self.port, "POST", "/api/open-window", {},
                         headers={"Authorization": "Bearer " + self.adm})
        self.assertEqual(s, 400, (s, b))
        self.assertEqual(b.get("error"), "no_launcher", (s, b))
        # 2) 로컬 실행기 헤더 → 허용
        s, b = http_call(self.port, "POST", "/api/startup", {"enabled": True},
                         headers=dict(LAUNCHER_HEADERS))
        self.assertIn(s, (200, 400), (s, b))
        self.assertNotIn(b.get("error"), ("forbidden", "cross_site", "unsupported_media_type"))
        # 3) 같은 출처 브라우저 요청(Origin 일치 + Sec-Fetch-Site: same-origin) → 허용
        s, b = http_call(self.port, "POST", "/api/open-window", {},
                         headers={"Origin": f"http://127.0.0.1:{self.port}",
                                  "Sec-Fetch-Site": "same-origin",
                                  "Referer": f"http://127.0.0.1:{self.port}/"})
        self.assertEqual(s, 400, (s, b))
        self.assertEqual(b.get("error"), "no_launcher", (s, b))
        self.assertTrue(self.alive())

    def test_13_l5_public_users_minimal_fields(self):
        s, b = http_call(self.port, "GET", "/api/users/public")
        self.assertEqual(s, 200, (s, b))
        self.assertTrue(b.get("admin_configured"))
        users = b.get("users") or []
        names = [u.get("name") for u in users]
        self.assertIn("시험기자", names)
        self.assertGreaterEqual(len(users), 1)
        for u in users:
            self.assertEqual(set(u.keys()), {"id", "name", "role", "active"}, u)
            self.assertNotIn("perms", u)
            self.assertNotIn("effective_perms", u)
            self.assertNotIn("created_at", u)
        # 관리자 목록(GET /api/users)에는 기존 필드가 그대로 남아야 한다(로그인 후에만)
        s, b = http_call(self.port, "GET", "/api/users",
                         headers={"Authorization": "Bearer " + self.adm})
        self.assertEqual(s, 200, (s, b))
        self.assertTrue(any("perms" in u or "effective_perms" in u for u in b.get("users", [])))

    def test_14_l3_sse_token_redacted_from_log(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/api/events?token=" + self.adm, headers={"Accept": "text/event-stream"})
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        # hello 이벤트 첫 조각을 읽고 연결을 끊는다
        chunk = resp.read(64)
        self.assertIn(b"data:", chunk)
        conn.close()
        # 서버 로그(stdout)에 요청 줄이 찍힐 때까지 잠시 기다린다
        log_text = ""
        for _ in range(40):
            log_text = open(self.log_path, encoding="utf-8", errors="ignore").read()
            if "token=[REDACTED]" in log_text:
                break
            time.sleep(0.1)
        self.assertIn("/api/events", log_text)
        self.assertIn("token=[REDACTED]", log_text)
        self.assertNotIn(self.adm, log_text, "SSE 토큰이 서버 로그에 그대로 남았습니다")
        self.assertIn("/api/health", log_text)


# ═══════════════════════════════════════════════════════════════════
# 3) L-4 — 같은 접두사의 형제 폴더 정적 경로 차단
# ═══════════════════════════════════════════════════════════════════
class L4SiblingPathTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="nd_v223_l4_")
        cls.docs = os.path.join(cls.root, "docs")
        cls.sibling = os.path.join(cls.root, "docs_backup")
        os.makedirs(cls.docs)
        os.makedirs(cls.sibling)
        open(os.path.join(cls.docs, "index.html"), "w", encoding="utf-8").write("<h1>docs ok</h1>")
        open(os.path.join(cls.docs, "app.js"), "w", encoding="utf-8").write("console.log('ok');")
        open(os.path.join(cls.sibling, "secret.txt"), "w", encoding="utf-8").write("TOPSECRET-V223-LEAK")
        cls.data = os.path.join(cls.root, "data")
        cls.proc, cls.port, cls.base, cls.out = start_server(cls.data, docs_dir=cls.docs)

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.out)
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_01_sibling_prefix_blocked(self):
        # 정상 파일은 그대로 서빙
        s, b = http_call(self.port, "GET", "/index.html")
        self.assertEqual(s, 200)
        self.assertIn("docs ok", str(b))
        # ../docs_backup/secret.txt (인코딩·비인코딩) → 403, 내용 미노출
        for path in ("/%2e%2e/docs_backup/secret.txt",
                     "/..%2fdocs_backup/secret.txt",
                     "/%2e%2e%2fdocs_backup%2fsecret.txt",
                     "/foo/..%2f..%2fdocs_backup%2fsecret.txt"):
            s, b = http_call(self.port, "GET", path)
            self.assertEqual(s, 403, (path, s, b))
            self.assertNotIn("TOPSECRET", str(b), path)
        # docs 안으로 정상 해석되는 경로는 파일 없음 404
        s, b = http_call(self.port, "GET", "/docs_backup/secret.txt")
        self.assertEqual(s, 404, (s, b))


# ═══════════════════════════════════════════════════════════════════
# 4) 관리자 토큰으로 실제 종료 허용(데스크 화면 [서버 완전 종료] 경로)
# ═══════════════════════════════════════════════════════════════════
class AllowedShutdownV223Test(unittest.TestCase):
    def test_01_admin_token_shutdown_allowed(self):
        data = tempfile.mkdtemp(prefix="nd_v223_shut_")
        proc, port, base, out = start_server(data)
        try:
            token = setup_and_login(port)
            # text/plain CSRF 먼저 → 거부·생존
            s, b = http_call(port, "POST", "/api/shutdown", raw=b"{}",
                             headers={"Content-Type": "text/plain"})
            self.assertEqual(s, 415, (s, b))
            self.assertIsNone(proc.poll(), "CSRF 요청으로 서버가 꺼졌습니다")
            # 관리자 토큰 + 같은 출처(데스크 화면) → 정상 종료
            s, b = http_call(port, "POST", "/api/shutdown", {},
                             headers={"Authorization": "Bearer " + token,
                                      "Origin": base,
                                      "Sec-Fetch-Site": "same-origin",
                                      "Referer": base + "/"})
            self.assertEqual(s, 200, (s, b))
            self.assertTrue(b.get("ok"))
            for _ in range(60):
                if proc.poll() is not None:
                    break
                time.sleep(0.2)
            self.assertIsNotNone(proc.poll(), "종료 요청 뒤에도 서버가 살아 있습니다")
            self.assertEqual(proc.poll(), 0)
        finally:
            stop_server(proc, out)
            shutil.rmtree(data, ignore_errors=True)


# ═══════════════════════════════════════════════════════════════════
# 5) 브라우저 — M-1 템플릿 메뉴(5개) · 실패 안내 · L-3 로그아웃 시 SSE 닫힘
# ═══════════════════════════════════════════════════════════════════
class BrowserV223Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"playwright 없음: {e}")
        lib = "/workspace/pwlibs/lib"
        if os.path.isdir(lib):
            old = os.environ.get("LD_LIBRARY_PATH", "")
            if lib not in old.split(":"):
                os.environ["LD_LIBRARY_PATH"] = lib + ((":" + old) if old else "")
        os.makedirs(SHOTS, exist_ok=True)
        cls.data = tempfile.mkdtemp(prefix="nd_v223_ui_")
        cls.proc, cls.port, cls.base, cls.out = start_server(cls.data)
        cls.adm = setup_and_login(cls.port)
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            stop_server(cls.proc, cls.out)
            shutil.rmtree(cls.data, ignore_errors=True)
            raise unittest.SkipTest(f"chromium 실행 불가: {e}")

    @classmethod
    def tearDownClass(cls):
        try:
            if getattr(cls, "browser", None):
                cls.browser.close()
            if getattr(cls, "pw", None):
                cls.pw.stop()
        except Exception:
            pass
        stop_server(getattr(cls, "proc", None), getattr(cls, "out", None))
        shutil.rmtree(getattr(cls, "data", ""), ignore_errors=True)

    def login_admin(self, page):
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#login:not(.hidden)", timeout=10000)
        page.click('#login-mode button[data-mode="admin"]')
        page.fill("#login-pw", ADMIN_PW)
        page.press("#login-pw", "Enter")
        page.wait_for_selector("#app:not(.hidden)", timeout=15000)
        page.wait_for_timeout(350)

    def test_01_m1_templates_menu_renders_five_and_selects(self):
        errors, bad = [], []
        ctx = self.browser.new_context(viewport={"width": 1920, "height": 1080},
                                       locale="ko-KR", timezone_id="Asia/Seoul")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
        page.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        try:
            self.login_admin(page)
            page.wait_for_selector("#tpl-toggle", timeout=8000)
            page.click("#tpl-toggle")
            page.wait_for_selector("#tpl-pop:not(.hidden)", timeout=6000)
            page.wait_for_function(
                "() => document.querySelectorAll('#tpl-pop [data-tpl]').length === 5", timeout=8000)
            count = page.locator("#tpl-pop [data-tpl]").count()
            self.assertEqual(count, 5)
            names = page.locator("#tpl-pop [data-tpl] b").all_inner_texts()
            self.assertEqual(names, ["리포트", "단신", "스트레이트", "날씨", "오늘의 영상"])
            pop_text = page.locator("#tpl-pop").inner_text()
            self.assertNotIn("불러오는 중", pop_text)
            # 증거 스크린샷 — 템플릿 5개가 펼쳐진 상태
            page.screenshot(path=os.path.join(SHOTS, "autonews_v223_templates_fixed.png"))
            # 템플릿 하나를 누르면 새 기사 작성기가 그 템플릿으로 열린다
            page.locator('#tpl-pop [data-tpl="tpl_weather"]').click()
            page.wait_for_selector("#editor:not(.hidden)", timeout=6000)
            self.assertTrue(page.locator("#tpl-pop").is_hidden())
            self.assertEqual(page.locator("#ed-mode").inner_text(), "새 기사")
            self.assertEqual(page.input_value("#ed-title"), "내일의 날씨")
            self.assertEqual(page.input_value("#ed-type"), "단신")
            self.assertEqual(errors, [])
            self.assertEqual(bad, [])
        finally:
            ctx.close()

    def test_02_m1_templates_error_shows_fallback_not_stuck(self):
        ctx = self.browser.new_context(viewport={"width": 1920, "height": 1080},
                                       locale="ko-KR", timezone_id="Asia/Seoul")
        page = ctx.new_page()
        try:
            page.route("**/api/templates", lambda route: route.fulfill(
                status=500, content_type="application/json",
                body='{"error":"server_error","message":"시험용 오류"}'))
            self.login_admin(page)
            page.click("#tpl-toggle")
            page.wait_for_selector("#tpl-pop:not(.hidden)", timeout=6000)
            page.wait_for_function(
                "() => /불러오지 못했습니다/.test(document.querySelector('#tpl-pop').textContent)",
                timeout=6000)
            pop_text = page.locator("#tpl-pop").inner_text()
            self.assertIn("템플릿을 불러오지 못했습니다", pop_text)
            self.assertNotIn("불러오는 중", pop_text)
            self.assertEqual(page.locator("#tpl-pop [data-tpl]").count(), 0)
        finally:
            ctx.close()

    def test_03_l3_logout_closes_sse_and_relogin_reopens(self):
        events = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900},
                                       locale="ko-KR", timezone_id="Asia/Seoul")
        page = ctx.new_page()
        page.on("request", lambda r: events.append(r.url) if "/api/events" in r.url else None)
        try:
            self.login_admin(page)
            page.wait_for_function("() => window.NDEvents && window.NDEvents.isStreaming()",
                                   timeout=8000)
            self.assertGreaterEqual(len(events), 1)
            # 로그아웃 → clearSession 이 SSE 를 닫는다
            page.click("#logout")
            page.wait_for_selector("#login:not(.hidden)", timeout=8000)
            page.wait_for_function("() => !window.NDEvents.isStreaming()", timeout=6000)
            self.assertEqual(page.evaluate("() => localStorage.getItem('nd.token')"), None)
            events_after_logout = len(events)
            # 예전처럼 1.5초마다 /api/events 로 재연결을 시도하지 않는다
            page.wait_for_timeout(3600)
            self.assertEqual(len(events), events_after_logout,
                             "로그아웃 뒤에도 SSE 재연결 요청이 나갔습니다")
            self.assertFalse(page.evaluate("() => window.NDEvents.isStreaming()"))
            # 다시 로그인하면 새 세션으로 SSE 가 다시 열린다
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", ADMIN_PW)
            page.press("#login-pw", "Enter")
            page.wait_for_selector("#app:not(.hidden)", timeout=12000)
            page.wait_for_function("() => window.NDEvents.isStreaming()", timeout=8000)
            self.assertGreater(len(events), events_after_logout)
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
