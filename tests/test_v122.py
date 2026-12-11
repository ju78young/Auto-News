"""v1.2.2 단위·API 시험 — 큐시트 인쇄 양식(VIDEO/AUDIO/P/S) 개편.

방송 현장 양식(사진) 그대로: 10열(NO·소요·누적·제목·VIDEO·AUDIO·기자·비고·P·S),
한 장 28줄 고정, 앵커+VCR 조합, A / A S / A/VCR R / VCR 完, 프롬프터(P)·슬레이트(S).

실행: python3 tests/test_v122.py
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
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "desktop"))

import exporters     # noqa: E402
import store as store_mod   # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class MarksUnitTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_v122_")
        self.store = store_mod.Store(self.dir)
        self.store.set_admin_password("1234")
        self.store.create_user("김기자", "1111")
        kim = self.store.find_user_by_name("김기자")
        self.kim = {"id": kim["id"], "name": "김기자", "role": "reporter"}
        self.today = time.strftime("%Y-%m-%d")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def make_article(self, **extra):
        payload = {"title": "시내버스 개편", "type": "리포트", "anchor": "다음 달부터 바뀝니다.",
                   "body": "부산시가 노선을 조정합니다.", "air_date": self.today}
        payload.update(extra)
        return self.store.create_article(payload, self.kim)

    def cue_with(self, *articles):
        for art in articles:
            self.store.add_cue_item(self.today, "news1", art["id"], ADMIN)
        return self.store.get_cuesheet(self.today, "news1")

    # ------------------------------------------------------------ 기본값
    def test_default_marks_by_type(self):
        art_r = self.make_article(type="리포트", clip_id="1211_1R_01.mp4")
        art_s = self.make_article(title="단신", type="단신")
        cue = self.cue_with(art_r, art_s)
        report, short = cue["items"][0], cue["items"][1]
        self.assertEqual(report["audio"], "a_vcr_r")       # 사진 양식의 A/VCR R
        self.assertEqual(report["audio_text"], "A/VCR R")
        self.assertTrue(report["prompter"])                # 기사는 P 가 켜진다
        self.assertEqual(short["audio"], "a_s")
        self.assertEqual(short["audio_text"], "A S")

    def test_custom_vcr_items_default_to_vcr_done(self):
        self.make_article()
        cue = self.store.save_cuesheet(self.today, "news1", {"items": [
            {"id": "it_t1", "article_id": "", "title": "시작타이틀", "type": "전타이틀", "duration_sec": 5},
            {"id": "it_ad", "article_id": "", "title": "CM 15초", "type": "광고", "duration_sec": 15},
        ]}, ADMIN)
        title, ad = cue["items"]
        for it in (title, ad):
            self.assertEqual(it["read"], "vcr")
            self.assertEqual(it["video_vcr"], True)
            self.assertEqual(it["video_anchor"], "")
            self.assertEqual(it["audio"], "vcr")
            self.assertEqual(it["audio_text"], "VCR 完")
            self.assertFalse(it["prompter"])               # 타이틀·광고에는 P 없음

    def test_old_cuesheet_without_marks_gets_defaults(self):
        art = self.make_article(type="리포트")
        # v1.2.1 형식 — read/audio/prompter/slate 키가 아예 없다
        self.store.save_cuesheet(self.today, "news1", {"items": [
            {"id": "it_old", "article_id": art["id"], "status": "대기"},
        ]}, ADMIN)
        path = self.store._cue_path(self.today, "news1")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for key in ("read", "audio", "prompter", "slate"):
            doc["items"][0].pop(key, None)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        cue = self.store.get_cuesheet(self.today, "news1")
        it = cue["items"][0]
        self.assertEqual(it["audio"], "a_vcr_r")
        self.assertTrue(it["prompter"])
        self.assertEqual(it["slate"], "")

    # ------------------------------------------------------------ 표시 고치기
    def test_set_item_marks_roundtrip(self):
        art = self.make_article()
        cue = self.cue_with(art)
        item_id = cue["items"][0]["id"]
        cue = self.store.set_item_marks(self.today, "news1", item_id, {
            "read": "both_vcr", "audio": "a_s", "prompter": False, "slate": "13"}, ADMIN)
        it = cue["items"][0]
        self.assertEqual(it["read"], "both_vcr")
        self.assertEqual(it["video_anchor"], "both")
        self.assertEqual(it["video_vcr"], True)
        self.assertEqual(it["audio_text"], "A S")
        self.assertFalse(it["prompter"])
        self.assertEqual(it["slate"], "13")

    def test_marks_validation(self):
        art = self.make_article()
        cue = self.cue_with(art)
        item_id = cue["items"][0]["id"]
        with self.assertRaises(store_mod.ValidationError):
            self.store.set_item_marks(self.today, "news1", item_id, {"read": "robot"}, ADMIN)
        with self.assertRaises(store_mod.ValidationError):
            self.store.set_item_marks(self.today, "news1", item_id, {"audio": "A S"}, ADMIN)
        with self.assertRaises(store_mod.ValidationError):
            self.store.set_item_marks(self.today, "news1", item_id, {}, ADMIN)
        with self.assertRaises(store_mod.NotFound):
            self.store.set_item_marks(self.today, "news1", "it_nope", {"prompter": True}, ADMIN)

    def test_slate_is_trimmed(self):
        art = self.make_article()
        cue = self.cue_with(art)
        item_id = cue["items"][0]["id"]
        cue = self.store.set_item_marks(self.today, "news1", item_id, {"slate": "  슬레이트-12345678 "}, ADMIN)
        self.assertEqual(cue["items"][0]["slate"], "슬레이트-1")   # S 칸은 6자까지

    def test_locked_cuesheet_rejects_marks(self):
        art = self.make_article()
        cue = self.cue_with(art)
        item_id = cue["items"][0]["id"]
        self.store.confirm_cuesheet(self.today, "news1", ADMIN)
        with self.assertRaises(store_mod.Locked):
            self.store.set_item_marks(self.today, "news1", item_id, {"prompter": True}, ADMIN)

    # ------------------------------------------------------------ 인쇄 데이터
    def test_script_carries_print_columns(self):
        art = self.make_article(clip_id="1211_1R_01.mp4")
        cue = self.cue_with(art)
        self.store.set_item_marks(self.today, "news1", cue["items"][0]["id"],
                                  {"read": "female_vcr", "slate": "7"}, ADMIN)
        script = self.store.cuesheet_script(self.today, "news1")
        it = script["items"][0]
        for key in ("read", "video_anchor", "video_vcr", "audio", "audio_text", "prompter", "slate",
                    "duration_text", "start_text", "author", "note"):
            self.assertIn(key, it)
        self.assertEqual(it["video_anchor"], "female")
        self.assertEqual(it["audio_text"], "A/VCR R")
        self.assertEqual(it["slate"], "7")

    def test_running_time_is_cumulative_end(self):
        a = self.make_article(title="하나", type="단신")
        b = self.make_article(title="둘", type="단신")
        self.store.save_cuesheet(self.today, "news1", {"items": [
            {"id": "a", "article_id": a["id"], "duration_sec": 75},
            {"id": "b", "article_id": b["id"], "duration_sec": 45},
        ]}, ADMIN)
        script = self.store.cuesheet_script(self.today, "news1")
        self.assertEqual(script["items"][0]["start_text"], "00:00")
        self.assertEqual(script["items"][1]["start_text"], "01:15")
        self.assertEqual(script["total_duration_text"], "02:00")

    def test_air_time_accepts_start_end(self):
        self.store.update_program("news1", {"air_time": "1710-1730"}, ADMIN)
        prog = self.store.get_program("news1")
        self.assertEqual(prog["air_time"], "17101730")
        self.store.update_program("news1", {"air_time": "0820"}, ADMIN)
        self.assertEqual(self.store.get_program("news1")["air_time"], "0820")
        with self.assertRaises(store_mod.ValidationError):
            self.store.update_program("news1", {"air_time": "17101"}, ADMIN)

    def test_csv_export_shows_video_mark(self):
        art = self.make_article()
        cue = self.cue_with(art)
        self.store.set_item_marks(self.today, "news1", cue["items"][0]["id"],
                                  {"read": "male_vcr"}, ADMIN)
        doc = self.store.broadcast_doc(self.today, "news1")
        csv_text = exporters.render(doc, "csv").decode("utf-8-sig")
        self.assertIn("남자앵커+VCR", csv_text)


class MarksApiTest(unittest.TestCase):
    """실제 서버에서 행 표시 API(/marks)와 인쇄용 cue-script 값을 확인한다."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="nd_v122_api_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1")
        cls.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "desktop", "server.py"),
             "--port", str(cls.port), "--no-browser", "--data", cls.dir, "--host", "127.0.0.1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        for _ in range(100):
            try:
                if cls.call("/api/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.1)
        cls.today = time.strftime("%Y-%m-%d")
        cls.call("/api/setup", "POST", {"password": "1234"})
        cls.admin = cls.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})[1]["token"]
        art = cls.call("/api/articles", "POST", {
            "title": "시의회 예산안 심사", "type": "리포트", "anchor": "심사가 시작됐습니다.",
            "body": "본문", "air_date": cls.today, "duration_sec": 27,
            "clip_id": "1211_2R_01.mp4"}, cls.admin)[1]["article"]
        cls.cue = cls.call(f"/api/cuesheets/{cls.today}/news1/items", "POST",
                           {"article_id": art["id"]}, cls.admin)[1]["cuesheet"]
        cls.item = cls.cue["items"][0]["id"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        shutil.rmtree(cls.dir, ignore_errors=True)

    @classmethod
    def call(cls, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(cls.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_marks_endpoint(self):
        status, body = self.call(
            f"/api/cuesheets/{self.today}/news1/items/{self.item}/marks", "POST",
            {"read": "male_vcr", "audio": "a_vcr_r", "prompter": True, "slate": "13"}, self.admin)
        self.assertEqual(status, 200)
        it = body["cuesheet"]["items"][0]
        self.assertEqual(it["read"], "male_vcr")
        self.assertEqual(it["video_anchor"], "male")
        self.assertEqual(it["video_vcr"], True)
        self.assertEqual(it["audio_text"], "A/VCR R")
        self.assertEqual(it["slate"], "13")

    def test_marks_endpoint_rejects_bad_value(self):
        status, body = self.call(
            f"/api/cuesheets/{self.today}/news1/items/{self.item}/marks", "POST",
            {"audio": "B"}, self.admin)
        self.assertEqual(status, 422)
        self.assertIn("AUDIO", body.get("message", ""))

    def test_cue_presets_lists_audio(self):
        status, body = self.call("/api/cue-presets", "GET", None, self.admin)
        self.assertEqual(status, 200)
        texts = [row["text"] for row in body["audio"]]
        self.assertIn("A S", texts)
        self.assertIn("A/VCR R", texts)
        self.assertIn("VCR 完", texts)
        self.assertIn("both_vcr", [row["value"] for row in body["read"]])

    def test_script_has_print_marks(self):
        status, body = self.call(f"/api/cuesheets/{self.today}/news1/script", "GET", None, self.admin)
        self.assertEqual(status, 200)
        it = body["script"]["items"][0]
        for key in ("video_anchor", "video_vcr", "audio_text", "prompter", "slate"):
            self.assertIn(key, it)


if __name__ == "__main__":
    unittest.main(verbosity=2)
