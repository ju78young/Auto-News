#!/usr/bin/env python3
"""Windows 설치파일(NSIS) 빌드.

  python3 desktop/build_setup.py --version 1.2.2
  python3 desktop/build_setup.py --version 1.2.2 --portable dist/NewsDesk_Portable_v1.2.2.zip

먼저 build_pc.py 로 포터블 패키지를 만들어 두면 그 내용을 그대로 설치합니다.
(없으면 새로 빌드합니다.)

필요: makensis (NSIS 3). PATH, NSIS_MAKENSIS 환경변수, 또는 .nsis/root/usr/bin/makensis 순으로 찾습니다.
"""
from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)


def log(*a):
    print(*a, flush=True)


def find_makensis() -> str | None:
    for cand in (os.environ.get("NSIS_MAKENSIS"), shutil.which("makensis"),
                 "/workspace/.nsis/root/usr/bin/makensis",
                 r"C:\Program Files (x86)\NSIS\makensis.exe",
                 r"C:\Program Files\NSIS\makensis.exe"):
        if cand and os.path.exists(cand):
            return cand
    return None


NSI_TEMPLATE = r"""Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

!define APPNAME "뉴스 데스크"
!define APPID "NewsDesk"
!define APPVERSION "{version}"
!define PUBLISHER "NewsDesk"

Name "${{APPNAME}} ${{APPVERSION}}"
OutFile "{outfile}"
InstallDir "$LOCALAPPDATA\\NewsDesk"
InstallDirRegKey HKCU "Software\\NewsDesk" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "${{APPNAME}} ${{APPVERSION}}"

!define MUI_ICON "{icon}"
!define MUI_UNICON "{icon}"
!define MUI_ABORTWARNING

; 설치 마지막 화면에서 바로 실행 — 콘솔 창 없는 실행기(pythonw + launcher.py)
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "지금 뉴스 데스크 실행 (뉴스 데스크 화면이 전용 창으로 열립니다)"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchNewsDesk

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Korean"

Function LaunchNewsDesk
  ; pythonw.exe = 콘솔 창 없이. 실행기가 서버를 띄우고 뉴스 데스크 본 화면을 전용 창으로 연다.
  Exec '"$INSTDIR\runtime\pythonw.exe" "$INSTDIR\app\launcher.py"'
FunctionEnd

Section "설치" SecMain
  SetOutPath "$INSTDIR"
  ; 실행 중이면 잠긴 파일(파이썬 DLL 등)은 건너뛴다 — 같은 판 런타임이면 그대로 동작
  SetOverwrite try
  File /r "{stage}\\*.*"
  SetOverwrite on

  WriteUninstaller "$INSTDIR\\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\\뉴스 데스크"
  ; 바로가기는 검은 콘솔 대신 창 없는 실행기(pythonw + launcher.py)를 띄운다.
  ; → 뉴스 데스크 본 화면이 주소창·탭 없는 전용 창으로 바로 열리고,
  ;   그 창을 실수로 닫아도 서버는 계속 실행된다.
  CreateShortCut "$SMPROGRAMS\\뉴스 데스크\\뉴스 데스크.lnk" "$INSTDIR\\runtime\\pythonw.exe" '"$INSTDIR\\app\\launcher.py"' "$INSTDIR\\app\\app.ico" 0 SW_SHOWNORMAL "" "뉴스 데스크 — 기사·큐시트·프롬프터"
  CreateShortCut "$SMPROGRAMS\\뉴스 데스크\\뉴스 데스크 (콘솔·디버그).lnk" "$INSTDIR\\run_newsdesk.bat" "" "$INSTDIR\\app\\app.ico" 0 SW_SHOWNORMAL "" "로그를 보며 점검할 때"
  CreateShortCut "$SMPROGRAMS\\뉴스 데스크\\사용 설명.lnk" "$INSTDIR\\README.txt"
  CreateShortCut "$SMPROGRAMS\\뉴스 데스크\\제거.lnk" "$INSTDIR\\Uninstall.exe"
  CreateShortCut "$DESKTOP\\뉴스 데스크.lnk" "$INSTDIR\\runtime\\pythonw.exe" '"$INSTDIR\\app\\launcher.py"' "$INSTDIR\\app\\app.ico" 0 SW_SHOWNORMAL "" "뉴스 데스크 — 기사·큐시트·프롬프터"

  WriteRegStr HKCU "Software\\NewsDesk" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "DisplayName" "${{APPNAME}}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "DisplayVersion" "${{APPVERSION}}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "Publisher" "${{PUBLISHER}}"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "DisplayIcon" "$INSTDIR\\app\\app.ico"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "UninstallString" '"$INSTDIR\\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "NoModify" 1
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "NoRepair" 1
  ${{GetSize}} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\\뉴스 데스크.lnk"
  Delete "$SMPROGRAMS\\뉴스 데스크\\뉴스 데스크.lnk"
  Delete "$SMPROGRAMS\\뉴스 데스크\\뉴스 데스크 (콘솔·디버그).lnk"
  Delete "$SMPROGRAMS\\뉴스 데스크\\사용 설명.lnk"
  Delete "$SMPROGRAMS\\뉴스 데스크\\제거.lnk"
  RMDir "$SMPROGRAMS\\뉴스 데스크"
  ; 설정의 [Windows 시작 시 자동 실행]으로 등록한 값도 지운다
  DeleteRegValue HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Run" "NewsDesk"

  ; 프로그램 파일만 지우고 data\ 는 남긴다(기사·큐시트 보존)
  RMDir /r "$INSTDIR\\runtime"
  RMDir /r "$INSTDIR\\app"
  Delete "$INSTDIR\\run_newsdesk.bat"
  Delete "$INSTDIR\\README.txt"
  Delete "$INSTDIR\\version.txt"
  Delete "$INSTDIR\\Uninstall.exe"

  DeleteRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NewsDesk"
  DeleteRegKey HKCU "Software\\NewsDesk"
  RMDir "$INSTDIR"
SectionEnd
"""


def build_portable_if_needed(version: str, dist: str) -> str:
    pattern = os.path.join(dist, f"NewsDesk_Portable_v{version}.zip")
    found = sorted(glob.glob(pattern))
    if found:
        log(f"[portable] 기존 패키지 사용: {found[0]}")
        return found[0]
    log("[portable] 포터블 패키지가 없어 새로 빌드합니다.")
    subprocess.check_call([sys.executable, os.path.join(BASE, "build_pc.py"), "--version", version])
    found = sorted(glob.glob(pattern))
    if not found:
        raise SystemExit("포터블 패키지를 찾지 못했습니다.")
    return found[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 Windows 설치파일 빌드(NSIS)")
    ap.add_argument("--version", default="1.2.2")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--portable", default="", help="사용할 포터블 ZIP (없으면 자동 빌드)")
    ap.add_argument("--keep", action="store_true", help="중간 산출물 유지")
    args = ap.parse_args(argv)

    makensis = find_makensis()
    if not makensis:
        log("오류: makensis(NSIS)를 찾지 못했습니다. NSIS_MAKENSIS 환경변수로 지정하세요.")
        return 2
    portable = args.portable or build_portable_if_needed(args.version, args.out)
    work = tempfile.mkdtemp(prefix="nd_setup_")
    stage = os.path.join(work, "stage")
    os.makedirs(stage, exist_ok=True)
    with zipfile.ZipFile(portable) as z:
        z.extractall(work)
    inner = os.path.join(work, "NewsDesk_Portable")
    if not os.path.isdir(inner):
        raise SystemExit("포터블 ZIP 구조가 예상과 다릅니다(NewsDesk_Portable 폴더 없음).")
    shutil.move(inner, stage)

    icon = os.path.join(stage, "app", "app.ico")
    if not os.path.exists(icon):
        icon = os.path.join(BASE, "app.ico")
    os.makedirs(args.out, exist_ok=True)
    outfile = os.path.join(args.out, f"NewsDesk_Setup_v{args.version}.exe")
    nsi = os.path.join(work, "installer.nsi")
    script = NSI_TEMPLATE.format(version=args.version, outfile=outfile.replace("\\", "\\\\"),
                                 stage=stage, icon=icon)
    with open(nsi, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(script)
    log(f"[nsis] 컴파일: {makensis}")
    env = dict(os.environ)
    # 리눅스에 압축 해제해 둔 NSIS는 NSISDIR 을 지정해야 스텁/플러그인을 찾는다.
    if not env.get("NSISDIR"):
        cand = os.path.join(os.path.dirname(os.path.dirname(makensis)), "share", "nsis")
        if os.path.isdir(cand):
            env["NSISDIR"] = cand
    proc = subprocess.run([makensis, "-V2", nsi], capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        log(proc.stdout[-3000:])
        log(proc.stderr[-2000:])
        raise SystemExit("NSIS 컴파일 실패")
    if not os.path.exists(outfile):
        raise SystemExit("설치파일이 만들어지지 않았습니다.")
    log(f"[완료] {outfile} ({os.path.getsize(outfile) / 1e6:.1f} MB)")
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
