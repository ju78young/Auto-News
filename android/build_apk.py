#!/usr/bin/env python3
"""안드로이드 APK 빌드 — docs/ 의 웹앱을 assets/www 로 넣고 gradle 로 조립한다.

  python3 android/build_apk.py                # debug(서명됨) APK
  python3 android/build_apk.py --release      # release 빌드(디버그 키로 서명)
  NEWSDESK_GOOGLE_CLIENT_ID=... python3 android/build_apk.py

결과: dist/NewsDesk_Android_v<버전>.apk
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(HERE, "app", "src", "main", "assets", "www")
DOCS = os.path.join(ROOT, "docs")
GRADLE = os.environ.get("GRADLE_BIN", "/workspace/.android-tools/gradle-8.5/bin/gradle")
JAVA_HOME = os.environ.get("JAVA_HOME", "/workspace/.android-tools/jdk-17.0.21.1+2")
SDK = os.environ.get("ANDROID_HOME", "/workspace/.android-tools/sdk")


def log(*a):
    print(*a, flush=True)


def sync_assets():
    if os.path.isdir(ASSETS):
        shutil.rmtree(ASSETS)
    os.makedirs(ASSETS, exist_ok=True)
    for name in os.listdir(DOCS):
        src = os.path.join(DOCS, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(ASSETS, name))
    log(f"[assets] docs/ → assets/www ({len(os.listdir(ASSETS))}개 파일)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 안드로이드 APK 빌드")
    ap.add_argument("--version", default="1.2.0")
    ap.add_argument("--version-code", default="1")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    args = ap.parse_args(argv)

    sync_assets()
    env = dict(os.environ)
    env["JAVA_HOME"] = JAVA_HOME
    env["ANDROID_HOME"] = SDK
    env["ANDROID_SDK_ROOT"] = SDK
    env["NEWSDESK_VERSION_NAME"] = args.version
    env["NEWSDESK_VERSION_CODE"] = str(args.version_code)
    env["PATH"] = f"{JAVA_HOME}/bin:" + env.get("PATH", "")
    task = ":app:assembleRelease" if args.release else ":app:assembleDebug"
    log(f"[gradle] {task}")
    proc = subprocess.run([GRADLE, "-p", HERE, task, "--console=plain", "-q"], env=env)
    if proc.returncode != 0:
        raise SystemExit("gradle 빌드 실패")
    variant = "release" if args.release else "debug"
    apk = os.path.join(HERE, "app", "build", "outputs", "apk", variant, f"app-{variant}.apk")
    if not os.path.exists(apk):
        raise SystemExit(f"APK 를 찾지 못했습니다: {apk}")
    os.makedirs(args.out, exist_ok=True)
    target = os.path.join(args.out, f"NewsDesk_Android_v{args.version}.apk")
    shutil.copy2(apk, target)
    log(f"[완료] {target} ({os.path.getsize(target) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
