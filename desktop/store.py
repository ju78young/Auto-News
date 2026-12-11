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

# 기사 상태 흐름: 작성중 → 데스킹 요청 → 승인 완료/반려
ARTICLE_STATUS = {"draft": "작성중", "submitted": "데스킹 요청", "approved": "승인 완료", "rejected": "반려"}
# 큐시트 항목 상태
ITEM_STATUS = ["대기", "준비", "ON AIR", "완료", "SKIP"]
# 비기사 아이템(타이틀·CM·단신 등) 구분
CUSTOM_ITEM_TYPES = ["전타이틀", "후타이틀", "광고", "CM", "오늘의 영상", "주요 단신",
                     "단신", "타이틀", "기타"]
# 원클릭 추가 프리셋 — 이름, 기본 길이(초), 아이콘 키
CUSTOM_PRESETS = [
    {"type": "전타이틀", "label": "전타이틀", "duration_sec": 5, "icon": "title-in"},
    {"type": "후타이틀", "label": "후타이틀", "duration_sec": 5, "icon": "title-out"},
    {"type": "광고", "label": "광고(CM)", "duration_sec": 15, "icon": "ad"},
    {"type": "오늘의 영상", "label": "오늘의 영상", "duration_sec": 30, "icon": "video-today"},
    {"type": "주요 단신", "label": "주요 단신", "duration_sec": 30, "icon": "brief"},
]
# VIDEO 칸 아이콘 — 누가 읽는지(남자·여자 앵커, 투샷)에 완제품 VCR 을 겹쳐 고른다.
# 인쇄 양식의 VIDEO 칸은 앵커 그림 + 'VCR', 완제품만 있으면 'VCR 完' 로 보인다.
READ_OPTIONS = ["", "male", "female", "both", "vcr", "male_vcr", "female_vcr", "both_vcr"]
READ_LABELS = {"": "없음", "male": "남자 앵커", "female": "여자 앵커", "both": "남+여 투샷",
               "vcr": "VCR 完(완제품)", "male_vcr": "남자 앵커 + VCR", "female_vcr": "여자 앵커 + VCR",
               "both_vcr": "남+여 투샷 + VCR"}
READ_SHORT = {"": "", "male": "남", "female": "여", "both": "투샷", "vcr": "VCR",
              "male_vcr": "남+VCR", "female_vcr": "여+VCR", "both_vcr": "투샷+VCR"}
# VIDEO 칸에서 그림으로 그릴 앵커 — '' 이면 앵커 없이 VCR 만
READ_ANCHOR = {"male": "male", "female": "female", "both": "both",
               "male_vcr": "male", "female_vcr": "female", "both_vcr": "both"}
# AUDIO 칸 — 멘트(A)·영상(A/VCR)·완제품(VCR 完)에 기사 종류 글자를 붙여 보여 준다.
# 사진 양식 그대로: A / A S / A/VCR R / VCR 完
AUDIO_OPTIONS = ["", "a", "a_s", "a_r", "a_t", "a_i", "a_sb", "a_v", "a_vcr", "a_vcr_r", "vcr"]
AUDIO_LABELS = {"": "없음", "a": "A (멘트)", "a_s": "A S (멘트·단신)", "a_r": "A R (멘트·리포트)",
                "a_t": "A T (멘트·대담)", "a_i": "A I (멘트·인터뷰)", "a_sb": "A SB (멘트·스팟)",
                "a_v": "A V (멘트·영상)", "a_vcr": "A/VCR (멘트+영상)",
                "a_vcr_r": "A/VCR R (멘트+영상·리포트)", "vcr": "VCR 完 (완제품)"}
AUDIO_TEXT = {"": "", "a": "A", "a_s": "A S", "a_r": "A R", "a_t": "A T", "a_i": "A I",
              "a_sb": "A SB", "a_v": "A V", "a_vcr": "A/VCR", "a_vcr_r": "A/VCR R", "vcr": "VCR 完"}
# 기사 종류·비기사 종류별 AUDIO 기본값 — 사진 양식의 관행(리포트는 A/VCR R, 단신은 A S)
AUDIO_BY_TYPE = {"리포트": "a_vcr_r", "단신": "a_s", "대담": "a_t", "인터뷰": "a_i",
                 "스팟": "a_sb", "영상": "a_vcr", "기타": "a"}
# 타이틀·광고처럼 영상만 나가는 비기사 항목은 VIDEO·AUDIO 모두 'VCR 完'
VCR_ITEM_TYPES = ("전타이틀", "후타이틀", "타이틀", "광고", "CM", "오늘의 영상")
SLATE_MAX = 6          # S 칸(서브·슬레이트 번호) 글자 수
# 기사 편집 잠금 유지 시간(초) — 화면이 60초마다 다시 잡는다
LOCK_TTL_SEC = 180
# 기획 보드 상태
PLAN_STATUS = ["아이디어", "취재중", "기사화", "보류"]
PLAN_PRIORITY = ["보통", "중요", "긴급"]
DISPATCH_STATUS = ["예정", "진행", "완료", "취소"]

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
    "export_formats": ["json", "csv", "xml", "txt", "maxnine", "sony"],
    "sony_body": True,        # 소니 큐시트 XML 의 <body> 에 앵커·본문을 넣을지(원문 규격은 공백)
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


def default_marks(type_: str, custom: bool, read: str | None = None, audio: str | None = None) -> dict:
    """새 행의 VIDEO/AUDIO/P 기본값.

    기사는 종류에 맞춰 AUDIO 글자를 정하고(리포트 A/VCR R · 단신 A S), 프롬프터(P)를 켠다.
    타이틀·광고·오늘의 영상은 영상만 나가므로 'VCR 完'.
    read·audio 가 None 이면 '정해진 적 없음' — 종류 기본값을 쓴다. 빈 문자열('')은 '없음'으로 고른 값이다.
    """
    type_ = type_ or ""
    if custom:
        base_read = "vcr" if type_ in VCR_ITEM_TYPES else ""
        base_audio = "vcr" if type_ in VCR_ITEM_TYPES else ""
        prompter = False
    else:
        base_read = ""
        base_audio = AUDIO_BY_TYPE.get(type_, "a")
        prompter = True
    return {
        "read": base_read if read is None else read,
        "audio": base_audio if audio is None else audio,
        "prompter": prompter,
    }


def video_text(read: str) -> str:
    """VIDEO 칸에 함께 찍는 글자 — 앵커만 있으면 '', VCR 이 붙으면 'VCR'."""
    read = read or ""
    if read == "vcr":
        return "VCR"
    return "VCR" if read.endswith("_vcr") else ""


def audio_text(audio: str) -> str:
    return AUDIO_TEXT.get(audio or "", "")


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


def _clean_subtitles(raw) -> list[str]:
    """자막/수퍼 — 줄 목록 또는 줄바꿈 문자열. 빈 줄은 버리고 30줄·120자로 자른다."""
    if isinstance(raw, str):
        lines = raw.splitlines()
    elif isinstance(raw, (list, tuple)):
        lines = [str(x) for x in raw]
    else:
        return []
    out = []
    for line in lines:
        text = str(line or "").strip()[:120]
        if text:
            out.append(text)
        if len(out) >= 30:
            break
    return out


def _clean_embargo(raw) -> str:
    """보도유예(엠바고) 시각 — 'YYYY-MM-DD HH:MM' / ISO / datetime-local 을 하나로 맞춘다."""
    text = str(raw or "").strip()
    if not text:
        return ""
    norm = text.replace("T", " ").replace("/", "-")[:16]
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%m-%d %H:%M"):
        try:
            dt = datetime.strptime(norm if fmt != "%m-%d %H:%M" else norm[:11], fmt)
        except ValueError:
            continue
        if fmt == "%m-%d %H:%M":
            dt = dt.replace(year=datetime.now(KST).year)
        return dt.strftime("%Y-%m-%d %H:%M")
    raise ValidationError("보도유예 시각은 '2026-12-11 18:00' 형식으로 입력해 주세요.")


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
        self.locks_path = os.path.join(self.data_dir, "locks.json")
        self.planning_dir = os.path.join(self.data_dir, "planning")
        self.lock = threading.RLock()
        self.on_change = None          # (key: str) -> None   (드라이브 동기화 예약용)
        for d in (self.data_dir, self.articles_dir, self.cuesheets_dir, self.notices_dir,
                  self.planning_dir):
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
            "sony_body": bool(s.get("sony_body", True)),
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
            if "sony_body" in patch:
                self._settings["sony_body"] = bool(patch["sony_body"])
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

    # ------------------------------------------------------------ 편집 잠금
    def _load_locks(self) -> dict:
        data = _read_json(self.locks_path, {})
        if not isinstance(data, dict) or not isinstance(data.get("locks"), dict):
            data = {"rev": 1, "updated_at": now_iso(), "locks": {}}
        return data

    def _fresh_lock(self, entry: dict | None) -> dict | None:
        """만료(기본 180초)된 잠금은 없는 것으로 본다."""
        if not isinstance(entry, dict) or not entry.get("user_id"):
            return None
        try:
            at = datetime.fromisoformat(str(entry.get("at") or ""))
        except ValueError:
            return None
        if (datetime.now(KST) - at).total_seconds() > LOCK_TTL_SEC:
            return None
        return entry

    def lock_info(self, article_id: str) -> dict | None:
        return self._fresh_lock(self._load_locks()["locks"].get(article_id))

    def lock_article(self, article_id: str, actor: dict) -> dict:
        """기사 편집 잠금 — 다른 사람이 잠갔으면 409(누가 편집 중인지 알려 준다)."""
        with self.lock:
            self.get_article(article_id)
            data = self._load_locks()
            entry = self._fresh_lock(data["locks"].get(article_id))
            if entry and entry.get("user_id") != actor.get("id"):
                raise Conflict(f"🔒 {entry.get('name')} 편집 중입니다. 잠금이 풀린 뒤 다시 시도하세요.",
                               code="locked_by_other")
            data["locks"][article_id] = {"user_id": actor.get("id", ""), "name": actor.get("name", ""),
                                         "role": actor.get("role", ""), "at": now_iso()}
            data["rev"] = int(data.get("rev", 1)) + 1
            data["updated_at"] = now_iso()
            _atomic_write(self.locks_path, _dump(data))
            self._changed("locks.json")
            return data["locks"][article_id]

    def unlock_article(self, article_id: str, actor: dict) -> None:
        """잠금 해제 — 잠근 본인 또는 관리자만. 없는 잠금은 조용히 통과."""
        with self.lock:
            data = self._load_locks()
            entry = data["locks"].get(article_id)
            if not entry:
                return
            if actor.get("role") != "admin" and entry.get("user_id") != actor.get("id"):
                raise PermissionDenied("다른 사람이 잡은 편집 잠금은 데스크만 해제할 수 있습니다.")
            data["locks"].pop(article_id, None)
            data["rev"] = int(data.get("rev", 1)) + 1
            data["updated_at"] = now_iso()
            _atomic_write(self.locks_path, _dump(data))
            self._changed("locks.json")

    def _lock_for(self, article_id: str, actor: dict | None = None) -> dict | None:
        info = self.lock_info(article_id)
        if not info:
            return None
        out = {k: info.get(k) for k in ("user_id", "name", "at")}
        out["mine"] = bool(actor and info.get("user_id") == actor.get("id"))
        return out

    def get_article_public(self, article_id: str, actor: dict | None = None) -> dict:
        doc = self.get_article(article_id)
        return {**doc, "lock": self._lock_for(article_id, actor)}

    def list_articles(self, q: str = "", author: str = "", date: str = "", type_: str = "",
                      status: str = "", limit: int = 300, actor: dict | None = None) -> list[dict]:
        q = (q or "").strip().lower()
        author = (author or "").strip()
        date = (date or "").strip()
        type_ = (type_ or "").strip()
        status = (status or "").strip()
        items = []
        locks = {aid: self._fresh_lock(e) for aid, e in self._load_locks()["locks"].items()}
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
            summary = self._article_summary(doc, actor)
            lock = locks.get(doc["id"])
            if lock:
                summary["lock"] = {"user_id": lock.get("user_id"), "name": lock.get("name"),
                                   "at": lock.get("at"),
                                   "mine": bool(actor and lock.get("user_id") == actor.get("id"))}
            items.append(summary)
        items.sort(key=lambda d: d.get("updated_at") or "", reverse=True)
        return items[:limit]

    @staticmethod
    def _article_summary(doc: dict, actor: dict | None = None) -> dict:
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
            "embargo_at": doc.get("embargo_at", ""),
            "subtitle_count": len(doc.get("subtitles") or []),
            "plan_ref": doc.get("plan_ref", ""),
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
        subtitles = _clean_subtitles(payload.get("subtitles", payload.get("subtitle_text")))
        embargo = _clean_embargo(payload.get("embargo_at", payload.get("embargo")))
        memo = str(payload.get("memo") or "").strip()[:500]
        return {
            "title": title, "type": type_, "anchor": anchor, "body": body,
            "keywords": keywords, "air_date": air_date, "clip_id": clip_id,
            "breaking": bool(payload.get("breaking")),
            "duration_sec": duration, "duration_manual": bool(manual),
            "subtitles": subtitles, "embargo_at": embargo, "memo": memo,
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
                "plan_ref": str(payload.get("plan_ref") or "")[:40],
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
            lock = self.lock_info(article_id)
            if lock and lock.get("user_id") != actor.get("id"):
                raise Conflict(f"🔒 {lock.get('name')} 편집 중입니다. 잠금이 풀린 뒤 다시 시도하세요.",
                               code="locked_by_other")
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
        self._drop_lock(article_id)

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
        self._drop_lock(article_id)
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
        self._drop_lock(article_id)
        return doc

    def _drop_lock(self, article_id: str) -> None:
        """송고·승인·삭제처럼 편집이 끝나면 잠금을 거둔다(실패해도 본 작업을 막지 않음)."""
        try:
            data = self._load_locks()
            if article_id in data["locks"]:
                data["locks"].pop(article_id, None)
                data["rev"] = int(data.get("rev", 1)) + 1
                data["updated_at"] = now_iso()
                _atomic_write(self.locks_path, _dump(data))
                self._changed("locks.json")
        except Exception:
            pass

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
                    # 방송 시각 — 시작 HHmm(예: 0820) 또는 시작-끝 HHmmHHmm(예: 17101730).
                    # 큐시트 인쇄 머리말의 '방송일: … 17:10-17:30' 에 쓰인다.
                    digits = "".join(ch for ch in str(patch["air_time"] or "") if ch.isdigit())
                    if digits and len(digits) not in (4, 8):
                        raise ValidationError("방송 시각은 HHmm 4자리(예: 0820) 또는 시작-끝 8자리(예: 17101730)로 입력하세요.")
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
                "finalized": bool(doc.get("finalized")),
                "subtitle_count": doc.get("subtitle_count", 0),
                "target_sec": doc.get("target_sec", 0), "updated_at": doc.get("updated_at"),
                "staff": doc.get("staff") or normalize_staff(doc),
            })
        out.sort(key=lambda d: (d["date"], d.get("news_id", "")), reverse=True)
        return out[:limit]

    def _normalize_cue(self, doc: dict) -> dict:
        items = []
        total = 0
        used = 0
        for idx, it in enumerate(doc.get("items") or []):
            it = dict(it)
            it["id"] = it.get("id") or "it_" + secrets.token_hex(4)
            it["order"] = idx + 1
            it["status"] = it.get("status") if it.get("status") in ITEM_STATUS else "대기"
            it["type"] = it.get("type") or ""
            it["article_id"] = str(it.get("article_id") or "")
            it["custom"] = not it["article_id"]
            had_read = "read" in it and it.get("read") in READ_OPTIONS
            had_audio = "audio" in it and it.get("audio") in AUDIO_OPTIONS
            # VIDEO/AUDIO/P/S — 저장된 값이 없는 옛 큐시트에는 종류에 맞는 기본값을 채운다
            marks = default_marks(it.get("type", ""), it["custom"],
                                  it.get("read") if had_read else None,
                                  it.get("audio") if had_audio else None)
            it["read"] = marks["read"]
            it["read_label"] = READ_LABELS[it["read"]]
            it["read_short"] = READ_SHORT[it["read"]]
            it["badge"] = "–" if it["custom"] else badge_for_type(it.get("type", ""))
            it["audio"] = marks["audio"]
            it["audio_text"] = audio_text(it["audio"])
            it["video_anchor"] = READ_ANCHOR.get(it["read"], "")
            it["video_vcr"] = bool(video_text(it["read"]))
            raw_prompter = it.get("prompter")
            it["prompter"] = marks["prompter"] if raw_prompter is None else bool(raw_prompter)
            it["slate"] = str(it.get("slate") or "").strip()[:SLATE_MAX]
            it["breaking"] = bool(it.get("breaking"))
            it["subtitles"] = _clean_subtitles(it.get("subtitles")) if not it["custom"] else []
            it["subtitle_count"] = len(it["subtitles"])
            it["embargo_at"] = str(it.get("embargo_at") or "")
            it["clip_id"] = str(it.get("clip_id") or "")
            it["note"] = str(it.get("note") or "")[:300]
            try:
                it["duration_sec"] = int(it.get("duration_sec") or 0)
            except (TypeError, ValueError):
                it["duration_sec"] = 0
            it["duration_text"] = mmss(it["duration_sec"])
            it["start_offset"] = total
            it["start_text"] = mmss(total)
            total += it["duration_sec"]
            if it["status"] != "SKIP":
                used += it["duration_sec"]
            items.append(it)
        doc["items"] = items
        doc["total_duration_sec"] = total
        doc["total_duration_text"] = mmss(total)
        doc["used_duration_sec"] = used
        doc["used_duration_text"] = mmss(used)
        doc["article_count"] = sum(1 for it in items if not it["custom"])
        doc["custom_count"] = sum(1 for it in items if it["custom"])
        doc["subtitle_count"] = sum(it["subtitle_count"] for it in items)
        doc["finalized"] = bool(doc.get("finalized"))
        doc["finalized_at"] = str(doc.get("finalized_at") or "")
        doc["finalized_by"] = str(doc.get("finalized_by") or "")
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
            "subtitles": _clean_subtitles(art.get("subtitles")),
            "embargo_at": str(art.get("embargo_at") or ""),
            **self._marks_from(base),
        }

    @staticmethod
    def _marks_from(base: dict) -> dict:
        """VIDEO/AUDIO/P/S — 사용자가 고른 값만 내용에 넣는다(나머지는 normalize 가 기본값으로 채운다)."""
        out = {}
        if base.get("read") in READ_OPTIONS:
            out["read"] = base["read"]
        if base.get("audio") in AUDIO_OPTIONS:
            out["audio"] = base["audio"]
        if base.get("prompter") is not None:
            out["prompter"] = bool(base["prompter"])
        if base.get("slate"):
            out["slate"] = str(base["slate"])[:SLATE_MAX]
        return out

    def _cue_custom_item(self, raw: dict, base: dict | None = None) -> dict:
        """비기사 아이템(타이틀·CM·단신·기타) — 기사 없이 제목·길이만으로 편성한다."""
        base = base or {}
        type_ = str(raw.get("type") or base.get("type") or "타이틀").strip()
        if type_ not in CUSTOM_ITEM_TYPES:
            type_ = "기타"
        title = str(raw.get("title") or base.get("title") or "").strip()[:120]
        if not title:
            raise ValidationError("비기사 항목은 제목을 입력해 주세요.")
        try:
            duration = max(0, int(raw.get("duration_sec") if raw.get("duration_sec") not in (None, "")
                                else base.get("duration_sec") or 0))
        except (TypeError, ValueError):
            duration = 0
        return {
            "id": base.get("id") or "it_" + secrets.token_hex(4),
            "article_id": "", "title": title, "type": type_, "badge": "–",
            "author": str(raw.get("author") or base.get("author") or "")[:40],
            "duration_sec": duration,
            "status": (raw.get("status") if raw.get("status") in ITEM_STATUS else base.get("status")) or "대기",
            "breaking": bool(raw.get("breaking", base.get("breaking"))),
            "clip_id": str(raw.get("clip_id") or base.get("clip_id") or "")[:80],
            "note": str(raw.get("note") or base.get("note") or "")[:300],
            "subtitles": [], "embargo_at": "",
            **self._marks_from({**base, **({"read": raw["read"]} if raw.get("read") in READ_OPTIONS else {}),
                                **({"audio": raw["audio"]} if raw.get("audio") in AUDIO_OPTIONS else {}),
                                **({"prompter": raw["prompter"]} if "prompter" in raw else {}),
                                **({"slate": raw["slate"]} if "slate" in raw else {})}),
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
                        # 기사가 없는 항목 — 비기사 아이템(타이틀·CM·단신)일 때만 편성한다
                        if not article_id:
                            if not str(raw.get("title") or "").strip():
                                raise ValidationError("비기사 항목은 제목을 입력해 주세요.")
                            base = old_by_id.get(raw.get("id")) or {}
                            merged = dict(base)
                            for k in ("title", "type", "duration_sec", "status", "note",
                                      "breaking", "author", "clip_id", "read", "audio",
                                      "prompter", "slate"):
                                if k in raw:
                                    merged[k] = raw[k]
                            items.append(self._cue_custom_item(merged, base))
                        continue  # 이미 지워진 기사는 조용히 제외
                    base = old_by_id.get(raw.get("id")) or old_by_article.get(article_id) or {}
                    merged = dict(base)
                    for k in ("status", "note", "breaking", "read", "audio", "prompter", "slate"):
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

    def set_item_read(self, date: str, news_id: str | None, item_id: str, read: str, actor: dict) -> dict:
        """행별 VIDEO 칸 — 남자·여자 앵커, 투샷, 완제품(VCR), 앵커+VCR, 없음."""
        if read not in READ_OPTIONS:
            raise ValidationError("VIDEO 아이콘은 " + "/".join(k or "없음" for k in READ_OPTIONS) + " 중 하나입니다.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["read"] = read
                    found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor)

    def set_item_marks(self, date: str, news_id: str | None, item_id: str, patch: dict, actor: dict) -> dict:
        """행별 VIDEO(read)·AUDIO(audio)·P(prompter)·S(slate) 표시를 한 번에 고친다."""
        if not isinstance(patch, dict):
            raise ValidationError("표시 값은 객체여야 합니다.")
        read = patch.get("read")
        audio = patch.get("audio")
        if read is not None and read not in READ_OPTIONS:
            raise ValidationError("VIDEO 아이콘은 " + "/".join(k or "없음" for k in READ_OPTIONS) + " 중 하나입니다.")
        if audio is not None and audio not in AUDIO_OPTIONS:
            raise ValidationError("AUDIO 표시는 " + "/".join(k or "없음" for k in AUDIO_OPTIONS) + " 중 하나입니다.")
        if not any(k in patch for k in ("read", "audio", "prompter", "slate")):
            raise ValidationError("바꿀 표시(read·audio·prompter·slate)가 없습니다.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            for it in doc["items"]:
                if it["id"] != item_id:
                    continue
                if read is not None:
                    it["read"] = read
                if audio is not None:
                    it["audio"] = audio
                if "prompter" in patch:
                    it["prompter"] = bool(patch.get("prompter"))
                if "slate" in patch:
                    it["slate"] = str(patch.get("slate") or "").strip()[:SLATE_MAX]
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

    def complete_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        """방송 완료 확정 — 구형 큐시트의 CUM_DELFLAG=5 에 해당한다(편성은 그대로 둔다)."""
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_admin(actor)
            if not doc["items"]:
                raise ValidationError("기사가 없는 빈 큐시트는 방송 완료로 확정할 수 없습니다.")
            doc["finalized"] = True
            doc["finalized_at"] = now_iso()
            doc["finalized_by"] = actor.get("name", "")
            return self._write_cue(doc, actor)

    def cancel_complete_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_admin(actor)
            doc["finalized"] = False
            doc["finalized_at"] = ""
            doc["finalized_by"] = ""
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
            if doc.get("finalized"):
                raise Locked("방송 완료로 확정된 큐시트는 삭제할 수 없습니다. 먼저 [확정 취소]하세요.")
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
                "badge": "–" if it.get("custom") else badge_for_type(art.get("type") or it.get("type", "")),
                "author": art.get("author") or it.get("author", ""),
                "duration_sec": it["duration_sec"], "duration_text": mmss(it["duration_sec"]),
                "start_offset": offset, "start_text": mmss(offset), "status": it["status"],
                "breaking": bool(it.get("breaking")),
                "clip_id": art.get("clip_id") or it.get("clip_id", ""),
                "note": it.get("note", ""),
                "custom": bool(it.get("custom")),
                "read": it.get("read", ""), "read_label": it.get("read_label", ""),
                "read_short": it.get("read_short", ""),
                "audio": it.get("audio", ""), "audio_text": it.get("audio_text", ""),
                "video_anchor": it.get("video_anchor", ""), "video_vcr": bool(it.get("video_vcr")),
                "prompter": bool(it.get("prompter")), "slate": it.get("slate", ""),
                "subtitles": it.get("subtitles") or [],
                "embargo_at": it.get("embargo_at", ""),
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
            "used_duration_sec": cue.get("used_duration_sec", offset),
            "used_duration_text": cue.get("used_duration_text", mmss(offset)),
            "article_count": cue.get("article_count", 0),
            "custom_count": cue.get("custom_count", 0),
            "subtitle_count": cue.get("subtitle_count", 0),
            "finalized": bool(cue.get("finalized")),
            "finalized_at": cue.get("finalized_at", ""),
            "finalized_by": cue.get("finalized_by", ""),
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
            "finalized": script.get("finalized", False),
            "finalized_at": script.get("finalized_at", ""),
            "finalized_by": script.get("finalized_by", ""),
            "total_duration_sec": script["total_duration_sec"],
            "used_duration_sec": script["used_duration_sec"],
            "article_count": script["article_count"],
            "custom_count": script["custom_count"],
            "subtitle_count": script["subtitle_count"],
            "sony_body": bool(self._settings.get("sony_body", True)),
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

    # ------------------------------------------------------------ 기획 보드·취재 배차
    def _plan_path(self, date: str) -> str:
        return os.path.join(self.planning_dir, f"pla_{parse_date(date)}.json")

    def _blank_plan(self, date: str) -> dict:
        return {"date": date, "issues": [], "dispatch": [], "note": "",
                "created_at": now_iso(), "updated_at": now_iso(), "updated_by": "", "rev": 1}

    def _normalize_plan(self, doc: dict) -> dict:
        doc["date"] = parse_date(str(doc.get("date") or ""))
        doc["id"] = doc["date"]   # 동기화(nd_plans)에서 날짜가 행 ID
        issues = []
        for idx, it in enumerate(doc.get("issues") or []):
            if not isinstance(it, dict):
                continue
            issues.append({
                "id": str(it.get("id") or "is_" + secrets.token_hex(4)),
                "order": idx + 1,
                "title": str(it.get("title") or "")[:160],
                "note": str(it.get("note") or "")[:600],
                "reporter": str(it.get("reporter") or "")[:40],
                "priority": it.get("priority") if it.get("priority") in PLAN_PRIORITY else "보통",
                "status": it.get("status") if it.get("status") in PLAN_STATUS else "아이디어",
                "article_id": str(it.get("article_id") or ""),
                "author_id": str(it.get("author_id") or ""),
                "created_at": it.get("created_at") or now_iso(),
                "updated_at": it.get("updated_at") or it.get("created_at") or now_iso(),
            })
        dispatch = []
        for idx, it in enumerate(doc.get("dispatch") or []):
            if not isinstance(it, dict):
                continue
            dispatch.append({
                "id": str(it.get("id") or "dp_" + secrets.token_hex(4)),
                "order": idx + 1,
                "time": str(it.get("time") or "")[:5],
                "reporter": str(it.get("reporter") or "")[:40],
                "vehicle": str(it.get("vehicle") or "")[:40],
                "destination": str(it.get("destination") or "")[:120],
                "purpose": str(it.get("purpose") or "")[:200],
                "status": it.get("status") if it.get("status") in DISPATCH_STATUS else "예정",
                "note": str(it.get("note") or "")[:200],
            })
        dispatch.sort(key=lambda d: (d["time"] or "99:99", d["order"]))
        doc["issues"] = issues
        doc["dispatch"] = dispatch
        doc["note"] = str(doc.get("note") or "")[:600]
        doc["issue_count"] = len(issues)
        doc["dispatch_count"] = len(dispatch)
        doc["planned_count"] = sum(1 for it in issues if it["article_id"])
        return doc

    def get_plan(self, date: str, create: bool = True) -> dict:
        date = parse_date(date)
        doc = _read_json(self._plan_path(date), None)
        if isinstance(doc, dict):
            return self._normalize_plan(doc)
        if not create:
            raise NotFound("해당 날짜의 기획 보드가 없습니다.")
        return self._normalize_plan(self._blank_plan(date))

    def _write_plan(self, doc: dict, actor: dict) -> dict:
        doc["updated_at"] = now_iso()
        doc["updated_by"] = actor.get("name", "")
        doc["rev"] = int(doc.get("rev", 1)) + 1
        doc = self._normalize_plan(doc)
        _atomic_write(self._plan_path(doc["date"]), _dump(doc))
        self._changed(f"planning/pla_{doc['date']}.json")
        return doc

    def add_issue(self, date: str, payload: dict, actor: dict) -> dict:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValidationError("기획 아이템 제목을 입력해 주세요.")
        with self.lock:
            doc = self.get_plan(date, create=True)
            issue = {
                "id": "is_" + secrets.token_hex(4), "title": title[:160],
                "note": str(payload.get("note") or ""),
                "reporter": str(payload.get("reporter") or actor.get("name", ""))[:40],
                "priority": payload.get("priority") or "보통",
                "status": payload.get("status") if payload.get("status") in PLAN_STATUS else "아이디어",
                "article_id": "", "author_id": actor.get("id", ""),
                "created_at": now_iso(), "updated_at": now_iso(),
            }
            doc["issues"].append(issue)
            return self._write_plan(doc, actor)

    def update_issue(self, date: str, issue_id: str, patch: dict, actor: dict) -> dict:
        with self.lock:
            doc = self.get_plan(date, create=True)
            for it in doc["issues"]:
                if it["id"] != issue_id:
                    continue
                if actor.get("role") != "admin" and it.get("author_id") != actor.get("id"):
                    raise PermissionDenied("본인이 올린 기획 아이템만 고칠 수 있습니다.")
                for key, limit in (("title", 160), ("note", 600), ("reporter", 40)):
                    if key in patch:
                        it[key] = str(patch.get(key) or "")[:limit]
                if patch.get("priority") in PLAN_PRIORITY:
                    it["priority"] = patch["priority"]
                if patch.get("status") in PLAN_STATUS:
                    it["status"] = patch["status"]
                if not it["title"].strip():
                    raise ValidationError("기획 아이템 제목을 비울 수 없습니다.")
                it["updated_at"] = now_iso()
                return self._write_plan(doc, actor)
            raise NotFound("기획 아이템을 찾을 수 없습니다.")

    def delete_issue(self, date: str, issue_id: str, actor: dict) -> dict:
        with self.lock:
            doc = self.get_plan(date, create=True)
            target = next((it for it in doc["issues"] if it["id"] == issue_id), None)
            if not target:
                raise NotFound("기획 아이템을 찾을 수 없습니다.")
            if actor.get("role") != "admin" and target.get("author_id") != actor.get("id"):
                raise PermissionDenied("본인이 올린 기획 아이템만 지울 수 있습니다.")
            doc["issues"] = [it for it in doc["issues"] if it["id"] != issue_id]
            return self._write_plan(doc, actor)

    def issue_to_article(self, date: str, issue_id: str, actor: dict) -> dict:
        """기획 카드 → 기사 원클릭 전환. 같은 카드에서 두 번 만들지 않는다."""
        with self.lock:
            doc = self.get_plan(date, create=True)
            issue = next((it for it in doc["issues"] if it["id"] == issue_id), None)
            if not issue:
                raise NotFound("기획 아이템을 찾을 수 없습니다.")
            if issue.get("article_id"):
                existing = self.find_article_or_none(issue["article_id"])
                if existing:
                    raise Conflict("이미 기사로 전환한 아이템입니다.", code="already_converted")
            article = self.create_article({
                "title": issue["title"], "type": "리포트", "air_date": doc["date"],
                "keywords": ["기획"], "memo": issue.get("note") or "",
                "anchor": "", "body": "",
            }, actor)
            issue["article_id"] = article["id"]
            issue["status"] = "기사화"
            issue["updated_at"] = now_iso()
            self._write_plan(doc, actor)
            return {"article": article, "plan": self.get_plan(date, create=False)}

    def add_dispatch(self, date: str, payload: dict, actor: dict) -> dict:
        self._require_admin(actor)
        with self.lock:
            doc = self.get_plan(date, create=True)
            doc["dispatch"].append({
                "id": "dp_" + secrets.token_hex(4),
                "time": str(payload.get("time") or ""),
                "reporter": str(payload.get("reporter") or ""),
                "vehicle": str(payload.get("vehicle") or ""),
                "destination": str(payload.get("destination") or ""),
                "purpose": str(payload.get("purpose") or ""),
                "status": payload.get("status") or "예정",
                "note": str(payload.get("note") or ""),
            })
            return self._write_plan(doc, actor)

    def update_dispatch(self, date: str, dispatch_id: str, patch: dict, actor: dict) -> dict:
        self._require_admin(actor)
        with self.lock:
            doc = self.get_plan(date, create=True)
            for it in doc["dispatch"]:
                if it["id"] != dispatch_id:
                    continue
                for key, limit in (("time", 5), ("reporter", 40), ("vehicle", 40),
                                   ("destination", 120), ("purpose", 200), ("note", 200)):
                    if key in patch:
                        it[key] = str(patch.get(key) or "")[:limit]
                if patch.get("status") in DISPATCH_STATUS:
                    it["status"] = patch["status"]
                return self._write_plan(doc, actor)
            raise NotFound("배차 항목을 찾을 수 없습니다.")

    def delete_dispatch(self, date: str, dispatch_id: str, actor: dict) -> dict:
        self._require_admin(actor)
        with self.lock:
            doc = self.get_plan(date, create=True)
            before = len(doc["dispatch"])
            doc["dispatch"] = [it for it in doc["dispatch"] if it["id"] != dispatch_id]
            if len(doc["dispatch"]) == before:
                raise NotFound("배차 항목을 찾을 수 없습니다.")
            return self._write_plan(doc, actor)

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
        keys = ["users.json", "deleted.json", "branding.json", "programs.json", "locks.json"]
        for folder, prefix in ((self.articles_dir, "articles/art_"),
                               (self.cuesheets_dir, "cuesheets/cue_"),
                               (self.notices_dir, "notices/notice_"),
                               (self.planning_dir, "planning/pla_")):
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
            "plans": len([n for n in os.listdir(self.planning_dir) if n.endswith(".json")]) if os.path.isdir(self.planning_dir) else 0,
            "users": len(self.list_users(include_admin=True)),
        }
