# -*- coding: utf-8 -*-
"""큐시트 표준 아이콘 팔레트 — 5그룹 30종 벡터 배지 (v2.0).

PPT 설계 시안(개정 2판)의 벡터 배지 정의를 앱에 그대로 내장한다.
- 24px 격자 라인 심볼(stroke 2 · round cap) + 둥근 사각 컬러 타일 + 짧은 약어
- 흑백(mono) 변형: 흰 타일 + 검정 테두리·심볼·약어 (인쇄용)
- 기존 UBC-CueSheet 아이콘 번호(01~25)는 그대로 두고, 현장 중계·전송·오디오 신규 배지는
  26~37 번호를 이어 붙인다.

이 파일은 표준 라이브러리만 사용한다(외부 패키지 없음).
"""
from __future__ import annotations

import html

GROUPS = [
    {"key": "host", "name": "진행·출연", "color": "#1D4ED8", "bg": "#EFF6FF", "line": "#BFDBFE"},
    {"key": "field", "name": "현장 중계·전송", "color": "#C2410C", "bg": "#FFF7ED", "line": "#FED7AA"},
    {"key": "video", "name": "영상·소스", "color": "#6D28D9", "bg": "#F5F3FF", "line": "#DDD6FE"},
    {"key": "audio", "name": "오디오", "color": "#047857", "bg": "#ECFDF5", "line": "#A7F3D0"},
    {"key": "status", "name": "편성·상태", "color": "#334155", "bg": "#F1F5F9", "line": "#CBD5E1"},
]

# 진행·출연의 남앵커(A-M) · 여앵커(A-F) · 투샷(2S)은 보도국 캐릭터 이미지로 대체한다.
# (기존 벡터 사람 심볼 대신 static/assets/icons · docs/assets/icons 의 PNG 3종을 쓴다)
IMAGE_BY_KEY = {
    "am": "assets/icons/anchor_m.png",
    "af": "assets/icons/anchor_f.png",
    "2s": "assets/icons/anchor_2s.png",
}

# key, abbr, label, group, color override, UBC CUD_VIDEO/AUDIO 번호(기존 01~25 유지 · 신규 26~37), symbol
ICONS = [
    # ---------------- 진행·출연 (5) ----------------
    dict(key="am", abbr="A-M", label="남앵커", group="host", num="01",
         sym='<circle cx="12" cy="8" r="3.2"/><path d="M5.5 20v-1.2a6.5 6.5 0 0 1 13 0V20"/>'),
    dict(key="af", abbr="A-F", label="여앵커", group="host", num="07",
         sym='<circle cx="12" cy="8.4" r="3.1"/><path d="M8.6 8.2a3.4 3.4 0 0 1 6.8 0"/>'
             '<path d="M8.8 10v2M15.2 10v2"/><path d="M5.5 20v-1.2a6.5 6.5 0 0 1 13 0V20"/>'),
    dict(key="2s", abbr="2S", label="투샷", group="host", num="04",
         sym='<circle cx="8.2" cy="8.4" r="2.8"/><path d="M3.4 20v-1a4.9 4.9 0 0 1 9.2-2"/>'
             '<circle cx="16" cy="8.4" r="2.8"/><path d="M14.4 17.4a4.7 4.7 0 0 1 6.2 1.8V20"/>'),
    dict(key="gst", abbr="GST", label="게스트", group="host", num="10",
         sym='<circle cx="9.6" cy="8.2" r="3"/><path d="M4 20v-1a5.6 5.6 0 0 1 9.4-4.1"/>'
             '<rect x="15.2" y="9.4" width="4.2" height="7.2" rx="2.1"/><path d="M17.3 16.6v1.6a2 2 0 0 0 4 0v-1.4"/>'),
    dict(key="live", abbr="LIVE", label="현장 생중계", group="host", color="#DC2626", num="32",
         sym='<circle cx="12" cy="12" r="2.2"/><path d="M8.4 8.4a5.1 5.1 0 0 0 0 7.2M15.6 8.4a5.1 5.1 0 0 1 0 7.2"/>'
             '<path d="M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8"/>'),

    # ---------------- 현장 중계·전송 (6) ----------------
    dict(key="sng", abbr="SNG/OB", label="중계차·위성", group="field", num="26",
         sym='<path d="M2.5 16.6v-4a1.5 1.5 0 0 1 1.5-1.5h8.4l2.5 2.8H20a1.5 1.5 0 0 1 1.5 1.5v1.2"/>'
             '<circle cx="6.8" cy="17.6" r="2.1"/><circle cx="17.2" cy="17.6" r="2.1"/><path d="M8.9 17.6h6.2"/>'
             '<path d="M11.4 11V6"/><path d="M8.2 6a5 5 0 0 1 6.4 0"/>'),
    dict(key="lte", abbr="LTE/5G", label="무선 백팩(LiveU/MNG)", group="field", num="27",
         sym='<rect x="8.8" y="13.6" width="6.4" height="7.2" rx="1.6"/><path d="M12 13.6V9.4"/>'
             '<path d="M9.2 8.4a4 4 0 0 1 5.6 0"/><path d="M6.8 5.6a7.6 7.6 0 0 1 10.4 0"/>'),
    dict(key="drone", abbr="DRONE", label="드론 항공", group="field", num="28",
         sym='<circle cx="5" cy="5.8" r="2.1"/><circle cx="19" cy="5.8" r="2.1"/><circle cx="5" cy="18.2" r="2.1"/>'
             '<circle cx="19" cy="18.2" r="2.1"/><path d="M6.6 7.3l3 2.7M17.4 7.3l-3 2.7M6.6 16.7l3-2.7M17.4 16.7l-3-2.7"/>'
             '<rect x="9.3" y="9.6" width="5.4" height="4.8" rx="1.3"/>'),
    dict(key="tel", abbr="TEL", label="전화 연결", group="field", num="29",
         sym='<path d="M5 4.4h3.4l1.6 4.1-2.2 1.6a12.2 12.2 0 0 0 6.1 6.1l1.6-2.2 4.1 1.6V19a1.6 1.6 0 0 1-1.7 1.6C10.4 20 4 13.6 3.4 6.1A1.6 1.6 0 0 1 5 4.4z"/>'),
    dict(key="zoom", abbr="ZOOM", label="화상 연결", group="field", num="30",
         sym='<rect x="2.5" y="6" width="13.4" height="12" rx="2.2"/><path d="M15.9 10.2l5.6-3v9.6l-5.6-3z"/>'
             '<circle cx="8" cy="11" r="1.5"/><path d="M5.6 15.4a2.9 2.9 0 0 1 4.8 0"/>'),
    dict(key="cam", abbr="CAM/ST", label="스튜디오 카메라", group="field", num="31",
         sym='<rect x="2.5" y="8" width="12.4" height="9.6" rx="2"/><circle cx="8.7" cy="12.8" r="2.5"/>'
             '<path d="M14.9 10.6l5.2-2.7v9.6l-5.2-2.7"/><path d="M5.8 5.4h5.6v2.6"/>'),

    # ---------------- 영상·소스 (7) ----------------
    dict(key="vcr", abbr="VCR", label="영상 테이프", group="video", num="13",
         sym='<rect x="2.5" y="5.6" width="19" height="12.2" rx="2.2"/><circle cx="7.6" cy="11.7" r="2.1"/>'
             '<circle cx="16.4" cy="11.7" r="2.1"/><path d="M7.6 11.7h8.8"/><path d="M6.4 17.8l-1.2 2.2M17.6 17.8l1.2 2.2"/>'),
    dict(key="vcr_done", abbr="VCR 完", label="완제품", group="video", num="25",
         sym='<rect x="2.5" y="5.4" width="19" height="10.4" rx="2"/><path d="M6.6 20l1-4M17.4 20l-1-4"/>'
             '<path d="M8.4 10.9l2.4 2.4 4.8-4.8"/>'),
    dict(key="cg", abbr="CG", label="자막·수퍼", group="video", num="17",
         sym='<rect x="2.5" y="4.5" width="19" height="15" rx="2.2"/>'
             '<rect x="5.6" y="13.4" width="12.8" height="3.4" rx="0.9" fill="currentColor" stroke="none"/>'),
    dict(key="arch", abbr="자료", label="자료화면", group="video", num="18",
         sym='<rect x="2.5" y="4.5" width="19" height="15" rx="2.2"/><circle cx="8" cy="9.5" r="1.6"/>'
             '<path d="M21.5 15.5l-5.2-5.2-8.8 8.8"/>'),
    dict(key="chart", abbr="그래프", label="그래프·지도", group="video", num="",
         sym='<path d="M4 3.6V20h16.4"/><rect x="7" y="12.8" width="2.8" height="5" rx="0.6"/>'
             '<rect x="11.5" y="9.4" width="2.8" height="8.4" rx="0.6"/><rect x="16" y="6.4" width="2.8" height="11.4" rx="0.6"/>'),
    dict(key="sns", abbr="제보", label="제보·SNS", group="video", num="",
         sym='<path d="M9.5 4l-1.5 16M16 4l-1.5 16M4.5 9h16M3.5 15h16"/>'),
    dict(key="brk", abbr="속보", label="속보(BREAKING)", group="video", color="#B91C1C", num="",
         sym='<path d="M13.2 2.4L4.6 13.6h6.2l-1 8L18.8 10h-6.2z"/>'),

    # ---------------- 오디오 (5) ----------------
    dict(key="nat", abbr="NAT", label="현장음", group="audio", num="33",
         sym='<rect x="9" y="2.8" width="6" height="11" rx="3"/><path d="M5.5 11.4a6.5 6.5 0 0 0 13 0"/>'
             '<path d="M12 18v3.2M8.5 21.2h7"/>'),
    dict(key="nar", abbr="NAR", label="더빙·내레이션", group="audio", num="34",
         sym='<path d="M4 10v4M8 7v10M12 4.2v15.6M16 7v10M20 10v4" stroke-width="2.4"/>'),
    dict(key="bgm", abbr="BGM", label="배경음악", group="audio", num="35",
         sym='<path d="M9 18V5l11-2v13"/><circle cx="6.5" cy="18" r="2.6"/><circle cx="17.5" cy="16" r="2.6"/>'),
    dict(key="mute", abbr="무음", label="무음", group="audio", num="36",
         sym='<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>'),
    dict(key="trans", abbr="통역", label="통역", group="audio", num="37",
         sym='<path d="M3 4.8h9.4V11.6H7.2L4.8 13.8v-2.2H3z"/><path d="M10.2 12.2h10.8v6.4h-2.4v2.2l-2.6-2.2h-5.8z"/>'),

    # ---------------- 편성·상태 (7) ----------------
    dict(key="title", abbr="TITLE", label="전·후타이틀", group="status", num="",
         sym='<rect x="2.5" y="4.5" width="19" height="15" rx="2.2"/><path d="M8 9.2h8M12 9.2v6.6"/>'),
    dict(key="head", abbr="HEAD", label="헤드라인", group="status", num="",
         sym='<path d="M4 5h16M4 10h16M4 15h10M4 20h6"/>'),
    dict(key="cm", abbr="CM", label="광고", group="status", num="",
         sym='<path d="M4 10v4l3.2 1L17 19.4V4.6L7.2 9z"/><path d="M17 9a4 4 0 0 1 0 6"/>'
             '<path d="M7.2 15l1 4.4h3l-.9-4"/>'),
    dict(key="float", abbr="FLOAT", label="보류·건너뛰기", group="status", color="#B45309", num="",
         sym='<rect x="6" y="4.4" width="4.2" height="15.2" rx="1.2" fill="currentColor" stroke="none"/>'
             '<rect x="13.8" y="4.4" width="4.2" height="15.2" rx="1.2" fill="currentColor" stroke="none"/>'),
    dict(key="ok", abbr="OK", label="승인", group="status", color="#15803D", num="",
         sym='<circle cx="12" cy="12" r="8.6"/><path d="M7.8 12.3l2.9 2.9 5.5-6"/>'),
    dict(key="emb", abbr="EMB", label="엠바고", group="status", color="#9A3412", num="",
         sym='<rect x="4.5" y="10.4" width="15" height="10" rx="2"/><path d="M8 10.4V7.6a4 4 0 0 1 8 0v2.8"/>'
             '<circle cx="12" cy="15.4" r="1.4"/>'),
    dict(key="noclip", abbr="NoClip", label="클립 누락", group="status", color="#991B1B", num="",
         sym='<rect x="3" y="5.5" width="18" height="13" rx="2"/>'
             '<path d="M9.8 9.6l5.2 2.9-5.2 2.9z" fill="currentColor" stroke="none"/>'
             '<path d="M3.6 20.4L20.4 3.6"/>'),
]

GROUP_BY_KEY = {g["key"]: g for g in GROUPS}
ICON_BY_KEY = {i["key"]: i for i in ICONS}
NUMBER_BY_KEY = {i["key"]: i.get("num", "") for i in ICONS if i.get("num")}
KEY_BY_NUMBER = {i["num"]: i["key"] for i in ICONS if i.get("num")}
GROUP_ORDER = {g["key"]: idx for idx, g in enumerate(GROUPS)}

# 레거시 read/audio -> 표시 배지 (명시 아이콘이 없을 때 화면에서만 보여 준다)
READ_TO_ICONS = {
    "male": ["am"], "female": ["af"], "both": ["2s"],
    "vcr": ["vcr_done"], "male_vcr": ["am", "vcr"], "female_vcr": ["af", "vcr"],
    "both_vcr": ["2s", "vcr"],
}
TYPE_TO_ICON = {
    "전타이틀": "title", "후타이틀": "title", "타이틀": "title",
    "광고": "cm", "CM": "cm", "브레이크": "cm", "오늘의 영상": "vcr",
    "주요 단신": "head", "단신": "head", "기타": "float" if False else "",
    # v2.0.2 — 형식(구분) 배지: B4 인쇄·UBC 호환 아이콘
    "스트레이트": "head", "전화": "tel", "중계": "live", "자막": "cg",
}


def badge_svg(icon, mono: bool = False, size: int = 120, font: str = "Noto Sans KR") -> str:
    """120×120(비율 확대) 벡터 배지 SVG 문자열."""
    if isinstance(icon, str):
        icon = ICON_BY_KEY.get(icon)
    if not icon:
        return ""
    g = GROUP_BY_KEY[icon["group"]]
    color = icon.get("color") or g["color"]
    if mono:
        fill, fg, border, bw = "#FFFFFF", "#111827", "#111827", 3.0
    else:
        fill, fg, border, bw = color, "#FFFFFF", color, 2.0
    abbr = icon["abbr"]
    n = len(abbr)
    fs = 30 if n <= 3 else (24 if n <= 5 else 21)
    if n <= 3 and any("\uac00" <= c <= "\ud7a3" for c in abbr):
        fs = 27
    abbr_esc = html.escape(abbr)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 120 120" '
        f'style="color:{fg}">'
        f'<rect x="2.4" y="2.4" width="115.2" height="115.2" rx="23" fill="{fill}" stroke="{border}" stroke-width="{bw}"/>'
        f'<g transform="translate(30,11) scale(2.5)" fill="none" stroke="{fg}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{icon["sym"]}</g>'
        f'<text x="60" y="108" text-anchor="middle" font-family="{font}, sans-serif" '
        f'font-weight="700" font-size="{fs}" fill="{fg}">{abbr_esc}</text>'
        f"</svg>"
    )


def public_icon(icon: dict, custom: bool = False) -> dict:
    """화면·API 가 그대로 쓰는 아이콘 정보(컬러/흑백 SVG 포함)."""
    g = GROUP_BY_KEY.get(icon["group"], GROUPS[-1])
    is_custom = bool(custom or icon.get("custom"))
    if is_custom:
        data_url = icon.get("data_url", "")
        svg = icon.get("svg") or (
            f'<img class="badge-img" src="{data_url}" alt="{html.escape(icon.get("label", ""))}" '
            f'style="width:100%;height:100%;object-fit:contain;display:block"/>' if data_url else "")
        return {
            "key": icon["key"], "abbr": icon["abbr"], "label": icon["label"],
            "group": icon["group"], "group_name": g["name"],
            "color": icon.get("color") or g["color"], "bg": g["bg"], "line": g["line"],
            "num": icon.get("num", ""), "custom": True,
            "svg": svg, "svg_mono": svg, "data_url": data_url, "image": "",
            "shortcut": icon.get("shortcut", ""),
        }
    image = IMAGE_BY_KEY.get(icon["key"], "")
    if image:
        chip = (f'<span class="achip"><img src="{image}" alt="{html.escape(icon["abbr"])}">'
                f'<b>{html.escape(icon["abbr"])}</b></span>')
        svg, mono = chip, chip
    else:
        svg = icon.get("svg") or badge_svg(icon, mono=False)
        mono = icon.get("svg_mono") or badge_svg(icon, mono=True)
    return {
        "key": icon["key"], "abbr": icon["abbr"], "label": icon["label"],
        "group": icon["group"], "group_name": g["name"],
        "color": icon.get("color") or g["color"], "bg": g["bg"], "line": g["line"],
        "num": icon.get("num", ""), "custom": False,
        "svg": svg, "svg_mono": mono, "data_url": "", "image": image,
    }


def palette_payload(custom_icons: list[dict] | None = None) -> dict:
    builtin = [public_icon(i) for i in ICONS]
    custom = [public_icon(dict(i, group=i.get("group") or "status"), custom=True)
              for i in (custom_icons or [])]
    return {"groups": GROUPS, "icons": builtin + custom, "builtin_count": len(ICONS),
            "total": len(builtin) + len(custom)}


def clean_keys(raw, custom_keys: set | None = None) -> list[str]:
    """아이콘 키 목록을 정리한다(중복 제거·그룹 순서 정렬·최대 8개)."""
    if isinstance(raw, str):
        raw = [x.strip() for x in raw.replace(";", ",").split(",") if x.strip()]
    if not isinstance(raw, (list, tuple)):
        return []
    valid = set(ICON_BY_KEY) | set(custom_keys or set())
    out = []
    for key in raw:
        k = str(key or "").strip()
        if k and k in valid and k not in out:
            out.append(k)
    order = {k: i for i, k in enumerate(out)}
    out.sort(key=lambda k: (GROUP_ORDER.get((ICON_BY_KEY.get(k) or {}).get("group", "status"), 99), order[k]))
    return out[:8]


def default_display_icons(read: str, audio: str, item_type: str, custom: bool) -> list[str]:
    """명시 아이콘이 없는 옛 행에 화면 표시용으로 붙일 기본 배지(저장·XML에는 넣지 않음)."""
    out: list[str] = []
    for k in READ_TO_ICONS.get(str(read or ""), []):
        if k not in out:
            out.append(k)
    if not custom and item_type in ("스트레이트", "전화", "중계", "자막"):
        ik = TYPE_TO_ICON.get(item_type)
        if ik and ik not in out:
            out.append(ik)
    if custom and not out and item_type in TYPE_TO_ICON and TYPE_TO_ICON[item_type]:
        out.append(TYPE_TO_ICON[item_type])
    if not custom and not out and not read:
        out.append("am" if audio else "vcr")
    return out[:4]


def abbr_of(key: str, custom_map: dict | None = None) -> str:
    row = ICON_BY_KEY.get(key) or (custom_map or {}).get(key)
    return str(row.get("abbr") if isinstance(row, dict) else key)
