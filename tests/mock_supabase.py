"""테스트용 Supabase(PostgREST) 모의 서버.

실제 Supabase 없이 `rest/v1/<표>` 의 최소 동작만 흉내 낸다.
(select/limit/offset/order/filter, upsert(POST, merge-duplicates), PATCH, DELETE)

    from tests.mock_supabase import MockPostgrest
    mock = MockPostgrest(key="test-anon-key")
    mock.start()                       # http://127.0.0.1:<포트>
    ... mock.url, mock.tables ...
    mock.stop()

`MockPostgrest(serve_dir="docs")` 로 두면 `/` 나 `/index.html` 같은 정적 파일도 함께
서빙한다(GitHub Pages 처럼 서버 API 없이 웹앱을 띄우는 시험용).
"""
from __future__ import annotations

import json
import os
import threading
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json", ".sql": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def _parse_ts(value) -> datetime:
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class MockPostgrest:
    def __init__(self, key: str = "test-anon-key", serve_dir: str | None = None, seed: dict | None = None):
        self.key = key
        self.serve_dir = os.path.abspath(serve_dir) if serve_dir else None
        self.tables: dict[str, dict[str, dict]] = {
            "nd_articles": {}, "nd_cuesheets": {}, "nd_notices": {}, "nd_meta": {},
            "nd_plans": {}, "nd_cg_requests": {},
        }
        for table, rows in (seed or {}).items():
            for row in rows:
                self.tables.setdefault(table, {})[row["id" if "id" in row else "key"]] = row
        self.requests: list[tuple[str, str]] = []
        self._httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port = 0

    # ------------------------------------------------------------ 수명
    def start(self) -> "MockPostgrest":
        mock = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _json(self, status: int, payload=None, extra: dict | None = None):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def _body(self):
                length = int(self.headers.get("Content-Length") or 0)
                if not length:
                    return None
                return json.loads(self.rfile.read(length).decode("utf-8"))

            def _check_key(self) -> bool:
                return (self.headers.get("apikey") or self.headers.get("Authorization", "").replace("Bearer ", "")) == mock.key

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                mock.requests.append(("GET", path))
                if not path.startswith("/rest/v1/"):
                    return self._static(path)
                if not self._check_key():
                    return self._json(401, {"message": "Invalid API key"})
                table = path[len("/rest/v1/"):]
                if table not in mock.tables:
                    return self._json(404, {"code": "PGRST205",
                                            "message": f"Could not find the table 'public.{table}' in the schema cache"})
                query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
                rows = list(mock.tables[table].values())
                for key, value in query.items():
                    if key in ("select", "limit", "offset", "order"):
                        continue
                    rows = [r for r in rows if _match(r, key, value)]
                order = query.get("order")
                if order:
                    field, _, direction = order.partition(".")
                    rows.sort(key=lambda r: (str(r.get(field) or ""), ), reverse=direction.startswith("desc"))
                offset = int(query.get("offset") or 0)
                limit = int(query.get("limit") or 1000)
                self._json(200, rows[offset:offset + limit],
                           {"Content-Range": f"{offset}-{offset + len(rows[offset:offset + limit]) - 1}/{len(rows)}"})

            def do_POST(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                mock.requests.append(("POST", path))
                if not path.startswith("/rest/v1/"):
                    return self._json(404, {"message": "not found"})
                if not self._check_key():
                    return self._json(401, {"message": "Invalid API key"})
                table = path[len("/rest/v1/"):]
                if table not in mock.tables:
                    return self._json(404, {"code": "PGRST205", "message": f"table {table} not found"})
                body = self._body()
                rows = body if isinstance(body, list) else [body]
                merge = "merge-duplicates" in (self.headers.get("Prefer") or "")
                pk = "key" if table == "nd_meta" else "id"
                for row in rows:
                    key = row.get(pk)
                    if key in mock.tables[table] and not merge:
                        return self._json(409, {"code": "23505", "message": "duplicate key"})
                    current = mock.tables[table].get(key, {})
                    current.update(row)
                    mock.tables[table][key] = current
                self._json(201, None)

            def do_PATCH(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                mock.requests.append(("PATCH", path))
                if not self._check_key():
                    return self._json(401, {"message": "Invalid API key"})
                table = path[len("/rest/v1/"):]
                if table not in mock.tables:
                    return self._json(404, {"code": "PGRST205", "message": f"table {table} not found"})
                query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
                patch = self._body() or {}
                hit = 0
                for key, row in list(mock.tables[table].items()):
                    if all(_match(row, k, v) for k, v in query.items() if k not in ("select",)):
                        row.update(patch)
                        hit += 1
                self._json(204 if hit else 200, None)

            def do_DELETE(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                mock.requests.append(("DELETE", path))
                if not self._check_key():
                    return self._json(401, {"message": "Invalid API key"})
                table = path[len("/rest/v1/"):]
                if table not in mock.tables:
                    return self._json(404, {"code": "PGRST205", "message": f"table {table} not found"})
                query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
                for key, row in list(mock.tables[table].items()):
                    if all(_match(row, k, v) for k, v in query.items()):
                        mock.tables[table].pop(key, None)
                self._json(204, None)

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "apikey,authorization,content-type,prefer")
                self.send_header("Access-Control-Allow-Methods", "GET,POST,PATCH,DELETE,OPTIONS")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _static(self, path: str):
                if not mock.serve_dir:
                    return self._json(404, {"error": "not_found", "message": path})
                rel = path.lstrip("/") or "index.html"
                target = os.path.normpath(os.path.join(mock.serve_dir, rel))
                if not target.startswith(mock.serve_dir):
                    return self._json(403, {"error": "forbidden"})
                if not os.path.isfile(target):
                    if "." not in os.path.basename(rel):
                        target = os.path.join(mock.serve_dir, "index.html")
                    else:
                        return self._json(404, {"error": "not_found", "message": path})
                ext = os.path.splitext(target)[1].lower()
                with open(target, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", CONTENT_TYPES.get(ext, "application/octet-stream"))
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self.thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    # ------------------------------------------------------------ 검사 도우미
    def rows(self, table: str) -> list[dict]:
        return list(self.tables.get(table, {}).values())

    def row(self, table: str, row_id: str) -> dict | None:
        return self.tables.get(table, {}).get(row_id)


def _match(row: dict, key: str, expr: str) -> bool:
    op, _, value = str(expr).partition(".")
    actual = row.get(key)
    if op == "eq":
        return str(actual) == value
    if op == "neq":
        return str(actual) != value
    if op in ("gt", "gte", "lt", "lte"):
        a, b = _parse_ts(actual), _parse_ts(value)
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
    if op == "is":
        if value == "null":
            return actual is None
        return str(actual) == value
    return True


if __name__ == "__main__":  # 수동 확인용
    import sys
    port_dir = sys.argv[1] if len(sys.argv) > 1 else None
    mock = MockPostgrest(serve_dir=port_dir).start()
    print("mock supabase:", mock.url, "key=test-anon-key")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        mock.stop()
