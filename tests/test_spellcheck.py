# -*- coding: utf-8 -*-
"""v2.2.5 — 오프라인 한국어 맞춤법 검사(vendored sjw0328/matchum · MIT · 표준 라이브러리만 · 외부 전송 0회).

확인 범위
  · vendor: desktop/vendor/matchum.py + LICENSE(MIT) 보관 · 네트워크 모듈 import 0 · 규칙 1,200여 개
           build_pc.APP_SUBPACKAGES 에 vendor 포함(포터블·EXE 에서도 import)
  · 단위: "몇일 뒤에 연락할께요. 할수있다." → "며칠 뒤에 연락할게요. 할 수 있다."
  · API(POST /api/spellcheck): 정상 · 빈 문자열 · 50,000자 초과(422) · 타입 오류(422) · 인증(401)
          응답 { ok, checked, errors, corrections:[{original,suggestion,message,level,category,start,end}] }
  · 정적 UI: 기사 작성창 [맞춤법 검사] 버튼 · 모달(#spell-modal) · 빨강(원문)→초록(제안) ·
          ERROR/WARNING 배지 · 항목별 적용 / 전체 적용(ERROR 기준) · 오프라인 안내 배지
  · Playwright(1440×900): 모달 목록·색·배지 확인, 닫으면 원본 유지, 항목별 적용, 전체 적용(ERROR 기준)이
          WARNING 을 남기는지, 마지막 WARNING 항목별 적용 → 캡처 downloads/autonews_v225_spellcheck.png

실행: LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_spellcheck.py -q
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DESKTOP = os.path.join(ROOT, "desktop")
DOCS = os.path.join(ROOT, "docs")
SERVER = os.path.join(DESKTOP, "server.py")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
sys.path.insert(0, DESKTOP)

from vendor import matchum as matchum_mod  # noqa: E402

SAMPLE = "몇일 뒤에 연락할께요. 할수있다."
SAMPLE_FIXED = "며칠 뒤에 연락할게요. 할 수 있다."
ANCHOR_BAD = "울산시가 겨울철 도로 안전 점검을 대폭 확대합니다. 몇일 뒤에 연락할께요. 할수있다."
BODY_BAD = ("울산시는 제설 취약 구간을 중심으로 점검을 이어갔다. 안됬어요? "
            "관계자는 구지 그렇게 할 필요는 없다고 말했다. 할수밖에없었어요.")


def read_doc(name: str) -> str:
    with open(os.path.join(DOCS, name), encoding="utf-8") as f:
        return f.read()


def read_desktop(name: str) -> str:
    with open(os.path.join(DESKTOP, name), encoding="utf-8") as f:
        return f.read()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base: str, path: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + urllib.parse.quote(path, safe="/?=&:%,."),
                                 data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw.decode("utf-8", "replace")}


# ═══════════════════════════════════════════════════════════════════
# 1) 정적 · vendor · 단위
# ═══════════════════════════════════════════════════════════════════
class SpellStaticTest(unittest.TestCase):
    def test_01_vendor_matchum_license_and_offline(self):
        vdir = os.path.join(DESKTOP, "vendor")
        for name in ("__init__.py", "matchum.py", "LICENSE"):
            self.assertTrue(os.path.isfile(os.path.join(vdir, name)), name)
        lic = open(os.path.join(vdir, "LICENSE"), encoding="utf-8").read()
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 sjw0328", lic)
        src = open(os.path.join(vdir, "matchum.py"), encoding="utf-8").read()
        self.assertIn("MIT License", src)
        self.assertIn("def check(", src)
        # 외부 네트워크 모듈을 쓰지 않는다(표준 라이브러리만 · 외부 전송 0회)
        for mod in ("requests", "urllib", "httpx", "aiohttp", "socket", "http.client", "ssl"):
            self.assertIsNone(re.search(r"(?m)^\s*(?:import|from)\s+" + re.escape(mod) + r"\b", src), mod)
        self.assertNotIn("urlopen", src)
        # 규칙 수(약 1,200규칙)
        rules = matchum_mod._default_checker().rules
        self.assertGreaterEqual(len(rules), 1000)
        self.assertLessEqual(len(rules), 1500)

    def test_02_build_pc_and_setup_include_vendor(self):
        bp = read_desktop("build_pc.py")
        self.assertIn('APP_SUBPACKAGES = ("ubc_adapter", "vendor")', bp)
        for rel in ("vendor/__init__.py", "vendor/matchum.py", "vendor/LICENSE"):
            self.assertIn('"' + rel + '"', bp, rel)
        bs = read_desktop("build_setup.py")
        for rel in ("app/vendor/__init__.py", "app/vendor/matchum.py", "app/vendor/LICENSE"):
            self.assertIn('"' + rel + '"', bs, rel)

    def test_03_backend_endpoint_wiring(self):
        srv = read_desktop("server.py")
        for needle in ('@route("POST", r"/api/spellcheck")', "def api_spellcheck",
                       "from vendor import matchum as matchum_mod", "SPELLCHECK_MAX_CHARS = 50_000",
                       "need_auth(ctx)", '"ok": True, "checked": result.checked',
                       '"original": c.original', '"suggestion": c.suggestion', '"message": c.message',
                       '"level": c.level.value.upper()', '"category": c.category.value',
                       '"start": c.start', '"end": c.end'):
            self.assertIn(needle, srv, needle)

    def test_04_frontend_wiring(self):
        idx = read_doc("index.html")
        for needle in ('id="ed-spell"', "맞춤법 검사", 'id="spell-modal"', 'id="spell-offline"',
                       'id="spell-summary"', 'id="spell-list"', 'id="spell-apply-errors"',
                       "전체 적용 (ERROR 기준)", "오프라인 검사", "외부 서버로 전송되지 않습니다", "0회"):
            self.assertIn(needle, idx, needle)
        app = read_doc("app.js")
        for needle in ("async function openSpellModal", "function renderSpellModal", "function bindSpellModal",
                       "function spellApplyIds", "function spellRebuild", "SPELL_FIELD_LABELS",
                       "항목별 적용", "'전체 적용 (ERROR 기준'", "data-spell-apply", "API.spellcheck",
                       "spell-old", "spell-new", "spell-lv"):
            self.assertIn(needle, app, needle)
        sync = read_doc("sync.js")
        self.assertIn("async spellcheck(text, applyWarnings)", sync)
        self.assertIn("'/api/spellcheck'", sync)
        css = read_doc("styles_v2.css")
        for needle in (".spell-card", ".spell-offline", ".spell-lv", ".spell-old", ".spell-new",
                       ".spell-apply-one", ".ed-act-spell", "v2.2.5"):
            self.assertIn(needle, css, needle)
        # 색: 원문 빨강(#b91c1c)·제안 초록(#047857)
        self.assertIn("color: #b91c1c", css)
        self.assertIn("color: #047857", css)

    def test_05_matchum_unit_sentence(self):
        r = matchum_mod.check(SAMPLE)
        self.assertEqual(r.checked, SAMPLE_FIXED)
        self.assertEqual(r.errors, 3)
        got = [(c.original, c.suggestion) for c in r.corrections]
        self.assertEqual(got, [("몇일", "며칠"), ("할께", "할게"), ("할수있", "할 수 있")])
        # 문맥 권고(WARNING)는 기본 적용하지 않는다
        warn_text = "구지 그렇게 하겠다는 건가요?"
        self.assertEqual(matchum_mod.check(warn_text).checked, warn_text)
        self.assertEqual(matchum_mod.check(warn_text, apply_warnings=True).checked,
                         "굳이 그렇게 하겠다는 건가요?")
        self.assertEqual(matchum_mod.check("").checked, "")


# ═══════════════════════════════════════════════════════════════════
# 2) API
# ═══════════════════════════════════════════════════════════════════
class SpellApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_spell_api_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen([sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
                                     "--data", cls.data, "--host", "127.0.0.1"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        for _ in range(80):
            try:
                if call(cls.base, "/api/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")
        call(cls.base, "/api/setup", "POST", {"password": "admin1234"})
        cls.adm = call(cls.base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        call(cls.base, "/api/users", "POST", {"name": "김기자", "pin": "1234", "role": "reporter"}, cls.adm)
        cls.rep = call(cls.base, "/api/auth/login", "POST",
                       {"mode": "reporter", "name": "김기자", "pin": "1234"})[1]["token"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def test_01_normal_and_auth(self):
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": SAMPLE}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertTrue(b.get("ok"))
        self.assertEqual(b["checked"], SAMPLE_FIXED)
        self.assertEqual(b["errors"], 3)
        self.assertEqual(len(b["corrections"]), 3)
        for c in b["corrections"]:
            self.assertEqual(set(c.keys()), {"original", "suggestion", "message", "level", "category", "start", "end"})
            self.assertEqual(c["level"], "ERROR")
            self.assertIn(c["category"], ("spelling", "spacing", "style"))
            self.assertEqual(SAMPLE[c["start"]:c["end"]], c["original"])
            self.assertTrue(c["message"])
        self.assertEqual([(c["original"], c["suggestion"]) for c in b["corrections"]],
                         [("몇일", "며칠"), ("할께", "할게"), ("할수있", "할 수 있")])
        # 기자(일반 로그인 사용자)도 같은 기준으로 쓸 수 있고, 로그인 없으면 401
        st, b2 = call(self.base, "/api/spellcheck", "POST", {"text": SAMPLE}, self.rep)
        self.assertEqual(st, 200, b2)
        self.assertEqual(b2["checked"], SAMPLE_FIXED)
        st, b3 = call(self.base, "/api/spellcheck", "POST", {"text": SAMPLE})
        self.assertEqual(st, 401, b3)

    def test_02_empty_and_apply_warnings_flag(self):
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": ""}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertEqual((b["ok"], b["checked"], b["errors"], b["corrections"]), (True, "", 0, []))
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": None}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["errors"], 0)
        # WARNING 은 기본 checked 에 적용되지 않고, apply_warnings=true 면 적용된다
        wt = "구지 그렇게 하겠다는 건가요?"
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": wt}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["checked"], wt)
        self.assertEqual(len(b["corrections"]), 1)
        self.assertEqual(b["corrections"][0]["level"], "WARNING")
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": wt, "apply_warnings": True}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["checked"], "굳이 그렇게 하겠다는 건가요?")

    def test_03_length_limit_and_type(self):
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": "가" * 50001}, self.adm)
        self.assertEqual(st, 422, b)
        self.assertEqual(b.get("error"), "too_long")
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": "가" * 50000}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["errors"], 0)
        st, b = call(self.base, "/api/spellcheck", "POST", {"text": 12345}, self.adm)
        self.assertEqual(st, 422, b)
        self.assertEqual(b.get("error"), "bad_text")


# ═══════════════════════════════════════════════════════════════════
# 3) Playwright — 실제 화면 · 캡처
# ═══════════════════════════════════════════════════════════════════
class SpellBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"playwright 없음: {e}")
        lib = "/workspace/pwlibs/lib"
        if os.path.isdir(lib):
            old = os.environ.get("LD_LIBRARY_PATH", "")
            os.environ["LD_LIBRARY_PATH"] = lib + ((":" + old) if old else "")
        os.makedirs(SHOTS, exist_ok=True)
        cls.data = tempfile.mkdtemp(prefix="nd_spell_ui_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen([sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
                                     "--data", cls.data, "--host", "127.0.0.1"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        for _ in range(80):
            try:
                if call(cls.base, "/api/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")
        call(cls.base, "/api/setup", "POST", {"password": "admin1234"})
        cls.adm = call(cls.base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        call(cls.base, "/api/demo/samples/seed", "POST", {}, cls.adm)
        from playwright.sync_api import sync_playwright
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        except Exception:
            pass
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def _login(self, ctx):
        page = ctx.new_page()
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#login:not(.hidden)", timeout=10000)
        page.click('#login-mode button[data-mode="admin"]')
        page.fill("#login-pw", "admin1234")
        page.press("#login-pw", "Enter")
        page.wait_for_selector("#app:not(.hidden)", timeout=15000)
        page.wait_for_selector(".acard", timeout=15000)
        return page

    def test_01_spellcheck_modal_apply_and_screenshot(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
            page.locator(".acard", has_text="울산시, 겨울철 도로 안전").first.click()
            page.wait_for_selector("#editor:not(.hidden)", timeout=10000)
            page.wait_for_function("() => (document.querySelector('#ed-body') || {}).value && document.querySelector('#ed-body').value.length > 50")
            page.wait_for_timeout(300)
            # 작성창의 [맞춤법 검사] 버튼(아이콘 + 한글 라벨)
            btn = page.locator("#ed-spell")
            self.assertTrue(btn.is_visible())
            self.assertGreaterEqual(btn.locator("svg.ic").count(), 1)
            self.assertIn("맞춤법 검사", btn.inner_text())

            title_ok = "울산시, 겨울철 도로 안전 점검 대폭 확대"
            page.fill("#ed-title", title_ok)
            page.fill("#ed-anchor", ANCHOR_BAD)
            page.fill("#ed-body", BODY_BAD)
            page.wait_for_timeout(150)

            anchor_fixed = matchum_mod.check(ANCHOR_BAD).checked
            body_fixed_err = matchum_mod.check(BODY_BAD).checked
            body_fixed_all = matchum_mod.check(BODY_BAD, apply_warnings=True).checked
            total_chars = len(title_ok) + len(ANCHOR_BAD) + len(BODY_BAD)

            page.click("#ed-spell")
            page.wait_for_selector("#spell-modal:not(.hidden)", timeout=10000)
            page.wait_for_function("() => document.querySelectorAll('#spell-list .spell-row').length === 6", timeout=10000)
            page.wait_for_timeout(250)

            summary = page.inner_text("#spell-summary")
            self.assertIn("6건 발견", summary)
            self.assertIn("ERROR 5", summary)
            self.assertIn("WARNING 1", summary)
            self.assertIn(f"{total_chars:,}자 검사", summary)
            offline = page.inner_text("#spell-offline")
            self.assertIn("오프라인", offline)
            self.assertIn("외부 서버로 전송되지 않습니다", offline)
            self.assertIn("0회", offline)

            rows = page.locator("#spell-list .spell-row")
            first = rows.nth(0)
            self.assertEqual(first.locator(".spell-lv").inner_text(), "ERROR")
            self.assertEqual(first.locator(".spell-field").inner_text(), "앵커 멘트")
            self.assertEqual(first.locator(".spell-old").inner_text(), "몇일")
            self.assertEqual(first.locator(".spell-new").inner_text(), "며칠")
            self.assertIn("며칠", first.locator(".spell-msg").inner_text())
            # 4번째 줄: 리포트 본문 ERROR '됬'→'됐', 5번째 줄: WARNING '구지'→'굳이'
            self.assertEqual(rows.nth(3).locator(".spell-field").inner_text(), "리포트 본문")
            self.assertEqual(rows.nth(3).locator(".spell-old").inner_text(), "됬")
            self.assertEqual(rows.nth(3).locator(".spell-new").inner_text(), "됐")
            self.assertEqual(rows.nth(4).locator(".spell-lv").inner_text(), "WARNING")
            self.assertEqual(rows.nth(4).locator(".spell-old").inner_text(), "구지")
            self.assertEqual(rows.nth(4).locator(".spell-new").inner_text(), "굳이")
            self.assertEqual(rows.nth(4).get_attribute("class").split(), ["spell-row", "warn"])
            # 원문 빨강 → 제안 초록 (실제 계산 색)
            colors = page.evaluate("""() => {
              const o = document.querySelector('#spell-list .spell-old');
              const n = document.querySelector('#spell-list .spell-new');
              const lv = document.querySelector('#spell-list .spell-lv');
              return { old: getComputedStyle(o).color, neu: getComputedStyle(n).color,
                       oldBg: getComputedStyle(o).backgroundColor, newBg: getComputedStyle(n).backgroundColor,
                       lvBg: getComputedStyle(lv).backgroundColor };
            }""")
            self.assertEqual(colors["old"], "rgb(185, 28, 28)", colors)
            self.assertEqual(colors["neu"], "rgb(4, 120, 87)", colors)
            self.assertEqual(colors["oldBg"], "rgb(254, 226, 226)", colors)
            self.assertEqual(colors["newBg"], "rgb(209, 250, 229)", colors)
            self.assertEqual(colors["lvBg"], "rgb(220, 38, 38)", colors)

            # 캡처 — 빨강→초록 교정 목록(ERROR·WARNING 배지 포함) · 안내 토스트가 사라진 뒤
            page.wait_for_function("() => !document.querySelector('#toast').classList.contains('show')", timeout=6000)
            page.wait_for_timeout(200)
            page.screenshot(path=os.path.join(SHOTS, "autonews_v225_spellcheck.png"))

            # ── 닫으면 원본 그대로 ──
            page.click("#spell-close")
            page.wait_for_selector("#spell-modal.hidden", state="attached")
            self.assertEqual(page.input_value("#ed-anchor"), ANCHOR_BAD)
            self.assertEqual(page.input_value("#ed-body"), BODY_BAD)
            self.assertEqual(page.input_value("#ed-title"), title_ok)

            # ── 다시 열어 항목별 적용 → 전체 적용(ERROR 기준) ──
            page.click("#ed-spell")
            page.wait_for_function("() => document.querySelectorAll('#spell-list .spell-row').length === 6", timeout=10000)
            page.locator("#spell-list .spell-row").nth(0).locator("[data-spell-apply]").click()
            page.wait_for_function("() => document.querySelectorAll('#spell-list .spell-row').length === 5", timeout=5000)
            self.assertEqual(page.input_value("#ed-anchor"),
                             ANCHOR_BAD.replace("몇일", "며칠"))
            self.assertEqual(page.input_value("#ed-body"), BODY_BAD)
            self.assertIn("5건", page.inner_text("#spell-foot") + page.inner_text("#spell-summary"))

            page.click("#spell-apply-errors")
            page.wait_for_function("() => document.querySelectorAll('#spell-list .spell-row').length === 1", timeout=5000)
            self.assertEqual(page.input_value("#ed-anchor"), anchor_fixed)
            self.assertEqual(page.input_value("#ed-body"), body_fixed_err)   # ERROR 만 적용 · WARNING('구지')는 남음
            self.assertIn("구지", page.input_value("#ed-body"))
            self.assertTrue(page.locator("#spell-apply-errors").is_disabled())
            only = page.locator("#spell-list .spell-row").nth(0)
            self.assertEqual(only.locator(".spell-lv").inner_text(), "WARNING")
            self.assertEqual(only.locator(".spell-old").inner_text(), "구지")

            # 남은 WARNING 항목별 적용 → 모두 반영
            only.locator("[data-spell-apply]").click()
            page.wait_for_function("() => document.querySelectorAll('#spell-list .spell-row').length === 0", timeout=5000)
            self.assertEqual(page.input_value("#ed-body"), body_fixed_all)
            self.assertIn("모두 적용", page.inner_text("#spell-list"))
            # 작성창의 미리보기·글자 수·변경 표시도 갱신됐다
            self.assertIn("며칠", page.input_value("#ed-anchor"))
            page.click("#spell-close2")
            page.wait_for_selector("#spell-modal.hidden", state="attached")
            self.assertEqual(page.input_value("#ed-anchor"), anchor_fixed)
            self.assertEqual(page.input_value("#ed-body"), body_fixed_all)

            self.assertEqual(errors, [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main()
