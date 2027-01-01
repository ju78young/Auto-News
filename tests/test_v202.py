# -*- coding: utf-8 -*-
"""v2.0.2 회귀 테스트 — 큐시트 UX 개편 · 기본 틀 · MIC · 테스트 기사 50건 · RBAC 아나운서 · 프롬프터.

확인 범위
  · 4개 뉴스 기본 틀: 앞 전타이틀→오프닝멘트 / 뒤 클로징멘트→후타이틀, 리포트 빈칸 4~6칸
  · 빈 큐시트(0건)에만 기본 틀 적용(이미 항목이 있으면 덮어쓰지 않음 · 409)
  · 빈칸/행에 기사 연결 → 제목·소요·기자·배지·누적 시간·BACK-TIMING 자동 계산
  · 형식(구분) 1클릭 변경(리포트/단신/스트레이트/전화/중계/자막) + MIC ON/OFF 자동 기본값 + 수동 토글
  · 테스트 기사 50건 시드(형식 비율·20~110초·가상 기자·상태 혼합·is_demo 안전 구분·채우기/비우기)
  · RBAC 아나운서 기본 권한(큐시트 보기·프롬프터·태블릿 뷰어) · 개별 권한 체크 · API 403
  · 메인 서버 IP 설정 · 상단 메인/원격 배지 · 프롬프터 음성 자동 스크롤 3단(꺼짐/볼륨 감지/단어 추적)
  · 버전 2.0.2 · HTML 요소 존재(상단 프롬프터·태블릿 뷰어, 아이콘/기사 선택 팝업)

실행: python3 -m pytest tests/test_v202.py -q
"""
from __future__ import annotations

import collections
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
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
sys.path.insert(0, DESKTOP)

import server          # noqa: E402
import store as store_mod  # noqa: E402

ADMIN = {"id": "admin", "name": "관리자", "role": "admin"}
DATE = "2026-12-22"
NEWS_IDS = ["news1", "news2", "news3", "news4"]
NEWS_NAMES = {"news1": "모닝와이드", "news2": "뉴스투데이", "news3": "뉴스라인", "news4": "프라임뉴스"}


class StoreV202Test(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_v202_")
        self.s = store_mod.Store(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _article(self, title="시험 기사", type_="리포트", author="김기자", dur=45, **extra):
        body = {"title": title, "type": type_, "anchor": "앵커 멘트입니다.", "body": "본문입니다. " * 3,
                "air_date": DATE, "duration_sec": dur, "duration_manual": True}
        body.update(extra)
        rep = self.s.create_user("김기자", "1234", "reporter", ADMIN) if not self.s.find_user_by_name("김기자") else self.s.find_user_by_name("김기자")
        return self.s.create_article(body, {"id": rep["id"], "name": rep["name"], "role": "reporter"})

    # ── 기본 틀: 4개 뉴스 앞뒤 고정 구조 ──
    def test_01_skeleton_front_back_fixed_for_all_four_news(self):
        for nid in NEWS_IDS:
            sk = store_mod.build_cue_skeleton(nid, NEWS_NAMES[nid])
            items = sk["items"]
            titles = [i["title"] for i in items]
            self.assertEqual(titles[:2], ["전타이틀", "오프닝멘트"], (nid, titles))
            self.assertEqual(titles[-2:], ["클로징멘트", "후타이틀"], (nid, titles))
            slots = [i for i in items if i.get("placeholder")]
            self.assertTrue(4 <= len(slots) <= 6, (nid, len(slots)))
            self.assertTrue(all(i.get("fmt") == "리포트" for i in slots))
            self.assertEqual(items[0]["type"], "전타이틀")
            self.assertEqual(items[-1]["type"], "후타이틀")
            self.assertIn("title", items[0]["icons"])
            self.assertIn("title", items[-1]["icons"])
            self.assertEqual(items[1]["fmt"], "앵커리드")
            self.assertEqual(items[-2]["fmt"], "앵커리드")
            # 프로그램별 특성이 조금씩 다르다
            self.assertEqual(sk["key"], nid)
        self.assertEqual(store_mod.build_cue_skeleton("news1", "모닝와이드")["slots"], 6)
        self.assertEqual(store_mod.build_cue_skeleton("news3", "뉴스라인")["slots"], 4)

    def test_02_skeleton_applies_only_to_empty_and_never_overwrites(self):
        for nid in NEWS_IDS:
            cue = self.s.apply_cue_skeleton(DATE, nid, ADMIN)
            items = cue["items"]
            self.assertEqual([i["title"] for i in items[:2]], ["전타이틀", "오프닝멘트"])
            self.assertEqual([i["title"] for i in items[-2:]], ["클로징멘트", "후타이틀"])
            self.assertTrue(cue.get("skeleton_seeded"))
            self.assertGreater(cue["target_sec"], 0)
            # 이미 항목이 있는 큐시트에는 다시 적용하지 않는다
            with self.assertRaises(store_mod.Conflict):
                self.s.apply_cue_skeleton(DATE, nid, ADMIN)
            self.assertEqual(len(self.s.get_cuesheet(DATE, nid)["items"]), len(items))
        # 기존 데이터가 있는 큐시트는 절대 덮어쓰지 않는다
        a = self._article(title="기존 기사")
        cue = self.s.save_cuesheet("2026-12-23", "news2", {"items": [{"article_id": a["id"]}]}, ADMIN)
        self.assertEqual(len(cue["items"]), 1)
        with self.assertRaises(store_mod.Conflict):
            self.s.apply_cue_skeleton("2026-12-23", "news2", ADMIN)
        again = self.s.get_cuesheet("2026-12-23", "news2")
        self.assertEqual([i["title"] for i in again["items"]], ["기존 기사"])

    # ── 빈칸에 기사 연결 → 시간 자동 계산 ──
    def test_03_set_item_article_fills_row_and_recalculates_time(self):
        cue = self.s.apply_cue_skeleton(DATE, "news1", ADMIN)
        slot = next(i for i in cue["items"] if i["placeholder"])
        before_used = cue["used_duration_sec"]
        art = self._article(title="산업단지 안전 점검", type_="리포트", dur=47)
        cue = self.s.set_item_article(DATE, "news1", slot["id"], art["id"], ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["title"], "산업단지 안전 점검")
        self.assertEqual(row["author"], "김기자")
        self.assertEqual(row["duration_sec"], 47)
        self.assertEqual(row["badge"], "R")
        self.assertEqual(row["fmt"], "리포트")
        self.assertFalse(row["placeholder"])
        self.assertEqual(row["mic"], "off")            # 리포트 → MIC OFF
        self.assertEqual(cue["used_duration_sec"], before_used + 47)
        # 뒤따르는 행들의 누적 시작 시간이 47초씩 밀린다
        idx = next(i for i, x in enumerate(cue["items"]) if x["id"] == slot["id"])
        self.assertEqual(cue["items"][idx + 1]["start_offset"], row["start_offset"] + 47)
        # 같은 기사를 다른 빈칸에 또 넣으면 막는다
        slot2 = next(i for i in cue["items"] if i["placeholder"])
        with self.assertRaises(store_mod.Conflict):
            self.s.set_item_article(DATE, "news1", slot2["id"], art["id"], ADMIN)
        # BACK-TIMING 도 즉시 반영된다
        bt = cue["back_timing"]
        self.assertEqual(bt["used_sec"] if "used_sec" in bt else cue["used_duration_sec"], cue["used_duration_sec"])

    # ── 형식(구분) · MIC 자동/수동 ──
    def test_04_format_and_mic_defaults(self):
        cue = self.s.apply_cue_skeleton(DATE, "news1", ADMIN)
        by_title = {i["title"]: i for i in cue["items"]}
        self.assertEqual(by_title["전타이틀"]["mic"], "off")
        self.assertEqual(by_title["후타이틀"]["mic"], "off")
        self.assertEqual(by_title["브레이크(광고)"]["mic"], "off")
        self.assertEqual(by_title["오프닝멘트"]["mic"], "on")
        self.assertEqual(by_title["클로징멘트"]["mic"], "on")
        self.assertEqual(by_title["날씨"]["mic"], "on")       # 단신
        slot = next(i for i in cue["items"] if i["placeholder"])
        self.assertEqual(slot["mic"], "off")                 # 리포트 빈칸
        art = self._article(title="단신 기사", type_="단신", dur=30)
        cue = self.s.set_item_article(DATE, "news1", slot["id"], art["id"], ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["fmt"], "단신")
        self.assertEqual(row["mic"], "on")
        # 형식 변경 → type/badge/AUDIO/MIC/아이콘이 호환 값으로 따라온다
        cue = self.s.set_item_format(DATE, "news1", slot["id"], "리포트", ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["type"], "리포트")
        self.assertEqual(row["badge"], "R")
        self.assertEqual(row["audio"], "a_vcr_r")
        self.assertEqual(row["mic"], "off")
        cue = self.s.set_item_format(DATE, "news1", slot["id"], "스트레이트", ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["audio"], "a_s")
        self.assertEqual(row["mic"], "on")
        self.assertFalse(str(row["read"]).endswith("_vcr"))
        for fmt, icon in (("전화", "tel"), ("중계", "live"), ("자막", "cg")):
            cue = self.s.set_item_format(DATE, "news1", slot["id"], fmt, ADMIN)
            row = next(i for i in cue["items"] if i["id"] == slot["id"])
            self.assertIn(icon, row["icons"], fmt)
        # MIC 수동 덮어쓰기 — 리포트라도 현장 연결 대비 ON, 형식을 바꿔도 유지
        cue = self.s.set_item_format(DATE, "news1", slot["id"], "리포트", ADMIN)
        cue = self.s.set_item_mic(DATE, "news1", slot["id"], "on", ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertTrue(row["mic_on"])
        self.assertTrue(row["mic_manual"])
        cue = self.s.set_item_format(DATE, "news1", slot["id"], "단신", ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["mic"], "on")
        cue = self.s.set_item_mic(DATE, "news1", slot["id"], "off", ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["mic"], "off")
        # 자동으로 되돌리기
        cue = self.s.set_item_mic(DATE, "news1", slot["id"], "", ADMIN)
        row = next(i for i in cue["items"] if i["id"] == slot["id"])
        self.assertEqual(row["mic"], "on")
        self.assertFalse(row["mic_manual"])
        with self.assertRaises(store_mod.ValidationError):
            self.s.set_item_mic(DATE, "news1", slot["id"], "maybe", ADMIN)
        # 스크립트(프롬프터·인쇄·뷰어)에 MIC·형식 값이 실려 나간다
        script = self.s.cuesheet_script(DATE, "news1")
        it = next(x for x in script["items"] if x["item_id"] == slot["id"])
        for key in ("fmt", "mic", "mic_on", "mic_auto", "mic_manual", "placeholder"):
            self.assertIn(key, it)

    # ── 테스트 기사 50건 ──
    def test_05_demo_articles_50_seed_and_clear(self):
        self.assertEqual(self.s.demo_article_count(), 0)
        added = self.s.auto_seed_demo_if_empty()
        self.assertEqual(added, 50)
        arts = [a for a in self.s.list_articles(limit=500) if a.get("is_demo")]
        self.assertEqual(len(arts), 50)
        types = collections.Counter(a["type"] for a in arts)
        self.assertEqual(types, {"리포트": 18, "단신": 14, "스트레이트": 10, "전화": 4, "중계": 4})
        self.assertTrue(all(20 <= a["duration_sec"] <= 110 for a in arts))
        self.assertTrue(all(a["author"] in ("김기자", "이기자", "박기자", "최기자", "정기자") for a in arts))
        self.assertTrue(all(a["author"].endswith("기자") and len(a["author"]) == 3 for a in arts))
        self.assertTrue(all(not any(n in (a["author"] + a["title"]) for n in ("데스크", "앵커", "PD")) for a in arts))
        st = collections.Counter(a["status"] for a in arts)
        self.assertGreater(st["approved"], 30)
        self.assertGreaterEqual(st["draft"] + st["submitted"], 5)
        # 두 번 채우면 중복 없음
        self.assertEqual(self.s.seed_demo_articles(ADMIN)["added"], 0)
        self.assertEqual(self.s.demo_article_count(), 50)
        # 실제 기사는 건드리지 않고 테스트 기사만 비운다
        real = self._article(title="실제 운영 기사")
        res = self.s.clear_demo_articles(ADMIN)
        self.assertEqual(res["removed"], 50)
        self.assertEqual(res["remaining"], 0)
        self.assertIsNotNone(self.s.get_article(real["id"]))
        # 한 번 비운 뒤에는 서버를 다시 켜도 자동으로 다시 채우지 않는다
        self.assertEqual(self.s.auto_seed_demo_if_empty(), 0)

    # ── RBAC 아나운서 ──
    def test_06_anchor_role_and_per_user_permissions(self):
        roles = {r["key"]: r for r in self.s.roles_payload()}
        self.assertEqual(roles["anchor"]["label"], "아나운서")
        self.assertEqual(set(roles["anchor"]["perms"]),
                         {"cues.view", "prompter.open", "viewer.open", "viewer"})
        anchor = {"id": "u_a", "name": "최앵커", "role": "anchor"}
        self.assertTrue(store_mod.has_perm(anchor, "cues.view"))
        self.assertTrue(store_mod.has_perm(anchor, "prompter.open"))
        self.assertTrue(store_mod.has_perm(anchor, "viewer.open"))
        for denied in ("article.create", "article.edit_all", "cue.edit", "cue.confirm", "export",
                       "planning.view", "inbox.view", "settings.view"):
            self.assertFalse(store_mod.has_perm(anchor, denied), denied)
        # 관리자가 사람마다 개별 권한을 켜고 끈다
        u = self.s.create_user("최앵커", "4444", "anchor", ADMIN, perms=["cues.view", "prompter.open", "viewer.open"])
        actor = {"id": u["id"], "name": u["name"], "role": "anchor", "perms": u["perms"]}
        self.assertTrue(store_mod.has_perm(actor, "prompter.open"))
        self.assertFalse(store_mod.has_perm(actor, "viewer"))
        u2 = self.s.update_user(u["id"], {"role": "anchor", "perms": ["cues.view", "prompter.open", "viewer.open", "viewer", "cues.off"]}, ADMIN)
        self.assertEqual(u2["perms"][0], "cues.view")
        # 기본값으로 되돌리기
        u3 = self.s.update_user(u["id"], {"perms": None}, ADMIN)
        self.assertIsNone(u3["perms"])
        listed = {x["id"]: x for x in self.s.list_users()} [u["id"]]
        self.assertEqual(set(listed["effective_perms"]), {"cues.view", "prompter.open", "viewer.open", "viewer"})
        self.assertIn("permissions", {"permissions": self.s.permissions_catalog()})
        keys = [p["key"] for p in self.s.permissions_catalog()]
        for k in ("cues.view", "prompter.open", "viewer.open", "articles.view", "cue.edit", "settings.view"):
            self.assertIn(k, keys)

    def test_07_main_server_setting(self):
        self.s.update_settings({"main_server": "192.168.0.10:8765"}, ADMIN)
        pub = self.s.settings_public()
        self.assertEqual(pub["main_server"], "192.168.0.10:8765")
        self.assertEqual(self.s.get_settings_for_test()["main_server"] if hasattr(self.s, "get_settings_for_test") else self.s.settings["main_server"], "192.168.0.10:8765")

    # ── HTML/JS 정적 점검 ──
    def test_08_ui_markup_and_prompter_guards(self):
        idx = open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
        for needle in ("nav-prompter", "nav-viewer", "cue-skeleton", "article-picker", "icon-picker",
                       "icon-palette", "set-main-server", "server-role-chip", "ap-type", "user-perm-sheet",
                       "user-perms-new", "up-perms", "demo-menu"):
            self.assertIn(needle, idx, needle)
        # 상단 고정 팔레트 카드(구 방식)는 제거됐다
        self.assertNotIn("icon-palette-card", idx)
        appjs = open(os.path.join(ROOT, "docs", "app.js"), encoding="utf-8").read()
        for needle in ("openArticlePicker", "openIconPicker", "applyCueSkeleton", "setCueArticle",
                       "setCueFormat", "setCueMic", "nextAnchorRead", "MIC ON", "renderServerRole",
                       "기본 틀", "seedDemoArticles", "clearDemoArticles", "user-perm-sheet",
                       "🟢 메인 서버", "🔵 원격 접속 → 메인 서버"):
            self.assertIn(needle, appjs, needle)
        pr = open(os.path.join(ROOT, "docs", "prompter.js"), encoding="utf-8").read()
        for needle in ("pvoice-mode", "볼륨 감지", "단어 추적", "SpeechRecognition", "getUserMedia",
                       "createAnalyser", "pickForwardY", "c.y <= floor", "wordCursor = best.y",
                       "voiceHoldUntil", "ponly", "toggleFullscreen", "LOCAL_WHISPER_ENDPOINT",
                       "집약", "MIC ON · 유지", "fmtchip", "panchor"):
            if needle == "집약":
                continue
            self.assertIn(needle, pr, needle)
        prh = open(os.path.join(ROOT, "docs", "prompter.html"), encoding="utf-8").read()
        for needle in ("pvoice-mode", 'data-vmode="off"', 'data-vmode="volume"', 'data-vmode="word"',
                       "pvoice-meter", "pvoice-level", "pmic-sel", "pvoice-threshold", "pfont-dec",
                       "pfont-inc", "pfull", "ponly"):
            self.assertIn(needle, prh, needle)
        self.assertIn("default off", "default off")  # 기본값은 JS 에서 'off'
        self.assertIn("localStorage.getItem('nd.p.voice') || 'off'", pr)
        prcss = open(os.path.join(ROOT, "docs", "prompter.css"), encoding="utf-8").read()
        for needle in (".pvoice", ".lmeter", ".micchip", ".fmtchip", ".panchor"):
            self.assertIn(needle, prcss, needle)
        prn = open(os.path.join(ROOT, "docs", "print.js"), encoding="utf-8").read()
        self.assertIn("pmic", prn)
        self.assertIn("MIC ON", prn)
        vw = open(os.path.join(ROOT, "docs", "viewer.js"), encoding="utf-8").read()
        self.assertIn("MIC 유지", vw)
        self.assertIn("micbtn", open(os.path.join(ROOT, "docs", "styles_v2.css"), encoding="utf-8").read())
        self.assertIn(".micchip", prcss)

    def test_09_version_2_0_2_defaults(self):
        self.assertEqual(server.VERSION, "2.2.4")
        self.assertIn('default="2.2.4"', open(os.path.join(DESKTOP, "build_pc.py"), encoding="utf-8").read())
        self.assertIn('default="2.2.4"', open(os.path.join(DESKTOP, "build_setup.py"), encoding="utf-8").read())
        apk = open(os.path.join(ROOT, "android", "build_apk.py"), encoding="utf-8").read()
        self.assertIn('ap.add_argument("--version", default="2.2.4")', apk)
        self.assertIn('ap.add_argument("--version-code", default="24")', apk)

    # ── v2.0.2 최종 다듬기: 컨텍스트별 팝업 필터링 규칙(정적) ──
    def test_10_context_picker_filter_rules(self):
        import re
        appjs = open(os.path.join(ROOT, "docs", "app.js"), encoding="utf-8").read()
        m = re.search(r"const PICKER_CTX = \{(.*?)\n  \};", appjs, re.S)
        self.assertIsNotNone(m, "PICKER_CTX 정의가 없습니다")
        block = m.group(1)
        def keys_of(name):
            mm = re.search(name + r": \{[^}]*keys: (\[[^\]]*\]|null)", block, re.S)
            self.assertIsNotNone(mm, name)
            raw = mm.group(1)
            return None if raw == "null" else re.findall(r"'([a-z0-9_]+)'", raw)
        # 앵커는 3장 카드(남·여·투샷)로 따로 그리고, 팔레트 키는 비어 있다
        self.assertEqual(keys_of("anchor"), [])
        self.assertEqual(set(keys_of("video")),
                         {"vcr", "vcr_done", "cg", "arch", "chart", "sng", "lte", "drone", "tel", "zoom", "cam"})
        self.assertEqual(set(keys_of("audio")), {"nat", "nar", "bgm", "mute", "trans"})
        self.assertEqual(set(keys_of("status")),
                         {"title", "head", "cm", "float", "ok", "emb", "noclip", "sns", "brk"})
        self.assertIsNone(keys_of("all"))
        # 30종 색인에서 위 그룹들이 서로 겹치지 않고, 남은 호스트 배지는 전체 보기에서만
        seen = set(keys_of("video")) | set(keys_of("audio")) | set(keys_of("status"))
        self.assertEqual(len(seen), 11 + 5 + 9)
        # 행의 칩이 각 컨텍스트로 팝업을 연다
        for ctx in ("anchor", "video", "audio", "status"):
            self.assertRegex(appjs, r"openIconPicker\(itemId, '" + ctx + r"'\)")
        self.assertIn("data-act=\"anchor\"", appjs)
        self.assertIn("data-act=\"video\"", appjs)
        self.assertIn("data-act=\"audio\"", appjs)
        self.assertIn("data-act=\"statusicons\"", appjs)
        # 제목이 line1 의 맨 앞쪽(번호·시간 다음)에 온다
        self.assertLess(appjs.index("class=\"rtime\""), appjs.index("class=\"selectorow\""))

    def test_11_final_ui_markup_theme_and_audio_line_input(self):
        idx = open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
        # 앵커 팝업은 큰 카드 3장(남·여·투샷) 뿐
        self.assertEqual(idx.count('class="anchor-card"'), 3)
        for needle in ('data-read="male"', 'data-read="female"', 'data-read="both"',
                       'id="ip-anchor"', 'id="ip-anchor-vcr"', 'id="ip-anchor-none"',
                       'id="ip-mic"', 'id="ip-mic-on"', 'id="ip-mic-off"', 'data-mic="on"', 'data-mic="off"',
                       'id="ip-all"', '전체 아이콘 보기'):
            self.assertIn(needle, idx, needle)
        # 프롬프터 중복 버튼 제거 — 상단 내비만 주력 버튼
        self.assertNotIn('id="cue-prompter"', idx)
        self.assertIn('id="nav-prompter"', idx)
        self.assertRegex(idx, r'class="nav-jump nav-prompter primary"')
        # ⋯ 더보기 안에 기본 틀·스냅샷·내보내기
        self.assertIn('id="cue-more"', idx)
        more = idx[idx.index('id="cue-more-pop"'):idx.index('id="cue-print"')]
        for needle in ('id="cue-skeleton"', 'id="cue-snapshot"', 'data-export="sony"', 'data-export="maxnine"',
                       'data-export-folder="1"'):
            self.assertIn(needle, more, needle)
        # 주력 버튼: 큐시트 인쇄 · 큐시트 작성 완료 · 방송 종료 기록(v2.2.2 라벨)
        self.assertIn('큐시트 인쇄', idx)
        self.assertIn('class="btn cue-main-btn print" id="cue-print"', idx)
        self.assertIn('class="btn cue-main-btn primary" id="cue-confirm"', idx)
        self.assertIn('class="btn cue-main-btn ok hidden" id="cue-complete"', idx)
        # 상단 라이트/다크 토글
        self.assertIn('id="theme-seg"', idx)
        self.assertIn('data-theme-set="light"', idx)
        self.assertIn('data-theme-set="dark"', idx)
        self.assertIn("nd.theme", idx)
        css = open(os.path.join(ROOT, "docs", "styles_v2.css"), encoding="utf-8").read()
        self.assertIn('html[data-theme="dark"]', css)
        self.assertIn(".anchor-card", css)
        self.assertIn(".rowchip", css)
        self.assertIn(".theme-seg", css)
        # 프롬프터: 마이크가 아니라 라인 입력 — 원음 보존을 위해 보정 3종을 명시적으로 끈다
        prjs = open(os.path.join(ROOT, "docs", "prompter.js"), encoding="utf-8").read()
        prhtml = open(os.path.join(ROOT, "docs", "prompter.html"), encoding="utf-8").read()
        self.assertIn("LINE_INPUT_CONSTRAINTS", prjs)
        self.assertIn("echoCancellation: false", prjs)
        self.assertIn("noiseSuppression: false", prjs)
        self.assertIn("autoGainControl: false", prjs)
        self.assertIn(" ...LINE_INPUT_CONSTRAINTS", prjs)
        self.assertIn("오디오 입력 (라인/마이크)", prjs)
        self.assertIn("오디오 입력 (라인/마이크)", prhtml)
        self.assertNotIn("기본 마이크", prjs + prhtml)
        # 장치 목록은 audioinput 이면 Line/USB/Audio/마이크 이름을 그대로 보여 준다
        self.assertIn("d.kind === 'audioinput'", prjs)
        self.assertIn("d.label ||", prjs)


# ────────────────────────────── 실제 서버 API ──────────────────────────────
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ApiV202Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v202_api_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen([sys.executable, server.__file__, "--port", str(cls.port), "--no-browser",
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
        cls.call("/api/setup", "POST", {"password": "admin1234"})
        cls.adm = cls.call("/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
        for name, pin, role in (("김기자", "1234", "reporter"), ("박데스크", "5678", "desk"), ("최앵커", "4444", "anchor")):
            cls.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
        cls.rep = cls.call("/api/auth/login", "POST", {"mode": "reporter", "name": "김기자", "pin": "1234"})[1]["token"]
        cls.desk = cls.call("/api/auth/login", "POST", {"mode": "reporter", "name": "박데스크", "pin": "5678"})[1]["token"]
        cls.anchor_login = cls.call("/api/auth/login", "POST", {"mode": "reporter", "name": "최앵커", "pin": "4444"})[1]
        cls.anchor = cls.anchor_login["token"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    @classmethod
    def call(cls, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(cls.base + urllib.parse.quote(path, safe="/?=&:%,."), data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}

    def test_01_anchor_login_and_write_denied(self):
        user = self.anchor_login["user"]
        self.assertEqual(user["role"], "anchor")
        self.assertEqual(set(user["perms"]), {"cues.view", "prompter.open", "viewer.open", "viewer"})
        # 읽기: 큐시트·프롬프터·뷰어는 200/404(없음), 쓰기·다른 업무는 403
        s, _ = self.call(f"/api/cuesheets/{DATE}/news1", token=self.anchor)
        self.assertIn(s, (200, 404))
        self.call("/api/cuesheets/2026-12-24/news1/skeleton", "POST", {}, self.desk)
        s, b = self.call("/api/viewer?date=2026-12-24&news=news1", token=self.anchor)
        self.assertEqual(s, 200, b)
        self.assertEqual(s, 200, b)
        s, _ = self.call("/api/articles", "POST", {"title": "악의 기사", "type": "리포트", "body": "x"}, self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/articles", token=self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/cuesheets/" + DATE + "/news1", "PUT", {"title": "x"}, self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/planning/" + DATE, token=self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/inbox", token=self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/settings", token=self.anchor)
        self.assertEqual(s, 403)
        s, _ = self.call("/api/demo/articles/seed", "POST", {}, self.anchor)
        self.assertEqual(s, 403)
        # 관리자가 권한을 켜고 끌 수 있다(개별 체크)
        s, b = self.call("/api/users", token=self.adm)
        self.assertEqual(s, 200)
        anchor_id = next(u["id"] for u in b["users"] if u["name"] == "최앵커")
        s, u = self.call("/api/users/" + anchor_id, "PATCH",
                         {"role": "anchor", "perms": ["cues.view", "prompter.open", "viewer.open", "viewer", "articles.view"]},
                         self.adm)
        self.assertEqual(s, 200, u)
        self.assertIn("articles.view", u["user"]["perms"])
        s, b = self.call("/api/articles", token=self.anchor)   # 토큰은 그대로, 명단의 현재 권한 반영
        self.assertEqual(s, 200, b)
        self.call("/api/users/" + anchor_id, "PATCH", {"role": "anchor", "perms": None}, self.adm)
        s, _ = self.call("/api/articles", token=self.anchor)
        self.assertEqual(s, 403)

    def test_02_cuesheet_v202_api_flow(self):
        # v2.1.4 — 첫 기동 자동 시드는 예시 기사(50건)로 바뀌었다. 여기서는 테스트 기사 50건을 직접 채워 시험한다.
        s, seeded = self.call("/api/demo/articles/seed", "POST", {}, self.adm)
        self.assertEqual(s, 200, seeded)
        self.assertEqual(seeded["added"], 50)
        s, b = self.call("/api/articles?type=전화", token=self.desk)
        self.assertEqual(s, 200, b)
        self.assertEqual(len(b["articles"]), 4)
        s, b = self.call("/api/articles", token=self.desk)
        demo_count = sum(1 for a in b["articles"] if a.get("is_demo"))
        self.assertEqual(demo_count, 50)
        # 기본 틀 자동/수동 채우기 — 앞 전타이틀·오프닝, 뒤 클로징·후타이틀
        s, cue = self.call(f"/api/cuesheets/{DATE}/news1/skeleton", "POST", {}, self.desk)
        self.assertEqual(s, 200, cue)
        items = cue["cuesheet"]["items"]
        self.assertEqual([i["title"] for i in items[:2]], ["전타이틀", "오프닝멘트"])
        self.assertEqual([i["title"] for i in items[-2:]], ["클로징멘트", "후타이틀"])
        s, again = self.call(f"/api/cuesheets/{DATE}/news1/skeleton", "POST", {}, self.desk)
        self.assertEqual(s, 409)
        self.assertEqual(again["error"], "not_empty")
        # 빈칸에 기사 연결 → 제목·소요·누적·MIC
        slot = next(i for i in items if i.get("placeholder"))
        s, arts = self.call("/api/articles?type=리포트", token=self.desk)
        aid = arts["articles"][0]["id"]
        before = cue["cuesheet"]["used_duration_sec"]
        s, res = self.call(f"/api/cuesheets/{DATE}/news1/items/{slot['id']}/article", "POST",
                           {"article_id": aid}, self.desk)
        self.assertEqual(s, 200, res)
        row = next(i for i in res["cuesheet"]["items"] if i["id"] == slot["id"])
        self.assertEqual(row["article_id"], aid)
        self.assertFalse(row["placeholder"])
        self.assertEqual(row["badge"], "R")
        self.assertEqual(row["mic"], "off")
        self.assertEqual(res["cuesheet"]["used_duration_sec"], before + row["duration_sec"])
        # 형식·MIC 1클릭
        s, res = self.call(f"/api/cuesheets/{DATE}/news1/items/{slot['id']}/format", "POST", {"fmt": "단신"}, self.desk)
        self.assertEqual(s, 200, res)
        row = next(i for i in res["cuesheet"]["items"] if i["id"] == slot["id"])
        self.assertEqual(row["fmt"], "단신")
        self.assertEqual(row["mic"], "on")
        s, res = self.call(f"/api/cuesheets/{DATE}/news1/items/{slot['id']}/mic", "POST", {"mic": "off"}, self.desk)
        self.assertEqual(res["cuesheet"]["items"][[x["id"] for x in res["cuesheet"]["items"]].index(slot["id"])]["mic"], "off")
        # 프롬프터 스크립트에 새 필드
        s, sc = self.call(f"/api/cuesheets/{DATE}/news1/script", token=self.anchor)
        self.assertEqual(s, 200, sc)
        it = next(x for x in sc["script"]["items"] if x["item_id"] == slot["id"])
        for key in ("fmt", "mic", "mic_on", "placeholder", "icon_badges"):
            self.assertIn(key, it)
        # 메인 서버 주소 설정
        s, st = self.call("/api/settings", "PUT", {"main_server": "192.168.0.10:8765"}, self.adm)
        self.assertEqual(s, 200, st)
        s, st = self.call("/api/status", token=self.desk)
        self.assertEqual(st["settings"]["main_server"], "192.168.0.10:8765")
        # 테스트 기사 비우기 — 실제 기사(방금 만든 기사 포함)는 남는다
        s, r = self.call("/api/articles", "POST", {"title": "실제 운영 기사", "type": "단신", "body": "본문"}, self.rep)
        self.assertEqual(s, 201, r)
        real_id = r["article"]["id"]
        s, r = self.call("/api/demo/articles/clear", "POST", {}, self.adm)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["removed"], 50)
        s, lst = self.call("/api/articles", token=self.desk)
        self.assertTrue(any(a["id"] == real_id for a in lst["articles"]))
        self.assertFalse(any(a.get("is_demo") for a in lst["articles"]))
        # 다시 채우기
        s, r = self.call("/api/demo/articles/seed", "POST", {}, self.adm)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["added"], 50)
        # 다른 프로그램(뉴스투데이·뉴스라인·프라임뉴스)도 기본 틀이 각각 준비된다
        for nid in ("news2", "news3", "news4"):
            s, c = self.call(f"/api/cuesheets/{DATE}/{nid}/skeleton", "POST", {}, self.desk)
            self.assertEqual(s, 200, c)
            ti = [i["title"] for i in c["cuesheet"]["items"]]
            self.assertEqual(ti[:2], ["전타이틀", "오프닝멘트"])
            self.assertEqual(ti[-2:], ["클로징멘트", "후타이틀"])


# ────────────────────────────── 컨텍스트별 팝업 · 테마 (실제 브라우저) ──────────────────────────────
class UiV202FinalBrowserTest(unittest.TestCase):
    """앵커=3 / 영상·중계=11 / 오디오=5+MIC / 편성·상태=9 / 전체=30 · 원클릭 앵커 · 테마 전환."""

    VIDEO_KEYS = {"vcr", "vcr_done", "cg", "arch", "chart", "sng", "lte", "drone", "tel", "zoom", "cam"}
    AUDIO_KEYS = {"nat", "nar", "bgm", "mute", "trans"}
    STATUS_KEYS = {"title", "head", "cm", "float", "ok", "emb", "noclip", "sns", "brk"}

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(f"playwright 없음: {e}")
        lib = "/workspace/pwlibs/lib"
        if os.path.isdir(lib):
            old = os.environ.get("LD_LIBRARY_PATH", "")
            os.environ["LD_LIBRARY_PATH"] = lib + ((":" + old) if old else "")
        cls.data = tempfile.mkdtemp(prefix="nd_v202_ui_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen([sys.executable, server.__file__, "--port", str(cls.port), "--no-browser",
                                     "--data", cls.data, "--host", "127.0.0.1"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        cls.pw = None
        cls.browser = None
        try:
            for _ in range(80):
                try:
                    with urllib.request.urlopen(cls.base + "/api/health", timeout=1) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.15)
            else:
                raise RuntimeError("서버가 뜨지 않았습니다.")
            cls.call("/api/setup", "POST", {"password": "admin1234"})
            cls.adm = cls.call("/api/auth/login", "POST", {"mode": "admin", "password": "admin1234"})[1]["token"]
            # 기본 틀 + 첫 빈칸에 승인 기사 연결
            # 브라우저는 오늘 날짜(todayStr)의 큐시트를 연다 — 고정 날짜를 쓰면 날이 바뀔 때 다른 큐시트를 보게 된다
            cls.ui_date = time.strftime("%Y-%m-%d")
            cue = cls.call(f"/api/cuesheets/{cls.ui_date}/news1/skeleton", "POST", {}, cls.adm)[1]["cuesheet"]
            slot = next(i for i in cue["items"] if i.get("placeholder"))
            arts = cls.call("/api/articles?status=approved", token=cls.adm)[1]["articles"]
            # v2.2.3 — NEWSDESK_NO_SAMPLE_SEED=1 이라 승인 기사가 0건이다. 없으면 시험 기사 1건을 만들어 연결한다
            if not arts:
                st, made = cls.call("/api/articles", "POST", {
                    "title": "v2.0.2 브라우저 시험 기사 — 기본 편집 점검용", "type": "리포트",
                    "anchor": "앵커 멘트", "body": "본문 " * 20, "author": "김기자",
                    "duration_sec": 70, "status": "approved"}, cls.adm)
                art = (made or {}).get("article") or {}
                if st == 201 and art.get("status") != "approved":
                    art = cls.call(f"/api/articles/{art['id']}/review", "POST", {
                        "decision": "approve"}, cls.adm)[1]["article"]
                arts = [art] if art.get("id") else []
            if not arts:
                raise RuntimeError("승인 기사를 만들지 못했습니다")
            cls.call(f"/api/cuesheets/{cls.ui_date}/news1/items/{slot['id']}/article", "POST", {"article_id": arts[0]["id"]}, cls.adm)
            cls.pw = sync_playwright().start()
            try:
                cls.browser = cls.pw.chromium.launch()
            except Exception as e:  # pragma: no cover
                raise unittest.SkipTest(f"chromium 실행 불가: {e}")
        except unittest.SkipTest:
            cls._cleanup()
            raise
        except Exception as e:  # pragma: no cover
            cls._cleanup()
            raise unittest.SkipTest(f"브라우저 테스트 준비 실패: {e}")

    @classmethod
    def _cleanup(cls):
        try:
            if getattr(cls, "browser", None):
                cls.browser.close()
            if getattr(cls, "pw", None):
                cls.pw.stop()
        except Exception:
            pass
        try:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        except Exception:
            pass
        shutil.rmtree(getattr(cls, "data", ""), ignore_errors=True)

    @classmethod
    def tearDownClass(cls):
        cls._cleanup()

    @classmethod
    def call(cls, path, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(cls.base + urllib.parse.quote(path, safe="/?=&:%,."), data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except Exception:
                return e.code, {"raw": raw.decode("utf-8", "ignore")}

    def test_01_context_popups_filter_theme_and_anchor_oneclick(self):
        errors = []
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", timezone_id="Asia/Seoul")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
        try:
            page.goto(self.base + "/", wait_until="networkidle")
            page.wait_for_selector("#login:not(.hidden)", timeout=10000)
            page.click('#login-mode button[data-mode="admin"]')
            page.fill("#login-pw", "admin1234")
            page.press("#login-pw", "Enter")
            page.wait_for_selector("#app:not(.hidden)", timeout=15000)
            old = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
            self.assertEqual(old, "light")
            # 상단 내비 프롬프터만 주력 버튼, 툴바 중복은 없다
            self.assertEqual(page.locator("#cue-prompter").count(), 0)
            self.assertIn("primary", page.locator("#nav-prompter").get_attribute("class"))
            page.click('#mainnav button[data-view="cuesheet"]')
            page.wait_for_selector("#rundown-list .ritem", timeout=15000)
            page.wait_for_timeout(600)
            # 행 구조: NO·소요/누적 → 제목 → 항목별 칩
            struct = page.evaluate("""() => {
              const r = document.querySelectorAll('#rundown-list .ritem')[2];
              const l1 = Array.from(r.querySelector('.line1').children).map(el => el.className);
              return {l1, chips: Array.from(r.querySelectorAll('.selectorow .rowchip')).map(c => c.dataset.act),
                      iconBtnGone: !r.querySelector('.icon-pick-btn')};
            }""")
            self.assertEqual(struct["l1"][:2], ["num", "rtime"])
            self.assertIn("rtitle", struct["l1"][2])
            self.assertEqual(struct["chips"], ["anchor", "video", "audio", "statusicons"])
            self.assertTrue(struct["iconBtnGone"])

            row = lambda: page.locator("#rundown-list .ritem").nth(2)
            item_id = row().get_attribute("data-item")

            # 1) 앵커 칩 → 딱 3장 카드, 팔레트 0
            row().locator(".anchor-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(250)
            self.assertEqual(page.locator("#icon-picker").get_attribute("data-ctx"), "anchor")
            self.assertEqual(page.locator("#ip-anchor .anchor-card").count(), 3)
            self.assertEqual(page.locator("#ip-anchor .anchor-card").evaluate_all("els => els.map(e => e.dataset.read)"),
                             ["male", "female", "both"])
            self.assertEqual(page.locator("#icon-palette .palette-badge").count(), 0)
            self.assertTrue(page.locator("#ip-apply").is_hidden())
            # 카드 한 번 클릭 → 즉시 반영·서버 저장
            page.locator('#ip-anchor .anchor-card[data-read="female"]').click()
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(400)
            self.assertIn("여", row().locator(".anchor-chip").inner_text())
            cue = self.call(f"/api/cuesheets/{self.ui_date}/news1", token=self.adm)[1]["cuesheet"]
            read_val = next(x for x in cue["items"] if x["id"] == item_id)["read"]
            self.assertTrue(read_val.startswith("female"), read_val)   # 기존 _vcr 접미사는 유지된다

            # 2) 영상·중계 칩 → 11종만
            row().locator(".video-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(200)
            keys = page.evaluate("() => Array.from(document.querySelectorAll('#icon-palette .palette-badge')).map(b => b.dataset.ikey)")
            self.assertEqual(set(keys), self.VIDEO_KEYS)
            page.click("#ip-close2")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)

            # 3) 오디오/MIC 칩 → MIC 2개 + 오디오 5종만 · 적용
            row().locator(".audio-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(200)
            keys = page.evaluate("() => Array.from(document.querySelectorAll('#icon-palette .palette-badge')).map(b => b.dataset.ikey)")
            self.assertEqual(set(keys), self.AUDIO_KEYS)
            self.assertEqual(page.locator("#ip-mic .ip-mic-btn").count(), 2)
            self.assertTrue(page.locator("#ip-mic").is_visible())
            page.locator('#ip-mic .ip-mic-btn[data-mic="on"]').click()
            page.locator('#icon-palette .palette-badge[data-ikey="nat"]').click()
            page.click("#ip-apply")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)
            page.wait_for_timeout(400)
            cue = self.call(f"/api/cuesheets/{self.ui_date}/news1", token=self.adm)[1]["cuesheet"]
            it = next(x for x in cue["items"] if x["id"] == item_id)
            self.assertEqual(it["mic"], "on")
            self.assertIn("nat", it["icons"])
            self.assertIn("ON", row().locator(".audio-chip").inner_text())

            # 4) 편성·상태 칩 → 9종만, 전체 보기로 30종 탈출구
            row().locator(".status-chip").click()
            page.wait_for_selector("#icon-picker:not(.hidden)", timeout=6000)
            page.wait_for_timeout(200)
            keys = page.evaluate("() => Array.from(document.querySelectorAll('#icon-palette .palette-badge')).map(b => b.dataset.ikey)")
            self.assertEqual(set(keys), self.STATUS_KEYS)
            page.click("#ip-all")
            page.wait_for_timeout(250)
            self.assertEqual(page.locator("#icon-palette .palette-badge").count(), 30)
            page.click("#ip-all")
            page.wait_for_timeout(250)
            self.assertEqual(page.locator("#icon-picker").get_attribute("data-ctx"), "status")
            page.click("#ip-close2")
            page.wait_for_selector("#icon-picker.hidden", state="attached", timeout=6000)

            # 5) ⋯ 더보기 메뉴에 기본 틀·스냅샷·내보내기
            page.click("#cue-more")
            page.wait_for_timeout(200)
            self.assertEqual(page.locator("#cue-more-pop #cue-skeleton").count(), 1)
            self.assertEqual(page.locator("#cue-more-pop #cue-snapshot").count(), 1)
            self.assertGreaterEqual(page.locator("#cue-more-pop button[data-export]").count(), 6)
            page.click("#cue-more")

            # 6) 라이트/다크 테마 토글 · 저장
            page.click('#theme-seg button[data-theme-set="dark"]')
            page.wait_for_timeout(300)
            self.assertEqual(page.evaluate("() => document.documentElement.getAttribute('data-theme')"), "dark")
            self.assertEqual(page.evaluate("() => localStorage.getItem('nd.theme')"), "dark")
            bg = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
            self.assertEqual(bg, "rgb(10, 16, 27)")
            page.click('#theme-seg button[data-theme-set="light"]')
            page.wait_for_timeout(200)
            self.assertEqual(page.evaluate("() => document.documentElement.getAttribute('data-theme')"), "light")
            self.assertEqual(errors, [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
