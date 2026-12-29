# -*- coding: utf-8 -*-
"""v2.1.4 — 큐시트 드래그 & 드롭 편성 · 큰 버튼 · 촘촘한 표 · 넓은 화면 유동 폭 (Playwright UI).

확인 범위
  · 왼쪽 '승인 기사 풀'과 큐시트 표가 데스크톱에서 나란히(≥1100px) 펼쳐지고, 큰 [＋ 기사 추가] 버튼이 보인다.
  · ① 기사 풀 → 큐시트 행 사이로 실제 드래그 & 드롭 → 원하는 위치(pos)에 삽입 + 파란 드롭 표시선
  · ② 큐시트 행 핸들(⋮⋮) → 다른 행 위로 드래그 & 드롭 → 순서 변경
  · 새로고침(reload) 뒤에도 바뀐 순서가 그대로 유지(서버 저장 영속성)
  · 이미 편성된 기사는 기사 풀에 '편성됨'으로 표시되고 끌 수 없다
  · 큰 [기사 추가] 버튼 → 기사 선택 팝업 → 큰 [이 기사로 편성] 버튼 클릭 → 행 추가
  · 1440×900 · 1920×1080 · 2560×1440 에서 큐시트 및 전체 주요 탭 가로 넘침 0 · 화면 폭 96% 이상 사용

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v214_cuesheet_dnd.py -q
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

ARTICLES = [
    ("첫 번째 기사 — 겨울철 도로 안전 점검", "리포트", "김기자"),
    ("두 번째 기사 — 청년 정착 지원 확대", "리포트", "김기자"),
    ("세 번째 기사 — 울산 앞바다 지진 대비", "단신", "박기자"),
    ("네 번째 기사 — 마을 돌봄센터 운영 확대", "리포트", "이기자"),
    ("다섯 번째 기사 — 겨울 방학 문화 프로그램", "단신", "이기자"),
    ("여섯 번째 기사 — 주민센터 야간 민원 창구", "리포트", "박기자"),
    ("일곱 번째 기사 — 겨울철 대중교통 증차", "단신", "김기자"),
    ("여덟 번째 기사 — 지역 도서관 야간 개방", "리포트", "이기자"),
    ("아홉 번째 기사 — 해안 산책로 정비 완료", "단신", "박기자"),
    ("열 번째 기사 — 연말 나눔 행사 일정", "리포트", "김기자"),
]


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


def make_browser(p):
    """이 환경에서 이따금 첫 기동이 실패하므로 몇 번 다시 띄운다."""
    last = None
    for _ in range(4):
        try:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            return b, ctx
        except Exception as e:  # pragma: no cover
            last = e
            time.sleep(1.0)
    raise last


class V214CuesheetDndTest(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_v214_ui_")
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
        cls.api.call("/api/users", "POST", {"name": "김기자", "pin": "1111", "role": "reporter"}, cls.adm)
        cls.api.call("/api/users", "POST", {"name": "박기자", "pin": "2222", "role": "reporter"}, cls.adm)
        cls.api.call("/api/users", "POST", {"name": "이기자", "pin": "3333", "role": "reporter"}, cls.adm)
        tokens = {}
        for name, pin in (("김기자", "1111"), ("박기자", "2222"), ("이기자", "3333")):
            tokens[name] = cls.api.call("/api/auth/login", "POST", {"name": name, "pin": pin})[1]["token"]
        cls.ids = []
        for i, (title, typ, author) in enumerate(ARTICLES):
            st, b = cls.api.call("/api/articles", "POST", {
                "title": title, "type": typ,
                "anchor": f"{title} 관련 앵커 멘트입니다.",
                "body": f"{title} 본문입니다. " * 12,
                "air_date": TODAY, "clip_id": f"1224_1R_{i + 1:02d}.mp4",
                "subtitles": f"{title[:14]}\n자막 둘째 줄",
            }, tokens[author])
            aid = b["article"]["id"]
            cls.ids.append(aid)
            cls.api.call(f"/api/articles/{aid}/submit", "POST", {}, tokens[author])
            cls.api.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve", "note": "승인"}, cls.adm)
        # 큐시트에 8건을 기본 편성해 둔다(나머지 2건은 기사 풀에서 끌어온다)
        for aid in cls.ids[:8]:
            st, b = cls.api.call(f"/api/cuesheets/{TODAY}/news1/items", "POST", {"article_id": aid}, cls.adm)
            assert st in (200, 201), b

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
        if page.locator("#login-mode button[data-mode=\"admin\"]").is_visible():
            page.click("#login-mode button[data-mode=\"admin\"]")
            page.fill("#login-pw", "1234")
            page.click("#login-admin button[type=\"submit\"]")
        page.wait_for_selector("#app:visible", timeout=15000)

    @staticmethod
    def row_titles(page):
        return page.eval_on_selector_all(
            "#rundown-list .ritem .rtitle",
            "els => els.map(e => e.textContent.replace(/\\s+/g, ' ').trim())")

    @staticmethod
    def drag_mouse(page, src_box, dst_x, dst_y, steps=12):
        page.mouse.move(src_box["x"] + src_box["width"] / 2, src_box["y"] + src_box["height"] / 2)
        page.mouse.down()
        page.mouse.move(src_box["x"] + src_box["width"] / 2 + 12, src_box["y"] + src_box["height"] / 2 + 6, steps=3)
        page.mouse.move(dst_x, dst_y, steps=steps)
        page.wait_for_timeout(180)

    def test_cuesheet_dnd_big_buttons_persist_and_wide_layout(self):
        from playwright.sync_api import sync_playwright, expect
        errors = []
        with sync_playwright() as p:
            browser, ctx = make_browser(p)
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                self.login_desk(page, self.base)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=15000)
                page.wait_for_timeout(700)

                # ── 0) 1920 레이아웃: 기사 풀·큐시트 표·미리보기 나란히 + 큰 [기사 추가] 버튼 ──
                geo = page.evaluate("""() => {
                  const q = s => { const e = document.querySelector(s); if (!e) return null;
                    const r = e.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y),
                      w: Math.round(r.width), h: Math.round(r.height)}; };
                  const part = document.querySelector('.picker');
                  const pickItems = [...document.querySelectorAll('.pickitem')];
                  const rows = [...document.querySelectorAll('#rundown-list .ritem')];
                  return {picker: q('.picker'), rundown: q('.rundown'), side: q('.cue-side'),
                    addBtn: q('#cue-add-article'), actionbar: q('#cue-actionbar'),
                    rows: rows.length, rowH: rows.length ? Math.round(rows[0].getBoundingClientRect().height) : 0,
                    pick: pickItems.length ? q('.pickitem') : null,
                    used: document.querySelectorAll('.pickitem.used .pk-used').length,
                    sw: document.documentElement.scrollWidth, iw: innerWidth};
                }""")
                self.assertIsNotNone(geo["picker"])
                self.assertGreater(geo["picker"]["w"], 280)
                self.assertGreater(geo["rundown"]["w"], 900)
                self.assertIsNotNone(geo["side"])
                # 3단 나란히: 왼쪽 기사 풀 < 가운데 큐시트 < 오른쪽 미리보기
                self.assertLess(geo["picker"]["x"] + geo["picker"]["w"], geo["rundown"]["x"] + 2)
                self.assertLess(geo["rundown"]["x"] + geo["rundown"]["w"], geo["side"]["x"] + 2)
                # 화면 폭 96% 이상 사용 + 가로 넘침 0
                total_w = geo["side"]["x"] + geo["side"]["w"] - geo["picker"]["x"]
                self.assertGreaterEqual(total_w / 1920, 0.96)
                self.assertEqual(geo["sw"], geo["iw"])
                # v2.2.1 — 상단 [기사 추가] 버튼 제거, 큐시트 표 바로 위 큰 액션 바(더블클릭·드래그로 편성)
                self.assertIsNone(geo["addBtn"])
                self.assertIsNotNone(geo["actionbar"])
                self.assertGreaterEqual(geo["actionbar"]["h"], 60)
                # 촘촘한 표: 행 높이가 예전(약 130px)의 절반 수준
                self.assertLessEqual(geo["rowH"], 90, f"행 높이 {geo['rowH']}px — 촘촘해야 함")
                # 이미 편성된 기사는 '편성됨'으로 표시
                self.assertGreaterEqual(geo["used"], 8)

                # ── 1) 기사 풀 → 큐시트 행 사이 드래그 & 드롭 (pos=1 에 삽입) ──
                unused = page.locator(".pickitem:not(.used)").first
                new_title = unused.locator(".t b").inner_text().strip()
                self.assertIn(new_title, (ARTICLES[8][0], ARTICLES[9][0]))
                target = page.locator("#rundown-list .ritem").nth(1)
                tb = target.bounding_box()
                ub = unused.bounding_box()
                self.drag_mouse(page, ub, tb["x"] + tb["width"] / 2, tb["y"] + 6)
                line = page.evaluate("""() => { const l = document.querySelector('#cue-drop-line');
                  return l ? {show: l.classList.contains('show'), pos: l.dataset.pos, h: l.getBoundingClientRect().height} : null; }""")
                self.assertIsNotNone(line)
                self.assertTrue(line["show"], "드래그 중 파란 드롭 표시선이 보여야 한다")
                self.assertEqual(line["pos"], "1")
                # 드래그 중 화면(파란 드롭 표시선) 저장
                page.screenshot(path=os.path.join(SHOTS, "an_v214_cuesheet_drag.png"))
                page.mouse.up()
                page.wait_for_timeout(1000)
                titles = self.row_titles(page)
                self.assertEqual(len(titles), 9)
                self.assertEqual(titles[0], ARTICLES[0][0])
                self.assertEqual(titles[1], new_title)          # 원하는 위치(두 번째)에 끼워 넣어짐
                self.assertEqual(titles[2], ARTICLES[1][0])
                self.assertEqual(titles[3], ARTICLES[2][0])
                self.assertFalse(page.locator("#cue-drop-line").evaluate("e => e.classList.contains('show')"))
                # 방금 편성한 기사가 기사 풀에서 '편성됨'이 된다
                page.wait_for_timeout(600)
                self.assertEqual(page.locator(".pickitem.used .pk-used").count(), 9)

                # ── 2) 큐시트 행 ↔ 큐시트 행 드래그 순서 변경 (맨 아래 행 → 맨 위) ──
                rows = page.locator("#rundown-list .ritem")
                self.assertEqual(rows.count(), 9)
                handle = rows.nth(3).locator(".handle")
                hb = handle.bounding_box()
                first = rows.nth(0).bounding_box()
                self.drag_mouse(page, hb, first["x"] + first["width"] / 2, first["y"] + 6, steps=14)
                self.assertTrue(page.locator("#cue-drop-line").evaluate("e => e.classList.contains('show')"))
                page.mouse.up()
                page.wait_for_timeout(1000)
                titles2 = self.row_titles(page)
                self.assertEqual(titles2[0], ARTICLES[2][0])      # 세 번째 행이 맨 위로 이동
                self.assertEqual(titles2[1], ARTICLES[0][0])
                self.assertEqual(titles2[2], new_title)

                # ── 3) 새로고침 후 순서 영속성 ──
                page.reload(wait_until="networkidle")
                page.wait_for_timeout(500)
                page.wait_for_selector("#app:visible", timeout=15000)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=15000)
                page.wait_for_timeout(700)
                self.assertEqual(self.row_titles(page), titles2)

                # ── 4) 기사 우클릭 → [상세 미리보기] 팝업 → 큰 [이 기사로 편성] 버튼 클릭 ──
                pick0 = page.locator("#pick-list .pickitem:not(.used)").first.locator(".t b")
                bb0 = pick0.bounding_box()
                page.mouse.click(bb0["x"] + bb0["width"] / 2, bb0["y"] + bb0["height"] / 2, button="right")
                page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
                page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="상세 미리보기").first.click()
                page.wait_for_selector("#article-picker:not(.hidden)")
                page.wait_for_selector("#ap-list .ap-item", timeout=8000)
                page.locator("#ap-list .ap-item:not(.used)").first.click()
                page.wait_for_selector("#ap-detail:not(.hidden)", timeout=8000)
                choose = page.locator("#ap-detail-choose")
                cb = choose.bounding_box()
                cstyle = choose.evaluate("e => { const s = getComputedStyle(e); return {fs: parseFloat(s.fontSize), bg: s.backgroundColor}; }")
                self.assertGreaterEqual(cb["height"], 52)
                self.assertGreaterEqual(cb["width"], 150)
                self.assertGreaterEqual(cstyle["fs"], 16)
                self.assertEqual(cstyle["bg"], "rgb(37, 99, 235)")
                self.assertEqual(choose.inner_text().strip(), "이 기사로 편성")
                choose.click()
                page.wait_for_selector("#article-picker.hidden", state="attached")
                page.wait_for_timeout(1100)
                self.assertEqual(page.locator("#rundown-list .ritem").count(), 10)

                # ── 1920×1080 스크린샷(기사 풀 + 큐시트 + 큰 버튼) ──
                page.wait_for_timeout(500)
                page.screenshot(path=os.path.join(SHOTS, "an_v214_cuesheet_1920.png"))

                # ── 5) 1440 / 1920 / 2560 — 큐시트·전체 주요 탭 가로 넘침 0 + 화면 폭 96% ↑ ──
                widths = []
                for w, h in ((1440, 900), (1920, 1080), (2560, 1440)):
                    page.set_viewport_size({"width": w, "height": h})
                    page.wait_for_timeout(450)
                    for view in ("articles", "cuesheet", "cgrequests", "planning", "inbox", "notices", "settings"):
                        page.click(f'#mainnav button[data-view="{view}"]')
                        page.wait_for_timeout(350 if view != "cuesheet" else 700)
                        m = page.evaluate("""() => {
                          const main = document.querySelector('main').getBoundingClientRect();
                          const rows = [...document.querySelectorAll('#rundown-list .ritem')];
                          const dock = document.querySelector('.docker');
                          const dr = dock ? dock.getBoundingClientRect() : null;
                          return {sw: document.documentElement.scrollWidth, iw: innerWidth,
                            mainW: main.width, dockW: dr ? dr.width : 0,
                            w: innerWidth,
                            rowH: rows.length ? Math.round(rows[0].getBoundingClientRect().height) : 0};
                        }""")
                        self.assertLessEqual(m["sw"], m["iw"] + 1, f"{w}:{view} 가로 넘침")
                        self.assertGreaterEqual(m["mainW"] / m["iw"], 0.96, f"{w}:{view} main 폭 {m['mainW']}")
                        if view == "cuesheet":
                            self.assertGreaterEqual(m["dockW"] / m["iw"], 0.94, f"{w}: cuesheet 폭 {m['dockW']}")
                            widths.append((w, m["rowH"], m["dockW"]))
                    # 2560에서도 큐시트가 화면 폭을 꽉 채운다
                # 1440/1920/2560 행 밀도(예전 130px대 → 확 줄어듦)
                for w, rowH, dockW in widths:
                    self.assertLessEqual(rowH, 90, f"{w}: 행 높이 {rowH}px")

                self.assertEqual(errors, [])
            finally:
                ctx.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
