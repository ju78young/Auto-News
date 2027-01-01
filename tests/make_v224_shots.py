# -*- coding: utf-8 -*-
"""v2.2.4 유튜브 다시보기 — 실제 서버 + Chromium(Playwright) 검증·스크린샷.

  LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 tests/make_v224_shots.py [--out /workspace/downloads]

산출(브리프 지정 2장 + 보강):
  autonews_v224_youtube_desktop.png   데스크톱 폭 — 큐시트 전체 ▶ 유튜브 다시보기 버튼 + 항목별 ▶ 배지
  autonews_v224_youtube_mobile.png    모바일 390px — 큐시트 유튜브 바 + 항목별 ▶ 배지(가로 넘침 0)
  autonews_v224_yt_link_modal.png     링크 입력/수정 모달(잘못된 주소 차단 문구 포함)
  autonews_v224_yt_suggest.png        채널 RSS 추천 모달(정확 일치 배지 · [적용] 버튼) — 응답은 테스트용 mock
  autonews_v224_article_view.png      기사 열람 — 선택 기사 미리보기의 ▶ 방송 영상 보기 버튼
  autonews_v224_yt_context.png        항목 우클릭 메뉴 — 유튜브 링크 설정
  autonews_v224_mobile_editor.png     모바일 — 기사 작성/미리보기의 ▶ 방송 영상 보기 버튼
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
_PWLIB = "/workspace/pwlibs/lib"
if os.path.isdir(_PWLIB):
    _old = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = _PWLIB + ((":" + _old) if _old else "")

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
ADMIN_PW = "admin1234"
CUE_YT = "https://www.youtube.com/watch?v=UBCv224TEST"
ITEM_YT_1 = "https://www.youtube.com/watch?v=UBCv224ITM1&t=35"
ITEM_YT_2 = "https://www.youtube.com/watch?v=UBCv224ITM2"
ITEM_YT_4 = "https://www.youtube.com/watch?v=UBCv224ITM4"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base, path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + urllib.parse.quote(path, safe="/?=&:%,."), data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except Exception:
            return e.code, {"raw": raw.decode("utf-8", "ignore")}


def wait_health(base, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if call(base, "/api/health")[0] == 200:
                return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("서버가 뜨지 않았습니다.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/downloads")
    args = ap.parse_args()
    out = args.out
    os.makedirs(out, exist_ok=True)
    data = tempfile.mkdtemp(prefix="nd_v224_shots_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    errors = []
    rep = {"shots": [], "checks": {}}
    try:
        wait_health(base)
        call(base, "/api/setup", "POST", {"password": ADMIN_PW})
        adm = call(base, "/api/auth/login", "POST", {"mode": "admin", "password": ADMIN_PW})[1]["token"]
        # 가상 인물·가상 기사만 사용(실명·실제 채널 ID·실제 영상 없음)
        st, b = call(base, "/api/users", "POST", {"name": "한서준", "pin": "1111", "role": "reporter"}, adm)
        assert st == 201, b
        st, b = call(base, "/api/users", "POST", {"name": "윤가람", "pin": "2222", "role": "anchor"}, adm)
        assert st == 201, b
        reporter = call(base, "/api/auth/login", "POST", {"name": "한서준", "pin": "1111"})[1]["token"]

        progs = call(base, "/api/programs", token=adm)[1].get("programs") or []
        by_name = {p["name"]: p["id"] for p in progs}
        prime = by_name.get("프라임뉴스") or (progs[0]["id"] if progs else "news1")

        articles = [
            ("울산 공영주차장 확충", "리포트",
             "울산 공영주차장 확충 소식입니다. 시민들의 주차 불편이 크게 줄어들 전망입니다.",
             "울산시가 공영주차장을 확충합니다. " * 8),
            ("태화강 수질 개선 사업 본격 추진", "리포트",
             "태화강 수질 개선 사업이 본격적으로 추진됩니다.",
             "태화강 수질 개선 사업이 올해부터 본격 추진됩니다. " * 8),
            ("겨울철 취약계층 난방비 지원 확대", "단신",
             "겨울철 취약계층 난방비 지원이 확대됩니다.",
             "지원 대상과 금액이 확대됩니다. " * 6),
            ("시내버스 노선 개편 안내", "단신",
             "다음 달부터 시내버스 노선이 개편됩니다.",
             "간선과 지선 노선이 함께 조정됩니다. " * 6),
        ]
        art_ids = []
        for title, typ, anchor, body in articles:
            st, b = call(base, "/api/articles", "POST", {
                "title": title, "type": typ, "anchor": anchor, "body": body,
                "air_date": TODAY, "keywords": ["울산", "지역"],
            }, reporter)
            assert st == 201, b
            aid = b["article"]["id"]
            art_ids.append(aid)
            call(base, f"/api/articles/{aid}/submit", "POST", {}, reporter)
            call(base, f"/api/articles/{aid}/review", "POST", {"decision": "approve", "note": "승인"}, adm)

        st, b = call(base, f"/api/cuesheets/{TODAY}/{prime}/items/batch", "POST",
                     {"article_ids": art_ids}, adm)
        assert st in (200, 201), b
        cue = b["cuesheet"]
        call(base, f"/api/cuesheets/{TODAY}/{prime}", "PUT", {
            "title": "정오 종합뉴스",
            "target_sec": 300,
            "staff": {"writer": "한서준", "anchor": "윤가람", "td": "박지훈", "pd": "최은별"},
        }, adm)
        items = [it for it in call(base, f"/api/cuesheets/{TODAY}/{prime}", token=adm)[1]["cuesheet"]["items"]
                 if it.get("article_id")]
        # 전체 방송 1개 · 항목별 3개(2번째 항목은 링크 없음)
        call(base, f"/api/cuesheets/{TODAY}/{prime}/youtube", "PUT", {"url": CUE_YT}, adm)
        call(base, f"/api/cuesheets/{TODAY}/{prime}/items/{items[0]['id']}/youtube", "POST", {"url": ITEM_YT_1}, adm)
        call(base, f"/api/cuesheets/{TODAY}/{prime}/items/{items[1]['id']}/youtube", "POST", {"url": ITEM_YT_2}, adm)
        call(base, f"/api/cuesheets/{TODAY}/{prime}/items/{items[3]['id']}/youtube", "POST", {"url": ITEM_YT_4}, adm)
        # 방송 종료 기록까지: 잠긴·방송완료 큐시트에서도 링크가 보이고 편집 권한자는 고칠 수 있음을 보여 준다
        call(base, f"/api/cuesheets/{TODAY}/{prime}/complete", "POST", {}, adm)
        cue = call(base, f"/api/cuesheets/{TODAY}/{prime}", token=adm)[1]["cuesheet"]
        rep["checks"]["setup"] = {"prime": prime, "items": len(cue["items"]), "finalized": cue.get("finalized"),
                                  "cue_yt": cue.get("youtube_url"),
                                  "item_yt": [it.get("youtube_url") for it in cue["items"] if it.get("article_id")]}

        mock_suggest = {
            "ok": True, "channel_id": "UC" + "TestChannelId123456789", "videos_count": 15,
            "cached": False, "fetched_at": TODAY + "T17:30:00+09:00",
            "message": "최근 유튜브 영상 15개를 불러왔습니다.",
            "broadcast": [
                {"video_id": "UBCv224ALF", "title": f"프라임뉴스 {TODAY} 전체 다시보기 | UBC 뉴스",
                 "published": TODAY + "T12:00:00+09:00", "url": "https://www.youtube.com/watch?v=UBCv224ALF",
                 "score": 0.99, "match_type": "program_date", "match_label": "프로그램·날짜 일치"},
                {"video_id": "UBCv224LAT", "title": "프라임뉴스 클로징 다시보기 | UBC 뉴스",
                 "published": TODAY + "T12:40:00+09:00", "url": "https://www.youtube.com/watch?v=UBCv224LAT",
                 "score": 0.55, "match_type": "program", "match_label": "프로그램 일치"},
            ],
            "items": [
                {"item_id": items[0]["id"], "order": 1, "title": "울산 공영주차장 확충",
                 "article_id": items[0]["article_id"], "candidates": [
                     {"video_id": "UBCv224ITM1", "title": "[단독] 울산 공영주차장 확충 | UBC 뉴스",
                      "published": TODAY + "T09:10:00+09:00",
                      "url": "https://www.youtube.com/watch?v=UBCv224ITM1",
                      "score": 1.0, "match_type": "exact", "match_label": "정확 일치"},
                     {"video_id": "UBCv224ITX", "title": "울산 공영주차장 확충 현장을 가다",
                      "published": TODAY + "T08:30:00+09:00",
                      "url": "https://www.youtube.com/watch?v=UBCv224ITX",
                      "score": 0.78, "match_type": "contains", "match_label": "부분 일치"},
                 ]},
                {"item_id": items[2]["id"], "order": 3, "title": "겨울철 취약계층 난방비 지원 확대",
                 "article_id": items[2]["article_id"], "candidates": [
                     {"video_id": "UBCv224ITM3", "title": "(영상) 겨울철 취약계층 난방비 지원 확대 | UBC 뉴스",
                      "published": TODAY + "T09:25:00+09:00",
                      "url": "https://www.youtube.com/watch?v=UBCv224ITM3",
                      "score": 1.0, "match_type": "exact", "match_label": "정확 일치"},
                 ]},
            ],
        }

        from playwright.sync_api import sync_playwright

        def attach(page, label):
            page.on("pageerror", lambda e: errors.append(f"[{label}] pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"[{label}] console.error: {m.text}")
                    if (m.type == "error" and "Failed to load resource" not in m.text) else None)

        def login_admin(page):
            page.goto(base + "/", wait_until="networkidle")
            page.wait_for_timeout(250)
            if page.locator('#login-mode button[data-mode="admin"]').is_visible():
                page.click('#login-mode button[data-mode="admin"]')
                page.fill("#login-pw", ADMIN_PW)
                page.click('#login-admin button[type="submit"]')
            page.wait_for_selector("#app:visible", timeout=15000)
            page.wait_for_timeout(600)

        def shot(page, name):
            path = os.path.join(out, name)
            page.screenshot(path=path)
            rep["shots"].append(path)
            return path

        def open_prime_cue(page):
            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_timeout(300)
            tab = page.locator(f'#cue-news-tabs button[data-news="{prime}"]')
            if tab.count():
                tab.click()
                page.wait_for_timeout(500)
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.wait_for_selector("#cue-yt-bar a.yt-watch", timeout=8000)
            page.wait_for_timeout(700)

        def mock_suggest_route(route):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(mock_suggest, ensure_ascii=False))

        with sync_playwright() as p:
            browser = p.chromium.launch()
            # ── 1) 데스크톱 1600×1000 ──
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, locale="ko-KR",
                                      timezone_id="Asia/Seoul")
            page = ctx.new_page()
            attach(page, "desktop")
            login_admin(page)
            open_prime_cue(page)
            # 첫 행(유튜브 링크 있는 리포트)을 골라 오른쪽 미리보기에도 ▶ 방송 영상 보기가 보이게
            page.locator("#rundown-list .ritem .rtitle").first.click()
            page.wait_for_selector("#cue-preview-body a.yt-watch", timeout=6000)
            page.wait_for_timeout(3300)   # 로그인 토스트가 사라진 뒤
            geom = page.evaluate("""() => {
              const bar = document.querySelector('#cue-yt-bar');
              const br = bar ? bar.getBoundingClientRect() : null;
              const badges = [...document.querySelectorAll('#rundown-list .yt-badge')];
              const watch = bar ? bar.querySelector('a.yt-watch') : null;
              return { barVisible: !!(bar && bar.getClientRects().length), barText: bar ? bar.innerText.trim() : '',
                barH: br ? Math.round(br.height) : 0,
                badges: badges.length,
                badgeHrefs: badges.map(a => a.getAttribute('href')),
                badgeTarget: badges.map(a => a.getAttribute('target')),
                badgeRel: badges.map(a => a.getAttribute('rel')),
                watchHref: watch ? watch.getAttribute('href') : '',
                watchRel: watch ? watch.getAttribute('rel') : '',
                sw: document.documentElement.scrollWidth, iw: innerWidth,
                title: document.querySelector('.acard-snippet, #cue-headline') ? document.querySelector('#cue-headline').innerText.trim() : '' };
            }""")
            rep["checks"]["desktop"] = geom
            assert geom["barVisible"], "큐시트 유튜브 바가 보이지 않습니다"
            assert geom["badges"] == 3, geom["badges"]
            assert geom["watchHref"] == CUE_YT, geom["watchHref"]
            assert all(t == "_blank" and "noopener" in (r or "") and "noreferrer" in (r or "")
                       for t, r in zip(geom["badgeTarget"], geom["badgeRel"])), geom
            assert geom["sw"] <= geom["iw"] + 1, ("가로 넘침", geom["sw"], geom["iw"])
            shot(page, "autonews_v224_youtube_desktop.png")
            # 다크 테마 호환 확인 — 같은 화면을 다크로 잠깐 찍고 라이트로 되돌린다
            page.click('#theme-seg button[data-theme-set="dark"]')
            page.wait_for_timeout(500)
            dark = page.evaluate("""() => ({ theme: document.documentElement.getAttribute('data-theme'),
              barText: document.querySelector('#cue-yt-bar').innerText.trim(),
              badges: document.querySelectorAll('#rundown-list .yt-badge').length,
              sw: document.documentElement.scrollWidth, iw: innerWidth })""")
            rep["checks"]["dark"] = dark
            assert dark["theme"] == "dark" and dark["badges"] == 3, dark
            shot(page, "autonews_v224_youtube_dark.png")
            page.click('#theme-seg button[data-theme-set="light"]')
            page.wait_for_timeout(350)

            # 1-a) 링크 입력 모달 — 잘못된 주소 차단 문구 검증
            page.click('#cue-yt-bar [data-yt-act="edit-cue"]')
            page.wait_for_selector("#yt-link-modal:not(.hidden)", timeout=4000)
            page.fill("#yt-link-input", "javascript:alert(1)")
            page.click("#yt-link-save")
            page.wait_for_timeout(350)
            hint_bad = page.inner_text("#yt-link-hint")
            modal_still = page.is_visible("#yt-link-modal")
            shot(page, "autonews_v224_yt_link_modal.png")
            rep["checks"]["link_modal_invalid"] = {"hint": hint_bad, "still_open": modal_still}
            assert modal_still and "유튜브" in hint_bad, rep["checks"]["link_modal_invalid"]
            # 올바른 주소로 저장되는지 — 실제 서버 반영 확인 후 원래 주소로 되돌린다
            page.fill("#yt-link-input", "https://youtu.be/UBCv224ALT")
            page.click("#yt-link-save")
            page.wait_for_selector("#yt-link-modal.hidden", state="attached", timeout=5000)
            page.wait_for_timeout(500)
            saved = call(base, f"/api/cuesheets/{TODAY}/{prime}", token=adm)[1]["cuesheet"]["youtube_url"]
            rep["checks"]["link_modal_saved"] = saved
            assert saved == "https://www.youtube.com/watch?v=UBCv224ALT", saved
            call(base, f"/api/cuesheets/{TODAY}/{prime}/youtube", "PUT", {"url": CUE_YT}, adm)
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(500)
            open_prime_cue(page)

            # 1-b) 채널 RSS 추천 모달(테스트용 mock 응답) — 정확 일치 배지 · [적용]으로 실제 저장
            page.route("**/youtube-suggest", mock_suggest_route)
            page.click('#cue-yt-bar [data-yt-act="suggest"]')
            page.wait_for_selector("#yt-suggest-body .yt-cand", timeout=6000)
            page.wait_for_timeout(350)
            sg = page.evaluate("""() => ({
              exact: document.querySelectorAll('#yt-suggest-body .yt-match.exact').length,
              cands: document.querySelectorAll('#yt-suggest-body .yt-cand').length,
              apply: document.querySelectorAll('#yt-suggest-body [data-yt-apply]').length,
              text: document.querySelector('#yt-suggest-body').innerText.slice(0, 300),
              sw: document.documentElement.scrollWidth, iw: innerWidth })""")
            rep["checks"]["suggest_modal"] = sg
            assert sg["exact"] >= 2 and sg["apply"] >= 4, sg
            shot(page, "autonews_v224_yt_suggest.png")
            # 항목 exact 후보 [적용] → 서버 저장 확인(자동 저장 아님을 명시적으로 확인)
            btn = page.locator('#yt-suggest-body [data-yt-apply][data-yt-scope="item"]').first
            btn.click()
            page.wait_for_timeout(900)
            cue_after = call(base, f"/api/cuesheets/{TODAY}/{prime}", token=adm)[1]["cuesheet"]
            applied_item = next(it for it in cue_after["items"] if it["id"] == items[0]["id"])
            item_before = next(it for it in cue["items"] if it["id"] == items[0]["id"])
            rep["checks"]["apply_item"] = {"before": item_before.get("youtube_url"),
                                           "after": applied_item.get("youtube_url")}
            assert applied_item["youtube_url"] == "https://www.youtube.com/watch?v=UBCv224ITM1"
            assert page.locator("#yt-suggest-body .yt-applied").count() >= 1
            shot(page, "autonews_v224_yt_suggest_applied.png")
            page.click("#yt-suggest-close")
            page.wait_for_timeout(250)
            page.unroute("**/youtube-suggest", mock_suggest_route)
            # 원래 항목 링크로 복구
            call(base, f"/api/cuesheets/{TODAY}/{prime}/items/{items[0]['id']}/youtube", "POST", {"url": ITEM_YT_1}, adm)
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(450)
            open_prime_cue(page)

            # 1-c) 항목 우클릭 메뉴 — 유튜브 링크 설정
            row = page.locator("#rundown-list .ritem").nth(1)
            box = row.locator(".rtitle").bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, button="right")
            page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
            page.wait_for_timeout(250)
            menu_text = page.inner_text("#nd-ctx-menu")
            rep["checks"]["ctx_menu"] = menu_text
            assert "유튜브 링크" in menu_text and "유튜브 다시보기 열기" in menu_text, menu_text
            shot(page, "autonews_v224_yt_context.png")
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)

            # 1-d) 기사 열람 — 선택 기사 미리보기의 ▶ 방송 영상 보기
            page.click('#mainnav button[data-view="articles"]')
            page.wait_for_selector("#article-list .acard", timeout=10000)
            page.wait_for_timeout(500)
            page.locator("#article-list .acard", has_text="울산 공영주차장 확충").first.click()
            page.wait_for_selector("#editor:not(.hidden)", timeout=6000)
            page.wait_for_timeout(500)
            # 편집기의 미리보기에도 ▶ 방송 영상 보기 가 붙는다
            ed_yt = page.locator("#edpv-meta a.yt-watch").count()
            page.click("#ed-close")
            page.wait_for_selector("#editor.hidden", state="attached", timeout=5000)
            page.wait_for_timeout(1200)
            page.wait_for_selector("#art-preview-body a.yt-watch", timeout=6000)
            art_yt = page.evaluate("""() => { const a = document.querySelector('#art-preview-body a.yt-watch');
              return { text: a.innerText.trim(), href: a.getAttribute('href'), target: a.getAttribute('target'),
                rel: a.getAttribute('rel'), sw: document.documentElement.scrollWidth, iw: innerWidth }; }""")
            rep["checks"]["article_view"] = {"editor_preview_yt": ed_yt, "side": art_yt}
            assert "방송 영상 보기" in art_yt["text"] and art_yt["target"] == "_blank", art_yt
            assert art_yt["href"].startswith("https://www.youtube.com/watch?v="), art_yt
            shot(page, "autonews_v224_article_view.png")
            ctx.close()

            # ── 2) 모바일 390×844 ──
            mctx = browser.new_context(viewport={"width": 390, "height": 1200}, device_scale_factor=2,
                                       locale="ko-KR", timezone_id="Asia/Seoul")
            m = mctx.new_page()
            attach(m, "mobile")
            login_admin(m)
            open_prime_cue(m)
            m.wait_for_timeout(3300)   # 토스트가 사라진 뒤
            # 모바일 화면에 유튜브 바·항목별 ▶ 배지가 한눈에 들어오게: 그 위치로 스크롤(390px 폭 · 세로로 긴 화면)
            m.evaluate("""() => { const el = document.querySelector('#cue-yt-bar');
              el.scrollIntoView({block: 'start'});
              const nav = document.querySelector('.mainnav');
              const off = nav ? Math.round(nav.getBoundingClientRect().bottom) : 0;
              const se = document.scrollingElement || document.documentElement;
              const y = el.getBoundingClientRect().top + se.scrollTop;
              se.scrollTop = y - off - 10; document.body.scrollTop = y - off - 10;
            }""")
            m.wait_for_timeout(500)
            mg = m.evaluate("""() => {
              const bar = document.querySelector('#cue-yt-bar');
              const svg = [...document.querySelectorAll('#cue-yt-bar .btn')].map(b => ({ t: b.innerText.trim(),
                w: Math.round(b.getBoundingClientRect().width), h: Math.round(b.getBoundingClientRect().height) }));
              const badges = [...document.querySelectorAll('#rundown-list .yt-badge')];
              return { barVisible: !!(bar && bar.getClientRects().length), barH: bar ? Math.round(bar.getBoundingClientRect().height) : 0,
                btns: svg, badges: badges.length,
                badgeTexts: badges.map(a => a.innerText.trim()), badgeRects: badges.map(a => Math.round(a.getBoundingClientRect().width)),
                barTop: bar ? Math.round(bar.getBoundingClientRect().top) : -1,
                sy: Math.round(window.scrollY), seTop: Math.round((document.scrollingElement || document.documentElement).scrollTop),
                docH: (document.scrollingElement || document.documentElement).scrollHeight, winH: innerHeight,
                sw: document.documentElement.scrollWidth, iw: innerWidth };
            }""")
            rep["checks"]["mobile"] = mg
            assert mg["barVisible"] and mg["badges"] == 3, mg
            assert mg["sw"] <= mg["iw"] + 1, ("모바일 가로 넘침", mg["sw"], mg["iw"])
            shot(m, "autonews_v224_youtube_mobile.png")

            # 2-b) 모바일 기사 작성/미리보기 — ▶ 방송 영상 보기
            m.click('#mainnav button[data-view="articles"]')
            m.wait_for_selector("#article-list .acard", timeout=10000)
            m.wait_for_timeout(500)
            m.locator("#article-list .acard", has_text="울산 공영주차장 확충").first.click()
            m.wait_for_selector("#editor:not(.hidden)", timeout=6000)
            m.wait_for_timeout(600)
            mtxt = m.locator("#edpv-meta a.yt-watch").count()
            if mtxt:
                m.locator("#edpv-meta a.yt-watch").scroll_into_view_if_needed()
                m.wait_for_timeout(500)
            msw = m.evaluate("() => ({ sw: document.documentElement.scrollWidth, iw: innerWidth })")
            rep["checks"]["mobile_editor"] = {"yt_links": mtxt, **msw}
            shot(m, "autonews_v224_mobile_editor.png")
            assert mtxt >= 1, "모바일 기사 미리보기에 방송 영상 보기 버튼이 없습니다"
            assert msw["sw"] <= msw["iw"] + 1, msw
            mctx.close()
            browser.close()
    finally:
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    rep["errors"] = errors
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
