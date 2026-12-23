"""Supabase(PostgREST) 클라우드 DB 연동 + 양방향 동기화.

구조
* 인터넷이 되는 PC 1대(메인 PC)의 `server.py` 만 Supabase 에 접속한다.
  → 사내망의 데스크·프롬프터·송출 PC 는 메인 PC 의 로컬 API 만 쓴다(인터넷 불필요).
* 외부(폰·노트북·GitHub Pages)에서는 같은 테이블에 브라우저가 직접 붙는다(docs/cloud.js).
* 주소와 anon 키는 코드에 넣지 않는다 — 설정 화면에서 입력하면 data/settings.json 에만 저장된다.

테이블 (supabase_schema.sql 참고)
    nd_articles   기사 1건 = 행 1개
    nd_cuesheets  뉴스·날짜별 큐시트 1개 (id = '<날짜>_<뉴스ID>')
    nd_notices    공지 1건 = 행 1개
    nd_meta       공유 설정(users / programs / branding / admin / settings)

동기화 규칙
* 행마다 updated_at 이 더 새로운 쪽을 남긴다(last-write-wins).
* 삭제: 기사·공지는 deleted=true 로 알리고, 큐시트는 행을 지운다.
  로컬 삭제 기록(deleted.json)은 상대가 더 새로 고치지 않았을 때만 적용한다.
* 외부 라이브러리 없이 표준 라이브러리(urllib)만 사용한다.
"""
from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from drive import parse_time

KST = timezone(timedelta(hours=9))
TABLES = ("nd_articles", "nd_cuesheets", "nd_notices", "nd_meta", "nd_plans", "nd_cg_requests")
META_KEYS = ("users", "programs", "branding", "admin", "settings", "locks")
PAGE_SIZE = 1000


def _now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def normalize_url(url: str) -> str:
    """'https://xxx.supabase.co/' 같은 표기를 API 주소로 정리한다."""
    url = (url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    url = url.rstrip("/")
    for tail in ("/rest/v1", "/rest"):
        if url.endswith(tail):
            url = url[: -len(tail)]
    return url


class SupabaseError(Exception):
    def __init__(self, message: str, status: int = 0, code: str = ""):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


# ---------------------------------------------------------------- REST 클라이언트
class SupabaseClient:
    """PostgREST(`/rest/v1/...`) 만 쓰는 최소 클라이언트."""

    def __init__(self, url: str = "", key: str = "", timeout: int = 25):
        self.url = normalize_url(url)
        self.key = (key or "").strip()
        self.timeout = timeout

    @classmethod
    def from_settings(cls, settings: dict) -> "SupabaseClient":
        block = (settings or {}).get("supabase") or {}
        return cls(block.get("url", ""), block.get("anon_key", ""))

    @property
    def configured(self) -> bool:
        return bool(self.url and self.key)

    def status(self) -> dict:
        return {"configured": self.configured, "url": self.url,
                "key_tail": ("…" + self.key[-6:]) if self.key else ""}

    # ------------------------------------------------------------ 요청
    def _headers(self, extra: dict | None = None) -> dict:
        headers = {
            "apikey": self.key,
            "Authorization": "Bearer " + self.key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        headers.update(extra or {})
        return headers

    def request(self, method: str, path: str, body=None, extra_headers: dict | None = None,
                params: dict | None = None):
        if not self.configured:
            raise SupabaseError("Supabase 주소와 anon 키가 설정되지 않았습니다.", code="not_configured")
        url = self.url + "/rest/v1/" + path.lstrip("/")
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=self._headers(extra_headers))
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else []
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            message, code = raw[:300], ""
            try:
                payload = json.loads(raw)
                message = payload.get("message") or payload.get("hint") or message
                code = payload.get("code") or ""
            except json.JSONDecodeError:
                pass
            raise SupabaseError(f"Supabase 오류({exc.code}): {message}", exc.code, code)
        except urllib.error.URLError as exc:
            raise SupabaseError(f"Supabase에 연결할 수 없습니다(인터넷 확인): {exc.reason}",
                                code="network")
        except TimeoutError:
            raise SupabaseError("Supabase 응답이 너무 늦습니다(인터넷 확인).", code="timeout")

    # ------------------------------------------------------------ 표 다루기
    def select_all(self, table: str, page: int = PAGE_SIZE, params: dict | None = None) -> list[dict]:
        rows: list[dict] = []
        offset = 0
        while True:
            query = {"select": "*", "order": "updated_at.asc", "limit": page, "offset": offset}
            query.update(params or {})
            chunk = self.request("GET", table, params=query)
            if not isinstance(chunk, list):
                break
            rows.extend(chunk)
            if len(chunk) < page:
                break
            offset += page
        return rows

    def upsert(self, table: str, rows: list[dict]) -> None:
        if not rows:
            return
        self.request("POST", table, body=rows,
                     params={"on_conflict": "id"},
                     extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"})

    def update(self, table: str, row_id: str, fields: dict) -> None:
        self.request("PATCH", table, body=fields, params={"id": "eq." + row_id},
                     extra_headers={"Prefer": "return=minimal"})

    def delete(self, table: str, row_id: str) -> None:
        self.request("DELETE", table, params={"id": "eq." + row_id},
                     extra_headers={"Prefer": "return=minimal"})

    def ping(self) -> dict:
        """연결 확인 — 주소·키가 맞는지, 테이블(SQL)이 만들어졌는지."""
        result = {"ok": False, "reachable": False, "tables_ok": False, "message": ""}
        if not self.configured:
            result["message"] = "주소와 anon 키를 먼저 입력해 주세요."
            return result
        try:
            rows = self.request("GET", "nd_meta", params={"select": "key", "limit": 1})
            result.update(ok=True, reachable=True, tables_ok=True,
                          message="연결되었습니다. 테이블도 준비되어 있습니다.")
            result["rows"] = len(rows or [])
            return result
        except SupabaseError as exc:
            result["message"] = exc.message
            result["status"] = exc.status
            if exc.status in (401, 403):
                result["reachable"] = True
                result["message"] = "주소는 맞지만 anon 키가 올바르지 않습니다. Project Settings → API 의 anon public 키를 확인하세요."
            elif exc.status == 404 or exc.code in ("PGRST205", "42P01"):
                result["reachable"] = True
                result["message"] = ("연결은 되었지만 nd_meta 테이블이 없습니다. "
                                     "SQL Editor 에서 supabase_schema.sql 을 실행해 주세요.")
            return result


# ---------------------------------------------------------------- 동기화 엔진
class SupabaseSync:
    """로컬 data/ ⇄ Supabase 양방향 동기화."""

    def __init__(self, store, client: SupabaseClient, state_path: str | None = None, logger=None):
        self.store = store
        self.client = client
        self.state_path = state_path or os.path.join(store.data_dir, "_supabase.json")
        self.log = logger or (lambda *a, **k: None)
        self._lock = threading.RLock()
        self._state = self._load_state()

    # ------------------------------------------------------------ 상태 파일
    def _load_state(self) -> dict:
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            state = {}
        state.setdefault("synced", {})
        state.setdefault("pulled_at", {})
        state.setdefault("last_sync", None)
        state.setdefault("last_result", None)
        return state

    def _save_state(self) -> None:
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.state_path)

    def status(self) -> dict:
        return {
            "configured": self.client.configured,
            "url": self.client.url,
            "last_sync": self._state.get("last_sync"),
            "last_result": self._state.get("last_result"),
            "tracked": len(self._state.get("synced", {})),
        }

    def reset_tracking(self) -> None:
        """주소·키를 바꿨을 때 동기화 기준을 지운다(다음 동기화에서 전체 비교)."""
        self._state["synced"] = {}
        self._state["pulled_at"] = {}
        self._save_state()

    def _remember(self, key: str, updated_at: str) -> None:
        self._state["synced"][key] = updated_at or ""

    def _forget(self, key: str) -> None:
        self._state["synced"].pop(key, None)

    # ------------------------------------------------------------ 행 변환
    @staticmethod
    def article_row(doc: dict) -> dict:
        return {
            "id": doc["id"],
            "title": doc.get("title") or "",
            "category": doc.get("type") or "",
            "status": doc.get("status") or "draft",
            "author": doc.get("author") or "",
            "clip_id": doc.get("clip_id") or "",
            "anchor_ment": doc.get("anchor") or "",
            "body": doc.get("body") or "",
            "duration_sec": int(doc.get("duration_sec") or 0),
            "breaking": bool(doc.get("breaking")),
            "updated_at": doc.get("updated_at") or _now_iso(),
            "deleted": bool(doc.get("deleted")),
            "data": doc,
        }

    @staticmethod
    def notice_row(doc: dict) -> dict:
        return {
            "id": doc["id"],
            "title": doc.get("title") or "",
            "body": doc.get("body") or "",
            "author": doc.get("author") or "",
            "pinned": bool(doc.get("pinned")),
            "updated_at": doc.get("updated_at") or _now_iso(),
            "deleted": bool(doc.get("deleted")),
            "data": doc,
        }

    @staticmethod
    def cuesheet_row(doc: dict) -> dict:
        return {
            "id": f"{doc['date']}_{doc['news_id']}",
            "news_id": doc.get("news_id") or "",
            "news_date": doc.get("date"),
            "locked": bool(doc.get("locked")),
            "updated_at": doc.get("updated_at") or _now_iso(),
            "data": doc,
        }

    @staticmethod
    def plan_row(doc: dict) -> dict:
        return {
            "id": doc.get("date") or doc.get("id"),
            "news_date": doc.get("date"),
            "updated_at": doc.get("updated_at") or _now_iso(),
            "data": doc,
        }

    @staticmethod
    def cg_row(doc: dict) -> dict:
        return {
            "id": doc["id"],
            "title": doc.get("title") or "",
            "status": doc.get("status") or "요청",
            "article_id": doc.get("article_id") or "",
            "updated_at": doc.get("updated_at") or _now_iso(),
            "data": doc,
        }

    @staticmethod
    def cg_from_row(row: dict) -> dict:
        doc = row.get("data")
        if isinstance(doc, dict) and doc.get("id"):
            return doc
        return {"id": row.get("id"), "title": row.get("title") or "", "status": row.get("status") or "요청",
                "article_id": row.get("article_id") or "", "items": [], "attachments": [],
                "updated_at": row.get("updated_at"), "rev": 1}

    @staticmethod
    def plan_from_row(row: dict) -> dict:
        doc = row.get("data")
        if isinstance(doc, dict) and doc.get("date"):
            return doc
        return {"id": row.get("id"), "date": str(row.get("news_date") or row.get("id") or ""),
                "issues": [], "dispatch": [], "updated_at": row.get("updated_at"), "rev": 1}

    @staticmethod
    def article_from_row(row: dict) -> dict:
        doc = row.get("data")
        if isinstance(doc, dict) and doc.get("id"):
            return doc
        return {
            "id": row.get("id"), "title": row.get("title") or "", "type": row.get("category") or "기타",
            "anchor": row.get("anchor_ment") or "", "body": row.get("body") or "",
            "clip_id": row.get("clip_id") or "", "author": row.get("author") or "", "author_id": "",
            "status": row.get("status") or "draft", "duration_sec": int(row.get("duration_sec") or 0),
            "breaking": bool(row.get("breaking")), "keywords": [], "air_date": "",
            "created_at": row.get("updated_at"), "updated_at": row.get("updated_at"), "rev": 1,
        }

    @staticmethod
    def notice_from_row(row: dict) -> dict:
        doc = row.get("data")
        if isinstance(doc, dict) and doc.get("id"):
            return doc
        return {
            "id": row.get("id"), "title": row.get("title") or "", "body": row.get("body") or "",
            "author": row.get("author") or "", "author_id": "", "pinned": bool(row.get("pinned")),
            "created_at": row.get("updated_at"), "updated_at": row.get("updated_at"), "rev": 1,
        }

    @staticmethod
    def cuesheet_from_row(row: dict) -> dict:
        doc = row.get("data")
        if isinstance(doc, dict) and doc.get("date"):
            return doc
        return {"date": str(row.get("news_date") or ""), "news_id": row.get("news_id") or "",
                "locked": bool(row.get("locked")), "updated_at": row.get("updated_at"),
                "status": "confirmed" if row.get("locked") else "draft", "items": []}

    # ------------------------------------------------------------ 로컬 문서 수집
    def _local_docs(self, prefix: str) -> dict[str, tuple[str, dict]]:
        """{id: (sync_key, doc)} 형태로 로컬 파일을 모은다."""
        out: dict[str, tuple[str, dict]] = {}
        for key in self.store.sync_keys():
            if not (key.startswith(prefix) and key.endswith(".json")):
                continue
            text = self.store.read_sync_file(key)
            if not text:
                continue
            try:
                doc = json.loads(text)
            except json.JSONDecodeError:
                continue
            if not isinstance(doc, dict):
                continue
            rid = doc.get("id")
            if not rid and doc.get("date") and doc.get("news_id"):
                rid = f"{doc['date']}_{doc['news_id']}"  # 큐시트는 날짜·뉴스 조합이 ID
            if rid:
                out[str(rid)] = (key, doc)
        return out

    # ------------------------------------------------------------ 동기화 단계
    def _sync_rows(self, table: str, prefix: str, to_row, from_row, result: dict,
                   soft_delete: bool) -> None:
        since = self._state["pulled_at"].get(table)
        params = {}
        if since:
            # 조금 겹쳐서 받는다(두 PC 시계 차이·동기화 도중 쓰기 대비)
            start = parse_time(since) - timedelta(seconds=180)
            params["updated_at"] = "gte." + start.isoformat()
        mark_at = _now_iso()
        remote = {}
        for row in self.client.select_all(table, params=params):
            if row.get("id"):
                remote[str(row["id"])] = row
        self._state["pulled_at"][table] = mark_at
        local = self._local_docs(prefix)
        tombs = self.store.tombstones()

        # ── 받아오기 / 상대가 지운 것 반영
        for rid, row in remote.items():
            key = f"{prefix}{rid}.json"
            r_ts = parse_time(row.get("updated_at"))
            entry = local.get(rid)
            if row.get("deleted"):
                if entry and parse_time(entry[1].get("updated_at")) <= r_ts:
                    self.store.delete_sync_file(key)
                    self.store.record_deletion(key, "클라우드")
                    self._forget(key)
                    local.pop(rid, None)
                    result["deleted_local"] += 1
                continue
            doc = from_row(row)
            if entry is None:
                tomb = tombs.get(key)
                if tomb and parse_time(tomb.get("deleted_at")) >= r_ts:
                    continue  # 내가 지운 것을 되살리지 않는다
                self.store.write_sync_file(key, _dump(doc))
                self._remember(key, doc.get("updated_at") or row.get("updated_at") or "")
                if tomb:
                    self.store.purge_tombstone(key)  # 상대가 더 새로 고쳤으니 되살린다
                local[rid] = (key, doc)
                result["pulled"] += 1
                continue
            l_ts = parse_time(entry[1].get("updated_at"))
            if l_ts < r_ts:
                self.store.write_sync_file(key, _dump(doc))
                self._remember(key, doc.get("updated_at") or row.get("updated_at") or "")
                local[rid] = (key, doc)
                result["pulled"] += 1
            elif l_ts == r_ts:
                self._remember(key, doc.get("updated_at") or "")

        # ── 올리기 (마지막으로 맞춘 뒤 바뀐 것만)
        pushes = []
        for rid, (key, doc) in local.items():
            stamp = doc.get("updated_at") or ""
            if parse_time(stamp) > parse_time(self._state["synced"].get(key)):
                pushes.append(to_row(doc))
        if pushes:
            try:
                self.client.upsert(table, pushes)
                for row in pushes:
                    self._remember(f"{prefix}{row['id']}.json", row.get("updated_at") or "")
                result["pushed"] += len(pushes)
            except SupabaseError as exc:
                result["errors"].append(f"{table} 올리기: {exc.message}")

        # ── 이 PC 에서 지운 것 지우기
        for key, tomb in tombs.items():
            if not (key.startswith(prefix) and key.endswith(".json")):
                continue
            rid = key[len(prefix):-len(".json")]
            synced_ts = self._state["synced"].get(key)
            if not synced_ts:
                continue  # 클라우드에 올린 적 없는 파일
            if parse_time(tomb.get("deleted_at")) < parse_time(synced_ts):
                continue  # 지운 뒤에 더 새로 고친 기록이 있다 → 살려 둔다
            try:
                if soft_delete:
                    self.client.update(table, rid, {"deleted": True, "updated_at": _now_iso()})
                else:
                    self.client.delete(table, rid)
                self._forget(key)
                result["deleted_remote"] += 1
            except SupabaseError as exc:
                result["errors"].append(f"{table} 삭제: {exc.message}")

    def _sync_meta(self, result: dict) -> None:
        since = self._state["pulled_at"].get("nd_meta")
        params = {}
        if since:
            params["updated_at"] = "gte." + (parse_time(since) - timedelta(seconds=180)).isoformat()
        mark_at = _now_iso()
        remote = {str(r["key"]): r for r in self.client.select_all("nd_meta", params=params) if r.get("key")}
        self._state["pulled_at"]["nd_meta"] = mark_at
        builds = {
            "users": self._meta_users(),
            "programs": self._meta_programs(),
            "branding": self._meta_branding(),
            "admin": self._meta_admin(),
            "settings": self._meta_settings(),
            "locks": self._meta_locks(),
        }
        pushes = []
        for name, local_doc in builds.items():
            row = remote.get(name)
            if local_doc is None:
                if row and isinstance(row.get("data"), dict):  # 이 PC 에 없는 공유 설정은 받아 온다
                    self._apply_meta(name, row["data"])
                    self._remember("meta/" + name, row.get("updated_at") or "")
                    result["pulled"] += 1
                continue
            l_ts = parse_time(local_doc.get("updated_at"))
            r_ts = parse_time((row or {}).get("updated_at")) if row else None
            if row and r_ts is not None and r_ts > l_ts:
                self._apply_meta(name, row.get("data") if isinstance(row.get("data"), dict) else {})
                self._remember("meta/" + name, (row.get("updated_at") or ""))
                result["pulled"] += 1
                continue
            known = self._state["synced"].get("meta/" + name)
            if known and l_ts <= parse_time(known):
                continue  # 이미 올린 내용 그대로
            pushes.append({"key": name, "updated_at": local_doc.get("updated_at") or _now_iso(),
                           "data": local_doc})
        if pushes:
            try:
                self.client.upsert("nd_meta", pushes)
                for row in pushes:
                    self._remember("meta/" + row["key"], row.get("updated_at") or "")
                result["pushed"] += len(pushes)
            except SupabaseError as exc:
                result["errors"].append(f"nd_meta 올리기: {exc.message}")

    # ------------------------------------------------------------ 공유 설정(meta)
    def _meta_users(self) -> dict | None:
        text = self.store.read_sync_file("users.json")
        if not text:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        return {"rev": data.get("rev", 1), "updated_at": data.get("updated_at") or _now_iso(),
                "users": data.get("users", [])}

    def _meta_programs(self) -> dict | None:
        self.store.list_programs()  # 기본 뉴스 목록이 아직 파일로 없다면 만들어 둔다
        text = self.store.read_sync_file("programs.json")
        if not text:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        return {"rev": data.get("rev", 1), "updated_at": data.get("updated_at") or _now_iso(),
                "programs": data.get("programs", [])}

    def _meta_branding(self) -> dict | None:
        branding = self.store.get_branding()
        if not branding.get("logo_data") and not branding.get("updated_at"):
            return None
        stamp = branding.get("updated_at") or ("1970-01-01T00:00:00+00:00" if branding.get("logo_data") else "")
        if not stamp:
            return None
        return {"rev": branding.get("rev", 1), "updated_at": stamp,
                "logo_data": branding.get("logo_data", ""), "logo_name": branding.get("logo_name", "")}

    def _meta_admin(self) -> dict | None:
        admin = self.store.settings.get("admin")
        if not isinstance(admin, dict) or not admin.get("hash"):
            return None
        return {"hash": admin.get("hash", ""), "salt": admin.get("salt", ""),
                "updated_at": admin.get("updated_at") or _now_iso()}

    def _meta_settings(self) -> dict | None:
        s = self.store.settings
        stamp = s.get("updated_at") or "1970-01-01T00:00:00+00:00"
        return {"channel_title": s.get("channel_title", ""), "read_cps": s.get("read_cps", 5),
                "updated_at": stamp}

    def _meta_locks(self) -> dict | None:
        """기사 편집 잠금(가벼운 공유 문서) — 다른 기기에서도 '누가 편집 중'인지 보인다."""
        text = self.store.read_sync_file("locks.json")
        if not text:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict) or not data.get("locks"):
            return None
        return {"rev": data.get("rev", 1), "updated_at": data.get("updated_at") or _now_iso(),
                "locks": data.get("locks", {})}

    def _apply_meta(self, name: str, data: dict) -> None:
        if not data:
            return
        if name == "users":
            payload = {"rev": int(data.get("rev", 1) or 1), "updated_at": data.get("updated_at") or _now_iso(),
                       "users": data.get("users") or []}
            self.store.write_sync_file("users.json", _dump(payload))
        elif name == "programs":
            if not data.get("programs"):
                return
            payload = {"rev": int(data.get("rev", 1) or 1), "updated_at": data.get("updated_at") or _now_iso(),
                       "programs": data.get("programs")}
            self.store.write_sync_file("programs.json", _dump(payload))
        elif name == "branding":
            payload = {"logo_data": data.get("logo_data", ""), "logo_name": data.get("logo_name", ""),
                       "updated_at": data.get("updated_at") or _now_iso(), "rev": int(data.get("rev", 1) or 1)}
            self.store.write_sync_file("branding.json", _dump(payload))
        elif name == "admin":
            if data.get("hash") and data.get("salt"):
                with self.store.lock:
                    self.store.settings["admin"] = {"hash": data["hash"], "salt": data["salt"],
                                                   "updated_at": data.get("updated_at") or _now_iso()}
                    self.store._save_settings()
        elif name == "locks":
            payload = {"rev": int(data.get("rev", 1) or 1), "updated_at": data.get("updated_at") or _now_iso(),
                       "locks": data.get("locks") or {}}
            self.store.write_sync_file("locks.json", _dump(payload))
        elif name == "settings":
            with self.store.lock:
                if data.get("channel_title"):
                    self.store.settings["channel_title"] = str(data["channel_title"])[:60]
                try:
                    self.store.settings["read_cps"] = min(12.0, max(1.0, float(data.get("read_cps") or 5)))
                except (TypeError, ValueError):
                    pass
                self.store.settings["updated_at"] = data.get("updated_at") or _now_iso()
                self.store._save_settings()

    # ------------------------------------------------------------ 전체
    def sync(self) -> dict:
        with self._lock:
            started = _now_iso()
            result = {"ok": True, "started_at": started, "finished_at": None,
                      "pulled": 0, "pushed": 0, "deleted_local": 0, "deleted_remote": 0,
                      "errors": []}
            if not self.client.configured:
                result.update(ok=False, finished_at=_now_iso(),
                              errors=["Supabase 주소·anon 키가 설정되지 않았습니다."])
                return result
            try:
                self._sync_rows("nd_articles", "articles/art_", self.article_row,
                                self.article_from_row, result, soft_delete=True)
                self._sync_rows("nd_notices", "notices/notice_", self.notice_row,
                                self.notice_from_row, result, soft_delete=True)
                self._sync_rows("nd_cuesheets", "cuesheets/cue_", self.cuesheet_row,
                                self.cuesheet_from_row, result, soft_delete=False)
                try:
                    self._sync_rows("nd_plans", "planning/pla_", self.plan_row,
                                    self.plan_from_row, result, soft_delete=False)
                except SupabaseError as exc:
                    # nd_plans 표가 아직 없어도(구 스키마) 나머지 동기화는 계속한다
                    result["errors"].append(f"nd_plans: {exc.message} (SQL Editor에서 supabase_schema.sql 을 다시 실행하세요)")
                try:
                    self._sync_rows("nd_cg_requests", "cg_requests/cg_", self.cg_row,
                                    self.cg_from_row, result, soft_delete=False)
                except SupabaseError as exc:
                    # nd_cg_requests 표가 아직 없어도(구 스키마) 나머지 동기화는 계속한다
                    result["errors"].append(f"nd_cg_requests: {exc.message} (SQL Editor에서 supabase_schema.sql 을 다시 실행하세요)")
                self._sync_meta(result)
            except SupabaseError as exc:
                result["ok"] = False
                result["errors"].append(exc.message)
            except Exception as exc:  # pragma: no cover - 예상 못한 오류
                result["ok"] = False
                result["errors"].append(f"{exc!r}")
            result["finished_at"] = _now_iso()
            result["ok"] = result["ok"] and not result["errors"]
            self._state["last_sync"] = result["finished_at"]
            self._state["last_result"] = result
            self._save_state()
            self.log(f"[supabase] pull={result['pulled']} push={result['pushed']} "
                     f"del_local={result['deleted_local']} del_remote={result['deleted_remote']} "
                     f"errors={len(result['errors'])}")
            return result
