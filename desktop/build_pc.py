#!/usr/bin/env python3
"""포터블 실행 패키지 빌드 (Windows, 설치 불필요).

  python3 desktop/build_pc.py --version 1.1.0
  python3 desktop/build_pc.py --version 1.1.0 --brand-logo logo.png --personal

만들어지는 것:
  dist/NewsDesk_Portable_v<버전>.zip
    NewsDesk_Portable/
      runtime/            Windows용 파이썬(임베디드) — 업데이트해도 그대로
      app/                server.py 등 프로그램 + docs/  — 업데이터가 교체하는 부분
      data/               (personal 빌드에서만 로고 같은 초기값)
      run_newsdesk.bat
      README.txt
      version.txt

  * 공개 배포물에는 방송사 로고/이름을 넣지 않는다. --brand-logo 는 --personal 과 함께만 쓴다.
"""
from __future__ import annotations

import argparse
import base64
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


def copy_app(stage: str) -> None:
    app = os.path.join(stage, "app")
    os.makedirs(app, exist_ok=True)
    for name in os.listdir(BASE):
        if not name.endswith(".py"):
            continue
        if name in ("build_pc.py", "build_setup.py"):
            continue
        shutil.copy2(os.path.join(BASE, name), os.path.join(app, name))
    for extra in ("app.ico", "oauth_client.example.json"):
        src = os.path.join(BASE, extra)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app, extra))
    shutil.copytree(os.path.join(ROOT, "docs"), os.path.join(app, "docs"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("README.md", "LICENSE", "supabase_schema.sql"):
        src = os.path.join(ROOT, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app, name))


LAUNCHER = r"""@echo off
chcp 65001 >nul
title 뉴스 데스크 서버
cd /d "%~dp0"
if not exist "data" mkdir "data"
echo ================================================================
echo   뉴스 데스크 서버를 시작합니다. 이 창을 닫으면 서버가 꺼집니다.
echo ================================================================
runtime\python.exe "app\server.py" --docs "app\docs" %*
set RC=%ERRORLEVEL%
echo.
echo 서버가 종료되었습니다. (코드 %RC%)
pause
"""

README_TXT = """뉴스 데스크 — 기사·큐시트·프롬프터·송출 리스트
====================================================

1. run_newsdesk.bat 을 더블클릭하세요.
2. 검은 창에 표시되는 주소를 확인하세요.
     이 PC에서 :  http://127.0.0.1:8765
     사내망에서:  http://192.168.x.x:8765
3. 브라우저가 자동으로 열립니다. 처음 한 번 관리자 비밀번호(4자 이상)를 만드세요.
4. 사내망의 다른 PC·태블릿·폰은 '사내망에서' 주소로 접속하면 됩니다.
   (Windows 방화벽에서 이 포트의 인바운드 허용이 필요할 수 있습니다.)

* 데이터는 이 폴더의 data\\ 에 저장됩니다. 통째로 복사하면 백업입니다.
* 프로그램 업데이트: 설정 → 프로그램 업데이트 → [업데이트 확인]
  (app\\ 폴더만 교체하며 data\\ 는 그대로 둡니다.)

자세한 설명: app\\README.md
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 포터블 패키지 빌드")
    ap.add_argument("--version", default="1.1.0")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--brand-logo", default="")
    ap.add_argument("--brand-label", default="")
    ap.add_argument("--personal", action="store_true", help="개인/사내용 빌드(로고 포함). 공개 배포 금지")
    ap.add_argument("--no-runtime", action="store_true", help="파이썬 런타임 없이 소스만(개발 확인용)")
    ap.add_argument("--skip-download", action="store_true")
    args = ap.parse_args(argv)

    if args.brand_logo and not args.personal:
        log("오류: 로고가 들어간 빌드는 개인용입니다. --personal 을 함께 지정하세요.")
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
    else:
        log("[2/5] 런타임 생략(--no-runtime)")

    log("[3/5] 실행 파일/문서")
    with open(os.path.join(stage, "run_newsdesk.bat"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(LAUNCHER)
    with open(os.path.join(stage, "README.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(README_TXT)
    with open(os.path.join(stage, "version.txt"), "w", encoding="utf-8") as f:
        f.write(args.version + "\n")
    if args.brand_logo:
        make_branding(stage, args.brand_logo, args.brand_label)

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
