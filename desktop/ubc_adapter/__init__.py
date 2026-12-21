# -*- coding: utf-8 -*-
"""UBC-CueSheet 송출 어댑터 (v2.0 · 사내 연동은 설정/환경변수로만).

Auto-News 큐시트(broadcast_doc)를 UBC-CueSheet 모델(CUE_MAST · CUE_DETAIL 상당)로
변환해 모의 DB(`data/ubc_mock_db.json`)에 저장하고, 방송완료 확정(CUM_DELFLAG=5 ·
ART_ONAIR=1)과 소니·MaxNine XML 저장을 수행한다.

사내 전용 값(Oracle 계정·DSN·실제 송출 경로)은 코드에 넣지 않는다.
  UBC_MODE=mock|oracle, UBC_ORACLE_USER, UBC_ORACLE_PASSWORD, UBC_ORACLE_DSN,
  UBC_SONY_DIR, UBC_SCH_DIR, UBC_EXPORT_DIR  (환경변수 또는 설정 화면의 ubc 값)
"""
from __future__ import annotations

import os
from datetime import datetime

try:  # 패키지로도, desktop/ 를 sys.path 에 넣고 단독으로도 쓴다
    from . import codes
    from .mock_repo import MockRepo
except ImportError:  # pragma: no cover
    import codes  # type: ignore
    from mock_repo import MockRepo  # type: ignore

DEFAULT_PROGRAM_MAP = {
    "news1": "00001", "news2": "00002", "news3": "00003", "news4": "00005",
}

# CueSheet v1.0.2 기본 MaxNine 프로그램명 (공개 저장소에는 예시 매핑만 둔다)
DEFAULT_MAXNINE_NAMES = {
    "00001": "아침뉴스", "00002": "뉴스투데이", "00003": "뉴스라인",
    "00004": "헤드라인", "00005": "프라임뉴스", "00006": "뉴스(밤)",
}


def _digits8(date: str) -> str:
    return "".join(ch for ch in str(date or "") if ch.isdigit())[:8]


def _slash_date(date: str) -> str:
    d = _digits8(date)
    return f"{d[:4]}/{d[4:6]}/{d[6:8]}" if len(d) == 8 else str(date or "")


def _hhmm(digits: str, start: int = 0) -> str:
    s = (digits + "0000")[start:start + 4]
    return f"{s[:2]}:{s[2:]}"


class UbcAdapter:
    """코어 프로세스 안에서 부르는 송출 어댑터(별도 HTTP 서버 없음)."""

    name = "ubc"

    def __init__(self, store):
        self.store = store
        self.data_dir = store.data_dir
        self.repo = MockRepo(self.data_dir)

    # ------------------------------------------------------------ 설정
    def _cfg(self) -> dict:
        raw = self.store.settings.get("ubc") or {}
        return {
            "mode": (os.environ.get("UBC_MODE") or raw.get("mode") or "mock").strip().lower(),
            "out_dir": (os.environ.get("UBC_EXPORT_DIR") or raw.get("out_dir") or "").strip(),
            "sony_dir": (os.environ.get("UBC_SONY_DIR") or raw.get("sony_dir") or "").strip(),
            "sch_dir": (os.environ.get("UBC_SCH_DIR") or raw.get("sch_dir") or "").strip(),
            "program_map": raw.get("program_map") if isinstance(raw.get("program_map"), dict) else {},
            "maxnine_names": raw.get("maxnine_names") if isinstance(raw.get("maxnine_names"), dict) else {},
        }

    def air_no_for(self, news_id: str) -> str:
        prog = self.store.get_program(news_id) or {}
        raw = str(prog.get("air_no") or "").strip()
        if raw and raw.isdigit():
            return raw[:5].rjust(5, "0")
        cfg = self._cfg()
        return str(cfg["program_map"].get(news_id) or DEFAULT_PROGRAM_MAP.get(news_id) or "00001")

    def maxnine_name_for(self, air_no: str, fallback: str = "") -> str:
        cfg = self._cfg()
        names = dict(DEFAULT_MAXNINE_NAMES)
        names.update({str(k): str(v) for k, v in (cfg.get("maxnine_names") or {}).items()})
        return names.get(str(air_no).rjust(5, "0")) or (fallback or "뉴스")

    # ------------------------------------------------------------ 변환
    def to_record(self, date: str, news_id: str | None = None, doc: dict | None = None) -> dict:
        """Auto-News 송출 문서 → UBC-CueSheet CueSheet 사전(CUE_MAST + CUE_DETAIL)."""
        doc = doc or self.store.broadcast_doc(date, news_id)
        news_id = doc.get("news_id") or news_id or self.store.default_program_id()
        air_no = self.air_no_for(news_id)
        items = []
        start = 0
        for idx, it in enumerate(doc.get("items") or [], start=1):
            # FLOAT(보류)·SKIP 행은 송출 목록에서 뺀다(SKIP 규칙과 동일)
            if it.get("float") or str(it.get("status") or "") == "SKIP":
                continue
            uitem = codes.to_ubc_item(it, idx, start)
            start += int(it.get("duration_sec") or 0)
            items.append(uitem)
        air_digits = "".join(ch for ch in str(doc.get("air_time") or "") if ch.isdigit())
        stime = _hhmm(air_digits, 0) if len(air_digits) >= 4 else ""
        etime = _hhmm(air_digits, 4) if len(air_digits) >= 8 else ""
        total = start
        staff = doc.get("staff") or {}
        finalized = bool(doc.get("finalized") or doc.get("status") == "confirmed")
        return {
            "cue_no": _slash_date(doc.get("date")) + air_no,
            "air_no": air_no,
            "air_name": doc.get("news_name") or news_id,
            "news_id": news_id,
            "date": _slash_date(doc.get("date")),
            "stime": stime, "etime": etime,
            "ttime": "%02d:%02d" % (total // 60, total % 60),
            "mc": staff.get("anchor", ""), "td": staff.get("td", ""), "pd": staff.get("pd", ""),
            "writer": staff.get("writer", ""),
            "delflag": "5" if finalized else "0",
            "finalized": finalized,
            "total_sec": total,
            "items": items,
            "source": "auto-news v2.0",
        }

    # ------------------------------------------------------------ 동작
    def save(self, date: str, news_id: str | None, actor: dict) -> dict:
        cfg = self._cfg()
        if cfg["mode"] == "oracle" and not self._oracle_ready():
            from store import ValidationError  # 지연 import(순환 방지)
            raise ValidationError(
                "Oracle 접속 환경변수(UBC_ORACLE_USER · PASSWORD · DSN)나 oracledb 드라이버가 없습니다. "
                "모의 DB 모드로 먼저 시험하세요.")
        record = self.to_record(date, news_id)
        saved = self.repo.save_cue(record, actor.get("name", ""))
        return {"ok": True, "cue_no": saved["cue_no"], "record": saved}

    def finalize(self, date: str, news_id: str | None, on: bool, actor: dict) -> dict:
        record = self.to_record(date, news_id)
        cue_no = record["cue_no"]
        if not self.repo.get_cue(cue_no):
            self.repo.save_cue(record, actor.get("name", ""))
        updated = self.repo.set_onair(cue_no, bool(on), actor.get("name", ""))
        return {"ok": True, "cue_no": cue_no, "delflag": updated.get("delflag") if updated else "0",
                "finalized": bool(on), "record": updated}

    def export_xml(self, date: str, news_id: str | None, fmt: str, actor: dict) -> dict:
        fmt = (fmt or "").lower()
        if fmt not in ("sony", "maxnine"):
            from store import ValidationError
            raise ValidationError("UBC XML 형식은 sony 또는 maxnine 입니다.")
        cfg = self._cfg()
        if fmt == "sony":
            target = cfg["sony_dir"] or cfg["out_dir"] or os.path.join(self.data_dir, "outbox", "ubc")
        else:
            target = cfg["sch_dir"] or cfg["out_dir"] or os.path.join(self.data_dir, "outbox", "ubc")
        result = self.store.export_cuesheet(date, news_id, [fmt], target)
        self.repo.log("export:" + fmt, {"by": actor.get("name", ""), "date": date,
                                        "news": news_id or "", "files": len(result.get("files") or [])})
        return {"ok": True, "format": fmt, "files": result.get("files") or [],
                "dir": result.get("dir") or target}

    def _oracle_ready(self) -> bool:
        if not all(os.environ.get(k) for k in ("UBC_ORACLE_USER", "UBC_ORACLE_PASSWORD", "UBC_ORACLE_DSN")):
            return False
        try:
            import oracledb  # noqa: F401
            return True
        except Exception:
            return False

    def status(self) -> dict:
        cfg = self._cfg()
        mock = self.repo.status()
        ready = self._oracle_ready()
        mode = cfg["mode"]
        return {
            "mode": mode,
            "connected": True if mode != "oracle" else ready,
            "mock": {k: mock[k] for k in ("cues", "finalized", "events", "path")},
            "oracle": {
                "configured": ready,
                "message": ("Oracle 환경변수·드라이버 준비됨" if ready else
                            "Oracle 접속정보는 환경변수(UBC_ORACLE_*)로만 넣습니다 · 기본 모의 DB 사용 중"),
            },
            "paths": {
                "export_dir": bool(cfg["out_dir"]), "sony_dir": bool(cfg["sony_dir"]),
                "sch_dir": bool(cfg["sch_dir"]),
                "outbox": os.path.join(self.data_dir, "outbox", "ubc"),
            },
            "program_map": {**DEFAULT_PROGRAM_MAP, **{str(k): str(v) for k, v in cfg["program_map"].items()}},
            "maxnine_names": {**DEFAULT_MAXNINE_NAMES, **{str(k): str(v) for k, v in cfg["maxnine_names"].items()}},
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
