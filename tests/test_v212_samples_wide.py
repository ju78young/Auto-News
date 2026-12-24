# -*- coding: utf-8 -*-
"""v2.1.2 — 예시 기사 50건 · 설치형 버튼 수정 · 정적/클라우드 폴백 · 큰 모니터 유동 폭 회귀 테스트.

확인 범위
  · 데이터: desktop/demo_samples.py = 50건(유형·상태 다양), 대표 10건 긴 원고(앵커 6~10줄 · 본문 10~15줄),
    docs/demo_samples.js 와 완전 동일(정적·클라우드 폴백용), 민감 정보 없음
  · 서버 API: 50건 생성 · 오늘 news1 큐시트 10건 · CG 의뢰 7건(요청·제작중·완료·보류) ·
    기존 기사 보존 · 멱등 · v2.1.1의 6건 데이터에서 50건으로 이어 채우기 · clear
  · 설치형(서버 모드) 브라우저: 상단 [예시 기사 넣기](#demo-sample-seed) 클릭이 실제로 동작 ·
    카드 목록 즉시 갱신 · '시연' 배지 없음 · 일반 삭제 버튼으로 삭제 가능
  · 정적(GitHub Pages·안드로이드 내장) 모드: 서버 없이 클라이언트에서 50건 채우기·비우기
  · 큰 모니터: 1280×720 · 1366×768 · 1536×864 · 1280×800 · 1440×900 · 1920×1080 · 2560×1440에서
    가로 넘침 0, 첫 화면에 제목·앵커·본문, 미리보기 하단 ≤ 하단 바, 1920/2560 유동 폭·비례 확대

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v212_samples_wide.py -q
"""
from __future__ import annotations

import functools
import http.server
import importlib.util
import json
import os
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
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


def _load_demo_samples():
    spec = importlib.util.spec_from_file_location("demo_samples_t", os.path.join(ROOT, "desktop", "demo_samples.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def free_port():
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
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw or b"{}")


def start_server(data_dir):
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data_dir, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    for _ in range(100):
        try:
            if call(base, "/api/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.15)
    return proc, base


def stop_server(proc, data_dir):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(data_dir, ignore_errors=True)


class V212DataTest(unittest.TestCase):
    """예시 기사 원본 데이터 — 50건·분량·민감 정보·JS 폴백 동일성."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load_demo_samples()
        cls.samples = cls.mod.DEMO_SAMPLES

    def test_01_fifty_samples_diverse_and_complete(self):
        s = self.samples
        self.assertEqual(len(s), 50)
        self.assertEqual(len({x["title"] for x in s}), 50)
        self.assertGreaterEqual(len({x["type"] for x in s}), 6)
        self.assertEqual({x["status"] for x in s}, {"draft", "submitted", "approved"})
        self.assertGreaterEqual(len({x["author"] for x in s}), 5)
        self.assertGreaterEqual(len({x["day"] for x in s}), 5, "여러 날짜의 기사")
        self.assertTrue(any(x["breaking"] for x in s), "속보 기사 포함")
        self.assertGreaterEqual(len({x["cue"] for x in s if x["cue"]}), 8, "오늘 큐시트 8~12건")
        for x in s:
            self.assertTrue(x["anchor"].strip(), x["title"])
            self.assertTrue(x["body"].strip(), x["title"])
            self.assertGreaterEqual(len(x["subtitles"]), 2, x["title"])
            self.assertLessEqual(len(x["subtitles"]), 3, x["title"])
            self.assertGreaterEqual(len(x["keywords"]), 2, x["title"])
            self.assertTrue(x["clip_id"], x["title"])
            lines = [ln for ln in x["body"].split("\n") if ln.strip()]
            self.assertGreaterEqual(len(lines), 5, x["title"])
        blob = json.dumps(s, ensure_ascii=False)
        self.assertNotRegex(blob, r"01[016789]-\d{3,4}-\d{4}")
        self.assertNotIn("@", blob)
        for bad in ("시연", "샘플", "테스트"):
            self.assertNotIn(bad, blob, f"기사 내용에 '{bad}' 표현이 없다(일반 기사처럼 보임)")

    def test_02_lead_articles_long_for_prompter(self):
        leads = sorted([x for x in self.samples if x["cue"]], key=lambda x: x["cue"])
        self.assertEqual([x["cue"] for x in leads], list(range(1, 11)))
        for x in leads:
            al = [ln for ln in x["anchor"].split("\n") if ln.strip()]
            bl = [ln for ln in x["body"].split("\n") if ln.strip()]
            self.assertGreaterEqual(len(al), 6, f"대표 앵커 6줄 이상: {x['title']}")
            self.assertLessEqual(len(al), 10, f"대표 앵커 10줄 이하: {x['title']}")
            self.assertGreaterEqual(len(x["anchor"]), 150, x["title"])
            self.assertGreaterEqual(len(bl), 10, f"대표 본문 10줄 이상: {x['title']}")
            self.assertLessEqual(len(bl), 15, f"대표 본문 15줄 이하: {x['title']}")
            self.assertGreaterEqual(len(x["body"]), 400, x["title"])
        # 나머지 기사도 프롬프터가 비지 않을 분량
        for x in self.samples:
            if x["cue"]:
                continue
            self.assertGreaterEqual(len(x["anchor"]), 90, x["title"])
            self.assertGreaterEqual(len(x["body"]), 200, x["title"])

    def test_03_cg_samples(self):
        cg = self.mod.DEMO_CG_SAMPLES
        self.assertGreaterEqual(len(cg), 5)
        self.assertLessEqual(len(cg), 8)
        for idx, typ, title, body, status in cg:
            self.assertLess(idx, 50)
            self.assertIn(typ, ("자막", "그래픽", "도표", "인포그래픽", "사진 보정", "기타"))
            self.assertIn(status, ("요청", "제작중", "완료", "보류"))
            self.assertTrue(title and body)

    def test_04_js_fallback_parity(self):
        js = open(os.path.join(ROOT, "docs", "demo_samples.js"), encoding="utf-8").read()
        line_s = next(ln for ln in js.splitlines() if ln.strip().startswith("global.ND_DEMO_SAMPLES = "))
        line_c = next(ln for ln in js.splitlines() if ln.strip().startswith("global.ND_DEMO_CG_SAMPLES = "))
        js_s = line_s.strip()[len("global.ND_DEMO_SAMPLES = "):].rstrip(";")
        js_c = line_c.strip()[len("global.ND_DEMO_CG_SAMPLES = "):].rstrip(";")
        self.assertEqual(json.loads(js_s), self.samples, "JS 폴백 데이터가 파이썬 원본과 같아야 한다")
        self.assertEqual(json.loads(js_c), [list(x) for x in self.mod.DEMO_CG_SAMPLES])

    def test_05_packager_includes_samples(self):
        bp = open(os.path.join(ROOT, "desktop", "build_pc.py"), encoding="utf-8").read()
        self.assertIn('"demo_samples.py"', bp)
        self.assertIn('"docs/demo_samples.js"', bp)


class V212ApiTest(unittest.TestCase):
    """서버 모드 — 50건 채우기·이어 채우기(구버전 6건)→앱·큐시트·CG·프롬프터·지우기."""

    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v212_api_")
        cls.proc, cls.base = start_server(cls.data)
        call(cls.base, "/api/setup", "POST", {"password": "admin1234"})
        cls.adm = call(cls.base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.data)

    def test_01_seed_50_cue_cg_prompter_and_clear(self):
        # v2.1.3 — 첫 기동 때 자동으로 채워진 예시 50건을 비우고(초기화) API 시험을 시작한다
        st, cl0 = call(self.base, "/api/demo/samples/clear", "POST", {}, self.adm)
        self.assertEqual(st, 200, cl0)
        self.assertEqual(cl0["removed"], 50)
        st, b = call(self.base, "/api/articles", "POST", {
            "title": "기존 운영 기사", "type": "리포트", "anchor": "기존 앵커", "body": "기존 본문",
            "air_date": TODAY, "subtitles": [], "clip_id": "KEEP_01.mp4", "keywords": ["기존"],
        }, self.adm)
        self.assertEqual(st, 201, b)
        keep_id = b["article"]["id"]
        st, r = call(self.base, "/api/demo/samples/seed", "POST", {}, self.adm)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["added"], 50)
        self.assertEqual(r["cue_added"], 10)
        self.assertEqual(r["cg_added"], 7)
        self.assertEqual(r["total"], 50)
        # 멱등
        st, r2 = call(self.base, "/api/demo/samples/seed", "POST", {}, self.adm)
        self.assertEqual(r2["added"], 0)
        self.assertEqual(r2["updated"], 0)
        self.assertEqual(r2["existing"], 50)
        arts = call(self.base, "/api/articles", "GET", token=self.adm)[1]["articles"]
        samples = [a for a in arts if a.get("is_sample")]
        self.assertEqual(len(samples), 50)
        self.assertTrue(all(not a.get("is_demo") for a in samples))
        self.assertTrue(any(a["id"] == keep_id for a in arts))
        self.assertEqual({a["status"] for a in samples}, {"draft", "submitted", "approved"})
        # 오늘 큐시트(news1) 10건 · 프롬프터 원고 길이
        sc = call(self.base, f"/api/cuesheets/{r['date']}/{r['news_id']}/script", token=self.adm)[1]["script"]
        self.assertEqual(len(sc["items"]), 10)
        for it in sc["items"]:
            self.assertTrue(it["title"] and it["anchor"] and it["body"], it)
            self.assertGreaterEqual(len(it["anchor"]), 150, it["title"])
            self.assertGreaterEqual(len(it["body"]), 400, it["title"])
            self.assertTrue(it["prompter"])
        # CG 7건 상태
        cgs = call(self.base, "/api/cg-requests", token=self.adm)[1]
        self.assertEqual(cgs["counts"]["all"], 7)
        self.assertEqual({k: v for k, v in cgs["counts"].items() if k != "all"}, {"요청": 2, "제작중": 2, "완료": 2, "보류": 1})
        # 지우기 — 예시 기사만 지우고 기존 기사 보존
        st, cl = call(self.base, "/api/demo/samples/clear", "POST", {}, self.adm)
        self.assertEqual(st, 200, cl)
        self.assertEqual(cl["removed"], 50)
        self.assertEqual(cl["cg_removed"], 7)
        arts_after = call(self.base, "/api/articles", "GET", token=self.adm)[1]["articles"]
        self.assertFalse(any(a.get("is_sample") for a in arts_after))
        self.assertTrue(any(a["id"] == keep_id for a in arts_after))
        cue_after = call(self.base, f"/api/cuesheets/{r['date']}/{r['news_id']}", token=self.adm)[1].get("cuesheet")
        self.assertEqual(len((cue_after or {}).get("items", [])), 0)

    def test_02_topup_from_v211_six_samples(self):
        """v2.1.1에서 이미 6건이 들어 있던 설치본 → 50건으로 이어 채우기(중복 없이)."""
        # v2.1.3 — 초기 상태에서 시작하도록 남은 예시 기사를 먼저 지운다
        call(self.base, "/api/demo/samples/clear", "POST", {}, self.adm)
        mod = _load_demo_samples()
        old_titles = [s["title"] for s in mod.DEMO_SAMPLES[:3]]  # v2.1.1 6건 중 일부 제목과 동일
        art_dir = os.path.join(self.data, "articles")
        os.makedirs(art_dir, exist_ok=True)
        for i, title in enumerate(old_titles):
            aid = f"sample_old_{i}"
            doc = {"id": aid, "title": title, "type": "리포트", "anchor": "옛 앵커", "body": "옛 본문",
                   "keywords": ["옛"], "air_date": TODAY, "clip_id": "OLD.mp4", "breaking": False,
                   "duration_sec": 5, "duration_manual": False, "subtitles": ["옛 자막"], "embargo_at": "",
                   "memo": "시연용 샘플 — 가상의 울산 지역 뉴스", "outputs": {}, "status": "approved",
                   "review_note": "", "plan_ref": "", "copied_from": "", "author": "시연",
                   "author_id": "demo_sample_시연", "is_demo": True, "is_sample": True,
                   "created_at": "2026-12-24T10:00:00+09:00", "updated_at": "2026-12-24T10:00:00+09:00", "rev": 1}
            with open(os.path.join(art_dir, f"art_{aid}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)
        st, r = call(self.base, "/api/demo/samples/seed", "POST", {}, self.adm)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["existing"], 3)
        self.assertEqual(r["updated"], 3, "기존 예시 기사는 새 원고로 갱신")
        self.assertEqual(r["added"], 47)
        self.assertEqual(r["total"], 50)
        self.assertEqual(r["cue_added"], 10)
        self.assertEqual(r["cg_added"], 7)
        arts = call(self.base, "/api/articles", "GET", token=self.adm)[1]["articles"]
        samples = [a for a in arts if a.get("is_sample")]
        self.assertEqual(len(samples), 50)
        for a in samples:
            full = call(self.base, f"/api/articles/{a['id']}", token=self.adm)[1]["article"]
            self.assertNotEqual(full["memo"], "시연용 샘플 — 가상의 울산 지역 뉴스", "옛 '시연' 문구가 남지 않는다")
            self.assertFalse(full.get("is_demo"))
        # 다시 넣어도 중복 없음
        st, r3 = call(self.base, "/api/demo/samples/seed", "POST", {}, self.adm)
        self.assertEqual((r3["added"], r3["updated"], r3["total"]), (0, 0, 50))
        call(self.base, "/api/demo/samples/clear", "POST", {}, self.adm)


class _BrowserBase(unittest.TestCase):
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
        from playwright.sync_api import sync_playwright
        cls.data = tempfile.mkdtemp(prefix="nd_v212_ui_")
        cls.proc, cls.base = start_server(cls.data)
        call(cls.base, "/api/setup", "POST", {"password": "admin1234"})
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        except Exception:
            pass
        stop_server(cls.proc, cls.data)

    def _login(self, ctx, password="admin1234"):
        page = ctx.new_page()
        page.goto(self.base + "/", wait_until="load")
        page.wait_for_function("() => window.ND && window.ND.ready === true", timeout=15000)
        page.wait_for_timeout(600)
        page.click('#login-mode button[data-mode="admin"]')
        page.fill("#login-pw", password)
        page.press("#login-pw", "Enter")
        page.wait_for_selector("#app:not(.hidden)", timeout=15000)
        page.wait_for_timeout(700)
        page.wait_for_selector(".acard", timeout=15000)
        return page


class V212BrowserTest(_BrowserBase):
    """설치형(서버 모드) 브라우저 — 상단 버튼·배지 없음·일반 삭제·큰 모니터 레이아웃."""

    GEOM = """
    () => {
      const box = (s) => { const e = document.querySelector(s); if (!e) return null;
        const b = e.getBoundingClientRect(); return {top: Math.round(b.top), bottom: Math.round(b.bottom), left: Math.round(b.left), right: Math.round(b.right), w: Math.round(b.width), h: Math.round(b.height)}; };
      const grid = document.querySelector('.ed-grid'), prev = document.querySelector('.ed-preview');
      const ub = document.getElementById('ed-utilbar').getBoundingClientRect();
      const g = grid.getBoundingClientRect(), p = prev.getBoundingClientRect();
      const sb = document.querySelector('#editor .sheet-body').getBoundingClientRect();
      const cs = (s, pr) => { const e = document.querySelector(s); return e ? getComputedStyle(e)[pr] : null; };
      return { vw: innerWidth, vh: innerHeight, utilbarTop: Math.round(ub.top),
        title: box('#ed-title'), anchor: box('#ed-anchor'), body: box('#ed-body'), preview: box('.ed-preview'),
        grid: box('.ed-grid'), sheetBody: box('#editor .sheet-body'),
        leftPct: Math.round(g.width / (g.width + p.width) * 1000) / 10,
        rightPct: Math.round(p.width / (g.width + p.width) * 1000) / 10,
        overflowX: document.documentElement.scrollWidth - innerWidth,
        bodyFont: parseFloat(cs('#ed-body', 'fontSize')), titleFont: parseFloat(cs('#ed-title', 'fontSize')),
        pvFont: parseFloat(cs('.edpv-text', 'fontSize')), pvTitleFont: parseFloat(cs('.edpv-title', 'fontSize')),
        previewHidden: prev.offsetParent === null,
        contentW: Math.round(g.width + p.width + 16), sheetW: Math.round(sb.width),
      };
    }
    """

    def test_01_no_header_button_auto_50_samples_and_normal_delete(self):
        """v2.1.3 — 상단 버튼 없이 첫 실행에 50건이 자동으로 들어와 있고, 보통 기사처럼 삭제된다."""
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
            # v2.1.3 — 상단 헤더의 '예시 기사 넣기' 버튼과 드롭다운의 예시 넣기 항목이 없다
            self.assertEqual(page.locator("#demo-sample-seed").count(), 0, "상단 예시 기사 넣기 버튼 제거")
            self.assertEqual(page.locator('[data-sample="seed"]').count(), 0, "예시 기사 넣기 버튼 제거")
            # 빈 DB로 처음 시작하면 예시 기사 50건이 자동으로 들어 있다
            page.wait_for_function("() => document.querySelectorAll('.acard').length === 50", timeout=15000)
            self.assertEqual(page.locator(".acard").count(), 50)
            self.assertEqual(page.locator(".acard", has_text="시연").count(), 0, "'시연' 배지 없음")
            self.assertEqual(page.locator(".acard", has_text="테스트").count(), 0, "예시 기사에 '테스트' 배지 없음")
            # 오늘 모닝와이드 큐시트 10건 · CG 의뢰 7건도 함께 자동으로 채워졌다
            tok = call(self.base, "/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
            cue = call(self.base, "/api/cuesheets/" + TODAY + "/news1/script", token=tok)[1]["script"]
            self.assertEqual(len(cue["items"]), 10)
            cgs = call(self.base, "/api/cg-requests", token=tok)[1]
            self.assertEqual(cgs["counts"]["all"], 7)
            # 큐시트에 편성된 예시 기사도 일반 삭제 버튼으로 바로 지워진다(데스크)
            page.locator(".acard", has_text="지역 전통시장에 부는 겨울 특수").first.click()
            page.wait_for_selector("#editor:not(.hidden)")
            page.wait_for_timeout(400)
            n_before = page.locator(".acard").count()
            page.click("#ed-delete")
            page.wait_for_selector("#modal:not(.hidden)")
            page.click("#modal-ok")
            page.wait_for_timeout(900)
            self.assertEqual(page.locator(".acard").count(), n_before - 1, "예시 기사도 일반 기사처럼 삭제된다")
            self.assertEqual(page.locator(".acard").count(), 49)
            # 설정 맨 아래에 지우기만 조용히 있고, 넣기 버튼은 없다 · 현재 건수 표시
            page.click('[data-view="settings"]')
            page.wait_for_timeout(600)
            self.assertIn("49건", page.inner_text("#sample-count"))
            self.assertEqual(page.locator('#panel-demo-samples [data-sample="seed"]').count(), 0)
            self.assertEqual(page.locator('#panel-demo-samples [data-sample="clear"]').count(), 1)
            self.assertEqual(errors, [])
        finally:
            ctx.close()

    def test_02_wide_monitors_fluid_and_proportional(self):
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
        try:
            page = self._login(ctx)
            page.wait_for_function("() => document.querySelectorAll('.acard').length >= 49", timeout=15000)
            page.wait_for_timeout(500)
            page.locator(".acard", has_text="울산시, 겨울철 도로 안전 점검").first.click()
            page.wait_for_selector("#editor:not(.hidden)", timeout=10000)
            page.wait_for_function("() => (document.querySelector('#ed-body') || {}).value.length > 300", timeout=10000)
            for (w, h) in ((1280, 720), (1366, 768), (1536, 864), (1280, 800), (1440, 900), (1920, 1080), (2560, 1440)):
                page.set_viewport_size({"width": w, "height": h})
                page.evaluate("() => { const b = document.querySelector('#editor .sheet-body'); if (b) b.scrollTop = 0; }")
                page.wait_for_timeout(350)
                g = page.evaluate(self.GEOM)
                msg = (w, h, g)
                self.assertEqual(g["overflowX"], 0, msg)
                self.assertGreaterEqual(g["leftPct"], 62, msg)
                self.assertLessEqual(g["leftPct"], 68, msg)
                self.assertGreaterEqual(g["rightPct"], 32, msg)
                self.assertLessEqual(g["rightPct"], 38, msg)
                self.assertGreaterEqual(g["title"]["top"], 0, msg)
                self.assertLessEqual(g["title"]["bottom"], g["utilbarTop"], msg)
                self.assertLessEqual(g["anchor"]["bottom"], g["utilbarTop"], msg)
                self.assertLessEqual(g["body"]["bottom"], g["utilbarTop"], msg)
                self.assertLessEqual(g["anchor"]["bottom"], g["utilbarTop"], msg)
                self.assertLessEqual(g["preview"]["bottom"], g["utilbarTop"] + 1, msg)
                self.assertFalse(g["previewHidden"], msg)
                if (w, h) in ((1280, 720), (1366, 768)):
                    self.assertGreaterEqual(g["body"]["h"], 180, msg)
                if (w, h) == (1920, 1080):
                    self.assertGreaterEqual(g["bodyFont"], 17, msg)
                    self.assertGreaterEqual(g["titleFont"], 22, msg)
                    self.assertGreaterEqual(g["pvFont"], 15.5, msg)
                    self.assertGreaterEqual(g["sheetW"], w * 0.98, "시트가 화면 폭을 꽉 쓴다")
                    self.assertGreaterEqual(g["contentW"], w * 0.94, "편집기+미리보기가 화면 폭을 꽉 쓴다")
                    self.assertGreaterEqual(g["preview"]["w"], 600, "미리보기 열이 넓어진다")
                    page.screenshot(path=os.path.join(SHOTS, "an_editor_fix_1920_full.png"))
                if (w, h) == (2560, 1440):
                    self.assertGreaterEqual(g["bodyFont"], 20, msg)
                    self.assertGreaterEqual(g["titleFont"], 27, msg)
                    self.assertGreaterEqual(g["pvTitleFont"], 28, msg)
                    self.assertGreaterEqual(g["sheetW"], w * 0.98, "시트가 화면 폭을 꽉 쓴다")
                    self.assertGreaterEqual(g["contentW"], w * 0.94, "편집기+미리보기가 화면 폭을 꽉 쓴다")
                    self.assertGreaterEqual(g["preview"]["w"], 760, "미리보기 열이 넓어진다")
                    page.screenshot(path=os.path.join(SHOTS, "an_editor_fix_2560.png"))
        finally:
            ctx.close()


class V212StaticDemoTest(unittest.TestCase):
    """GitHub Pages·안드로이드 내장(정적) 모드 — 서버 없이 클라이언트 폴백으로 50건 채우기·비우기."""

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
        docs = os.path.join(ROOT, "docs")

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        cls.srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=docs))
        cls.srv.allow_reuse_address = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        from playwright.sync_api import sync_playwright
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        except Exception:
            pass
        cls.srv.shutdown()

    def test_01_static_demo_auto_seeds_once_and_clear(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
        try:
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base + "/", wait_until="load")
            page.wait_for_function("() => window.ND && window.ND.ready === true", timeout=15000)
            page.wait_for_timeout(500)
            self.assertEqual(page.evaluate("() => window.ND.mode"), "demo")
            self.assertEqual(page.evaluate("() => (window.ND_DEMO_SAMPLES || []).length"), 50)
            # v2.1.3 — 첫 로드에서 예시 50건이 클라이언트에서 자동으로 1회 채워진다(버튼 없음)
            st0 = page.evaluate("""() => {
              const d = JSON.parse(localStorage.getItem('nd.demo.v4'));
              const arts = (d.articles || []).filter(a => a.is_sample);
              const cue = (d.cuesheets || []).find(c => c.news_id === 'news1');
              return { samples: arts.length, cue: cue ? cue.items.length : 0, cg: (d.cg_requests || []).length,
                       flag: !!(d.meta && d.meta.sample_seeded_once) };
            }""")
            self.assertEqual(st0["samples"], 50)
            self.assertEqual(st0["cue"], 10)
            self.assertEqual(st0["cg"], 7)
            self.assertTrue(st0["flag"])
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "0000")
            page.press("#login-pw", "Enter")
            page.wait_for_selector("#app:not(.hidden)", timeout=15000)
            page.wait_for_timeout(700)
            page.wait_for_selector(".acard")
            self.assertEqual(page.locator("#demo-sample-seed").count(), 0)
            self.assertEqual(page.locator(".acard").count(), 50)
            self.assertEqual(page.locator(".acard", has_text="시연").count(), 0)
            st = page.evaluate("""async () => {
              const d = JSON.parse(localStorage.getItem('nd.demo.v4'));
              const arts = d.articles.filter(a => a.is_sample);
              const cue = d.cuesheets.find(c => c.news_id === 'news1');
              const cgs = d.cg_requests || [];
              const lead = cue ? cue.items[0] : null;
              return { samples: arts.length, cue: cue ? cue.items.length : 0,
                       cg: cgs.filter(c => c.title && arts.some(a => a.id === c.article_id)).length,
                       anchorLen: lead ? (lead.anchor || '').length : 0, bodyLen: lead ? (lead.body || '').length : 0,
                       statuses: [...new Set(arts.map(a => a.status))].sort() };
            }""")
            self.assertEqual(st["samples"], 50)
            self.assertEqual(st["cue"], 10)
            self.assertEqual(st["cg"], 7)
            self.assertGreaterEqual(st["anchorLen"], 150)
            self.assertGreaterEqual(st["bodyLen"], 400)
            self.assertEqual(st["statuses"], ["approved", "draft", "submitted"])
            # 큐시트 화면에도 10건이 실제 기사로 보인다(비기사 아님)
            page.click('[data-view="cuesheet"]')
            page.wait_for_timeout(800)
            txt = re.sub(r"\s+", " ", page.inner_text("#view-cuesheet"))
            self.assertIn("항목 10건", txt)
            self.assertNotIn("비기사 10", txt)
            # v2.2 — 기본 낭독 속도 330자/분(5.5자/초) 기준 예시 10건 합계 18:39
            self.assertIn("18:39", txt)
            # 설정 맨 아래에서 지우기
            page.click('[data-view="settings"]')
            page.wait_for_timeout(500)
            self.assertIn("50건", page.inner_text("#sample-count"))
            self.assertEqual(page.locator('#panel-demo-samples [data-sample="seed"]').count(), 0)
            page.click('#panel-demo-samples [data-sample="clear"]')
            page.wait_for_selector("#modal:not(.hidden)")
            page.click("#modal-ok")
            page.wait_for_timeout(800)
            self.assertIn("예시 기사 50건을 지웠습니다", page.inner_text("#toast"))
            page.click('[data-view="articles"]')
            page.wait_for_timeout(500)
            self.assertEqual(page.locator(".acard").count(), 0)
            # v2.1.3 — 다시 열어도(새로고침) 지운 예시 기사가 되살아나지 않는다
            page.reload(wait_until="load")
            page.wait_for_function("() => window.ND && window.ND.ready === true", timeout=15000)
            page.wait_for_timeout(600)
            st1 = page.evaluate("""() => { const d = JSON.parse(localStorage.getItem('nd.demo.v4'));
              return { n: (d.articles || []).length, flag: !!(d.meta && d.meta.sample_seeded_once) }; }""")
            self.assertEqual(st1["n"], 0)
            self.assertTrue(st1["flag"])
            self.assertEqual(errors, [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main()
