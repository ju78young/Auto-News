"""뉴스 데스크 로컬 저장소 (표준 라이브러리만 사용).

파일 구조 (data/ 아래, 구글 드라이브의 NewsDesk_Shared/ 와 같은 모양):

    data/
      articles/art_<id>.json      ← 기사 1건 = 파일 1개 (동시 작성 충돌 방지)
      cuesheets/cue_<날짜>.json   ← 날짜별 큐시트(런다운) 1개
      notices/notice_<id>.json    ← 공지사항 1건 = 파일 1개
      users.json                  ← 기자 명단/권한 (드라이브 동기화 대상)
      settings.json               ← 이 PC 전용 설정·관리자 비밀번호 (동기화 안 함)
      deleted.json                ← 삭제 기록(양방향 동기화용 tombstones)
      _sync.json                  ← 드라이브 동기화 상태(로컬 전용)

설계 원칙
* 여러 기자가 동시에 써도 서로의 파일을 덮어쓰지 않는다(기사·공지별 파일).
* 쓰기는 임시 파일 → os.replace 로 원자적으로 바꾼다(중간에 꺼져도 깨지지 않음).
* 권한 검사는 UI와 별개로 이 모듈에서도 반드시 수행한다(서버 API 우회 방지).
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

import auth
import exporters

KST = timezone(timedelta(hours=9))

ARTICLE_TYPES = ["리포트", "단신", "대담", "스팟", "인터뷰", "영상", "기타"]
TYPE_BADGE = {"리포트": "R", "단신": "S", "대담": "T", "스팟": "SB", "인터뷰": "I", "영상": "V", "기타": "–"}

# 기사 상태 흐름: 작성중 → 송고 → 데스크 승인/반려
ARTICLE_STATUS = {"draft": "작성중", "submitted": "송고", "approved": "승인", "rejected": "반려"}
# 큐시트 항목 상태
ITEM_STATUS = ["대기", "준비", "ON AIR", "완료", "SKIP"]

# 큐시트 제작진 칸(작성자·아나운서·기술감독·뉴스PD) — 큐시트 JSON 의 "staff"
STAFF_FIELDS = ("writer", "anchor", "td", "pd")
STAFF_MAX = 40
CUE_STATUS = {"draft": "작성중", "confirmed": "확정"}
DEFAULT_CPS = 5.0  # 초당 글자 수(한국어 뉴스 원고 기준 분당 약 300자)

DEFAULT_SETTINGS = {
    "channel_title": "뉴스 데스크",
    "read_cps": DEFAULT_CPS,
    "updated_at": "",          # 공유 설정(채널 이름·읽기 속도)이 마지막으로 바뀐 시각 — 클라우드 동기화 기준
    "export_dir": "",
    "auto_export": True,
    "export_formats": ["json", "csv", "xml", "txt", "maxnine"],
    "bind_host": "0.0.0.0",
    "port": 8765,
    "admin": None,          # {"hash":..., "salt":..., "updated_at":...}
    "demo_mode": True,      # 구글 연결 전에는 로컬 데모 모드
    "sync_mode": "",       # "drive" | "supabase" | "local"  (빈 값이면 자동 판단)
    "drive": {
        "connected": False,
        "email": "",
        "folder_name": "NewsDesk_Shared",
        "last_sync": None,
        "auto_sync_min": 5,
    },
    "supabase": {
        "url": "",
        "anon_key": "",
        "auto_sync_sec": 12,
    },
}


# ---------------------------------------------------------------- 오류
class StoreError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, code: str | None = None, status: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status:
            self.status = status


class ValidationError(StoreError):
    status, code = 422, "validation_error"


class NotFound(StoreError):
    status, code = 404, "not_found"


class PermissionDenied(StoreError):
    status, code = 403, "forbidden"


class Conflict(StoreError):
    status, code = 409, "conflict"


class Locked(StoreError):
    status, code = 409, "locked"


class Unauthorized(StoreError):
    status, code = 401, "unauthorized"


# ---------------------------------------------------------------- 도우미
def normalize_staff(doc: dict) -> dict:
    """큐시트 제작진 값을 4칸(writer·anchor·td·pd) 문자열로 맞춘다.

    예전 형식으로 평면 필드(writer/anchor/td/pd)가 있어도 읽어 준다.
    """
    raw = doc.get("staff")
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key in STAFF_FIELDS:
        value = raw.get(key)
        if value in (None, ""):
            value = doc.get(key)
        out[key] = str(value or "").strip()[:STAFF_MAX]
    return out


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def parse_date(value: str) -> str:
    """YYYY-MM-DD 만 허용(그 밖의 표기는 422)."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
        raise ValidationError("날짜는 YYYY-MM-DD 형식이어야 합니다.")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValidationError("존재하지 않는 날짜입니다.")
    return value


def char_count(text: str) -> int:
    """공백을 뺀 글자 수."""
    return len(re.sub(r"\s", "", text or ""))


def calc_duration_sec(anchor: str, body: str, cps: float = DEFAULT_CPS) -> int:
    """앵커 멘트 + 본문 글자 수로 예상 소요시간(초)을 계산한다."""
    chars = char_count(anchor) + char_count(body)
    if chars == 0:
        return 0
    cps = max(1.0, float(cps or DEFAULT_CPS))
    return max(1, int(math.ceil(chars / cps)))


def mmss(sec: int) -> str:
    sec = int(sec or 0)
    return f"{sec // 60:02d}:{sec % 60:02d}"


def badge_for_type(type_: str) -> str:
    return TYPE_BADGE.get(type_ or "", "–")


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _atomic_write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def new_article_id() -> str:
    return datetime.now(KST).strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)


def id_from_time(prefix: str) -> str:
    return prefix + datetime.now(KST).strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)


# ---------------------------------------------------------------- 저장소
class Store:
    def __init__(self, data_dir: str):
        self.data_dir = os.path.abspath(data_dir)
        self.articles_dir = os.path.join(self.data_dir, "articles")
        self.cuesheets_dir = os.path.join(self.data_dir, "cuesheets")
        self.notices_dir = os.path.join(self.data_dir, "notices")
        self.users_path = os.path.join(self.data_dir, "users.json")
        self.settings_path = os.path.join(self.data_dir, "settings.json")
        self.deleted_path = os.path.join(self.data_dir, "deleted.json")
        self.branding_path = os.path.join(self.data_dir, "branding.json")
        self.programs_path = os.path.join(self.data_dir, "programs.json")
        self.sync_path = os.path.join(self.data_dir, "_sync.json")
        self.lock = threading.RLock()
        self.on_change = None          # (key: str) -> None   (드라이브 동기화 예약용)
        for d in (self.data_dir, self.articles_dir, self.cuesheets_dir, self.notices_dir):
            os.makedirs(d, exist_ok=True)
        self._settings = self._load_settings()
        self._ensure_users_file()

    # ------------------------------------------------------------ 설정
    def _load_settings(self) -> dict:
        data = dict(DEFAULT_SETTINGS)
        saved = _read_json(self.settings_path, {})
        if isinstance(saved, dict):
            data.update({k: v for k, v in saved.items() if k in DEFAULT_SETTINGS})
            for block in ("drive", "supabase"):
                if isinstance(saved.get(block), dict):
                    merged = dict(DEFAULT_SETTINGS[block])
                    merged.update(saved[block])
                    data[block] = merged
        return data

    @property
    def settings(self) -> dict:
        return self._settings

    @property
    def server_key(self) -> str:
        key = self._settings.get("_server_key")
        if not key:
            key = auth.new_server_key()
            self._settings["_server_key"] = key
            self._save_settings()
        return key

    def _save_settings(self) -> None:
        _atomic_write(self.settings_path, _dump(self._settings))

    @property
    def read_cps(self) -> float:
        try:
            return max(1.0, float(self._settings.get("read_cps") or DEFAULT_CPS))
        except (TypeError, ValueError):
            return DEFAULT_CPS

    def settings_public(self) -> dict:
        """브라우저에 내려도 되는 설정만(비밀번호·토큰·anon 키 제외)."""
        s = self._settings
        sb = s.get("supabase") or {}
        return {
            "channel_title": s["channel_title"],
            "read_cps": self.read_cps,
            "export_dir_set": bool(s.get("export_dir")),
            "auto_export": bool(s.get("auto_export")),
            "export_formats": list(s.get("export_formats") or []),
            "admin_configured": bool(s.get("admin")),
            "demo_mode": bool(s.get("demo_mode")),
            "sync_mode": s.get("sync_mode") or "",
            "drive": {k: v for k, v in s["drive"].items() if k != "refresh_token"},
            "supabase": {"configured": bool(sb.get("url") and sb.get("anon_key")),
                         "auto_sync_sec": int(sb.get("auto_sync_sec") or 12)},
        }

    def update_settings(self, patch: dict, actor: dict) -> dict:
        self._require_admin(actor)
        shared_changed = False
        with self.lock:
            if "channel_title" in patch:
                title = str(patch["channel_title"] or "").strip()
                self._settings["channel_title"] = title[:60] or DEFAULT_SETTINGS["channel_title"]
                shared_changed = True
            if "read_cps" in patch:
                try:
                    cps = float(patch["read_cps"])
                except (TypeError, ValueError):
                    raise ValidationError("읽기 속도는 숫자여야 합니다.")
                self._settings["read_cps"] = min(12.0, max(1.0, cps))
                shared_changed = True
            if shared_changed:
                self._settings["updated_at"] = now_iso()
            if "export_dir" in patch:
                self._settings["export_dir"] = str(patch["export_dir"] or "").strip()
            if "auto_export" in patch:
                self._settings["auto_export"] = bool(patch["auto_export"])
            if "export_formats" in patch:
                fmts = [f for f in patch["export_formats"] if f in exporters.FORMATS]
                self._settings["export_formats"] = fmts or ["json"]
            if "drive" in patch and isinstance(patch["drive"], dict):
                for k, v in patch["drive"].items():
                    if k in self._settings["drive"]:
                        self._settings["drive"][k] = v
            if "sync_mode" in patch:
                mode = str(patch["sync_mode"] or "").strip()
                if mode not in ("drive", "supabase", "local", ""):
                    raise ValidationError("동기화 방식은 드라이브·Supabase·로컬 중 하나입니다.")
                self._settings["sync_mode"] = mode
            if "supabase" in patch and isinstance(patch["supabase"], dict):
                block = self._settings["supabase"]
                if "url" in patch["supabase"]:
                    block["url"] = str(patch["supabase"]["url"] or "").strip()[:300]
                if "anon_key" in patch["supabase"]:
                    block["anon_key"] = str(patch["supabase"]["anon_key"] or "").strip()[:600]
                if "auto_sync_sec" in patch["supabase"]:
                    try:
                        block["auto_sync_sec"] = max(5, min(300, int(patch["supabase"]["auto_sync_sec"])))
                    except (TypeError, ValueError):
                        pass
            self._save_settings()
        return self.settings_public()

    def test_export_dir(self, path: str) -> dict:
        """송출 폴더에 실제로 쓸 수 있는지 확인한다(네트워크 공유 경로 포함)."""
        path = (path or "").strip()
        if not path:
            raise ValidationError("폴더 경로를 입력해 주세요.")
        probe = os.path.join(path, ".newsdesk_write_test")
        try:
            os.makedirs(path, exist_ok=True)
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
        except OSError as exc:
            raise ValidationError(f"폴더에 쓸 수 없습니다: {exc}")
        return {"ok": True, "dir": os.path.abspath(path)}

    # ------------------------------------------------------------ 관리자
    @property
    def admin_configured(self) -> bool:
        return bool(self._settings.get("admin"))

    def set_admin_password(self, password: str) -> None:
        if self.admin_configured:
            raise PermissionDenied("관리자 비밀번호가 이미 설정되어 있습니다.")
        self._apply_admin_password(password)

    def change_admin_password(self, current: str, new: str) -> None:
        if not self.verify_admin_password(current):
            raise Unauthorized("현재 관리자 비밀번호가 맞지 않습니다.")
        self._apply_admin_password(new)

    def _apply_admin_password(self, password: str) -> None:
        password = (password or "").strip()
        if len(password) < 4:
            raise ValidationError("관리자 비밀번호는 4자 이상이어야 합니다.")
        h, salt = auth.hash_secret(password)
        with self.lock:
            self._settings["admin"] = {"hash": h, "salt": salt, "updated_at": now_iso()}
            self._save_settings()

    def verify_admin_password(self, password: str) -> bool:
        admin = self._settings.get("admin")
        if not admin:
            return False
        return auth.verify_secret((password or "").strip(), admin.get("hash", ""), admin.get("salt", ""))

    # ------------------------------------------------------------ 사용자
    def _ensure_users_file(self) -> None:
        if not os.path.exists(self.users_path):
            _atomic_write(self.users_path, _dump({"rev": 1, "updated_at": now_iso(), "users": []}))

    def _load_users(self) -> dict:
        data = _read_json(self.users_path, {"rev": 1, "updated_at": now_iso(), "users": []})
        if not isinstance(data, dict) or "users" not in data:
            data = {"rev": 1, "updated_at": now_iso(), "users": []}
        return data

    def _save_users(self, data: dict) -> None:
        data["rev"] = int(data.get("rev", 0)) + 1
        data["updated_at"] = now_iso()
        _atomic_write(self.users_path, _dump(data))
        self._changed("users.json")

    def list_users(self, include_admin: bool = False) -> list[dict]:
        data = self._load_users()
        users = []
        for u in data.get("users", []):
            if not u.get("active", True) and not include_admin:
                continue
            users.append({
                "id": u["id"], "name": u["name"], "role": u.get("role", "reporter"),
                "active": bool(u.get("active", True)), "created_at": u.get("created_at"),
            })
        users.sort(key=lambda x: x["name"])
        return users

    def get_user(self, user_id: str) -> dict | None:
        for u in self._load_users().get("users", []):
            if u["id"] == user_id:
                return u
        return None

    def find_user_by_name(self, name: str) -> dict | None:
        name = (name or "").strip()
        for u in self._load_users().get("users", []):
            if u["name"] == name and u.get("active", True):
                return u
        return None

    def create_user(self, name: str, pin: str, role: str = "reporter", actor: dict | None = None) -> dict:
        name = (name or "").strip()
        if not (1 <= len(name) <= 20):
            raise ValidationError("이름은 1~20자로 입력해 주세요.")
        if not re.fullmatch(r"\d{4}", str(pin or "")):
            raise ValidationError("PIN은 숫자 4자리여야 합니다.")
        if role not in ("reporter", "admin"):
            raise ValidationError("알 수 없는 권한입니다.")
        with self.lock:
            data = self._load_users()
            if any(u["name"] == name for u in data["users"]):
                raise Conflict("이미 등록된 이름입니다. 이름을 선택해 로그인하세요.", code="name_taken")
            h, salt = auth.hash_secret(pin)
            user = {
                "id": "u_" + secrets.token_hex(5),
                "name": name,
                "role": role,
                "pin_hash": h,
                "pin_salt": salt,
                "active": True,
                "created_at": now_iso(),
            }
            data["users"].append(user)
            self._save_users(data)
        return {k: user[k] for k in ("id", "name", "role", "active", "created_at")}

    def update_user(self, user_id: str, patch: dict, actor: dict) -> dict:
        self._require_admin(actor)
        with self.lock:
            data = self._load_users()
            for u in data["users"]:
                if u["id"] != user_id:
                    continue
                if "pin" in patch:
                    if not re.fullmatch(r"\d{4}", str(patch["pin"] or "")):
                        raise ValidationError("PIN은 숫자 4자리여야 합니다.")
                    h, salt = auth.hash_secret(str(patch["pin"]))
                    u["pin_hash"], u["pin_salt"] = h, salt
                if "active" in patch:
                    u["active"] = bool(patch["active"])
                if "role" in patch and patch["role"] in ("reporter", "admin"):
                    u["role"] = patch["role"]
                if "name" in patch:
                    new_name = str(patch["name"]).strip()
                    if not (1 <= len(new_name) <= 20):
                        raise ValidationError("이름은 1~20자로 입력해 주세요.")
                    if any(x["name"] == new_name and x["id"] != user_id for x in data["users"]):
                        raise Conflict("이미 사용 중인 이름입니다.", code="name_taken")
                    u["name"] = new_name
                self._save_users(data)
                return {k: u[k] for k in ("id", "name", "role", "active", "created_at")}
        raise NotFound("사용자를 찾을 수 없습니다.")

    def delete_user(self, user_id: str, actor: dict) -> None:
        self._require_admin(actor)
        with self.lock:
            data = self._load_users()
            before = len(data["users"])
            data["users"] = [u for u in data["users"] if u["id"] != user_id]
            if len(data["users"]) == before:
                raise NotFound("사용자를 찾을 수 없습니다.")
            self._save_users(data)

    def verify_user_pin(self, name: str, pin: str) -> dict:
        user = self.find_user_by_name(name)
        if not user:
            raise Unauthorized("등록되지 않은 이름입니다. 처음이면 '이름 등록'으로 만들어 주세요.")
        if not auth.verify_secret(str(pin or ""), user.get("pin_hash", ""), user.get("pin_salt", "")):
            raise Unauthorized("PIN이 맞지 않습니다.")
        return {"id": user["id"], "name": user["name"], "role": user.get("role", "reporter")}

    def change_own_pin(self, user_id: str, current: str, new: str) -> None:
        if not re.fullmatch(r"\d{4}", str(new or "")):
            raise ValidationError("새 PIN은 숫자 4자리여야 합니다.")
        with self.lock:
            data = self._load_users()
            for u in data["users"]:
                if u["id"] != user_id:
                    continue
                if not auth.verify_secret(str(current or ""), u.get("pin_hash", ""), u.get("pin_salt", "")):
                    raise Unauthorized("현재 PIN이 맞지 않습니다.")
                h, salt = auth.hash_secret(str(new))
                u["pin_hash"], u["pin_salt"] = h, salt
                self._save_users(data)
                return
        raise NotFound("사용자를 찾을 수 없습니다.")

    # ------------------------------------------------------------ 기사
    def _article_path(self, article_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_\-]{4,64}", article_id or ""):
            raise ValidationError("잘못된 기사 ID입니다.")
        return os.path.join(self.articles_dir, f"art_{article_id}.json")

    def _iter_articles(self) -> list[dict]:
        out = []
        try:
            names = sorted(os.listdir(self.articles_dir))
        except FileNotFoundError:
            return out
        for name in names:
            if not (name.startswith("art_") and name.endswith(".json")):
                continue
            doc = _read_json(os.path.join(self.articles_dir, name), None)
            if isinstance(doc, dict) and doc.get("id"):
                out.append(doc)
        return out

    def get_article(self, article_id: str) -> dict:
        doc = _read_json(self._article_path(article_id), None)
        if not isinstance(doc, dict):
            raise NotFound("기사를 찾을 수 없습니다.")
        return doc

    def find_article_or_none(self, article_id: str) -> dict | None:
        try:
            return self.get_article(article_id)
        except StoreError:
            return None

    def list_articles(self, q: str = "", author: str = "", date: str = "", type_: str = "",
                      status: str = "", limit: int = 300) -> list[dict]:
        q = (q or "").strip().lower()
        author = (author or "").strip()
        date = (date or "").strip()
        type_ = (type_ or "").strip()
        status = (status or "").strip()
        items = []
        for doc in self._iter_articles():
            if author and author not in (doc.get("author") or ""):
                continue
            if date and (doc.get("air_date") or "") != date:
                continue
            if type_ and (doc.get("type") or "") != type_:
                continue
            if status and (doc.get("status") or "draft") != status:
                continue
            if q:
                hay = " ".join([
                    doc.get("title", ""), doc.get("body", ""), doc.get("anchor", ""),
                    " ".join(doc.get("keywords") or []), doc.get("author", ""),
                    doc.get("clip_id", ""),
                ]).lower()
                if not all(tok in hay for tok in q.split()):
                    continue
            items.append(self._article_summary(doc))
        items.sort(key=lambda d: d.get("updated_at") or "", reverse=True)
        return items[:limit]

    @staticmethod
    def _article_summary(doc: dict) -> dict:
        status = doc.get("status", "draft")
        return {
            "id": doc["id"], "title": doc.get("title", ""), "type": doc.get("type", ""),
            "badge": badge_for_type(doc.get("type", "")),
            "author": doc.get("author", ""), "author_id": doc.get("author_id", ""),
            "air_date": doc.get("air_date", ""), "duration_sec": doc.get("duration_sec", 0),
            "duration_text": mmss(doc.get("duration_sec", 0)),
            "keywords": doc.get("keywords") or [], "updated_at": doc.get("updated_at"),
            "created_at": doc.get("created_at"), "rev": doc.get("rev", 1),
            "status": status, "status_label": ARTICLE_STATUS.get(status, status),
            "breaking": bool(doc.get("breaking")), "clip_id": doc.get("clip_id", ""),
            "excerpt": (doc.get("body") or "").strip().replace("\n", " ")[:90],
        }

    def _clean_article_payload(self, payload: dict) -> dict:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValidationError("제목을 입력해 주세요.")
        if len(title) > 200:
            raise ValidationError("제목은 200자까지 가능합니다.")
        type_ = str(payload.get("type") or "리포트").strip()
        if type_ not in ARTICLE_TYPES:
            type_ = "기타"
        keywords = payload.get("keywords") or []
        if isinstance(keywords, str):
            keywords = [k.strip() for k in re.split(r"[,\s#]+", keywords) if k.strip()]
        keywords = [str(k)[:30] for k in keywords][:12]
        air_date = str(payload.get("air_date") or "").strip()
        air_date = parse_date(air_date) if air_date else datetime.now(KST).strftime("%Y-%m-%d")
        anchor = str(payload.get("anchor") or "")
        body = str(payload.get("body") or "")
        if len(anchor) > 20000 or len(body) > 60000:
            raise ValidationError("본문이 너무 깁니다(앵커 2만자·본문 6만자 이내).")
        manual = payload.get("duration_manual")
        if manual:
            try:
                duration = max(0, int(payload.get("duration_sec") or 0))
            except (TypeError, ValueError):
                duration = 0
        else:
            duration = calc_duration_sec(anchor, body, self.read_cps)
        clip_id = str(payload.get("clip_id") or "").strip()[:80]
        return {
            "title": title, "type": type_, "anchor": anchor, "body": body,
            "keywords": keywords, "air_date": air_date, "clip_id": clip_id,
            "breaking": bool(payload.get("breaking")),
            "duration_sec": duration, "duration_manual": bool(manual),
        }

    def create_article(self, payload: dict, actor: dict) -> dict:
        if actor.get("role") not in ("reporter", "admin"):
            raise PermissionDenied("기사를 작성할 권한이 없습니다.")
        data = self._clean_article_payload(payload)
        with self.lock:
            article_id = new_article_id()
            doc = {
                "id": article_id,
                **data,
                "status": "draft",
                "review_note": "",
                "author": actor["name"],
                "author_id": actor["id"],
                "created_at": now_iso(),
                "updated_at": now_iso(),
                "rev": 1,
            }
            _atomic_write(self._article_path(article_id), _dump(doc))
            self._changed(f"articles/art_{article_id}.json")
        return doc

    def update_article(self, article_id: str, payload: dict, actor: dict,
                       base_rev: int | None = None) -> dict:
        with self.lock:
            current = self.get_article(article_id)
            if actor.get("role") != "admin" and current.get("author_id") != actor.get("id"):
                raise PermissionDenied("다른 기자의 기사는 수정할 수 없습니다.")
            if base_rev is not None and int(base_rev) != int(current.get("rev", 1)):
                raise Conflict("다른 곳에서 먼저 수정되었습니다. 새로고침 후 다시 시도해 주세요.",
                               code="stale_revision")
            data = self._clean_article_payload({**current, **payload})
            status = current.get("status", "draft")
            review_note = current.get("review_note", "")
            if actor.get("role") != "admin" and status in ("approved", "rejected", "submitted"):
                # 승인/반려/송고된 기사를 기자가 고치면 다시 작성중으로 돌아가 재승인을 받는다.
                status, review_note = "draft", ""
            doc = {**current, **data, "status": status, "review_note": review_note,
                   "updated_at": now_iso(), "rev": int(current.get("rev", 1)) + 1}
            _atomic_write(self._article_path(article_id), _dump(doc))
            self._changed(f"articles/art_{article_id}.json")
        return doc

    @staticmethod
    def _parse_time(iso: str) -> datetime:
        try:
            return datetime.fromisoformat(str(iso))
        except (TypeError, ValueError):
            return datetime.min.replace(tzinfo=KST)

    def cuesheets_referencing(self, article_id: str) -> list[dict]:
        refs = []
        for cue in self.list_cuesheets(limit=10000):
            full = self.get_cuesheet(cue["date"], cue.get("news_id"))
            for it in full.get("items", []):
                if it.get("article_id") == article_id:
                    refs.append({"date": cue["date"], "news_id": cue.get("news_id", ""),
                                 "news_name": cue.get("news_name", ""),
                                 "status": cue["status"], "locked": cue.get("locked")})
                    break
        return refs

    def delete_article(self, article_id: str, actor: dict, force: bool = False) -> None:
        with self.lock:
            doc = self.get_article(article_id)
            is_owner = doc.get("author_id") == actor.get("id")
            is_admin = actor.get("role") == "admin"
            if not (is_owner or is_admin):
                raise PermissionDenied("본인이 작성한 기사만 삭제할 수 있습니다.")
            refs = self.cuesheets_referencing(article_id)
            if any(r["status"] == "confirmed" for r in refs):
                raise Locked("확정된 큐시트에 편성된 기사는 삭제할 수 없습니다.")
            if refs and not is_admin:
                dates = ", ".join(r["date"] for r in refs[:3])
                raise Locked(f"큐시트({dates})에 편성된 기사입니다. 데스크에서 먼저 빼야 삭제할 수 있습니다.")
            for r in refs:  # 데스크가 삭제하는 경우 작성중 큐시트에서도 뺀다
                self._remove_item_from_cue(r["date"], r.get("news_id") or self.default_program_id(), article_id, actor)
            os.remove(self._article_path(article_id))
            self._add_tombstone(f"articles/art_{article_id}.json", actor)

    def submit_article(self, article_id: str, actor: dict) -> dict:
        """기자 → 데스크로 송고."""
        with self.lock:
            doc = self.get_article(article_id)
            if actor.get("role") != "admin" and doc.get("author_id") != actor.get("id"):
                raise PermissionDenied("본인 기사만 송고할 수 있습니다.")
            if doc.get("status") == "approved":
                raise Conflict("이미 승인된 기사입니다.", code="already_approved")
            if not (doc.get("body") or doc.get("anchor")):
                raise ValidationError("본문이나 앵커 멘트가 있어야 송고할 수 있습니다.")
            doc.update({"status": "submitted", "review_note": "", "updated_at": now_iso(),
                        "rev": int(doc.get("rev", 1)) + 1})
            _atomic_write(self._article_path(article_id), _dump(doc))
            self._changed(f"articles/art_{article_id}.json")
        return doc

    def review_article(self, article_id: str, decision: str, note: str, actor: dict) -> dict:
        """데스크 승인/반려."""
        self._require_admin(actor)
        if decision not in ("approve", "reject"):
            raise ValidationError("decision 은 approve 또는 reject 입니다.")
        with self.lock:
            doc = self.get_article(article_id)
            doc.update({
                "status": "approved" if decision == "approve" else "rejected",
                "review_note": str(note or "")[:300],
                "reviewed_by": actor.get("name", ""),
                "reviewed_at": now_iso(),
                "updated_at": now_iso(),
                "rev": int(doc.get("rev", 1)) + 1,
            })
            _atomic_write(self._article_path(article_id), _dump(doc))
            self._changed(f"articles/art_{article_id}.json")
        return doc

    # ------------------------------------------------------------ 뉴스 프로그램
    DEFAULT_PROGRAMS = [
        {"id": "news1", "name": "모닝와이드", "order": 1, "active": True},
        {"id": "news2", "name": "뉴스투데이", "order": 2, "active": True},
        {"id": "news3", "name": "뉴스라인", "order": 3, "active": True},
        {"id": "news4", "name": "프라임뉴스", "order": 4, "active": True},
    ]

    def _load_programs(self) -> dict:
        data = _read_json(self.programs_path, None)
        if not isinstance(data, dict) or not isinstance(data.get("programs"), list) or not data["programs"]:
            data = {"rev": 1, "updated_at": now_iso(), "programs": [dict(p) for p in self.DEFAULT_PROGRAMS]}
            _atomic_write(self.programs_path, _dump(data))
        return data

    def _save_programs(self, data: dict) -> None:
        data["rev"] = int(data.get("rev", 0)) + 1
        data["updated_at"] = now_iso()
        _atomic_write(self.programs_path, _dump(data))
        self._changed("programs.json")

    def list_programs(self) -> list[dict]:
        progs = [p for p in self._load_programs()["programs"] if p.get("active", True)]
        progs.sort(key=lambda p: (p.get("order", 99), p.get("name", "")))
        return progs

    def get_program(self, news_id: str) -> dict | None:
        for p in self._load_programs()["programs"]:
            if p["id"] == news_id:
                return p
        return None

    def default_program_id(self) -> str:
        progs = self.list_programs()
        return progs[0]["id"] if progs else "news1"

    def create_program(self, name: str, actor: dict, pid: str | None = None) -> dict:
        self._require_admin(actor)
        name = (name or "").strip()
        if not (1 <= len(name) <= 30):
            raise ValidationError("뉴스 이름은 1~30자로 입력해 주세요.")
        with self.lock:
            data = self._load_programs()
            existing = {p["name"] for p in data["programs"]}
            if name in existing:
                raise Conflict("같은 이름의 뉴스가 이미 있습니다.", code="name_taken")
            if pid:
                if not re.fullmatch(r"[a-z0-9_]{1,24}", pid):
                    raise ValidationError("뉴스 ID는 영문 소문자/숫자/_ 24자 이내입니다.")
                if any(p["id"] == pid for p in data["programs"]):
                    raise Conflict("이미 쓰는 뉴스 ID입니다.", code="id_taken")
            else:
                pid = "p" + secrets.token_hex(3)
            order = max([int(p.get("order", 0)) for p in data["programs"]] or [0]) + 1
            prog = {"id": pid, "name": name, "order": order, "active": True, "air_time": ""}
            data["programs"].append(prog)
            self._save_programs(data)
        return prog

    def update_program(self, pid: str, patch: dict, actor: dict) -> dict:
        self._require_admin(actor)
        with self.lock:
            data = self._load_programs()
            for p in data["programs"]:
                if p["id"] != pid:
                    continue
                if "name" in patch:
                    name = str(patch["name"] or "").strip()
                    if not (1 <= len(name) <= 30):
                        raise ValidationError("뉴스 이름은 1~30자입니다.")
                    if any(x["name"] == name and x["id"] != pid for x in data["programs"]):
                        raise Conflict("같은 이름의 뉴스가 이미 있습니다.", code="name_taken")
                    p["name"] = name
                if "order" in patch:
                    try:
                        p["order"] = int(patch["order"])
                    except (TypeError, ValueError):
                        pass
                if "air_time" in patch:
                    # 방송 시각 HHmm (예: 0820, 2000) — 맥스나인 큐시트 파일명·헤더에 쓰인다
                    digits = "".join(ch for ch in str(patch["air_time"] or "") if ch.isdigit())
                    if digits and len(digits) != 4:
                        raise ValidationError("방송 시각은 HHmm 4자리(예: 0820)로 입력하세요.")
                    p["air_time"] = digits
                if "active" in patch:
                    p["active"] = bool(patch["active"])
                self._save_programs(data)
                return p
        raise NotFound("뉴스를 찾을 수 없습니다.")

    def delete_program(self, pid: str, actor: dict) -> None:
        self._require_admin(actor)
        with self.lock:
            data = self._load_programs()
            if len(data["programs"]) <= 1:
                raise ValidationError("뉴스가 하나뿐이면 지울 수 없습니다.")
            if not any(p["id"] == pid for p in data["programs"]):
                raise NotFound("뉴스를 찾을 수 없습니다.")
            # 그 뉴스로 만든 큐시트가 있으면 막는다(실수 방지)
            used = [c for c in self.list_cuesheets(limit=10000) if c["news_id"] == pid]
            if used:
                raise Conflict(f"이 뉴스로 만든 큐시트가 {len(used)}개 있어 지울 수 없습니다. 먼저 큐시트를 정리하세요.",
                               code="program_in_use")
            data["programs"] = [p for p in data["programs"] if p["id"] != pid]
            self._save_programs(data)

    # ------------------------------------------------------------ 큐시트(뉴스별)
    def _news_id(self, news_id: str | None) -> str:
        news_id = news_id or self.default_program_id()
        if not re.fullmatch(r"[a-z0-9_]{1,24}", news_id or ""):
            raise ValidationError("잘못된 뉴스 ID입니다.")
        prog = self.get_program(news_id)
        if not prog:
            raise NotFound("해당 뉴스를 찾을 수 없습니다.")
        return news_id

    def _cue_path(self, date: str, news_id: str) -> str:
        return os.path.join(self.cuesheets_dir, f"cue_{parse_date(date)}_{self._news_id(news_id)}.json")

    def get_cuesheet(self, date: str, news_id: str | None = None, create: bool = True) -> dict:
        date = parse_date(date)
        news_id = self._news_id(news_id)
        doc = _read_json(self._cue_path(date, news_id), None)
        if isinstance(doc, dict):
            return self._normalize_cue(doc)
        if not create:
            raise NotFound("해당 뉴스·날짜의 큐시트가 없습니다.")
        prog = self.get_program(news_id) or {}
        doc = {
            "date": date, "news_id": news_id, "news_name": prog.get("name", news_id),
            "title": "", "status": "draft", "locked": False,
            "target_sec": 0, "items": [],
            "staff": {key: "" for key in STAFF_FIELDS},
            "created_at": now_iso(), "updated_at": now_iso(),
            "updated_by": "", "rev": 1, "total_duration_sec": 0,
        }
        return self._normalize_cue(doc)

    def list_cuesheets(self, date: str | None = None, limit: int = 200) -> list[dict]:
        out = []
        try:
            names = sorted(os.listdir(self.cuesheets_dir), reverse=True)
        except FileNotFoundError:
            return out
        for name in names:
            if not (name.startswith("cue_") and name.endswith(".json")):
                continue
            doc = _read_json(os.path.join(self.cuesheets_dir, name), None)
            if not isinstance(doc, dict):
                continue
            doc = self._normalize_cue(doc)
            if date and doc.get("date") != date:
                continue
            out.append({
                "date": doc["date"], "news_id": doc.get("news_id", ""),
                "news_name": doc.get("news_name", ""), "title": doc.get("title", ""),
                "status": doc.get("status", "draft"), "locked": bool(doc.get("locked")),
                "count": len(doc.get("items", [])),
                "total_duration_sec": doc.get("total_duration_sec", 0),
                "total_duration_text": mmss(doc.get("total_duration_sec", 0)),
                "target_sec": doc.get("target_sec", 0), "updated_at": doc.get("updated_at"),
                "staff": doc.get("staff") or normalize_staff(doc),
            })
        out.sort(key=lambda d: (d["date"], d.get("news_id", "")), reverse=True)
        return out[:limit]

    def _normalize_cue(self, doc: dict) -> dict:
        items = []
        total = 0
        for idx, it in enumerate(doc.get("items") or []):
            it = dict(it)
            it["id"] = it.get("id") or "it_" + secrets.token_hex(4)
            it["order"] = idx + 1
            it["status"] = it.get("status") if it.get("status") in ITEM_STATUS else "대기"
            it["type"] = it.get("type") or ""
            it["badge"] = badge_for_type(it.get("type", ""))
            it["breaking"] = bool(it.get("breaking"))
            try:
                it["duration_sec"] = int(it.get("duration_sec") or 0)
            except (TypeError, ValueError):
                it["duration_sec"] = 0
            it["duration_text"] = mmss(it["duration_sec"])
            it["start_offset"] = total
            it["start_text"] = mmss(total)
            total += it["duration_sec"]
            items.append(it)
        doc["items"] = items
        doc["total_duration_sec"] = total
        doc["total_duration_text"] = mmss(total)
        try:
            doc["target_sec"] = max(0, int(doc.get("target_sec") or 0))
        except (TypeError, ValueError):
            doc["target_sec"] = 0
        doc["target_text"] = mmss(doc["target_sec"])
        if doc["target_sec"]:
            diff = doc["target_sec"] - total
            doc["diff_sec"] = diff
            doc["diff_text"] = ("+" if diff > 0 else ("-" if diff < 0 else "±")) + mmss(abs(diff))
            doc["diff_state"] = "over" if diff < 0 else ("under" if diff > 0 else "exact")
        else:
            doc["diff_sec"] = None
            doc["diff_text"] = ""
            doc["diff_state"] = "none"
        doc["staff"] = normalize_staff(doc)
        doc.setdefault("status", "draft")
        doc.setdefault("locked", False)
        if doc.get("news_id"):
            prog = self.get_program(doc["news_id"])
            if prog:
                doc["news_name"] = prog["name"]
        return doc

    def _cue_writable(self, doc: dict, actor: dict) -> None:
        self._require_admin(actor)
        if doc.get("locked") or doc.get("status") == "confirmed":
            raise Locked("확정·잠금된 큐시트입니다. 먼저 잠금을 해제하세요.")

    def _cue_snapshot_item(self, art: dict, base: dict | None = None) -> dict:
        base = base or {}
        return {
            "id": base.get("id") or "it_" + secrets.token_hex(4),
            "article_id": art["id"],
            "title": art.get("title", ""),
            "type": art.get("type", ""),
            "badge": badge_for_type(art.get("type", "")),
            "author": art.get("author", ""),
            "duration_sec": int(art.get("duration_sec") or 0),
            "status": base.get("status") if base.get("status") in ITEM_STATUS else "대기",
            "breaking": bool(base.get("breaking") if "breaking" in base else art.get("breaking")),
            "clip_id": art.get("clip_id", ""),
            "note": str(base.get("note", ""))[:300],
        }

    def save_cuesheet(self, date: str, news_id: str | None, payload: dict, actor: dict) -> dict:
        """큐시트 전체 저장(편성 순서/상태/제목/목표 시간). 확정본은 잠금 해제 전 수정 불가."""
        with self.lock:
            current = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(current, actor)
            items_in = payload.get("items")
            items: list[dict] = []
            old_by_id = {it["id"]: it for it in current["items"]}
            old_by_article = {it["article_id"]: it for it in current["items"]}
            if items_in is None:
                items = current["items"]
            else:
                if not isinstance(items_in, list):
                    raise ValidationError("items 는 목록이어야 합니다.")
                for raw in items_in:
                    if not isinstance(raw, dict):
                        continue
                    article_id = str(raw.get("article_id") or "").strip()
                    art = self.find_article_or_none(article_id) if article_id else None
                    if not art:
                        continue  # 이미 지워진 기사는 조용히 제외
                    base = old_by_id.get(raw.get("id")) or old_by_article.get(article_id) or {}
                    merged = dict(base)
                    for k in ("status", "note", "breaking"):
                        if k in raw:
                            merged[k] = raw[k]
                    if raw.get("duration_sec") not in (None, ""):
                        try:
                            art = {**art, "duration_sec": int(raw["duration_sec"])}
                        except (TypeError, ValueError):
                            pass
                    items.append(self._cue_snapshot_item(art, merged))
            staff = normalize_staff(current)
            staff_in = payload.get("staff")
            if isinstance(staff_in, dict):
                for key in STAFF_FIELDS:
                    if key in staff_in:
                        staff[key] = str(staff_in.get(key) or "").strip()[:STAFF_MAX]
            if not staff["writer"]:
                # 새로 만드는 큐시트는 저장한 사람을 작성자로 남긴다(화면에서 고칠 수 있음)
                staff["writer"] = str(actor.get("name", "") or "")[:STAFF_MAX]
            doc = {
                **current,
                "items": items,
                "staff": staff,
                "title": str(payload.get("title", current.get("title", "")) or "")[:80],
                "target_sec": payload.get("target_sec", current.get("target_sec", 0)),
                "status": "draft",
                "locked": False,
                "updated_at": now_iso(),
                "updated_by": actor.get("name", ""),
                "rev": int(current.get("rev", 1)) + 1,
            }
            doc = self._normalize_cue(doc)
            _atomic_write(self._cue_path(doc["date"], doc["news_id"]), _dump(doc))
            self._changed(f"cuesheets/cue_{doc['date']}_{doc['news_id']}.json")
            self.export_after_change(doc["date"], doc["news_id"])
        return doc

    def _write_cue(self, doc: dict, actor: dict) -> dict:
        doc["updated_at"] = now_iso()
        doc["updated_by"] = actor.get("name", "")
        doc["rev"] = int(doc.get("rev", 1)) + 1
        doc = self._normalize_cue(doc)
        _atomic_write(self._cue_path(doc["date"], doc["news_id"]), _dump(doc))
        self._changed(f"cuesheets/cue_{doc['date']}_{doc['news_id']}.json")
        self.export_after_change(doc["date"], doc["news_id"])
        return doc

    def add_cue_item(self, date: str, news_id: str | None, article_id: str, actor: dict,
                     position: int | None = None) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            art = self.get_article(article_id)
            if any(it["article_id"] == article_id for it in doc["items"]):
                raise Conflict("이미 큐시트에 담긴 기사입니다.", code="duplicate_item")
            item = self._cue_snapshot_item(art)
            if position is None or not str(position).isdigit():
                doc["items"].append(item)
            else:
                doc["items"].insert(max(0, min(len(doc["items"]), int(position))), item)
            return self._write_cue(doc, actor)

    def remove_cue_item(self, date: str, news_id: str | None, item_id: str, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            before = len(doc["items"])
            doc["items"] = [it for it in doc["items"] if it["id"] != item_id]
            if len(doc["items"]) == before:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor)

    def move_cue_item(self, date: str, news_id: str | None, item_id: str, direction: str, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            idx = next((i for i, it in enumerate(doc["items"]) if it["id"] == item_id), -1)
            if idx < 0:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            target = idx - 1 if direction == "up" else idx + 1
            if 0 <= target < len(doc["items"]):
                doc["items"][idx], doc["items"][target] = doc["items"][target], doc["items"][idx]
            return self._write_cue(doc, actor)

    def set_item_status(self, date: str, news_id: str | None, item_id: str, status: str, actor: dict) -> dict:
        if status not in ITEM_STATUS:
            raise ValidationError("상태는 " + "/".join(ITEM_STATUS) + " 중 하나입니다.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["status"] = status
                    found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor)

    def toggle_item_breaking(self, date: str, news_id: str | None, item_id: str, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["breaking"] = not it.get("breaking")
                    found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor)

    def _remove_item_from_cue(self, date: str, news_id: str, article_id: str, actor: dict) -> None:
        path = self._cue_path(date, news_id)
        doc = _read_json(path, None)
        if not isinstance(doc, dict):
            return
        doc["items"] = [it for it in doc.get("items", []) if it.get("article_id") != article_id]
        doc["updated_at"] = now_iso()
        doc["updated_by"] = actor.get("name", "시스템")
        doc["rev"] = int(doc.get("rev", 1)) + 1
        doc = self._normalize_cue(doc)
        _atomic_write(path, _dump(doc))
        self._changed(f"cuesheets/cue_{doc['date']}_{doc['news_id']}.json")

    def confirm_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_admin(actor)
            if doc.get("status") == "confirmed":
                raise Conflict("이미 확정된 큐시트입니다.", code="already_confirmed")
            if not doc["items"]:
                raise ValidationError("기사가 없는 빈 큐시트는 확정할 수 없습니다.")
            doc["status"] = "confirmed"
            doc["locked"] = True
            return self._write_cue(doc, actor)

    def unlock_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_admin(actor)
            doc["status"] = "draft"
            doc["locked"] = False
            return self._write_cue(doc, actor)

    def delete_cuesheet(self, date: str, news_id: str | None, actor: dict) -> None:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=False)
            self._require_admin(actor)
            if doc.get("locked") or doc.get("status") == "confirmed":
                raise Locked("확정된 큐시트는 삭제할 수 없습니다. 먼저 잠금을 해제하세요.")
            os.remove(self._cue_path(date, news_id))
            self._add_tombstone(f"cuesheets/cue_{parse_date(date)}_{doc['news_id']}.json", actor)

    # ------------------------------------------------------------ 프롬프터/송출
    def cuesheet_script(self, date: str, news_id: str | None = None) -> dict:
        cue = self.get_cuesheet(date, news_id, create=False)
        items = []
        offset = 0
        for it in cue["items"]:
            art = self.find_article_or_none(it["article_id"]) or {}
            items.append({
                "order": it["order"], "item_id": it["id"], "article_id": it["article_id"],
                "title": art.get("title") or it.get("title", ""),
                "type": art.get("type") or it.get("type", ""),
                "badge": badge_for_type(art.get("type") or it.get("type", "")),
                "author": art.get("author") or it.get("author", ""),
                "duration_sec": it["duration_sec"], "duration_text": mmss(it["duration_sec"]),
                "start_offset": offset, "start_text": mmss(offset), "status": it["status"],
                "breaking": bool(it.get("breaking")),
                "clip_id": art.get("clip_id") or it.get("clip_id", ""),
                "note": it.get("note", ""),
                "anchor": art.get("anchor", ""), "body": art.get("body", ""),
            })
            offset += it["duration_sec"]
        prog = self.get_program(cue.get("news_id") or "") or {}
        return {
            "date": cue["date"], "news_id": cue.get("news_id", ""), "news_name": cue.get("news_name", ""),
            "title": cue.get("title", ""), "status": cue.get("status"),
            "air_time": str(prog.get("air_time") or ""),
            "board": int(prog.get("board") or 90),
            "staff": cue.get("staff") or normalize_staff(cue),
            "locked": cue.get("locked"), "channel": self._settings["channel_title"],
            "total_duration_sec": offset, "total_duration_text": mmss(offset),
            "target_sec": cue.get("target_sec", 0), "target_text": cue.get("target_text", ""),
            "diff_sec": cue.get("diff_sec"), "diff_text": cue.get("diff_text", ""),
            "diff_state": cue.get("diff_state", "none"),
            "items": items, "updated_at": cue.get("updated_at"), "rev": cue.get("rev", 1),
        }

    def broadcast_doc(self, date: str, news_id: str | None = None) -> dict:
        script = self.cuesheet_script(date, news_id)
        return {
            "channel": script["channel"],
            "date": script["date"],
            "news_id": script["news_id"],
            "news_name": script["news_name"],
            "title": script["title"],
            "staff": script.get("staff") or {},
            "air_time": script.get("air_time", ""),
            "board": script.get("board", 90),
            "status": script["status"],
            "locked": script["locked"],
            "total_duration_sec": script["total_duration_sec"],
            "target_sec": script["target_sec"],
            "diff_sec": script["diff_sec"],
            "generated_at": now_iso(),
            "items": script["items"],
        }

    def export_cuesheet(self, date: str, news_id: str | None = None,
                        formats: list[str] | None = None, out_dir: str | None = None) -> dict:
        """선택한 뉴스 큐시트를 파일로 만든다(뉴스별 최신본 + 날짜·뉴스별 파일)."""
        doc = self.broadcast_doc(date, news_id)
        formats = [f for f in (formats or self._settings.get("export_formats") or ["json"]) if f in exporters.FORMATS]
        if not formats:
            formats = ["json"]
        target = out_dir or (self._settings.get("export_dir") or "")
        if not target:
            raise ValidationError("송출용 저장 폴더가 설정되지 않았습니다. 설정에서 폴더 경로를 지정하세요.")
        written = exporters.write_exports(doc, target, formats)
        return {"date": doc["date"], "news_id": doc["news_id"], "news_name": doc["news_name"],
                "dir": os.path.abspath(target), "files": written}

    def export_after_change(self, date: str, news_id: str | None = None) -> None:
        """저장/확정 때마다 송출 폴더의 최신본을 자동 갱신(설정이 켜져 있을 때)."""
        if not self._settings.get("auto_export") or not self._settings.get("export_dir"):
            return
        try:
            self.export_cuesheet(date, news_id)
        except Exception as exc:  # 파일 잠김/권한 문제로 큐시트 저장 자체를 막지는 않는다
            print(f"[export] 자동 저장 실패: {exc}")

    # ------------------------------------------------------------ 공지사항
    def _notice_path(self, notice_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_\-]{4,64}", notice_id or ""):
            raise ValidationError("잘못된 공지 ID입니다.")
        return os.path.join(self.notices_dir, f"notice_{notice_id}.json")

    def _iter_notices(self) -> list[dict]:
        out = []
        try:
            names = sorted(os.listdir(self.notices_dir))
        except FileNotFoundError:
            return out
        for name in names:
            if name.startswith("notice_") and name.endswith(".json"):
                doc = _read_json(os.path.join(self.notices_dir, name), None)
                if isinstance(doc, dict) and doc.get("id"):
                    out.append(doc)
        return out

    def list_notices(self, limit: int = 200) -> list[dict]:
        items = sorted(self._iter_notices(), key=lambda d: (not d.get("pinned"), d.get("updated_at") or ""),
                       reverse=False)
        # 중요 공지 먼저, 그 안에서는 최신순
        pinned = [d for d in items if d.get("pinned")]
        normal = [d for d in items if not d.get("pinned")]
        pinned.sort(key=lambda d: d.get("updated_at") or "", reverse=True)
        normal.sort(key=lambda d: d.get("updated_at") or "", reverse=True)
        merged = pinned + normal
        return [{k: d.get(k) for k in ("id", "title", "body", "author", "author_id", "pinned",
                                       "created_at", "updated_at", "rev")} for d in merged[:limit]]

    def get_notice(self, notice_id: str) -> dict:
        doc = _read_json(self._notice_path(notice_id), None)
        if not isinstance(doc, dict):
            raise NotFound("공지를 찾을 수 없습니다.")
        return doc

    def create_notice(self, payload: dict, actor: dict) -> dict:
        title = str(payload.get("title") or "").strip()
        body = str(payload.get("body") or "").strip()
        if not title:
            raise ValidationError("공지 제목을 입력해 주세요.")
        if not body:
            raise ValidationError("공지 내용을 입력해 주세요.")
        with self.lock:
            notice_id = id_from_time("n")
            doc = {
                "id": notice_id, "title": title[:200], "body": body[:20000],
                "pinned": bool(payload.get("pinned")),
                "author": actor.get("name", ""), "author_id": actor.get("id", ""),
                "created_at": now_iso(), "updated_at": now_iso(), "rev": 1,
            }
            _atomic_write(self._notice_path(notice_id), _dump(doc))
            self._changed(f"notices/notice_{notice_id}.json")
        return doc

    def update_notice(self, notice_id: str, payload: dict, actor: dict) -> dict:
        with self.lock:
            doc = self.get_notice(notice_id)
            is_admin = actor.get("role") == "admin"
            if not (is_admin or doc.get("author_id") == actor.get("id")):
                raise PermissionDenied("본인이 작성한 공지만 수정할 수 있습니다.")
            if "title" in payload:
                title = str(payload.get("title") or "").strip()
                if not title:
                    raise ValidationError("공지 제목을 입력해 주세요.")
                doc["title"] = title[:200]
            if "body" in payload:
                body = str(payload.get("body") or "").strip()
                if not body:
                    raise ValidationError("공지 내용을 입력해 주세요.")
                doc["body"] = body[:20000]
            if "pinned" in payload:
                doc["pinned"] = bool(payload["pinned"])
            doc["updated_at"] = now_iso()
            doc["rev"] = int(doc.get("rev", 1)) + 1
            _atomic_write(self._notice_path(notice_id), _dump(doc))
            self._changed(f"notices/notice_{notice_id}.json")
        return doc

    def delete_notice(self, notice_id: str, actor: dict) -> None:
        with self.lock:
            doc = self.get_notice(notice_id)
            if actor.get("role") != "admin" and doc.get("author_id") != actor.get("id"):
                raise PermissionDenied("본인이 작성한 공지만 삭제할 수 있습니다.")
            os.remove(self._notice_path(notice_id))
            self._add_tombstone(f"notices/notice_{notice_id}.json", actor)

    # ------------------------------------------------------------ 로고(브랜딩)
    def get_branding(self) -> dict:
        data = _read_json(self.branding_path, {})
        if not isinstance(data, dict):
            data = {}
        return {
            "logo_data": data.get("logo_data", ""),
            "logo_name": data.get("logo_name", ""),
            "updated_at": data.get("updated_at"),
            "rev": int(data.get("rev", 0) or 0),
        }

    def set_branding(self, logo_data: str, logo_name: str, actor: dict) -> dict:
        """로고 이미지를 data URL 로 저장한다(드라이브 공용 설정으로 함께 동기화)."""
        self._require_admin(actor)
        logo_data = (logo_data or "").strip()
        m = re.match(r"^data:image/(png|jpeg|jpg|webp|svg\+xml);base64,([A-Za-z0-9+/=\s]+)$", logo_data)
        if not m:
            raise ValidationError("PNG·JPG·WEBP·SVG 이미지 파일을 올려 주세요.")
        if len(m.group(2)) > 1_400_000:
            raise ValidationError("로고 파일이 너무 큽니다(1MB 이하로 줄여 주세요).")
        with self.lock:
            data = _read_json(self.branding_path, {})
            rev = int(data.get("rev", 0) or 0) + 1 if isinstance(data, dict) else 1
            doc = {
                "logo_data": m.group(0),
                "logo_name": str(logo_name or "logo")[:80],
                "updated_at": now_iso(),
                "updated_by": actor.get("name", ""),
                "rev": rev,
            }
            _atomic_write(self.branding_path, _dump(doc))
            self._changed("branding.json")
        return self.get_branding()

    def clear_branding(self, actor: dict) -> None:
        self._require_admin(actor)
        with self.lock:
            try:
                os.remove(self.branding_path)
            except FileNotFoundError:
                pass
            self._changed("branding.json")

    # ------------------------------------------------------------ 삭제 기록(동기화)
    def _load_tombstones(self) -> dict:
        data = _read_json(self.deleted_path, {})
        if not isinstance(data, dict) or "items" not in data:
            data = {"rev": 1, "updated_at": now_iso(), "items": {}}
        return data

    def _add_tombstone(self, key: str, actor: dict) -> None:
        with self.lock:
            data = self._load_tombstones()
            data["items"][key] = {"deleted_at": now_iso(), "deleted_by": actor.get("name", "")}
            data["rev"] = int(data.get("rev", 1)) + 1
            data["updated_at"] = now_iso()
            _atomic_write(self.deleted_path, _dump(data))
            self._changed("deleted.json")

    def tombstones(self) -> dict:
        return self._load_tombstones().get("items", {})

    def record_deletion(self, key: str, by: str = "") -> None:
        """다른 기기(클라우드)에서 지워진 것을 이 PC 에도 기록한다(드라이브 동기화 전파용)."""
        self._add_tombstone(key, {"name": by})

    def purge_tombstone(self, key: str) -> None:
        with self.lock:
            data = self._load_tombstones()
            if key in data["items"]:
                del data["items"][key]
                data["rev"] = int(data.get("rev", 1)) + 1
                data["updated_at"] = now_iso()
                _atomic_write(self.deleted_path, _dump(data))
                self._changed("deleted.json")

    # ------------------------------------------------------------ 동기화용 파일 목록
    def sync_keys(self) -> list[str]:
        keys = ["users.json", "deleted.json", "branding.json", "programs.json"]
        for folder, prefix in ((self.articles_dir, "articles/art_"),
                               (self.cuesheets_dir, "cuesheets/cue_"),
                               (self.notices_dir, "notices/notice_")):
            try:
                for name in os.listdir(folder):
                    if name.startswith(prefix.split("/")[1]) and name.endswith(".json"):
                        keys.append(prefix.split("/")[0] + "/" + name)
            except FileNotFoundError:
                pass
        return keys

    def read_sync_file(self, key: str) -> str | None:
        path = os.path.join(self.data_dir, *key.split("/"))
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def write_sync_file(self, key: str, text: str, mark_changed: bool = False) -> None:
        path = os.path.join(self.data_dir, *key.split("/"))
        _atomic_write(path, text)
        if mark_changed:
            self._changed(key)

    def delete_sync_file(self, key: str) -> None:
        path = os.path.join(self.data_dir, *key.split("/"))
        try:
            os.remove(path)
        except FileNotFoundError:
            pass

    def doc_rev(self, key: str) -> int:
        text = self.read_sync_file(key)
        if not text:
            return 0
        try:
            return int(json.loads(text).get("rev", 1))
        except (json.JSONDecodeError, TypeError, ValueError):
            return 0

    def doc_updated_at(self, key: str) -> str:
        text = self.read_sync_file(key)
        if not text:
            return ""
        try:
            return json.loads(text).get("updated_at") or ""
        except json.JSONDecodeError:
            return ""

    # ------------------------------------------------------------ 공통
    def _require_admin(self, actor: dict) -> None:
        if actor.get("role") != "admin":
            raise PermissionDenied("데스크(관리자) 권한이 필요합니다.")

    def _changed(self, key: str) -> None:
        cb = self.on_change
        if cb:
            try:
                cb(key)
            except Exception:
                pass

    def db_stats(self) -> dict:
        return {
            "articles": len(self._iter_articles()),
            "cuesheets": len(self.list_cuesheets(limit=10000)),
            "notices": len(self._iter_notices()),
            "users": len(self.list_users(include_admin=True)),
        }
