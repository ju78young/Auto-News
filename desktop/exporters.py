"""송출용 큐시트 내보내기 — 포맷별 어댑터.

새 송출 프로그램 규격이 정해지면 어댑터 파일 하나만 추가하고
`exporters.ADAPTERS` 에 등록하면 된다(서버·UI 수정 불필요).
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone

import evcr_bridge
import icons as cue_icons

FORMATS = ["json", "csv", "xml", "txt", "maxnine", "sony", "evcr"]
MAXNINE_LABEL = "송출 XML (MaxNine)"
SONY_LABEL = "소니 큐시트 XML"
EVCR_LABEL = "E-VCR 재생목록 (JSON)"
KST = timezone(timedelta(hours=9))


def _wipe_control(text: str) -> str:
    return (text or "").replace("\x00", "")


def write_bytes(path: str, data: bytes) -> int:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return len(data)


def mmss(sec: int) -> str:
    sec = int(sec or 0)
    return f"{sec // 60:02d}:{sec % 60:02d}"


READ_TEXT = {"male": "남자앵커", "female": "여자앵커", "both": "투샷", "vcr": "VCR",
             "male_vcr": "남자앵커+VCR", "female_vcr": "여자앵커+VCR", "both_vcr": "투샷+VCR"}


def read_text(it: dict) -> str:
    """행별 진행/읽기 — 남자앵커·여자앵커·투샷·VCR(완제품). 없으면 빈 값."""
    return READ_TEXT.get(str(it.get("read") or ""), "")


def comment_with_read(it: dict) -> str:
    """소니 XML <comment> — 기존 태그를 그대로 쓰면서 읽는 사람을 앞에 표시한다.

    비기사 항목(타이틀·광고)의 'VCR 完' 표시는 읽는 사람이 아니므로 붙이지 않는다.
    v2.0 표준 아이콘 배지 중 레거시 표기로 이미 전달되지 않는 것은 뒤에 [LTE/5G][CG] 꼴로 붙인다.
    """
    label = "" if it.get("custom") else read_text(it)
    note = str(it.get("note") or "")
    base = (f"[{label}] " + note).strip() if label else note
    tags = extra_icon_tags(it)
    tag_text = " ".join(f"[{t}]" for t in tags)
    return (base + " " + tag_text).strip() if tag_text else base


_LEGACY_ICON_KEYS = {"am", "af", "2s", "vcr", "vcr_done"}


def extra_icon_tags(it: dict) -> list[str]:
    """명시된 표준 아이콘 중 레거시 표기(EXT2 · comment [여자앵커])로 이미 전달되지 않는 것의 약어."""
    out = []
    for key in it.get("icons") or []:
        if key in _LEGACY_ICON_KEYS:
            continue
        row = cue_icons.ICON_BY_KEY.get(key)
        if row:
            out.append(row["abbr"])
    return out


def extra_code_fields(it: dict) -> tuple[str, str, str]:
    """MaxNine EXT3~EXT5 — 신규 아이콘 코드 목록(예: 'LTE/5G,CG'). 없으면 빈 문자열."""
    tags = extra_icon_tags(it)
    return (",".join(tags[:2]), ",".join(tags[2:4]), ",".join(tags[4:6]))


def staff_of(doc: dict) -> dict:
    """큐시트 제작진(작성자·아나운서·기술감독·뉴스PD). 없는 값은 빈 문자열."""
    raw = doc.get("staff") if isinstance(doc.get("staff"), dict) else {}
    out = {}
    for key in ("writer", "anchor", "td", "pd"):
        value = raw.get(key)
        if value in (None, ""):
            value = doc.get(key)
        out[key] = str(value or "").strip()
    return out


def staff_line(doc: dict, sep: str = "  ") -> str:
    """'작성자: 김데스크  아나운서: 이앵커  …' — 빈 칸은 ‘–’."""
    st = staff_of(doc)
    return sep.join([
        f"작성자: {st['writer'] or '–'}",
        f"아나운서: {st['anchor'] or '–'}",
        f"기술감독: {st['td'] or '–'}",
        f"뉴스PD: {st['pd'] or '–'}",
    ])


class ExportAdapter:
    fmt = ""
    ext = ""
    encoding = "utf-8"

    def render(self, doc: dict) -> str:  # pragma: no cover - 하위 클래스가 구현
        raise NotImplementedError

    def encode(self, doc: dict) -> bytes:
        return self.render(doc).encode(self.encoding)

    def filenames(self, doc: dict) -> list[str]:
        """뉴스별 최신본 + 날짜·뉴스별 파일. 송출 서버는 *_latest 를 읽으면 된다."""
        nid = doc.get("news_id") or ""
        if nid:
            return [f"cuesheet_{nid}_latest.{self.ext}", f"cue_{doc['date']}_{nid}.{self.ext}"]
        return [f"cuesheet_latest.{self.ext}", f"cue_{doc['date']}.{self.ext}"]

    def write(self, doc: dict, out_dir: str) -> list[dict]:
        data = self.encode(doc)
        written = []
        for name in self.filenames(doc):
            path = os.path.join(out_dir, name)
            written.append({"format": self.fmt, "path": path, "bytes": write_bytes(path, data), "name": name})
        return written


class JsonAdapter(ExportAdapter):
    fmt, ext = "json", "json"

    def render(self, doc: dict) -> str:
        payload = dict(doc)
        payload["staff"] = staff_of(doc)
        payload["format"] = "newsdesk-cuesheet/1.0"
        return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


class CsvAdapter(ExportAdapter):
    fmt, ext = "csv", "csv"
    encoding = "utf-8-sig"   # 엑셀에서 한글이 깨지지 않게 BOM 포함

    HEADER = ["뉴스", "순번", "시작", "구분", "제목", "작성자", "길이(초)", "길이", "상태", "비고", "앵커멘트", "본문", "자막", "진행"]

    def render(self, doc: dict) -> str:
        buf = io.StringIO(newline="")
        w = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
        # 첫 줄은 반드시 표 머리(송출 프로그램이 첫 줄을 머리로 읽는다).
        w.writerow(self.HEADER)
        for it in doc.get("items", []):
            w.writerow([
                _wipe_control(doc.get("news_name", "")), it.get("order", ""),
                mmss(it.get("start_offset", 0)), it.get("type", ""),
                _wipe_control(it.get("title", "")), it.get("author", ""),
                it.get("duration_sec", 0), mmss(it.get("duration_sec", 0)), it.get("status", ""),
                _wipe_control(it.get("note", "")), _wipe_control(it.get("anchor", "")),
                _wipe_control(it.get("body", "")),
                _wipe_control(" | ".join(it.get("subtitles") or [])),
                read_text(it),
            ])
        # 표 뒤에 머리 정보를 ‘#’ 주석 줄로 붙인다(첫 줄 머리는 그대로 두어 파서 호환).
        st = staff_of(doc)
        for label, value in (("뉴스", doc.get("news_name", "")), ("방송일", doc.get("date", "")),
                             ("큐시트 제목", doc.get("title", "")),
                             ("작성자", st["writer"]), ("아나운서", st["anchor"]),
                             ("기술감독", st["td"]), ("뉴스 PD", st["pd"])):
            w.writerow([f"# {label}", _wipe_control(str(value or ""))])
        return buf.getvalue()


class XmlAdapter(ExportAdapter):
    fmt, ext = "xml", "xml"

    @staticmethod
    def _cdata(text: str) -> str:
        safe = _wipe_control(text).replace("]]>", "]]]]><![CDATA[>")
        return f"<![CDATA[{safe}]]>"

    @staticmethod
    def _attr(text: str) -> str:
        return (str(text or "").replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    def render(self, doc: dict) -> str:
        st = staff_of(doc)
        lines = ['<?xml version="1.0" encoding="UTF-8"?>']
        lines.append(
            '<cuesheet format="newsdesk-cuesheet/1.0" '
            f'date="{self._attr(doc.get("date"))}" newsId="{self._attr(doc.get("news_id"))}" '
            f'news="{self._attr(doc.get("news_name"))}" channel="{self._attr(doc.get("channel"))}" '
            f'status="{self._attr(doc.get("status"))}" locked="{str(bool(doc.get("locked"))).lower()}" '
            f'writer="{self._attr(st["writer"])}" anchor="{self._attr(st["anchor"])}" '
            f'td="{self._attr(st["td"])}" pd="{self._attr(st["pd"])}" '
            f'totalDuration="{int(doc.get("total_duration_sec") or 0)}" '
            f'generatedAt="{self._attr(doc.get("generated_at"))}">'
        )
        lines.append(f'  <title>{self._cdata(doc.get("title", ""))}</title>')
        lines.append(
            '  <staff '
            f'writer="{self._attr(st["writer"])}" anchor="{self._attr(st["anchor"])}" '
            f'td="{self._attr(st["td"])}" pd="{self._attr(st["pd"])}" />'
        )
        for it in doc.get("items", []):
            lines.append(
                f'  <item order="{int(it.get("order") or 0)}" type="{self._attr(it.get("type"))}" '
                f'author="{self._attr(it.get("author"))}" duration="{int(it.get("duration_sec") or 0)}" '
                f'startOffset="{int(it.get("start_offset") or 0)}" status="{self._attr(it.get("status"))}" '
                f'articleId="{self._attr(it.get("article_id"))}">'
            )
            lines.append(f'    <title>{self._cdata(it.get("title", ""))}</title>')
            lines.append(f'    <anchor>{self._cdata(it.get("anchor", ""))}</anchor>')
            lines.append(f'    <body>{self._cdata(it.get("body", ""))}</body>')
            lines.append('  </item>')
        lines.append('</cuesheet>')
        return "\r\n".join(lines) + "\r\n"


class TxtAdapter(ExportAdapter):
    """송출 리스트용 탭 구분 텍스트. '#'으로 시작하는 줄은 주석."""

    fmt, ext = "txt", "txt"

    def render(self, doc: dict) -> str:
        st = staff_of(doc)
        head = [
            f"# {doc.get('channel', '')} 송출 리스트 — {doc.get('news_name', '')} ({doc.get('news_id', '')})",
            f"# 날짜: {doc.get('date', '')}  상태: {'확정' if doc.get('status') == 'confirmed' else '작성중'}"
            f"  총 길이: {mmss(doc.get('total_duration_sec', 0))}  ({doc.get('total_duration_sec', 0)}초)"
            f"  항목: {len(doc.get('items', []))}건",
            f"# 제목: {doc.get('title', '') or '–'}  " + staff_line(doc),
            f"# 생성: {doc.get('generated_at', '')}",
            "# 순번\t시작\t구분\t제목\t작성자\t길이(초)\t길이\t상태\t비고",
        ]
        rows = []
        for it in doc.get("items", []):
            rows.append("\t".join([
                f"{int(it.get('order') or 0):03d}", mmss(it.get("start_offset", 0)),
                str(it.get("type", "")), _wipe_control(it.get("title", "")).replace("\t", " "),
                str(it.get("author", "")), str(int(it.get("duration_sec") or 0)),
                mmss(it.get("duration_sec", 0)), str(it.get("status", "")),
                _wipe_control(it.get("note", "")).replace("\t", " "),
                read_text(it),
            ]))
            for sub in (it.get("subtitles") or []):
                rows.append("\t\t\t\t자막\t\t\t\t" + _wipe_control(str(sub)).replace("\t", " "))
        return "\r\n".join(head + rows) + "\r\n"




# ---------------------------------------------------------------- MaxNine(맥스나인) 송출 XML
#  사내 뉴스송출서버(CMS)가 읽는 큐시트 XML. 실측 형식 규칙:
#   * 인코딩 UTF-8(BOM 없음), 줄바꿈 CRLF, XML 선언 없음, 루트 <CUESHEET>, 끝에 개행 없음
#   * 빈 텍스트 요소는 <TAG>\r\n    </TAG>, 빈 목록은 <CLIPS />, 빈 EXTDATA 는 <EXTDATA1 />
#   * 헤더 DURATION 은 콜론 없는 mmss('2000'), 스토리 TIME 은 mm:ss('01:58')
#   * 클립 SOM/EOM/DUR 은 30fps 타임코드(hh:mm:ss:ff), DUR = EOM - SOM + 1프레임
#   * TYPE: 0=스트레이트/앵커, 1=리포터, 3=비기사 아이템(타이틀·CM 등)
#   * 큐시트 XML 에 SKIP 필드가 없으므로 SKIP 항목은 빼고 내보낸다.
MAXNINE_FPS = 30
MAXNINE_BOARD = 90
MAXNINE_EMPTY = "\r\n    "

MAXNINE_TYPE_MAP = {
    "리포트": 1, "스팟": 1, "전화": 1, "중계": 1,
    "단신": 0, "대담": 0, "인터뷰": 0, "영상": 0, "기타": 0,
    "스트레이트": 0, "자막": 0,
}


def mx_esc(text) -> str:
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def mx_plain_mmss(sec) -> str:
    """헤더 DURATION 용 콜론 없는 mmss ('2000')."""
    sec = max(0, int(sec or 0))
    return f"{sec // 60:02d}{sec % 60:02d}"


def mx_frames_to_tc(frames: int) -> str:
    frames = max(0, int(frames))
    return f"{frames // (MAXNINE_FPS * 3600):02d}:{(frames // (MAXNINE_FPS * 60)) % 60:02d}:" \
           f"{(frames // MAXNINE_FPS) % 60:02d}:{frames % MAXNINE_FPS:02d}"


def mx_clip_tc(duration_sec) -> tuple[str, str, str]:
    total = max(1, int(round(float(duration_sec or 0) * MAXNINE_FPS)))
    return "00:00:00:00", mx_frames_to_tc(total - 1), mx_frames_to_tc(total)


def mx_air_time(value) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return (digits + "0000")[:4]


def mx_text(indent: str, tag: str, value, empty_self_closing: bool = False) -> str:
    if value is None or str(value) == "":
        if empty_self_closing:
            return f"{indent}<{tag} />\r\n"
        return f"{indent}<{tag}>{MAXNINE_EMPTY}</{tag}>\r\n"
    return f"{indent}<{tag}>{mx_esc(value)}</{tag}>\r\n"


def mx_story_type(item: dict) -> int:
    if item.get("type_code") is not None:
        try:
            return int(item["type_code"])
        except (TypeError, ValueError):
            pass
    if not item.get("article_id"):
        return 3
    return MAXNINE_TYPE_MAP.get(str(item.get("type") or ""), 0)


def render_maxnine(doc: dict, air_time: str | None = None, board: int | None = None,
                   fixed: bool = True) -> str:
    """Auto-News 송출 문서(doc) → MaxNine 큐시트 XML 문자열."""
    import uuid

    date = str(doc.get("date") or "").replace("-", "")[:8]
    news_name = str(doc.get("news_name") or doc.get("channel") or "뉴스").strip()
    try:
        board_no = int(board if board is not None else (doc.get("board") or MAXNINE_BOARD))
    except (TypeError, ValueError):
        board_no = MAXNINE_BOARD
    hhmm = mx_air_time(air_time or doc.get("air_time"))
    duration = str(doc.get("duration_text") or "").strip() or mx_plain_mmss(
        doc.get("target_sec") or doc.get("total_duration_sec") or 0)
    staff = staff_of(doc)

    out = ["<CUESHEET>\r\n"]
    out.append(f"  <PGMKEY1>{uuid.uuid4()}</PGMKEY1>\r\n")
    out.append("  <PGMKEY2>\r\n  </PGMKEY2>\r\n")
    out.append("  <PGMKEY3>\r\n  </PGMKEY3>\r\n")
    out.append(f"  <TITLE>{mx_esc(news_name)}</TITLE>\r\n")
    out.append(f"  <ONAIRDATE>{mx_esc(date)}</ONAIRDATE>\r\n")
    out.append(f"  <ONAIRTIME>{hhmm}</ONAIRTIME>\r\n")
    out.append(f"  <BOARD>{board_no}</BOARD>\r\n")
    out.append(f"  <DURATION>{mx_esc(duration)}</DURATION>\r\n")
    out.append(f"  <FIXED>{'Y' if fixed else 'N'}</FIXED>\r\n")
    for i in range(1, 5):
        out.append(f"  <EXTDATA{i} />\r\n")

    num = 0
    for it in doc.get("items") or []:
        if str(it.get("status") or "대기") == "SKIP" or it.get("float") or it.get("skipped"):
            continue  # 큐시트 XML 에 SKIP·FLOAT 필드가 없다 → SKIP(보류) 행도 빼고 내보낸다
        num += 1
        article_id = str(it.get("article_id") or "").strip()
        title = str(it.get("title") or "")
        if len(article_id) == 19 and article_id.isdigit():
            story_id = article_id.ljust(21)      # 실측: 기사번호는 21자리 RPAD
        else:
            story_id = article_id or title       # 비기사 아이템은 제목을 ID 로
        dur_sec = int(it.get("duration_sec") or 0)
        out.append("  <STORY>\r\n")
        out.append(mx_text("    ", "ID", story_id, True))
        out.append(f"    <NUM>{num}</NUM>\r\n")
        out.append(mx_text("    ", "TITLE", title, True))
        out.append(f"    <TYPE>{mx_story_type(it)}</TYPE>\r\n")
        out.append(f"    <TIME>{mmss(dur_sec)}</TIME>\r\n")
        out.append("    <DVE>0</DVE>\r\n")
        out.append(mx_text("    ", "SUPER", ""))
        out.append(mx_text("    ", "EXT1", str(it.get("author") or "")))
        out.append(mx_text("    ", "EXT2", read_text(it)))
        ext3, ext4, ext5 = extra_code_fields(it)
        out.append(mx_text("    ", "EXT3", ext3))
        out.append(mx_text("    ", "EXT4", ext4))
        out.append(mx_text("    ", "EXT5", ext5))
        clip_id = str(it.get("clip_id") or "").strip()
        if not clip_id:
            out.append("    <CLIPS />\r\n")
        else:
            som, eom, dur = mx_clip_tc(dur_sec)
            out.append("    <CLIPS>\r\n")
            out.append("      <CLIP>\r\n")
            out.append(f"        <CLIPID>{mx_esc(clip_id)}</CLIPID>\r\n")
            out.append(mx_text("        ", "TITLE", str(it.get("clip_title") or title or ""), True))
            out.append(f"        <SOM>{som}</SOM>\r\n")
            out.append(f"        <EOM>{eom}</EOM>\r\n")
            out.append(f"        <DUR>{dur}</DUR>\r\n")
            out.append("        <TCTYPE>DF</TCTYPE>\r\n")
            out.append("      </CLIP>\r\n")
            out.append("    </CLIPS>\r\n")
        out.append("  </STORY>\r\n")
    out.append("</CUESHEET>")
    return "".join(out)


class MaxNineAdapter(ExportAdapter):
    """맥스나인 뉴스송출서버 호환 큐시트 XML.

    저장 위치: <송출 폴더>/<YYYYMMDD>/<프로그램명>_<YYYYMMDD>_<HHmm>_<판>.xml
    (CMS 가 날짜 폴더의 큐시트를 읽어 클립만 사람이 끌어 넣는 방식)
    """

    fmt, ext = "maxnine", "xml"
    encoding = "utf-8"          # BOM 없음

    def render(self, doc: dict) -> str:
        return render_maxnine(doc, air_time=doc.get("air_time"), board=doc.get("board"),
                              fixed=str(doc.get("status") or "") == "confirmed")

    def date_dir(self, doc: dict) -> str:
        return str(doc.get("date") or "").replace("-", "")[:8]

    def filenames(self, doc: dict) -> list[str]:
        date = self.date_dir(doc)
        news_name = str(doc.get("news_name") or "뉴스").strip()
        try:
            board = int(doc.get("board") or MAXNINE_BOARD)
        except (TypeError, ValueError):
            board = MAXNINE_BOARD
        return [f"{news_name}_{date}_{mx_air_time(doc.get('air_time'))}_{board:02d}.xml"]

    def write(self, doc: dict, out_dir: str) -> list[dict]:
        data = self.encode(doc)
        written = []
        for name in self.filenames(doc):
            path = os.path.join(out_dir, self.date_dir(doc), name)
            written.append({"format": self.fmt, "path": path, "bytes": write_bytes(path, data), "name": name})
        return written


class SonyAdapter(ExportAdapter):
    """소니 큐시트 XML — 기존 신형 큐시트(news_cue_sony.pbl) cb_xml.clicked 규격.

    저장 위치: <송출 폴더>/<YYYYMMDD>_<프로그램명>_cuesheet.xml (UTF-8 BOM)
    탭(\t)으로 이어 붙이고 줄바꿈이 없는 원문 그대로의 모양을 기본으로 한다.
    """

    fmt, ext = "sony", "xml"
    encoding = "utf-8"

    @staticmethod
    def _attr(text) -> str:
        s = "" if text is None else str(text)
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    @staticmethod
    def _cdata(text) -> str:
        return ("" if text is None else str(text)).replace("]]>", "]] >")

    @staticmethod
    def _mmss(sec) -> str:
        sec = max(0, int(sec or 0))
        return f"{sec // 60:02d}:{sec % 60:02d}"

    @staticmethod
    def _gubun(item: dict) -> str:
        if item.get("custom") or not item.get("article_id"):
            return "3"
        return "1" if str(item.get("type") or "") in ("리포트", "스팟", "전화", "중계") else "0"

    @staticmethod
    def _date_of(doc: dict, item: dict) -> str:
        if item.get("custom") or not item.get("article_id"):
            return ""
        return str(doc.get("date") or "") + " 00:00:00"

    def render(self, doc: dict) -> str:
        now = datetime.now(KST)
        include_body = bool(doc.get("sony_body", False))
        offset = 0
        out = ['<?xml version="1.0" encoding="utf-8"?>', "\t<news>",
               "\t<updatetime>" + now.strftime("%Y%m%d%H%M%S") + "</updatetime>"]
        row_no = 0
        for idx, it in enumerate(doc.get("items") or [], start=1):
            if it.get("float"):
                continue  # FLOAT(보류·건너뛰기) 행은 송출 XML 에서 제외
            row_no += 1
            dur = int(it.get("duration_sec") or 0)
            offset += dur
            title = it.get("title") or ""
            news_id = str(it.get("article_id") or "") or title
            subtitles = it.get("subtitles") or []
            anchor = str(it.get("anchor") or "")
            body = str(it.get("body") or "")
            body_text = (anchor + ("\n" + body if anchor and body else body)) if include_body else ""
            out.append("\t<item>")
            out.append("<row>" + str(row_no) + "</row> ")
            out.append("<title><![CDATA[" + self._cdata(title) + "]]></title> ")
            out.append("\t<date>" + self._attr(self._date_of(doc, it)) + "</date>")
            out.append("\t<news_id>" + self._attr(news_id) + "</news_id>")
            out.append("\t<reporter>" + self._attr(it.get("author") or "") + "</reporter>")
            out.append("\t<start_time>" + self._mmss(dur) + "</start_time>")
            out.append("\t<end_time>" + self._mmss(offset) + "</end_time>")
            out.append("\t<news_gubun>" + self._gubun(it) + "</news_gubun>")
            out.append("\t<prompt>" + ("1" if anchor else "0") + "</prompt>")
            out.append("\t<sscount>" + str(len(subtitles)) + "</sscount>")
            out.append("\t<video1>" + self._attr(it.get("clip_id") or "") + "</video1>")
            out.append("\t<video2></video2>\t<video3></video3>")
            out.append("\t<audio1></audio1>\t<audio2></audio2>\t<audio3></audio3>")
            out.append("\t<comment>" + self._attr(comment_with_read(it)) + "</comment>")
            out.append("<body><![CDATA[" + self._cdata(body_text) + " " + " ")
            out.append("]]></body>")
            out.append("</item>")
        out.append("</news> ")
        return "".join(out)

    def encode(self, doc: dict) -> bytes:
        return b"\xef\xbb\xbf" + self.render(doc).encode("utf-8")

    def filenames(self, doc: dict) -> list[str]:
        date = str(doc.get("date") or "").replace("-", "")[:8]
        name = str(doc.get("news_name") or "뉴스").strip()
        return [f"{date}_{name}_cuesheet.xml"]


ADAPTERS: dict[str, ExportAdapter] = {
    "json": JsonAdapter(),
    "csv": CsvAdapter(),
    "xml": XmlAdapter(),
    "txt": TxtAdapter(),
    "maxnine": MaxNineAdapter(),
    "sony": SonyAdapter(),
    "evcr": None,  # 아래 EvcrAdapter 정의 후 채운다
}


# ---------------------------------------------------------------- E-VCR 연계 브리지
#  E-VCR 은 '편집 완료 파일명 = 기사 제목' 규칙으로 완성된 영상을 자동 매칭한다.
#  그래서 큐시트 순서를 그대로 옇긴 재생목록 JSON 에 파일명 매칭 힌트(title_match_key)를 함께 넣는다.
#  기존 MaxNine·소니 XML 내보내기와는 별도 포맷(evcr)으로 병존한다.
def title_match_key(text) -> str:
    """기사 제목 → E-VCR 파일명 매칭 힌트(공백·기호 → _, 한글·영문·숫자 유지, 80자)."""
    key = re.sub(r"[^0-9A-Za-z가-힣]+", "_", str(text or "")).strip("_")
    return key[:80]


def render_evcr_payload(doc: dict) -> dict:
    """E-VCR 재생목록 JSON 페이로드 — 방송일·프로그램명·큐시트 순서별 매칭 힌트.

    항목마다 사전 지정 클립을 함께 보낸다.
      * slot_status "assigned" + evcr_clip {id, name, path, duration_s, status} → 그 클립을 재생
      * slot_status "empty"    + evcr_clip null                                  → E-VCR 에서 빈 슬롯을 채움
    하위 호환: 기존 필드(order·title_match_key…)는 그대로 둔다.
    """
    items = []
    assigned = 0
    for idx, it in enumerate(doc.get("items") or [], start=1):
        title = str(it.get("title") or "")
        try:
            dur = int(it.get("duration_sec") or 0)
        except (TypeError, ValueError):
            dur = 0
        clip = evcr_bridge.clean_cue_clip(it.get("evcr_clip"))
        if clip:
            assigned += 1
        items.append({
            "order": int(it.get("order") or idx),
            "article_id": str(it.get("article_id") or ""),
            "title": title,
            "clip_id": str(it.get("clip_id") or ""),
            "duration_sec": dur,
            "item_type": str(it.get("type") or ("비기사" if it.get("custom") else "")),
            "status": str(it.get("status") or "대기"),
            "title_match_key": title_match_key(title),
            "start_sec": int(it.get("start_offset") or 0),
            "start_text": mmss(it.get("start_offset") or 0),
            "fmt": str(it.get("fmt") or ""),
            "custom": bool(it.get("custom")),
            "float": bool(it.get("float")),
            "break": bool(it.get("break")),
            "skipped": bool(it.get("skipped")),
            "slot_status": "assigned" if clip else "empty",
            "evcr_clip": clip,
        })
    return {
        "format": "evcr-playlist/1.0",
        "kind": "evcr_playlist",
        "date": str(doc.get("date") or ""),
        "news_id": str(doc.get("news_id") or ""),
        "news_name": str(doc.get("news_name") or ""),
        "title": str(doc.get("title") or ""),
        "status": str(doc.get("status") or "draft"),
        "generated_at": str(doc.get("generated_at") or ""),
        "item_count": len(items),
        "summary": {"total": len(items), "assigned": assigned, "empty": len(items) - assigned},
        "items": items,
    }


class EvcrAdapter(ExportAdapter):
    """E-VCR 재생목록 JSON — 파일명 매칭 힌트가 들어간 경량 연계 브리지."""

    fmt, ext = "evcr", "json"

    def render(self, doc: dict) -> str:
        payload = render_evcr_payload(doc)
        if not payload.get("generated_at"):
            payload["generated_at"] = datetime.now(KST).isoformat(timespec="seconds")
        return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    def filenames(self, doc: dict) -> list[str]:
        nid = doc.get("news_id") or ""
        date = str(doc.get("date") or "").replace("-", "")[:8]
        if nid:
            return [f"evcr_playlist_{nid}_latest.json", f"evcr_playlist_{date}_{nid}.json"]
        return ["evcr_playlist_latest.json", f"evcr_playlist_{date}.json"]


ADAPTERS["evcr"] = EvcrAdapter()


def get_adapter(fmt: str) -> ExportAdapter:
    fmt = (fmt or "").lower()
    if fmt not in ADAPTERS:
        raise ValueError(f"지원하지 않는 형식입니다: {fmt} (지원: {', '.join(FORMATS)})")
    return ADAPTERS[fmt]


def render(doc: dict, fmt: str) -> bytes:
    return get_adapter(fmt).encode(doc)


def write_exports(doc: dict, out_dir: str, formats: list[str] | None = None) -> list[dict]:
    written: list[dict] = []
    for fmt in (formats or FORMATS):
        written.extend(get_adapter(fmt).write(doc, out_dir))
    return written
