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

import base64
import hashlib
import json
import math
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

import auth
import demo_articles
import demo_samples
import evcr_bridge
import exporters
import icons
import youtube_replay

KST = timezone(timedelta(hours=9))

ARTICLE_TYPES = ["리포트", "단신", "대담", "스팟", "인터뷰", "영상", "기타",
                 "스트레이트", "전화", "중계", "자막"]
TYPE_BADGE = {"리포트": "R", "단신": "S", "대담": "T", "스팟": "SB", "인터뷰": "I", "영상": "V", "기타": "–",
              "스트레이트": "S", "전화": "TEL", "중계": "LIVE", "자막": "CG"}
# v2.0.2 — 큐시트 행의 형식(구분) · MIC 자동 기본값.
# 기존 ARTICLE_TYPES·UBC 코드(S/R/T/I)와 호환되는 값만 쓴다.
CUE_FORMATS = ["", "리포트", "단신", "스트레이트", "앵커리드", "전화", "중계", "자막",
               "대담", "인터뷰", "스팟", "영상"]
FORMAT_BY_TYPE = {"리포트": "리포트", "단신": "단신", "스트레이트": "스트레이트", "대담": "대담",
                  "인터뷰": "인터뷰", "스팟": "스팟", "영상": "영상", "전화": "전화",
                  "중계": "중계", "자막": "자막"}
FORMAT_TYPE = {"리포트": "리포트", "단신": "단신", "스트레이트": "스트레이트", "앵커리드": "단신",
               "대담": "대담", "인터뷰": "인터뷰", "스팟": "스팟", "영상": "영상",
               "전화": "전화", "중계": "중계", "자막": "자막"}
FORMAT_AUDIO = {"리포트": "a_vcr_r", "단신": "a_s", "스트레이트": "a_s", "앵커리드": "a",
                "대담": "a_t", "인터뷰": "a_i", "스팟": "a_sb", "영상": "a_vcr",
                "전화": "a", "중계": "a_vcr", "자막": "a_s"}
FORMAT_ICON = {"전화": "tel", "중계": "live", "자막": "cg"}
# 앵커 멘트/오프닝·클로징·단신·스트레이트는 마이크 유지(ON), 리포트·타이틀·광고·순수 VCR 은 OFF
MIC_ON_FORMATS = ("단신", "스트레이트", "앵커리드")
MIC_OFF_TYPES = ("전타이틀", "후타이틀", "타이틀", "광고", "CM", "브레이크", "오늘의 영상")
PLACEHOLDER_NOTE = "더블클릭해서 기사 선택"

# 기사 상태 흐름: 작성중 → 데스킹 요청 → 승인 완료/반려
ARTICLE_STATUS = {"draft": "작성중", "submitted": "데스킹 요청", "approved": "승인 완료", "rejected": "반려"}
# ── v2.0 역할·세부 권한(RBAC) ─────────────────────────────────────────────
# 관리자, 데스크, 기자, 앵커/PD, 편집/송출, 보기 전용
ROLES = {
    "admin": {"label": "관리자", "desc": "전체 관리 · 계정/설정 · 기사 승인 · 큐시트 편성/확정 · 송출"},
    "desk": {"label": "데스크", "desc": "기사 승인 · 큐시트 편성/확정 · 송출 · 공지 관리"},
    "reporter": {"label": "기자", "desc": "기사 작성·송고 · 본인 글 수정/삭제 · 공지"},
    "editor": {"label": "편집/송출", "desc": "큐시트 열람 · 송출 내보내기 · LiveCG/UBC 송출"},
    "cg": {"label": "CG 담당", "desc": "CG 작업 의뢰 처리 · 작업 시작/완료 · 큐시트·기사 열람 (전용 CG 홈)"},
    "anchor": {"label": "아나운서", "desc": "큐시트 보기 · 프롬프터 · 태블릿 뷰어 (읽기 전용)"},
    "viewer": {"label": "보기 전용", "desc": "기사·큐시트 읽기 전용"},
}
# v2.0.2 — 관리자가 사람마다 켜고 끌 수 있는 개별 권한 목록(설정 → 사용자 관리 체크박스)
PERMISSION_CATALOG = [
    {"key": "cues.view", "label": "큐시트 보기"},
    {"key": "prompter.open", "label": "프롬프터"},
    {"key": "viewer.open", "label": "태블릿 뷰어"},
    {"key": "viewer", "label": "뷰어 진행 체크·메모"},
    {"key": "articles.view", "label": "기사 보기"},
    {"key": "article.create", "label": "기사 작성"},
    {"key": "article.edit_all", "label": "기사 수정(전체)"},
    {"key": "article.review", "label": "기사 승인·반려"},
    {"key": "cue.edit", "label": "큐시트 편집"},
    {"key": "cue.confirm", "label": "큐시트 확정·잠금"},
    {"key": "cue.complete", "label": "방송 완료 확정"},
    {"key": "export", "label": "내보내기·송출"},
    {"key": "planning.view", "label": "기획 보기"},
    {"key": "planning.own", "label": "기획 편집"},
    {"key": "inbox.view", "label": "수신함 보기"},
    {"key": "inbox.add", "label": "수신함 추가"},
    {"key": "notice.own", "label": "공지 작성"},
    {"key": "settings.view", "label": "설정"},
    {"key": "cg.view", "label": "CG 의뢰 보기"},
    {"key": "cg.create", "label": "CG 의뢰 작성"},
    {"key": "cg.work", "label": "CG 작업 처리(담당)"},
    {"key": "cg.manage", "label": "CG 의뢰 관리"},
]
ROLE_PERMS = {
    "admin": {"*"},
    "desk": {"articles.view", "article.create", "article.edit_all", "article.review", "article.force_unlock",
             "cues.view", "prompter.open", "viewer.open", "cue.edit", "cue.confirm", "cue.complete",
             "cue.snapshot", "export", "hooks", "ubc", "planning.view", "planning.edit_all",
             "inbox.view", "inbox.add", "inbox.manage", "templates.manage", "notice.any", "notice.own",
             "viewer", "cg.view", "cg.create", "cg.work", "cg.manage"},
    "reporter": {"articles.view", "article.create", "cues.view", "prompter.open", "viewer.open",
                 "planning.view", "planning.own", "inbox.view", "inbox.add", "notice.own", "viewer",
                 "cg.view", "cg.create"},
    "editor": {"articles.view", "cues.view", "prompter.open", "viewer.open", "export", "hooks",
               "ubc", "ubc.export", "viewer", "cg.view", "cg.work"},
    "cg": {"cg.view", "cg.create", "cg.work", "articles.view", "cues.view", "prompter.open", "viewer.open"},
    "anchor": {"cues.view", "prompter.open", "viewer.open", "viewer"},
    "viewer": {"articles.view", "cues.view", "prompter.open", "viewer.open", "cg.view"},
}


def effective_perms(actor: dict | None) -> set[str]:
    """역할 기본 권한 + 사용자별 개별 권한(perms 목록이 있으면 그것으로 덮어쓴다)."""
    actor = actor or {}
    role = actor.get("role") or ""
    if role == "admin":
        return {"*"}
    custom = actor.get("perms")
    if isinstance(custom, (list, tuple, set)):
        return {str(p) for p in custom if p}
    return set(ROLE_PERMS.get(role, set()))


def has_perm(actor: dict | None, perm: str) -> bool:
    perms = effective_perms(actor)
    return "*" in perms or perm in perms


# 큐시트 항목 상태
ITEM_STATUS = ["대기", "준비", "ON AIR", "완료", "SKIP"]
# v2.0 행 종류 — FLOAT(보류·건너뛰기: 소요·XML 제외) · BREAK(광고/브레이크 블록)
ITEM_ROW_KINDS = ["", "float", "break"]
ROW_KIND_LABELS = {"": "일반", "float": "FLOAT(보류)", "break": "BREAK(브레이크)"}
# 비기사 아이템(타이틀·CM·단신 등) 구분
CUSTOM_ITEM_TYPES = ["전타이틀", "후타이틀", "광고", "CM", "오늘의 영상", "주요 단신",
                     "단신", "타이틀", "브레이크", "기타",
                     "로고", "오프닝 타이틀", "엔딩 타이틀", "예고", "날씨", "시보"]
# 원클릭 추가 프리셋 — 이름, 기본 길이(초), 아이콘 키
CUSTOM_PRESETS = [
    {"type": "로고", "label": "로고·ID (LOGO)", "duration_sec": 5, "icon": "logo"},
    {"type": "광고", "label": "광고(CM) 15초", "duration_sec": 15, "icon": "ad"},
    {"type": "광고", "label": "광고(CM) 30초", "duration_sec": 30, "icon": "ad"},
    {"type": "오프닝 타이틀", "label": "오프닝 타이틀", "duration_sec": 5, "icon": "title-in"},
    {"type": "엔딩 타이틀", "label": "엔딩 타이틀", "duration_sec": 5, "icon": "title-out"},
    {"type": "예고", "label": "예고·브릿지(SB)", "duration_sec": 10, "icon": "vod"},
    {"type": "오늘의 영상", "label": "오늘의 영상", "duration_sec": 30, "icon": "video-today"},
    {"type": "주요 단신", "label": "주요 단신", "duration_sec": 30, "icon": "brief"},
    {"type": "날씨", "label": "날씨·기상", "duration_sec": 15, "icon": "weather"},
    {"type": "시보", "label": "시각·시보", "duration_sec": 5, "icon": "clock"},
    {"type": "전타이틀", "label": "전타이틀", "duration_sec": 5, "icon": "title-in"},
    {"type": "후타이틀", "label": "후타이틀", "duration_sec": 5, "icon": "title-out"},
    {"type": "브레이크", "label": "브레이크(BREAK)", "duration_sec": 60, "icon": "break", "break": True},
    {"type": "기타", "label": "보류(FLOAT)", "duration_sec": 0, "icon": "float", "float": True},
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
                 "스팟": "a_sb", "영상": "a_vcr", "기타": "a",
                 "스트레이트": "a_s", "전화": "a", "중계": "a_vcr", "자막": "a_s"}
# 타이틀·광고처럼 영상만 나가는 비기사 항목은 VIDEO·AUDIO 모두 'VCR 完'
VCR_ITEM_TYPES = ("전타이틀", "후타이틀", "타이틀", "광고", "CM", "오늘의 영상", "브레이크",
                  "로고", "오프닝 타이틀", "엔딩 타이틀", "예고")
SLATE_MAX = 6          # S 칸(서브·슬레이트 번호) 글자 수
# 기사 편집 잠금 유지 시간(초) — 화면이 60초마다 다시 잡는다
LOCK_TTL_SEC = 180
# 기획 보드 상태
# ── v2.1 기사 사진 첨부 · CG실 작업 의뢰 · 알림 ──────────────────────────────
# 사진 첨부: 확장자·MIME 화이트리스트 + 매직바이트(실제 이미지 형식) 확인.
#   파일 이름은 서버가 만든 안전한 ID(att_<hex>)로만 저장한다(원래 이름은 표시용 메타데이터).
ATTACHMENT_MIME_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
ATTACHMENT_EXT_MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                       "webp": "image/webp", "gif": "image/gif"}
ATTACHMENT_MAX_BYTES = 15 * 1024 * 1024      # 사진 한 장 최대 15MB
ATTACHMENT_MAX_PER_ARTICLE = 20               # 기사당 최대 20장
ATTACHMENT_MAX_PER_CG = 20                    # CG 의뢰당 최대 20장(참고 첨부)
ATTACHMENT_CAPTION_MAX = 300
ATTACHMENT_ID_RE = re.compile(r"^att_[a-f0-9]{8,32}$")
# CG실 작업 의뢰
CG_TYPES = ["자막", "그래픽", "도표", "인포그래픽", "사진 보정", "기타"]
# v2.2 — CG 의뢰 절차: 요청 → 작업중 → 완료 → 확인
# 기존 저장본의 옛 상태 문자열('제작중'·'보류')은 아래 별칭으로 읽어 준다(backward compatibility).
CG_STATUSES = ["요청", "작업중", "완료", "확인"]
CG_LEGACY_STATUS = {"제작중": "작업중", "보류": "요청"}
CG_ID_RE = re.compile(r"^cg_[0-9A-Za-z_\-]{4,64}$")
# v2.2.1 — CG 의뢰 기본 자막 템플릿(하단 자막·씽크·네임·네임+씽크·타이틀·강조·도표·지도·출처·직접 입력)
#   items: [{id, kind, label, type, fields:{필드키:값}}] — 기존 body(요청 내용)와 함께 저장(하위 호환)
CG_ITEM_KINDS = ["subtitle1", "subtitle2", "sync", "name", "name_sync", "title",
                 "keyword", "chart", "map", "source", "custom"]
CG_ITEM_LABELS = {
    "subtitle1": "하단 자막 (1줄)", "subtitle2": "하단 자막 (2줄)", "sync": "씽크 자막",
    "name": "네임 자막", "name_sync": "네임 + 씽크 자막", "title": "타이틀 / 코너명",
    "keyword": "강조 / 핵심 키워드", "chart": "그래픽 / 도표·수치", "map": "지도 / 위치 안내",
    "source": "출처 / 자료화면 표기", "custom": "직접 입력",
}
CG_ITEM_SUBTYPE = {
    "subtitle1": "자막", "subtitle2": "자막", "sync": "자막", "name": "자막", "name_sync": "자막",
    "title": "그래픽", "keyword": "자막", "chart": "도표", "map": "그래픽", "source": "자막", "custom": "기타",
}
CG_ITEM_FIELDS = ("text", "line1", "line2", "name", "who", "title", "sub", "note", "data", "place", "detail")


def clean_cg_items(raw) -> list[dict]:
    """CG 의뢰 기본 템플릿 항목 — 빈 항목은 버리고, 필드 값은 안전하게 다듬는다."""
    out: list[dict] = []
    if not isinstance(raw, list):
        return out
    for it in raw:
        if not isinstance(it, dict):
            continue
        kind = str(it.get("kind") or "custom").strip()
        if kind not in CG_ITEM_KINDS:
            kind = "custom"
        fields_in = it.get("fields") if isinstance(it.get("fields"), dict) else {}
        fields: dict[str, str] = {}
        for k in CG_ITEM_FIELDS:
            v = str(fields_in.get(k) or "").strip()[:1200]
            if v:
                fields[k] = v
        if not fields:
            continue
        label = str(it.get("label") or "").strip()[:60] or CG_ITEM_LABELS.get(kind, "항목")
        typ = str(it.get("type") or "").strip()
        if typ not in CG_TYPES:
            typ = CG_ITEM_SUBTYPE.get(kind, "기타")
        out.append({"id": str(it.get("id") or "") .strip()[:32] or ("cgi_" + secrets.token_hex(4)),
                    "kind": kind, "label": label, "type": typ, "fields": fields})
        if len(out) >= 30:
            break
    return out


def clean_crew_presets(raw) -> list[dict]:
    """제작진 사전 명단 — {id, label, writer, anchor, td, pd} 목록(최대 30개)."""
    out: list[dict] = []
    seen: set[str] = set()
    if not isinstance(raw, list):
        return out
    for it in raw:
        if not isinstance(it, dict):
            continue
        rec = {"id": str(it.get("id") or "").strip()[:32] or ("crew_" + secrets.token_hex(4))}
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        rec["label"] = str(it.get("label") or it.get("name") or "").strip()[:40] or "제작진"
        for k in STAFF_FIELDS:
            rec[k] = str(it.get(k) or "").strip()[:STAFF_MAX]
        if any(rec[k] for k in STAFF_FIELDS):
            out.append(rec)
        if len(out) >= 30:
            break
    return out


def normalize_cg_status(value) -> str:
    """옛 저장본('제작중'→'작업중', '보류'→'요청')은 새 4단계 절차로 매핑한다."""
    s = str(value or "").strip()
    if s in CG_STATUSES:
        return s
    return CG_LEGACY_STATUS.get(s, "요청")

# 인앱 알림 이벤트
#   article_submitted  기사 송고(승인 요청) → 뉴스 PD·작성자·데스크
#   article_approved   기사 승인 완료        → 작성자·뉴스 PD·데스크
#   cg_requested       CG 의뢰 신규 생성     → CG 담당자·CG실
#   cg_revision_requested  CG 수정 의뢰·수정 메모 → CG 담당자·CG실
#   cg_started         CG 작업 시작          → 요청자·뉴스 PD·데스크
#   cg_completed       CG 작업 완료          → 요청자·뉴스 PD·데스크
#   cg_confirmed       CG 완료 확인          → CG 담당자·CG실
NOTIFICATION_KINDS = {
    "article_submitted": "기사 송고",
    "article_approved": "기사 승인",
    "cg_completed": "CG 작업 완료",
    "cg_requested": "CG 작업 신규 의뢰",
    "cg_revision_requested": "CG 수정 의뢰",
    "cg_started": "CG 작업 시작",
    "cg_confirmed": "CG 확인 완료",
}
PLAN_STATUS = ["아이디어", "취재중", "기사화", "보류"]
PLAN_PRIORITY = ["보통", "중요", "긴급"]
DISPATCH_STATUS = ["예정", "진행", "완료", "취소"]

# 큐시트 제작진 칸(작성자·아나운서·기술감독·뉴스PD) — 큐시트 JSON 의 "staff"
STAFF_FIELDS = ("writer", "anchor", "td", "pd")
STAFF_MAX = 40
CUE_STATUS = {"draft": "작성중", "confirmed": "확정"}
DEFAULT_CPS = 5.5  # 초당 글자 수(한국어 뉴스 아나운서 평균 분당 약 330자)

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
    "sample_seeded_once": False,   # v2.1.3 — 예시 기사 50건 자동 채우기를 한 번이라도 판단했는지(1회성)
    "sample_seeded_at": "",        # v2.1.3 — 자동 채우기 판단 시각
    "main_server": "",      # v2.0.2 메인 서버 IP/주소 (예: 192.168.0.10:8765) — 상단 배지 판정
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
    # ── v2.0 생방송 안전장치 · 확장 슬롯 · 로컬 캐시 설정 ──
    "revision_keep": 20,        # 기사 원고 이력 최근 N판 보관
    "revision_days": 7,         # 이보다 오래된 이력은 정리
    "snapshot_keep_days": 30,   # 비상 스냅샷 보관 일수
    "auto_snapshot": True,      # 방송 시작 N분 전 자동 스냅샷
    "snapshot_min_before": 10,
    "local_cache": {"enabled": True, "interval_sec": 12},   # 전산실 중계서버 SQLite 캐시 (5~300초)
    "hooks": {"livecg_url": "", "livecg_enabled": False, "shorts_url": ""},
    "ubc": {"mode": "mock", "out_dir": "", "sony_dir": "", "sch_dir": "",
            "program_map": {}, "maxnine_names": {}},
    "inbox": {"imap_host": "", "imap_port": 993, "imap_user": "", "imap_enabled": False},
    # v2.1.8 — E-VCR(Play-Recoder) 클립 연동: 서버 주소·조회 타임아웃·캐시 TTL(초)
    # v2.2 — AI 문단·의미 검색: Ollama 로컬 AI 우선 + SQLite FTS5 자동 폴백
    "ai": {"enabled": True, "ollama_url": "http://127.0.0.1:11434", "model": "bge-m3", "timeout_sec": 1.5},
    "evcr": {"server_url": "", "timeout_sec": 3, "cache_sec": 30},
    # v2.2.1 — 큐시트 제작진 사전 명단(작성자·아나운서·TD·뉴스PD)
    "crew_presets": [],
    # v2.2.4 — 유튜브 다시보기 채널 RSS(선택). 비어 있으면 자동 가져오기를 쓰지 않는다.
    "youtube_channel_id": "",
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


def _validate_youtube_url(raw) -> str:
    """v2.2.4 — 유튜브 다시보기 링크 검증(빈 값 허용). 잘못되면 ValidationError."""
    try:
        return youtube_replay.validate_youtube_url(raw)
    except youtube_replay.YouTubeURLError as exc:
        raise ValidationError(str(exc)) from exc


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


def _hm_to_sec(digits: str) -> tuple[int | None, str]:
    """HHmm(4자리) → (자정 기준 초, 'HH:MM:SS')."""
    d = "".join(ch for ch in str(digits or "") if ch.isdigit())
    if len(d) < 4:
        return None, ""
    h, m = int(d[:2]), int(d[2:4])
    if not (0 <= h < 24 and 0 <= m < 60):
        return None, ""
    return h * 3600 + m * 60, f"{h:02d}:{m:02d}:00"


def _hms_to_sec(digits: str) -> tuple[int | None, str]:
    """HHMMSS(6자리) → (자정 기준 초, 'HH:MM:SS')."""
    d = "".join(ch for ch in str(digits or "") if ch.isdigit())
    if len(d) < 4:
        return None, ""
    h, m = int(d[:2]), int(d[2:4])
    s = int(d[4:6]) if len(d) >= 6 else 0
    if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
        return None, ""
    return h * 3600 + m * 60 + s, f"{h:02d}:{m:02d}:{s:02d}"


def compute_back_timing(doc: dict, program: dict | None = None, now: datetime | None = None) -> dict:
    """BACK-TIMING — 목표 종료 시각 기준 오버(+)/언더(−) 초를 상시 계산한다.

    · FLOAT(보류·건너뛰기) 행은 합산에서 뺀다(SKIP 과 같음). BREAK(광고/브레이크) 행은 포함.
    · target_sec 이 없으면 프로그램 방송 시각(8자리)의 시작~종료 차이를 목표로 쓴다.
    """
    now = now or datetime.now(KST)
    program = program or {}
    items = doc.get("items") or []
    used = total = float_sec = break_sec = 0
    float_count = break_count = 0
    on_air_idx = None
    seen_onair = False
    remaining = 0
    for idx, it in enumerate(items):
        dur = int(it.get("duration_sec") or 0)
        total += dur
        is_skip = it.get("status") == "SKIP" or bool(it.get("skipped"))
        is_float = bool(it.get("float"))
        is_break = bool(it.get("break"))
        if is_float:
            float_count += 1
            float_sec += dur
        if is_break:
            break_count += 1
            break_sec += dur
        if not is_skip and not is_float:
            used += dur
        if it.get("status") == "ON AIR" and not seen_onair:
            on_air_idx = idx
            seen_onair = True
        if seen_onair and not is_skip and not is_float:
            remaining += dur
    if on_air_idx is None:
        remaining = sum(int(it.get("duration_sec") or 0) for it in items
                        if it.get("status") not in ("완료", "SKIP") and not it.get("float")
                        and not it.get("skipped"))
    air = "".join(ch for ch in str(program.get("air_time") or doc.get("air_time") or "") if ch.isdigit())
    start_sec, start_text = _hm_to_sec(air[:4]) if len(air) >= 4 else (None, "")
    end_sec, end_text = _hm_to_sec(air[4:8]) if len(air) >= 8 else (None, "")
    prog_end = "".join(ch for ch in str(program.get("end_time") or "") if ch.isdigit())
    if prog_end:
        end_sec, end_text = _hms_to_sec(prog_end)
    try:
        target = max(0, int(doc.get("target_sec") or 0))
    except (TypeError, ValueError):
        target = 0
    if not target and start_sec is not None and end_sec is not None and end_sec > start_sec:
        target = end_sec - start_sec
    if end_sec is None and start_sec is not None and target:
        end_sec = start_sec + target * 60
        end_text = f"{end_sec // 3600:02d}:{(end_sec % 3600) // 60:02d}:{end_sec % 60:02d}"
    diff = (used - target) if target else None
    state = "none"
    if diff is not None:
        state = "normal" if abs(diff) <= 3 else ("over" if diff > 0 else "under")
    diff_text = ((f"+{abs(diff) // 60:02d}:{abs(diff) % 60:02d}" if diff > 0 else
                  (f"-{abs(diff) // 60:02d}:{abs(diff) % 60:02d}" if diff < 0 else "±00:00"))
                 if diff is not None else "")
    live_diff = None
    until_end = None
    target_end_iso = ""
    if end_sec is not None:
        try:
            date_s = str(doc.get("date") or now.strftime("%Y-%m-%d"))[:10]
            y, mo, d = [int(x) for x in date_s.split("-")]
            target_dt = datetime(y, mo, d, tzinfo=KST) + timedelta(seconds=end_sec)
            target_end_iso = target_dt.isoformat(timespec="seconds")
            until_end = int((target_dt - now).total_seconds())
            live_diff = remaining - until_end
        except Exception:
            pass
    progress = min(100, int(round(used / target * 100))) if target else 0
    return {
        "target_sec": target, "target_text": mmss(target),
        "used_sec": used, "used_text": mmss(used), "total_sec": total, "total_text": mmss(total),
        "diff_sec": diff, "diff_text": diff_text, "state": state,
        "start": start_text, "target_end": end_text, "target_end_iso": target_end_iso,
        "float_count": float_count, "float_sec": float_sec, "break_count": break_count, "break_sec": break_sec,
        "on_air_index": on_air_idx, "remaining_sec": remaining, "remaining_text": mmss(remaining),
        "until_end_sec": until_end, "live_diff_sec": live_diff, "progress_pct": progress,
    }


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


def default_mic(it: dict) -> str:
    """v2.0.2 — 행의 형식에 따른 MIC 기본값('on'/'off'). 사용자가 고른 값(mic)이 있으면 그쪽이 우선.

    오프닝·클로징 멘트 · 단신 · 스트레이트 · 앵커리드 → MIC ON(유지)
    리포트 · 전타이틀 · 후타이틀 · 브레이크(광고) · 순수 VCR → MIC OFF
    """
    type_ = str(it.get("type") or "")
    fmt = str(it.get("fmt") or "")
    read = str(it.get("read") or "")
    custom = bool(it.get("custom"))
    title = str(it.get("title") or "")
    if read == "vcr":
        return "off"
    if fmt == "리포트":
        return "off"
    if fmt in MIC_ON_FORMATS:
        return "on"
    if custom:
        if type_ in MIC_OFF_TYPES:
            return "off"
        if any(w in title for w in ("오프닝", "클로징", "멘트")):
            return "on"
        return "off"
    if type_ in ("리포트", "스팟", "영상", "기타", "자막", "전화", "중계"):
        return "off"
    if type_ in ("단신", "스트레이트", "대담", "인터뷰"):
        return "on"
    if read and not read.endswith("_vcr"):
        return "on"
    return "off"


# v2.0.2 — 뉴스별 기본 큐시트 틀(전타이틀 → 오프닝멘트 → 리포트 빈칸 → [날씨·브레이크] → 클로징멘트 → 후타이틀)
CUE_SKELETON_PROGRAMS = {
    "news1": {"match": ("모닝와이드", "모닝"), "target_sec": 3600, "slots": 6,
              "open_sec": 40, "close_sec": 25, "weather_sec": 40, "break_sec": 60},
    "news2": {"match": ("뉴스투데이", "투데이"), "target_sec": 1800, "slots": 5,
              "open_sec": 30, "close_sec": 20, "weather_sec": 30, "break_sec": 45},
    "news3": {"match": ("뉴스라인", "라인"), "target_sec": 1500, "slots": 4,
              "open_sec": 25, "close_sec": 20, "weather_sec": 25, "break_sec": 30},
    "news4": {"match": ("프라임뉴스", "프라임"), "target_sec": 1800, "slots": 6,
              "open_sec": 30, "close_sec": 25, "weather_sec": 30, "break_sec": 60},
}
CUE_SKELETON_GENERIC = {"target_sec": 1800, "slots": 4, "open_sec": 25, "close_sec": 20,
                        "weather_sec": 25, "break_sec": 30}


def skeleton_profile(news_id: str | None = None, name: str | None = None) -> tuple[str, dict]:
    """news_id 또는 프로그램 이름으로 기본 틀 프로파일을 고른다(없으면 범용 틀)."""
    news_id = str(news_id or "")
    name = str(name or "")
    if news_id in CUE_SKELETON_PROGRAMS:
        return news_id, dict(CUE_SKELETON_PROGRAMS[news_id])
    for key, prof in CUE_SKELETON_PROGRAMS.items():
        if any(w in name for w in prof["match"]):
            return key, dict(prof)
    return "generic", dict(CUE_SKELETON_GENERIC)


def build_cue_skeleton(news_id: str | None = None, name: str | None = None) -> dict:
    """기본 틀 항목 목록(새 dict) — 앞은 전타이틀·오프닝멘트, 뒤는 클로징멘트·후타이틀."""
    key, prof = skeleton_profile(news_id, name)
    items: list[dict] = [
        {"title": "전타이틀", "type": "전타이틀", "duration_sec": 5, "read": "vcr", "audio": "vcr",
         "prompter": False, "icons": ["title"], "note": "오프닝 타이틀"},
        {"title": "오프닝멘트", "type": "기타", "duration_sec": prof["open_sec"], "read": "male", "audio": "a",
         "prompter": True, "icons": ["am", "head"], "fmt": "앵커리드", "note": "앵커 오프닝 · 헤드라인"},
    ]
    reads = ["male_vcr", "female_vcr", "both_vcr"]
    for i in range(int(prof["slots"])):
        items.append({
            "title": "리포트 %d" % (i + 1), "type": "기타", "duration_sec": 0,
            "read": reads[i % len(reads)], "audio": "a_vcr_r", "prompter": True,
            "icons": [], "fmt": "리포트", "placeholder": True, "note": PLACEHOLDER_NOTE,
        })
    items.append({
        "title": "날씨", "type": "단신", "duration_sec": prof["weather_sec"], "read": "female", "audio": "a_s",
        "prompter": True, "icons": ["chart"], "fmt": "단신", "note": "기상 정보",
    })
    items.append({
        "title": "브레이크(광고)", "type": "브레이크", "duration_sec": prof["break_sec"], "read": "vcr",
        "audio": "vcr", "prompter": False, "icons": ["cm"], "break": True, "note": "광고 · BREAK",
    })
    items.append({
        "title": "클로징멘트", "type": "기타", "duration_sec": prof["close_sec"], "read": "female", "audio": "a",
        "prompter": True, "icons": ["af", "head"], "fmt": "앵커리드", "note": "클로징 멘트",
    })
    items.append({
        "title": "후타이틀", "type": "후타이틀", "duration_sec": 5, "read": "vcr", "audio": "vcr",
        "prompter": False, "icons": ["title"], "note": "클로징 타이틀",
    })
    return {"key": key, "target_sec": prof["target_sec"], "slots": prof["slots"], "items": items}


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


def _clean_tags(raw, limit: int = 12, size: int = 30) -> list[str]:
    if isinstance(raw, str):
        raw = [k.strip() for k in re.split(r"[,\s#]+", raw) if k.strip()]
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for x in raw:
        t = str(x or "").strip().lstrip("#")[:size]
        if t and t not in out:
            out.append(t)
        if len(out) >= limit:
            break
    return out


def _clean_lines(raw, limit: int = 30, size: int = 200) -> list[str]:
    if isinstance(raw, str):
        raw = raw.splitlines()
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for x in raw:
        t = str(x or "").strip()[:size]
        if t:
            out.append(t)
        if len(out) >= limit:
            break
    return out


def _clean_outputs(raw) -> dict:
    """스토리 중심 멀티 출력 칸 — 유튜브 쇼츠(Shortmaker) · 홈페이지 · SNS 요약."""
    raw = raw if isinstance(raw, dict) else {}
    sh = raw.get("shorts") if isinstance(raw.get("shorts"), dict) else {}
    web = raw.get("web") if isinstance(raw.get("web"), dict) else {}
    sns = raw.get("sns") if isinstance(raw.get("sns"), dict) else {}
    try:
        target = max(0, min(600, int(sh.get("target_sec") or 0)))
    except (TypeError, ValueError):
        target = 0
    return {
        "shorts": {
            "hook": str(sh.get("hook") or "").strip()[:300],
            "summary_3lines": _clean_lines(sh.get("summary_3lines"), 6, 200),
            "hashtags": _clean_tags(sh.get("hashtags"), 12, 30),
            "target_sec": target,
        },
        "web": {
            "title": str(web.get("title") or "").strip()[:200],
            "summary": str(web.get("summary") or "").strip()[:3000],
            "tags": _clean_tags(web.get("tags"), 12, 30),
        },
        "sns": {
            "text": str(sns.get("text") or "").strip()[:2000],
            "hashtags": _clean_tags(sns.get("hashtags"), 12, 30),
        },
    }


ARTICLE_SNAPSHOT_FIELDS = ("title", "type", "anchor", "body", "subtitles", "keywords", "clip_id",
                           "embargo_at", "memo", "breaking", "outputs", "air_date",
                           "duration_sec", "duration_manual")


def _safe_filename(raw: str, fallback: str = "photo") -> str:
    """표시용 파일 이름 정리 — 경로·제어문자·금지 문자를 걸러 낸다(저장 경로에는 쓰지 않는다)."""
    name = str(raw or "").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch >= " " and ch != "\x7f" and ch not in '"<>:|?*').strip().strip(".")
    if len(name) > 120:
        base, ext = os.path.splitext(name)
        name = base[:110] + ext[:10]
    return name or fallback


def _sniff_image_mime(data: bytes) -> str:
    """파일 앞부분(매직바이트)으로 진짜 이미지 형식을 확인한다(확장자 위장 차단)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _actor_key(actor: dict | None) -> str:
    actor = actor or {}
    return str(actor.get("id") or actor.get("name") or "")



def cue_content_signature(items: list[dict]) -> str:
    """프롬프터·뷰어가 '원고 내용' 변경을 감지하는 짧은 서명(16자).

    큐시트의 updated_at·rev 는 큐시트 자체 편집에서만 올라가므로, 기사 원본(본문·제목·앵커·자막 등)이
    바뀐 것을 놓칠 수 있다. 순서·제목·앵커·본문·자막·클립·상태·아이콘 등 화면에 보이는 내용을 모두
    직렬화해 해시한다.
    """
    payload = []
    for it in items or []:
        payload.append([
            it.get("order"), it.get("item_id"), it.get("article_id"), bool(it.get("custom")),
            it.get("title", ""), it.get("type", ""), it.get("badge", ""), it.get("author", ""),
            it.get("anchor", ""), it.get("body", ""), it.get("subtitles") or [], it.get("clip_id", ""),
            it.get("embargo_at", ""), bool(it.get("breaking")), it.get("status", ""),
            bool(it.get("prompter")), it.get("fmt", ""), it.get("mic", ""), it.get("audio", ""),
            it.get("read", ""), it.get("icons") or [], bool(it.get("float")), bool(it.get("break")),
            bool(it.get("placeholder")), int(it.get("duration_sec") or 0),
            int(it.get("start_offset") or 0), it.get("note", ""),
            it.get("article_status", ""), bool(it.get("article_missing")),
            bool(it.get("skipped")),
        ])
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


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
        self.revisions_dir = os.path.join(self.data_dir, "revisions")
        self.snapshots_dir = os.path.join(self.data_dir, "snapshots")
        self.inbox_dir = os.path.join(self.data_dir, "inbox")
        self.icons_dir = os.path.join(self.data_dir, "icons")
        self.attachments_dir = os.path.join(self.data_dir, "attachments")
        self.cg_dir = os.path.join(self.data_dir, "cg_requests")
        self.notifications_path = os.path.join(self.data_dir, "notifications.json")
        self.icons_path = os.path.join(self.data_dir, "icons.json")
        self.templates_path = os.path.join(self.data_dir, "templates.json")
        self.checks_path = os.path.join(self.data_dir, "checks.json")
        self.hook_acks_path = os.path.join(self.data_dir, "hook_acks.json")
        self.snapshot_state_path = os.path.join(self.data_dir, "snapshot_auto_state.json")
        self.lock = threading.RLock()
        self.on_change = None          # (key: str) -> None   (드라이브 동기화 예약용)
        self.on_event = None           # (event: dict) -> None  (SSE 실시간 동기화용)
        self.change_count = 0
        for d in (self.data_dir, self.articles_dir, self.cuesheets_dir, self.notices_dir,
                  self.planning_dir, self.revisions_dir, self.snapshots_dir, self.inbox_dir,
                  self.icons_dir, self.attachments_dir, self.cg_dir):
            os.makedirs(d, exist_ok=True)
        self._settings = self._load_settings()
        self._ensure_users_file()

    # ------------------------------------------------------------ 설정
    def _load_settings(self) -> dict:
        data = dict(DEFAULT_SETTINGS)
        saved = _read_json(self.settings_path, {})
        if isinstance(saved, dict):
            data.update({k: v for k, v in saved.items() if k in DEFAULT_SETTINGS})
            for block in ("drive", "supabase", "local_cache", "hooks", "ubc", "inbox", "evcr", "ai"):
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
        hooks = s.get("hooks") or {}
        ubc = s.get("ubc") or {}
        cache = s.get("local_cache") or {}
        evcr = s.get("evcr") or {}
        ai_cfg = s.get("ai") or {}
        return {
            "channel_title": s["channel_title"],
            "read_cps": self.read_cps,
            "export_dir_set": bool(s.get("export_dir")),
            "auto_export": bool(s.get("auto_export")),
            "export_formats": list(s.get("export_formats") or []),
            "sony_body": bool(s.get("sony_body", True)),
            "admin_configured": bool(s.get("admin")),
            "demo_mode": bool(s.get("demo_mode")),
            "main_server": str(s.get("main_server") or ""),
            "sync_mode": s.get("sync_mode") or "",
            "revision_keep": int(s.get("revision_keep") or 20),
            "revision_days": int(s.get("revision_days") or 7),
            "snapshot_keep_days": int(s.get("snapshot_keep_days") or 30),
            "auto_snapshot": bool(s.get("auto_snapshot", True)),
            "snapshot_min_before": int(s.get("snapshot_min_before") or 10),
            "local_cache": {"enabled": bool(cache.get("enabled", True)),
                            "interval_sec": max(5, min(300, int(cache.get("interval_sec") or 12)))},
            "hooks": {"livecg_enabled": bool(hooks.get("livecg_enabled")),
                      "livecg_url_set": bool(hooks.get("livecg_url")),
                      "shorts_url_set": bool(hooks.get("shorts_url"))},
            "ubc": {"mode": ubc.get("mode") or "mock",
                    "paths": {"out_dir": bool(ubc.get("out_dir")), "sony_dir": bool(ubc.get("sony_dir")),
                              "sch_dir": bool(ubc.get("sch_dir"))}},
            "drive": {k: v for k, v in s["drive"].items() if k != "refresh_token"},
            "supabase": {"configured": bool(sb.get("url") and sb.get("anon_key")),
                         "auto_sync_sec": int(sb.get("auto_sync_sec") or 12)},
            "evcr": {"server_url": evcr_bridge.normalize_server_url(evcr.get("server_url")),
                     "configured": bool(evcr.get("server_url"))},
            "ai": {"enabled": bool(ai_cfg.get("enabled", True)),
                   "ollama_url": str(ai_cfg.get("ollama_url") or "http://127.0.0.1:11434"),
                   "model": str(ai_cfg.get("model") or "bge-m3"),
                   "timeout_sec": float(ai_cfg.get("timeout_sec") or 1.5)},
            "crew_presets": self.crew_presets(),
            "youtube_channel_id": str(s.get("youtube_channel_id") or ""),
        }

    # v2.2.1 — 제작진 사전 명단(설정에 저장 · 데스크가 편집)
    def crew_presets(self) -> list[dict]:
        return clean_crew_presets(self._settings.get("crew_presets"))

    def save_crew_presets(self, presets, actor: dict) -> list[dict]:
        self._require_perm(actor, "cue.edit", "제작진 명단은 데스크만 저장할 수 있습니다.")
        cleaned = clean_crew_presets(presets)
        with self.lock:
            self._settings["crew_presets"] = cleaned
            self._save_settings()
            self._changed("settings.json")
        return cleaned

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
            if "main_server" in patch:
                # v2.0.2 — 메인 서버 IP/주소(192.168.0.10:8765). 상단 메인/원격 배지 판정에 쓴다.
                self._settings["main_server"] = str(patch["main_server"] or "").strip()[:120]
            if "youtube_channel_id" in patch:
                # v2.2.4 — 유튜브 채널 RSS 자동 가져오기용 채널 ID(UC + 22자). 비우면 끔.
                raw_cid = str(patch["youtube_channel_id"] or "").strip()
                try:
                    self._settings["youtube_channel_id"] = youtube_replay.normalize_channel_id(raw_cid)
                except youtube_replay.YouTubeURLError as exc:
                    raise ValidationError(str(exc)) from exc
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
            # v2.0 — 안전장치 · 로컬 캐시 · 확장 슬롯
            for key, lo, hi in (("revision_keep", 1, 100), ("revision_days", 1, 60),
                                ("snapshot_keep_days", 1, 365), ("snapshot_min_before", 1, 60)):
                if key in patch:
                    try:
                        self._settings[key] = max(lo, min(hi, int(patch[key])))
                    except (TypeError, ValueError):
                        pass
            if "auto_snapshot" in patch:
                self._settings["auto_snapshot"] = bool(patch["auto_snapshot"])
            if isinstance(patch.get("local_cache"), dict):
                block = self._settings["local_cache"]
                if "enabled" in patch["local_cache"]:
                    block["enabled"] = bool(patch["local_cache"]["enabled"])
                if "interval_sec" in patch["local_cache"]:
                    try:
                        block["interval_sec"] = max(5, min(300, int(patch["local_cache"]["interval_sec"])))
                    except (TypeError, ValueError):
                        pass
            if isinstance(patch.get("hooks"), dict):
                block = self._settings["hooks"]
                for key, limit in (("livecg_url", 300), ("shorts_url", 300)):
                    if key in patch["hooks"]:
                        block[key] = str(patch["hooks"][key] or "").strip()[:limit]
                if "livecg_enabled" in patch["hooks"]:
                    block["livecg_enabled"] = bool(patch["hooks"]["livecg_enabled"])
            if isinstance(patch.get("ubc"), dict):
                block = self._settings["ubc"]
                if "mode" in patch["ubc"]:
                    mode = str(patch["ubc"]["mode"] or "mock").strip().lower()
                    if mode not in ("mock", "oracle"):
                        raise ValidationError("UBC 송출 모드는 mock 또는 oracle 입니다.")
                    block["mode"] = mode
                for key in ("out_dir", "sony_dir", "sch_dir"):
                    if key in patch["ubc"]:
                        block[key] = str(patch["ubc"][key] or "").strip()[:300]
                for key in ("program_map", "maxnine_names"):
                    if isinstance(patch["ubc"].get(key), dict):
                        block[key] = {str(k)[:24]: str(v)[:40] for k, v in patch["ubc"][key].items()}
            if isinstance(patch.get("inbox"), dict):
                block = self._settings["inbox"]
                for key, limit in (("imap_host", 120), ("imap_user", 120)):
                    if key in patch["inbox"]:
                        block[key] = str(patch["inbox"][key] or "").strip()[:limit]
                if "imap_port" in patch["inbox"]:
                    try:
                        block["imap_port"] = max(1, min(65535, int(patch["inbox"]["imap_port"])))
                    except (TypeError, ValueError):
                        pass
                if "imap_enabled" in patch["inbox"]:
                    block["imap_enabled"] = bool(patch["inbox"]["imap_enabled"])
            if isinstance(patch.get("evcr"), dict):
                block = self._settings["evcr"]
                if "server_url" in patch["evcr"]:
                    raw = str(patch["evcr"]["server_url"] or "").strip()
                    if raw and re.match(r"^[a-z][a-z0-9+.\-]*://", raw, re.I) and not re.match(r"^https?://", raw, re.I):
                        raise ValidationError("E-VCR 서버 주소는 http:// 또는 https:// 로 시작해야 합니다.")
                    if " " in raw:
                        raise ValidationError("E-VCR 서버 주소에는 공백이 없어야 합니다.")
                    block["server_url"] = evcr_bridge.normalize_server_url(raw)
                for key, lo, hi in (("timeout_sec", 1, 15), ("cache_sec", 5, 300)):
                    if key in patch["evcr"]:
                        try:
                            block[key] = max(lo, min(hi, int(patch["evcr"][key])))
                        except (TypeError, ValueError):
                            pass
            # v2.2 — AI 문단·의미 검색(Ollama) 설정
            if isinstance(patch.get("ai"), dict):
                block = self._settings.setdefault("ai", dict(DEFAULT_SETTINGS["ai"]))
                if "enabled" in patch["ai"]:
                    block["enabled"] = bool(patch["ai"]["enabled"])
                if "ollama_url" in patch["ai"]:
                    raw = str(patch["ai"]["ollama_url"] or "").strip()
                    if raw and not re.match(r"^[a-z][a-z0-9+.\-]*://", raw, re.I):
                        raw = "http://" + raw
                    if raw and not re.match(r"^https?://", raw, re.I):
                        raise ValidationError("Ollama 주소는 http:// 또는 https:// 로 시작해야 합니다.")
                    if " " in raw:
                        raise ValidationError("Ollama 주소에는 공백이 없어야 합니다.")
                    block["ollama_url"] = raw.rstrip("/")[:300] or DEFAULT_SETTINGS["ai"]["ollama_url"]
                if "model" in patch["ai"]:
                    block["model"] = str(patch["ai"]["model"] or "").strip()[:80] or DEFAULT_SETTINGS["ai"]["model"]
                if "timeout_sec" in patch["ai"]:
                    try:
                        block["timeout_sec"] = max(0.2, min(10.0, float(patch["ai"]["timeout_sec"])))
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
                "role_label": (ROLES.get(u.get("role", "reporter")) or {}).get("label", u.get("role", "reporter")),
                "active": bool(u.get("active", True)), "created_at": u.get("created_at"),
                "perms": list(u["perms"]) if isinstance(u.get("perms"), list) else None,
                "effective_perms": sorted(effective_perms({"role": u.get("role", "reporter"),
                                                          "perms": u.get("perms")}) - {"*"}),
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

    def create_user(self, name: str, pin: str, role: str = "reporter", actor: dict | None = None,
                    perms: list | None = None) -> dict:
        name = (name or "").strip()
        if not (1 <= len(name) <= 20):
            raise ValidationError("이름은 1~20자로 입력해 주세요.")
        if not re.fullmatch(r"\d{4}", str(pin or "")):
            raise ValidationError("PIN은 숫자 4자리여야 합니다.")
        if role not in ROLES:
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
            if isinstance(perms, list):
                user["perms"] = [str(p) for p in perms if str(p)]
            data["users"].append(user)
            self._save_users(data)
        out = {k: user[k] for k in ("id", "name", "role", "active", "created_at")}
        out["perms"] = user.get("perms")
        return out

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
                if "role" in patch and patch["role"] in ROLES:
                    u["role"] = patch["role"]
                if "perms" in patch:
                    # 개별 권한 목록 — None/빈 표시는 역할 기본값으로 되돌린다
                    raw_perms = patch.get("perms")
                    if raw_perms is None or raw_perms == "" or raw_perms == "default":
                        u.pop("perms", None)
                    elif isinstance(raw_perms, (list, tuple)):
                        u["perms"] = [str(p) for p in raw_perms if str(p)]
                    else:
                        raise ValidationError("perms 는 권한 키 목록이어야 합니다.")
                if "name" in patch:
                    new_name = str(patch["name"]).strip()
                    if not (1 <= len(new_name) <= 20):
                        raise ValidationError("이름은 1~20자로 입력해 주세요.")
                    if any(x["name"] == new_name and x["id"] != user_id for x in data["users"]):
                        raise Conflict("이미 사용 중인 이름입니다.", code="name_taken")
                    u["name"] = new_name
                self._save_users(data)
                out = {k: u[k] for k in ("id", "name", "role", "active", "created_at")}
                out["perms"] = u.get("perms")
                return out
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
        return {"id": user["id"], "name": user["name"], "role": user.get("role", "reporter"),
                "perms": sorted(effective_perms({"role": user.get("role", "reporter"),
                                                "perms": user.get("perms")}) - {"*"})}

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
        # 하위 호환 — 첨부 사진 기능 이전에 저장된 기사도 빈 목록으로 읽힌다
        if not isinstance(doc.get("attachments"), list):
            doc["attachments"] = []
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
            if not has_perm(actor, "article.force_unlock") and entry.get("user_id") != actor.get("id"):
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
        # v2.2.4 — 이 기사가 편성된 큐시트 항목에 유튜브 링크가 있으면 기사 보기에도 `▶ 방송 영상 보기` 로 쓴다.
        yt = youtube_replay.safe_youtube_url(doc.get("youtube_url")) or self.article_youtube_url(article_id)
        return {**doc, "youtube_url": yt,
                "attachments": self._public_attachments(doc.get("attachments")),
                "lock": self._lock_for(article_id, actor)}

    def list_articles(self, q: str = "", author: str = "", date: str = "", type_: str = "",
                      status: str = "", limit: int = 300, actor: dict | None = None,
                      date_from: str = "", date_to: str = "") -> list[dict]:
        q = (q or "").strip().lower()
        author = (author or "").strip()
        date = (date or "").strip()
        type_ = (type_ or "").strip()
        status = (status or "").strip()
        date_from = (date_from or "").strip()
        date_to = (date_to or "").strip()
        if date_from:
            parse_date(date_from)
        if date_to:
            parse_date(date_to)
        items = []
        locks = {aid: self._fresh_lock(e) for aid, e in self._load_locks()["locks"].items()}
        cue_yt_map: dict[str, str] | None = None
        for doc in self._iter_articles():
            if author and author not in (doc.get("author") or ""):
                continue
            if date and (doc.get("air_date") or "") != date:
                continue
            air = str(doc.get("air_date") or "")
            if date_from and air < date_from:
                continue
            if date_to and air > date_to:
                continue
            if type_ and (doc.get("type") or "") != type_:
                continue
            if status and (doc.get("status") or "draft") != status:
                continue
            if q:
                outs = doc.get("outputs") or {}
                hay = " ".join([
                    doc.get("title", ""), doc.get("body", ""), doc.get("anchor", ""),
                    " ".join(doc.get("keywords") or []), doc.get("author", ""),
                    doc.get("clip_id", ""), json.dumps(outs, ensure_ascii=False),
                ]).lower()
                if not all(tok in hay for tok in q.split()):
                    continue
            summary = self._article_summary(doc, actor)
            if not summary.get("youtube_url"):
                if cue_yt_map is None:
                    cue_yt_map = self._cue_youtube_map()
                cue_yt = cue_yt_map.get(doc["id"], "")
                if cue_yt:
                    summary["youtube_url"] = cue_yt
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
            "excerpt": ((doc.get("body") or "").strip() or (doc.get("anchor") or "").strip()).replace("\n", " ")[:140],
            "anchor_excerpt": (doc.get("anchor") or "").strip().replace("\n", " ")[:90],
            "has_shorts": bool((doc.get("outputs") or {}).get("shorts", {}).get("hook")
                               or (doc.get("outputs") or {}).get("shorts", {}).get("summary_3lines")),
            "has_web": bool((doc.get("outputs") or {}).get("web", {}).get("summary")),
            "has_sns": bool((doc.get("outputs") or {}).get("sns", {}).get("text")),
            "attachment_count": len(doc.get("attachments") or []),
            "is_demo": bool(doc.get("is_demo")),
            "is_sample": bool(doc.get("is_sample")),
            "youtube_url": youtube_replay.safe_youtube_url(doc.get("youtube_url")),
            "outputs": doc.get("outputs") or _clean_outputs({}),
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
        outputs = _clean_outputs(payload.get("outputs"))
        return {
            "title": title, "type": type_, "anchor": anchor, "body": body,
            "keywords": keywords, "air_date": air_date, "clip_id": clip_id,
            "breaking": bool(payload.get("breaking")),
            "duration_sec": duration, "duration_manual": bool(manual),
            "subtitles": subtitles, "embargo_at": embargo, "memo": memo,
            "youtube_url": _validate_youtube_url(payload.get("youtube_url")),
            "outputs": outputs,
            "attachments": self._clean_attachments(payload.get("attachments"), limit=ATTACHMENT_MAX_PER_ARTICLE,
                                                   label="기사"),
        }

    def create_article(self, payload: dict, actor: dict) -> dict:
        if not has_perm(actor, "article.create"):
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
                "copied_from": str(payload.get("copied_from") or "")[:64],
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
            if not has_perm(actor, "article.edit_all") and current.get("author_id") != actor.get("id"):
                raise PermissionDenied("다른 기자의 기사는 수정할 수 없습니다.")
            if base_rev is not None and int(base_rev) != int(current.get("rev", 1)):
                raise Conflict("다른 곳에서 먼저 수정되었습니다. 새로고침 후 다시 시도해 주세요.",
                               code="stale_revision")
            lock = self.lock_info(article_id)
            if lock and lock.get("user_id") != actor.get("id"):
                raise Conflict(f"🔒 {lock.get('name')} 편집 중입니다. 잠금이 풀린 뒤 다시 시도하세요.",
                               code="locked_by_other")
            data = self._clean_article_payload({**current, **payload})
            old_att_ids = {a.get("id") for a in (current.get("attachments") or []) if isinstance(a, dict)}
            new_att_ids = {a.get("id") for a in (data.get("attachments") or []) if isinstance(a, dict)}
            status = current.get("status", "draft")
            review_note = current.get("review_note", "")
            if not has_perm(actor, "article.edit_all") and status in ("approved", "rejected", "submitted"):
                # 승인/반려/송고된 기사를 기자가 고치면 다시 작성중으로 돌아가 재승인을 받는다.
                status, review_note = "draft", ""
            self._save_revision(current, actor, reason="save")
            doc = {**current, **data, "status": status, "review_note": review_note,
                   "updated_at": now_iso(), "rev": int(current.get("rev", 1)) + 1,
                   "last_edited_by": actor.get("name", "")}
            _atomic_write(self._article_path(article_id), _dump(doc))
            self._changed(f"articles/art_{article_id}.json")
            # 이 기사를 참조하는 모든 큐시트 행의 원고 사본을 맞추고 작은 변경(rev)도 밀어 준다.
            self._sync_article_to_cuesheets(doc, actor.get("name", ""))
            # 기사에서 뺌 사진 중 다른 기사·CG 의뢰에서도 쓰지 않는 파일은 정리한다
            if old_att_ids - new_att_ids:
                self._cleanup_attachments(old_att_ids - new_att_ids)
        return doc

    # ------------------------------------------------------------ 원고 수정 이력(Revision History)
    def _rev_dir(self, article_id: str) -> str:
        return os.path.join(self.revisions_dir, f"art_{article_id}")

    def _save_revision(self, doc: dict, actor: dict, reason: str = "save") -> dict | None:
        """기사 저장 직전 판 스냅샷을 로컬에 보관한다(최근 N판 · N일 보관)."""
        article_id = str(doc.get("id") or "")
        if not article_id or not re.fullmatch(r"[A-Za-z0-9_\-]{4,64}", article_id):
            return None
        folder = self._rev_dir(article_id)
        os.makedirs(folder, exist_ok=True)
        saved_at = now_iso()
        rev_id = "rev_" + datetime.now(KST).strftime("%Y%m%d%H%M%S%f")
        snap = {k: doc.get(k) for k in ARTICLE_SNAPSHOT_FIELDS if k in doc}
        snap["outputs"] = _clean_outputs(doc.get("outputs"))
        entry = {
            "id": rev_id, "article_id": article_id, "rev_no": int(doc.get("rev") or 1),
            "saved_at": saved_at, "saved_by": actor.get("name", ""),
            "saved_by_id": actor.get("id", ""), "reason": reason,
            "title": str(doc.get("title") or ""),
            "anchor_preview": str(doc.get("anchor") or "")[:80],
            "body_len": len(str(doc.get("body") or "")), "snapshot": snap,
        }
        _atomic_write(os.path.join(folder, rev_id + ".json"), _dump(entry))
        self._prune_revisions(article_id)
        return entry

    def _prune_revisions(self, article_id: str) -> None:
        folder = self._rev_dir(article_id)
        keep_n = int(self._settings.get("revision_keep") or 20)
        days = int(self._settings.get("revision_days") or 7)
        cutoff = datetime.now(KST) - timedelta(days=days)
        try:
            names = sorted(os.listdir(folder))
        except FileNotFoundError:
            return
        entries = []
        for name in names:
            if not name.endswith(".json"):
                continue
            entry = _read_json(os.path.join(folder, name), None)
            if isinstance(entry, dict):
                entries.append((name, entry))
        entries.sort(key=lambda x: x[1].get("saved_at") or "", reverse=True)
        for idx, (name, entry) in enumerate(entries):
            old = False
            try:
                old = datetime.fromisoformat(str(entry.get("saved_at") or "")) < cutoff
            except ValueError:
                old = False
            if idx >= keep_n or old:
                try:
                    os.remove(os.path.join(folder, name))
                except FileNotFoundError:
                    pass

    def list_revisions(self, article_id: str, actor: dict | None = None) -> list[dict]:
        """원고 수정 이력 목록(최신판 먼저). 본인 기사나 데스크만."""
        article = self.get_article(article_id)
        if actor and not has_perm(actor, "article.edit_all") and article.get("author_id") != actor.get("id"):
            raise PermissionDenied("본인 기사 이력만 볼 수 있습니다.")
        folder = self._rev_dir(article_id)
        out = []
        try:
            names = sorted(os.listdir(folder))
        except FileNotFoundError:
            return out
        for name in names:
            if not name.endswith(".json"):
                continue
            entry = _read_json(os.path.join(folder, name), None)
            if isinstance(entry, dict):
                out.append({k: entry.get(k) for k in (
                    "id", "rev_no", "saved_at", "saved_by", "reason", "title",
                    "anchor_preview", "body_len")})
        out.sort(key=lambda x: (x.get("saved_at") or "", x.get("rev_no") or 0), reverse=True)
        return out

    def get_revision(self, article_id: str, rev_id: str) -> dict:
        if not re.fullmatch(r"rev_[0-9]+", rev_id or ""):
            raise ValidationError("잘못된 이력 ID입니다.")
        path = os.path.join(self._rev_dir(article_id), rev_id + ".json")
        entry = _read_json(path, None)
        if not isinstance(entry, dict):
            raise NotFound("해당 원고 이력을 찾을 수 없습니다.")
        return entry

    def restore_revision(self, article_id: str, rev_id: str, actor: dict) -> dict:
        """이력 한 판을 1클릭으로 되돌린다 — 되돌리기 직전 판도 이력에 보관한다."""
        with self.lock:
            current = self.get_article(article_id)
            if not has_perm(actor, "article.edit_all") and current.get("author_id") != actor.get("id"):
                raise PermissionDenied("본인 기사만 되돌릴 수 있습니다.")
            lock = self.lock_info(article_id)
            if lock and lock.get("user_id") != actor.get("id"):
                raise Conflict(f"🔒 {lock.get('name')} 편집 중입니다. 잠금이 풀린 뒤 다시 시도하세요.",
                               code="locked_by_other")
            entry = self.get_revision(article_id, rev_id)
            snap = entry.get("snapshot") if isinstance(entry.get("snapshot"), dict) else {}
            self._save_revision(current, actor, reason="restore-before")
            merged = {**current, **{k: snap[k] for k in ARTICLE_SNAPSHOT_FIELDS if k in snap}}
            cleaned = self._clean_article_payload(merged)
            status = current.get("status", "draft")
            review_note = current.get("review_note", "")
            if not has_perm(actor, "article.edit_all") and status in ("approved", "rejected", "submitted"):
                status, review_note = "draft", ""
            doc = {**current, **cleaned, "status": status, "review_note": review_note,
                   "updated_at": now_iso(), "rev": int(current.get("rev", 1)) + 1,
                   "last_edited_by": actor.get("name", "")}
            _atomic_write(self._article_path(article_id), _dump(doc))
            self._changed(f"articles/art_{article_id}.json")
            self._save_revision(doc, actor, reason="restore")
            self._sync_article_to_cuesheets(doc, actor.get("name", ""))
        return doc

    def _sync_article_to_cuesheets(self, art: dict, actor_name: str = "") -> int:
        """기사 원본이 바뀌면 그 article_id 를 참조하는 모든 큐시트 행의 원고 사본을 맞춘다.

        · 제목·구분·기자·소요·클립ID·자막·엠바고·앵커·본문·판번호를 사본에 반영한다(원본과 사본 차이 방지).
        · 바뀐 큐시트는 rev·updated_at 을 올려 프롬프터·다른 PC·클라우드 동기화가 변경을 감지하게 한다.
        · 큐시트에서 손으로 켠 속보(breaking) 표시는 기사 속보값이 바뀌지 않은 한 유지한다.
        반환값: 갱신한 큐시트 수.
        """
        aid = str(art.get("id") or "")
        if not aid:
            return 0
        changed_cues = 0
        try:
            names = sorted(os.listdir(self.cuesheets_dir))
        except FileNotFoundError:
            return 0
        for name in names:
            if not (name.startswith("cue_") and name.endswith(".json")):
                continue
            path = os.path.join(self.cuesheets_dir, name)
            doc = _read_json(path, None)
            if not isinstance(doc, dict):
                continue
            touched = False
            for it in doc.get("items") or []:
                if str(it.get("article_id") or "") != aid:
                    continue
                try:
                    dur = int(art.get("duration_sec") or 0)
                except (TypeError, ValueError):
                    dur = 0
                nxt = {
                    "title": str(art.get("title") or ""),
                    "type": str(art.get("type") or ""),
                    "author": str(art.get("author") or ""),
                    "duration_sec": dur,
                    "clip_id": str(art.get("clip_id") or ""),
                    "subtitles": _clean_subtitles(art.get("subtitles")),
                    "embargo_at": str(art.get("embargo_at") or ""),
                    "anchor": str(art.get("anchor") or ""),
                    "body": str(art.get("body") or ""),
                    "article_rev": int(art.get("rev") or 0),
                    "article_updated_at": str(art.get("updated_at") or ""),
                }
                for k, v in nxt.items():
                    if it.get(k) != v:
                        it[k] = v
                        touched = True
                art_br = bool(art.get("breaking"))
                prev_src = it.get("article_breaking")
                if prev_src is None or bool(it.get("breaking")) == bool(prev_src):
                    if bool(it.get("breaking")) != art_br:
                        it["breaking"] = art_br
                        touched = True
                if prev_src != art_br:
                    it["article_breaking"] = art_br
                    touched = True
            if not touched:
                continue
            doc["updated_at"] = now_iso()
            if actor_name:
                doc["updated_by"] = actor_name
            doc["rev"] = int(doc.get("rev", 1)) + 1
            doc = self._normalize_cue(doc)
            _atomic_write(path, _dump(doc))
            self._changed(f"cuesheets/{name}")
            self._emit_cue_event(doc, {"name": actor_name or "시스템"}, {"action": "cue_update"})
            self.export_after_change(doc.get("date"), doc.get("news_id"))
            changed_cues += 1
        return changed_cues

    def copy_article(self, article_id: str, actor: dict) -> dict:
        """아카이브의 옛 기사를 새 기사 초안으로 복사한다."""
        if not has_perm(actor, "article.create"):
            raise PermissionDenied("기사를 작성할 권한이 없습니다.")
        src = self.get_article(article_id)
        payload = {k: src.get(k) for k in ARTICLE_SNAPSHOT_FIELDS if k in src}
        payload["title"] = (str(src.get("title") or "") + " (복사)")[:200]
        payload["copied_from"] = article_id
        payload["air_date"] = datetime.now(KST).strftime("%Y-%m-%d")
        return self.create_article(payload, actor)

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
            is_admin = has_perm(actor, "article.edit_all")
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
            old_att_ids = {a.get("id") for a in (doc.get("attachments") or []) if isinstance(a, dict)}
            os.remove(self._article_path(article_id))
            self._add_tombstone(f"articles/art_{article_id}.json", actor)
            if old_att_ids:
                self._cleanup_attachments(old_att_ids)
        self._drop_lock(article_id)

    # ============================================================ v2.1 사진 첨부 · CG 작업 의뢰 · 알림
    # ------------------------------------------------------------ 사진 첨부(파일 저장 + 메타데이터)
    def _attachment_file(self, att_id: str) -> tuple[str, str] | None:
        """att_<hex> → (경로, 확장자). ID 형식을 먼저 검증해 경로 조작을 막는다."""
        if not ATTACHMENT_ID_RE.match(att_id or ""):
            return None
        for ext in ("jpg", "png", "webp", "gif"):
            path = os.path.join(self.attachments_dir, f"{att_id}.{ext}")
            if os.path.isfile(path):
                return path, ext
        return None

    def _public_attachment(self, a: dict) -> dict:
        att_id = str(a.get("id") or "")
        return {
            "id": att_id, "filename": str(a.get("filename") or "photo"),
            "mime": str(a.get("mime") or "image/jpeg"), "size": int(a.get("size") or 0),
            "caption": str(a.get("caption") or ""), "created_at": str(a.get("created_at") or ""),
            "url": f"/api/attachments/{att_id}",
        }

    def _public_attachments(self, raw) -> list[dict]:
        return [self._public_attachment(a) for a in (raw or []) if isinstance(a, dict) and a.get("id")]

    def _clean_attachments(self, raw, limit: int = ATTACHMENT_MAX_PER_ARTICLE, label: str = "기사") -> list[dict]:
        """첨부 메타데이터 정리 — 실제 서버에 있는 att_ 파일만 남기고 설명은 다듬는다."""
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raise ValidationError("첨부 목록 형식이 올바르지 않습니다.")
        out: list[dict] = []
        seen: set[str] = set()
        valid_total = 0
        for item in raw:
            if not isinstance(item, dict):
                continue
            att_id = str(item.get("id") or "").strip()
            if not ATTACHMENT_ID_RE.match(att_id):
                continue
            found = self._attachment_file(att_id)
            if not found:
                continue  # 서버에 없는(임의로 지어낸) 첨부 ID는 버린다
            path, ext = found
            valid_total += 1
            if att_id in seen or len(out) >= limit:
                continue
            mime = ATTACHMENT_EXT_MIME.get(ext, "image/jpeg")
            filename = _safe_filename(item.get("filename"), f"photo.{ext}")
            base, fext = os.path.splitext(filename)
            if fext.lower().lstrip(".") not in ((ext, "jpeg") if ext == "jpg" else (ext,)):
                filename = base + "." + ext
            out.append({
                "id": att_id, "filename": filename, "mime": mime,
                "size": os.path.getsize(path) if os.path.isfile(path) else 0,
                "caption": str(item.get("caption") or "").strip()[:ATTACHMENT_CAPTION_MAX],
                "created_at": str(item.get("created_at") or "") or now_iso(),
                "url": f"/api/attachments/{att_id}",
            })
            seen.add(att_id)
        if valid_total > limit:
            raise ValidationError(f"{label} 첨부는 최대 {limit}장까지입니다.")
        return out

    def save_attachment(self, payload: dict, actor: dict) -> dict:
        """사진 1장 업로드(Base64 JSON) → 안전한 ID 파일로 저장하고 메타데이터를 돌려준다.

        · 권한: 기사 작성(article.create) 또는 CG 작업 처리·관리(cg.work/cg.manage)
        · 확장자·MIME 화이트리스트 + 매직바이트 확인, 사진당 15MB 제한
        · 저장 파일명은 서버가 만든 att_<hex>.<ext> — 원래 파일명은 표시용으로만 보관(경로 조작 불가)
        """
        if not (has_perm(actor, "article.create") or has_perm(actor, "cg.manage") or has_perm(actor, "cg.work")):
            raise PermissionDenied("사진을 첨부할 권한이 없습니다.")
        raw_name = str(payload.get("filename") or "")
        if any(bad in raw_name for bad in ("/", "\\", "..", "\x00")):
            raise ValidationError("파일 이름에 경로를 넣을 수 없습니다.")
        name = _safe_filename(raw_name)
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        if ext not in ATTACHMENT_EXT_MIME:
            raise ValidationError("JPG·PNG·WEBP·GIF 이미지만 첨부할 수 있습니다.")
        b64 = str(payload.get("data_base64") or "").strip()
        if b64.startswith("data:") and "," in b64:
            b64 = b64.split(",", 1)[1]
        if not b64:
            raise ValidationError("이미지 데이터가 비어 있습니다.")
        try:
            data = base64.b64decode(b64, validate=True)
        except Exception:
            raise ValidationError("이미지 데이터(Base64)가 올바르지 않습니다.")
        if not data:
            raise ValidationError("이미지 데이터가 비어 있습니다.")
        mime = _sniff_image_mime(data)
        if not mime:
            raise ValidationError("JPG·PNG·WEBP·GIF 이미지 파일 내용만 첨부할 수 있습니다.")
        if ATTACHMENT_EXT_MIME[ext] != mime:
            raise ValidationError("파일 확장자와 실제 이미지 형식이 다릅니다.")
        declared = str(payload.get("mime") or "").strip().lower()
        if declared and declared != "application/octet-stream" and declared != mime:
            raise ValidationError("파일 형식(MIME)이 실제 이미지와 다릅니다.")
        if len(data) > ATTACHMENT_MAX_BYTES:
            raise ValidationError(f"사진 한 장은 {ATTACHMENT_MAX_BYTES // (1024 * 1024)}MB 이하만 첨부할 수 있습니다.")
        # 붙이려는 대상(기사·CG 의뢰)의 권한과 장수 제한을 먼저 확인한다
        article_id = str(payload.get("article_id") or "").strip()
        if article_id:
            art = self.get_article(article_id)
            if not has_perm(actor, "article.edit_all") and art.get("author_id") != actor.get("id"):
                raise PermissionDenied("본인 기사에만 사진을 첨부할 수 있습니다.")
            if len(art.get("attachments") or []) >= ATTACHMENT_MAX_PER_ARTICLE:
                raise ValidationError(f"기사 사진은 최대 {ATTACHMENT_MAX_PER_ARTICLE}장까지입니다.")
        cg_id = str(payload.get("cg_id") or "").strip()
        if cg_id:
            cg = self.get_cg_request(cg_id)
            if len(cg.get("attachments") or []) + len(cg.get("result_files") or []) >= ATTACHMENT_MAX_PER_CG:
                raise ValidationError(f"CG 의뢰 첨부는 최대 {ATTACHMENT_MAX_PER_CG}장까지입니다.")
        canon_ext = ATTACHMENT_MIME_EXT[mime]
        att_id = "att_" + secrets.token_hex(8)
        path = os.path.join(self.attachments_dir, f"{att_id}.{canon_ext}")
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        base_name = os.path.splitext(name)[0] + "." + canon_ext
        meta = {
            "id": att_id, "filename": base_name, "mime": mime, "size": len(data),
            "caption": str(payload.get("caption") or "").strip()[:ATTACHMENT_CAPTION_MAX],
            "created_at": now_iso(), "url": f"/api/attachments/{att_id}",
        }
        return meta

    def read_attachment(self, att_id: str, actor: dict) -> tuple[bytes, str]:
        """첨부 사진 파일 읽기 — 기사 보기(articles.view) 권한이 있어야 한다."""
        if not has_perm(actor, "articles.view"):
            raise PermissionDenied("첨부 사진을 볼 권한이 없습니다.")
        found = self._attachment_file(att_id)
        if not found:
            raise NotFound("첨부 사진을 찾을 수 없습니다.")
        path, ext = found
        with open(path, "rb") as f:
            data = f.read()
        return data, ATTACHMENT_EXT_MIME.get(ext, "image/jpeg")

    def delete_attachment(self, att_id: str, actor: dict) -> dict:
        """첨부 사진 삭제 — 그 사진을 쓰는 기사·CG 의뢰에서 권한을 확인하고, 참조가없으면 파일을 지운다."""
        if not self._attachment_file(att_id):
            raise NotFound("첨부 사진을 찾을 수 없습니다.")
        touched_any = False
        with self.lock:
            ref_article = None
            for doc in self._iter_articles():
                if any(isinstance(a, dict) and a.get("id") == att_id for a in (doc.get("attachments") or [])):
                    if has_perm(actor, "article.edit_all") or doc.get("author_id") == actor.get("id"):
                        ref_article = doc
                        break
                    raise PermissionDenied("다른 기자의 첨부 사진은 삭제할 수 없습니다.")
            if ref_article:
                ref_article["attachments"] = [a for a in (ref_article.get("attachments") or [])
                                              if not (isinstance(a, dict) and a.get("id") == att_id)]
                ref_article["updated_at"] = now_iso()
                ref_article["rev"] = int(ref_article.get("rev", 1)) + 1
                ref_article["last_edited_by"] = actor.get("name", "")
                _atomic_write(self._article_path(ref_article["id"]), _dump(ref_article))
                self._changed(f"articles/art_{ref_article['id']}.json")
                touched_any = True
            for cg in self._iter_cg():
                changed = False
                for key in ("attachments", "result_files"):
                    lst = cg.get(key) or []
                    if not any(isinstance(a, dict) and a.get("id") == att_id for a in lst):
                        continue
                    allowed = has_perm(actor, "cg.manage") or has_perm(actor, "cg.work") or \
                        (key == "attachments" and ref_article is None and actor.get("id") and actor.get("id") == cg.get("requester_id"))
                    if not allowed:
                        raise PermissionDenied("이 CG 의뢰의 첨부 사진을 삭제할 권한이 없습니다.")
                    cg[key] = [a for a in lst if not (isinstance(a, dict) and a.get("id") == att_id)]
                    changed = True
                    touched_any = True
                if changed:
                    cg["updated_at"] = now_iso()
                    cg["rev"] = int(cg.get("rev", 1)) + 1
                    _atomic_write(self._cg_path(cg["id"]), _dump(cg))
                    self._changed(f"cg_requests/{cg['id']}.json")
            if not touched_any and not (has_perm(actor, "article.create") or has_perm(actor, "cg.manage")
                                        or has_perm(actor, "cg.work")):
                raise PermissionDenied("첨부 사진을 삭제할 권한이 없습니다.")
            self._cleanup_attachments({att_id})
        return {"ok": True, "id": att_id}

    def _referenced_attachment_ids(self) -> set[str]:
        ids: set[str] = set()
        for doc in self._iter_articles():
            for a in doc.get("attachments") or []:
                if isinstance(a, dict) and a.get("id"):
                    ids.add(str(a["id"]))
        for cg in self._iter_cg():
            for key in ("attachments", "result_files"):
                for a in cg.get(key) or []:
                    if isinstance(a, dict) and a.get("id"):
                        ids.add(str(a["id"]))
        return ids

    def _cleanup_attachments(self, candidate_ids=None, min_age_sec: int = 0) -> int:
        """어느 기사·CG 의뢰에서도 참조하지 않는 첨부 파일을 지운다(기사 삭제·사진 뺀 때)."""
        refs = self._referenced_attachment_ids()
        removed = 0
        try:
            names = os.listdir(self.attachments_dir)
        except FileNotFoundError:
            return 0
        for name in names:
            if not name.startswith("att_") or name.endswith(".tmp"):
                continue
            att_id = name.rsplit(".", 1)[0]
            if not ATTACHMENT_ID_RE.match(att_id):
                continue
            if att_id in refs:
                continue
            if candidate_ids is not None and att_id not in candidate_ids:
                continue
            path = os.path.join(self.attachments_dir, name)
            try:
                if min_age_sec and time.time() - os.path.getmtime(path) < min_age_sec:
                    continue
                os.remove(path)
                removed += 1
            except OSError:
                pass
        return removed

    def prune_attachments(self, min_age_sec: int = 3600) -> dict:
        """미참조 첨부 정리(관리자) — 편집을 취소해 남은 업로드 파일은 일정 시간 뒤 지운다."""
        return {"ok": True, "removed": self._cleanup_attachments(None, min_age_sec=min_age_sec)}

    # ------------------------------------------------------------ CG실 작업 의뢰
    def _cg_path(self, cg_id: str) -> str:
        if not CG_ID_RE.match(cg_id or ""):
            raise ValidationError("잘못된 CG 의뢰 ID입니다.")
        return os.path.join(self.cg_dir, f"{cg_id}.json")

    def _iter_cg(self) -> list[dict]:
        out: list[dict] = []
        try:
            names = sorted(os.listdir(self.cg_dir))
        except FileNotFoundError:
            return out
        for name in names:
            if name.startswith("cg_") and name.endswith(".json"):
                doc = _read_json(os.path.join(self.cg_dir, name), None)
                if isinstance(doc, dict) and doc.get("id"):
                    out.append(doc)
        return out

    def get_cg_request(self, cg_id: str) -> dict:
        doc = _read_json(self._cg_path(cg_id), None)
        if not isinstance(doc, dict):
            raise NotFound("CG 의뢰를 찾을 수 없습니다.")
        return doc

    def _public_cg(self, doc: dict) -> dict:
        out = dict(doc)
        out["attachments"] = self._public_attachments(doc.get("attachments"))
        out["result_files"] = self._public_attachments(doc.get("result_files"))
        # v2.2 — 옛 저장본('제작중'·'보류')도 새 4단계 상태로 읽어 준다
        out["status"] = normalize_cg_status(doc.get("status"))
        out["type"] = doc.get("type") if doc.get("type") in CG_TYPES else "기타"
        out["status_history"] = [
            ({**h, "status": normalize_cg_status(h.get("status"))} if isinstance(h, dict) else h)
            for h in (doc.get("status_history") or [])]
        out["revision_note"] = str(doc.get("revision_note") or "")
        out["revision_log"] = list(doc.get("revision_log") or [])
        out["confirmed_at"] = str(doc.get("confirmed_at") or "")
        out["confirmed_by"] = str(doc.get("confirmed_by") or "")
        out["items"] = clean_cg_items(doc.get("items"))
        return out

    def list_cg_requests(self, q: str = "", status: str = "", air_date: str = "", article_id: str = "",
                         actor: dict | None = None) -> dict:
        if actor is not None:
            self._require_perm(actor, "cg.view", "CG 의뢰 보기 권한이 없습니다.")
        q = (q or "").strip().lower()
        status = normalize_cg_status(status) if (status or "").strip() else ""
        air_date = (air_date or "").strip()
        article_id = (article_id or "").strip()
        if air_date:
            parse_date(air_date)
        items: list[dict] = []
        counts = {"all": 0, "요청": 0, "작업중": 0, "완료": 0, "확인": 0}
        for doc in self._iter_cg():
            d = self._public_cg(doc)
            counts["all"] += 1
            counts[d["status"]] = counts.get(d["status"], 0) + 1
            if status and d["status"] != status:
                continue
            if air_date and d.get("air_date") != air_date:
                continue
            if article_id and d.get("article_id") != article_id:
                continue
            if q:
                hay = " ".join([d.get("title", ""), d.get("body", ""), d.get("article_title", ""),
                                d.get("requester", ""), d.get("assignee", ""), d.get("news_name", ""),
                                d.get("type", ""), d.get("revision_note", ""),
                                " ".join(v for it in (d.get("items") or []) for v in (it.get("fields") or {}).values())]).lower()
                if not all(tok in hay for tok in q.split()):
                    continue
            items.append(d)
        items.sort(key=lambda d: d.get("updated_at") or "", reverse=True)
        return {"requests": items, "counts": counts}

    def _cue_pd_name(self, date: str, news_id: str) -> str:
        """큐시트 제작진의 뉴스 PD 이름 — 알림 받을 PD 를 찾는다."""
        try:
            if not date:
                return ""
            nid = news_id or self.default_program_id()
            cue = self.get_cuesheet(date, nid, create=False)
            return str((cue.get("staff") or {}).get("pd") or "").strip()[:40]
        except StoreError:
            return ""

    def create_cg_request(self, payload: dict, actor: dict) -> dict:
        self._require_perm(actor, "cg.create", "CG 작업을 의뢰할 권한이 없습니다.")
        payload = payload if isinstance(payload, dict) else {}
        article_id = str(payload.get("article_id") or "").strip()
        art = self.get_article(article_id) if article_id else None
        title = str(payload.get("title") or "").strip()[:200] or str((art or {}).get("title") or "").strip()
        if not title:
            raise ValidationError("의뢰 제목을 입력해 주세요.")
        type_ = str(payload.get("type") or "그래픽").strip()
        if type_ not in CG_TYPES:
            raise ValidationError("유형은 " + ", ".join(CG_TYPES) + " 중 하나입니다.")
        body = str(payload.get("body") or "").strip()[:5000]
        items = clean_cg_items(payload.get("items"))
        air_date = str(payload.get("air_date") or (art or {}).get("air_date") or "").strip()
        air_date = parse_date(air_date) if air_date else ""
        news_id = str(payload.get("news_id") or "").strip()
        news_name = ""
        if news_id:
            news_id = self._news_id(news_id)
            news_name = (self.get_program(news_id) or {}).get("name", news_id)
        deadline = _clean_embargo(payload.get("deadline")) if str(payload.get("deadline") or "").strip() else ""
        requester_name = str(payload.get("requester") or actor.get("name") or "").strip()[:40] or actor.get("name", "")
        requester_id = str(actor.get("id") or "") if requester_name == actor.get("name") else ""
        assignee = str(payload.get("assignee") or "").strip()[:40]
        news_pd = str(payload.get("news_pd") or "").strip()[:40] or self._cue_pd_name(air_date, news_id)
        attachments = self._clean_attachments(payload.get("attachments"), limit=ATTACHMENT_MAX_PER_CG, label="CG 의뢰")
        cg_id = id_from_time("cg_")
        with self.lock:
            at = now_iso()
            doc = {
                "id": cg_id, "article_id": article_id, "article_title": str((art or {}).get("title") or ""),
                "title": title, "type": type_, "body": body, "attachments": attachments, "items": items,
                "air_date": air_date, "news_id": news_id, "news_name": news_name,
                "deadline": deadline, "requester": requester_name, "requester_id": requester_id,
                "assignee": assignee, "news_pd": news_pd,
                "status": "요청", "result_note": "", "result_files": [],
                "revision_note": "", "revision_log": [],
                "created_at": at, "updated_at": at, "rev": 1,
                "status_history": [{"status": "요청", "at": at, "by": actor.get("name", "")}],
                "completed_at": "", "completed_by": "", "confirmed_at": "", "confirmed_by": "",
            }
            _atomic_write(self._cg_path(cg_id), _dump(doc))
            self._changed(f"cg_requests/{cg_id}.json")
        self._notify_cg(doc, "cg_requested", actor, "CG 작업을 새로 의뢰했습니다")
        return self._public_cg(doc)

    def _cg_status_entry(self, doc: dict, new_status: str, actor: dict) -> bool:
        """상태 전환 + 이력. '완료'로 새로 들어가면 True(완료 알림 발송 신호)."""
        old = normalize_cg_status(doc.get("status"))
        new_status = normalize_cg_status(new_status)
        if new_status == old:
            return False
        doc["status"] = new_status
        doc.setdefault("status_history", []).append(
            {"status": new_status, "at": now_iso(), "by": actor.get("name", "")})
        if new_status == "완료":
            doc["completed_at"] = now_iso()
            doc["completed_by"] = actor.get("name", "")
            return True
        if new_status == "확인":
            doc["confirmed_at"] = now_iso()
            doc["confirmed_by"] = actor.get("name", "")
        return False

    def update_cg_request(self, cg_id: str, patch: dict, actor: dict) -> dict:
        """CG 의뢰 수정 — 요청자의 내용 변경·수정 메모, CG 담당·관리자의 작업 내용·상태·메모."""
        patch = patch if isinstance(patch, dict) else {}
        just_completed = False
        just_started = False
        just_confirmed = False
        owner_note_added = False
        content_changed = False
        with self.lock:
            doc = self.get_cg_request(cg_id)
            is_manager = has_perm(actor, "cg.manage")
            is_worker = has_perm(actor, "cg.work")
            is_owner = bool((actor.get("id") and actor.get("id") == doc.get("requester_id"))
                            or (not doc.get("requester_id") and actor.get("name") == doc.get("requester")))
            if not (is_manager or is_worker or (is_owner and has_perm(actor, "cg.create"))):
                raise PermissionDenied("이 CG 의뢰를 수정할 권한이 없습니다.")
            old_status = normalize_cg_status(doc.get("status"))
            old_att_ids = [a.get("id") for a in (doc.get("attachments") or []) if isinstance(a, dict)]
            old_field_vals = {k: doc.get(k) for k in ("title", "type", "body", "deadline", "assignee",
                                                      "air_date", "news_id", "article_id", "news_pd")}
            old_items_sig = json.dumps(clean_cg_items(doc.get("items")), ensure_ascii=False, sort_keys=True)
            # ── 수정 요청 메모(양방향 주고받기) — revision_note + revision_log
            if "revision_note" in patch:
                text = str(patch["revision_note"] or "").strip()[:2000]
                doc["revision_note"] = text
                if text:
                    requester_side = bool(is_owner and not (is_manager or is_worker))
                    doc.setdefault("revision_log", []).append({
                        "id": id_from_time("cgn_"), "at": now_iso(), "by": actor.get("name", ""),
                        "by_id": actor.get("id", ""),
                        "role": "requester" if requester_side else "cg",
                        "kind": "revision" if requester_side else "reply", "text": text})
                    if requester_side:
                        owner_note_added = True
            # ── 공통 내용(관리자 또는 요청자)
            if is_manager or (is_owner and has_perm(actor, "cg.create")):
                for key, limit in (("title", 200), ("body", 5000), ("assignee", 40), ("news_pd", 40), ("requester", 40)):
                    if key in patch:
                        doc[key] = str(patch[key] or "").strip()[:limit]
                if "type" in patch:
                    t = str(patch["type"] or "").strip()
                    if t not in CG_TYPES:
                        raise ValidationError("유형은 " + ", ".join(CG_TYPES) + " 중 하나입니다.")
                    doc["type"] = t
                if "article_id" in patch:
                    aid = str(patch["article_id"] or "").strip()
                    art = self.get_article(aid) if aid else None
                    doc["article_id"] = aid
                    doc["article_title"] = str((art or {}).get("title") or "")
                if "air_date" in patch:
                    v = str(patch["air_date"] or "").strip()
                    doc["air_date"] = parse_date(v) if v else ""
                if "news_id" in patch:
                    nid = str(patch["news_id"] or "").strip()
                    doc["news_id"] = self._news_id(nid) if nid else ""
                    doc["news_name"] = (self.get_program(doc["news_id"]) or {}).get("name", "") if doc["news_id"] else ""
                if "deadline" in patch:
                    v = str(patch["deadline"] or "").strip()
                    doc["deadline"] = _clean_embargo(v) if v else ""
                if "attachments" in patch:
                    doc["attachments"] = self._clean_attachments(patch["attachments"], ATTACHMENT_MAX_PER_CG, "CG 의뢰")
                if "items" in patch:
                    doc["items"] = clean_cg_items(patch["items"])
                if not str(doc.get("title") or "").strip():
                    doc["title"] = str(doc.get("article_title") or "").strip()
                if not str(doc.get("title") or "").strip():
                    raise ValidationError("의뢰 제목을 입력해 주세요.")
            # ── CG 작업 내용(담당·관리자)
            if is_manager or is_worker:
                if "assignee" in patch:
                    doc["assignee"] = str(patch["assignee"] or "").strip()[:40]
                if "result_note" in patch:
                    doc["result_note"] = str(patch["result_note"] or "").strip()[:2000]
                if "result_files" in patch:
                    doc["result_files"] = self._clean_attachments(patch["result_files"], ATTACHMENT_MAX_PER_CG, "CG 결과")
                if "status" in patch:
                    raw_status = str(patch["status"] or "").strip()
                    if raw_status in CG_STATUSES or raw_status in CG_LEGACY_STATUS:
                        just_completed = self._cg_status_entry(doc, raw_status, actor) or just_completed
            new_status = normalize_cg_status(doc.get("status"))
            just_started = new_status == "작업중" and old_status != "작업중"
            just_confirmed = new_status == "확인" and old_status != "확인"
            # ── 내용이 바뀌었는지(수정 의뢰) — 담당자·PD 변경은 관리/담당 작업이므로 제외
            new_att_ids = [a.get("id") for a in (doc.get("attachments") or []) if isinstance(a, dict)]
            compare_keys = ["title", "type", "body", "deadline", "air_date", "news_id", "article_id"]
            if not (is_manager or is_worker):
                compare_keys.append("assignee")
            new_items_sig = json.dumps(clean_cg_items(doc.get("items")), ensure_ascii=False, sort_keys=True)
            content_changed = (old_att_ids != new_att_ids or old_items_sig != new_items_sig or any(
                old_field_vals.get(k) != doc.get(k) for k in compare_keys))
            if (content_changed or owner_note_added) and old_status != "요청":
                if old_status in ("완료", "확인") and not (is_manager or is_worker):
                    # 요청자가 다시 손보면 재요청(요청 상태)으로 올린다
                    self._cg_status_entry(doc, "요청", actor)
                    new_status = "요청"
            doc["updated_at"] = now_iso()
            doc["rev"] = int(doc.get("rev", 1)) + 1
            _atomic_write(self._cg_path(cg_id), _dump(doc))
            self._changed(f"cg_requests/{cg_id}.json")
        final_status = normalize_cg_status(doc.get("status"))
        if (content_changed or owner_note_added) and final_status != "완료":
            self._notify_cg(doc, "cg_revision_requested", actor, "CG 작업 내용을 수정해 다시 의뢰했습니다")
        if just_started:
            self._notify_cg(doc, "cg_started", actor, "CG 작업을 시작했습니다")
        if just_completed:
            self._notify_cg(doc, "cg_completed", actor, "CG 작업을 완료했습니다")
        if just_confirmed:
            self._notify_cg(doc, "cg_confirmed", actor, "CG 완료를 확인했습니다")
        return self._public_cg(doc)

    def set_cg_status(self, cg_id: str, status: str, actor: dict) -> dict:
        """CG 의뢰 상태 전환 — 요청 → 작업중 → 완료 → 확인.

        · 작업중/완료: CG 담당(cg.work)·관리자(cg.manage)
        · 확인: 완료된 작업을 요청자가 확인(요청자·관리자, 완료 상태에서만)
        · 요청: 요청자 재요청 또는 담당/관리자 되돌리기
        """
        raw_status = str(status or "").strip()
        if raw_status not in CG_STATUSES and raw_status not in CG_LEGACY_STATUS:
            raise ValidationError("상태는 " + ", ".join(CG_STATUSES) + " 중 하나입니다.")
        status = normalize_cg_status(raw_status)
        just_completed = False
        just_started = False
        just_confirmed = False
        with self.lock:
            doc = self.get_cg_request(cg_id)
            old_status = normalize_cg_status(doc.get("status"))
            is_worker = has_perm(actor, "cg.manage") or has_perm(actor, "cg.work")
            is_owner = bool((actor.get("id") and actor.get("id") == doc.get("requester_id"))
                            or (not doc.get("requester_id") and actor.get("name") == doc.get("requester")))
            allowed = is_worker or (is_owner and status in ("확인", "요청"))
            if not allowed:
                raise PermissionDenied("CG 의뢰 상태를 바꿀 권한이 없습니다.")
            if status == "확인" and old_status != "완료" and old_status != "확인" \
                    and not has_perm(actor, "cg.manage"):
                raise Conflict("CG 담당자가 [완료]로 처리한 뒤에 확인할 수 있습니다.", code="not_completed")
            just_completed = self._cg_status_entry(doc, status, actor)
            just_started = status == "작업중" and old_status != "작업중"
            just_confirmed = status == "확인" and old_status != "확인"
            doc["updated_at"] = now_iso()
            doc["rev"] = int(doc.get("rev", 1)) + 1
            _atomic_write(self._cg_path(cg_id), _dump(doc))
            self._changed(f"cg_requests/{cg_id}.json")
        if just_started:
            self._notify_cg(doc, "cg_started", actor, "CG 작업을 시작했습니다")
        if just_completed:
            self._notify_cg(doc, "cg_completed", actor, "CG 작업을 완료했습니다")
        if just_confirmed:
            self._notify_cg(doc, "cg_confirmed", actor, "CG 완료를 확인했습니다")
        return self._public_cg(doc)

    def delete_cg_request(self, cg_id: str, actor: dict) -> dict:
        self._require_perm(actor, "cg.manage", "CG 의뢰 삭제는 데스크(관리자)만 할 수 있습니다.")
        with self.lock:
            doc = self.get_cg_request(cg_id)
            att_ids = {a.get("id") for key in ("attachments", "result_files")
                       for a in (doc.get(key) or []) if isinstance(a, dict) and a.get("id")}
            os.remove(self._cg_path(cg_id))
            self._add_tombstone(f"cg_requests/{cg_id}.json", actor)
            self._changed(f"cg_requests/{cg_id}.json")
            if att_ids:
                self._cleanup_attachments(att_ids)
        return {"ok": True}

    # ------------------------------------------------------------ 인앱 알림(알림함)
    def _load_notifications(self) -> dict:
        data = _read_json(self.notifications_path, None)
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            data = {"rev": 1, "updated_at": now_iso(), "items": []}
        return data

    def _save_notifications(self, data: dict) -> None:
        data["rev"] = int(data.get("rev", 0)) + 1
        data["updated_at"] = now_iso()
        _atomic_write(self.notifications_path, _dump(data))
        self._changed("notifications.json")

    def _push_notification(self, item: dict) -> dict:
        with self.lock:
            data = self._load_notifications()
            data["items"].insert(0, item)
            data["items"] = data["items"][:500]
            self._save_notifications(data)
        return item

    @staticmethod
    def _notification_visible(item: dict, actor: dict) -> bool:
        actor = actor or {}
        if (actor.get("role") or "") in ("admin", "desk"):
            return True
        aid = str(actor.get("id") or "")
        name = str(actor.get("name") or "")
        if aid and aid == str(item.get("requester_id") or ""):
            return True
        if name and (name == str(item.get("requester") or "")
                     or name in (item.get("pd_names") or [])
                     or name in (item.get("assignees") or [])):
            return True
        if "cg" in (item.get("audience") or []) and has_perm(actor, "cg.work"):
            return True
        return False

    def _public_notification(self, item: dict, actor: dict) -> dict:
        key = _actor_key(actor)
        return {**item, "read": key in (item.get("read_by") or []),
                "kind_label": NOTIFICATION_KINDS.get(item.get("kind"), item.get("kind", ""))}

    @staticmethod
    def _count_unread(data: dict, actor: dict) -> int:
        key = _actor_key(actor)
        return sum(1 for it in data.get("items", [])
                   if Store._notification_visible(it, actor) and key not in (it.get("read_by") or []))

    def list_notifications(self, actor: dict, limit: int = 100) -> dict:
        data = self._load_notifications()
        items = [it for it in data["items"] if self._notification_visible(it, actor)]
        items.sort(key=lambda x: x.get("at") or x.get("created_at") or "", reverse=True)
        out = [self._public_notification(it, actor) for it in items[:limit]]
        return {"notifications": out, "unread": sum(1 for it in out if not it.get("read"))}

    def mark_notification_read(self, notification_id: str, actor: dict) -> dict:
        with self.lock:
            data = self._load_notifications()
            for it in data["items"]:
                if it.get("id") != notification_id:
                    continue
                if not self._notification_visible(it, actor):
                    raise PermissionDenied("이 알림을 볼 권한이 없습니다.")
                key = _actor_key(actor)
                rb = it.setdefault("read_by", [])
                if key not in rb:
                    rb.append(key)
                    it.setdefault("read_at", {})[key] = now_iso()
                    self._save_notifications(data)
                return {"ok": True, "notification": self._public_notification(it, actor),
                        "unread": self._count_unread(data, actor)}
        raise NotFound("알림을 찾을 수 없습니다.")

    def mark_all_notifications_read(self, actor: dict) -> dict:
        key = _actor_key(actor)
        with self.lock:
            data = self._load_notifications()
            changed = False
            for it in data["items"]:
                if not self._notification_visible(it, actor):
                    continue
                rb = it.setdefault("read_by", [])
                if key not in rb:
                    rb.append(key)
                    it.setdefault("read_at", {})[key] = now_iso()
                    changed = True
            if changed:
                self._save_notifications(data)
        return {"ok": True, "unread": 0}

    def _pd_names_for_article(self, art: dict) -> list[str]:
        """이 기사를 편성한 큐시트(없으면 같은 방송일 큐시트)의 뉴스 PD 이름."""
        aid = str(art.get("id") or "")
        air = str(art.get("air_date") or "")
        names: list[str] = []
        same_day: list[str] = []
        try:
            files = sorted(os.listdir(self.cuesheets_dir))
        except FileNotFoundError:
            return names
        for name in files:
            if not (name.startswith("cue_") and name.endswith(".json")):
                continue
            doc = _read_json(os.path.join(self.cuesheets_dir, name), None)
            if not isinstance(doc, dict):
                continue
            pd = str((doc.get("staff") or {}).get("pd") or "").strip()[:40]
            if not pd:
                continue
            if aid and any(str(it.get("article_id") or "") == aid for it in (doc.get("items") or [])):
                if pd not in names:
                    names.append(pd)
            if air and doc.get("date") == air and pd not in same_day:
                same_day.append(pd)
        if not names:
            names = same_day
        return names[:5]

    def _notify_article_event(self, kind: str, art: dict, actor: dict, action_word: str) -> dict:
        try:
            at = now_iso()
            aid = str(art.get("id") or "")
            title = str(art.get("title") or "")[:200]
            item = {
                "id": id_from_time("ntf_"), "kind": kind, "event": kind,
                "kind_label": NOTIFICATION_KINDS.get(kind, kind),
                "title": title, "article_id": aid, "article_title": title,
                "cg_id": "", "cg_title": "",
                "actor": actor.get("name", ""), "actor_id": actor.get("id", ""),
                "requester_id": str(art.get("author_id") or ""), "requester": str(art.get("author") or ""),
                "pd_names": self._pd_names_for_article(art), "assignees": [],
                "audience": ["pd", "requester", "desk"],
                "message": f"{actor.get('name', '')} 님이 {action_word}",
                "at": at, "created_at": at, "read_by": [],
                "link": "articles:" + aid,
            }
            return self._push_notification(item)
        except Exception:
            return {}

    def _notify_cg(self, cg: dict, kind: str, actor: dict, action_word: str) -> dict:
        try:
            at = now_iso()
            is_cg_side = kind in ("cg_requested", "cg_revision_requested", "cg_confirmed")
            assignees = [str(cg.get("assignee") or "").strip()] if str(cg.get("assignee") or "").strip() else []
            pd_name = str(cg.get("news_pd") or "").strip() or self._cue_pd_name(
                str(cg.get("air_date") or ""), str(cg.get("news_id") or ""))
            item = {
                "id": id_from_time("ntf_"), "kind": kind, "event": kind,
                "kind_label": NOTIFICATION_KINDS.get(kind, kind),
                "title": str(cg.get("title") or "")[:200],
                "cg_id": str(cg.get("id") or ""), "cg_title": str(cg.get("title") or "")[:200],
                "article_id": str(cg.get("article_id") or ""),
                "article_title": str(cg.get("article_title") or "")[:200],
                "actor": actor.get("name", ""), "actor_id": actor.get("id", ""),
                "requester_id": str(cg.get("requester_id") or ""), "requester": str(cg.get("requester") or ""),
                "assignee": str(cg.get("assignee") or ""), "assignees": assignees,
                "pd_names": [pd_name] if pd_name else [],
                "audience": ["cg"] if is_cg_side else ["requester", "pd", "desk"],
                "completed_at": str(cg.get("completed_at") or "") if kind == "cg_completed" else "",
                "result_note": str(cg.get("result_note") or "") if kind == "cg_completed" else "",
                "revision_note": str(cg.get("revision_note") or "") if kind == "cg_revision_requested" else "",
                "request_type": str(cg.get("type") or ""),
                "status": normalize_cg_status(cg.get("status")),
                "message": f"{actor.get('name', '')} 님이 {action_word}",
                "at": at, "created_at": at, "read_by": [],
                "link": "cg:" + str(cg.get("id") or ""),
            }
            return self._push_notification(item)
        except Exception:
            return {}

    # ------------------------------------------------------------ 테스트 기사 50건(데모 시드)
    def demo_article_count(self) -> int:
        return sum(1 for d in self._iter_articles() if d.get("is_demo"))

    def seed_demo_articles(self, actor: dict | None = None) -> dict:
        """테스트 기사 50건 채우기 — is_demo 로 표시해 실제 기사와 섞이지 않는다."""
        if actor is not None:
            self._require_admin(actor)
        with self.lock:
            existing = self.demo_article_count()
            if existing:
                return {"added": 0, "existing": existing, "total": existing}
            base = datetime.now(KST)
            today = base.strftime("%Y-%m-%d")
            added = 0
            for idx, row in enumerate(demo_articles.DEMO_ARTICLES):
                title, type_, author, dur, status, anchor, body, subs = row
                aid = "demo_%02d_%s" % (idx + 1, secrets.token_hex(3))
                ts = (base - timedelta(seconds=idx * 7)).isoformat(timespec="seconds")
                doc = {
                    "id": aid, "title": title, "type": type_, "anchor": anchor, "body": body,
                    "keywords": ["테스트", type_] + list(subs),
                    "air_date": today, "clip_id": "DEMO_%02d" % (idx + 1),
                    "breaking": idx in (0, 26),
                    "duration_sec": int(dur), "duration_manual": True, "subtitles": list(subs),
                    "embargo_at": "", "memo": "테스트 기사(더미) — 형식 필터·기사 선택 시험용",
                    "outputs": _clean_outputs({}), "status": status, "review_note": "",
                    "plan_ref": "", "copied_from": "", "author": author, "author_id": "demo_" + author,
                    "is_demo": True, "created_at": ts, "updated_at": ts, "rev": 1,
                }
                _atomic_write(self._article_path(aid), _dump(doc))
                self._changed(f"articles/art_{aid}.json")
                added += 1
            return {"added": added, "existing": 0, "total": self.demo_article_count()}

    def clear_demo_articles(self, actor: dict | None = None) -> dict:
        """테스트 기사 비우기 — is_demo 기사만 지우고 실제 운영 기사는 건드리지 않는다."""
        if actor is not None:
            self._require_admin(actor)
        admin_actor = actor if (actor and has_perm(actor, "article.edit_all")) else \
            {"id": "admin", "name": "관리자", "role": "admin"}
        removed = skipped = 0
        for doc in [d for d in self._iter_articles() if d.get("is_demo")]:
            try:
                self.delete_article(doc["id"], admin_actor)
                removed += 1
            except StoreError:
                skipped += 1
        return {"removed": removed, "skipped": skipped, "remaining": self.demo_article_count()}

    # ------------------------------------------------------------ v2.1.2 예시 기사 50건(가상 울산 지역 방송 뉴스)
    def sample_article_count(self) -> int:
        return sum(1 for d in self._iter_articles() if d.get("is_sample"))

    def seed_demo_samples(self, actor: dict | None = None) -> dict:
        """예시 기사 50건 채우기 — 가상의 울산 지역 방송 뉴스.

        기존 기사·큐시트·CG 의뢰는 지우거나 덮어쓰지 않는다.
        같은 제목의 예시 기사가 이미 있으면 내용만 새 판으로 맞추고(중복 생성 없음),
        새로 만든 기사 중 cue>0 대표 기사는 오늘 기본 뉴스 큐시트에 편성한다.
        CG 의뢰 보드용 예시도 7건(요청·제작중·완료·보류) 넣는다.
        """
        if actor is not None:
            self._require_admin(actor)
        admin_actor = actor if (actor and has_perm(actor, "article.edit_all")) else \
            {"id": "admin", "name": "관리자", "role": "admin"}
        base = datetime.now(KST)
        today = base.strftime("%Y-%m-%d")
        news_id = self.default_program_id()
        cps = float(self._settings.get("read_cps") or DEFAULT_CPS)
        added = refreshed = 0
        docs_by_cue: list[tuple[int, dict]] = []
        with self.lock:
            old_by_title = {}
            for d in self._iter_articles():
                if d.get("is_sample") and d.get("title"):
                    old_by_title.setdefault(d["title"], d)
            had = len(old_by_title)
            for idx, row in enumerate(demo_samples.DEMO_SAMPLES):
                anchor, body = row["anchor"], row["body"]
                air_date = (base + timedelta(days=int(row.get("day") or 0))).strftime("%Y-%m-%d")
                dur = calc_duration_sec(anchor, body, cps)
                ts = (base - timedelta(seconds=idx * 9)).isoformat(timespec="seconds")
                common = {
                    "title": row["title"], "type": row["type"], "anchor": anchor, "body": body,
                    "keywords": list(row.get("keywords") or []), "air_date": air_date,
                    "clip_id": row.get("clip_id") or "", "breaking": bool(row.get("breaking")),
                    "duration_sec": int(dur), "duration_manual": False,
                    "subtitles": list(row.get("subtitles") or []), "embargo_at": "",
                    "memo": row.get("memo") or "", "outputs": _clean_outputs({}),
                    "status": row.get("status") or "approved", "review_note": "",
                    "author": row.get("author") or "기자",
                    "author_id": "sample_author_" + str(row.get("author") or "sample"),
                    "is_demo": False, "is_sample": True,
                }
                old = old_by_title.get(row["title"])
                if old:
                    doc = {**old, **common}
                    keys = ("type", "anchor", "body", "keywords", "air_date", "clip_id", "breaking",
                            "subtitles", "memo", "status", "author", "is_demo", "is_sample")
                    if any(old.get(k) != common.get(k) for k in keys):
                        doc["updated_at"] = ts
                        doc["rev"] = int(old.get("rev", 1)) + 1
                        _atomic_write(self._article_path(old["id"]), _dump(doc))
                        self._changed(f"articles/art_{old['id']}.json")
                        refreshed += 1
                    else:
                        doc = old
                else:
                    aid = "sample_%02d_%s" % (idx + 1, secrets.token_hex(3))
                    doc = {"id": aid, **common, "plan_ref": "", "copied_from": "", "attachments": [],
                           "created_at": ts, "updated_at": ts, "rev": 1}
                    _atomic_write(self._article_path(aid), _dump(doc))
                    self._changed(f"articles/art_{aid}.json")
                    added += 1
                if row.get("cue"):
                    docs_by_cue.append((int(row["cue"]), doc))
        # 오늘 기본 뉴스 큐시트 — 대표 기사만, 이미 담긴 기사는 건너뛴다(기존 편성 보존)
        cue_added = 0
        try:
            cue = self.get_cuesheet(today, news_id, create=False)
        except Exception:
            cue = None
        in_cue = {it.get("article_id") for it in (cue or {}).get("items", [])}
        for _, doc in sorted(docs_by_cue, key=lambda t: t[0]):
            if doc["id"] in in_cue:
                continue
            try:
                self.add_cue_item(today, news_id, doc["id"], admin_actor)
                cue_added += 1
            except Exception:
                pass
        # CG 의뢰 보드 예시(요청·작업중·완료·확인)
        cg_added = 0
        existing_cg_titles = {str(c.get("title") or "") for c in self._iter_cg()}
        samples_by_title = {}
        if docs_by_cue:
            samples_by_title = {d.get("title"): d for d in self._iter_articles() if d.get("is_sample")}
        for (art_idx, type_, title, cg_body, status) in demo_samples.DEMO_CG_SAMPLES:
            if title in existing_cg_titles or art_idx >= len(demo_samples.DEMO_SAMPLES):
                continue
            art = samples_by_title.get(demo_samples.DEMO_SAMPLES[art_idx]["title"])
            if not art:
                continue
            try:
                cg = self.create_cg_request({
                    "article_id": art["id"], "title": title, "type": type_, "body": cg_body,
                    "air_date": today, "news_id": news_id, "deadline": "",
                }, admin_actor)
                if status and status != "요청":
                    try:
                        self.update_cg_request(cg["id"], {"status": status}, admin_actor)
                    except Exception:
                        pass
                cg_added += 1
            except Exception:
                pass
        return {"added": added, "updated": refreshed, "existing": had, "total": self.sample_article_count(),
                "cue_added": cue_added, "cg_added": cg_added, "date": today, "news_id": news_id}

    def clear_demo_samples(self, actor: dict | None = None) -> dict:
        """예시 기사(is_sample)만 지운다 — 실제 운영 기사·테스트 기사 50건은 그대로 둔다."""
        if actor is not None:
            self._require_admin(actor)
        admin_actor = actor if (actor and has_perm(actor, "article.edit_all")) else \
            {"id": "admin", "name": "관리자", "role": "admin"}
        sample_ids = {d["id"] for d in self._iter_articles() if d.get("is_sample")}
        cg_removed = 0
        for cg in list(self._iter_cg()):
            if cg.get("article_id") in sample_ids:
                try:
                    self.delete_cg_request(cg["id"], admin_actor)
                    cg_removed += 1
                except Exception:
                    pass
        removed = skipped = 0
        for doc in [d for d in self._iter_articles() if d.get("is_sample")]:
            try:
                self.delete_article(doc["id"], admin_actor)
                removed += 1
            except StoreError:
                skipped += 1
        return {"removed": removed, "skipped": skipped, "remaining": self.sample_article_count(),
                "cg_removed": cg_removed}

    def auto_seed_samples_once(self) -> int:
        """v2.1.3 — 처음 실행(기사 0건)일 때만 예시 기사 50건·큐시트 10건·CG 7건을 자동으로 1회 채운다.

        * 이미 기사가 있는 DB(실제 기사·옛 데이터)는 건드리지 않는다.
        * 처음 판단한 뒤에는 settings.sample_seeded_once=True 를 저장하므로,
          사용자가 기사를 일부/전부 지우고 앱을 다시 열어도 다시 생겨나지 않는다.
        """
        if self._settings.get("sample_seeded_once"):
            return 0
        added = 0
        with self.lock:
            if next(iter(self._iter_articles()), None) is None:
                res = self.seed_demo_samples()
                added = int(res.get("added") or 0)
            self._settings["sample_seeded_once"] = True
            self._settings["sample_seeded_at"] = now_iso()
            self._save_settings()
        return added

    def auto_seed_demo_if_empty(self) -> int:
        """빈 DB(첫 설치·데모)일 때만 서버 시작 시 테스트 기사 50건을 한 번 채운다."""
        marker = os.path.join(self.data_dir, ".demo_seeded")
        if os.path.exists(marker):
            return 0
        added = 0
        if not self._iter_articles():
            added = self.seed_demo_articles().get("added", 0)
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            with open(marker, "w", encoding="utf-8") as f:
                f.write(now_iso())
        except OSError:
            pass
        return added

    def submit_article(self, article_id: str, actor: dict) -> dict:
        """기자 → 데스크로 송고."""
        with self.lock:
            doc = self.get_article(article_id)
            if not has_perm(actor, "article.edit_all") and doc.get("author_id") != actor.get("id"):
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
        # 알림 — 기사 송고를 뉴스 PD·작성자·데스크에 알린다
        self._notify_article_event("article_submitted", doc, actor, "기사를 송고했습니다")
        return doc

    def review_article(self, article_id: str, decision: str, note: str, actor: dict) -> dict:
        """데스크 승인/반려."""
        self._require_perm(actor, "article.review", "데스크(관리자) 권한이 필요합니다.")
        if decision not in ("approve", "reject"):
            raise ValidationError("decision 은 approve 또는 reject 입니다.")
        with self.lock:
            doc = self.get_article(article_id)
            self._save_revision(doc, actor, reason="review")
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
        if decision == "approve":
            # 알림 — 승인 완료를 작성자·뉴스 PD·데스크에 알린다
            self._notify_article_event("article_approved", doc, actor, "기사를 승인했습니다")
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
            prog = {"id": pid, "name": name, "order": order, "active": True, "air_time": "",
                    "end_time": "", "air_no": ""}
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
                if "end_time" in patch:
                    # BACK-TIMING 목표 종료 시각 — HH:MM:SS · HHMM · HHMMSS
                    digits = "".join(ch for ch in str(patch["end_time"] or "") if ch.isdigit())
                    if digits and len(digits) not in (4, 6):
                        raise ValidationError("목표 종료 시각은 HH:MM:SS 또는 HHmm 로 입력하세요.")
                    if len(digits) == 4:
                        digits = digits + "00"
                    p["end_time"] = digits
                if "air_no" in patch:
                    # UBC-CueSheet 프로그램 코드(CUM_AIRNO, 5자리). 비워 두면 기본 매핑.
                    num = "".join(ch for ch in str(patch["air_no"] or "") if ch.isdigit())
                    if num and len(num) > 5:
                        raise ValidationError("UBC 프로그램 코드는 숫자 5자리 이내입니다.")
                    p["air_no"] = num.zfill(5) if num else ""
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
                "youtube_url": youtube_replay.safe_youtube_url(doc.get("youtube_url")),
            })
        out.sort(key=lambda d: (d["date"], d.get("news_id", "")), reverse=True)
        return out[:limit]

    def _normalize_cue(self, doc: dict) -> dict:
        items = []
        total = 0
        live_total = 0
        skipped_sec = 0
        used = 0
        est_total = 0
        est_used = 0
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
            # v2.1.9 — SKIP(보류) 토글: 상태(status)를 건드리지 않는 비파괴 플래그
            it["skipped"] = bool(it.get("skipped"))
            it["subtitles"] = _clean_subtitles(it.get("subtitles")) if not it["custom"] else []
            it["subtitle_count"] = len(it["subtitles"])
            it["embargo_at"] = str(it.get("embargo_at") or "")
            it["clip_id"] = str(it.get("clip_id") or "")
            # v2.1.8 — E-VCR 클립 사전 지정(지정됨: 객체 / 빈 슬롯: None)
            it["evcr_clip"] = evcr_bridge.clean_cue_clip(it.get("evcr_clip"))
            it["evcr_slot"] = "assigned" if it["evcr_clip"] else "empty"
            it["note"] = str(it.get("note") or "")[:300]
            # v2.2.4 — 항목별 유튜브 다시보기 링크(허용된 유튜브 영상 주소만 남긴다)
            it["youtube_url"] = youtube_replay.safe_youtube_url(it.get("youtube_url"))
            # v2.0.2 UX — 원고 사본(앵커·본문)·원본 기사 판 번호(옛 큐시트에는 없으므로 빈 값 허용)
            it["anchor"] = str(it.get("anchor") or "")[:20000]
            it["body"] = str(it.get("body") or "")[:60000]
            try:
                it["article_rev"] = int(it.get("article_rev") or 0)
            except (TypeError, ValueError):
                it["article_rev"] = 0
            it["article_updated_at"] = str(it.get("article_updated_at") or "")
            if "article_breaking" not in it:
                it["article_breaking"] = bool(it.get("breaking"))
            # v2.0.2 — 기본 틀 빈칸(placeholder) · 형식(fmt) · MIC ON/OFF
            it["placeholder"] = bool(it.get("placeholder")) and it["custom"]
            fmt = str(it.get("fmt") or "").strip()
            if fmt not in CUE_FORMATS:
                fmt = ""
            if not fmt and not it["custom"] and it.get("type") in FORMAT_BY_TYPE:
                fmt = FORMAT_BY_TYPE.get(it.get("type"))
            it["fmt"] = fmt
            it["fmt_label"] = fmt or ("비기사" if it["custom"] else (it.get("type") or ""))
            mic_src = it.get("mic_override") if "mic_override" in it else it.get("mic")
            mic_raw = str(mic_src or "").strip().lower()
            if mic_raw not in ("on", "off"):
                mic_raw = ""
            auto_mic = default_mic(it)
            it["mic_auto"] = auto_mic
            it["mic_override"] = mic_raw
            it["mic"] = mic_raw or auto_mic
            it["mic_on"] = it["mic"] == "on"
            it["mic_manual"] = bool(mic_raw)
            # v2.0 — 표준 아이콘 배지 · FLOAT/BREAK 행
            custom_keys = {c["key"] for c in self._load_custom_icons()}
            it["icons"] = icons.clean_keys(it.get("icons"), custom_keys)
            # v2.1.6 — B4 인쇄지 칸별 이모티콘·방송 기호(문자열 키 목록)
            it["symbols"] = [str(k)[:20] for k in (it.get("symbols") or []) if isinstance(k, str) and str(k).strip()][:12]
            row_kind = str(it.get("row_kind") or "").strip().lower()
            if row_kind not in ITEM_ROW_KINDS:
                row_kind = ""
            is_float = bool(it.get("float")) or row_kind == "float"
            is_break = (bool(it.get("break")) or row_kind == "break"
                        or (it["custom"] and it.get("type") in ("광고", "CM", "브레이크")))
            it["float"] = is_float
            it["break"] = is_break
            it["row_kind"] = "float" if is_float else ("break" if is_break else "")
            it["row_kind_label"] = ROW_KIND_LABELS[it["row_kind"]]
            display = list(it["icons"]) or icons.default_display_icons(
                it["read"], it["audio"], it.get("type", ""), it["custom"])
            if is_float and "float" not in display:
                display.append("float")
            it["icon_badges"] = display[:8]
            try:
                it["duration_sec"] = int(it.get("duration_sec") or 0)
            except (TypeError, ValueError):
                it["duration_sec"] = 0
            it["duration_text"] = mmss(it["duration_sec"])
            # v2.1.9 — SKIP(보류) 행은 누적 방송 시간에서 빠진다(다음 행의 누적 시작이 늘어나지 않음)
            it["start_offset"] = live_total
            it["start_text"] = mmss(live_total)
            # v2.2 — 한국어 낭독 속도 기준 실시간 예상 낭독 시간(공백 제외 글자 수 ÷ 분당 속도)
            try:
                est = calc_duration_sec(it.get("anchor") or "", it.get("body") or "", self.read_cps)
            except Exception:
                est = 0
            it["est_read_sec"] = est
            it["est_read_text"] = mmss(est)
            it["char_count"] = char_count((it.get("anchor") or "") + (it.get("body") or ""))
            total += it["duration_sec"]
            if it["skipped"]:
                skipped_sec += it["duration_sec"]
            else:
                live_total += it["duration_sec"]
            if it["status"] != "SKIP" and not it["float"] and not it["skipped"]:
                used += it["duration_sec"]
                est_used += est
            est_total += est
            items.append(it)
        doc["items"] = items
        doc["total_duration_sec"] = total
        doc["total_duration_text"] = mmss(total)
        doc["used_duration_sec"] = used
        doc["used_duration_text"] = mmss(used)
        doc["skipped_count"] = sum(1 for it in items if it["skipped"])
        doc["skipped_sec"] = skipped_sec
        doc["float_count"] = sum(1 for it in items if it["float"])
        doc["break_count"] = sum(1 for it in items if it["break"])
        doc["article_count"] = sum(1 for it in items if not it["custom"])
        doc["custom_count"] = sum(1 for it in items if it["custom"])
        doc["subtitle_count"] = sum(it["subtitle_count"] for it in items)
        doc["read_cps"] = self.read_cps
        doc["read_cpm"] = int(round(self.read_cps * 60))
        doc["est_read_sec"] = est_total
        doc["est_read_text"] = mmss(est_total)
        doc["used_est_read_sec"] = est_used
        doc["used_est_read_text"] = mmss(est_used)
        doc["breaking_count"] = sum(1 for it in items if it.get("breaking"))
        doc["has_breaking"] = doc["breaking_count"] > 0
        doc["breaking_items"] = [
            {"id": it["id"], "order": it["order"], "title": it["title"], "article_id": it["article_id"]}
            for it in items if it.get("breaking")
        ]
        if not isinstance(doc.get("breaking_event"), dict):
            doc["breaking_event"] = {}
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
        # v2.2.4 — 큐시트 전체(방송) 유튜브 다시보기 링크
        doc["youtube_url"] = youtube_replay.safe_youtube_url(doc.get("youtube_url"))
        doc.setdefault("status", "draft")
        doc.setdefault("locked", False)
        prog = None
        if doc.get("news_id"):
            prog = self.get_program(doc["news_id"])
            if prog:
                doc["news_name"] = prog["name"]
        doc["back_timing"] = compute_back_timing(doc, prog)
        return doc

    def _cue_writable(self, doc: dict, actor: dict) -> None:
        self._require_perm(actor, "cue.edit", "큐시트 편성은 데스크만 할 수 있습니다.")
        if doc.get("locked") or doc.get("status") == "confirmed":
            raise Locked("확정·잠금된 큐시트입니다. 먼저 잠금을 해제하세요.")

    def _cue_snapshot_item(self, art: dict, base: dict | None = None) -> dict:
        base = base or {}
        fmt = str(base.get("fmt") or "").strip()
        # v2.1.7 — 리포트·단신 등 CUE_FORMATS 중 고른 형식은 저장할 때마다 기사 종류로 되돌리지 않고 그대로 둔다
        # (예: B4 편집 패널에서 리포트 기사를 단신으로 바꾼 뒤 비고를 고쳐 저장하면 다시 리포트로 되돌아가던 문제).
        if not fmt or fmt not in CUE_FORMATS:
            fmt = FORMAT_BY_TYPE.get(str(art.get("type") or ""), "")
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
            "evcr_clip": evcr_bridge.clean_cue_clip(base.get("evcr_clip")),
            "note": str(base.get("note", ""))[:300],
            "subtitles": _clean_subtitles(art.get("subtitles")),
            "embargo_at": str(art.get("embargo_at") or ""),
            # v2.2.4 — 항목별 유튜브 다시보기 링크(기존 항목에 있으면 유지, 없으면 원본 기사 링크)
            "youtube_url": youtube_replay.safe_youtube_url(
                base.get("youtube_url") if "youtube_url" in base else art.get("youtube_url")),
            # 기사가 수정되면 _sync_article_to_cuesheets 가 이 사본들을 즉시 맞춘다.
            "anchor": str(art.get("anchor") or ""),
            "body": str(art.get("body") or ""),
            "article_rev": int(art.get("rev") or 1),
            "article_updated_at": str(art.get("updated_at") or ""),
            "article_breaking": bool(art.get("breaking")),
            "fmt": fmt,
            "placeholder": False,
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
        if "icons" in base:
            out["icons"] = list(base.get("icons") or [])
        if "float" in base:
            out["float"] = bool(base.get("float"))
        if "break" in base:
            out["break"] = bool(base.get("break"))
        if "row_kind" in base:
            out["row_kind"] = base.get("row_kind") or ""
        if "mic" in base:
            out["mic"] = str(base.get("mic") or "")
        if "placeholder" in base:
            out["placeholder"] = bool(base.get("placeholder"))
        if "symbols" in base:
            out["symbols"] = [str(k)[:20] for k in (base.get("symbols") or []) if isinstance(k, str)][:12]
        if "evcr_clip" in base:
            out["evcr_clip"] = evcr_bridge.clean_cue_clip(base.get("evcr_clip"))
        if "skipped" in base:
            out["skipped"] = bool(base.get("skipped"))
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
            "evcr_clip": evcr_bridge.clean_cue_clip(raw.get("evcr_clip") if "evcr_clip" in raw else base.get("evcr_clip")),
            "note": str(raw.get("note") or base.get("note") or "")[:300],
            "anchor": str(raw.get("anchor") if "anchor" in raw else base.get("anchor") or "")[:20000],
            "body": str(raw.get("body") if "body" in raw else base.get("body") or "")[:60000],
            "subtitles": [], "embargo_at": "",
            "youtube_url": youtube_replay.safe_youtube_url(
                raw.get("youtube_url") if "youtube_url" in raw else base.get("youtube_url")),
            "fmt": str(raw.get("fmt") if "fmt" in raw else base.get("fmt") or ""),
            "placeholder": bool(raw.get("placeholder") if "placeholder" in raw else base.get("placeholder")),
            "mic": str(raw.get("mic") if "mic" in raw else base.get("mic_override") or ""),
            **self._marks_from({**base, **({"read": raw["read"]} if raw.get("read") in READ_OPTIONS else {}),
                                **({"audio": raw["audio"]} if raw.get("audio") in AUDIO_OPTIONS else {}),
                                **({"prompter": raw["prompter"]} if "prompter" in raw else {}),
                                **({"slate": raw["slate"]} if "slate" in raw else {}),
                                **({"icons": raw["icons"]} if "icons" in raw else {}),
                                **({"float": raw["float"]} if "float" in raw else {}),
                                **({"break": raw["break"]} if "break" in raw else {}),
                                **({"row_kind": raw["row_kind"]} if "row_kind" in raw else {}),
                                **({"symbols": raw["symbols"]} if "symbols" in raw else {}),
                                **({"skipped": raw["skipped"]} if "skipped" in raw else {})}),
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
                            rid = str(raw.get("id") or "").strip()
                            base = old_by_id.get(rid) or {}
                            merged = dict(base)
                            for k in ("title", "type", "duration_sec", "status", "note",
                                      "breaking", "author", "clip_id", "read", "audio",
                                      "prompter", "slate", "icons", "float", "break", "row_kind",
                                      "fmt", "placeholder", "mic", "anchor", "body", "symbols", "evcr_clip",
                                      "skipped", "youtube_url"):
                                if k in raw:
                                    merged[k] = raw[k]
                            if "mic" not in raw:
                                merged["mic"] = base.get("mic_override") or ""
                            item = self._cue_custom_item(merged, base)
                            if rid and rid != item.get("id"):
                                item["id"] = rid   # v2.1.9 — 복제 시 새 id 보존
                            items.append(item)
                        continue  # 이미 지워진 기사는 조용히 제외
                    rid = str(raw.get("id") or "").strip()
                    base = old_by_id.get(rid) or old_by_article.get(article_id) or {}
                    merged = dict(base)
                    for k in ("status", "note", "breaking", "read", "audio", "prompter", "slate",
                              "icons", "float", "break", "row_kind", "fmt", "mic", "symbols", "evcr_clip",
                              "skipped", "youtube_url"):
                        if k in raw:
                            merged[k] = raw[k]
                    if "mic" not in raw:
                        merged.pop("mic", None)
                        if base.get("mic_override"):
                            merged["mic"] = base["mic_override"]
                    if base.get("mic_override") and "mic" not in raw:
                        merged["mic"] = base["mic_override"]
                    if raw.get("duration_sec") not in (None, ""):
                        try:
                            art = {**art, "duration_sec": int(raw["duration_sec"])}
                        except (TypeError, ValueError):
                            pass
                    item = self._cue_snapshot_item(art, merged)
                    if rid and rid != item.get("id"):
                        item["id"] = rid   # v2.1.9 — 복제 시 새 id 보존
                    items.append(item)
            staff = normalize_staff(current)
            staff_in = payload.get("staff")
            if isinstance(staff_in, dict):
                for key in STAFF_FIELDS:
                    if key in staff_in:
                        staff[key] = str(staff_in.get(key) or "").strip()[:STAFF_MAX]
            if not staff["writer"]:
                # 새로 만드는 큐시트는 저장한 사람을 작성자로 남긴다(화면에서 고칠 수 있음)
                staff["writer"] = str(actor.get("name", "") or "")[:STAFF_MAX]
            old_breaking = {it["id"]: bool(it.get("breaking")) for it in current["items"]}
            ev_action = "cue_update"
            ev_title = ""
            ev_item_id = ""
            if items_in is not None:
                for it in items:
                    if it.get("breaking") and not old_breaking.get(it["id"], False):
                        ev_action, ev_title, ev_item_id = "breaking_on", it.get("title", ""), it["id"]
                        break
                if ev_action == "cue_update":
                    now_ids = {it["id"] for it in items if it.get("breaking")}
                    for it in current["items"]:
                        if old_breaking.get(it["id"]) and it["id"] not in now_ids:
                            ev_action, ev_title, ev_item_id = "breaking_clear", it.get("title", ""), it["id"]
                            break
            doc = {
                **current,
                "items": items,
                "staff": staff,
                "title": str(payload.get("title", current.get("title", "")) or "")[:80],
                "target_sec": payload.get("target_sec", current.get("target_sec", 0)),
                "youtube_url": _validate_youtube_url(payload.get("youtube_url", current.get("youtube_url", ""))),
                "status": "draft",
                "locked": False,
                "updated_at": now_iso(),
                "updated_by": actor.get("name", ""),
                "rev": int(current.get("rev", 1)) + 1,
            }
            if ev_action.startswith("breaking"):
                self._set_breaking_event(doc, actor, ev_action, ev_title, ev_item_id,
                                         ev_action == "breaking_on")
            doc = self._normalize_cue(doc)
            _atomic_write(self._cue_path(doc["date"], doc["news_id"]), _dump(doc))
            self._changed(f"cuesheets/cue_{doc['date']}_{doc['news_id']}.json")
            self._emit_cue_event(doc, actor, {"action": ev_action, "title": ev_title,
                                               "item_id": ev_item_id, "breaking": ev_action != "breaking_clear"})
            self.export_after_change(doc["date"], doc["news_id"])
        return doc

    def _emit_event(self, ev: dict) -> None:
        cb = getattr(self, "on_event", None)
        if cb:
            try:
                cb(ev)
            except Exception:
                pass

    def _emit_cue_event(self, doc: dict, actor: dict | None, event: dict | None = None,
                        action: str | None = None) -> dict:
        ev = {"type": "cue_change", "date": doc.get("date"), "news": doc.get("news_id"),
              "rev": doc.get("rev", 1), "at": doc.get("updated_at") or now_iso(),
              "by": (actor or {}).get("name", ""), "action": action or "cue_update",
              "title": "", "item_id": "", "breaking": False}
        if event:
            ev.update({k: v for k, v in event.items() if v is not None})
        self._emit_event(ev)
        return ev

    def _set_breaking_event(self, doc: dict, actor: dict | None, action: str, title: str,
                            item_id: str, breaking: bool) -> dict:
        ev = {"action": action, "at": doc.get("updated_at") or now_iso(),
              "by": (actor or {}).get("name", ""), "title": title or "", "item_id": item_id or "",
              "rev": doc.get("rev", 1), "breaking": bool(breaking),
              "seq": f"{doc.get('rev', 1)}-{int(time.time() * 1000)}"}
        doc["breaking_event"] = ev
        return ev

    def _write_cue(self, doc: dict, actor: dict, event: dict | None = None) -> dict:
        doc["updated_at"] = now_iso()
        doc["updated_by"] = actor.get("name", "")
        doc["rev"] = int(doc.get("rev", 1)) + 1
        action = str((event or {}).get("action") or "cue_update")
        if action.startswith("breaking"):
            self._set_breaking_event(doc, actor, action, (event or {}).get("title", ""),
                                     (event or {}).get("item_id", ""), bool((event or {}).get("breaking")))
        doc = self._normalize_cue(doc)
        _atomic_write(self._cue_path(doc["date"], doc["news_id"]), _dump(doc))
        self._changed(f"cuesheets/cue_{doc['date']}_{doc['news_id']}.json")
        ev = {"action": action, "title": (event or {}).get("title", ""),
              "item_id": (event or {}).get("item_id", ""),
              "breaking": bool((event or {}).get("breaking"))}
        self._emit_cue_event(doc, actor, ev)
        self.export_after_change(doc["date"], doc["news_id"])
        return doc

    def breaking_action(self, date: str, news_id: str | None, payload: dict, actor: dict) -> dict:
        """v2.2 — 속보 삽입·온에어 긴급 교체·속보 해제. 방송 중 잠긴 큐시트에서도 데스크가 즉시 반영한다."""
        if not isinstance(payload, dict):
            raise ValidationError("요청 값이 올바르지 않습니다.")
        if not has_perm(actor, "cue.edit"):
            raise PermissionDenied("큐시트 편성은 데스크만 할 수 있습니다.")
        action = str(payload.get("action") or "insert").strip().lower()
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            items = doc["items"]
            if action in ("clear", "breaking_clear", "release"):
                item_id = str(payload.get("item_id") or payload.get("replace_item_id") or "").strip()
                cleared = []
                if item_id:
                    it = next((x for x in items if x["id"] == item_id), None)
                    if not it:
                        raise NotFound("큐시트 항목을 찾을 수 없습니다.")
                    if it.get("breaking"):
                        it["breaking"] = False
                        cleared.append(it)
                else:
                    for it in items:
                        if it.get("breaking"):
                            it["breaking"] = False
                            cleared.append(it)
                if not cleared:
                    return doc
                last = cleared[-1]
                return self._write_cue(doc, actor, {"action": "breaking_clear", "title": last["title"],
                                                     "item_id": last["id"], "breaking": False})
            if action not in ("insert", "replace"):
                raise ValidationError("속보 동작은 insert(삽입) 또는 replace(긴급 교체)입니다.")
            article_id = str(payload.get("article_id") or "").strip()
            title = ""
            if article_id:
                art = self.get_article(article_id)
                base = {}
                for k in ("read", "audio", "fmt", "mic", "note", "slate", "prompter", "icons"):
                    if k in payload:
                        base[k] = payload[k]
                new_item = self._cue_snapshot_item(art, base)
                if payload.get("read") in READ_OPTIONS:
                    new_item["read"] = payload["read"]
                new_item["breaking"] = True
                if new_item.get("status") not in ITEM_STATUS:
                    new_item["status"] = "대기"
                title = new_item["title"]
            else:
                title = str(payload.get("title") or "").strip()[:120]
                anchor = str(payload.get("anchor") or payload.get("script") or "").strip()[:20000]
                body = str(payload.get("body") or "").strip()[:60000]
                if not title:
                    raise ValidationError("속보 제목을 입력해 주세요.")
                if not anchor and not body:
                    raise ValidationError("속보 앵커 멘트를 입력해 주세요.")
                try:
                    dur = int(payload.get("duration_sec") or 0)
                except (TypeError, ValueError):
                    dur = 0
                if dur <= 0:
                    dur = calc_duration_sec(anchor, body, self.read_cps) or 15
                read = payload.get("read") if payload.get("read") in READ_OPTIONS else "male"
                raw = {"title": title, "type": "기타", "author": str(payload.get("author") or "속보")[:40],
                       "duration_sec": dur, "status": "대기", "breaking": True,
                       "anchor": anchor, "body": body, "fmt": "앵커리드", "read": read, "audio": "a",
                       "prompter": True, "note": str(payload.get("note") or "속보")[:300]}
                new_item = self._cue_custom_item(raw)
                new_item["breaking"] = True
                title = new_item["title"]
            if action == "insert":
                if article_id:
                    items[:] = [x for x in items if x.get("article_id") != article_id]
                pos = payload.get("position", 0)
                try:
                    pos = int(pos)
                except (TypeError, ValueError):
                    pos = 0
                if payload.get("position") is None and payload.get("mode") == "top":
                    pos = 0
                pos = max(0, min(len(items), pos))
                items.insert(pos, new_item)
                action_name = "breaking_insert"
            else:
                target_id = str(payload.get("replace_item_id") or payload.get("item_id") or "").strip()
                if not target_id:
                    raise ValidationError("교체할 기존 행을 선택해 주세요.")
                target_it = next((x for x in items if x["id"] == target_id), None)
                if target_it is None:
                    raise NotFound("교체할 큐시트 항목을 찾을 수 없습니다.")
                if article_id:
                    items[:] = [x for x in items if x is target_it or x.get("article_id") != article_id]
                idx = items.index(target_it)
                old = items[idx]
                if old.get("status") in ITEM_STATUS:
                    new_item["status"] = old["status"]
                # 긴급 교체 카드가 앵커 종류를 따로 고르지 않았으면 기존 행의 VIDEO 설정을 이어받는다
                if not article_id and not payload.get("read") and old.get("read") in READ_OPTIONS:
                    new_item["read"] = old["read"]
                items[idx] = new_item
                action_name = "breaking_replace"
            doc["items"] = items
            return self._write_cue(doc, actor, {"action": action_name, "title": title,
                                                "item_id": new_item["id"], "breaking": True})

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

    def add_cue_items(self, date: str, news_id: str | None, article_ids: list[str], actor: dict,
                      position: int | None = None) -> dict:
        """v2.2 — 선택한 여러 기사를 한 번에 순서대로 편성한다(한 번의 저장·한 번의 되돌리기).

        이미 편성된 기사·없는 기사는 건너뛰고, 남은 기사가 없으면 409(duplicate_item).
        """
        ids = [str(x or "").strip() for x in (article_ids or []) if str(x or "").strip()]
        if not ids:
            raise ValidationError("편성할 기사를 선택해 주세요.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            existing = {it.get("article_id") for it in doc.get("items", []) if it.get("article_id")}
            new_items: list[dict] = []
            seen: set[str] = set()
            for aid in ids:
                if aid in seen or aid in existing:
                    continue
                seen.add(aid)
                try:
                    art = self.get_article(aid)
                except NotFound:
                    continue
                new_items.append(self._cue_snapshot_item(art))
            if not new_items:
                raise Conflict("이미 큐시트에 담긴 기사입니다.", code="duplicate_item")
            if position is None or not str(position).isdigit():
                pos = len(doc["items"])
            else:
                pos = max(0, min(len(doc["items"]), int(position)))
            doc["items"][pos:pos] = new_items
            return self._write_cue(doc, actor)

    def apply_cue_skeleton(self, date: str, news_id: str | None, actor: dict) -> dict:
        """v2.0.2 — 빈 큐시트(0건)에 프로그램별 기본 틀을 채운다. 이미 항목이 있으면 덮어쓰지 않는다."""
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            if doc.get("items"):
                raise Conflict("이미 편성된 항목이 있어 기본 틀을 덮어쓰지 않습니다.", code="not_empty")
            prog = self.get_program(doc.get("news_id") or "") or {}
            skel = build_cue_skeleton(doc.get("news_id"), prog.get("name"))
            items = [self._cue_custom_item(dict(raw)) for raw in skel["items"]]
            doc = {
                **doc, "items": items, "status": "draft", "locked": False,
                "target_sec": doc.get("target_sec") or skel["target_sec"],
                "skeleton_seeded": True, "skeleton_id": skel["key"],
            }
            return self._write_cue(doc, actor)

    def set_item_article(self, date: str, news_id: str | None, item_id: str, article_id: str,
                         actor: dict) -> dict:
        """행(빈칸·기존 행)에 기사를 연결한다 — 제목·소요·기자·기본 배지·누적 시간이 바로 바뀐다."""
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            it = next((x for x in doc["items"] if x["id"] == item_id), None)
            if not it:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            art = self.get_article(article_id)
            if any(x["id"] != item_id and x.get("article_id") == article_id for x in doc["items"]):
                raise Conflict("이미 큐시트에 담긴 기사입니다.", code="duplicate_item")
            base = {"id": it["id"], "status": it.get("status") or "대기",
                    "note": "" if it.get("note") == PLACEHOLDER_NOTE else (it.get("note") or ""),
                    "breaking": bool(it.get("breaking")), "float": bool(it.get("float")),
                    "break": bool(it.get("break")), "row_kind": it.get("row_kind") or "",
                    "skipped": bool(it.get("skipped"))}
            if it.get("icons"):
                base["icons"] = list(it["icons"])
            if it.get("placeholder") and it.get("read") in READ_OPTIONS:
                # 기본 틀 빈칸의 앵커 캐릭터(남/여/투샷)를 기사 연결 뒤에도 그대로 이어받는다
                base["read"] = it["read"]
            if it.get("fmt") in ("스트레이트", "전화", "중계", "자막", "앵커리드"):
                base["fmt"] = it["fmt"]
            if it.get("mic_override"):
                base["mic"] = it["mic_override"]
            new = self._cue_snapshot_item(art, base)
            new["id"] = it["id"]
            new["placeholder"] = False
            doc["items"][doc["items"].index(it)] = new
            return self._write_cue(doc, actor)

    def set_item_format(self, date: str, news_id: str | None, item_id: str, fmt: str, actor: dict) -> dict:
        """v2.0.2 — 행의 형식(구분)을 바꾼다. 기존 type·badge·AUDIO·VIDEO·아이콘과 호환되는 값으로 맞춘다."""
        fmt = str(fmt or "").strip()
        if fmt not in CUE_FORMATS:
            raise ValidationError("형식은 " + "/".join(x or "자동" for x in CUE_FORMATS) + " 중 하나입니다.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            for it in doc["items"]:
                if it["id"] != item_id:
                    continue
                found = True
                it["fmt"] = fmt
                r = str(it.get("read") or "")
                if fmt in FORMAT_AUDIO:
                    it["audio"] = FORMAT_AUDIO[fmt]
                if fmt == "리포트":
                    if r == "":
                        it["read"] = "male_vcr"
                    elif r in ("male", "female", "both"):
                        it["read"] = r + "_vcr"
                elif fmt in ("단신", "스트레이트", "앵커리드"):
                    if r in ("male_vcr", "female_vcr", "both_vcr"):
                        it["read"] = r[:-4]
                    elif r == "vcr":
                        it["read"] = "male"
                if not it.get("custom") and fmt in FORMAT_TYPE:
                    it["type"] = FORMAT_TYPE[fmt]
                key = FORMAT_ICON.get(fmt)
                if key:
                    cur = list(it.get("icons") or [])
                    if key not in cur:
                        cur.append(key)
                        it["icons"] = cur
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor)

    def set_item_mic(self, date: str, news_id: str | None, item_id: str, mic, actor: dict) -> dict:
        """v2.0.2 — MIC ON/OFF 수동 지정(''이면 형식 연동 자동값으로 되돌린다)."""
        if isinstance(mic, bool):
            mic = "on" if mic else "off"
        mic = str(mic or "").strip().lower()
        if mic in ("auto", "default"):
            mic = ""
        if mic not in ("", "on", "off"):
            raise ValidationError("MIC 값은 on/off(또는 자동)입니다.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["mic"] = mic
                    it["mic_override"] = mic
                    found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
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
        if not any(k in patch for k in ("read", "audio", "prompter", "slate", "icons", "float", "break", "row_kind", "mic", "symbols", "skipped")):
            raise ValidationError("바꿀 표시(read·audio·prompter·slate·icons·float·break·mic·skipped)가 없습니다.")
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
                if "icons" in patch:
                    it["icons"] = patch.get("icons")
                if "symbols" in patch:
                    it["symbols"] = [str(k)[:20] for k in (patch.get("symbols") or []) if isinstance(k, str) and str(k).strip()][:12]
                if "skipped" in patch:
                    it["skipped"] = bool(patch.get("skipped"))
                if "mic" in patch:
                    mv = patch.get("mic")
                    if isinstance(mv, bool):
                        mv = "on" if mv else "off"
                    mv = str(mv or "").strip().lower()
                    mv = mv if mv in ("on", "off") else ""
                    it["mic"] = mv
                    it["mic_override"] = mv
                if "float" in patch:
                    it["float"] = bool(patch.get("float"))
                    if "row_kind" not in patch:
                        it["row_kind"] = "float" if it["float"] else ("break" if it.get("break") else "")
                if "break" in patch:
                    it["break"] = bool(patch.get("break"))
                    if "row_kind" not in patch:
                        it["row_kind"] = "float" if it.get("float") else ("break" if it["break"] else "")
                if "row_kind" in patch:
                    rk = str(patch.get("row_kind") or "").strip().lower()
                    if rk not in ITEM_ROW_KINDS:
                        raise ValidationError("행 종류는 '', float, break 중 하나입니다.")
                    it["row_kind"] = rk
                    it["float"] = rk == "float"
                    it["break"] = rk == "break"
                found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor)

    def set_item_icons(self, date: str, news_id: str | None, item_id: str, keys, actor: dict) -> dict:
        """행의 표준 아이콘 배지(5그룹 30종 + 커스텀) 조합을 저장한다."""
        if not isinstance(keys, (list, tuple, str)):
            raise ValidationError("icons 는 키 목록이어야 합니다.")
        custom_keys = {c["key"] for c in self._load_custom_icons()}
        clean = icons.clean_keys(keys, custom_keys)
        raw = [str(k) for k in (keys if isinstance(keys, (list, tuple)) else str(keys).split(",")) if str(k).strip()]
        bad = [k for k in raw if k not in icons.ICON_BY_KEY and k not in custom_keys]
        if bad:
            raise ValidationError("알 수 없는 아이콘입니다: " + ", ".join(bad[:3]))
        return self.set_item_marks(date, news_id, item_id, {"icons": clean}, actor)

    def set_item_flags(self, date: str, news_id: str | None, item_id: str, patch: dict, actor: dict) -> dict:
        """FLOAT(보류·건너뛰기) · BREAK(광고/브레이크) 행 표시를 바꾼다."""
        if not isinstance(patch, dict):
            raise ValidationError("표시 값은 객체여야 합니다.")
        sub = {k: patch[k] for k in ("float", "break", "row_kind", "skipped") if k in patch}
        if not sub:
            raise ValidationError("바꿀 행 종류(float·break·skipped)가 없습니다.")
        return self.set_item_marks(date, news_id, item_id, sub, actor)

    def set_item_evcr_clip(self, date: str, news_id: str | None, item_id: str, clip, actor: dict) -> dict:
        """큐시트 항목의 E-VCR 클립 사전 지정 — clip 이 None/빈 값이면 빈 슬롯으로 비운다."""
        if clip is not None and not isinstance(clip, (dict, str)):
            raise ValidationError("클립 지정 값이 올바르지 않습니다.")
        clean = evcr_bridge.clean_cue_clip(clip)
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            target = None
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["evcr_clip"] = clean
                    target = it
                    found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor, {
                "action": "evcr_clip", "title": target.get("title", ""), "item_id": item_id})

    def toggle_item_breaking(self, date: str, news_id: str | None, item_id: str, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(doc, actor)
            found = False
            target = None
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["breaking"] = not it.get("breaking")
                    target = it
                    found = True
            if not found:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            on = bool(target.get("breaking"))
            return self._write_cue(doc, actor, {
                "action": "breaking_on" if on else "breaking_clear",
                "title": target.get("title", ""), "item_id": target["id"], "breaking": on})

    # ───────────────────────── v2.2.4 — 유튜브 다시보기 링크 ─────────────────────────
    def set_cue_youtube(self, date: str, news_id: str | None, url, actor: dict) -> dict:
        """큐시트 전체(방송) 유튜브 다시보기 링크 저장·수정·삭제(빈 값).

        방송이 끝나 확정·방송완료된 큐시트에도 편집 권한자(cue.edit)는 언제든 링크를 넣고 고칠 수 있다.
        잠금과는 무관하게 허용하되, 권한 검사는 반드시 여기서 한다.
        """
        self._require_perm(actor, "cue.edit", "유튜브 링크는 데스크만 편집할 수 있습니다.")
        clean = _validate_youtube_url(url)
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            doc["youtube_url"] = clean
            return self._write_cue(doc, actor, {"action": "youtube_cue", "title": clean})

    def set_item_youtube(self, date: str, news_id: str | None, item_id: str, url, actor: dict) -> dict:
        """큐시트 항목(리포트·단신 등) 하나의 유튜브 다시보기 링크 저장·수정·삭제(빈 값).

        확정·방송완료된 큐시트에서도 편집 권한자(cue.edit)는 링크만 따로 고칠 수 있다.
        연결된 기사가 있으면 기사 상세의 `youtube_url` 에도 같은 링크가 보인다(article_youtube_url).
        """
        self._require_perm(actor, "cue.edit", "유튜브 링크는 데스크만 편집할 수 있습니다.")
        clean = _validate_youtube_url(url)
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            target = None
            for it in doc["items"]:
                if it["id"] == item_id:
                    it["youtube_url"] = clean
                    target = it
                    break
            if not target:
                raise NotFound("큐시트 항목을 찾을 수 없습니다.")
            return self._write_cue(doc, actor, {
                "action": "youtube_item", "title": target.get("title", ""), "item_id": item_id})

    def _cue_youtube_map(self) -> dict[str, str]:
        """기사별 유튜브 링크 사전 — 큐시트 파일을 한 번씩만 읽어 {article_id: 가장 최근 링크} 를 만든다."""
        out: dict[str, str] = {}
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
            for it in doc.get("items") or []:
                if not isinstance(it, dict):
                    continue
                aid = str(it.get("article_id") or "")
                if not aid or aid in out:
                    continue
                url = youtube_replay.safe_youtube_url(it.get("youtube_url"))
                if url:
                    out[aid] = url
        return out

    def article_youtube_url(self, article_id: str) -> str:
        """기사에 연결된 큐시트 항목들의 유튜브 링크 중 가장 최근 것을 찾는다(없으면 '')."""
        article_id = str(article_id or "").strip()
        if not article_id:
            return ""
        return self._cue_youtube_map().get(article_id, "")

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
        self._emit_cue_event(doc, actor, {"action": "cue_update"})

    def confirm_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_perm(actor, "cue.confirm", "데스크(관리자) 권한이 필요합니다.")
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
            self._require_perm(actor, "cue.complete", "데스크(관리자) 권한이 필요합니다.")
            if not doc["items"]:
                raise ValidationError("기사가 없는 빈 큐시트는 방송 완료로 확정할 수 없습니다.")
            doc["finalized"] = True
            doc["finalized_at"] = now_iso()
            doc["finalized_by"] = actor.get("name", "")
            return self._write_cue(doc, actor)

    def cancel_complete_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_perm(actor, "cue.complete", "데스크(관리자) 권한이 필요합니다.")
            doc["finalized"] = False
            doc["finalized_at"] = ""
            doc["finalized_by"] = ""
            return self._write_cue(doc, actor)

    def unlock_cuesheet(self, date: str, news_id: str | None, actor: dict) -> dict:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            self._require_perm(actor, "cue.edit", "데스크(관리자) 권한이 필요합니다.")
            doc["status"] = "draft"
            doc["locked"] = False
            return self._write_cue(doc, actor)

    # v2.2.1 — 큐시트 작성 완료(confirm)와 분리된 '큐시트 전송': 송출 폴더·XML 파일을 만들고 전송 시각을 기록한다
    def send_cuesheet(self, date: str, news_id: str | None, actor: dict, out_dir: str | None = None) -> dict:
        self._require_perm(actor, "cue.confirm", "데스크(관리자) 권한이 필요합니다.")
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            if not doc.get("items"):
                raise ValidationError("보낼 항목이 없는 빈 큐시트입니다. 먼저 큐시트를 작성하세요.")
            target_dir = out_dir if (out_dir and actor.get("role") == "admin") else None
        res = self.export_cuesheet(date, news_id, out_dir=target_dir)
        files = []
        base_dir = res.get("dir") or ""
        for f in (res.get("files") or []):
            if isinstance(f, dict):
                path = str(f.get("path") or "")
                name = str(f.get("name") or os.path.basename(path))
                rel = ""
                if path and base_dir:
                    try:
                        rel = os.path.relpath(path, base_dir).replace(os.sep, "/")
                    except ValueError:
                        rel = ""
                files.append(rel if rel and not rel.startswith("..") else name)
            else:
                files.append(os.path.basename(str(f)))
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=True)
            doc["sent_at"] = now_iso()
            doc["sent_by"] = actor.get("name", "")
            doc["sent_dir"] = res.get("dir", "")
            doc["sent_files"] = files[:30]
            doc["sent_rev"] = int(doc.get("rev", 1))
            doc = self._normalize_cue(doc)
            _atomic_write(self._cue_path(doc["date"], doc["news_id"]), _dump(doc))
            self._changed(f"cuesheets/cue_{doc['date']}_{doc['news_id']}.json")
            self._emit_cue_event(doc, actor, {"action": "cue_send"})
        return {"cuesheet": doc, "dir": res.get("dir", ""), "files": res.get("files") or []}

    # v2.2.1 — '큐시트 복제하기': 전날 다른 프로그램(프라임뉴스 → 모닝와이드)의 기사/항목을 순서대로 가져온다
    def clone_cuesheet(self, date: str, news_id: str | None, payload: dict, actor: dict) -> dict:
        payload = payload if isinstance(payload, dict) else {}
        from_date_raw = str(payload.get("from_date") or "").strip()
        if not from_date_raw:
            raise ValidationError("원본 큐시트의 날짜를 선택하세요.")
        from_date = parse_date(from_date_raw)
        from_news = self._news_id(str(payload.get("from_news") or "").strip() or None)
        articles_only = payload.get("articles_only", True) is not False
        mode = str(payload.get("mode") or "append").strip().lower()
        if mode not in ("append", "replace"):
            mode = "append"
        with self.lock:
            target = self.get_cuesheet(date, news_id, create=True)
            self._cue_writable(target, actor)
            if from_date == target["date"] and from_news == target.get("news_id"):
                raise ValidationError("지금 보고 있는 큐시트와 같은 날짜·프로그램은 복제할 수 없습니다.")
            try:
                src = self.get_cuesheet(from_date, from_news, create=False)
            except NotFound:
                raise NotFound("선택한 날짜·프로그램의 원본 큐시트가 없습니다.")
            candidates = []
            for it in src.get("items") or []:
                if it.get("placeholder"):
                    continue
                if articles_only and not it.get("article_id"):
                    continue
                if not articles_only and not it.get("article_id") and not str(it.get("title") or "").strip():
                    continue
                candidates.append(it)
            if not candidates:
                raise ValidationError("원본 큐시트에 복사할 기사가 없습니다." if articles_only
                                      else "원본 큐시트에 복사할 항목이 없습니다.")
            cur_aids = {x.get("article_id") for x in target.get("items") if x.get("article_id")}
            seen_aids: set[str] = set()
            new_items: list[dict] = []
            skipped = 0
            for it in candidates:
                aid = str(it.get("article_id") or "")
                if aid:
                    if (mode == "append" and aid in cur_aids) or aid in seen_aids:
                        skipped += 1
                        continue
                    seen_aids.add(aid)
                    art = self.find_article_or_none(aid)
                    if not art:
                        skipped += 1
                        continue
                    ni = self._cue_snapshot_item(art)
                    ni["id"] = "it_" + secrets.token_hex(4)
                    # 방송 실행 상태(SKIP·ON AIR·보류 등)는 초기화
                    ni["status"] = "대기"
                    ni["skipped"] = False
                    ni["breaking"] = False
                    ni["float"] = False
                    new_items.append(ni)
                else:
                    raw = {"type": it.get("type"), "title": it.get("title"),
                           "duration_sec": it.get("duration_sec"), "note": it.get("note"),
                           "read": it.get("read"), "audio": it.get("audio"),
                           "icons": it.get("icons"), "prompter": it.get("prompter"),
                           "anchor": it.get("anchor"), "body": it.get("body"), "fmt": it.get("fmt")}
                    ni = self._cue_custom_item(raw)
                    ni["status"] = "대기"
                    ni["skipped"] = False
                    ni["breaking"] = False
                    new_items.append(ni)
            if not new_items:
                raise Conflict("이미 현재 큐시트에 같은 기사가 모두 편성되어 있습니다." if articles_only
                               else "복사할 새 항목이 없습니다.", code="duplicate_item")
            if mode == "replace":
                target["items"] = new_items
            else:
                target["items"] = list(target.get("items") or []) + new_items
            doc = self._write_cue(target, actor, {"action": "cue_clone"})
        return {"cuesheet": doc, "copied": len(new_items), "skipped": skipped,
                "source": {"date": from_date, "news_id": from_news,
                           "news_name": src.get("news_name", from_news),
                           "articles_only": articles_only, "mode": mode}}

    def delete_cuesheet(self, date: str, news_id: str | None, actor: dict) -> None:
        with self.lock:
            doc = self.get_cuesheet(date, news_id, create=False)
            self._require_perm(actor, "cue.edit", "데스크(관리자) 권한이 필요합니다.")
            if doc.get("locked") or doc.get("status") == "confirmed":
                raise Locked("확정된 큐시트는 삭제할 수 없습니다. 먼저 잠금을 해제하세요.")
            if doc.get("finalized"):
                raise Locked("방송 완료로 확정된 큐시트는 삭제할 수 없습니다. 먼저 [확정 취소]하세요.")
            os.remove(self._cue_path(date, news_id))
            self._add_tombstone(f"cuesheets/cue_{parse_date(date)}_{doc['news_id']}.json", actor)
            self._emit_event({"type": "cue_change", "date": parse_date(date), "news": doc["news_id"],
                              "rev": int(doc.get("rev", 1)) + 1, "at": now_iso(),
                              "by": actor.get("name", ""), "action": "cue_delete", "breaking": False})

    # ------------------------------------------------------------ 프롬프터/송출
    def cuesheet_script(self, date: str, news_id: str | None = None) -> dict:
        """프롬프터·인쇄·뷰어·내보내기 공용 원고.

        v2.0.2 UX — 큐시트 행에 보관한 사본이 아니라 **기사 원본(article_id)의 최신 원고**를 우선한다.
        원본이 사라진 행은 이전 원고를 남기지 않고 빈 원고 + article_missing 표시로 내보낸다.
        """
        cue = self.get_cuesheet(date, news_id, create=False)
        items = []
        offset = 0
        total_all = 0
        for it in cue["items"]:
            art_id = str(it.get("article_id") or "")
            art = self.find_article_or_none(art_id) if art_id else None
            missing = bool(art_id) and art is None
            is_custom = bool(it.get("custom")) or not art_id
            # 소요 시간은 큐시트 행의 값(수동 조정 포함)을 그대로 쓴다 — 기사 수정 시 _sync_article_to_cuesheets 가 맞춘다
            dur = it["duration_sec"]
            if art:
                typ = art.get("type") or it.get("type", "")
                title = art.get("title") or it.get("title", "")
                author = art.get("author") or it.get("author", "")
                clip = art.get("clip_id") or it.get("clip_id", "")
                subs = _clean_subtitles(art.get("subtitles"))
                embargo = str(art.get("embargo_at") or "")
                anchor = str(art.get("anchor") or "")
                body = str(art.get("body") or "")
                art_status = str(art.get("status") or "draft")
                art_rev = int(art.get("rev") or 0)
                art_upd = str(art.get("updated_at") or "")
            else:
                typ = it.get("type", "")
                title = it.get("title", "")
                author = it.get("author", "")
                clip = it.get("clip_id", "")
                subs = [] if (is_custom or missing) else (it.get("subtitles") or [])
                embargo = "" if missing else str(it.get("embargo_at") or "")
                anchor = "" if missing else str(it.get("anchor") or "")
                body = "" if missing else str(it.get("body") or "")
                art_status = ""
                art_rev = 0
                art_upd = ""
            evcr_clip = evcr_bridge.clean_cue_clip(it.get("evcr_clip"))
            items.append({
                "order": it["order"], "item_id": it["id"], "article_id": art_id,
                "title": title,
                "type": typ,
                "badge": "–" if is_custom else badge_for_type(typ),
                "author": author,
                "duration_sec": dur, "duration_text": mmss(dur),
                "start_offset": offset, "start_text": mmss(offset), "status": it["status"],
                "breaking": bool(it.get("breaking")),
                "clip_id": clip,
                "evcr_clip": evcr_clip,
                "evcr_slot": "assigned" if evcr_clip else "empty",
                "note": it.get("note", ""),
                "custom": is_custom,
                "read": it.get("read", ""), "read_label": it.get("read_label", ""),
                "read_short": it.get("read_short", ""),
                "audio": it.get("audio", ""), "audio_text": it.get("audio_text", ""),
                "video_anchor": it.get("video_anchor", ""), "video_vcr": bool(it.get("video_vcr")),
                "prompter": bool(it.get("prompter")), "slate": it.get("slate", ""),
                "icons": it.get("icons") or [], "icon_badges": it.get("icon_badges") or [],
                "symbols": it.get("symbols") or [],
                "float": bool(it.get("float")), "break": bool(it.get("break")),
                "skipped": bool(it.get("skipped")),
                "row_kind": it.get("row_kind", ""), "row_kind_label": it.get("row_kind_label", ""),
                "fmt": it.get("fmt", ""), "fmt_label": it.get("fmt_label", ""),
                "placeholder": bool(it.get("placeholder")),
                "mic": it.get("mic", "off"), "mic_on": bool(it.get("mic_on")),
                "mic_auto": it.get("mic_auto", "off"), "mic_manual": bool(it.get("mic_manual")),
                "subtitles": subs,
                "embargo_at": embargo,
                "anchor": anchor, "body": body,
                "article_status": art_status,
                "article_status_label": ARTICLE_STATUS.get(art_status, art_status) if art_status else "",
                "article_missing": missing,
                "article_rev": art_rev, "article_updated_at": art_upd,
                "est_read_sec": int(it.get("est_read_sec") or 0),
                "est_read_text": it.get("est_read_text", ""),
                "char_count": int(it.get("char_count") or 0),
            })
            total_all += dur
            if not it.get("skipped"):
                offset += dur
        prog = self.get_program(cue.get("news_id") or "") or {}
        return {
            "date": cue["date"], "news_id": cue.get("news_id", ""), "news_name": cue.get("news_name", ""),
            "title": cue.get("title", ""), "status": cue.get("status"),
            "air_time": str(prog.get("air_time") or ""),
            "end_time": str(prog.get("end_time") or ""),
            "board": int(prog.get("board") or 90),
            "staff": cue.get("staff") or normalize_staff(cue),
            "locked": cue.get("locked"), "channel": self._settings["channel_title"],
            "total_duration_sec": total_all, "total_duration_text": mmss(total_all),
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
            "float_count": cue.get("float_count", 0), "break_count": cue.get("break_count", 0),
            "read_cps": cue.get("read_cps", self.read_cps), "read_cpm": cue.get("read_cpm", int(round(self.read_cps * 60))),
            "est_read_sec": cue.get("est_read_sec", 0), "est_read_text": cue.get("est_read_text", "00:00"),
            "used_est_read_sec": cue.get("used_est_read_sec", 0),
            "used_est_read_text": cue.get("used_est_read_text", "00:00"),
            "breaking_count": cue.get("breaking_count", 0), "has_breaking": bool(cue.get("has_breaking")),
            "breaking_items": cue.get("breaking_items") or [],
            "breaking_event": cue.get("breaking_event") or {},
            "back_timing": cue.get("back_timing") or compute_back_timing(cue, prog),
            "items": items, "updated_at": cue.get("updated_at"), "rev": cue.get("rev", 1),
            "content_sig": cue_content_signature(items),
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
            "float_count": script.get("float_count", 0),
            "break_count": script.get("break_count", 0),
            "back_timing": script.get("back_timing") or {},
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
            is_admin = has_perm(actor, "notice.any")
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
            if not has_perm(actor, "notice.any") and doc.get("author_id") != actor.get("id"):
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
                if not has_perm(actor, "planning.edit_all") and it.get("author_id") != actor.get("id"):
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
            if not has_perm(actor, "planning.edit_all") and target.get("author_id") != actor.get("id"):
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
        self._require_perm(actor, "planning.edit_all", "배차 입력은 데스크만 할 수 있습니다.")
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
        self._require_perm(actor, "planning.edit_all", "배차 수정은 데스크만 할 수 있습니다.")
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
        self._require_perm(actor, "planning.edit_all", "배차 삭제는 데스크만 할 수 있습니다.")
        with self.lock:
            doc = self.get_plan(date, create=True)
            before = len(doc["dispatch"])
            doc["dispatch"] = [it for it in doc["dispatch"] if it["id"] != dispatch_id]
            if len(doc["dispatch"]) == before:
                raise NotFound("배차 항목을 찾을 수 없습니다.")
            return self._write_plan(doc, actor)

    # ------------------------------------------------------------ 표준 아이콘 · 커스텀 아이콘 (v2.0)
    def _load_custom_icons(self) -> list[dict]:
        data = _read_json(self.icons_path, None)
        if isinstance(data, dict) and isinstance(data.get("icons"), list):
            return [x for x in data["icons"] if isinstance(x, dict) and x.get("key")]
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict) and x.get("key")]
        return []

    def list_icons(self) -> dict:
        payload = icons.palette_payload(self._load_custom_icons())
        # UBC-CueSheet 두 자리 번호 매핑도 함께 내려준다
        payload["numbers"] = dict(icons.NUMBER_BY_KEY)
        return payload

    def save_custom_icon(self, payload: dict, actor: dict) -> dict:
        """설정 [아이콘 관리] — 커스텀 아이콘(SVG/PNG data URL) 추가·수정 → data/icons.json + data/icons/*."""
        self._require_admin(actor)
        key = str(payload.get("key") or "").strip().lower()
        if not key:
            key = "c_" + secrets.token_hex(3)
        if not re.fullmatch(r"[a-z0-9_]{2,24}", key):
            raise ValidationError("커스텀 아이콘 키는 영문 소문자/숫자/_ 2~24자입니다.")
        if key in icons.ICON_BY_KEY:
            raise Conflict("기본 아이콘 팔레트와 같은 키입니다.", code="builtin_key")
        abbr = str(payload.get("abbr") or "").strip()
        if not (1 <= len(abbr) <= 5):
            raise ValidationError("약어는 1~5자로 입력하세요.")
        label = str(payload.get("label") or abbr).strip()[:40]
        group = str(payload.get("group") or "status").strip()
        if group not in icons.GROUP_BY_KEY:
            group = "status"
        color = str(payload.get("color") or "").strip()
        if color and not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise ValidationError("색은 #RRGGBB 형식입니다.")
        data_url = str(payload.get("data_url") or "").strip()
        svg_text = str(payload.get("svg") or "").strip()
        if not data_url and svg_text:
            if re.search(r"<script|on\w+\s*=|javascript:|<foreignObject", svg_text, re.I):
                raise ValidationError("SVG에 스크립트·이벤트 속성을 넣을 수 없습니다.")
            if not svg_text.lstrip().startswith("<svg"):
                raise ValidationError("SVG 는 <svg 로 시작해야 합니다.")
            import base64
            data_url = "data:image/svg+xml;base64," + base64.b64encode(svg_text.encode("utf-8")).decode("ascii")
        if data_url:
            m = re.match(r"^data:image/(png|jpeg|jpg|webp|svg\+xml);base64,([A-Za-z0-9+/=\s]+)$", data_url)
            if not m:
                raise ValidationError("아이콘은 SVG·PNG·JPG·WEBP 파일이어야 합니다.")
            if len(m.group(2)) > 500_000:
                raise ValidationError("아이콘 파일이 너무 큽니다(약 300KB 이하로 줄여 주세요).")
            if m.group(1) == "svg+xml":
                import base64
                raw = base64.b64decode(re.sub(r"\s", "", m.group(2))).decode("utf-8", "ignore")
                if re.search(r"<script|on\w+\s*=|javascript:|<foreignObject", raw, re.I):
                    raise ValidationError("SVG에 스크립트·이벤트 속성을 넣을 수 없습니다.")
            ext = "jpg" if m.group(1) in ("jpeg", "jpg") else "svg" if m.group(1) == "svg+xml" else m.group(1)
            try:
                import base64
                raw_bytes = base64.b64decode(re.sub(r"\s", "", m.group(2)))
                with open(os.path.join(self.icons_dir, f"{key}.{ext}"), "wb") as f:
                    f.write(raw_bytes)
            except Exception:
                pass
        else:
            raise ValidationError("아이콘 그림(SVG 텍스트 또는 PNG/JPG data URL)을 넣어 주세요.")
        shortcut = str(payload.get("shortcut") or "").strip()[:12]
        with self.lock:
            items = self._load_custom_icons()
            entry = {"key": key, "abbr": abbr, "label": label, "group": group,
                     "color": color or icons.GROUP_BY_KEY[group]["color"], "num": "",
                     "data_url": data_url, "shortcut": shortcut,
                     "created_at": now_iso(), "updated_by": actor.get("name", "")}
            found = False
            for i, old in enumerate(items):
                if old.get("key") == key:
                    entry["created_at"] = old.get("created_at") or entry["created_at"]
                    items[i] = entry
                    found = True
                    break
            if not found:
                items.append(entry)
            _atomic_write(self.icons_path, _dump({"rev": 1, "updated_at": now_iso(), "icons": items}))
            self._changed("icons.json")
        return icons.public_icon(entry, custom=True)

    def delete_custom_icon(self, key: str, actor: dict) -> None:
        self._require_admin(actor)
        with self.lock:
            items = self._load_custom_icons()
            before = len(items)
            items = [x for x in items if x.get("key") != key]
            if len(items) == before:
                raise NotFound("커스텀 아이콘을 찾을 수 없습니다.")
            _atomic_write(self.icons_path, _dump({"rev": 1, "updated_at": now_iso(), "icons": items}))
            for ext in ("svg", "png", "jpg", "webp"):
                try:
                    os.remove(os.path.join(self.icons_dir, f"{key}.{ext}"))
                except FileNotFoundError:
                    pass
            self._changed("icons.json")

    # ------------------------------------------------------------ 단골 템플릿 · 아카이브
    DEFAULT_TEMPLATES = [
        {"id": "tpl_report", "name": "리포트", "category": "기사", "type": "리포트",
         "title": "", "anchor": "", "body": "", "subtitles": [], "keywords": [],
         "note": "앵커 멘트 → 현장 VCR → 마무리. 자막 2줄 권장"},
        {"id": "tpl_brief", "name": "단신", "category": "기사", "type": "단신",
         "title": "", "anchor": "", "body": "", "subtitles": [], "keywords": [],
         "note": "35초 이내 · 자막 1줄 · VCR 없이 앵커 멘트"},
        {"id": "tpl_straight", "name": "스트레이트", "category": "기사", "type": "리포트",
         "title": "", "anchor": "", "body": "", "subtitles": [], "keywords": [],
         "note": "현장 음성 + 인터뷰 1건"},
        {"id": "tpl_weather", "name": "날씨", "category": "기사", "type": "단신",
         "title": "내일의 날씨", "anchor": "내일은 …", "body": "", "subtitles": ["내일 날씨"], "keywords": ["날씨"],
         "note": "기상 정보 · 자막에 최고/최저기온"},
        {"id": "tpl_vod", "name": "오늘의 영상", "category": "비기사", "type": "영상",
         "title": "오늘의 영상", "anchor": "", "body": "", "subtitles": [], "keywords": [],
         "note": "완제품 VCR · 30초"},
    ]

    def _load_templates(self) -> dict:
        data = _read_json(self.templates_path, None)
        if not isinstance(data, dict) or not isinstance(data.get("templates"), list) or not data["templates"]:
            data = {"rev": 1, "updated_at": now_iso(),
                    "templates": [dict(t) for t in self.DEFAULT_TEMPLATES]}
            _atomic_write(self.templates_path, _dump(data))
        return data

    def list_templates(self) -> list[dict]:
        return [dict(t) for t in self._load_templates()["templates"]]

    def save_template(self, payload: dict, actor: dict) -> dict:
        self._require_perm(actor, "templates.manage", "템플릿 관리는 데스크만 할 수 있습니다.")
        name = str(payload.get("name") or "").strip()
        if not (1 <= len(name) <= 30):
            raise ValidationError("템플릿 이름은 1~30자입니다.")
        tpl = {
            "id": str(payload.get("id") or "").strip() or "tpl_" + secrets.token_hex(4),
            "name": name, "category": str(payload.get("category") or "기사")[:20],
            "type": str(payload.get("type") or "리포트") if payload.get("type") in ARTICLE_TYPES else "리포트",
            "title": str(payload.get("title") or "")[:200],
            "anchor": str(payload.get("anchor") or "")[:20000],
            "body": str(payload.get("body") or "")[:60000],
            "subtitles": _clean_subtitles(payload.get("subtitles")),
            "keywords": _clean_tags(payload.get("keywords"), 12, 30),
            "note": str(payload.get("note") or "")[:300],
            "updated_at": now_iso(), "updated_by": actor.get("name", ""),
        }
        with self.lock:
            data = self._load_templates()
            rows = data["templates"]
            for i, old in enumerate(rows):
                if old.get("id") == tpl["id"]:
                    rows[i] = tpl
                    break
            else:
                rows.append(tpl)
            data["rev"] = int(data.get("rev", 1)) + 1
            data["updated_at"] = now_iso()
            _atomic_write(self.templates_path, _dump(data))
            self._changed("templates.json")
        return tpl

    def delete_template(self, tpl_id: str, actor: dict) -> None:
        self._require_perm(actor, "templates.manage", "템플릿 관리는 데스크만 할 수 있습니다.")
        with self.lock:
            data = self._load_templates()
            before = len(data["templates"])
            data["templates"] = [t for t in data["templates"] if t.get("id") != tpl_id]
            if len(data["templates"]) == before:
                raise NotFound("템플릿을 찾을 수 없습니다.")
            data["rev"] = int(data.get("rev", 1)) + 1
            data["updated_at"] = now_iso()
            _atomic_write(self.templates_path, _dump(data))
            self._changed("templates.json")

    def archive_search(self, q: str = "", date_from: str = "", date_to: str = "",
                       type_: str = "", limit: int = 50, actor: dict | None = None) -> list[dict]:
        """연도별 아카이브 검색 — 기간(date_from~date_to)과 검색어로 기사 양식을 찾는다."""
        return self.list_articles(q=q, date_from=date_from, date_to=date_to, type_=type_,
                                  limit=limit, actor=actor)

    # ------------------------------------------------------------ 보도자료·와이어 수신함
    def _inbox_path(self, inbox_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_\-]{4,64}", inbox_id or ""):
            raise ValidationError("잘못된 수신함 ID입니다.")
        return os.path.join(self.inbox_dir, f"in_{inbox_id}.json")

    def list_inbox(self, limit: int = 200) -> list[dict]:
        out = []
        try:
            names = sorted(os.listdir(self.inbox_dir), reverse=True)
        except FileNotFoundError:
            return out
        for name in names:
            if not (name.startswith("in_") and name.endswith(".json")):
                continue
            doc = _read_json(os.path.join(self.inbox_dir, name), None)
            if isinstance(doc, dict) and doc.get("id"):
                out.append(doc)
        out.sort(key=lambda d: d.get("received_at") or d.get("created_at") or "", reverse=True)
        return out[:limit]

    def add_inbox(self, payload: dict, actor: dict) -> dict:
        self._require_perm(actor, "inbox.add", "수신함에 넣을 권한이 없습니다.")
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValidationError("제목을 입력해 주세요.")
        body = str(payload.get("body") or "").strip()[:60000]
        source = str(payload.get("source") or "수동").strip()[:20]
        received = str(payload.get("received_at") or "").strip()[:32] or now_iso()
        with self.lock:
            inbox_id = id_from_time("in")
            doc = {
                "id": inbox_id, "source": source, "sender": str(payload.get("sender") or "")[:80],
                "title": title[:200], "body": body, "link": str(payload.get("link") or "")[:300],
                "received_at": received, "status": "새글", "article_id": "",
                "created_at": now_iso(), "created_by": actor.get("name", ""), "updated_at": now_iso(),
            }
            _atomic_write(self._inbox_path(inbox_id), _dump(doc))
            self._changed(f"inbox/in_{inbox_id}.json")
        return doc

    def update_inbox(self, inbox_id: str, patch: dict, actor: dict) -> dict:
        with self.lock:
            doc = _read_json(self._inbox_path(inbox_id), None)
            if not isinstance(doc, dict):
                raise NotFound("수신함 항목을 찾을 수 없습니다.")
            if "status" in patch and patch["status"] in ("새글", "기사화", "보관"):
                doc["status"] = patch["status"]
            for key, limit in (("title", 200), ("body", 60000), ("sender", 80), ("source", 20)):
                if key in patch:
                    doc[key] = str(patch.get(key) or "")[:limit]
            doc["updated_at"] = now_iso()
            doc["updated_by"] = actor.get("name", "")
            _atomic_write(self._inbox_path(inbox_id), _dump(doc))
            self._changed(f"inbox/in_{inbox_id}.json")
        return doc

    def delete_inbox(self, inbox_id: str, actor: dict) -> None:
        doc = _read_json(self._inbox_path(inbox_id), None)
        if not isinstance(doc, dict):
            raise NotFound("수신함 항목을 찾을 수 없습니다.")
        if not has_perm(actor, "inbox.manage") and doc.get("created_by") != actor.get("name"):
            raise PermissionDenied("수신함 항목은 데스크나 올린 사람만 지울 수 있습니다.")
        try:
            os.remove(self._inbox_path(inbox_id))
        except FileNotFoundError:
            pass
        self._add_tombstone(f"inbox/in_{inbox_id}.json", actor)

    def inbox_to_article(self, inbox_id: str, actor: dict) -> dict:
        """수신함 한 건 → 새 기사 초안(출처·수신 시각은 기획 메모에 남긴다)."""
        if not has_perm(actor, "article.create"):
            raise PermissionDenied("기사를 작성할 권한이 없습니다.")
        with self.lock:
            doc = _read_json(self._inbox_path(inbox_id), None)
            if not isinstance(doc, dict):
                raise NotFound("수신함 항목을 찾을 수 없습니다.")
            if doc.get("article_id") and self.find_article_or_none(doc["article_id"]):
                raise Conflict("이미 기사 초안으로 전환한 항목입니다.", code="already_converted")
            memo = f"출처: {doc.get('source', '')} / {doc.get('sender', '') or '—'} · 수신 {doc.get('received_at', '')}"[:500]
            article = self.create_article({
                "title": doc.get("title", ""), "type": "리포트", "anchor": "",
                "body": doc.get("body", ""), "keywords": [doc.get("source") or "보도자료"],
                "air_date": datetime.now(KST).strftime("%Y-%m-%d"), "memo": memo, "plan_ref": "",
            }, actor)
            doc["status"] = "기사화"
            doc["article_id"] = article["id"]
            doc["updated_at"] = now_iso()
            doc["updated_by"] = actor.get("name", "")
            _atomic_write(self._inbox_path(inbox_id), _dump(doc))
            self._changed(f"inbox/in_{inbox_id}.json")
        return {"inbox": doc, "article": article}

    def fetch_inbox_imap(self, actor: dict) -> dict:
        """(선택) 중계서버 메일함에서 최신 보도자료를 읽어 수신함에 넣는다(읽기 전용).

        비밀번호는 환경변수 NEWSDESK_INBOX_PASSWORD 로만 받는다(설정·깃에 저장하지 않음).
        """
        self._require_perm(actor, "inbox.add", "수신함에 넣을 권한이 없습니다.")
        cfg = self._settings.get("inbox") or {}
        host = str(cfg.get("imap_host") or "").strip()
        user = str(cfg.get("imap_user") or "").strip()
        password = os.environ.get("NEWSDESK_INBOX_PASSWORD", "")
        if not (cfg.get("imap_enabled") and host and user and password):
            raise ValidationError("메일 수신함 설정이 필요합니다(호스트·계정 + 환경변수 NEWSDESK_INBOX_PASSWORD).")
        import imaplib
        import email
        from email.header import decode_header
        added = []
        try:
            conn = imaplib.IMAP4_SSL(host, int(cfg.get("imap_port") or 993), timeout=15)
            conn.login(user, password)
            conn.select("INBOX", readonly=True)
            typ, data = conn.search(None, "UNSEEN")
            ids = (data[0].split() if data and data[0] else [])[-10:]
            for num in reversed(ids):
                _, msg_data = conn.fetch(num, "(RFC822)")
                msg = email.message_from_bytes(msg_data[0][1])
                def _dec(v):
                    out = ""
                    for part, enc in decode_header(v or ""):
                        out += part.decode(enc or "utf-8", "ignore") if isinstance(part, bytes) else part
                    return out
                subject = _dec(msg.get("Subject"))
                sender = _dec(msg.get("From"))
                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore")
                            break
                else:
                    body = msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "ignore")
                if any(x.get("title") == subject[:200] for x in self.list_inbox(200)):
                    continue
                added.append(self.add_inbox({"source": "메일", "sender": sender, "title": subject,
                                              "body": body[:60000], "received_at": msg.get("Date", "")}, actor))
            conn.logout()
        except Exception as exc:
            raise ValidationError(f"메일함을 읽지 못했습니다: {exc}")
        return {"ok": True, "added": len(added), "items": added}

    # ------------------------------------------------------------ 확장 슬롯 JSON 훅 · 스냅샷 · 뷰어 체크
    def hooks_livecg(self, date: str, news_id: str | None = None) -> dict:
        """LiveCG Studio 자막 연동 훅 — 현재 큐시트 자막·수퍼(JSON)."""
        cue = self.get_cuesheet(date, news_id, create=False)
        items = []
        for it in cue.get("items", []):
            items.append({
                "order": it.get("order"), "item_id": it.get("id"), "news_id": it.get("article_id") or "",
                "title": it.get("title", ""), "status": it.get("status", ""),
                "supers": [{"text": s, "type": "lower3", "dur_sec": 5} for s in (it.get("subtitles") or [])],
                "cg_set": "basic",
            })
        return {
            "date": cue.get("date"), "program": cue.get("news_name", ""),
            "news_id": cue.get("news_id", ""), "title": cue.get("title", ""),
            "updated_at": cue.get("updated_at"), "items": items,
        }

    def record_livecg_ack(self, payload: dict, actor: dict) -> dict:
        entry = {"at": now_iso(), "by": actor.get("name", ""),
                 "order": int(payload.get("order") or 0), "status": str(payload.get("status") or "")[:30]}
        with self.lock:
            data = _read_json(self.hook_acks_path, None)
            rows = data if isinstance(data, list) else []
            rows.insert(0, entry)
            _atomic_write(self.hook_acks_path, _dump(rows[:500]))
        return {"ok": True, "ack": entry}

    def hooks_shorts(self, date: str, news_id: str | None = None) -> dict:
        """Shortmaker 쇼츠 연동 훅 — 기사별 쇼츠 원고·자막·해시태그(JSON)."""
        script = self.cuesheet_script(date, news_id)
        out_items = []
        for it in script.get("items", []):
            art = self.find_article_or_none(it.get("article_id") or "") or {}
            outs = _clean_outputs(art.get("outputs"))
            out_items.append({
                "order": it.get("order"), "article_id": it.get("article_id") or "",
                "title": it.get("title", ""), "type": it.get("type", ""),
                "author": it.get("author", ""), "clip_id": it.get("clip_id", ""),
                "subtitles": it.get("subtitles") or [],
                "anchor": art.get("anchor", ""), "body": art.get("body", ""),
                "shorts": outs["shorts"], "web": outs["web"], "sns": outs["sns"],
            })
        return {"date": script["date"], "news_id": script.get("news_id", ""),
                "news_name": script.get("news_name", ""), "updated_at": script.get("updated_at"),
                "items": out_items}

    # ---- 비상 스냅샷 (방송 10분 전 자동 / [지금 스냅샷] 수동)
    def _snapshot_logo_url(self, docs_dir: str | None) -> str:
        if not docs_dir:
            return ""
        for name in ("ubc_wordmark_dark.png", "ubc_logo.png"):
            path = os.path.join(docs_dir, "assets", name)
            if os.path.isfile(path):
                import base64
                with open(path, "rb") as f:
                    return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
        return ""

    @staticmethod
    def _snap_name(news_name: str) -> str:
        safe = re.sub(r"[^0-9A-Za-z가-힣_-]+", "", str(news_name or "뉴스"))[:24] or "뉴스"
        return safe

    def create_snapshot(self, date: str, news_id: str | None, actor: dict, trigger: str = "manual",
                        docs_dir: str | None = None) -> dict:
        """현재 큐시트 + 전체 원고를 로컬 JSON · 인쇄용 B4 HTML 로 스냅샷 보관한다."""
        self._require_perm(actor, "cue.snapshot", "스냅샷은 데스크만 만들 수 있습니다.")
        with self.lock:
            cue = self.get_cuesheet(date, news_id, create=False)
            if not cue.get("items"):
                raise ValidationError("편성된 항목이 없는 빈 큐시트는 스냅샷을 만들 수 없습니다.")
            script = self.cuesheet_script(date, news_id)
            articles = {}
            for it in script.get("items", []):
                aid = it.get("article_id") or ""
                if aid and aid not in articles:
                    art = self.find_article_or_none(aid)
                    if art:
                        articles[aid] = art
            created_at = now_iso()
            dt = datetime.now(KST)
            base = f"{str(date).replace('-', '')}_{self._snap_name(cue.get('news_name'))}_{dt.strftime('%H%M')}"
            json_path = os.path.join(self.snapshots_dir, base + ".json")
            suffix = 2
            while os.path.exists(json_path):
                base = f"{str(date).replace('-', '')}_{self._snap_name(cue.get('news_name'))}_{dt.strftime('%H%M')}_{suffix}"
                json_path = os.path.join(self.snapshots_dir, base + ".json")
                suffix += 1
            html_path = os.path.join(self.snapshots_dir, base + ".html")
            snapshot = {"name": base, "date": date, "news_id": cue.get("news_id", ""),
                        "news_name": cue.get("news_name", ""), "created_at": created_at,
                        "trigger": trigger, "created_by": actor.get("name", ""),
                        "script": script, "articles": articles}
            _atomic_write(json_path, _dump(snapshot))
            html = self._render_snapshot_html(script, articles, created_at, trigger,
                                              self._snapshot_logo_url(docs_dir))
            _atomic_write(html_path, html)
            self._prune_snapshots()
            self._changed(f"snapshots/{base}.json")
        return {"ok": True, "name": base, "json_path": json_path, "html_path": html_path,
                "created_at": created_at, "trigger": trigger, "items": len(script.get("items") or []),
                "articles": len(articles)}

    def _prune_snapshots(self) -> None:
        days = int(self._settings.get("snapshot_keep_days") or 30)
        cutoff = datetime.now(KST) - timedelta(days=days)
        try:
            names = os.listdir(self.snapshots_dir)
        except FileNotFoundError:
            return
        for name in names:
            path = os.path.join(self.snapshots_dir, name)
            try:
                m = os.path.getmtime(path)
                if datetime.fromtimestamp(m, KST) < cutoff:
                    os.remove(path)
            except OSError:
                pass

    def list_snapshots(self, limit: int = 50) -> list[dict]:
        out = []
        try:
            names = sorted(os.listdir(self.snapshots_dir), reverse=True)
        except FileNotFoundError:
            return out
        for name in names:
            if not name.endswith(".json"):
                continue
            doc = _read_json(os.path.join(self.snapshots_dir, name), None)
            if isinstance(doc, dict):
                base = name[:-5]
                out.append({"name": base, "date": doc.get("date"), "news_id": doc.get("news_id"),
                            "news_name": doc.get("news_name"), "created_at": doc.get("created_at"),
                            "trigger": doc.get("trigger"), "created_by": doc.get("created_by"),
                            "items": len((doc.get("script") or {}).get("items") or []),
                            "html_exists": os.path.isfile(os.path.join(self.snapshots_dir, base + ".html"))})
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _render_snapshot_html(script: dict, articles: dict, created_at: str, trigger: str,
                              logo_url: str = "") -> str:
        """인쇄용 B4(257×364mm, 28줄) 비상 스냅샷 HTML — 외부 자원 없이 자기완결."""
        import html as _html
        e = lambda t: _html.escape(str(t or ""))
        rows = list(script.get("items") or [])
        chunks = [rows[i:i + 28] for i in range(0, len(rows), 28)] or [[]]
        st = script.get("staff") or {}
        logo = (f'<img src="{logo_url}" alt="UBC">' if logo_url else '<b class="lg">UBC</b>')

        def tr(it):
            if not it:
                return '<tr class="blank"><td></td><td>:</td><td>:</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr>'
            icons = " ".join(str(x).upper() for x in (it.get("icon_badges") or []))
            return (f'<tr class="{"skip" if it.get("status") == "SKIP" else ""} {"float" if it.get("float") else ""}">'
                    f'<td class="c">{int(it.get("order") or 0):02d}</td><td class="c">{e(it.get("duration_text"))}</td>'
                    f'<td class="c">{e(it.get("start_text"))}</td><td class="t"><b>{e(it.get("title"))}</b>'
                    f'{" <i>" + e(icons) + "</i>" if icons else ""}</td>'
                    f'<td class="c">{e(it.get("read_short"))}</td><td class="c">{e(it.get("audio_text"))}</td>'
                    f'<td class="c">{e(it.get("author"))}</td><td>{e(it.get("note"))}</td>'
                    f'<td class="c">{"P" if it.get("prompter") else ""}</td><td class="c">{e(it.get("slate"))}</td></tr>')

        pages = []
        for idx, chunk in enumerate(chunks, start=1):
            body_rows = "".join(tr(x) for x in chunk)
            blanks = "".join(tr(None) for _ in range(28 - len(chunk)))
            pages.append(f'''<article class="page"><header><div class="brand">{logo}<div><h1>UBC 울산방송 · {e(script.get("news_name"))}</h1>
<div class="sub">비상 스냅샷 ({e(trigger)}) · 목표 종료 {e((script.get("back_timing") or {}).get("target_end"))} · 생성 {e(created_at)}</div></div></div>
<div class="meta">MC: {e(st.get("anchor") or "-")} · TD: {e(st.get("td") or "-")} · PD: {e(st.get("pd") or "-")} · 총 {e(script.get("total_duration_text"))} · Page {idx}/{len(chunks)}</div></header>
<table><thead><tr><th>NO</th><th>소요</th><th>시작</th><th>제목</th><th>VIDEO</th><th>AUDIO</th><th>기자</th><th>비고</th><th>P</th><th>S</th></tr></thead><tbody>{body_rows}{blanks}</tbody></table></article>''')
        return ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>UBC 비상 스냅샷 ' + e(script.get("date")) + ' ' + e(script.get("news_name")) + '</title><style>'
                '@page{size:257mm 364mm;margin:10mm}*{box-sizing:border-box}body{margin:0;background:#e5e7eb;font-family:"Noto Sans KR",sans-serif;color:#111827}'
                '.page{width:257mm;min-height:364mm;margin:8mm auto;padding:8mm;background:#fff;page-break-after:always}'
                'header{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #111827;padding-bottom:7px;margin-bottom:8px}'
                '.brand{display:flex;gap:10px;align-items:center}.brand img{height:32px}.brand h1{font-size:20px;margin:0}.sub{font-size:11.5px;color:#475569}.meta{font-size:11.5px;color:#334155}'
                'table{width:100%;border-collapse:collapse;font-size:12.5px}th,td{border:1px solid #cbd5e1;padding:4px 5px;height:32px}th{background:#f1f5f9;font-size:12px}'
                '.c{text-align:center}.t b{font-weight:700}.t i{font-style:normal;color:#1d4ed8;font-size:10px;margin-left:5px}tr.blank td{color:#94a3b8}tr.float td{background:#fff7ed}tr.skip td{opacity:.45}'
                '@media print{body{background:#fff}.page{margin:0;width:auto;min-height:0;padding:0}}</style></head><body>' + "".join(pages) + '</body></html>')

    def check_auto_snapshots(self, now: datetime | None = None, docs_dir: str | None = None) -> list[dict]:
        """방송 시작 N분 전(기본 10분) 프로그램별 자동 스냅샷을 만든다(중복 생성 안 함)."""
        if not self._settings.get("auto_snapshot", True):
            return []
        now = now or datetime.now(KST)
        minutes_before = int(self._settings.get("snapshot_min_before") or 10)
        state = _read_json(self.snapshot_state_path, {})
        state = state if isinstance(state, dict) else {}
        made = []
        actor = {"id": "auto", "name": "자동 스냅샷", "role": "admin"}
        for prog in self.list_programs():
            digits = "".join(ch for ch in str(prog.get("air_time") or "") if ch.isdigit())
            if len(digits) < 4:
                continue
            hh, mm = int(digits[:2]), int(digits[2:4])
            if not (0 <= hh < 24 and 0 <= mm < 60):
                continue
            start = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            trigger_at = start - timedelta(minutes=minutes_before)
            key = f"{now.strftime('%Y-%m-%d')}_{prog['id']}_{digits[:4]}"
            if key in state:
                continue
            if not (trigger_at <= now < start):
                continue
            try:
                date = now.strftime("%Y-%m-%d")
                cue = self.get_cuesheet(date, prog["id"], create=False)
            except StoreError:
                continue
            if not cue.get("items"):
                continue
            res = self.create_snapshot(date, prog["id"], actor, trigger="auto", docs_dir=docs_dir)
            state[key] = res["created_at"]
            _atomic_write(self.snapshot_state_path, _dump(state))
            made.append(res)
        return made

    # ---- 태블릿 뷰어 체크·메모 (큐시트 원본은 건드리지 않는다)
    def _load_checks(self) -> dict:
        data = _read_json(self.checks_path, None)
        if not isinstance(data, dict) or not isinstance(data.get("boards"), dict):
            data = {"rev": 1, "updated_at": now_iso(), "boards": {}}
        return data

    def viewer_state(self, date: str, news_id: str | None = None) -> dict:
        date = parse_date(date)
        cue = self.get_cuesheet(date, news_id, create=False)
        news_id = cue.get("news_id") or self._news_id(news_id)
        key = f"{date}_{news_id}"
        data = self._load_checks()
        board = data["boards"].get(key) or {}
        return {"date": date, "news_id": news_id, "checks_rev": int(data.get("rev", 1)),
                "checks": board, "cuesheet": cue,
                "back_timing": cue.get("back_timing") or compute_back_timing(cue, self.get_program(news_id)),
                "server_time": now_iso()}

    def set_viewer_check(self, date: str, news_id: str | None, item_id: str, patch: dict, actor: dict) -> dict:
        date = parse_date(date)
        cue = self.get_cuesheet(date, news_id, create=False)
        if not any(it.get("id") == item_id for it in cue.get("items", [])):
            raise NotFound("큐시트 항목을 찾을 수 없습니다.")
        news_id = cue.get("news_id") or self._news_id(news_id)
        key = f"{date}_{news_id}"
        with self.lock:
            data = self._load_checks()
            board = data["boards"].setdefault(key, {})
            cur = board.get(item_id) or {}
            stamp = now_iso()
            if "checked" in patch:
                cur["checked"] = bool(patch.get("checked"))
                if cur["checked"]:
                    cur["checked_by"] = actor.get("name", "")
                    cur["checked_at"] = stamp
                else:
                    cur["checked_by"] = ""
                    cur["checked_at"] = ""
            if "memo" in patch:
                cur["memo"] = str(patch.get("memo") or "").strip()[:80]
                cur["memo_by"] = actor.get("name", "")
                cur["memo_at"] = stamp
            cur["updated_at"] = stamp
            board[item_id] = cur
            data["rev"] = int(data.get("rev", 1)) + 1
            data["updated_at"] = stamp
            _atomic_write(self.checks_path, _dump(data))
            self._changed("checks.json")
        return {"ok": True, "item_id": item_id, "check": cur, "checks_rev": data["rev"]}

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
        keys = ["users.json", "deleted.json", "branding.json", "programs.json", "locks.json", "notifications.json"]
        for folder, prefix in ((self.articles_dir, "articles/art_"),
                               (self.cuesheets_dir, "cuesheets/cue_"),
                               (self.notices_dir, "notices/notice_"),
                               (self.planning_dir, "planning/pla_"),
                               (self.cg_dir, "cg_requests/cg_")):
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

    def _require_perm(self, actor: dict, perm: str, message: str = "") -> None:
        if not has_perm(actor, perm):
            raise PermissionDenied(message or "이 작업을 할 권한이 없습니다.")

    def roles_payload(self) -> list[dict]:
        out = []
        for key, meta in ROLES.items():
            out.append({"key": key, "label": meta["label"], "desc": meta["desc"],
                        "perms": sorted(p for p in ROLE_PERMS.get(key, set()) if p != "*")})
        return out

    def permissions_catalog(self) -> list[dict]:
        return [dict(p) for p in PERMISSION_CATALOG]

    def _changed(self, key: str) -> None:
        self.change_count = int(getattr(self, "change_count", 0)) + 1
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
            "cg_requests": len(self._iter_cg()),
            "samples": self.sample_article_count(),
            "demo_articles": self.demo_article_count(),
            "attachments": len([n for n in os.listdir(self.attachments_dir) if n.startswith("att_") and not n.endswith(".tmp")]) if os.path.isdir(self.attachments_dir) else 0,
            "users": len(self.list_users(include_admin=True)),
        }
