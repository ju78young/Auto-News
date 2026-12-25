# -*- coding: utf-8 -*-
"""E-VCR(Play-Recoder) 연계 다리 — 클립 목록 조회·정리·재생목록 슬롯 요약.

Auto-News 와 E-VCR 사이의 JSON 규약은 docs/EVCR_BRIDGE.md 참고.
  * E-VCR 쪽  : GET {E-VCR 서버}/api/clips → {"clips": [{id, name, path, duration_s}, ...]}
  * Auto-News : GET /api/evcr/clips (프록시·캐시) · evcr-playlist/1.0 내보내기

표준 라이브러리만 사용한다(외부 패키지 설치 불필요).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

CLIP_ID_MAX = 80
CLIP_NAME_MAX = 200
CLIP_PATH_MAX = 400
MAX_CLIP_SEC = 24 * 3600
MAX_CLIPS = 5000
FETCH_MAX_BYTES = 4 * 1024 * 1024


class EvcrBridgeError(Exception):
    """E-VCR 서버 조회 실패(미설정·오프라인·응답 오류)."""


def normalize_server_url(raw) -> str:
    """E-VCR 서버 주소 정리 — 빈 값은 '', 스킴이 없으면 http:// 를 붙이고 끝 슬래시를 뺀다."""
    url = str(raw or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "http://" + url.lstrip("/")
    return url.rstrip("/")[:300]


def _first_str(raw: dict, keys, limit: int) -> str:
    for k in keys:
        v = raw.get(k)
        if v not in (None, ""):
            return str(v).strip()[:limit]
    return ""


def _clip_duration(raw: dict) -> int:
    for k in ("duration_s", "duration_sec", "duration", "length_s", "length", "sec"):
        v = raw.get(k)
        if v in (None, "", False):
            continue
        try:
            return max(0, min(MAX_CLIP_SEC, int(round(float(v)))))
        except (TypeError, ValueError):
            continue
    return 0


def normalize_clip(raw) -> dict | None:
    """E-VCR 에서 받은 클립을 규약 모양 {id, name, path, duration_s} 으로 정리한다."""
    if not isinstance(raw, dict):
        return None
    cid = _first_str(raw, ("id", "clip_id", "clipId", "uid", "key"), CLIP_ID_MAX)
    name = _first_str(raw, ("name", "title", "filename", "file_name", "fileName", "label"), CLIP_NAME_MAX)
    if not name and not cid:
        return None
    path = _first_str(raw, ("path", "file", "filepath", "file_path", "filePath", "uri", "url"), CLIP_PATH_MAX)
    return {"id": cid, "name": name or cid, "path": path, "duration_s": _clip_duration(raw)}


def clean_cue_clip(raw) -> dict | None:
    """큐시트 항목에 저장할 클립 지정 값 — 비어 있으면 None(빈 슬롯).

    모양: {"id", "name", "path", "duration_s", "status": "assigned"} (+ 수동 입력이면 "manual": True)
    """
    if raw is None or raw == "" or raw == {}:
        return None
    if isinstance(raw, str):
        raw = {"name": raw}
    if not isinstance(raw, dict):
        return None
    base = normalize_clip(raw)
    if not base:
        return None
    manual = bool(raw.get("manual")) or (not base["id"] and not base["path"])
    out = {
        "id": base["id"],
        "name": base["name"],
        "path": base["path"],
        "duration_s": base["duration_s"],
        "status": "assigned",
    }
    if manual:
        out["manual"] = True
    return out


def parse_clips_payload(payload) -> list[dict]:
    """E-VCR /api/clips 응답(목록 또는 {clips:[...]}·{items:[...]})에서 클립 목록을 꺼낸다."""
    raw_list = None
    if isinstance(payload, list):
        raw_list = payload
    elif isinstance(payload, dict):
        for k in ("clips", "items", "list", "data"):
            if isinstance(payload.get(k), list):
                raw_list = payload[k]
                break
    if raw_list is None:
        raise EvcrBridgeError("E-VCR 응답에 clips 목록이 없습니다.")
    out: list[dict] = []
    for raw in raw_list:
        clip = normalize_clip(raw)
        if clip:
            out.append(clip)
        if len(out) >= MAX_CLIPS:
            break
    return out


def fetch_clips(server_url: str, timeout: float = 3.0) -> list[dict]:
    """설정된 E-VCR 서버의 GET /api/clips 를 읽어 클립 목록을 돌려준다."""
    url = normalize_server_url(server_url)
    if not url:
        raise EvcrBridgeError("E-VCR 서버 주소가 설정되지 않았습니다.")
    target = url + "/api/clips"
    req = urllib.request.Request(target, method="GET", headers={
        "Accept": "application/json",
        "User-Agent": "Auto-News-EVCR-Bridge/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(FETCH_MAX_BYTES)
    except urllib.error.HTTPError as exc:
        raise EvcrBridgeError(f"E-VCR 서버가 HTTP {exc.code} 로 응답했습니다.")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise EvcrBridgeError(f"E-VCR 서버에 연결할 수 없습니다: {reason}")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise EvcrBridgeError("E-VCR 응답을 JSON 으로 읽지 못했습니다.")
    return parse_clips_payload(payload)


def summarize(items) -> dict:
    """큐시트 항목 목록의 E-VCR 슬롯 집계 — {total, assigned, empty}."""
    rows = list(items or [])
    assigned = sum(1 for it in rows if isinstance(it, dict) and clean_cue_clip(it.get("evcr_clip")))
    return {"total": len(rows), "assigned": assigned, "empty": len(rows) - assigned}
