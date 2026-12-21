# -*- coding: utf-8 -*-
"""UBC 통합 보도정보시스템 v2.0 — 실제 서버를 띄워 Playwright 로 화면 캡처.

실행:
    python3 tests/make_v2_shots.py [--out /workspace/downloads]

캡처(기본 이름):
    ubc_news_v2_login.png            로그인(1366×900)
    ubc_news_v2_admin_pc_1920.png    관리자/데스크 PC 1920×1080 (기사 미리보기·이력·훅)
    ubc_news_v2_editor_tabs.png      기사 편집 — 멀티 출력 탭(쇼츠)
    ubc_news_v2_cuesheet_1920.png    큐시트 1920×1080 (30종 아이콘 팔레트 · 캐릭터 배지 · BACK-TIMING · 송출)
    ubc_news_v2_cuesheet_1366.png    큐시트 1366×768
    ubc_news_v2_viewer_tablet.png    태블릿 생방송 뷰어 /viewer 1024×768 (다크)
    ubc_news_v2_viewer_light.png     태블릿 생방송 뷰어 라이트 전환
    ubc_news_v2_print_preview.png    큐시트 인쇄(PDF) 미리보기 — 로고 · 캐릭터 앵커 이미지
    ubc_news_v2_mobile_articles.png  모바일 390×844 — 기사
    ubc_news_v2_mobile_cuesheet.png  모바일 390×844 — 큐시트
"""
from __future__ import annotations

import argparse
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DATE = "2026-12-22"
NEWS = "news1"
ADMIN_PW = "admin1234"

# 이 환경에 미리 받아 둔 브라우저 공유 라이브러리(있으면 자동 사용)
_PWLIB = "/workspace/pwlibs/lib"
if os.path.isdir(_PWLIB):
    _old = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = _PWLIB + ((":" + _old) if _old else "")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Client:
    def __init__(self, base: str):
        self.base = base

    def call(self, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?=&:%,."), data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            raise RuntimeError(f"HTTP {e.code} {method} {path}: {raw[:300]!r}")


def seed(c: Client):
    c.call("/api/setup", "POST", {"password": ADMIN_PW})
    admin = c.call("/api/auth/login", "POST", {"mode": "admin", "password": ADMIN_PW})[1]["token"]
    for name, pin, role in (("김기자", "1234", "reporter"), ("박데스크", "5678", "desk"),
                            ("이송출", "3333", "editor"), ("최앵커", "4444", "anchor")):
        c.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, admin)
    rep = c.call("/api/auth/login", "POST", {"mode": "reporter", "name": "김기자", "pin": "1234"})[1]["token"]
    desk = c.call("/api/auth/login", "POST", {"mode": "reporter", "name": "박데스크", "pin": "5678"})[1]["token"]

    # 프로그램 — 프라임뉴스(19:00~20:30)
    c.call(f"/api/programs/{NEWS}", "PATCH", {"name": "저녁 종합뉴스", "air_time": "1900", "end_time": "203000"}, admin)

    def sicks(v):
        return int(v)

    articles = {}
    specs = [
        ("opening", {"title": "앵커 오프닝 · 헤드라인 3건", "type": "단신",
                     "anchor": "부산시 예산안 통과, 기장군 원전 안전 점검, 울산 태화강 수질 개선 소식입니다.",
                     "body": "오늘의 주요 뉴스 헤드라인입니다. 먼저 부산시 내년 예산안이 7조 8천억 원 규모로 통과됐습니다.",
                     "subtitles": ["헤드라인 3건"], "keywords": ["헤드라인"]}),
        ("budget", {"title": "부산시 내년 예산안 7조 8천억 원 통과", "type": "리포트",
                    "anchor": "부산시 내년 예산안이 7조 8천억 원 규모로 통과됐습니다. 복지와 도시철도 예산이 크게 늘었습니다.",
                    "body": "부산시의회는 오늘 본회의를 열고 내년도 예산안을 7조 8천억 원 규모로 확정했습니다. "
                            "복지 분야 예산은 올해보다 8.4% 늘었고, 도시철도 염호선 연장 사업에도 1천 200억 원이 새로 편성됐습니다. "
                            "시는 내년 상반기부터 순차적으로 사업을 집행하겠다고 밝혔습니다.",
                    "subtitles": ["부산시 예산안 통과", "복지·도시철도 예산 확대", "7조 8천억 원 규모"],
                    "keywords": ["부산시", "예산안", "부산시의회"], "clip_id": "C12345",
                    "outputs": {"shorts": {"hook": "부산시 예산 7조 8천억, 어디에 쓰이나",
                                            "summary_3lines": ["복지 예산 8.4% 늘어", "도시철도 연장 1,200억 신규 편성", "내년 상반기부터 집행"],
                                            "hashtags": "부산시, 예산안, 쇼츠", "target_sec": 45},
                                "web": {"title": "부산시 내년 예산안 7조 8천억 원 통과…복지·도시철도 확대",
                                        "summary": "부산시의회가 내년도 예산안을 7조 8천억 원 규모로 확정했다. 복지 예산은 8.4% 늘고 도시철도 연장에 1,200억 원이 새로 편성됐다.",
                                        "tags": "부산시, 예산안, 도시철도"},
                                "sns": {"text": "부산시 내년 예산안 7조 8천억 원 통과. 복지·도시철도 예산이 크게 늘었습니다. 상세 내용은 홈페이지에서 확인하세요.",
                                        "hashtags": "#부산시 #예산안 #도시철도"}}}),
        ("gijang", {"title": "기장군 원전 안전 점검… 지진 대비 설비 확충", "type": "리포트",
                    "anchor": "기장군이 원전 안전 점검에 나섰습니다. 지진 대비 설비를 대폭 확충하고 주민 설명회도 엽니다.",
                    "body": "기장군은 오늘부터 관내 원자력발전소 주변 안전 점검에 들어갔습니다. 이번 점검에서는 지진 대비 비상발전 설비와 "
                            "방재 로봇 운용 현황을 집중적으로 살핍니다. 군은 이달 안에 주민 설명회를 열어 결과를 공개할 계획입니다.",
                    "subtitles": ["기장군 원전 안전 점검", "지진 대비 설비 확충"], "keywords": ["기장군", "원전", "안전점검"], "clip_id": "C12346",
                    "outputs": {"shorts": {"hook": "기장군 원전 안전 점검, 무엇을 보나", "summary_3lines": ["지진 대비 비상발전 설비", "방재 로봇 운용 현황", "이달 안 주민 설명회"],
                                            "hashtags": "기장군, 원전, 안전", "target_sec": 40},
                                "web": {"title": "기장군 원전 안전 점검 착수…지진 대비 설비 확충",
                                        "summary": "기장군이 원전 주변 안전 점검에 들어갔다. 지진 대비 설비와 방재 로봇 운용 현황을 점검한다.",
                                        "tags": "기장군, 원전"}}}),
        ("taehwa", {"title": "울산 태화강 수질 개선 사업 착수", "type": "단신",
                    "anchor": "울산 태화강 수질 개선 사업이 시작됩니다. 드론 항공 화면으로 현장을 함께 보시겠습니다.",
                    "body": "울산시는 태화강 상류 생태 복원과 수질 개선을 위한 3년 사업에 착수했습니다. 드론으로 촬영한 현장 모습을 영상으로 전해드립니다.",
                    "subtitles": ["태화강 수질 개선 사업 착수", "드론 항공 화면"], "keywords": ["울산", "태화강", "환경"], "clip_id": "C12347",
                    "outputs": {"shorts": {"hook": "울산 태화강이 달라진다", "summary_3lines": ["3년 사업 착수", "상류 생태 복원", "드론으로 본 현장"],
                                            "hashtags": "울산, 태화강", "target_sec": 30}}}),
        ("hanpa", {"title": "겨울 한파 대비 취약계층 난방 지원", "type": "리포트",
                   "anchor": "갑자기 찾아온 한파에 취약계층 난방 지원이 시작됐습니다. 전화 연결로 취재했습니다.",
                   "body": "기장군은 한파 취약계층 1,200가구를 대상으로 난방비와 보일러 점검을 지원합니다. 담당자와 전화로 연결해 자세한 내용을 들어보겠습니다.",
                   "subtitles": ["겨울 한파 대비 취약계층 난방 지원"], "keywords": ["한파", "취약계층", "난방"], "clip_id": "C12348"}),
        ("closing", {"title": "앵커 클로징", "type": "단신",
                     "anchor": "오늘의 주요 뉴스는 여기까지입니다. 내일도 알찬 소식으로 찾아뵙겠습니다.",
                     "body": "프라임뉴스를 마칩니다. 시청해 주셔서 감사합니다.", "subtitles": ["오늘의 뉴스는 여기까지"], "keywords": ["클로징"]}),
    ]
    for key, data in specs:
        st, r = c.call("/api/articles", "POST", {**data, "air_date": DATE}, rep)
        articles[key] = r["article"]

    # 원고 이력 2판(예산안) — 저장할 때마다 직전 판이 자동 스냅샷
    b = articles["budget"]
    for i, note in enumerate(("1차 초안", "2차 수정")):
        payload = {k: b.get(k) for k in ("title", "type", "anchor", "body", "subtitles", "keywords", "clip_id", "air_date", "outputs")}
        payload["body"] = b["body"] + f"\n\n[{note} 기준 추가 취재 내용입니다.]"
        st, r = c.call(f"/api/articles/{b['id']}", "PUT", {**payload, "base_rev": b["rev"]}, rep)
        b = r["article"]; articles["budget"] = b

    # 나머지 기사 목록용(초안·송고·반려)
    st, draft = c.call("/api/articles", "POST", {"title": "울산항 미세먼지 저감 대책 발표", "type": "리포트",
                                                "anchor": "울산항 미세먼지 저감 대책이 발표됐습니다.",
                                                "body": "울산시가 항만 미세먼지 저감을 위한 단계별 대책을 내놓았습니다.", "air_date": DATE}, rep)
    st, pend = c.call("/api/articles", "POST", {"title": "부산시의회 내년도 예산안 심사 현황", "type": "리포트",
                                               "anchor": "부산시의회 예산 심사가 진행 중입니다.",
                                               "body": "상임위별 예산 심사가 이어지고 있습니다.", "air_date": DATE}, rep)
    c.call(f"/api/articles/{pend['article']['id']}/submit", "POST", {}, rep)
    st, rej = c.call("/api/articles", "POST", {"title": "동해선 조기 증차 요구 확산", "type": "단신",
                                              "anchor": "동해선 조기 증차 요구가 확산되고 있습니다.",
                                              "body": "출근길 혼잡을 호소하는 주민들의 요구가 커지고 있습니다.", "air_date": DATE}, rep)
    c.call(f"/api/articles/{rej['article']['id']}/submit", "POST", {}, rep)
    c.call(f"/api/articles/{rej['article']['id']}/review", "POST", {"decision": "reject", "note": "취재원 확인 필요"}, desk)

    # 승인 완료(큐시트 담기 대상)
    for key in ("opening", "budget", "gijang", "taehwa", "hanpa", "closing"):
        aid = articles[key]["id"]
        cur = c.call(f"/api/articles/{aid}", token=desk)[1]["article"]
        if cur["status"] in ("draft", "rejected"):
            c.call(f"/api/articles/{aid}/submit", "POST", {}, rep)
        c.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve", "note": ""}, desk)
    # 왼쪽 [담을 기사] 에 보이도록 승인된 기사 하나는 큐시트에 넣지 않는다
    did = draft["article"]["id"]
    c.call(f"/api/articles/{did}/submit", "POST", {}, rep)
    c.call(f"/api/articles/{did}/review", "POST", {"decision": "approve", "note": ""}, desk)

    # 큐시트 — 기사 6건 담은 뒤 비기사(전타이틀·브레이크·FLOAT)를 끼워 9행으로 저장
    ids = {}
    for key in ("opening", "budget", "gijang", "taehwa", "hanpa", "closing"):
        st, cue = c.call(f"/api/cuesheets/{DATE}/{NEWS}/items", "POST", {"article_id": articles[key]["id"]}, desk)
        ids[key] = [it["id"] for it in cue["cuesheet"]["items"] if it.get("article_id") == articles[key]["id"]][-1]

    def art_item(key, read="", icons=None, status="대기", note="", audio=None):
        it = {"id": ids[key], "article_id": articles[key]["id"], "status": status, "breaking": False,
              "note": note, "read": read or "male", "icons": icons or []}
        if audio:
            it["audio"] = audio
        return it

    items = [
        {"id": "it_title01", "article_id": "", "custom": True, "title": "전타이틀", "type": "전타이틀",
         "duration_sec": 5, "status": "완료", "breaking": False, "note": "", "read": "vcr", "audio": "vcr",
         "icons": ["title"]},
        art_item("opening", "male", ["am", "head"], "완료", "헤드라인 3건",
                 audio="a_s"),
        art_item("budget", "female", ["2s", "lte", "cg", "vcr"], "ON AIR", "현장 LTE 연결 확인 · 자막 2건",
                 audio="a_vcr_r"),
        art_item("gijang", "both", ["af", "sng", "vcr"], "대기", "중계차 SNG 연결 대기", audio="a_vcr_r"),
        art_item("taehwa", "female", ["af", "drone", "cg"], "대기", "드론 항공 화면", audio="a_s"),
        art_item("hanpa", "male", ["am", "tel", "vcr"], "대기", "전화 연결 인터뷰 1건", audio="a_vcr_r"),
        {"id": "it_break01", "article_id": "", "custom": True, "title": "브레이크(광고)", "type": "브레이크",
         "duration_sec": 30, "status": "대기", "breaking": False, "note": "", "read": "vcr", "audio": "vcr",
         "icons": ["cm"], "break": True},
        {"id": "it_float01", "article_id": "", "custom": True, "title": "보류 항목 — 현장 연결 대기", "type": "기타",
         "duration_sec": 40, "status": "대기", "breaking": False, "note": "현장 상황에 따라 편성", "read": "",
         "audio": "", "icons": [], "float": True},
        art_item("closing", "female", ["af", "cg"], "대기", "클로징", audio="a"),
    ]
    st, cue = c.call(f"/api/cuesheets/{DATE}/{NEWS}", "PUT", {
        "title": "오늘의 주요 뉴스", "target_sec": 390, "items": items,
        "staff": {"writer": "박데스크", "anchor": "최앵커", "td": "장주영", "pd": "박PD"},
    }, desk)
    # 기사 길이는 원고 분량으로 자동 계산되므로, 실제 실방송 누적보다 목표를 10초 짧게 잡아 +00:10 오버로 맞춘다
    used_sec = cue["cuesheet"].get("used_duration_sec") or 0
    st, cue = c.call(f"/api/cuesheets/{DATE}/{NEWS}", "PUT", {"target_sec": max(0, int(used_sec) - 10)}, desk)
    # 완료 체크 2건(1·2행) · ON AIR 메모
    cue_items = cue["cuesheet"]["items"]
    c.call("/api/viewer/check", "POST", {"date": DATE, "news": NEWS, "item_id": cue_items[0]["id"], "checked": True}, desk)
    c.call("/api/viewer/check", "POST", {"date": DATE, "news": NEWS, "item_id": cue_items[1]["id"], "checked": True}, desk)
    c.call("/api/viewer/check", "POST", {"date": DATE, "news": NEWS, "item_id": cue_items[2]["id"],
                                         "memo": "현장 LTE 연결 확인 · 자막 2건 송출"}, desk)
    # 스냅샷·UBC 모의 저장 이력 남기기
    c.call(f"/api/cuesheets/{DATE}/{NEWS}/snapshot", "POST", {}, desk)
    c.call("/api/ubc/save", "POST", {"date": DATE, "news": NEWS}, desk)
    # 오늘의 기획·배차·공지·수신함
    c.call(f"/api/planning/{DATE}/issues", "POST", {"title": "부산시 내년 예산안 심층 보도", "reporter": "김기자", "priority": "중요"}, desk)
    c.call(f"/api/planning/{DATE}/issues", "POST", {"title": "기장군 원전 안전 점검 현장 취재", "reporter": "박데스크", "priority": "보통"}, desk)
    c.call(f"/api/planning/{DATE}/dispatch", "POST", {"time": "09:30", "reporter": "김기자", "vehicle": "취재차 1", "destination": "부산시의회", "purpose": "예산안 심사 취재"}, desk)
    c.call("/api/notices", "POST", {"title": "통합 보도정보시스템 v2.0 오픈 안내", "body": "기사·큐시트·프롬프터를 하나의 화면에서 씁니다. 큐시트 표준 아이콘 30종과 BACK-TIMING, 비상 스냅샷을 새로 넣었습니다.", "pinned": True}, desk)
    c.call("/api/inbox", "POST", {"source": "보도자료", "sender": "기장군청 홍보담당관", "title": "기장군 원전 안전 점검 추진 계획 알림", "body": "기장군이 오는 22일부터 관내 원전 주변 안전 점검을 시작합니다.", "link": "https://example.invalid/gijang-notice"}, rep)
    c.call("/api/inbox", "POST", {"source": "와이어", "sender": "뉴시스", "title": "울산 태화강 수질 개선 사업 착수", "body": "울산시가 태화강 상류 생태 복원 사업에 착수했습니다."}, rep)
    return {"admin": admin, "rep": rep, "desk": desk, "articles": articles, "ids": ids}


def wait_for(server_health: str, timeout: float = 15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(server_health, timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("서버가 뜨지 않았습니다.")


def shots(base: str, out_dir: str):
    from playwright.sync_api import sync_playwright
    os.makedirs(out_dir, exist_ok=True)
    errors = []

    def attach(page, label):
        page.on("pageerror", lambda e: errors.append(f"[{label}] pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"[{label}] console.{m.type}: {m.text}") if m.type == "error" else None)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        # 1) 로그인 화면
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
        page = ctx.new_page(); attach(page, "login")
        page.goto(base + "/", wait_until="networkidle")
        page.wait_for_selector("#login:not(.hidden)", timeout=10000)
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(out_dir, "ubc_news_v2_login.png"))
        # 2) 관리자 PC 1920×1080
        page.set_viewport_size({"width": 1920, "height": 1080})
        page.click('#login-mode button[data-mode="admin"]')
        page.fill("#login-pw", ADMIN_PW)
        page.press("#login-pw", "Enter")
        page.wait_for_selector("#app:not(.hidden)", timeout=15000)
        page.wait_for_selector(".acard", timeout=15000)
        page.wait_for_timeout(700)
        # 첫 기사(예산안) 선택 → 미리보기·이력 로딩 후 편집 닫기
        cards = page.locator("#article-list .acard")
        target_idx = 0
        for i in range(cards.count()):
            if "예산안" in (cards.nth(i).inner_text() or ""):
                target_idx = i; break
        cards.nth(target_idx).click()
        page.wait_for_selector("#editor:not(.hidden)", timeout=10000)
        # 멀티 출력 탭(유튜브 쇼츠) 캡처
        page.click('#ed-tabs button[data-etab="shorts"]')
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(out_dir, "ubc_news_v2_editor_tabs.png"))
        page.click("#ed-close")
        page.wait_for_selector("#editor.hidden", state="attached", timeout=5000)
        page.wait_for_timeout(900)
        page.screenshot(path=os.path.join(out_dir, "ubc_news_v2_admin_pc_1920.png"))

        # 3) 큐시트 1920×1080
        page.click('#mainnav button[data-view="cuesheet"]')
        page.wait_for_selector("#view-cuesheet:not(.hidden)", timeout=8000)
        page.wait_for_selector("#rundown-list .ritem", timeout=15000)
        page.wait_for_timeout(900)
        # 3번째 행(예산안 — ON AIR) 선택 → 오른쪽 미리보기·이력
        rows = page.locator("#rundown-list .ritem")
        if rows.count() >= 3:
            rows.nth(2).click()
        page.wait_for_timeout(900)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(400)
        # 팔레트가 열려 있는지(데스크톱) 확인 후 캡처
        page.screenshot(path=os.path.join(out_dir, "ubc_news_v2_cuesheet_1920.png"))
        # 아래쪽 행(4~9행)과 송출 연결 상태 카드가 보이게 살짝 스크롤해 한 장 더
        page.evaluate("window.scrollBy(0, 470)")
        page.wait_for_timeout(450)
        page.screenshot(path=os.path.join(out_dir, "ubc_news_v2_cuesheet_rows_1920.png"))
        page.evaluate("window.scrollTo(0, 0)")

        # 4) 큐시트 1366×768
        page.set_viewport_size({"width": 1366, "height": 768})
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(out_dir, "ubc_news_v2_cuesheet_1366.png"))

        # 5) 인쇄(PDF) 미리보기
        ctx_print = browser.new_context(viewport={"width": 1100, "height": 1300}, locale="ko-KR", timezone_id="Asia/Seoul",
                                        storage_state=ctx.storage_state())
        pp = ctx_print.new_page(); attach(pp, "print")
        pp.goto(f"{base}/print.html?date={DATE}&news={NEWS}", wait_until="networkidle")
        pp.wait_for_selector(".page", timeout=15000)
        pp.wait_for_timeout(800)
        pp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_print_preview.png"))
        ctx_print.close()

        # 6) 태블릿 생방송 뷰어 1024×768 (다크 · 라이트)
        ctx_tab = browser.new_context(viewport={"width": 1024, "height": 768}, locale="ko-KR", timezone_id="Asia/Seoul",
                                      storage_state=ctx.storage_state())
        tp = ctx_tab.new_page(); attach(tp, "viewer")
        tp.goto(f"{base}/viewer?date={DATE}&news={NEWS}", wait_until="networkidle")
        tp.wait_for_selector("#v-app:not(.hidden)", timeout=15000)
        tp.wait_for_selector("#v-list .vrow", timeout=15000)
        tp.wait_for_timeout(900)
        tp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_viewer_tablet.png"))
        tp.click("#v-chip-theme")
        tp.wait_for_timeout(400)
        tp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_viewer_light.png"))
        ctx_tab.close()

        # 7) 모바일 390×844 — 기사 · 큐시트
        ctx_m = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", timezone_id="Asia/Seoul",
                                    storage_state=ctx.storage_state(), device_scale_factor=2)
        mp = ctx_m.new_page(); attach(mp, "mobile")
        mp.goto(base + "/", wait_until="networkidle")
        mp.wait_for_selector("#app:not(.hidden)", timeout=15000)
        mp.wait_for_selector(".acard", timeout=15000)
        mp.wait_for_timeout(800)
        # 수평 넘침 확인
        overflow = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        if overflow > 2:
            errors.append(f"[mobile] horizontal overflow: {overflow}px")
        mp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_mobile_articles.png"))
        mp.click('#mainnav button[data-view="cuesheet"]')
        mp.wait_for_selector("#rundown-list .ritem", timeout=15000)
        mp.wait_for_timeout(800)
        overflow2 = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        if overflow2 > 2:
            errors.append(f"[mobile] cuesheet horizontal overflow: {overflow2}px")
        mp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_mobile_cuesheet.png"))
        mp.evaluate("(()=>{const el=document.querySelector('#rundown-list'); if(el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 140);})()")
        mp.wait_for_timeout(600)
        mp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_mobile_cuesheet_rows.png"))
        # 뷰어 모바일도 확인(캡처)
        mp.goto(f"{base}/viewer?date={DATE}&news={NEWS}", wait_until="networkidle")
        mp.wait_for_selector("#v-list .vrow", timeout=15000)
        mp.wait_for_timeout(700)
        overflow3 = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        if overflow3 > 2:
            errors.append(f"[mobile] viewer horizontal overflow: {overflow3}px")
        mp.screenshot(path=os.path.join(out_dir, "ubc_news_v2_mobile_viewer.png"))
        ctx_m.close()
        ctx.close()
        browser.close()
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/downloads")
    ap.add_argument("--keep-data", action="store_true")
    args = ap.parse_args()
    data = tempfile.mkdtemp(prefix="nd_shots_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser", "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                            env=dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8"))
    rc = 0
    try:
        wait_for(base + "/api/health")
        seed(Client(base))
        errs = shots(base, args.out)
        if errs:
            print("브라우저 오류/경고:")
            for e in errs:
                print("  -", e)
            rc = 1
        else:
            print("브라우저 오류 없음")
        print("캡처 완료:")
        for name in sorted(os.listdir(args.out)):
            if name.startswith("ubc_news_v2_") and name.endswith(".png"):
                path = os.path.join(args.out, name)
                print("  " + path, os.path.getsize(path))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        if not args.keep_data:
            shutil.rmtree(data, ignore_errors=True)
    sys.exit(rc)


if __name__ == "__main__":
    main()
