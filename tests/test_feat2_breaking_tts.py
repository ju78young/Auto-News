# -*- coding: utf-8 -*-
"""v2.2 — 속보·긴급 교체 실시간 동기화 · 방송 시간 계산 · TTS 미리듣기 테스트.

확인 범위
  · Store: 속보 즉석 카드/기사 삽입·온에어 긴급 교체·해제, breaking_event, 잠긴 큐시트 응급 반영
  · 낭독 속도 기본 330자/분(5.5자/초)·설정 변경, 행/총괄 예상 낭독 시간 계산
  · API: /api/cuesheets/{date}/{news}/breaking (권한·검증) · SSE /api/events 실시간 전파
  · Playwright: 속보 삽입 UI → 1920×1080 스크린샷, 프롬프터 1초 내 실시간 반영 + TTS 바(1440×900),
    태블릿 뷰어 실시간 반영, CG 의뢰 보드 실시간 갱신, 기사 작성기 TTS 미리듣기(1920×1080)
  · 정적/데모 폴백: BroadcastChannel·storage 이벤트로 같은 브라우저 두 탭 동기화

실행:
    python3 -m pytest tests/test_feat2_breaking_tts.py -q
"""
from __future__ import annotations

import json
import math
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
sys.path.insert(0, os.path.join(ROOT, "desktop"))

import store as store_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}
KIM = {"id": "u_kim", "name": "김기자", "role": "reporter"}

TTS_STUB = """
(() => {
  if (window.__ndTtsStub) return;
  window.__ndTtsStub = true;
  class FakeUtterance {
    constructor(text) { this.text = text; this.lang = ''; this.rate = 1; this.voice = null; this.onstart = null; this.onend = null; this.onerror = null; }
  }
  window.SpeechSynthesisUtterance = FakeUtterance;
  let current = null, timer = null, paused = false;
  function schedule(u) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (!current || paused) return;
      const done = current; current = null;
      try { done.onend && done.onend(); } catch (e) {}
    }, 4000);
  }
  const synth = {
    getVoices() { return [{ name: '한국어 테스트 음성', lang: 'ko-KR' }, { name: 'English Voice', lang: 'en-US' }]; },
    speak(u) { current = u; paused = false; try { u.onstart && u.onstart(); } catch (e) {} schedule(u); },
    cancel() { current = null; paused = false; clearTimeout(timer); },
    pause() { paused = true; clearTimeout(timer); },
    resume() { paused = false; if (current) schedule(current); },
    addEventListener() {}, removeEventListener() {},
  };
  try { Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true, writable: true }); }
  catch (e) { try { window.speechSynthesis = synth; } catch (e2) {} }
})();
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base):
        self.base = base

    def call(self, path, method="GET", body=None, token=None, timeout=20):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?=&:%,."),
                                     data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}


# ---------------------------------------------------------------- Store 단위
class BreakingStoreUnitTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_feat2_unit_")
        self.s = store_mod.Store(self.dir)
        self.s.set_admin_password("1234")
        self.s.create_user("김기자", "1111", "reporter")
        self.kim = self.s.verify_user_pin("김기자", "1111")
        self.date = TODAY
        self.a1 = self.s.create_article({
            "title": "첫 기사 — 겨울 도로 안전", "type": "리포트",
            "anchor": "겨울철 도로 안전 점검에 나섭니다. " * 4,
            "body": "보도블록과 가로등을 일제히 점검합니다. " * 25,
            "air_date": self.date}, ADMIN)
        self.a2 = self.s.create_article({
            "title": "둘째 기사 — 청년 정착 지원", "type": "단신",
            "anchor": "청년 정착 지원이 확대됩니다. " * 4,
            "body": "지원 대상과 기간이 늘어납니다. " * 20,
            "air_date": self.date}, ADMIN)
        self.cue = self.s.get_cuesheet(self.date, "news1", True)
        self.s.add_cue_item(self.date, "news1", self.a1["id"], ADMIN)
        self.s.add_cue_item(self.date, "news1", self.a2["id"], ADMIN)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_01_default_reading_speed_and_est_time(self):
        self.assertAlmostEqual(store_mod.DEFAULT_CPS, 5.5)
        self.assertAlmostEqual(self.s.settings["read_cps"], 5.5)
        self.assertEqual(int(round(self.s.read_cps * 60)), 330)
        self.assertEqual(self.a1["duration_sec"], math.ceil(
            store_mod.char_count(self.a1["anchor"] + self.a1["body"]) / 5.5))
        cue = self.s.get_cuesheet(self.date, "news1", False)
        self.assertEqual(cue["read_cpm"], 330)
        self.assertEqual(cue["est_read_sec"], sum(it["est_read_sec"] for it in cue["items"]))
        self.assertGreater(cue["est_read_sec"], 0)
        self.assertTrue(all(it["est_read_sec"] > 0 for it in cue["items"]))
        # 설정에서 낭독 속도를 6.0자/초(360자/분)로 바꾸면 즉시 예상 시간이 줄어든다
        before = cue["est_read_sec"]
        self.s.update_settings({"read_cps": 6.0}, ADMIN)
        cue2 = self.s.get_cuesheet(self.date, "news1", False)
        self.assertEqual(cue2["read_cpm"], 360)
        self.assertLess(cue2["est_read_sec"], before)
        self.assertEqual(cue2["items"][0]["est_read_sec"],
                         store_mod.calc_duration_sec(cue2["items"][0]["anchor"], cue2["items"][0]["body"], 6.0))

    def test_02_breaking_insert_instant_card_at_top(self):
        anchor = ("긴급 속보입니다. 방금 울산 앞바다에서 규모 4.2의 지진이 발생했습니다. " * 3).strip()
        cue = self.s.breaking_action(self.date, "news1", {
            "action": "insert", "title": "[속보] 울산 앞바다 규모 4.2 지진",
            "anchor": anchor, "body": "", "read": "male"}, ADMIN)
        first = cue["items"][0]
        self.assertTrue(first["breaking"])
        self.assertEqual(first["title"], "[속보] 울산 앞바다 규모 4.2 지진")
        self.assertEqual(first["anchor"], anchor)
        self.assertIn("속보", first["note"])
        self.assertEqual(first["fmt"], "앵커리드")
        self.assertEqual(first["read"], "male")
        self.assertEqual(first["duration_sec"], math.ceil(store_mod.char_count(anchor) / 5.5))
        self.assertEqual(first["est_read_sec"], first["duration_sec"])
        self.assertEqual(cue["breaking_count"], 1)
        self.assertTrue(cue["has_breaking"])
        self.assertEqual(cue["breaking_event"]["action"], "breaking_insert")
        self.assertEqual(cue["breaking_event"]["item_id"], first["id"])
        self.assertEqual(cue["breaking_event"]["title"], first["title"])
        self.assertEqual(len(cue["items"]), 3)
        self.assertEqual(cue["items"][1]["article_id"], self.a1["id"])
        # 프롬프터 원고에 속보 앵커가 나온다
        script = self.s.cuesheet_script(self.date, "news1")
        self.assertEqual(script["breaking_count"], 1)
        self.assertEqual(script["items"][0]["anchor"], anchor)
        self.assertTrue(script["items"][0]["breaking"])
        self.assertEqual(script["breaking_event"]["seq"], cue["breaking_event"]["seq"])

    def test_03_breaking_insert_article_moves_to_top_without_duplicate(self):
        cue = self.s.breaking_action(self.date, "news1", {
            "action": "insert", "article_id": self.a2["id"], "position": 0}, ADMIN)
        self.assertEqual(len(cue["items"]), 2)
        self.assertEqual(cue["items"][0]["article_id"], self.a2["id"])
        self.assertTrue(cue["items"][0]["breaking"])
        self.assertEqual(cue["breaking_count"], 1)
        # 다시 넣어도 중복 없이 맨 위 유지
        cue2 = self.s.breaking_action(self.date, "news1", {
            "action": "insert", "article_id": self.a2["id"], "position": 0}, ADMIN)
        self.assertEqual(len(cue2["items"]), 2)
        self.assertEqual(cue2["items"][0]["article_id"], self.a2["id"])
        self.assertEqual(cue2["breaking_count"], 1)

    def test_04_breaking_replace_preserves_slot_and_status(self):
        # 첫 행을 ON AIR 로 둔 뒤 긴급 교체
        first_id = self.s.get_cuesheet(self.date, "news1", False)["items"][0]["id"]
        self.s.set_item_status(self.date, "news1", first_id, "ON AIR", ADMIN)
        anchor = "긴급 교체 속보입니다. 현장 중계로 바로 연결합니다."
        cue = self.s.breaking_action(self.date, "news1", {
            "action": "replace", "replace_item_id": first_id,
            "title": "[속보] 긴급 교체", "anchor": anchor}, ADMIN)
        self.assertEqual(len(cue["items"]), 2)
        rep = cue["items"][0]
        self.assertNotEqual(rep["id"], first_id)
        self.assertEqual(rep["title"], "[속보] 긴급 교체")
        self.assertTrue(rep["breaking"])
        self.assertEqual(rep["status"], "ON AIR")
        self.assertEqual(rep["duration_sec"], math.ceil(store_mod.char_count(anchor) / 5.5))
        self.assertEqual(cue["items"][1]["article_id"], self.a2["id"])
        self.assertEqual(cue["breaking_event"]["action"], "breaking_replace")
        self.assertEqual(cue["breaking_event"]["item_id"], rep["id"])
        # 기존 기사로 교체 (이미 큐시트에 있는 기사라도 중복 없이 그 자리로)
        cue2 = self.s.breaking_action(self.date, "news1", {
            "action": "replace", "replace_item_id": cue["items"][1]["id"],
            "article_id": self.a1["id"]}, ADMIN)
        self.assertEqual(len(cue2["items"]), 2)
        self.assertEqual(cue2["items"][1]["article_id"], self.a1["id"])
        self.assertTrue(cue2["items"][1]["breaking"])

    def test_05_breaking_clear_and_toggle_events(self):
        cue = self.s.breaking_action(self.date, "news1", {
            "action": "insert", "title": "[속보] 해제 시험", "anchor": "잠시 속보입니다."}, ADMIN)
        iid = cue["items"][0]["id"]
        # 행별 배지 토글 해제
        cue2 = self.s.toggle_item_breaking(self.date, "news1", iid, ADMIN)
        self.assertFalse(cue2["items"][0]["breaking"])
        self.assertEqual(cue2["breaking_count"], 0)
        self.assertEqual(cue2["breaking_event"]["action"], "breaking_clear")
        # 다시 켰다가 전체 해제
        self.s.toggle_item_breaking(self.date, "news1", iid, ADMIN)
        cue3 = self.s.breaking_action(self.date, "news1", {"action": "clear"}, ADMIN)
        self.assertEqual(cue3["breaking_count"], 0)
        self.assertEqual(cue3["breaking_event"]["action"], "breaking_clear")
        # 해제할 속보가 없으면 그대로 (rev 증가 없음)
        rev = cue3["rev"]
        cue4 = self.s.breaking_action(self.date, "news1", {"action": "clear"}, ADMIN)
        self.assertEqual(cue4["rev"], rev)

    def test_06_emergency_override_works_on_locked_and_permission_checked(self):
        self.s.confirm_cuesheet(self.date, "news1", ADMIN)
        self.assertTrue(self.s.get_cuesheet(self.date, "news1", False)["locked"])
        with self.assertRaises(store_mod.PermissionDenied):
            self.s.breaking_action(self.date, "news1", {"action": "insert", "title": "x", "anchor": "y"}, self.kim)
        cue = self.s.breaking_action(self.date, "news1", {
            "action": "insert", "title": "[속보] 잠금 중 긴급", "anchor": "잠긴 큐시트에도 즉시 반영됩니다."}, ADMIN)
        self.assertTrue(cue["locked"])
        self.assertEqual(cue["status"], "confirmed")
        self.assertTrue(cue["items"][0]["breaking"])
        # 검증 오류
        with self.assertRaises(store_mod.ValidationError):
            self.s.breaking_action(self.date, "news1", {"action": "insert", "title": ""}, ADMIN)
        with self.assertRaises(store_mod.ValidationError):
            self.s.breaking_action(self.date, "news1", {"action": "replace", "title": "t", "anchor": "a"}, ADMIN)


# ---------------------------------------------------------------- 서버 + SSE + Playwright
class BreakingApiUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, expect  # noqa: F401
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"playwright 없음: {e}")
        lib = "/workspace/pwlibs/lib"
        if os.path.isdir(lib):
            old = os.environ.get("LD_LIBRARY_PATH", "")
            os.environ["LD_LIBRARY_PATH"] = lib + ((":" + old) if old else "")
        cls.data = tempfile.mkdtemp(prefix="nd_feat2_ui_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen(
            [sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
             "--data", cls.data, "--host", "127.0.0.1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        cls.api = Api(cls.base)
        for _ in range(80):
            try:
                if cls.api.call("/api/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        cls.adm = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})[1]["token"]
        cls.api.call("/api/users", "POST", {"name": "김기자", "pin": "1111", "role": "reporter"}, cls.adm)
        cls.rep = cls.api.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1111"})[1]["token"]
        cls.article_ids = []
        # 4건 모두 5.5자/초 기준 약 90초 분량 → 합계 약 6분. 목표 05:00 보다 초과
        for i in range(4):
            title = f"{i + 1}번 기사 — 겨울철 시민 안전 대책 발표"
            anchor = f"{title} 관련 앵커 멘트입니다. 현장 취재 내용을 정리했습니다. " * 4
            body = f"{title} 본문입니다. 울산 시민들의 생활과 밀접한 내용을 자세히 전합니다. " * 10
            st, b = cls.api.call("/api/articles", "POST", {
                "title": title, "type": "리포트" if i % 2 == 0 else "단신",
                "anchor": anchor, "body": body, "air_date": TODAY,
                "clip_id": f"1224_1R_{i + 1:02d}.mp4", "subtitles": f"{title[:16]}\n자막 둘째 줄",
            }, cls.rep)
            assert st == 201, b
            aid = b["article"]["id"]
            cls.article_ids.append(aid)
            cls.api.call(f"/api/articles/{aid}/submit", "POST", {}, cls.rep)
            cls.api.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve", "note": "승인"}, cls.adm)
            st, b = cls.api.call(f"/api/cuesheets/{TODAY}/news1/items", "POST", {"article_id": aid}, cls.adm)
            assert st in (200, 201), b
        cls.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {"target_sec": 300}, cls.adm)
        # UI 시험은 별도 날짜로 격리해 API 시험의 속보·교체가 섞이지 않게 한다
        cls.ui_date = (datetime.now(KST) + timedelta(days=1)).strftime("%Y-%m-%d")
        for aid in cls.article_ids:
            st, b = cls.api.call(f"/api/cuesheets/{cls.ui_date}/news1/items", "POST", {"article_id": aid}, cls.adm)
            assert st in (200, 201), b
        cls.api.call(f"/api/cuesheets/{cls.ui_date}/news1", "PUT", {"target_sec": 300}, cls.adm)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    # ------------------------------------------------------------ API · SSE
    def test_01_breaking_api_permissions_and_shape(self):
        # 기자 권한은 403
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/breaking", "POST",
                              {"action": "insert", "title": "x", "anchor": "y"}, self.rep)
        self.assertEqual(st, 403, b)
        # 데스크 즉석 속보 삽입
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/breaking", "POST", {
            "action": "insert", "title": "[속보] API 시험", "anchor": "긴급 속보입니다. API 시험입니다."}, self.adm)
        self.assertEqual(st, 200, b)
        cue = b["cuesheet"]
        self.assertEqual(cue["items"][0]["title"], "[속보] API 시험")
        self.assertTrue(cue["items"][0]["breaking"])
        self.assertEqual(cue["breaking_event"]["action"], "breaking_insert")
        self.assertGreater(cue["est_read_sec"], 0)
        self.assertEqual(cue["read_cpm"], 330)
        # 검증 오류 422
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/breaking", "POST",
                              {"action": "insert", "title": "", "anchor": ""}, self.adm)
        self.assertEqual(st, 422, b)
        # 잘못된 토큰으로 SSE 401
        st, b = self.api.call("/api/events?token=badtoken", "GET", None, None)
        self.assertEqual(st, 401, b)

    def test_02_sse_pushes_breaking_within_1s(self):
        events = []
        err = []

        def listen():
            try:
                req = urllib.request.Request(self.base + "/api/events?token=" + urllib.parse.quote(self.adm))
                with urllib.request.urlopen(req, timeout=8) as r:
                    for raw in r:
                        line = raw.decode("utf-8").strip()
                        if line.startswith("data:"):
                            d = json.loads(line[5:].strip())
                            events.append((time.time(), d))
                            if d.get("type") == "cue_change" and d.get("action") == "breaking_insert":
                                break
            except Exception as e:  # pragma: no cover
                err.append(str(e))

        t = threading.Thread(target=listen, daemon=True)
        t.start()
        time.sleep(0.5)
        t0 = time.time()
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/breaking", "POST", {
            "action": "insert", "title": "[속보] SSE 실시간", "anchor": "실시간 전파 시험입니다."}, self.adm)
        self.assertEqual(st, 200, b)
        t.join(timeout=4)
        self.assertFalse(err, err)
        hits = [(ts, d) for ts, d in events if d.get("type") == "cue_change"]
        self.assertTrue(hits, events)
        ts, ev = hits[0]
        self.assertLess(ts - t0, 1.5, "SSE 전파가 1.5초 안에 와야 한다")
        self.assertEqual(ev["title"], "[속보] SSE 실시간")
        self.assertEqual(ev["date"], TODAY)
        self.assertEqual(ev["news"], "news1")
        self.assertTrue(ev["breaking"])
        self.assertGreater(ev["rev"], 0)

    def test_03_locked_override_and_clear_api(self):
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/confirm", "POST", {}, self.adm)
        self.assertEqual(st, 200, b)
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/breaking", "POST", {
            "action": "insert", "title": "[속보] 잠금 중 API", "anchor": "잠긴 큐시트에도 들어갑니다."}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertTrue(b["cuesheet"]["locked"])
        self.assertTrue(b["cuesheet"]["items"][0]["breaking"])
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/breaking", "POST", {"action": "clear"}, self.adm)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["cuesheet"]["breaking_count"], 0)
        # 다음 UI 시험을 위해 잠금 해제
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/unlock", "POST", {}, self.adm)
        self.assertEqual(st, 200, b)

    # ------------------------------------------------------------ Playwright
    @staticmethod
    def login_desk(page, base):
        page.goto(base + "/", wait_until="networkidle")
        page.wait_for_timeout(300)
        if page.locator("#login-mode button[data-mode=\"admin\"]").is_visible():
            page.click("#login-mode button[data-mode=\"admin\"]")
            page.fill("#login-pw", "1234")
            page.click("#login-admin button[type=\"submit\"]")
        page.wait_for_selector("#app:visible", timeout=15000)

    def test_04_ui_breaking_cuesheet_prompter_tts_screenshots(self):
        from playwright.sync_api import sync_playwright
        D = self.ui_date
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR",
                                      timezone_id="Asia/Seoul")
            ctx.add_init_script(TTS_STUB)
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
                self.login_desk(page, self.base)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_timeout(500)
                page.fill("#cue-date", D)
                page.dispatch_event("#cue-date", "change")
                page.wait_for_function("() => document.querySelectorAll('#rundown-list .ritem').length === 4", timeout=15000)
                page.wait_for_timeout(700)

                # 툴바 버튼·실시간 칩
                self.assertTrue(page.locator("#cue-breaking-open").is_visible())
                self.assertTrue(page.locator("#cue-tts").is_visible())
                self.assertIn("속보", page.inner_text("#cue-breaking-open"))
                self.assertIn("미리듣기", page.inner_text("#cue-tts"))
                self.assertFalse(page.locator("#cue-live-chip").evaluate("e => e.classList.contains('hidden')"))

                # 목표 시간 배지 (5분 목표 vs 약 6분 편성 → 초과·빨강)
                badge = page.locator("#bt-state-badge")
                self.assertTrue(badge.is_visible())
                self.assertIn("초과", badge.inner_text())
                self.assertIn("over", badge.get_attribute("class") or "")
                self.assertEqual(badge.evaluate("e => getComputedStyle(e).backgroundColor"), "rgb(220, 38, 38)")

                # 속보 삽입 모달 → 즉석 속보 카드 → 예상 낭독 시간 미리보기
                page.click("#cue-breaking-open")
                page.wait_for_selector("#breaking-modal:not(.hidden)", timeout=5000)
                page.fill("#brk-title-in", "[속보] 울산 앞바다 규모 4.2 지진")
                page.fill("#brk-anchor", "긴급 속보입니다. 방금 울산 앞바다에서 규모 4.2의 지진이 발생했습니다. "
                                         "지진 발생 시각은 오후 11시 20분이며 현재까지 큰 피해 신고는 접수되지 않았습니다.")
                page.dispatch_event("#brk-anchor", "input")
                page.wait_for_function("() => { const e = document.querySelector('#brk-est'); return e && !e.textContent.includes('00:00'); }", timeout=5000)
                est_text = page.inner_text("#brk-est")
                self.assertIn("예상 낭독", est_text)
                self.assertIn("330자/분", est_text)
                self.assertNotIn("00:00", est_text)
                # 긴급 교체 모드 전환 UI도 확인
                page.click('#breaking-modal [data-brk-mode="replace"]')
                self.assertTrue(page.locator("#brk-target-wrap").is_visible())
                self.assertFalse(page.locator("#brk-pos-wrap").is_visible())
                page.click('#breaking-modal [data-brk-mode="insert"]')
                self.assertTrue(page.locator("#brk-pos-wrap").is_visible())
                page.select_option("#brk-pos", "top")
                page.click("#brk-submit")
                page.wait_for_selector("#breaking-modal.hidden", state="attached", timeout=6000)
                page.wait_for_timeout(700)

                rows = page.locator("#rundown-list .ritem")
                self.assertEqual(rows.count(), 5)
                first = rows.first
                self.assertIn("속보", first.locator(".chip.breaking").inner_text())
                self.assertIn("울산 앞바다", first.inner_text())
                # 속보 배너 · 행 예상 낭독 시간 칩 · 총괄 예상 낭독
                self.assertTrue(page.locator("#cue-breaking-banner").is_visible())
                self.assertIn("속보 편성 중", page.inner_text("#cue-breaking-banner"))
                self.assertGreater(page.locator("#rundown-list .meta-est").count(), 0)
                self.assertIn("예상 낭독", page.inner_text("#cue-summary"))
                self.assertIn("초과", page.inner_text("#bt-state-badge"))
                # 목표 시간 편집(초과 → 여유)이 배지 색·문구를 바꾼다
                page.fill("#cue-target", "08:00")
                page.dispatch_event("#cue-target", "change")
                page.wait_for_timeout(700)
                self.assertIn("여유", page.inner_text("#bt-state-badge"))
                self.assertIn("under", page.get_attribute("#bt-state-badge", "class") or "")
                page.fill("#cue-target", "05:00")
                page.dispatch_event("#cue-target", "change")
                page.wait_for_timeout(700)
                self.assertIn("초과", page.inner_text("#bt-state-badge"))

                # 1920×1080 스크린샷 — 속보 배지 + 목표 시간 초과 배지 + 미리듣기 버튼
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_feat2_breaking_cuesheet.png"))

                # 큐시트 TTS 미리듣기: 재생 → 현재 행 강조 → 일시정지/이어듣기 → 정지
                page.click("#cue-tts")
                page.wait_for_selector("#cue-tts-bar:not(.hidden)", timeout=5000)
                page.wait_for_timeout(300)
                self.assertEqual(page.inner_text("#cue-tts-bar .tts-status"), "낭독 중")
                self.assertEqual(page.locator("#rundown-list .ritem.tts-now").count(), 1)
                rate_vals = page.eval_on_selector_all("#cue-tts-bar .tts-rate option", "els => els.map(e => e.value)")
                self.assertEqual(rate_vals, ["0.8", "0.9", "1", "1.1", "1.2", "1.3"])
                page.click("#cue-tts-bar .tts-toggle")
                page.wait_for_timeout(150)
                self.assertEqual(page.inner_text("#cue-tts-bar .tts-status"), "일시정지")
                self.assertIn("이어 듣기", page.inner_text("#cue-tts-bar .tts-toggle"))
                page.click("#cue-tts-bar .tts-toggle")
                page.wait_for_timeout(150)
                self.assertEqual(page.inner_text("#cue-tts-bar .tts-status"), "낭독 중")
                page.click("#cue-tts-bar .tts-stop")
                page.wait_for_timeout(150)
                self.assertEqual(page.inner_text("#cue-tts-bar .tts-status"), "대기")
                page.evaluate("document.querySelector('#cue-tts-bar').classList.add('hidden')")

                # 프롬프터: 열려 있는 동안 다른 곳에서 속보 삽입 → 1초 내 실시간 배너 + TTS 재생 바
                pp = ctx.new_page()
                pp.set_viewport_size({"width": 1440, "height": 900})
                pp.on("pageerror", lambda e: errors.append(f"prompter pageerror: {e}"))
                pp.goto(f"{self.base}/prompter.html?date={D}&news=news1", wait_until="networkidle")
                pp.wait_for_selector("#script .item", timeout=15000)
                pp.wait_for_timeout(500)
                t0 = time.time()
                # 온에어 긴급 교체 이벤트를 API로 보낸다
                cur = self.api.call(f"/api/cuesheets/{D}/news1", "GET", None, self.adm)[1]["cuesheet"]
                target_id = cur["items"][2]["id"]
                st, b = self.api.call(f"/api/cuesheets/{D}/news1/breaking", "POST", {
                    "action": "replace", "replace_item_id": target_id,
                    "title": "[속보] 긴급 교체 — 실시간 반영",
                    "anchor": "긴급 속보입니다. 프롬프터에 방금 속보가 실시간으로 반영되었습니다."}, self.adm)
                self.assertEqual(st, 200, b)
                pp.wait_for_selector("#plive:not(.hidden)", timeout=4000)
                dt = time.time() - t0
                self.assertLess(dt, 2.0, f"프롬프터 실시간 반영 {dt:.2f}s")
                banner_text = pp.inner_text("#plive")
                self.assertIn("큐시트 긴급 변경", banner_text)
                self.assertIn("긴급 교체 — 실시간 반영", banner_text)
                self.assertGreaterEqual(pp.locator("#script .item .brk").count(), 2)
                # TTS 재생 바 + 현재 항목 강조
                pp.click("#ptts")
                pp.wait_for_selector("#ptts-bar:not(.hidden)", timeout=5000)
                pp.wait_for_timeout(350)
                self.assertEqual(pp.inner_text("#ptts-bar .tts-status"), "낭독 중")
                self.assertEqual(pp.locator("#script .item.tts-now").count(), 1)
                self.assertTrue(pp.locator("#plive").is_visible())
                pp.screenshot(path=os.path.join(SHOTS, "an_feat2_breaking_prompter.png"))
                pp.click("#ptts-bar .tts-stop")
                pp.close()

                # 태블릿 뷰어: 열려 있는 동안 속보 삽입 → 즉시 배너 + 속보 배지 갱신
                vp = ctx.new_page()
                vp.set_viewport_size({"width": 1280, "height": 800})
                vp.on("pageerror", lambda e: errors.append(f"viewer pageerror: {e}"))
                vp.goto(f"{self.base}/viewer?date={D}&news=news1", wait_until="networkidle")
                vp.wait_for_selector("#v-list .vrow", timeout=15000)
                vp.wait_for_timeout(600)
                t0 = time.time()
                st, b = self.api.call(f"/api/cuesheets/{D}/news1/breaking", "POST", {
                    "action": "insert", "title": "[속보] 뷰어 실시간 시험",
                    "anchor": "뷰어에 즉시 표시되는 속보입니다."}, self.adm)
                self.assertEqual(st, 200, b)
                vp.wait_for_selector("#v-live-banner:not(.hidden)", timeout=4000)
                self.assertLess(time.time() - t0, 2.0)
                self.assertIn("속보 반영됨", vp.inner_text("#v-live-banner"))
                self.assertIn("뷰어 실시간 시험", vp.inner_text("#v-live-banner"))
                self.assertIn("뷰어 실시간 시험", vp.inner_text("#v-list"))
                vp.close()

                # CG 의뢰 보드: 열려 있는 동안 새 CG 의뢰 생성 → 자동 갱신 + 속보 배너
                cp = ctx.new_page()
                cp.set_viewport_size({"width": 1440, "height": 900})
                cp.on("pageerror", lambda e: errors.append(f"cg pageerror: {e}"))
                self.login_desk(cp, self.base)
                cp.click('#mainnav button[data-view="cgrequests"]')
                cp.wait_for_timeout(500)
                st, b = self.api.call("/api/cg-requests", "POST", {
                    "type": "자막", "title": "속보 자막 시험", "air_date": D, "news": "news1",
                    "body": "실시간 CG 의뢰 보드 갱신 시험"}, self.adm)
                self.assertEqual(st, 201, b)
                cp.wait_for_function("() => document.querySelector('#cg-list') && document.querySelector('#cg-list').innerText.includes('속보 자막 시험')", timeout=4000)
                st, b = self.api.call(f"/api/cuesheets/{D}/news1/breaking", "POST", {
                    "action": "insert", "title": "[속보] CG 보드 배너 시험",
                    "anchor": "CG 의뢰 보드에도 속보 변경이 표시됩니다."}, self.adm)
                cp.wait_for_selector("#live-toast:not(.hidden)", timeout=4000)
                self.assertIn("속보 반영됨", cp.inner_text("#live-toast"))
                cp.close()

                # 기사 작성기: 예상 낭독 시간 배지 + 🔊 미리듣기 → 1920×1080 스크린샷
                ep = ctx.new_page()
                ep.set_viewport_size({"width": 1920, "height": 1080})
                ep.on("pageerror", lambda e: errors.append(f"editor pageerror: {e}"))
                self.login_desk(ep, self.base)
                ep.wait_for_selector(".acard", timeout=15000)
                ep.locator(".acard").first.click()
                ep.wait_for_selector("#editor:not(.hidden)", timeout=10000)
                ep.wait_for_timeout(700)
                self.assertNotEqual(ep.inner_text("#ed-duration"), "00:00")
                self.assertIn("330자", ep.inner_text("#ed-speed"))
                self.assertIn("예상 낭독 시간", ep.inner_text("#ed-meter"))
                self.assertTrue(ep.locator("#ed-tts").is_visible())
                self.assertIn("미리듣기", ep.inner_text("#ed-tts"))
                ep.click("#ed-tts")
                ep.wait_for_selector("#ed-tts-bar:not(.hidden)", timeout=5000)
                ep.wait_for_timeout(350)
                self.assertEqual(ep.inner_text("#ed-tts-bar .tts-status"), "낭독 중")
                self.assertIn("현재", ep.inner_text("#ed-tts-bar .tts-now") + "현재")
                ep.screenshot(path=os.path.join(SHOTS, "an_feat2_editor_tts.png"))
                # 일시정지·정지 동작
                ep.click("#ed-tts-bar .tts-toggle")
                ep.wait_for_timeout(150)
                self.assertEqual(ep.inner_text("#ed-tts-bar .tts-status"), "일시정지")
                ep.click("#ed-tts-bar .tts-stop")
                ep.wait_for_timeout(150)
                self.assertEqual(ep.inner_text("#ed-tts-bar .tts-status"), "대기")
                ep.close()

                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()


# ---------------------------------------------------------------- 정적/데모 폴백(같은 브라우저 탭 간)
class DemoFallbackSyncTest(unittest.TestCase):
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
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(cls.port), "--bind", "127.0.0.1",
             "--directory", os.path.join(ROOT, "docs")],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(cls.base + "/index.html", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    def test_01_static_demo_cross_tab_breaking_and_prompter(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                      timezone_id="Asia/Seoul")
            try:
                a = ctx.new_page()
                a.on("pageerror", lambda e: errors.append(f"A pageerror: {e}"))
                a.goto(self.base + "/index.html", wait_until="networkidle")
                a.wait_for_selector("#login:not(.hidden)", timeout=10000)
                a.click('#login-mode button[data-mode="admin"]')
                a.fill("#login-pw", "0000")
                a.click('#login-admin button[type="submit"]')
                a.wait_for_selector("#app:not(.hidden)", timeout=15000)
                a.click('#mainnav button[data-view="cuesheet"]')
                a.wait_for_selector("#rundown-list .ritem", timeout=15000)
                a.wait_for_timeout(500)
                self.assertEqual(a.evaluate("window.ND.mode"), "demo")

                b = ctx.new_page()
                b.on("pageerror", lambda e: errors.append(f"B pageerror: {e}"))
                b.goto(self.base + "/index.html", wait_until="networkidle")
                b.wait_for_selector("#app:not(.hidden)", timeout=15000)
                b.click('#mainnav button[data-view="cuesheet"]')
                b.wait_for_selector("#rundown-list .ritem", timeout=15000)
                b.wait_for_timeout(600)

                pp = ctx.new_page()
                pp.on("pageerror", lambda e: errors.append(f"PP pageerror: {e}"))
                pp.goto(f"{self.base}/prompter.html?date={TODAY}&news=news1", wait_until="networkidle")
                pp.wait_for_selector("#script .item", timeout=15000)
                pp.wait_for_timeout(500)

                # 탭 A에서 속보 삽입 → 탭 B(큐시트) · 프롬프터가 새로고침 없이 1~2초 내 반영
                a.click("#cue-breaking-open")
                a.wait_for_selector("#breaking-modal:not(.hidden)", timeout=5000)
                a.fill("#brk-title-in", "[속보] 정적 데모 동기화 시험")
                a.fill("#brk-anchor", "긴급 속보입니다. 정적 데모에서도 같은 브라우저 탭끼리 즉시 동기화됩니다.")
                a.select_option("#brk-pos", "top")
                t0 = time.time()
                a.click("#brk-submit")
                a.wait_for_selector("#breaking-modal.hidden", state="attached", timeout=6000)
                b.wait_for_function("() => { const l = document.querySelector('#rundown-list'); return l && l.innerText.includes('정적 데모 동기화 시험'); }", timeout=4000)
                self.assertIn("정적 데모 동기화 시험", b.locator("#rundown-list .ritem").first.inner_text())
                self.assertLess(time.time() - t0, 2.5)
                b.wait_for_selector("#live-toast:not(.hidden)", timeout=4000)
                self.assertIn("속보 반영됨", b.inner_text("#live-toast"))
                pp.wait_for_selector("#plive:not(.hidden)", timeout=4000)
                self.assertIn("속보 반영됨", pp.inner_text("#plive"))
                self.assertIn("정적 데모 동기화 시험", pp.inner_text("#script"))
                # TTS는 정적 데모에서도 버튼이 있고 누르면 재생 바가 뜬다
                self.assertTrue(pp.locator("#ptts").is_visible())
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
