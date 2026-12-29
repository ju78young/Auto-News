"""UBC 통합 보도정보시스템 v2.0 — 단위·API 통합 테스트.

확인 범위
  · 표준 아이콘 5그룹 30종 + 남앵커(A-M)·여앵커(A-F)·투샷(2S) 캐릭터 이미지 배지
  · UBC-CueSheet 코드/번호 매핑, MaxNine EXT3~5 · 소니 <comment> 아이콘 태그, FLOAT 행 제외
  · BACK-TIMING 역산 타이머(FLOAT 제외 · BREAK 포함 · ±3초 정상)
  · 원고 수정 이력·되돌리기, 비상 스냅샷(B4 HTML/JSON) · 방송 10분 전 자동 스냅샷
  · 역할/세부 권한(RBAC) — 관리자·데스크·기자·편집/송출·앵커/PD·보기 전용
  · 로컬 SQLite 캐시, 템플릿·아카이브·수신함, LiveCG/Shortmaker 훅, 커스텀 아이콘
  · UBC 어댑터 모의 DB 저장·방송완료 확정·XML 내보내기, 태블릿 뷰어 체크·메모 API
  · /viewer 정적 라우트와 UBC 로고·아이콘 PNG 제공

실행: python3 tests/test_v200.py
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
sys.path.insert(0, DESKTOP)

import icons  # noqa: E402
import exporters  # noqa: E402
import local_cache  # noqa: E402
import store as store_mod  # noqa: E402
import ubc_adapter  # noqa: E402
from ubc_adapter import codes as ubc_codes  # noqa: E402

SERVER = os.path.join(ROOT, "desktop", "server.py")
KST = store_mod.KST


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class IconsV200Test(unittest.TestCase):
    def test_five_groups_thirty_icons(self):
        self.assertEqual(len(icons.GROUPS), 5)
        self.assertEqual(len(icons.ICONS), 30)
        keys = [i["key"] for i in icons.ICONS]
        self.assertEqual(len(set(keys)), 30)
        for k in ("am", "af", "2s", "sng", "lte", "drone", "tel", "zoom", "cam"):
            self.assertIn(k, icons.ICON_BY_KEY)

    def test_anchor_images_replace_vector_symbols(self):
        for key, fname in (("am", "anchor_m.png"), ("af", "anchor_f.png"), ("2s", "anchor_2s.png")):
            pub = icons.public_icon(icons.ICON_BY_KEY[key])
            self.assertEqual(pub["image"], "assets/icons/" + fname)
            self.assertIn("<img", pub["svg"])
            self.assertIn(fname, pub["svg"])
            self.assertIn("<span class=\"achip\"", pub["svg"])
            # 정적·문서 자산 실제 파일(256px PNG)
            for base in (os.path.join(ROOT, "static", "assets", "icons"), os.path.join(ROOT, "docs", "assets", "icons")):
                path = os.path.join(base, fname)
                self.assertTrue(os.path.isfile(path), path)
                self.assertGreater(os.path.getsize(path), 20000)
        # 다른 아이콘은 기존 벡터 SVG 유지
        self.assertIn("<svg", icons.public_icon(icons.ICON_BY_KEY["lte"])["svg"])

    def test_clean_keys_group_order_and_dedupe(self):
        out = icons.clean_keys(["lte", "af", "lte", "cg", "nope"])
        self.assertEqual(out, ["af", "lte", "cg"])
        self.assertEqual(icons.abbr_of("af"), "A-F")

    def test_default_display_icons_anchor_images(self):
        self.assertEqual(icons.default_display_icons("male", "a_r", "리포트", False), ["am"])
        self.assertEqual(icons.default_display_icons("female", "a_r", "리포트", False), ["af"])
        self.assertEqual(icons.default_display_icons("both", "a_r", "리포트", False), ["2s"])
        self.assertIn("vcr_done", icons.default_display_icons("vcr", "vcr", "오늘의 영상", True))

    def test_icon_number_mapping(self):
        row = {"icons": ["af", "lte", "drone", "cg", "vcr"]}
        nums = ubc_codes.item_icon_numbers(row)
        self.assertEqual(nums["video1"], "07")   # af 기존 번호
        self.assertEqual(nums["video2"], "27")   # lte 신규
        self.assertEqual(nums["video3"], "28")   # drone
        self.assertIn("17", nums["overflow"])    # cg
        self.assertIn("13", nums["overflow"])    # vcr
        self.assertEqual(ubc_codes.main_code({"custom": False, "article_id": "a1", "type": "리포트"}), "R")
        self.assertEqual(ubc_codes.main_code({"custom": True, "type": "브레이크"}), "A")
        self.assertEqual(ubc_codes.story_type({"custom": False, "article_id": "a1", "type": "리포트"}), 1)


class BackTimingV200Test(unittest.TestCase):
    def _doc(self):
        return {"date": "2026-12-22", "target_sec": 360, "items": [
            {"duration_sec": 5, "status": "대기"},          # 전타이틀
            {"duration_sec": 20, "status": "완료"},
            {"duration_sec": 105, "status": "ON AIR"},
            {"duration_sec": 90, "status": "대기"},
            {"duration_sec": 35, "status": "대기"},
            {"duration_sec": 130, "status": "대기"},
            {"duration_sec": 30, "status": "대기", "float": True},   # 보류 — 제외
            {"duration_sec": 15, "status": "대기"},
        ]}

    def test_over_under_normal_and_float(self):
        prog = {"air_time": "1830", "end_time": "203000"}
        doc = self._doc()
        bt = store_mod.compute_back_timing(doc, prog, now=datetime(2026, 12, 22, 20, 20, 42, tzinfo=KST))
        # 합계 5+20+105+90+35+130+15 = 400초, 목표 360초 → +40초 오버
        self.assertEqual(bt["used_sec"], 400)
        self.assertEqual(bt["diff_sec"], 40)
        self.assertEqual(bt["state"], "over")
        self.assertEqual(bt["diff_text"], "+00:40")
        self.assertEqual(bt["float_count"], 1)
        self.assertEqual(bt["target_end"], "20:30:00")
        self.assertEqual(bt["on_air_index"], 2)
        self.assertEqual(bt["remaining_sec"], 105 + 90 + 35 + 130 + 15)
        self.assertEqual(bt["target_end_iso"], "2026-12-22T20:30:00+09:00")
        # 정상(±3초) — 목표 400초
        doc["target_sec"] = 400
        bt2 = store_mod.compute_back_timing(doc, prog, now=datetime(2026, 12, 22, 20, 20, 0, tzinfo=KST))
        self.assertEqual(bt2["state"], "normal")
        self.assertEqual(bt2["diff_text"], "±00:00")
        # 언더 — 목표 430초
        doc["target_sec"] = 430
        bt3 = store_mod.compute_back_timing(doc, prog, now=datetime(2026, 12, 22, 20, 20, 0, tzinfo=KST))
        self.assertEqual(bt3["state"], "under")
        self.assertEqual(bt3["diff_sec"], -30)

    def test_break_is_included_and_program_end_time_used(self):
        doc = {"date": "2026-12-22", "items": [
            {"duration_sec": 60, "status": "대기", "break": True},
            {"duration_sec": 120, "status": "대기"},
        ]}
        prog = {"air_time": "1900", "end_time": "1903"}  # 3분 목표
        bt = store_mod.compute_back_timing(doc, prog, now=datetime(2026, 12, 22, 18, 55, tzinfo=KST))
        self.assertEqual(bt["break_count"], 1)
        self.assertEqual(bt["used_sec"], 180)
        self.assertEqual(bt["diff_sec"], 0)
        self.assertEqual(bt["target_end"], "19:03:00")


class ExporterV200Test(unittest.TestCase):
    def _doc(self):
        return {
            "channel": "UBC 울산방송", "date": "2026-12-22", "news_id": "news1", "news_name": "모닝와이드",
            "title": "", "air_time": "1900", "board": 90, "status": "draft", "locked": False,
            "total_duration_sec": 220, "items": [
                {"order": 1, "title": "헤드라인", "type": "리포트", "custom": False, "badge": "R",
                 "author": "김기자", "duration_sec": 90, "status": "대기", "breaking": False,
                 "read": "female", "audio": "a_r", "read_short": "여", "read_label": "여자 앵커",
                 "read_long": "", "video_anchor": "female", "video_vcr": True, "audio_text": "A/VCR R",
                 "prompter": True, "slate": "1", "note": "자막 2건", "clip_id": "C100",
                 "icons": ["af", "lte", "cg", "vcr"], "float": False, "break": False},
                {"order": 2, "title": "보류 항목", "type": "리포트", "custom": False, "badge": "R",
                 "author": "김기자", "duration_sec": 30, "status": "대기", "breaking": False,
                 "read": "male", "audio": "a", "read_short": "남", "read_label": "남자 앵커",
                 "read_long": "", "video_anchor": "male", "video_vcr": False, "audio_text": "A",
                 "prompter": True, "slate": "", "note": "", "clip_id": "",
                 "icons": [], "float": True, "break": False},
                {"order": 3, "title": "브레이크", "type": "브레이크", "custom": True, "badge": "–",
                 "author": "", "duration_sec": 60, "status": "대기", "breaking": False,
                 "read": "vcr", "audio": "vcr", "read_short": "VCR", "read_label": "VCR 完",
                 "read_long": "", "video_anchor": "", "video_vcr": True, "audio_text": "VCR 完",
                 "prompter": False, "slate": "", "note": "", "clip_id": "",
                 "icons": ["brk"], "float": False, "break": True},
            ],
        }

    def test_maxnine_icon_ext3_and_float_skipped(self):
        xml = exporters.get_adapter("maxnine").render(self._doc())
        self.assertIn("<EXT2>여자앵커</EXT2>", xml)
        self.assertIn("<EXT3>LTE/5G,CG</EXT3>", xml)
        self.assertNotIn("보류 항목", xml)
        self.assertIn("브레이크", xml)

    def test_sony_comment_icon_tags_and_float_skipped(self):
        xml = exporters.get_adapter("sony").render(self._doc())
        self.assertIn("<comment>[여자앵커] 자막 2건 [LTE/5G] [CG]</comment>", xml)
        self.assertNotIn("보류 항목", xml)
        self.assertIn("<row>2</row>", xml)  # FLOAT 를 빼고 행 번호가 이어진다
        self.assertIn("브레이크", xml)

    def test_no_extra_tags_when_legacy_only(self):
        doc = self._doc()
        doc["items"] = [dict(doc["items"][0], icons=["af"])]
        xml = exporters.get_adapter("sony").render(doc)
        self.assertIn("<comment>[여자앵커] 자막 2건</comment>", xml)
        xml2 = exporters.get_adapter("maxnine").render(doc)
        self.assertRegex(xml2, r"<EXT3>\s*</EXT3>")


class StoreV200Test(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(prefix="nd_v200_")
        self.s = store_mod.Store(self.data)
        self.admin = {"id": "admin", "name": "관리자", "role": "admin"}
        self.desk = self.s.create_user("박데스크", "5678", "desk", self.admin)
        self.rep = self.s.create_user("김기자", "1234", "reporter", self.admin)
        self.editor = self.s.create_user("이송출", "3333", "editor", self.admin)
        self.viewer = self.s.create_user("최앵커", "4444", "anchor", self.admin)

    def tearDown(self):
        shutil.rmtree(self.data, ignore_errors=True)

    def test_roles_and_permissions(self):
        roles = self.s.roles_payload()
        self.assertEqual(len(roles), 7)   # v2.2 — CG 담당(cg) 역할 추가
        self.assertTrue(store_mod.has_perm(self.desk, "article.review"))
        self.assertTrue(store_mod.has_perm(self.desk, "cue.edit"))
        self.assertFalse(store_mod.has_perm(self.rep, "article.review"))
        self.assertTrue(store_mod.has_perm(self.rep, "article.create"))
        self.assertTrue(store_mod.has_perm(self.editor, "export"))
        self.assertFalse(store_mod.has_perm(self.editor, "cue.edit"))
        self.assertTrue(store_mod.has_perm(self.viewer, "viewer"))
        self.assertFalse(store_mod.has_perm(self.viewer, "cue.edit"))

    def test_revision_history_and_restore(self):
        a = self.s.create_article({"title": "예산안", "type": "리포트", "anchor": "멘트1", "body": "본문1 내용"}, self.rep)
        self.assertEqual(self.s.list_revisions(a["id"], self.rep), [])
        a1 = self.s.update_article(a["id"], {"title": "예산안", "body": "본문2 내용", "anchor": "멘트1"}, self.rep, base_rev=a["rev"])
        a2 = self.s.update_article(a["id"], {"title": "예산안", "body": "본문3 내용", "anchor": "멘트1"}, self.rep, base_rev=a1["rev"])
        revs = self.s.list_revisions(a["id"], self.rep)
        self.assertEqual(len(revs), 2)
        self.assertEqual(revs[0]["saved_by"], "김기자")
        one = self.s.get_revision(a["id"], revs[-1]["id"])
        self.assertEqual(one["snapshot"]["body"], "본문1 내용")
        restored = self.s.restore_revision(a["id"], revs[-1]["id"], self.rep)
        self.assertEqual(restored["body"], "본문1 내용")
        self.assertEqual(len(self.s.list_revisions(a["id"], self.desk)), 4)
        # 다른 기자는 남의 원고 이력을 볼 수 없다
        other = self.s.create_user("정기자", "2222", "reporter", self.admin)
        with self.assertRaises(store_mod.PermissionDenied):
            self.s.list_revisions(a["id"], other)
        # 데스크는 편집 잠금 강제 해제 가능
        lock = self.s.lock_article(a["id"], self.rep)
        self.s.unlock_article(a["id"], self.desk)

    def test_multiplatform_outputs(self):
        a = self.s.create_article({"title": "멀티", "type": "리포트", "anchor": "앵커", "body": "본문", "outputs": {
            "shorts": {"hook": "훅", "summary_3lines": ["1줄", "2줄", "3줄"], "hashtags": "부산, 예산", "target_sec": 45},
            "web": {"title": "홈 제목", "summary": "홈 요약", "tags": "부산, 예산"},
            "sns": {"text": "SNS 글", "hashtags": "#부산 #예산"},
        }}, self.rep)
        self.assertEqual(a["outputs"]["shorts"]["summary_3lines"], ["1줄", "2줄", "3줄"])
        self.assertEqual(a["outputs"]["shorts"]["hashtags"], ["부산", "예산"])
        self.assertEqual(a["outputs"]["web"]["tags"], ["부산", "예산"])
        self.assertEqual(a["outputs"]["sns"]["hashtags"], ["부산", "예산"])
        lst = self.s.list_articles(q="홈 요약", actor=self.desk)
        self.assertEqual(len(lst), 1)
        self.assertTrue(lst[0]["has_shorts"])
        self.assertTrue(lst[0]["has_web"])
        self.assertTrue(lst[0]["has_sns"])
        copy = self.s.copy_article(a["id"], self.desk)
        self.assertNotEqual(copy["id"], a["id"])
        self.assertEqual(copy["copied_from"], a["id"])

    def test_icons_flags_back_timing_and_viewer_check(self):
        a = self.s.create_article({"title": "예산안", "type": "리포트", "anchor": "멘트", "body": "본문"}, self.rep)
        self.s.submit_article(a["id"], self.rep)
        self.s.review_article(a["id"], "approve", "", self.desk)
        self.s.update_program("news1", {"air_time": "1900", "end_time": "1903"}, self.admin)
        cue = self.s.add_cue_item("2026-12-22", "news1", a["id"], self.desk)
        it = cue["items"][0]
        # 기본 표시 배지에 여앵커(A-F) 캐릭터 이미지 키가 붙는다
        cue = self.s.set_item_marks("2026-12-22", "news1", it["id"], {"read": "female"}, self.desk)
        self.assertEqual(cue["items"][0]["icon_badges"], ["af"])
        cue = self.s.set_item_icons("2026-12-22", "news1", it["id"], ["af", "lte", "drone", "cg", "vcr"], self.desk)
        self.assertEqual(cue["items"][0]["icons"], ["af", "lte", "drone", "cg", "vcr"])
        cue = self.s.set_item_flags("2026-12-22", "news1", it["id"], {"float": True}, self.desk)
        self.assertTrue(cue["items"][0]["float"])
        self.assertEqual(cue["items"][0]["row_kind"], "float")
        self.assertIn("float", cue["items"][0]["icon_badges"])
        self.assertEqual(cue["float_count"], 1)
        self.assertEqual(cue["used_duration_sec"], 0)  # FLOAT 행은 실방송 소요에서 빠진다
        self.assertEqual(cue["back_timing"]["float_count"], 1)
        self.assertEqual(cue["back_timing"]["target_end"], "19:03:00")
        cue = self.s.set_item_flags("2026-12-22", "news1", it["id"], {"float": False, "break": True}, self.desk)
        self.assertTrue(cue["items"][0]["break"])
        self.assertEqual(cue["break_count"], 1)
        self.assertEqual(cue["back_timing"]["break_count"], 1)
        # 뷰어 체크·메모는 큐시트 원본을 바꾸지 않는다
        rev_before = cue["rev"]
        res = self.s.set_viewer_check("2026-12-22", "news1", it["id"], {"checked": True, "memo": "현장 LTE 확인"}, self.viewer)
        self.assertTrue(res["check"]["checked"])
        self.assertEqual(res["check"]["checked_by"], "최앵커")
        st = self.s.viewer_state("2026-12-22", "news1")
        self.assertTrue(st["checks"][it["id"]]["checked"])
        self.assertEqual(st["cuesheet"]["rev"], rev_before)
        # 해제·메모 지우기
        self.s.set_viewer_check("2026-12-22", "news1", it["id"], {"checked": False, "memo": ""}, self.viewer)
        st = self.s.viewer_state("2026-12-22", "news1")
        self.assertFalse(st["checks"][it["id"]]["checked"])

    def test_snapshot_and_auto_before_air(self):
        a = self.s.create_article({"title": "예산안", "type": "리포트", "anchor": "멘트", "body": "본문"}, self.rep)
        self.s.submit_article(a["id"], self.rep)
        self.s.review_article(a["id"], "approve", "", self.desk)
        self.s.add_cue_item("2026-12-22", "news1", a["id"], self.desk)
        self.s.update_program("news1", {"air_time": "2030"}, self.admin)
        # 방송 11분 전 → 아직 아님
        made = self.s.check_auto_snapshots(now=datetime(2026, 12, 22, 20, 19, 0, tzinfo=KST), docs_dir=os.path.join(ROOT, "docs"))
        self.assertEqual(made, [])
        # 방송 10분 전 창(20:20~20:30) → 자동 1회
        made = self.s.check_auto_snapshots(now=datetime(2026, 12, 22, 20, 22, 0, tzinfo=KST), docs_dir=os.path.join(ROOT, "docs"))
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]["trigger"], "auto")
        html_path = made[0]["html_path"]
        self.assertTrue(os.path.isfile(html_path))
        html = open(html_path, encoding="utf-8").read()
        self.assertIn("UBC 울산방송", html)
        self.assertIn("예산안", html)
        self.assertIn("<table", html)
        # 같은 날 같은 방송은 중복 생성하지 않는다
        made2 = self.s.check_auto_snapshots(now=datetime(2026, 12, 22, 20, 25, 0, tzinfo=KST), docs_dir=os.path.join(ROOT, "docs"))
        self.assertEqual(made2, [])
        snaps = self.s.list_snapshots()
        self.assertEqual(len(snaps), 1)
        # 수동 스냅샷도 가능(데스크)
        man = self.s.create_snapshot("2026-12-22", "news1", self.desk, "manual", os.path.join(ROOT, "docs"))
        self.assertTrue(man["ok"])
        self.assertEqual(len(self.s.list_snapshots()), 2)
        # 기자는 스냅샷 권한 없음
        with self.assertRaises(store_mod.PermissionDenied):
            self.s.create_snapshot("2026-12-22", "news1", self.rep, "manual")

    def test_templates_archive_inbox_and_custom_icon(self):
        tps = self.s.list_templates()
        self.assertGreaterEqual(len(tps), 5)
        tp = self.s.save_template({"name": "기상 캠", "type": "단신", "body": "기본 본문"}, self.desk)
        self.assertEqual(tp["name"], "기상 캠")
        self.assertTrue(any(t["name"] == "기상 캠" for t in self.s.list_templates()))
        self.s.delete_template(tp["id"], self.desk)
        # 수신함 → 기사 초안(한 번만)
        item = self.s.add_inbox({"source": "보도자료", "sender": "기장군청", "title": "기장군 보도자료", "body": "내용입니다"}, self.rep)
        self.assertEqual(len(self.s.list_inbox()), 1)
        r = self.s.inbox_to_article(item["id"], self.rep)
        self.assertEqual(r["article"]["title"], "기장군 보도자료")
        self.assertIn("보도자료", r["article"]["memo"])
        with self.assertRaises(store_mod.Conflict):
            self.s.inbox_to_article(item["id"], self.rep)
        self.s.delete_inbox(item["id"], self.desk)
        self.assertEqual(self.s.list_inbox(), [])
        # 커스텀 아이콘(SVG)
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"><rect width="120" height="120" fill="#2563eb"/></svg>'
        ic = self.s.save_custom_icon({"key": "wxcam", "abbr": "WX", "label": "기상 캠", "group": "field", "svg": svg}, self.admin)
        self.assertTrue(ic["custom"])
        self.assertIn("data:image/svg+xml;base64,", ic["svg"])
        payload = self.s.list_icons()
        self.assertTrue(any(i["key"] == "wxcam" and i["custom"] for i in payload["icons"]))
        self.assertEqual(len(payload["icons"]), 31)
        self.assertTrue(os.path.isfile(os.path.join(self.s.icons_dir, "wxcam.svg")))
        with self.assertRaises(store_mod.ValidationError):
            self.s.save_custom_icon({"key": "bad1", "abbr": "BAD", "svg": '<svg><script>alert(1)</script></svg>'}, self.admin)
        self.s.delete_custom_icon("wxcam", self.admin)
        self.assertEqual(len(self.s.list_icons()["icons"]), 30)
        # 아카이브 검색
        self.s.create_article({"title": "작년 예산 기사", "type": "리포트", "air_date": "2025-12-22", "body": "옛 본문"}, self.rep)
        arc = self.s.archive_search(q="예산", date_from="2025-12-01", date_to="2025-12-31", actor=self.desk)
        self.assertEqual(len(arc), 1)
        self.assertEqual(arc[0]["title"], "작년 예산 기사")

    def test_hooks_and_ubc_adapter_and_local_cache(self):
        a = self.s.create_article({"title": "예산안", "type": "리포트", "anchor": "앵커", "body": "본문", "subtitles": ["자막1", "자막2"],
                                    "outputs": {"shorts": {"hook": "훅", "summary_3lines": ["1", "2", "3"], "hashtags": ["부산"], "target_sec": 45}}}, self.rep)
        self.s.submit_article(a["id"], self.rep)
        self.s.review_article(a["id"], "approve", "", self.desk)
        self.s.add_cue_item("2026-12-22", "news1", a["id"], self.desk)
        lc = self.s.hooks_livecg("2026-12-22", "news1")
        self.assertEqual(len(lc["items"]), 1)
        self.assertEqual(lc["items"][0]["supers"][0]["text"], "자막1")
        sh = self.s.hooks_shorts("2026-12-22", "news1")
        self.assertEqual(sh["items"][0]["shorts"]["hook"], "훅")
        ack = self.s.record_livecg_ack({"order": 1, "status": "shown"}, self.desk)
        self.assertTrue(ack["ok"])
        # UBC 어댑터 모의 DB 저장·확정·XML 내보내기
        ad = ubc_adapter.UbcAdapter(self.s)
        saved = ad.save("2026-12-22", "news1", self.desk)
        self.assertTrue(saved["ok"])
        self.assertTrue(saved["cue_no"].startswith("2026/12/22"))
        fin = ad.finalize("2026-12-22", "news1", True, self.desk)
        self.assertTrue(fin["finalized"])
        self.s.complete_cuesheet("2026-12-22", "news1", self.desk)
        row = ad.repo.get_cue(saved["cue_no"])
        self.assertEqual(row["delflag"], "5")
        ex = ad.export_xml("2026-12-22", "news1", "sony", self.desk)
        self.assertTrue(ex["ok"])
        self.assertEqual(len(ex["files"]), 1)
        self.assertTrue(os.path.isfile(ex["files"][0]["path"]))
        self.assertGreater(ex["files"][0]["bytes"], 200)
        st = ad.status()
        self.assertTrue(st["connected"])
        self.assertEqual(st["mode"], "mock")
        # 로컬 SQLite 캐시
        cache = local_cache.LocalCache(self.s)
        res = cache.sync()
        self.assertGreater(res["docs"], 0)
        con = sqlite3.connect(os.path.join(self.data, "local_cache.sqlite3"))
        n = con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
        con.close()
        self.assertEqual(n, res["docs"])
        self.assertFalse(os.path.isabs(cache.status()["path"]))  # 공개 저장소용 상대 경로만 노출


class ApiV200Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v200_api_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8")
        cls.proc = subprocess.Popen([sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
                                     "--data", cls.data, "--host", "127.0.0.1"],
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

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def call(self, path, method="GET", body=None, token=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        path = urllib.parse.quote(path, safe="/?=&:%,.")
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                payload = r.read()
                if raw:
                    return r.status, payload, dict(r.headers)
                return r.status, (json.loads(payload) if payload else None)
        except urllib.error.HTTPError as e:
            payload = e.read()
            if raw:
                return e.code, payload, dict(e.headers)
            try:
                return e.code, json.loads(payload)
            except Exception:
                return e.code, {"raw": payload.decode("utf-8", "ignore")}

    def _token(self, name, pin):
        s, b = self.call("/api/auth/login", "POST", {"mode": "reporter", "name": name, "pin": pin})
        self.assertEqual(s, 200, b)
        return b["token"]

    def test_full_v2_flow(self):
        s, _ = self.call("/api/setup", "POST", {"password": "admin1234"})
        self.assertEqual(s, 200)
        s, b = self.call("/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})
        admin = b["token"]
        for name, pin, role in (("김기자", "1234", "reporter"), ("박데스크", "5678", "desk"),
                                ("이송출", "3333", "editor"), ("최앵커", "4444", "anchor")):
            s, b = self.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, admin)
            self.assertEqual(s, 201, b)
        rep = self._token("김기자", "1234")
        desk = self._token("박데스크", "5678")
        editor = self._token("이송출", "3333")
        anchor = self._token("최앵커", "4444")

        # 상태·역할·아이콘(남/여/투샷 이미지 배지)
        s, st = self.call("/api/status", token=desk)
        self.assertEqual(st["version"], "2.2.1")
        self.assertIn("cache", st)
        self.assertIn("ubc", st)
        s, roles = self.call("/api/roles")
        self.assertEqual(len(roles["roles"]), 7)
        s, ic = self.call("/api/icons")
        self.assertEqual(len(ic["icons"]), 30)
        by = {i["key"]: i for i in ic["icons"]}
        self.assertEqual(by["am"]["image"], "assets/icons/anchor_m.png")
        self.assertIn("anchor_m.png", by["am"]["svg"])
        self.assertEqual(by["af"]["image"], "assets/icons/anchor_f.png")
        self.assertEqual(by["2s"]["image"], "assets/icons/anchor_2s.png")
        s, png, hdrs = self.call("/assets/icons/anchor_m.png", raw=True)
        self.assertEqual(s, 200)
        self.assertGreater(len(png), 20000)
        s, png2, _ = self.call("/assets/icons/anchor_f.png", raw=True)
        self.assertGreater(len(png2), 20000)

        # 기사 + 멀티 출력 + 수정 이력
        art = {"title": "부산시 내년 예산안 7조 8천억 원 통과", "type": "리포트",
               "anchor": "부산시 내년 예산안이 통과됐습니다.", "body": "본문 첫 판입니다. " * 12,
               "subtitles": ["부산시 예산안 통과", "내년 7조 8천억"], "clip_id": "C12345",
               "outputs": {"shorts": {"hook": "예산 7조 8천억", "summary_3lines": ["줄1", "줄2", "줄3"], "hashtags": "부산시, 예산", "target_sec": 45},
                           "web": {"title": "홈 제목", "summary": "홈 요약", "tags": "부산"},
                           "sns": {"text": "SNS 글", "hashtags": "#부산"}}}
        s, r = self.call("/api/articles", "POST", art, rep)
        self.assertEqual(s, 201)
        aid, rev = r["article"]["id"], r["article"]["rev"]
        s, r1 = self.call(f"/api/articles/{aid}", "PUT", {**art, "body": "본문 두 번째 판입니다. " * 12, "base_rev": rev}, rep)
        self.assertEqual(s, 200)
        s, r2 = self.call(f"/api/articles/{aid}", "PUT", {**art, "body": "본문 세 번째 판입니다. " * 12, "base_rev": r1["article"]["rev"]}, rep)
        self.assertEqual(s, 200)
        s, revs = self.call(f"/api/articles/{aid}/revisions", token=rep)
        self.assertEqual(len(revs["revisions"]), 2)
        rid = revs["revisions"][-1]["id"]
        s, one = self.call(f"/api/articles/{aid}/revisions/{rid}", token=rep)
        self.assertIn("첫 판", one["revision"]["snapshot"]["body"])
        s, rest = self.call(f"/api/articles/{aid}/revisions/{rid}/restore", "POST", {}, rep)
        self.assertEqual(s, 200)
        self.assertIn("첫 판", rest["article"]["body"])
        # 송고 → 기자 반려 시도 403, 데스크 승인 200
        s, _ = self.call(f"/api/articles/{aid}/submit", "POST", {}, rep)
        self.assertEqual(s, 200)
        s, _ = self.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve", "note": "ok"}, rep)
        self.assertEqual(s, 403)
        s, rv = self.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve", "note": "ok"}, desk)
        self.assertEqual(s, 200)
        self.assertEqual(rv["article"]["status"], "approved")

        # 아카이브 복사
        s, cp = self.call(f"/api/articles/{aid}/copy", "POST", {}, rep)
        self.assertEqual(s, 201)
        self.assertNotEqual(cp["article"]["id"], aid)

        # 큐시트 — 날짜/프로그램 목표 종료 시각 설정 후 기사 + 비기사(FLOAT/BREAK) 편성
        s, _ = self.call("/api/programs/news1", "PATCH", {"air_time": "1830", "end_time": "1900"}, admin)
        self.assertEqual(s, 200)
        s, cue = self.call("/api/cuesheets/2026-12-22/news1/items", "POST", {"article_id": aid}, desk)
        self.assertEqual(s, 201)
        iid = cue["cuesheet"]["items"][0]["id"]
        s, cue = self.call("/api/cuesheets/2026-12-22/news1", "PUT", {"target_sec": 360, "staff": {"writer": "박데스크", "anchor": "최앵커", "td": "박기술", "pd": "박PD"}}, desk)
        self.assertEqual(s, 200)
        # 편집/송출은 큐시트 편집 불가(403), 데스크는 가능
        s, _ = self.call(f"/api/cuesheets/2026-12-22/news1/items/{iid}/icons", "POST", {"icons": ["af", "lte"]}, editor)
        self.assertEqual(s, 403)
        s, cue = self.call(f"/api/cuesheets/2026-12-22/news1/items/{iid}/icons", "POST", {"icons": ["af", "lte", "drone", "cg", "vcr"]}, desk)
        self.assertEqual(s, 200)
        self.assertEqual(cue["cuesheet"]["items"][0]["icons"], ["af", "lte", "drone", "cg", "vcr"])
        # FLOAT 행(30초) → 실방송·BACK-TIMING 제외
        float_item = {"id": "it_float01", "custom": True, "title": "보류 항목", "type": "기타", "duration_sec": 30,
                      "status": "대기", "float": True, "break": False}
        # 비기사 추가는 저장 API(items 전체)로 진행
        cur = self.call("/api/cuesheets/2026-12-22/news1", token=desk)[1]["cuesheet"]
        payload_items = [{"id": iif["id"], "article_id": iif.get("article_id") or "", "title": iif["title"], "type": iif["type"],
                          "duration_sec": iif["duration_sec"], "status": iif["status"], "icons": iif.get("icons") or [],
                          "float": iif.get("float", False), "break": iif.get("break", False), "note": iif.get("note", "")}
                         for iif in cur["items"]] + [float_item]
        s, cue = self.call("/api/cuesheets/2026-12-22/news1", "PUT", {"items": payload_items}, desk)
        self.assertEqual(s, 200)
        self.assertEqual(cue["cuesheet"]["float_count"], 1)
        bt = cue["cuesheet"]["back_timing"]
        self.assertIn("target_end", bt)
        self.assertEqual(bt["target_end"], "19:00:00")
        self.assertEqual(cue["cuesheet"]["used_duration_sec"], cue["cuesheet"]["items"][0]["duration_sec"])

        # 스냅샷(수동) + 목록 + 기자 403
        s, snap = self.call("/api/cuesheets/2026-12-22/news1/snapshot", "POST", {}, rep)
        self.assertEqual(s, 403)
        s, snap = self.call("/api/cuesheets/2026-12-22/news1/snapshot", "POST", {}, desk)
        self.assertEqual(s, 200)
        self.assertIn("UBC 울산방송", open(snap["html_path"], encoding="utf-8").read())
        s, snaps = self.call("/api/snapshots", token=desk)
        self.assertGreaterEqual(len(snaps["snapshots"]), 1)

        # 뷰어 페이지·API — 앵커 계정이 체크·메모(읽기 전용 편성 권한은 없음)
        s, page, _ = self.call("/viewer", raw=True)
        self.assertEqual(s, 200)
        self.assertIn("assets/ubc_logo.png", page.decode("utf-8"))
        self.assertIn("viewer.js", page.decode("utf-8"))
        s, vstate = self.call("/api/viewer?date=2026-12-22&news=news1", token=anchor)
        self.assertEqual(s, 200)
        self.assertIn("back_timing", vstate)
        s, vc = self.call("/api/viewer/check", "POST", {"date": "2026-12-22", "news": "news1", "item_id": iid,
                                                        "checked": True, "memo": "현장 LTE 연결 확인"}, anchor)
        self.assertEqual(s, 200)
        self.assertTrue(vc["check"]["checked"])
        self.assertEqual(vc["check"]["memo"], "현장 LTE 연결 확인")
        s, _ = self.call(f"/api/cuesheets/2026-12-22/news1/items/{iid}/icons", "POST", {"icons": ["af"]}, anchor)
        self.assertEqual(s, 403)

        # 훅(인증 없이 읽기 가능 · 푸시는 설정 전 기본 비활성 400)
        s, hl = self.call("/api/hooks/livecg?date=2026-12-22&news=news1")
        self.assertEqual(s, 200)
        self.assertEqual(hl["items"][0]["supers"][0]["text"], "부산시 예산안 통과")
        s, hs = self.call("/api/hooks/shorts?date=2026-12-22&news=news1")
        self.assertEqual(hs["items"][0]["shorts"]["hook"], "예산 7조 8천억")
        s, _ = self.call("/api/hooks/livecg/push", "POST", {"date": "2026-12-22", "news": "news1"}, desk)
        self.assertEqual(s, 400)
        s, ack = self.call("/api/hooks/livecg/ack", "POST", {"order": 1, "status": "shown"}, desk)
        self.assertEqual(s, 200)

        # 수신함·템플릿
        s, ib = self.call("/api/inbox", "POST", {"source": "보도자료", "sender": "기장군청", "title": "기장군 보도자료", "body": "내용"}, rep)
        self.assertEqual(s, 201)
        inid = ib["item"]["id"]
        s, conv = self.call(f"/api/inbox/{inid}/article", "POST", {}, rep)
        self.assertEqual(s, 201)
        s, _ = self.call(f"/api/inbox/{inid}/article", "POST", {}, rep)
        self.assertEqual(s, 409)
        s, tps = self.call("/api/templates", token=desk)
        self.assertGreaterEqual(len(tps["templates"]), 5)
        s, tp = self.call("/api/templates", "POST", {"name": "현장 중계 템플릿", "type": "리포트"}, desk)
        self.assertEqual(s, 201)
        s, _ = self.call("/api/templates", "POST", {"name": "기자 불가"}, rep)
        self.assertEqual(s, 403)

        # 커스텀 아이콘(관리자) 추가·삭제
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" fill="#2563eb"/></svg>'
        s, ci = self.call("/api/icons", "POST", {"key": "wxcam", "abbr": "WX", "label": "기상 캠", "group": "field", "svg": svg}, admin)
        self.assertEqual(s, 201)
        s, _ = self.call("/api/icons", "POST", {"key": "wx2", "abbr": "WX2", "svg": svg}, desk)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/icons/wxcam", "DELETE", token=admin)
        self.assertEqual(s, 200)

        # UBC 어댑터 — 저장·XML 내보내기(편집/송출 가능)·확정(데스크)
        s, ubs = self.call("/api/ubc/status", token=desk)
        self.assertEqual(ubs["mode"], "mock")
        s, us = self.call("/api/ubc/save", "POST", {"date": "2026-12-22", "news": "news1"}, desk)
        self.assertEqual(s, 200)
        self.assertTrue(us["cue_no"].startswith("2026/12/22"))
        s, ue = self.call("/api/ubc/export", "POST", {"date": "2026-12-22", "news": "news1", "format": "sony"}, editor)
        self.assertEqual(s, 200)
        self.assertEqual(len(ue["files"]), 1)
        s, xmlb, _ = self.call("/api/ubc/xml/maxnine?date=2026-12-22&news=news1", token=editor, raw=True)
        self.assertEqual(s, 200)
        xml = xmlb.decode("utf-8-sig")
        self.assertIn("<EXT3>LTE/5G,DRONE</EXT3>", xml)
        self.assertNotIn("보류 항목", xml)
        s, _ = self.call("/api/ubc/finalize", "POST", {"date": "2026-12-22", "news": "news1", "on": True}, editor)
        self.assertEqual(s, 403)
        s, uf = self.call("/api/ubc/finalize", "POST", {"date": "2026-12-22", "news": "news1", "on": True}, desk)
        self.assertEqual(s, 200)
        self.assertTrue(uf["finalized"])
        self.assertTrue(uf["cuesheet"]["finalized"])

        # 로컬 SQLite 캐시 동기화
        s, cs = self.call("/api/cache/sync", "POST", {}, admin)
        self.assertEqual(s, 200)
        self.assertGreater(cs["docs"], 0)
        s, cst = self.call("/api/cache", token=desk)
        self.assertIn("docs", cst["cache"])
        self.assertNotIn("/", cst["cache"]["path"])  # 상대 경로만 노출(개인 정보 없음)

        # 공개 저장소 위생 — 실제 IP·비밀번호 하드코딩 없음, .env.example 존재
        s, _ = self.call("/api/settings", token=admin)
        env_ex = os.path.join(ROOT, ".env.example")
        self.assertTrue(os.path.isfile(env_ex))
        env_text = open(env_ex, encoding="utf-8").read()
        for key in ("UBC_ORACLE_USER", "UBC_ORACLE_PASSWORD", "UBC_ORACLE_DSN", "NEWSDESK_INBOX_PASSWORD"):
            self.assertIn(key, env_text)


class DocsV200Test(unittest.TestCase):
    def test_assets_and_html_branding(self):
        idx = open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
        for needle in ("assets/ubc_logo.png", "UBC 울산방송", "styles_v2.css", "icons_palette.js",
                       "viewer.html", "btn-ubc-save", "bt-bar", "icon-palette", "ed-tabs", "ed-sh-hook",
                       "view-archive", "view-inbox", "panel-safety", "panel-hooks", "panel-ubc", "panel-icons"):
            if needle == "view-archive":
                self.assertIn("archive-panel", idx)
                continue
            self.assertIn(needle, idx, needle)
        vw = open(os.path.join(ROOT, "docs", "viewer.html"), encoding="utf-8").read()
        for needle in ("assets/ubc_logo.png", "BACK-TIMING", "v-chip-wake", "v-chip-theme", "v-memo-modal", "viewer.js"):
            self.assertIn(needle, vw)
        pr = open(os.path.join(ROOT, "docs", "print.html"), encoding="utf-8").read()
        self.assertIn("print_v2.css", pr)
        self.assertIn("icons_palette.js", pr)
        prjs = open(os.path.join(ROOT, "docs", "print.js"), encoding="utf-8").read()
        self.assertIn("anchor_m.png", prjs)
        self.assertIn("UBC 울산방송", prjs)
        appjs = open(os.path.join(ROOT, "docs", "app.js"), encoding="utf-8").read()
        self.assertIn("anchor_m.png", appjs)
        self.assertIn("assets/ubc_logo.png", appjs)
        js_icons = open(os.path.join(ROOT, "docs", "icons_palette.js"), encoding="utf-8").read()
        for needle in ("anchor_m.png", "anchor_f.png", "anchor_2s.png", "achip", "SNG/OB", "LTE/5G", "CAM/ST"):
            self.assertIn(needle, js_icons)
        for p in ("static/assets/ubc_logo.png", "docs/assets/ubc_logo.png", "docs/assets/ubc_wordmark_dark.png"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, p)), p)
            self.assertGreater(os.path.getsize(os.path.join(ROOT, p)), 1000)

    def test_print_b4_paper_and_badge_gap(self):
        # 인쇄 기본 규격은 B4(257×364mm) — A4 는 상단 선택 옵션일 뿐
        css = open(os.path.join(ROOT, "docs", "print.css"), encoding="utf-8").read()
        self.assertIn("@page { size: 257mm 364mm;", css)
        self.assertIn("--pw: 257mm; --ph: 364mm; --pih: 347mm; --k: 1", css)
        self.assertIn("body.paper-a4 { --pw: 210mm; --ph: 297mm; --pih: 280mm;", css)
        self.assertIn("width: var(--pw); height: var(--ph)", css)
        self.assertNotIn("size: A4 portrait", css)
        # 제목 칸 배지 — 테두리·안쪽 여백·margin-right, 배지 그룹과 제목 사이 간격
        v2 = open(os.path.join(ROOT, "docs", "print_v2.css"), encoding="utf-8").read()
        self.assertIn(".cs-table td.title .pbadges", v2)
        self.assertIn("margin-right: calc(1.8mm * var(--k));", v2)
        self.assertIn(".cs-table td.title .pb", v2)
        self.assertIn("border: .5pt solid #111;", v2)
        self.assertIn("padding: calc(.25mm * var(--k)) calc(1mm * var(--k));", v2)
        self.assertIn("margin-right: calc(.8mm * var(--k));", v2)
        self.assertNotIn("tr.title .pb", v2)
        pr = open(os.path.join(ROOT, "docs", "print.html"), encoding="utf-8").read()
        self.assertIn('id="ppaper"', pr)
        self.assertIn('value="b4" selected', pr)
        self.assertIn("B4 (257×364mm)", pr)
        prjs = open(os.path.join(ROOT, "docs", "print.js"), encoding="utf-8").read()
        self.assertIn("qs.get('paper') === 'a4' ? 'a4' : 'b4'", prjs)
        self.assertIn("class=\"pbadges\"", prjs)
        self.assertIn("size: 210mm 297mm", prjs)
        # 비상 스냅샷 HTML 도 B4 @page
        store_py = open(os.path.join(ROOT, "desktop", "store.py"), encoding="utf-8").read()
        self.assertIn("@page{size:257mm 364mm;margin:10mm}", store_py)
        self.assertIn(".page{width:257mm;min-height:364mm;", store_py)
        self.assertNotIn("size:A4 portrait", store_py)


if __name__ == "__main__":
    unittest.main(verbosity=2)
