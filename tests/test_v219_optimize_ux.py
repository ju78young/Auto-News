# -*- coding: utf-8 -*-
"""v2.1.9 — 1단계 최적화(gzip·ETag·SQLite 인덱스·icon.svg·debounce·PII) +
큐시트/앱 전반 우클릭 컨텍스트 메뉴 · 실행 취소(Ctrl+Z) · SKIP(보류) · 편성됨 배지 · 시간 오차 바.

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v219_optimize_ux.py -q
"""
from __future__ import annotations

import gzip
import http.client
import json
import os
import re
import shutil
import socket
import sqlite3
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

import local_cache  # noqa: E402
import exporters     # noqa: E402
import store as store_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}


def read(name: str) -> str:
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def mmss(sec: int) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


class Api:
    def __init__(self, base: str):
        self.base = base

    def call(self, path, method="GET", body=None, token=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?=&:%,."),
                                     data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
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


# ═══════════════════════════════════════════════════════════════════
# 1) 정적 검사 — 최적화 자산·PII·UI 훅
# ═══════════════════════════════════════════════════════════════════
class StaticV219Test(unittest.TestCase):
    def test_01_phase1_optimization_assets(self):
        srv = open(os.path.join(ROOT, "desktop", "server.py"), encoding="utf-8").read()
        for needle in ("import gzip", "def is_compressible_mime", "def accepts_gzip", "def etag_matches",
                       "GZIP_MIN_BYTES = 1024", "If-None-Match", "Content-Encoding", "304", "Vary"):
            self.assertIn(needle, srv, needle)
        # SSE 스트림은 _json 을 거치지 않고 압축 헤더를 붙이지 않는다
        ev = srv[srv.index("def _events_stream"):srv.index("def _serve_static")]
        self.assertNotIn("gzip", ev)
        self.assertNotIn("Content-Encoding", ev)
        cache = open(os.path.join(ROOT, "desktop", "local_cache.py"), encoding="utf-8").read()
        idx_names = re.findall(r"CREATE INDEX IF NOT EXISTS (\w+)", cache)
        self.assertGreaterEqual(len(idx_names), 4, idx_names)
        for name in ("idx_docs_kind", "idx_docs_kind_updated", "idx_docs_updated", "idx_docs_rev"):
            self.assertIn(name, idx_names)
        js = read("app.js")
        for needle in ("function debounce(", "debounce((e)", "function bindContextMenu", "isTextEditingTarget",
                       "hasActiveTextSelection", "nd-ctx-menu", "CUE_UNDO_MAX = 25", "cueUndo = guard",
                       "cueRedo = guard", "cueToggleSkipped = guard", "syncPickerUsedBadges", "renderCueDelta",
                       "cue-delta-bar", "Alt+", "Ctrl+Z", "skipped"):
            self.assertIn(needle, js, needle)
        self.assertGreaterEqual(js.count("debounce("), 8)
        idx = read("index.html")
        for needle in ('id="cue-delta-bar"', 'id="cue-undo-btn"', 'id="cue-delta-undo"', 'id="cd-target"',
                       'id="cd-sum"', 'id="cd-val"', 'id="cd-skip"'):
            self.assertIn(needle, idx, needle)
        css = read("styles_v2.css")
        for needle in (".nd-ctx-menu", ".cuedelta.over", ".cuedelta.under", ".cuedelta.exact", ".ritem.skipped",
                       ".chip.skipchip", 'html[data-theme="dark"] .nd-ctx-menu', 'html[data-theme="dark"] .cuedelta'):
            self.assertIn(needle, css, needle)
        pjs = read("print.js")
        self.assertIn("brk-skip", pjs)
        self.assertIn("it.skipped", pjs)
        # icon.svg 경량화 — 내장 PNG 는 유지하고 300KB → 20KB 이하
        svg_path = os.path.join(DOCS, "icon.svg")
        svg = open(svg_path, encoding="utf-8").read()
        self.assertIn("data:image/png;base64,", svg)
        self.assertIn('viewBox="0 0 512 512"', svg)
        self.assertLess(os.path.getsize(svg_path), 20_000)

    def test_02_pii_zero_hits(self):
        bad_name = "".join(chr(c) for c in (0xC7A5, 0xC8FC, 0xC601))
        hits = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", ".pytest_cache")]
            for fn in filenames:
                if not fn.endswith((".py", ".js", ".html", ".css", ".md", ".json", ".svg", ".sql", ".txt")):
                    continue
                path = os.path.join(dirpath, fn)
                try:
                    text = open(path, encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                if bad_name in text:
                    hits.append(os.path.relpath(path, ROOT))
        self.assertEqual(hits, [], hits)


# ═══════════════════════════════════════════════════════════════════
# 2) SQLite 인덱스 — 새 DB · 기존 DB 모두
# ═══════════════════════════════════════════════════════════════════
class SqliteIndexV219Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nd_v219_db_")
        self.store = store_mod.Store(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _indexes(self, path):
        con = sqlite3.connect(path)
        try:
            rows = con.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='docs'").fetchall()
            return {r[0] for r in rows if not r[0].startswith("sqlite_autoindex")}
        finally:
            con.close()

    def test_01_fresh_db_has_indexes_and_sync_works(self):
        cache = local_cache.LocalCache(self.store)
        res = cache.sync()
        self.assertTrue(res["ok"])
        names = self._indexes(os.path.join(self.tmp, "local_cache.sqlite3"))
        for n in ("idx_docs_kind", "idx_docs_kind_updated", "idx_docs_updated", "idx_docs_rev"):
            self.assertIn(n, names)
        con = sqlite3.connect(os.path.join(self.tmp, "local_cache.sqlite3"))
        try:
            plan = " | ".join(r[3] for r in con.execute(
                "EXPLAIN QUERY PLAN SELECT key FROM docs WHERE kind='cuesheet' ORDER BY updated_at DESC").fetchall())
            self.assertIn("idx_docs_kind", plan, plan)
        finally:
            con.close()

    def test_02_existing_old_db_gets_indexes_without_losing_rows(self):
        path = os.path.join(self.tmp, "local_cache.sqlite3")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE docs (key TEXT PRIMARY KEY, kind TEXT, updated_at TEXT, rev INTEGER, body TEXT)")
        con.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        con.execute("INSERT INTO docs VALUES ('old/key.json','cuesheet','2026-12-01T00:00:00',1,'{}')")
        con.commit()
        con.close()
        self.assertEqual(self._indexes(path), set())
        cache = local_cache.LocalCache(self.store)   # _init_db 가 IF NOT EXISTS 로 인덱스만 추가
        names = self._indexes(path)
        for n in ("idx_docs_kind", "idx_docs_kind_updated", "idx_docs_updated", "idx_docs_rev"):
            self.assertIn(n, names)
        con = sqlite3.connect(path)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM docs").fetchone()[0], 1)
        finally:
            con.close()
        self.assertTrue(cache.enabled)


# ═══════════════════════════════════════════════════════════════════
# 3) SKIP(보류) 저장소 — 저장·누적·실방송·초과/여유·내보내기
# ═══════════════════════════════════════════════════════════════════
class SkippedStoreV219Test(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_v219_skip_")
        self.s = store_mod.Store(self.dir)
        self.s.set_admin_password("1234")
        self.s.create_user("김기자", "1111")
        kim = self.s.find_user_by_name("김기자")
        self.kim = {"id": kim["id"], "name": "김기자", "role": "reporter"}
        self.today = TODAY

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _art(self, title, body_len=150):
        return self.s.create_article({"title": title, "type": "리포트", "anchor": "앵커 멘트입니다.",
                                      "body": "본문 " * body_len, "air_date": self.today}, self.kim)

    def test_skipped_flag_persists_excluded_from_totals_and_offsets(self):
        a1 = self._art("첫 기사")
        a2 = self._art("둘째 기사")
        d1, d2 = int(a1["duration_sec"]), int(a2["duration_sec"])
        cue = self.s.save_cuesheet(self.today, "news1", {"target_sec": d1 + d2 + 30, "items": [
            {"id": "it_a", "article_id": a1["id"], "status": "대기"},
            {"title": "CM 20초", "type": "CM", "duration_sec": 20, "status": "대기", "skipped": True},
            {"id": "it_b", "article_id": a2["id"], "status": "대기"},
            {"id": "it_f", "title": "타이틀 5초", "type": "타이틀", "duration_sec": 5, "status": "대기"},
        ]}, ADMIN)
        items = cue["items"]
        self.assertTrue(items[1]["skipped"])
        self.assertFalse(items[0]["skipped"])
        self.assertEqual(cue["total_duration_sec"], d1 + 20 + d2 + 5)     # 총 소요(전체)는 그대로
        self.assertEqual(cue["used_duration_sec"], d1 + d2 + 5)           # 실방송·시간 계산은 SKIP 제외
        self.assertEqual(cue["skipped_count"], 1)
        self.assertEqual(cue["skipped_sec"], 20)
        self.assertEqual(items[0]["start_offset"], 0)
        self.assertEqual(items[2]["start_offset"], d1)                    # SKIP 20초가 누적에 늘지 않음
        self.assertEqual(items[3]["start_offset"], d1 + d2)
        bt = cue["back_timing"]
        self.assertEqual(bt["used_sec"], d1 + d2 + 5)
        self.assertEqual(bt["diff_sec"], (d1 + d2 + 5) - (d1 + d2 + 30))  # -00:25 여유
        # 다시 읽어도 유지
        again = self.s.get_cuesheet(self.today, "news1")
        self.assertTrue(again["items"][1]["skipped"])
        self.assertEqual(again["used_duration_sec"], d1 + d2 + 5)
        # flags API 로 토글
        c2 = self.s.set_item_flags(self.today, "news1", "it_f", {"skipped": True}, ADMIN)
        self.assertTrue(next(x for x in c2["items"] if x["id"] == "it_f")["skipped"])
        self.assertEqual(c2["used_duration_sec"], d1 + d2)
        self.assertEqual(c2["skipped_count"], 2)
        c3 = self.s.set_item_flags(self.today, "news1", "it_f", {"skipped": False}, ADMIN)
        self.assertFalse(next(x for x in c3["items"] if x["id"] == "it_f")["skipped"])
        self.assertEqual(c3["used_duration_sec"], d1 + d2 + 5)
        # 스크립트(프렌프터·인쇄·뷰어): skipped 필드 + start_offset 제외
        script = self.s.cuesheet_script(self.today, "news1")
        sit = next(x for x in script["items"] if x["item_id"] == "it_a")
        self.assertFalse(sit["skipped"])
        skip_it = next(x for x in script["items"] if x["item_id"] == items[1]["id"])
        self.assertTrue(skip_it["skipped"])
        next_it = next(x for x in script["items"] if x["item_id"] == "it_b")
        self.assertEqual(next_it["start_offset"], d1)
        self.assertEqual(script["total_duration_sec"], d1 + 20 + d2 + 5)
        self.assertEqual(script["used_duration_sec"], d1 + d2 + 5)
        # MaxNine 송출 XML — SKIP(보류) 행 제외
        mx = exporters.MaxNineAdapter().render(self.s.broadcast_doc(self.today, "news1"))
        self.assertNotIn("CM 20초", mx)
        self.assertIn("타이틀 5초", mx)
        self.assertIn("첫 기사", mx)
        # E-VCR 재생목록 — skipped 필드 유지
        ev = exporters.EvcrAdapter().render(self.s.broadcast_doc(self.today, "news1"))
        evd = json.loads(ev)
        self.assertTrue(any(it.get("skipped") for it in evd["items"]))

    def test_duplicate_item_with_new_id_is_kept(self):
        a1 = self._art("복제 원본")
        cue = self.s.save_cuesheet(self.today, "news1", {"items": [
            {"id": "it_orig", "article_id": a1["id"], "status": "대기"},
            {"title": "타이틀 5초", "type": "타이틀", "duration_sec": 5, "status": "대기"},
        ]}, ADMIN)
        items = self.s.list_cuesheets(self.today)[0]
        cur = self.s.get_cuesheet(self.today, "news1")
        # 기사 행 복제 + 비기사 행 복제 — 새 id 보존 확인
        payload = []
        for it in cur["items"]:
            payload.append({"id": it["id"], "article_id": it.get("article_id") or "", "title": it.get("title") or "",
                            "type": it.get("type") or "", "duration_sec": it.get("duration_sec") or 0,
                            "status": it.get("status") or "대기", "skipped": bool(it.get("skipped"))})
        payload.append({"id": "it_copy_art", "article_id": a1["id"], "status": "대기"})
        payload.append({"id": "it_copy_custom", "title": "타이틀 5초", "type": "타이틀", "duration_sec": 5, "status": "대기"})
        res = self.s.save_cuesheet(self.today, "news1", {"items": payload}, ADMIN)
        ids = [x["id"] for x in res["items"]]
        self.assertEqual(ids, ["it_orig", cur["items"][1]["id"], "it_copy_art", "it_copy_custom"])
        self.assertTrue(res["items"][2]["article_id"] == a1["id"])
        self.assertEqual(res["items"][2]["title"], "복제 원본")
        self.assertEqual(res["items"][3]["title"], "타이틀 5초")


# ═══════════════════════════════════════════════════════════════════
# 4) HTTP — gzip · ETag/304 · SSE 비압축
# ═══════════════════════════════════════════════════════════════════
class HttpV219Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v219_http_")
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
        _, b = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        cls.adm = b["token"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def _req(self, path, headers=None):
        req = urllib.request.Request(self.base + path, method="GET")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_01_gzip_and_etag_304_for_static(self):
        orig = open(os.path.join(DOCS, "app.js"), "rb").read()
        st, h, body = self._req("/app.js", {"Accept-Encoding": "gzip, deflate"})
        self.assertEqual(st, 200)
        self.assertEqual(h.get("Content-Encoding"), "gzip")
        self.assertIn("Accept-Encoding", h.get("Vary", ""))
        self.assertEqual(int(h["Content-Length"]), len(body))
        self.assertLess(len(body), len(orig) * 0.6)
        self.assertEqual(gzip.decompress(body), orig)
        etag = h.get("ETag")
        self.assertTrue(etag)
        # 같은 ETag 로 재요청 → 304(본문 없음)
        st2, h2, body2 = self._req("/app.js", {"Accept-Encoding": "gzip, deflate", "If-None-Match": etag})
        self.assertEqual(st2, 304)
        self.assertEqual(body2, b"")
        self.assertEqual(h2.get("Cache-Control"), "no-cache")
        # gzip 미지원 클라이언트 → 원본 그대로 + 압축 헤더 없음
        st3, h3, body3 = self._req("/app.js")
        self.assertEqual(st3, 200)
        self.assertIsNone(h3.get("Content-Encoding"))
        self.assertEqual(body3, orig)
        self.assertIn("Accept-Encoding", h3.get("Vary", ""))
        self.assertNotEqual(h3.get("ETag"), etag)   # 인코딩별 ETag 구분
        # CSS·SVG·HTML 도 압축 대상, PNG·ICO 는 비압축
        st, h, _ = self._req("/styles_v2.css", {"Accept-Encoding": "gzip"})
        self.assertEqual(h.get("Content-Encoding"), "gzip")
        st, h, _ = self._req("/icon.svg", {"Accept-Encoding": "gzip"})
        self.assertEqual(h.get("Content-Encoding"), "gzip")
        st, h, body = self._req("/assets/app_icon.png", {"Accept-Encoding": "gzip"})
        self.assertEqual(st, 200)
        self.assertIsNone(h.get("Content-Encoding"))
        self.assertTrue(body.startswith(b"\x89PNG"))

    def test_02_json_gzip_and_sse_not_gzipped(self):
        # 작은 응답은 압축하지 않지만 Vary 는 붙인다
        st, h, _ = self._req("/api/health", {"Accept-Encoding": "gzip"})
        self.assertEqual(st, 200)
        self.assertIsNone(h.get("Content-Encoding"))
        self.assertIn("Accept-Encoding", h.get("Vary", ""))
        # 큰 JSON(/api/status)은 gzip
        st, h, body = self._req("/api/status?token=" + urllib.parse.quote(self.adm), {"Accept-Encoding": "gzip"})
        self.assertEqual(st, 200)
        if int(h.get("Content-Length", "0")) > 100 or h.get("Content-Encoding") == "gzip":
            pass
        # 상태 응답은 1KB 이상이라 gzip 이어야 한다
        self.assertEqual(h.get("Content-Encoding"), "gzip", (st, h))
        data = json.loads(gzip.decompress(body))
        self.assertTrue(data.get("ok", True) or "version" in data)
        # SSE /api/events — 절대 gzip·버퍼링하지 않는다
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        try:
            conn.request("GET", "/api/events?token=" + urllib.parse.quote(self.adm),
                         headers={"Accept-Encoding": "gzip"})
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.getheader("Content-Type", "").startswith("text/event-stream"))
            self.assertIsNone(resp.getheader("Content-Encoding"))
            line1 = resp.fp.readline()
            line2 = resp.fp.readline()
            self.assertIn(b"retry:", line1)
            self.assertIn(b"data:", line2)
            self.assertIn(b"hello", line2)
        finally:
            conn.close()


# ═══════════════════════════════════════════════════════════════════
# 5) Playwright — 우클릭 메뉴 · 실행 취소 · SKIP · 편성됨 · 시간 오차 바
# ═══════════════════════════════════════════════════════════════════
class V219BrowserTest(unittest.TestCase):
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
        cls.data = tempfile.mkdtemp(prefix="nd_v219_ui_")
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

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    # ── 도우미 ──
    def cue(self):
        return self.api.call(f"/api/cuesheets/{TODAY}/news1", token=self.adm)[1]["cuesheet"]

    @staticmethod
    def login_desk(page, base):
        page.goto(base + "/", wait_until="networkidle")
        page.wait_for_timeout(300)
        if page.locator('#login-mode button[data-mode="admin"]').is_visible():
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "1234")
            page.click('#login-admin button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)

    @staticmethod
    def open_cuesheet(page):
        page.click('#mainnav button[data-view="cuesheet"]')
        page.wait_for_selector("#rundown-list .ritem", timeout=15000)
        page.wait_for_timeout(500)

    @staticmethod
    def clear_selection(page):
        page.evaluate("() => { try { const s = getSelection(); if (s) s.removeAllRanges(); } catch (e) {} }")

    @staticmethod
    def row_titles(page, sel="#rundown-list .ritem"):
        return page.evaluate(f"""() => Array.from(document.querySelectorAll('{sel}')).map(r => {{
            const t = r.querySelector('.rtitle') || r.querySelector('td.title');
            return t ? t.innerText.replace(/\\s+/g, ' ').trim() : '';
        }})""")

    def right_click_locator(self, page, locator, fx=0.5, fy=0.5):
        locator.scroll_into_view_if_needed()
        bb = locator.bounding_box()
        page.mouse.click(bb["x"] + bb["width"] * fx, bb["y"] + bb["height"] * fy, button="right")
        page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
        page.wait_for_timeout(160)

    def menu_click(self, page, locator, label, fx=0.5, fy=0.5):
        self.right_click_locator(page, locator, fx, fy)
        btn = page.locator("#nd-ctx-menu button.nd-ctx-item", has_text=label).first
        btn.wait_for(state="visible", timeout=3000)
        btn.click()
        page.wait_for_timeout(80)

    def wait_rows(self, page, n, timeout=8000):
        page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {n}", timeout=timeout)

    def wait_b4_rows(self, page, n, timeout=8000):
        page.wait_for_function(f"() => document.querySelectorAll('#b4-pages tr.b4-row').length === {n}", timeout=timeout)

    # ── 테스트 1: 기본 편집 — 우클릭 메뉴·단축키·실행 취소·SKIP·시간 오차·편성됨 ──
    def test_01_basic_context_undo_skip_delta_badge(self):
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
                self.open_cuesheet(page)
                page.evaluate("""() => {
                  window.__ctxLog = [];
                  document.addEventListener('contextmenu', (e) => {
                    window.__ctxLog.push({ prevented: e.defaultPrevented, tag: e.target.tagName,
                                            cls: String(e.target.className || '').slice(0, 60) });
                  });
                  window.__keyLog = [];
                  document.addEventListener('keydown', (e) => {
                    window.__keyLog.push({ key: e.key, ctrl: e.ctrlKey, alt: e.altKey, prevented: e.defaultPrevented });
                  });
                }""")

                cue0 = self.cue()
                items0 = cue0["items"]
                rows0 = len(items0)
                self.assertGreater(rows0, 5)
                self.assertEqual(page.locator("#rundown-list .ritem").count(), rows0)
                used0_text = page.inner_text("#cd-sum").strip()
                used0_sec = int(used0_text.split(":")[0]) * 60 + int(used0_text.split(":")[1])
                self.assertEqual(used0_text, mmss(cue0["used_duration_sec"]))
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "none")
                self.assertIn("목표 미설정", page.inner_text("#cd-val"))
                self.assertEqual(page.inner_text("#cd-skip").strip(), "SKIP 0건")
                self.assertTrue(page.locator("#cue-undo-btn").is_disabled())
                self.assertTrue(page.locator("#cue-delta-undo").is_disabled())

                # ① 목표 = 현재 합계 → 딱 맞음(exact)
                page.fill("#cue-target", used0_text)
                page.press("#cue-target", "Tab")
                page.wait_for_function("() => document.querySelector('#cue-delta-bar').dataset.state === 'exact'", timeout=6000)
                self.assertEqual(page.inner_text("#cd-val").strip(), "딱 맞음")
                self.assertEqual(page.inner_text("#cd-target").strip(), used0_text)
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "exact")
                self.assertEqual(self.cue()["target_sec"], used0_sec)
                # 목표를 20초 낮추면 빨간 초과(+00:20) → 다시 맞추면 딱 맞음
                page.fill("#cue-target", mmss(used0_sec - 20))
                page.press("#cue-target", "Tab")
                page.wait_for_function("() => document.querySelector('#cue-delta-bar').dataset.state === 'over'", timeout=6000)
                self.assertEqual(page.inner_text("#cd-val").strip(), "+00:20 초과")
                over_bg = page.evaluate("() => getComputedStyle(document.querySelector('#cue-delta-bar')).backgroundColor")
                self.assertEqual(over_bg, "rgb(254, 226, 226)")
                page.fill("#cue-target", used0_text)
                page.press("#cue-target", "Tab")
                page.wait_for_function("() => document.querySelector('#cue-delta-bar').dataset.state === 'exact'", timeout=6000)
                self.assertEqual(page.inner_text("#cd-val").strip(), "딱 맞음")

                # ② 기본 편집 행 우클릭 메뉴 — 항목·색·뷰포트 안쪽·기본 동작 막음
                self.clear_selection(page)
                row1_title = self.row_titles(page)[1]
                row1_rtitle = page.locator("#rundown-list .ritem").nth(1).locator(".rtitle")
                self.right_click_locator(page, row1_rtitle)
                menu_text = page.inner_text("#nd-ctx-menu")
                for label in ("위에 빈 줄 추가", "아래에 빈 줄 추가", "복제", "위로 이동", "아래로 이동",
                              "SKIP(보류) 표시", "행 상세 편집…", "기사 수정", "E-VCR 클립", "삭제"):
                    self.assertIn(label, menu_text, menu_text)
                self.assertTrue("기사 선택" in menu_text)
                geo = page.evaluate("""() => {
                  const el = document.querySelector('#nd-ctx-menu');
                  const r = el.getBoundingClientRect();
                  const cs = getComputedStyle(el);
                  const del = el.querySelector('.nd-ctx-item.danger');
                  return { x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight,
                           bg: cs.backgroundColor, color: cs.color, danger: del ? getComputedStyle(del).color : '',
                           role: el.getAttribute('role'), items: el.querySelectorAll('button.nd-ctx-item').length };
                }""")
                self.assertEqual(geo["role"], "menu")
                self.assertGreaterEqual(geo["items"], 10)
                self.assertGreaterEqual(geo["x"], 7.5)
                self.assertGreaterEqual(geo["y"], 7.5)
                self.assertLessEqual(geo["x"] + geo["w"], geo["vw"] - 7.5)
                self.assertLessEqual(geo["y"] + geo["h"], geo["vh"] - 7.5)
                self.assertEqual(geo["bg"], "rgb(255, 255, 255)")
                self.assertIn("rgb(185, 28, 28)", geo["danger"])
                log = page.evaluate("() => window.__ctxLog[window.__ctxLog.length - 1]")
                self.assertTrue(log["prevented"], "행 우클릭은 앱 메뉴가 브라우저 기본 메뉴를 막아야 합니다")
                page.screenshot(path=os.path.join(SHOTS, "an_v219_ctx_basic_1920.png"))
                # Escape 로 닫힘
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
                # 우클릭으로 선택된 행은 키보드 단축키 대상이 된다
                self.assertEqual(page.locator("#rundown-list .ritem.sel").get_attribute("data-idx"), "1")

                # ③ 위에 빈 줄 추가 → Ctrl+Z 되돌리기 → Ctrl+Y 재실행 → Ctrl+Z
                self.menu_click(page, page.locator("#rundown-list .ritem").nth(1).locator(".rtitle"), "위에 빈 줄 추가")
                self.wait_rows(page, rows0 + 1)
                info = page.evaluate("""() => {
                  const r = document.querySelectorAll('#rundown-list .ritem')[1];
                  return { ph: r.classList.contains('placeholder'), text: r.innerText.replace(/\\s+/g, ' ').trim(),
                           sel: r.classList.contains('sel') };
                }""")
                self.assertTrue(info["ph"], info)
                self.assertIn("빈 줄", info["text"])
                self.assertTrue(info["sel"])
                self.assertFalse(page.locator("#cue-undo-btn").is_disabled())
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)
                self.assertTrue(page.locator("#cue-undo-btn").is_disabled())
                page.keyboard.press("Control+y")
                self.wait_rows(page, rows0 + 1)
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)

                # ④ 아래에 빈 줄 추가 → 되돌리기
                self.menu_click(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"), "아래에 빈 줄 추가")
                self.wait_rows(page, rows0 + 1)
                ph_idx = page.evaluate("""() => Array.from(document.querySelectorAll('#rundown-list .ritem')).findIndex(r => r.classList.contains('placeholder'))""")
                self.assertEqual(ph_idx, 1)
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)

                # ⑤ 복제 → 되돌리기
                titles_before = self.row_titles(page)
                self.menu_click(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"), "복제")
                self.wait_rows(page, rows0 + 1)
                titles_dup = self.row_titles(page)
                self.assertEqual(titles_dup[1], titles_before[0])
                self.assertEqual(titles_dup[0], titles_before[0])
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)
                self.assertEqual(self.row_titles(page), titles_before)

                # ⑥ 위로/아래로 이동 (메뉴 + Alt+↑/↓)
                t_before = self.row_titles(page)
                self.menu_click(page, page.locator("#rundown-list .ritem").nth(2).locator(".rtitle"), "위로 이동")
                page.wait_for_function(f"() => (document.querySelectorAll('#rundown-list .ritem')[1].querySelector('.rtitle')||{{}}).innerText.includes({json.dumps(t_before[2][:12])})", timeout=5000)
                t_moved = self.row_titles(page)
                self.assertEqual(t_moved[1], t_before[2])
                self.assertEqual(t_moved[2], t_before[1])
                page.keyboard.press("Alt+ArrowDown")
                page.wait_for_function(f"() => (document.querySelectorAll('#rundown-list .ritem')[2].querySelector('.rtitle')||{{}}).innerText.includes({json.dumps(t_before[2][:12])})", timeout=5000)
                self.assertEqual(self.row_titles(page), t_before)

                # ⑦ Ctrl+D 복제 → Ctrl+Z
                page.keyboard.press("Control+d")
                self.wait_rows(page, rows0 + 1)
                t_dup2 = self.row_titles(page)
                self.assertEqual(t_dup2[3], t_before[2])
                log = page.evaluate("() => window.__keyLog[window.__keyLog.length - 1]")
                self.assertTrue(log["prevented"])
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)

                # ⑧ Delete 키 삭제 → 편성됨 배지 해제 → Ctrl+Z 복원(배지·합계·딱 맞음 복귀)
                art_idx = next(i for i, it in enumerate(self.cue()["items"]) if it.get("article_id"))
                art_item = self.cue()["items"][art_idx]
                art_id = art_item["article_id"]
                art_title = art_item["title"]
                # 우클릭으로 선택 후 Escape (메뉴 닫음) → Delete
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(art_idx).locator(".rtitle"))
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
                self.assertEqual(page.evaluate("() => document.querySelector('#rundown-list .ritem.sel').dataset.idx"), str(art_idx))
                page.keyboard.press("Delete")
                self.wait_rows(page, rows0 - 1)
                self.assertNotIn(art_title, self.row_titles(page))
                page.wait_for_timeout(250)
                used_after_del = self.cue()["used_duration_sec"]
                self.assertEqual(page.inner_text("#cd-sum").strip(), mmss(used_after_del))
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "under")
                self.assertEqual(page.inner_text("#cd-val").strip(), "-" + mmss(used0_sec - used_after_del) + " 여유")
                badge_state = page.evaluate(f"""() => {{
                  const el = document.querySelector('#pick-list .pickitem[data-id="{art_id}"]');
                  if (!el) return null;
                  return {{ used: el.classList.contains('used'), badge: !!el.querySelector('.pk-used'),
                            text: (el.querySelector('.pk-used') || {{}}).textContent || '',
                            hasAdd: !!el.querySelector('.pk-add') }};
                }}""")
                self.assertIsNotNone(badge_state)
                self.assertFalse(badge_state["used"])
                self.assertFalse(badge_state["badge"])
                self.assertTrue(badge_state["hasAdd"])
                # Ctrl+Z → 행 복원 + 편성됨 배지 + 합계 + 딱 맞음
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)
                page.wait_for_timeout(250)
                self.assertIn(art_title, self.row_titles(page))
                self.assertEqual(page.inner_text("#cd-sum").strip(), used0_text)
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "exact")
                badge_state = page.evaluate(f"""() => {{
                  const el = document.querySelector('#pick-list .pickitem[data-id="{art_id}"]');
                  if (!el) return null;
                  return {{ used: el.classList.contains('used'), badge: !!el.querySelector('.pk-used'),
                            text: (el.querySelector('.pk-used') || {{}}).textContent.trim(),
                            hasAdd: !!el.querySelector('.pk-add') }};
                }}""")
                self.assertTrue(badge_state["used"])
                self.assertTrue(badge_state["badge"])
                self.assertEqual(badge_state["text"], "편성됨")
                self.assertFalse(badge_state["hasAdd"])

                # ⑨ 메뉴 삭제 → Ctrl+Z
                first_title = self.row_titles(page)[0]
                self.menu_click(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"), "삭제")
                self.wait_rows(page, rows0 - 1)
                self.assertNotIn(first_title, self.row_titles(page))
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0)
                self.assertEqual(self.row_titles(page)[0], first_title)

                # ⑩ SKIP(보류) 토글 — 행 표시·누적 제외·실방송/여유·편집 취소
                cur = self.cue()
                skip_idx = next(i for i, it in enumerate(cur["items"])
                                if (it.get("duration_sec") or 0) > 0 and i < len(cur["items"]) - 1)
                skip_item = cur["items"][skip_idx]
                dur = skip_item["duration_sec"]
                used_before = cur["used_duration_sec"]
                self.menu_click(page, page.locator("#rundown-list .ritem").nth(skip_idx).locator(".rtitle"), "SKIP(보류) 표시")
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem')[{skip_idx}].classList.contains('skipped')", timeout=6000)
                page.wait_for_timeout(250)
                skip_state = page.evaluate(f"""() => {{
                  const r = document.querySelectorAll('#rundown-list .ritem')[{skip_idx}];
                  const t = r.querySelector('.rtitle');
                  const bs = r.querySelectorAll('.rtime b');
                  return {{ cls: r.className, chip: (r.querySelector('.skipchip') || {{}}).textContent || '',
                           deco: getComputedStyle(t).textDecorationLine, opacity: parseFloat(getComputedStyle(r).opacity),
                           start: bs.length > 1 ? bs[1].textContent : '', title: t.innerText.trim() }};
                }}""")
                self.assertIn("skipped", skip_state["cls"])
                self.assertEqual(skip_state["chip"].strip(), "SKIP")
                self.assertIn("line-through", skip_state["deco"])
                self.assertLess(skip_state["opacity"], 0.95)
                cum_state = page.evaluate(f"""() => {{
                  const rows = document.querySelectorAll('#rundown-list .ritem');
                  const b = i => {{ const bs = rows[i].querySelectorAll('.rtime b'); return bs.length > 1 ? bs[1].textContent.trim() : ''; }};
                  return {{ skipStart: b({skip_idx}), nextStart: b({skip_idx + 1}) }};
                }}""")
                self.assertEqual(cum_state["skipStart"], cum_state["nextStart"], cum_state)
                self.assertEqual(page.inner_text("#cd-sum").strip(), mmss(used_before - dur))
                self.assertEqual(page.inner_text("#cd-skip").strip(), "SKIP 1건 제외")
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "under")
                self.assertEqual(page.inner_text("#cd-val").strip(), "-" + mmss(dur) + " 여유")
                self.assertTrue(self.cue()["items"][skip_idx]["skipped"])
                # 메뉴에 'SKIP(보류) 해제' 와 체크 표시
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(skip_idx).locator(".rtitle"))
                self.assertIn("SKIP(보류) 해제", page.inner_text("#nd-ctx-menu"))
                self.assertEqual(page.locator("#nd-ctx-menu button.nd-ctx-item.checked").count(), 1)
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
                # Ctrl+Z → SKIP 해제(딱 맞음), Ctrl+Y → 다시 SKIP(여유)
                page.keyboard.press("Control+z")
                page.wait_for_function(f"() => !document.querySelectorAll('#rundown-list .ritem')[{skip_idx}].classList.contains('skipped')", timeout=6000)
                page.wait_for_timeout(200)
                self.assertEqual(page.inner_text("#cd-sum").strip(), used0_text)
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "exact")
                self.assertEqual(page.inner_text("#cd-skip").strip(), "SKIP 0건")
                page.keyboard.press("Control+y")
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem')[{skip_idx}].classList.contains('skipped')", timeout=6000)
                page.wait_for_timeout(200)
                self.assertEqual(page.inner_text("#cd-sum").strip(), mmss(used_before - dur))
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "under")
                self.assertEqual(self.cue()["target_sec"], used0_sec, "before-save target")

                # ⑪ Ctrl+S 저장 — 입력칸 밖에서만 가로채고, 입력칸 안에서는 기본 동작 유지
                #  (검색 입력칸 안 Ctrl+Z 는 브라우저 기본 텍스트 되돌리기 — 앱이 preventDefault 하지 않음)
                page.click("#pick-q")
                page.keyboard.type("검색시험")
                page.keyboard.press("Control+z")
                klog = page.evaluate("() => window.__keyLog[window.__keyLog.length - 1]")
                self.assertFalse(klog["prevented"], "입력칸 안 Ctrl+Z 는 가로채면 안 됩니다")
                page.fill("#pick-q", "")
                page.wait_for_timeout(300)
                page.fill("#cue-title", "v2.1.9 저장 시험")
                page.click("#cue-headline")   # 편집칸 밖으로 포커스 (blur change 저장 토스트가 먼저 뜸)
                page.wait_for_timeout(450)
                self.assertEqual(self.cue()["target_sec"], used0_sec, "after-title-change target input=" + page.input_value("#cue-target"))
                page.keyboard.press("Control+s")
                page.wait_for_function("() => { const t = document.querySelector('#toast'); return t && t.textContent.trim() === '큐시트를 저장했습니다.'; }", timeout=5000)
                klog = page.evaluate("() => window.__keyLog[window.__keyLog.length - 1]")
                self.assertTrue(klog["prevented"])
                self.assertEqual(self.cue()["title"], "v2.1.9 저장 시험")
                self.assertEqual(self.cue()["target_sec"], used0_sec, page.input_value("#cue-target"))

                # ⑫ 새로고침 뒤에도 SKIP·목표·여유 유지 + 스크린샷 (b)
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#app:visible", timeout=15000)
                self.open_cuesheet(page)
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem.skipped').length === 1", timeout=8000)
                self.assertEqual(page.inner_text("#cd-sum").strip(), mmss(used_before - dur))
                self.assertEqual(page.inner_text("#cd-skip").strip(), "SKIP 1건 제외")
                self.assertEqual(page.get_attribute("#cue-delta-bar", "data-state"), "under")
                self.assertEqual(page.inner_text("#cd-target").strip(), used0_text)
                self.assertIn("여유", page.inner_text("#cd-val"))
                self.assertTrue(page.locator("#pick-list .pickitem.used .pk-used").count() >= 1)
                # 왼쪽 풀을 아래로 스크롤해 '편성됨' 배지가 보이게 한 뒤 스크린샷
                page.evaluate("() => { const el = document.querySelector('#pick-list'); el.scrollTop = el.scrollHeight; }")
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_v219_delta_skip_badge_1920.png"))
                page.evaluate("() => { const el = document.querySelector('#pick-list'); el.scrollTop = 0; }")

                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()

    # ── 테스트 2: B4 편집 우클릭·내용 편집칸 기본 메뉴 보존·기사 목록 메뉴·다크 테마 ──
    def test_02_b4_native_article_dark(self):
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
                self.open_cuesheet(page)
                page.evaluate("""() => {
                  window.__ctxLog = [];
                  document.addEventListener('contextmenu', (e) => {
                    window.__ctxLog.push({ prevented: e.defaultPrevented, tag: e.target.tagName,
                                            cls: String(e.target.className || '').slice(0, 60) });
                  });
                }""")
                cue = self.cue()
                # 단독 실행해도 같은 상태가 되도록 — SKIP 1건과 목표 시간을 맞춰 둔다(앞 테스트와 공유 가능)
                if not any(it.get("skipped") for it in cue["items"]):
                    live = sum(it["duration_sec"] for it in cue["items"]
                               if it.get("status") != "SKIP" and not it.get("float") and not it.get("skipped"))
                    target = cue.get("target_sec") or live
                    skip_idx0 = next(i for i, it in enumerate(cue["items"])
                                     if i < len(cue["items"]) - 1 and it["duration_sec"] > 0)
                    self.api.call(f"/api/cuesheets/{TODAY}/news1/items/{cue['items'][skip_idx0]['id']}/flags",
                                  "POST", {"skipped": True}, self.adm)
                    self.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {"target_sec": target}, self.adm)
                    cue = self.cue()
                rows0 = len(cue["items"])
                skipped_count0 = sum(1 for it in cue["items"] if it.get("skipped"))
                self.assertEqual(skipped_count0, 1)

                # ① B4 인쇄지 편집 모드 — 행 우클릭 메뉴
                page.click('#cue-mode-toggle button[data-cue-mode="b4"]')
                page.wait_for_selector("#b4-pages .page", timeout=10000)
                page.wait_for_timeout(500)
                self.assertEqual(page.locator("#b4-pages tr.b4-row").count(), rows0)
                self.assertEqual(page.locator("#b4-pages tr.b4-row.skipped").count(), 1)
                self.assertEqual(page.locator("#b4-pages tr.b4-row.skipped .brk-skip").inner_text().strip(), "SKIP")
                self.assertEqual(page.inner_text("#cd-sum").strip(), mmss(cue["used_duration_sec"]))
                self.assertTrue(page.locator("#cue-delta-bar").is_visible())

                # 편집 가능한 셀(비고 contenteditable) 우클릭은 브라우저 기본 메뉴 유지
                self.clear_selection(page)
                note_cell = page.locator("#b4-pages tr.b4-row td.note [contenteditable='true']").first
                bb = note_cell.bounding_box()
                page.mouse.click(bb["x"] + bb["width"] * 0.5, bb["y"] + bb["height"] * 0.5, button="right")
                page.wait_for_timeout(250)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden(), "contenteditable 안 우클릭은 기본 메뉴 유지")
                log = page.evaluate("() => window.__ctxLog[window.__ctxLog.length - 1]")
                self.assertFalse(log["prevented"])
                self.assertEqual(log["tag"], "DIV")

                # B4 행(편집 칸이 아닌 VIDEO 칸) 우클릭 → 행 메뉴
                vid_cell = page.locator("#b4-pages tr.b4-row").nth(1).locator("td.vid")
                self.right_click_locator(page, vid_cell)
                menu_text = page.inner_text("#nd-ctx-menu")
                for label in ("위에 빈 줄 추가", "아래에 빈 줄 추가", "복제", "위로 이동", "아래로 이동",
                              "SKIP(보류) 표시", "기사 선택/변경…", "행 상세 편집…", "삭제"):
                    self.assertIn(label, menu_text, menu_text)
                self.assertEqual(page.locator("#nd-ctx-menu button.nd-ctx-item.checked").count(), 0)
                log = page.evaluate("() => window.__ctxLog[window.__ctxLog.length - 1]")
                self.assertTrue(log["prevented"])
                page.screenshot(path=os.path.join(SHOTS, "an_v219_ctx_b4_1920.png"))
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)

                # B4 메뉴: 아래에 빈 줄 추가 → 복제 → 위로 이동 → 되돌리기
                self.menu_click(page, page.locator("#b4-pages tr.b4-row").nth(1).locator("td.vid"), "아래에 빈 줄 추가")
                self.wait_b4_rows(page, rows0 + 1)
                self.assertTrue(page.evaluate("""() => Array.from(document.querySelectorAll('#b4-pages tr.b4-row')).some(r => r.innerText.includes('빈 줄'))"""))
                page.keyboard.press("Control+z")
                self.wait_b4_rows(page, rows0)
                first_b4_title = page.locator("#b4-pages tr.b4-row").nth(0).locator("td.title").inner_text().strip()
                self.menu_click(page, page.locator("#b4-pages tr.b4-row").nth(0).locator("td.vid"), "복제")
                self.wait_b4_rows(page, rows0 + 1)
                self.assertIn(first_b4_title[:10], page.locator("#b4-pages tr.b4-row").nth(1).locator("td.title").inner_text())
                page.keyboard.press("Control+z")
                self.wait_b4_rows(page, rows0)
                t_b4_before = [page.locator("#b4-pages tr.b4-row").nth(i).locator("td.title").inner_text().strip() for i in range(3)]
                self.menu_click(page, page.locator("#b4-pages tr.b4-row").nth(2).locator("td.vid"), "위로 이동")
                page.wait_for_timeout(300)
                t_b4_moved = [page.locator("#b4-pages tr.b4-row").nth(i).locator("td.title").inner_text().strip() for i in range(3)]
                self.assertEqual(t_b4_moved[1], t_b4_before[2])
                self.assertEqual(t_b4_moved[2], t_b4_before[1])

                # B4 에서 SKIP 토글 → 빨간 줄·SKIP 배지·누적 제외, Ctrl+Z 되돌리기
                cur = self.cue()
                # 방금 위로 이동한 행(원래 2번)이 선택된 상태
                skip2_idx = next(i for i, it in enumerate(cur["items"])
                                 if i < len(cur["items"]) - 1 and not it.get("skipped") and (it.get("duration_sec") or 0) > 0)
                self.menu_click(page, page.locator("#b4-pages tr.b4-row").nth(skip2_idx).locator("td.vid"), "SKIP(보류) 표시")
                page.wait_for_function(f"() => document.querySelectorAll('#b4-pages tr.b4-row')[{skip2_idx}].classList.contains('skipped')", timeout=6000)
                page.wait_for_timeout(250)
                self.assertEqual(page.locator("#b4-pages tr.b4-row.skipped").count(), 2)
                self.assertEqual(page.locator("#b4-pages tr.b4-row.skipped .brk-skip").count(), 2)
                cur2 = self.cue()
                sk = cur2["items"][skip2_idx]
                nxt = cur2["items"][skip2_idx + 1]
                self.assertTrue(sk["skipped"])
                self.assertEqual(sk["start_offset"], nxt["start_offset"])
                cum_text = page.locator("#b4-pages tr.b4-row").nth(skip2_idx).locator("td.cum").inner_text().strip()
                self.assertEqual(cum_text, mmss(sk["start_offset"]))
                self.assertEqual(page.inner_text("#cd-sum").strip(), mmss(cur2["used_duration_sec"]))
                self.assertEqual(page.inner_text("#cd-skip").strip(), "SKIP 2건 제외")
                page.keyboard.press("Control+z")
                page.wait_for_function(f"() => !document.querySelectorAll('#b4-pages tr.b4-row')[{skip2_idx}].classList.contains('skipped')", timeout=6000)
                page.wait_for_timeout(200)
                self.assertEqual(page.locator("#b4-pages tr.b4-row.skipped").count(), 1)
                self.assertEqual(page.inner_text("#cd-skip").strip(), "SKIP 1건 제외")

                # B4 메뉴 삭제 → Ctrl+Z 복원
                self.menu_click(page, page.locator("#b4-pages tr.b4-row").nth(0).locator("td.vid"), "삭제")
                self.wait_b4_rows(page, rows0 - 1)
                page.keyboard.press("Control+z")
                self.wait_b4_rows(page, rows0)

                # ② 기본 편집으로 돌아와 입력칸·텍스트 선택 기본 메뉴 보존 확인
                page.click('#cue-mode-toggle button[data-cue-mode="basic"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=8000)
                page.wait_for_timeout(300)
                # 시간 오차 바가 스크롤 중 상단(BACK-TIMING 바 아래)에 고정되는지
                page.evaluate("() => window.scrollTo(0, 900)")
                page.wait_for_timeout(250)
                sticky = page.evaluate("""() => { const r = document.querySelector('#cue-delta-bar').getBoundingClientRect();
                  const b = document.querySelector('#bt-bar').getBoundingClientRect();
                  return { top: r.top, bottom: r.bottom, btBottom: b.bottom, vh: innerHeight }; }""")
                self.assertGreaterEqual(sticky["top"], 150, sticky)
                self.assertLessEqual(sticky["top"], 180, sticky)
                self.assertGreaterEqual(sticky["top"], sticky["btBottom"] - 2, sticky)
                self.assertLess(sticky["bottom"], sticky["vh"], sticky)
                page.evaluate("() => window.scrollTo(0, 0)")
                page.wait_for_timeout(250)
                self.clear_selection(page)
                # <input> 안 우클릭 → 기본 메뉴 유지
                inp = page.locator("#cue-title")
                bb = inp.bounding_box()
                page.mouse.click(bb["x"] + bb["width"] * 0.5, bb["y"] + bb["height"] * 0.5, button="right")
                page.wait_for_timeout(200)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden())
                log = page.evaluate("() => window.__ctxLog[window.__ctxLog.length - 1]")
                self.assertFalse(log["prevented"])
                self.assertEqual(log["tag"], "INPUT")
                # <textarea> 는 기사 작성 편집기에서 확인
                # 텍스트를 드래그 선택한 상태 → 기본 복사 메뉴 유지
                page.evaluate("""() => {
                  const el = document.querySelector('#cue-headline strong');
                  const r = document.createRange(); r.selectNodeContents(el);
                  const s = getSelection(); s.removeAllRanges(); s.addRange(r);
                }""")
                hb = page.locator("#cue-headline strong").bounding_box()
                page.mouse.click(hb["x"] + 20, hb["y"] + hb["height"] * 0.5, button="right")
                page.wait_for_timeout(200)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden(), "텍스트 선택 중엔 기본 메뉴 유지")
                log = page.evaluate("() => window.__ctxLog[window.__ctxLog.length - 1]")
                self.assertFalse(log["prevented"])
                self.clear_selection(page)

                # 메뉴 닫기 — 키보드 탐색(↑↓/Esc)·바깥 왼쪽 클릭·스크롤·창 blur
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"))
                page.wait_for_timeout(120)
                f0 = page.evaluate("() => (document.activeElement && document.activeElement.textContent || '').trim()")
                page.keyboard.press("ArrowDown")
                f1 = page.evaluate("() => (document.activeElement && document.activeElement.textContent || '').trim()")
                self.assertNotEqual(f0, f1, "↑↓ 키로 메뉴 항목 포커스가 움직여야 합니다")
                self.assertTrue(f1)
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"))
                hb2 = page.locator("#cue-headline").bounding_box()
                page.mouse.click(hb2["x"] + hb2["width"] * 0.9, hb2["y"] + hb2["height"] * 0.5)
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"))
                page.mouse.wheel(0, 500)
                page.wait_for_timeout(300)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden(), "스크롤하면 메뉴가 닫혀야 합니다")
                page.evaluate("() => window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"))
                page.evaluate("() => window.dispatchEvent(new Event('blur'))")
                page.wait_for_timeout(200)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden(), "창 blur 시 메뉴가 닫혀야 합니다")

                # ③ 기사함 우클릭 메뉴 + 미리보기 동작
                page.click('#mainnav button[data-view="articles"]')
                page.wait_for_selector("#article-list .acard", timeout=10000)
                page.wait_for_timeout(300)
                self.clear_selection(page)
                card = page.locator("#article-list .acard").first
                card_title = card.locator(".title").inner_text().strip()
                self.right_click_locator(page, card, 0.5, 0.35)
                amenu = page.inner_text("#nd-ctx-menu")
                for label in ("열기 / 수정", "미리보기", "큐시트에 추가", "복제 (복사해 새 기사)", "CG 의뢰…", "승인", "반려…"):
                    self.assertIn(label, amenu, amenu)
                # 메뉴 뷰포트 안쪽
                geo = page.evaluate("""() => { const r = document.querySelector('#nd-ctx-menu').getBoundingClientRect();
                  return { x: r.x, y: r.y, r: r.right, b: r.bottom, vw: innerWidth, vh: innerHeight }; }""")
                self.assertLessEqual(geo["r"], geo["vw"] - 7.5)
                self.assertLessEqual(geo["b"], geo["vh"] - 7.5)
                page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="미리보기").first.click()
                page.wait_for_timeout(400)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden())
                self.assertIn(card_title[:12], page.inner_text("#art-preview-body"))

                # 기사함 메뉴 '큐시트에 추가' → 큐에 편성 → 큐시트로 가서 Ctrl+Z 되돌리기
                cue_now = self.cue()
                used_ids = {it.get("article_id") for it in cue_now["items"]}
                arts = self.api.call("/api/articles?status=approved", token=self.adm)[1]["articles"]
                cand = next(a for a in arts if a["id"] not in used_ids)
                self.clear_selection(page)
                self.menu_click(page, page.locator(f'#article-list .acard[data-id="{cand["id"]}"]'), "큐시트에 추가", 0.5, 0.35)
                page.wait_for_timeout(600)
                self.assertIn(cand["id"], {it.get("article_id") for it in self.cue()["items"]})
                # 왼쪽 기사 풀에 '편성됨' 배지가 즉시 붙는다
                self.assertTrue(page.evaluate(f"""() => {{
                  const el = document.querySelector('#pick-list .pickitem[data-id="{cand['id']}"]');
                  return !!(el && el.classList.contains('used') && el.querySelector('.pk-used')); }}"""))
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=10000)
                page.wait_for_timeout(400)
                page.click("#cue-headline")
                page.keyboard.press("Control+z")
                page.wait_for_timeout(650)
                self.assertNotIn(cand["id"], {it.get("article_id") for it in self.cue()["items"]})
                # 되돌리면 '편성됨' 배지도 사라진다
                self.assertTrue(page.evaluate(f"""() => {{
                  const el = document.querySelector('#pick-list .pickitem[data-id="{cand['id']}"]');
                  return !!(el && !el.classList.contains('used') && !el.querySelector('.pk-used')); }}"""))
                page.click('#mainnav button[data-view="articles"]')
                page.wait_for_selector("#article-list .acard", timeout=10000)
                page.wait_for_timeout(900)

                # ④ 화면 오른쪽 아래 끝 우클릭 → 메뉴가 뷰포트 안으로 보정
                page.mouse.click(1908, 1072, button="right")
                page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=3000)
                geo = page.evaluate("""() => { const r = document.querySelector('#nd-ctx-menu').getBoundingClientRect();
                  return { x: r.x, y: r.y, r: r.right, b: r.bottom, vw: innerWidth, vh: innerHeight }; }""")
                self.assertGreaterEqual(geo["x"], 7.5)
                self.assertGreaterEqual(geo["y"], 7.5)
                self.assertLessEqual(geo["r"], geo["vw"] - 7.5, geo)
                self.assertLessEqual(geo["b"], geo["vh"] - 7.5, geo)
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)

                # ⑤ 기사 편집기 <textarea> 안 우클릭은 기본 메뉴 유지
                page.locator("#article-list .acard").first.click()
                page.wait_for_selector("#editor:not(.hidden)", timeout=8000)
                page.wait_for_timeout(300)
                self.clear_selection(page)
                ta = page.locator("#ed-body")
                bb = ta.bounding_box()
                page.mouse.click(bb["x"] + bb["width"] * 0.5, bb["y"] + 40, button="right")
                page.wait_for_timeout(200)
                self.assertTrue(page.locator("#nd-ctx-menu").is_hidden())
                log = page.evaluate("() => window.__ctxLog[window.__ctxLog.length - 1]")
                self.assertFalse(log["prevented"])
                self.assertEqual(log["tag"], "TEXTAREA")
                page.click("#ed-close")
                if page.locator("#modal:not(.hidden)").count():
                    page.click("#modal-cancel")

                # ⑤b 공지 · 수신함 · CG 의뢰 목록 우클릭 메뉴
                self.api.call("/api/notices", "POST", {"title": "v2.1.9 공지 시험", "body": "공지 내용", "pinned": False}, self.adm)
                page.click('#mainnav button[data-view="notices"]')
                page.wait_for_selector("#notice-list .ncard", timeout=8000)
                page.wait_for_timeout(200)
                self.clear_selection(page)
                self.right_click_locator(page, page.locator("#notice-list .ncard").first, 0.5, 0.5)
                nt = page.inner_text("#nd-ctx-menu")
                for label in ("수정", "상단 고정", "삭제"):
                    self.assertIn(label, nt, nt)
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)

                self.api.call("/api/inbox", "POST", {"title": "v2.1.9 보도자료 시험", "body": "자료 내용", "sender": "시험처"}, self.adm)
                page.click('#mainnav button[data-view="inbox"]')
                page.wait_for_selector("#inbox-list .inbox-card", timeout=8000)
                page.wait_for_timeout(200)
                self.clear_selection(page)
                self.right_click_locator(page, page.locator("#inbox-list .inbox-card").first, 0.5, 0.5)
                ib = page.inner_text("#nd-ctx-menu")
                for label in ("기사 초안으로", "보관", "삭제"):
                    self.assertIn(label, ib, ib)
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)

                self.api.call("/api/cg-requests", "POST", {"title": "v2.1.9 CG 시험", "type": "그래픽", "body": "그래픽 의뢰 내용"}, self.adm)
                page.click('#mainnav button[data-view="cgrequests"]')
                page.wait_for_selector("#cg-list .cg-card", timeout=8000)
                page.wait_for_timeout(300)
                self.clear_selection(page)
                self.right_click_locator(page, page.locator("#cg-list .cg-card").first, 0.5, 0.5)
                cgm = page.inner_text("#nd-ctx-menu")
                for label in ("수정 의뢰…", "상태 →", "삭제"):
                    self.assertIn(label, cgm, cgm)
                page.keyboard.press("Escape")
                page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)

                # ⑥ 다크 테마 가독성 — 메뉴·시간 오차 바·SKIP 행
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=10000)
                page.wait_for_timeout(400)
                page.click('#theme-seg button[data-theme-set="dark"]')
                page.wait_for_timeout(200)
                self.assertEqual(page.get_attribute("html", "data-theme"), "dark")
                self.clear_selection(page)
                self.right_click_locator(page, page.locator("#rundown-list .ritem").nth(0).locator(".rtitle"))
                dark = page.evaluate("""() => {
                  const lum = (rgb) => { const m = String(rgb).match(/\\d+/g) || [0,0,0];
                    const [r,g,b] = m.slice(0,3).map(v => { v = Number(v)/255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); });
                    return 0.2126*r + 0.7152*g + 0.0722*b; };
                  const menu = document.querySelector('#nd-ctx-menu'); const ms = getComputedStyle(menu);
                  const item = menu.querySelector('.nd-ctx-item:not([disabled])'); const is = getComputedStyle(item);
                  const bar = document.querySelector('#cue-delta-bar'); const bs = getComputedStyle(bar);
                  const val = getComputedStyle(document.querySelector('#cd-val'));
                  const skip = document.querySelector('#rundown-list .ritem.skipped');
                  return { menuBg: ms.backgroundColor, menuFg: is.color, menuLumDiff: lum(is.color) - lum(ms.backgroundColor),
                           barBg: bs.backgroundColor, barFg: bs.color, barLumDiff: lum(bs.color) - lum(bs.backgroundColor),
                           valBg: val.backgroundColor, valFg: val.color, valLumDiff: lum(val.color) - lum(val.backgroundColor),
                           skipOpacity: skip ? parseFloat(getComputedStyle(skip).opacity) : 0 };
                }""")
                self.assertGreater(dark["menuLumDiff"], 0.35, dark)
                self.assertGreater(dark["barLumDiff"], 0.25, dark)
                self.assertGreater(dark["valLumDiff"], 0.25, dark)
                page.screenshot(path=os.path.join(SHOTS, "an_v219_dark_ctx_1920.png"))
                page.keyboard.press("Escape")
                page.click('#theme-seg button[data-theme-set="light"]')
                page.wait_for_timeout(200)

                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
