"""Playwright 화면 테스트 — 폰(390×844)과 데스크톱(1440×900).

실행:
    LD_LIBRARY_PATH=/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu \
    LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/workspace/.pwlibs/root/lib/x86_64-linux-gnu \
    python3 tests/e2e_playwright.py

스크린샷: tests/screenshots/*.png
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
import urllib.error
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright, expect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
SHOTS = os.path.join(ROOT, "tests", "screenshots")
os.makedirs(SHOTS, exist_ok=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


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
                return r.status, (json.loads(r.read() or b"{}"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


def seed(api):
    api.call("/api/setup", "POST", {"password": "1234"})
    adm = api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})[1]["token"]
    for name, pin in (("김기자", "1111"), ("박기자", "2222")):
        api.call("/api/users", "POST", {"name": name, "pin": pin}, adm)
    kim = api.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1111"})[1]["token"]
    park = api.call("/api/auth/login", "POST", {"name": "박기자", "pin": "2222"})[1]["token"]
    samples = [
        ("부산시, 시내버스 노선 다음 달부터 개편", "리포트", kim,
         "다음 달부터 시내버스 12개 노선이 조정됩니다. 주요 내용을 취재했습니다.",
         "부산시가 다음 달 1일부터 시내버스 12개 노선을 조정합니다.\n출퇴근 시간대 배차 간격이 평균 3분 줄어들 전망입니다.\n시는 이용객이 많은 구간을 중심으로 노선을 재편했다고 설명했습니다.", "1210_1R_02.mp4"),
        ("지역 축제 개막… 주말 관광객 몰린다", "단신", kim,
         "지역 축제가 오늘 개막했습니다.", "축제 첫날부터 관광객 발길이 이어지고 있습니다.", ""),
        ("긴급) 태풍 영향권… 야외 행사 취소", "리포트", park,
         "태풍 영향으로 오늘 저녁 야외 행사가 모두 취소됐습니다.",
         "시는 안전을 위해 야간 행사도 취소한다고 밝혔습니다.\n대체 일정은 추후 공지됩니다.", "1210_2R_01.mp4"),
        ("시의회 정례회 개회", "대담", kim,
         "시의회 정례회가 오늘 개회했습니다.", "이번 정례회에서는 예산안이 집중 심사됩니다.", ""),
        ("프로야구 개막전 매진", "스팟", park,
         "프로야구 개막전이 매진됐습니다.", "구단은 관중 안전 관리에 만전을 기하고 있습니다.", "1210_S_03.mp4"),
    ]
    ids = []
    for title, type_, tok, anchor, body, clip in samples:
        st, b = api.call("/api/articles", "POST", {
            "title": title, "type": type_, "anchor": anchor, "body": body,
            "keywords": title.split()[0], "clip_id": clip, "air_date": today_str(),
            "subtitles": (title + "\n부산 지역 소식") if type_ == "리포트" else "",
            "embargo": (today_str() + " 18:00") if "태풍" in title else "",
        }, tok)
        ids.append(b["article"]["id"])
        if type_ != "스팟":
            api.call(f"/api/articles/{b['article']['id']}/submit", "POST", {}, tok)
            api.call(f"/api/articles/{b['article']['id']}/review", "POST", {"decision": "approve"}, adm)
    api.call("/api/notices", "POST", {"title": "오늘 데스크 브리핑 10:30",
                                      "body": "속보 대비 클립 ID를 미리 확인해 주세요.", "pinned": True}, adm)
    return adm, kim, ids


def today_str():
    return time.strftime("%Y-%m-%d")


def main():
    data_dir = tempfile.mkdtemp(prefix="nd_e2e_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data_dir, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    api = Api(base)
    for _ in range(80):
        try:
            if api.call("/api/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.15)
    adm, kim, ids = seed(api)
    errors = []
    results = []

    def step(name, fn):
        t0 = time.time()
        fn()
        results.append((name, time.time() - t0))
        print(f"PASS {name} ({time.time() - t0:.1f}s)")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ───────────────────────── 폰 390×844
            m = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                    is_mobile=True, has_touch=True, locale="ko-KR")
            page = m.new_page()
            page.on("pageerror", lambda e: errors.append(f"mobile pageerror: {e}"))
            page.on("console", lambda msg: errors.append(f"mobile console: {msg.text}")
                    if msg.type == "error" and "Failed to load resource" not in msg.text else None)

            def mobile_login_reporter():
                page.goto(base + "/", wait_until="networkidle")
                expect(page.locator("#login")).to_be_visible()
                page.screenshot(path=os.path.join(SHOTS, "01_mobile_login.png"))
                page.fill("#login-name", "김기자")
                page.fill("#login-pin", "1111")
                page.click("#login-go")
                expect(page.locator("#app")).to_be_visible()
                expect(page.locator(".topbar")).to_contain_text("김기자")
            step("폰: 기자 로그인", mobile_login_reporter)

            def mobile_list():
                expect(page.locator(".acard").first).to_be_visible()
                page.screenshot(path=os.path.join(SHOTS, "02_mobile_articles.png"), full_page=False)
            step("폰: 기사 목록", mobile_list)

            def mobile_create():
                page.click("#new-article")
                expect(page.locator("#editor")).to_be_visible()
                page.fill("#ed-title", "모바일에서 쓴 기사 · 공원 준공")
                page.select_option("#ed-type", "단신")
                page.fill("#ed-anchor", "중앙동 시민공원 준공식이 열렸습니다.")
                page.fill("#ed-body", "공원은 주민 쉼터로 조성됐습니다. " * 12)
                dur = page.inner_text("#ed-duration")
                assert dur != "00:00", "소요시간 자동계산 실패"
                page.screenshot(path=os.path.join(SHOTS, "03_mobile_editor.png"))
                page.click("#ed-save")
                expect(page.locator("#editor")).to_be_hidden()
                expect(page.locator(".acard").first).to_contain_text("공원 준공")
            step("폰: 기사 작성·저장", mobile_create)

            def mobile_other_delete_blocked():
                page.locator(".acard", has_text="긴급) 태풍").first.click()
                expect(page.locator("#editor")).to_be_visible()
                assert page.locator("#ed-delete").is_hidden(), "남의 기사에 삭제 버튼이 보임"
                expect(page.locator("#ed-save")).to_be_disabled()
                page.screenshot(path=os.path.join(SHOTS, "04_mobile_other_article.png"))
                page.click("#ed-close")
            step("폰: 남의 기사 삭제 버튼 차단", mobile_other_delete_blocked)

            def mobile_notices():
                page.click('#mainnav button[data-view="notices"]')
                expect(page.locator(".ncard").first).to_be_visible()
                expect(page.locator(".ncard").first).to_contain_text("브리핑")
                page.screenshot(path=os.path.join(SHOTS, "05_mobile_notices.png"))
            step("폰: 공지사항", mobile_notices)

            def mobile_cue_readonly():
                page.click('#mainnav button[data-view="cuesheet"]')
                expect(page.locator("#cue-news-tabs button").first).to_be_visible()
                expect(page.locator("#cue-date")).to_have_value(today_str())
                expect(page.locator("#cue-summary")).to_contain_text("항목")
                # 기자에게는 확정 버튼이 없다
                assert page.locator("#cue-confirm").is_hidden()
                assert page.locator("#cue-news-tabs .addnews").count() == 0
                page.screenshot(path=os.path.join(SHOTS, "06_mobile_cuesheet.png"))
            step("폰: 큐시트 열람(권한)", mobile_cue_readonly)

            m.close()

            # ───────────────────────── 데스크톱 1440×900 (데스크)
            d = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            dp = d.new_page()
            dp.on("pageerror", lambda e: errors.append(f"desktop pageerror: {e}"))
            dp.on("console", lambda msg: errors.append(f"desktop console: {msg.text}")
                   if msg.type == "error" and "Failed to load resource" not in msg.text else None)

            def desktop_login_admin():
                dp.goto(base + "/", wait_until="networkidle")
                dp.click('#login-mode button[data-mode="admin"]')
                dp.fill("#login-pw", "1234")
                dp.click('#login-admin button[type="submit"]')
                expect(dp.locator("#app")).to_be_visible()
                expect(dp.locator("#who")).to_contain_text("데스크")
                dp.screenshot(path=os.path.join(SHOTS, "10_desktop_articles.png"))
            step("PC: 데스크 로그인", desktop_login_admin)

            def desktop_article_list():
                expect(dp.locator(".acard").first).to_be_visible()
                assert dp.locator(".acard").count() >= 5
                dp.click('#status-chips button[data-status="submitted"]')
                dp.wait_for_timeout(400)
                dp.click('#status-chips button[data-status=""]')
                dp.wait_for_timeout(400)
                dp.screenshot(path=os.path.join(SHOTS, "11_desktop_articles_desk.png"))
            step("PC: 기사 목록·필터", desktop_article_list)

            def desktop_editor_v120():
                dp.locator(".acard").first.click()
                expect(dp.locator("#editor")).to_be_visible()
                expect(dp.locator("#ed-flow")).to_contain_text("데스킹 요청")
                expect(dp.locator("#ed-subtitles")).to_be_visible()
                dp.fill("#ed-subtitles", "첫 번째 자막\n두 번째 자막")
                expect(dp.locator("#ed-subcount")).to_contain_text("2줄")
                dp.click("#ed-apply-time")
                dp.wait_for_timeout(300)
                assert "00:" in dp.locator("#ed-duration").inner_text()
                dp.screenshot(path=os.path.join(SHOTS, "22_desktop_editor_v120.png"))
                dp.click("#ed-close")
                dp.wait_for_timeout(200)
                # v2.0.2 UX — 저장하지 않은 변경이 있으면 닫기 전에 확인 창이 뜬다
                if dp.locator("#modal:not(.hidden)").count():
                    expect(dp.locator("#modal-text")).to_contain_text("저장하지 않은 변경사항")
                    dp.click("#modal-ok")
                dp.wait_for_selector("#editor.hidden", state="attached")
                dp.wait_for_timeout(200)
            step("PC: 기사 편집(자막·예상시간·흐름·변경 경고)", desktop_editor_v120)

            def desktop_planning():
                dp.click('#mainnav button[data-view="planning"]')
                expect(dp.locator("#view-planning")).to_be_visible()
                dp.fill("#plan-title", "연말 소비 트렌드")
                dp.fill("#plan-reporter", "김기자")
                dp.select_option("#plan-priority", "중요")
                dp.fill("#plan-note", "시장 상인 인터뷰")
                dp.click("#plan-add-form button[type=submit]")
                dp.wait_for_timeout(600)
                expect(dp.locator("#plan-board .pcard").first.locator('input[data-pact="title"]')).to_have_value("연말 소비 트렌드")
                dp.screenshot(path=os.path.join(SHOTS, "23_desktop_planning.png"))
                # 기사로 전환 → 편집 화면
                dp.locator("#plan-board .pcard").first.locator('[data-pact="convert"]').click()
                dp.wait_for_timeout(900)
                expect(dp.locator("#editor")).to_be_visible()
                expect(dp.locator("#ed-title")).to_have_value("연말 소비 트렌드")
                dp.click("#ed-close")
                dp.wait_for_timeout(400)
                expect(dp.locator("#plan-board .pcard").first).to_contain_text("기사화")
                # 취재 배차
                dp.fill("#dp-time", "09:30")
                dp.fill("#dp-reporter", "김기자")
                dp.fill("#dp-vehicle", "1호차")
                dp.fill("#dp-destination", "부산시청")
                dp.fill("#dp-purpose", "버스 정책 브리핑")
                dp.click("#dispatch-add-form button[type=submit]")
                dp.wait_for_timeout(600)
                expect(dp.locator("#dispatch-table input[value='부산시청']")).to_have_count(1)
                dp.screenshot(path=os.path.join(SHOTS, "24_desktop_dispatch.png"), full_page=True)
            step("PC: 기획 보드·배차·기사 전환", desktop_planning)

            def desktop_cuesheet_build():
                # v2.0.2 — 빈 큐시트는 기본 틀로 자동 채워지므로, 이 단계는 승인 기사 3건이 이미 담긴
                # 뉴스투데이 큐시트를 API 로 만들어 두고 시작한다(첫 화면에서 기본 틀 자동 채움은 v2.0.2 테스트가 따로 확인).
                for _aid in (ids[0], ids[1], ids[3]):
                    st, b = api.call("/api/cuesheets/%s/news2/items" % today_str(), "POST",
                                     {"article_id": _aid}, adm)
                    assert st == 201, b
                dp.click('#mainnav button[data-view="cuesheet"]')
                expect(dp.locator("#rundown-list")).to_be_visible()
                dp.click('#cue-news-tabs button:has-text("뉴스투데이")')
                dp.wait_for_timeout(400)
                dp.fill("#cue-target", "10:00")
                dp.press("#cue-target", "Tab")
                dp.wait_for_timeout(400)
                # 제작진(작성자·아나운서·기술감독·뉴스PD) — 인쇄·내보내기에도 나간다
                for sel, value in (("#cue-staff-writer", "김데스크"), ("#cue-staff-anchor", "이앵커"),
                                   ("#cue-staff-td", "박기술"), ("#cue-staff-pd", "최피디")):
                    dp.fill(sel, value)
                    dp.press(sel, "Tab")
                    dp.wait_for_timeout(350)
                expect(dp.locator("#cue-staff-line")).to_contain_text("박기술")
                expect(dp.locator("#cue-headline")).to_contain_text("뉴스투데이")
                # 승인 기사 3건이 담긴 큐시트(기본 틀 자동 채움 없음)
                rows = dp.locator("#rundown-list .ritem")
                assert rows.count() == 3, rows.count()
                # 순서 위로
                dp.locator("#rundown-list .ritem").nth(2).locator('[data-act="up"]').click()
                dp.wait_for_timeout(300)
                # 상태 ON AIR
                dp.locator("#rundown-list .ritem").first.locator('select[data-act="status"]').select_option("ON AIR")
                dp.wait_for_timeout(350)
                # 속보 표시
                dp.locator("#rundown-list .ritem").first.locator('[data-act="breaking"]').click()
                dp.wait_for_timeout(350)
                import re as _re
                expect(dp.locator("#rundown-list .ritem").first).to_have_class(_re.compile("onair"))
                dp.screenshot(path=os.path.join(SHOTS, "12_desktop_cuesheet.png"))
                # 요약에 목표·오버/언더 표시 (v2.0.2 요약 문구)
                expect(dp.locator("#cue-summary")).to_contain_text("목표")
                expect(dp.locator("#cue-summary")).to_contain_text("실방송")
            step("PC: 큐시트 편성(담기·이동·ON AIR·속보)", desktop_cuesheet_build)

            def desktop_cue_read_presets():
                # v2.0.2 — 앵커는 3장 카드 팝업(한 번 누르면 즉시 반영), 오디오/MIC 는 컨텍스트 팝업
                def anchor_pick(idx, base, vcr=False):
                    r = dp.locator("#rundown-list .ritem").nth(idx)
                    r.locator(".anchor-chip").click()
                    dp.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
                    cls = dp.locator("#ip-anchor-vcr").get_attribute("class") or ""
                    if ("on" in cls) != bool(vcr):
                        dp.click("#ip-anchor-vcr")
                    dp.locator(f'#ip-anchor .anchor-card[data-read="{base}"]').click()
                    dp.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
                    dp.wait_for_timeout(400)

                anchor_pick(0, "male")
                expect(dp.locator("#rundown-list .ritem").nth(0).locator(".anchor-chip")).to_contain_text("남")
                anchor_pick(1, "female", True)
                expect(dp.locator("#rundown-list .ritem").nth(1).locator(".anchor-chip")).to_contain_text("VCR")
                anchor_pick(0, "both", True)
                expect(dp.locator("#rundown-list .ritem").nth(0).locator(".anchor-chip")).to_contain_text("투샷")
                # 오디오/MIC 컨텍스트 팝업 — MIC ON + 오디오 배지 nat 적용
                dp.locator("#rundown-list .ritem").first.locator(".audio-chip").click()
                dp.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
                dp.locator('#ip-mic .ip-mic-btn[data-mic="on"]').click()
                dp.locator('#icon-palette .palette-badge[data-ikey="nat"]').click()
                dp.click("#ip-apply")
                dp.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
                dp.wait_for_timeout(400)
                expect(dp.locator("#rundown-list .ritem").first.locator(".audio-chip")).to_contain_text("ON")
                # P · S
                dp.locator("#rundown-list .ritem").first.locator("button[data-act='prompter']").click()
                dp.wait_for_timeout(500)
                dp.locator("#rundown-list .ritem").first.locator("input[data-act='slate']").fill("13")
                dp.locator("#rundown-list .ritem").first.locator("input[data-act='slate']").press("Tab")
                dp.wait_for_timeout(700)
                expect(dp.locator("#rundown-list .ritem").first.locator("input[data-act='slate']")).to_have_value("13")
                # 비기사 프리셋 — 전타이틀(5초) 원클릭
                dp.click("#cue-add-custom")
                expect(dp.locator("#cue-preset-pop")).to_be_visible()
                dp.click('#cue-preset-pop button[data-preset="전타이틀"]')
                dp.wait_for_timeout(700)
                expect(dp.locator("#rundown-list .kind.k-전타이틀")).to_have_count(1)
                # 뒤 단계(소니 XML)가 남자앵커 표시를 기대하므로 첫 행을 남자 앵커(단독)로 되돌린다
                anchor_pick(0, "male", False)
                expect(dp.locator("#rundown-list .ritem").nth(0).locator(".anchor-chip")).to_contain_text("남")
                dp.screenshot(path=os.path.join(SHOTS, "12a_desktop_read_presets.png"))
            step("PC: 진행 아이콘(남/여/투샷·VCR 조합)·AUDIO·P·S·비기사 프리셋", desktop_cue_read_presets)

            def desktop_cue_custom():
                dp.click("#cue-add-custom")
                dp.click('#cue-preset-pop button[data-preset="__custom"]')
                expect(dp.locator("#custom-sheet")).to_be_visible()
                dp.select_option("#cs-custom-type", "CM")
                dp.fill("#cs-custom-title", "CM 15초")
                dp.fill("#cs-custom-dur", "00:15")
                dp.click("#cs-custom-add")
                dp.wait_for_timeout(600)
                expect(dp.locator("#rundown-list .ritem.custom").last).to_contain_text("CM 15초")
                expect(dp.locator("#cue-summary")).to_contain_text("실방송")
            step("PC: 비기사 항목(CM) 편성", desktop_cue_custom)

            def desktop_export_sony():
                dp.click("#cue-more")
                expect(dp.locator("#cue-more-pop")).to_be_visible()
                with dp.expect_download() as dl:
                    dp.click('#cue-more-pop button[data-export="sony"]')
                name = dl.value.suggested_filename
                assert name.endswith("_cuesheet.xml"), name
                assert name.startswith(today_str().replace("-", "")), name
                raw = open(dl.value.path(), "rb").read()
                assert raw.startswith(b"\xef\xbb\xbf<?xml version=\"1.0\" encoding=\"utf-8\"?>"), raw[:40]
                text = raw.decode("utf-8-sig")
                assert "\t<news>" in text and text.endswith("</news> "), text[-40:]
                assert "<updatetime>" in text
                assert "<sscount>2</sscount>" in text, text[:600]
                assert "<comment>[남자앵커]" in text, text[:900]
                assert "<news_gubun>3</news_gubun>" in text   # CM = 비기사
                assert "<start_time>" in text and "<end_time>" in text
                assert "<body><![CDATA[" in text
                dp.wait_for_timeout(200)
            step("PC: 소니 큐시트 XML 내보내기", desktop_export_sony)

            def desktop_complete():
                dp.click("#cue-complete")
                expect(dp.locator("#modal")).to_be_visible()
                dp.click("#modal-ok")
                dp.wait_for_timeout(700)
                expect(dp.locator("#cue-status")).to_contain_text("방송 완료")
                assert dp.locator("#cue-complete-cancel").is_visible()
                dp.screenshot(path=os.path.join(SHOTS, "13a_desktop_aired.png"))
                dp.click("#cue-complete-cancel")
                dp.wait_for_timeout(600)
                expect(dp.locator("#cue-status")).to_contain_text("작성중")
            step("PC: 방송 완료 확정·취소", desktop_complete)

            def desktop_export_csv():
                dp.click("#cue-more")
                expect(dp.locator("#cue-more-pop")).to_be_visible()
                with dp.expect_download() as dl:
                    dp.click('#cue-more-pop button[data-export="csv"]')
                path = dl.value.path()
                text = open(path, encoding="utf-8-sig").read()
                assert text.splitlines()[0].startswith("뉴스,순번"), text.splitlines()[0]
                assert "뉴스투데이" in text.splitlines()[1], text.splitlines()[1]
                assert "ON AIR" in text
                assert "박기술" in text and "최피디" in text, text[:400]
                dp.wait_for_timeout(300)
            step("PC: CSV 내보내기", desktop_export_csv)

            def desktop_export_maxnine():
                dp.click("#cue-more")
                expect(dp.locator("#cue-more-pop")).to_be_visible()
                with dp.expect_download() as dl:
                    dp.click('#cue-more-pop button[data-export="maxnine"]')
                name = dl.value.suggested_filename
                assert name.endswith(".xml"), name
                text = open(dl.value.path(), encoding="utf-8").read()
                assert text.startswith("<CUESHEET>"), text[:80]
                assert text.endswith("</CUESHEET>"), text[-40:]
                assert "<TITLE>뉴스투데이</TITLE>" in text
                assert "<NUM>1</NUM>" in text and "<TYPE>" in text
                assert "SKIP" not in text
                dp.wait_for_timeout(200)
            step("PC: MaxNine 송출 XML 내보내기", desktop_export_maxnine)

            def desktop_confirm():
                dp.on("dialog", lambda dlg: dlg.accept())
                dp.click("#cue-confirm")
                expect(dp.locator("#modal")).to_be_visible()
                dp.click("#modal-ok")
                dp.wait_for_timeout(700)
                expect(dp.locator("#cue-status")).to_contain_text("확정")
                assert dp.locator("#cue-unlock").is_visible()
                dp.screenshot(path=os.path.join(SHOTS, "13_desktop_confirmed.png"))
            step("PC: 큐시트 확정·잠금", desktop_confirm)

            def desktop_locked():
                # v2.0.2 — 확정·잠금 상태에서는 행 조작(위로 이동·상태 변경) 버튼이 잠긴다
                assert dp.locator("#rundown-list .ritem").first.locator('[data-act="up"]').is_disabled() is True
                assert dp.locator("#rundown-list select[data-act=status]").first.is_disabled()
            step("PC: 확정 후 잠금 확인", desktop_locked)

            def desktop_print():
                pg = d.new_page()
                pg.goto(base + "/print.html?date=" + today_str() + "&news=news2", wait_until="networkidle")
                expect(pg.locator("table.cs-table")).to_be_visible()
                expect(pg.locator(".cs-title")).to_contain_text("뉴스투데이")
                expect(pg.locator(".cs-staff")).to_contain_text("TD:박기술")
                # 사진 양식 — 10개 열 · 한 장 28줄 · 결재란 3칸
                heads = pg.locator("table.cs-table thead th").all_inner_texts()
                assert [h.replace(" ", "").replace("\xa0", "") for h in heads] == ["NO", "소요", "누적", "제목", "VIDEO", "AUDIO", "기자", "비고", "P", "S"], heads
                assert pg.locator("table.cs-table tbody tr").count() == 28
                assert pg.locator(".cs-sign th").all_inner_texts() == ["담당", "팀장", "국장"]
                expect(pg.locator(".cs-meta")).to_contain_text("Page: 1 / 1")
                # v2.0.2 인쇄 양식은 앵커 캐릭터 이미지(.panchor) — 구 SVG(.aicon)도 허용
                assert pg.locator("table.cs-table .panchor, table.cs-table .aicon").count() >= 1
                assert pg.locator("table.cs-table .atxt").count() >= 1
                pg.screenshot(path=os.path.join(SHOTS, "14_print.png"), full_page=True)
                pg.pdf(path=os.path.join(SHOTS, "14_print.pdf"), width="257mm", height="364mm", print_background=True)
                pg.close()
            step("PC: 인쇄(PDF) 보기 — 사진 양식 10열·28줄", desktop_print)

            def desktop_print_pages():
                """28줄을 넘으면 다음 장으로 — 머리말 반복·Page 2/2·빈 줄 번호 이어짐."""
                items = [{"id": f"it_p{i}", "article_id": "", "title": "시험 항목 " + str(i),
                          "type": "기타", "duration_sec": 10, "status": "대기"} for i in range(1, 34)]
                status, _ = api.call("/api/cuesheets/" + today_str() + "/news4", "PUT", {"items": items}, adm)
                assert status == 200, status
                pg = d.new_page()
                pg.goto(base + "/print.html?date=" + today_str() + "&news=news4", wait_until="networkidle")
                expect(pg.locator("article.page")).to_have_count(2)
                expect(pg.locator("article.page").nth(1).locator(".cs-meta")).to_contain_text("Page: 2 / 2")
                assert pg.locator("article.page").nth(1).locator("table.cs-table tbody tr").count() == 28
                rows2 = pg.locator("article.page").nth(1).locator("table.cs-table tbody tr")
                second_first_no = rows2.first.locator("td").first.inner_text()
                assert second_first_no.strip() == "29", second_first_no
                last_blank_no = rows2.last.locator("td").first.inner_text()
                assert last_blank_no.strip() == "56", last_blank_no
                pg.screenshot(path=os.path.join(SHOTS, "14b_print_pages.png"), full_page=True)
                pg.close()
            step("PC: 인쇄 2장 분할(Page 2/2·줄번호 이어짐)", desktop_print_pages)

            def desktop_prompter():
                pg = d.new_page()
                pg.set_viewport_size({"width": 1440, "height": 900})
                pg.goto(base + "/prompter.html?date=" + today_str() + "&news=news2", wait_until="networkidle")
                expect(pg.locator(".item").first).to_be_visible()
                expect(pg.locator("#pnews")).to_contain_text("뉴스투데이")
                expect(pg.locator("#pstatus")).to_contain_text("확정")
                expect(pg.locator("#pstaff")).to_contain_text("박기술")
                pg.screenshot(path=os.path.join(SHOTS, "15_prompter.png"))
                # 자동 스크롤
                before = pg.evaluate("window.scrollY")
                pg.keyboard.press("Space")
                pg.wait_for_timeout(1200)
                pg.keyboard.press("Space")
                after = pg.evaluate("window.scrollY")
                assert after > before, (before, after)
                # 글씨 크기/거울/다음 꼭지
                pg.click("#pmirror")
                assert pg.evaluate("document.body.classList.contains('mirror')")
                pg.click("#pplay")
                pg.wait_for_timeout(300)
                pg.click("#pplay")
                pg.keyboard.press("n")
                pg.wait_for_timeout(500)
                pg.screenshot(path=os.path.join(SHOTS, "16_prompter_mirror.png"))
                pg.close()
            step("PC: 프롬프터(자동스크롤·거울·꼭지 이동)", desktop_prompter)

            def prompter_live_update():
                pg = d.new_page()
                pg.goto(base + "/prompter.html?date=" + today_str() + "&news=news3", wait_until="networkidle")
                expect(pg.locator(".loading")).to_be_visible()
                # 데스크가 뉴스라인 큐시트를 새로 편성
                st, b = api.call("/api/cuesheets/%s/news3/items" % today_str(), "POST", {"article_id": ids[3]}, adm)
                assert st == 201, b
                api.call("/api/cuesheets/%s/news3/confirm" % today_str(), "POST", {}, adm)
                pg.wait_for_timeout(9500)
                expect(pg.locator(".item").first).to_be_visible()
                expect(pg.locator("#psync")).to_contain_text("동기화")
                pg.screenshot(path=os.path.join(SHOTS, "17_prompter_live.png"))
                pg.close()
            step("PC: 프롬프터 자동 동기화(데스크 편성 반영)", prompter_live_update)

            def desktop_settings():
                dp.click('#mainnav button[data-view="settings"]')
                expect(dp.locator("#settings-admin")).to_be_visible()
                expect(dp.locator("#lan-primary")).to_contain_text("http://")
                expect(dp.locator("#program-list .prow")).to_have_count(4)
                dp.screenshot(path=os.path.join(SHOTS, "18_desktop_settings.png"), full_page=True)
                # 뉴스 이름 변경
                first = dp.locator("#program-list .prow input").first
                first.fill("모닝와이드 (평일)")
                first.press("Tab")
                dp.wait_for_timeout(700)
                expect(dp.locator("#cue-news-tabs")).to_contain_text("모닝와이드 (평일)")
            step("PC: 설정(사내망 주소·뉴스 제목 변경)", desktop_settings)

            def desktop_server_panel():
                """v1.2.1 — 설정 탭의 [서버 상태 · 사내망 접속] 묶음과 상단 배지 이동."""
                dp.click('#mainnav button[data-view="settings"]')
                expect(dp.locator("#panel-lan-admin")).to_be_visible()
                expect(dp.locator("#srv-state")).to_have_text("서버 실행 중")
                expect(dp.locator("#srv-meta")).to_contain_text("포트")
                expect(dp.locator("#lan-primary")).to_contain_text("http://")
                expect(dp.locator("#lan-copy")).to_be_visible()
                dp.click("#lan-copy")                       # 주소 복사 토스트
                # 이 PC 화면이므로 [서버 완전 종료]가 보인다 — 실제로 누르지는 않는다(테스트 서버가 꺼진다)
                expect(dp.locator("#srv-shutdown")).to_be_visible()
                expect(dp.locator("#srv-open-web")).to_be_visible()
                # 실행기 없이 띄운 테스트 서버 → [전용 창으로 열기]는 숨김
                expect(dp.locator("#srv-open-app")).to_be_hidden()
                # 상단 '사내망 로컬' 배지를 누르면 설정의 서버 섹션으로 이동
                dp.click('#mainnav button[data-view="articles"]')
                dp.click("#mode-chip")
                dp.wait_for_timeout(500)
                expect(dp.locator("#view-settings")).to_be_visible()
                expect(dp.locator("#srv-state")).to_be_in_viewport()
                dp.locator("#panel-lan-admin").screenshot(
                    path=os.path.join(SHOTS, "43_settings_server_panel.png"))
                dp.screenshot(path=os.path.join(SHOTS, "44_settings_server_panel_full.png"))
            step("PC: 설정 서버 상태·사내망 접속(배지 이동·종료 버튼)", desktop_server_panel)

            def desktop_logo():
                logo = os.path.join(ROOT, "tests", "assets", "logo_test.png")
                dp.set_input_files("#set-logo-input", logo)
                dp.wait_for_timeout(900)
                assert dp.locator("#logo-preview img").count() == 1
                assert dp.evaluate("!!document.querySelector('.topbar .logo-img')")
                dp.screenshot(path=os.path.join(SHOTS, "19_desktop_logo.png"))
            step("PC: 로고 업로드", desktop_logo)

            def desktop_user_mgmt():
                dp.click('#mainnav button[data-view="settings"]')
                dp.fill("#user-name-new", "최기자")
                dp.fill("#user-pin-new", "4444")
                dp.select_option("#user-role-new", "admin")       # 역할 선택(관리자)
                dp.click("#user-add")
                dp.wait_for_timeout(800)
                expect(dp.locator("#user-list")).to_contain_text("최기자")
                row = dp.locator("#user-list .urow", has_text="최기자")
                expect(row.locator(".role")).to_have_text("관리자")
                dp.screenshot(path=os.path.join(SHOTS, "42_roles_user_list.png"))
                # 기자로 되돌리기
                row.locator('[data-uact="role"]').click()
                expect(dp.locator("#modal")).to_be_visible()
                dp.click("#modal-ok")
                dp.wait_for_timeout(800)
                expect(dp.locator("#user-list .urow", has_text="최기자").locator(".role")).to_have_text("기자")
            def desktop_status_window():
                pg = d.new_page()
                pg.set_viewport_size({"width": 560, "height": 470})
                pg.goto(base + "/status.html", wait_until="networkidle")
                expect(pg.locator("#local")).to_contain_text("127.0.0.1")
                expect(pg.locator("#lan")).to_be_visible()
                expect(pg.locator("#open")).to_contain_text("뉴스 데스크 열기")
                expect(pg.locator("#quit")).to_be_visible()
                expect(pg.locator(".note")).to_contain_text("닫아도 서버는 계속 실행")
                pg.screenshot(path=os.path.join(SHOTS, "16_status_window.png"))
                pg.close()
            step("PC: 서버 상태 창(주소·열기·종료 버튼)", desktop_status_window)

            def desktop_prompter_keys():
                pg = d.new_page()
                pg.set_viewport_size({"width": 1440, "height": 900})
                pg.goto(base + "/prompter.html?date=" + today_str() + "&news=news2", wait_until="networkidle")
                expect(pg.locator(".item").first).to_be_visible()
                pg.evaluate("window.scrollTo(0, 0)")
                pg.wait_for_timeout(700)
                idx = lambda: pg.evaluate("Number(document.body.dataset.activeIndex || -1)")
                def wait_idx(target, timeout=2500):
                    end = time.time() + timeout
                    while time.time() < end:
                        if idx() == target:
                            return True
                        pg.wait_for_timeout(100)
                    return False
                start = idx()
                assert start >= 0, "현재 꼭지 표시를 읽지 못했습니다"
                # 넘패드 6 = 다음 기사, 넘패드 4 = 이전 기사 (숫자 6 도 함께)
                pg.keyboard.press("Numpad6")
                assert wait_idx(start + 1), ("numpad6", start, idx())
                pg.keyboard.press("Numpad4")
                assert wait_idx(start), ("numpad4", idx())
                pg.keyboard.press("Digit6")
                assert wait_idx(start + 1), ("digit6", idx())
                # 넘패드 5 / 0 = 재생·일시정지 (v2.1.1: 아이콘+라벨 버튼 — .on 클래스와 라벨로 확인)
                pg.keyboard.press("Numpad5")
                expect(pg.locator("#pplay")).to_have_class(__import__("re").compile(r"\bon\b"))
                expect(pg.locator("#pplay")).to_contain_text("일시정지")
                pg.keyboard.press("Numpad0")
                expect(pg.locator("#pplay")).not_to_have_class(__import__("re").compile(r"\bon\b"))
                expect(pg.locator("#pplay")).to_contain_text("재생")
                # 단축키 변경 — [키 지정] 뒤 넘패드9 를 누르면 '다음 기사'가 그 키로 동작한다
                pg.click("#pkeys")
                expect(pg.locator("#keysheet")).to_be_visible()
                pg.screenshot(path=os.path.join(SHOTS, "17_prompter_keys.png"))
                pg.locator('#ks-list [data-bind="next"]').click()
                pg.keyboard.press("Numpad9")
                pg.wait_for_timeout(400)
                stored = pg.evaluate("localStorage.getItem('nd.p.keys')") or ""
                assert "Numpad9" in stored, stored
                expect(pg.locator('#ks-list [data-act="next"]')).to_contain_text("넘패드9")
                pg.click("#ks-close")
                expect(pg.locator("#keysheet")).to_be_hidden()
                before = idx()
                pg.keyboard.press("Numpad9")
                assert wait_idx(before + 1), ("custom key", before, idx())
                # 기본값 복원
                pg.click("#pkeys")
                pg.click("#ks-reset")
                pg.wait_for_timeout(300)
                assert not (pg.evaluate("localStorage.getItem('nd.p.keys')") or ""), "초기화 실패"
                pg.screenshot(path=os.path.join(SHOTS, "18_prompter_keys_reset.png"))
                pg.click("#ks-close")
                pg.close()
            step("PC: 프롬프터 단축키(넘패드·방향키·키 변경)", desktop_prompter_keys)

            step("PC: 사용자 추가·역할(기자/관리자) 변경", desktop_user_mgmt)

            def mobile_prompter():
                m2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                         is_mobile=True, has_touch=True, locale="ko-KR")
                pg = m2.new_page()
                pg.goto(base + "/", wait_until="networkidle")
                pg.fill("#login-name", "김기자")
                pg.fill("#login-pin", "1111")
                pg.click("#login-go")
                pg.wait_for_selector("#app", state="visible")
                pg.goto(base + "/prompter.html?date=" + today_str() + "&news=news2", wait_until="networkidle")
                expect(pg.locator(".item").first).to_be_visible()
                expect(pg.locator(".body p").first).to_be_visible()   # 문단이 끊겨 보여야 한다
                pg.screenshot(path=os.path.join(SHOTS, "20_mobile_prompter.png"))
                pg.keyboard.press("n")
                pg.wait_for_timeout(600)
                pg.screenshot(path=os.path.join(SHOTS, "21_mobile_prompter_next.png"))
                m2.close()
            step("폰: 프롬프터", mobile_prompter)

            d.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(data_dir, ignore_errors=True)

    print("\n--- 결과 ---")
    for name, dt in results:
        print(f"  {name}: {dt:.1f}s")
    if errors:
        print("\nJS 오류:")
        for e in errors[:20]:
            print("  ", e)
        raise SystemExit(1)
    print("\nALL PASS — 스크린샷:", SHOTS)


if __name__ == "__main__":
    main()
