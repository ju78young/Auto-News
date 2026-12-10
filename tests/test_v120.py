"""v1.2.0 단위·API 시험 — 자막·예상시간, 편집 잠금, 데스킹 워크플로,
기획 보드·배차, 비기사 항목, 방송 완료 확정, 소니 큐시트 XML.

실행: python3 tests/test_v120.py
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


class StoreV120Test(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_v120_")
        self.store = store_mod.Store(self.dir)
        self.store.set_admin_password("1234")
        self.store.create_user("김기자", "1111")
        self.store.create_user("박기자", "2222")
        kim = self.store.find_user_by_name("김기자")
        park = self.store.find_user_by_name("박기자")
        self.kim = {"id": kim["id"], "name": "김기자", "role": "reporter"}
        self.park = {"id": park["id"], "name": "박기자", "role": "reporter"}
        self.today = time.strftime("%Y-%m-%d")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def make_article(self, actor=None, **extra):
        payload = {"title": "시내버스 개편", "type": "리포트", "anchor": "다음 달부터 바뀝니다.",
                   "body": "부산시가 노선을 조정합니다.", "air_date": self.today}
        payload.update(extra)
        return self.store.create_article(payload, actor or self.kim)

    # ------------------------------------------------------------ 자막·엠바고
    def test_subtitles_and_embargo(self):
        art = self.make_article(subtitles=" 첫 자막 \n\n둘째 자막\n", embargo=self.today + "T18:00")
        self.assertEqual(art["subtitles"], ["첫 자막", "둘째 자막"])
        self.assertEqual(art["embargo_at"], self.today + " 18:00")
        summary = self.store.list_articles()[0]
        self.assertEqual(summary["subtitle_count"], 2)
        self.assertEqual(summary["embargo_at"], self.today + " 18:00")

    def test_subtitle_limits(self):
        art = self.make_article(subtitles=["x" * 200] * 40)
        self.assertEqual(len(art["subtitles"]), 30)
        self.assertEqual(len(art["subtitles"][0]), 120)

    def test_bad_embargo_rejected(self):
        with self.assertRaises(store_mod.ValidationError):
            self.make_article(embargo="내일 저녁쯤")

    def test_status_labels_are_desking_workflow(self):
        self.assertEqual(store_mod.ARTICLE_STATUS["submitted"], "데스킹 요청")
        self.assertEqual(store_mod.ARTICLE_STATUS["approved"], "승인 완료")

    # ------------------------------------------------------------ 편집 잠금
    def test_edit_lock_blocks_other_and_expires(self):
        art = self.make_article()
        self.store.lock_article(art["id"], self.kim)
        info = self.store.lock_info(art["id"])
        self.assertEqual(info["name"], "김기자")
        with self.assertRaises(store_mod.Conflict) as ctx:
            self.store.lock_article(art["id"], self.park)
        self.assertEqual(ctx.exception.code, "locked_by_other")
        self.assertIn("김기자", ctx.exception.message)
        # 같은 사람이 다시 잡으면 연장된다
        self.store.lock_article(art["id"], self.kim)
        # 관리자는 잠금을 풀 수 있다
        self.store.unlock_article(art["id"], ADMIN)
        self.assertIsNone(self.store.lock_info(art["id"]))
        # 만료된 잠금은 없는 것으로 본다
        locks = self.store._load_locks()
        locks["locks"][art["id"]] = {"user_id": self.park["id"], "name": "박기자",
                                     "at": "2020-01-01T00:00:00+09:00"}
        store_mod._atomic_write(self.store.locks_path, store_mod._dump(locks))
        self.assertIsNone(self.store.lock_info(art["id"]))

    def test_edit_lock_enforced_on_update_and_dropped_on_submit(self):
        art = self.make_article()
        self.store.lock_article(art["id"], self.kim)
        # 데스크도 잠금 중에는 덮어쓰지 않는다(잠금 해제 후 수정)
        with self.assertRaises(store_mod.Conflict):
            self.store.update_article(art["id"], {"title": "덮어쓰기"}, ADMIN)
        self.store.unlock_article(art["id"], ADMIN)
        updated = self.store.update_article(art["id"], {"title": "덮어쓰기"}, ADMIN)
        self.assertEqual(updated["title"], "덮어쓰기")
        self.store.lock_article(art["id"], self.kim)
        self.store.submit_article(art["id"], self.kim)
        self.assertIsNone(self.store.lock_info(art["id"]))

    def test_lock_shown_in_list(self):
        art = self.make_article()
        self.store.lock_article(art["id"], self.kim)
        row = self.store.list_articles(actor=self.park)[0]
        self.assertEqual(row["lock"]["name"], "김기자")
        self.assertFalse(row["lock"]["mine"])

    # ------------------------------------------------------------ 기획 보드
    def test_planning_issue_flow_and_convert(self):
        plan = self.store.add_issue(self.today, {"title": "연말 소비", "note": "시장 인터뷰",
                                                 "priority": "중요"}, self.kim)
        issue = plan["issues"][0]
        self.assertEqual(issue["status"], "아이디어")
        self.assertEqual(issue["priority"], "중요")
        # 남의 아이템은 고칠 수 없다
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.update_issue(self.today, issue["id"], {"title": "x"}, self.park)
        plan = self.store.update_issue(self.today, issue["id"], {"status": "취재중"}, self.kim)
        self.assertEqual(plan["issues"][0]["status"], "취재중")
        result = self.store.issue_to_article(self.today, issue["id"], self.kim)
        self.assertEqual(result["article"]["title"], "연말 소비")
        self.assertEqual(result["article"]["air_date"], self.today)
        self.assertEqual(result["article"]["memo"], "시장 인터뷰")
        self.assertEqual(result["plan"]["issues"][0]["status"], "기사화")
        self.assertTrue(result["plan"]["issues"][0]["article_id"])
        with self.assertRaises(store_mod.Conflict):
            self.store.issue_to_article(self.today, issue["id"], self.kim)
        # 기사는 목록에도 보인다
        self.assertIn("연말 소비", [a["title"] for a in self.store.list_articles()])

    def test_dispatch_admin_only_and_sorted(self):
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.add_dispatch(self.today, {"destination": "부산시청"}, self.kim)
        self.store.add_dispatch(self.today, {"time": "14:00", "destination": "해운대"}, ADMIN)
        plan = self.store.add_dispatch(self.today, {"time": "09:30", "reporter": "김기자",
                                                    "vehicle": "1호차", "destination": "부산시청"}, ADMIN)
        self.assertEqual([d["time"] for d in plan["dispatch"]], ["09:30", "14:00"])
        item = plan["dispatch"][0]
        plan = self.store.update_dispatch(self.today, item["id"], {"status": "진행"}, ADMIN)
        self.assertEqual(plan["dispatch"][0]["status"], "진행")
        plan = self.store.delete_dispatch(self.today, item["id"], ADMIN)
        self.assertEqual(len(plan["dispatch"]), 1)

    # ------------------------------------------------------------ 큐시트
    def build_cue(self):
        art = self.make_article(subtitles="첫 자막\n둘째 자막", anchor="앵커 멘트입니다.")
        art2 = self.make_article(title="두 번째", type="단신", anchor="", body="본문만 있습니다.")
        self.store.add_cue_item(self.today, "news1", art["id"], ADMIN)
        self.store.add_cue_item(self.today, "news1", art2["id"], ADMIN)
        cue = self.store.save_cuesheet(self.today, "news1", {"items": [
            {"id": "it_a", "article_id": art["id"], "status": "대기"},
            {"title": "CM 15초", "type": "CM", "duration_sec": 15, "status": "대기"},
            {"id": "it_b", "article_id": art2["id"], "status": "SKIP"},
        ]}, ADMIN)
        return cue, art, art2

    def test_custom_items_and_totals(self):
        cue, art, art2 = self.build_cue()
        titles = [it["title"] for it in cue["items"]]
        self.assertEqual(titles, ["시내버스 개편", "CM 15초", "두 번째"])
        cm = cue["items"][1]
        self.assertTrue(cm["custom"])
        self.assertEqual(cm["badge"], "–")
        self.assertEqual(cm["duration_sec"], 15)
        self.assertEqual(cue["article_count"], 2)
        self.assertEqual(cue["custom_count"], 1)
        self.assertEqual(cue["subtitle_count"], 2)
        self.assertEqual(cue["total_duration_sec"],
                         art["duration_sec"] + 15 + art2["duration_sec"])
        self.assertEqual(cue["used_duration_sec"], art["duration_sec"] + 15)   # SKIP 제외

    def test_custom_item_requires_title(self):
        self.build_cue()
        with self.assertRaises(store_mod.ValidationError):
            self.store.save_cuesheet(self.today, "news1", {"items": [
                {"title": "", "type": "CM", "duration_sec": 5}]}, ADMIN)

    def test_complete_and_cancel(self):
        self.build_cue()
        cue = self.store.complete_cuesheet(self.today, "news1", ADMIN)
        self.assertTrue(cue["finalized"])
        self.assertEqual(cue["finalized_by"], "데스크")
        with self.assertRaises(store_mod.Locked):
            self.store.delete_cuesheet(self.today, "news1", ADMIN)
        cue = self.store.cancel_complete_cuesheet(self.today, "news1", ADMIN)
        self.assertFalse(cue["finalized"])
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.complete_cuesheet(self.today, "news1", self.kim)

    def test_script_has_subtitles_and_flags(self):
        self.build_cue()
        script = self.store.cuesheet_script(self.today, "news1")
        first = script["items"][0]
        self.assertEqual(first["subtitles"], ["첫 자막", "둘째 자막"])
        self.assertEqual(script["items"][1]["custom"], True)
        self.assertEqual(script["subtitle_count"], 2)
        self.assertFalse(script["finalized"])

    def test_read_icon_and_presets(self):
        cue, art, _ = self.build_cue()
        first_id = cue["items"][0]["id"]
        cue = self.store.set_item_read(self.today, "news1", first_id, "male", ADMIN)
        self.assertEqual(cue["items"][0]["read"], "male")
        self.assertEqual(cue["items"][0]["read_label"], "남자 앵커")
        cue = self.store.set_item_read(self.today, "news1", first_id, "vcr", ADMIN)
        self.assertEqual(cue["items"][0]["read_short"], "VCR")
        with self.assertRaises(store_mod.ValidationError):
            self.store.set_item_read(self.today, "news1", first_id, "robot", ADMIN)
        # 프리셋 종류(전타이틀·오늘의 영상)도 비기사로 편성된다
        cue = self.store.save_cuesheet(self.today, "news1", {"items": [
            {"id": first_id, "article_id": art["id"], "status": "대기", "read": "both"},
            {"title": "전타이틀", "type": "전타이틀", "duration_sec": 5, "status": "대기", "read": "vcr"},
            {"title": "오늘의 영상", "type": "오늘의 영상", "duration_sec": 30, "status": "대기"},
        ]}, ADMIN)
        self.assertEqual([i["type"] for i in cue["items"]], ["리포트", "전타이틀", "오늘의 영상"])
        self.assertEqual(cue["items"][1]["read"], "vcr")
        self.assertEqual(cue["custom_count"], 2)

    def test_read_in_exports(self):
        cue, art, _ = self.build_cue()
        first_id = cue["items"][0]["id"]
        self.store.set_item_read(self.today, "news1", first_id, "female", ADMIN)
        doc = self.store.broadcast_doc(self.today, "news1")
        sony = exporters.render(doc, "sony").decode("utf-8-sig")
        self.assertIn("<comment>[여자앵커]</comment>", sony)
        mx = exporters.render(doc, "maxnine").decode("utf-8")
        self.assertIn("<EXT2>여자앵커</EXT2>", mx)
        csv_text = exporters.render(doc, "csv").decode("utf-8-sig")
        self.assertIn("진행", csv_text.splitlines()[0])
        self.assertIn("여자앵커", csv_text)

    # ------------------------------------------------------------ 소니 XML
    def sony_doc(self):
        cue, art, art2 = self.build_cue()
        doc = self.store.broadcast_doc(self.today, "news1")
        doc["sony_body"] = False
        return doc

    def test_sony_filename_and_bom(self):
        doc = self.sony_doc()
        adapter = exporters.get_adapter("sony")
        name = adapter.filenames(doc)[0]
        self.assertEqual(name, self.today.replace("-", "") + "_모닝와이드_cuesheet.xml")
        data = adapter.encode(doc)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf<?xml version=\"1.0\" encoding=\"utf-8\"?>"))

    def test_sony_spec_exact(self):
        doc = self.sony_doc()
        text = exporters.render(doc, "sony").decode("utf-8-sig")
        m = re.match(r'^(.*<updatetime>)(\d{14})(</updatetime>.*)$', text, re.S)
        self.assertIsNotNone(m)
        stamp = m.group(2)
        items = doc["items"]
        art, cm, art2 = items[0], items[1], items[2]

        def item(row, title, date, news_id, reporter, t1, t2, gubun, prompt, sscount, video1, comment):
            return ("\t<item>"
                    + f"<row>{row}</row> "
                    + f"<title><![CDATA[{title}]]></title> "
                    + f"\t<date>{date}</date>"
                    + f"\t<news_id>{news_id}</news_id>"
                    + f"\t<reporter>{reporter}</reporter>"
                    + f"\t<start_time>{t1}</start_time>"
                    + f"\t<end_time>{t2}</end_time>"
                    + f"\t<news_gubun>{gubun}</news_gubun>"
                    + f"\t<prompt>{prompt}</prompt>"
                    + f"\t<sscount>{sscount}</sscount>"
                    + f"\t<video1>{video1}</video1>\t<video2></video2>\t<video3></video3>"
                    + "\t<audio1></audio1>\t<audio2></audio2>\t<audio3></audio3>"
                    + f"\t<comment>{comment}</comment>"
                    + "<body><![CDATA[  ]]></body>"
                    + "</item>")

        def ms(sec):
            return f"{sec // 60:02d}:{sec % 60:02d}"
        cursor = 0
        expected = '<?xml version="1.0" encoding="utf-8"?>' + "\t<news>" + f"\t<updatetime>{stamp}</updatetime>"
        for idx, it in enumerate((art, cm, art2), start=1):
            dur = it["duration_sec"]
            expected += item(idx, it["title"], (self.today + " 00:00:00") if it["article_id"] else "",
                             it["article_id"] or it["title"], it["author"] or "",
                             ms(dur), ms(cursor + dur), "3" if it["custom"] else ("1" if it["type"] in ("리포트", "스팟") else "0"),
                             "1" if it["anchor"] else "0", str(len(it.get("subtitles") or [])),
                             it.get("clip_id") or "", it.get("note") or "")
            cursor += dur
        expected += "</news> "
        self.assertEqual(text, expected)

    def test_sony_body_setting(self):
        cue, _, _ = self.build_cue()
        doc = self.store.broadcast_doc(self.today, "news1")
        self.assertTrue(doc["sony_body"])
        text = exporters.render(doc, "sony").decode("utf-8-sig")
        self.assertIn("<![CDATA[앵커 멘트입니다.", text)
        self.store.update_settings({"sony_body": False}, ADMIN)
        text2 = exporters.render(self.store.broadcast_doc(self.today, "news1"), "sony").decode("utf-8-sig")
        self.assertNotIn("앵커 멘트입니다.", text2)

    def test_default_export_formats_include_sony(self):
        self.assertIn("sony", self.store.settings["export_formats"])
        self.assertIn("sony", exporters.FORMATS)

    def test_sony_folder_export(self):
        self.build_cue()
        out = tempfile.mkdtemp(prefix="nd_sony_")
        try:
            result = self.store.export_cuesheet(self.today, "news1", ["sony"], out)
            names = [f["name"] for f in result["files"]]
            self.assertIn(self.today.replace("-", "") + "_모닝와이드_cuesheet.xml", names)
            path = os.path.join(out, names[0])
            self.assertTrue(os.path.exists(path))
            self.assertTrue(open(path, "rb").read().startswith(b"\xef\xbb\xbf"))
        finally:
            shutil.rmtree(out, ignore_errors=True)


class ApiV120Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_api120_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
        cls.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "desktop", "server.py"),
                                     "--port", str(cls.port), "--no-browser", "--data", cls.data,
                                     "--host", "127.0.0.1"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        for _ in range(80):
            try:
                with urllib.request.urlopen(cls.base + "/api/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")
        cls.adm = cls.login({"mode": "admin", "password": "1234"}, setup=True)
        cls.kim = cls.user("김기자", "1111")
        cls.park = cls.user("박기자", "2222")
        cls.today = time.strftime("%Y-%m-%d")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    @classmethod
    def call(cls, path, method="GET", body=None, token=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(cls.base + urllib.parse.quote(path, safe="/?=&:%,."),
                                     data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                payload = r.read()
                return (r.status, payload, dict(r.headers)) if raw else (r.status, json.loads(payload or b"{}"))
        except urllib.error.HTTPError as e:
            payload = e.read()
            return (e.code, payload, dict(e.headers)) if raw else (e.code, json.loads(payload or b"{}"))

    @classmethod
    def login(cls, body, setup=False):
        if setup:
            cls.call("/api/setup", "POST", {"password": "1234"})
        return cls.call("/api/auth/login", "POST", body)[1]["token"]

    @classmethod
    def user(cls, name, pin):
        cls.call("/api/users", "POST", {"name": name, "pin": pin}, cls.adm)
        return cls.call("/api/auth/login", "POST", {"name": name, "pin": pin})[1]["token"]

    def article(self, token=None, **extra):
        body = {"title": "시내버스 개편", "type": "리포트", "anchor": "다음 달부터 바뀝니다.",
                "body": "부산시가 노선을 조정합니다.", "air_date": self.today,
                "subtitles": "첫 자막\n둘째 자막", "embargo": self.today + "T18:00"}
        body.update(extra)
        return self.call("/api/articles", "POST", body, token or self.kim)[1]["article"]

    def test_01_article_fields_and_sony_download(self):
        art = self.article()
        self.assertEqual(art["subtitles"], ["첫 자막", "둘째 자막"])
        self.assertEqual(art["embargo_at"], self.today + " 18:00")
        self.call(f"/api/articles/{art['id']}/submit", "POST", {}, self.kim)
        self.call(f"/api/articles/{art['id']}/review", "POST", {"decision": "approve", "note": "좋습니다"}, self.adm)
        self.call(f"/api/cuesheets/{self.today}/news1/items", "POST", {"article_id": art["id"]}, self.adm)
        self.call(f"/api/cuesheets/{self.today}/news1", "PUT", {"items": [
            {"id": "a", "article_id": art["id"], "status": "대기"},
            {"title": "CM 15초", "type": "CM", "duration_sec": 15, "status": "대기"},
        ]}, self.adm)
        status, payload, headers = self.call(f"/api/cuesheets/{self.today}/news1/export?format=sony",
                                             token=self.adm, raw=True)
        self.assertEqual(status, 200)
        self.assertIn("_cuesheet.xml", headers.get("Content-Disposition", ""))
        text = payload.decode("utf-8-sig")
        self.assertTrue(text.startswith('<?xml version="1.0" encoding="utf-8"?>\t<news>'))
        self.assertIn("<sscount>2</sscount>", text)
        self.assertIn("<news_gubun>3</news_gubun>", text)
        self.assertIn("<title><![CDATA[CM 15초]]></title>", text)

    def test_02_lock_api(self):
        art = self.article(title="잠금 시험")
        self.assertEqual(self.call(f"/api/articles/{art['id']}/lock", "POST", {}, self.kim)[0], 200)
        status, body = self.call(f"/api/articles/{art['id']}/lock", "POST", {}, self.park)
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "locked_by_other")
        listed = self.call("/api/articles?q=잠금 시험", token=self.park)[1]["articles"][0]
        self.assertEqual(listed["lock"]["name"], "김기자")
        got = self.call(f"/api/articles/{art['id']}", token=self.park)[1]["article"]
        self.assertEqual(got["lock"]["name"], "김기자")
        self.assertEqual(self.call(f"/api/articles/{art['id']}/unlock", "POST", {}, self.adm)[0], 200)
        self.assertEqual(self.call(f"/api/articles/{art['id']}/lock", "POST", {}, self.park)[0], 200)

    def test_03_planning_api(self):
        status, body = self.call(f"/api/planning/{self.today}/issues", "POST",
                                 {"title": "연말 소비", "priority": "긴급"}, self.kim)
        self.assertEqual(status, 201)
        issue = body["plan"]["issues"][0]
        status, body = self.call(f"/api/planning/{self.today}/issues/{issue['id']}/article", "POST", {}, self.kim)
        self.assertEqual(status, 201)
        self.assertTrue(body["article"]["id"])
        # 배차는 데스크만
        self.assertEqual(self.call(f"/api/planning/{self.today}/dispatch", "POST",
                                   {"destination": "부산시청"}, self.kim)[0], 403)
        status, body = self.call(f"/api/planning/{self.today}/dispatch", "POST",
                                 {"time": "09:30", "destination": "부산시청"}, self.adm)
        self.assertEqual(status, 201)
        self.assertEqual(body["plan"]["dispatch"][0]["destination"], "부산시청")
        plan = self.call(f"/api/planning/{self.today}", token=self.park)[1]["plan"]
        self.assertEqual(plan["planned_count"], 1)

    def test_04_complete_api(self):
        art = self.article(title="방송 완료 시험")
        self.call(f"/api/cuesheets/{self.today}/news2/items", "POST", {"article_id": art["id"]}, self.adm)
        status, body = self.call(f"/api/cuesheets/{self.today}/news2/complete", "POST", {}, self.adm)
        self.assertEqual(status, 200)
        self.assertTrue(body["cuesheet"]["finalized"])
        self.assertEqual(self.call(f"/api/cuesheets/{self.today}/news2/complete", "POST", {}, self.kim)[0], 403)
        status, body = self.call(f"/api/cuesheets/{self.today}/news2/complete-cancel", "POST", {}, self.adm)
        self.assertEqual(status, 200)
        self.assertFalse(body["cuesheet"]["finalized"])

    def test_05_settings_sony_body(self):
        self.call("/api/settings", "PUT", {"sony_body": False}, self.adm)
        pub = self.call("/api/status")[1]["settings"]
        self.assertFalse(pub["sony_body"])
        self.call("/api/settings", "PUT", {"sony_body": True}, self.adm)
        self.assertTrue(self.call("/api/status")[1]["settings"]["sony_body"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
