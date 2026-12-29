# -*- coding: utf-8 -*-
"""v2.2.2 — 이중클릭 수정 · 상단 4줄 압축 · 3단 레이아웃 폭 조절/숨김 · 태블릿 뷰어 개편 회귀 테스트.

  · 인쇄지 편집(B4)·기본 편집: 단일 클릭 = 행 선택만, 더블클릭 = 수정 창(빈 칸 행은 기사 선택 창)
  · 속성 패널은 행 우클릭 → '속성 패널 열기' 로 연다
  · 3단 레이아웃: 경계선 드래그 폭 조절 + 핸들 더블클릭 초기화 + 기사 풀/미리보기 숨김 토글 + localStorage 유지
  · 상단 압축(4줄) · 버튼형 내비 · 큰 뉴스 탭 · 슬림 상태바 · 기사 화면 중앙 큰 [+ 새 기사 작성]
  · 태블릿 뷰어: 뉴스 타이틀·열 제목 고정 + 세로 스크롤 + 큐시트 전체 폭
  · 1366·1920·2560 라이트/다크 가로 넘침 0 · 왼쪽 잘림 0

  LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_v222_dblclick_edit.py -q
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "desktop"))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
ADMIN_PW = "admin1234"

import store as store_mod   # noqa: E402
import server as server_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}


def read_doc(name: str) -> str:
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base: str):
        self.base = base

    def call(self, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?=&:%,."),
                                     data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}


def start_server():
    data = tempfile.mkdtemp(prefix="nd_v222_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    api = Api(base)
    for _ in range(100):
        try:
            if api.call("/api/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.15)
    else:
        raise RuntimeError("서버가 뜨지 않았습니다.")
    return proc, data, port, base, api


# ═══════════════════════════════════════════════════════════════════
# 1) 정적 검사
# ═══════════════════════════════════════════════════════════════════
class StaticV222Test(unittest.TestCase):
    def test_01_frontend_markup_and_hooks(self):
        idx = read_doc("index.html")
        for needle in ('id="cue-topline"', 'id="cue-statusbar"', 'id="cue-news-tabs"',
                       'id="cue-rs-left"', 'id="cue-rs-right"', 'data-resizer="left"', 'data-resizer="right"',
                       'id="cue-hide-left"', 'id="cue-hide-right"', 'id="cue-actionbar"',
                       'id="cue-go-prompter"', 'id="cue-go-viewer"', 'id="new-article"', '새 기사 작성'):
            self.assertIn(needle, idx, needle)
        # 액션 바는 docker 보다 위, 뉴스 탭은 날짜 툴바 안(한 줄)
        self.assertLess(idx.index('id="cue-topline"'), idx.index('id="cue-news-tabs"'))
        self.assertLess(idx.index('id="cue-news-tabs"'), idx.index('id="cue-statusbar"'))
        self.assertLess(idx.index('id="cue-statusbar"'), idx.index('id="cue-actionbar"'))
        self.assertLess(idx.index('id="cue-actionbar"'), idx.index('class="docker"'))
        top = idx[idx.index('id="cue-topline"'):idx.index('id="cue-statusbar"')]
        for needle in ('id="cue-date"', 'id="cue-mode-toggle"', 'id="cue-news-tabs"',
                       'id="cue-undo-btn"', 'id="cue-breaking-open"', 'id="cue-tts"', 'id="cue-more"'):
            self.assertIn(needle, top, needle)
        # 더블클릭 안내 문구
        self.assertIn("행 더블클릭으로 수정", idx)

        app = read_doc("app.js")
        for needle in ("function selectB4RowOnly", "function applyCueLayout", "function bindCueLayout",
                       "nd.cue.layout.v1", "CUE_LAYOUT_LIMITS", "cueDefaultColWidth",
                       "속성 패널 열기", "selectB4RowOnly(itemId)", "openB4RowModal(itemId)",
                       "view-cuesheet-active"):
            if needle == "selection only":
                continue
            self.assertIn(needle, app, needle)
        self.assertIn("더블클릭해서 기사 선택", app)
        # v2.2.2 — 단일 클릭으로 기사 선택 팝업/속성 패널을 자동으로 열지 않는다(호출 자리가 사라짐)
        self.assertNotIn("if (isDesk() && !(S.cue.locked || S.cue.status === 'confirmed')) openArticlePicker(row.dataset.item, 'replace');", app)
        self.assertNotIn("if (!S.cueB4Sel || S.cueB4Sel.itemId !== tr.dataset.item) openB4Panel(tr.dataset.item);", app)

        st = open(os.path.join(ROOT, "desktop", "store.py"), encoding="utf-8").read()
        self.assertIn('PLACEHOLDER_NOTE = "더블클릭해서 기사 선택"', st)

        css = read_doc("styles_v2.css")
        for needle in (".docker-resizer", ".docker.hide-left", ".docker.hide-right",
                       ".cue-statusbar", ".cue-topline", ".article-new-btn",
                       "nd.cue.layout", "main { flex: 1; max-width: none", "max-width: none; padding: 8px 10px",
                       ".mainnav button {", "overflow-x: clip"):
            if needle == "nd.cue.layout":
                continue
            self.assertIn(needle, css, needle)
        # 인쇄에서 리사이저·토글 숨김, B4 인쇄지 용지 여백은 그대로
        self.assertIn(".docker-resizer, #cue-hide-left, #cue-hide-right", css)

    def test_02_version_and_docs(self):
        srv = open(os.path.join(ROOT, "desktop", "server.py"), encoding="utf-8").read()
        self.assertIn('VERSION = "2.2.2"', srv)
        self.assertEqual(server_mod.VERSION, "2.2.2")
        idx = read_doc("index.html")
        for asset in ("styles_v2.css", "print.css", "print_v2.css", "sync.js", "app.js"):
            self.assertIn(f"{asset}?v=2.2.2", idx, asset)
        for doc in ("prompter.html", "viewer.html", "print.html"):
            self.assertIn("?v=2.2.2", read_doc(doc), doc)
        app = read_doc("app.js"); sync = read_doc("sync.js")
        self.assertIn("'2.2.2'", app)
        self.assertIn("'2.2.2'", sync)
        gradle = open(os.path.join(ROOT, "android", "app", "build.gradle.kts"), encoding="utf-8").read()
        self.assertIn('?: "2.2.2"', gradle)
        self.assertIn('?: "22"', gradle)
        apk = open(os.path.join(ROOT, "android", "build_apk.py"), encoding="utf-8").read()
        self.assertIn('default="2.2.2"', apk)
        self.assertIn('default="22"', apk)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        self.assertIn("v2.2.2 새 기능", readme)
        self.assertIn("--version 2.2.2", readme)

    def test_03_pii_literals_zero(self):
        # 코드포인트로 조합 — 이 파일 자체에도 개인정보 리터럴을 남기지 않는다
        phone = "".join(chr(c) for c in (0x33, 0x38, 0x39, 0x37)) + "-" + "".join(chr(c) for c in (0x34, 0x33, 0x31, 0x34))
        email = "".join(chr(c) for c in (106, 117, 55, 56, 121, 111, 117, 110, 103, 64, 110, 97, 118,
                                         101, 114, 46, 99, 111, 109))
        names = [phone, email]
        targets = []
        for base, _, files in os.walk(ROOT):
            if any(seg in base for seg in (".git", "node_modules", "__pycache__", "android/app/build", "android/.gradle", "dist", "build")):
                continue
            for f in files:
                if f.endswith((".py", ".js", ".css", ".html", ".md", ".json", ".kts")):
                    targets.append(os.path.join(base, f))
        hits = []
        for path in targets:
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            for n in names:
                if n in text:
                    hits.append((os.path.relpath(path, ROOT), n[:4] + "…"))
        self.assertEqual(hits, [], f"공개 저장소에 개인정보 리터럴이 남아 있습니다: {hits}")


# ═══════════════════════════════════════════════════════════════════
# 2) Playwright E2E
# ═══════════════════════════════════════════════════════════════════
class BrowserV222Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.data, cls.port, cls.base, cls.api = start_server()
        cls.api.call("/api/setup", "POST", {"password": ADMIN_PW})
        cls.adm = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": ADMIN_PW})[1]["token"]
        cls.arts = []
        for i in range(5):
            st, a = cls.api.call("/api/articles", "POST", {
                "title": f"v222 시험 기사 {i + 1} — 더블클릭 수정 점검용 제목",
                "body": f"본문 {i + 1} " * 20, "anchor": f"앵커 {i + 1}", "author": "김기자",
                "type": "리포트", "duration_sec": 70 + i, "status": "approved"}, cls.adm)
            art = (a or {}).get("article") or a
            if art.get("status") != "approved":
                art = cls.api.call(f"/api/articles/{art['id']}/review", "POST", {"decision": "approve"}, cls.adm)[1]["article"]
            cls.arts.append(art)
        # 오늘 뉴스1: 기사 3건 + 빈 칸(placeholder) 1건
        cls.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {"target_sec": 1500, "items": [
            {"id": "it_v1", "article_id": cls.arts[0]["id"], "status": "대기"},
            {"id": "it_v2", "article_id": cls.arts[1]["id"], "status": "대기"},
            {"id": "it_v3", "article_id": cls.arts[2]["id"], "status": "ON AIR"},
            {"id": "it_ph", "article_id": "", "title": "리포트 빈칸", "type": "기타", "custom": True,
             "placeholder": True, "note": store_mod.PLACEHOLDER_NOTE, "duration_sec": 0},
        ] + [{"id": f"it_x{i}", "article_id": cls.arts[i % len(cls.arts)]["id"], "status": "대기"}
             for i in range(8)]}, cls.adm)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def login_admin(self, page):
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_timeout(250)
        if page.locator('#login-mode button[data-mode="admin"]').is_visible():
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", ADMIN_PW)
            page.click('#login-admin button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)
        page.wait_for_timeout(400)

    def open_cuesheet(self, page):
        page.click('#mainnav button[data-view="cuesheet"]')
        page.wait_for_selector("#rundown-list .ritem", timeout=12000)
        page.wait_for_timeout(500)

    def test_01_dblclick_b4_and_basic(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.error: {m.text}")
                    if (m.type == "error" and "Failed to load resource" not in m.text) else None)
            try:
                self.login_admin(page)
                self.open_cuesheet(page)

                # ── 상단 4줄 압축 ──
                geo = page.evaluate("""() => {
                  const r = s => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect();
                    return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)}; };
                  const cs = s => { const e = document.querySelector(s); return e ? getComputedStyle(e) : null; };
                  const newsBtn = document.querySelector('#cue-news-tabs button');
                  const nbcs = newsBtn ? getComputedStyle(newsBtn) : null;
                  const navBtn = document.querySelector('#mainnav button[data-view="cuesheet"]');
                  const nvcs = navBtn ? getComputedStyle(navBtn) : null;
                  return { top: r('#cue-topline'), status: r('#cue-statusbar'), act: r('#cue-actionbar'),
                    dock: r('.docker'), firstRow: r('#rundown-list .ritem'),
                    newsH: newsBtn ? Math.round(newsBtn.getBoundingClientRect().height) : 0,
                    newsFs: nbcs ? parseFloat(nbcs.fontSize) : 0, newsBg: nbcs ? nbcs.backgroundColor : '',
                    navH: navBtn ? Math.round(navBtn.getBoundingClientRect().height) : 0,
                    navFs: nvcs ? parseFloat(nvcs.fontSize) : 0, navBg: nvcs ? nvcs.backgroundColor : '',
                    navRadius: nvcs ? nvcs.borderRadius : '',
                    navPrompter: getComputedStyle(document.querySelector('#nav-prompter')).display,
                    sumHs: [...document.querySelectorAll('#cue-summary .sum')].map(e => Math.round(e.getBoundingClientRect().height)),
                    btText: (document.querySelector('#bt-bar') || {}).innerText || '',
                    sw: document.documentElement.scrollWidth, iw: innerWidth };
                }""")
                self.assertLessEqual(geo["sw"], geo["iw"] + 1)
                # 뉴스 탭: 큰 버튼(40px 이상 · 15px 이상 · 선택 탭 파란 채움)
                self.assertGreaterEqual(geo["newsH"], 40, geo)
                self.assertGreaterEqual(geo["newsFs"], 15, geo)
                self.assertNotEqual(geo["newsBg"], "rgba(0, 0, 0, 0)", geo)
                # 메인 내비: 버튼형(높이 36~40 · 14.5px 이상 · 둥근 모서리 · 활성 파란 채움)
                self.assertGreaterEqual(geo["navH"], 36, geo)
                self.assertGreaterEqual(geo["navFs"], 14.5, geo)
                self.assertGreaterEqual(float(geo["navRadius"].split("px")[0]), 6, geo)
                self.assertIn("rgb(29, 78, 216)", geo["navBg"], geo)
                # 큐시트 화면에서 내비의 중복 프롬프터·태블릿 뷰어는 숨김(액션 바에만)
                self.assertEqual(geo["navPrompter"], "none")
                self.assertTrue(page.locator("#cue-go-prompter").is_visible())
                # 슬림 상태바(요약 칩 높이 ≤ 36), BACK-TIMING 간격 버그 없음
                self.assertEqual(len(geo["sumHs"]), 9)
                self.assertLessEqual(max(geo["sumHs"]), 36, geo["sumHs"])
                # 상태바는 1920에서 한 줄(≤ 56px)로 슬림하게
                self.assertLessEqual(geo["status"]["h"], 56, geo["status"])
                self.assertNotRegex(geo["btText"], r"\d{2}:\d{2}:\d{2}\s*누적")
                self.assertIn("현재", geo["btText"])
                # 상단 압축: 첫 행이 화면 위쪽(≤ 560px)에서 시작한다
                self.assertLessEqual(geo["firstRow"]["y"], 560, geo["firstRow"])
                # 기본 편집: 단일 클릭 = 선택만(기사 선택 창·수정 창 안 열림) → 오른쪽 미리보기 갱신
                page.locator("#rundown-list .ritem").nth(1).locator(".rtitle").click()
                page.wait_for_timeout(400)
                st = page.evaluate("""() => ({ picker: !document.querySelector('#article-picker').classList.contains('hidden'),
                  modal: !document.querySelector('#b4-row-modal').classList.contains('hidden'),
                  sel: document.querySelectorAll('#rundown-list .ritem.sel').length,
                  side: (document.querySelector('#cue-preview-body') || {}).innerText || '' })""")
                self.assertFalse(st["picker"], "기본 편집 단일 클릭 — 기사 선택 창이 자동으로 열리면 안 된다")
                self.assertFalse(st["modal"], "기본 편집 단일 클릭 — 수정 창이 열리면 안 된다")
                self.assertEqual(st["sel"], 1)
                self.assertIn("v222 시험 기사 2", st["side"])
                # 기본 편집: 더블클릭 → 행 수정 창
                page.locator("#rundown-list .ritem").nth(1).locator(".rtitle").dblclick()
                page.wait_for_selector("#b4-row-modal:not(.hidden)", timeout=5000)
                self.assertIn("No.02", page.inner_text("#b4-row-title"))
                page.click("#b4-row-close2")
                page.wait_for_timeout(200)
                # 기본 편집: 빈 칸(placeholder) 행 더블클릭 → 기사 선택 창
                page.locator("#rundown-list .ritem.placeholder").first.locator(".rtitle").dblclick()
                page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
                page.click("#ap-close")
                page.wait_for_selector("#article-picker.hidden", state="attached")
                page.wait_for_timeout(200)

                # ── B4 인쇄지 편집: 단일 클릭 = 선택만 / 더블클릭 = 수정 창 ──
                page.click('#cue-mode-toggle button[data-cue-mode="b4"]')
                page.wait_for_selector("#b4-pages .page", timeout=10000)
                page.wait_for_timeout(600)
                row = page.locator("#b4-pages tr.b4-row").nth(1)
                row.locator("td.title").click()
                page.wait_for_timeout(350)
                b4 = page.evaluate("""() => ({ panel: !!document.querySelector('#b4-side-body .b4s-item'),
                  modal: !document.querySelector('#b4-row-modal').classList.contains('hidden'),
                  picker: !document.querySelector('#article-picker').classList.contains('hidden'),
                  sel: document.querySelectorAll('#b4-pages tr.b4-row.sel').length })""")
                self.assertFalse(b4["panel"], "B4 단일 클릭으로 속성 패널이 열리면 안 된다")
                self.assertFalse(b4["modal"], "B4 단일 클릭으로 수정 창이 열리면 안 된다")
                self.assertFalse(b4["picker"])
                self.assertEqual(b4["sel"], 1)
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_single_click.png"))
                # 더블클릭 → 행 수정 창
                row.locator("td.title").dblclick()
                page.wait_for_selector("#b4-row-modal:not(.hidden)", timeout=5000)
                self.assertIn("No.02", page.inner_text("#b4-row-title"))
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_dblclick_modal.png"))
                page.click("#b4-row-close2")
                page.wait_for_timeout(250)
                # 빈 칸(placeholder) 행 더블클릭 → 기사 선택 창
                prow = page.locator("#b4-pages tr.b4-row").nth(3)
                prow.locator("td.title").dblclick()
                page.wait_for_selector("#article-picker:not(.hidden)", timeout=6000)
                page.click("#ap-close")
                page.wait_for_selector("#article-picker.hidden", state="attached")
                page.wait_for_timeout(250)
                # 인라인(소요 시간) 셀 단일 클릭 → 속성 패널 없이 인라인 편집만
                dur = page.locator("#b4-pages tr.b4-row").nth(0).locator('[data-b4-edit="dur"]')
                dur.click()
                page.wait_for_timeout(250)
                self.assertFalse(page.locator("#b4-side-body .b4s-item").is_visible())
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
                # 우클릭 → 속성 패널 열기
                bb = row.locator("td.vid").bounding_box()
                page.mouse.click(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2, button="right")
                page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
                self.assertIn("속성 패널 열기", page.inner_text("#nd-ctx-menu"))
                page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="속성 패널 열기").first.click()
                page.wait_for_timeout(400)
                self.assertTrue(page.locator("#b4-side-body .b4s-item").is_visible())
                self.assertIn("02", page.locator("#b4-side-body .b4s-no").inner_text())
                # 다크 모드 1920 전체 화면 — 상단부터 B4 큐시트 행까지(사용자 실제 환경)
                page.click("#b4-side-body [data-b4s='clear']")
                page.wait_for_timeout(300)
                page.click('#theme-seg button[data-theme-set="dark"]')
                page.wait_for_timeout(500)
                page.evaluate("() => window.scrollTo(0, 0)")
                page.wait_for_timeout(250)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_dark_b4_1920.png"))
                page.click('#theme-seg button[data-theme-set="light"]')
                page.wait_for_timeout(200)
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()

    def test_02_layout_resizer_toggle_and_overflow(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            try:
                self.login_admin(page)
                self.open_cuesheet(page)
                data = lambda: page.evaluate("""() => ({
                  left: Math.round(document.querySelector('#cue-pool').getBoundingClientRect().width),
                  center: Math.round(document.querySelector('.rundown').getBoundingClientRect().width),
                  right: (document.querySelector('#cue-side').offsetParent ? Math.round(document.querySelector('#cue-side').getBoundingClientRect().width) : 0),
                  cols: getComputedStyle(document.querySelector('.docker')).gridTemplateColumns,
                  ls: localStorage.getItem('nd.cue.layout.v1'),
                  sw: document.documentElement.scrollWidth, iw: innerWidth })""")
                w0 = data()
                self.assertGreater(w0["left"], 220)
                self.assertGreater(w0["right"], 240)
                # ① 미리보기 숨김 → 가운데 확장 + 저장
                page.click("#cue-hide-right")
                page.wait_for_timeout(350)
                w1 = data()
                self.assertEqual(w1["right"], 0)
                self.assertGreater(w1["center"], w0["center"] + 200)
                self.assertIn('"hideRight":true', w1["ls"])
                self.assertEqual(page.inner_text("#cue-hide-right"), "미리보기 표시")
                page.wait_for_timeout(250)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_layout_wide.png"))
                # ② 새로고침 후에도 숨김 유지
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#app:visible", timeout=15000)
                self.open_cuesheet(page)
                w2 = data()
                self.assertEqual(w2["right"], 0)
                self.assertIn('"hideRight":true', w2["ls"])
                # 다시 표시
                page.click("#cue-hide-right")
                page.wait_for_timeout(300)
                self.assertGreater(data()["right"], 240)
                # 기사 풀 숨김
                page.click("#cue-hide-left")
                page.wait_for_timeout(300)
                w3 = data()
                self.assertEqual(w3["left"], 0)
                self.assertGreater(w3["center"], w0["center"] + 150)
                page.click("#cue-hide-left")
                page.wait_for_timeout(300)
                # ③ 경계선 드래그 → 왼쪽 폭 조절 + localStorage + grid-template-columns 갱신
                hb = page.locator("#cue-rs-left").bounding_box()
                self.assertGreater(hb["height"], 100, "리사이저 핸들이 패널 높이만큼 길어야 잡기 쉽다")
                page.mouse.move(hb["x"] + hb["width"] / 2, hb["y"] + 120)
                page.mouse.down()
                page.mouse.move(hb["x"] + hb["width"] / 2 + 90, hb["y"] + 120, steps=10)
                page.mouse.up()
                page.wait_for_timeout(300)
                w4 = data()
                self.assertGreater(w4["left"], w0["left"] + 60, (w0, w4))
                self.assertTrue(w4["cols"].startswith(str(w4["left"]) + "px"), w4["cols"])
                self.assertIn(f'"leftW":{w4["left"]}', w4["ls"])
                # 오른쪽 핸들 드래그 → 오른쪽 폭 조절
                hb2 = page.locator("#cue-rs-right").bounding_box()
                page.mouse.move(hb2["x"] + hb2["width"] / 2, hb2["y"] + 120)
                page.mouse.down()
                page.mouse.move(hb2["x"] + hb2["width"] / 2 - 70, hb2["y"] + 120, steps=10)
                page.mouse.up()
                page.wait_for_timeout(300)
                w5 = data()
                self.assertGreater(w5["right"], w0["right"] + 50, (w0, w5))
                self.assertIn(f'"rightW":{w5["right"]}', w5["ls"])
                # 핸들 더블클릭 → 기본값 초기화
                page.locator("#cue-rs-left").dblclick()
                page.wait_for_timeout(300)
                w6 = data()
                self.assertEqual(w6["left"], w0["left"])
                self.assertIn('"leftW":null', w6["ls"])
                # 남은 설정을 초기화해 다음 검사에 영향 없게
                page.evaluate("() => localStorage.removeItem('nd.cue.layout.v1')")
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#app:visible", timeout=15000)
                self.open_cuesheet(page)

                # ④ 라이트/다크 × 1366·1920·2560 — 가로 넘침 0 · 왼쪽 잘림 0px
                for theme in ("light", "dark"):
                    page.click(f'#theme-seg button[data-theme-set="{theme}"]')
                    page.wait_for_timeout(250)
                    for w, h in ((1366, 768), (1920, 1080), (2560, 1440)):
                        page.set_viewport_size({"width": w, "height": h})
                        page.wait_for_timeout(400)
                        m = page.evaluate("""() => {
                          const els = [...document.querySelectorAll('#mainnav button, #cue-topline > *, #cue-actionbar .cue-main-btn, #cue-summary .sum, #cue-news-tabs button')].filter(e => e.offsetParent);
                          const minL = els.length ? Math.min(...els.map(e => e.getBoundingClientRect().left)) : 0;
                          const maxR = els.length ? Math.max(...els.map(e => e.getBoundingClientRect().right)) : 0;
                          return { sw: document.documentElement.scrollWidth, iw: innerWidth, minL: Math.round(minL), maxR: Math.round(maxR) };
                        }""")
                        self.assertLessEqual(m["sw"], m["iw"] + 1, f"{theme} {w}: 가로 넘침")
                        self.assertGreaterEqual(m["minL"], 0, f"{theme} {w}: 왼쪽 잘림 {m}")
                        self.assertLessEqual(m["maxR"], m["iw"] + 1, f"{theme} {w}: 오른쪽 넘침 {m}")
                    page.set_viewport_size({"width": 1920, "height": 1080})
                    page.wait_for_timeout(300)

                # ⑤ 다크 모드 1920 전체 화면 — 상단부터 큐시트 1번 행까지(압축 전/후 비교용)
                page.click('#theme-seg button[data-theme-set="dark"]')
                page.wait_for_timeout(300)
                page.evaluate("() => window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_dark_1920.png"))
                page.click('#theme-seg button[data-theme-set="light"]')
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()

    def test_03_articles_toolbar_and_tablet_viewer(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            try:
                self.login_admin(page)
                # 기사 화면: [+ 새 기사 작성] 이 검색과 보조 도구 사이 중앙에 크게
                page.wait_for_selector("#article-list .acard", timeout=12000)
                page.wait_for_timeout(400)
                g = page.evaluate("""() => {
                  const b = document.querySelector('#new-article'); const r = b.getBoundingClientRect(); const cs = getComputedStyle(b);
                  const s = document.querySelector('#view-articles .toolbar .search').getBoundingClientRect();
                  const t = document.querySelector('#view-articles .art-tools').getBoundingClientRect();
                  return { h: Math.round(r.height), fs: parseFloat(cs.fontSize), cx: Math.round(r.x + r.width / 2), iw: innerWidth,
                    text: b.innerText.trim(), between: (r.x >= s.right - 2 && r.right <= t.x + 2),
                    sw: document.documentElement.scrollWidth, iw2: innerWidth,
                    navPrompter: getComputedStyle(document.querySelector('#nav-prompter')).display };
                }""")
                self.assertGreaterEqual(g["h"], 42, g)
                self.assertGreaterEqual(g["fs"], 15, g)
                self.assertIn("새 기사 작성", g["text"])
                self.assertTrue(g["between"], g)
                self.assertLessEqual(abs(g["cx"] - g["iw"] / 2), g["iw"] * 0.12, f"새 기사 버튼이 중앙에 가까워야: {g}")
                self.assertNotEqual(g["navPrompter"], "none", "기사 화면에서는 내비 프롬프터 버튼이 보인다")
                # 상태 필터 탭도 버튼형(높이 36+ · 14px+)
                cb = page.evaluate("""() => { const e = document.querySelector('#status-chips .chipbtn'); const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
                  return { h: Math.round(r.height), fs: parseFloat(cs.fontSize) }; }""")
                self.assertGreaterEqual(cb["h"], 36, cb)
                self.assertGreaterEqual(cb["fs"], 14, cb)
                page.click('#theme-seg button[data-theme-set="dark"]')
                page.wait_for_timeout(400)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_articles_dark.png"))
                page.click('#theme-seg button[data-theme-set="light"]')
                page.wait_for_timeout(200)

                # 태블릿 뷰어 — 1024×768: 뉴스 타이틀 고정 + 열 제목 고정 + 세로 스크롤 + 꽉 찬 폭
                page.set_viewport_size({"width": 1024, "height": 768})
                page.goto(f"{self.base}/viewer?date={TODAY}&news=news1", wait_until="networkidle")
                page.wait_for_selector("#v-list .vrow", timeout=15000)
                page.wait_for_timeout(600)
                v0 = page.evaluate("""() => {
                  const tb = document.querySelector('#v-titlebar').getBoundingClientRect();
                  const lh = document.querySelector('.lhead').getBoundingClientRect();
                  const sc = document.querySelector('#v-scroll'); const r = sc.getBoundingClientRect();
                  const side = document.querySelector('#v-side');
                  return { title: document.querySelector('#v-news-title').textContent,
                    tbTop: Math.round(tb.top), tbH: Math.round(tb.height), lhTop: Math.round(lh.top), lhH: Math.round(lh.height),
                    scW: Math.round(r.width), iw: innerWidth, scH: Math.round(r.height), sh: sc.scrollHeight, ch: sc.clientHeight,
                    sideVis: !!(side && side.offsetParent), headFixed: getComputedStyle(document.querySelector('.lhead')).position,
                    titlePos: getComputedStyle(document.querySelector('#v-titlebar')).position,
                    sw: document.documentElement.scrollWidth };
                }""")
                self.assertIn("모닝와이드", v0["title"])
                self.assertEqual(v0["titlePos"], "sticky")
                self.assertEqual(v0["headFixed"], "sticky")
                self.assertFalse(v0["sideVis"], "뷰어 오른쪽 패널은 숨겨 큐시트가 화면을 꽉 채운다")
                self.assertGreaterEqual(v0["scW"], v0["iw"] - 20, v0)
                self.assertLessEqual(v0["sw"], v0["iw"] + 1, v0)
                # 스크롤: 내용만 움직이고 뉴스 타이틀 줄·열 제목은 화면에 그대로 남는다
                page.evaluate("() => { const s = document.querySelector('#v-scroll'); s.scrollTop = 220; }")
                page.wait_for_timeout(400)
                v1 = page.evaluate("""() => {
                  const tb = document.querySelector('#v-titlebar').getBoundingClientRect();
                  const lh = document.querySelector('.lhead').getBoundingClientRect();
                  const r = document.querySelector('#v-scroll').getBoundingClientRect();
                  const st = document.querySelector('#v-scroll').scrollTop;
                  return { tbTop: Math.round(tb.top), lhTop: Math.round(lh.top), lhBottom: Math.round(lh.bottom), scTop: Math.round(r.top), st };
                }""")
                self.assertGreater(v1["st"], 100, v1)
                self.assertLessEqual(abs(v1["tbTop"] - v0["tbTop"]), 1, "뉴스 타이틀 줄은 스크롤해도 고정")
                self.assertLessEqual(abs(v1["lhTop"] - v1["scTop"]), 2, "열 제목은 스크롤 영역 상단에 고정")
                self.assertGreater(v1["lhTop"], 0)
                page.screenshot(path=os.path.join(SHOTS, "an_v222_tablet_viewer.png"))
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
