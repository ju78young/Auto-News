"""v2.0.1 회귀 테스트 — 설치파일 바로가기/경로 버그 수정 · 포터블 누락 패키지 · 새 아이콘 · 버전.

확인 범위
  · build_setup.prepare_stage — 포터블을 stage 루트에 바로 풀어 `$INSTDIR\\runtime\\pythonw.exe` 가 된다
  · build_setup.render_nsi — Windows 경로 단일 백슬래시 · 한글 문구 · v2.0.0 잔여물 정리
  · build_pc.copy_app — 하위 패키지 ubc_adapter 포함 · 필수 파일 확인 · ._pth 에 ..\\app 추가
  · run_newsdesk.bat(chcp 65001·CRLF) · run_newsdesk_silent.vbs(ASCII — BOM 없음)
  · launcher.py — launcher.log 기록 · pythonw(stdout None) 안전 · 실패 팝업/로그
  · 새 아이콘 — desktop/app_icon.png(512) · app.ico 멀티사이즈 · docs/android 아이콘 일괄
  · 버전 2.0.1 (서버 · APK versionCode 7)

실행: python3 tests/test_v201.py  (또는 pytest)
"""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
sys.path.insert(0, DESKTOP)

import build_pc      # noqa: E402
import build_setup   # noqa: E402
import launcher      # noqa: E402
import server        # noqa: E402


class PrepareStageTest(unittest.TestCase):
    """v2.0.0 버그: stage/NewsDesk_Portable/... 로 한 단계 중첩되어 설치되었다."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nd_v201_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fake_portable(self) -> str:
        zp = os.path.join(self.tmp, "NewsDesk_Portable_v2.0.1.zip")
        with zipfile.ZipFile(zp, "w") as z:
            for rel in build_setup.REQUIRED_STAGE_FILES:
                z.writestr("NewsDesk_Portable/" + rel, b"x")
        return zp

    def test_stage_root_is_flat(self):
        zp = self._fake_portable()
        work = os.path.join(self.tmp, "work")
        os.makedirs(work)
        stage = build_setup.prepare_stage(work, zp)
        self.assertEqual(os.path.basename(stage), "stage")
        for rel in build_setup.REQUIRED_STAGE_FILES:
            path = os.path.join(stage, *rel.split("/"))
            self.assertTrue(os.path.isfile(path), path)
        # 한 단계 중첩( stage/NewsDesk_Portable/... )이 남아 있으면 안 된다
        self.assertFalse(os.path.exists(os.path.join(stage, "NewsDesk_Portable")))

    def test_stage_rejects_existing_stage_folder(self):
        """stage 폴더가 있어도 비우고 옮겨 중첩되지 않는다."""
        zp = self._fake_portable()
        work = os.path.join(self.tmp, "work2")
        os.makedirs(os.path.join(work, "stage", "old_junk"))
        stage = build_setup.prepare_stage(work, zp)
        self.assertFalse(os.path.exists(os.path.join(stage, "old_junk")))
        self.assertTrue(os.path.isfile(os.path.join(stage, "runtime", "pythonw.exe")))
        self.assertFalse(os.path.exists(os.path.join(stage, "NewsDesk_Portable")))

    def test_stage_rejects_nested_portable(self):
        zp = os.path.join(self.tmp, "nested.zip")
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("NewsDesk_Portable/NewsDesk_Portable/runtime/pythonw.exe", b"x")
        work = os.path.join(self.tmp, "work3")
        os.makedirs(work)
        with self.assertRaises(SystemExit):
            build_setup.prepare_stage(work, zp)

    def test_nsi_single_backslash_and_korean(self):
        script = build_setup.render_nsi(
            "2.0.1",
            r"C:\out\NewsDesk_Setup_v2.0.1.exe",
            r"C:\tmp\nd_setup\stage",
            r"C:\tmp\nd_setup\stage\app\app.ico",
        )
        self.assertNotIn("\\\\", script)                    # 이중 백슬래시 없음
        self.assertIn('InstallDir "$LOCALAPPDATA\\NewsDesk"', script)
        self.assertIn('File /r "C:\\tmp\\nd_setup\\stage\\*.*"', script)
        self.assertIn('CreateShortCut "$DESKTOP\\뉴스 데스크.lnk" "$INSTDIR\\runtime\\pythonw.exe"', script)
        self.assertIn('\'"$INSTDIR\\app\\launcher.py"\'', script)
        self.assertIn('"$INSTDIR\\app\\app.ico"', script)
        self.assertIn("Exec '\"$INSTDIR\\runtime\\pythonw.exe\" \"$INSTDIR\\app\\launcher.py\"'", script)
        # v2.0.0 중첩 잔여물 정리 + 데이터 보존
        self.assertIn('RMDir /r "$INSTDIR\\NewsDesk_Portable\\runtime"', script)
        self.assertIn('RMDir /r "$INSTDIR\\NewsDesk_Portable\\app"', script)
        self.assertIn('RMDir "$INSTDIR\\NewsDesk_Portable\\data"', script)
        # 한글(유니코드) 설치 화면
        self.assertIn("Unicode true", script)
        self.assertIn('!insertmacro MUI_LANGUAGE "Korean"', script)
        self.assertIn('!define MUI_FINISHPAGE_RUN_TEXT "지금 뉴스 데스크 실행', script)

    def test_render_nsi_rejects_double_backslash(self):
        orig = build_setup.NSI_TEMPLATE
        try:
            build_setup.NSI_TEMPLATE = orig.replace('InstallDir "$LOCALAPPDATA\\NewsDesk"',
                                                    'InstallDir "$LOCALAPPDATA\\\\NewsDesk"', 1)
            with self.assertRaises(SystemExit):
                build_setup.render_nsi("2.0.1", r"C:\o\x.exe", r"C:\s", r"C:\s\app\app.ico")
        finally:
            build_setup.NSI_TEMPLATE = orig


class PortableBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nd_v201_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_copy_app_includes_ubc_adapter_package(self):
        """v2.0.0 포터블에는 desktop/ubc_adapter 가 빠져 서버가 import 오류로 죽었다."""
        stage = os.path.join(self.tmp, "NewsDesk_Portable")
        build_pc.copy_app(stage)
        app = os.path.join(stage, "app")
        for rel in ("ubc_adapter/__init__.py", "ubc_adapter/codes.py", "ubc_adapter/mock_repo.py",
                    "server.py", "launcher.py", "app.ico", "docs/index.html"):
            self.assertTrue(os.path.isfile(os.path.join(app, *rel.split("/"))), rel)
        self.assertFalse(os.path.exists(os.path.join(app, "ubc_adapter", "__pycache__")))
        self.assertFalse(os.path.exists(os.path.join(app, "build_pc.py")))
        self.assertFalse(os.path.exists(os.path.join(app, "make_icon.py")))
        # 복사된 app 만으로 server 와 ubc_adapter 가 import 된다
        code = ("import sys; sys.path.insert(0, sys.argv[1]); "
                "import server, ubc_adapter; print(server.VERSION)")
        out = subprocess.check_output([sys.executable, "-c", code, app], text=True).strip()
        self.assertEqual(out, "2.1.7")

    def test_patch_pth_adds_app_path_and_is_idempotent(self):
        runtime = os.path.join(self.tmp, "runtime")
        os.makedirs(runtime)
        pth = os.path.join(runtime, "python312._pth")
        with open(pth, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("python312.zip\r\n.\r\n\r\n# Uncomment to run site.main() automatically\r\n#import site\r\n")
        build_pc.patch_pth(runtime)
        build_pc.patch_pth(runtime)          # 두 번 불러도 중복되지 않는다
        text = open(pth, encoding="utf-8").read()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        self.assertEqual(lines.count(build_pc.PTH_APP_LINE), 1)
        self.assertIn("python312.zip", lines)
        self.assertIn(".", lines)
        self.assertIn("#import site", lines)          # 임베디드 기본값(주석) 유지
        self.assertNotIn("import site", [ln for ln in lines if not ln.startswith("#")])

    def test_batch_and_vbs_encoding(self):
        self.assertIn("chcp 65001", build_pc.LAUNCHER)
        self.assertTrue(build_pc.LAUNCHER.isascii() is False)
        # VBS 는 wscript 가 UTF-8 BOM 을 읽지 못한다 → 순수 ASCII
        self.assertTrue(build_pc.SILENT_VBS.isascii())
        self.assertIn('runtime\\pythonw.exe', build_pc.SILENT_VBS)


class IconTest(unittest.TestCase):
    def test_app_icon_png_512_transparent(self):
        from PIL import Image
        im = Image.open(os.path.join(DESKTOP, "app_icon.png"))
        self.assertEqual(im.size, (512, 512))
        self.assertEqual(im.mode, "RGBA")
        px = im.load()
        for xy in ((0, 0), (511, 0), (0, 511), (511, 511)):
            self.assertEqual(px[xy][3], 0, xy)      # 둥근 모서리 바깥은 투명
        self.assertEqual(px[256, 256][3], 255)      # 가운데는 불투명
        self.assertGreater(im.getchannel("A").histogram()[0], 512 * 512 * 0.02)

    def test_ico_multisize_and_docs_favicon(self):
        from PIL import Image
        ico = os.path.join(DESKTOP, "app.ico")
        im = Image.open(ico)
        self.assertEqual(sorted(im.ico.sizes()),
                         [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        self.assertEqual(open(ico, "rb").read(), open(os.path.join(ROOT, "docs", "favicon.ico"), "rb").read())

    def test_docs_and_android_icons_replaced(self):
        from PIL import Image
        fav = Image.open(os.path.join(ROOT, "docs", "assets", "ubc_favicon.png"))
        self.assertEqual(fav.size, (64, 64))
        self.assertEqual(fav.getpixel((0, 0))[3], 0)
        app_png = Image.open(os.path.join(ROOT, "docs", "assets", "app_icon.png"))
        self.assertEqual(app_png.size, (512, 512))
        self.assertEqual(app_png.getpixel((0, 0))[3], 0)
        svg = open(os.path.join(ROOT, "docs", "icon.svg"), encoding="utf-8").read()
        self.assertIn("data:image/png;base64,", svg)
        manifest = open(os.path.join(ROOT, "docs", "manifest.webmanifest"), encoding="utf-8").read()
        self.assertIn("assets/app_icon.png", manifest)
        res = os.path.join(ROOT, "android", "app", "src", "main", "res")
        for folder, size in (("mipmap-mdpi", 48), ("mipmap-hdpi", 72), ("mipmap-xhdpi", 96),
                             ("mipmap-xxhdpi", 144), ("mipmap-xxxhdpi", 192)):
            p = os.path.join(res, folder, "ic_launcher.png")
            ic = Image.open(p)
            self.assertEqual(ic.size, (size, size), p)
            self.assertEqual(ic.getpixel((0, 0))[3], 0, p)


class VersionAndLauncherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nd_v201_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_version_2_0_1(self):
        self.assertEqual(server.VERSION, "2.1.7")
        src = open(os.path.join(ROOT, "android", "build_apk.py"), encoding="utf-8").read()
        self.assertIn('ap.add_argument("--version", default="2.1.7")', src)
        self.assertIn('ap.add_argument("--version-code", default="17")', src)
        self.assertIn('default="2.1.7"', open(os.path.join(DESKTOP, "build_pc.py"), encoding="utf-8").read())
        self.assertIn('default="2.1.7"', open(os.path.join(DESKTOP, "build_setup.py"), encoding="utf-8").read())

    def test_launcher_log_and_safe_alert(self):
        launcher.launcher_log(self.tmp, "시작 확인")
        p = launcher.launcher_log_path(self.tmp)
        self.assertTrue(p.endswith("launcher.log"))
        self.assertIn("시작 확인", open(p, encoding="utf-8").read())

        # pythonw 처럼 sys.stdout 이 None 이어도 alert/safe_print 가 예외를 내지 않는다
        saved = sys.stdout
        try:
            sys.stdout = None
            launcher.safe_print("콘솔 없음")
            launcher.alert("테스트", "팝업 문구")
        finally:
            sys.stdout = saved

    def test_launcher_failure_writes_log_and_alerts(self):
        calls = []
        orig_run, orig_alert = launcher.run, launcher.alert
        launcher.run = lambda args: (_ for _ in ()).throw(RuntimeError("ubc_adapter import 실패"))
        launcher.alert = lambda title, text: calls.append((title, text))
        try:
            rc = launcher.main(["--data", self.tmp, "--console", "--no-window", "--local-only"])
        finally:
            launcher.run, launcher.alert = orig_run, orig_alert
        self.assertEqual(rc, 1)
        self.assertTrue(calls and "ubc_adapter import 실패" in calls[0][1])
        log = open(launcher.launcher_log_path(self.tmp), encoding="utf-8").read()
        self.assertIn("ubc_adapter import 실패", log)
        self.assertIn("실행기 시작", log)

    def test_launcher_handles_log_setup_failure(self):
        calls = []
        tmp2 = os.path.join(self.tmp, "fb")
        orig_setup, orig_alert = launcher.setup_log, launcher.alert
        orig_fb = launcher.fallback_data_dir
        launcher.setup_log = lambda d: (_ for _ in ()).throw(OSError("쓰기 불가"))
        launcher.alert = lambda title, text: calls.append((title, text))
        launcher.fallback_data_dir = lambda: tmp2
        try:
            rc = launcher.main(["--data", self.tmp, "--no-window", "--local-only"])
        finally:
            launcher.setup_log, launcher.alert = orig_setup, orig_alert
            launcher.fallback_data_dir = orig_fb
        self.assertEqual(rc, 1)
        self.assertTrue(calls)
        self.assertIn("server.log 를 열지 못했습니다", open(os.path.join(tmp2, "launcher.log"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
