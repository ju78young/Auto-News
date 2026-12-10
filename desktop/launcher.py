#!/usr/bin/env python3
"""뉴스 데스크 실행기 — 콘솔 창 없이 서버를 띄우고 작은 상태 창을 연다.

`runtime\\pythonw.exe app\\launcher.py` 로 실행한다(바탕화면 아이콘·설치 완료 후 자동 실행).

* 검은 콘솔 창이 뜨지 않는다(pythonw). 로그는 `data\\server.log` 에 쌓인다.
* 서버를 띄운 뒤 상태 창(`/status.html`)을 Edge/Chrome 의 앱 창(--app)으로 연다.
  → 주소창·탭이 없는 작은 창. 서버 주소·사내망 주소·[뉴스 데스크 열기]·[서버 종료] 버튼.
* 상태 창을 X 로 닫아도 **서버는 계속 실행**된다(실수로 방송 데스크 업무가 끊기지 않게).
  다시 보려면 바탕화면의 [뉴스 데스크] 아이콘을 다시 누르면 된다 — 이미 실행 중이면
  상태 창만 다시 열어 준다.
* 서버 종료는 상태 창의 [서버 종료] 버튼(POST /api/shutdown, 이 PC에서만)으로만 된다.
* 문제가 생기면 `data\\server.log` 에 남기고 Windows 알림 팝업으로 알린다.
* 콘솔에서 로그를 보며 점검하려면 `run_newsdesk.bat` 을 쓴다(같은 서버, 디버그용).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_NAME = "server.log"
LOG_MAX_BYTES = 2_000_000
STATUS_SIZE = (560, 470)

# Windows 에 기본으로 있는 브라우저(앱 창 = 주소창 없는 작은 창)
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def default_data_dir() -> str:
    return os.path.normpath(os.path.join(BASE_DIR, "..", "data"))


def default_docs_dir() -> str:
    return os.path.join(BASE_DIR, "docs")


def log_file_path(data_dir: str) -> str:
    return os.path.join(os.path.abspath(data_dir), LOG_NAME)


def setup_log(data_dir: str) -> str:
    """표준출력·오류를 data\\server.log 로 돌린다(pythonw 에는 콘솔이 없다)."""
    os.makedirs(data_dir, exist_ok=True)
    path = log_file_path(data_dir)
    try:
        if os.path.getsize(path) > LOG_MAX_BYTES:
            os.replace(path, path + ".1")
    except OSError:
        pass
    handle = open(path, "a", encoding="utf-8", buffering=1)
    sys.stdout = handle
    sys.stderr = handle
    return path


def alert(title: str, text: str) -> None:
    """콘솔이 없으니 Windows 알림 팝업으로도 알린다."""
    print(f"[alert] {title}: {text}", flush=True)
    if os.name != "nt":
        return
    try:
        import ctypes
        MB_ICONERROR, MB_TOPMOST = 0x00000010, 0x00040000
        ctypes.windll.user32.MessageBoxW(None, text, title, MB_ICONERROR | MB_TOPMOST)
    except Exception:  # 팝업을 못 띄워도 로그는 남는다
        pass


def server_alive(port: int, timeout: float = 1.2) -> bool:
    """127.0.0.1:port 에 뉴스 데스크가 이미 떠 있는지."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("app") == "NewsDesk"
    except Exception:
        return False


def find_running(port: int, span: int = 12) -> int | None:
    for candidate in range(port, port + span):
        if server_alive(candidate):
            return candidate
    return None


def find_app_browser() -> str | None:
    if os.name != "nt":
        return None
    for path in BROWSERS:
        if os.path.exists(path):
            return path
    return None


def open_status_window(url: str, size: tuple[int, int] = STATUS_SIZE) -> bool:
    """상태 창을 앱 창으로 연다. 브라우저를 못 찾으면 기본 브라우저 탭으로."""
    exe = find_app_browser()
    if exe:
        flags = 0
        if os.name == "nt":
            DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x00000008, 0x00000200
            flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(
                [exe, f"--app={url}", f"--window-size={size[0]},{size[1]}",
                 "--window-position=140,100", "--no-first-run"],
                creationflags=flags, close_fds=True,
            )
            return True
        except OSError:
            pass
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def start_server(args):
    """서버를 이 프로세스 안에서 띄운다 → (app, httpd, thread, port)."""
    sys.path.insert(0, BASE_DIR)
    import server  # noqa: E402  (경로를 맞춘 뒤에 불러온다)

    host = "127.0.0.1" if args.local_only else args.host
    os.makedirs(args.data, exist_ok=True)
    port = server.pick_port("0.0.0.0" if host == "0.0.0.0" else host, args.port)
    app = server.App(args.data, args.docs, host, port, demo=args.demo)
    server.Handler.app = app
    httpd = server.ThreadingHTTPServer((host, port), server.Handler)
    httpd.daemon_threads = True
    app.attach_server(httpd)
    thread = threading.Thread(target=httpd.serve_forever, name="newsdesk-http", daemon=True)
    thread.start()
    return app, httpd, thread, port


def run(args) -> int:
    port = find_running(args.port)
    if port:
        print(f"[실행기] 이미 실행 중입니다(포트 {port}) — 상태 창만 다시 엽니다.", flush=True)
        if not args.no_status_window:
            open_status_window(f"http://127.0.0.1:{port}/status.html")
        return 0

    app, httpd, thread, port = start_server(args)
    print(f"[실행기] 서버 시작: http://127.0.0.1:{port} (host={app.host})", flush=True)
    if not args.no_status_window:
        threading.Timer(0.8, lambda: open_status_window(f"http://127.0.0.1:{port}/status.html")).start()
    try:
        # 서버가 살아 있는 동안 계속 실행. [서버 종료] 버튼이 오면 shutdown_requested 가 선다.
        while not app.shutdown_requested.wait(1.0):
            if not thread.is_alive():
                raise RuntimeError("서버가 예기치 않게 멈췄습니다.")
    except KeyboardInterrupt:
        print("[실행기] Ctrl+C — 서버를 종료합니다.", flush=True)
    finally:
        app.request_shutdown(0.0)
        # 진행 중인 응답([서버 종료] 결과)이 나갈 때까지 기다린 뒤 닫는다
        thread.join(timeout=5)
        try:
            httpd.server_close()
        except Exception:
            pass
        print("[실행기] 종료했습니다.", flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="뉴스 데스크 실행기(콘솔 없이 서버 + 상태 창)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("NEWSDESK_PORT", "8765")))
    ap.add_argument("--host", default=os.environ.get("NEWSDESK_HOST", "0.0.0.0"),
                    help="0.0.0.0 = 사내망 공개(기본), 127.0.0.1 = 이 PC만")
    ap.add_argument("--data", default=os.environ.get("NEWSDESK_DATA", default_data_dir()))
    ap.add_argument("--docs", default=default_docs_dir())
    ap.add_argument("--demo", action="store_true", help="오프라인 모드로 시작")
    ap.add_argument("--local-only", action="store_true", help="이 PC에서만 접속 허용")
    ap.add_argument("--no-status-window", action="store_true", help="상태 창을 열지 않음")
    ap.add_argument("--console", action="store_true", help="로그를 화면에도 보기(디버그)")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    log_path = ""
    if not args.console:
        log_path = setup_log(args.data)
    print(f"\n=== 뉴스 데스크 실행기 {time.strftime('%Y-%m-%d %H:%M:%S')} ===", flush=True)
    try:
        return run(args)
    except SystemExit:
        raise
    except Exception:
        detail = traceback.format_exc()
        print(detail, flush=True)
        last = detail.strip().splitlines()[-1] if detail.strip() else "알 수 없는 오류"
        where = log_path or log_file_path(args.data)
        alert("뉴스 데스크를 시작하지 못했습니다",
              "서버를 시작하는 중 문제가 생겼습니다.\n\n"
              f"{last}\n\n자세한 기록: {where}\n"
              "이 창을 닫고 바탕화면의 [뉴스 데스크]를 다시 눌러 보세요.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
