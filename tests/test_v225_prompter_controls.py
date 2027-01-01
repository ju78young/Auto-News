# -*- coding: utf-8 -*-
"""v2.2.5 — 프롬프터 수동 / 자동 / 음성 모드 원클릭 전환 · 다음 기사 바로 넘기기 검증.

확인 범위
  · 정적: 새 모드 바(#pmode [수동|자동|음성] · #pmode-badge · #pitnum/#pitnext) 와 CSS/JS 배선,
          기존 음성 자동 스크롤 3단(pvoice-mode · 볼륨 감지 · 단어 추적)과 단축키/거울/저장 설정 보존
  · Playwright(1440×900, 가짜 마이크):
      - 처음 열면 수동 대기 · 현재/다음 기사 표시(3 / 10 · 다음 ▸ 제목)
      - [다음 기사] 클릭·키(→/N) 로 즉시 새 꼭지 맨 위로 정확히 이동(헤더·목표 바 바로 아래)
      - 다음 버튼에 포커스가 남은 채 Space 를 눌러도 두 번 넘어가지 않고 재생/정지만 토글
      - 자동 모드: 배지 '자동 스크롤' · 실제로 내려감 · 자동 중 [다음 기사] 즉시 이동 후에도 자동 이어감
      - 자동 중 휠 → 즉시 수동 대기(멈춤, 튕김 없음)
      - 음성 모드: 배지 '음성 추적' · 다음 기사 넘긴 뒤에도 유지 · Space 일시정지/재개 · 휠 수동 제어 우선
      - [수동] → 음성 엔진 정지 · 배지 '수동 대기' · 재접속해도 수동 대기로 시작하고 음성 방식은 기억
      - 거울(M) · 속도 저장 · 단축키 유지, 콘솔 오류 0, 가로 넘침 0, 하단 컨트롤 한 줄
  · 캡처: downloads/autonews_v225_prompter_manual.png · downloads/autonews_v225_prompter_auto.png

실행: LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_v225_prompter_controls.py -q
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
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "desktop", "server.py")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")


def read_doc(name: str) -> str:
    with open(os.path.join(DOCS, name), encoding="utf-8") as f:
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
# 1) 정적 점검 — 새 모드 UI · 기존 기능 보존
# ═══════════════════════════════════════════════════════════════════
class StaticV225Test(unittest.TestCase):
    def test_01_mode_bar_markup_and_labels(self):
        html = read_doc("prompter.html")
        for needle in ('id="pmodebar"', 'id="pmode"', 'data-mode="manual"', 'data-mode="auto"',
                       'data-mode="voice"', 'id="pmode-badge"', 'id="pitem-info"', 'id="pitnum"',
                       'id="pitnext"', '수동 대기', '<span>수동</span>', '<span>자동</span>',
                       '<span>음성</span>', '이전 기사', '다음 기사', 'id="p-stop"', 'id="p-auto"'):
            self.assertIn(needle, html, needle)
        # 기존 음성 자동 스크롤 3단·단축키 패널·컨트롤 ID 는 그대로 남아 있다
        for needle in ('pvoice-mode', 'data-vmode="off"', 'data-vmode="volume"', 'data-vmode="word"',
                       'pvoice-meter', 'pvoice-level', 'pmic-sel', 'pvoice-threshold',
                       'id="pprev"', 'id="pplay"', 'id="pnext"', 'id="pmirror"', 'id="pkeys"',
                       'id="ks-list"', 'id="ks-reset"', 'id="jump"'):
            self.assertIn(needle, html, needle)
        # 프롬프터 자산 캐시 갱신 (2.2.5) — 다른 자산의 2.2.4 표기는 유지
        self.assertIn("prompter.css?v=2.2.5", html)
        self.assertIn("prompter.js?v=2.2.5", html)
        self.assertIn("sync.js?v=2.2.4", html)

    def test_02_css_mode_bar_badge_and_big_jump_buttons(self):
        css = read_doc("prompter.css")
        for needle in (".pmodebar", ".pmode button", '.pmode button[data-mode="auto"].on',
                       '.pmode button[data-mode="voice"].on', ".pmode-badge", ".pmode-badge.auto",
                       ".pmode-badge.voice", ".pmode-badge.voice.paused", ".pitinfo", ".pitnext",
                       ".pcontrols button.jumpnav", ".pcontrols button.jumpnav.next", "v2.2.5"):
            self.assertIn(needle, css, needle)
        # 기존 한 줄 컨트롤 높이 규칙(테스트가 고정한 52px)은 손대지 않는다
        self.assertIn(".pcontrols button { height: 52px", css)
        self.assertIn("min-width: 124px", css)

    def test_03_js_select_mode_intervention_and_guards(self):
        js = read_doc("prompter.js")
        for needle in ("function selectMode", "function updateModeUi", "function updateNowInfo", "function itemTargetTop",
                       "function chromeH", "function readingLine", "function rememberFlavor",
                       "'수동 대기'", "'자동 스크롤'", "'음성 추적'", "음성 추적 · 일시정지",
                       "nd.p.vlast", "jumpPin", "if (wasAuto) play()", "if (wasAuto) pause()",
                       "e.repeat && action === 'toggle'", "document.addEventListener('keyup'",
                       "updateModeUi();", "selectMode, getMode: () => modeKey()", "jumpItem, getActiveIndex"):
            self.assertIn(needle, js, needle)
        # 넘기기는 부드러운 스크롤 애니메이션 대신 즉시 정확한 위치로
        self.assertIn("window.scrollTo(0, target);", js)
        self.assertNotIn("el.getBoundingClientRect().top + window.scrollY - 108", js)
        # 음성 모드 기본값 · 기존 단축키 정의 유지
        self.assertIn("localStorage.getItem('nd.p.voice') || 'off'", js)
        self.assertIn("const DEFAULT_KEYS", js)
        self.assertIn("const KEY_ACTIONS", js)


# ═══════════════════════════════════════════════════════════════════
# 2) 실제 서버 + Playwright
# ═══════════════════════════════════════════════════════════════════
class BrowserV225Test(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_v225_ui_")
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
        cls.seed = call(cls.base, "/api/demo/samples/seed", "POST", {}, cls.adm)[1]
        cls.today = cls.seed.get("date") or TODAY
        cls.news = cls.seed.get("news_id") or "news1"
        from playwright.sync_api import sync_playwright
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ])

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

    def _open_prompter(self, page):
        page.goto(f"{self.base}/prompter.html?date={self.today}&news={self.news}", wait_until="networkidle")
        page.wait_for_selector("#script .item", timeout=15000)
        page.wait_for_timeout(450)

    def _state(self, page):
        return page.evaluate("""() => {
          const q = (s) => document.querySelector(s);
          const item = q('#script .item.on') || q('#script .item');
          const act = Number(document.body.dataset.activeIndex);
          const el = document.getElementById('it-' + (isNaN(act) ? 0 : act));
          const top = el ? q('#ptop').offsetHeight + q('#jump').offsetHeight : 0;
          return {
            mode: document.body.dataset.pmode,
            badge: q('#pmode-badge').textContent,
            badgeClass: q('#pmode-badge').className,
            pitnum: q('#pitnum').textContent,
            pitnext: q('#pitnext').textContent,
            active: isNaN(act) ? -1 : act,
            title: el ? el.dataset.title : '',
            itemTop: el ? Math.round(el.getBoundingClientRect().top - top) : null,
            scrollY: Math.round(window.scrollY),
            playOn: q('#pplay').classList.contains('on'),
            playLabel: q('#pplay').innerText,
            voice: window.__NDPrompter.getVoiceMode(),
            pmodeOn: Array.from(document.querySelectorAll('#pmode button.on')).map(b => b.dataset.mode),
            voiceState: (q('#pvoice-state') || {}).textContent || '',
            titles: Array.from(document.querySelectorAll('#script .item')).map(x => x.dataset.title),
            headH: q('#ptop').offsetHeight, jumpH: q('#jump').offsetHeight,
            jumpOn: Array.from(document.querySelectorAll('#jump button.on')).map(b => Number(b.dataset.idx)),
          };
        }""")

    def test_01_manual_auto_voice_controls(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                       timezone_id="Asia/Seoul", permissions=["microphone"])
        try:
            page = self._login(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
            self._open_prompter(page)
            st = self._state(page)
            self.assertEqual(st["mode"], "manual")
            self.assertEqual(st["badge"], "수동 대기")
            self.assertEqual(st["pmodeOn"], ["manual"])
            self.assertEqual(st["active"], 0)
            self.assertEqual(st["pitnum"], f"1 / {len(st['titles'])}")
            self.assertEqual(st["pitnext"], "다음 ▸ " + st["titles"][1])
            self.assertEqual(st["playLabel"], "재생")

            # 넘기기 버튼은 크고 또렷하게(높이 44 이상 · 폭 100 이상 · 라벨)
            geo = page.evaluate("""() => {
              const f = (id) => { const b = document.getElementById(id); const r = b.getBoundingClientRect(); const c = getComputedStyle(b);
                return { w: Math.round(r.width), h: Math.round(r.height), fs: parseFloat(c.fontSize), text: b.innerText.trim() }; };
              const pc = document.getElementById('pcontrols').getBoundingClientRect();
              return { prev: f('pprev'), next: f('pnext'), play: f('pplay'), pcH: Math.round(pc.height),
                       overflow: document.documentElement.scrollWidth - window.innerWidth };
            }""")
            self.assertGreaterEqual(geo["prev"]["w"], 100, geo)
            self.assertGreaterEqual(geo["next"]["w"], 100, geo)
            self.assertGreaterEqual(geo["prev"]["h"], 44)
            self.assertGreaterEqual(geo["next"]["h"], 44)
            self.assertIn("이전", geo["prev"]["text"])
            self.assertIn("다음", geo["next"]["text"])
            self.assertLessEqual(geo["pcH"], 80, geo)
            self.assertEqual(geo["overflow"], 0)

            # ── 수동: [다음 기사] 클릭 두 번 → 새 꼭지 맨 위로 정확히, 모드는 수동 대기 유지 ──
            page.click("#pnext")
            page.wait_for_timeout(120)
            page.click("#pnext")
            page.wait_for_timeout(150)
            st = self._state(page)
            self.assertEqual(st["mode"], "manual")
            self.assertEqual(st["badge"], "수동 대기")
            self.assertEqual(st["active"], 2)
            self.assertEqual(st["jumpOn"], [2])
            self.assertEqual(st["pitnum"], f"3 / {len(st['titles'])}")
            self.assertEqual(st["pitnext"], "다음 ▸ " + st["titles"][3])
            self.assertLessEqual(abs(st["itemTop"] - 6), 3, st)   # 고정 헤더·목표 바 바로 아래 6px

            # ── 키보드 → : 한 번에 한 꼭지만(두 번 넘어가지 않음) ──
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(160)
            st = self._state(page)
            self.assertEqual(st["active"], 3)
            self.assertLessEqual(abs(st["itemTop"] - 6), 3, st)
            # ── 키보드 PageUp/이전 ──
            page.keyboard.press("PageUp")
            page.wait_for_timeout(160)
            st = self._state(page)
            self.assertEqual(st["active"], 2)
            self.assertEqual(st["badge"], "수동 대기")

            # ── 버튼에 포커스가 남은 채 Space: 두 번 넘기지 않고 재생/일시정지 토글만 ──
            page.click("#pnext")          # index 3, 포커스는 #pnext 에 남음
            page.wait_for_timeout(140)
            self.assertEqual(self._state(page)["active"], 3)
            page.keyboard.press("Space")
            page.wait_for_timeout(200)
            st = self._state(page)
            self.assertEqual(st["active"], 3, "Space 로 꼭지가 또 넘어가면 안 된다")
            self.assertEqual(st["mode"], "auto", "Space 한 번 = 자동 스크롤 시작")
            self.assertEqual(st["badge"], "자동 스크롤")
            self.assertTrue(st["playOn"])
            page.keyboard.press("Space")
            page.wait_for_timeout(150)
            st = self._state(page)
            self.assertEqual(st["mode"], "manual")
            self.assertEqual(st["badge"], "수동 대기")
            self.assertEqual(st["active"], 3)

            # ── 자동 모드: 배지·실제 스크롤 ──
            page.evaluate("window.__NDPrompter.jumpItem(2)")
            page.wait_for_timeout(150)
            page.click('#pmode button[data-mode="auto"]')
            page.wait_for_timeout(700)
            st = self._state(page)
            self.assertEqual(st["mode"], "auto")
            self.assertEqual(st["badge"], "자동 스크롤")
            self.assertEqual(st["pmodeOn"], ["auto"])
            self.assertTrue(st["playOn"])
            self.assertIn("일시정지", st["playLabel"])
            self.assertGreater(st["scrollY"], 0)
            y1 = st["scrollY"]
            page.wait_for_timeout(500)
            y2 = self._state(page)["scrollY"]
            self.assertGreater(y2, y1, "자동 스크롤이 실제로 내려가야 한다")

            # ── 자동 중 [다음 기사] 즉시 넘기기 → 새 꼭지 맨 위로 정확히 · 자동 그대로 이어감(튕김 없음) ──
            page.click("#pnext")
            page.wait_for_timeout(60)
            st = self._state(page)
            self.assertEqual(st["active"], 3)
            self.assertEqual(st["mode"], "auto", "자동 모드는 넘긴 뒤에도 유지")
            self.assertEqual(st["badge"], "자동 스크롤")
            self.assertEqual(st["jumpOn"], [3])
            self.assertLessEqual(abs(st["itemTop"] - 6), 4, st)
            y_jump = st["scrollY"]
            page.wait_for_timeout(500)
            st2 = self._state(page)
            self.assertEqual(st2["mode"], "auto")
            self.assertEqual(st2["active"], 3, "넘긴 꼭지가 유지되어야 한다")
            self.assertGreater(st2["scrollY"], y_jump, "넘긴 새 꼭지 맨 위부터 자동 스크롤이 이어져야 한다")
            self.assertLess(st2["scrollY"] - y_jump, 120, "튕겨서 멀리 뛰지 않는다")

            # 자동 중 키(→)로도 즉시 넘기기 · 모드 유지
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
            st = self._state(page)
            self.assertEqual(st["active"], 4)
            self.assertEqual(st["mode"], "auto")
            # 자동이 이어서 내려가므로 맨 위(6px)에서 진행된 만큼(수십 px 이내)만큼만 음수 가능
            self.assertGreaterEqual(st["itemTop"], -30, st)
            self.assertLessEqual(st["itemTop"], 7, st)

            # ── 자동 중 휠 → 즉시 수동 대기(멈춤) ──
            page.mouse.move(720, 500)
            page.mouse.wheel(0, 120)
            page.wait_for_timeout(250)
            st = self._state(page)
            self.assertEqual(st["mode"], "manual", "휠을 만지면 즉시 수동으로")
            self.assertEqual(st["badge"], "수동 대기")
            self.assertFalse(st["playOn"])
            y_stop = st["scrollY"]
            page.wait_for_timeout(450)
            self.assertEqual(self._state(page)["scrollY"], y_stop, "수동 전환 뒤 저절로 내려가면 안 된다")

            # ── [수동] 버튼 · [다음 기사] 큰 버튼으로 넘긴 뒤가 수동 대기 ──
            page.click('#pmode button[data-mode="auto"]')
            page.wait_for_timeout(200)
            self.assertEqual(self._state(page)["mode"], "auto")
            page.click('#pmode button[data-mode="manual"]')
            page.wait_for_timeout(200)
            st = self._state(page)
            self.assertEqual(st["mode"], "manual")
            self.assertEqual(st["badge"], "수동 대기")
            page.wait_for_timeout(1800)   # 토스트 사라짐

            # 수동 모드 캡처 전: 꼭지 3 으로 이동해 현재/다음 기사가 한눈에 보이게
            page.evaluate("window.__NDPrompter.jumpItem(2)")
            page.wait_for_timeout(300)
            st = self._state(page)
            self.assertEqual(st["pitnum"], f"3 / {len(st['titles'])}")
            page.screenshot(path=os.path.join(SHOTS, "autonews_v225_prompter_manual.png"))

            # ── 음성 모드(볼륨 감지 · 가짜 마이크) ──
            page.click('#pmode button[data-mode="voice"]')
            page.wait_for_timeout(1300)
            st = self._state(page)
            self.assertEqual(st["voice"], "volume")
            self.assertEqual(st["mode"], "voice")
            self.assertEqual(st["badge"], "음성 추적")
            self.assertEqual(st["pmodeOn"], ["voice"])
            self.assertIn(st["voiceState"], ("음량 감지 중", "소리 대기", "말하는 중 → 스크롤", "수동 제어 우선"), st)
            self.assertIsNotNone(page.locator("#pvoice-volume:not(.hidden)").count())
            # 음성 중 다음 기사 넘기기 → 모드 유지 · 기준선 재설정
            page.click("#pnext")
            page.wait_for_timeout(250)
            st = self._state(page)
            self.assertEqual(st["active"], 3)
            self.assertEqual(st["badge"], "음성 추적")
            self.assertEqual(st["voice"], "volume")
            self.assertLessEqual(abs(st["itemTop"] - 6), 3, st)
            # 음성 중 Space → 일시정지(배지에 표시) → 다시 Space → 재개
            page.keyboard.press("Space")
            page.wait_for_timeout(200)
            st = self._state(page)
            self.assertEqual(st["badge"], "음성 추적 · 일시정지")
            self.assertIn("일시정지", st["badgeClass"] + st["badge"])
            page.keyboard.press("Space")
            page.wait_for_timeout(200)
            st = self._state(page)
            self.assertEqual(st["badge"], "음성 추적")
            # 음성 중 휠 → 수동 제어 우선(음성 모드는 유지)
            page.mouse.move(720, 500)
            page.mouse.wheel(0, 100)
            page.wait_for_timeout(300)
            st = self._state(page)
            self.assertEqual(st["mode"], "voice")
            self.assertEqual(st["voiceState"], "수동 제어 우선")
            # [수동] 버튼 → 음성 엔진 정지 · 수동 대기
            page.click('#pmode button[data-mode="manual"]')
            page.wait_for_timeout(300)
            st = self._state(page)
            self.assertEqual(st["voice"], "off")
            self.assertEqual(st["mode"], "manual")
            self.assertEqual(st["badge"], "수동 대기")
            self.assertEqual(st["voiceState"], "꺼짐 — 수동 제어")

            # ── 거울(M) · 속도 · 글씨 저장 설정 유지 ──
            page.keyboard.press("KeyM")
            page.wait_for_timeout(100)
            self.assertTrue(page.evaluate("document.body.classList.contains('mirror')"))
            page.keyboard.press("KeyM")
            page.wait_for_timeout(100)
            self.assertFalse(page.evaluate("document.body.classList.contains('mirror')"))
            v0 = page.input_value("#pspeed")
            page.keyboard.press("ArrowUp")
            page.wait_for_timeout(80)
            self.assertNotEqual(page.input_value("#pspeed"), v0)
            stored = page.evaluate("({speed: localStorage.getItem('nd.p.speed'), voice: localStorage.getItem('nd.p.voice'), vlast: localStorage.getItem('nd.p.vlast')})")
            self.assertEqual(stored["voice"], "off")
            self.assertEqual(stored["vlast"], "volume")

            # ── 다시 열면 수동 대기로 시작하고, [음성]은 기억한 방식(볼륨 감지)을 바로 켠다 ──
            self._open_prompter(page)
            st = self._state(page)
            self.assertEqual(st["mode"], "manual")
            self.assertEqual(st["badge"], "수동 대기")
            self.assertEqual(st["voice"], "off")
            self.assertEqual(page.input_value("#pspeed"), stored["speed"])
            page.click('#pmode button[data-mode="voice"]')
            page.wait_for_timeout(900)
            st = self._state(page)
            self.assertEqual(st["voice"], "volume")
            self.assertEqual(st["badge"], "음성 추적")
            page.click('#pmode button[data-mode="manual"]')
            page.wait_for_timeout(250)

            # ── 자동/음성 활성 캡처: 자동 스크롤이 실제 내려가는 중 ──
            page.evaluate("window.__NDPrompter.jumpItem(2)")
            page.wait_for_timeout(1800)   # 토스트 사라짐
            page.click('#pmode button[data-mode="auto"]')
            page.wait_for_timeout(420)   # 자동이 막 내려가기 시작한 순간(꼭지 제목이 아직 보임)
            st = self._state(page)
            self.assertEqual(st["mode"], "auto")
            self.assertEqual(st["badge"], "자동 스크롤")
            page.screenshot(path=os.path.join(SHOTS, "autonews_v225_prompter_auto.png"))

            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_02_compact_view_and_other_resolutions_no_overflow(self):
        errors = []
        for w, h in ((1920, 1080), (1280, 800)):
            ctx = self.browser.new_context(viewport={"width": w, "height": h}, locale="ko-KR",
                                           timezone_id="Asia/Seoul")
            try:
                page = self._login(ctx)
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
                self._open_prompter(page)
                geo = page.evaluate("""() => {
                  const pc = document.getElementById('pcontrols').getBoundingClientRect();
                  const bar = document.getElementById('pmodebar').getBoundingClientRect();
                  const top = document.getElementById('ptop').getBoundingClientRect();
                  const j = document.getElementById('jump').getBoundingClientRect();
                  return { pcH: Math.round(pc.height), overflow: document.documentElement.scrollWidth - window.innerWidth,
                           barH: Math.round(bar.height), topH: Math.round(top.height),
                           topBottom: Math.round(top.bottom), jumpTop: Math.round(j.top),
                           scrollPadTop: getComputedStyle(document.getElementById('script')).paddingTop };
                }""")
                self.assertEqual(geo["overflow"], 0, (w, h, geo))
                self.assertLessEqual(geo["pcH"], 80, (w, h, geo))
                self.assertGreaterEqual(geo["barH"], 40, (w, h, geo))
                # 헤더(--hdr) 가 모드 바·음성 줄까지 포함해 목표 바와 겹치지 않는다
                self.assertEqual(geo["topBottom"], geo["jumpTop"], (w, h, geo))
                self._open_and_jump(page)
            finally:
                ctx.close()
        self.assertEqual(errors, [])

    def _open_and_jump(self, page):
        page.evaluate("window.__NDPrompter.jumpItem(1)")
        page.wait_for_timeout(120)
        st = self._state(page)
        self.assertEqual(st["active"], 1)
        self.assertEqual(st["pitnum"], f"2 / {len(st['titles'])}")
        self.assertLessEqual(abs(st["itemTop"] - 6), 4, st)


if __name__ == "__main__":
    unittest.main()
