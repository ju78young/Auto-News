# -*- coding: utf-8 -*-
"""v2.1 Playwright UI 테스트 — 사진 첨부 · CG 작업 의뢰 · 알림함 · E-VCR 내보내기.

확인 범위
  · 기사 작성 화면(TV 원고): 사진 첨부(파일 선택) → 썸네일 미리보기 → 캡션 → 저장 → 재열기 유지
  · 기사에서 [CG 작업 의뢰] → 자막·수퍼·첨부 사진 요약이 채워진 모달 → 생성
  · CG 의뢰 탭: 카드·카운터·상태 원클릭 전환(요청 → 제작중 → 완료)
  · 큐시트 우측 미리보기: 첨부 사진 + CG 완료 배지 · 기사 편집기 배지
  · 알림함: 미확인 배지 · 새 알림 토스트 · 읽음 처리 · 바로 열기
  · 큐시트 [⋯ 더보기] → E-VCR 재생목록 JSON 내보내기

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v21_ui.py -q
"""
from __future__ import annotations

import base64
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

PNG_B64 = (
    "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"
    "lFTkSuQmCC"
)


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


class FeatV21UiTest(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_v21_ui_")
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
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        st, b = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        cls.adm = b["token"]
        for name, pin, role in (("김기자", "1111", "reporter"), ("이송출", "3333", "editor"),
                                ("정데스크", "5555", "desk"), ("박피디", "6666", "reporter")):
            cls.api.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
        st, b = cls.api.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1111"})
        cls.kim = b["token"]
        st, b = cls.api.call("/api/auth/login", "POST", {"name": "이송출", "pin": "3333"})
        cls.editor = b["token"]
        cls.api.call("/api/cuesheets/%s/news1" % TODAY, "PUT", {
            "staff": {"pd": "박피디", "writer": "정데스크", "anchor": "최앵커", "td": "이송출"},
        }, cls.adm)
        st, b = cls.api.call("/api/articles", "POST", {
            "title": "시내버스 노선 개편 현장", "type": "리포트",
            "anchor": "시내버스 노선이 다음 달부터 바뀝니다.", "body": "주요 노선 12개의 배차가 조정됩니다. " * 4,
            "clip_id": "1223_1R_01.mp4", "air_date": TODAY,
            "subtitles": "시내버스 노선 개편\n다음 달 1일부터 적용",
        }, cls.kim)
        cls.article_id = b["article"]["id"]
        cls.api.call("/api/articles/%s/submit" % cls.article_id, "POST", {}, cls.kim)
        cls.api.call("/api/articles/%s/review" % cls.article_id, "POST",
                     {"decision": "approve", "note": "좋습니다"}, cls.adm)
        cls.api.call("/api/cuesheets/%s/news1/items" % TODAY, "POST",
                     {"article_id": cls.article_id}, cls.adm)
        cls.api.call("/api/cuesheets/%s/news1" % TODAY, "PUT", {"staff": {"pd": "박피디"}}, cls.adm)
        # 붙일 실제 PNG 파일
        cls.png_path = os.path.join(cls.data, "현장사진.png")
        with open(cls.png_path, "wb") as f:
            f.write(base64.b64decode(PNG_B64))

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def test_feat_photos_cg_notifications_evcr(self):
        from playwright.sync_api import sync_playwright, expect
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            # ── 기자 화면 ─────────────────────────────────────────────
            rctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            rp = rctx.new_page()
            rp.on("pageerror", lambda e: errors.append(f"reporter pageerror: {e}"))
            rp.goto(self.base + "/", wait_until="networkidle")
            rp.fill("#login-name", "김기자")
            rp.fill("#login-pin", "1111")
            rp.click("#login-go")
            expect(rp.locator("#app")).to_be_visible()
            expect(rp.locator(".acard").first).to_be_visible()

            # 1) 기사 편집기 — 사진 첨부 + 캡션 + 미리보기
            rp.locator(".acard", has_text="시내버스 노선 개편 현장").first.click()
            expect(rp.locator("#editor")).to_be_visible()
            rp.set_input_files("#ed-att-input", self.png_path)
            expect(rp.locator("#ed-att-grid .att-card")).to_have_count(1, timeout=10000)
            rp.fill("#ed-att-grid .att-cap", "현장 정류소 사진")
            expect(rp.locator("#edpv-atts .pv-att img")).to_have_count(1)
            expect(rp.locator("#edpv-atts figcaption")).to_contain_text("현장 정류소 사진")
            # 원본 확대 보기
            rp.locator("#ed-att-grid .att-thumb").first.click()
            expect(rp.locator("#att-viewer")).to_be_visible()
            expect(rp.locator("#att-viewer-cap")).to_contain_text("현장 정류소 사진")
            rp.click("#att-viewer-close")
            expect(rp.locator("#att-viewer")).to_be_hidden()
            shot(rp, "an_feat_editor_photos.png")
            # 저장 → 다시 열어도 유지
            rp.click("#ed-save")
            expect(rp.locator("#editor")).to_be_hidden()
            expect(rp.locator(".acard", has_text="시내버스 노선 개편 현장").first).to_contain_text("시내버스")
            rp.locator(".acard", has_text="시내버스 노선 개편 현장").first.click()
            expect(rp.locator("#editor")).to_be_visible()
            expect(rp.locator("#ed-att-grid .att-card")).to_have_count(1, timeout=10000)
            expect(rp.locator("#ed-att-grid .att-cap")).to_have_value("현장 정류소 사진")
            expect(rp.locator("#ed-att-grid .att-thumb img")).to_be_visible()

            # 2) 기사에서 [CG 작업 의뢰] → 모달 자동 채움 → 생성
            rp.click("#ed-cg-request")
            expect(rp.locator("#cg-modal")).to_be_visible()
            expect(rp.locator("#cgm-article-title")).to_have_value("시내버스 노선 개편 현장")
            expect(rp.locator("#cgm-title")).to_have_value("시내버스 노선 개편 현장")
            body_val = rp.input_value("#cgm-body")
            self.assertIn("[자막·수퍼]", body_val)
            self.assertIn("시내버스 노선 개편", body_val)
            self.assertIn("[첨부 사진 1장]", body_val)
            self.assertIn("현장 정류소 사진", body_val)
            expect(rp.locator("#cgm-ref-list .att-card")).to_have_count(1)
            rp.select_option("#cgm-type", "도표")
            rp.fill("#cgm-assignee", "이송출")
            shot(rp, "an_feat_cg_modal.png")
            rp.click("#cgm-save")
            expect(rp.locator("#cg-modal")).to_be_hidden()
            expect(rp.locator("#ed-cg-badge")).to_contain_text("CG 요청 1", timeout=10000)
            rp.click("#ed-close")
            # 편집기에서 닫을 때 경고가 뜨면 닫기
            if rp.locator("#modal").is_visible():
                rp.click("#modal-ok")

            # 3) 데스크(관리자) — CG 의뢰 보드: 상태 전환 요청 → 제작중 → 완료
            actx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            ap = actx.new_page()
            ap.on("pageerror", lambda e: errors.append(f"desk pageerror: {e}"))
            ap.goto(self.base + "/", wait_until="networkidle")
            ap.click("#login-mode button[data-mode=\"admin\"]")
            ap.fill("#login-pw", "1234")
            ap.click("#login-admin button[type=\"submit\"]")
            expect(ap.locator("#app")).to_be_visible()
            expect(ap.locator("#nav-cg")).to_be_visible()
            ap.click("#mainnav button[data-view=\"cgrequests\"]")
            expect(ap.locator("#cg-list .cg-card")).to_have_count(1, timeout=10000)
            expect(ap.locator("#cg-list .cg-card")).to_contain_text("시내버스 노선 개편 현장")
            expect(ap.locator("#cg-count-req")).to_have_text("1")
            shot(ap, "an_feat_cg_board.png")
            ap.locator("#cg-list [data-cg-status-set=\"제작중\"]").first.click()
            expect(ap.locator("#cg-list .cg-card")).to_contain_text("제작중", timeout=10000)
            expect(ap.locator("#cg-count-work")).to_have_text("1")
            ap.locator("#cg-list [data-cg-status-set=\"완료\"]").first.click()
            expect(ap.locator("#modal")).to_be_visible()
            ap.click("#modal-ok")
            expect(ap.locator("#cg-list .cg-card .chip.cg-done")).to_have_text("완료", timeout=10000)
            expect(ap.locator("#cg-count-done")).to_have_text("1")

            # 4) 큐시트 우측 미리보기 — 사진 + CG 완료 배지
            ap.click("#mainnav button[data-view=\"cuesheet\"]")
            expect(ap.locator("#rundown-list .ritem").first).to_be_visible(timeout=10000)
            ap.locator("#rundown-list .ritem .rtitle").first.click()
            # 기사 선택 팝업은 닫는다(우측 미리보기 유지)
            if ap.locator("#article-picker").is_visible():
                ap.click("#ap-close")
            expect(ap.locator("#cue-preview-body .pv-att img")).to_have_count(1, timeout=10000)
            expect(ap.locator("#cue-preview-body .pv-att figcaption")).to_contain_text("현장 정류소 사진")
            expect(ap.locator("#cue-preview-body .cg-badge")).to_contain_text("CG 완료 1", timeout=10000)
            # 대표 스크린샷 — 큐시트 우측 미리보기 카드(제목·CG 완료 배지·자막·첨부 사진·캡션)
            ap.locator("#cue-preview-card").screenshot(path=os.path.join(SHOTS, "an_feat_cue_side_badge.png"))

            # 5) E-VCR 재생목록 내보내기 버튼 → JSON 다운로드
            ap.click("#cue-more")
            expect(ap.locator("#cue-more-pop [data-export=\"evcr\"]")).to_be_visible()
            with ap.expect_download() as dl_info:
                ap.locator("#cue-more-pop [data-export=\"evcr\"]").click()
            dl = dl_info.value
            self.assertIn("evcr_playlist_", dl.suggested_filename)
            evcr_path = os.path.join(self.data, "evcr_download.json")
            dl.save_as(evcr_path)
            payload = json.loads(open(evcr_path, encoding="utf-8").read())
            self.assertEqual(payload["date"], TODAY)
            self.assertEqual(payload["news_name"], "모닝와이드")
            first = payload["items"][0]
            self.assertEqual(first["article_id"], self.article_id)
            self.assertEqual(first["title"], "시내버스 노선 개편 현장")
            self.assertEqual(first["title_match_key"], "시내버스_노선_개편_현장")
            self.assertEqual(first["clip_id"], "1223_1R_01.mp4")
            self.assertIn("duration_sec", first)

            # 6) 기사 미리보기·편집기 배지(CG 완료 1)
            rp.locator(".acard", has_text="시내버스 노선 개편 현장").first.click()
            expect(rp.locator("#editor")).to_be_visible()
            expect(rp.locator("#ed-cg-badge")).to_contain_text("CG 완료 1", timeout=10000)
            rp.click("#ed-close")
            if rp.locator("#modal").is_visible():
                rp.click("#modal-ok")

            # 7) 알림함 — CG 담당자(이송출) 로그인: 배지·토스트·읽음·바로 열기
            ectx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            ep = ectx.new_page()
            ep.on("pageerror", lambda e: errors.append(f"editor pageerror: {e}"))
            ep.goto(self.base + "/", wait_until="networkidle")
            ep.fill("#login-name", "이송출")
            ep.fill("#login-pin", "3333")
            ep.click("#login-go")
            expect(ep.locator("#app")).to_be_visible()
            # CG 담당자는 새 의뢰 알림을 배지로 본다
            expect(ep.locator("#notif-badge")).to_be_visible(timeout=10000)
            # 새 의뢰가 들어오면 15초 폴링에서 토스트로 알린다
            st, b = self.api.call("/api/cg-requests", "POST", {
                "article_id": self.article_id, "type": "인포그래픽", "news_id": "news1",
                "title": "추가 인포그래픽 의뢰", "body": "추가 의뢰입니다", "assignee": "이송출",
            }, self.kim)
            self.assertEqual(st, 201, b)
            expect(ep.locator("#toast")).to_contain_text("CG 작업 신규 의뢰", timeout=22000)
            # 알림함 열기 → 미확인 항목 확인 → 읽음 처리
            ep.click("#notif-btn")
            expect(ep.locator("#notif-panel")).to_be_visible()
            expect(ep.locator("#notif-list .notif-item").first).to_be_visible()
            before_badge = ep.locator("#notif-badge").inner_text()
            ep.locator("#notif-list [data-notif-read]").first.click()
            expect(ep.locator("#notif-panel")).to_be_visible()
            ep.wait_for_timeout(500)
            after_badge = ep.locator("#notif-badge").inner_text() if ep.locator("#notif-badge").is_visible() else "0"
            self.assertNotEqual(before_badge, after_badge)
            # 바로 열기 → CG 의뢰 보드
            ep.locator("#notif-list [data-notif-open]").first.click()
            expect(ep.locator("#view-cgrequests")).to_be_visible(timeout=10000)
            expect(ep.locator("#cg-list .cg-card").first).to_be_visible()
            ectx.close()
            actx.close()
            rctx.close()
            browser.close()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
