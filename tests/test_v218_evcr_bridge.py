# -*- coding: utf-8 -*-
"""v2.1.8 — E-VCR(Play-Recoder) 클립 사전 지정 연동 테스트.

확인 범위
  · 정적: 설정 탭 E-VCR 패널·클립 선택 모달 마크업, docs/EVCR_BRIDGE.md 규약, 사내 IP 하드코딩 없음.
  · API(가짜 E-VCR HTTP 서버 /api/clips):
    1) 미설정(server_url "") → status "unconfigured" (200 JSON)
    2) 프록시 GET /api/evcr/clips — 연결됨·정규화·캐시·refresh=1
    3) 클립 사전 지정 · 수동 클립명 · 비우기 · 저장 파일(store.py) 유지 · 권한
    4) evcr-playlist/1.0 내보내기/훅 — slot_status(assigned/empty)·evcr_clip·summary·title_match_key 하위 호환
    5) 오프라인 폴백(500·죽은 포트·깨진 JSON) — 에러 폭발 0건, 캐시 폴백
  · Playwright(1920×1080) + 스크린샷:
    an_evcr_settings.png · an_evcr_b4_panel.png(라이트/다크) · an_evcr_picker.png (+ 오프라인 픽커)
    설정 연결 테스트 → B4 우측 패널 E-VCR 구역 → 클립 선택 모달(검색·지정) → 기본 편집 행 배지 ·
    수동 클립명(오프라인) · 빈 슬롯으로 두기 · E-VCR JSON 내보내기 요약 토스트

실행:
    LD_LIBRARY_PATH=/workspace/pwlibs/lib ND_SHOT_DIR=/workspace/downloads python3 -m pytest tests/test_v218_evcr_bridge.py -q
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "desktop"))

import evcr_bridge  # noqa: E402
import exporters  # noqa: E402
import store as store_mod  # noqa: E402

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")

CLIP_A = {"id": "VTR-0921", "name": "1225_기상특보_VTR", "path": "D:\\VTR\\2026\\12\\VTR-0921.mxf", "duration_s": 95}
CLIP_B = {"id": "VTR-0922", "name": "1225_수도권_눈", "path": "D:\\VTR\\2026\\12\\VTR-0922.mxf", "duration_s": 132}
# E-VCR 쪽이 별칭 필드(clip_id·title·file·duration)로 보내도 읽는다
CLIP_C_RAW = {"clip_id": "VTR-0923", "title": "1225_부산_항만", "file": "D:\\VTR\\2026\\12\\VTR-0923.mxf", "duration": 48}
CLIP_D = {"id": "VTR-0924", "name": "1225_날씨_종합", "path": "D:\\VTR\\2026\\12\\VTR-0924.mxf", "duration_s": 61}
CLIPS_RAW = [CLIP_A, CLIP_B, CLIP_C_RAW, CLIP_D]
CLIP_C = {"id": "VTR-0923", "name": "1225_부산_항만", "path": "D:\\VTR\\2026\\12\\VTR-0923.mxf", "duration_s": 48}


def read(name):
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base):
        self.base = base

    def call(self, path, method="GET", body=None, token=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        url = self.base + urllib.parse.quote(path, safe="/?=&:%,.")
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                payload = r.read()
                if raw:
                    return r.status, payload, dict(r.headers)
                return r.status, (json.loads(payload) if payload else None)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            try:
                parsed = json.loads(payload or b"{}")
            except Exception:
                parsed = {"raw": payload[:200].decode("utf-8", "ignore")}
            return (exc.code, parsed, dict(exc.headers)) if raw else (exc.code, parsed)


# ---------------------------------------------------------------- 가짜 E-VCR 서버
class MockEvcrHandler(BaseHTTPRequestHandler):
    mode = "ok"          # ok | error | badjson | nolist
    hits = []
    clips = CLIPS_RAW

    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        path = self.path.split("?")[0]
        type(self).hits.append(path)
        if path != "/api/clips":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if type(self).mode == "error":
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if type(self).mode == "badjson":
            body = b"{not json"
        elif type(self).mode == "nolist":
            body = json.dumps({"ok": True}).encode("utf-8")
        else:
            body = json.dumps({"clips": type(self).clips}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_mock_evcr():
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), MockEvcrHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{port}"


def start_newsdesk():
    data = tempfile.mkdtemp(prefix="nd_v218_evcr_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    api = Api(base)
    for _ in range(100):
        try:
            if api.call("/api/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.15)
    else:
        proc.kill()
        raise RuntimeError("서버가 뜨지 않았습니다.")
    return proc, data, base, api


class EvcrStaticTest(unittest.TestCase):
    def test_01_settings_markup_and_modal(self):
        idx = read("index.html")
        for needle in ('id="panel-evcr"', 'id="evcr-server-url"', 'id="evcr-save"', 'id="evcr-test"',
                       'id="evcr-status"', 'id="evcr-result"', 'id="evcr-clip-preview"',
                       'id="evcr-modal"', 'id="evcr-search"', 'id="evcr-list"', 'id="evcr-refresh"',
                       'id="evcr-current"', 'id="evcr-manual-name"', 'id="evcr-manual-save"',
                       'id="evcr-clear"', 'id="evcr-close"', 'E-VCR 서버 주소',
                       '연결 테스트 / 클립 목록 새로고침', '빈 슬롯으로 두기', '수동 클립명 입력'):
            self.assertIn(needle, idx, needle)
        # E-VCR 패널은 설정 탭(settings-admin) 안에 있다
        self.assertLess(idx.index('id="view-settings"'), idx.index('id="panel-evcr"'))
        self.assertLess(idx.index('id="panel-evcr"'), idx.index('id="settings-reporter"'))
        # 제 목 칸에는 클립 드롭다운을 넣지 않는다(print.js 템플릿 그대로)
        pjs = read("print.js")
        self.assertNotIn("evcr", pjs.lower())

    def test_02_app_js_and_css_contract(self):
        js = read("app.js")
        for needle in ("function evcrClipOf", "function evcrClipBadge", "data-act=\"evcr-clip\"",
                       "b4s-evcr", "data-b4s=\"evcr-pick\"", "data-b4s=\"evcr-clear\"",
                       "function openEvcrPicker", "function renderEvcrPicker", "function bindEvcrPicker",
                       "function refreshEvcrSettings", "function renderEvcrSettings", "function saveEvcrServerUrl",
                       "assignEvcrClip", "evcr_clip", "사전 지정", "빈 슬롯", "수동 클립명", "evcrClips"):
            self.assertIn(needle, js, needle)
        css = read("styles_v2.css")
        for needle in (".clipbadge", ".b4s-evcr-state", ".evcr-item", ".evcr-notice", ".evcr-manual",
                       "html[data-theme=\"dark\"] .b4s-evcr-state", ".evcr-chip"):
            self.assertIn(needle, css, needle)
        sync = read("sync.js")
        for needle in ("async evcrClips", "async setCueEvcrClip", "function cleanCueClip",
                       "slot_status: clip ? 'assigned' : 'empty'", "summary: { total: items.length"):
            self.assertIn(needle, sync, needle)

    def test_03_bridge_doc_contract(self):
        path = os.path.join(DOCS, "EVCR_BRIDGE.md")
        self.assertTrue(os.path.isfile(path), "docs/EVCR_BRIDGE.md 없음")
        doc = open(path, encoding="utf-8").read()
        for needle in ("/api/clips", "/api/evcr/clips", "evcr-playlist/1.0", "slot_status", "evcr_clip",
                       "summary", "title_match_key", "assigned", "empty", "manual", "evcr-clip",
                       "duration_s", "unconfigured", "offline"):
            self.assertIn(needle, doc, needle)

    def test_04_no_hardcoded_internal_ip_in_code(self):
        # E-VCR 연동 코드는 사내 IP 기본값을 두지 않는다(설정으로만 입력).
        for rel in ("desktop/evcr_bridge.py", "desktop/server.py", "desktop/exporters.py"):
            src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
            self.assertNotRegex(src, r"192\.168\.\d+\.\d+", rel)
            self.assertNotIn("http://10.", src, rel)
        store_src = open(os.path.join(ROOT, "desktop", "store.py"), encoding="utf-8").read()
        self.assertIn('"evcr": {"server_url": "", "timeout_sec": 3, "cache_sec": 30}', store_src)
        # evcr 블록 기본값은 빈 주소 — 하드코딩된 서버 IP 가 없다
        self.assertNotRegex(store_src.split('"evcr"')[1][:200], r"\d+\.\d+\.\d+\.\d+")
        js = read("app.js")
        self.assertNotRegex(js, r"const\s+EVCR_[A-Z_]+\s*=\s*['\"]http", "기본 URL 하드코딩 금지")
        idx = read("index.html")
        # 예시 안내(placeholder)만 사설망 예시 IP를 쓴다
        self.assertIn('placeholder="예: http://192.168.0.50:8780"', idx)

    def test_05_bridge_unit(self):
        # 정규화·별칭
        self.assertEqual(evcr_bridge.normalize_clip(CLIP_C_RAW), CLIP_C)
        self.assertIsNone(evcr_bridge.normalize_clip({}))
        self.assertIsNone(evcr_bridge.normalize_clip("text"))
        self.assertEqual(evcr_bridge.normalize_server_url("192.168.0.50:8780/"), "http://192.168.0.50:8780")
        self.assertEqual(evcr_bridge.normalize_server_url("https://evcr.example.com/"), "https://evcr.example.com")
        self.assertEqual(evcr_bridge.normalize_server_url("  "), "")
        # 응답 모양 — 루트 배열도 읽는다
        self.assertEqual(len(evcr_bridge.parse_clips_payload([CLIP_A, {"x": 1}])), 1)
        with self.assertRaises(evcr_bridge.EvcrBridgeError):
            evcr_bridge.parse_clips_payload({"ok": True})
        # 지정 값 정리
        self.assertIsNone(evcr_bridge.clean_cue_clip(None))
        self.assertIsNone(evcr_bridge.clean_cue_clip({}))
        c = evcr_bridge.clean_cue_clip({"id": "VTR-0921", "name": "기상특보", "path": "/vtr/a.mxf", "duration_s": 95})
        self.assertEqual(c, {"id": "VTR-0921", "name": "기상특보", "path": "/vtr/a.mxf", "duration_s": 95,
                             "status": "assigned"})
        self.assertNotIn("manual", c)
        m = evcr_bridge.clean_cue_clip("수동 클립")
        self.assertEqual(m["name"], "수동 클립")
        self.assertTrue(m.get("manual"))
        self.assertEqual(m["status"], "assigned")
        self.assertEqual(evcr_bridge.summarize([{"evcr_clip": c}, {"evcr_clip": None}, {}]),
                         {"total": 3, "assigned": 1, "empty": 2})
        # 기존 title_match_key 규칙 유지
        self.assertEqual(exporters.title_match_key("부산시, 시내버스 노선 다음 달부터 개편"),
                         "부산시_시내버스_노선_다음_달부터_개편")


class EvcrApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.data, cls.base, cls.api = start_newsdesk()
        cls.evcr_srv, cls.evcr_url = start_mock_evcr()
        MockEvcrHandler.mode = "ok"
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        st, b = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        assert st == 200, b
        cls.adm = b["token"]
        for name, pin, role in (("김기자", "1111", "reporter"), ("정데스크", "5555", "desk"),
                                ("이송출", "3333", "editor")):
            cls.api.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
        cls.kim = cls._login({"name": "김기자", "pin": "1111"})
        cls.desk = cls._login({"name": "정데스크", "pin": "5555"})
        cls.editor = cls._login({"name": "이송출", "pin": "3333"})
        st, b = cls.api.call("/api/demo/samples/seed", "POST", {}, cls.adm)
        assert st == 200, b

    @classmethod
    def _login(cls, body):
        st, b = cls.api.call("/api/auth/login", "POST", body)
        assert st == 200, b
        return b["token"]

    @classmethod
    def tearDownClass(cls):
        cls.evcr_srv.shutdown()
        cls.evcr_srv.server_close()
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def _cue(self):
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1", token=self.desk)
        self.assertEqual(st, 200, b)
        self.assertIsNotNone(b.get("cuesheet"))
        return b["cuesheet"]

    def _set_url(self, url, token=None):
        st, b = self.api.call("/api/settings", "PUT", {"evcr": {"server_url": url}}, token or self.adm)
        self.assertEqual(st, 200, b)
        return b["settings"]

    def test_01_unconfigured_and_proxy(self):
        # 로그인 없이 → 401
        st, _ = self.api.call("/api/evcr/clips")
        self.assertEqual(st, 401)
        # 주소 미설정 → 200 JSON unconfigured
        st, b = self.api.call("/api/evcr/clips", token=self.desk)
        self.assertEqual(st, 200, b)
        self.assertFalse(b["ok"])
        self.assertEqual(b["status"], "unconfigured")
        self.assertEqual(b["clips"], [])
        self.assertEqual(b["count"], 0)
        self.assertIn("설정", b["message"])

        # 주소 저장 → 정규화(스킴 생략 시 http://)
        raw_host = self.evcr_url.replace("http://", "")
        s = self._set_url(raw_host + "/")
        self.assertEqual(s["evcr"]["server_url"], self.evcr_url)
        self.assertTrue(s["evcr"]["configured"])
        # 잘못된 스킴은 422
        st, b = self.api.call("/api/settings", "PUT", {"evcr": {"server_url": "ftp://x"}}, self.adm)
        self.assertEqual(st, 422, b)

        MockEvcrHandler.hits = []
        st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
        self.assertEqual(st, 200, b)
        self.assertTrue(b["ok"])
        self.assertEqual(b["status"], "connected")
        self.assertEqual(b["count"], 4)
        self.assertEqual(b["clips"][0], CLIP_A)
        self.assertEqual(b["clips"][2], CLIP_C)      # 별칭 필드 정규화
        self.assertIn("연결됨", b["message"])
        self.assertIn("4", b["message"])
        self.assertTrue(b["fetched_at"])
        self.assertIn("/api/clips", MockEvcrHandler.hits)
        # 캐시 — 두 번째는 서버를 다시 부르지 않는다
        hits_before = len(MockEvcrHandler.hits)
        st, b2 = self.api.call("/api/evcr/clips", token=self.desk)
        self.assertTrue(b2["ok"])
        self.assertTrue(b2["cached"])
        self.assertEqual(len(MockEvcrHandler.hits), hits_before)
        # refresh=1 → 다시 조회
        st, b3 = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
        self.assertFalse(b3["cached"])
        self.assertGreater(len(MockEvcrHandler.hits), hits_before)

    def test_02_assign_manual_clear_export(self):
        cue = self._cue()
        items = cue["items"]
        self.assertGreaterEqual(len(items), 3, "예시 큐시트 항목이 3개 이상이어야 한다")
        # 처음에는 모두 빈 슬롯
        self.assertTrue(all(it.get("evcr_clip") is None for it in items))
        self.assertTrue(all(it.get("evcr_slot") == "empty" for it in items))
        id0, id1, id2 = items[0]["id"], items[1]["id"], items[2]["id"]

        # 1) 서버 클립 사전 지정
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/items/{id0}/evcr-clip", "POST",
                              {"clip": CLIP_A}, self.desk)
        self.assertEqual(st, 200, b)
        it0 = next(x for x in b["cuesheet"]["items"] if x["id"] == id0)
        self.assertEqual(it0["evcr_clip"], {**CLIP_A, "status": "assigned"})
        self.assertEqual(it0["evcr_slot"], "assigned")
        # clip_id(기존 CMS 필드)는 그대로 — 건드리지 않는다
        self.assertEqual(it0["clip_id"], items[0].get("clip_id", ""))

        # 2) 수동 클립명 입력 (서버 없이도)
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/items/{id1}/evcr-clip", "POST",
                              {"clip": {"name": "1225_수동_클립명_VTR", "manual": True}}, self.desk)
        self.assertEqual(st, 200, b)
        it1 = next(x for x in b["cuesheet"]["items"] if x["id"] == id1)
        self.assertEqual(it1["evcr_clip"]["name"], "1225_수동_클립명_VTR")
        self.assertEqual(it1["evcr_clip"]["id"], "")
        self.assertTrue(it1["evcr_clip"].get("manual"))
        self.assertEqual(it1["evcr_clip"]["status"], "assigned")

        # 권한 — 기자는 클립 지정 불가
        st, _ = self.api.call(f"/api/cuesheets/{TODAY}/news1/items/{id2}/evcr-clip", "POST",
                              {"clip": CLIP_B}, self.kim)
        self.assertEqual(st, 403)
        # 잘못된 값 → 422
        st, _ = self.api.call(f"/api/cuesheets/{TODAY}/news1/items/{id2}/evcr-clip", "POST",
                              {"clip": ["not", "a", "clip"]}, self.desk)
        self.assertEqual(st, 422)

        # 3) 내보내기(다운로드) — assigned 2 / empty N-2
        st, raw, headers = self.api.call(
            f"/api/cuesheets/{TODAY}/news1/export?format=evcr", token=self.desk, raw=True)
        self.assertEqual(st, 200)
        self.assertIn(f"evcr_playlist_{TODAY.replace('-', '')}_news1.json",
                      urllib.parse.unquote(headers.get("Content-Disposition", "")))
        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(payload["format"], "evcr-playlist/1.0")
        self.assertEqual(payload["summary"], {"total": len(items), "assigned": 2, "empty": len(items) - 2})
        self.assertEqual(payload["item_count"], len(items))
        e0 = next(x for x in payload["items"] if x["article_id"] == items[0]["article_id"])
        e1 = next(x for x in payload["items"] if x["article_id"] == items[1]["article_id"])
        e2 = next(x for x in payload["items"] if x["article_id"] == items[2]["article_id"])
        # 하위 호환 — 기존 필드 유지
        for key in ("order", "article_id", "title", "clip_id", "duration_sec", "item_type", "status",
                    "title_match_key", "start_sec", "start_text", "fmt", "custom", "float", "break"):
            self.assertIn(key, e0)
        self.assertEqual(e0["title_match_key"], exporters.title_match_key(items[0]["title"]))
        self.assertEqual(e0["slot_status"], "assigned")
        self.assertEqual(e0["evcr_clip"], {**CLIP_A, "status": "assigned"})
        self.assertEqual(e1["slot_status"], "assigned")
        self.assertEqual(e1["evcr_clip"]["name"], "1225_수동_클립명_VTR")
        self.assertTrue(e1["evcr_clip"].get("manual"))
        self.assertEqual(e2["slot_status"], "empty")
        self.assertIsNone(e2["evcr_clip"])

        # 4) 훅 주소 — 같은 페이로드, 로그인 필요
        st, hook = self.api.call(f"/api/hooks/evcr?date={TODAY}&news=news1", token=self.editor)
        self.assertEqual(st, 200, hook)
        self.assertEqual(hook["summary"], payload["summary"])
        self.assertEqual(hook["items"][0]["slot_status"], "assigned")
        st, _ = self.api.call(f"/api/hooks/evcr?date={TODAY}&news=news1")
        self.assertEqual(st, 401)

        # 5) store.py 저장 유지 — 디스크 파일·새 Store 인스턴스
        path = os.path.join(self.data, "cuesheets", f"cue_{TODAY}_news1.json")
        disk = json.loads(open(path, encoding="utf-8").read())
        d0 = next(x for x in disk["items"] if x["id"] == id0)
        self.assertEqual(d0["evcr_clip"]["id"], CLIP_A["id"])
        self.assertEqual(d0["evcr_clip"]["status"], "assigned")
        fresh = store_mod.Store(self.data)
        again = fresh.get_cuesheet(TODAY, "news1", create=False)
        a0 = next(x for x in again["items"] if x["id"] == id0)
        self.assertEqual(a0["evcr_clip"]["name"], CLIP_A["name"])
        a1 = next(x for x in again["items"] if x["id"] == id1)
        self.assertTrue(a1["evcr_clip"].get("manual"))
        bdoc = fresh.broadcast_doc(TODAY, "news1")
        bp = exporters.render_evcr_payload(bdoc)
        self.assertEqual(bp["summary"], {"total": len(items), "assigned": 2, "empty": len(items) - 2})

        # 6) 큐시트 전체 저장(PUT items)을 거쳐도 evcr_clip 유지
        plain = [{"id": x["id"], "article_id": x.get("article_id", ""), "title": x["title"],
                  "type": x.get("type", ""), "duration_sec": x["duration_sec"], "status": x["status"],
                  "note": x.get("note", ""), "evcr_clip": x.get("evcr_clip")} for x in again["items"]]
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {"items": plain}, self.desk)
        self.assertEqual(st, 200, b)
        after = next(x for x in b["cuesheet"]["items"] if x["id"] == id0)
        self.assertEqual(after["evcr_clip"]["id"], CLIP_A["id"])
        after1 = next(x for x in b["cuesheet"]["items"] if x["id"] == id1)
        self.assertEqual(after1["evcr_clip"]["name"], "1225_수동_클립명_VTR")

        # 7) 비우기 → 빈 슬롯
        st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1/items/{id0}/evcr-clip", "POST",
                              {"clip": None}, self.desk)
        self.assertEqual(st, 200, b)
        it0 = next(x for x in b["cuesheet"]["items"] if x["id"] == id0)
        self.assertIsNone(it0["evcr_clip"])
        self.assertEqual(it0["evcr_slot"], "empty")
        st, hook = self.api.call(f"/api/hooks/evcr?date={TODAY}&news=news1", token=self.editor)
        self.assertEqual(hook["summary"]["assigned"], 1)
        self.assertEqual(hook["summary"]["empty"], len(items) - 1)

    def test_03_offline_fallbacks(self):
        # 먼저 정상 연결로 캐시를 채운다
        self._set_url(self.evcr_url)
        st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
        self.assertEqual(st, 200)
        self.assertTrue(b["ok"])
        self.assertEqual(b["count"], 4)

        # E-VCR 이 HTTP 500 → offline, 이전 캐시 클립은 함께 보여 준다
        MockEvcrHandler.mode = "error"
        try:
            st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
            self.assertEqual(st, 200, b)          # 에러 폭발 없음 — 200 JSON 상태
            self.assertFalse(b["ok"])
            self.assertEqual(b["status"], "offline")
            self.assertTrue(b["cached"])
            self.assertEqual(b["count"], 4)
            self.assertEqual(b["clips"][0], CLIP_A)
            self.assertIn("500", b["message"])

            # 깨진 JSON
            MockEvcrHandler.mode = "badjson"
            st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
            self.assertEqual(st, 200)
            self.assertEqual(b["status"], "offline")
            self.assertIn("JSON", b["message"])

            # clips 목록 없음
            MockEvcrHandler.mode = "nolist"
            st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
            self.assertEqual(st, 200)
            self.assertEqual(b["status"], "offline")
            self.assertIn("clips", b["message"])
        finally:
            MockEvcrHandler.mode = "ok"

        # 죽은 포트(연결 거부) — 캐시 없음 → clips []
        dead = f"http://127.0.0.1:{free_port()}"
        self._set_url(dead)
        t0 = time.time()
        st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
        self.assertEqual(st, 200, b)
        self.assertLess(time.time() - t0, 10)
        self.assertFalse(b["ok"])
        self.assertEqual(b["status"], "offline")
        self.assertEqual(b["clips"], [])
        self.assertEqual(b["count"], 0)
        self.assertFalse(b["cached"])
        self.assertTrue(b["message"])

        # 주소를 비우면 다시 unconfigured
        self._set_url("")
        st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
        self.assertEqual(st, 200)
        self.assertEqual(b["status"], "unconfigured")
        self.assertEqual(b["clips"], [])

        # 정상 서버로 복구
        self._set_url(self.evcr_url)
        st, b = self.api.call("/api/evcr/clips?refresh=1", token=self.desk)
        self.assertTrue(b["ok"])
        self.assertEqual(b["count"], 4)


class EvcrBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"playwright 없음: {e}")
        lib = "/workspace/pwlibs/lib"
        if os.path.isdir(lib):
            old = os.environ.get("LD_LIBRARY_PATH", "")
            os.environ["LD_LIBRARY_PATH"] = lib + ((":" + old) if old else "")
        cls.proc, cls.data, cls.base, cls.api = start_newsdesk()
        cls.evcr_srv, cls.evcr_url = start_mock_evcr()
        MockEvcrHandler.mode = "ok"
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        st, b = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})
        assert st == 200, b
        cls.adm = b["token"]
        st, b = cls.api.call("/api/demo/samples/seed", "POST", {}, cls.adm)
        assert st == 200, b

    @classmethod
    def tearDownClass(cls):
        cls.evcr_srv.shutdown()
        cls.evcr_srv.server_close()
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    @staticmethod
    def login_desk(page, base):
        page.goto(base + "/", wait_until="networkidle")
        page.wait_for_timeout(400)
        if page.locator('#login-mode button[data-mode="admin"]').is_visible():
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "1234")
            page.click('#login-admin button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)

    def test_01_evcr_ui_flow(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
                self.login_desk(page, self.base)

                # ── 1) 설정 탭 — E-VCR 서버 주소·연결 테스트·연결 상태 ──
                page.click('#mainnav button[data-view="settings"]')
                page.wait_for_selector("#panel-evcr:visible", timeout=15000)
                page.wait_for_timeout(500)
                self.assertEqual(page.input_value("#evcr-server-url"), "")
                self.assertIn("미연결", page.inner_text("#evcr-status"))
                page.fill("#evcr-server-url", self.evcr_url)
                page.click("#evcr-test")
                page.wait_for_function(
                    "() => document.querySelector('#evcr-status').textContent.includes('연결됨')",
                    timeout=30000)
                page.wait_for_timeout(400)
                status = page.inner_text("#evcr-status")
                self.assertIn("연결됨", status)
                self.assertIn("클립 4개", status)
                res = page.inner_text("#evcr-result")
                self.assertIn("연결됨", res)
                self.assertIn(self.evcr_url, res)
                preview = page.inner_text("#evcr-clip-preview")
                self.assertIn("1225_기상특보_VTR", preview)
                self.assertIn("1225_수도권_눈", preview)
                # 설정 파일에 주소가 저장됐다
                st, b = self.api.call("/api/settings", token=self.adm)
                self.assertEqual(b["evcr"]["server_url"], self.evcr_url)
                page.locator("#panel-evcr").scroll_into_view_if_needed()
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_evcr_settings.png"))

                # ── 2) 큐시트 기본 편집 — 행 배지(빈 슬롯 · 클립 지정) ──
                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=15000)
                page.wait_for_timeout(500)
                badges = page.locator("#rundown-list .ritem .clipbadge")
                n_rows = page.locator("#rundown-list .ritem").count()
                self.assertEqual(badges.count(), n_rows)
                self.assertIn("빈 슬롯", badges.first.inner_text())
                self.assertIn("클립 지정", badges.first.inner_text())
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned").count(), 0)

                # ── 3) B4 인쇄지 편집 — 우측 패널 E-VCR 구역 + 클립 선택 모달 ──
                page.click('#cue-mode-toggle button[data-cue-mode="b4"]')
                page.wait_for_selector("#b4-pages .page", timeout=10000)
                page.wait_for_timeout(600)
                row = page.locator("#b4-pages tr.b4-row").nth(1)
                # v2.2.2 — 단일 클릭은 선택만. 속성 패널은 우클릭 → '속성 패널 열기'
                row.locator("td.title").click()
                page.wait_for_timeout(300)
                self.assertFalse(page.locator("#b4-side-body .b4s-item").is_visible())
                tbb = row.locator("td.title").bounding_box()
                page.mouse.click(tbb["x"] + tbb["width"] / 2, tbb["y"] + tbb["height"] / 2, button="right")
                page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
                page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="속성 패널 열기").first.click()
                page.wait_for_selector("#b4-side-body .b4s-evcr", timeout=8000)
                page.wait_for_timeout(300)
                self.assertIn("E-VCR 클립", page.inner_text("#b4-side-body .b4s-evcr"))
                self.assertIn("빈 슬롯", page.inner_text("#b4s-evcr-state"))
                self.assertIn("E-VCR에서 채우기", page.inner_text("#b4s-evcr-state"))
                self.assertTrue(page.locator('[data-b4s="evcr-pick"]').is_visible())
                self.assertEqual(page.inner_text('[data-b4s="evcr-pick"]').strip(), "클립 선택…")
                self.assertTrue(page.locator('[data-b4s="evcr-clear"]').is_disabled())
                # 제 목 칸 가독성 — 셀 안에 select·버튼 없음(클립 드롭다운을 넣지 않는다)
                cells = page.evaluate("""() => [...document.querySelectorAll('#b4-pages tr.b4-row td.title')]
                    .map(td => ({sel: td.querySelectorAll('select').length, btn: td.querySelectorAll('button').length}))""")
                self.assertTrue(all(c["sel"] == 0 and c["btn"] == 0 for c in cells))

                # 클립 선택 모달 — 목록 4개 + 검색 + 수동 입력 + 빈 슬롯 버튼
                page.click('[data-b4s="evcr-pick"]')
                page.wait_for_selector("#evcr-modal:not(.hidden)", timeout=5000)
                page.wait_for_selector("#evcr-list .evcr-item", timeout=8000)
                self.assertEqual(page.locator("#evcr-list .evcr-item").count(), 4)
                self.assertIn("연결됨 · 클립 4개", page.inner_text("#evcr-modal-status"))
                self.assertIn("빈 슬롯", page.inner_text("#evcr-current"))
                self.assertIn("E-VCR에서 채우기", page.inner_text("#evcr-current"))
                self.assertTrue(page.locator("#evcr-manual-name").is_visible())
                self.assertTrue(page.locator("#evcr-clear").is_visible())
                self.assertIn("빈 슬롯으로 두기", page.inner_text("#evcr-clear"))
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_evcr_picker.png"))

                # 검색 — '눈' → 1건
                page.fill("#evcr-search", "눈")
                page.wait_for_timeout(250)
                self.assertEqual(page.locator("#evcr-list .evcr-item").count(), 1)
                self.assertIn("1225_수도권_눈", page.inner_text("#evcr-list"))
                page.fill("#evcr-search", "")
                page.wait_for_timeout(200)
                self.assertEqual(page.locator("#evcr-list .evcr-item").count(), 4)

                # 첫 클립 선택 → 즉시 사전 지정 + 모달 닫힘 + 패널·시트 배지 갱신
                page.locator("#evcr-list .evcr-item").first.click()
                page.wait_for_selector("#evcr-modal.hidden", state="attached", timeout=8000)
                page.wait_for_timeout(400)
                state_txt = page.inner_text("#b4s-evcr-state")
                self.assertIn("지정됨", state_txt)
                self.assertIn(CLIP_A["name"], state_txt)
                self.assertIn("ID VTR-0921", page.inner_text("#b4-side-body .b4s-evcr"))
                self.assertFalse(page.locator('[data-b4s="evcr-clear"]').is_disabled())
                # 서버에 저장됐는지 확인
                st, b = self.api.call(f"/api/cuesheets/{TODAY}/news1", token=self.adm)
                cue_items = b["cuesheet"]["items"]
                assigned_ids = [x["id"] for x in cue_items if x.get("evcr_clip")]
                self.assertEqual(len(assigned_ids), 1)
                # B4 패널(라이트) 스크린샷 — 패널 맨 위(E-VCR 클립 구역)가 보이도록 VIDEO 칸 우클릭 → 속성 패널로 정렬
                vbb = page.locator("#b4-pages tr.b4-row").nth(1).locator("td.vid").bounding_box()
                page.mouse.click(vbb["x"] + vbb["width"] / 2, vbb["y"] + vbb["height"] / 2, button="right")
                page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
                page.locator("#nd-ctx-menu button.nd-ctx-item", has_text="속성 패널 열기").first.click()
                page.wait_for_timeout(500)
                self.assertIn(CLIP_A["name"], page.inner_text("#b4s-evcr-state"))
                self.assertEqual(page.evaluate("() => document.querySelector('#b4-side-body').scrollTop"), 0)
                page.wait_for_timeout(2200)   # 토스트가 사라진 뒤
                page.screenshot(path=os.path.join(SHOTS, "an_evcr_b4_panel.png"))

                # 다크 테마에서도 패널 가독성 — an_evcr_b4_panel_dark.png
                page.click('#theme-seg button[data-theme-set="dark"]')
                page.wait_for_timeout(450)
                self.assertEqual(page.evaluate("() => document.documentElement.getAttribute('data-theme')"), "dark")
                page.screenshot(path=os.path.join(SHOTS, "an_evcr_b4_panel_dark.png"))
                page.click('#theme-seg button[data-theme-set="light"]')
                page.wait_for_timeout(250)

                # ── 4) 기본 편집 행 배지 — 지정됨(클립명) · 수동 클립명 · 비우기 ──
                page.click('#cue-mode-toggle button[data-cue-mode="basic"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=10000)
                page.wait_for_timeout(500)
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned").count(), 1)
                assigned_badge = page.locator("#rundown-list .clipbadge.assigned").first
                self.assertIn(CLIP_A["name"], assigned_badge.inner_text())

                # 다른 빈 행 배지 클릭 → 모달 → 수동 클립명 입력
                empty_rows = page.locator("#rundown-list .ritem")
                target_idx = None
                for i in range(n_rows):
                    if empty_rows.nth(i).locator(".clipbadge.empty").count():
                        target_idx = i
                        break
                self.assertIsNotNone(target_idx)
                empty_rows.nth(target_idx).locator(".clipbadge").click()
                page.wait_for_selector("#evcr-modal:not(.hidden)", timeout=5000)
                page.wait_for_selector("#evcr-list .evcr-item", timeout=8000)
                page.fill("#evcr-manual-name", "1225_수동_클립명_VTR")
                page.click("#evcr-manual-save")
                page.wait_for_selector("#evcr-modal.hidden", state="attached", timeout=8000)
                page.wait_for_timeout(400)
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned").count(), 2)
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned", has_text="1225_수동_클립명_VTR").count(), 1)

                # 그 행을 다시 열어 '빈 슬롯으로 두기' → 비워짐
                empty_rows.nth(target_idx).locator(".clipbadge").click()
                page.wait_for_selector("#evcr-modal:not(.hidden)", timeout=5000)
                page.wait_for_timeout(300)
                self.assertIn("수동 클립명", page.inner_text("#evcr-current"))
                page.click("#evcr-clear")
                page.wait_for_selector("#evcr-modal.hidden", state="attached", timeout=8000)
                page.wait_for_timeout(400)
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned").count(), 1)

                # ── 5) ⋯ 더보기 → E-VCR 재생목록 JSON 내보내기 + 요약 토스트 ──
                page.click("#cue-more")
                page.wait_for_selector('#cue-more-pop [data-export="evcr"]:visible', timeout=5000)
                with page.expect_download(timeout=10000) as dl_info:
                    page.click('#cue-more-pop [data-export="evcr"]')
                dl = dl_info.value
                self.assertIn("evcr_playlist_", dl.suggested_filename)
                evcr_path = os.path.join(self.data, "evcr_ui_download.json")
                dl.save_as(evcr_path)
                payload = json.loads(open(evcr_path, encoding="utf-8").read())
                self.assertEqual(payload["format"], "evcr-playlist/1.0")
                self.assertEqual(payload["summary"], {"total": n_rows, "assigned": 1, "empty": n_rows - 1})
                st_assigned = [x for x in payload["items"] if x["slot_status"] == "assigned"]
                st_empty = [x for x in payload["items"] if x["slot_status"] == "empty"]
                self.assertEqual(len(st_assigned), 1)
                self.assertEqual(len(st_empty), n_rows - 1)
                self.assertEqual(st_assigned[0]["evcr_clip"]["id"], "VTR-0921")
                self.assertTrue(all(x["evcr_clip"] is None for x in st_empty))
                page.wait_for_timeout(300)
                toast_txt = page.inner_text("#toast") if page.locator("#toast").count() else ""
                self.assertIn("사전 지정 1건", toast_txt)
                self.assertIn(f"빈 슬롯 {n_rows - 1}건", toast_txt)

                # ── 6) 오프라인 폴백 UI — 죽은 주소로 연결 테스트 → 오프라인 안내 + 수동 입력 ──
                dead = f"http://127.0.0.1:{free_port()}"
                page.click('#mainnav button[data-view="settings"]')
                page.wait_for_selector("#panel-evcr:visible", timeout=10000)
                page.fill("#evcr-server-url", dead)
                page.click("#evcr-test")
                page.wait_for_function(
                    "() => document.querySelector('#evcr-status').textContent.includes('오프라인')",
                    timeout=30000)
                self.assertIn("오프라인", page.inner_text("#evcr-status"))
                self.assertIn("연결할 수 없습니다", page.inner_text("#evcr-result"))

                page.click('#mainnav button[data-view="cuesheet"]')
                page.wait_for_selector("#rundown-list .ritem", timeout=15000)
                page.wait_for_timeout(500)
                page.locator("#rundown-list .ritem").nth(target_idx).locator(".clipbadge").click()
                page.wait_for_selector("#evcr-modal:not(.hidden)", timeout=5000)
                page.wait_for_selector("#evcr-list .evcr-notice.off", timeout=8000)
                self.assertIn("수동 클립명 입력", page.inner_text("#evcr-list"))
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_evcr_picker_offline.png"))
                page.fill("#evcr-manual-name", "오프라인_수동_클립")
                page.click("#evcr-manual-save")
                page.wait_for_selector("#evcr-modal.hidden", state="attached", timeout=8000)
                page.wait_for_timeout(400)
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned").count(), 2)
                self.assertEqual(page.locator("#rundown-list .clipbadge.assigned", has_text="오프라인_수동_클립").count(), 1)
                # 오프라인에서도 JSON 내보내기는 그대로 동작(사전 지정 2건)
                with page.expect_download(timeout=10000) as dl2_info:
                    page.click("#cue-more")
                    page.wait_for_selector('#cue-more-pop [data-export="evcr"]:visible', timeout=5000)
                    page.click('#cue-more-pop [data-export="evcr"]')
                dl2 = dl2_info.value
                p2_path = os.path.join(self.data, "evcr_ui_download_offline.json")
                dl2.save_as(p2_path)
                p2 = json.loads(open(p2_path, encoding="utf-8").read())
                self.assertEqual(p2["summary"]["assigned"], 2)
                manual_item = next(x for x in p2["items"] if x["slot_status"] == "assigned" and x["evcr_clip"].get("manual"))
                self.assertEqual(manual_item["evcr_clip"]["name"], "오프라인_수동_클립")

                # 서버를 정상 주소로 되돌린다
                self.api.call("/api/settings", "PUT", {"evcr": {"server_url": self.evcr_url}}, self.adm)
                self.assertEqual([e for e in errors if "Failed to load resource" not in e], [],
                                 "콘솔/페이지 오류가 없어야 한다: " + "; ".join(errors[:5]))
            finally:
                ctx.close()
                browser.close()


if __name__ == "__main__":
    unittest.main()
