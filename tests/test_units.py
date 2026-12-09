"""단위 테스트 — 저장소 규칙, 권한, 시간 계산, 내보내기, 동기화, 업데이터.

실행: python3 tests/test_units.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "desktop"))

import auth          # noqa: E402
import drive as drive_mod   # noqa: E402
import exporters     # noqa: E402
import store as store_mod   # noqa: E402
import supabase as supabase_mod   # noqa: E402
import updater       # noqa: E402

sys.path.insert(0, HERE)
from mock_supabase import MockPostgrest   # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}
KIM = {"id": "u_kim", "name": "김기자", "role": "reporter"}
PARK = {"id": "u_park", "name": "박기자", "role": "reporter"}


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_unit_")
        self.store = store_mod.Store(self.dir)
        self.store.set_admin_password("1234")
        self.store.create_user("김기자", "1111")
        self.store.create_user("박기자", "2222")
        kim = self.store.find_user_by_name("김기자")
        park = self.store.find_user_by_name("박기자")
        self.kim = {"id": kim["id"], "name": kim["name"], "role": "reporter"}
        self.park = {"id": park["id"], "name": park["name"], "role": "reporter"}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # ------------------------------------------------------------ 시간 계산
    def test_duration_calculation(self):
        self.assertEqual(store_mod.calc_duration_sec("", "", 5), 0)
        body = "가" * 300
        self.assertEqual(store_mod.calc_duration_sec("", body, 5), 60)
        self.assertEqual(store_mod.calc_duration_sec("가나다", " 라 마 ", 5), 1)
        self.assertEqual(store_mod.calc_duration_sec("", "가" * 301, 5), 61)
        self.assertEqual(store_mod.calc_duration_sec("", "가" * 300, 6), 50)
        self.assertEqual(store_mod.mmss(0), "00:00")
        self.assertEqual(store_mod.mmss(754), "12:34")

    def test_badges(self):
        self.assertEqual(store_mod.badge_for_type("리포트"), "R")
        self.assertEqual(store_mod.badge_for_type("단신"), "S")
        self.assertEqual(store_mod.badge_for_type("대담"), "T")
        self.assertEqual(store_mod.badge_for_type("스팟"), "SB")
        self.assertEqual(store_mod.badge_for_type("없는구분"), "–")

    # ------------------------------------------------------------ 인증
    def test_auth_hash_and_token(self):
        h, salt = auth.hash_secret("1234")
        self.assertTrue(auth.verify_secret("1234", h, salt))
        self.assertFalse(auth.verify_secret("1235", h, salt))
        token = auth.make_token("secret", {"sub": "u1", "name": "김", "role": "reporter"}, ttl_sec=30)
        payload = auth.verify_token("secret", token)
        self.assertEqual(payload["name"], "김")
        self.assertIsNone(auth.verify_token("other", token))
        expired = auth.make_token("secret", {"sub": "u1"}, ttl_sec=-5)
        self.assertIsNone(auth.verify_token("secret", expired))

    def test_pin_and_admin(self):
        self.assertTrue(self.store.verify_admin_password("1234"))
        self.assertFalse(self.store.verify_admin_password("0000"))
        user = self.store.verify_user_pin("김기자", "1111")
        self.assertEqual(user["name"], "김기자")
        with self.assertRaises(store_mod.Unauthorized):
            self.store.verify_user_pin("김기자", "9999")
        with self.assertRaises(store_mod.Unauthorized):
            self.store.verify_user_pin("없는사람", "1111")
        with self.assertRaises(store_mod.ValidationError):
            self.store.change_admin_password("1234", "1")
        with self.assertRaises(store_mod.Conflict):
            self.store.create_user("김기자", "3333")
        with self.assertRaises(store_mod.ValidationError):
            self.store.create_user("새사람", "12")

    # ------------------------------------------------------------ 기사
    def _article(self, actor=None, **kw):
        data = {"title": "테스트 기사", "type": "리포트", "anchor": "앵커 " * 20,
                "body": "본문 " * 200, "air_date": "2026-12-10", "clip_id": "1210_1R.mp4"}
        data.update(kw)
        return self.store.create_article(data, actor or self.kim)

    def test_article_crud_and_permissions(self):
        art = self._article()
        self.assertEqual(art["author"], "김기자")
        self.assertEqual(art["status"], "draft")
        self.assertEqual(art["duration_sec"], store_mod.calc_duration_sec(art["anchor"], art["body"], 5))
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.update_article(art["id"], {"title": "남의 글"}, self.park)
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.delete_article(art["id"], self.park)
        updated = self.store.update_article(art["id"], {"title": "고친 제목"}, self.kim, base_rev=art["rev"])
        self.assertEqual(updated["rev"], art["rev"] + 1)
        with self.assertRaises(store_mod.Conflict):
            self.store.update_article(art["id"], {"title": "오래된 저장"}, self.kim, base_rev=art["rev"])
        self.store.delete_article(art["id"], self.kim)
        with self.assertRaises(store_mod.NotFound):
            self.store.get_article(art["id"])

    def test_article_workflow(self):
        art = self._article()
        submitted = self.store.submit_article(art["id"], self.kim)
        self.assertEqual(submitted["status"], "submitted")
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.review_article(art["id"], "approve", "", self.kim)
        approved = self.store.review_article(art["id"], "approve", "좋습니다", ADMIN)
        self.assertEqual(approved["status"], "approved")
        # 기자가 승인본을 고치면 다시 작성중(재승인 필요)
        again = self.store.update_article(art["id"], {"body": "고친 본문"}, self.kim)
        self.assertEqual(again["status"], "draft")
        rejected = self.store.review_article(art["id"], "reject", "다시 써 주세요", ADMIN)
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["review_note"], "다시 써 주세요")
        # 본문 없는 기사는 송고 불가
        empty = self.store.create_article({"title": "빈 기사", "type": "단신"}, self.kim)
        with self.assertRaises(store_mod.ValidationError):
            self.store.submit_article(empty["id"], self.kim)

    def test_search_filters(self):
        self._article(title="부산 버스 파업", keywords=["버스", "교통"], type="리포트")
        self._article(title="축제 개막", type="단신", author=None)
        self.assertEqual(len(self.store.list_articles(q="버스")), 1)
        self.assertEqual(len(self.store.list_articles(q="부산 교통")), 1)
        self.assertEqual(len(self.store.list_articles(type_="단신")), 1)
        self.assertEqual(len(self.store.list_articles(date="2026-12-10")), 2)
        self.assertEqual(len(self.store.list_articles(date="2026-12-11")), 0)

    # ------------------------------------------------------------ 뉴스/큐시트
    def test_programs(self):
        names = [p["name"] for p in self.store.list_programs()]
        self.assertEqual(names, ["모닝와이드", "뉴스투데이", "뉴스라인", "프라임뉴스"])
        p = self.store.create_program("주말뉴스", ADMIN)
        self.assertEqual(p["name"], "주말뉴스")
        with self.assertRaises(store_mod.Conflict):
            self.store.create_program("주말뉴스", ADMIN)
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.create_program("기자뉴스", self.kim)
        renamed = self.store.update_program(p["id"], {"name": "주말특집"}, ADMIN)
        self.assertEqual(renamed["name"], "주말특집")
        self.store.delete_program(p["id"], ADMIN)
        self.assertNotIn("주말특집", [x["name"] for x in self.store.list_programs()])
        for pid in ["news1", "news2", "news3"]:
            self.store.delete_program(pid, ADMIN)
        with self.assertRaises(store_mod.ValidationError):
            self.store.delete_program("news4", ADMIN)  # 마지막 하나는 지울 수 없다

    def test_cuesheet_flow(self):
        a1 = self._article(title="첫 기사")
        a2 = self._article(title="둘째 기사", type="단신")
        a3 = self._article(title="셋째 기사", type="대담")
        date = "2026-12-10"
        with self.assertRaises(store_mod.NotFound):
            self.store.get_cuesheet(date, "news2", create=False)
        cue = self.store.add_cue_item(date, "news2", a1["id"], ADMIN)
        self.assertEqual(cue["items"][0]["title"], "첫 기사")
        self.assertEqual(cue["items"][0]["badge"], "R")
        cue = self.store.add_cue_item(date, "news2", a2["id"], ADMIN)
        cue = self.store.add_cue_item(date, "news2", a3["id"], ADMIN)
        self.assertEqual([i["title"] for i in cue["items"]], ["첫 기사", "둘째 기사", "셋째 기사"])
        total = cue["total_duration_sec"]
        self.assertEqual(sum(i["duration_sec"] for i in cue["items"]), total)
        # 순서 이동
        it2 = cue["items"][1]["id"]
        cue = self.store.move_cue_item(date, "news2", it2, "up", ADMIN)
        self.assertEqual([i["title"] for i in cue["items"]], ["둘째 기사", "첫 기사", "셋째 기사"])
        self.assertEqual(cue["items"][1]["start_offset"], cue["items"][0]["duration_sec"])
        # 상태/속보
        cue = self.store.set_item_status(date, "news2", it2, "ON AIR", ADMIN)
        self.assertEqual(cue["items"][0]["status"], "ON AIR")
        with self.assertRaises(store_mod.ValidationError):
            self.store.set_item_status(date, "news2", it2, "이상", ADMIN)
        cue = self.store.toggle_item_breaking(date, "news2", it2, ADMIN)
        self.assertTrue(cue["items"][0]["breaking"])
        # 목표 시간 대비 초과/여유
        cue = self.store.save_cuesheet(date, "news2", {"target_sec": total - 10}, ADMIN)
        self.assertEqual(cue["diff_state"], "over")
        self.assertTrue(cue["diff_text"].startswith("-"))
        cue = self.store.save_cuesheet(date, "news2", {"target_sec": total + 10}, ADMIN)
        self.assertEqual(cue["diff_state"], "under")
        self.assertTrue(cue["diff_text"].startswith("+"))
        # 다른 뉴스는 독립
        other = self.store.get_cuesheet(date, "news3", create=False) if False else None
        with self.assertRaises(store_mod.NotFound):
            self.store.get_cuesheet(date, "news3", create=False)
        # 기자는 편성 불가
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.add_cue_item(date, "news2", a1["id"], self.kim)

    def test_confirm_lock_and_delete_rules(self):
        art = self._article(title="확정 기사")
        date = "2026-12-10"
        self.store.add_cue_item(date, "news2", art["id"], ADMIN)
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.confirm_cuesheet(date, "news2", self.kim)
        cue = self.store.confirm_cuesheet(date, "news2", ADMIN)
        self.assertEqual(cue["status"], "confirmed")
        self.assertTrue(cue["locked"])
        with self.assertRaises(store_mod.Locked):
            self.store.add_cue_item(date, "news2", art["id"], ADMIN)
        with self.assertRaises(store_mod.Locked):
            self.store.delete_cuesheet(date, "news2", ADMIN)
        with self.assertRaises(store_mod.Locked):
            self.store.delete_article(art["id"], self.kim)
        with self.assertRaises(store_mod.Locked):
            self.store.delete_article(art["id"], ADMIN)
        self.store.unlock_cuesheet(date, "news2", ADMIN)
        # 잠금을 풀어도 작성중 큐시트에 편성돼 있으면 기자는 삭제 불가, 데스크는 빼고 삭제
        with self.assertRaises(store_mod.Locked):
            self.store.delete_article(art["id"], self.kim)
        self.store.delete_article(art["id"], ADMIN)
        self.assertEqual(self.store.get_cuesheet(date, "news2")["items"], [])

    def test_draft_cue_article_delete(self):
        art = self._article(title="작성중 큐시트 기사")
        self.store.add_cue_item("2026-12-10", "news4", art["id"], ADMIN)
        with self.assertRaises(store_mod.Locked):
            self.store.delete_article(art["id"], self.kim)  # 기자는 큐시트에 편성된 기사 삭제 불가
        self.store.delete_article(art["id"], ADMIN)  # 데스크는 작성중 큐시트에서 빼고 삭제
        self.assertEqual(self.store.get_cuesheet("2026-12-10", "news4")["items"], [])

    def test_script_and_export_names(self):
        a1 = self._article(title="첫 기사", anchor="앵커 멘트입니다", body="본문입니다")
        self.store.add_cue_item("2026-12-10", "news3", a1["id"], ADMIN)
        self.store.confirm_cuesheet("2026-12-10", "news3", ADMIN)
        script = self.store.cuesheet_script("2026-12-10", "news3")
        self.assertEqual(script["news_name"], "뉴스라인")
        self.assertEqual(script["status"], "confirmed")
        self.assertEqual(script["items"][0]["anchor"], "앵커 멘트입니다")
        self.assertEqual(script["items"][0]["badge"], "R")
        out = tempfile.mkdtemp(prefix="nd_exp_")
        res = self.store.export_cuesheet("2026-12-10", "news3", None, out)
        names = sorted(f["name"] for f in res["files"])
        for n in ("cuesheet_news3_latest.json", "cue_2026-12-10_news3.json",
                  "cuesheet_news3_latest.csv", "cuesheet_news3_latest.xml", "cuesheet_news3_latest.txt"):
            self.assertIn(n, names)
        shutil.rmtree(out, ignore_errors=True)

    # ------------------------------------------------------------ 공지
    def test_notices(self):
        n1 = self.store.create_notice({"title": "일반", "body": "내용"}, self.kim)
        n2 = self.store.create_notice({"title": "중요", "body": "내용", "pinned": True}, self.park)
        items = self.store.list_notices()
        self.assertEqual(items[0]["id"], n2["id"])  # 중요 공지 먼저
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.update_notice(n1["id"], {"body": "남이 고침"}, self.park)
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.delete_notice(n1["id"], self.park)
        self.store.update_notice(n1["id"], {"pinned": True}, ADMIN)
        self.store.delete_notice(n1["id"], ADMIN)
        with self.assertRaises(store_mod.ValidationError):
            self.store.create_notice({"title": "", "body": "내용"}, self.kim)

    # ------------------------------------------------------------ 브랜딩
    def test_branding(self):
        png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAE"
               "hQGAhKmMIQAAAABJRU5ErkJggg==")
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.set_branding(png, "x.png", self.kim)
        doc = self.store.set_branding(png, "x.png", ADMIN)
        self.assertTrue(doc["logo_data"].startswith("data:image/png"))
        with self.assertRaises(store_mod.ValidationError):
            self.store.set_branding("data:image/gif;base64,aaaa", "x.gif", ADMIN)
        self.store.clear_branding(ADMIN)
        self.assertEqual(self.store.get_branding()["logo_data"], "")

    # ------------------------------------------------------------ 동기화
    def test_sync_push_pull(self):
        mem = drive_mod.MemoryDrive()
        sync = drive_mod.DriveSync(self.store, mem, os.path.join(self.dir, "_sync.json"))
        art = self._article(title="동기화 기사")
        self.store.create_program("주말뉴스", ADMIN)
        r = sync.sync()
        self.assertTrue(r["ok"], r)
        self.assertIn(f"articles/art_{art['id']}.json", mem.files)
        self.assertIn("programs.json", mem.files)
        self.assertIn("users.json", mem.files)

        # 다른 PC가 더 새로 고쳤다 → 내려받기
        key = f"articles/art_{art['id']}.json"
        remote = json.loads(mem.files[key])
        remote["title"] = "다른 PC에서 고친 제목"
        remote["updated_at"] = (datetime.now(store_mod.KST) + timedelta(hours=2)).isoformat(timespec="seconds")
        remote["rev"] = remote["rev"] + 1
        mem.files[key] = json.dumps(remote, ensure_ascii=False)
        mem.times[key] = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat().replace("+00:00", "Z")
        r = sync.sync()
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.store.get_article(art["id"])["title"], "다른 PC에서 고친 제목")

        # 로컬 변경이 아직 안 올라갔으면 원격이 더 새로워도 덮지 않는다
        self.store.update_article(art["id"], {"title": "내가 방금 고침"}, ADMIN)
        r = sync.sync()
        self.assertTrue(r["ok"], r)
        self.assertIn("내가 방금 고침", mem.files[key])

        # 삭제 전파
        self.store.delete_article(art["id"], ADMIN)
        r = sync.sync()
        self.assertTrue(r["ok"], r)
        self.assertNotIn(key, mem.files)

    def test_sync_remote_tombstone(self):
        mem = drive_mod.MemoryDrive()
        sync = drive_mod.DriveSync(self.store, mem, os.path.join(self.dir, "_sync.json"))
        art = self._article(title="지워질 기사")
        sync.sync()
        key = f"articles/art_{art['id']}.json"
        tomb = {"rev": 99, "updated_at": (datetime.now(store_mod.KST) + timedelta(hours=1)).isoformat(timespec="seconds"),
                "items": {key: {"deleted_at": (datetime.now(store_mod.KST) + timedelta(hours=1)).isoformat(timespec="seconds"),
                                "deleted_by": "다른PC"}}}
        mem.files["deleted.json"] = json.dumps(tomb, ensure_ascii=False)
        mem.times["deleted.json"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        r = sync.sync()
        self.assertTrue(r["ok"], r)
        with self.assertRaises(store_mod.NotFound):
            self.store.get_article(art["id"])

    # ------------------------------------------------------------ 내보내기 포맷
    def test_export_formats(self):
        doc = {
            "channel": "뉴스 데스크", "date": "2026-12-10", "news_id": "news2", "news_name": "뉴스투데이",
            "title": "정오", "status": "confirmed", "locked": True, "total_duration_sec": 125,
            "generated_at": "2026-12-10T10:00:00+09:00",
            "items": [{
                "order": 1, "start_offset": 0, "type": "리포트", "title": "제목, \u0022따옴표\u0022",
                "author": "김기자", "duration_sec": 125, "status": "대기", "note": "",
                "anchor": "앵커 ]]> 테스트", "body": "본문\n둘째 줄", "article_id": "a1", "clip_id": "c1",
            }],
        }
        js = json.loads(exporters.render(doc, "json"))
        self.assertEqual(js["items"][0]["title"], "제목, \u0022따옴표\u0022")
        csv_text = exporters.render(doc, "csv").decode("utf-8-sig")
        self.assertTrue(csv_text.splitlines()[0].startswith("뉴스,순번"))
        self.assertIn("뉴스투데이", csv_text.splitlines()[1])
        self.assertIn('"제목, ""따옴표"""', csv_text)
        xml_text = exporters.render(doc, "xml").decode("utf-8")
        import xml.dom.minidom
        xml.dom.minidom.parseString(xml_text.encode("utf-8"))
        self.assertIn("newsId=\"news2\"", xml_text)
        txt = exporters.render(doc, "txt").decode("utf-8")
        self.assertIn("뉴스투데이", txt.splitlines()[0])
        self.assertIn("001\t00:00", txt)
        # 파일 이름
        self.assertEqual(exporters.JsonAdapter().filenames(doc),
                         ["cuesheet_news2_latest.json", "cue_2026-12-10_news2.json"])

    # ------------------------------------------------------------ 업데이터
    def test_updater_versions(self):
        self.assertTrue(updater.is_newer("1.0.1", "1.0.0"))
        self.assertTrue(updater.is_newer("v1.2.0", "1.1.9"))
        self.assertFalse(updater.is_newer("1.0.0", "1.0.0"))
        self.assertFalse(updater.is_newer("0.9.9", "1.0.0"))

    # ------------------------------------------------------------ 송출 자동 저장
    def test_auto_export_on_confirm(self):
        out = tempfile.mkdtemp(prefix="nd_auto_")
        self.store.update_settings({"export_dir": out, "auto_export": True}, ADMIN)
        art = self._article(title="자동 저장 기사")
        self.store.add_cue_item("2026-12-10", "news1", art["id"], ADMIN)
        self.store.confirm_cuesheet("2026-12-10", "news1", ADMIN)
        names = os.listdir(out)
        self.assertIn("cuesheet_news1_latest.json", names)
        self.assertIn("cue_2026-12-10_news1.json", names)
        shutil.rmtree(out, ignore_errors=True)


class RepoLayoutTest(unittest.TestCase):
    def test_schema_files_identical(self):
        """저장소 루트와 docs/ 의 SQL 은 같은 내용이어야 한다(복사 버튼이 docs/ 를 읽음)."""
        root = os.path.dirname(HERE)
        a = open(os.path.join(root, "supabase_schema.sql"), encoding="utf-8").read()
        b = open(os.path.join(root, "docs", "supabase_schema.sql"), encoding="utf-8").read()
        self.assertEqual(a, b)
        for table in ("nd_articles", "nd_cuesheets", "nd_notices", "nd_meta"):
            self.assertIn(table, a)

    def test_no_secret_keys_in_web_files(self):
        """공개 저장소에 실제 Supabase 주소·키가 박히면 안 된다."""
        root = os.path.dirname(HERE)
        for name in os.listdir(os.path.join(root, "docs")):
            if not name.endswith((".js", ".html")):
                continue
            text = open(os.path.join(root, "docs", name), encoding="utf-8").read()
            self.assertNotIn("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey", text, name)  # 실제 JWT
            self.assertIsNone(
                __import__("re").search(r"https://[a-z]{15,}\.supabase\.co", text), name)


class UpdaterApplyTest(unittest.TestCase):
    """업데이트 적용이 app/ 만 교체하고 data/ 는 건드리지 않는지 확인."""

    def test_apply_replaces_only_app(self):
        import time as _time
        import zipfile
        root = tempfile.mkdtemp(prefix="nd_upd_")
        app = os.path.join(root, "app")
        os.makedirs(os.path.join(app, "docs"))
        os.makedirs(os.path.join(root, "data"))
        with open(os.path.join(app, "server.py"), "w", encoding="utf-8") as f:
            f.write("# old version\n")
        with open(os.path.join(app, "docs", "index.html"), "w", encoding="utf-8") as f:
            f.write("old-ui")
        with open(os.path.join(root, "data", "keep.json"), "w", encoding="utf-8") as f:
            f.write('{"keep": true}')
        work = tempfile.mkdtemp(prefix="nd_updzip_")
        new_server = os.path.join(work, "server.py")
        with open(new_server, "w", encoding="utf-8") as f:
            f.write("# new version\nimport pathlib,sys\n"
                    "pathlib.Path(__file__).with_name('restarted.txt').write_text('yes')\n")
        zpath = os.path.join(work, "NewsDesk_Portable_v9.zip")
        with zipfile.ZipFile(zpath, "w") as z:
            z.write(new_server, "NewsDesk_Portable/app/server.py")
            z.writestr("NewsDesk_Portable/app/docs/index.html", "new-ui")
        res = updater.apply_update(zpath, app, pid=999999)
        self.assertTrue(res["scheduled"])
        deadline = _time.time() + 20
        while _time.time() < deadline:
            with open(os.path.join(app, "server.py"), encoding="utf-8") as f:
                if "new version" in f.read():
                    break
            _time.sleep(0.3)
        with open(os.path.join(app, "server.py"), encoding="utf-8") as f:
            self.assertIn("new version", f.read())
        with open(os.path.join(app, "docs", "index.html"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "new-ui")
        with open(os.path.join(root, "data", "keep.json"), encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"keep": true}')
        self.assertTrue(os.path.isdir(os.path.join(root, "backup")))
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


class SupabaseSyncTest(unittest.TestCase):
    """Supabase(PostgREST) 모의 서버로 양방향 동기화를 확인한다."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_sb_")
        self.store = store_mod.Store(self.dir)
        self.store.set_admin_password("1234")
        self.store.create_user("김기자", "1111")
        kim = self.store.find_user_by_name("김기자")
        self.kim = {"id": kim["id"], "name": kim["name"], "role": "reporter"}
        self.mock = MockPostgrest(key="test-anon-key").start()
        self.client = supabase_mod.SupabaseClient(self.mock.url, "test-anon-key")
        self.sync = supabase_mod.SupabaseSync(self.store, self.client, os.path.join(self.dir, "_sb.json"))

    def tearDown(self):
        self.mock.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _article(self, title="클라우드 기사", **kw):
        data = {"title": title, "type": "리포트", "anchor": "앵커 " * 10, "body": "본문 " * 100,
                "air_date": "2026-12-10", "clip_id": "1210_1R.mp4"}
        data.update(kw)
        return self.store.create_article(data, self.kim)

    # ------------------------------------------------------------ 연결
    def test_client_url_and_ping(self):
        self.assertEqual(supabase_mod.normalize_url("abc.supabase.co/"), "https://abc.supabase.co")
        self.assertEqual(supabase_mod.normalize_url("https://abc.supabase.co/rest/v1/"), "https://abc.supabase.co")
        empty = supabase_mod.SupabaseClient("", "")
        self.assertFalse(empty.configured)
        self.assertFalse(empty.ping()["ok"])
        ok = self.client.ping()
        self.assertTrue(ok["ok"], ok)
        self.assertTrue(ok["tables_ok"])
        wrong = supabase_mod.SupabaseClient(self.mock.url, "wrong-key").ping()
        self.assertFalse(wrong["ok"])
        self.assertTrue(wrong["reachable"])
        self.assertIn("anon", wrong["message"])

    def test_ping_without_tables(self):
        empty = MockPostgrest().start()
        try:
            for name in list(empty.tables):
                empty.tables.pop(name)
            client = supabase_mod.SupabaseClient(empty.url, empty.key)
            result = client.ping()
            self.assertFalse(result["ok"])
            self.assertTrue(result["reachable"])
            self.assertIn("supabase_schema.sql", result["message"])
        finally:
            empty.stop()

    # ------------------------------------------------------------ 기사
    def test_article_push_columns(self):
        art = self._article("버스 노선 개편", breaking=True)
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        row = self.mock.row("nd_articles", art["id"])
        self.assertIsNotNone(row)
        self.assertEqual(row["title"], "버스 노선 개편")
        self.assertEqual(row["category"], "리포트")
        self.assertEqual(row["author"], "김기자")
        self.assertEqual(row["anchor_ment"], art["anchor"])
        self.assertEqual(row["body"], art["body"])
        self.assertEqual(row["duration_sec"], art["duration_sec"])
        self.assertTrue(row["breaking"])
        self.assertFalse(row["deleted"])
        self.assertEqual(row["data"]["id"], art["id"])
        # 두 번째 동기화는 올릴 것이 없다
        again = self.sync.sync()
        self.assertTrue(again["ok"], again)
        self.assertEqual(again["pushed"], 0)
        self.assertEqual(again["pulled"], 0)

    def test_article_pull_newer_and_delete(self):
        art = self._article("원래 제목")
        self.sync.sync()
        row = dict(self.mock.row("nd_articles", art["id"]))
        doc = dict(row["data"])
        later = (datetime.now(store_mod.KST) + timedelta(hours=2)).isoformat(timespec="seconds")
        doc.update(title="다른 기기가 고친 제목", updated_at=later, rev=int(doc.get("rev", 1)) + 1)
        row.update(title="다른 기기가 고친 제목", updated_at=later, data=doc)
        self.mock.tables["nd_articles"][art["id"]] = row
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pulled"], 1)
        self.assertEqual(self.store.get_article(art["id"])["title"], "다른 기기가 고친 제목")
        # 상대가 삭제 → 로컬에서도 사라지고 삭제 기록이 남는다
        row["deleted"] = True
        row["updated_at"] = (datetime.now(store_mod.KST) + timedelta(hours=3)).isoformat(timespec="seconds")
        self.mock.tables["nd_articles"][art["id"]] = row
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["deleted_local"], 1)
        self.assertIsNone(self.store.find_article_or_none(art["id"]))
        self.assertIn(f"articles/art_{art['id']}.json", self.store.tombstones())

    def test_article_local_delete_propagates(self):
        art = self._article("지울 기사")
        self.sync.sync()
        self.store.delete_article(art["id"], self.kim)
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["deleted_remote"], 1)
        self.assertTrue(self.mock.row("nd_articles", art["id"])["deleted"])

    def test_article_permissions_still_enforced(self):
        """클라우드 동기화 뒤에도 기자 삭제 규칙은 그대로다."""
        park = self.store.create_user("박기자", "2222")
        art = self._article("김기자 기사")
        with self.assertRaises(store_mod.PermissionDenied):
            self.store.delete_article(art["id"], {"id": park["id"], "name": "박기자", "role": "reporter"})

    # ------------------------------------------------------------ 큐시트
    def test_cuesheet_push_and_delete(self):
        art = self._article("큐시트 기사")
        admin = {"id": "admin", "name": "데스크", "role": "admin"}
        self.store.add_cue_item("2026-12-10", "news2", art["id"], admin)
        self.store.confirm_cuesheet("2026-12-10", "news2", admin)
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        row = self.mock.row("nd_cuesheets", "2026-12-10_news2")
        self.assertIsNotNone(row)
        self.assertEqual(row["news_id"], "news2")
        self.assertEqual(row["news_date"], "2026-12-10")
        self.assertTrue(row["locked"])
        self.assertEqual(row["data"]["status"], "confirmed")
        # 잠금 해제 후 삭제 → 클라우드 행도 사라진다
        self.store.unlock_cuesheet("2026-12-10", "news2", admin)
        self.store.delete_cuesheet("2026-12-10", "news2", admin)
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["deleted_remote"], 1)
        self.assertIsNone(self.mock.row("nd_cuesheets", "2026-12-10_news2"))

    # ------------------------------------------------------------ 공지/설정
    def test_notice_and_meta_roundtrip(self):
        admin = {"id": "admin", "name": "데스크", "role": "admin"}
        self.store.create_notice({"title": "브리핑", "body": "10:30", "pinned": True}, admin)
        self.store.update_settings({"channel_title": "UBC 뉴스", "read_cps": 5.5}, admin)
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        notices = self.mock.rows("nd_notices")
        self.assertEqual(len(notices), 1)
        self.assertTrue(notices[0]["pinned"])
        meta = {r["key"]: r for r in self.mock.rows("nd_meta")}
        for key in ("users", "programs", "admin", "settings"):
            self.assertIn(key, meta)
        self.assertEqual(meta["settings"]["data"]["channel_title"], "UBC 뉴스")
        self.assertEqual([u["name"] for u in meta["users"]["data"]["users"]], ["김기자"])
        self.assertNotIn("anon_key", json.dumps(meta["settings"]["data"], ensure_ascii=False))

        # 다른 기기가 뉴스 프로그램 이름을 바꿈 → 내려받기
        programs = dict(meta["programs"]["data"])
        later = (datetime.now(store_mod.KST) + timedelta(hours=1)).isoformat(timespec="seconds")
        programs["programs"] = [dict(p) for p in programs["programs"]]
        programs["programs"][0]["name"] = "모닝와이드 (외부)"
        programs["updated_at"] = later
        self.mock.tables["nd_meta"]["programs"] = {"key": "programs", "updated_at": later, "data": programs}
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        self.assertIn("모닝와이드 (외부)", [p["name"] for p in self.store.list_programs()])

    def test_new_user_from_cloud_can_login(self):
        """다른 기기(웹)에서 만든 기자 계정이 이 PC 에서도 그대로 로그인된다."""
        h, salt = auth.hash_secret("4444")
        later = (datetime.now(store_mod.KST) + timedelta(minutes=1)).isoformat(timespec="seconds")
        users = {"rev": 5, "updated_at": later,
                 "users": [{"id": "u_cloud1", "name": "최기자", "role": "reporter", "pin_hash": h,
                             "pin_salt": salt, "active": True, "created_at": later}]}
        self.mock.tables["nd_meta"]["users"] = {"key": "users", "updated_at": later, "data": users}
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        actor = self.store.verify_user_pin("최기자", "4444")
        self.assertEqual(actor["name"], "최기자")
        with self.assertRaises(store_mod.Unauthorized):
            self.store.verify_user_pin("최기자", "0000")

    def test_tombstone_not_resurrected(self):
        art = self._article("지운 기사")
        self.sync.sync()
        self.store.delete_article(art["id"], self.kim)
        self.sync.sync()
        # 클라우드에 아직 옛 행이 남아 있어도 되살아나지 않는다
        stale = {"id": art["id"], "title": art["title"], "updated_at": art["updated_at"],
                 "deleted": False, "data": art}
        self.mock.tables["nd_articles"][art["id"]] = stale
        result = self.sync.sync()
        self.assertTrue(result["ok"], result)
        self.assertIsNone(self.store.find_article_or_none(art["id"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
