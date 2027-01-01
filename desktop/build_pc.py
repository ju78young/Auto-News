#!/usr/bin/env python3
"""포터블 실행 패키지 빌드 (Windows, 설치 불필요).

  python3 desktop/build_pc.py --version 2.2.5
  python3 desktop/build_pc.py --version 2.2.5 --brand-logo logo.png --brand-channel '우리방송' --personal

만들어지는 것:
  dist/NewsDesk_Portable_v<버전>.zip
    NewsDesk_Portable/
      runtime/            Windows용 파이썬(임베디드) — 업데이트해도 그대로
      app/                server.py 등 프로그램 + docs/  — 업데이터가 교체하는 부분
      data/               (personal 빌드에서만 로고 같은 초기값)
      run_newsdesk.bat        (디버그 — 콘솔에서 로그 보기)
      run_newsdesk_silent.vbs (창 없이 실행)
      README.txt
      version.txt

  * 공개 배포물에는 방송사 로고/이름을 넣지 않는다. --brand-logo 는 --personal 과 함께만 쓴다.
"""
from __future__ import annotations

import argparse
import base64
import glob
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
PY_EMBED_URL = ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip")

# desktop/ 아래 하위 패키지(docs·__pycache__ 제외) — 빠지면 서버가 import 오류로 죽는다.
# v2.2.5 — vendor(오프라인 맞춤법 검사 matchum) 포함: 포터블·설치판에서도 그대로 동작한다.
APP_SUBPACKAGES = ("ubc_adapter", "vendor")
# 포터블 app\ 폴더에 반드시 있어야 하는 파일(빌드 후 확인).
REQUIRED_APP_FILES = (
    "server.py", "launcher.py", "app.ico", "docs/index.html",
    "demo_articles.py", "demo_samples.py", "docs/demo_samples.js",
    "docs/sync.js", "docs/app.js", "docs/styles_v2.css",
    "ubc_adapter/__init__.py", "ubc_adapter/codes.py", "ubc_adapter/mock_repo.py",
    "vendor/__init__.py", "vendor/matchum.py", "vendor/LICENSE",
)
# 임베디드 파이썬 ._pth 에 넣을 app 폴더( runtime 폴더 기준 상대경로 )
PTH_APP_LINE = r"..\app"


def log(*a):
    print(*a, flush=True)


def fetch_python(cache_dir: str) -> str:
    os.makedirs(cache_dir, exist_ok=True)
    name = os.path.basename(PY_EMBED_URL)
    path = os.path.join(cache_dir, name)
    if os.path.exists(path) and os.path.getsize(path) > 5_000_000:
        log(f"[runtime] 캐시 사용: {path}")
        return path
    env = os.environ.get("NEWSDESK_PY_EMBED")
    if env and os.path.exists(env):
        log(f"[runtime] 환경변수 사용: {env}")
        return env
    log(f"[runtime] 내려받는 중: {PY_EMBED_URL}")
    tmp = path + ".part"
    with urllib.request.urlopen(PY_EMBED_URL, timeout=120) as resp, open(tmp, "wb") as f:
        shutil.copyfileobj(resp, f)
    os.replace(tmp, path)
    log(f"[runtime] 완료 ({os.path.getsize(path) / 1e6:.1f} MB)")
    return path


def verify_app(app_dir: str) -> None:
    """포터블 app 폴더에 실행에 꼭 필요한 파일·패키지가 들어갔는지 확인한다."""
    missing = [rel for rel in REQUIRED_APP_FILES
               if not os.path.isfile(os.path.join(app_dir, *rel.split("/")))]
    if missing:
        raise SystemExit("app 폴더에 빠진 파일이 있습니다: " + ", ".join(missing))
    log(f"[app] 확인 완료 — 필수 파일 {len(REQUIRED_APP_FILES)}개 · 하위 패키지 {', '.join(APP_SUBPACKAGES)}")


def copy_app(stage: str) -> None:
    app = os.path.join(stage, "app")
    os.makedirs(app, exist_ok=True)
    for name in os.listdir(BASE):
        if not name.endswith(".py"):
            continue
        if name in ("build_pc.py", "build_setup.py", "make_icon.py"):
            continue
        shutil.copy2(os.path.join(BASE, name), os.path.join(app, name))
    for extra in ("app.ico", "oauth_client.example.json"):
        src = os.path.join(BASE, extra)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app, extra))
    # v2.0 부터 생긴 하위 패키지(ubc_adapter) — v2.0.0 포터블에 빠져 서버가 실행 직후 죽었다.
    for pkg in APP_SUBPACKAGES:
        src = os.path.join(BASE, pkg)
        if not os.path.isdir(src):
            raise SystemExit(f"desktop/{pkg} 폴더가 없습니다.")
        shutil.copytree(src, os.path.join(app, pkg),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(os.path.join(ROOT, "docs"), os.path.join(app, "docs"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("README.md", "LICENSE", "supabase_schema.sql"):
        src = os.path.join(ROOT, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app, name))
    verify_app(app)


LAUNCHER = r"""@echo off
chcp 65001 >nul
title 뉴스 데스크 (콘솔·디버그)
cd /d "%~dp0"
if not exist "data" mkdir "data"
echo ================================================================
echo   뉴스 데스크를 시작합니다 — 뉴스 데스크 본 화면이 전용 창으로 열립니다.
echo   이 창은 로그 보기용입니다. 닫아도 서버는 계속 실행됩니다.
echo ================================================================
runtime\python.exe "app\launcher.py" --console %*
set RC=%ERRORLEVEL%
echo.
echo 실행기가 종료되었습니다. (코드 %RC%)
pause
"""

README_TXT = """뉴스 데스크 — 기사·큐시트·프롬프터·송출 리스트
====================================================

[처음 실행]
1. run_newsdesk_silent.vbs 를 더블클릭하세요. (검은 콘솔 창 없이 실행됩니다)
   · 콘솔에서 로그를 보며 점검하려면 run_newsdesk.bat 을 쓰세요.
2. 뉴스 데스크 본 화면이 **전용 창**(주소창·탭 없는 큰 프로그램 창)으로 바로 열립니다.
   · 창을 X 로 닫아도 서버는 계속 실행됩니다. 다시 보려면 같은 파일을 다시 누르세요.
   · 서버를 끌 때만 설정 → [서버 상태 · 사내망 접속] → [서버 완전 종료]를 누르세요.
3. 다른 PC·폰에서도 보려면 같은 화면의 '사내망에서' 주소를 브라우저에 입력하세요.
     이 PC에서 :  http://127.0.0.1:8765
     사내망에서:  http://192.168.x.x:8765
4. 처음 한 번 관리자 비밀번호(4자 이상)를 만드세요.
5. 사내망의 다른 PC·태블릿·폰은 '사내망에서' 주소로 접속하면 됩니다.
   (Windows 방화벽에서 이 포트의 인바운드 허용이 필요할 수 있습니다.)

* 서버 상태·사내망 주소·[주소 복사]·[웹 브라우저로 열기]·[서버 완전 종료]는
  뉴스 데스크 → 설정 → [서버 상태 · 사내망 접속] 안에 있습니다.
* 문제가 생기면 이 폴더의 data\\server.log 를 여세요. 마지막 오류가 남아 있습니다.
* 데이터는 이 폴더의 data\\ 에 저장됩니다. 통째로 복사하면 백업입니다.
* 프로그램 업데이트: 설정 → 프로그램 업데이트 → [업데이트 확인]
  (app\\ 폴더만 교체하며 data\\ 는 그대로 둡니다.)

자세한 설명: app\\README.md
"""

SILENT_VBS = """' NewsDesk - start without console window (portable).
' ASCII only: wscript.exe does not read a UTF-8 BOM correctly.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here
q = Chr(34)
sh.Run q & here & "\\runtime\\pythonw.exe" & q & " " & q & here & "\\app\\launcher.py" & q, 0, False
"""


def make_branding(stage: str, logo_path: str, label: str = "") -> None:
    with open(logo_path, "rb") as f:
        raw = f.read()
    ext = os.path.splitext(logo_path)[1].lower().lstrip(".")
    mime = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg", "webp": "webp", "svg": "svg+xml"}.get(ext, "png")
    doc = {
        "logo_data": f"data:image/{mime};base64," + base64.b64encode(raw).decode("ascii"),
        "logo_name": os.path.basename(logo_path),
        "updated_at": None,
        "updated_by": "빌드 기본값",
        "rev": 1,
    }
    data_dir = os.path.join(stage, "data")
    os.makedirs(data_dir, exist_ok=True)
    with open(os.path.join(data_dir, "branding.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    log(f"[brand] 기본 로고 적용: {os.path.basename(logo_path)} ({len(raw)} bytes)")


def make_channel(stage: str, name: str) -> None:
    """개인용 빌드의 기본 채널 이름 — 인쇄 머리말이 '<채널> 뉴스 (오후)' 처럼 찍힌다.

    settings.json 은 저장된 키만 덮어쓰므로 channel_title 한 줄만 넣어도 안전하다.
    """
    data_dir = os.path.join(stage, "data")
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, "settings.json")
    doc = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f) or {}
        except (json.JSONDecodeError, OSError):
            doc = {}
    doc["channel_title"] = name
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    log(f"[brand] 기본 채널 이름: {name}")


def patch_pth(runtime: str) -> None:
    """임베디드 파이썬 python3XX._pth 에 `..\\app` 를 추가한다.

    `._pth` 파일이 있으면 파이썬은 스크립트 폴더를 sys.path 에 자동으로 넣지 않는다.
    `runtime\\pythonw.exe app\\launcher.py` 로 바로 띄웠을 때 app 폴더를 찾도록 명시한다.
    (임베디드 배포판의 `#import site` 줄은 주석 그대로 둔다 — site-packages 가 없다.)
    """
    pths = sorted(glob.glob(os.path.join(runtime, "python3*._pth")))
    if not pths:
        raise SystemExit("런타임에 python3XX._pth 가 없습니다: " + runtime)
    pth = pths[0]
    raw = open(pth, encoding="utf-8-sig").read().splitlines()
    if PTH_APP_LINE not in [ln.strip() for ln in raw]:
        out, inserted = [], False
        for ln in raw:
            if not inserted and ln.strip().startswith("#"):
                out.append(PTH_APP_LINE)
                inserted = True
            out.append(ln.rstrip())
        if not inserted:
            out.append(PTH_APP_LINE)
        with open(pth, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("\n".join(out) + "\n")
    log(f"[runtime] python312._pth 보정: {PTH_APP_LINE}")


def verify_runtime(runtime: str) -> None:
    """내장 파이썬 런타임이 실행기(pythonw + launcher.py)를 돌릴 수 있는지 확인한다.

    * pythonw.exe 가 있어야 콘솔 없이 뜬다.
    * python312._pth 에 python312.zip 과 `.`(런타임 폴더), `..\app`(앱 폴더)가 있어야
      표준 라이브러리와 뉴스 데스크 모듈을 찾는다.
      (tkinter 는 embeddable 배포판에 들어 있지 않다 — 실행기는 쓰지 않는다.)
    """
    need = ["python.exe", "pythonw.exe", "python312.zip", "python312._pth", "python312.dll", "_socket.pyd", "_ssl.pyd", "_sqlite3.pyd", "sqlite3.dll"]
    missing = [name for name in need if not os.path.exists(os.path.join(runtime, name))]
    if missing:
        raise SystemExit(f"런타임에 빠진 파일이 있습니다: {', '.join(missing)}")
    pth = os.path.join(runtime, "python312._pth")
    lines = [line.strip() for line in open(pth, encoding="utf-8-sig").read().splitlines()]
    entries = [line for line in lines if line and not line.startswith("#")]
    for want in ("python312.zip", ".", PTH_APP_LINE):
        if want not in entries:
            raise SystemExit(f"python312._pth 에 '{want}' 항목이 없습니다: {entries}")
    log(f"[runtime] 확인 완료 — python312._pth: {entries}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 포터블 패키지 빌드")
    ap.add_argument("--version", default="2.2.5")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--brand-logo", default="")
    ap.add_argument("--brand-label", default="")
    ap.add_argument("--brand-channel", default="", help="개인용 기본 채널 이름 — 인쇄 머리말에 붙는다")
    ap.add_argument("--personal", action="store_true", help="개인/사내용 빌드(로고 포함). 공개 배포 금지")
    ap.add_argument("--no-runtime", action="store_true", help="파이썬 런타임 없이 소스만(개발 확인용)")
    ap.add_argument("--skip-download", action="store_true")
    args = ap.parse_args(argv)

    if args.brand_logo and not args.personal:
        log("오류: 로고가 들어간 빌드는 개인용입니다. --personal 을 함께 지정하세요.")
        return 2
    if args.brand_channel and not args.personal:
        log("오류: 채널 이름 기본값도 개인용 빌드에만 넣습니다. --personal 을 함께 지정하세요.")
        return 2

    work = tempfile.mkdtemp(prefix="nd_build_")
    stage = os.path.join(work, "NewsDesk_Portable")
    os.makedirs(stage, exist_ok=True)
    log("[1/5] app 폴더 구성")
    copy_app(stage)

    if not args.no_runtime:
        log("[2/5] 파이썬 런타임 준비")
        zip_path = None
        if not args.skip_download:
            zip_path = fetch_python(os.path.join(ROOT, "build", "cache"))
        runtime = os.path.join(stage, "runtime")
        os.makedirs(runtime, exist_ok=True)
        if zip_path:
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(runtime)
            log(f"[2/5] 런타임 압축 해제 완료 ({len(os.listdir(runtime))}개 파일)")
            patch_pth(runtime)
            verify_runtime(runtime)
    else:
        log("[2/5] 런타임 생략(--no-runtime)")

    log("[3/5] 실행 파일/문서")
    with open(os.path.join(stage, "run_newsdesk.bat"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(LAUNCHER)
    with open(os.path.join(stage, "run_newsdesk_silent.vbs"), "w", encoding="ascii", newline="\r\n") as f:
        f.write(SILENT_VBS)
    with open(os.path.join(stage, "README.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(README_TXT)
    with open(os.path.join(stage, "version.txt"), "w", encoding="utf-8") as f:
        f.write(args.version + "\n")
    if args.brand_logo:
        make_branding(stage, args.brand_logo, args.brand_label)
    if args.brand_channel:
        make_channel(stage, args.brand_channel)

    os.makedirs(args.out, exist_ok=True)
    suffix = "_Personal" if args.personal else ""
    out_name = f"NewsDesk_Portable_v{args.version}{suffix}.zip"
    out_path = os.path.join(args.out, out_name)
    log(f"[4/5] ZIP 생성: {out_path}")
    if os.path.exists(out_path):
        os.remove(out_path)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for dirpath, dirnames, filenames in os.walk(work):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in filenames:
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, work)
                z.write(full, rel)
    size = os.path.getsize(out_path) / 1e6
    log(f"[5/5] 완료: {out_name} ({size:.1f} MB)")
    log(f"      압축 풀고 run_newsdesk.bat 실행 → 브라우저가 열립니다.")
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
