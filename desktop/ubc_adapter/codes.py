# -*- coding: utf-8 -*-
"""UBC-CueSheet 코드 매핑 (CUD_MAIN · ICON 번호 · EXT/comment 태그).

기존 UBC-CueSheet v1.0.2 의 두 자리 아이콘 번호(01~25)는 그대로 두고,
v2.0 표준 벡터 팔레트의 신규 배지(현장 중계·전송 · 오디오)는 26~37 번호로 잇는다.
 - 01~25 : 기존 ICON01~25.BMP 규격 (앵커 · VCR · C.G · S/R/完 · 전화 · 카메라 · 중계차)
 - 26    : SNG/OB    27 : LTE/5G   28 : DRONE   29 : TEL   30 : ZOOM   31 : CAM/ST   32 : LIVE
 - 33    : NAT       34 : NAR      35 : BGM     36 : 무음  37 : 통역
"""
from __future__ import annotations

import icons

# CUD_MAIN 한 글자 코드 (기존 S/R/I/T/E + 비기사 V/H/F/A/Y/B/C)
MAIN_BY_TYPE = {
    "리포트": "R", "단신": "S", "대담": "T", "인터뷰": "I", "스팟": "S", "영상": "V", "기타": "E",
    "스트레이트": "S", "전화": "R", "중계": "R", "자막": "S",
}
MAIN_BY_CUSTOM = {
    "전타이틀": "H", "후타이틀": "F", "타이틀": "H", "광고": "A", "CM": "A",
    "오늘의 영상": "Y", "주요 단신": "B", "단신": "S", "브레이크": "A", "기타": "",
}
MAIN_LABELS = {
    "S": "스트레이트", "R": "리포트", "I": "인터뷰", "T": "좌담", "E": "해설",
    "V": "완제품", "Y": "오늘의 영상", "H": "전타이틀", "F": "후타이틀",
    "C": "클로징", "A": "광고", "B": "주요 단신", "": "일반",
}

# 기존 UBC-CueSheet 아이콘 번호표 (01~25) — 라벨은 호환용
ICON_NUMBERS = {
    "01": "남자 아나운서", "02": "남자 아나운서+수퍼", "03": "남자 아나운서+자막",
    "04": "남여 함께", "05": "S.T(스트레이트)", "06": "중계차",
    "07": "여자 아나운서", "08": "여자 아나운서+수퍼", "09": "여자 아나운서+자막",
    "10": "남여 함께(스튜디오)", "11": "전화", "12": "카메라",
    "13": "V1", "14": "V2", "15": "V3", "16": "V4",
    "17": "C.G(자막)", "18": "P.B(재생)", "19": "C1", "20": "C2", "21": "C3", "22": "C4",
    "23": "S(스트레이트 표시)", "24": "R(리포트 표시)", "25": "完(완제품 표시)",
    # v2.0 신규 26~37 (표준 팔레트)
    "26": "SNG/OB", "27": "LTE/5G", "28": "DRONE", "29": "TEL", "30": "ZOOM",
    "31": "CAM/ST", "32": "LIVE", "33": "NAT", "34": "NAR", "35": "BGM", "36": "무음", "37": "통역",
}

# read 값 → 레거시 영상 번호
READ_NUMBERS = {"male": "01", "female": "07", "both": "04", "vcr": "25",
                "male_vcr": "01", "female_vcr": "07", "both_vcr": "04"}

# 표준 팔레트 키 → UBC 저장 번호 (기존 01~25 유지, 신규는 26~37)
KEY_TO_NUMBER = {
    "am": "01", "af": "07", "2s": "04", "gst": "10", "live": "32",
    "sng": "26", "lte": "27", "drone": "28", "tel": "29", "zoom": "30", "cam": "31",
    "vcr": "13", "vcr_done": "25", "cg": "17", "arch": "18",
    "nat": "33", "nar": "34", "bgm": "35", "mute": "36", "trans": "37",
}

# 레거시 read 가 이미 뜻하는 배지 — EXT/comment 추가 태그에서는 뺀다(중복 방지)
LEGACY_KEYS = {"am", "af", "2s", "vcr", "vcr_done"}


def main_code(item: dict) -> str:
    """Auto-News 큐시트 행 → CUD_MAIN 한 글자."""
    if item.get("custom") or not item.get("article_id"):
        return MAIN_BY_CUSTOM.get(str(item.get("type") or ""), "")
    return MAIN_BY_TYPE.get(str(item.get("type") or ""), "E")


def story_type(item: dict) -> int:
    """MaxNine <TYPE> — 0 스트레이트/앵커, 1 리포터, 3 비기사."""
    if not item.get("article_id") or item.get("custom"):
        code = main_code(item)
        return 0 if code == "S" else (1 if code in ("R", "I", "T", "E") else 3)
    return 1 if str(item.get("type") or "") in ("리포트", "스팟", "전화", "중계") else 0


def extra_icon_tags(item: dict) -> list[str]:
    """명시된 표준 아이콘 중 레거시 표기로 이미 전달되지 않는 것의 약어 목록."""
    out = []
    for key in item.get("icons") or []:
        if key in LEGACY_KEYS:
            continue
        row = icons.ICON_BY_KEY.get(key)
        if row:
            out.append(row["abbr"])
    return out


def item_icon_numbers(item: dict) -> dict:
    """행 하나 → CUD_VIDEO1~3 · CUD_AUDIO1~3 (두 자리 번호) + overflow 목록."""
    video: list[str] = []
    audio: list[str] = []
    read = str(item.get("read") or "")
    if read in READ_NUMBERS:
        video.append(READ_NUMBERS[read])
    for key in item.get("icons") or []:
        num = KEY_TO_NUMBER.get(key)
        if not num:
            continue
        if key in ("nat", "nar", "bgm", "mute", "trans"):
            if num not in audio:
                audio.append(num)
        elif num not in video:
            video.append(num)
    # AUDIO 칸의 레거시 표시(사진 양식의 A S / A/VCR R / VCR 完)
    atext = str(item.get("audio_text") or "")
    if atext:
        if atext.startswith("VCR"):
            if "25" not in audio and "13" not in video:
                audio.append("25")
        else:
            if "/" in atext or atext.endswith("VCR") or "VCR" in atext:
                if "13" not in video:
                    video.append("13")
            if "S" in atext.split() or atext.endswith("S"):
                audio.append("23")
            if "R" in atext.split():
                audio.append("24")
    overflow = video[3:] + audio[3:]
    out = {
        "video1": (video + ["", "", ""])[0], "video2": (video + ["", "", ""])[1],
        "video3": (video + ["", "", ""])[2],
        "audio1": (audio + ["", "", ""])[0], "audio2": (audio + ["", "", ""])[1],
        "audio3": (audio + ["", "", ""])[2],
        "overflow": overflow,
    }
    return out


def to_ubc_item(item: dict, idx: int, start_sec: int) -> dict:
    """Auto-News 송출 항목 → UBC-CueSheet CueItem 사전."""
    nums = item_icon_numbers(item)
    dur = int(item.get("duration_sec") or 0)
    end_sec = start_sec + dur
    return {
        "sno": idx,
        "main": main_code(item),
        "time1": "%02d%02d" % (dur // 60, dur % 60),
        "time2": "%02d%02d" % (end_sec // 60, end_sec % 60),
        "atitle": str(item.get("title") or ""),
        "aname": str(item.get("author") or ""),
        "artno": str(item.get("article_id") or ""),
        "prompt": "1" if item.get("prompter") else "0",
        "sscount": str(len(item.get("subtitles") or [])),
        "video1": nums["video1"], "video2": nums["video2"], "video3": nums["video3"],
        "audio1": nums["audio1"], "audio2": nums["audio2"], "audio3": nums["audio3"],
        "comment": str(item.get("note") or ""),
        "extra_tags": extra_icon_tags(item),
        "overflow": nums["overflow"],
        "float": bool(item.get("float")),
        "break": bool(item.get("break")),
        "status": str(item.get("status") or "대기"),
    }
