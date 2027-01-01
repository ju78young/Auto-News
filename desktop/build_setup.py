#!/usr/bin/env python3
"""Windows 설치파일(NSIS) 빌드.

  python3 desktop/build_setup.py --version 2.2.5
  python3 desktop/build_setup.py --version 2.2.5 --portable dist/NewsDesk_Portable_v2.1.1.zip

먼저 build_pc.py 로 포터블 패키지를 만들어 두면 그 내용을 그대로 설치합니다.
(없으면 새로 빌드합니다.)

v2.0.1 수정
  * stage 폴더를 미리 만들고 그 안에 portable 폴더를 옮겨 `$INSTDIR\\NewsDesk_Portable\\...` 로
    한 단계 더 들어갔던 버그 수정 → 이제 `$INSTDIR\\runtime\\pythonw.exe`, `$INSTDIR\\app\\launcher.py`
  * NSI 템플릿의 이중 백슬래시(`\\\\`)를 전부 단일 백슬래시(`\\`)로 정리
  * v2.0.0 설치본의 중첩 잔여물(`$INSTDIR\\NewsDesk_Portable\\runtime|app`) 정리(데이터 data\\ 는 보존)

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

# stage 루트(= $INSTDIR 바로 아래에 설치될 내용)에 반드시 있어야 하는 파일들.
REQUIRED_STAGE_FILES = (
    "runtime/pythonw.exe",
    "runtime/python.exe",
    "runtime/python312._pth",
    "app/launcher.py",
    "app/server.py",
    "app/app.ico",
    "app/demo_samples.py",
    "app/demo_articles.py",
    "app/docs/demo_samples.js",
    "app/ubc_adapter/__init__.py",
    "app/vendor/__init__.py",
    "app/vendor/matchum.py",
    "app/vendor/LICENSE",
    "run_newsdesk.bat",
    "run_newsdesk_silent.vbs",
    "version.txt",
)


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


# 주의: raw 문자열이다. Windows 경로는 반드시 단일 백슬래시(`\`)로 쓴다.
#       (NSIS 는 백슬래시를 이스케이프로 쓰지 않으므로 `\\` 는 글자 그대로 두 개가 된다)
NSI_TEMPLATE = r"""Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

!define APPNAME "뉴스 데스크"
!define APPID "NewsDesk"
!define APPVERSION "{version}"
!define PUBLISHER "NewsDesk"

Name "${{APPNAME}} ${{APPVERSION}}"
OutFile "{outfile}"
InstallDir "$LOCALAPPDATA\NewsDesk"
InstallDirRegKey HKCU "Software\NewsDesk" "InstallDir"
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

  ; v2.0.0 설치본은 포터블 폴더가 한 단계 중첩되어 있었다($INSTDIR\NewsDesk_Portable\...).
  ; 새 판은 $INSTDIR 바로 아래에 설치하므로 예전 잔여물만 지우고 data\ 는 남긴다.
  RMDir /r "$INSTDIR\NewsDesk_Portable\runtime"
  RMDir /r "$INSTDIR\NewsDesk_Portable\app"
  Delete "$INSTDIR\NewsDesk_Portable\run_newsdesk.bat"
  Delete "$INSTDIR\NewsDesk_Portable\run_newsdesk_silent.vbs"
  Delete "$INSTDIR\NewsDesk_Portable\README.txt"
  Delete "$INSTDIR\NewsDesk_Portable\version.txt"
  RMDir "$INSTDIR\NewsDesk_Portable\data"
  RMDir "$INSTDIR\NewsDesk_Portable"

  ; 실행 중이면 잠긴 파일(파이썬 DLL 등)은 건너뛴다 — 같은 판 런타임이면 그대로 동작
  SetOverwrite try
  File /r "{stage}\*.*"
  SetOverwrite on

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\뉴스 데스크"
  ; 바로가기는 검은 콘솔 대신 창 없는 실행기(pythonw + launcher.py)를 띄운다.
  ; → 뉴스 데스크 본 화면이 주소창·탭 없는 전용 창으로 바로 열리고,
  ;   그 창을 실수로 닫아도 서버는 계속 실행된다.
  CreateShortCut "$SMPROGRAMS\뉴스 데스크\뉴스 데스크.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\app\launcher.py"' "$INSTDIR\app\app.ico" 0 SW_SHOWNORMAL "" "뉴스 데스크 — 기사·큐시트·프롬프터"
  CreateShortCut "$SMPROGRAMS\뉴스 데스크\뉴스 데스크 (콘솔·디버그).lnk" "$INSTDIR\run_newsdesk.bat" "" "$INSTDIR\app\app.ico" 0 SW_SHOWNORMAL "" "로그를 보며 점검할 때"
  CreateShortCut "$SMPROGRAMS\뉴스 데스크\사용 설명.lnk" "$INSTDIR\README.txt"
  CreateShortCut "$SMPROGRAMS\뉴스 데스크\제거.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortCut "$DESKTOP\뉴스 데스크.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\app\launcher.py"' "$INSTDIR\app\app.ico" 0 SW_SHOWNORMAL "" "뉴스 데스크 — 기사·큐시트·프롬프터"

  WriteRegStr HKCU "Software\NewsDesk" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "DisplayName" "${{APPNAME}}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "DisplayVersion" "${{APPVERSION}}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "Publisher" "${{PUBLISHER}}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "DisplayIcon" "$INSTDIR\app\app.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "NoRepair" 1
  ${{GetSize}} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\뉴스 데스크.lnk"
  Delete "$SMPROGRAMS\뉴스 데스크\뉴스 데스크.lnk"
  Delete "$SMPROGRAMS\뉴스 데스크\뉴스 데스크 (콘솔·디버그).lnk"
  Delete "$SMPROGRAMS\뉴스 데스크\사용 설명.lnk"
  Delete "$SMPROGRAMS\뉴스 데스크\제거.lnk"
  RMDir "$SMPROGRAMS\뉴스 데스크"
  ; 설정의 [Windows 시작 시 자동 실행]으로 등록한 값도 지운다
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "NewsDesk"

  ; 프로그램 파일만 지우고 data\ 는 남긴다(기사·큐시트 보존)
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\run_newsdesk.bat"
  Delete "$INSTDIR\README.txt"
  Delete "$INSTDIR\version.txt"
  Delete "$INSTDIR\Uninstall.exe"
  ; v2.0.0 잔여물(한 단계 중첩)도 함께 정리 — 그 안의 data\ 는 남긴다
  RMDir /r "$INSTDIR\NewsDesk_Portable\runtime"
  RMDir /r "$INSTDIR\NewsDesk_Portable\app"
  Delete "$INSTDIR\NewsDesk_Portable\run_newsdesk.bat"
  Delete "$INSTDIR\NewsDesk_Portable\run_newsdesk_silent.vbs"
  Delete "$INSTDIR\NewsDesk_Portable\README.txt"
  Delete "$INSTDIR\NewsDesk_Portable\version.txt"
  RMDir "$INSTDIR\NewsDesk_Portable\data"
  RMDir "$INSTDIR\NewsDesk_Portable"

  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\NewsDesk"
  DeleteRegKey HKCU "Software\NewsDesk"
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


def prepare_stage(work: str, portable: str) -> str:
    """포터블 ZIP 을 풀어 stage 루트에 포터블 내용이 '바로' 오도록 옮긴다.

    v2.0.0 버그: stage 폴더를 먼저 만들고 그 안으로 shutil.move(inner, stage) 하여
    stage/NewsDesk_Portable/... 로 한 단계 중첩되었다.
    → stage 폴더를 없는 상태로 두고 shutil.move(inner, stage) 해야 rename 이 된다.
    """
    with zipfile.ZipFile(portable) as z:
        z.extractall(work)
    inner = os.path.join(work, "NewsDesk_Portable")
    if not os.path.isdir(inner):
        raise SystemExit("포터블 ZIP 구조가 예상과 다릅니다(NewsDesk_Portable 폴더 없음).")
    stage = os.path.join(work, "stage")
    if os.path.exists(stage):
        shutil.rmtree(stage)          # 있어도 비운 뒤 옮긴다 → 중첩 방지
    shutil.move(inner, stage)         # stage 가 곧 포터블 루트(runtime·app 이 바로 아래)
    missing = [rel for rel in REQUIRED_STAGE_FILES
               if not os.path.isfile(os.path.join(stage, *rel.split("/")))]
    if missing:
        raise SystemExit("포터블 패키지 구조 오류 — stage 루트에 없음: " + ", ".join(missing))
    if os.path.exists(os.path.join(stage, "NewsDesk_Portable")):
        raise SystemExit("stage 안에 NewsDesk_Portable 폴더가 한 번 더 있습니다(중첩).")
    return stage


def verify_icon(stage: str) -> str:
    """stage 안의 app.ico 를 돌려주고, 저장소의 최신 desktop/app.ico 와 같은지 확인한다."""
    icon = os.path.join(stage, "app", "app.ico")
    if not os.path.isfile(icon):
        raise SystemExit("stage/app/app.ico 가 없습니다: " + icon)
    if not os.path.abspath(icon).startswith(os.path.abspath(stage) + os.sep):
        raise SystemExit("아이콘 경로가 stage 밖입니다: " + icon)
    src_icon = os.path.join(BASE, "app.ico")
    if os.path.isfile(src_icon):
        with open(icon, "rb") as a, open(src_icon, "rb") as b:
            if a.read() != b.read():
                raise SystemExit("stage/app/app.ico 가 desktop/app.ico(새 아이콘)와 다릅니다 — 포터블 ZIP 을 다시 빌드하세요.")
    return icon


def render_nsi(version: str, outfile: str, stage: str, icon: str) -> str:
    """NSI 스크립트 문자열을 만들고, 이중 백슬래시 같은 경로 오류가 없는지 확인한다."""
    script = NSI_TEMPLATE.format(version=version, outfile=outfile, stage=stage, icon=icon)
    if "\\\\" in script:       # 백슬래시 두 개 연속 = NSIS 에서도 글자 그대로 두 개
        raise SystemExit("생성된 .nsi 에 이중 백슬래시가 남아 있습니다.")
    for must in ('InstallDir "$LOCALAPPDATA\\NewsDesk"',
                 '"$INSTDIR\\runtime\\pythonw.exe"',
                 '"$INSTDIR\\app\\launcher.py"',
                 '"$INSTDIR\\app\\app.ico"',
                 '!insertmacro MUI_LANGUAGE "Korean"',
                 'Unicode true'):
        if must not in script:
            raise SystemExit(f"생성된 .nsi 에 필수 항목이 없습니다: {must}")
    return script


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 Windows 설치파일 빌드(NSIS)")
    ap.add_argument("--version", default="2.2.5")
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
    stage = prepare_stage(work, portable)
    icon = verify_icon(stage)
    os.makedirs(args.out, exist_ok=True)
    outfile = os.path.abspath(os.path.join(args.out, f"NewsDesk_Setup_v{args.version}.exe"))
    nsi = os.path.join(work, "installer.nsi")
    script = render_nsi(args.version, outfile, stage, icon)
    with open(nsi, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(script)
    log(f"[nsis] 컴파일: {makensis}")
    log(f"[nsis] .nsi 점검 완료 — 이중 백슬래시 0건 · stage 루트 파일 {len(REQUIRED_STAGE_FILES)}개 · 아이콘 {os.path.relpath(icon, stage)}")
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
    if args.keep:
        log(f"[keep] 중간 산출물: {work}")
    else:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
