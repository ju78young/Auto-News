# -*- coding: utf-8 -*-
"""v2.1.6 — 큐시트 2모드(기본 편집 / B4 인쇄지 편집) · 큰 머리줄·KPI · ▷ 프롬프터 즉시 전환.

확인 범위
  · 정적: 모드 토글(localStorage nd.cue.mode)·B4 편집 컨테이너·기호 팝오버·행 모달·공용 print.js 템플릿·
    print.css/print_v2.css 의 .cs-scope 범위·프롬프터 '← 큐시트로'·autostart.
  · Playwright(1920×1080):
    1) 기본 편집 3단 구조 그대로 + 상단 머리줄·9칸 균일 KPI 바 + 큰 ▷ 프롬프터 / ▤ 태블릿 뷰어
    2) B4 인쇄지 편집 — 2단(좌 22~26% 기사 풀 + 우 B4 종이 시트), 새로고침 뒤에도 모드 유지
    3) 셀 클릭 → 칸별 이모티콘 팝오버(추가/해제) · 인라인 편집(소요시간·비고) · 속보 배지
    4) 기사 풀 → B4 행 드래그 삽입, ⋮⋮ 행 순서 이동, ＋ 추가 버튼, 기사 풀 접기/펴기
    5) @media print — 편집 도구(.no-print) 없이 깨끗한 B4 한 장(PDF 렌더 PNG)
    6) ▷ 프롬프터 클릭 → 같은 창에서 현재 큐시트로 즉시 전환(autostart=1, 선택 행부터) ·
       '← 큐시트로' 복귀 · 앵커 역할 강조

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v216_b4_wysiwyg.py -q
"""
from __future__ import annotations

import json
import os
import re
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
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")


def read(name):
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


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
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}


class StaticV216Test(unittest.TestCase):
    def test_01_mode_toggle_and_b4_editor_markup(self):
        idx = read("index.html")
        for needle in ('id="cue-mode-toggle"', 'data-cue-mode="basic"', 'data-cue-mode="b4"',
                       '기본 편집', 'B4 인쇄지 편집',
                       'id="b4-docker"', 'id="b4-pages"', 'id="b4-pool-toggle"', 'id="b4-drop-line"',
                       'id="b4-sym-pop"', 'id="b4-row-modal"', 'id="b4-row-save"',
                       'id="cue-go-prompter"', 'id="cue-go-viewer"',
                       'print.css?v=2.1.6', 'print_v2.css?v=2.1.6', 'print.js?v=2.1.6'):
            self.assertIn(needle, idx, needle)
        # 기존 id/클래스 약속 유지(기존 테스트가 의존)
        self.assertNotIn('id="cue-prompter"', idx)
        self.assertIn('class="nav-jump nav-prompter primary" id="nav-prompter"', idx)
        self.assertIn('class="btn cue-main-btn print" id="cue-print"', idx)
        self.assertIn('class="btn cue-main-btn primary" id="cue-confirm"', idx)
        self.assertIn('class="btn cue-main-btn ok hidden" id="cue-complete"', idx)
        self.assertNotIn('target="_blank" title="프롬프터 열기', idx)

    def test_02_app_js_b4_editor_and_prompter_nav(self):
        js = read("app.js")
        for needle in ("CUE_MODE_KEY", "'nd.cue.mode'", "function applyCueMode", "function renderB4Sheet",
                       "function openB4Pop", "toggleB4Symbol", "saveB4RowModal", "function openB4RowModal",
                       "function applyPoolCollapsed", "function fitB4Sheet", "function prompterUrl",
                       "autostart: '1'", "window.NDCueSheet", "cue-go-prompter", "role-anchor",
                       "cuePoolCollapsed", "CUE_PV_KEY", "--cue-pv-fs"):
            self.assertIn(needle, js, needle)
        # B4 모드에서만 보이는 편집 손잡이/팝오버/모달 — 인쇄에 숨길 .no-print
        self.assertIn('b4-symbtn no-print', read("print.js"))

    def test_03_shared_print_template_symbols_and_scope(self):
        pj = read("print.js")
        self.assertIn("window.NDCueSheet", pj)
        self.assertIn("function symbolsHtml", pj)
        for emoji in ("🎙️", "📺", "🎬", "📡", "☎️", "🚨", "🗣️", "🎨", "📝", "📊", "🖼️", "🗺️", "✨",
                      "🔊", "🎤", "🎵", "🔕", "⏸️", "⏱️", "⚠️", "📌", "🔁", "✅", "🔥", "📎"):
            self.assertIn(emoji, pj, emoji)
        for gid in ("'video'", "'cg'", "'audio'", "'note'"):
            self.assertIn(gid, pj)
        # print.html 과 앱이 같은 템플릿을 쓴다 — print.js 는 #pages 가 있을 때만 부팅
        self.assertIn("if (document.getElementById('pages'))", pj)
        phtml = read("print.html")
        self.assertIn('class="cs-scope"', phtml)
        # print.css / print_v2.css 는 .cs-scope 안에서만 적용(앱에 그대로 불러도 안전)
        pcss = read("print.css")
        self.assertIn("@page { size: 257mm 364mm;", pcss)
        self.assertIn(".cs-scope .page {", pcss)
        self.assertNotIn("\nhtml, body { margin: 0; padding: 0; background: #e7ebf1;", pcss)
        v2 = read("print_v2.css")
        self.assertIn(".cs-scope .cs-table td.title .pbadges", v2)
        self.assertIn(".cs-scope .syms .sym", v2)

    def test_04_css_header_kpi_b4_layout_print(self):
        css = read("styles_v2.css")
        for needle in (".cueseg", "#view-cuesheet .cuesummary", "grid-template-columns: repeat(9, minmax(0, 1fr))",
                       "#view-cuesheet .cuehead strong { font-size: 32px", "body.role-anchor",
                       "cue-main-btn.go-prompter", "cue-main-btn.go-viewer",
                       "#b4-docker { display: grid", "minmax(240px, 24%)", "#b4-docker.pool-collapsed",
                       ".b4-sym-pop", ".b4-row-card", "body.cue-b4-mode", "--cue-pv-fs"):
            self.assertIn(needle, css, needle)
        # 인쇄 미디어에서 편집 도구·KPI·기사 풀 숨김
        m = re.search(r"@media print \{.*?body\.cue-b4-mode \.no-print", css, re.S)
        self.assertIsNotNone(m, "앱 @media print 규칙이 없습니다")
        self.assertIn("content: none !important", css)

    def test_05_prompter_back_and_autostart(self):
        ph = read("prompter.html")
        self.assertIn('id="pback"', ph)
        self.assertIn("←", ph)
        self.assertIn("큐시트로", ph)
        pj = read("prompter.js")
        for needle in ("autostart", "applyAutoStart", "startItem", "start-focus", "view=cuesheet&date=",
                       "qs.get('autostart') === '1'"):
            self.assertIn(needle, pj, needle)
        pc = read("prompter.css")
        self.assertIn(".pbtn.pback", pc)
        self.assertIn(".item.start-focus", pc)

    def test_06_symbols_field_persisted(self):
        store = open(os.path.join(ROOT, "desktop", "store.py"), encoding="utf-8").read()
        self.assertIn('it["symbols"] = [str(k)[:20]', store)
        self.assertIn('"symbols": it.get("symbols") or [],', store)
        sync = read("sync.js")
        self.assertIn("if (patch.symbols !== undefined)", sync)


class V216BrowserTest(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_v216_ui_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen(
            [sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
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
        cls.api.call("/api/demo/samples/seed", "POST", {}, cls.adm)
        # 아나운서 역할 사용자(권한: 큐시트 보기·프롬프터·뷰어)
        cls.api.call("/api/users", "POST", {"name": "앵커테스트", "pin": "4444", "role": "anchor"}, cls.adm)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    @staticmethod
    def login_desk(page, base):
        page.goto(base + "/", wait_until="networkidle")
        page.wait_for_timeout(400)
        if page.locator('#login-mode button[data-mode="admin"]').is_visible():
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "1234")
            page.click('#login-admin button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)

    @staticmethod
    def drag_mouse(page, src_box, dst_x, dst_y, steps=12):
        page.mouse.move(src_box["x"] + src_box["width"] / 2, src_box["y"] + src_box["height"] / 2)
        page.mouse.down()
        page.mouse.move(src_box["x"] + src_box["width"] / 2 + 12, src_box["y"] + src_box["height"] / 2 + 6, steps=3)
        page.mouse.move(dst_x, dst_y, steps=steps)
        page.wait_for_timeout(200)

    def test_01_full_flow(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
                self.login_desk(page, self.base)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=15000)
                page.wait_for_timeout(700)

                # ── 1) 기본 편집 모드: 기존 3단 구조 그대로 + 큰 머리줄/9칸 KPI/큰 프롬프터 버튼 ──
                geo = page.evaluate("""() => {
                  const q = s => { const e = document.querySelector(s); if (!e) return null;
                    const r = e.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y),
                      w: Math.round(r.width), h: Math.round(r.height)}; };
                  const sums = [...document.querySelectorAll('#cue-summary .sum')].map(e => { const r = e.getBoundingClientRect();
                    return {w: Math.round(r.width), h: Math.round(r.height), k: e.querySelector('.k') ? e.querySelector('.k').textContent.trim() : ''}; });
                  const btn = s => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); const c = getComputedStyle(e);
                    return {h: Math.round(r.height), fs: parseFloat(c.fontSize), text: e.innerText.trim()}; };
                  return {picker: q('.picker'), rundown: q('.rundown'), side: q('.cue-side'), docker: q('.docker'),
                    b4hidden: document.querySelector('#b4-docker').classList.contains('hidden'),
                    toggleVisible: q('#cue-mode-toggle'), sums,
                    prompter: btn('#cue-go-prompter'), viewer: btn('#cue-go-viewer'),
                    headStrong: parseFloat(getComputedStyle(document.querySelector('#cue-headline strong')).fontSize),
                    staffFs: parseFloat(getComputedStyle(document.querySelector('#cue-staff-line span')).fontSize),
                    pvFs: parseFloat(getComputedStyle(document.querySelector('#cue-preview-body .pv-script, #cue-preview-body .pv-body')).fontSize),
                    sw: document.documentElement.scrollWidth, iw: innerWidth };
                }""")
                self.assertTrue(geo["b4hidden"], "기본 모드에서는 B4 편집 화면이 숨겨져야 한다")
                self.assertGreater(geo["picker"]["w"], 280)
                self.assertGreater(geo["rundown"]["w"], 900)
                self.assertLess(geo["picker"]["x"] + geo["picker"]["w"], geo["rundown"]["x"] + 2)
                self.assertLess(geo["rundown"]["x"] + geo["rundown"]["w"], geo["side"]["x"] + 2)
                self.assertEqual(geo["sw"], geo["iw"])
                self.assertIsNotNone(geo["toggleVisible"])
                # 9칸 균일 KPI — 같은 높이·같은 폭, 예상 낭독 보조문구 inline
                self.assertEqual(len(geo["sums"]), 9)
                ws = [s["w"] for s in geo["sums"]]; hs = [s["h"] for s in geo["sums"]]
                self.assertLessEqual(max(ws) - min(ws), 2, f"KPI 칸 폭이 균일하지 않음: {ws}")
                self.assertLessEqual(max(hs) - min(hs), 2, f"KPI 칸 높이가 들쭉날쭉: {hs}")
                self.assertGreaterEqual(min(hs), 84)
                self.assertIn("예상 낭독", geo["sums"][4]["k"])
                self.assertIn("자/분", geo["sums"][4]["k"])
                # 큰 머리줄 · 큰 ▷ 프롬프터 / ▤ 태블릿 뷰어
                self.assertGreaterEqual(geo["headStrong"], 28)
                self.assertGreaterEqual(geo["staffFs"], 15.5)
                self.assertGreaterEqual(geo["prompter"]["h"], 44)
                self.assertGreaterEqual(geo["prompter"]["fs"], 15)
                self.assertIn("프롬프터", geo["prompter"]["text"])
                self.assertGreaterEqual(geo["viewer"]["h"], 44)
                self.assertIn("태블릿 뷰어", geo["viewer"]["text"])
                self.assertGreaterEqual(geo["pvFs"], 16, f"선택 기사 미리보기 기본 글씨 {geo['pvFs']}px")
                page.screenshot(path=os.path.join(SHOTS, "an_b4_default_mode_1920.png"))

                # ── 2) B4 인쇄지 편집 모드 — 2단(좌 기사 풀 22~26% + 우 B4 시트) ──
                page.click('#cue-mode-toggle button[data-cue-mode="b4"]')
                page.wait_for_selector("#b4-pages .page", timeout=10000)
                page.wait_for_timeout(700)
                b4 = page.evaluate("""() => {
                  const q = s => { const e = document.querySelector(s); if (!e) return null;
                    const r = e.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; };
                  const pageEl = document.querySelector('#b4-pages .page');
                  const dock = document.querySelector('#b4-docker');
                  const pool = document.querySelector('#b4-docker .picker');
                  const heads = [...document.querySelectorAll('#b4-pages .page table.cs-table thead th')].map(t => t.innerText.trim());
                  const cols = [...document.querySelectorAll('#b4-pages .page colgroup col')].map(c => Math.round(c.getBoundingClientRect().width));
                  return { dock: q('#b4-docker'), pool: q('#b4-docker .picker'), main: q('#b4-main'), page: q('#b4-pages .page'),
                    dockerHidden: document.querySelector('.docker').classList.contains('hidden'),
                    sideHidden: !document.querySelector('.cue-side').offsetParent,
                    mode: localStorage.getItem('nd.cue.mode'),
                    dockCls: dock.className, heads, cols, rows: document.querySelectorAll('#b4-pages tr.b4-row').length,
                    totalRows: document.querySelectorAll('#b4-pages tbody tr').length,
                    zoom: getComputedStyle(pageEl).zoom,
                    hasHead: !!document.querySelector('#b4-pages .cs-head .cs-title'),
                    sign: document.querySelectorAll('#b4-pages .cs-sign th').length,
                    staffEditable: document.querySelectorAll('#cue-staff-line [contenteditable="true"]').length,
                    sw: document.documentElement.scrollWidth, iw: innerWidth };
                }""")
                self.assertEqual(b4["mode"], "b4")
                self.assertTrue(b4["dockerHidden"])
                self.assertTrue(b4["sideHidden"], "B4 모드에서는 3단 상세 미리보기 열을 상시 띄우지 않는다")
                ratio = b4["pool"]["w"] / (b4["pool"]["w"] + b4["main"]["w"])
                self.assertGreaterEqual(ratio, 0.22, f"기사 풀 폭 비율 {ratio:.3f}")
                self.assertLessEqual(ratio, 0.27, f"기사 풀 폭 비율 {ratio:.3f}")
                self.assertLess(b4["pool"]["x"] + b4["pool"]["w"], b4["main"]["x"] + 2)
                # B4 인쇄지와 같은 머리말·열 구성(10칸) + 편집 손잡이 칸 1개
                self.assertTrue(b4["hasHead"])
                self.assertEqual(b4["sign"], 3)
                self.assertEqual([h.replace("\xa0", "") for h in b4["heads"]],
                                 ["편집", "NO", "소요", "누적", "제목", "VIDEO", "AUDIO", "기자", "비고", "P", "S"])
                self.assertEqual(b4["rows"], 10)
                self.assertGreaterEqual(b4["totalRows"], 28)   # 28줄/장 고정
                self.assertGreaterEqual(b4["staffEditable"], 4)
                self.assertEqual(b4["sw"], b4["iw"], "B4 모드 가로 넘침")
                # 시트는 종이 비율(B4 257×364mm ≈ 0.706) — zoom 반영
                self.assertAlmostEqual(b4["page"]["w"] / b4["page"]["h"], 257 / 364, delta=0.02)
                # 인쇄지 머리말(모닝와이드·결재란·방송일)부터 표 첫 줄들이 한눈에 들어오게 캡처
                page.wait_for_timeout(2800)   # 모드 전환 토스트가 사라진 뒤
                page.screenshot(path=os.path.join(SHOTS, "an_b4_cuesheet_1920.png"))

                # 큰 화면 1440 · 2560 에서도 가로 넘침 없이 시트가 들어온다
                for w, h in ((1440, 900), (2560, 1440)):
                    page.set_viewport_size({"width": w, "height": h})
                    page.wait_for_timeout(450)
                    mm = page.evaluate("""() => ({sw: document.documentElement.scrollWidth, iw: innerWidth,
                      pageW: Math.round(document.querySelector('#b4-pages .page').getBoundingClientRect().width),
                      mainW: Math.round(document.querySelector('#b4-main').getBoundingClientRect().width),
                      zoom: Number(getComputedStyle(document.querySelector('#b4-pages .page')).zoom)})""")
                    self.assertLessEqual(mm["sw"], mm["iw"] + 1, f"{w}: B4 모드 가로 넘침")
                    self.assertLessEqual(mm["pageW"], mm["mainW"], f"{w}: 시트가 영역 밖으로 넘침")
                    self.assertGreater(mm["zoom"], 0.9)
                page.set_viewport_size({"width": 1920, "height": 1080})
                page.wait_for_timeout(450)

                # 새로고침해도 B4 모드 유지(localStorage)
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#app:visible", timeout=15000)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#b4-pages .page", timeout=15000)
                page.wait_for_timeout(500)
                self.assertEqual(page.evaluate("() => localStorage.getItem('nd.cue.mode')"), "b4")
                self.assertIn("on", page.get_attribute('#cue-mode-toggle button[data-cue-mode="b4"]', "class"))

                # ── 3) 셀 클릭 → 이모티콘/방송 기호 팝오버 + 인라인 편집 + 속보 배지 ──
                # (a) 제목 칸의 🎨 버튼 → CG·그래픽 팔레트
                row1 = page.locator("#b4-pages tr.b4-row").nth(1)
                row1.locator('.b4-symbtn[data-group="cg"]').click()
                page.wait_for_timeout(350)
                self.assertTrue(page.locator("#b4-sym-pop").is_visible())
                cg_items = page.locator("#b4-sym-pop .bsp-item").all_inner_texts()
                self.assertEqual(len(cg_items), 6)
                self.assertTrue(any("CG" in t for t in cg_items) and any("도표" in t for t in cg_items))
                page.locator('#b4-sym-pop [data-bsp-sym="cg"]').click()
                page.wait_for_timeout(700)
                self.assertGreaterEqual(page.locator("#b4-pages tr.b4-row").nth(1).locator('.syms-cg .sym').count(), 1)
                # 다시 누르면 해제(토글)
                page.locator('#b4-sym-pop [data-bsp-sym="cg"]').click()
                page.wait_for_timeout(700)
                self.assertEqual(page.locator("#b4-pages tr.b4-row").nth(1).locator('.syms-cg .sym').count(), 0)
                page.locator('#b4-sym-pop [data-bsp-sym="chart"]').click()
                page.wait_for_timeout(700)
                page.locator('#b4-sym-pop .bsp-btn[data-bsp="close"]').click()
                page.wait_for_timeout(200)
                self.assertFalse(page.locator("#b4-sym-pop").is_visible())

                # (b) VIDEO 칸 클릭 → 형식·송출 팔레트 → 🚨 속보(기존 breaking 필드 연동)
                row2 = page.locator("#b4-pages tr.b4-row").nth(1)   # 아직 속보가 아닌 행
                row2.locator("td.vid").click()
                page.wait_for_timeout(350)
                self.assertTrue(page.locator("#b4-sym-pop").is_visible())
                vid_items = page.locator("#b4-sym-pop .bsp-item").all_inner_texts()
                self.assertEqual(len(vid_items), 7)
                self.assertTrue(any("속보" in t for t in vid_items) and any("VCR" in t for t in vid_items))
                page.locator('#b4-sym-pop [data-bsp-sym="breaking"]').click()
                page.wait_for_timeout(800)
                self.assertGreaterEqual(page.locator("#b4-pages tr.b4-row").nth(1).locator(".brk-live").count(), 1)
                self.assertTrue(page.locator("#cue-breaking-banner").is_visible(), "속보 배너도 함께 반응")
                # AUDIO 칸 클릭 → 오디오·진행 팔레트(7개) 열어 둔 채 스크린샷
                page.locator("#b4-pages tr.b4-row").nth(1).locator("td.aud").click()
                page.wait_for_timeout(400)
                aud_items = page.locator("#b4-sym-pop .bsp-item").all_inner_texts()
                self.assertEqual(len(aud_items), 7)
                self.assertTrue(any("마이크" in t for t in aud_items) and any("브레이크" in t for t in aud_items))
                # 시트를 살짝 올려 팝오버·속보 배지가 한 화면에 잘 보이게(토스트가 사라진 뒤)
                page.evaluate("() => { const p = document.querySelector('#b4-pages'); p.scrollTop = 120; }")
                page.wait_for_timeout(2700)
                page.screenshot(path=os.path.join(SHOTS, "an_b4_cuesheet_inline_edit.png"))
                page.locator('#b4-sym-pop .bsp-btn[data-bsp="close"]').click()
                page.wait_for_timeout(200)

                # (c) 인라인 편집 — 소요 시간(분:초)·비고
                dur_cell = page.locator("#b4-pages tr.b4-row").nth(0).locator('[data-b4-edit="dur"]')
                old_dur = dur_cell.inner_text().strip()
                dur_cell.click()
                page.keyboard.press("Control+A")
                page.keyboard.type("00:33")
                page.keyboard.press("Enter")
                page.wait_for_timeout(800)
                self.assertEqual(page.locator("#b4-pages tr.b4-row").nth(0).locator('[data-b4-edit="dur"]').inner_text().strip(), "00:33")
                self.assertNotEqual(old_dur, "00:33")
                note_cell = page.locator("#b4-pages tr.b4-row").nth(0).locator('[data-b4-edit="note"]')
                note_cell.click()
                page.keyboard.press("Control+A")
                page.keyboard.type("현장 연결 확인")
                page.keyboard.press("Enter")
                page.wait_for_timeout(800)
                self.assertIn("현장 연결 확인", page.locator("#b4-pages tr.b4-row").nth(0).locator("td.note").inner_text())
                # 서버에 실제로 저장됐는지 API 로 확인
                st, body = self.api.call(f"/api/cuesheets/{TODAY}/news1", "GET", None, self.adm)
                it0 = body["cuesheet"]["items"][0]
                self.assertEqual(it0["duration_sec"], 33)
                self.assertIn("현장 연결 확인", it0["note"])
                it1 = body["cuesheet"]["items"][1]
                self.assertIn("chart", it1.get("symbols", []))
                it2 = body["cuesheet"]["items"][1]
                self.assertTrue(it2["breaking"])

                # 행 편집 모달(✎)
                page.locator("#b4-pages tr.b4-row").nth(0).locator(".b4-edit-btn").click()
                page.wait_for_selector("#b4-row-modal:not(.hidden)", timeout=5000)
                self.assertTrue(page.locator("#b4-row-save").is_visible())
                page.click("#b4-row-close2")
                page.wait_for_timeout(200)

                # ── 4) 기사 풀 → B4 행 드래그 삽입 · ⋮⋮ 순서 이동 · ＋추가 버튼 · 접기/펴기 ──
                add_text = page.locator("#b4-docker .pickitem:not(.used) .pk-add").first.inner_text()
                self.assertIn("＋", add_text)
                unused = page.locator("#b4-docker .pickitem:not(.used)").first
                new_title = unused.locator(".t b").inner_text().strip()
                tb = page.locator("#b4-pages tr.b4-row").nth(1).bounding_box()
                ub = unused.bounding_box()
                self.drag_mouse(page, ub, tb["x"] + tb["width"] / 2, tb["y"] + 6)
                line = page.evaluate("""() => { const l = document.querySelector('#b4-drop-line');
                  return {show: l.classList.contains('show'), pos: l.dataset.pos}; }""")
                self.assertTrue(line["show"], "B4 시트에 파란 드롭 표시선이 보여야 한다")
                self.assertEqual(line["pos"], "1")
                page.mouse.up()
                page.wait_for_timeout(1000)
                self.assertEqual(page.locator("#b4-pages tr.b4-row").count(), 11)
                self.assertIn(new_title[:10], page.locator("#b4-pages tr.b4-row").nth(1).inner_text())

                # ⋮⋮ 손잡이로 행 순서 이동(4번째 행 → 맨 위)
                rows = page.locator("#b4-pages tr.b4-row")
                moved_title = rows.nth(3).locator(".b4-titletext").inner_text().strip()
                self.assertTrue(moved_title)
                hb = rows.nth(3).locator(".b4-handle").bounding_box()
                first = rows.nth(0).bounding_box()
                self.drag_mouse(page, hb, first["x"] + first["width"] / 2, first["y"] + 6, steps=14)
                self.assertTrue(page.locator("#b4-drop-line").evaluate("e => e.classList.contains('show')"))
                page.mouse.up()
                page.wait_for_timeout(1000)
                self.assertIn(moved_title[:12], page.locator("#b4-pages tr.b4-row").nth(0).locator(".b4-titletext").inner_text())

                # 기사 풀 접기/펴기
                w_before = page.evaluate("() => Math.round(document.querySelector('#b4-docker .picker').getBoundingClientRect().width)")
                page.click("#b4-pool-toggle")
                page.wait_for_timeout(350)
                w_collapsed = page.evaluate("() => Math.round(document.querySelector('#b4-docker .picker').getBoundingClientRect().width)")
                self.assertLess(w_collapsed, 70)
                self.assertLess(w_collapsed, w_before)
                page.click("#b4-pool-toggle")
                page.wait_for_timeout(350)
                w_after = page.evaluate("() => Math.round(document.querySelector('#b4-docker .picker').getBoundingClientRect().width)")
                self.assertGreater(w_after, 240)

                # ── 5) @media print — 깨끗한 B4 한 장 ──
                page.wait_for_timeout(2800)   # 토스트 사라짐
                page.emulate_media(media="print")
                page.wait_for_timeout(350)
                pr = page.evaluate("""() => {
                  const vis = s => { const e = document.querySelector(s); return !!(e && e.offsetParent !== null) || !!(e && e.getClientRects().length); };
                  const pageEl = document.querySelector('#b4-pages .page');
                  return { pool: vis('#b4-docker .picker'), bar: vis('.toolbar'), kpi: vis('#cue-summary'),
                    bt: vis('#bt-bar'), gut: vis('#b4-pages td.gut'), symbtn: vis('#b4-pages .b4-symbtn'),
                    editbtn: vis('#b4-pages .b4-edit-btn'), select: vis('#b4-pages .b4-status'),
                    pageW: Math.round(pageEl.getBoundingClientRect().width),
                    pageH: Math.round(pageEl.getBoundingClientRect().height),
                    cols: [...document.querySelectorAll('#b4-pages .page table.cs-table thead th')].filter(t => t.getClientRects().length).length };
                }""")
                for k in ("pool", "bar", "kpi", "bt", "gut", "symbtn", "editbtn", "select"):
                    self.assertFalse(pr[k], f"인쇄에서 {k} 가 보이면 안 된다")
                self.assertEqual(pr["cols"], 10, "인쇄 표는 NO~S 10칸")
                pdf_path = os.path.join(self.data, "b4_print.pdf")
                page.pdf(path=pdf_path, width="257mm", height="364mm", print_background=True)
                try:
                    import fitz
                    doc = fitz.open(pdf_path)
                    self.assertEqual(doc.page_count, 1, "B4 한 장으로 인쇄")
                    txt = doc[0].get_text()
                    self.assertIn("모닝와이드", txt)
                    self.assertIn("NO", txt)
                    self.assertNotIn("여기에 놓기", txt)
                    self.assertNotIn("빈 줄 — 클릭", txt)
                    pix = doc[0].get_pixmap(dpi=112)
                    pix.save(os.path.join(SHOTS, "an_b4_cuesheet_print.png"))
                    doc.close()
                except ImportError:
                    page.screenshot(path=os.path.join(SHOTS, "an_b4_cuesheet_print.png"), full_page=True)
                page.emulate_media(media="screen")
                page.wait_for_timeout(250)

                # ── 6) ▷ 프롬프터 클릭 → 같은 창에서 현재 큐시트로 즉시 전환 + 자동 실행 ──
                page.locator("#b4-pages tr.b4-row").nth(2).locator("td.no").click()
                page.wait_for_timeout(200)
                href = page.get_attribute("#cue-go-prompter", "href")
                self.assertIn("prompter.html", href)
                self.assertIn("autostart=1", href)
                self.assertIn("date=" + TODAY, href)
                page.click("#cue-go-prompter")
                page.wait_for_url("**/prompter.html**", timeout=10000)
                page.wait_for_selector("#script .item", timeout=15000)
                page.wait_for_timeout(900)
                ps = page.evaluate("""() => ({
                  n: document.querySelectorAll('#script .item').length,
                  focus: document.querySelectorAll('.item.start-focus').length,
                  playing: !!document.querySelector('#pplay.on'),
                  pback: (document.querySelector('#pback') || {}).href || '',
                  news: (document.querySelector('#pnews') || {}).textContent || '',
                  active: window.__activeIndex })""")
                self.assertGreaterEqual(ps["n"], 8)
                self.assertEqual(ps["focus"], 1, "선택한 행이 시작 위치로 표시")
                self.assertTrue(ps["playing"], "autostart=1 — 자동 스크롤이 바로 실행")
                self.assertIn("view=cuesheet", ps["pback"])
                self.assertIn("date=" + TODAY, ps["pback"])
                self.assertIn("모닝와이드", ps["news"])
                page.screenshot(path=os.path.join(SHOTS, "an_b4_prompter_direct.png"))
                # '← 큐시트로' → 보던 큐시트(같은 날짜·뉴스)로 복귀
                page.click("#pback")
                page.wait_for_selector("#app:visible", timeout=15000)
                page.wait_for_timeout(700)
                back = page.evaluate("""() => ({ view: document.querySelector('#view-cuesheet').classList.contains('hidden') ? '' : 'cuesheet',
                  date: document.querySelector('#cue-date').value,
                  mode: localStorage.getItem('nd.cue.mode') })""")
                self.assertEqual(back["view"], "cuesheet")
                self.assertEqual(back["date"], TODAY)
                self.assertEqual(back["mode"], "b4")
                page.wait_for_selector("#b4-pages .page", timeout=10000)

                self.assertEqual(errors, [])
            finally:
                ctx.close()
                browser.close()

    def test_02_anchor_role_prompter_emphasis(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.goto(self.base + "/", wait_until="networkidle")
                page.wait_for_timeout(400)
                page.fill("#login-name", "앵커테스트")
                page.fill("#login-pin", "4444")
                page.click('#login-reporter button[type="submit"]')
                page.wait_for_selector("#app:visible", timeout=15000)
                page.wait_for_timeout(600)
                st = page.evaluate("""() => {
                  const b = document.querySelector('#cue-go-prompter'); const r = b.getBoundingClientRect(); const c = getComputedStyle(b);
                  return { role: document.body.classList.contains('role-anchor'), h: Math.round(r.height), fs: parseFloat(c.fontSize),
                    order: c.order, after: getComputedStyle(b, '::after').content,
                    viewerVisible: !!document.querySelector('#cue-viewer') };
                }""")
                self.assertTrue(st["role"], "앵커 역할이면 body.role-anchor")
                self.assertGreaterEqual(st["h"], 50)
                self.assertGreaterEqual(st["fs"], 17)
                self.assertEqual(st["order"], "-1")
                # 아나운서는 큐시트 보기만 — 편집 도구는 잠겨 있다(B4 편집 토글은 보이되 저장 불가)
                self.assertTrue(page.locator("#cue-go-prompter").is_visible())
                self.assertEqual(errors, [])
            finally:
                ctx.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
