"""앱 내 자동 업데이트 — GitHub Releases 확인·내려받기·교체.

* 새 버전 확인: https://api.github.com/repos/<repo>/releases/latest
* 적용: 내려받은 zip 안의 `app/` 폴더만 현재 app 폴더에 덮어쓴다.
  (`data/` 사용자 데이터, `runtime/` 파이썬은 건드리지 않는다)
* 교체는 **이 프로그램 자신만** 종료한 뒤 별도 도우미 프로세스가 수행한다.
  다른 실행 중인 프로그램은 찾지도, 끄지도 않는다.

민감 정보 없음: 저장소 이름만 상수로 두고 토큰은 환경변수에서만 읽는다.
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

REPO = os.environ.get("NEWSDESK_UPDATE_REPO", "ju78young/Auto-News")
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
USER_AGENT = "NewsDesk-Updater/1.0"


class Error(RuntimeError):
    """업데이트 확인/적용 중 사용자에게 보여 줄 오류."""


def _version_tuple(v: str) -> tuple:
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    a, b = _version_tuple(latest), _version_tuple(current)
    return a > b


def _headers() -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    token = os.environ.get("NEWSDESK_GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def _get(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise Error(
                "릴리즈를 찾을 수 없습니다. 저장소가 비공개이면 기자 PC에서 내려받을 수 없습니다. "
                "저장소를 공개로 바꾸거나 NEWSDESK_GITHUB_TOKEN 을 설정하세요.")
        if exc.code in (401, 403):
            raise Error(f"GitHub 접근이 거부되었습니다({exc.code}). 저장소 공개 여부/토큰을 확인하세요.")
        raise Error(f"GitHub 오류 {exc.code}")
    except urllib.error.URLError as exc:
        raise Error(f"인터넷에 연결할 수 없습니다: {exc.reason}")


def check(current: str) -> dict:
    data = _get(API_LATEST)
    latest = str(data.get("tag_name") or data.get("name") or "").lstrip("vV")
    assets = []
    for a in data.get("assets") or []:
        assets.append({
            "name": a.get("name", ""),
            "size": a.get("size", 0),
            "url": a.get("browser_download_url", ""),
        })
    portable = next((a for a in assets if a["name"].lower().endswith(".zip")
                     and "portable" in a["name"].lower()), None)
    if not portable:
        portable = next((a for a in assets if a["name"].lower().endswith(".zip")), None)
    setup = next((a for a in assets if a["name"].lower().endswith(".exe")), None)
    return {
        "current": current,
        "latest": latest,
        "update_available": bool(latest) and is_newer(latest, current),
        "published_at": data.get("published_at"),
        "notes": (data.get("body") or "")[:3000],
        "html_url": data.get("html_url", ""),
        "assets": assets,
        "portable": portable,
        "setup": setup,
        "repo": REPO,
        "platform": platform.system(),
    }


def download(url: str, dest_dir: str, progress=None) -> str:
    os.makedirs(dest_dir, exist_ok=True)
    name = os.path.basename(url.split("?")[0]) or "update.zip"
    path = os.path.join(dest_dir, name)
    req = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=120) as resp, open(path, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except urllib.error.HTTPError as exc:
        raise Error(f"업데이트 파일을 내려받지 못했습니다({exc.code}).")
    if os.path.getsize(path) < 1024:
        raise Error("내려받은 파일이 비어 있습니다.")
    return path


HELPER = r'''
import json, os, shutil, subprocess, sys, time, zipfile

def alive(pid):
    try:
        if os.name == "nt":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259  # STILL_ACTIVE
        os.kill(pid, 0)
        return True
    except Exception:
        return False

def main():
    cfg = json.loads(sys.argv[1])
    pid, zip_path, app_dir, root = cfg["pid"], cfg["zip"], cfg["app"], cfg["root"]
    log_path = os.path.join(os.path.dirname(zip_path), "update.log")
    def log(*a):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(" ".join(str(x) for x in a) + "\n")
    log("wait for pid", pid)
    for _ in range(240):
        if not alive(pid):
            break
        time.sleep(0.5)
    work = os.path.join(os.path.dirname(zip_path), "extract")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(work)
        src = None
        for dirpath, dirnames, filenames in os.walk(work):
            if os.path.basename(dirpath) == "app" and "server.py" in filenames:
                src = dirpath
                break
        if not src:
            log("app folder not found in zip")
            return 2
        backup = os.path.join(root, "backup", "app_" + time.strftime("%Y%m%d_%H%M%S"))
        if os.path.isdir(app_dir):
            shutil.copytree(app_dir, backup, ignore=shutil.ignore_patterns("__pycache__", "data"))
        for name in os.listdir(src):
            s = os.path.join(src, name)
            d = os.path.join(app_dir, name)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)
        log("updated ->", app_dir, "backup:", backup)
    except Exception as exc:
        log("ERROR", repr(exc))
        return 3
    # 재시작도 콘솔 없이 — 실행기(pythonw + launcher.py)가 있으면 그것을 쓴다
    launcher_py = os.path.join(app_dir, "launcher.py")
    pythonw = os.path.join(root, "runtime", "pythonw.exe")
    launcher_bat = os.path.join(root, "run_newsdesk.bat")
    try:
        if os.name == "nt" and os.path.exists(pythonw) and os.path.exists(launcher_py):
            subprocess.Popen([pythonw, launcher_py], cwd=root, creationflags=0x00000008)
        elif os.name == "nt" and os.path.exists(launcher_bat):
            subprocess.Popen(["cmd", "/c", launcher_bat], cwd=root, creationflags=0x00000008)
        else:
            subprocess.Popen([sys.executable, os.path.join(app_dir, "server.py")],
                             cwd=app_dir, creationflags=0x00000008 if os.name == "nt" else 0)
    except Exception as exc:
        log("restart failed", repr(exc))
    return 0

sys.exit(main())
'''


def _app_root(app_dir: str) -> str:
    """app 폴더의 한 단계 위(런처/데이터가 있는 설치 루트)."""
    return os.path.dirname(os.path.abspath(app_dir))


def apply_update(zip_path: str, app_dir: str, pid: int | None = None) -> dict:
    """도우미 프로세스를 띄우고, 이 프로세스만 곧 종료한다(호출부에서 처리)."""
    pid = pid or os.getpid()
    app_dir = os.path.abspath(app_dir)
    root = _app_root(app_dir)
    helper_dir = os.path.dirname(zip_path)
    helper_path = os.path.join(helper_dir, "newsdesk_update_helper.py")
    with open(helper_path, "w", encoding="utf-8") as f:
        f.write(HELPER)
    cfg = json.dumps({"pid": pid, "zip": zip_path, "app": app_dir, "root": root})
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([sys.executable, helper_path, cfg], close_fds=True, **kwargs)
    return {"scheduled": True, "helper": helper_path, "zip": zip_path, "app_dir": app_dir,
            "root": root, "pid": pid}
