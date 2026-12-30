#!/usr/bin/env python3
"""안드로이드 APK 빌드 — docs/ 의 웹앱을 assets/www 로 넣고 gradle 로 조립한다.

  python3 android/build_apk.py                # debug(서명됨) APK
  python3 android/build_apk.py --release      # release 빌드 — 키스토어 설정(환경변수/Gradle 속성) 필요
  NEWSDESK_GOOGLE_CLIENT_ID=... python3 android/build_apk.py

릴리즈 서명(저장소에 키스토어·비밀번호를 커밋하지 않는다):
  NEWSDESK_KEYSTORE_PATH / NEWSDESK_KEYSTORE_PASSWORD / NEWSDESK_KEY_ALIAS / NEWSDESK_KEY_PASSWORD
  로컬 시험 빌드에서만 디버그 키 서명: python3 android/build_apk.py --release --allow-debug-signing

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
    # 하위 폴더(docs/assets/* — UBC 로고·앵커 캐릭터 이미지)까지 통째로 넣는다.
    shutil.copytree(DOCS, ASSETS, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    count = sum(len(files) for _, _, files in os.walk(ASSETS))
    log(f"[assets] docs/ → assets/www ({count}개 파일)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 안드로이드 APK 빌드")
    ap.add_argument("--version", default="2.2.3")
    ap.add_argument("--version-code", default="23")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--allow-debug-signing", action="store_true",
                    help="릴리즈 빌드를 디버그 키로 서명(로컬 시험용 전용 — 정식 배포 금지)")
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
    cmd = [GRADLE, "-p", HERE, task, "--console=plain", "-q"]
    if args.allow_debug_signing:
        cmd.append("-PallowDebugSigning=true")
    proc = subprocess.run(cmd, env=env)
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
