# -*- coding: utf-8 -*-
"""UBC-CueSheet 모의 DB (JSON) — Oracle 없이 저장·확정·조회 흐름을 시험한다.

실제 Oracle(ORAN1) 접속 정보는 코드·설정 파일에 넣지 않는다.
환경변수(UBC_ORACLE_USER · UBC_ORACLE_PASSWORD · UBC_ORACLE_DSN)가 있을 때만
사내 어댑터가 Oracle 에 붙는다. 기본은 이 모의 DB(mock)다.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _atomic_write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class MockRepo:
    """data/ubc_mock_db.json — CUE_MAST · CUE_DETAIL 대신 쓰는 로컬 모의 표."""

    def __init__(self, data_dir: str):
        self.path = os.path.join(data_dir, "ubc_mock_db.json")
        self.lock = threading.RLock()
        self._ensure()

    def _ensure(self) -> None:
        if not os.path.exists(self.path):
            _atomic_write(self.path, json.dumps(
                {"version": 1, "cues": {}, "article_onair": {}, "events": []},
                ensure_ascii=False, indent=2))

    def _load(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("version", 1)
        data.setdefault("cues", {})
        data.setdefault("article_onair", {})
        data.setdefault("events", [])
        return data

    def _save(self, data: dict) -> None:
        _atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=2))

    def _event(self, data: dict, kind: str, detail: dict) -> None:
        data["events"].insert(0, {"at": now_iso(), "kind": kind, **detail})
        del data["events"][100:]

    def save_cue(self, record: dict, actor_name: str = "") -> dict:
        with self.lock:
            data = self._load()
            cue_no = record["cue_no"]
            prev = data["cues"].get(cue_no) or {}
            record = dict(record)
            record["created_at"] = prev.get("created_at") or now_iso()
            record["updated_at"] = now_iso()
            record["updated_by"] = actor_name
            record["saved_by"] = actor_name
            data["cues"][cue_no] = record
            self._event(data, "save", {"cue_no": cue_no, "by": actor_name,
                                        "items": len(record.get("items") or [])})
            self._save(data)
            return record

    def get_cue(self, cue_no: str) -> dict | None:
        with self.lock:
            return (self._load()["cues"].get(cue_no) or None)

    def list_cues(self, date: str | None = None) -> list[dict]:
        with self.lock:
            cues = list((self._load()["cues"] or {}).values())
        if date:
            digits = date.replace("-", "").replace("/", "")[:8]
            cues = [c for c in cues if str(c.get("date") or "").replace("-", "").replace("/", "")[:8] == digits]
        cues.sort(key=lambda c: (c.get("date") or "", c.get("cue_no") or ""), reverse=True)
        return [{k: c.get(k) for k in ("cue_no", "air_no", "air_name", "date", "stime", "etime",
                                       "ttime", "delflag", "updated_at", "updated_by")}
                | {"count": len(c.get("items") or [])} for c in cues]

    def set_onair(self, cue_no: str, on: bool, actor_name: str = "") -> dict | None:
        with self.lock:
            data = self._load()
            cue = data["cues"].get(cue_no)
            if not cue:
                return None
            cue["delflag"] = "5" if on else "0"
            cue["finalized"] = bool(on)
            cue["finalized_at"] = now_iso() if on else ""
            cue["updated_at"] = now_iso()
            if on:
                for it in cue.get("items") or []:
                    art = str(it.get("artno") or "")
                    if art:
                        data["article_onair"][art] = 1
            self._event(data, "finalize" if on else "unfinalize", {"cue_no": cue_no, "by": actor_name})
            self._save(data)
            return cue

    def log(self, kind: str, detail: dict) -> None:
        with self.lock:
            data = self._load()
            self._event(data, kind, detail)
            self._save(data)

    def status(self) -> dict:
        with self.lock:
            data = self._load()
        cues = data.get("cues") or {}
        return {
            "mode": "mock",
            "connected": True,
            "cues": len(cues),
            "finalized": sum(1 for c in cues.values() if str(c.get("delflag")) == "5"),
            "events": (data.get("events") or [])[:8],
            "path": self.path,
        }
