# -*- coding: utf-8 -*-
"""v2.2 — AI 문단·의미 검색: SQLite FTS5(한국어 트라이그램) + Ollama 로컬 임베딩 하이브리드.

* 표준 라이브러리만 사용한다(sqlite3 + urllib).
* Ollama(기본 http://127.0.0.1:11434)가 없거나 느리면 **자동으로 FTS5 스마트 키워드·문단
  검색으로 폴백**하고 응답의 `engine` 을 `"ollama+fts5"` 또는 `"fts5"` 로 솔직하게 밝힌다.
* 인덱스(`article_index` · `article_fts`)와 임베딩 캐시(`article_embeddings`)는
  data/local_cache.sqlite3 에 두고 기사 변경 때마다 증분 동기화한다.
  · FTS5 가 없는 SQLite 라도 토큰 LIKE 폴백으로 검색한다.
  · 옛 DB 에 표가 없거나 비어 있으면 기사 목록에서 자동으로 다시 채운다(rebuild).
  · 임베딩은 (article_id, content_hash, model) 로 캐시해 내용이 그대로인 기사는 다시 임베딩하지 않는다.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "bge-m3"
DEFAULT_TIMEOUT = 1.5          # 초 — Ollama 가 꺼져 있어도 화면이 멈추지 않게 짧게
SEMANTIC_MIN = 0.20            # 의미 유사도만으로 결과에 넣을 최소 코사인
HYBRID_AI_WEIGHT = 0.65        # 하이브리드 점수: 의미 65% + 키워드·FTS 35%
HYBRID_FTS_WEIGHT = 0.35
MAX_PARAGRAPHS = 8             # 기사당 임베딩할 문단 수(앞쪽부터)
MAX_PARA_CHARS = 600
MAX_DOC_CHARS = 4000
EMBED_DOCS_PER_CALL = 40       # 한 번의 검색 요청에서 새로 임베딩할 기사 수 상한
PROBE_CACHE_SEC = 3.0

# 필드별 가중치 — 제목·키워드에 걸린 검색어를 더 높게 친다
FIELD_WEIGHTS = {"title": 3.0, "keywords": 2.5, "anchor": 1.5, "body": 1.0, "author": 1.0, "date": 0.5}
FIELD_ORDER = ("title", "keywords", "anchor", "body", "author", "date")

_INDEX_COLS = ("article_id", "content_hash", "title", "body", "anchor", "keywords",
               "author", "air_date", "updated_at", "indexed_at")


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def normalize_ollama_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        raise ValueError("Ollama 주소가 비어 있습니다.")
    if not re.match(r"^[a-z][a-z0-9+.\-]*://", raw, re.I):
        raw = "http://" + raw
    if not re.match(r"^https?://", raw, re.I):
        raise ValueError("Ollama 주소는 http:// 또는 https:// 로 시작해야 합니다.")
    if any(ch.isspace() for ch in raw):
        raise ValueError("Ollama 주소에는 공백이 없어야 합니다.")
    return raw.rstrip("/")[:300]


def query_tokens(q: str) -> list[str]:
    """검색어를 한글·영숫자 토큰으로 나눈다(#, 문장부호 제거·소문자)."""
    out: list[str] = []
    for tok in re.findall(r"[0-9A-Za-z가-힣]+", str(q or "").lower()):
        if tok and tok not in out:
            out.append(tok)
    return out


def split_paragraphs(text: str) -> list[str]:
    """본문을 문단(빈 줄) → 긴 문단은 문장 경계로 다시 나눠 검색·임베딩 단위로 쪼갠다."""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    out: list[str] = []
    for block in re.split(r"\n+", raw):
        block = block.strip()
        if not block:
            continue
        if len(block) <= 220:
            out.append(block)
            continue
        buf = ""
        for sent in re.split(r"(?<=[.!?。！？])\s+", block):
            sent = sent.strip()
            if not sent:
                continue
            if buf and len(buf) + len(sent) + 1 > 220:
                out.append(buf)
                buf = sent
            else:
                buf = (buf + " " + sent).strip() if buf else sent
        if buf:
            out.append(buf)
    # 그래도 너무 긴 조각은 잘라 둔다
    chunks: list[str] = []
    for p in out:
        if len(p) <= MAX_PARA_CHARS:
            chunks.append(p)
        else:
            for i in range(0, len(p), MAX_PARA_CHARS):
                chunks.append(p[i:i + MAX_PARA_CHARS].strip())
    return [c for c in chunks if c]


def article_record(doc: dict) -> dict:
    """기사 문서 → 검색 인덱스 레코드(색인 필드: 제목·본문·키워드·기자·방송일·앵커)."""
    keywords = doc.get("keywords") or []
    if isinstance(keywords, str):
        kw_text = keywords
    else:
        kw_text = " ".join(str(k) for k in keywords if str(k).strip())
    return {
        "article_id": str(doc.get("id") or ""),
        "title": str(doc.get("title") or ""),
        "body": str(doc.get("body") or ""),
        "anchor": str(doc.get("anchor") or ""),
        "keywords": kw_text,
        "author": str(doc.get("author") or ""),
        "air_date": str(doc.get("air_date") or ""),
        "updated_at": str(doc.get("updated_at") or ""),
    }


def content_hash(rec: dict) -> str:
    """내용 해시 — 제목·본문·앵커·키워드·기자·방송일이 그대로면 같은 값(재임베딩 방지)."""
    payload = [rec.get("title", ""), rec.get("body", ""), rec.get("anchor", ""),
               rec.get("keywords", ""), rec.get("author", ""), rec.get("air_date", "")]
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def doc_paragraphs(rec: dict) -> list[dict]:
    """기사 레코드 → 검색 문단 목록([{field, text}]). 본문 먼저, 그다음 앵커 멘트."""
    paras: list[dict] = []
    for p in split_paragraphs(rec.get("body") or ""):
        paras.append({"field": "body", "text": p})
    for p in split_paragraphs(rec.get("anchor") or ""):
        paras.append({"field": "anchor", "text": p})
    return paras


def embedding_text(rec: dict) -> str:
    parts = [f"제목: {rec.get('title', '')}"]
    if rec.get("keywords"):
        parts.append(f"키워드: {rec.get('keywords')}")
    if rec.get("anchor"):
        parts.append(f"앵커 멘트: {rec.get('anchor')}")
    if rec.get("body"):
        parts.append(f"본문: {rec.get('body')}")
    return "\n".join(parts)[:MAX_DOC_CHARS]


def cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        try:
            fx, fy = float(x), float(y)
        except (TypeError, ValueError):
            return 0.0
        dot += fx * fy
        na += fx * fx
        nb += fy * fy
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def _esc(text: str) -> str:
    return html.escape(str(text or ""), quote=True)


def highlight_html(text: str, tokens: list[str]) -> str:
    """HTML 안전(모든 글자 이스케이프) + 검색어 <mark> 강조."""
    text = str(text or "")
    low = text.lower()
    spans: list[tuple[int, int]] = []
    for t in tokens or []:
        if not t:
            continue
        start = 0
        while True:
            i = low.find(t, start)
            if i < 0:
                break
            spans.append((i, i + len(t)))
            start = i + len(t)
    if not spans:
        return _esc(text)
    spans.sort()
    merged: list[list[int]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out: list[str] = []
    pos = 0
    for s, e in merged:
        out.append(_esc(text[pos:s]))
        out.append("<mark>" + _esc(text[s:e]) + "</mark>")
        pos = e
    out.append(_esc(text[pos:]))
    return "".join(out)


class OllamaError(Exception):
    pass


class OllamaClient:
    """Ollama 로컬 AI 클라이언트 — 짧은 타임아웃(기본 1.5초), 실패는 OllamaError 로만 알린다."""

    def __init__(self, url: str = DEFAULT_OLLAMA_URL, model: str = DEFAULT_MODEL,
                 timeout: float = DEFAULT_TIMEOUT):
        try:
            self.url = normalize_ollama_url(url)
        except ValueError:
            self.url = ""
        self.model = str(model or DEFAULT_MODEL).strip()[:80] or DEFAULT_MODEL
        try:
            self.timeout = max(0.2, min(10.0, float(timeout)))
        except (TypeError, ValueError):
            self.timeout = DEFAULT_TIMEOUT

    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None):
        if not self.url:
            raise OllamaError("Ollama 주소가 올바르지 않습니다.")
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.url + path, data=data, headers=headers,
                                     method="POST" if payload is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                raw = r.read()
        except urllib.error.HTTPError as exc:
            raise OllamaError(f"HTTP {exc.code}") from exc
        except Exception as exc:  # 연결 거부·타임아웃·DNS 등
            raise OllamaError(str(exc) or exc.__class__.__name__) from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise OllamaError("응답 JSON 형식 오류") from exc

    def probe(self) -> dict:
        """정직한 상태 확인 — GET /api/tags 로 도달 가능 여부와 모델 존재 여부."""
        out = {"url": self.url, "reachable": False, "model": self.model,
               "model_found": False, "models": [], "error": ""}
        try:
            data = self._request("/api/tags")
        except OllamaError as exc:
            out["error"] = str(exc)
            return out
        names: list[str] = []
        if isinstance(data, dict):
            for m in data.get("models") or []:
                if isinstance(m, dict):
                    name = str(m.get("name") or m.get("model") or "").strip()
                    if name:
                        names.append(name)
        out["reachable"] = True
        out["models"] = names[:30]
        out["model_found"] = any(n == self.model or n.split(":")[0] == self.model for n in names)
        if not out["model_found"]:
            out["error"] = f"모델 '{self.model}' 없음"
        return out

    def embed(self, texts: list[str]) -> list[list[float]]:
        """임베딩 — 새 API(/api/embed, 묶음) 먼저, 없으면 구형(/api/embeddings, 한 건씩)."""
        items = [str(t or "") for t in (texts or [])]
        if not items:
            return []
        try:
            data = self._request("/api/embed", {"model": self.model, "input": items})
            vecs = data.get("embeddings") if isinstance(data, dict) else None
            if (isinstance(vecs, list) and len(vecs) == len(items)
                    and all(isinstance(v, list) and v for v in vecs)):
                return [[float(x) for x in v] for v in vecs]
            raise OllamaError("임베딩 응답 형식 오류")
        except OllamaError as first_err:
            out: list[list[float]] = []
            for t in items:
                try:
                    data = self._request("/api/embeddings", {"model": self.model, "prompt": t})
                    v = data.get("embedding") if isinstance(data, dict) else None
                    if not isinstance(v, list) or not v:
                        raise OllamaError("임베딩 응답 형식 오류")
                    out.append([float(x) for x in v])
                except OllamaError:
                    raise first_err
            return out


class AISearch:
    """기사 FTS5 인덱스 + Ollama 임베딩 캐시 + 하이브리드 랭킹."""

    def __init__(self, store):
        self.store = store
        self.path = os.path.join(store.data_dir, "local_cache.sqlite3")
        self.lock = threading.RLock()
        self._fts_ok = False
        self._tokenizer = ""
        self._probe_cache: dict = {"key": "", "at": 0.0, "data": None}
        self._init_db()

    # ------------------------------------------------------------ DB
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _create_index_tables(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS article_index ("
            " article_id TEXT PRIMARY KEY, content_hash TEXT NOT NULL, title TEXT, body TEXT,"
            " anchor TEXT, keywords TEXT, author TEXT, air_date TEXT, updated_at TEXT, indexed_at TEXT)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS article_embeddings ("
            " article_id TEXT NOT NULL, content_hash TEXT NOT NULL, model TEXT NOT NULL,"
            " dim INTEGER NOT NULL DEFAULT 0, doc_vec TEXT NOT NULL DEFAULT '[]',"
            " para_vecs TEXT NOT NULL DEFAULT '[]', updated_at TEXT,"
            " PRIMARY KEY (article_id, content_hash, model))")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_article_emb_model ON article_embeddings(model)")

    def _init_db(self) -> None:
        with self.lock:
            conn = self._connect()
            try:
                self._create_index_tables(conn)
                cols = {r[1] for r in conn.execute("PRAGMA table_info(article_index)").fetchall()}
                if not set(_INDEX_COLS).issubset(cols):
                    # 옛/깨진 인덱스 표 → 새로 만들고 다음 sync 때 자동 재구축
                    conn.execute("DROP TABLE IF EXISTS article_index")
                    self._create_index_tables(conn)
                    try:
                        conn.execute("DROP TABLE IF EXISTS article_fts")
                    except sqlite3.Error:
                        pass
                conn.execute("CREATE TABLE IF NOT EXISTS ai_meta (k TEXT PRIMARY KEY, v TEXT)")
                # FTS5 지원 확인 + 한국어 부분일치에 유리한 trigram 토크나이저 우선
                self._fts_ok = False
                self._tokenizer = ""
                for tok in ("trigram", "unicode61"):
                    try:
                        conn.execute(
                            "CREATE VIRTUAL TABLE IF NOT EXISTS article_fts USING fts5("
                            " article_id UNINDEXED, title, body, anchor, keywords, author, air_date,"
                            f" tokenize='{tok}')")
                        self._fts_ok = True
                        self._tokenizer = tok
                        break
                    except sqlite3.Error:
                        try:
                            conn.execute("DROP TABLE IF EXISTS article_fts")
                        except sqlite3.Error:
                            pass
                if self._fts_ok:
                    row = conn.execute("SELECT v FROM ai_meta WHERE k='fts_tokenizer'").fetchone()
                    if row and row[0] and row[0] != self._tokenizer:
                        # 토크나이저가 바뀐 옛 DB → FTS 표를 새로 만들어 재구축
                        conn.execute("DROP TABLE IF EXISTS article_fts")
                        try:
                            conn.execute(
                                "CREATE VIRTUAL TABLE article_fts USING fts5("
                                " article_id UNINDEXED, title, body, anchor, keywords, author, air_date,"
                                f" tokenize='{self._tokenizer}')")
                        except sqlite3.Error:
                            self._fts_ok = False
                    if self._fts_ok:
                        conn.execute("INSERT OR REPLACE INTO ai_meta (k, v) VALUES ('fts_tokenizer', ?)",
                                     (self._tokenizer,))
                conn.commit()
            finally:
                conn.close()

    def _index_consistent(self, conn: sqlite3.Connection, expected: int) -> bool:
        try:
            n_idx = int(conn.execute("SELECT COUNT(*) FROM article_index").fetchone()[0])
        except sqlite3.Error:
            return False
        if n_idx != expected:
            return False
        if not self._fts_ok:
            return True
        try:
            n_fts = int(conn.execute("SELECT COUNT(*) FROM article_fts").fetchone()[0])
        except sqlite3.Error:
            return False
        return n_fts == n_idx

    # ------------------------------------------------------------ 동기화
    def sync(self) -> dict:
        """기사 JSON → article_index / article_fts 증분 동기화(삭제·수정·이전 DB 재구축 포함)."""
        with self.lock:
            docs = self.store._iter_articles()
            records: dict[str, dict] = {}
            for doc in docs:
                rec = article_record(doc)
                if rec["article_id"]:
                    records[rec["article_id"]] = rec
            conn = self._connect()
            try:
                before_index_count = conn.execute("SELECT COUNT(*) FROM article_index").fetchone()[0]
                existing = {r[0]: r[1] for r in conn.execute(
                    "SELECT article_id, content_hash FROM article_index").fetchall()}
                added = updated = 0
                to_write: list[tuple[dict, str]] = []
                for aid, rec in records.items():
                    h = content_hash(rec)
                    if aid not in existing:
                        added += 1
                    elif existing[aid] != h:
                        updated += 1
                    else:
                        continue
                    to_write.append((rec, h))
                removed_ids = [aid for aid in existing if aid not in records]
                rebuilt = False
                consistent = self._index_consistent(conn, len(records))
                if to_write or removed_ids or not consistent:
                    stamp = now_iso()
                    for rec, h in to_write:
                        conn.execute(
                            "INSERT OR REPLACE INTO article_index (article_id, content_hash, title, body, anchor,"
                            " keywords, author, air_date, updated_at, indexed_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (rec["article_id"], h, rec["title"], rec["body"], rec["anchor"], rec["keywords"],
                             rec["author"], rec["air_date"], rec["updated_at"], stamp))
                        if self._fts_ok:
                            conn.execute("DELETE FROM article_fts WHERE article_id=?", (rec["article_id"],))
                            conn.execute(
                                "INSERT INTO article_fts (article_id, title, body, anchor, keywords, author, air_date)"
                                " VALUES (?,?,?,?,?,?,?)",
                                (rec["article_id"], rec["title"], rec["body"], rec["anchor"], rec["keywords"],
                                 rec["author"], rec["air_date"]))
                    for aid in removed_ids:
                        conn.execute("DELETE FROM article_index WHERE article_id=?", (aid,))
                        if self._fts_ok:
                            conn.execute("DELETE FROM article_fts WHERE article_id=?", (aid,))
                        conn.execute("DELETE FROM article_embeddings WHERE article_id=?", (aid,))
                    # FTS 표가 비었거나 어긋나면 article_index 에서 전체 재구축(옛 DB 마이그레이션)
                    if self._fts_ok and not self._index_consistent(conn, len(records)):
                        conn.execute("DELETE FROM article_fts")
                        rows = conn.execute(
                            "SELECT article_id, title, body, anchor, keywords, author, air_date"
                            " FROM article_index").fetchall()
                        conn.executemany(
                            "INSERT INTO article_fts (article_id, title, body, anchor, keywords, author, air_date)"
                            " VALUES (?,?,?,?,?,?,?)", rows)
                        rebuilt = True
                    elif before_index_count == 0 and records and len(to_write) >= len(records):
                        # 빈 인덱스에서 전 기사를 새로 채움 = 옛 DB 마이그레이션 재구축
                        rebuilt = True
                    conn.execute("INSERT OR REPLACE INTO ai_meta (k, v) VALUES ('last_sync', ?)", (stamp,))
                    conn.execute("INSERT OR REPLACE INTO ai_meta (k, v) VALUES ('indexed', ?)",
                                 (str(len(records)),))
                    conn.commit()
                return {"indexed": len(records), "added": added, "updated": updated,
                        "removed": len(removed_ids), "rebuilt": rebuilt,
                        "fts5": self._fts_ok, "tokenizer": self._tokenizer}
            finally:
                conn.close()

    # ------------------------------------------------------------ 설정·상태
    def _ai_config(self) -> dict:
        block = self.store.settings.get("ai") or {}
        timeout = block.get("timeout_sec", DEFAULT_TIMEOUT)
        try:
            timeout = max(0.2, min(10.0, float(timeout)))
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT
        return {
            "enabled": bool(block.get("enabled", True)),
            "ollama_url": str(block.get("ollama_url") or DEFAULT_OLLAMA_URL),
            "model": str(block.get("model") or DEFAULT_MODEL),
            "timeout_sec": timeout,
        }

    def _probe(self, cfg: dict, use_cache: bool = True) -> dict:
        key = f"{cfg['ollama_url']}|{cfg['model']}|{cfg['timeout_sec']}"
        now = time.time()
        cached = self._probe_cache
        if use_cache and cached.get("key") == key and cached.get("data") and now - cached.get("at", 0.0) < PROBE_CACHE_SEC:
            return dict(cached["data"])
        try:
            data = OllamaClient(cfg["ollama_url"], cfg["model"], cfg["timeout_sec"]).probe()
        except Exception as exc:  # pragma: no cover - 방어
            data = {"url": cfg["ollama_url"], "reachable": False, "model": cfg["model"],
                    "model_found": False, "models": [], "error": str(exc)}
        self._probe_cache = {"key": key, "at": now, "data": data}
        return dict(data)

    def status(self, probe: bool = True, use_cache: bool = False) -> dict:
        """GET /api/ai/status — Ollama 도달 여부·모델·인덱스·임베딩 수를 솔직하게 보고."""
        cfg = self._ai_config()
        sync_info: dict = {}
        try:
            sync_info = self.sync()
        except Exception as exc:  # pragma: no cover - 방어
            sync_info = {"error": str(exc)}
        try:
            conn = self._connect()
            try:
                indexed = int(conn.execute("SELECT COUNT(*) FROM article_index").fetchone()[0])
                emb_total = int(conn.execute("SELECT COUNT(DISTINCT article_id) FROM article_embeddings").fetchone()[0])
                emb_model = int(conn.execute(
                    "SELECT COUNT(DISTINCT article_id) FROM article_embeddings WHERE model=?",
                    (cfg["model"],)).fetchone()[0])
            finally:
                conn.close()
        except Exception:  # pragma: no cover
            indexed = emb_total = emb_model = 0
        if not cfg["enabled"]:
            p = {"url": cfg["ollama_url"], "reachable": False, "model": cfg["model"],
                 "model_found": False, "models": [], "error": "AI 검색이 꺼져 있습니다."}
        elif probe:
            p = self._probe(cfg, use_cache=use_cache)
        else:
            p = {"url": cfg["ollama_url"], "reachable": False, "model": cfg["model"],
                 "model_found": False, "models": [], "error": "확인 안 함"}
        ai_online = bool(cfg["enabled"] and p.get("reachable") and p.get("model_found"))
        return {
            "ok": True,
            "engine": "ollama+fts5" if ai_online else "fts5",
            "ai_online": ai_online,
            "enabled": cfg["enabled"],
            "ollama": {"url": p.get("url") or cfg["ollama_url"], "reachable": bool(p.get("reachable")),
                       "model": cfg["model"], "model_found": bool(p.get("model_found")),
                       "models": p.get("models") or [], "error": p.get("error") or "",
                       "probed": bool(probe)},
            "index": {"fts5": self._fts_ok, "tokenizer": self._tokenizer, "indexed": indexed,
                      "articles": int(sync_info.get("indexed", indexed) or 0),
                      "embeddings": emb_total, "embeddings_for_model": emb_model,
                      "sync": sync_info},
            "timeout_sec": cfg["timeout_sec"],
        }

    # ------------------------------------------------------------ 검색
    @staticmethod
    def _keyword_match(rec: dict, tokens: list[str]) -> dict | None:
        """모든 검색어 토큰이 어느 필드엔가 들어 있으면 점수·일치 필드, 아니면 None."""
        hay = {
            "title": str(rec.get("title") or "").lower(),
            "body": str(rec.get("body") or "").lower(),
            "anchor": str(rec.get("anchor") or "").lower(),
            "keywords": str(rec.get("keywords") or "").lower(),
            "author": str(rec.get("author") or "").lower(),
            "date": str(rec.get("air_date") or "").lower(),
        }
        fields: set[str] = set()
        raw = 0.0
        for t in tokens:
            best = 0.0
            found = False
            for f in FIELD_ORDER:
                c = hay[f].count(t)
                if c:
                    found = True
                    w = FIELD_WEIGHTS[f]
                    best = max(best, w)
                    raw += min(c, 3) * w * 0.15       # 같은 토큰이 여러 번 나오면 조금 더
                    fields.add(f)
            if not found:
                return None
            raw += best
        norm = max(0.0, min(1.0, raw / (len(tokens) * 3.0)))
        return {"norm": norm, "raw": raw, "fields": fields}

    @staticmethod
    def _build_snippet(rec: dict, tokens: list[str], qvec: list[float] | None,
                       para_vecs: list[list[float]] | None) -> tuple[str, str, str]:
        """검색어가 걸린 문단(없으면 의미상 가장 가까운 문단/제목)을 골라 강조 HTML 조각을 만든다."""
        paras = doc_paragraphs(rec)
        title = str(rec.get("title") or "")
        token_set = [t for t in (tokens or []) if t]
        if not paras:
            return title, highlight_html(title, tokens), "title"
        hits_list: list[float] = []
        sims_list: list[float] = []
        for i, p in enumerate(paras):
            low = p["text"].lower()
            hits = 0.0
            for t in token_set:
                c = low.count(t)
                if c:
                    hits += FIELD_WEIGHTS.get(p["field"], 1.0) * min(c, 3)
            hits_list.append(hits)
            sims_list.append(cosine(qvec, para_vecs[i]) if (qvec and para_vecs and i < len(para_vecs)) else -1.0)
        max_hits = max(hits_list) if hits_list else 0.0
        if max_hits <= 0.0 and token_set:
            # 본문·앵커 문단에는 없고 제목·키워드에만 걸린 검색어 → 제목을 강조해 보여 준다
            title_low = title.lower()
            if any(t in title_low for t in token_set):
                return title, highlight_html(title, tokens), "title"
            kw = str(rec.get("keywords") or "")
            if kw and any(t in kw.lower() for t in token_set):
                snip = ("키워드: " + kw)[:220]
                return snip, highlight_html(snip, tokens), "keywords"
        best_i = 0
        best_key = (-1.0, -2.0)
        for i in range(len(paras)):
            key = (hits_list[i], sims_list[i])
            if key > best_key:
                best_key = key
                best_i = i
        p = paras[best_i]
        text = p["text"]
        low = text.lower()
        idx = -1
        for t in token_set:
            j = low.find(t)
            if j >= 0 and (idx < 0 or j < idx):
                idx = j
        if len(text) <= 220:
            window = text
        elif idx < 0:
            window = text[:220].rstrip() + "…"
        else:
            start = max(0, idx - 70)
            end = min(len(text), start + 220)
            if end - start < 220 and start > 0:
                start = max(0, end - 220)
            window = ("…" if start > 0 else "") + text[start:end].strip() + ("…" if end < len(text) else "")
        return window, highlight_html(window, tokens), p["field"]

    def _fts_candidates(self, conn: sqlite3.Connection, tokens: list[str]) -> tuple[set[str], dict[str, float]]:
        """FTS5(트라이그램) 후보 + 짧은 토큰용 LIKE 폴백 후보."""
        ids: set[str] = set()
        bm25: dict[str, float] = {}
        long_toks = [t for t in tokens if len(t) >= 3]
        if self._fts_ok and long_toks:
            expr = " AND ".join('"' + t.replace('"', '""') + '"' for t in long_toks)
            try:
                for aid, bm in conn.execute(
                        "SELECT article_id, bm25(article_fts) FROM article_fts"
                        " WHERE article_fts MATCH ? ORDER BY bm25(article_fts) LIMIT 300", (expr,)).fetchall():
                    ids.add(aid)
                    bm25[aid] = float(bm)
            except sqlite3.Error:
                ids = set()
                bm25 = {}
        if not ids:
            # 2자 이하 토큰만 있거나 FTS5 미지원 → 토큰별 LIKE(이스케이프) 폴백
            clauses: list[str] = []
            params: list[str] = []
            cols = ("title", "body", "anchor", "keywords", "author", "air_date")
            for t in tokens:
                like = "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                clauses.append("(" + " OR ".join(
                    f"lower({c}) LIKE ? ESCAPE '\\'" for c in cols) + ")")
                params.extend([like] * len(cols))
            try:
                for (aid,) in conn.execute(
                        "SELECT article_id FROM article_index WHERE " + " AND ".join(clauses), params).fetchall():
                    ids.add(aid)
            except sqlite3.Error:
                pass
        return ids, bm25

    def search(self, q: str, mode: str = "auto", limit: int = 20, actor: dict | None = None,
               filters: dict | None = None) -> dict:
        """스마트 검색 — Ollama 임베딩(가능할 때) + FTS5 키워드 하이브리드, 불가 시 FTS5 폴백."""
        started = time.time()
        q = str(q or "").strip()
        mode = str(mode or "auto").strip().lower()
        if mode not in ("auto", "ai", "fts"):
            mode = "auto"
        try:
            limit = max(1, min(100, int(limit or 20)))
        except (TypeError, ValueError):
            limit = 20
        filters = filters if isinstance(filters, dict) else {}
        cfg = self._ai_config()
        tokens = query_tokens(q)
        sync_info = self.sync()
        base_out = {
            "query": q, "mode": mode, "limit": limit, "engine": "fts5", "count": 0, "results": [],
            "ai": {"used": False, "enabled": cfg["enabled"], "reachable": False, "model": cfg["model"],
                   "url": cfg["ollama_url"], "model_found": False, "error": "",
                   "embedded_docs": 0, "cached_docs": 0},
            "fts": {"available": self._fts_ok, "tokenizer": self._tokenizer,
                    "candidates": 0, "indexed": int(sync_info.get("indexed", 0) or 0)},
            "took_ms": 0,
        }
        if not q or not tokens:
            base_out["engine"] = "fts5"
            base_out["took_ms"] = int((time.time() - started) * 1000)
            return base_out

        docs = {d["id"]: d for d in self.store._iter_articles()}
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT article_id, content_hash, title, body, anchor, keywords, author, air_date, updated_at"
                " FROM article_index").fetchall()
            recs: list[dict] = []
            for r in rows:
                rec = {"article_id": r[0], "content_hash": r[1], "title": r[2], "body": r[3],
                       "anchor": r[4], "keywords": r[5], "author": r[6], "air_date": r[7],
                       "updated_at": r[8]}
                doc = docs.get(rec["article_id"])
                if not doc:
                    continue
                if filters.get("status") and (doc.get("status") or "draft") != filters["status"]:
                    continue
                if filters.get("type") and (doc.get("type") or "") != filters["type"]:
                    continue
                if filters.get("date") and (doc.get("air_date") or "") != filters["date"]:
                    continue
                if filters.get("author") and filters["author"] not in (doc.get("author") or ""):
                    continue
                rec["_doc"] = doc
                recs.append(rec)

            fts_ids, fts_bm25 = self._fts_candidates(conn, tokens)
            base_out["fts"]["candidates"] = len(fts_ids)

            # ── Ollama 임베딩 시도 (mode=fts 이거나 꺼져 있으면 건너뛴다)
            qvec: list[float] | None = None
            embeddings: dict[str, dict] = {}
            ai = base_out["ai"]
            if mode in ("auto", "ai") and cfg["enabled"]:
                client = OllamaClient(cfg["ollama_url"], cfg["model"], cfg["timeout_sec"])
                probe = self._probe(cfg, use_cache=False)
                ai.update({"reachable": bool(probe.get("reachable")),
                           "model_found": bool(probe.get("model_found"))})
                if probe.get("reachable") and probe.get("model_found"):
                    try:
                        qv = client.embed([q])
                        if qv and qv[0]:
                            qvec = qv[0]
                        else:
                            raise OllamaError("빈 임베딩")
                    except OllamaError as exc:
                        ai["error"] = str(exc)
                        qvec = None
                else:
                    ai["error"] = probe.get("error") or "Ollama에 연결할 수 없습니다."
                if qvec is not None:
                    cached_rows = conn.execute(
                        "SELECT article_id, content_hash, doc_vec, para_vecs FROM article_embeddings"
                        " WHERE model=?", (cfg["model"],)).fetchall()
                    cached = {r[0]: (r[1], r[2], r[3]) for r in cached_rows}
                    need: list[dict] = []
                    for rec in recs:
                        hit = cached.get(rec["article_id"])
                        if hit and hit[0] == rec["content_hash"]:
                            try:
                                embeddings[rec["article_id"]] = {
                                    "doc_vec": json.loads(hit[1] or "[]"),
                                    "para_vecs": json.loads(hit[2] or "[]"),
                                }
                                ai["cached_docs"] += 1
                                continue
                            except (json.JSONDecodeError, TypeError):
                                pass
                        need.append(rec)
                    for rec in need[:EMBED_DOCS_PER_CALL]:
                        try:
                            paras = doc_paragraphs(rec)
                            texts = [embedding_text(rec)] + [p["text"] for p in paras[:MAX_PARAGRAPHS]]
                            vecs = client.embed(texts)
                            if not vecs or len(vecs) != len(texts):
                                raise OllamaError("임베딩 개수가 맞지 않습니다.")
                            doc_vec = vecs[0]
                            para_vecs = vecs[1:]
                            conn.execute(
                                "INSERT OR REPLACE INTO article_embeddings"
                                " (article_id, content_hash, model, dim, doc_vec, para_vecs, updated_at)"
                                " VALUES (?,?,?,?,?,?,?)",
                                (rec["article_id"], rec["content_hash"], cfg["model"], len(doc_vec),
                                 json.dumps(doc_vec), json.dumps(para_vecs), now_iso()))
                            embeddings[rec["article_id"]] = {"doc_vec": doc_vec, "para_vecs": para_vecs}
                            ai["embedded_docs"] += 1
                        except OllamaError as exc:
                            ai["error"] = str(exc)
                            break
                    if ai["embedded_docs"] or ai["cached_docs"]:
                        conn.commit()
            used_ai = bool(qvec is not None and embeddings)
            if used_ai and ai.get("error"):
                # 일부만 임베딩했어도 검색은 하이브리드로 — 오류 메시지는 남겨 둔다
                pass
            ai["used"] = used_ai
            engine = "ollama+fts5" if used_ai else "fts5"

            # ── 점수: 키워드 매칭 + (임베딩 있으면) 코사인 하이브리드
            scored: list[dict] = []
            for rec in recs:
                aid = rec["article_id"]
                kw = self._keyword_match(rec, tokens)
                emb = embeddings.get(aid)
                sim = cosine(qvec, emb["doc_vec"]) if (qvec is not None and emb) else None
                if kw is None and (sim is None or sim < SEMANTIC_MIN):
                    continue
                kw_norm = kw["norm"] if kw else 0.0
                if sim is not None and kw is not None:
                    score = HYBRID_AI_WEIGHT * max(0.0, sim) + HYBRID_FTS_WEIGHT * kw_norm
                elif sim is not None:
                    score = HYBRID_AI_WEIGHT * max(0.0, sim)
                else:
                    score = HYBRID_FTS_WEIGHT * kw_norm
                if aid in fts_bm25:      # 동점일 때 FTS bm25 로 미세하게 가른다
                    score += 0.02 * (1.0 / (1.0 + abs(fts_bm25[aid]) * 1000.0))
                fields = set(kw["fields"]) if kw else set()
                snippet, snippet_html, snippet_field = self._build_snippet(
                    rec, tokens, qvec, emb["para_vecs"] if emb else None)
                if kw is None and sim is not None:
                    fields.add("semantic")
                elif snippet_field and (snippet_field == "title" or any(t in snippet.lower() for t in tokens)):
                    fields.add(snippet_field)
                matched_fields = sorted(fields, key=lambda f: FIELD_ORDER.index(f) if f in FIELD_ORDER else 99)
                scored.append({
                    "rec": rec, "score": score, "kw_norm": kw_norm,
                    "sim": sim, "snippet": snippet, "snippet_html": snippet_html,
                    "snippet_field": snippet_field, "matched_fields": matched_fields,
                })
            scored.sort(key=lambda x: (round(x["score"], 9), str(x["rec"].get("updated_at") or "")), reverse=True)
            results = []
            for item in scored[:limit]:
                rec = item["rec"]
                doc = rec["_doc"]
                try:
                    summary = self.store._article_summary(doc, actor)
                except Exception:  # pragma: no cover
                    summary = {"id": doc.get("id"), "title": doc.get("title", "")}
                results.append({
                    "article": summary,
                    "score": round(float(item["score"]), 4),
                    "keyword_score": round(float(item["kw_norm"]), 4),
                    "similarity": round(float(item["sim"]), 4) if item["sim"] is not None else None,
                    "snippet": item["snippet"],
                    "snippet_html": item["snippet_html"],
                    "snippet_field": item["snippet_field"],
                    "matched_fields": item["matched_fields"],
                })
            base_out.update({
                "engine": engine, "count": len(results), "results": results,
                "took_ms": int((time.time() - started) * 1000),
                "fts": {**base_out["fts"], "candidates": len(fts_ids)},
            })
            return base_out
        finally:
            conn.close()
