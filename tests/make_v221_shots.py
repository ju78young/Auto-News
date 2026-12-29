# -*- coding: utf-8 -*-
"""v2.2.2 최종 검증·캡처 — 큐시트 액션 바·복제·제작진 명단·광고/로고·CG 템플릿·프롬프터 확대·해상도 점검.

  LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 tests/make_v221_shots.py [--out /workspace/downloads]

캡처(브리프 지정 5장 + 추가 4장):
  an_v221_cuesheet_topbar.png     큐시트 표 바로 위 큰 액션 바(작성 완료·전송·복제·프롬프터·인쇄·저장·태블릿) + 제작진 명단 + 광고/로고 추가
  an_v221_cue_clone_modal.png     전날 프라임뉴스 → 기사만 복제 모달
  an_v221_crew_preset.png         제작진 사전 명단 관리/불러오기
  an_v221_cg_templates.png        CG 의뢰 기본 템플릿 선택 + 하단 자막·네임+씽크 등 여러 항목 입력
  an_v221_cue_basic_items.png     로고·광고·날씨 등 비기사 기본 항목이 끼워진 큐시트
  an_v221_prompter.png            프롬프터 주요 제어 버튼 확대 확인
  an_v221_ui_audit_overview.png   다크 모드 기사 목록·미리보기 UI 점검
  an_v221_compare_1366.png / an_v221_compare_1920.png  1366×768 vs 1920×1080 비교

해상도 점검: 1280×720 · 1366×768 · 1440×900 · 1920×1080 · 2560×1440 (라이트·다크)
  → 가로 넘침 0건 · 액션 바 높이 안정 · 모달·프롬프터 치수 표로 저장(an_v221_resolution_audit.md)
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
YDAY = (datetime.now(KST) - timedelta(days=1)).strftime("%Y-%m-%d")
ADMIN_PW = "admin1234"
RESOLUTIONS = [(1280, 720), (1366, 768), (1440, 900), (1920, 1080), (2560, 1440)]
AUDIT_VIEWS = ["articles", "cuesheet", "b4", "cghome", "cgrequests", "planning", "inbox", "notices", "settings"]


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
    data = tempfile.mkdtemp(prefix="nd_v221_shots_")
    export_dir = tempfile.mkdtemp(prefix="nd_v221_export_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    summary = {"shots": [], "audit": {}, "checks": {}}
    errors = []
    try:
        wait_health(base)
        call(base, "/api/setup", "POST", {"password": ADMIN_PW})
        adm = call(base, "/api/auth/login", "POST", {"mode": "admin", "password": ADMIN_PW})[1]["token"]
        call(base, "/api/settings", "PUT", {"export_dir": export_dir}, adm)

        st, progs = call(base, "/api/programs", token=adm)
        programs = progs.get("programs") or []
        by_name = {p["name"]: p["id"] for p in programs}
        prime = by_name.get("프라임뉴스") or (programs[0]["id"] if programs else "news1")
        morning = by_name.get("모닝와이드") or (programs[1]["id"] if len(programs) > 1 else prime)

        # ── 어제 프라임뉴스 큐시트: 기본 틀 + 기사 채우기 + 실행 상태(ON AIR·SKIP) 섞기 ──
        src_cue = call(base, f"/api/cuesheets/{YDAY}/{prime}/skeleton", "POST", {}, adm)[1]["cuesheet"]
        slots = [it for it in src_cue["items"] if it.get("placeholder")]
        arts = call(base, "/api/articles?status=approved", token=adm)[1]["articles"]
        today_cue0 = call(base, f"/api/cuesheets/{TODAY}/{morning}", token=adm)[1].get("cuesheet") or {}
        used0 = {it.get("article_id") for it in today_cue0.get("items", []) if it.get("article_id")}
        src_arts = [a for a in arts if a["id"] not in used0] or arts
        for slot, art in zip(slots, src_arts[:len(slots)]):
            src_cue = call(base, f"/api/cuesheets/{YDAY}/{prime}/items/{slot['id']}/article", "POST",
                           {"article_id": art["id"]}, adm)[1]["cuesheet"]
        filled = [it for it in src_cue["items"] if it.get("article_id")]
        if filled:
            call(base, f"/api/cuesheets/{YDAY}/{prime}/items/{filled[0]['id']}/status", "POST", {"status": "ON AIR"}, adm)
        if len(filled) > 1:
            call(base, f"/api/cuesheets/{YDAY}/{prime}/items/{filled[1]['id']}/flags", "POST", {"skipped": True}, adm)

        # ── 오늘 모닝와이드 (샘플 자동 채움 사용) + 제작진 명단 저장 ──
        call(base, "/api/crew-presets", "PUT", {"presets": [
            {"id": "crew_a", "label": "모닝와이드 A조", "writer": "김데스크", "anchor": "이앵커", "td": "박기술", "pd": "최피디"},
            {"id": "crew_b", "label": "프라임뉴스 밤조", "writer": "한데스크", "anchor": "서앵커", "td": "오기술", "pd": "윤피디"},
        ]}, adm)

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
            page.wait_for_timeout(500)

        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR", timezone_id="Asia/Seoul")
            page = ctx.new_page()
            attach(page, "main")
            login_admin(page)

            # 1) 큐시트 기본 편집 — 액션 바 (1920)
            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.wait_for_timeout(800)
            geom = page.evaluate("""() => {
              const ab = document.querySelector('#cue-actionbar'); const r = ab.getBoundingClientRect();
              const btns = [...ab.querySelectorAll('.cab-buttons .cue-main-btn')].map(b => {
                const br = b.getBoundingClientRect(); const cs = getComputedStyle(b);
                return { id: b.id, text: b.innerText.trim(), h: Math.round(br.height), w: Math.round(br.width), fs: parseFloat(cs.fontSize) };
              });
              const aux = document.querySelector('#cue-add-custom'); const ar = aux.getBoundingClientRect();
              const crew = document.querySelector('#crew-preset-select'); const cr = crew.getBoundingClientRect();
              const tbl = document.querySelector('.rundown').getBoundingClientRect();
              return { ab: { h: Math.round(r.height), bottom: Math.round(r.bottom) }, tableTop: Math.round(tbl.top),
                btns, addCustom: { text: aux.innerText.trim(), h: Math.round(ar.height), w: Math.round(ar.width) },
                crewSel: { w: Math.round(cr.width) }, sw: document.documentElement.scrollWidth, iw: innerWidth };
            }""")
            summary["checks"]["topbar"] = geom
            page.screenshot(path=os.path.join(out, "an_v221_cuesheet_topbar.png"))
            summary["shots"].append("an_v221_cuesheet_topbar.png")

            # 제작진 명단 불러오기 — 드롭다운에서 모닝와이드 A조 선택 → 버튼으로 채움
            page.select_option("#crew-preset-select", "crew_a")
            page.wait_for_timeout(600)
            staff = page.evaluate("""() => ({ writer: document.querySelector('#cue-staff-writer').value,
              anchor: document.querySelector('#cue-staff-anchor').value, td: document.querySelector('#cue-staff-td').value,
              pd: document.querySelector('#cue-staff-pd').value })""")
            summary["checks"]["crew_apply"] = staff

            # 2) 제작진 명단 관리 모달
            page.click("#crew-preset-manage")
            page.wait_for_selector("#crew-preset-modal:not(.hidden)", timeout=4000)
            page.wait_for_timeout(350)
            summary["checks"]["crew_modal_rows"] = page.locator("#crew-list .crew-row").count()
            page.screenshot(path=os.path.join(out, "an_v221_crew_preset.png"))
            summary["shots"].append("an_v221_crew_preset.png")
            page.click("#crew-preset-close")
            page.wait_for_timeout(200)

            # 3) 큐시트 복제 모달 — 어제 프라임뉴스 선택
            page.click("#cue-clone")
            page.wait_for_selector("#cue-clone-modal:not(.hidden)", timeout=4000)
            page.fill("#clone-date", YDAY)
            page.select_option("#clone-news", prime)
            page.wait_for_timeout(700)
            clone_info = page.inner_text("#clone-info")
            summary["checks"]["clone_info"] = clone_info
            summary["checks"]["clone_articles_only_checked"] = page.is_checked("#clone-articles-only")
            page.screenshot(path=os.path.join(out, "an_v221_cue_clone_modal.png"))
            summary["shots"].append("an_v221_cue_clone_modal.png")
            # 실제 복제 실행 → 검증
            rows_before = page.locator("#rundown-list .ritem").count()
            page.click("#cue-clone-go")
            page.wait_for_selector("#cue-clone-modal.hidden", state="attached", timeout=8000)
            page.wait_for_timeout(900)
            rows_after = page.locator("#rundown-list .ritem").count()
            cur = call(base, f"/api/cuesheets/{TODAY}/{morning}", token=adm)[1]["cuesheet"]
            summary["checks"]["clone_result"] = {
                "rows_before": rows_before, "rows_after": rows_after,
                "server_items": len(cur["items"]),
                "copied_statuses": sorted({it["status"] for it in cur["items"]}),
                "skipped_left": sum(1 for it in cur["items"] if it.get("skipped")),
            }
            # 복제 취소(Ctrl+Z)로 원상 복구 — 스크린샷은 실제 항목이 있는 상태로
            page.keyboard.press("Control+z")
            page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {rows_before}", timeout=6000)
            page.wait_for_timeout(500)

            # 4) 광고/로고 추가 메뉴 — 로고·광고·날씨·시보 끼워 넣기 (2번째 행 선택: 우클릭 → Escape)
            rr = page.locator("#rundown-list .ritem").nth(1).locator(".rtitle").bounding_box()
            page.mouse.click(rr["x"] + rr["width"] / 2, rr["y"] + rr["height"] / 2, button="right")
            page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
            page.keyboard.press("Escape")
            page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
            page.wait_for_timeout(250)
            for preset in ("로고", "광고30", "날씨", "시보"):
                page.click("#cue-add-custom")
                page.wait_for_selector("#cue-preset-pop:not(.hidden)", timeout=3000)
                page.click(f'#cue-preset-pop button[data-preset="{preset}"]')
                page.wait_for_timeout(650)
            page.wait_for_timeout(500)
            items_now = call(base, f"/api/cuesheets/{TODAY}/{morning}", token=adm)[1]["cuesheet"]["items"]
            summary["checks"]["basic_items"] = [(it["title"], it["type"], it["duration_sec"]) for it in items_now if it.get("custom")]
            # 끼워 넣은 로고·광고·날씨·시보 행이 한눈에 보이도록 메뉴는 닫고 캡처
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
            page.evaluate("() => { const el = document.querySelector('#rundown-list .ritem.sel'); if (el) el.scrollIntoView({block: 'center'}); }")
            page.wait_for_timeout(300)
            page.screenshot(path=os.path.join(out, "an_v221_cue_basic_items.png"))
            summary["shots"].append("an_v221_cue_basic_items.png")

            # 5) CG 의뢰 — 기본 자막 템플릿 여러 개 + 입력 → 저장 → CG 보드 구조화 확인
            page.click('#mainnav button[data-view="cgrequests"]')
            page.wait_for_timeout(500)
            page.click("#cg-new")
            page.wait_for_selector("#cg-modal:not(.hidden)", timeout=5000)
            page.fill("#cgm-title", "송년 기획 — 시내버스 노선 개편 자막·도표")
            page.select_option("#cgm-type", "자막")
            page.fill("#cgm-body", "저녁 뉴스 본방 전까지 자막·도표 납품 부탁드립니다.")
            for kind in ("subtitle1", "name_sync", "chart", "sync"):
                page.click(f'[data-cg-tpl="{kind}"]')
                page.wait_for_timeout(150)
            # 입력값 채우기 (행 순서대로)
            vals = [
                [("text", "울산시, 내년 3월부터 간선버스 8개 노선 개편")],
                [("name", "김민수"), ("title", "울산시 교통정책과장"), ("text", "환승 횟수를 줄이고 배차 간격을 7분으로 맞추겠습니다.")],
                [("title", "노선 개편 주요 수치"), ("data", "간선 8개 노선 · 지선 14개 노선\n배차 간격 12분 → 7분\n환승센터 3곳 신설")],
                [("who", "시민"), ("text", "출근길에 버스를 두 번 갈아타야 해서 늘 시간이 모자랐어요.")],
            ]
            for i, pairs in enumerate(vals):
                row = page.locator(f'#cgm-tpl-list .cgm-item[data-cg-item="{i}"]')
                for key, val in pairs:
                    f = row.locator(f'[data-cg-field="{key}"]')
                    f.fill(val)
            page.wait_for_timeout(300)
            # 모달 내부를 템플릿 구역으로 스크롤해 캡처
            page.evaluate("""() => { const c = document.querySelector('#cg-modal .modal-card');
              const t = document.querySelector('#cgm-tpl');
              const cr = c.getBoundingClientRect(), tr = t.getBoundingClientRect();
              c.scrollTop += (tr.top - cr.top) - 70; }""")
            page.wait_for_timeout(300)
            page.screenshot(path=os.path.join(out, "an_v221_cg_templates.png"))
            summary["shots"].append("an_v221_cg_templates.png")
            summary["checks"]["cg_items_in_modal"] = page.locator("#cgm-tpl-list .cgm-item").count()
            page.evaluate("() => { const c = document.querySelector('#cg-modal .modal-card'); c.scrollTop = 0; }")
            page.click("#cgm-save")
            page.wait_for_selector("#cg-modal.hidden", state="attached", timeout=8000)
            page.wait_for_timeout(800)
            cgs = call(base, "/api/cg-requests", token=adm)[1]["requests"]
            made = next((r for r in cgs if "송년 기획" in (r.get("title") or "")), None)
            summary["checks"]["cg_saved_items"] = [
                {"kind": it["kind"], "label": it["label"], "fields": it["fields"]} for it in (made or {}).get("items", [])]
            summary["checks"]["cg_items_html_on_board"] = page.locator(".cg-card .cg-items .cg-item").count()
            page.screenshot(path=os.path.join(out, "an_v221_cg_board_items.png"))
            summary["shots"].append("an_v221_cg_board_items.png")

            # 6) 프롬프터 (1920×1080) — 버튼 확대 확인
            page.goto(f"{base}/prompter.html?date={TODAY}&news={morning}", wait_until="networkidle")
            page.wait_for_selector("#script .item", timeout=15000)
            page.wait_for_timeout(700)
            pm = page.evaluate("""() => { const pc = document.querySelector('#pcontrols'); const r = pc.getBoundingClientRect();
              const bs = [...pc.querySelectorAll('button')].filter(x => x.offsetParent).map(b => {
                const br = b.getBoundingClientRect(); return { id: b.id, h: Math.round(br.height), w: Math.round(br.width) }; });
              const top = [...document.querySelectorAll('.pright button')].filter(x => x.offsetParent).map(b => {
                const br = b.getBoundingClientRect(); return { id: b.id, h: Math.round(br.height), w: Math.round(br.width) }; });
              return { pcontrolsH: Math.round(r.height), bottomButtons: bs, topButtons: top,
                       sw: document.documentElement.scrollWidth, iw: innerWidth }; }""")
            summary["checks"]["prompter"] = pm
            page.screenshot(path=os.path.join(out, "an_v221_prompter.png"))
            summary["shots"].append("an_v221_prompter.png")

            # 7) 다크 모드 개요 — 기사 목록 + 미리보기 (1920)
            page.goto(base + "/", wait_until="networkidle")
            page.wait_for_selector("#app:visible", timeout=15000)
            page.wait_for_timeout(500)
            page.click('#theme-seg button[data-theme-set="dark"]')
            page.wait_for_timeout(400)
            page.wait_for_selector("#article-list .acard", timeout=10000)
            # 기사 카드를 우클릭 → [미리보기] 로 오른쪽 미리보기 패널만 채운다(편집 시트는 열지 않음)
            ac = page.locator("#article-list .acard").first.bounding_box()
            page.mouse.click(ac["x"] + ac["width"] / 2, ac["y"] + 40, button="right")
            page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
            page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="미리보기").first.click()
            page.wait_for_timeout(900)
            page.screenshot(path=os.path.join(out, "an_v221_ui_audit_overview.png"))
            summary["shots"].append("an_v221_ui_audit_overview.png")
            page.click('#theme-seg button[data-theme-set="light"]')
            page.wait_for_timeout(300)

            # 8) 해상도 비교 캡처 — 같은 큐시트 화면 1366×768 / 1920×1080
            for (w, h, name) in ((1366, 768, "an_v221_compare_1366.png"), (1920, 1080, "an_v221_compare_1920.png")):
                page.set_viewport_size({"width": w, "height": h})
                page.wait_for_timeout(400)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=10000)
                page.wait_for_timeout(650)
                page.screenshot(path=os.path.join(out, name))
                summary["shots"].append(name)
            ctx.close()

            # 9) 해상도 × 테마 점검 (1280×720 ~ 2560×1440, 라이트·다크)
            audit_rows = []
            for theme in ("light", "dark"):
                for (w, h) in RESOLUTIONS:
                    c2 = browser.new_context(viewport={"width": w, "height": h}, locale="ko-KR", timezone_id="Asia/Seoul")
                    p2 = c2.new_page()
                    attach(p2, f"{theme}-{w}")
                    login_admin(p2)
                    if theme == "dark":
                        p2.evaluate("() => document.documentElement.setAttribute('data-theme','dark')")
                        p2.wait_for_timeout(120)
                    for view in AUDIT_VIEWS:
                        if view == "b4":
                            p2.click('#mainnav button[data-view="cuesheet"]')
                            p2.wait_for_timeout(500)
                            p2.click('#cue-mode-toggle button[data-cue-mode="b4"]')
                            p2.wait_for_timeout(650)
                        else:
                            if view == "cuesheet" and p2.locator('#cue-mode-toggle button[data-cue-mode="b4"].on').count():
                                p2.click('#cue-mode-toggle button[data-cue-mode="basic"]')
                                p2.wait_for_timeout(300)
                            p2.click(f'#mainnav button[data-view="{view}"]')
                            p2.wait_for_timeout(450 if view != "cuesheet" else 600)
                        m = p2.evaluate("""() => {
                          const sw = document.documentElement.scrollWidth, iw = innerWidth;
                          const ab = document.querySelector('#cue-actionbar');
                          const abr = (ab && ab.offsetParent) ? ab.getBoundingClientRect() : null;
                          const main = document.querySelector('main');
                          return { sw, iw, mainW: main ? Math.round(main.getBoundingClientRect().width) : 0,
                                   abH: abr ? Math.round(abr.height) : 0,
                                   abRight: abr ? Math.round(abr.right) : 0 };
                        }""")
                        audit_rows.append({"theme": theme, "res": f"{w}x{h}", "view": view, **m})
                    if theme == "light" and (w, h) in ((1366, 768), (1920, 1080), (2560, 1440)):
                        p2.click('#theme-seg button[data-theme-set="dark"]')
                        p2.wait_for_timeout(200)
                        p2.click('#mainnav button[data-view="cuesheet"]')
                        p2.wait_for_timeout(500)
                        if (w, h) == (1920, 1080):
                            p2.screenshot(path=os.path.join(out, "an_v221_cuesheet_dark.png"))
                            summary["shots"].append("an_v221_cuesheet_dark.png")
                    c2.close()
            summary["audit"] = {"rows": audit_rows}
            # 모달 치수 (1366×768)
            c3 = browser.new_context(viewport={"width": 1366, "height": 768}, locale="ko-KR", timezone_id="Asia/Seoul")
            p3 = c3.new_page()
            attach(p3, "modals-1366")
            login_admin(p3)
            p3.click('#mainnav button[data-view="cuesheet"]'); p3.wait_for_timeout(600)
            mod = {}
            for name, open_sel, card in (("clone", "#cue-clone", "#cue-clone-modal .modal-card"),
                                         ("crew", "#crew-preset-manage", "#crew-preset-modal .modal-card")):
                p3.click(open_sel)
                p3.wait_for_timeout(300)
                mod[name] = p3.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return {w: Math.round(r.width), h: Math.round(r.height)}; }", card)
                p3.keyboard.press("Escape")
                p3.evaluate("() => document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden'))")
                p3.wait_for_timeout(150)
            p3.click('#mainnav button[data-view="cgrequests"]'); p3.wait_for_timeout(400)
            p3.click("#cg-new"); p3.wait_for_timeout(300)
            mod["cg"] = p3.evaluate("() => { const r = document.querySelector('#cg-modal .modal-card').getBoundingClientRect(); return {w: Math.round(r.width), h: Math.round(r.height)}; }")
            summary["checks"]["modals_at_1366"] = mod
            c3.close()
            browser.close()

        # ── 해상도 점검 표 저장 ──
        lines = ["# v2.2.2 해상도·테마 UI 점검 결과", "",
                 f"- 점검일: {TODAY} (Asia/Seoul)",
                 "- 해상도: 1280×720 · 1366×768 · 1440×900 · 1920×1080 · 2560×1440 (라이트·다크)",
                 "- 화면: 기사 · 큐시트(기본) · 큐시트(인쇄지 편집) · CG 홈 · CG 의뢰 · 기획 · 수신함 · 공지 · 설정", "",
                 "| 테마 | 해상도 | 화면 | scrollWidth / innerWidth | 가로 넘침 | main 폭 | 액션 바 높이 |", "|---|---|---|---|---|---|---|"]
        overflow_total = 0
        for row in audit_rows:
            ov = row["sw"] - row["iw"]
            if ov > 1:
                overflow_total += 1
            lines.append(f"| {row['theme']} | {row['res']} | {row['view']} | {row['sw']} / {row['iw']} | "
                         f"{'0' if ov <= 1 else ov} | {row['mainW']} | {row['abH'] or '—'} |")
        lines += ["", f"- 가로 넘침: **{overflow_total}건** (전체 {len(audit_rows)}개 조합)",
                  f"- 1366 모달: clone {mod.get('clone')} · crew {mod.get('crew')} · cg {mod.get('cg')}",
                  f"- 프롬프터 하단 컨트롤(1920): 높이 {pm['pcontrolsH']}px · 버튼 최소 높이 {min(b['h'] for b in pm['bottomButtons'])}px",
                  ""]
        with open(os.path.join(out, "an_v221_resolution_audit.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        summary["shots"].append("an_v221_resolution_audit.md")
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        print("ERRORS:", errors[:10])
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        import shutil
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(export_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
