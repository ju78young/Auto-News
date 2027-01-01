"""서버 API 통합 테스트 — 실제 서버를 띄워 전 기능을 확인한다.

실행: python3 tests/test_api.py
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_supabase import MockPostgrest   # noqa: E402

# v2.2.3 — 로컬 제어 API(/api/startup·/api/open-window·/api/shutdown)는 실행기 헤더가 있어야 통과한다
LAUNCHER_HEADERS = {"X-NewsDesk-Launcher": "newsdesk-desktop"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_api_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
        cls.proc = subprocess.Popen([sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
                                     "--data", cls.data, "--host", "127.0.0.1"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        for _ in range(60):
            try:
                with urllib.request.urlopen(cls.base + "/api/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    # ------------------------------------------------------------ 도우미
    def call(self, path, method="GET", body=None, token=None, raw=False, extra_headers=None):
        data = json.dumps(body).encode() if body is not None else None
        path = urllib.parse.quote(path, safe="/?=&:%,.")
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        for k, v in (extra_headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                payload = r.read()
                if raw:
                    return r.status, payload, dict(r.headers)
                return r.status, (json.loads(payload) if payload else None)
        except urllib.error.HTTPError as exc:
            payload = json.loads(exc.read() or b"{}")
            return (exc.code, payload, dict(exc.headers)) if raw else (exc.code, payload)

    def login_admin(self):
        status, body = self.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        self.assertEqual(status, 200, body)
        return body["token"]

    # ------------------------------------------------------------ 테스트
    def test_01_setup_and_auth(self):
        s, b = self.call("/api/status")
        self.assertEqual(s, 200)
        self.assertTrue(b["first_run"])
        self.assertIn("lan", b["server"])
        s, b = self.call("/api/setup", "POST", {"password": "1234"})
        self.assertEqual(s, 200, b)
        s, b = self.call("/api/setup", "POST", {"password": "9999"})
        self.assertEqual(s, 409)
        s, b = self.call("/api/auth/login", "POST", {"mode": "admin", "password": "wrong"})
        self.assertEqual(s, 401)
        token = self.login_admin()
        self.assertTrue(token)
        s, b = self.call("/api/me", token=token)
        self.assertEqual(b["user"]["role"], "admin")

    def test_02_reporter_permissions(self):
        adm = self.login_admin()
        s, b = self.call("/api/users", "POST", {"name": "김기자", "pin": "1111"}, adm)
        self.assertEqual(s, 201, b)
        s, b = self.call("/api/users", "POST", {"name": "박기자", "pin": "2222"}, adm)
        self.assertEqual(s, 201, b)
        s, b = self.call("/api/auth/register", "POST", {"name": "이기자", "pin": "3333"})
        self.assertEqual(s, 200, b)
        self.assertEqual(b["user"]["role"], "reporter")
        s, b = self.call("/api/auth/register", "POST", {"name": "김기자", "pin": "3333"})
        self.assertEqual(s, 409)
        s, b = self.call("/api/auth/login", "POST", {"name": "김기자", "pin": "9999"})
        self.assertEqual(s, 401)

        _, kim = self.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1111"})
        _, park = self.call("/api/auth/login", "POST", {"name": "박기자", "pin": "2222"})
        s, b = self.call("/api/articles", "POST", {
            "title": "버스 노선 개편", "type": "리포트", "anchor": "앵커입니다. " * 5,
            "body": "본문입니다. " * 50, "clip_id": "1210_1R_01.mp4", "breaking": True,
        }, kim["token"])
        self.assertEqual(s, 201, b)
        art = b["article"]
        self.assertGreater(art["duration_sec"], 10)
        self.assertEqual(art["status"], "draft")
        self.assertEqual(art["author"], "김기자")
        s, b = self.call(f"/api/articles/{art['id']}", "PUT", {"title": "남의 기사"}, park["token"])
        self.assertEqual(s, 403)
        s, b = self.call(f"/api/articles/{art['id']}", "DELETE", None, park["token"])
        self.assertEqual(s, 403)
        # 검색
        s, b = self.call("/api/articles?q=버스&status=draft", token=kim["token"])
        self.assertEqual(len(b["articles"]), 1)
        s, b = self.call("/api/articles?q=없는말", token=kim["token"])
        self.assertEqual(len(b["articles"]), 0)
        # 송고 → 데스크 승인
        s, b = self.call(f"/api/articles/{art['id']}/submit", "POST", {}, kim["token"])
        self.assertEqual(b["article"]["status"], "submitted")
        s, b = self.call(f"/api/articles/{art['id']}/review", "POST", {"decision": "approve", "note": "좋습니다"},
                         kim["token"])
        self.assertEqual(s, 403)
        s, b = self.call(f"/api/articles/{art['id']}/review", "POST", {"decision": "approve", "note": "좋습니다"}, adm)
        self.assertEqual(b["article"]["status"], "approved")
        self.__class__.article_id = art["id"]
        self.__class__.kim = kim["token"]
        self.__class__.adm = adm

    def test_03_programs_and_cuesheet(self):
        adm = getattr(self.__class__, "adm", None) or self.login_admin()
        s, b = self.call("/api/programs", token=adm)
        self.assertEqual([p["name"] for p in b["programs"]], ["모닝와이드", "뉴스투데이", "뉴스라인", "프라임뉴스"])
        s, b = self.call("/api/programs", "POST", {"name": "주말뉴스"}, adm)
        self.assertEqual(s, 201)
        pid = b["program"]["id"]
        s, b = self.call(f"/api/programs/{pid}", "PATCH", {"name": "주말특집"}, adm)
        self.assertEqual(b["program"]["name"], "주말특집")
        s, b = self.call(f"/api/programs/{pid}", "DELETE", None, adm)
        self.assertEqual(s, 200)
        s, b = self.call("/api/programs", "POST", {"name": "주말뉴스"}, getattr(self.__class__, "kim", None) or "")
        self.assertEqual(s, 403)

        art_id = self.__class__.article_id
        kim = self.__class__.kim
        s, b = self.call("/api/cuesheets/2026-12-10/news2", token=adm)
        self.assertEqual(s, 404)
        s, b = self.call("/api/cuesheets/2026-12-10/news2/items", "POST", {"article_id": art_id}, kim)
        self.assertEqual(s, 403)
        s, b = self.call("/api/cuesheets/2026-12-10/news2/items", "POST", {"article_id": art_id}, adm)
        self.assertEqual(s, 201, b)
        cue = b["cuesheet"]
        self.assertEqual(cue["news_id"], "news2")
        self.assertEqual(cue["news_name"], "뉴스투데이")
        self.assertEqual(cue["items"][0]["badge"], "R")
        self.assertEqual(cue["items"][0]["breaking"], True)
        item_id = cue["items"][0]["id"]
        # 중복 담기 차단
        s, b = self.call("/api/cuesheets/2026-12-10/news2/items", "POST", {"article_id": art_id}, adm)
        self.assertEqual(s, 409)
        # 상태 토글
        for st in ("준비", "ON AIR", "완료", "SKIP"):
            s, b = self.call(f"/api/cuesheets/2026-12-10/news2/items/{item_id}/status", "POST", {"status": st}, adm)
            self.assertEqual(b["cuesheet"]["items"][0]["status"], st)
        s, b = self.call(f"/api/cuesheets/2026-12-10/news2/items/{item_id}/status", "POST", {"status": "이상함"}, adm)
        self.assertEqual(s, 422)
        # 목표 시간/초과 표시
        s, b = self.call("/api/cuesheets/2026-12-10/news2", "PUT",
                         {"target_sec": 30, "items": [{"id": item_id, "article_id": art_id, "status": "준비"}]}, adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["diff_state"], "over")
        # 다른 뉴스는 독립
        s, b = self.call("/api/cuesheets/2026-12-10/news3", token=adm)
        self.assertEqual(s, 404)
        s, b = self.call("/api/cuesheets?date=2026-12-10", token=adm)
        self.assertEqual(len(b["cuesheets"]), 1)
        self.assertEqual(b["cuesheets"][0]["news_name"], "뉴스투데이")
        # 제작진(작성자·아나운서·기술감독·뉴스PD) 저장 → 다시 읽어도 유지
        s, b = self.call("/api/cuesheets/2026-12-10/news2", "PUT", {
            "staff": {"writer": "김데스크", "anchor": "이앵커", "td": "박기술", "pd": "최피디"},
        }, adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["staff"],
                         {"writer": "김데스크", "anchor": "이앵커", "td": "박기술", "pd": "최피디"})
        s, b = self.call("/api/cuesheets/2026-12-10/news2", token=adm)
        self.assertEqual(b["cuesheet"]["staff"]["td"], "박기술")
        # 기자는 편성이 잠긴 큐시트에 손댈 수 없다(읽기는 가능)
        s, b = self.call("/api/cuesheets/2026-12-10/news2/script", token=kim)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["script"]["staff"]["anchor"], "이앵커")

    def test_04_confirm_lock_export(self):
        adm = self.__class__.adm
        kim = self.__class__.kim
        date, news = "2026-12-10", "news2"
        s, b = self.call(f"/api/cuesheets/{date}/{news}/confirm", "POST", {}, adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["status"], "confirmed")
        self.assertTrue(b["cuesheet"]["locked"])
        s, b = self.call(f"/api/cuesheets/{date}/{news}/items", "POST",
                         {"article_id": self.__class__.article_id}, adm)
        self.assertEqual(s, 409)
        s, b = self.call(f"/api/articles/{self.__class__.article_id}", "DELETE", None, kim)
        self.assertEqual(s, 409)  # 확정 큐시트에 편성된 기사는 삭제 불가
        # 스크립트(프롬프터)
        s, b = self.call(f"/api/cuesheets/{date}/{news}/script", token=kim)
        script = b["script"]
        self.assertEqual(script["status"], "confirmed")
        self.assertTrue(script["items"][0]["anchor"].startswith("앵커"))
        self.assertEqual(script["items"][0]["start_text"], "00:00")
        # 다운로드 4종
        for fmt in ("json", "csv", "xml", "txt"):
            s, raw, headers = self.call(f"/api/cuesheets/{date}/{news}/export?format={fmt}", token=kim, raw=True)
            self.assertEqual(s, 200)
            self.assertGreater(len(raw), 40)
            self.assertIn("attachment", headers.get("Content-Disposition", ""))
            if fmt == "json":
                doc = json.loads(raw)
                self.assertEqual(doc["news_id"], "news2")
                self.assertEqual(doc["items"][0]["title"], "버스 노선 개편")
            if fmt == "csv":
                text = raw.decode("utf-8-sig")
                self.assertTrue(text.splitlines()[0].startswith("뉴스,"))
            if fmt == "xml":
                import xml.dom.minidom
                xml.dom.minidom.parseString(raw)
            if fmt == "txt":
                text = raw.decode("utf-8")
                self.assertIn("뉴스투데이", text.splitlines()[0])
                self.assertIn("작성자: 김데스크", text)
                self.assertIn("뉴스PD: 최피디", text)
            if fmt == "xml":
                self.assertIn("박기술", raw.decode("utf-8"))
            if fmt == "csv":
                self.assertIn("이앵커", raw.decode("utf-8-sig"))
            if fmt == "json":
                self.assertEqual(doc["staff"]["pd"], "최피디")
        # 맥스나인(사내 CMS) 송출 XML — CMS 규칙 파일명으로 내려온다
        s, raw, headers = self.call(f"/api/cuesheets/{date}/{news}/export?format=maxnine", token=kim, raw=True)
        self.assertEqual(s, 200)
        text = raw.decode("utf-8")
        self.assertTrue(text.startswith("<CUESHEET>"))
        self.assertTrue(text.endswith("</CUESHEET>"))
        self.assertNotIn("\ufeff", text)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        self.assertIn("_90.xml", headers.get("Content-Disposition", ""))
        self.assertIn("filename*=UTF-8''", headers.get("Content-Disposition", ""))
        self.assertIn("<TITLE>뉴스투데이</TITLE>", text)
        self.assertIn("<ONAIRDATE>20261210</ONAIRDATE>", text)

        # 송출 폴터 저장
        out = tempfile.mkdtemp(prefix="nd_out_")
        s, b = self.call("/api/settings", "PUT", {"export_dir": out, "auto_export": True}, adm)
        self.assertEqual(s, 200, b)
        s, b = self.call(f"/api/cuesheets/{date}/{news}/export", "POST", {}, adm)
        self.assertEqual(s, 200, b)
        names = sorted(os.listdir(out))
        for expect in ("cuesheet_news2_latest.json", "cue_2026-12-10_news2.json",
                       "cuesheet_news2_latest.csv", "cue_2026-12-10_news2.txt"):
            self.assertIn(expect, names)
        doc = json.load(open(os.path.join(out, "cuesheet_news2_latest.json"), encoding="utf-8"))
        self.assertEqual(doc["status"], "confirmed")
        shutil.rmtree(out, ignore_errors=True)
        # 잠금 해제 후 수정
        s, b = self.call(f"/api/cuesheets/{date}/{news}/unlock", "POST", {}, adm)
        self.assertEqual(b["cuesheet"]["locked"], False)

    def test_04b_maxnine_folder(self):
        adm = self.__class__.adm
        date, news = "2026-12-10", "news2"
        s, b = self.call("/api/programs/news2", "PATCH", {"air_time": "0820"}, adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["program"]["air_time"], "0820")
        s, b = self.call("/api/programs/news2", "PATCH", {"air_time": "82"}, adm)
        self.assertEqual(s, 422, b)     # HHmm 4자리가 아니면 거부
        out = tempfile.mkdtemp(prefix="nd_mx_api_")
        s, b = self.call("/api/settings", "PUT",
                         {"export_dir": out, "auto_export": False, "export_formats": ["maxnine"]}, adm)
        self.assertEqual(s, 200, b)
        self.assertIn("maxnine", b["settings"]["export_formats"])
        s, b = self.call(f"/api/cuesheets/{date}/{news}/export", "POST", {}, adm)
        self.assertEqual(s, 200, b)
        files = b["files"]
        self.assertEqual(len(files), 1, files)
        name = "뉴스투데이_20261210_0820_90.xml"
        self.assertTrue(files[0]["path"].endswith(os.path.join("20261210", name)), files[0]["path"])
        self.assertTrue(os.path.exists(files[0]["path"]))
        with open(files[0]["path"], "rb") as f:
            head = f.read(800).decode("utf-8")
        self.assertIn("<ONAIRTIME>0820</ONAIRTIME>", head)
        shutil.rmtree(out, ignore_errors=True)
        # 기본값으로 되돌리기(다른 테스트에 영향 없게)
        self.call("/api/settings", "PUT", {"export_dir": "", "auto_export": True}, adm)

    def test_05_notices(self):
        adm = self.__class__.adm
        kim = self.__class__.kim
        _, park = self.call("/api/auth/login", "POST", {"name": "박기자", "pin": "2222"})
        s, b = self.call("/api/notices", "POST", {"title": "브리핑", "body": "10:30 데스크 브리핑", "pinned": True}, kim)
        self.assertEqual(s, 201)
        nid = b["notice"]["id"]
        s, b = self.call("/api/notices", token=park["token"])
        self.assertEqual(b["notices"][0]["id"], nid)  # 중요 공지 상단
        self.assertTrue(b["notices"][0]["pinned"])
        s, b = self.call(f"/api/notices/{nid}", "PUT", {"body": "11:00 으로 변경"}, park["token"])
        self.assertEqual(s, 403)
        s, b = self.call(f"/api/notices/{nid}", "PUT", {"body": "11:00 으로 변경", "pinned": False}, kim)
        self.assertEqual(b["notice"]["pinned"], False)
        s, b = self.call(f"/api/notices/{nid}", "DELETE", None, park["token"])
        self.assertEqual(s, 403)
        s, b = self.call(f"/api/notices/{nid}", "DELETE", None, adm)
        self.assertEqual(s, 200)
        self.assertEqual(len(self.call("/api/notices", token=kim)[1]["notices"]), 0)

    def test_06_settings_users_branding(self):
        adm = self.__class__.adm
        s, b = self.call("/api/settings", token=adm)
        self.assertEqual(s, 200)
        self.assertNotIn("admin", b)
        s, b = self.call("/api/settings", "PUT", {"channel_title": "테스트 채널", "read_cps": 6}, adm)
        self.assertEqual(s, 200)
        s, b = self.call("/api/settings/test-dir", "POST", {"dir": tempfile.mkdtemp()}, adm)
        self.assertTrue(b["ok"])
        s, b = self.call("/api/settings/test-dir", "POST", {"dir": "/no/such/path/xyz"}, adm)
        self.assertEqual(s, 422)
        s, b = self.call("/api/users", token=adm)
        self.assertGreaterEqual(len(b["users"]), 3)
        uid = b["users"][0]["id"]
        s, b = self.call(f"/api/users/{uid}", "PATCH", {"pin": "7777"}, adm)
        self.assertEqual(s, 200)
        s, b = self.call(f"/api/users/{uid}", "PATCH", {"active": False}, adm)
        self.assertFalse(b["user"]["active"])
        # 브랜딩
        png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        s, b = self.call("/api/branding", "PUT", {"logo_data": png, "logo_name": "logo.png"}, adm)
        self.assertEqual(s, 200, b)
        s, b = self.call("/api/branding")
        self.assertTrue(b["logo_data"].startswith("data:image/png"))
        s, b = self.call("/api/branding", "PUT", {"logo_data": "data:text/plain;base64,aaaa"}, adm)
        self.assertEqual(s, 422)
        s, b = self.call("/api/branding", "DELETE", None, adm)
        self.assertEqual(s, 200)
        self.assertEqual(self.call("/api/branding")[1]["logo_data"], "")

    def test_07_static_ui(self):
        for path in ("/", "/app.js", "/sync.js", "/styles.css", "/prompter.html", "/print.html",
                     "/prompter.js", "/print.js", "/icon.svg", "/manifest.webmanifest",
                     "/cloud.js", "/supabase_schema.sql", "/status.html"):
            s, raw, headers = self.call(path, raw=True)
            self.assertEqual(s, 200, path)
            if path.endswith(".html"):
                text = raw.decode("utf-8")
                self.assertNotIn("fonts.googleapis", text)
                self.assertNotIn("cdn.", text)
                self.assertNotIn("jsdelivr", text)
                self.assertNotIn("unpkg", text)
        s, raw, headers = self.call("/supabase_schema.sql", raw=True)
        sql = raw.decode("utf-8")
        for table in ("nd_articles", "nd_cuesheets", "nd_notices", "nd_meta"):
            self.assertIn("create table if not exists public." + table, sql)
        self.assertIn("row level security", sql)
        # 예시 주소(abcdefghijkl)만 있고 실제 프로젝트 주소·키는 없어야 한다
        self.assertIn("abcdefghijkl.supabase.co", sql)
        self.assertNotIn("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey", sql)

    def test_07b_launcher_api(self):
        # 실행기·설정 화면이 읽는 값
        s, b = self.call("/api/status")
        self.assertEqual(s, 200, b)
        self.assertEqual(b["version"], "2.2.5")
        self.assertIn("lan", b["server"])
        self.assertIn("stats", b)
        self.assertTrue(b["local_client"])            # 이 PC(127.0.0.1)에서 연 화면
        self.assertFalse(b["can_open_window"])         # server.py 단독 실행 → 실행기 창 없음
        # 시작프로그램: 이 PC(리눅스)에서는 미지원으로 알려 준다
        s, b = self.call("/api/startup")
        self.assertEqual(s, 200, b)
        self.assertIn("supported", b)
        s, b = self.call("/api/startup", "POST", {"enabled": True}, extra_headers=LAUNCHER_HEADERS)
        if b.get("supported"):
            self.assertEqual(s, 200, b)
        else:
            self.assertEqual(s, 400, b)
        # 실행기로 시작하지 않았으면 [전용 창으로 열기]는 안내만 한다(서버는 그대로)
        s, b = self.call("/api/open-window", "POST", {}, extra_headers=LAUNCHER_HEADERS)
        self.assertEqual(s, 400, b)
        self.assertEqual(b["error"], "no_launcher")
        self.assertEqual(self.call("/api/health")[0], 200)
        # 정적 파일: 전용 창 아이콘(favicon.ico)도 서버가 제공한다
        s, raw, _ = self.call("/favicon.ico", raw=True)
        self.assertEqual(s, 200)
        self.assertGreater(len(raw), 1000)

    def test_08_supabase_cloud(self):
        adm = self.__class__.adm
        _, park = self.call("/api/auth/login", "POST", {"name": "박기자", "pin": "2222"})
        kim = park["token"]   # 기자 권한 확인용(앞 시험에서 김기자 계정을 중지시켰음)
        mock = MockPostgrest(key="test-anon-key").start()
        try:
            # 기자는 클라우드 설정을 볼 수 없다
            s, b = self.call("/api/supabase", token=kim)
            self.assertEqual(s, 403)
            s, b = self.call("/api/supabase", token=adm)
            self.assertEqual(s, 200, b)
            self.assertFalse(b["configured"])
            # 키가 틀리면 연결 실패
            s, b = self.call("/api/supabase/config", "POST",
                             {"url": mock.url, "anon_key": "bad-key", "auto_sync_sec": 5}, adm)
            self.assertEqual(s, 200, b)
            self.assertFalse(b["ok"])
            self.assertTrue(b["check"]["reachable"])
            # service_role 키는 거부
            s, b = self.call("/api/supabase/config", "POST",
                             {"url": mock.url, "anon_key": "service_role_xyz"}, adm)
            self.assertEqual(s, 422)
            # 올바른 키 → 연결 + 첫 동기화
            s, b = self.call("/api/supabase/config", "POST",
                             {"url": mock.url, "anon_key": "test-anon-key", "auto_sync_sec": 5}, adm)
            self.assertEqual(s, 200, b)
            self.assertTrue(b["ok"], b)
            self.assertTrue(mock.rows("nd_articles"), "첫 동기화에서 기사가 올라가야 함")
            self.assertTrue(mock.row("nd_meta", "users"))
            # 동기화 방식을 Supabase 로
            s, b = self.call("/api/settings", "PUT", {"sync_mode": "supabase"}, adm)
            self.assertEqual(s, 200, b)
            s, b = self.call("/api/status")
            self.assertEqual(b["mode"], "supabase")
            self.assertEqual(b["sync_mode"], "supabase")
            self.assertTrue(b["supabase"]["configured"])
            # 다른 기기(웹)가 기사를 올림 → 이 PC 로 들어와야 함
            from datetime import datetime, timedelta, timezone
            later = (datetime.now(timezone(timedelta(hours=9))) - timedelta(seconds=1)).isoformat(timespec="seconds")
            doc = {"id": "20261210120000-cloud1", "title": "클라우드에서 쓴 기사", "type": "단신",
                   "status": "submitted", "author": "최기자", "author_id": "u_cloud1",
                   "anchor": "클라우드 앵커", "body": "클라우드 본문", "clip_id": "",
                   "air_date": "2026-12-10", "duration_sec": 7, "breaking": False,
                   "created_at": later, "updated_at": later, "rev": 1}
            mock.tables["nd_articles"][doc["id"]] = {
                "id": doc["id"], "title": doc["title"], "category": doc["type"], "status": "submitted",
                "author": doc["author"], "clip_id": "", "anchor_ment": doc["anchor"], "body": doc["body"],
                "duration_sec": 7, "breaking": False, "updated_at": later, "deleted": False, "data": doc}
            s, b = self.call("/api/supabase/sync", "POST", {}, adm)
            self.assertEqual(s, 200, b)
            self.assertEqual(b["pulled"], 1, b)
            s, b = self.call("/api/articles?q=클라우드에서", token=adm)
            self.assertEqual(len(b["articles"]), 1)
            self.assertEqual(b["articles"][0]["author"], "최기자")
            # 이 PC 에서 지우면 클라우드에도 deleted 표시
            s, b = self.call(f"/api/articles/{doc['id']}", "DELETE", None, adm)
            self.assertEqual(s, 200, b)
            self.call("/api/supabase/sync", "POST", {}, adm)
            self.assertTrue(mock.row("nd_articles", doc["id"])["deleted"])
            # 연결 해제
            s, b = self.call("/api/supabase", "DELETE", None, adm)
            self.assertEqual(s, 200, b)
            s, b = self.call("/api/supabase", token=adm)
            self.assertFalse(b["configured"])
            s, b = self.call("/api/status")
            self.assertEqual(b["mode"], "local")
        finally:
            mock.stop()


    def test_09_roles(self):
        """부장·데스크도 각자 이름 계정에 관리자 권한을 받아 쓴다."""
        adm = self.__class__.adm
        s, b = self.call("/api/users", "POST", {"name": "부장", "pin": "5555", "role": "admin"}, adm)
        self.assertEqual(s, 201, b)
        self.assertEqual(b["user"]["role"], "admin")
        uid = b["user"]["id"]
        s, b = self.call("/api/auth/login", "POST", {"name": "부장", "pin": "5555"})
        self.assertEqual(s, 200, b)
        self.assertEqual(b["user"]["role"], "admin")
        token = b["token"]
        s, b = self.call("/api/settings", token=token)
        self.assertEqual(s, 200, b)          # 본인 이름으로 데스크 업무
        s, b = self.call("/api/users", token=token)
        self.assertEqual(s, 200, b)
        s, b = self.call("/api/auth/register", "POST", {"name": "역할없음", "pin": "6666"})
        self.assertEqual(b["user"]["role"], "reporter")
        # 기자로 되돌리면 즉시 권한이 사라진다(토큰은 그대로여도)
        s, b = self.call(f"/api/users/{uid}", "PATCH", {"role": "reporter"}, adm)
        self.assertEqual(b["user"]["role"], "reporter")
        s, b = self.call("/api/settings", token=token)
        self.assertEqual(s, 403, b)
        # 본인 PIN 변경은 관리자 역할 계정도 가능
        s, b = self.call(f"/api/users/{uid}", "PATCH", {"role": "admin"}, adm)
        s, b = self.call("/api/me/pin", "POST", {"current": "5555", "new": "7777"}, token)
        self.assertEqual(s, 200, b)
        s, b = self.call("/api/auth/login", "POST", {"name": "부장", "pin": "7777"})
        self.assertEqual(s, 200)
        self.call(f"/api/users/{uid}", "DELETE", None, adm)


if __name__ == "__main__":
    unittest.main(verbosity=2)
