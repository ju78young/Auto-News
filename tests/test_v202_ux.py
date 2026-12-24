# -*- coding: utf-8 -*-
"""v2.0.2 UX·연동 개선 회귀 테스트.

확인 범위
  · 기사 작성 → 데스크 확인 → 큐시트 편성 → 프롬프터 낭독 흐름의 데이터 정합성
  · 5,000자 이상 긴 원고 저장·재열기·큐시트/프롬프터 원고 무손실(절단 금지)
  · 줄바꿈·문단 유지
  · 기사 수정(제목·앵커·본문·자막·클립·소요·속보) → 큐시트 사본·프롬프터 즉시 반영(content_sig)
  · 기사 교체 시 이전 원고 잔류 금지, 삭제·반려 상태 표시 정책
  · 날짜·뉴스 프로그램이 정확히 일치하는 큐시트만 반환
  · 권한별 열람 제한 유지(앵커: 프롬프터는 가능, 기사 본문 API 는 403)
  · 기존 큐시트(원고 사본 없는 옛 형식) 데이터 비손상·하위 호환

실행: python3 -m pytest tests/test_v202_ux.py -q
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
import sys
sys.path.insert(0, DESKTOP)

import store as store_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "관리자", "role": "admin"}
DATE = "2026-12-22"
LONG_LINES = [
    "중앙동 시민공원 인근 주민들이 겨울철 안전 점검을 요구했습니다.",
    "시는 다음 주부터 보도블록과 가로등을 일제히 점검한다고 밝혔습니다.",
    "",
    "   들여쓰기와 빈 줄도 원고 그대로 보존되어야 합니다.   ",
]
LONG_BODY = "\n".join(LONG_LINES * 90)   # 5,000자 이상


class StoreSyncUxTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_ux_")
        self.s = store_mod.Store(self.dir)
        self.rep = self.s.create_user("김기자", "1234", "reporter", ADMIN)
        self.kim = {"id": self.rep["id"], "name": self.rep["name"], "role": "reporter"}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _article(self, title="시험 기사", type_="리포트", **extra):
        body = {"title": title, "type": type_, "anchor": "앵커 멘트입니다.",
                "body": "본문 첫 줄입니다.\n둘째 줄입니다.", "air_date": DATE,
                "subtitles": ["자막 하나", "자막 둘"], "clip_id": "1211_1R_01.mp4"}
        body.update(extra)
        return self.s.create_article(body, self.kim)

    # ── 긴 원고: 저장·재열기·큐시트·프롬프트 무손실 ──
    def test_01_long_article_5000_chars_roundtrip_without_truncation(self):
        self.assertGreater(len(LONG_BODY), 5000)
        art = self._article(title="긴 원고 시험", body=LONG_BODY, anchor="긴 앵커 멘트\n두 번째 줄")
        again = self.s.get_article(art["id"])
        self.assertEqual(again["body"], LONG_BODY)
        self.assertEqual(again["anchor"], "긴 앵커 멘트\n두 번째 줄")
        self.assertEqual(again["body"].count("\n"), LONG_BODY.count("\n"))   # 줄바꿈·빈 줄 동일
        self.assertEqual(len(again["body"]), len(LONG_BODY))                 # 절단 없음

        cue = self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        row = cue["items"][0]
        self.assertEqual(row["body"], LONG_BODY)          # 편성 시 본문 사본도 전체 저장
        self.assertEqual(row["anchor"], "긴 앵커 멘트\n두 번째 줄")
        script = self.s.cuesheet_script(DATE, "news1")
        it = script["items"][0]
        self.assertEqual(it["body"], LONG_BODY)
        self.assertEqual(it["anchor"], "긴 앵커 멘트\n두 번째 줄")
        self.assertGreaterEqual(len(it["body"]), 5000)
        self.assertEqual(it["article_status"], "draft")
        self.assertFalse(it["article_missing"])
        self.assertTrue(script.get("content_sig"))

    # ── 기사 수정 → 큐시트 사본·프롬프터 반영 ──
    def test_02_article_edit_updates_cue_snapshot_and_content_signature(self):
        art = self._article(title="처음 제목", anchor="처음 앵커", body="처음 본문")
        cue = self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        rev0, sig0 = cue["rev"], self.s.cuesheet_script(DATE, "news1")["content_sig"]
        time.sleep(0.01)

        updated = self.s.update_article(art["id"], {
            "title": "바뀐 제목", "anchor": "바뀐 앵커 멘트", "body": "바뀐 본문 첫 줄\n바뀐 본문 둘째 줄",
            "subtitles": "새 자막 1\n새 자막 2", "clip_id": "9999_9R_09.mp4", "breaking": True,
        }, self.kim)
        cue2 = self.s.get_cuesheet(DATE, "news1")
        row = cue2["items"][0]
        self.assertEqual(row["title"], "바뀐 제목")
        self.assertEqual(row["anchor"], "바뀐 앵커 멘트")
        self.assertEqual(row["body"], "바뀐 본문 첫 줄\n바뀐 본문 둘째 줄")
        self.assertEqual(row["subtitles"], ["새 자막 1", "새 자막 2"])
        self.assertEqual(row["clip_id"], "9999_9R_09.mp4")
        self.assertTrue(row["breaking"])
        self.assertEqual(row["article_rev"], updated["rev"])
        # 큐시트 자체의 rev·updated_at 도 올라가 다른 PC·클라우드·프롬프터가 변경을 감지한다
        self.assertGreater(cue2["rev"], rev0)
        sc = self.s.cuesheet_script(DATE, "news1")
        self.assertNotEqual(sc["content_sig"], sig0)
        it = sc["items"][0]
        self.assertEqual(it["title"], "바뀐 제목")
        self.assertEqual(it["anchor"], "바뀐 앵커 멘트")
        self.assertEqual(it["body"], "바뀐 본문 첫 줄\n바뀐 본문 둘째 줄")
        self.assertEqual(it["subtitles"], ["새 자막 1", "새 자막 2"])
        self.assertEqual(it["breaking"], True)

    def test_03_each_field_edit_changes_prompter_signature(self):
        art = self._article(title="원래 제목", anchor="원래 앵커", body="원래 본문", subtitles=["원래 자막"])
        self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        sigs = [self.s.cuesheet_script(DATE, "news1")["content_sig"]]
        edits = [
            {"body": "원래 본문 + 추가한 문장"},              # 본문만
            {"anchor": "앵커 멘트만 바꿈"},                    # 앵커만
            {"title": "제목만 바꿈"},                          # 제목만
            {"subtitles": ["자막 변경"]},                      # 자막만
        ]
        cur = art
        for patch in edits:
            cur = self.s.update_article(art["id"], patch, self.kim)
            sig = self.s.cuesheet_script(DATE, "news1")["content_sig"]
            self.assertNotIn(sig, sigs, patch)
            sigs.append(sig)
            it = self.s.cuesheet_script(DATE, "news1")["items"][0]
            if "body" in patch:
                self.assertEqual(it["body"], patch["body"])
            if "anchor" in patch:
                self.assertEqual(it["anchor"], patch["anchor"])
            if "title" in patch:
                self.assertEqual(it["title"], patch["title"])
            if "subtitles" in patch:
                self.assertEqual(it["subtitles"], patch["subtitles"])

    def test_04_breaking_can_be_toggled_in_cue_without_being_reverted_by_other_edits(self):
        art = self._article(title="속보 시험", breaking=False)
        cue = self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        iid = cue["items"][0]["id"]
        cue = self.s.toggle_item_breaking(DATE, "news1", iid, ADMIN)
        self.assertTrue(cue["items"][0]["breaking"])
        # 데스크가 큐시트에서 손으로 켠 속보는 기사 속보값이 그대로면 다른 수정을 해도 유지된다
        self.s.update_article(art["id"], {"body": "본문 고침"}, self.kim)
        self.assertTrue(self.s.get_cuesheet(DATE, "news1")["items"][0]["breaking"])
        # 기사 쪽 속보 값이 실제로 바뀌면(False→True→False) 따라간다
        self.s.update_article(art["id"], {"breaking": True}, self.kim)
        self.assertTrue(self.s.get_cuesheet(DATE, "news1")["items"][0]["breaking"])
        self.s.update_article(art["id"], {"breaking": False}, self.kim)
        self.assertFalse(self.s.get_cuesheet(DATE, "news1")["items"][0]["breaking"])

    # ── 기사 교체·삭제 시 이전 원고 잔류 금지 ──
    def test_05_replace_article_leaves_no_old_script(self):
        a = self._article(title="이전 기사", anchor="이전 앵커 고유문장", body="이전 본문 고유문장", clip_id="OLD_01")
        b = self._article(title="새 기사", anchor="새 앵커 고유문장", body="새 본문 고유문장", clip_id="NEW_02")
        cue = self.s.add_cue_item(DATE, "news1", a["id"], ADMIN)
        iid = cue["items"][0]["id"]
        cue = self.s.set_item_article(DATE, "news1", iid, b["id"], ADMIN)
        row = cue["items"][0]
        self.assertEqual(row["article_id"], b["id"])
        self.assertEqual(row["title"], "새 기사")
        self.assertEqual(row["anchor"], "새 앵커 고유문장")
        self.assertEqual(row["body"], "새 본문 고유문장")
        self.assertEqual(row["clip_id"], "NEW_02")
        sc = self.s.cuesheet_script(DATE, "news1")
        raw = json.dumps(sc, ensure_ascii=False)
        self.assertIn("새 본문 고유문장", raw)
        self.assertNotIn("이전 본문 고유문장", raw)
        self.assertNotIn("이전 앵커 고유문장", raw)
        self.assertNotIn("이전 기사", raw)
        self.assertEqual(len(sc["items"]), 1)

    def test_06_delete_article_removes_item_from_draft_cue(self):
        art = self._article(title="삭제될 기사", anchor="삭제 앵커 고유", body="삭제 본문 고유")
        self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        self.s.delete_article(art["id"], ADMIN)
        cue = self.s.get_cuesheet(DATE, "news1")
        self.assertEqual(len(cue["items"]), 0)
        sc = self.s.cuesheet_script(DATE, "news1")
        raw = json.dumps(sc, ensure_ascii=False)
        self.assertNotIn("삭제 본문 고유", raw)
        self.assertNotIn("삭제 앵커 고유", raw)

    def test_07_missing_article_does_not_serve_stale_snapshot_script(self):
        """원본 기사 파일이 사라진 경우(외부 삭제·동기화 사고) 이전 원고를 읽어 주지 않는다."""
        art = self._article(title="사라진 기사", anchor="잔류 앵커 고유", body="잔류 본문 고유")
        self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        sig0 = self.s.cuesheet_script(DATE, "news1")["content_sig"]
        os.remove(self.s._article_path(art["id"]))
        sc = self.s.cuesheet_script(DATE, "news1")
        it = sc["items"][0]
        self.assertTrue(it["article_missing"])
        self.assertEqual(it["anchor"], "")
        self.assertEqual(it["body"], "")
        self.assertEqual(it["subtitles"], [])
        raw = json.dumps(sc, ensure_ascii=False)
        self.assertNotIn("잔류 본문 고유", raw)
        self.assertNotIn("잔류 앵커 고유", raw)
        self.assertNotEqual(sc["content_sig"], sig0)

    # ── 순서 변경 ──
    def test_08_order_change_reflected_in_script_and_signature(self):
        a = self._article(title="첫 기사", body="첫 본문")
        b = self._article(title="둘째 기사", body="둘째 본문")
        self.s.add_cue_item(DATE, "news1", a["id"], ADMIN)
        self.s.add_cue_item(DATE, "news1", b["id"], ADMIN)
        sc0 = self.s.cuesheet_script(DATE, "news1")
        self.assertEqual([i["title"] for i in sc0["items"]], ["첫 기사", "둘째 기사"])
        cue = self.s.get_cuesheet(DATE, "news1")
        self.s.move_cue_item(DATE, "news1", cue["items"][1]["id"], "up", ADMIN)
        sc1 = self.s.cuesheet_script(DATE, "news1")
        self.assertEqual([i["title"] for i in sc1["items"]], ["둘째 기사", "첫 기사"])
        self.assertEqual([i["order"] for i in sc1["items"]], [1, 2])
        self.assertNotEqual(sc0["content_sig"], sc1["content_sig"])

    # ── 다른 날짜·뉴스 격리 ──
    def test_09_other_date_and_program_items_never_mixed(self):
        a1 = self._article(title="뉴스1 오늘 기사", body="뉴스1 오늘 본문")
        a2 = self._article(title="뉴스2 다른날 기사", body="뉴스2 다른날 본문")
        self.s.add_cue_item(DATE, "news1", a1["id"], ADMIN)
        self.s.add_cue_item("2026-12-23", "news2", a2["id"], ADMIN)
        sc1 = self.s.cuesheet_script(DATE, "news1")
        raw1 = json.dumps(sc1, ensure_ascii=False)
        self.assertIn("뉴스1 오늘 본문", raw1)
        self.assertNotIn("뉴스2 다른날 본문", raw1)
        self.assertEqual([i["title"] for i in sc1["items"]], ["뉴스1 오늘 기사"])
        sc2 = self.s.cuesheet_script("2026-12-23", "news2")
        self.assertEqual([i["title"] for i in sc2["items"]], ["뉴스2 다른날 기사"])
        with self.assertRaises(store_mod.NotFound):
            self.s.cuesheet_script("2026-12-24", "news1")
        # 뉴스1 기사를 고쳐도 뉴스2·다른날 큐시트 rev 는 그대로다
        rev2 = self.s.get_cuesheet("2026-12-23", "news2")["rev"]
        self.s.update_article(a1["id"], {"body": "뉴스1 고친 본문"}, self.kim)
        self.assertEqual(self.s.get_cuesheet("2026-12-23", "news2")["rev"], rev2)
        self.assertEqual(self.s.get_cuesheet("2026-12-23", "news2")["items"][0]["body"], "뉴스2 다른날 본문")

    # ── 기사 상태(반려 등) 표시 정책 ──
    def test_10_rejected_article_status_surfaced_in_script_policy(self):
        art = self._article(title="반려 기사", anchor="반려 앵커", body="반려 본문")
        self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        sig0 = self.s.cuesheet_script(DATE, "news1")["content_sig"]
        self.s.review_article(art["id"], "reject", "사실 확인 필요", ADMIN)
        sc = self.s.cuesheet_script(DATE, "news1")
        it = sc["items"][0]
        # 정책: 반려·작성중 기사도 편성은 유지하되 상태를 원고와 함께 표시한다(원고는 그대로 읽을 수 있음)
        self.assertEqual(it["article_status"], "rejected")
        self.assertEqual(it["article_status_label"], "반려")
        self.assertEqual(it["body"], "반려 본문")
        self.assertNotEqual(sc["content_sig"], sig0)   # 상태 변경도 프롬프터에 반영

    # ── 기존 데이터 하위 호환 ──
    def test_11_legacy_cue_without_anchor_body_snapshot_still_works(self):
        art = self._article(title="옛 기사", anchor="옛 앵커", body="옛 본문")
        legacy = {
            "date": DATE, "news_id": "news1", "news_name": "모닝와이드", "title": "", "status": "draft",
            "locked": False, "target_sec": 0, "rev": 3, "updated_at": "2026-12-20T09:00:00+09:00",
            "staff": {"writer": "김데스크", "anchor": "", "td": "", "pd": ""},
            "items": [{"id": "it_legacy1", "article_id": art["id"], "title": "옛날 제목(사본)",
                       "type": "리포트", "author": "김기자", "duration_sec": 30, "status": "대기",
                       "breaking": False, "note": "", "subtitles": ["옛 자막"], "embargo_at": "",
                       "clip_id": "OLD"}],
        }
        with open(self.s._cue_path(DATE, "news1"), "w", encoding="utf-8") as f:
            json.dump(legacy, f, ensure_ascii=False)
        cue = self.s.get_cuesheet(DATE, "news1")
        row = cue["items"][0]
        self.assertEqual(row["anchor"], "")
        self.assertEqual(row["body"], "")
        sc = self.s.cuesheet_script(DATE, "news1")
        it = sc["items"][0]
        # 옛 큐시트라도 기사 원본의 최신 원고(제목·앵커·본문·자막)를 보여 준다
        self.assertEqual(it["title"], "옛 기사")
        self.assertEqual(it["anchor"], "옛 앵커")
        self.assertEqual(it["body"], "옛 본문")
        self.assertEqual(it["subtitles"], ["자막 하나", "자막 둘"])
        # 큐시트 파일 자체는 읽기만으로 변형되지 않는다(비손상)
        raw = json.load(open(self.s._cue_path(DATE, "news1"), encoding="utf-8"))
        self.assertEqual(raw["rev"], 3)
        self.assertNotIn("body", raw["items"][0])

    def test_12_two_store_instances_see_other_pc_edit(self):
        """다른 PC(다른 Store 인스턴스)에서 기사를 고쳐 저장하면 이 PC 가 읽는 큐시트·프롬프터에도 반영된다."""
        art = self._article(title="다른 PC 기사", body="처음 본문")
        self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        other = store_mod.Store(self.dir)   # 같은 data 폴더를 보는 다른 PC
        other.update_article(art["id"], {"body": "다른 PC 에서 고친 본문", "title": "다른 PC 제목"}, self.kim)
        cue = self.s.get_cuesheet(DATE, "news1")
        self.assertEqual(cue["items"][0]["title"], "다른 PC 제목")
        self.assertEqual(cue["items"][0]["body"], "다른 PC 에서 고친 본문")
        sc = self.s.cuesheet_script(DATE, "news1")
        self.assertEqual(sc["items"][0]["body"], "다른 PC 에서 고친 본문")

    def test_14_add_cue_item_snapshot_carries_all_required_fields(self):
        """편성 시 자동 반영 값 — article_id·제목·기자·구분·앵커·본문·자막·클립·소요·속보·엠바고."""
        art = self._article(title="편성 전체 필드", type_="리포트", anchor="편성 앵커", body="편성 본문",
                            subtitles=["편성 자막 1", "편성 자막 2"], clip_id="C_77.mp4", breaking=True,
                            embargo_at=DATE + " 18:00", duration_manual=True, duration_sec=52)
        cue = self.s.add_cue_item(DATE, "news2", art["id"], ADMIN)
        row = cue["items"][0]
        self.assertEqual(row["article_id"], art["id"])
        self.assertEqual(row["title"], "편성 전체 필드")
        self.assertEqual(row["author"], "김기자")
        self.assertEqual(row["type"], "리포트")
        self.assertEqual(row["badge"], "R")
        self.assertEqual(row["anchor"], "편성 앵커")
        self.assertEqual(row["body"], "편성 본문")
        self.assertEqual(row["subtitles"], ["편성 자막 1", "편성 자막 2"])
        self.assertEqual(row["clip_id"], "C_77.mp4")
        self.assertEqual(row["duration_sec"], 52)
        self.assertTrue(row["breaking"])
        self.assertEqual(row["embargo_at"], DATE + " 18:00")
        self.assertEqual(row["article_rev"], art["rev"])
        self.assertEqual(row["article_updated_at"], art["updated_at"])

    def test_13_restore_revision_also_syncs_cue_and_prompter(self):
        art = self._article(title="복원 시험", anchor="최초 앵커", body="최초 본문")
        self.s.add_cue_item(DATE, "news1", art["id"], ADMIN)
        self.s.update_article(art["id"], {"body": "두 번째 본문"}, self.kim)
        revs = self.s.list_revisions(art["id"], ADMIN)
        self.assertTrue(revs)
        sig_before = self.s.cuesheet_script(DATE, "news1")["content_sig"]
        restored = self.s.restore_revision(art["id"], revs[0]["id"], self.kim)
        self.assertEqual(restored["body"], "최초 본문")
        sc = self.s.cuesheet_script(DATE, "news1")
        self.assertEqual(sc["items"][0]["body"], "최초 본문")
        self.assertNotEqual(sc["content_sig"], sig_before)


class ApiSyncUxTest(unittest.TestCase):
    """실제 HTTP API 로 날짜·뉴스 일치, 권한, 본문 수정 → 프롬프터 스크립트 반영을 확인한다."""

    @classmethod
    def setUpClass(cls):
        import socket
        import subprocess
        import urllib.error
        import urllib.parse
        import urllib.request
        cls._req = urllib.request
        cls._err = urllib.error
        cls._parse = urllib.parse
        cls.data = tempfile.mkdtemp(prefix="nd_ux_api_")
        with socket.socket() as sk:
            sk.bind(("127.0.0.1", 0))
            cls.port = sk.getsockname()[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen(
            [sys.executable, os.path.join(DESKTOP, "server.py"), "--port", str(cls.port),
             "--no-browser", "--data", cls.data, "--host", "127.0.0.1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        for _ in range(80):
            try:
                if cls.call("/api/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")
        cls.call("/api/setup", "POST", {"password": "admin1234"})
        cls.adm = cls.call("/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        for name, pin, role in (("김기자", "1234", "reporter"), ("박데스크", "5678", "desk"),
                                ("최앵커", "4444", "anchor")):
            cls.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
        cls.rep = cls.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1234"})[1]["token"]
        cls.desk = cls.call("/api/auth/login", "POST", {"name": "박데스크", "pin": "5678"})[1]["token"]
        cls.anchor = cls.call("/api/auth/login", "POST", {"name": "최앵커", "pin": "4444"})[1]["token"]
        cls.date = time.strftime("%Y-%m-%d")
        cls.other_date = "2026-12-01"

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    @classmethod
    def call(cls, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = cls._req.Request(cls.base + cls._parse.quote(path, safe="/?=&:%,."), data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with cls._req.urlopen(req, timeout=20) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except cls._err.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}

    def _new_article(self, title, body, anchor="앵커", **extra):
        payload = {"title": title, "type": "리포트", "anchor": anchor, "body": body,
                   "air_date": self.date, "subtitles": "자막 1\n자막 2", "clip_id": "CLIP_01",
                   "keywords": "중앙동, 안전"}
        payload.update(extra)
        s, b = self.call("/api/articles", "POST", payload, self.rep)
        self.assertEqual(s, 201, b)
        aid = b["article"]["id"]
        self.call(f"/api/articles/{aid}/submit", "POST", {}, self.rep)
        self.call(f"/api/articles/{aid}/review", "POST", {"decision": "approve"}, self.adm)
        return aid

    def test_01_long_article_api_roundtrip_and_script_exact_match(self):
        body = LONG_BODY
        a1 = self._new_article("긴 원고 API 시험", body, anchor="API 앵커 첫줄\n둘째줄")
        a2 = self._new_article("다른 뉴스 기사", "다른 뉴스 고유 본문")
        s, b = self.call(f"/api/articles/{a1}", token=self.rep)
        self.assertEqual(s, 200)
        self.assertEqual(b["article"]["body"], body)
        self.assertGreaterEqual(len(b["article"]["body"]), 5000)
        self.assertEqual(b["article"]["anchor"], "API 앵커 첫줄\n둘째줄")
        s, _ = self.call(f"/api/cuesheets/{self.date}/news1/items", "POST", {"article_id": a1}, self.desk)
        self.assertEqual(s, 201)
        s, _ = self.call(f"/api/cuesheets/{self.date}/news2/items", "POST", {"article_id": a2}, self.desk)
        self.assertEqual(s, 201)
        s, sc = self.call(f"/api/cuesheets/{self.date}/news1/script", token=self.desk)
        self.assertEqual(s, 200, sc)
        it = sc["script"]["items"][0]
        self.assertEqual(it["body"], body)
        self.assertEqual(it["anchor"], "API 앵커 첫줄\n둘째줄")
        self.assertEqual(it["subtitles"], ["자막 1", "자막 2"])
        self.assertEqual(it["article_status"], "approved")
        self.assertTrue(sc["script"]["content_sig"])
        raw = json.dumps(sc["script"], ensure_ascii=False)
        self.assertNotIn("다른 뉴스 고유 본문", raw)
        # 정확히 일치하는 날짜·뉴스만 — 다른 날짜는 404
        s, _ = self.call(f"/api/cuesheets/{self.other_date}/news1/script", token=self.desk)
        self.assertEqual(s, 404)
        s, sc2 = self.call(f"/api/cuesheets/{self.date}/news2/script", token=self.desk)
        self.assertEqual(s, 200)
        self.assertNotIn("긴 원고 API 시험", json.dumps(sc2["script"], ensure_ascii=False))

    def test_02_article_edit_reflected_in_script_and_cue(self):
        a = self._new_article("수정 전 제목", "수정 전 본문", anchor="수정 전 앵커")
        self.call(f"/api/cuesheets/{self.date}/news3/items", "POST", {"article_id": a}, self.desk)
        s, sc0 = self.call(f"/api/cuesheets/{self.date}/news3/script", token=self.desk)
        sig0 = sc0["script"]["content_sig"]
        cue0 = self.call(f"/api/cuesheets/{self.date}/news3", token=self.desk)[1]["cuesheet"]
        s, b = self.call(f"/api/articles/{a}", "PUT",
                         {"title": "수정 후 제목", "body": "수정 후 본문 첫줄\n둘째줄", "anchor": "수정 후 앵커",
                          "subtitles": "새 자막", "clip_id": "NEWCLIP"}, self.rep)
        self.assertEqual(s, 200, b)
        s, sc1 = self.call(f"/api/cuesheets/{self.date}/news3/script", token=self.desk)
        it = sc1["script"]["items"][0]
        self.assertEqual(it["title"], "수정 후 제목")
        self.assertEqual(it["body"], "수정 후 본문 첫줄\n둘째줄")
        self.assertEqual(it["anchor"], "수정 후 앵커")
        self.assertEqual(it["subtitles"], ["새 자막"])
        self.assertEqual(it["clip_id"], "NEWCLIP")
        self.assertNotEqual(sc1["script"]["content_sig"], sig0)
        cue1 = self.call(f"/api/cuesheets/{self.date}/news3", token=self.desk)[1]["cuesheet"]
        self.assertGreater(cue1["rev"], cue0["rev"])
        self.assertEqual(cue1["items"][0]["body"], "수정 후 본문 첫줄\n둘째줄")

    def test_03_rbac_anchor_script_ok_article_body_denied(self):
        a = self._new_article("권한 시험 기사", "권한 고유 본문")
        self.call(f"/api/cuesheets/{self.date}/news4/items", "POST", {"article_id": a}, self.desk)
        # 앵커: 프롬프터 스크립트(낭독)는 가능
        s, sc = self.call(f"/api/cuesheets/{self.date}/news4/script", token=self.anchor)
        self.assertEqual(s, 200, sc)
        self.assertEqual(sc["script"]["items"][0]["body"], "권한 고유 본문")
        # 앵커: 기사 목록·기사 본문 API 는 403 (권한 체계 유지)
        s, _ = self.call(f"/api/articles/{a}", token=self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/articles", token=self.anchor)
        self.assertEqual(s, 403)
        # 앵커: 쓰기·편성 불가
        s, _ = self.call(f"/api/cuesheets/{self.date}/news4/items", "POST", {"article_id": a}, self.anchor)
        self.assertEqual(s, 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
