#!/usr/bin/env python3
"""뉴스 데스크 실행기 — 콘솔 창 없이 서버를 띄우고 **뉴스 데스크 본 화면**을 전용 창으로 연다.

`runtime\\pythonw.exe app\\launcher.py` 로 실행한다(바탕화면 아이콘·설치 완료 후 자동 실행).

* 검은 콘솔 창이 뜨지 않는다(pythonw). 로그는 `data\\server.log` 에 쌓인다.
* 서버를 띄운 뒤 **뉴스 데스크 본 화면**(`http://127.0.0.1:포트/`)을 Edge/Chrome 의 앱 창(--app)
  으로 연다 → 주소창·탭이 없는 큰 프로그램 창(화면에 맞춰 1440×900 근처, 앱 아이콘).
  작은 '서버 상태' 창은 기본으로 열지 않는다(설정 탭의 [서버 상태 · 사내망 접속]으로 옮겼다).
* 창을 X 로 닫아도 **서버는 계속 실행**된다(실수로 방송 데스크 업무가 끊기지 않게).
  다시 보려면 바탕화면의 [뉴스 데스크] 아이콘을 다시 누르면 된다 — 이미 실행 중이면
  중복 서버 없이 본 화면 창만 다시 열어 준다.
* 브라우저(Edge/Chrome)를 찾지 못하면 기본 브라우저 탭으로 연다.
* 서버 종료는 설정 → [서버 완전 종료](POST /api/shutdown, 이 PC에서만)로만 된다.
* 문제가 생기면 `data\\server.log` 에 남기고 Windows 알림 팝업으로 알린다.
* 콘솔에서 로그를 보며 점검하려면 `run_newsdesk.bat` 을 쓴다(같은 실행기, --console).
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_NAME = "server.log"
LAUNCHER_LOG_NAME = "launcher.log"
LOG_MAX_BYTES = 2_000_000

# 전용 창 크기 — 화면이 작으면 화면에 맞춰 줄인다.
APP_WINDOW_SIZE = (1440, 900)
MIN_APP_WINDOW = (1024, 640)
STATUS_SIZE = (560, 470)          # 상태 창(필요할 때만: --status)

# Windows 에 기본으로 있는 브라우저(앱 창 = 주소창·탭 없는 프로그램 창)
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
)


def default_data_dir() -> str:
    return os.path.normpath(os.path.join(BASE_DIR, "..", "data"))


def default_docs_dir() -> str:
    return os.path.join(BASE_DIR, "docs")


def log_file_path(data_dir: str) -> str:
    return os.path.join(os.path.abspath(data_dir), LOG_NAME)


def launcher_log_path(data_dir: str) -> str:
    return os.path.join(os.path.abspath(data_dir), LAUNCHER_LOG_NAME)


def launcher_log(data_dir: str, text: str) -> None:
    r"""실행기 자체의 시작·실패 기록 — pythonw 는 콘솔이 없어 조용히 죽기 쉽다.

    설치본 기본 위치는 `%LOCALAPPDATA%\NewsDesk\data\launcher.log` (data\ 가 설치 폴더의 data).
    로그 폴더를 쓰지 못해도 절대 예외를 밖으로 던지지 않는다.
    """
    try:
        os.makedirs(data_dir, exist_ok=True)
        with open(launcher_log_path(data_dir), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
    except Exception:
        pass


def fallback_data_dir() -> str:
    r"""로그 폴더를 쓰지 못할 때도 남길 최후의 위치 — %LOCALAPPDATA%\NewsDesk\data."""
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return os.path.join(local, "NewsDesk", "data")
    return default_data_dir()


def safe_print(text: str) -> None:
    """pythonw(콘솔 없음)에서는 sys.stdout 이 None — 출력 실패로 실행기가 죽지 않게."""
    try:
        print(text, flush=True)
    except Exception:
        pass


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
    safe_print(f"[alert] {title}: {text}")
    if os.name != "nt":
        return
    try:
        import ctypes
        MB_ICONERROR, MB_TOPMOST = 0x00000010, 0x00040000
        ctypes.windll.user32.MessageBoxW(None, text, title, MB_ICONERROR | MB_TOPMOST)
    except Exception:  # 팝업을 못 띄워도 로그는 남는다
        pass


def health_info(port: int, timeout: float = 1.2) -> dict | None:
    """127.0.0.1:port 의 /api/health 응답(뉴스 데스크 서버일 때만)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict) and data.get("app") == "NewsDesk":
            return data
    except Exception:
        pass
    return None


def server_alive(port: int, timeout: float = 1.2) -> bool:
    """127.0.0.1:port 에 뉴스 데스크가 이미 떠 있는지."""
    return health_info(port, timeout=timeout) is not None


def server_version(port: int, timeout: float = 1.2) -> str | None:
    """떠 있는 서버의 /api/health 버전(없으면 None)."""
    info = health_info(port, timeout=timeout)
    return str(info.get("version") or "") if info else None


def current_server_version() -> str:
    """이 실행기와 함께 있는 server.py 의 VERSION."""
    try:
        if BASE_DIR not in sys.path:
            sys.path.insert(0, BASE_DIR)
        import server  # noqa: E402
        return str(getattr(server, "VERSION", "") or "")
    except Exception:
        return ""


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.05) -> bool:
    """TCP 로 포트가 열려 있는지 아주 짧게 확인한다.

    Windows 에서는 닫힌 localhost 포트에 connect 가 SYN 재시도(약 2초)로 늦게 실패한다.
    timeout 을 0.05초로 끊어 두면 닫힌 포트 12개를 살펴도 몇십 밀리초 안에 끝난다.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex((host, port)) == 0
    except OSError:
        return False


# 마지막 스캔 결과 — run() 이 '같은 버전 없음' 뒤 곧바로 '옛 버전 서버' 판정을 할 때
# 같은 포트 범위를 두 번 훑지 않도록 짧은 동안 보관한다.
_SCAN_CACHE = {"key": None, "ts": 0.0, "servers": {}}
_SCAN_CACHE_TTL = 3.0


def scan_running_servers(port: int, span: int = 12, probe_timeout: float = 0.05,
                         health_timeout: float = 0.8) -> dict[int, dict]:
    """port .. port+span-1 에서 실제로 열린 뉴스 데스크 서버를 **한 번에** 찾는다.

    ① 12개 포트를 ThreadPoolExecutor 로 병렬 TCP 프로브(짧은 timeout) → 닫힌 포트는 즉시 통과
    ② TCP 가 열린 포트에만 /api/health 를 불러 {port: health_json} 을 돌려준다.
    """
    candidates = list(range(port, port + max(1, span)))

    def probe(p: int) -> tuple[int, dict | None]:
        if not port_open(p, timeout=probe_timeout):
            return p, None
        return p, health_info(p, timeout=health_timeout)

    servers: dict[int, dict] = {}
    workers = min(len(candidates), 16) or 1
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="newsdesk-probe") as pool:
        for p, info in pool.map(probe, candidates):
            if info:
                servers[p] = info
    _SCAN_CACHE.update(key=(port, span), ts=time.monotonic(), servers=servers)
    return servers


def recent_scan(port: int, span: int = 12) -> dict[int, dict] | None:
    """방금(3초 안) 같은 범위를 스캔한 결과가 있으면 돌려준다."""
    if _SCAN_CACHE.get("key") == (port, span) and (time.monotonic() - float(_SCAN_CACHE.get("ts") or 0)) < _SCAN_CACHE_TTL:
        return dict(_SCAN_CACHE.get("servers") or {})
    return None


def find_running(port: int, span: int = 12, version: str | None = None) -> int | None:
    """떠 있는 뉴스 데스크 서버 포트.

    version 을 주면 /api/health 의 버전이 같은 서버만 찾는다 — 버전이 다르면
    옛 서버를 내리고 새 버전으로 교체 기동해야 한다.
    한 번의 스캔(scan_running_servers)으로 같은 버전·옛 버전을 모두 판별한다.
    """
    servers = scan_running_servers(port, span)
    for candidate in sorted(servers):
        info = servers[candidate]
        if version is not None and str(info.get("version") or "") != str(version):
            continue
        return candidate
    return None


def request_shutdown(port: int, timeout: float = 2.0) -> bool:
    """옛 버전 서버에 /api/shutdown 을 보낸다(127.0.0.1 에서만 허용).

    v2.2.3 — 서버의 CSRF 방어(_guard_local_control)가 로컬 실행기 요청만 통과시키도록
    실행기 헤더(X-NewsDesk-Launcher)를 함께 보낸다.
    """
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"{}", method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-NewsDesk-Launcher", "newsdesk-desktop")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
        return True
    except Exception:
        return False


def wait_port_free(port: int, timeout: float = 15.0) -> bool:
    """옛 서버가 내려가 포트가 비고 다시 bind 할 수 있을 때까지 기다린다."""
    end = time.time() + timeout
    while time.time() < end:
        if not server_alive(port, timeout=0.4):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    s.bind(("127.0.0.1", port))
                return True
            except OSError:
                pass
        time.sleep(0.2)
    return False


def replace_old_server(port: int, timeout: float = 15.0) -> bool:
    """버전이 다른 옛 서버를 정상 종료(/api/shutdown)시키고 포트가 비기를 기다린다."""
    if not request_shutdown(port):
        return False
    return wait_port_free(port, timeout=timeout)


def find_app_browser() -> str | None:
    if os.name != "nt":
        return None
    for path in BROWSERS:
        if path and os.path.exists(path):
            return path
    return None


def screen_work_area() -> tuple[int, int] | None:
    """화면 크기(Windows). 알 수 없으면 None."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDPIAware()      # 고해상도(125%·150%)에서도 실제 픽셀
        except Exception:
            pass
        width, height = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
        if width > 200 and height > 200:
            return width, height
    except Exception:
        pass
    return None


def app_window_size(screen: tuple[int, int] | None = None) -> tuple[int, int]:
    """전용 창 크기 — 기본 1440×900, 화면이 작으면 화면의 92%까지 줄인다."""
    screen = screen or screen_work_area()
    if not screen:
        return APP_WINDOW_SIZE
    sw, sh = screen
    width = max(MIN_APP_WINDOW[0], min(sw - 40, int(sw * 0.92), APP_WINDOW_SIZE[0]))
    height = max(MIN_APP_WINDOW[1], min(sh - 80, int(sh * 0.90), APP_WINDOW_SIZE[1]))
    return width, height


def app_window_command(exe: str, url: str, size: tuple[int, int] | None = None,
                       screen: tuple[int, int] | None = None) -> list[str]:
    """Edge/Chrome 를 '앱 창'(주소창·탭 없음)으로 띄우는 명령줄."""
    width, height = size or app_window_size(screen)
    args = [exe, f"--app={url}", f"--window-size={width},{height}"]
    area = screen if screen is not None else screen_work_area()
    if area:
        x = max(0, (area[0] - width) // 2)
        y = max(0, (area[1] - height) // 2 - 20)
        args.append(f"--window-position={x},{y}")
    args += ["--no-first-run", "--no-default-browser-check"]
    return args


def _spawn(args: list[str]) -> bool:
    flags = 0
    if os.name == "nt":
        DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x00000008, 0x00000200
        flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(args, creationflags=flags, close_fds=True)
        return True
    except OSError:
        return False


def open_app_window(url: str, size: tuple[int, int] | None = None,
                    browser: str | None = None, screen: tuple[int, int] | None = None) -> bool:
    """본 화면을 전용 프로그램 창으로 연다. 브라우저를 못 찾으면 기본 브라우저 탭으로."""
    exe = browser if browser is not None else find_app_browser()
    if exe:
        if _spawn(app_window_command(exe, url, size, screen)):
            return True
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def open_status_window(url: str, size: tuple[int, int] = STATUS_SIZE) -> bool:
    """작은 서버 상태 창(호환용, --status). 본 화면은 open_app_window 를 쓴다."""
    return open_app_window(url, size=size)


def local_url(host: str, port: int) -> str:
    """이 PC에서 열 주소 — 0.0.0.0(사내망 공개)이면 127.0.0.1, 특정 IP로 묶었으면 그 IP."""
    h = str(host or "").strip()
    if h in ("", "0.0.0.0", "::", "[::]"):
        h = "127.0.0.1"
    if h.count(":") and not h.startswith("["):
        h = "[" + h + "]"          # IPv6
    return f"http://{h}:{port}/"


def url_alive(base_url: str, timeout: float = 1.2) -> bool:
    """이 주소에 뉴스 데스크 서버가 살아 있는지(base_url 은 '/'(으)로 끝난다)."""
    try:
        with urllib.request.urlopen(base_url + "api/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("app") == "NewsDesk"
    except Exception:
        return False


def wait_and_open(base_url: str, url: str, size: tuple[int, int] | None = None,
                  timeout: float = 20.0) -> None:
    """서버가 응답하기 시작하면 창을 연다(너무 일찍 열어 오류 페이지가 뜨지 않게)."""
    end = time.time() + timeout
    while time.time() < end:
        if url_alive(base_url, timeout=0.6):
            break
        time.sleep(0.2)
    open_app_window(url, size=size)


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
    def open_window_for(host: str, port: int) -> bool:
        url = local_url(host, port) + ("status.html" if args.status else "")
        return open_app_window(url, size=STATUS_SIZE if args.status else None)

    cur_ver = current_server_version()
    port = find_running(args.port, version=cur_ver) if cur_ver else find_running(args.port)
    if port:
        print(f"[실행기] 이미 실행 중입니다(포트 {port}) — 창만 다시 엽니다.", flush=True)
        if not args.no_window:
            open_window_for("127.0.0.1", port)
        return 0
    # v2.1.3 — 포트를 잡고 있는 서버가 옛 버전이면 정상 종료시킨 뒤 새 버전을 띄운다.
    # (재설치·업데이트 후 옛 서버가 남아 '없는 주소입니다 (404)'가 계속되던 문제)
    # 위 find_running 이 방금 스캔한 결과를 그대로 쓴다(같은 포트 범위를 두 번 훑지 않는다).
    servers = recent_scan(args.port, 12)
    if servers is None:
        servers = scan_running_servers(args.port, 12)
    stale = min(servers) if servers else None
    if stale is not None:
        cur = cur_ver or "?"
        old = server_version(stale) or "?"
        print(f"[실행기] 옛 버전 서버(v{old}, 포트 {stale})를 종료하고 v{cur}로 교체합니다.", flush=True)
        if replace_old_server(stale):
            print(f"[실행기] 옛 서버 종료 완료(포트 {stale}) — 새 버전을 시작합니다.", flush=True)
        else:
            print(f"[실행기] 옛 서버를 종료하지 못했습니다(포트 {stale}) — 다음 빈 포트에 새 버전을 시작합니다.", flush=True)

    app, httpd, thread, port = start_server(args)
    url = local_url(app.host, port) + ("status.html" if args.status else "")
    print(f"[실행기] 서버 시작: http://127.0.0.1:{port} (host={app.host}) → 창 열기: {url}", flush=True)
    # 설정 화면의 [전용 창으로 열기]가 실행기와 같은 프로세스에서 창을 열 수 있게 연결한다.
    app.open_window = lambda: open_window_for(app.host, app.port)
    if not args.no_window:
        threading.Thread(target=wait_and_open, args=(local_url(app.host, port), url),
                         kwargs={"size": STATUS_SIZE if args.status else None},
                         name="newsdesk-window", daemon=True).start()
    try:
        # 서버가 살아 있는 동안 계속 실행. [서버 완전 종료] 버튼이 오면 shutdown_requested 가 선다.
        while not app.shutdown_requested.wait(1.0):
            if not thread.is_alive():
                raise RuntimeError("서버가 예기치 않게 멈췄습니다.")
    except KeyboardInterrupt:
        print("[실행기] Ctrl+C — 서버를 종료합니다.", flush=True)
    finally:
        app.request_shutdown(0.0)
        # 진행 중인 응답([서버 완전 종료] 결과)이 나갈 때까지 기다린 뒤 닫는다
        thread.join(timeout=5)
        try:
            httpd.server_close()
        except Exception:
            pass
        print("[실행기] 종료했습니다.", flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="뉴스 데스크 실행기(콘솔 없이 서버 + 전용 창)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("NEWSDESK_PORT", "8765")))
    ap.add_argument("--host", default=os.environ.get("NEWSDESK_HOST", "0.0.0.0"),
                    help="0.0.0.0 = 사내망 공개(기본), 127.0.0.1 = 이 PC만")
    ap.add_argument("--data", default=os.environ.get("NEWSDESK_DATA", default_data_dir()))
    ap.add_argument("--docs", default=default_docs_dir())
    ap.add_argument("--demo", action="store_true", help="오프라인 모드로 시작")
    ap.add_argument("--local-only", action="store_true", help="이 PC에서만 접속 허용")
    ap.add_argument("--no-window", "--no-status-window", dest="no_window", action="store_true",
                    help="창을 열지 않음(서버만)")
    ap.add_argument("--status", action="store_true", help="본 화면 대신 작은 서버 상태 창을 연다")
    ap.add_argument("--console", action="store_true", help="로그를 화면에도 보기(디버그)")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    launcher_log(args.data, f"실행기 시작 — exe={sys.executable} argv={list(sys.argv[1:])} base={BASE_DIR}")
    log_path = ""
    if not args.console:
        try:
            log_path = setup_log(args.data)
        except Exception:
            launcher_log(fallback_data_dir(), "server.log 를 열지 못했습니다:\n" + traceback.format_exc())
            alert("뉴스 데스크를 시작하지 못했습니다",
                  "로그 파일(data\\server.log)을 열지 못했습니다.\n"
                  "설치 폴더에 쓰기 권한이 있는지 확인해 주세요.\n\n"
                  f"자세한 기록: {launcher_log_path(fallback_data_dir())}")
            return 1
    safe_print(f"\n=== 뉴스 데스크 실행기 {time.strftime('%Y-%m-%d %H:%M:%S')} ===")
    try:
        rc = run(args)
        launcher_log(args.data, f"정상 종료 (코드 {rc})")
        return rc
    except SystemExit:
        raise
    except Exception:
        detail = traceback.format_exc()
        safe_print(detail)
        last = detail.strip().splitlines()[-1] if detail.strip() else "알 수 없는 오류"
        where = log_path or log_file_path(args.data)
        launcher_log(args.data, "시작 실패\n" + detail)
        alert("뉴스 데스크를 시작하지 못했습니다",
              "서버를 시작하는 중 문제가 생겼습니다.\n\n"
              f"{last}\n\n자세한 기록: {where}\n"
              f"실행기 기록: {launcher_log_path(args.data)}\n"
              "이 창을 닫고 바탕화면의 [뉴스 데스크]를 다시 눌러 보세요.")
        return 1


if __name__ == "__main__":
    # pythonw.exe 는 콘솔이 없어, main() 밖에서 난 오류도 조용히 사라진다 → 최후 기록 + 팝업
    try:
        _rc = main()
    except SystemExit:
        raise
    except BaseException:
        _detail = traceback.format_exc()
        _fallback = fallback_data_dir()
        launcher_log(_fallback, "치명적 오류\n" + _detail)
        _last = _detail.strip().splitlines()[-1] if _detail.strip() else "알 수 없는 오류"
        alert("뉴스 데스크를 시작하지 못했습니다",
              "실행기를 시작하지 못했습니다.\n\n"
              f"{_last}\n\n자세한 기록: {launcher_log_path(_fallback)}")
        raise SystemExit(1)
    raise SystemExit(_rc)
