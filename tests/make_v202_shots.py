# -*- coding: utf-8 -*-
"""v2.0.2 — 실제 서버 + Playwright 검증·캡처.

  python3 tests/make_v202_shots.py [--out /workspace/downloads]

캡처:
  ubc_news_v202_cuesheet_clean.png   깔끔해진 큐시트 기본 화면(기본 틀 + 기사 연결 + 남/여/투샷 + 형식 + MIC)
  ubc_news_v202_icon_picker.png      행의 [아이콘] 버튼 → 5그룹 30종 아이콘 선택 팝업
  ubc_news_v202_article_picker.png   빈칸/행 클릭 → 기사 선택 팝업(50건 목록·검색·형식 필터)
  ubc_news_v202_prompter.png         프롬프터(음성 자동 스크롤 3단 · 앵커/형식/MIC 배지)
  ubc_news_v202_cuesheet_narrow.png  좁은 창(1024px) 툴바 잘림 방지 확인
  ubc_news_v202_print_preview.png    B4 인쇄 AUDIO 칸 MIC ON/OFF
  ubc_news_v202_viewer_tablet.png    태블릿 뷰어 MIC 유지/OFF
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
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DATE = "2026-12-22"
NEWS = "news1"
ADMIN_PW = "admin1234"

_PWLIB = "/workspace/pwlibs/lib"
if os.path.isdir(_PWLIB):
    _old = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = _PWLIB + ((":" + _old) if _old else "")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_health(base: str, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("서버가 뜨지 않았습니다.")


def post(base, path, body, token=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/downloads")
    args = ap.parse_args()
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)

    data = tempfile.mkdtemp(prefix="nd_v202_shots_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    errors = []
    summary = {}
    try:
        wait_health(base)
        post(base, "/api/setup", {"password": ADMIN_PW})
        adm_tok = post(base, "/api/auth/login", {"mode": "admin", "password": ADMIN_PW})["token"]
        post(base, "/api/users", {"name": "최앵커", "pin": "4444", "role": "anchor"}, adm_tok)

        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ])
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", timezone_id="Asia/Seoul")
            page = ctx.new_page()

            def attach(pg, label):
                pg.on("pageerror", lambda e: errors.append(f"[{label}] pageerror: {e}"))
                pg.on("console", lambda m: errors.append(f"[{label}] console.error: {m.text}") if m.type == "error" else None)
                def on_resp(r):
                    if r.status >= 400:
                        errors.append(f"[{label}] HTTP {r.status} {r.url}")
                pg.on("response", on_resp)

            attach(page, "index")
            page.goto(base + "/", wait_until="networkidle")
            page.wait_for_selector("#login:not(.hidden)", timeout=10000)
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", ADMIN_PW)
            page.press("#login-pw", "Enter")
            page.wait_for_selector("#app:not(.hidden)", timeout=15000)
            # 테스트 기사 50건이 빈 DB에 자동으로 보이는지
            page.wait_for_selector("#article-list .acard", timeout=15000)
            page.wait_for_timeout(600)
            summary["article_cards"] = page.locator("#article-list .acard").count()
            summary["demo_menu_visible"] = page.locator("#demo-menu-btn").is_visible()

            # 큐시트 탭 → 기본 틀이 자동으로 채워진다
            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#view-cuesheet:not(.hidden)", timeout=8000)
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.wait_for_timeout(700)
            rows = page.locator("#rundown-list .ritem")
            summary["skeleton_rows"] = rows.count()
            summary["skeleton_titles"] = [rows.nth(i).locator(".rtitle").inner_text().strip() for i in range(rows.count())]
            summary["nav_prompter_visible"] = page.locator("#nav-prompter").is_visible()
            summary["nav_viewer_visible"] = page.locator("#nav-viewer").is_visible()
            summary["server_role_chip"] = page.locator("#server-role-chip").inner_text().strip()
            summary["old_palette_card_gone"] = page.locator("#icon-palette-card").count() == 0

            # ── 빈칸 클릭 → 기사 선택 팝업 (50건 목록 + 검색 + 형식 필터)
            page.locator("#rundown-list .ritem.placeholder .rtitle").first.click()
            page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
            page.wait_for_selector("#ap-list .ap-item", timeout=8000)
            page.wait_for_timeout(500)
            summary["article_picker_items"] = page.locator("#ap-list .ap-item").count()
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_article_picker.png"))
            # 형식 필터 → 리포트 → 첫 기사 선택
            page.select_option("#ap-type", "리포트")
            page.wait_for_timeout(500)
            summary["article_picker_report_items"] = page.locator("#ap-list .ap-item").count()
            page.locator("#ap-list .ap-item").first.click()
            page.wait_for_selector("#article-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(600)
            summary["summary_after_fill1"] = page.locator("#cue-summary").inner_text().replace("\n", " ")

            # 두 번째 빈칸: 리포트 기사 → 형식 1클릭 '단신' 으로 변경 (여 앵커, MIC ON)
            page.locator("#rundown-list .ritem.placeholder .rtitle").first.click()
            page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
            page.wait_for_selector("#ap-list .ap-item", timeout=8000)
            page.select_option("#ap-type", "리포트")
            page.wait_for_timeout(500)
            page.locator("#ap-list .ap-item").nth(1).click()
            page.wait_for_selector("#article-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(500)
            filled_rows = page.locator("#rundown-list .ritem:not(.placeholder)")
            # 방금 채운 행은 placeholder 가 빠진 첫 빈칸 자리(리포트 2)
            row2 = page.locator("#rundown-list .ritem").nth(3)
            row2.locator('select[data-act="format"]').select_option("단신")
            page.wait_for_timeout(600)
            # 세 번째 빈칸: 리포트 기사 → 투샷 앵커
            page.locator("#rundown-list .ritem.placeholder .rtitle").first.click()
            page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
            page.wait_for_selector("#ap-list .ap-item", timeout=8000)
            page.select_option("#ap-type", "리포트")
            page.wait_for_timeout(500)
            page.locator("#ap-list .ap-item").nth(2).click()
            page.wait_for_selector("#article-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(600)

            # ── 행의 영상·중계 칩 → 영상·중계 아이콘 선택 팝업(11종)
            page.locator("#rundown-list .ritem").nth(2).locator('.video-chip').click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_selector("#icon-palette .palette-badge", timeout=6000)
            page.wait_for_timeout(400)
            summary["icon_palette_count"] = page.locator("#icon-palette .palette-badge").count()
            # 토글 선택 표시 확인용으로 CG 배지 선택
            page.locator('#icon-palette .palette-badge[data-ikey="cg"]').click()
            page.wait_for_timeout(300)
            summary["icon_selected_count"] = page.locator("#icon-palette .palette-badge.on").count()
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_icon_picker.png"))
            page.click("#ip-apply")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(2900)   # 적용 토스트가 사라진 뒤 깔끔한 화면

            # ── 깔끔해진 큐시트 기본 화면
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(500)
            summary["row_states"] = page.evaluate("""() => Array.from(document.querySelectorAll('#rundown-list .ritem')).map(r => ({
                title: (r.querySelector('.rtitle')||{}).innerText || '',
                fmt: (r.querySelector('select[data-act=format]')||{}).value || '',
                mic: (r.querySelector('.micbtn')||{}).innerText || '',
                anchor: !!r.querySelector('.anchor-chip img'),
                anchorSrc: r.querySelector('.anchor-chip img') ? r.querySelector('.anchor-chip img').getAttribute('src') : ''
            }))""")
            summary["timing"] = page.locator("#bt-bar").inner_text().replace("\n", " ")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_cuesheet_clean.png"))

            # 좁은 창(1024px) 툴바 잘림 검사 + 캡처
            page.set_viewport_size({"width": 1024, "height": 900})
            page.wait_for_timeout(500)
            clip = page.evaluate("""() => {
              const vw = window.innerWidth;
              const btns = Array.from(document.querySelectorAll('#view-cuesheet > .toolbar button, #view-cuesheet > .toolbar .menu-wrap > button, #mainnav button, #mainnav a'));
              const bad = btns.filter(b => b.offsetParent !== null && b.getBoundingClientRect().right > vw + 1).map(b => b.id || b.textContent.trim());
              return {overflow: document.documentElement.scrollWidth - vw, clipped: bad};
            }""")
            summary["narrow_1024"] = clip
            if clip["overflow"] > 2 or clip["clipped"]:
                errors.append(f"[cuesheet-1024] clipped/overflow: {clip}")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_cuesheet_narrow.png"))

            # ── 인쇄(PDF) 미리보기 — AUDIO 칸 MIC 표기 확인
            pctx = browser.new_context(viewport={"width": 1100, "height": 1400}, locale="ko-KR", timezone_id="Asia/Seoul",
                                       storage_state=ctx.storage_state())
            pp = pctx.new_page(); attach(pp, "print")
            pp.goto(f"{base}/print.html?date={DATE}&news={NEWS}", wait_until="networkidle")
            pp.wait_for_selector(".page", timeout=15000)
            pp.wait_for_timeout(800)
            ptext = pp.locator("body").inner_text()
            summary["print_mic_on"] = "MIC ON" in ptext
            summary["print_mic_off"] = "MIC OFF" in ptext
            pp.screenshot(path=os.path.join(out_dir, "ubc_news_v202_print_preview.png"))
            pctx.close()

            # ── 태블릿 뷰어
            vctx = browser.new_context(viewport={"width": 1024, "height": 768}, locale="ko-KR", timezone_id="Asia/Seoul",
                                       storage_state=ctx.storage_state())
            vp = vctx.new_page(); attach(vp, "viewer")
            vp.goto(f"{base}/viewer?date={DATE}&news={NEWS}", wait_until="networkidle")
            vp.wait_for_selector("#v-list .vrow", timeout=15000)
            vp.wait_for_timeout(900)
            vsum = vp.locator("#v-list").inner_text()
            summary["viewer_mic_on"] = "MIC 유지" in vsum
            summary["viewer_mic_off"] = "MIC OFF" in vsum
            vp.screenshot(path=os.path.join(out_dir, "ubc_news_v202_viewer_tablet.png"))
            vctx.close()

            # ── 프롬프터 — 음성 자동 스크롤 3단 + 앵커/형식/MIC 배지
            prctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul",
                                        storage_state=ctx.storage_state(), permissions=["microphone"])
            pr = prctx.new_page(); attach(pr, "prompter")
            pr.goto(f"{base}/prompter.html?date={DATE}&news={NEWS}", wait_until="networkidle")
            pr.wait_for_selector("#script .item", timeout=15000)
            pr.wait_for_timeout(700)
            summary["prompter_items"] = pr.locator("#script .item").count()
            summary["prompter_has_anchor_img"] = pr.locator("#script .item .panchor").count()
            summary["prompter_has_fmt"] = pr.locator("#script .item .fmtchip").count()
            summary["prompter_has_mic"] = pr.locator("#script .item .micchip").count()
            # 단어 추적 전진 전용 로직 단위 검증(브라우저에서 실제 함수 실행)
            unit = pr.evaluate("""() => {
              const P = window.__NDPrompter;
              const grams = P.bigramsOf('산업단지 안전 점검');
              const behind = P.pickForwardY([{y:100, text:'울산 산업단지 안전 점검'}], grams, 500, 2000);
              const ahead = P.pickForwardY([{y:100, text:'산업단지 안전 점검'}, {y:900, text:'산업단지 안전 점검'}], grams, 500, 2000);
              const none = P.pickForwardY([{y:900, text:'다른 문장입니다'}], P.bigramsOf('없는단어'), 500, 2000);
              return {behind, ahead, none};
            }""")
            summary["prompter_word_forward_only"] = unit
            if unit["behind"] is not None:
                errors.append("[prompter] word matching went backward!")
            if not unit["ahead"] or unit["ahead"]["y"] != 900:
                errors.append(f"[prompter] word matching forward failed: {unit}")
            if unit["none"] is not None:
                errors.append("[prompter] word matching false positive")
            # 볼륨 감지 모드 켜기(가짜 마이크 장치) → 레벨 바·상태 표시
            pr.click('#pvoice-mode button[data-vmode="volume"]')
            pr.wait_for_timeout(1300)
            summary["prompter_voice_mode"] = pr.evaluate("() => window.__NDPrompter.getVoiceMode()")
            summary["prompter_volume_state"] = pr.locator("#pvoice-state").inner_text()
            summary["prompter_level_width"] = pr.evaluate("() => document.querySelector('#pvoice-level').style.width")
            # 볼륨 감지 상태에서 마우스 휠 → 수동 제어 우선 양보 확인
            pr.mouse.wheel(0, 120)
            pr.wait_for_timeout(300)
            summary["prompter_after_wheel_state"] = pr.locator("#pvoice-state").inner_text()
            # 단어 추적 모드 전환 → 미지원/대기 안내 확인 후 다시 볼륨으로
            pr.click('#pvoice-mode button[data-vmode="word"]')
            pr.wait_for_timeout(600)
            summary["prompter_word_state"] = pr.locator("#pword-state").inner_text()
            summary["prompter_word_hint"] = pr.locator("#pword-hint").inner_text()
            pr.click('#pvoice-mode button[data-vmode="volume"]')
            pr.wait_for_timeout(900)
            # P만 보기 토글 확인
            before_items = pr.locator("#script .item").count()
            pr.click("#ponly")
            pr.wait_for_timeout(500)
            summary["prompter_ponly_items"] = pr.locator("#script .item").count()
            summary["prompter_all_items"] = before_items
            pr.click("#ponly")
            pr.wait_for_timeout(500)
            pr.evaluate("window.scrollTo(0, 0)")
            pr.wait_for_timeout(2800)   # 토스트가 사라진 뒤 캡처
            pr.screenshot(path=os.path.join(out_dir, "ubc_news_v202_prompter.png"))
            prctx.close()

            # ── 아나운서(anchor) 로그인 — 큐시트(보기)·프롬프터·뷰어만, 첫 화면 큐시트, 쓰기 버튼 숨김
            actx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
            apg = actx.new_page(); attach(apg, "anchor")
            apg.goto(base + "/", wait_until="networkidle")
            apg.wait_for_selector("#login:not(.hidden)", timeout=10000)
            apg.fill("#login-name", "최앵커")
            apg.fill("#login-pin", "4444")
            apg.press("#login-pin", "Enter")
            apg.wait_for_selector("#app:not(.hidden)", timeout=15000)
            apg.wait_for_timeout(1200)
            tabs_visible = apg.evaluate("""() => Array.from(document.querySelectorAll('#mainnav button[data-view]')).filter(b => !b.classList.contains('hidden')).map(b => b.dataset.view)""")
            summary["anchor_visible_tabs"] = tabs_visible
            summary["anchor_first_view_cuesheet"] = apg.locator("#view-cuesheet:not(.hidden)").count() == 1
            summary["anchor_nav_prompter"] = apg.locator("#nav-prompter").is_visible()
            summary["anchor_nav_viewer"] = apg.locator("#nav-viewer").is_visible()
            summary["anchor_confirm_hidden"] = not apg.locator("#cue-confirm").is_visible()
            summary["anchor_addrow_count"] = apg.locator("#rundown-addrow").count()
            # 아나운서 화면에서 행 클릭 → 기사 선택 팝업이 뜨지 않는다(읽기 전용)
            if apg.locator("#rundown-list .ritem").count():
                apg.locator("#rundown-list .ritem").first.click()
                apg.wait_for_timeout(400)
            summary["anchor_article_picker_hidden"] = apg.locator("#article-picker.hidden").count() == 1
            if sorted(tabs_visible) != ["cuesheet"]:
                errors.append(f"[anchor] unexpected tabs: {tabs_visible}")
            if not summary["anchor_first_view_cuesheet"] or not summary["anchor_confirm_hidden"]:
                errors.append(f"[anchor] read-only gating failed: {summary}")
            apg.screenshot(path=os.path.join(out_dir, "ubc_news_v202_anchor_view.png"))
            actx.close()

            # ── 관리자 설정: 사용자 권한 편집 UI(아나운서 역할·개별 체크박스) 확인
            sctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul",
                                      storage_state=ctx.storage_state())
            spg = sctx.new_page(); attach(spg, "settings")
            spg.goto(base + "/", wait_until="networkidle")
            spg.wait_for_selector("#app:not(.hidden)", timeout=15000)
            spg.wait_for_timeout(500)
            spg.click('#mainnav button[data-view="settings"]')
            spg.wait_for_timeout(700)
            spg.wait_for_selector("#user-list .urow", timeout=8000)
            spg.locator('#user-list .urow [data-uact="perms"]').first.click()
            spg.wait_for_selector("#user-perm-sheet:not(.hidden)", timeout=5000)
            spg.wait_for_timeout(300)
            summary["perm_sheet_visible"] = spg.locator("#user-perm-sheet:not(.hidden)").count() == 1
            summary["perm_role_options"] = spg.locator("#up-role option").all_inner_texts()
            summary["perm_checkbox_count"] = spg.locator("#up-perms input[type=checkbox]").count()
            summary["main_server_badge"] = spg.locator("#main-server-badge-settings").inner_text().strip()
            summary["main_server_input"] = spg.locator("#set-main-server").count()
            spg.screenshot(path=os.path.join(out_dir, "ubc_news_v202_settings_perml.png"))
            sctx.close()

            ctx.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(data, ignore_errors=True)

    summary["console_errors"] = errors
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
