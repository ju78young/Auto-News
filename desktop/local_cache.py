# -*- coding: utf-8 -*-
"""전산실 중계서버 로컬 SQLite 캐시 (v2.0 하이브리드).

원본은 data/ 의 JSON 파일(오프라인 동작)이고, Supabase(메인)와 12초 주기(5~300초 설정)로
맞추는 동안 화면·프롬프터·뷰어가 빠르게 읽을 수 있도록 같은 내용을 SQLite 에 비춰 둔다.
외부 패키지 없이 표준 라이브러리 sqlite3 만 쓴다.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _interval(value) -> int:
    try:
        return max(5, min(300, int(value)))
    except (TypeError, ValueError):
        return 12


def _read_json(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


class LocalCache:
    def __init__(self, store, ai_search=None):
        self.store = store
        self.ai_search = ai_search      # v2.2 — 같은 SQLite DB의 기사 FTS5 인덱스·임베딩 캐시(선택)
        self.path = os.path.join(store.data_dir, "local_cache.sqlite3")
        self.lock = threading.RLock()
        self._last_sync = ""
        self._last_count = 0
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS docs ("
                    " key TEXT PRIMARY KEY, kind TEXT, updated_at TEXT, rev INTEGER, body TEXT)")
                conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
                # v2.1.9 — 자주 쓰는 조회(종류별·최신순·판번호)에 맞춘 인덱스. 이미 있는 DB에도 IF NOT EXISTS 로 추가된다.
                conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_kind ON docs(kind)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_kind_updated ON docs(kind, updated_at DESC)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_updated ON docs(updated_at DESC)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_rev ON docs(rev DESC)")
                conn.commit()
            finally:
                conn.close()

    @property
    def enabled(self) -> bool:
        block = self.store.settings.get("local_cache") or {}
        return bool(block.get("enabled", True))

    @property
    def interval_sec(self) -> int:
        block = self.store.settings.get("local_cache") or {}
        return _interval(block.get("interval_sec") or 12)

    def sync(self) -> dict:
        """JSON 원본 → SQLite 캐시로 현재 문서를 비춘다."""
        if not self.enabled:
            return {"ok": True, "skipped": True}
        docs: list[tuple[str, str, str, int, str]] = []
        store = self.store
        with store.lock:
            try:
                for name in sorted(os.listdir(store.articles_dir)):
                    if name.startswith("art_") and name.endswith(".json"):
                        path = os.path.join(store.articles_dir, name)
                        doc = _read_json(path)
                        if isinstance(doc, dict) and doc.get("id"):
                            docs.append((f"articles/{name}", "article", str(doc.get("updated_at") or ""),
                                         int(doc.get("rev") or 1), json.dumps(doc, ensure_ascii=False)))
            except FileNotFoundError:
                pass
            for kind, folder in (("cuesheet", store.cuesheets_dir), ("notice", store.notices_dir),
                                 ("planning", store.planning_dir)):
                try:
                    names = sorted(os.listdir(folder))
                except FileNotFoundError:
                    continue
                for name in names:
                    if not name.endswith(".json"):
                        continue
                    doc = _read_json(os.path.join(folder, name))
                    if isinstance(doc, dict):
                        key = f"{folder.split(os.sep)[-1]}/{name}"
                        docs.append((key, kind, str(doc.get("updated_at") or ""),
                                     int(doc.get("rev") or 1), json.dumps(doc, ensure_ascii=False)))
            for fname in ("users.json", "programs.json", "branding.json"):
                path = os.path.join(store.data_dir, fname)
                doc = _read_json(path)
                if isinstance(doc, dict):
                    docs.append((fname, "meta", str(doc.get("updated_at") or ""),
                                 int(doc.get("rev") or 1), json.dumps(doc, ensure_ascii=False)))
        with self.lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN")
                conn.execute("DELETE FROM docs")
                conn.executemany("INSERT OR REPLACE INTO docs (key, kind, updated_at, rev, body) "
                                 "VALUES (?, ?, ?, ?, ?)", docs)
                stamp = now_iso()
                conn.executemany("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", [
                    ("last_sync", stamp), ("docs", str(len(docs))),
                    ("interval_sec", str(self.interval_sec)),
                    ("updated_at", str(store.settings.get("updated_at") or "")),
                ])
                conn.commit()
            finally:
                conn.close()
            self._last_sync = stamp
            self._last_count = len(docs)
        # v2.2 — 문서 캐시를 비춘 김에 기사 FTS5 검색 인덱스·임베딩 캐시도 증분 동기화한다
        if self.ai_search is not None:
            try:
                self.ai_search.sync()
            except Exception:
                pass
        return {"ok": True, "docs": len(docs), "last_sync": self._last_sync, "interval_sec": self.interval_sec}

    def status(self) -> dict:
        last = self._last_sync
        count = self._last_count
        try:
            conn = self._connect()
            try:
                row = conn.execute("SELECT v FROM meta WHERE k='last_sync'").fetchone()
                if row:
                    last = row[0]
                row = conn.execute("SELECT COUNT(*) FROM docs").fetchone()
                count = int(row[0]) if row else count
            finally:
                conn.close()
        except Exception:
            pass
        size = os.path.getsize(self.path) if os.path.exists(self.path) else 0
        return {
            "enabled": self.enabled, "sqlite": True, "interval_sec": self.interval_sec,
            "docs": count, "last_sync": last, "size_bytes": size,
            "path": os.path.basename(self.path),
            "fts5": bool(getattr(self.ai_search, "_fts_ok", False)) if self.ai_search is not None else False,
        }
