# -*- coding: utf-8 -*-
"""v2.0.2 최종 UI 다듬기 — 실제 서버 + Playwright 검증·캡처.

  python3 tests/make_v202_final_shots.py [--out /workspace/downloads]

캡처(브리프 지정 3장):
  ubc_news_v202_final_light.png        제목 맨 앞 + 깔끔한 항목별 칩 + 주력 버튼 강조 (라이트)
  ubc_news_v202_final_dark.png         조정실용 고대비 다크 테마 전환 화면
  ubc_news_v202_anchor_only_picker.png 앵커 칩을 눌러 딱 3개(남·여·투샷)만 뜬 팝업

검증:
  · 컨텍스트별 팝업 필터 — 앵커 3 / 영상·중계 11 / 오디오 5 + MIC 2 / 편성·상태 9 / 전체 30
  · 앵커 카드 원클릭 즉시 반영(서버 저장) · MIC 토글 + 오디오 배지 적용
  · 상단 내비 프롬프터 주력 버튼(툴바 중복 제거) · ⋯ 더보기 메뉴(기본 틀·스냅샷·내보내기)
  · 다크 테마 전환·저장(localStorage) · B4 인쇄 미리보기는 항상 흰 종이
  · 프롬프터 오디오 입력(라인/마이크) 라벨 + getUserMedia 원음 보존 옵션 3종 꺼짐
  · 콘솔 오류 0건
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
import urllib.parse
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

VIDEO_KEYS = ["vcr", "vcr_done", "cg", "arch", "chart", "sng", "lte", "drone", "tel", "zoom", "cam"]
AUDIO_KEYS = ["nat", "nar", "bgm", "mute", "trans"]
STATUS_KEYS = ["title", "head", "cm", "float", "ok", "emb", "noclip", "sns", "brk"]
ANCHOR_READS = ["male", "female", "both"]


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


def call(base, path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    url = base + urllib.parse.quote(path, safe="/?=&:%,.")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
        return json.loads(raw or b"{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/downloads")
    args = ap.parse_args()
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)

    data = tempfile.mkdtemp(prefix="nd_v202_final_")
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
        call(base, "/api/setup", "POST", {"password": ADMIN_PW})
        adm = call(base, "/api/auth/login", "POST", {"mode": "admin", "password": ADMIN_PW})["token"]

        # ── 큐시트 준비: 기본 틀 + 빈칸에 승인 기사 채우기 + 몇 가지 표시 설정
        cue = call(base, f"/api/cuesheets/{DATE}/{NEWS}/skeleton", "POST", {}, adm)["cuesheet"]
        items = cue["items"]
        slots = [it for it in items if it.get("placeholder")]
        arts = call(base, "/api/articles?status=approved&type=" + urllib.parse.quote("리포트"), token=adm)["articles"]
        pick = arts[:len(slots)]
        for slot, art in zip(slots, pick):
            cue = call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{slot['id']}/article", "POST",
                       {"article_id": art["id"]}, adm)["cuesheet"]
        items = cue["items"]
        filled = [it for it in items if not it.get("placeholder") and it.get("article_id")]
        summary["filled_rows"] = len(filled)
        if len(filled) >= 3:
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[0]['id']}/read", "POST", {"read": "female"}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[0]['id']}/format", "POST", {"fmt": "단신"}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[0]['id']}/icons", "POST", {"icons": ["nat"]}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[1]['id']}/read", "POST", {"read": "both"}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[1]['id']}/icons", "POST", {"icons": ["cg", "sng"]}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[2]['id']}/read", "POST", {"read": "male_vcr"}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[2]['id']}/icons", "POST", {"icons": ["chart"]}, adm)
            call(base, f"/api/cuesheets/{DATE}/{NEWS}/items/{filled[2]['id']}/mic", "POST", {"mic": "on"}, adm)
            summary["setup_row_titles"] = [it["title"] for it in filled]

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
            page.wait_for_selector("#article-list .acard", timeout=15000)

            # ── 라이트/다크 토글 · 상단 프롬프터 주력
            summary["theme_default"] = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            summary["theme_seg_visible"] = page.locator("#theme-seg").is_visible()
            summary["nav_prompter_class"] = page.locator("#nav-prompter").get_attribute("class")
            summary["nav_prompter_visible"] = page.locator("#nav-prompter").is_visible()

            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#view-cuesheet:not(.hidden)", timeout=8000)
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.wait_for_timeout(800)

            rows = page.locator("#rundown-list .ritem")
            summary["rows"] = rows.count()
            summary["toolbar_prompter_gone"] = page.locator("#cue-prompter").count() == 0
            summary["toolbar_more_visible"] = page.locator("#cue-more").is_visible()
            summary["toolbar_primary_buttons"] = page.evaluate("""() => ['cue-print','cue-confirm','cue-complete'].map(id => {
                const el = document.getElementById(id); if (!el) return null;
                const cs = getComputedStyle(el);
                return {id, text: el.innerText.trim(), fontSize: cs.fontSize, visible: el.offsetParent !== null, hidden: el.classList.contains('hidden')};
            })""")
            # ⋯ 더보기 안에 기본 틀·스냅샷·내보내기가 모두 있는지
            page.click("#cue-more")
            page.wait_for_timeout(250)
            summary["more_menu_items"] = page.evaluate("""() => Array.from(document.querySelectorAll('#cue-more-pop button')).map(b => (b.id || ('export:' + (b.dataset.export || b.dataset.exportFolder || ''))) + '|' + b.innerText.trim())""")
            summary["more_menu_visible"] = page.locator("#cue-more-pop").is_visible()
            page.click("#cue-more")
            page.wait_for_timeout(200)

            # 행 구조: NO·소요/누적 → 기사 제목이 맨 앞, 칩들이 제목 아래/오른쪽
            summary["row_structure"] = page.evaluate("""() => {
              const r = document.querySelectorAll('#rundown-list .ritem')[2];
              if (!r) return null;
              const kids = Array.from(r.querySelector('.line1').children).map(el => el.className || el.tagName);
              return {
                line1: kids,
                rtime: (r.querySelector('.rtime') || {}).innerText || '',
                title: (r.querySelector('.rtitle') || {}).innerText || '',
                chips: Array.from(r.querySelectorAll('.selectorow .rowchip')).map(c => c.className + '|' + c.innerText.replace(/\\s+/g,' ').trim()),
                hasFormat: !!r.querySelector('select[data-act="format"]'),
                hasStatus: !!r.querySelector('select[data-act="status"]'),
                iconBtnGone: !r.querySelector('.icon-pick-btn'),
              };
            }""")
            # 제목이 행에서 차지하는 폭(가장 넓은 메인 요소인지)
            summary["title_width_ratio"] = page.evaluate("""() => {
              const r = document.querySelectorAll('#rundown-list .ritem')[2];
              const t = r.querySelector('.rtitle').getBoundingClientRect();
              const m = r.querySelector('.main').getBoundingClientRect();
              return Math.round(t.width / m.width * 100);
            }""")

            # ── 1) 앵커 칩 → 딱 3개만 (남·여·투샷) + 원클릭 즉시 반영
            row = page.locator("#rundown-list .ritem").nth(2)
            row.locator(".anchor-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(350)
            summary["anchor_picker_ctx"] = page.locator("#icon-picker").get_attribute("data-ctx")
            summary["anchor_picker_title"] = page.locator("#ip-title").inner_text().strip()
            summary["anchor_card_count"] = page.locator("#ip-anchor .anchor-card").count()
            summary["anchor_card_names"] = page.locator("#ip-anchor .anchor-card .ac-name").all_inner_texts()
            summary["anchor_picker_palette_badges"] = page.locator("#icon-palette .palette-badge").count()
            summary["anchor_picker_apply_hidden"] = page.locator("#ip-apply").is_hidden()
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_anchor_only_picker.png"))
            if summary["anchor_card_count"] != 3 or summary["anchor_picker_palette_badges"] != 0:
                errors.append(f"[anchor] picker not filtered to 3: {summary['anchor_card_count']}/{summary['anchor_picker_palette_badges']}")
            # '여자 앵커' 카드 클릭 → 즉시 반영·닫힘
            page.locator('#ip-anchor .anchor-card[data-read="female"]').click()
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(500)
            row = page.locator("#rundown-list .ritem").nth(2)
            summary["anchor_after_click"] = row.locator(".anchor-chip").inner_text().replace("\n", " ").strip()
            summary["anchor_after_img"] = row.locator(".anchor-chip img").get_attribute("src")
            server_row = next(x for x in call(base, f"/api/cuesheets/{DATE}/{NEWS}", token=adm)["cuesheet"]["items"] if x["id"] == row.get_attribute("data-item"))
            summary["anchor_server_read"] = server_row["read"]
            if server_row["read"] != "female":
                errors.append(f"[anchor] one-click not persisted: {server_row['read']}")

            # ── 2) 영상·중계 칩 → 영상·소스 + 현장 중계·전송 11종만
            row = page.locator("#rundown-list .ritem").nth(2)
            row.locator(".video-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(300)
            keys_video = page.evaluate("() => Array.from(document.querySelectorAll('#icon-palette .palette-badge')).map(b => b.dataset.ikey)")
            summary["video_picker_keys"] = keys_video
            if sorted(keys_video) != sorted(VIDEO_KEYS):
                errors.append(f"[video] unexpected keys: {keys_video}")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_video_picker.png"))
            # 이미 붙어 있는 chart 토글 해제 + cg 추가
            page.locator('#icon-palette .palette-badge[data-ikey="chart"]').click()
            page.locator('#icon-palette .palette-badge[data-ikey="cg"]').click()
            page.click("#ip-apply")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(500)
            row = page.locator("#rundown-list .ritem").nth(2)
            summary["video_chip_after_apply"] = row.locator(".video-chip").inner_text().replace("\n", " ").strip()
            summary["video_chip_badges"] = row.locator(".video-chip .cbadge").count()

            # ── 3) 오디오/MIC 칩 → MIC ON/OFF + 오디오 5종만
            row.locator(".audio-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(300)
            keys_audio = page.evaluate("() => Array.from(document.querySelectorAll('#icon-palette .palette-badge')).map(b => b.dataset.ikey)")
            summary["audio_picker_keys"] = keys_audio
            summary["audio_mic_buttons"] = page.locator("#ip-mic .ip-mic-btn").all_inner_texts()
            if sorted(keys_audio) != sorted(AUDIO_KEYS) or page.locator("#ip-mic .ip-mic-btn").count() != 2:
                errors.append(f"[audio] unexpected: {keys_audio}")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_audio_picker.png"))
            page.locator('#ip-mic .ip-mic-btn[data-mic="off"]').click()
            page.locator('#icon-palette .palette-badge[data-ikey="bgm"]').click()
            page.click("#ip-apply")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(500)
            row = page.locator("#rundown-list .ritem").nth(2)
            summary["audio_chip_after_apply"] = row.locator(".audio-chip").inner_text().replace("\n", " ").strip()
            server_row = next(x for x in call(base, f"/api/cuesheets/{DATE}/{NEWS}", token=adm)["cuesheet"]["items"] if x["id"] == row.get_attribute("data-item"))
            summary["audio_server"] = {"mic": server_row["mic"], "icons": server_row["icons"]}
            if server_row["mic"] != "off" or "bgm" not in server_row["icons"]:
                errors.append(f"[audio] apply failed: {summary['audio_server']}")

            # ── 4) 편성·상태 칩 → 편성·상태 + 제보/속보 9종만
            row.locator(".status-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(300)
            keys_status = page.evaluate("() => Array.from(document.querySelectorAll('#icon-palette .palette-badge')).map(b => b.dataset.ikey)")
            summary["status_picker_keys"] = keys_status
            if sorted(keys_status) != sorted(STATUS_KEYS):
                errors.append(f"[status] unexpected keys: {keys_status}")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_status_picker.png"))
            # 전체 보기 탈출구 → 30종 → 다시 그룹만
            page.click("#ip-all")
            page.wait_for_timeout(300)
            summary["all_picker_count"] = page.locator("#icon-palette .palette-badge").count()
            summary["all_picker_ctx"] = page.locator("#icon-picker").get_attribute("data-ctx")
            if summary["all_picker_count"] != 30:
                errors.append(f"[all] full palette expected 30, got {summary['all_picker_count']}")
            page.click("#ip-all")
            page.wait_for_timeout(300)
            summary["status_back_count"] = page.locator("#icon-palette .palette-badge").count()
            summary["status_back_ctx"] = page.locator("#icon-picker").get_attribute("data-ctx")
            page.click("#ip-close2")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(2800)   # 토스트가 사라진 뒤 캡처

            # ── 라이트 캡처
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(300)
            summary["overflow_1440"] = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_final_light.png"))

            # ── 다크 테마 전환 캡처
            page.click('#theme-seg button[data-theme-set="dark"]')
            page.wait_for_timeout(700)
            summary["theme_after_click"] = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            summary["dark_body_bg"] = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
            summary["dark_row_bg"] = page.evaluate("() => getComputedStyle(document.querySelectorAll('#rundown-list .ritem')[2]).backgroundColor")
            summary["dark_stored"] = page.evaluate("() => localStorage.getItem('nd.theme')")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_final_dark.png"))
            # 새로고침 후에도 다크 유지되는지
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#app:not(.hidden)", timeout=15000)
            page.wait_for_timeout(700)
            summary["theme_after_reload"] = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.wait_for_timeout(600)
            summary["theme_after_reload"] = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            # 다시 라이트로
            page.click('#theme-seg button[data-theme-set="light"]')
            page.wait_for_timeout(400)
            summary["theme_back_light"] = page.evaluate("() => document.documentElement.getAttribute('data-theme')")

            # 좁은 화면(1024) 넘침 검사
            page.set_viewport_size({"width": 1024, "height": 900})
            page.wait_for_timeout(400)
            clip = page.evaluate("""() => {
              const vw = window.innerWidth;
              const btns = Array.from(document.querySelectorAll('#view-cuesheet > .toolbar button, #view-cuesheet > .toolbar .menu-wrap > button, #mainnav button, #mainnav a'));
              const bad = btns.filter(b => b.offsetParent !== null && b.getBoundingClientRect().right > vw + 1).map(b => b.id || b.textContent.trim());
              return {overflow: document.documentElement.scrollWidth - vw, clipped: bad};
            }""")
            summary["narrow_1024"] = clip
            if clip["overflow"] > 2 or clip["clipped"]:
                errors.append(f"[cuesheet-1024] clipped/overflow: {clip}")
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(400)
            summary["mobile_390_overflow"] = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_final_mobile.png"))
            page.evaluate("(()=>{const el=document.querySelector('#rundown-list'); if(el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 190);})()")
            page.wait_for_timeout(350)
            page.screenshot(path=os.path.join(out_dir, "ubc_news_v202_final_mobile_rows.png"))
            page.set_viewport_size({"width": 1440, "height": 1000})

            # ── B4 인쇄 미리보기는 다크 테마에서도 항상 흰 종이
            pctx = browser.new_context(viewport={"width": 1100, "height": 1400}, locale="ko-KR", timezone_id="Asia/Seoul",
                                       storage_state=ctx.storage_state())
            pctx.add_init_script("try{localStorage.setItem('nd.theme','dark');}catch(e){}")
            pp = pctx.new_page(); attach(pp, "print")
            pp.goto(f"{base}/print.html?date={DATE}&news={NEWS}", wait_until="networkidle")
            pp.wait_for_selector(".page", timeout=15000)
            pp.wait_for_timeout(600)
            paper = pp.evaluate("""() => {
              const pg = document.querySelector('.page');
              const cs = getComputedStyle(pg);
              return {paperBg: cs.backgroundColor, paperColor: cs.color, themeAttr: document.documentElement.getAttribute('data-theme')};
            }""")
            summary["print_paper"] = paper
            if paper["paperBg"] != "rgb(255, 255, 255)":
                errors.append(f"[print] paper not white in dark: {paper}")
            pctx.close()

            # ── 프롬프터: 오디오 입력(라인/마이크) 라벨 + getUserMedia 원음 보존 옵션
            prctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul",
                                        storage_state=ctx.storage_state(), permissions=["microphone"])
            prctx.add_init_script("""(() => {
              window.__gum = null;
              try {
                const md = navigator.mediaDevices;
                const orig = md.getUserMedia.bind(md);
                md.getUserMedia = (c) => { window.__gum = c; return orig(c); };
              } catch (e) {}
            })();""")
            pr = prctx.new_page(); attach(pr, "prompter")
            pr.goto(f"{base}/prompter.html?date={DATE}&news={NEWS}", wait_until="networkidle")
            pr.wait_for_selector("#script .item", timeout=15000)
            pr.wait_for_timeout(500)
            pr.click('#pvoice-mode button[data-vmode="volume"]')
            pr.wait_for_timeout(1200)
            summary["prompter_mic_default_label"] = pr.locator("#pmic-sel option").first.inner_text().strip()
            summary["prompter_gum_constraints"] = pr.evaluate("() => window.__gum")
            summary["prompter_volume_state"] = pr.locator("#pvoice-state").inner_text().strip()
            gc = summary["prompter_gum_constraints"] or {}
            ga = gc.get("audio") or {}
            for k in ("echoCancellation", "noiseSuppression", "autoGainControl"):
                if ga.get(k) is not False:
                    errors.append(f"[prompter] audio constraint {k} is not false: {ga}")
            if "라인" not in summary["prompter_mic_default_label"]:
                errors.append(f"[prompter] default label not updated: {summary['prompter_mic_default_label']}")
            prctx.close()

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
