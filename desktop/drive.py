"""구글 드라이브 연동 + 양방향 동기화.

구조
* 인터넷이 되는 PC 1대의 `server.py` 만 구글에 접속한다(리프레시 토큰 보관).
* 사내망의 다른 PC·태블릿·폰은 이 서버의 로컬 API만 쓴다(인터넷 불필요).
* 드라이브에는 `NewsDesk_Shared/` 폴더 아래 기사·큐시트·공지가 파일 1건씩 저장된다.

보안
* OAuth client_id/secret 은 코드에 넣지 않는다. 환경변수
  NEWSDESK_GOOGLE_CLIENT_ID / NEWSDESK_GOOGLE_CLIENT_SECRET 또는
  desktop/oauth_client.json(깃 제외) 에서 읽는다.
* 토큰은 data/drive_token.json(로컬 전용, 깃 제외)에만 저장한다.
* `include_granted_scopes` 는 요청하지 않는다(다른 앱 스코프 충돌 방지).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
DRIVE_API = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3"
SCOPE_FILE = "https://www.googleapis.com/auth/drive.file"
SYNC_ALLOWED_PREFIX = ("articles/", "cuesheets/", "notices/", "cg_requests/")
SYNC_ALLOWED_ROOT = ("users.json", "deleted.json", "branding.json", "programs.json", "notifications.json")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_time(value: str) -> datetime:
    """'2026-12-10T01:02:03.123Z' / '+09:00' 표기를 모두 UTC aware 로."""
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _load_client_config(base_dir: str) -> tuple[str, str]:
    cid = os.environ.get("NEWSDESK_GOOGLE_CLIENT_ID", "").strip()
    secret = os.environ.get("NEWSDESK_GOOGLE_CLIENT_SECRET", "").strip()
    if cid and secret:
        return cid, secret
    for name in ("oauth_client.json", "client_secret.json"):
        path = os.path.join(base_dir, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        block = data.get("installed") or data.get("web") or data
        cid = block.get("client_id", "") or cid
        secret = block.get("client_secret", "") or secret
        if cid and secret:
            break
    return cid, secret


class DriveError(Exception):
    pass


class GoogleDrive:
    """구글 드라이브 백엔드(표준 라이브러리 urllib 만 사용)."""

    def __init__(self, token_path: str, base_dir: str, root_name: str = "NewsDesk_Shared"):
        self.token_path = token_path
        self.base_dir = base_dir
        self.root_name = root_name
        self.client_id, self.client_secret = _load_client_config(base_dir)
        self.scope = os.environ.get("NEWSDESK_DRIVE_SCOPE", "").strip() or SCOPE_FILE
        self._token = self._load_token()
        self._folder_cache: dict[str, str] = {}

    # ------------------------------------------------------------ 토큰
    def _load_token(self) -> dict:
        try:
            with open(self.token_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save_token(self) -> None:
        os.makedirs(os.path.dirname(self.token_path), exist_ok=True)
        tmp = self.token_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._token, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.token_path)
        try:
            os.chmod(self.token_path, 0o600)
        except OSError:
            pass

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def connected(self) -> bool:
        return bool(self._token.get("refresh_token"))

    @property
    def email(self) -> str:
        return self._token.get("email", "")

    def disconnect(self) -> None:
        self._token = {}
        try:
            os.remove(self.token_path)
        except FileNotFoundError:
            pass
        self._folder_cache.clear()

    # ------------------------------------------------------------ OAuth
    def auth_url(self, redirect_uri: str, state: str) -> str:
        if not self.configured:
            raise DriveError(
                "구글 OAuth 클라이언트 정보가 없습니다. desktop/oauth_client.json 을 두거나 "
                "NEWSDESK_GOOGLE_CLIENT_ID / NEWSDESK_GOOGLE_CLIENT_SECRET 환경변수를 설정하세요."
            )
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": self.scope,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            # include_granted_scopes 는 의도적으로 넣지 않는다(스코프 충돌 방지).
        }
        return AUTH_ENDPOINT + "?" + urllib.parse.urlencode(params)

    def exchange_code(self, code: str, redirect_uri: str) -> dict:
        payload = urllib.parse.urlencode({
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }).encode()
        data = self._post_form(TOKEN_ENDPOINT, payload)
        self._token = {
            "refresh_token": data.get("refresh_token", ""),
            "access_token": data.get("access_token", ""),
            "expires_at": _utc_now_iso() if not data.get("expires_in") else
                          datetime.now(timezone.utc).timestamp() + int(data["expires_in"]),
            "scope": data.get("scope", self.scope),
        }
        self._save_token()
        try:
            me = self.account()
            self._token["email"] = me.get("email", "")
            self._save_token()
        except DriveError:
            pass
        return self._token

    def _post_form(self, url: str, payload: bytes) -> dict:
        req = urllib.request.Request(url, data=payload, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise DriveError(f"구글 인증 실패({exc.code}): {body[:300]}")
        except urllib.error.URLError as exc:
            raise DriveError(f"구글에 연결할 수 없습니다(인터넷 확인): {exc.reason}")

    def _access_token(self) -> str:
        expires = self._token.get("expires_at") or 0
        try:
            expires = float(expires)
        except (TypeError, ValueError):
            expires = 0
        token = self._token.get("access_token")
        if token and expires > datetime.now(timezone.utc).timestamp() + 60:
            return token
        refresh = self._token.get("refresh_token")
        if not refresh:
            raise DriveError("구글 드라이브에 연결되어 있지 않습니다.")
        payload = urllib.parse.urlencode({
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        }).encode()
        data = self._post_form(TOKEN_ENDPOINT, payload)
        self._token["access_token"] = data.get("access_token", "")
        self._token["expires_at"] = datetime.now(timezone.utc).timestamp() + int(data.get("expires_in", 3600))
        self._save_token()
        return self._token["access_token"]

    # ------------------------------------------------------------ API
    def _api(self, method: str, url: str, data: bytes | None = None,
             content_type: str = "application/json", retry: bool = True):
        token = self._access_token()
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + token,
            "Content-Type": content_type,
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code == 401 and retry:
                self._token.pop("access_token", None)
                return self._api(method, url, data, content_type, retry=False)
            if exc.code == 404:
                raise DriveError("드라이브 파일을 찾을 수 없습니다.")
            raise DriveError(f"드라이브 오류({exc.code}): {body[:300]}")
        except urllib.error.URLError as exc:
            raise DriveError(f"드라이브에 연결할 수 없습니다(인터넷 확인): {exc.reason}")

    @staticmethod
    def _q(text: str) -> str:
        return str(text).replace("\\", "\\\\").replace("'", "\\'")

    def account(self) -> dict:
        data = self._api("GET", f"{DRIVE_API}/about?fields=user(displayName,emailAddress)")
        return data.get("user", {})

    def _find_folder(self, name: str, parent: str | None = None) -> str | None:
        query = (f"name='{self._q(name)}' and mimeType='application/vnd.google-apps.folder' "
                 f"and trashed=false")
        if parent:
            query += f" and '{parent}' in parents"
        data = self._api("GET", f"{DRIVE_API}/files?" + urllib.parse.urlencode({
            "q": query, "fields": "files(id,name)", "pageSize": "10", "spaces": "drive",
        }))
        files = data.get("files") or []
        return files[0]["id"] if files else None

    def _create_folder(self, name: str, parent: str | None = None) -> str:
        meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
        if parent:
            meta["parents"] = [parent]
        data = self._api("POST", f"{DRIVE_API}/files?fields=id", json.dumps(meta).encode())
        return data["id"]

    def ensure(self) -> dict:
        """NewsDesk_Shared/ 와 하위 폴더(articles, cuesheets, notices)를 준비한다."""
        if self._folder_cache.get("root"):
            return dict(self._folder_cache)
        root = self._find_folder(self.root_name)
        if not root:
            root = self._create_folder(self.root_name)
        self._folder_cache["root"] = root
        for sub in ("articles", "cuesheets", "notices"):
            fid = self._find_folder(sub, root) or self._create_folder(sub, root)
            self._folder_cache[sub] = fid
        return dict(self._folder_cache)

    def _list_folder(self, folder_id: str) -> list[dict]:
        data = self._api("GET", f"{DRIVE_API}/files?" + urllib.parse.urlencode({
            "q": f"'{folder_id}' in parents and trashed=false",
            "fields": "files(id,name,modifiedTime,size)", "pageSize": "1000", "spaces": "drive",
        }))
        return data.get("files") or []

    def list_all(self) -> dict[str, dict]:
        folders = self.ensure()
        out: dict[str, dict] = {}
        for sub in ("articles", "cuesheets", "notices"):
            for f in self._list_folder(folders[sub]):
                out[f"{sub}/{f['name']}"] = {"id": f["id"], "modifiedTime": f.get("modifiedTime", ""),
                                              "name": f["name"], "folder": sub}
        for f in self._list_folder(folders["root"]):
            if f["name"] in SYNC_ALLOWED_ROOT:
                out[f["name"]] = {"id": f["id"], "modifiedTime": f.get("modifiedTime", ""),
                                   "name": f["name"], "folder": ""}
        return out

    def read_text(self, key: str) -> str:
        meta = self.list_all().get(key)
        if not meta:
            raise DriveError(f"드라이브에 없는 파일입니다: {key}")
        token = self._access_token()
        req = urllib.request.Request(f"{DRIVE_API}/files/{meta['id']}?alt=media",
                                     headers={"Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise DriveError(f"드라이브 읽기 실패({exc.code})")

    def write_text(self, key: str, text: str) -> dict:
        folders = self.ensure()
        folder = key.split("/")[0] if "/" in key else ""
        parent = folders.get(folder, folders["root"])
        name = key.split("/")[-1]
        existing = self.list_all().get(key)
        boundary = "----NewsDeskBoundary7d91"
        payload = text.encode("utf-8")
        if existing:
            meta = {"name": name}
            body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                    + json.dumps(meta, ensure_ascii=False)
                    + f"\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode("utf-8")
            body += payload + f"\r\n--{boundary}--\r\n".encode("utf-8")
            data = self._api("PATCH", f"{DRIVE_UPLOAD}/files/{existing['id']}?uploadType=multipart&fields=id,modifiedTime",
                             body, f"multipart/related; boundary={boundary}")
        else:
            meta = {"name": name, "parents": [parent]}
            body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                    + json.dumps(meta, ensure_ascii=False)
                    + f"\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode("utf-8")
            body += payload + f"\r\n--{boundary}--\r\n".encode("utf-8")
            data = self._api("POST", f"{DRIVE_UPLOAD}/files?uploadType=multipart&fields=id,modifiedTime",
                             body, f"multipart/related; boundary={boundary}")
        return {"id": data.get("id", ""), "modifiedTime": data.get("modifiedTime", "")}

    def delete(self, key: str) -> None:
        meta = self.list_all().get(key)
        if not meta:
            return
        self._api("DELETE", f"{DRIVE_API}/files/{meta['id']}")

    def status(self) -> dict:
        return {
            "configured": self.configured,
            "connected": self.connected,
            "email": self.email,
            "folder_name": self.root_name,
            "scope": self.scope,
        }


# ---------------------------------------------------------------- 동기화 엔진
class DriveSync:
    """로컬 data/ ⇄ 드라이브 양방향 동기화.

    * 파일마다 rev/updated_at 을 비교해 더 새것을 남긴다(last-write-wins, 파일 단위).
    * 로컬에 아직 올리지 않은 변경(rev > 동기화된 rev)이 있으면 원격으로 덮지 않는다.
    * 삭제는 deleted.json(tombstones)로 전파한다.
    """

    def __init__(self, store, backend, state_path: str, logger=None):
        self.store = store
        self.backend = backend
        self.state_path = state_path
        self.log = logger or (lambda *a, **k: None)
        self._lock = __import__("threading").RLock()
        self._state = self._load_state()

    def _load_state(self) -> dict:
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            state = {}
        state.setdefault("files", {})
        state.setdefault("last_sync", None)
        state.setdefault("last_result", None)
        return state

    def _save_state(self) -> None:
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.state_path)

    def status(self) -> dict:
        return {
            "last_sync": self._state.get("last_sync"),
            "last_result": self._state.get("last_result"),
            "files_tracked": len(self._state.get("files", {})),
        }

    @staticmethod
    def _allowed(key: str) -> bool:
        return key in SYNC_ALLOWED_ROOT or key.startswith(SYNC_ALLOWED_PREFIX)

    def _mark(self, key: str, rev: int, modified: str | None = None) -> None:
        self._state["files"][key] = {"rev": rev, "synced_at": _utc_now_iso(),
                                     "modifiedTime": modified or ""}

    def pull(self) -> dict:
        remote = self.backend.list_all()
        pulled = 0
        errors: list[str] = []
        local_tomb = self.store.tombstones()
        for key, meta in remote.items():
            if not self._allowed(key):
                continue
            try:
                local_text = self.store.read_sync_file(key)
                if local_text is None:
                    text = self.backend.read_text(key)
                    self.store.write_sync_file(key, text)
                    self._mark(key, self.store.doc_rev(key), meta.get("modifiedTime"))
                    pulled += 1
                    continue
                synced_rev = int(self._state["files"].get(key, {}).get("rev", 0))
                local_rev = self.store.doc_rev(key)
                if local_rev > synced_rev:
                    continue  # 아직 안 올린 로컬 변경이 있다 → push 에서 처리
                local_t = parse_time(self.store.doc_updated_at(key))
                remote_t = parse_time(meta.get("modifiedTime", ""))
                if remote_t > local_t:
                    text = self.backend.read_text(key)
                    self.store.write_sync_file(key, text)
                    self._mark(key, self.store.doc_rev(key), meta.get("modifiedTime"))
                    pulled += 1
            except Exception as exc:
                errors.append(f"{key}: {exc}")
        # 삭제 기록 전파(로컬)
        deleted_local = 0
        local_tomb = self.store.tombstones()
        for key, tomb in local_tomb.items():
            if not self.store.read_sync_file(key):
                continue
            if parse_time(tomb.get("deleted_at", "")) >= parse_time(self.store.doc_updated_at(key)):
                self.store.delete_sync_file(key)
                self._state["files"].pop(key, None)
                deleted_local += 1
        return {"pulled": pulled, "deleted_local": deleted_local, "errors": errors}

    def push(self) -> dict:
        remote = self.backend.list_all()
        pushed = 0
        deleted_remote = 0
        errors: list[str] = []
        for key in self.store.sync_keys():
            if not self._allowed(key):
                continue
            text = self.store.read_sync_file(key)
            if text is None:
                continue
            rev = self.store.doc_rev(key)
            synced_rev = int(self._state["files"].get(key, {}).get("rev", 0))
            if rev > synced_rev or key not in remote:
                try:
                    result = self.backend.write_text(key, text)
                    self._mark(key, rev, result.get("modifiedTime"))
                    pushed += 1
                except Exception as exc:
                    errors.append(f"{key}: {exc}")
        # 삭제 기록 전파(원격)
        for key, tomb in self.store.tombstones().items():
            if not self._allowed(key):
                continue
            meta = remote.get(key)
            if not meta:
                continue
            try:
                if parse_time(tomb.get("deleted_at", "")) >= parse_time(meta.get("modifiedTime", "")):
                    self.backend.delete(key)
                    self._state["files"].pop(key, None)
                    deleted_remote += 1
            except Exception as exc:
                errors.append(f"{key}: {exc}")
        return {"pushed": pushed, "deleted_remote": deleted_remote, "errors": errors}

    def sync(self) -> dict:
        with self._lock:
            started = _utc_now_iso()
            try:
                pull_stats = self.pull()
                push_stats = self.push()
                result = {
                    "ok": not (pull_stats["errors"] or push_stats["errors"]),
                    "started_at": started, "finished_at": _utc_now_iso(),
                    "pulled": pull_stats["pulled"], "pushed": push_stats["pushed"],
                    "deleted_local": pull_stats["deleted_local"],
                    "deleted_remote": push_stats["deleted_remote"],
                    "errors": pull_stats["errors"] + push_stats["errors"],
                }
            except Exception as exc:
                result = {"ok": False, "started_at": started, "finished_at": _utc_now_iso(),
                          "pulled": 0, "pushed": 0, "deleted_local": 0, "deleted_remote": 0,
                          "errors": [str(exc)]}
            self._state["last_sync"] = result["finished_at"]
            self._state["last_result"] = result
            self._save_state()
            self.log(f"[sync] pull={result['pulled']} push={result['pushed']} "
                     f"del_remote={result['deleted_remote']} errors={len(result['errors'])}")
            return result


class MemoryDrive:
    """테스트·데모용 메모리 드라이브(GoogleDrive 와 같은 인터페이스)."""

    def __init__(self, files: dict[str, str] | None = None):
        self.files: dict[str, str] = dict(files or {})
        self.times: dict[str, str] = {k: _utc_now_iso() for k in self.files}

    def list_all(self) -> dict[str, dict]:
        return {k: {"id": "mem_" + k.replace("/", "_"), "modifiedTime": self.times.get(k, _utc_now_iso()),
                    "name": k.split("/")[-1]} for k in self.files}

    def read_text(self, key: str) -> str:
        if key not in self.files:
            raise DriveError("not found: " + key)
        return self.files[key]

    def write_text(self, key: str, text: str) -> dict:
        self.files[key] = text
        self.times[key] = _utc_now_iso()
        return {"id": "mem_" + key.replace("/", "_"), "modifiedTime": self.times[key]}

    def delete(self, key: str) -> None:
        self.files.pop(key, None)
        self.times.pop(key, None)

    def ensure(self) -> dict:
        return {"root": "mem_root", "articles": "mem_articles", "cuesheets": "mem_cuesheets",
                "notices": "mem_notices"}

    def status(self) -> dict:
        return {"configured": True, "connected": True, "email": "demo@example.com",
                "folder_name": "NewsDesk_Shared", "scope": "memory"}
