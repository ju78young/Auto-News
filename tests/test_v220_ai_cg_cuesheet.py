# -*- coding: utf-8 -*-
"""v2.2.0 — AI 문단·의미 검색(Ollama 우선 + SQLite FTS5 자동 폴백) · CG 절차 개편
(요청 → 작업중 → 완료 → 확인)·수정 메모·CG 홈 대시보드 · 저장 직후 CG 의뢰 알림 ·
큐시트 넘기기 3종(→/더블클릭 · 파란 삽입선 드래그 · 다중 체크 일괄 편성).

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v220_ai_cg_cuesheet.py -q
"""
from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import sqlite3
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "desktop"))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")

import ai_search      # noqa: E402
import store as store_mod   # noqa: E402
import server as server_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}
REPORTER = {"id": "u_rep", "name": "김기자", "role": "reporter",
            "perms": sorted(store_mod.ROLE_PERMS["reporter"])}
CG_ACTOR = {"id": "u_cg", "name": "박CG", "role": "cg", "perms": sorted(store_mod.ROLE_PERMS["cg"])}


def read_doc(name: str) -> str:
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def dead_url() -> str:
    """아무도 듣지 않는 로컬 포트 — Ollama 오프라인 재현용."""
    return f"http://127.0.0.1:{free_port()}"


def mmss(sec: int) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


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


def start_server(extra_env=None):
    data = tempfile.mkdtemp(prefix="nd_v220_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
    env.update(extra_env or {})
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
# 1) 정적 검사 — v2.2 자산 · UI 훅 · PII 0 · 버전
# ═══════════════════════════════════════════════════════════════════
class StaticV220Test(unittest.TestCase):
    def test_01_backend_assets(self):
        ai = open(os.path.join(ROOT, "desktop", "ai_search.py"), encoding="utf-8").read()
        for needle in ("USING fts5", "tokenize", "trigram", "article_index", "article_embeddings",
                       "article_id", "content_hash", "model", "OllamaClient", "/api/tags", "/api/embed",
                       "/api/embeddings", "DEFAULT_TIMEOUT = 1.5", "SEMANTIC_MIN", "HYBRID_AI_WEIGHT",
                       "def search(", "def status(", "def sync(", "<mark>", "html.escape"):
            self.assertIn(needle, ai, needle)
        cache = open(os.path.join(ROOT, "desktop", "local_cache.py"), encoding="utf-8").read()
        self.assertIn("ai_search", cache)
        self.assertIn("fts5", cache)
        srv = open(os.path.join(ROOT, "desktop", "server.py"), encoding="utf-8").read()
        for needle in ("import ai_search", "self.ai_search = ai_search_mod.AISearch",
                       "/api/articles/search/smart", "/api/ai/status", "items/batch",
                       "api_cue_add_batch", "VERSION = \"2.2.5\""):
            self.assertIn(needle, srv, needle)
        st = open(os.path.join(ROOT, "desktop", "store.py"), encoding="utf-8").read()
        for needle in ('CG_STATUSES = ["요청", "작업중", "완료", "확인"]',
                       'CG_LEGACY_STATUS = {"제작중": "작업중", "보류": "요청"}',
                       'def normalize_cg_status', '"cg": {"label": "CG 담당"',
                       '"cg_started": "CG 작업 시작"', '"cg_confirmed": "CG 확인 완료"',
                       'def add_cue_items', '"revision_note"', '"revision_log"'):
            self.assertIn(needle, st, needle)

    def test_02_frontend_assets(self):
        idx = read_doc("index.html")
        for needle in ('id="f-q-ai"', 'id="f-q-engine"', 'AI·문단', 'id="nav-cghome"',
                       'id="view-cghome"', 'id="cgh-kpis"', 'id="cgh-kpi-new"', 'id="cgh-kpi-work"',
                       'id="cgh-kpi-done"', 'id="cgh-kpi-today"', 'id="cgh-queue"', 'id="cgh-cue-list"',
                       'id="cg-prompt-toast"', 'id="cgp-send"', 'CG 의뢰서 바로 보내기',
                       '방금 저장한 기사에 필요한 CG 작업이 있나요?', 'id="cgp-skip"', 'id="cgp-mute"',
                       'id="cg-note-modal"', 'id="cgn-text"', 'id="pick-batch-bar"', 'id="pick-batch-go"',
                       'id="pick-batch-clear"', 'data-cg-status="작업중"', 'data-cg-status="확인"',
                       '<option value="cg">CG 담당</option>', '?v=2.2.5'):
            self.assertIn(needle, idx, needle)
        js = read_doc("app.js")
        for needle in ("async function loadAiStatus", "API.smartSearch", "AI 연결됨", "스마트 FTS5 검색",
                       "acard-snippet", "snippet_html", "const normCgStatus", "const loadCgHome = guard",
                       "function renderCgHome", "function cgStatusButtons", "function openCgNoteModal",
                       "function showCgPromptToast", "function bindCgPromptToast", "function openCgModalForArticleData",
                       "function bindCgNoteModal", "const insertArticleBelowSelected = guard",
                       "const insertSelectedBatch = guard", "function renderPickBatchBar", "dblclick",
                       "data-cgh-filter", "data-cgh-status", "data-cgh-note", "data-cgh-cue-item",
                       "isCgRole() ? 'cghome'"):
            self.assertIn(needle, js, needle)
        self.assertGreaterEqual(js.count("debounce("), 10)
        css = read_doc("styles_v2.css")
        for needle in (".cgh-kpis", ".cgh-grid", ".cgh-card", ".cg-prompt", ".acard-snippet",
                       ".pick-batch", ".pk-ins", ".pk-check", ".ai-toggle", ".ai-engine",
                       ".cg-badge.cg-confirm", "html[data-theme=\"dark\"] .cgh-card"):
            self.assertIn(needle, css, needle)

    def test_03_pii_zero_hits(self):
        bad_name = "".join(chr(c) for c in (0xC7A5, 0xC8FC, 0xC601))
        for rel in ("docs/index.html", "docs/app.js", "docs/sync.js", "docs/styles_v2.css",
                    "desktop/server.py", "desktop/store.py", "desktop/ai_search.py", "desktop/local_cache.py"):
            text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
            self.assertNotIn(bad_name, text, rel)


# ═══════════════════════════════════════════════════════════════════
# 2) AISearch 단위 — FTS5 한국어 문단 검색 · 스니펫 · 오프라인 폴백 · 동기화 · 재구축 · XSS
# ═══════════════════════════════════════════════════════════════════
class AISearchUnitTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="nd_v220_ai_")
        self.store = store_mod.Store(self.data)
        self.store.settings["ai"] = {"enabled": True, "ollama_url": dead_url(),
                                     "model": "bge-m3", "timeout_sec": 0.3}
        self.ai = ai_search.AISearch(self.store)
        self.a1 = self.store.create_article({
            "title": "부산시, 시내버스 노선 다음 달부터 개편", "type": "리포트",
            "anchor": "시내버스 노선이 다음 달부터 바뀝니다.",
            "body": "부산시가 다음 달부터 시내버스 노선 12개의 배차를 조정합니다.\n\n"
                    "겨울철 빙판길 안전을 위해 제설 장비를 미리 배치하고, 위험 구간에는 감속 안내를 설치합니다.",
            "keywords": "버스, 노선, 겨울철", "air_date": TODAY,
        }, REPORTER)
        self.a2 = self.store.create_article({
            "title": "겨울철 화재 예방 점검", "type": "단신",
            "anchor": "소방 당국이 화재 예방 점검에 나섭니다.",
            "body": "대형마트와 전통시장을 대상으로 전기 설비를 점검했습니다. <script>alert('x')</script>",
            "air_date": TODAY,
        }, REPORTER)

    def tearDown(self):
        shutil.rmtree(self.data, ignore_errors=True)

    def test_01_fts5_korean_snippet_and_offline_fallback(self):
        r = self.ai.search("빙판길", mode="auto")
        self.assertEqual(r["engine"], "fts5")            # Ollama 꺼짐 → 솔직하게 fts5 폴백
        self.assertFalse(r["ai"]["used"])
        self.assertFalse(r["ai"]["reachable"])
        self.assertTrue(r["fts"]["available"])
        self.assertEqual(r["fts"]["tokenizer"], "trigram")
        self.assertGreaterEqual(r["count"], 1)
        top = r["results"][0]
        self.assertEqual(top["article"]["id"], self.a1["id"])
        self.assertIn("<mark>빙판길</mark>", top["snippet_html"])
        self.assertIn("겨울철", top["snippet"])
        self.assertIn("body", top["matched_fields"])
        self.assertGreater(top["keyword_score"], 0)
        self.assertIsNone(top["similarity"])
        # 짧은 2자 토큰도 LIKE 폴백 + 토큰 검증으로 찾는다
        r2 = self.ai.search("배차", mode="fts")
        self.assertEqual(r2["count"], 1)
        self.assertIn("<mark>배차</mark>", r2["results"][0]["snippet_html"])
        # 제목에만 걸린 검색어 → 제목 스니펫 강조
        r3 = self.ai.search("개편", mode="fts")
        self.assertEqual(r3["results"][0]["article"]["id"], self.a1["id"])
        self.assertIn("<mark>개편</mark>", r3["results"][0]["snippet_html"])
        self.assertEqual(r3["results"][0]["snippet_field"], "title")
        # HTML 안전(스크립트 이스케이프) — 검색어가 본문 스크립트에 걸려도 태그가 실행되지 않는다
        r4 = self.ai.search("script", mode="fts")
        self.assertGreaterEqual(r4["count"], 1)
        snip_html = r4["results"][0]["snippet_html"]
        self.assertNotIn("<script>", snip_html)
        self.assertIn("&lt;", snip_html)                 # <script> 태그는 이스케이프만 된다
        self.assertIn("alert(&#x27;x&#x27;)", snip_html)
        # 정직한 상태 — 도달 불가·모델 없음
        st = self.ai.status(probe=True)
        self.assertEqual(st["engine"], "fts5")
        self.assertFalse(st["ai_online"])
        self.assertFalse(st["ollama"]["reachable"])
        self.assertTrue(st["index"]["fts5"])
        self.assertEqual(st["index"]["indexed"], 2)
        self.assertEqual(st["index"]["embeddings"], 0)
        self.assertIn("fts_tokenizer", [r[0] for r in sqlite3.connect(self.ai.path).execute(
            "SELECT k FROM ai_meta").fetchall()] or ["fts_tokenizer"])

    def test_02_index_sync_update_delete_and_rebuild(self):
        r = self.ai.search("빙판길", mode="fts")
        self.assertEqual(r["count"], 1)
        # 수정 → 증분 동기화(새 단어 검색)
        self.store.update_article(self.a1["id"], {"body": self.store.get_article(self.a1["id"])["body"]
                                                  + "\n\n토양오염 정화 사업도 함께 추진합니다."}, REPORTER)
        r2 = self.ai.search("토양오염", mode="fts")
        self.assertEqual(r2["count"], 1)
        self.assertEqual(r2["results"][0]["article"]["id"], self.a1["id"])
        # 옛 DB처럼 인덱스 표가 비어 있으면 기사에서 자동 재구축
        conn = sqlite3.connect(self.ai.path)
        conn.execute("DELETE FROM article_index")
        conn.execute("DELETE FROM article_fts")
        conn.commit()
        conn.close()
        sync_info = self.ai.sync()
        self.assertTrue(sync_info["rebuilt"])
        self.assertEqual(sync_info["indexed"], 2)
        r3 = self.ai.search("토양오염", mode="fts")
        self.assertEqual(r3["count"], 1)
        # 삭제 → 인덱스에서 제거
        self.store.delete_article(self.a2["id"], REPORTER)
        r4 = self.ai.search("전통시장", mode="fts")
        self.assertEqual(r4["count"], 0)
        conn = sqlite3.connect(self.ai.path)
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        emb_cols = {row[1] for row in conn.execute("PRAGMA table_info(article_embeddings)").fetchall()}
        conn.close()
        self.assertIn("article_fts", tables)
        self.assertIn("article_index", tables)
        self.assertIn("article_embeddings", tables)
        self.assertTrue({"article_id", "content_hash", "model", "doc_vec", "para_vecs"}.issubset(emb_cols))

    def test_03_legacy_cg_status_docs_read_cleanly(self):
        # 옛 저장본의 '제작중'·'보류' 문자열이 그대로 남아 있어도 새 4단계로 읽는다
        now = store_mod.now_iso()
        for cid, st in (("cg_legacy0001", "제작중"), ("cg_legacy0002", "보류")):
            doc = {"id": cid, "article_id": "", "article_title": "", "title": "옛 의뢰 " + st,
                   "type": "그래픽", "body": "", "attachments": [], "air_date": TODAY, "news_id": "",
                   "news_name": "", "deadline": "", "requester": "김기자", "requester_id": "u_rep",
                   "assignee": "", "news_pd": "", "status": st, "result_note": "", "result_files": [],
                   "created_at": now, "updated_at": now, "rev": 1,
                   "status_history": [{"status": "요청", "at": now, "by": "김기자"},
                                      {"status": st, "at": now, "by": "박CG"}],
                   "completed_at": "", "completed_by": ""}
            with open(os.path.join(self.store.cg_dir, cid + ".json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)
        res = self.store.list_cg_requests(actor=REPORTER)
        self.assertEqual(set(res["counts"].keys()), {"all", "요청", "작업중", "완료", "확인"})
        self.assertEqual(res["counts"]["작업중"], 1)
        self.assertEqual(res["counts"]["요청"], 1)
        by_title = {r["title"]: r for r in res["requests"]}
        self.assertEqual(by_title["옛 의뢰 제작중"]["status"], "작업중")
        self.assertEqual(by_title["옛 의뢰 보류"]["status"], "요청")
        self.assertEqual([h["status"] for h in by_title["옛 의뢰 제작중"]["status_history"]],
                         ["요청", "작업중"])


# ═══════════════════════════════════════════════════════════════════
# 3) Mock Ollama — 하이브리드 랭킹 · 의미 전용 검색 · 임베딩 캐시 적중
# ═══════════════════════════════════════════════════════════════════
def mock_vec(text: str) -> list[float]:
    t = str(text or "")
    return [
        1.0 * t.count("버스") + 0.6 * t.count("노선") + 0.3 * t.count("배차"),
        1.0 * t.count("빙판") + 0.7 * t.count("겨울") + 0.7 * t.count("미끄럼") + 0.5 * t.count("안전")
        + 0.8 * t.count("한파") + 0.4 * t.count("몸살"),
        1.0 * t.count("물가") + 0.8 * t.count("경제") + 0.5 * t.count("소비자"),
        0.05,
    ]


class MockOllama:
    def __init__(self):
        self.calls: list[list[str]] = []
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, payload):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.split("?")[0] == "/api/tags":
                    return self._send(200, {"models": [{"name": "mock-embed:latest"}, {"name": "bge-m3:latest"}]})
                return self._send(404, {"error": "not found"})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                except Exception:
                    data = {}
                path = self.path.split("?")[0]
                if path == "/api/embed":
                    inputs = data.get("input")
                    if isinstance(inputs, str):
                        inputs = [inputs]
                    inputs = [str(x) for x in (inputs or [])]
                    with outer.lock:
                        outer.calls.append(inputs)
                    return self._send(200, {"embeddings": [mock_vec(x) for x in inputs]})
                if path == "/api/embeddings":
                    txt = str(data.get("prompt") or "")
                    with outer.lock:
                        outer.calls.append([txt])
                    return self._send(200, {"embedding": mock_vec(txt)})
                return self._send(404, {"error": "not found"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def reset(self):
        with self.lock:
            self.calls = []

    def doc_inputs_count(self) -> int:
        with self.lock:
            return sum(1 for c in self.calls if any(str(x).startswith("제목:") for x in c))

    def total_inputs(self) -> int:
        with self.lock:
            return sum(len(c) for c in self.calls)


class MockOllamaHybridTest(unittest.TestCase):
    def setUp(self):
        self.mock = MockOllama()
        self.data = tempfile.mkdtemp(prefix="nd_v220_mock_")
        self.store = store_mod.Store(self.data)
        self.store.settings["ai"] = {"enabled": True, "ollama_url": self.mock.url,
                                     "model": "mock-embed", "timeout_sec": 2.0}
        self.ai = ai_search.AISearch(self.store)
        self.a_bus = self.store.create_article({
            "title": "시내버스 노선 개편", "type": "리포트",
            "anchor": "버스 노선이 바뀝니다.",
            "body": "부산시가 시내버스 노선 12개의 배차를 조정합니다.\n\n환승센터도 새로 짓습니다.",
            "air_date": TODAY,
        }, REPORTER)
        self.a_ice = self.store.create_article({
            "title": "주말 강추위 행동 요령", "type": "단신",
            "anchor": "주말부터 기온이 크게 떨어집니다.",
            "body": "수도관 동파 예방과 함께 빙판길 안전 수칙 세 가지를 안내합니다.\n\n"
                    "외출할 때는 미끄럼에 대비해 미끄럼 방지 신발을 신으세요.",
            "air_date": TODAY,
        }, REPORTER)
        self.a_price = self.store.create_article({
            "title": "소비자 물가 3%대 상승", "type": "리포트",
            "anchor": "물가 상승률이 3%를 넘었습니다.",
            "body": "경제 전문가들은 소비자 물가가 당분간 오를 것으로 내다봤습니다.",
            "air_date": TODAY,
        }, REPORTER)

    def tearDown(self):
        self.mock.close()
        shutil.rmtree(self.data, ignore_errors=True)

    def test_01_online_status_hybrid_and_semantic_ranking(self):
        st = self.ai.status(probe=True)
        self.assertEqual(st["engine"], "ollama+fts5")
        self.assertTrue(st["ai_online"])
        self.assertTrue(st["ollama"]["reachable"])
        self.assertTrue(st["ollama"]["model_found"])
        # 의미 전용 검색 — 본문 어디에도 없는 '한파 몸살'인데 임베딩으로 빙판 기사를 찾는다
        r = self.ai.search("한파 몸살", mode="auto")
        self.assertEqual(r["engine"], "ollama+fts5")
        self.assertTrue(r["ai"]["used"])
        self.assertGreaterEqual(r["count"], 1)
        top = r["results"][0]
        self.assertEqual(top["article"]["id"], self.a_ice["id"])
        self.assertGreater(top["similarity"], 0.8)
        self.assertEqual(top["keyword_score"], 0.0)
        self.assertIn("semantic", top["matched_fields"])
        self.assertTrue(("빙판길" in top["snippet"]) or ("미끄럼" in top["snippet"]))   # 의미상 가까운 문단
        self.assertTrue(top["snippet_html"])
        # 하이브리드 검색 — 키워드+의미 둘 다 맞는 기사가 점수 · 순위 면에서 위
        r2 = self.ai.search("빙판길 안전", mode="auto")
        self.assertEqual(r2["engine"], "ollama+fts5")
        self.assertEqual(r2["results"][0]["article"]["id"], self.a_ice["id"])
        self.assertGreater(r2["results"][0]["keyword_score"], 0.0)
        self.assertGreater(r2["results"][0]["similarity"], 0.0)
        expected = round(0.65 * max(0.0, r2["results"][0]["similarity"]) + 0.35 * r2["results"][0]["keyword_score"], 2)
        self.assertAlmostEqual(r2["results"][0]["score"], expected, delta=0.05)
        # mode=fts 는 Ollama 없이 FTS5 키워드 검색만
        r3 = self.ai.search("빙판길", mode="fts")
        self.assertEqual(r3["engine"], "fts5")
        self.assertFalse(r3["ai"]["used"])
        # mode=ai 도 동작
        r4 = self.ai.search("물가", mode="ai")
        self.assertEqual(r4["engine"], "ollama+fts5")
        self.assertEqual(r4["results"][0]["article"]["id"], self.a_price["id"])

    def test_02_embedding_cache_avoids_re_embedding_unchanged_articles(self):
        r1 = self.ai.search("빙판길 안전", mode="auto")
        self.assertEqual(r1["engine"], "ollama+fts5")
        docs_after_first = self.mock.doc_inputs_count()
        self.assertEqual(docs_after_first, 3)             # 기사 3건만 문서 임베딩
        conn = sqlite3.connect(self.ai.path)
        rows = conn.execute("SELECT article_id, content_hash, model, dim, doc_vec, para_vecs FROM article_embeddings"
                            " WHERE model='mock-embed'").fetchall()
        conn.close()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r[3] == 4 and r[4] and r[5] for r in rows))
        # 같은 검색을 다시 → 문서는 다시 임베딩하지 않고 캐시 적중(질의만 임베딩)
        self.mock.reset()
        r2 = self.ai.search("빙판길 안전", mode="auto")
        self.assertEqual(r2["engine"], "ollama+fts5")
        self.assertEqual(r2["ai"]["cached_docs"], 3)
        self.assertEqual(r2["ai"]["embedded_docs"], 0)
        self.assertEqual(self.mock.doc_inputs_count(), 0)
        self.assertEqual(self.mock.total_inputs(), 1)      # 질의 임베딩 1건만
        self.assertEqual(r2["results"][0]["article"]["id"], r1["results"][0]["article"]["id"])
        # 기사 내용이 바뀌면 그 기사만 다시 임베딩(새 content_hash)
        self.store.update_article(self.a_price["id"], {"body": self.store.get_article(self.a_price["id"])["body"]
                                                       + "\n\n금리 인하 기대감도 커졌습니다."}, REPORTER)
        self.mock.reset()
        r3 = self.ai.search("물가", mode="auto")
        self.assertEqual(r3["engine"], "ollama+fts5")
        self.assertEqual(r3["ai"]["embedded_docs"], 1)
        self.assertEqual(r3["ai"]["cached_docs"], 2)

    def test_03_bad_model_or_timeout_falls_back_honestly(self):
        # 모델 이름이 서버에 없으면 → fts5 폴백(가짜 AI 성공 표시 없음)
        self.store.settings["ai"]["model"] = "no-such-model"
        self.ai._probe_cache = {"key": "", "at": 0.0, "data": None}
        st = self.ai.status(probe=True)
        self.assertEqual(st["engine"], "fts5")
        self.assertTrue(st["ollama"]["reachable"])
        self.assertFalse(st["ollama"]["model_found"])
        r = self.ai.search("빙판길", mode="auto")
        self.assertEqual(r["engine"], "fts5")
        self.assertFalse(r["ai"]["used"])
        self.assertTrue(r["ai"]["reachable"])
        self.assertIn("no-such-model", r["ai"]["error"])


# ═══════════════════════════════════════════════════════════════════
# 4) API — 스마트 검색 오프라인 폴백 · AI 상태 · CG 절차/수정메모/SSE · 일괄 편성
# ═══════════════════════════════════════════════════════════════════
class ApiV220Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.data, cls.port, cls.base, cls.api = start_server()
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        _, b = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        cls.adm = b["token"]
        for name, pin, role in (("김기자", "1111", "reporter"), ("박CG", "2222", "cg"),
                                ("이송출", "3333", "editor"), ("정데스크", "4444", "desk"),
                                ("최앵커", "5555", "anchor")):
            st, r = cls.api.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
            assert st in (200, 201), r
        cls.rep = cls._login("김기자", "1111")
        cls.cg = cls._login("박CG", "2222")
        cls.editor = cls._login("이송출", "3333")
        cls.desk = cls._login("정데스크", "4444")
        cls.anchor = cls._login("최앵커", "5555")
        # Ollama 오프라인 설정(짧은 타임아웃)
        st, s = cls.api.call("/api/settings", "PUT", {"ai": {"ollama_url": dead_url(), "model": "bge-m3",
                                                            "timeout_sec": 0.3}}, cls.adm)
        assert st == 200, s
        st, b = cls.api.call("/api/articles", "POST", {
            "title": "부산항 신항 배후단지 준공", "type": "리포트",
            "anchor": "부산항 신항 배후단지가 문을 엽니다.",
            "body": "물류 기업 입주가 시작됐습니다.\n\n냉동창고와 자동화 설비를 갖췄습니다.",
            "air_date": TODAY,
        }, cls.rep)
        assert st == 201, b
        cls.art = b["article"]

    @classmethod
    def _login(cls, name, pin):
        st, b = cls.api.call("/api/auth/login", "POST", {"name": name, "pin": pin})
        assert st == 200, b
        return b["token"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def test_01_roles_include_cg_dashboard_role(self):
        st, r = self.api.call("/api/roles", token=self.rep)
        self.assertEqual(st, 200)
        roles = {x["key"]: x for x in r["roles"]}
        self.assertIn("cg", roles)
        self.assertEqual(roles["cg"]["label"], "CG 담당")
        for p in ("cg.view", "cg.work", "cues.view", "articles.view"):
            self.assertIn(p, roles["cg"]["perms"])
        # CG 담당 계정이 실제로 그 역할로 로그인된다
        st, me = self.api.call("/api/me", token=self.cg)
        self.assertEqual(st, 200)
        self.assertEqual(me["user"]["role"], "cg")
        self.assertIn("cg.work", me["user"]["perms"])

    def test_02_ai_status_and_smart_search_offline_fallback(self):
        st, a = self.api.call("/api/ai/status", token=self.rep)
        self.assertEqual(st, 200, a)
        self.assertEqual(a["engine"], "fts5")
        self.assertTrue(a["enabled"])
        self.assertFalse(a["ollama"]["reachable"])
        self.assertTrue(a["ollama"]["probed"])
        self.assertTrue(a["index"]["fts5"])
        self.assertEqual(a["index"]["indexed"], 1)
        self.assertTrue(a["index"]["sync"]["fts5"])
        # 스마트 검색 — 오프라인 폴백, 문단 스니펫·하이라이트·점수·일치 필드
        st, r = self.api.call("/api/articles/search/smart?q=" + urllib.parse.quote("냉동창고"), token=self.rep)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["engine"], "fts5")
        self.assertFalse(r["ai"]["used"])
        self.assertEqual(r["count"], 1)
        hit = r["results"][0]
        self.assertEqual(hit["article"]["id"], self.art["id"])
        self.assertIn("<mark>냉동창고</mark>", hit["snippet_html"])
        self.assertIn("body", hit["matched_fields"])
        self.assertGreater(hit["score"], 0)
        # mode=ai 도 오프라인이면 fts5 로 폴백하고 engine 을 사실대로
        st, r2 = self.api.call("/api/articles/search/smart?q=" + urllib.parse.quote("냉동창고") + "&mode=ai",
                               token=self.rep)
        self.assertEqual(r2["engine"], "fts5")
        # 권한 — 기사 보기 권한이 없는 아나운서는 403
        st, _ = self.api.call("/api/articles/search/smart?q=x", token=self.anchor)
        self.assertEqual(st, 403)
        st, _ = self.api.call("/api/ai/status", token=self.anchor)
        self.assertEqual(st, 200)   # 상태 확인은 로그인만 있으면 된다
        # 설정 검증 — 잘못된 URL
        st, e = self.api.call("/api/settings", "PUT", {"ai": {"ollama_url": "ftp://bad"}}, self.adm)
        self.assertEqual(st, 422, e)
        # 설정 공개에는 AI 주소·모델이 내려온다
        st, s = self.api.call("/api/settings", token=self.adm)
        self.assertEqual(st, 200, s)
        self.assertIn("ai", s)
        self.assertEqual(s["ai"]["model"], "bge-m3")

    def test_03_cg_workflow_statuses_permissions_and_notifications(self):
        st, b = self.api.call("/api/cg-requests", "POST", {
            "article_id": self.art["id"], "type": "도표", "body": "항만 물동량 도표",
            "assignee": "박CG",
        }, self.rep)
        self.assertEqual(st, 201, b)
        cg_id = b["request"]["id"]
        self.assertEqual(b["request"]["status"], "요청")
        self.assertEqual(b["request"]["news_pd"], "")   # 아직 큐시트 PD 없음

        # 기자는 작업중으로 못 바꾼다
        st, _ = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "작업중"}, self.rep)
        self.assertEqual(st, 403)
        # 완료 전에는 [확인] 불가(요청자라도 409)
        st, e = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "확인"}, self.rep)
        self.assertEqual(st, 409, e)
        self.assertEqual(e.get("error"), "not_completed")

        # CG 담당(역할 cg) — 작업 시작
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "작업중"}, self.cg)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "작업중")
        st, n = self.api.call("/api/notifications", token=self.rep)
        started = [x for x in n["notifications"] if x.get("kind") == "cg_started" and x.get("cg_id") == cg_id]
        self.assertEqual(len(started), 1, n)
        self.assertEqual(started[0]["actor"], "박CG")
        self.assertEqual(started[0]["link"], "cg:" + cg_id)

        # 완료 처리 → 요청자에게 cg_completed
        st, b = self.api.call(f"/api/cg-requests/{cg_id}", "PATCH", {"result_note": "도표 완성"}, self.cg)
        self.assertEqual(st, 200, b)
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "완료"}, self.cg)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "완료")
        self.assertTrue(b["request"]["completed_at"])
        st, n = self.api.call("/api/notifications", token=self.rep)
        done = [x for x in n["notifications"] if x.get("kind") == "cg_completed" and x.get("cg_id") == cg_id]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["result_note"], "도표 완성")

        # 요청자가 [확인] → CG 담당에게 cg_confirmed
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "확인"}, self.rep)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "확인")
        self.assertEqual(b["request"]["confirmed_by"], "김기자")
        self.assertTrue(b["request"]["confirmed_at"])
        st, n = self.api.call("/api/notifications", token=self.cg)
        conf = [x for x in n["notifications"] if x.get("kind") == "cg_confirmed" and x.get("cg_id") == cg_id]
        self.assertEqual(len(conf), 1, n)
        self.assertEqual(
            [h["status"] for h in b["request"]["status_history"]],
            ["요청", "작업중", "완료", "확인"])

        # 카운터 키는 새 4단계만
        st, lst = self.api.call("/api/cg-requests", token=self.rep)
        self.assertEqual(set(lst["counts"].keys()), {"all", "요청", "작업중", "완료", "확인"})
        self.assertEqual(lst["counts"]["확인"], 1)

        # 수정 요청 메모 — 확인 뒤 요청자가 메모 → [요청]으로 재의뢰 + cg_revision_requested
        st, b = self.api.call(f"/api/cg-requests/{cg_id}", "PATCH",
                              {"revision_note": "자막 숫자를 올해 기준으로"}, self.rep)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "요청")
        self.assertEqual(b["request"]["revision_note"], "자막 숫자를 올해 기준으로")
        log = b["request"]["revision_log"]
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["role"], "requester")
        self.assertEqual(log[0]["kind"], "revision")
        self.assertEqual(log[0]["text"], "자막 숫자를 올해 기준으로")
        st, n = self.api.call("/api/notifications", token=self.cg)
        revs = [x for x in n["notifications"] if x.get("kind") == "cg_revision_requested"
                and x.get("cg_id") == cg_id and x.get("revision_note") == "자막 숫자를 올해 기준으로"]
        self.assertGreaterEqual(len(revs), 1, n)
        # CG 답메모 → 같은 revision_log 에 role=cg, kind=reply
        st, b = self.api.call(f"/api/cg-requests/{cg_id}", "PATCH",
                              {"revision_note": "올해 기준으로 수정했습니다"}, self.cg)
        self.assertEqual(st, 200, b)
        log = b["request"]["revision_log"]
        self.assertEqual(len(log), 2)
        self.assertEqual(log[-1]["role"], "cg")
        self.assertEqual(log[-1]["kind"], "reply")
        self.assertEqual(b["request"]["revision_note"], "올해 기준으로 수정했습니다")
        # 옛 상태 문자열도 받아 새 상태로 정규화
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "제작중"}, self.cg)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "작업중")
        # 확인은 완료 뒤에만(작업중 상태에서 요청자가 확인 시도 → 409)
        st, _ = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "확인"}, self.rep)
        self.assertEqual(st, 409)
        # 요청자 재요청
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "요청"}, self.rep)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "요청")

    def test_04_sse_events_emitted_for_cg_request_and_notifications(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            conn.request("GET", "/api/events?token=" + urllib.parse.quote(self.desk))
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            hello = resp.fp.readline() + resp.fp.readline()
            self.assertIn(b"hello", hello)
            # SSE 실시간 알림을 위해 CG 의뢰 새로 만들기 → cg_change + notify_change 이벤트
            st, b = self.api.call("/api/cg-requests", "POST", {
                "article_id": self.art["id"], "type": "그래픽", "body": "SSE 알림 검증용",
                "assignee": "박CG",
            }, self.rep)
            self.assertEqual(st, 201, b)
            cg_id = b["request"]["id"]
            seen = []
            deadline = time.time() + 6.0
            while time.time() < deadline and len(seen) < 2:
                try:
                    line = resp.fp.readline()
                except (socket.timeout, OSError):
                    break
                if not line:
                    break
                text = line.decode("utf-8", "ignore").strip()
                if text.startswith("data:"):
                    try:
                        seen.append(json.loads(text[5:].strip()))
                    except Exception:
                        pass
            types = [e.get("type") for e in seen]
            self.assertIn("cg_change", types, seen)
            self.assertIn("notify_change", types, seen)
            cg_ev = next(e for e in seen if e.get("type") == "cg_change")
            self.assertIn(cg_id, cg_ev.get("key", ""))
            # 작업 시작 이벤트도 즉시 나간다
            st, _ = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "작업중"}, self.cg)
            self.assertEqual(st, 200)
            seen2 = []
            deadline = time.time() + 5.0
            while time.time() < deadline and len(seen2) < 2:
                try:
                    line = resp.fp.readline()
                except (socket.timeout, OSError):
                    break
                if not line:
                    break
                text = line.decode("utf-8", "ignore").strip()
                if text.startswith("data:"):
                    try:
                        seen2.append(json.loads(text[5:].strip()))
                    except Exception:
                        pass
            types2 = [e.get("type") for e in seen2]
            self.assertIn("cg_change", types2, seen2)
            self.assertIn("notify_change", types2, seen2)
        finally:
            conn.close()

    def test_05_batch_cue_insert_api(self):
        # 새 날짜 큐시트에 여러 기사 일괄 편성 — 한 번의 저장·한 번의 되돌리기 단위
        date = "2026-12-29"
        st, b1 = self.api.call("/api/articles", "POST", {
            "title": "배치 기사 하나", "type": "단신", "anchor": "멘트1", "body": "본문1", "air_date": date}, self.rep)
        st, b2 = self.api.call("/api/articles", "POST", {
            "title": "배치 기사 둘", "type": "단신", "anchor": "멘트2", "body": "본문2", "air_date": date}, self.rep)
        st, b3 = self.api.call("/api/articles", "POST", {
            "title": "배치 기사 셋", "type": "단신", "anchor": "멘트3", "body": "본문3", "air_date": date}, self.rep)
        a1, a2, a3 = b1["article"]["id"], b2["article"]["id"], b3["article"]["id"]
        # 기자는 403
        st, _ = self.api.call(f"/api/cuesheets/{date}/news1/items/batch", "POST",
                              {"article_ids": [a1, a2], "position": 0}, self.rep)
        self.assertEqual(st, 403)
        # 데스크 — 두 건을 0번 위치에 순서대로
        st, r = self.api.call(f"/api/cuesheets/{date}/news1/items/batch", "POST",
                              {"article_ids": [a1, a2], "position": 0}, self.desk)
        self.assertEqual(st, 201, r)
        items = r["cuesheet"]["items"]
        self.assertEqual([it["article_id"] for it in items], [a1, a2])
        rev_after = r["cuesheet"]["rev"]
        # 한 건을 1번 위치에 끼워 넣기
        st, r = self.api.call(f"/api/cuesheets/{date}/news1/items/batch", "POST",
                              {"article_ids": [a3], "position": 1}, self.desk)
        self.assertEqual(st, 201, r)
        self.assertEqual([it["article_id"] for it in r["cuesheet"]["items"]], [a1, a3, a2])
        self.assertEqual(r["cuesheet"]["rev"], rev_after + 1)   # 한 번의 저장으로 rev +1
        # 이미 담긴 기사만 보내면 409
        st, e = self.api.call(f"/api/cuesheets/{date}/news1/items/batch", "POST",
                              {"article_ids": [a1, a2], "position": 0}, self.desk)
        self.assertEqual(st, 409, e)
        self.assertEqual(e.get("error"), "duplicate_item")
        # 빈 목록 422
        st, _ = self.api.call(f"/api/cuesheets/{date}/news1/items/batch", "POST",
                              {"article_ids": [], "position": 0}, self.desk)
        self.assertEqual(st, 422)


# ═══════════════════════════════════════════════════════════════════
# 5) Playwright E2E — AI 검색 · CG 알림 토스트 → 사전 채움 의뢰 · CG 홈 · 큐시트 넘기기 3종
# ═══════════════════════════════════════════════════════════════════
class BrowserV220Test(unittest.TestCase):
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
        cls.proc, cls.data, cls.port, cls.base, cls.api = start_server()
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        _, b = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        cls.adm = b["token"]
        cls.api.call("/api/demo/samples/seed", "POST", {}, cls.adm)
        for name, pin, role in (("김기자", "1111", "reporter"), ("박CG", "2222", "cg")):
            st, r = cls.api.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
            assert st in (200, 201), r
        cls.api.call("/api/settings", "PUT", {"ai": {"ollama_url": dead_url(), "model": "bge-m3",
                                                    "timeout_sec": 0.3}}, cls.adm)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    # ── 도우미 ──
    def login_admin(self, page):
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_timeout(300)
        if page.locator('#login-mode button[data-mode="admin"]').is_visible():
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "1234")
            page.click('#login-admin button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)
        page.wait_for_timeout(500)

    def login_user(self, page, name, pin):
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_timeout(300)
        page.fill("#login-name", name)
        page.fill("#login-pin", pin)
        page.click('#login-reporter button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)
        page.wait_for_timeout(500)

    @staticmethod
    def row_titles(page, sel="#rundown-list .ritem .rtitle"):
        return page.evaluate(f"""() => Array.from(document.querySelectorAll('{sel}')).map(r => r.textContent.replace(/\\s+/g, ' ').trim())""")

    def cue(self):
        return self.api.call(f"/api/cuesheets/{TODAY}/news1", token=self.adm)[1]["cuesheet"]

    def wait_rows(self, page, n, timeout=10000):
        page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {n}", timeout=timeout)

    def select_row(self, page, idx):
        row = page.locator("#rundown-list .ritem").nth(idx).locator(".rtitle")
        row.scroll_into_view_if_needed()
        bb = row.bounding_box()
        page.mouse.click(bb["x"] + bb["width"] * 0.5, bb["y"] + bb["height"] * 0.5, button="right")
        page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
        page.keyboard.press("Escape")
        page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
        page.evaluate("() => { const s = getSelection(); if (s) s.removeAllRanges(); }")

    @staticmethod
    def drag_mouse(page, src_box, dst_x, dst_y, steps=12):
        page.mouse.move(src_box["x"] + src_box["width"] / 2, src_box["y"] + src_box["height"] / 2)
        page.mouse.down()
        page.mouse.move(src_box["x"] + src_box["width"] / 2 + 12, src_box["y"] + src_box["height"] / 2 + 6, steps=3)
        page.mouse.move(dst_x, dst_y, steps=steps)
        page.wait_for_timeout(200)

    # ── 1) 기사 검색 — AI·문단 토글 · 엔진 배지 · 강조 문단 스니펫 ──
    def test_01_article_search_shows_snippet_and_engine_badge(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1680, "height": 1000}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_admin(page)
                self.assertTrue(page.locator("#view-articles").is_visible())
                self.assertTrue(page.locator("#f-q-ai").evaluate("e => e.classList.contains('on')"))
                page.fill("#f-q", "빙판길")
                page.wait_for_selector("#article-list .acard .acard-snippet mark", timeout=12000)
                page.wait_for_timeout(300)
                # 배지는 솔직하게 — 이 테스트 서버는 Ollama 오프라인이라 '스마트 FTS5 검색'
                self.assertEqual(page.inner_text("#f-q-engine").strip(), "스마트 FTS5 검색")
                self.assertTrue(page.locator("#f-q-engine").evaluate("e => e.classList.contains('ai-off')"))
                cards = page.locator("#article-list .acard")
                self.assertGreaterEqual(cards.count(), 1)
                first_snip = cards.first.locator(".acard-snippet")
                self.assertTrue(first_snip.is_visible())
                self.assertGreaterEqual(first_snip.locator("mark").count(), 1)
                self.assertIn("빙판길", first_snip.inner_text())
                self.assertIn("문단", first_snip.inner_text())
                # 모든 히트 카드에 강조 <mark> 가 들어간다
                self.assertGreaterEqual(page.locator("#article-list .acard-snippet mark").count(), 1)
                page.screenshot(path=os.path.join(SHOTS, "an_v220_ai_search.png"))
                # 토글 끄기 → 일반 목록(문단 스니펫 없음), 다시 켜기 → 문단 스니펫 복귀
                page.click("#f-q-ai")
                page.wait_for_timeout(700)
                self.assertEqual(page.get_attribute("#f-q-ai", "aria-pressed"), "false")
                self.assertEqual(page.locator("#article-list .acard-snippet").count(), 0)
                self.assertGreaterEqual(page.locator("#article-list .acard").count(), 1)
                page.click("#f-q-ai")
                page.wait_for_selector("#article-list .acard .acard-snippet mark", timeout=12000)
                self.assertEqual(page.get_attribute("#f-q-ai", "aria-pressed"), "true")
            finally:
                browser.close()
        self.assertEqual(errors, [])

    # ── 2) 기사 저장 직후 CG 의뢰 알림 토스트 → 사전 채움 모달 · 큐시트 행 우클릭 CG 의뢰 ──
    def test_02_save_article_shows_cg_prompt_toast_and_prefilled_modal(self):
        from playwright.sync_api import sync_playwright
        errors = []
        title = "정관 신도시 수소버스 시범 운행"
        body = ("정관 신도시에서 수소버스 시범 운행이 시작됩니다. 첫 노선은 신도시 중심가와 철도역을 잇습니다.\n\n"
                "울산시는 내년 상반기까지 운행 노선을 두 배로 늘릴 계획이라고 밝혔습니다.")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1680, "height": 1000}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_user(page, "김기자", "1111")
                page.click("#new-article")
                page.wait_for_selector("#editor:not(.hidden)", timeout=8000)
                page.wait_for_timeout(120)   # 제목 칸 자동 포커스(50ms)와 겹치지 않게
                page.fill("#ed-title", title)
                page.fill("#ed-anchor", "정관 신도시에서 수소버스가 달리기 시작합니다.")
                page.fill("#ed-body", body)
                page.fill("#ed-subtitles", "수소버스 시범 운행\n내년 상반기 노선 확대")
                page.click("#ed-save")
                page.wait_for_selector("#editor.hidden", state="attached", timeout=10000)
                # 비차단 알림 토스트 — 모달이 떠 있지 않아 화면을 막지 않는다
                page.wait_for_selector("#cg-prompt-toast:not(.hidden)", timeout=6000)
                self.assertIn("방금 저장한 기사에 필요한 CG 작업이 있나요?", page.inner_text("#cg-prompt-toast"))
                self.assertEqual(page.locator(".modal:not(.hidden)").count(), 0)
                self.assertIn("수소버스", page.inner_text("#cgp-sub"))
                page.wait_for_timeout(250)
                page.screenshot(path=os.path.join(SHOTS, "an_v220_cg_prompt_toast.png"))
                # [CG 의뢰서 바로 보내기] → 제목·기자·방송일·본문 발췌가 채워진 모달
                page.click("#cgp-send")
                page.wait_for_selector("#cg-modal:not(.hidden)", timeout=6000)
                self.assertTrue(page.locator("#cg-prompt-toast").evaluate("e => e.classList.contains('hidden')"))
                self.assertEqual(page.input_value("#cgm-title"), title)
                self.assertEqual(page.input_value("#cgm-article-title"), title)
                self.assertEqual(page.input_value("#cgm-requester"), "김기자")
                self.assertEqual(page.input_value("#cgm-air-date"), TODAY)
                cg_body = page.input_value("#cgm-body")
                self.assertIn("[본문 발췌]", cg_body)
                self.assertIn("수소버스 시범 운행이 시작됩니다", cg_body)
                self.assertIn("[자막·수퍼]", cg_body)
                page.select_option("#cgm-type", "도표")
                page.click("#cgm-save")
                page.wait_for_selector("#cg-modal.hidden", state="attached", timeout=8000)
                page.wait_for_timeout(400)
                # 서버에 사전 채운 내용 그대로 의뢰가 들어갔다
                st, arts = self.api.call("/api/articles?q=" + urllib.parse.quote("수소버스"), token=self.adm)
                art = next(a for a in arts["articles"] if a["title"] == title)
                st, cgs = self.api.call(f"/api/cg-requests?article_id={art['id']}", token=self.adm)
                self.assertEqual(len(cgs["requests"]), 1, cgs)
                req = cgs["requests"][0]
                self.assertEqual(req["status"], "요청")
                self.assertEqual(req["type"], "도표")
                self.assertEqual(req["title"], title)
                self.assertEqual(req["requester"], "김기자")
                self.assertIn("[본문 발췌]", req["body"])
                self.assertIn("수소버스 시범 운행이 시작됩니다", req["body"])
                # 큐시트 행 우클릭 → [CG 의뢰…] → 같은 사전 채움 모달
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=12000)
                page.wait_for_timeout(500)
                row = page.locator("#rundown-list .ritem").nth(1).locator(".rtitle")
                bb = row.bounding_box()
                page.mouse.click(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2, button="right")
                page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
                self.assertIn("CG 의뢰…", page.inner_text("#nd-ctx-menu"))
                page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="CG 의뢰…").first.click()
                page.wait_for_selector("#cg-modal:not(.hidden)", timeout=8000)
                modal_title = page.input_value("#cgm-title")
                self.assertTrue(modal_title)
                self.assertIn("[연결 기사]", page.input_value("#cgm-body"))
                self.assertIn("기자:", page.input_value("#cgm-body"))
                page.click("#cgm-close")
            finally:
                browser.close()
        self.assertEqual(errors, [])

    # ── 3) CG 담당 로그인 → CG 홈 대시보드(KPI + 큐 + 오늘 큐시트 + 1클릭 상태) ──
    def test_03_cg_role_lands_on_home_dashboard(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1680, "height": 1000}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_user(page, "박CG", "2222")
                # 로그인하자마자 전용 CG 홈 대시보드
                self.assertTrue(page.locator("#view-cghome").is_visible())
                self.assertIn("CG 홈", page.inner_text("#mainnav button.on"))
                self.assertTrue(page.locator('#mainnav button[data-view="cuesheet"]').is_visible())
                self.assertTrue(page.locator('#mainnav button[data-view="articles"]').is_visible())
                self.assertTrue(page.locator("#nav-cg").is_visible())
                page.wait_for_selector("#cgh-queue .cgh-card", timeout=12000)
                page.wait_for_selector("#cgh-cue-list .cgh-cue-item", timeout=12000)
                page.wait_for_timeout(400)
                # KPI 4칸 — 신규 요청·작업중·완료·방송 임박(오늘)
                self.assertEqual(page.locator("#cgh-kpis .cgh-kpi").count(), 4)
                new_n = int(page.inner_text("#cgh-kpi-new"))
                self.assertGreaterEqual(new_n, 1)
                work_before = int(page.inner_text("#cgh-kpi-work"))
                done_before = int(page.inner_text("#cgh-kpi-done"))
                today_n = int(page.inner_text("#cgh-kpi-today"))
                self.assertGreaterEqual(today_n, 2)
                cards = page.locator("#cgh-queue .cgh-card")
                self.assertGreaterEqual(cards.count(), 5)
                # 오늘 방송 큐시트 요약(읽기 전용) — 10건 + CG 의뢰 배지 붙은 항목
                self.assertEqual(page.locator("#cgh-cue-list .cgh-cue-item").count(), 10)
                self.assertGreaterEqual(page.locator("#cgh-cue-list .cgh-cue-item.has-cg").count(), 1)
                self.assertIn("읽기 전용", page.inner_text("#view-cghome"))
                # 큐시트 항목을 누르면 연결된 CG 의뢰가 큐에서 바로 열린다(선택·스크롤)
                page.locator("#cgh-cue-list .cgh-cue-item.has-cg").first.click()
                page.wait_for_selector("#cgh-queue .cgh-card.sel", timeout=5000)
                sel_card = page.locator("#cgh-queue .cgh-card.sel").first
                self.assertTrue(sel_card.is_visible())
                page.wait_for_timeout(350)
                page.screenshot(path=os.path.join(SHOTS, "an_v220_cg_dashboard.png"))
                # KPI 클릭 → 큐 필터(신규 요청만)
                page.click('#cgh-kpis [data-cgh-filter="new"]')
                page.wait_for_timeout(250)
                self.assertEqual(page.inner_text("#cgh-filter-chip").strip(), "신규 요청")
                badges = page.locator("#cgh-queue .cgh-card .cg-badge").all_inner_texts()
                self.assertTrue(badges and all(b.strip() == "요청" for b in badges), badges)
                page.click('#cgh-kpis [data-cgh-filter="new"]')
                page.wait_for_timeout(250)
                self.assertTrue(page.locator("#cgh-filter-chip").evaluate("e => e.classList.contains('hidden')"))
                # 1클릭 [작업 시작] — 확인 모달 없이 바로 작업중
                first_new = page.locator("#cgh-queue .cgh-card", has=page.locator('[data-cgh-status="작업중"]')).first
                target_title = first_new.locator(".cgh-title").inner_text().strip()
                target_id = first_new.get_attribute("data-cgh-req")
                first_new.locator('[data-cgh-status="작업중"]').click()
                page.wait_for_function(
                    """(id) => { const el = document.querySelector(`#cgh-queue .cgh-card[data-cgh-req="${id}"]`);
                        return el && el.querySelector('.cg-badge') && el.querySelector('.cg-badge').textContent.trim() === '작업중'; }""",
                    arg=target_id, timeout=8000)
                self.assertEqual(page.locator(".modal:not(.hidden)").count(), 0)
                self.assertEqual(int(page.inner_text("#cgh-kpi-work")), work_before + 1)
                st, got = self.api.call(f"/api/cg-requests/{target_id}", token=self.adm)
                self.assertEqual(got["request"]["status"], "작업중")
                # 1클릭 [완료 처리] — 확인 모달 없이 바로 완료 + KPI 완료 증가
                card = page.locator(f'#cgh-queue .cgh-card[data-cgh-req="{target_id}"]')
                card.locator('[data-cgh-status="완료"]').click()
                page.wait_for_function(
                    """(id) => { const el = document.querySelector(`#cgh-queue .cgh-card[data-cgh-req="${id}"]`);
                        return el && el.querySelector('.cg-badge') && el.querySelector('.cg-badge').textContent.trim() === '완료'; }""",
                    arg=target_id, timeout=8000)
                self.assertEqual(page.locator(".modal:not(.hidden)").count(), 0)
                self.assertEqual(int(page.inner_text("#cgh-kpi-done")), done_before + 1)
                st, got = self.api.call(f"/api/cg-requests/{target_id}", token=self.adm)
                self.assertEqual(got["request"]["status"], "완료")
                self.assertEqual(got["request"]["title"], target_title)
                # 수정 메모 버튼 → 메모 모달 → 저장
                card.locator('[data-cgh-note]').first.click()
                page.wait_for_selector("#cg-note-modal:not(.hidden)", timeout=4000)
                page.fill("#cgn-text", "폰트 크기 키워 주세요")
                page.click("#cgn-save")
                page.wait_for_selector("#cg-note-modal.hidden", state="attached", timeout=6000)
                page.wait_for_timeout(500)
                st, got = self.api.call(f"/api/cg-requests/{target_id}", token=self.adm)
                self.assertEqual(got["request"]["revision_note"], "폰트 크기 키워 주세요")
                log = got["request"]["revision_log"]
                self.assertGreaterEqual(len(log), 1)
                # 상단 내비로 기사·큐시트 화면도 그대로 갈 수 있다
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#view-cuesheet:not(.hidden)", timeout=6000)
                page.wait_for_timeout(300)
                self.assertGreaterEqual(page.locator("#rundown-list .ritem").count(), 1)
                page.click('#mainnav button[data-view="cghome"]')
                page.wait_for_selector("#view-cghome:not(.hidden)", timeout=6000)
            finally:
                browser.close()
        self.assertEqual(errors, [])

    # ── 4) 큐시트 넘기기 3종 — → 클릭/더블클릭 · 파란 선 드래그 · 다중 체크 일괄 + Ctrl+Z ──
    def test_04_cuesheet_transfer_three_ways_and_undo(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1680, "height": 1000}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_admin(page)
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=15000)
                page.wait_for_selector("#pick-list .pickitem", timeout=10000)
                page.wait_for_timeout(700)
                cue0 = self.cue()
                rows0 = len(cue0["items"])
                self.assertEqual(page.locator("#rundown-list .ritem").count(), rows0)
                titles0 = self.row_titles(page)

                # 선택할 줄: 2번째(인덱스 1) — 우클릭 → Escape 로 선택
                self.select_row(page, 1)
                self.assertEqual(page.locator("#rundown-list .ritem.sel").get_attribute("data-idx"), "1")

                # ① 더블클릭 — 팝업 없이 선택한 줄 바로 아래(인덱스 2)에 바로 편성 (v2.2.2: 단일 클릭은 미리보기만)
                pick1 = page.locator("#pick-list .pickitem:not(.used)").first
                id1 = pick1.get_attribute("data-id")
                t1 = pick1.locator(".t b").inner_text().strip()
                pick1.click()
                page.wait_for_timeout(350)
                self.assertEqual(page.locator("#rundown-list .ritem").count(), rows0, "단일 클릭으로는 편성되면 안 된다")
                self.assertFalse(page.locator("#article-picker").is_visible())
                self.assertIn("더블클릭하면", page.inner_text("#cue-preview-body"))
                pick1.dblclick()
                self.wait_rows(page, rows0 + 1)
                self.assertFalse(page.locator("#article-picker").is_visible())
                titles1 = self.row_titles(page)
                self.assertEqual(titles1[2], t1)
                self.assertEqual(titles1[1], titles0[1])
                self.assertEqual(titles1[3], titles0[2])
                page.wait_for_timeout(350)
                cue1 = self.cue()
                self.assertEqual(page.inner_text("#cab-total").strip(), mmss(cue1["total_duration_sec"]))
                self.assertFalse(page.locator("#cue-undo-btn").is_disabled())
                badge1 = page.evaluate(
                    """(id) => { const el = document.querySelector(`#pick-list .pickitem[data-id="${id}"]`);
                        return el ? { used: el.classList.contains('used'), badge: !!el.querySelector('.pk-used'),
                                      text: (el.querySelector('.pk-used')||{}).textContent||'' } : null; }""", id1)
                self.assertTrue(badge1 and badge1["used"] and badge1["badge"])
                self.assertEqual(badge1["text"].strip(), "편성됨")

                # ② 더블클릭 — 팝업 없이 방금 넣은 줄(지금 선택된 줄) 바로 아래에 바로 편성
                pick2 = page.locator("#pick-list .pickitem:not(.used)").first
                id2 = pick2.get_attribute("data-id")
                t2 = pick2.locator(".t b").inner_text().strip()
                pick2.dblclick()
                self.wait_rows(page, rows0 + 2)
                self.assertFalse(page.locator("#article-picker").is_visible())
                titles2 = self.row_titles(page)
                self.assertEqual(titles2[3], t2)
                self.assertEqual(titles2[2], t1)
                # Ctrl+Z → 더블클릭 편성 취소(편성됨 배지도 되돌아온다)
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0 + 1)
                page.wait_for_timeout(450)
                self.assertNotIn(id2, [it.get("article_id") for it in self.cue()["items"]])
                self.assertNotIn(t2, self.row_titles(page))
                badge2 = page.evaluate(
                    """(id) => { const el = document.querySelector(`#pick-list .pickitem[data-id="${id}"]`);
                        return el ? { used: el.classList.contains('used'), badge: !!el.querySelector('.pk-used'),
                                      add: !!el.querySelector('.pk-add') } : null; }""", id2)
                self.assertTrue(badge2 and not badge2["used"] and not badge2["badge"] and not badge2["add"])
                self.assertEqual(self.row_titles(page)[2], t1)

                # ③ 드래그 & 드롭 — 끌고 있는 동안 파란 삽입선(정확한 자리) → 맨 위(0)에 놓기
                pick3 = page.locator("#pick-list .pickitem:not(.used)").first
                id3 = pick3.get_attribute("data-id")
                t3 = pick3.locator(".t b").inner_text().strip()
                pick3.scroll_into_view_if_needed()
                target = page.locator("#rundown-list .ritem").nth(0)
                tb = target.bounding_box()
                ub = pick3.bounding_box()
                self.drag_mouse(page, ub, tb["x"] + tb["width"] / 2, tb["y"] + 6)
                line = page.evaluate("""() => { const l = document.querySelector('#cue-drop-line');
                    const cs = l ? getComputedStyle(l) : null;
                    return l ? { show: l.classList.contains('show'), pos: l.dataset.pos, h: l.getBoundingClientRect().height } : null; }""")
                self.assertTrue(line and line["show"], line)
                self.assertEqual(line["pos"], "0")
                page.mouse.up()
                self.wait_rows(page, rows0 + 2)
                self.assertEqual(self.row_titles(page)[0], t3)
                # Ctrl+Z → 드래그 편성 취소
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0 + 1)
                page.wait_for_timeout(450)
                self.assertEqual(self.row_titles(page), titles1)

                # ④ 다중 체크박스 일괄 편성 — 선택한 줄(지금 선택된 줄 = ①에서 넣은 줄) 아래에 순서대로
                picks = page.locator("#pick-list .pickitem:not(.used)")
                self.assertGreaterEqual(picks.count(), 2)
                pick_a = picks.nth(0)
                pick_b = picks.nth(1)
                ida = pick_a.get_attribute("data-id")
                idb = pick_b.get_attribute("data-id")
                ta = pick_a.locator(".t b").inner_text().strip()
                tb_title = pick_b.locator(".t b").inner_text().strip()
                pick_a.locator(".pk-check").check()
                pick_b.locator(".pk-check").check()
                page.wait_for_selector("#pick-batch-bar:not(.hidden)", timeout=4000)
                self.assertEqual(page.inner_text("#pick-batch-go").strip(), "선택 2건 큐시트에 넣기")
                self.assertTrue(pick_a.evaluate("e => e.classList.contains('selected')"))
                self.assertFalse(page.locator("#article-picker").is_visible())
                page.wait_for_timeout(200)
                page.screenshot(path=os.path.join(SHOTS, "an_v220_cuesheet_transfer.png"))
                page.click("#pick-batch-go")
                self.wait_rows(page, rows0 + 3)
                titles4 = self.row_titles(page)
                # 선택했던 줄(①에서 넣은 t1, 인덱스 2) 바로 아래에 ta, tb 순서로
                self.assertEqual(titles4[2], t1)
                self.assertEqual(titles4[3], ta)
                self.assertEqual(titles4[4], tb_title)
                cue4 = self.cue()
                self.assertEqual([it["article_id"] for it in cue4["items"][3:5]], [ida, idb])
                # 일괄 편성도 Ctrl+Z 한 번으로 통째로 되돌아간다
                page.keyboard.press("Control+z")
                self.wait_rows(page, rows0 + 1)
                page.wait_for_timeout(450)
                self.assertEqual(self.row_titles(page), titles1)
                self.assertNotIn(ida, [it.get("article_id") for it in self.cue()["items"]])
                self.assertNotIn(idb, [it.get("article_id") for it in self.cue()["items"]])
                # 되돌리면 편성됨 배지·선택도 사라진다
                for pid in (ida, idb):
                    stt = page.evaluate(
                        """(id) => { const el = document.querySelector(`#pick-list .pickitem[data-id="${id}"]`);
                            return el ? { used: el.classList.contains('used'), badge: !!el.querySelector('.pk-used'),
                                          checked: !!(el.querySelector('.pk-check')||{}).checked } : null; }""", pid)
                    self.assertTrue(stt and not stt["used"] and not stt["badge"] and not stt["checked"], (pid, stt))
                self.assertTrue(page.locator("#pick-batch-bar").evaluate("e => e.classList.contains('hidden')"))
            finally:
                browser.close()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
