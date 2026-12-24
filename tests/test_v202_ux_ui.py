# -*- coding: utf-8 -*-
"""v2.0.2 UX 개선 — Playwright 화면 테스트.

확인 범위
  · 기사 작성 화면: 5,000자 이상 긴 원고가 오른쪽 방송 원고 미리보기에 잘림 없이 실시간 표시
  · textarea ↔ 미리보기 줄바꿈·공백 동일, 저장 후 재열기 시 원고 동일
  · 저장하지 않은 변경이 있으면 닫을 때 경고
  · 기사 복사: 제목·앵커 멘트·본문·자막·키워드가 한 번에 복사됨
  · 미리보기 글자 크기·줄 간격 조절(라이트/다크)
  · 선택 기사 우측 미리보기 1,200자 제한 제거
  · 기사 선택 목록 → 상세 미리보기(전체 원고) → [이 기사로 편성] / [기사 수정] / [취소]
  · 큐시트 우측 미리보기 420자 제한 제거 · 자막·클립·이력·[기사 수정]
  · 프롬프터: 본문·제목·앵커·자막·순서 변경 자동 반영, 교체 시 이전 원고 없음, 읽던 위치 유지,
    P만 보기 필터 안내, 날짜·뉴스 정확 일치
  · RBAC: 아나운서(기사 보기 권한 없음)에게 큐시트 미리보기 본문 미노출, 프롬프터는 정상

실행:
    ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v202_ux_ui.py -q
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
SHOTS = os.environ.get("ND_SHOT_DIR") or os.path.join(ROOT, "tests", "screenshots")
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
OTHER_DATE = (datetime.now(KST) - timedelta(days=5)).strftime("%Y-%m-%d")

LONG_LINES = [
    "중앙동 시민공원 인근 주민들이 겨울철 안전 점검을 요구했습니다.",
    "시는 다음 주부터 보도블록과 가로등을 일제히 점검한다고 밝혔습니다.",
    "",
    "   들여쓰기와 빈 줄도 원고 그대로 보존되어야 합니다.   ",
]
BODY = "\n".join(LONG_LINES * 80)          # 5,000자 이상
ANCHOR = "앵커 멘트 첫 줄입니다.\n둘째 줄 앵커 멘트입니다."
LONG_TITLE = "중앙동 겨울 안전 점검 확대"
B_TITLE = "남구 겨울 축제 개막"
B_ANCHOR = "새 앵커 고유문장"
B_BODY = "새 본문 고유문장 첫줄\n새 본문 고유문장 둘째줄"
P_TITLE = "프롬프터 시험 기사"
P_ANCHOR = "프롬프터 앵커 원본"
P_BODY = "프롬프터 본문 원본 첫줄\n프롬프터 본문 원본 둘째줄"
E_TITLE = "교체 새 기사"
E_ANCHOR = "교체 앵커 고유문장"
E_BODY = "교체 본문 고유문장"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def shot(page, name):
    path = os.path.join(SHOTS, name)
    page.screenshot(path=path)
    return path


class Api:
    def __init__(self, base):
        self.base = base

    def call(self, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?=&:%,."),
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
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}


class UiUxBrowserTest(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_ux_ui_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen([sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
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
        cls.api.call("/api/setup", "POST", {"password": "admin1234"})
        cls.adm = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        for name, pin, role in (("김기자", "1234", "reporter"), ("최앵커", "4444", "anchor")):
            cls.api.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
        cls.rep = cls.api.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1234"})[1]["token"]

        def make(title, type_, anchor, body, subs, clip, keywords):
            st, b = cls.api.call("/api/articles", "POST", {
                "title": title, "type": type_, "anchor": anchor, "body": body,
                "air_date": TODAY, "subtitles": subs, "clip_id": clip, "keywords": keywords,
            }, cls.rep)
            assert st == 201, b
            aid = b["article"]["id"]
            cls.api.call(f"/api/articles/{aid}/submit", "POST", {}, cls.rep)
            cls.api.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve"}, cls.adm)
            return aid

        cls.a_long = make(LONG_TITLE, "리포트", ANCHOR, BODY, "자막 첫줄\n자막 둘째줄", "1211_1R_01.mp4", "중앙동, 안전, 점검")
        cls.a_b = make(B_TITLE, "단신", B_ANCHOR, B_BODY, "축제 자막", "NEW_02.mp4", "남구, 축제")
        cls.a_c = make("뉴스2 전용 기사", "리포트", "뉴스2 앵커", "뉴스2 전용 본문 고유문장", "뉴스2 자막", "C_01", "뉴스2")
        cls.a_p = make(P_TITLE, "리포트", P_ANCHOR, P_BODY, "프롬프터 자막 원본", "P_01.mp4", "프롬프터")
        cls.a_e = make(E_TITLE, "리포트", E_ANCHOR, E_BODY, "교체 자막", "E_99.mp4", "교체")

        cls.api.call(f"/api/cuesheets/{TODAY}/news1/items", "POST", {"article_id": cls.a_long}, cls.adm)
        cls.api.call(f"/api/cuesheets/{TODAY}/news2/items", "POST", {"article_id": cls.a_c}, cls.adm)
        cue3 = cls.api.call(f"/api/cuesheets/{TODAY}/news3/items", "POST", {"article_id": cls.a_p}, cls.adm)[1]["cuesheet"]
        cue3 = cls.api.call(f"/api/cuesheets/{TODAY}/news3/items", "POST", {"article_id": cls.a_c}, cls.adm)[1]["cuesheet"]
        cls.cue3_items = {i["article_id"]: i["id"] for i in cue3["items"]}
        # 두 번째 행은 P 표시를 끈다(프롬프터 'P만 보기' 시험)
        cls.api.call(f"/api/cuesheets/{TODAY}/news3/items/{cls.cue3_items[cls.a_c]}/marks",
                     "POST", {"prompter": False}, cls.adm)

        cls.pw = None
        cls.browser = None
        try:
            cls.pw = sync_playwright().start()
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls._cleanup()
            raise unittest.SkipTest(f"chromium 실행 불가: {e}")

    @classmethod
    def _cleanup(cls):
        try:
            if getattr(cls, "browser", None):
                cls.browser.close()
            if getattr(cls, "pw", None):
                cls.pw.stop()
        except Exception:
            pass
        try:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except Exception:
                cls.proc.kill()
        except Exception:
            pass
        shutil.rmtree(getattr(cls, "data", ""), ignore_errors=True)

    @classmethod
    def tearDownClass(cls):
        cls._cleanup()

    def _login_admin(self, ctx):
        page = ctx.new_page()
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#login:not(.hidden)", timeout=10000)
        page.click('#login-mode button[data-mode="admin"]')
        page.fill("#login-pw", "admin1234")
        page.press("#login-pw", "Enter")
        page.wait_for_selector("#app:not(.hidden)", timeout=15000)
        page.wait_for_selector(".acard", timeout=15000)
        return page

    def test_01_editor_preview_picker_cueside_flow(self):
        from playwright.sync_api import expect
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", timezone_id="Asia/Seoul")
        try:
            page = self._login_admin(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)

            # ── 1) 기사 작성 화면: 실시간 미리보기·긴 원고·줄바꿈·변경 경고·복사·글자 조절 ──
            page.click("#new-article")
            page.wait_for_selector("#editor:not(.hidden)")
            self.assertEqual(page.locator("#ed-author").get_attribute("readonly"), "")
            page.fill("#ed-title", "UX 시험 기사")
            page.select_option("#ed-type", "리포트")
            page.fill("#ed-anchor", ANCHOR)
            page.fill("#ed-body", BODY)
            page.fill("#ed-subtitles", "자막 첫줄\n자막 둘째줄")
            page.fill("#ed-keywords", "중앙동, 안전, 점검")
            page.fill("#ed-clip", "TEST_01.mp4")

            # 즉시 갱신 · textarea 와 미리보기 내용/줄바꿈 완전 동일 · 1,200자 제한 없음
            self.assertEqual(page.input_value("#ed-body"), BODY)
            self.assertEqual(page.text_content("#edpv-body"), BODY)
            self.assertEqual(page.text_content("#edpv-anchor"), ANCHOR)
            self.assertGreaterEqual(len(page.text_content("#edpv-body")), 5000)
            self.assertEqual(page.text_content("#edpv-body").count("\n"), BODY.count("\n"))
            self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('#edpv-body')).whiteSpace"), "pre-wrap")
            self.assertEqual(page.text_content("#edpv-title"), "UX 시험 기사")
            self.assertIn("공백 제외", page.text_content("#edpv-chars"))
            self.assertIn("예상", page.text_content("#edpv-time"))
            self.assertIn("저장 안 됨", page.text_content("#edpv-saved"))
            self.assertEqual(page.locator("#edpv-subs .pv-sub").count(), 2)
            self.assertIn("TEST_01.mp4", page.text_content("#edpv-clip"))

            # 긴 원고 스크롤 전체 확인
            sh, ch = page.evaluate("""() => { const el = document.querySelector('#edpv-scroll');
                return [el.scrollHeight, el.clientHeight]; }""")
            self.assertGreater(sh, ch)
            # 끝까지 스크롤하면 마지막 줄(들여쓰기 줄)이 보인다
            page.evaluate("""() => { const el = document.querySelector('#edpv-scroll');
                el.scrollTop = el.scrollHeight; }""")
            self.assertIn("들여쓰기와 빈 줄도", page.text_content("#edpv-body"))
            page.evaluate("document.querySelector('#edpv-scroll').scrollTop = 0")

            shot(page, "ux_01_editor_light.png")

            # 글자 크기·줄 간격 조절
            fs0 = page.evaluate("getComputedStyle(document.querySelector('#edpv-body')).fontSize")
            lh0 = float(page.evaluate("parseFloat(getComputedStyle(document.querySelector('#edpv-body')).lineHeight)"))
            page.click('#ed-preview [data-pv-act="font-inc"]')
            page.click('#ed-preview [data-pv-act="font-inc"]')
            page.click('#ed-preview [data-pv-act="lh-inc"]')
            page.click('#ed-preview [data-pv-act="lh-inc"]')
            fs1 = page.evaluate("getComputedStyle(document.querySelector('#edpv-body')).fontSize")
            lh1 = float(page.evaluate("parseFloat(getComputedStyle(document.querySelector('#edpv-body')).lineHeight)"))
            self.assertEqual(fs1, "16px", fs0)
            self.assertGreater(lh1, lh0)
            self.assertIn("16px", page.text_content('#ed-preview [data-pv-val]'))
            for _ in range(2):
                page.click('#ed-preview [data-pv-act="font-dec"]')
                page.click('#ed-preview [data-pv-act="lh-dec"]')
            self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('#edpv-body')).fontSize"), "14px")

            # 기사 복사 — 앵커 멘트·본문·자막·키워드
            page.click("#ed-copy-top")
            page.wait_for_function("() => !!window.__NDLastCopied")
            copied = page.evaluate("window.__NDLastCopied")
            for needle in ("UX 시험 기사", ANCHOR, BODY, "1. 자막 첫줄", "2. 자막 둘째줄", "중앙동, 안전, 점검", "TEST_01.mp4"):
                self.assertIn(needle, copied)

            # 저장하지 않은 변경 → 닫기 경고
            page.click("#ed-close")
            page.wait_for_selector("#modal:not(.hidden)")
            self.assertIn("저장하지 않은 변경사항", page.text_content("#modal-text"))
            page.click("#modal-cancel")
            expect(page.locator("#editor")).to_be_visible()
            self.assertEqual(page.input_value("#ed-body"), BODY)

            # 저장 → 다시 열기 → 내용 완전 동일
            page.click("#ed-save")
            page.wait_for_selector("#editor.hidden", state="attached")
            card = page.locator(".acard", has_text="UX 시험 기사").first
            card.click()
            page.wait_for_selector("#editor:not(.hidden)")
            expect(page.locator("#ed-title")).to_have_value("UX 시험 기사")
            self.assertEqual(page.input_value("#ed-body"), BODY)
            self.assertEqual(page.input_value("#ed-anchor"), ANCHOR)
            self.assertEqual(page.input_value("#ed-subtitles"), "자막 첫줄\n자막 둘째줄")
            self.assertEqual(page.text_content("#edpv-body"), BODY)
            self.assertIn("저장됨", page.text_content("#edpv-saved"))
            page.click("#ed-close")
            page.wait_for_selector("#editor.hidden", state="attached")
            expect(page.locator("#modal")).to_be_hidden()

            # ── 2) 선택 기사 우측 미리보기 — 1,200자 제한 제거 ──
            page.wait_for_selector("#art-side-body", timeout=8000)
            self.assertEqual(page.text_content("#art-side-body"), BODY)
            self.assertEqual(page.text_content("#art-side-anchor"), ANCHOR)
            self.assertGreaterEqual(len(page.text_content("#art-side-body")), 5000)
            self.assertGreaterEqual(page.locator("#art-preview-body .pv-sub").count(), 2)
            page.click("#art-side-copytext")
            page.wait_for_function("() => (window.__NDLastCopied || '').includes('UX 시험 기사')")
            self.assertIn("2. 자막 둘째줄", page.evaluate("window.__NDLastCopied"))
            shot(page, "ux_02_article_side_light.png")

            # ══ 다크 모드 ══
            page.click('#theme-seg button[data-theme-set="dark"]')
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark")
            shot(page, "ux_02_article_side_dark.png")
            page.locator(".acard", has_text="UX 시험 기사").first.click()
            page.wait_for_selector("#editor:not(.hidden)")
            page.wait_for_timeout(350)   # 슬라이드 인 애니메이션(0.16s)이 끝난 뒤 캡처
            self.assertEqual(page.text_content("#edpv-body"), BODY)
            bg = page.evaluate("getComputedStyle(document.querySelector('.ed-preview')).backgroundColor")
            self.assertNotEqual(bg, "rgb(255, 255, 255)")
            shot(page, "ux_01_editor_dark.png")
            page.click("#ed-close")
            page.wait_for_selector("#editor.hidden", state="attached")
            page.click('#theme-seg button[data-theme-set="light"]')

            # ── 3) 큐시트 우측 미리보기 — 420자 제한 제거·자막·클립·이력·기사 수정 ──
            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.click('#cue-news-tabs button[data-news="news1"]')
            page.wait_for_timeout(500)
            rows0 = page.locator("#rundown-list .ritem").count()
            self.assertEqual(rows0, 1)
            page.locator("#rundown-list .ritem").first.locator(".rtitle").click()
            page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
            page.click("#ap-close")
            page.wait_for_selector("#article-picker.hidden", state="attached")
            page.wait_for_selector("#cue-side-body", timeout=8000)
            self.assertEqual(page.text_content("#cue-side-body"), BODY)
            self.assertEqual(page.text_content("#cue-side-anchor"), ANCHOR)
            self.assertGreaterEqual(len(page.text_content("#cue-side-body")), 5000)
            self.assertEqual(page.locator("#cue-preview-body .pv-sub").count(), 2)
            self.assertIn("1211_1R_01.mp4", page.text_content("#cue-preview-body"))
            self.assertIn("원고 이력", page.text_content("#cue-side-history") + page.text_content("#cue-preview-body"))
            expect(page.locator("#cue-side-edit")).to_be_visible()
            shot(page, "ux_04_cue_side_light.png")
            page.click('#theme-seg button[data-theme-set="dark"]')
            shot(page, "ux_04_cue_side_dark.png")
            page.click('#theme-seg button[data-theme-set="light"]')

            # 기사 수정 버튼 → 편집 화면
            page.click("#cue-side-edit")
            page.wait_for_selector("#editor:not(.hidden)")
            expect(page.locator("#ed-title")).to_have_value(LONG_TITLE)
            page.click("#ed-close")
            page.wait_for_selector("#editor.hidden", state="attached")

            # ── 4) 기사 선택 목록 → 상세 미리보기 → 편성/수정/취소 ──
            page.click("#rundown-addrow")
            page.wait_for_selector("#article-picker:not(.hidden)")
            page.fill("#ap-q", "남구 겨울 축제")
            page.wait_for_timeout(500)
            items = page.locator("#ap-list .ap-item")
            self.assertGreaterEqual(items.count(), 1)
            item_txt = items.first.inner_text()
            for needle in (B_TITLE, "단신", "김기자", TODAY, "승인 완료", "새 본문 고유문장"):
                self.assertIn(needle, item_txt, item_txt)
            # 클릭해도 바로 편성되지 않는다 — 상세 미리보기부터
            items.first.click()
            page.wait_for_selector("#ap-detail:not(.hidden)", timeout=6000)
            self.assertEqual(page.locator("#rundown-list .ritem").count(), rows0)
            dtext = page.inner_text("#ap-detail")
            for needle in (B_TITLE, B_ANCHOR, B_BODY, "축제 자막", "NEW_02.mp4", "김기자", "승인", "소요"):
                self.assertIn(needle, dtext, needle)
            self.assertEqual(page.inner_text("#ap-detail-choose"), "이 기사로 편성")
            self.assertEqual(page.inner_text("#ap-detail-edit"), "기사 수정")
            self.assertEqual(page.inner_text("#ap-detail-cancel"), "취소")
            shot(page, "ux_03_picker_detail_light.png")
            page.evaluate("() => document.querySelector('#theme-seg button[data-theme-set=\"dark\"]').click()")
            page.wait_for_timeout(250)
            shot(page, "ux_03_picker_detail_dark.png")
            page.evaluate("() => document.querySelector('#theme-seg button[data-theme-set=\"light\"]').click()")
            page.wait_for_timeout(150)
            # 전체 본문(긴 기사)도 선택 전에 확인 가능 — 검색해서 이미 편성된 긴 기사 상세 열기
            page.click("#ap-detail-cancel")
            page.wait_for_selector("#ap-detail.hidden", state="attached")
            expect(page.locator("#ap-list")).to_be_visible()
            page.fill("#ap-q", "중앙동 겨울 안전 점검")
            page.wait_for_timeout(500)
            used_item = page.locator("#ap-list .ap-item.used").first
            self.assertGreaterEqual(page.locator("#ap-list .ap-item.used").count(), 1)
            used_item.click()
            page.wait_for_selector("#ap-detail:not(.hidden)", timeout=6000)
            self.assertEqual(page.text_content("#ap-detail-body"), BODY)
            self.assertEqual(page.text_content("#ap-detail-anchor"), ANCHOR)
            self.assertTrue(page.locator("#ap-detail-choose").is_disabled())
            page.click("#ap-detail-cancel")
            page.wait_for_selector("#ap-detail.hidden", state="attached")

            # 다시 남구 기사 → [기사 수정] → 편집 화면 → 닫고 → [이 기사로 편성]
            page.fill("#ap-q", "남구 겨울 축제")
            page.wait_for_timeout(500)
            page.locator("#ap-list .ap-item").first.click()
            page.wait_for_selector("#ap-detail:not(.hidden)", timeout=6000)
            page.click("#ap-detail-edit")
            page.wait_for_selector("#editor:not(.hidden)")
            expect(page.locator("#ed-title")).to_have_value(B_TITLE)
            page.click("#ed-close")
            page.wait_for_selector("#editor.hidden", state="attached")
            page.click("#rundown-addrow")
            page.wait_for_selector("#article-picker:not(.hidden)")
            page.fill("#ap-q", "남구 겨울 축제")
            page.wait_for_timeout(500)
            page.locator("#ap-list .ap-item").first.click()
            page.wait_for_selector("#ap-detail:not(.hidden)", timeout=6000)
            page.click("#ap-detail-choose")
            page.wait_for_selector("#article-picker.hidden", state="attached")
            page.wait_for_timeout(600)
            rows = page.locator("#rundown-list .ritem")
            self.assertEqual(rows.count(), rows0 + 1)
            last_txt = rows.last.inner_text()
            for needle in (B_TITLE, "김기자", "NEW_02", "단신"):
                self.assertIn(needle, last_txt, last_txt)
            # 연결 후 큐시트 우측 미리보기에 모든 정보 + 전체 본문
            page.wait_for_selector("#cue-side-body", timeout=8000)
            self.assertEqual(page.text_content("#cue-side-body"), B_BODY)
            self.assertEqual(page.text_content("#cue-side-anchor"), B_ANCHOR)
            self.assertIn("축제 자막", page.text_content("#cue-preview-body"))
            self.assertIn("NEW_02.mp4", page.text_content("#cue-preview-body"))
            shot(page, "ux_05_cuesheet_added_light.png")
            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_02_prompter_live_sync_filter_and_isolation(self):
        from playwright.sync_api import expect
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
        page = self._login_admin(ctx)
        try:
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}")
                    if m.type == "error" and "Failed to load resource" not in m.text else None)
            page.goto(self.base + f"/prompter.html?date={TODAY}&news=news3", wait_until="networkidle")
            expect(page.locator(".item").first).to_be_visible(timeout=10000)
            titles = page.locator("#script .item .ititle").all_inner_texts()
            self.assertEqual(titles, [P_TITLE, "뉴스2 전용 기사"])
            self.assertIn(P_ANCHOR, page.text_content("#script .item >> nth=0"))
            self.assertIn("프롬프터 본문 원본 첫줄", page.text_content("#script"))
            self.assertTrue(page.locator("#pfilter").is_hidden())

            # 읽던 위치를 화면 32% 줄에 맞춘다
            page.evaluate("""() => { const el = document.querySelector('#script .item');
                window.scrollTo(0, Math.max(0, el.getBoundingClientRect().top + window.scrollY - window.innerHeight * 0.32)); }""")
            page.wait_for_timeout(300)
            top0, y0 = page.evaluate("""() => [document.querySelector('#script .item').getBoundingClientRect().top, window.scrollY]""")
            sig0 = page.evaluate("window.__NDPrompter.getSignature()")

            # ── 본문 수정(다른 PC) → 8초 폴링이 자동 감지, 읽던 위치 유지 ──
            new_body = P_BODY + "\n프롬프터 본문 수정됨 — 자동 반영 확인"
            st, b = self.api.call(f"/api/articles/{self.a_p}", "PUT", {"body": new_body}, self.rep)
            self.assertEqual(st, 200, b)
            page.wait_for_function(
                "(t) => document.querySelector('#script').textContent.includes(t)",
                arg="프롬프터 본문 수정됨 — 자동 반영 확인", timeout=15000)
            sig1 = page.evaluate("window.__NDPrompter.getSignature()")
            self.assertNotEqual(sig1, sig0)
            top1, y1 = page.evaluate("""() => [document.querySelector('#script .item').getBoundingClientRect().top, window.scrollY]""")
            self.assertLess(abs(top1 - top0), 6, (top0, top1, y0, y1))   # 같은 꼭지가 같은 자리

            # ── 제목·앵커·자막 변경 즉시 반영 ──
            st, _ = self.api.call(f"/api/articles/{self.a_p}", "PUT",
                                  {"title": "프롬프터 제목 변경", "anchor": "프롬프터 앵커 변경",
                                   "subtitles": "프롬프터 자막 변경"}, self.rep)
            self.assertEqual(st, 200)
            page.click("#prefresh")
            page.wait_for_function("() => document.querySelector('#script').textContent.includes('프롬프터 제목 변경')")
            self.assertEqual(page.locator("#script .item .ititle").first.inner_text(), "프롬프터 제목 변경")
            self.assertIn("프롬프터 앵커 변경", page.text_content("#script .item >> nth=0"))
            self.assertIn("프롬프터 자막 변경", page.text_content("#script .item >> nth=0"))

            # ── 순서 변경 ──
            second = self.cue3_items[self.a_c]
            st, b = self.api.call(f"/api/cuesheets/{TODAY}/news3/items/{second}/move", "POST", {"direction": "up"}, self.adm)
            self.assertEqual(st, 200, b)
            page.click("#prefresh")
            page.wait_for_timeout(700)
            self.assertEqual(page.locator("#script .item .ititle").all_inner_texts(), ["뉴스2 전용 기사", "프롬프터 제목 변경"])

            # ── 기사 교체 → 이전 원고 잔류 없음 ──
            st, sc = self.api.call(f"/api/cuesheets/{TODAY}/news3/script", token=self.adm)
            target = next(x for x in sc["script"]["items"] if x["article_id"] == self.a_p)
            st, b = self.api.call(f"/api/cuesheets/{TODAY}/news3/items/{target['item_id']}/article", "POST",
                                  {"article_id": self.a_e}, self.adm)
            self.assertEqual(st, 200, b)
            page.click("#prefresh")
            page.wait_for_function("() => document.querySelector('#script').textContent.includes('교체 본문 고유문장')")
            full = page.text_content("#script")
            self.assertIn("교체 앵커 고유문장", full)
            self.assertNotIn("프롬프터 본문 수정됨", full)
            self.assertNotIn("프롬프터 앵커 변경", full)
            self.assertNotIn("프롬프터 자막 변경", full)

            # ── P만 보기 필터 안내 ──
            st, sc = self.api.call(f"/api/cuesheets/{TODAY}/news3/script", token=self.adm)
            items = sc["script"]["items"]
            self.assertEqual(len(items), 2)
            # 정확히 한 항목(두 번째)만 P 표시가 켜지도록 맞춘다
            for i, x in enumerate(items):
                want = (i == 1)
                if bool(x.get("prompter")) != want:
                    st, _ = self.api.call(f"/api/cuesheets/{TODAY}/news3/items/{x['item_id']}/marks",
                                          "POST", {"prompter": want}, self.adm)
                    self.assertEqual(st, 200)
            page.click("#prefresh")
            page.wait_for_timeout(600)
            self.assertEqual(page.locator("#script .item").count(), 2)
            page.evaluate("localStorage.removeItem('nd.p.only')")
            page.click("#ponly")
            page.wait_for_timeout(300)
            expect(page.locator("#pfilter")).to_be_visible()
            pf = page.text_content("#pfilter")
            self.assertIn("P(프롬프터) 표시 항목만 보기", pf)
            self.assertIn("전체 2건 중 1건", pf)
            self.assertEqual(page.locator("#script .item").count(), 1)
            self.assertIn("P만 보기", page.text_content("#pstatus"))
            shot(page, "ux_06_prompter_pfilter.png")
            page.click("#ponly")
            page.wait_for_timeout(300)
            self.assertEqual(page.locator("#script .item").count(), 2)
            self.assertTrue(page.locator("#pfilter").is_hidden())

            # ── 다른 날짜·뉴스는 로드하지 않는다 ──
            page.goto(self.base + f"/prompter.html?date={OTHER_DATE}&news=news3", wait_until="networkidle")
            page.wait_for_function("() => document.querySelector('#script').textContent.includes('큐시트가 아직 없습니다')", timeout=10000)
            self.assertEqual(page.locator("#script .item").count(), 0)

            # ── 서버가 다른 뉴스의 원고를 돌려주면 표시하지 않는다(날짜·뉴스 정확 일치) ──
            st, good = self.api.call(f"/api/cuesheets/{TODAY}/news3/script", token=self.adm)
            wrong = json.loads(json.dumps(good))
            wrong["script"]["news_id"] = "news1"
            wrong["script"]["news_name"] = "모닝와이드"
            page.route("**/api/cuesheets/*/news3/script*", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(wrong)))
            page.goto(self.base + f"/prompter.html?date={TODAY}&news=news3", wait_until="networkidle")
            page.wait_for_function("() => document.querySelector('#script').textContent.includes('요청한 날짜·뉴스와 다른 큐시트')", timeout=10000)
            self.assertEqual(page.locator("#script .item").count(), 0)
            page.unroute("**/api/cuesheets/*/news3/script*")
            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_03_rbac_anchor_cue_preview_body_hidden(self):
        from playwright.sync_api import expect
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
        try:
            page.goto(self.base + "/", wait_until="networkidle")
            page.fill("#login-name", "최앵커")
            page.fill("#login-pin", "4444")
            page.click("#login-go")
            page.wait_for_selector("#app:not(.hidden)", timeout=12000)
            # 아나운서는 기사 탭 없이 큐시트 탭부터 시작한다
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.click('#cue-news-tabs button[data-news="news1"]')
            page.wait_for_timeout(500)
            page.locator("#rundown-list .ritem").first.locator(".rtitle").click()
            page.wait_for_timeout(600)
            # 데스크가 아니므로 기사 선택 팝업은 열리지 않는다
            expect(page.locator("#article-picker")).to_be_hidden()
            body_text = page.text_content("#cue-preview-body")
            self.assertIn("기사 원고 미리보기는 기사 보기 권한이 있을 때", body_text)
            self.assertNotIn("들여쓰기와 빈 줄도", body_text)
            self.assertEqual(page.locator("#cue-side-body").count(), 0)
            # 프롬프터(낭독)는 정상 동작
            page.goto(self.base + f"/prompter.html?date={TODAY}&news=news1", wait_until="networkidle")
            expect(page.locator(".item").first).to_be_visible(timeout=8000)
            self.assertIn("들여쓰기와 빈 줄도", page.text_content("#script"))
            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_04_mobile_editor_preview_and_cue_side(self):
        from playwright.sync_api import expect
        errors = []
        ctx = self.browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                       is_mobile=True, has_touch=True, locale="ko-KR", timezone_id="Asia/Seoul")
        try:
            page = self._login_admin(ctx)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.click("#new-article")
            page.wait_for_selector("#editor:not(.hidden)")
            page.wait_for_timeout(350)
            page.fill("#ed-title", "모바일 미리보기 시험")
            page.fill("#ed-anchor", ANCHOR)
            page.fill("#ed-body", BODY)
            self.assertEqual(page.text_content("#edpv-body"), BODY)
            self.assertGreaterEqual(len(page.text_content("#edpv-body")), 5000)
            self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('#edpv-body')).whiteSpace"), "pre-wrap")
            # 폰 폭에서 가로 넘침 없이 입력칸 아래에 미리보기가 접혀 보인다
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
                            page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
            self.assertTrue(page.evaluate("document.querySelector('.sheet-head').scrollWidth <= window.innerWidth + 1"),
                            page.evaluate("[document.querySelector('.sheet-head').scrollWidth, window.innerWidth]"))
            sh, ch = page.evaluate("""() => { const el = document.querySelector('#edpv-scroll');
                return [el.scrollHeight, el.clientHeight]; }""")
            self.assertGreater(sh, ch)
            shot(page, "ux_07_editor_mobile.png")
            page.click("#ed-close")
            page.wait_for_selector("#modal:not(.hidden)")
            page.click("#modal-ok")
            page.wait_for_selector("#editor.hidden", state="attached")

            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.click('#cue-news-tabs button[data-news="news1"]')
            page.wait_for_timeout(500)
            page.locator("#rundown-list .ritem").first.locator(".rtitle").click()
            page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
            page.click("#ap-close")
            page.wait_for_selector("#article-picker.hidden", state="attached")
            page.wait_for_selector("#cue-side-body", timeout=8000)
            self.assertEqual(page.text_content("#cue-side-body"), BODY)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
                            page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
            shot(page, "ux_08_cue_side_mobile.png")
            self.assertEqual(errors, [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
