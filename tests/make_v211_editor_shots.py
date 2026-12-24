# -*- coding: utf-8 -*-
"""v2.1.1 기사 작성기 레이아웃 개편 — 데스크톱 스크린샷·치수 측정.

  python3 tests/make_v211_editor_shots.py --prefix an_editor_before   (개편 전 비교용)
  python3 tests/make_v211_editor_shots.py --prefix an_editor_fix      (개편 후 · 시연 샘플)

산출물(/workspace/downloads):
  {prefix}_1440.png    1440×900 기본(미리보기 열림)
  {prefix}_1280.png    1280×800 기본
  {prefix}_wide.png    1440×900 미리보기 숨기기(100% 편집기) 상태
  {prefix}_1920.png    1920×1080 기본
  {prefix}_mobile.png  390×844 (참고)
  an_prompter_fix_1440.png   프롬프터 1440×900 (시연 샘플 큐시트)
  an_prompter_fix_mobile.png 프롬프터 390×844

치수(JSON): 각 요소의 화면 내 위치 · 첫 화면 노출 여부 · 좌/우 폭 비율.
--prefix 인자에 before 가 들어가면 시연 샘플을 쓰지 않고 새 기사에 직접 입력한다(개편 전 코드 호환).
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
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
KST = timezone(timedelta(hours=9))

_PWLIB = "/workspace/pwlibs/lib"
if os.path.isdir(_PWLIB):
    _old = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = _PWLIB + ((":" + _old) if _old else "")

TITLE = "부산시 겨울철 안전 점검 대폭 확대… 보도블록·가로등 일제 정비"
ANCHOR = (
    "부산시가 겨울철 시민 안전을 위해 보도블록과 가로등을 일제히 점검합니다.\n"
    "다음 주부터 내년 2월까지 주요 도로와 주민 통행로를 집중 정비합니다.\n"
    "시는 신고가 잦은 구간을 우선순위로 정했습니다."
)
BODY = "\n".join([
    "부산시가 겨울철 도로 위험 요소를 미리 없애기 위해 안전 점검에 나섭니다.",
    "이번 점검은 다음 주부터 내년 2월까지 약 두 달 동안 진행됩니다.",
    "",
    "점검 대상은 보도블록과 가로등, 교통 표지판, 배수 시설 등입니다.",
    "시는 최근 3년간 시민 신고가 많았던 구간을 우선순위로 정했습니다.",
    "특히 노후 가로등의 누전 위험과 겨울철 결빙 구간을 집중적으로 확인합니다.",
    "",
    "시민들은 파손된 보도블록이나 꺼진 가로등을 보면 바로 신고할 수 있습니다.",
    "시는 신고 접수 뒤 3일 안에 현장을 확인하고 긴급한 곳은 즉시 보수합니다.",
])

MEASURE_JS = """
() => {
  const ids = ['ed-title','ed-type','ed-date','ed-author','ed-embargo','ed-clip',
               'ed-keywords','ed-memo','ed-duration','ed-apply-time','ed-manual',
               'ed-duration-input','ed-breaking','ed-anchor','ed-body','ed-subtitles',
               'ed-attach-field','ed-preview','edpv-title'];
  const vh = window.innerHeight, vw = window.innerWidth;
  const out = {vw, vh, scrollY: window.scrollY};
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {top: Math.round(r.top), bottom: Math.round(r.bottom),
            left: Math.round(r.left), right: Math.round(r.right),
            w: Math.round(r.width), h: Math.round(r.height),
            inFirstScreen: r.top >= 0 && r.bottom <= vh + 1,
            visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)};
  };
  for (const id of ids) out[id] = box(document.getElementById(id));
  const grid = document.querySelector('.ed-grid');
  const prev = document.querySelector('.ed-preview');
  const wrap = document.querySelector('.ed-tv-wrap');
  out.edGrid = box(grid);
  out.edPreview = box(prev);
  out.edTvWrap = box(wrap);
  out.previewHidden = prev ? (prev.offsetParent === null || getComputedStyle(prev).display === 'none') : null;
  if (grid && prev && prev.offsetParent !== null) {
    const total = grid.getBoundingClientRect().width + prev.getBoundingClientRect().width;
    out.ratio = {leftPct: Math.round(grid.getBoundingClientRect().width / total * 1000) / 10,
                 rightPct: Math.round(prev.getBoundingClientRect().width / total * 1000) / 10};
  } else if (grid) {
    out.ratio = {leftPct: 100, rightPct: 0};
  }
  const ta = document.getElementById('ed-body');
  if (ta) {
    const cs = getComputedStyle(ta);
    out.bodyTextarea = {rows: ta.rows, resize: cs.resize, lineHeight: cs.lineHeight,
                        fontSize: cs.fontSize, clientH: ta.clientHeight};
  }
  const an = document.getElementById('ed-anchor');
  if (an) out.anchorTextarea = {rows: an.rows, clientH: an.clientHeight};
  out.chrome = {};
  for (const sel of ['.sheet-head', '#ed-flow', '#ed-tabs', '#ed-utilbar', '.ed-row-top', '.ed-meta-4', '.ed-meta-3', '.ed-meter']) {
    out.chrome[sel] = box(document.querySelector(sel));
  }
  const ub = document.getElementById('ed-utilbar');
  if (ub) out.utilbarTop = Math.round(ub.getBoundingClientRect().top);
  out.docOverflowX = document.documentElement.scrollWidth - vw;
  out.bodyScroll = (() => { const b = document.querySelector('#editor .sheet-body');
    return b ? {scrollH: b.scrollHeight, clientH: b.clientHeight} : null; })();
  return out;
}
"""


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
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/downloads")
    ap.add_argument("--prefix", default="an_editor_fix")
    ap.add_argument("--no-prompter", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    use_samples = "before" not in args.prefix

    data = tempfile.mkdtemp(prefix="nd_v211_shots_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    errors = []
    result = {}
    try:
        wait_health(base)
        call(base, "/api/setup", "POST", {"password": "admin1234"})
        adm = call(base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})["token"]
        today = datetime.now(KST).strftime("%Y-%m-%d")
        seed_info = None
        if use_samples:
            try:
                seed_info = call(base, "/api/demo/samples/seed", "POST", {}, adm)
                result["seed"] = seed_info
                today = seed_info.get("date") or today
            except Exception as e:  # noqa: BLE001
                errors.append(f"seed failed: {e}")

        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                      timezone_id="Asia/Seoul")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)

            page.goto(base + "/", wait_until="networkidle")
            page.wait_for_selector("#login:not(.hidden)", timeout=10000)
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "admin1234")
            page.press("#login-pw", "Enter")
            page.wait_for_selector("#app:not(.hidden)", timeout=15000)
            page.wait_for_timeout(3200)   # 진입 토스트가 사라진 뒤 촬영

            if use_samples:
                card = page.locator(".acard", has_text="울산시, 겨울철 도로 안전 점검").first
                card.wait_for(timeout=10000)
                card.click()
                page.wait_for_selector("#editor:not(.hidden)")
                page.wait_for_function("() => (document.querySelector('#ed-body') || {}).value && document.querySelector('#ed-body').value.length > 50")
            else:
                page.click("#new-article")
                page.wait_for_selector("#editor:not(.hidden)")
                page.fill("#ed-title", TITLE)
                page.select_option("#ed-type", "리포트")
                page.fill("#ed-clip", "1210_3R_01.mp4")
                page.fill("#ed-keywords", "부산, 안전 점검, 겨울철")
                page.fill("#ed-memo", "시 안전총괄과 12시 브리핑 예정")
                page.fill("#ed-anchor", ANCHOR)
                page.fill("#ed-body", BODY)
            page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; window.scrollTo(0, 0); }")
            page.wait_for_timeout(500)

            # 1440×900
            page.screenshot(path=os.path.join(args.out, f"{args.prefix}_1440.png"))
            result["1440"] = page.evaluate(MEASURE_JS)

            # 1280×800
            page.set_viewport_size({"width": 1280, "height": 800})
            page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(args.out, f"{args.prefix}_1280.png"))
            result["1280"] = page.evaluate(MEASURE_JS)

            # 1920×1080
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(args.out, f"{args.prefix}_1920.png"))
            result["1920"] = page.evaluate(MEASURE_JS)

            # 미리보기 숨기기 토글 (1440×900)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
            page.wait_for_timeout(350)
            toggle = page.locator("#ed-pv-toggle")
            result["toggleExists"] = toggle.count()
            if toggle.count():
                toggle.click()
                page.wait_for_timeout(400)
                page.screenshot(path=os.path.join(args.out, f"{args.prefix}_wide.png"))
                result["wide"] = page.evaluate(MEASURE_JS)
                toggle.click()
                page.wait_for_timeout(350)

            # 모바일 390×844
            page.set_viewport_size({"width": 390, "height": 844})
            page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(args.out, f"{args.prefix}_mobile.png"))
            result["mobile"] = page.evaluate(MEASURE_JS)
            storage_state = ctx.storage_state()
            ctx.close()

            # 프롬프터 (시연 샘플 큐시트)
            if not args.no_prompter and seed_info:
                ctx2 = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                           timezone_id="Asia/Seoul", storage_state=storage_state)
                pr = ctx2.new_page()
                pr.on("pageerror", lambda e: errors.append(f"[prompter] pageerror: {e}"))
                pr.on("console", lambda m: errors.append(f"[prompter] console.error: {m.text}") if m.type == "error" else None)
                pr.goto(f"{base}/prompter.html?date={today}&news={seed_info.get('news_id') or 'news1'}",
                        wait_until="networkidle")
                pr.wait_for_selector("#script .item", timeout=15000)
                pr.wait_for_timeout(800)
                pr.screenshot(path=os.path.join(args.out, "an_prompter_fix_1440.png"))
                result["prompter"] = pr.evaluate("""() => ({
                    items: document.querySelectorAll('#script .item').length,
                    bodyParas: document.querySelectorAll('#script .item .body p').length,
                    anchorParas: document.querySelectorAll('#script .item .anchor p').length,
                    firstTitle: (document.querySelector('#script .item .ititle') || {}).textContent || '',
                    firstBody: (document.querySelector('#script .item .body') || {}).textContent || '',
                    playBtn: (document.querySelector('#pplay') || {}).innerText || '',
                    controlsH: (document.querySelector('#pcontrols') || {}).offsetHeight || 0,
                    overflowX: document.documentElement.scrollWidth - window.innerWidth,
                })""")
                # 제목·앵커 아래 리포트 본문도 정상 표시되는지 — 본문 위치로 스크롤해 촬영
                pr.evaluate("""() => { const b = document.querySelector('#script .item .body');
                    if (b) window.scrollTo(0, b.getBoundingClientRect().top + window.scrollY - 240); }""")
                pr.wait_for_timeout(500)
                result["prompter"]["bodyOnScreen"] = pr.evaluate("""() => {
                    const b = document.querySelector('#script .item .body');
                    const r = b.getBoundingClientRect();
                    return {top: Math.round(r.top), bottom: Math.round(r.bottom), vh: window.innerHeight,
                            visible: r.top < window.innerHeight && r.bottom > 0};
                }""")
                pr.screenshot(path=os.path.join(args.out, "an_prompter_fix_body.png"))
                pr.evaluate("() => window.scrollTo(0, 0)")
                pr.wait_for_timeout(300)
                pr.set_viewport_size({"width": 390, "height": 844})
                pr.wait_for_timeout(400)
                pr.screenshot(path=os.path.join(args.out, "an_prompter_fix_mobile.png"))
                result["prompterMobile"] = pr.evaluate("""() => ({
                    overflowX: document.documentElement.scrollWidth - window.innerWidth,
                    controlsH: (document.querySelector('#pcontrols') || {}).offsetHeight || 0,
                    controlsBottom: Math.round(document.querySelector('#pcontrols').getBoundingClientRect().bottom),
                    vh: window.innerHeight,
                })""")
                ctx2.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(data, ignore_errors=True)

    result["console_errors"] = errors
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
