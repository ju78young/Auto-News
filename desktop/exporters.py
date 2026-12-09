"""송출용 큐시트 내보내기 — 포맷별 어댑터.

새 송출 프로그램 규격이 정해지면 어댑터 파일 하나만 추가하고
`exporters.ADAPTERS` 에 등록하면 된다(서버·UI 수정 불필요).
"""
from __future__ import annotations

import csv
import io
import json
import os

FORMATS = ["json", "csv", "xml", "txt"]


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
        payload["format"] = "newsdesk-cuesheet/1.0"
        return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


class CsvAdapter(ExportAdapter):
    fmt, ext = "csv", "csv"
    encoding = "utf-8-sig"   # 엑셀에서 한글이 깨지지 않게 BOM 포함

    HEADER = ["뉴스", "순번", "시작", "구분", "제목", "작성자", "길이(초)", "길이", "상태", "비고", "앵커멘트", "본문"]

    def render(self, doc: dict) -> str:
        buf = io.StringIO(newline="")
        w = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
        w.writerow(self.HEADER)
        for it in doc.get("items", []):
            w.writerow([
                _wipe_control(doc.get("news_name", "")), it.get("order", ""),
                mmss(it.get("start_offset", 0)), it.get("type", ""),
                _wipe_control(it.get("title", "")), it.get("author", ""),
                it.get("duration_sec", 0), mmss(it.get("duration_sec", 0)), it.get("status", ""),
                _wipe_control(it.get("note", "")), _wipe_control(it.get("anchor", "")),
                _wipe_control(it.get("body", "")),
            ])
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
        lines = ['<?xml version="1.0" encoding="UTF-8"?>']
        lines.append(
            '<cuesheet format="newsdesk-cuesheet/1.0" '
            f'date="{self._attr(doc.get("date"))}" newsId="{self._attr(doc.get("news_id"))}" '
            f'news="{self._attr(doc.get("news_name"))}" channel="{self._attr(doc.get("channel"))}" '
            f'status="{self._attr(doc.get("status"))}" locked="{str(bool(doc.get("locked"))).lower()}" '
            f'totalDuration="{int(doc.get("total_duration_sec") or 0)}" '
            f'generatedAt="{self._attr(doc.get("generated_at"))}">'
        )
        lines.append(f'  <title>{self._cdata(doc.get("title", ""))}</title>')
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
        head = [
            f"# {doc.get('channel', '')} 송출 리스트 — {doc.get('news_name', '')} ({doc.get('news_id', '')})",
            f"# 날짜: {doc.get('date', '')}  상태: {'확정' if doc.get('status') == 'confirmed' else '작성중'}"
            f"  총 길이: {mmss(doc.get('total_duration_sec', 0))}  ({doc.get('total_duration_sec', 0)}초)"
            f"  항목: {len(doc.get('items', []))}건",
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
            ]))
        return "\r\n".join(head + rows) + "\r\n"


ADAPTERS: dict[str, ExportAdapter] = {
    "json": JsonAdapter(),
    "csv": CsvAdapter(),
    "xml": XmlAdapter(),
    "txt": TxtAdapter(),
}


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
