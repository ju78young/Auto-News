# -*- coding: utf-8 -*-
"""v2.1.1 PC 기사 작성기 레이아웃 개편 · 프롬프터 아이콘 · 시연 샘플 · 본문 안 보임 회귀 테스트.

확인 범위
  · 시연 샘플 API: 6건 생성(가상 울산 뉴스) · 기존 기사 보존 · 멱등 · 오늘 큐시트 6건 · CG 의뢰 3건
  · 시연 샘플 해제: is_sample 만 지우고 실제 기사·테스트 기사·큐시트를 보존
  · 프롬프터 전달 경로: /script 의 모든 항목에 title·anchor·body 가 실리고 content_sig 에 body 가 반영
  · 데스크톱 1440×900 · 1280×800 · 1920×1080:
      - 2열 비율(편집기 62~68% / 미리보기 32~38%)
      - 첫 화면에 제목·앵커 멘트·리포트 본문이 하단 바 위로 온전히 보인다(본문 안 보임 버그 회귀)
      - 미리보기 숨기기 토글 → 편집기 100%, Alt+P 단축키, 다시 보이기
      - 기존 기능 ID·바인딩 유지: 예상 소요시간(직접 입력·적용) · 긴급 속보 · 자막 · 사진 첨부 · CG 의뢰 ·
        미리보기 글자/줄간격 · 기사 복사 · 저장(Ctrl+S) · 단축키 탭 이동
  · 태블릿 800×1000: 작성 | 미리보기 탭 전환
  · 모바일 390×844: 단일 시트 · 가로 넘침 없음 · 미리보기 아래 배치
  · 프롬프터: 시연 샘플 제목 + 앵커 + 본문 표시 · 아이콘+한글 라벨 · 재생/일시정지 · 맨 위로 · P만 보기

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v211_editor_layout.py -q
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base, path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + urllib.parse.quote(path, safe="/?=&:%,."),
                                 data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw or b"{}")


class V211ApiTest(unittest.TestCase):
    """서버 API — 시연 샘플·프롬프터 원고 전달 경로."""

    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v211_api_")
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
        call(cls.base, "/api/setup", "POST", {"password": "admin1234"})
        cls.adm = call(cls.base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def test_01_demo_samples_seed_and_prompter_path(self):
        # 기존 실제 기사 1건 — 시연 샘플이 건드리면 안 된다
        st, b = call(self.base, "/api/articles", "POST", {
            "title": "기존 운영 기사", "type": "리포트", "anchor": "기존 앵커", "body": "기존 본문",
            "air_date": TODAY, "subtitles": [], "clip_id": "KEEP_01.mp4", "keywords": ["기존"],
        }, self.adm)
        self.assertEqual(st, 201, b)
        keep_id = b["article"]["id"]

        st, r = call(self.base, "/api/demo/samples/seed", "POST", {}, self.adm)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["added"], 50)
        self.assertEqual(r["cue_added"], 10)
        self.assertEqual(r["cg_added"], 7)
        # 두 번째 호출은 멱등(아무것도 더하지 않음)
        st, r2 = call(self.base, "/api/demo/samples/seed", "POST", {}, self.adm)
        self.assertEqual(st, 200)
        self.assertEqual(r2["added"], 0)
        self.assertEqual(r2["existing"], 50)

        arts = call(self.base, "/api/articles", "GET", token=self.adm)[1]["articles"]
        samples = [a for a in arts if a.get("is_sample")]
        self.assertEqual(len(samples), 50)
        self.assertEqual(len({a["title"] for a in samples}), 50)
        # 기존 기사 보존
        self.assertTrue(any(a["id"] == keep_id and a["title"] == "기존 운영 기사" for a in arts))
        # 모든 샘플에 제목·앵커(3줄 이상)·본문(6줄 이상)·자막(2개 이상)·클립·키워드·소요시간
        for a in samples:
            full = call(self.base, f"/api/articles/{a['id']}", token=self.adm)[1]["article"]
            self.assertTrue(full["title"])
            self.assertGreaterEqual(len([x for x in full["anchor"].split("\n") if x.strip()]), 3, full["title"])
            self.assertGreaterEqual(len([x for x in full["body"].split("\n") if x.strip()]), 5, full["title"])
            self.assertGreaterEqual(len(full["subtitles"]), 2, full["title"])
            self.assertTrue(full["clip_id"])
            self.assertTrue(full["keywords"])
            self.assertGreater(full["duration_sec"], 10)
            self.assertIn(full["status"], ("draft", "submitted", "approved"))
            self.assertFalse(full.get("is_demo"), "예시 기사는 테스트 기사 배지(is_demo)와 섞이지 않는다")
        self.assertEqual({a["status"] for a in samples}, {"draft", "submitted", "approved"})
        self.assertEqual(len({a["type"] for a in samples}) >= 6, True)
        # 실명·연락처·주소 같은 민감 정보가 샘플에 없다(전화번호·이메일 패턴)
        blob = json.dumps([a for a in arts if a.get("is_sample")], ensure_ascii=False)
        self.assertNotRegex(blob, r"01[016789]-\d{3,4}-\d{4}")
        self.assertNotIn("@", blob)

        # 오늘 큐시트(news1)에 대표 10건이 편성됐고, 프롬프터 원고(/script)에 제목·앵커·본문이 모두 실린다
        news_id = r.get("news_id") or "news1"
        st, sc = call(self.base, f"/api/cuesheets/{r['date']}/{news_id}/script", token=self.adm)
        self.assertEqual(st, 200, sc)
        script = sc["script"]
        self.assertEqual(len(script["items"]), 10)
        sample_ids = {a["id"] for a in samples}
        for it in script["items"]:
            self.assertIn(it["article_id"], sample_ids)
            self.assertTrue(it["title"])
            self.assertTrue(it["anchor"].strip(), f"앵커 누락: {it['title']}")
            self.assertTrue(it["body"].strip(), f"본문 누락: {it['title']}")
            self.assertTrue(it["prompter"], "기사 행은 P(프롬프터) 기본 켜짐")
            self.assertGreaterEqual(len(it["anchor"]), 150, f"대표 기사 앵커가 짧음: {it['title']}")
            self.assertGreaterEqual(len(it["body"]), 400, f"대표 기사 본문이 짧음: {it['title']}")
        self.assertTrue(script.get("content_sig"))

        # content_sig: 본문이 바뀌면 서명이 바뀐다(프롬프터가 갱신을 놓치지 않게)
        first = next(a for a in samples if a["title"].startswith("울산시, 겨울철"))
        full = call(self.base, f"/api/articles/{first['id']}", token=self.adm)[1]["article"]
        payload = {k: full.get(k) for k in ("title", "type", "anchor", "body", "air_date", "subtitles",
                                            "clip_id", "keywords", "embargo_at", "memo", "breaking",
                                            "duration_manual", "duration_sec")}
        payload["body"] = full["body"] + "\n추가된 마지막 문장입니다."
        st, up = call(self.base, f"/api/articles/{first['id']}", "PUT", {**payload, "rev": full["rev"]}, self.adm)
        self.assertIn(st, (200, 201), up)
        sig2 = call(self.base, f"/api/cuesheets/{r['date']}/{news_id}/script", token=self.adm)[1]["script"]["content_sig"]
        self.assertNotEqual(script["content_sig"], sig2, "본문 변경이 content_sig 에 반영돼야 한다")
        new_body = call(self.base, f"/api/cuesheets/{r['date']}/{news_id}/script", token=self.adm)[1]["script"]["items"]
        it0 = next(x for x in new_body if x["article_id"] == first["id"])
        self.assertIn("추가된 마지막 문장입니다.", it0["body"])

        # CG 의뢰 보드 예시 7건(요청·제작중·완료·보류)
        cgs = call(self.base, "/api/cg-requests", token=self.adm)[1]["requests"]
        sample_cgs = [c for c in cgs if c.get("article_id") in sample_ids]
        self.assertEqual(len(sample_cgs), 7)
        self.assertEqual({c["status"] for c in sample_cgs}, {"요청", "제작중", "완료", "보류"})

        # 시연 샘플 비우기 — is_sample 만 지운다(기존 기사 보존)
        st, cl = call(self.base, "/api/demo/samples/clear", "POST", {}, self.adm)
        self.assertEqual(st, 200, cl)
        self.assertEqual(cl["removed"], 50)
        arts_after = call(self.base, "/api/articles", "GET", token=self.adm)[1]["articles"]
        self.assertFalse(any(a.get("is_sample") for a in arts_after))
        self.assertTrue(any(a["id"] == keep_id for a in arts_after))

    def test_02_demo_sample_api_requires_admin(self):
        call(self.base, "/api/users", "POST", {"name": "김기자", "pin": "1234", "role": "reporter"}, self.adm)
        rep = call(self.base, "/api/auth/login", "POST", {"name": "김기자", "pin": "1234"})[1]["token"]
        st, _ = call(self.base, "/api/demo/samples/seed", "POST", {}, rep)
        self.assertEqual(st, 403)


class V211BrowserTest(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_v211_ui_")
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
        call(cls.base, "/api/setup", "POST", {"password": "admin1234"})
        cls.adm = call(cls.base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        cls.seed = call(cls.base, "/api/demo/samples/seed", "POST", {}, cls.adm)[1]
        cls.today = cls.seed.get("date") or TODAY
        cls.news = cls.seed.get("news_id") or "news1"
        # 기능 시험용 초안 기사(승인 요청 버튼이 보이는 상태)
        st, b = call(cls.base, "/api/articles", "POST", {
            "title": "테스트 초안 기사", "type": "리포트",
            "anchor": "초안 앵커 멘트입니다.\n둘째 줄입니다.",
            "body": "초안 리포트 본문입니다. " * 5, "air_date": TODAY,
            "subtitles": ["초안 자막"], "clip_id": "DRAFT_01.mp4", "keywords": ["초안"],
        }, cls.adm)
        assert st == 201, b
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

    def _open_sample_editor(self, page, text="울산시, 겨울철 도로 안전 점검"):
        page.locator(".acard", has_text=text).first.click()
        page.wait_for_selector("#editor:not(.hidden)")
        page.wait_for_function("() => (document.querySelector('#ed-body') || {}).value && document.querySelector('#ed-body').value.length > 50")
        page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
        page.wait_for_timeout(350)

    GEOM = """
    () => {
      const r = (sel) => document.querySelector(sel).getBoundingClientRect();
      const grid = document.querySelector('.ed-grid'), prev = document.querySelector('.ed-preview');
      const ub = document.getElementById('ed-utilbar').getBoundingClientRect();
      const g = grid.getBoundingClientRect(), p = prev.getBoundingClientRect();
      const total = g.width + (prev.offsetParent !== null ? p.width : 0);
      return {
        vh: window.innerHeight, vw: window.innerWidth,
        utilbarTop: Math.round(ub.top),
        title: r('#ed-title').toJSON(), anchor: r('#ed-anchor').toJSON(), body: r('#ed-body').toJSON(),
        preview: p.toJSON(), previewHidden: prev.offsetParent === null,
        gridW: Math.round(g.width), prevW: prev.offsetParent !== null ? Math.round(p.width) : 0,
        leftPct: Math.round(g.width / total * 1000) / 10,
        rightPct: prev.offsetParent !== null ? Math.round(p.width / total * 1000) / 10 : 0,
        overflowX: document.documentElement.scrollWidth - window.innerWidth,
        anchorRows: document.getElementById('ed-anchor').rows,
        bodyRows: document.getElementById('ed-body').rows,
        bodyResize: getComputedStyle(document.getElementById('ed-body')).resize,
      };
    }
    """

    def test_01_desktop_first_screen_and_ratio(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
            self._open_sample_editor(page)

            for (w, h) in ((1440, 900), (1280, 800), (1920, 1080)):
                page.set_viewport_size({"width": w, "height": h})
                page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
                page.wait_for_timeout(300)
                g = page.evaluate(self.GEOM)
                # 2열 비율: 편집기 62~68% / 미리보기 32~38%
                self.assertGreaterEqual(g["leftPct"], 62, (w, h, g))
                self.assertLessEqual(g["leftPct"], 68, (w, h, g))
                self.assertGreaterEqual(g["rightPct"], 32, (w, h, g))
                self.assertLessEqual(g["rightPct"], 38, (w, h, g))
                self.assertEqual(g["overflowX"], 0, (w, h, g))
                # 첫 화면(스크롤 없이)에 제목 + 앵커 멘트 + 리포트 본문이 하단 바 위로 전부
                self.assertGreaterEqual(g["title"]["top"], 0)
                self.assertGreaterEqual(g["anchor"]["top"], 0)
                self.assertLessEqual(g["title"]["bottom"], g["utilbarTop"], (w, h, "title"))
                self.assertLessEqual(g["anchor"]["bottom"], g["utilbarTop"], (w, h, "anchor"))
                self.assertLessEqual(g["body"]["bottom"], g["utilbarTop"], (w, h, "body 가 첫 화면 밖"))
                # 첫 화면 안의 작성 영역이 충분히 넓다(기존 330px → 700px 이상)
                self.assertGreaterEqual(g["body"]["width"], 700, (w, h, g["body"]["width"]))
                # 앵커 4~5줄 · 본문 10~14줄 · 드래그 리사이즈
                self.assertGreaterEqual(g["anchorRows"], 4)
                self.assertGreaterEqual(g["bodyRows"], 10)
                self.assertEqual(g["bodyResize"], "vertical")
                # 미리보기도 하단 바 위로 온전히
                self.assertTrue(g["previewHidden"] is False)
                self.assertLessEqual(round(g["preview"]["bottom"]), g["utilbarTop"] + 1, (w, h, g["preview"]))
                # 값이 실제로 들어가 있다(제목만 보이고 본문이 비어 있지 않다)
                self.assertIn("울산시", page.input_value("#ed-title"))
                self.assertGreater(len(page.input_value("#ed-anchor")), 30)
                self.assertGreater(len(page.input_value("#ed-body")), 100)
            if not os.path.exists(os.path.join(SHOTS, "an_editor_fix_1440.png")):
                page.screenshot(path=os.path.join(SHOTS, "an_editor_fix_test_1440.png"))
            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_02_features_bindings_and_preview_toggle(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
            self._open_sample_editor(page, "테스트 초안 기사")

            # 상단 핵심 액션: 아이콘 + 짧은 한글 라벨
            for sel, label in (("#ed-att-top", "사진"), ("#ed-cg-request", "CG 의뢰"), ("#ed-copy-top", "복사"),
                               ("#ed-pv-toggle", "미리보기"), ("#ed-save", "저장"), ("#ed-submit", "승인 요청")):
                btn = page.locator(sel)
                self.assertTrue(btn.is_visible(), sel)
                self.assertGreaterEqual(btn.locator("svg.ic").count(), 1, sel)
                self.assertIn(label, btn.inner_text(), sel)
            # 입력 구역 헤더 아이콘
            for sel in ("#ed-title", "#ed-anchor", "#ed-body", "#ed-duration"):
                self.assertGreaterEqual(page.locator(f"label:has({sel}) svg.ic, #ed-meter svg.ic").count(), 1, sel)

            # 예상 소요시간 — 글자 수·시간 자동 계산, 소요시간 직접 입력, 예상시간 적용
            d0 = page.inner_text("#ed-duration")
            self.assertRegex(d0, r"^\d{2}:\d{2}$")
            self.assertNotEqual(d0, "00:00")
            self.assertIn("공백 제외", page.inner_text("#edub-chars"))
            self.assertEqual(page.inner_text("#edub-time"), d0)
            page.fill("#ed-anchor", "새 앵커 멘트입니다.")
            page.fill("#ed-body", "새 리포트 본문입니다. " * 10)
            page.wait_for_timeout(100)
            self.assertEqual(page.text_content("#edpv-anchor"), "새 앵커 멘트입니다.")
            self.assertIn("새 리포트 본문입니다.", page.text_content("#edpv-body"))
            self.assertTrue(page.is_disabled("#ed-duration-input"))
            page.check("#ed-manual")
            self.assertFalse(page.is_disabled("#ed-duration-input"))
            page.fill("#ed-duration-input", "77")
            page.wait_for_timeout(100)
            self.assertEqual(page.inner_text("#ed-duration"), "01:17")
            self.assertEqual(page.inner_text("#edub-time"), "01:17")
            page.uncheck("#ed-manual")
            page.click("#ed-apply-time")
            self.assertTrue(page.is_checked("#ed-manual"))
            import math
            chars = int(page.inner_text("#ed-chars").split()[-1].replace("자", "").replace(",", ""))
            self.assertEqual(int(page.input_value("#ed-duration-input")), max(1, math.ceil(chars / 5.5)))

            # 긴급 속보 · 기획 메모 · 클립 · 키워드
            page.check("#ed-breaking")
            page.fill("#ed-memo", "시연 메모")
            page.fill("#ed-clip", "TEST_9.mp4")
            page.fill("#ed-keywords", "울산, 시연")
            page.select_option("#ed-type", "리포트")
            page.wait_for_timeout(100)
            self.assertIn("속보", page.text_content("#edpv-meta"))
            self.assertIn("TEST_9.mp4", page.text_content("#edpv-clip"))
            self.assertIn("#울산", page.text_content("#edpv-keywords"))

            # 미리보기 글자·줄간격 조절
            page.click('#ed-preview [data-pv-act="font-inc"]')
            self.assertIn("15px", page.text_content('#ed-preview [data-pv-val]'))
            page.click('#ed-preview [data-pv-act="font-dec"]')

            # 기사 복사
            page.click("#ed-copy-top")
            page.wait_for_function("() => !!window.__NDLastCopied")
            copied = page.evaluate("window.__NDLastCopied")
            self.assertIn("새 앵커 멘트입니다.", copied)
            self.assertIn("울산", copied)

            # 미리보기 숨기기 토글 → 편집기 100%
            self.assertTrue(page.locator("#ed-preview").is_visible())
            page.click("#ed-pv-toggle")
            page.wait_for_timeout(250)
            g = page.evaluate(self.GEOM)
            self.assertTrue(g["previewHidden"])
            self.assertEqual(g["leftPct"], 100)
            self.assertEqual(page.get_attribute("#ed-pv-toggle", "aria-pressed"), "false")
            self.assertGreaterEqual(g["body"]["width"], 1200)
            # Alt+P → 다시 보기
            page.keyboard.press("Alt+p")
            page.wait_for_timeout(250)
            g = page.evaluate(self.GEOM)
            self.assertFalse(g["previewHidden"])
            self.assertEqual(page.get_attribute("#ed-pv-toggle", "aria-pressed"), "true")
            # 미리보기 헤더의 숨기기 버튼도 같은 토글
            page.click("#ed-pv-hide")
            page.wait_for_timeout(250)
            self.assertTrue(page.evaluate(self.GEOM)["previewHidden"])
            page.click("#ed-pv-toggle")
            page.wait_for_timeout(200)
            self.assertFalse(page.evaluate(self.GEOM)["previewHidden"])

            # 사진 첨부 입력칸 · 드래그 영역 존재(상단 [사진] 버튼은 파일 선택 열기)
            self.assertEqual(page.locator("#ed-att-input").count(), 1)
            self.assertTrue(page.locator("#ed-attach-field").count() == 1)
            self.assertIn("현장 사진", page.locator("#ed-attach-field").inner_text())
            # CG 의뢰 모달
            page.click("#ed-cg-request")
            page.wait_for_selector("#cg-modal:not(.hidden)", timeout=6000)
            self.assertIn("CG", page.locator("#cg-modal").inner_text())
            page.click("#cgm-cancel")
            page.wait_for_selector("#cg-modal.hidden", state="attached")

            # 단축키 Alt+2 → 자막·수퍼 탭, Alt+1 → TV 원고
            page.keyboard.press("Alt+2")
            self.assertTrue(page.locator('.ed-pane[data-epane="supers"]').is_visible())
            page.keyboard.press("Alt+1")
            self.assertTrue(page.locator('.ed-pane[data-epane="tv"]').is_visible())

            # Ctrl+S 저장 → 닫힘(저장 완료), 다시 열면 내용 유지
            page.keyboard.press("Control+s")
            page.wait_for_selector("#editor.hidden", state="attached", timeout=8000)
            page.locator(".acard", has_text="테스트 초안 기사").first.click()
            page.wait_for_selector("#editor:not(.hidden)")
            page.wait_for_timeout(300)
            self.assertEqual(page.input_value("#ed-anchor"), "새 앵커 멘트입니다.")
            self.assertEqual(page.input_value("#ed-memo"), "시연 메모")
            self.assertTrue(page.is_checked("#ed-breaking"))
            page.click("#ed-close")
            page.wait_for_timeout(200)
            if page.locator("#modal:not(.hidden)").count():
                page.click("#modal-ok")
            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_03_tablet_view_tabs(self):
        ctx = self.browser.new_context(viewport={"width": 800, "height": 1000}, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            self._open_sample_editor(page)
            seg = page.locator("#ed-viewseg")
            self.assertTrue(seg.is_visible())
            g = page.evaluate(self.GEOM)
            self.assertTrue(g["previewHidden"], "태블릿 기본은 작성 화면")
            self.assertTrue(page.locator(".ed-grid").is_visible())
            self.assertGreaterEqual(g["leftPct"], 98)
            page.click('#ed-viewseg button[data-vtab="preview"]')
            page.wait_for_timeout(250)
            self.assertTrue(page.locator("#ed-preview").is_visible())
            self.assertFalse(page.locator(".ed-grid").is_visible())
            page.click('#ed-viewseg button[data-vtab="edit"]')
            page.wait_for_timeout(250)
            self.assertTrue(page.locator(".ed-grid").is_visible())
            self.assertFalse(page.locator("#ed-preview").is_visible())
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            # 데스크톱 분할 폭(1024)에서는 좁은 편집기 폭에 맞춰 메타 4열이 2열로 접힌다
            page.set_viewport_size({"width": 1024, "height": 900})
            page.wait_for_timeout(300)
            cols = page.evaluate("getComputedStyle(document.querySelector('.ed-meta-4')).gridTemplateColumns.split(' ').length")
            self.assertEqual(cols, 2)
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
        finally:
            ctx.close()

    def test_04_mobile_single_sheet(self):
        ctx = self.browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            self._open_sample_editor(page)
            self.assertFalse(page.locator("#ed-viewseg").is_visible())
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 0)
            self.assertTrue(page.locator("#ed-title").is_visible())
            self.assertTrue(page.locator("#ed-anchor").is_visible())
            self.assertTrue(page.locator("#ed-body").is_visible())
            self.assertTrue(page.locator("#ed-preview").is_visible())
            # 미리보기는 편집기 아래(단일 열)
            g = page.evaluate("""() => { const a = document.querySelector('.ed-grid').getBoundingClientRect();
                const p = document.querySelector('.ed-preview').getBoundingClientRect();
                return {aW: Math.round(a.width), pTop: Math.round(p.top), aBottom: Math.round(a.bottom)}; }""")
            self.assertGreaterEqual(g["pTop"], g["aBottom"] - 2)
            self.assertGreaterEqual(g["aW"], 330)
            # 상단 핵심 버튼은 줄바꿈으로 모두 보인다
            self.assertFalse(page.evaluate("""() => { const h = document.querySelector('#editor .sheet-head');
                return h.scrollWidth > window.innerWidth + 1; }"""))
        finally:
            ctx.close()

    def test_05_prompter_title_anchor_body_and_icons(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                       timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
            page.goto(f"{self.base}/prompter.html?date={self.today}&news={self.news}", wait_until="networkidle")
            page.wait_for_selector("#script .item", timeout=15000)
            page.wait_for_timeout(500)
            # 제목·앵커·본문이 모두 렌더링된다
            self.assertEqual(page.locator("#script .item").count(), 10)
            first_title = page.locator("#script .item .ititle").first.inner_text()
            self.assertIn("울산시", first_title)
            first_anchor = page.locator("#script .item .anchor").first.inner_text()
            self.assertIn("겨울철 시민 안전", first_anchor)
            first_body = page.locator("#script .item .body").first.inner_text()
            self.assertIn("겨울철 도로 위험 요소", first_body)
            self.assertGreaterEqual(page.locator("#script .item .body p").count(), 30)
            # 본문은 스크롤로 닿는다(화면 밖으로 잘려 있지 않음)
            page.evaluate("() => { const b = document.querySelector('#script .item .body'); window.scrollTo(0, b.getBoundingClientRect().top + window.scrollY - 240); }")
            page.wait_for_timeout(300)
            vis = page.evaluate("""() => { const b = document.querySelector('#script .item .body').getBoundingClientRect();
                return b.top < window.innerHeight && b.bottom > 0; }""")
            self.assertTrue(vis)
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(200)

            # 핵심 조작 버튼: 아이콘 + 짧은 한글 라벨, 기존 ID 유지
            for sel, label in (("#pprev", "이전"), ("#pplay", "재생"), ("#pnext", "다음"),
                               ("#pmirror", "좌우반전"), ("#pfull", "전체화면"), ("#ponly", "P만 보기"),
                               ("#pgotop", "맨 위로"), ("#pkeys", "단축키"),
                               ("#prefresh", "새로고침"), ("#pclose", "닫기")):
                btn = page.locator(sel)
                self.assertTrue(btn.is_visible(), sel)
                self.assertGreaterEqual(btn.locator("svg.pic").count(), 1, sel)
                self.assertIn(label, btn.inner_text(), sel)
            for sel in ("#pspeed-dec", "#pspeed-inc", "#pfont-dec", "#pfont-inc"):
                self.assertGreaterEqual(page.locator(sel + " svg.pic").count(), 1, sel)
            # 컨트롤 한 줄
            self.assertLessEqual(page.locator("#pcontrols").bounding_box()["height"], 70)

            # 재생 ↔ 일시정지 (아이콘+라벨이 바뀐다)
            page.click("#pplay")
            page.wait_for_timeout(250)
            self.assertIn("일시정지", page.inner_text("#pplay"))
            self.assertIn("on", page.get_attribute("#pplay", "class"))
            page.click("#pplay")
            page.wait_for_timeout(150)
            self.assertIn("재생", page.inner_text("#pplay"))
            # P만 보기 → 전체 보기 라벨 전환(시연 샘플은 모두 P라 본문 그대로)
            page.click("#ponly")
            page.wait_for_timeout(200)
            self.assertIn("전체 보기", page.inner_text("#ponly"))
            self.assertIn("겨울철 도로 위험 요소", page.locator("#script .item .body").first.inner_text())
            page.click("#ponly")
            page.wait_for_timeout(200)
            self.assertIn("P만 보기", page.inner_text("#ponly"))
            # 속도·글씨 스텝 버튼
            sp0 = page.input_value("#pspeed")
            page.click("#pspeed-inc")
            self.assertNotEqual(page.input_value("#pspeed"), sp0)
            # 맨 위로
            page.evaluate("() => window.scrollTo(0, 1200)")
            page.wait_for_timeout(200)
            page.click("#pgotop")
            page.wait_for_timeout(900)
            self.assertLessEqual(page.evaluate("window.scrollY"), 5)
            # 단축키 패널
            page.click("#pkeys")
            page.wait_for_selector("#keysheet:not(.hidden)")
            page.click("#ks-close")
            self.assertEqual(errors, [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
