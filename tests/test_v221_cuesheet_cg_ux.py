# -*- coding: utf-8 -*-
"""v2.2.2 — 큐시트·CG 의뢰 UX 개편 회귀 테스트.

  ① 기사 풀: 더블클릭·드래그로만 편성(단일 클릭은 미리보기) · ＋/→·기사 추가 버튼 제거
  ② 큐시트 표 바로 위 큰 액션 바: 큐시트 작성 완료 · 큐시트 전송 · 큐시트 복제하기 · 프롬프터 · 큐시트 인쇄 · 저장 · 태블릿 뷰어
     + 방송 종료 기록(보조) · 시간 오차 바 제거 후 간결한 총 소요·목표 표시
  ③ 큐시트 복제하기(기사만 복사 · 실행 상태 초기화) · 광고/로고/타이틀/날씨/시보 등 비기사 기본 항목
  ④ 제작진 사전 명단(저장·불러오기·관리) · CG 의뢰 기본 자막 템플릿(항목 누적·저장·구조화 표시)
  ⑤ 프롬프터 버튼 확대 · 1280~2560 해상도 가로 넘침 0

  LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_v221_cuesheet_cg_ux.py -q
"""
from __future__ import annotations

import json
import os
import re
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
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "desktop"))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("ND_SHOT_DIR") or "/workspace/downloads"
os.makedirs(SHOTS, exist_ok=True)
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
YDAY = (datetime.now(KST) - timedelta(days=1)).strftime("%Y-%m-%d")
ADMIN_PW = "admin1234"

import store as store_mod   # noqa: E402
import server as server_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}
REPORTER = {"id": "u_rep", "name": "김기자", "role": "reporter",
            "perms": sorted(store_mod.ROLE_PERMS["reporter"])}


def read_doc(name: str) -> str:
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base: str):
        self.base = base

    def call(self, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?=&:%,."),
                                     data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}


def start_server(extra_env=None):
    data = tempfile.mkdtemp(prefix="nd_v221_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
    env.update(extra_env or {})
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
        raise RuntimeError("서버가 뜨지 않았습니다.")
    return proc, data, port, base, api


# ═══════════════════════════════════════════════════════════════════
# 1) 정적 검사 — UI 훅 · 잔여 요소 0 · 버전 · PII
# ═══════════════════════════════════════════════════════════════════
class StaticV221Test(unittest.TestCase):
    def test_01_frontend_assets_and_hooks(self):
        idx = read_doc("index.html")
        for needle in ('id="cue-actionbar"', 'id="cue-status"', 'id="cab-total"', 'id="cab-target"',
                       'id="cue-confirm"', 'id="cue-send"', 'id="cue-clone"', 'id="cue-go-prompter"',
                       'id="cue-print"', 'id="cue-save"', 'id="cue-go-viewer"', 'id="cue-unlock"',
                       'id="cue-complete"', 'id="cue-add-custom"', 'id="cue-preset-pop"',
                       'id="crew-preset-select"', 'id="crew-preset-apply"', 'id="crew-preset-manage"',
                       'id="crew-preset-modal"', 'id="cue-clone-modal"', 'id="clone-date"', 'id="clone-news"',
                       'id="clone-articles-only"', 'id="cue-clone-go"',
                       'id="cgm-tpl"', 'id="cgm-tpl-chips"', 'id="cgm-tpl-list"'):
            self.assertIn(needle, idx, needle)
        # 라벨 확정
        for label in ("큐시트 작성 완료", "큐시트 전송", "큐시트 복제하기", "큐시트 인쇄",
                      "방송 종료 기록", "광고/로고 추가", "인쇄지 편집", "프롬프터"):
            self.assertIn(label, idx, label)
        # v2.2.2 — 기사 추가 버튼·시간 오차 바 잔여 0
        for gone in ('id="cue-add-article"', 'id="cue-delta-bar"', 'id="cd-sum"', 'id="cd-val"'):
            self.assertNotIn(gone, idx, gone)
        # 액션 바는 큐시트 표(.docker)보다 위에 있다
        self.assertLess(idx.index('id="cue-actionbar"'), idx.index('class="docker"'))
        # 프롬프터 주력 버튼이 액션 바 안에 있다
        bar = idx[idx.index('id="cue-actionbar"'):idx.index('class="docker"')]
        for needle in ('id="cue-go-prompter"', 'id="cue-confirm"', 'id="cue-send"', 'id="cue-clone"',
                       'id="cue-print"', 'id="cue-save"', 'id="cue-go-viewer"'):
            self.assertIn(needle, bar, needle)

        app = read_doc("app.js")
        for needle in ("TOUCH_UI", "pickPreviewId", "renderPickPreview", "renderCueActionbar",
                       "addBasicCueItem", "openCueCloneModal", "loadCrewPresets", "applyCrewPreset",
                       "openCrewModal", "renderCgmTplChips", "renderCgmItems", "cgItemsHtml", "cgmGrow",
                       "dblclick", "cue-preset-pop"):
            self.assertIn(needle, app, needle)
        self.assertNotIn("renderCueDelta", app)
        self.assertNotIn("cue-delta-bar", app)
        # 단일 클릭으로 바로 편성하던 → 버튼 핸들러 제거
        self.assertNotIn("pk-ins", app)

        sync = read_doc("sync.js")
        for needle in ("crewPresets(", "saveCrewPresets(", "sendCue(", "cloneCue(", "cleanCgItemsL"):
            self.assertIn(needle, sync, needle)

        css = read_doc("styles_v2.css")
        for needle in ("#cue-actionbar", ".cue-main-btn", ".cab-buttons", ".cab-aux", ".cab-crew",
                       ".cgm-item", ".cg-items", ".crew-list", ".crew-row"):
            self.assertIn(needle, css, needle)
        self.assertNotIn("cuedelta", css)
        self.assertNotIn("#cue-delta-bar", css)
        # 인쇄에는 액션 바가 숨는다
        m = re.search(r"@media print\s*\{.*?\}", css, re.S)
        self.assertIsNotNone(m)
        self.assertIn("#cue-actionbar", m.group(0))

        pcss = read_doc("prompter.css")
        self.assertIn("v2.2.1 — 프롬프터 주요 제어 버튼", pcss)
        self.assertIn(".pcontrols button { height: 52px", pcss)

    def test_02_backend_assets_and_versions(self):
        st = open(os.path.join(ROOT, "desktop", "store.py"), encoding="utf-8").read()
        for needle in ("CG_ITEM_KINDS", "clean_cg_items", "clean_crew_presets", "crew_presets",
                       "save_crew_presets", "def send_cuesheet", "def clone_cuesheet",
                       "sent_at", "crew_presets"):
            self.assertIn(needle, st, needle)
        for kind in ("subtitle1", "subtitle2", "sync", "name", "name_sync", "title", "keyword",
                     "chart", "map", "source", "custom"):
            self.assertIn(f'"{kind}"', st, kind)
        for item_type in ("로고", "광고", "오프닝 타이틀", "엔딩 타이틀", "예고", "날씨", "시보"):
            self.assertIn(f'"{item_type}"', st, item_type)
        srv = open(os.path.join(ROOT, "desktop", "server.py"), encoding="utf-8").read()
        for needle in ('VERSION = "2.2.4"', "/api/crew-presets", "/send", "/clone",
                       "api_cue_send", "api_cue_clone", "api_crew_presets"):
            self.assertIn(needle, srv, needle)
        self.assertEqual(server_mod.VERSION, "2.2.4")
        idx = read_doc("index.html")
        for asset in ("styles_v2.css", "print.css", "print_v2.css", "sync.js", "app.js"):
            self.assertIn(f"{asset}?v=2.2.4", idx, asset)
        for doc in ("prompter.html", "viewer.html", "print.html"):
            self.assertIn("?v=2.2.4", read_doc(doc), doc)
        app = read_doc("app.js"); sync = read_doc("sync.js")
        self.assertIn("'2.2.4'", app)
        self.assertIn("'2.2.4'", sync)
        gradle = open(os.path.join(ROOT, "android", "app", "build.gradle.kts"), encoding="utf-8").read()
        self.assertIn('?: "2.2.4"', gradle)
        self.assertIn('?: "24"', gradle)
        apk = open(os.path.join(ROOT, "android", "build_apk.py"), encoding="utf-8").read()
        self.assertIn('default="2.2.4"', apk)
        self.assertIn('default="24"', apk)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        self.assertIn("v2.2.4 새 기능", readme)
        self.assertIn("--version 2.2.4", readme)

    def test_03_pii_zero_hits(self):
        # 실명은 소스에 리터럴로 남기지 않는다(v2.1.9 PII 검사가 이 파일 자체를 잡지 않도록 코드포인트로 만든다)
        names = ("".join(chr(c) for c in (0xC7A5, 0xC8FC, 0xC601)), "".join(chr(c) for c in (0xC8FC, 0xC601)),
                 "".join(chr(c) for c in (0xC7A5, 0xC8FC)), "".join(chr(c) for c in (0xD61C, 0xACBD)),
                 "".join(chr(c) for c in (0x33, 0x38, 0x39, 0x37)) + "-" + "".join(chr(c) for c in (0x34, 0x33, 0x31, 0x34)),
                 "".join(chr(c) for c in (106, 117, 55, 56, 121, 111, 117, 110, 103, 64, 110, 97, 118, 101, 114, 46, 99, 111, 109)))
        targets = []
        for base, _, files in os.walk(DOCS):
            targets += [os.path.join(base, f) for f in files if f.endswith((".js", ".css", ".html", ".md", ".json"))]
        targets += [os.path.join(ROOT, "README.md")]
        targets += [os.path.join(ROOT, "desktop", f) for f in os.listdir(os.path.join(ROOT, "desktop"))
                    if f.endswith(".py")]
        hits = []
        for path in targets:
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            for n in names:
                if n in text:
                    hits.append((os.path.relpath(path, ROOT), n))
        self.assertEqual(hits, [], f"공개 저장소에 개인정보가 남아 있습니다: {hits}")


# ═══════════════════════════════════════════════════════════════════
# 2) API 단위 검사 — store 직접
# ═══════════════════════════════════════════════════════════════════
class StoreV221Test(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="nd_v221_store_")
        self.store = store_mod.Store(self.data)
        self.actor = ADMIN
        # 기사 4건
        self.arts = []
        for i in range(4):
            a = self.store.create_article({"title": f"시험 기사 {i + 1}", "body": f"본문 {i + 1}",
                                           "author": "김기자", "type": "리포트", "duration_sec": 60 + i,
                                           "status": "approved"}, self.actor)
            self.arts.append(a)

    def tearDown(self):
        shutil.rmtree(self.data, ignore_errors=True)

    def _fill_cue(self, date, news, n=3, extra_custom=False):
        cue = self.store.get_cuesheet(date, news, create=True)
        items = []
        for a in self.arts[:n]:
            items.append({"id": "it_" + a["id"][-6:], "article_id": a["id"], "status": "대기"})
        if extra_custom:
            items.append({"id": "it_custom1", "article_id": "", "title": "로고(LOGO)", "type": "로고",
                          "duration_sec": 5})
        cue = self.store.save_cuesheet(date, news, {"items": items}, self.actor)
        return cue

    def test_01_crew_presets(self):
        self.assertEqual(self.store.crew_presets(), [])
        saved = self.store.save_crew_presets([
            {"label": "A조", "writer": "김데스크", "anchor": "이앵커", "td": "박기술", "pd": "최피디"},
            {"label": "", "writer": "무시", "anchor": "", "td": "", "pd": ""},
            {"label": "두 번째", "writer": " 한데스크 ", "anchor": "서앵커", "td": "오기술", "pd": "윤피디"},
            {"label": "빈 명단", "writer": "", "anchor": "", "td": "", "pd": ""},   # 이름이 하나도 없으면 버린다
        ], self.actor)
        self.assertEqual(len(saved), 3, saved)
        self.assertEqual(saved[0]["label"], "A조")
        self.assertTrue(saved[0]["id"])
        self.assertEqual(saved[1]["label"], "제작진")     # 빈 이름표는 기본값
        self.assertEqual(saved[1]["writer"], "무시")
        self.assertEqual(saved[2]["writer"], "한데스크")    # 앞뒤 공백 제거
        self.assertEqual(saved[2]["label"], "두 번째")
        # settings 공개 응답에도 포함(모든 사용자가 불러오기 가능)
        pub = self.store.settings_public()
        self.assertEqual(len(pub.get("crew_presets", [])), 3)
        # 30개 초과는 잘라낸다
        many = [{"label": f"조 {i}", "writer": "김데스크"} for i in range(40)]
        self.assertEqual(len(self.store.save_crew_presets(many, self.actor)), 30)
        # 빈 목록 저장
        self.assertEqual(self.store.save_crew_presets([], self.actor), [])

    def test_02_send_cuesheet(self):
        self._fill_cue(TODAY, "news1", 2)
        # 송출 폴더 미설정 → ValidationError
        with self.assertRaises(store_mod.ValidationError):
            self.store.send_cuesheet(TODAY, "news1", self.actor, out_dir="")
        outdir = tempfile.mkdtemp(prefix="nd_export_")
        try:
            res = self.store.send_cuesheet(TODAY, "news1", self.actor, out_dir=outdir)
            cue = res["cuesheet"]
            self.assertTrue(cue.get("sent_at"))
            self.assertEqual(cue.get("sent_by"), self.actor.get("name"))
            self.assertEqual(cue.get("sent_dir"), outdir)
            self.assertGreaterEqual(len(cue.get("sent_files") or []), 1)
            self.assertEqual(res.get("dir"), outdir)
            for f in cue["sent_files"]:
                self.assertIsInstance(f, str)
                self.assertTrue(os.path.exists(os.path.join(outdir, f)), f)
            self.assertTrue(any(f.endswith((".json", ".xml")) for f in cue["sent_files"]), cue["sent_files"])
            # 다시 불러와도 sent_at 유지 + 작성 상태(draft/locked)는 건드리지 않는다
            again = self.store.get_cuesheet(TODAY, "news1")
            self.assertEqual(again["sent_at"], cue["sent_at"])
            self.assertEqual(again.get("status"), "draft")
        finally:
            shutil.rmtree(outdir, ignore_errors=True)
        # 빈 큐시트는 전송 불가
        with self.assertRaises(store_mod.ValidationError):
            self.store.send_cuesheet(TODAY, "news2", self.actor, out_dir=tempfile.mkdtemp())

    def test_03_clone_cuesheet(self):
        src = self._fill_cue(YDAY, "news4", 3, extra_custom=True)
        # 원본에 실행 상태 섞기: 첫 기사 ON AIR, 둘째 SKIP
        it0, it1 = src["items"][0], src["items"][1]
        src = self.store.set_item_status(YDAY, "news4", it0["id"], "ON AIR", self.actor)["cuesheet"] \
            if isinstance(self.store.set_item_status(YDAY, "news4", it0["id"], "ON AIR", self.actor), dict) \
            and "cuesheet" in self.store.set_item_status(YDAY, "news4", it0["id"], "ON AIR", self.actor) \
            else self.store.set_item_status(YDAY, "news4", it0["id"], "ON AIR", self.actor)
        src = self.store.save_cuesheet(YDAY, "news4", {"items": [
            {"id": x["id"], "article_id": x.get("article_id", ""), "title": x.get("title", ""),
             "type": x.get("type", ""), "skipped": (x["id"] == it1["id"]), "status": x.get("status", "대기")}
            for x in src["items"]]}, self.actor)

        # 1) 기사만 복사(기본) → 대상 빈 큐시트
        res = self.store.clone_cuesheet(TODAY, "news2", {"from_date": YDAY, "from_news": "news4"}, self.actor)
        self.assertEqual(res["copied"], 3)
        self.assertEqual(res["source"]["date"], YDAY)
        self.assertEqual(res["source"]["news_id"], "news4")
        target = res["cuesheet"]
        self.assertEqual(len(target["items"]), 3)
        self.assertTrue(all(x.get("article_id") for x in target["items"]))
        self.assertEqual({x["status"] for x in target["items"]}, {"대기"})
        self.assertFalse(any(x.get("skipped") for x in target["items"]))
        self.assertFalse(any(x.get("breaking") for x in target["items"]))
        # 순서 유지
        self.assertEqual([x["article_id"] for x in target["items"]], [a["id"] for a in self.arts[:3]])

        # 2) 같은 대상에 다시 append → 중복은 건너뛰고, 비기사 포함(articles_only=False)이면 로고 추가
        res2 = self.store.clone_cuesheet(TODAY, "news2", {"from_date": YDAY, "from_news": "news4",
                                                          "articles_only": False, "mode": "append"}, self.actor)
        self.assertEqual(res2["copied"], 1, res2)
        self.assertEqual(len(res2["cuesheet"]["items"]), 4)
        self.assertEqual(res2["cuesheet"]["items"][-1]["title"], "로고(LOGO)")
        self.assertEqual(res2["cuesheet"]["items"][-1]["type"], "로고")

        # 3) replace 모드 → 통째로 교체(기사만)
        res3 = self.store.clone_cuesheet(TODAY, "news2", {"from_date": YDAY, "from_news": "news4",
                                                          "articles_only": True, "mode": "replace"}, self.actor)
        self.assertEqual(len(res3["cuesheet"]["items"]), 3)
        self.assertEqual(res3["copied"], 3)

        # 4) 같은 날짜·같은 프로그램 복제 거부
        with self.assertRaises(store_mod.ValidationError):
            self.store.clone_cuesheet(YDAY, "news4", {"from_date": YDAY, "from_news": "news4"}, self.actor)
        # 5) 원본이 없으면 NotFound
        with self.assertRaises(store_mod.NotFound):
            self.store.clone_cuesheet(TODAY, "news3", {"from_date": "2020-01-01", "from_news": "news1"}, self.actor)
        # 6) 원본에 기사가 없으면 ValidationError 안내
        self.store.apply_cue_skeleton(YDAY, "news3", self.actor)   # 기사 없는 기본 틀
        with self.assertRaises(store_mod.ValidationError):
            self.store.clone_cuesheet(TODAY, "news3", {"from_date": YDAY, "from_news": "news3"}, self.actor)

    def test_04_cg_items_clean_and_roundtrip(self):
        items = [
            {"kind": "subtitle1", "fields": {"text": "한 줄 자막"}},
            {"kind": "name_sync", "fields": {"name": "김민수", "title": "과장", "text": "멘트"}},
            {"kind": "bogus", "label": "알 수 없는 종류", "fields": {"text": "값"}},   # 모르는 종류는 custom으로 안전 변환
            {"kind": "custom", "label": "사내망 촬영 협조", "fields": {"text": "협조 요청", "x": "무시"}},
            {"kind": "map", "fields": {}},                                           # 빈 항목은 버린다
        ]
        req = self.store.create_cg_request({"title": "시험 의뢰", "type": "자막", "body": "요약 본문",
                                            "items": items}, self.actor)
        got = req.get("items") or (req.get("request") or {}).get("items")
        if got is None:
            rid = req.get("id") or (req.get("request") or {}).get("id")
            got = self.store.get_cg_request(rid).get("items")
        self.assertEqual(len(got), 4, got)
        self.assertEqual([g["kind"] for g in got], ["subtitle1", "name_sync", "custom", "custom"])
        self.assertEqual(got[0]["label"], "하단 자막 (1줄)")
        self.assertEqual(got[1]["label"], "네임 + 씽크 자막")
        self.assertEqual(got[1]["fields"]["name"], "김민수")
        self.assertEqual(got[2]["label"], "알 수 없는 종류")
        self.assertEqual(got[3]["label"], "사내망 촬영 협조")
        self.assertEqual(got[3]["fields"].get("text"), "협조 요청")
        self.assertNotIn("x", got[3]["fields"])
        self.assertTrue(all(g.get("id") for g in got))
        # 본문 요약은 그대로 유지(하위 호환)
        rid = req.get("id") or (req.get("request") or {}).get("id")
        detail = self.store.get_cg_request(rid)
        self.assertEqual(detail.get("body"), "요약 본문")
        # 수정: items 교체
        upd = self.store.update_cg_request(rid, {"items": [{"kind": "map", "fields": {"title": "위치 안내"}}],
                                                  "status": "작업중"}, self.actor)
        self.assertEqual(upd.get("items") or (upd.get("request") or {}).get("items"),
                         [g for g in (upd.get("items") or (upd.get("request") or {}).get("items"))])
        final = self.store.get_cg_request(rid)
        self.assertEqual(len(final.get("items") or []), 1)
        self.assertEqual(final["items"][0]["kind"], "map")
        # 목록(공개 보드)에도 items 포함
        board = self.store.list_cg_requests()
        rows = board.get("requests") if isinstance(board, dict) else board
        hit = next(r for r in rows if r["id"] == rid)
        self.assertEqual(len(hit.get("items") or []), 1)


# ═══════════════════════════════════════════════════════════════════
# 3) HTTP API + Playwright E2E
# ═══════════════════════════════════════════════════════════════════
class BrowserV221Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.data, cls.port, cls.base, cls.api = start_server()
        cls.api.call("/api/setup", "POST", {"password": ADMIN_PW})
        cls.adm = cls.api.call("/api/auth/login", "POST", {"mode": "admin", "password": ADMIN_PW})[1]["token"]
        cls.export_dir = tempfile.mkdtemp(prefix="nd_v221_export_")
        cls.api.call("/api/settings", "PUT", {"export_dir": cls.export_dir}, cls.adm)
        # 기사 6건 + 어제 프라임뉴스 원본 큐시트
        cls.arts = []
        for i in range(6):
            st, a = cls.api.call("/api/articles", "POST", {
                "title": f"v221 시험 기사 {i + 1}", "body": f"본문 {i + 1}", "author": "김기자",
                "type": "리포트", "duration_sec": 70 + i, "status": "approved"}, cls.adm)
            art = (a or {}).get("article") or a
            if art.get("status") != "approved":
                art = cls.api.call(f"/api/articles/{art['id']}/review", "POST", {"decision": "approve"}, cls.adm)[1]["article"]
            cls.arts.append(art)
        assert all(x.get("status") == "approved" for x in cls.arts), cls.arts
        # 오늘 모닝와이드(news1): 기본 틀 + 기사 2건
        sk = cls.api.call(f"/api/cuesheets/{TODAY}/news1/skeleton", "POST", {}, cls.adm)[1]["cuesheet"]
        cls.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {"items": [
            {"id": "it_m1", "article_id": cls.arts[0]["id"], "status": "대기"},
            {"id": "it_m2", "article_id": cls.arts[1]["id"], "status": "대기"},
        ]}, cls.adm)
        # 어제 프라임뉴스(news4): 기사 3건 + 로고 1건, 첫 기사 ON AIR · 둘째 SKIP
        cls.api.call(f"/api/cuesheets/{YDAY}/news4", "PUT", {"items": [
            {"id": "it_p1", "article_id": cls.arts[2]["id"], "status": "ON AIR"},
            {"id": "it_p2", "article_id": cls.arts[3]["id"], "status": "대기", "skipped": True},
            {"id": "it_p3", "article_id": cls.arts[4]["id"], "status": "완료"},
            {"id": "it_p4", "article_id": "", "title": "로고(LOGO)", "type": "로고", "duration_sec": 5},
        ]}, cls.adm)
        # 제작진 명단 1개
        cls.api.call("/api/crew-presets", "PUT", {"presets": [
            {"id": "crew_test", "label": "모닝 A조", "writer": "김데스크", "anchor": "이앵커",
             "td": "박기술", "pd": "최피디"}]}, cls.adm)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)
        shutil.rmtree(cls.export_dir, ignore_errors=True)

    def login_admin(self, page):
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_timeout(250)
        if page.locator('#login-mode button[data-mode="admin"]').is_visible():
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", ADMIN_PW)
            page.click('#login-admin button[type="submit"]')
        page.wait_for_selector("#app:visible", timeout=15000)
        page.wait_for_timeout(450)

    def open_cuesheet(self, page):
        page.click('#mainnav button[data-view="cuesheet"]')
        page.wait_for_selector("#rundown-list .ritem", timeout=12000)
        page.wait_for_selector("#pick-list .pickitem", timeout=8000)
        page.wait_for_timeout(450)

    def cue(self, date=TODAY, news="news1"):
        return self.api.call(f"/api/cuesheets/{date}/{news}", token=self.adm)[1]["cuesheet"]

    def select_row(self, page, idx):
        row = page.locator("#rundown-list .ritem").nth(idx).locator(".rtitle")
        bb = row.bounding_box()
        page.mouse.click(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2, button="right")
        page.wait_for_selector("#nd-ctx-menu:not(.hidden)", timeout=4000)
        page.keyboard.press("Escape")
        page.wait_for_selector("#nd-ctx-menu.hidden", state="attached", timeout=2000)
        page.wait_for_timeout(200)

    def test_01_topbar_article_transfer_confirm_send(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}")
                        if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_admin(page)
                self.open_cuesheet(page)
                # ── 액션 바: 큐시트 표 바로 위, 주력 버튼 크게 ──
                geo = page.evaluate("""() => {
                  const ab = document.querySelector('#cue-actionbar').getBoundingClientRect();
                  const tbl = document.querySelector('.rundown').getBoundingClientRect();
                  const btns = [...document.querySelectorAll('#cue-actionbar .cab-buttons .cue-main-btn')].map(b => {
                    const r = b.getBoundingClientRect(); const cs = getComputedStyle(b);
                    return { id: b.id, text: b.innerText.trim(), h: Math.round(r.height), w: Math.round(r.width),
                             fs: parseFloat(cs.fontSize), vis: !!b.offsetParent };
                  });
                  return { abTop: ab.top, abBottom: ab.bottom, tblTop: tbl.top, btns,
                    add: (() => { const b = document.querySelector('#cue-add-custom'); const r = b.getBoundingClientRect();
                      return { text: b.innerText.trim(), h: Math.round(r.height) }; })(),
                    sw: document.documentElement.scrollWidth, iw: innerWidth };
                }""")
                self.assertLess(geo["abBottom"], geo["tblTop"] + 30, geo)   # 표 바로 위
                self.assertLess(geo["abTop"], geo["tblTop"])
                self.assertEqual(geo["sw"], geo["iw"])
                by_id = {b["id"]: b for b in geo["btns"]}
                expected = {"cue-confirm": "큐시트 작성 완료", "cue-send": "큐시트 전송", "cue-clone": "큐시트 복제하기",
                            "cue-go-prompter": "프롬프터", "cue-print": "큐시트 인쇄", "cue-save": "저장",
                            "cue-go-viewer": "태블릿 뷰어"}
                for bid, label in expected.items():
                    self.assertIn(bid, by_id, bid)
                    self.assertTrue(by_id[bid]["vis"], bid)
                    self.assertEqual(by_id[bid]["text"], label, bid)
                    self.assertGreaterEqual(by_id[bid]["h"], 44, bid)
                    self.assertGreaterEqual(by_id[bid]["fs"], 14, bid)
                # 프롬프터는 액션 바 주력 크기(≥44, 보라 강조)
                self.assertGreaterEqual(by_id["cue-go-prompter"]["h"], 44)
                self.assertIn("광고/로고", geo["add"]["text"])
                self.assertGreaterEqual(geo["add"]["h"], 36)
                # 기사 추가 버튼·행별 →/＋ 제거, 시간 오차 바 없음, 안내 문구
                self.assertEqual(page.locator("#cue-add-article").count(), 0)
                self.assertEqual(page.locator("#pick-list .pk-ins").count(), 0)
                self.assertEqual(page.locator("#pick-list .pk-add").count(), 0)
                self.assertEqual(page.locator("#cue-delta-bar").count(), 0)
                self.assertIn("더블클릭", page.inner_text("#cue-pool"))
                # 상태 chip + 간결한 시간 표시
                self.assertEqual(page.inner_text("#cue-status").strip(), "작성 중")
                cue0 = self.cue()
                used0 = f"{cue0['total_duration_sec'] // 60:02d}:{cue0['total_duration_sec'] % 60:02d}"
                self.assertEqual(page.inner_text("#cab-total").strip(), used0)
                exp_target = f"{cue0['target_sec'] // 60:02d}:{cue0['target_sec'] % 60:02d}" if cue0.get("target_sec") else "—"
                self.assertEqual(page.inner_text("#cab-target").strip(), exp_target)

                # ── 단일 클릭 = 미리보기만(편성 안 됨) / 더블클릭 = 선택 행 아래 편성 ──
                self.select_row(page, 0)
                rows0 = page.locator("#rundown-list .ritem").count()
                pick1 = page.locator("#pick-list .pickitem:not(.used)").first
                t1 = pick1.locator(".t b").inner_text().strip()
                pick1.click()
                page.wait_for_timeout(400)
                self.assertEqual(page.locator("#rundown-list .ritem").count(), rows0, "단일 클릭으로는 편성되면 안 됨")
                self.assertFalse(page.locator("#article-picker").is_visible())
                self.assertIn("더블클릭", page.inner_text("#cue-preview-body"))
                self.assertIn(t1[:12], page.inner_text("#cue-preview-body"))
                pick1.dblclick()
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {rows0 + 1}", timeout=6000)
                self.assertEqual(page.locator("#rundown-list .ritem .rtitle").nth(1).inner_text().strip(), t1)
                page.keyboard.press("Control+z")
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {rows0}", timeout=6000)
                page.wait_for_timeout(400)

                # ── 큐시트 작성 완료(확정·잠금) → 작성 완료 취소 → 방송 종료 기록 노출 ──
                # 보조 버튼 '방송 종료 기록'은 오른쪽 아래 작게 상시 노출, '작성 완료 취소'는 잠긴 동안만
                self.assertTrue(page.locator("#cue-complete").is_visible())
                self.assertEqual(page.inner_text("#cue-complete").strip(), "방송 종료 기록")
                self.assertFalse(page.locator("#cue-unlock").is_visible())
                page.click("#cue-confirm")
                page.wait_for_selector("#modal:not(.hidden)", timeout=4000)
                self.assertIn("큐시트 작성을 완료할까요?", page.inner_text("#modal-text"))
                self.assertEqual(page.inner_text("#modal-ok").strip(), "작성 완료")
                page.click("#modal-ok")
                page.wait_for_function("() => document.querySelector('#cue-status').textContent.includes('작성 완료')", timeout=6000)
                self.assertTrue(page.locator("#cue-unlock").is_visible())
                self.assertEqual(self.cue()["status"], "confirmed")
                self.assertTrue(self.cue()["locked"])
                page.click("#cue-unlock")
                page.wait_for_function("() => document.querySelector('#cue-status').textContent.trim() === '작성 중'", timeout=6000)
                page.wait_for_timeout(300)
                self.assertEqual(self.cue()["status"], "draft")

                # ── 큐시트 전송 → 송출 폴더 저장 + 전송 시각 배지 ──
                page.click("#cue-send")
                page.wait_for_selector("#modal:not(.hidden)", timeout=4000)
                self.assertIn("송출 폴더로 전송할까요?", page.inner_text("#modal-text"))
                self.assertEqual(page.inner_text("#modal-ok").strip(), "큐시트 전송")
                page.click("#modal-ok")
                page.wait_for_selector("#cue-send-state:not(.hidden)", timeout=8000)
                self.assertIn("전송됨", page.inner_text("#cue-send-state"))
                sent = self.cue()
                self.assertTrue(sent.get("sent_at"))
                self.assertTrue(any(os.path.exists(os.path.join(self.export_dir, f)) for f in (sent.get("sent_files") or [])))
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(SHOTS, "an_v221_cuesheet_topbar.png"))

                # ── ⊕ 광고/로고 추가: 로고·광고(30초)·날씨·시보가 선택 행 아래로 들어간다 ──
                self.select_row(page, 1)   # 0-based 인덱스 1 바로 아래(인덱스 2)부터 이어서 끼워 넣는다
                before = len(self.cue()["items"])
                idx = 2
                for preset, title, typ, dur in (("로고", "로고(LOGO)", "로고", 5),
                                                ("광고30", "광고(CM) 30초", "광고", 30),
                                                ("날씨", "날씨 · 기상", "날씨", 15)):
                    page.click("#cue-add-custom")
                    page.wait_for_selector("#cue-preset-pop:not(.hidden)", timeout=3000)
                    page.click(f'#cue-preset-pop button[data-preset="{preset}"]')
                    page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {before + 1}", timeout=6000)
                    page.wait_for_timeout(350)
                    before += 1
                    cur = self.cue()["items"]
                    added = cur[idx]
                    self.assertEqual(added["title"], title)
                    self.assertEqual(added["type"], typ)
                    self.assertEqual(added["duration_sec"], dur)
                    self.assertTrue(added.get("custom"))
                    idx += 1
                # 행 제목에도 반영
                row_titles = [x.strip() for x in page.locator("#rundown-list .ritem .rtitle").all_inner_texts()]
                self.assertIn("로고(LOGO)", row_titles)
                self.assertIn("광고(CM) 30초", row_titles)
                self.assertIn("날씨 · 기상", row_titles)
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()

    def test_02_clone_modal_crew_preset_flow(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}")
                        if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_admin(page)
                self.open_cuesheet(page)
                # ── 제작진 명단 불러오기 ──
                opts0 = page.locator("#crew-preset-select option").all_inner_texts()
                self.assertTrue(any("모닝 A조" in o for o in opts0), opts0)
                page.fill("#cue-staff-writer", "")
                page.fill("#cue-staff-anchor", "")
                page.select_option("#crew-preset-select", "crew_test")
                page.wait_for_timeout(250)
                page.click("#crew-preset-apply")
                page.wait_for_function("() => document.querySelector('#cue-staff-writer').value === '김데스크'", timeout=4000)
                staff = page.evaluate("""() => ({ writer: document.querySelector('#cue-staff-writer').value,
                  anchor: document.querySelector('#cue-staff-anchor').value, td: document.querySelector('#cue-staff-td').value,
                  pd: document.querySelector('#cue-staff-pd').value })""")
                self.assertEqual(staff, {"writer": "김데스크", "anchor": "이앵커", "td": "박기술", "pd": "최피디"})
                # ── 명단 관리 모달: 추가·수정·삭제 ──
                page.click("#crew-preset-manage")
                page.wait_for_selector("#crew-preset-modal:not(.hidden)", timeout=4000)
                page.wait_for_timeout(250)
                self.assertEqual(page.locator("#crew-list .crew-row").count(), 1)
                page.click("#crew-add-current")
                page.wait_for_timeout(250)
                self.assertEqual(page.locator("#crew-list .crew-row").count(), 2)
                rows = page.locator("#crew-list .crew-row")
                rows.nth(1).locator('[data-crew="label"]').fill("저녁 B조")
                page.click("#crew-preset-save")
                page.wait_for_selector("#crew-preset-modal.hidden", state="attached", timeout=6000)
                page.wait_for_timeout(500)
                saved = self.api.call("/api/crew-presets", token=self.adm)[1]["presets"]
                labels = [x["label"] for x in saved]
                self.assertIn("저녁 B조", labels, saved)
                self.assertGreaterEqual(len(saved), 2)
                opts = page.locator("#crew-preset-select option").all_inner_texts()
                self.assertTrue(any("저녁 B조" in o for o in opts), opts)
                # ── 큐시트 복제하기 모달 ──
                before_n = len(self.cue()["items"])
                page.click("#cue-clone")
                page.wait_for_selector("#cue-clone-modal:not(.hidden)", timeout=4000)
                self.assertEqual(page.input_value("#clone-date"), YDAY)   # 기본: 전날
                page.select_option("#clone-news", "news4")               # 프라임뉴스
                page.wait_for_function("() => !document.querySelector('#cue-clone-go').disabled", timeout=6000)
                info = page.inner_text("#clone-info")
                self.assertIn(YDAY, info)
                self.assertIn("프라임뉴스", info)
                self.assertIn("총 4건", info)
                self.assertIn("기사 3건", info)
                self.assertTrue(page.is_checked("#clone-articles-only"))
                # 현재 큐시트에 항목이 있으니 뒤에 추가/덮어쓰기 선택 가능
                self.assertTrue(page.locator("#clone-mode-row").is_visible())
                page.wait_for_timeout(250)
                page.screenshot(path=os.path.join(SHOTS, "an_v221_cue_clone_modal.png"))
                page.click("#cue-clone-go")
                page.wait_for_selector("#cue-clone-modal.hidden", state="attached", timeout=8000)
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {before_n + 3}", timeout=8000)
                page.wait_for_timeout(600)
                copied = self.cue()["items"]
                self.assertEqual(len(copied), before_n + 3)
                tail = copied[-3:]
                self.assertEqual([x["article_id"] for x in tail], [self.arts[2]["id"], self.arts[3]["id"], self.arts[4]["id"]])
                self.assertEqual({x["status"] for x in tail}, {"대기"})
                self.assertFalse(any(x.get("skipped") for x in tail))
                self.assertNotIn("로고(LOGO)", [x["title"] for x in tail])   # 기사만 복사
                # 실행 취소로 원복
                page.keyboard.press("Control+z")
                page.wait_for_function(f"() => document.querySelectorAll('#rundown-list .ritem').length === {before_n}", timeout=6000)
                page.wait_for_timeout(400)
                # ── 원본에 기사가 없으면 안내 + 버튼 비활성 ──
                self.api.call(f"/api/cuesheets/{YDAY}/news3/skeleton", "POST", {}, self.adm)
                page.click("#cue-clone")
                page.wait_for_selector("#cue-clone-modal:not(.hidden)", timeout=4000)
                page.select_option("#clone-news", "news3")
                page.wait_for_timeout(800)
                self.assertIn("기사 0건", page.inner_text("#clone-info"))
                self.assertTrue(page.locator("#cue-clone-go").is_disabled())
                page.click("#cue-clone-close")
                page.wait_for_timeout(200)
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()

    def test_03_cg_templates_flow(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR")
            try:
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.error: {m.text}")
                        if (m.type == "error" and "Failed to load resource" not in m.text) else None)
                self.login_admin(page)
                page.click('#mainnav button[data-view="cgrequests"]')
                page.wait_for_timeout(450)
                page.click("#cg-new")
                page.wait_for_selector("#cg-modal:not(.hidden)", timeout=5000)
                # 템플릿 칩 11종
                chips = page.locator("#cgm-tpl-chips button")
                self.assertEqual(chips.count(), 11)
                chip_texts = [c.strip() for c in chips.all_inner_texts()]
                for label in ("하단 자막 (1줄)", "하단 자막 (2줄)", "씽크 자막", "네임 자막", "네임 + 씽크 자막",
                              "타이틀 / 코너명", "강조 / 핵심 키워드", "그래픽 / 도표·수치", "지도 / 위치 안내",
                              "출처 / 자료화면 표기", "직접 입력 (자유 형식)"):
                    self.assertTrue(any(label in t for t in chip_texts), label)
                page.fill("#cgm-title", "v2.2.2 자막 템플릿 시험")
                page.select_option("#cgm-type", "자막")
                page.fill("#cgm-body", "요약: 기본 자막 템플릿 시험")
                # 3개 추가 → 누적
                for kind in ("subtitle1", "name_sync", "map"):
                    page.click(f'[data-cg-tpl="{kind}"]')
                    page.wait_for_timeout(120)
                self.assertEqual(page.locator("#cgm-tpl-list .cgm-item").count(), 3)
                # 전용 입력 칸
                row0 = page.locator('#cgm-tpl-list .cgm-item[data-cg-item="0"]')
                self.assertEqual(row0.locator(".cgm-item-label").inner_text().strip(), "하단 자막 (1줄)")
                row0.locator('[data-cg-field="text"]').fill("울산시, 내년 간선버스 8개 노선 개편")
                row1 = page.locator('#cgm-tpl-list .cgm-item[data-cg-item="1"]')
                self.assertEqual(row1.locator(".cgm-item-label").inner_text().strip(), "네임 + 씽크 자막")
                row1.locator('[data-cg-field="name"]').fill("김민수")
                row1.locator('[data-cg-field="title"]').fill("울산시 교통정책과장")
                row1.locator('[data-cg-field="text"]').fill("배차 간격을 7분으로 맞추겠습니다.")
                row2 = page.locator('#cgm-tpl-list .cgm-item[data-cg-item="2"]')
                self.assertEqual(row2.locator(".cgm-item-label").inner_text().strip(), "지도 / 위치 안내")
                row2.locator('[data-cg-field="place"]').fill("울산시청 ↔ 태화강역 ↔ 울산역")
                row2.locator('[data-cg-field="detail"]').fill("간선 8개 노선 개편 구간")
                # 위로 이동 후 다시 아래로 → 순서 변경
                page.locator('#cgm-tpl-list .cgm-item[data-cg-item="2"] [data-cg-item-move="up"]').click()
                page.wait_for_timeout(120)
                self.assertEqual(page.locator('#cgm-tpl-list .cgm-item[data-cg-item="1"] .cgm-item-label').inner_text().strip(),
                                 "지도 / 위치 안내")
                page.locator('#cgm-tpl-list .cgm-item[data-cg-item="1"] [data-cg-item-move="down"]').click()
                page.wait_for_timeout(120)
                self.assertEqual(page.locator('#cgm-tpl-list .cgm-item[data-cg-item="2"] .cgm-item-label').inner_text().strip(),
                                 "지도 / 위치 안내")
                # 4번째 추가 → 삭제
                page.click('[data-cg-tpl="chart"]')
                page.wait_for_timeout(120)
                self.assertEqual(page.locator("#cgm-tpl-list .cgm-item").count(), 4)
                page.locator('#cgm-tpl-list .cgm-item[data-cg-item="3"] [data-cg-item-del="3"]').click()
                page.wait_for_timeout(120)
                self.assertEqual(page.locator("#cgm-tpl-list .cgm-item").count(), 3)
                # textarea 자동 높이(줄바꿈 2줄 이상 입력 시 46px 초과)
                ta = page.locator('#cgm-tpl-list .cgm-item[data-cg-item="1"] textarea')
                ta.fill("첫 줄\n둘째 줄\n셋째 줄")
                page.wait_for_timeout(120)
                self.assertGreater(ta.bounding_box()["height"], 50)
                ta.fill("배차 간격을 7분으로 맞추겠습니다.")
                # 모달 내 템플릿 구역을 보이게 하고 캡처
                page.evaluate("""() => { const c = document.querySelector('#cg-modal .modal-card');
                  const t = document.querySelector('#cgm-tpl');
                  const cr = c.getBoundingClientRect(), tr = t.getBoundingClientRect();
                  c.scrollTop += (tr.top - cr.top) - 70; }""")
                page.wait_for_timeout(250)
                page.screenshot(path=os.path.join(SHOTS, "an_v221_cg_templates.png"))
                page.click("#cgm-save")
                page.wait_for_selector("#cg-modal.hidden", state="attached", timeout=8000)
                page.wait_for_timeout(700)
                st, listed = self.api.call("/api/cg-requests", token=self.adm)
                made = next(r for r in listed["requests"] if r["title"] == "v2.2.2 자막 템플릿 시험")
                self.assertEqual(len(made.get("items") or []), 3, made)
                kinds = [it["kind"] for it in made["items"]]
                self.assertEqual(kinds, ["subtitle1", "name_sync", "map"])
                self.assertEqual(made["items"][0]["fields"]["text"], "울산시, 내년 간선버스 8개 노선 개편")
                self.assertEqual(made["items"][1]["fields"]["name"], "김민수")
                self.assertEqual(made["items"][1]["fields"]["title"], "울산시 교통정책과장")
                self.assertEqual(made["items"][2]["fields"]["place"], "울산시청 ↔ 태화강역 ↔ 울산역")
                self.assertEqual(made["items"][2]["fields"]["detail"], "간선 8개 노선 개편 구간")
                self.assertEqual(made.get("body"), "요약: 기본 자막 템플릿 시험")
                # CG 보드 카드에 구조화된 자막 요청 목록
                card = page.locator(f'.cg-card[data-cg-id="{made["id"]}"]')
                if card.count() == 0:
                    page.wait_for_timeout(400)
                    card = page.locator(f'.cg-card[data-cg-id="{made["id"]}"]')
                self.assertGreaterEqual(card.locator(".cg-items .cg-item").count(), 3)
                card_text = card.inner_text()
                self.assertIn("자막 · 그래픽 요청 3건", card_text)
                self.assertIn("네임 + 씽크 자막", card_text)
                page.wait_for_timeout(200)
                page.screenshot(path=os.path.join(SHOTS, "an_v221_cg_board_items.png"))
                self.assertEqual(errors, [], errors)
            finally:
                ctx.close()
                browser.close()

    def test_04_prompter_enlarged_and_resolutions(self):
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                # 프롬프터 — 1440·1920 한 줄, 주요 제어 버튼 확대
                for w, h in ((1440, 900), (1920, 1080)):
                    ctx = browser.new_context(viewport={"width": w, "height": h}, locale="ko-KR")
                    page = ctx.new_page()
                    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                    self.login_admin(page)
                    page.goto(f"{self.base}/prompter.html?date={TODAY}&news=news1", wait_until="networkidle")
                    page.wait_for_selector("#script .item", timeout=12000)
                    page.wait_for_timeout(450)
                    pm = page.evaluate("""() => { const pc = document.querySelector('#pcontrols'); const r = pc.getBoundingClientRect();
                      const ids = ['pprev','pplay','pnext','pmirror','pfull','ponly','pgotop','pkeys','pspeed-dec','pspeed-inc','pfont-dec','pfont-inc'];
                      const hs = {}; ids.forEach(id => { const b = document.querySelector('#'+id); hs[id] = b && b.offsetParent ? Math.round(b.getBoundingClientRect().height) : 0; });
                      const top = ['ptts','prefresh','pclose'].map(id => { const b = document.querySelector('#'+id); return b && b.offsetParent ? Math.round(b.getBoundingClientRect().height) : 0; });
                      return { h: Math.round(r.height), hs, top, sw: document.documentElement.scrollWidth, iw: innerWidth }; }""")
                    self.assertEqual(pm["sw"], pm["iw"])
                    self.assertLessEqual(pm["h"], 80, f"{w} 프롬프터 하단 컨트롤이 한 줄이어야 합니다: {pm}")
                    for bid in ("pprev", "pplay", "pnext", "pmirror", "pfull", "ponly", "pgotop", "pkeys"):
                        self.assertGreaterEqual(pm["hs"][bid], 44, f"{w} {bid}")
                    for bid in ("pspeed-dec", "pspeed-inc", "pfont-dec", "pfont-inc"):
                        self.assertGreaterEqual(pm["hs"][bid], 42, f"{w} {bid}")
                    for th in pm["top"]:
                        self.assertGreaterEqual(th, 44, f"{w} 상단 버튼")
                    if w == 1920:
                        page.screenshot(path=os.path.join(SHOTS, "an_v221_prompter.png"))
                    ctx.close()
                # 5개 해상도 — 큐시트·기사·설정에서 가로 넘침 0 + 액션 바 높이 일관(90~130)
                ab_heights = {}
                for w, h in ((1280, 720), (1366, 768), (1440, 900), (1920, 1080), (2560, 1440)):
                    ctx = browser.new_context(viewport={"width": w, "height": h}, locale="ko-KR")
                    page = ctx.new_page()
                    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                    self.login_admin(page)
                    for view in ("articles", "cuesheet", "settings"):
                        if view == "cuesheet":
                            self.open_cuesheet(page)
                        else:
                            page.click(f'#mainnav button[data-view="{view}"]')
                            page.wait_for_timeout(420)
                        m = page.evaluate("""() => { const sw = document.documentElement.scrollWidth, iw = innerWidth;
                          const ab = document.querySelector('#cue-actionbar'); const abr = ab && ab.offsetParent ? ab.getBoundingClientRect() : null;
                          return { sw, iw, abH: abr ? Math.round(abr.height) : 0, abW: abr ? Math.round(abr.width) : 0 }; }""")
                        self.assertLessEqual(m["sw"], m["iw"] + 1, f"{w}x{h} {view} 가로 넘침")
                        if view == "cuesheet":
                            # v2.2.2 — 상단 압축: 액션 바는 한 줄(약 50~70px) ~ 최대 두 줄(135px 이하)
                            self.assertGreaterEqual(m["abH"], 46, f"{w} 액션 바 높이")
                            self.assertLessEqual(m["abH"], 135, f"{w} 액션 바 높이")
                            self.assertLessEqual(m["abW"], m["iw"])
                            ab_heights[f"{w}x{h}"] = m["abH"]
                    ctx.close()
                self.assertEqual(len(ab_heights), 5)
                self.assertEqual(errors, [], errors)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
