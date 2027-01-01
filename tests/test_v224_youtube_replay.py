# -*- coding: utf-8 -*-
"""v2.2.4 — 유튜브 다시보기 구현 테스트.

  · 링크 검증: youtube.com·youtu.be 등 허용 도메인 https/http 영상 주소만 통과, javascript:·data:·타 도메인 차단
  · 채널 RSS: 채널 ID(UC + 22자) 검증 · 공식 피드 URL 하나만 요청(SSRF 차단) · 타임아웃 6초 · mock XML 파싱 15개
  · 제목 매칭: 말머리([단독]·[속보]·(영상))·채널 꼬리말(| UBC 뉴스) 제거 후
               정확 일치(exact, 1.0) 최우선 → 포함(contains)·토큰 Jaccard(tokens) 순
  · 자동 덮어쓰기 금지: 추천은 후보만 만들고 큐시트를 바꾸지 않는다(적용은 명시적 저장 호출로만)
  · Store: 큐시트 전체·개별 항목 링크 저장/수정/삭제/조회, 확정·방송완료본 편집 허용, 권한 검사,
           기사 상세(youtube_url) 연계, 설정 youtube_channel_id, SQLite 캐시·Supabase row 자동 포함
  · Live API: PUT/POST 링크 · 422/403 · 채널 RSS 실패도 친절한 JSON(ok:false) · 정적 UI 배선

실행: LD_LIBRARY_PATH=/workspace/pwlibs/lib python3 -m pytest tests/test_v224_youtube_replay.py -q
"""
from __future__ import annotations

import copy
import http.client
import io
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
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "desktop", "server.py")
DESKTOP = os.path.join(ROOT, "desktop")
DOCS = os.path.join(ROOT, "docs")
sys.path.insert(0, DESKTOP)

import local_cache as local_cache_mod  # noqa: E402
import store as store_mod  # noqa: E402
import supabase as supabase_mod  # noqa: E402
import youtube_replay as yt  # noqa: E402

ADMIN = {"id": "admin", "name": "데스크", "role": "admin"}
ADMIN_PW = "admin1234"
VALID_CID = "UC" + "AbCdEfGhIjKlMnOpQrStUv"[:22]   # UC + 22자 = 24자
VID = "dQw4w9WgXcQ"


def mock_feed_xml(count: int = 20) -> str:
    entries = []
    for i in range(count):
        vid = f"vid{i:08d}"
        entries.append(f"""
  <entry>
    <id>yt:video:{vid}</id>
    <yt:videoId>{vid}</yt:videoId>
    <yt:channelId>{VALID_CID}</yt:channelId>
    <title>프라임뉴스 2027.01.{i + 1:02d} 전체 다시보기 | UBC 뉴스</title>
    <link rel="alternate" href="https://www.youtube.com/watch?v={vid}"/>
    <published>2027-01-{min(28, i + 1):02d}T09:00:00+00:00</published>
  </entry>""")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
            'xmlns="http://www.w3.org/2005/Atom">\n'
            f'<title>테스트 채널</title>\n{"".join(entries)}\n</feed>')


class FakeResponse:
    def __init__(self, body: bytes, final_url: str = ""):
        self._body = body
        self._final_url = final_url
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.closed = True
        return False

    def geturl(self):
        return self._final_url

    def read(self, n: int = -1):
        return self._body if n is None or n < 0 else self._body[:n]


# ═══════════════════════════════════════════════════════════════════
# 1) 링크 검증
# ═══════════════════════════════════════════════════════════════════
class YouTubeUrlUnitTest(unittest.TestCase):
    def test_01_accepts_youtube_video_urls(self):
        cases = [
            ("https://www.youtube.com/watch?v=" + VID, "https://www.youtube.com/watch?v=" + VID),
            ("https://youtu.be/" + VID, "https://www.youtube.com/watch?v=" + VID),
            ("https://youtube.com/watch?v=" + VID, "https://www.youtube.com/watch?v=" + VID),
            ("http://m.youtube.com/watch?v=" + VID + "&t=120", "https://www.youtube.com/watch?v=" + VID + "&t=120"),
            ("https://www.youtube.com/watch?v=" + VID + "&t=1m30s", "https://www.youtube.com/watch?v=" + VID + "&t=1m30s"),
            ("https://m.youtube.com/shorts/" + VID, "https://www.youtube.com/watch?v=" + VID),
            ("https://www.youtube.com/live/" + VID, "https://www.youtube.com/watch?v=" + VID),
            ("https://www.youtube-nocookie.com/embed/" + VID, "https://www.youtube.com/watch?v=" + VID),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(yt.normalize_youtube_url(raw), expected)
                self.assertTrue(yt.is_safe_youtube_url(raw))
                self.assertEqual(yt.parse_video_id(raw), VID)

    def test_02_blocks_dangerous_or_foreign_urls(self):
        bad = [
            "javascript:alert(1)",
            "JavaScript:alert(document.cookie)",
            "data:text/html,<script>alert(1)</script>",
            "https://evil.com/watch?v=" + VID,
            "https://youtube.com.evil.com/watch?v=" + VID,
            "https://www.youtube.com@evil.com/watch?v=" + VID,
            "https://www.youtube.com.evil.com/feeds/videos.xml",
            "ftp://www.youtube.com/watch?v=" + VID,
            "//www.youtube.com/watch?v=" + VID,
            "https://www.youtube.com/channel/" + VALID_CID,
            "https://www.youtube.com/watch?v=short",
            "https://www.youtube.com/watch?v=" + VID + "<script>",
            "https://www.youtube.com/watch?v=" + VID + " onmouseover=1",
        ]
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(yt.YouTubeURLError):
                    yt.normalize_youtube_url(raw)
                self.assertFalse(yt.is_safe_youtube_url(raw))
                self.assertEqual(yt.safe_youtube_url(raw), "")
                self.assertEqual(yt.parse_video_id(raw), "")

    def test_03_empty_is_allowed_and_bad_timestamp_is_dropped(self):
        self.assertEqual(yt.normalize_youtube_url(""), "")
        self.assertEqual(yt.normalize_youtube_url(None), "")
        self.assertEqual(yt.normalize_youtube_url("   "), "")
        self.assertEqual(yt.normalize_youtube_url("https://www.youtube.com/watch?v=" + VID + "&t=abc"),
                         "https://www.youtube.com/watch?v=" + VID)


# ═══════════════════════════════════════════════════════════════════
# 2) 채널 RSS · SSRF 차단 · 파싱
# ═══════════════════════════════════════════════════════════════════
class ChannelFeedUnitTest(unittest.TestCase):
    def test_01_channel_id_validation_and_feed_url_only_youtube(self):
        self.assertEqual(yt.normalize_channel_id(VALID_CID), VALID_CID)
        self.assertEqual(yt.normalize_channel_id(""), "")
        self.assertEqual(yt.normalize_channel_id("https://www.youtube.com/channel/" + VALID_CID),
                         VALID_CID)
        self.assertEqual(yt.feed_url(VALID_CID),
                         "https://www.youtube.com/feeds/videos.xml?channel_id=" + VALID_CID)
        bad = [
            "UC123", "UC" + "a" * 21, "UC" + "a" * 23, "https://evil.com/channel/" + VALID_CID,
            "UC../../etc", VALID_CID + "&x=1", "https://www.youtube.com/feeds/videos.xml?channel_id=" + VALID_CID,
        ]
        for cid in bad:
            with self.subTest(cid=cid):
                with self.assertRaises(yt.YouTubeURLError):
                    yt.feed_url(cid)

    def test_02_fetch_requests_only_official_feed_with_6s_timeout(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url if hasattr(req, "full_url") else str(req)
            captured["timeout"] = timeout
            captured["ua"] = req.get_header("User-agent") if hasattr(req, "get_header") else ""
            return FakeResponse(mock_feed_xml(3).encode("utf-8"), captured.get("url", ""))

        with mock.patch.object(yt.urllib.request, "urlopen", side_effect=fake_urlopen):
            videos = yt.fetch_feed(VALID_CID, timeout=5.0, limit=15)
        self.assertEqual(captured["url"],
                         "https://www.youtube.com/feeds/videos.xml?channel_id=" + VALID_CID)
        self.assertEqual(captured["timeout"], 5.0)
        self.assertEqual(yt.FEED_TIMEOUT_SEC, 6.0)
        self.assertEqual(len(videos), 3)
        self.assertEqual(videos[0]["video_id"], "vid00000000")
        self.assertEqual(videos[0]["url"], "https://www.youtube.com/watch?v=vid00000000")
        self.assertIn("2027-01-01", videos[0]["published"])

    def test_03_invalid_channel_id_never_calls_network(self):
        with mock.patch.object(yt.urllib.request, "urlopen") as m:
            with self.assertRaises(yt.YouTubeURLError):
                yt.fetch_feed("https://evil.com/feed.xml")
            with self.assertRaises(yt.YouTubeURLError):
                yt.fetch_feed("UCshort")
            m.assert_not_called()

    def test_04_redirect_to_foreign_host_is_rejected(self):
        with mock.patch.object(yt.urllib.request, "urlopen",
                               return_value=FakeResponse(mock_feed_xml(1).encode(), "https://evil.com/x.xml")):
            with self.assertRaises(yt.FeedError):
                yt.fetch_feed(VALID_CID)

    def test_05_parse_caps_15_and_handles_malformed(self):
        videos = yt.parse_feed(mock_feed_xml(20))
        self.assertEqual(len(videos), 15)
        self.assertEqual(videos[-1]["video_id"], "vid00000014")
        with self.assertRaises(yt.FeedError):
            yt.parse_feed("<not-xml")
        self.assertEqual(yt.parse_feed("<feed xmlns='http://www.w3.org/2005/Atom'></feed>"), [])

    def test_06_network_and_http_errors_are_friendly(self):
        with mock.patch.object(yt.urllib.request, "urlopen",
                               side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(yt.FeedError) as cm:
                yt.fetch_feed(VALID_CID)
            self.assertIn("가져오지 못했습니다", str(cm.exception))
        err = urllib.error.HTTPError("https://www.youtube.com/x", 404, "Not Found", {}, io.BytesIO(b""))
        with mock.patch.object(yt.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(yt.FeedError) as cm:
                yt.fetch_feed(VALID_CID)
            self.assertIn("채널", str(cm.exception))
        err500 = urllib.error.HTTPError("https://www.youtube.com/x", 500, "Err", {}, io.BytesIO(b""))
        with mock.patch.object(yt.urllib.request, "urlopen", side_effect=err500):
            with self.assertRaises(yt.FeedError) as cm:
                yt.fetch_feed(VALID_CID)
            self.assertIn("HTTP 500", str(cm.exception))


# ═══════════════════════════════════════════════════════════════════
# 3) 제목 매칭 — 정확 일치 최우선
# ═══════════════════════════════════════════════════════════════════
class TitleMatchingUnitTest(unittest.TestCase):
    def test_01_norm_title_strips_markers_and_channel_tail(self):
        self.assertEqual(yt.norm_title("[단독] 울산 공영주차장 확충 | UBC 뉴스"), "울산공영주차장확충")
        self.assertEqual(yt.norm_title("[속보] 태화강 수질 개선 (영상)"), "태화강수질개선")
        self.assertEqual(yt.norm_title("울산 공영주차장 확충 - UBC 뉴스"), "울산공영주차장확충")
        self.assertEqual(yt.norm_title("(영상) 울산 공영주차장 확충"), "울산공영주차장확충")

    def test_02_exact_match_steering_case(self):
        m = yt.score_title_pair("울산 공영주차장 확충", "[단독] 울산 공영주차장 확충 | UBC 뉴스")
        self.assertEqual(m["match_type"], "exact")
        self.assertEqual(m["score"], 1.0)
        self.assertEqual(m["match_label"], "정확 일치")

    def test_03_exact_ranks_first_over_contains_and_tokens(self):
        videos = [
            {"video_id": "vidcont0001", "title": "[속보] 울산 공영주차장 확충 사업 본격 추진 현장을 가다 | UBC 뉴스",
             "published": "2027-01-02T00:00:00+00:00"},
            {"video_id": "vidtoken001", "title": "울산 공영주차장 확충 관련 시민 인터뷰", "published": "2027-01-03T00:00:00+00:00"},
            {"video_id": "videxact001", "title": "[단독] 울산 공영주차장 확충 | UBC 뉴스", "published": "2027-01-01T00:00:00+00:00"},
            {"video_id": "vidunrel001", "title": "오늘의 날씨와 교통 정보", "published": "2027-01-04T00:00:00+00:00"},
        ]
        cands = yt.match_videos("울산 공영주차장 확충", videos, limit=5)
        self.assertGreaterEqual(len(cands), 2)
        self.assertEqual(cands[0]["video_id"], "videxact001")
        self.assertEqual(cands[0]["match_type"], "exact")
        self.assertEqual(cands[0]["score"], 1.0)
        self.assertTrue(all(c["video_id"] != "vidunrel001" for c in cands))
        non_exact = [c for c in cands if c["match_type"] != "exact"]
        self.assertTrue(non_exact)
        self.assertIn(non_exact[0]["match_type"], ("contains", "tokens"))
        self.assertLess(non_exact[0]["score"], 1.0)

    def test_04_contains_and_token_similarity_fallback(self):
        m = yt.score_title_pair("울산 공영주차장 확충", "울산 공영주차장 확충 사업 본격 추진")
        self.assertEqual(m["match_type"], "contains")
        self.assertTrue(0.6 <= m["score"] < 1.0)
        m2 = yt.score_title_pair("부산항 신항 배후단지 개발", "배후단지 개발 부산항 신항 현장")
        self.assertIn(m2["match_type"], ("contains", "tokens"))
        self.assertGreater(m2["score"], 0.3)
        self.assertIsNone(yt.score_title_pair("", "제목"))
        self.assertIsNone(yt.score_title_pair("울산 공영주차장 확충", "오늘의 날씨"))

    def test_05_broadcast_candidates_by_date_and_program(self):
        cue = {"date": "2027-01-01", "news_name": "프라임뉴스", "title": "", "items": []}
        videos = [
            {"video_id": "vidprime001", "title": "프라임뉴스 2027.01.01 전체 다시보기 | UBC 뉴스",
             "published": "2027-01-01T12:00:00+00:00"},
            {"video_id": "vidsame002", "title": "[단독] 울산 공영주차장 확충 | UBC 뉴스",
             "published": "2027-01-01T09:00:00+00:00"},
            {"video_id": "vidother003", "title": "뉴스투데이 2027.01.02 다시보기",
             "published": "2027-01-02T03:00:00+00:00"},
        ]
        cands = yt.suggest_broadcast(cue, videos)
        self.assertTrue(cands)
        self.assertEqual(cands[0]["video_id"], "vidprime001")
        self.assertIn("program", cands[0]["match_type"])
        self.assertTrue(all(c["video_id"] != "vidother003" for c in cands))

    def test_06_suggest_for_cue_items_and_no_mutation(self):
        cue = {
            "date": "2027-01-01", "news_name": "프라임뉴스", "title": "정오 종합뉴스",
            "youtube_url": "", "items": [
                {"id": "it_custom01", "order": 1, "title": "전타이틀", "custom": True},
                {"id": "it_art00001", "order": 2, "title": "울산 공영주차장 확충", "article_id": "art_1",
                 "youtube_url": ""},
                {"id": "it_plat0002", "order": 3, "title": "리포트 2", "placeholder": True},
                {"id": "it_art00002", "order": 4, "title": "태화강 수질 개선", "article_id": "art_2"},
            ],
        }
        snapshot = copy.deepcopy(cue)
        videos = [
            {"video_id": "videxact001", "title": "[단독] 울산 공영주차장 확충 | UBC 뉴스",
             "published": "2027-01-01T09:00:00+00:00"},
            {"video_id": "vidprime001", "title": "프라임뉴스 2027.01.01 전체 다시보기 | UBC 뉴스",
             "published": "2027-01-01T12:00:00+00:00"},
            {"video_id": "vidtaehwa01", "title": "태화강 수질 개선 (영상) | UBC 뉴스",
             "published": "2027-01-01T08:00:00+00:00"},
        ]
        res = yt.suggest_for_cue(cue, videos)
        self.assertEqual(cue, snapshot)   # 추천은 큐시트를 바꾸지 않는다(자동 덮어쓰기 금지)
        self.assertEqual(res["videos_count"], 3)
        by_item = {g["item_id"]: g["candidates"] for g in res["items"]}
        self.assertIn("it_art00001", by_item)
        self.assertEqual(by_item["it_art00001"][0]["video_id"], "videxact001")
        self.assertEqual(by_item["it_art00001"][0]["match_type"], "exact")
        self.assertEqual(by_item["it_art00001"][0]["match_label"], "정확 일치")
        self.assertNotIn("it_plat0002", by_item)   # 빈칸(placeholder)은 제외
        self.assertEqual(by_item["it_art00002"][0]["video_id"], "vidtaehwa01")
        self.assertEqual(by_item["it_art00002"][0]["match_type"], "exact")


# ═══════════════════════════════════════════════════════════════════
# 4) Store — 저장·수정·삭제·권한·기사 연계·확정본
# ═══════════════════════════════════════════════════════════════════
class StoreYouTubeReplayTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_v224_store_")
        self.store = store_mod.Store(self.dir)
        self.store.set_admin_password("1234")
        self.store.create_user("김기자", "1111", role="reporter")
        self.store.create_user("박아나", "2222", role="anchor")
        self.store.create_user("이보기", "3333", role="viewer")
        kim = self.store.find_user_by_name("김기자")
        park = self.store.find_user_by_name("박아나")
        self.kim = {"id": kim["id"], "name": "김기자", "role": "reporter"}
        self.anchor = {"id": park["id"], "name": "박아나", "role": "anchor"}
        self.date = "2027-01-01"
        self.news = self.store.default_program_id()
        self.art = self.store.create_article({
            "title": "울산 공영주차장 확충", "type": "리포트",
            "anchor": "울산 공영주차장 확충 소식입니다.", "body": "본문입니다. " * 10,
            "air_date": self.date,
        }, self.kim)
        self.store.review_article(self.art["id"], "approve", "승인", ADMIN)
        self.cue = self.store.add_cue_item(self.date, self.news, self.art["id"], ADMIN)
        self.item_id = self.cue["items"][0]["id"]

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_01_cue_level_save_update_delete_and_read(self):
        url1 = "https://youtu.be/" + VID + "?t=120"
        doc = self.store.set_cue_youtube(self.date, self.news, url1, ADMIN)
        self.assertEqual(doc["youtube_url"], "https://www.youtube.com/watch?v=" + VID + "&t=120")
        got = self.store.get_cuesheet(self.date, self.news, create=False)
        self.assertEqual(got["youtube_url"], "https://www.youtube.com/watch?v=" + VID + "&t=120")
        self.assertEqual(self.store.list_cuesheets(date=self.date)[0]["youtube_url"],
                         "https://www.youtube.com/watch?v=" + VID + "&t=120")
        url2 = "https://www.youtube.com/watch?v=abcdefghijk"
        self.store.set_cue_youtube(self.date, self.news, url2, ADMIN)
        self.assertEqual(self.store.get_cuesheet(self.date, self.news)["youtube_url"], url2)
        cleared = self.store.set_cue_youtube(self.date, self.news, "", ADMIN)
        self.assertEqual(cleared["youtube_url"], "")
        self.assertEqual(self.store.get_cuesheet(self.date, self.news)["youtube_url"], "")
        # 파일에도 youtube_url 키가 남는다(JSON 필드 추가 방식)
        path = os.path.join(self.dir, "cuesheets", f"cue_{self.date}_{self.news}.json")
        raw = json.load(open(path, encoding="utf-8"))
        self.assertIn("youtube_url", raw)

    def test_02_item_level_save_update_delete_and_article_link(self):
        url = "https://www.youtube.com/watch?v=" + VID
        doc = self.store.set_item_youtube(self.date, self.news, self.item_id, url, ADMIN)
        self.assertEqual(doc["items"][0]["youtube_url"], url)
        pub = self.store.get_article_public(self.art["id"], self.anchor)
        self.assertEqual(pub["youtube_url"], url)   # 기사 보기에도 ▶ 방송 영상 보기 링크
        self.assertEqual(self.store.list_articles(date=self.date)[0]["youtube_url"], url)
        url2 = "https://youtu.be/abcdefghijk"
        self.store.set_item_youtube(self.date, self.news, self.item_id, url2, ADMIN)
        self.assertEqual(self.store.get_article_public(self.art["id"])["youtube_url"],
                         "https://www.youtube.com/watch?v=abcdefghijk")
        self.store.set_item_youtube(self.date, self.news, self.item_id, "", ADMIN)
        self.assertEqual(self.store.get_cuesheet(self.date, self.news)["items"][0]["youtube_url"], "")
        self.assertEqual(self.store.get_article_public(self.art["id"])["youtube_url"], "")

    def test_03_invalid_urls_rejected_and_not_saved(self):
        for bad in ("javascript:alert(1)", "data:text/html,hi", "https://evil.com/watch?v=" + VID,
                    "https://www.youtube.com/channel/" + VALID_CID):
            with self.subTest(bad=bad):
                with self.assertRaises(store_mod.ValidationError):
                    self.store.set_cue_youtube(self.date, self.news, bad, ADMIN)
                with self.assertRaises(store_mod.ValidationError):
                    self.store.set_item_youtube(self.date, self.news, self.item_id, bad, ADMIN)
        self.assertEqual(self.store.get_cuesheet(self.date, self.news)["youtube_url"], "")
        self.assertEqual(self.store.get_cuesheet(self.date, self.news)["items"][0]["youtube_url"], "")
        # 기사 저장 경로도 같은 검증을 쓴다
        with self.assertRaises(store_mod.ValidationError):
            self.store.update_article(self.art["id"], {"youtube_url": "javascript:alert(1)"}, ADMIN)

    def test_04_permissions_only_cue_edit_can_change_but_anyone_reads(self):
        url = "https://www.youtube.com/watch?v=" + VID
        for actor in (self.kim, self.anchor):
            with self.subTest(role=actor["role"]):
                with self.assertRaises(store_mod.PermissionDenied):
                    self.store.set_cue_youtube(self.date, self.news, url, actor)
                with self.assertRaises(store_mod.PermissionDenied):
                    self.store.set_item_youtube(self.date, self.news, self.item_id, url, actor)
        self.store.set_cue_youtube(self.date, self.news, url, ADMIN)
        self.store.set_item_youtube(self.date, self.news, self.item_id, url, ADMIN)
        # 읽기 전용도 링크가 담긴 큐시트를 그대로 읽는다
        doc = self.store.get_cuesheet(self.date, self.news, create=False)
        self.assertEqual(doc["youtube_url"], url)
        self.assertEqual(doc["items"][0]["youtube_url"], url)

    def test_05_locked_and_finalized_cue_still_accepts_youtube_links(self):
        url = "https://www.youtube.com/watch?v=" + VID
        self.store.confirm_cuesheet(self.date, self.news, ADMIN)
        self.store.complete_cuesheet(self.date, self.news, ADMIN)
        self.assertTrue(self.store.get_cuesheet(self.date, self.news)["finalized"])
        with self.assertRaises(store_mod.Locked):
            self.store.save_cuesheet(self.date, self.news, {"title": "못 고침"}, ADMIN)
        doc = self.store.set_cue_youtube(self.date, self.news, url, ADMIN)
        self.assertEqual(doc["youtube_url"], url)
        self.assertTrue(doc["finalized"])
        doc = self.store.set_item_youtube(self.date, self.news, self.item_id, url, ADMIN)
        self.assertEqual(doc["items"][0]["youtube_url"], url)
        self.assertEqual(doc["status"], "confirmed")

    def test_06_save_cuesheet_carries_youtube_url_for_custom_and_article(self):
        url = "https://www.youtube.com/watch?v=" + VID
        custom = {"title": "오프닝 타이틀", "type": "타이틀", "duration_sec": 5, "youtube_url": url}
        payload = {"youtube_url": url, "items": [
            {"id": self.item_id, "article_id": self.art["id"], "youtube_url": url},
            custom,
        ]}
        doc = self.store.save_cuesheet(self.date, self.news, payload, ADMIN)
        self.assertEqual(doc["youtube_url"], url)
        self.assertEqual(doc["items"][0]["youtube_url"], url)
        self.assertEqual(doc["items"][1]["youtube_url"], url)
        # 잘못된 링크가 payload 로 들어오면 거부
        with self.assertRaises(store_mod.ValidationError):
            self.store.save_cuesheet(self.date, self.news, {"youtube_url": "javascript:alert(1)"}, ADMIN)

    def test_07_settings_youtube_channel_id_validated(self):
        self.assertEqual(self.store.settings_public()["youtube_channel_id"], "")
        pub = self.store.update_settings({"youtube_channel_id": VALID_CID}, ADMIN)
        self.assertEqual(pub["youtube_channel_id"], VALID_CID)
        with self.assertRaises(store_mod.ValidationError):
            self.store.update_settings({"youtube_channel_id": "https://evil.com/UC123"}, ADMIN)
        self.assertEqual(self.store.settings_public()["youtube_channel_id"], VALID_CID)
        pub = self.store.update_settings({"youtube_channel_id": ""}, ADMIN)
        self.assertEqual(pub["youtube_channel_id"], "")

    def test_08_sqlite_cache_and_supabase_row_include_youtube_fields(self):
        url = "https://www.youtube.com/watch?v=" + VID
        self.store.set_cue_youtube(self.date, self.news, url, ADMIN)
        self.store.set_item_youtube(self.date, self.news, self.item_id, url, ADMIN)
        self.store.update_settings({"youtube_channel_id": VALID_CID}, ADMIN)
        cache = local_cache_mod.LocalCache(self.store)
        cache.sync()
        conn = sqlite3.connect(cache.path)
        try:
            row = conn.execute("SELECT body FROM docs WHERE key LIKE 'cuesheets/%'").fetchone()
            doc = json.loads(row[0])
            self.assertEqual(doc["youtube_url"], url)
            self.assertEqual(doc["items"][0]["youtube_url"], url)
        finally:
            conn.close()
        doc = self.store.get_cuesheet(self.date, self.news)
        srow = supabase_mod.SupabaseSync.cuesheet_row(doc)
        self.assertEqual(srow["data"]["youtube_url"], url)
        self.assertEqual(srow["data"]["items"][0]["youtube_url"], url)
        arow = supabase_mod.SupabaseSync.article_row(self.store.get_article_public(self.art["id"]))
        self.assertEqual(arow["data"]["youtube_url"], url)

    def test_09_suggestion_service_does_not_write_cue(self):
        videos = [{"video_id": "videxact001", "title": "[단독] 울산 공영주차장 확충 | UBC 뉴스",
                   "published": "2027-01-01T09:00:00+00:00"}]
        before = copy.deepcopy(self.store.get_cuesheet(self.date, self.news))
        res = yt.suggest_for_cue(before, videos)
        self.assertTrue(res["items"])
        self.assertEqual(res["items"][0]["candidates"][0]["match_type"], "exact")
        after = self.store.get_cuesheet(self.date, self.news)
        self.assertEqual(after, before)   # 적용 전에는 아무것도 바뀌지 않는다
        self.assertEqual(after["youtube_url"], "")
        self.assertEqual(after["items"][0]["youtube_url"], "")


# ═══════════════════════════════════════════════════════════════════
# 5) 실제 서버 API · 정적 UI 배선
# ═══════════════════════════════════════════════════════════════════
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(data_dir: str):
    port = free_port()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1", NEWSDESK_QUIET="1")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data_dir, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            c.request("GET", "/api/health")
            r = c.getresponse(); r.read(); c.close()
            if r.status == 200:
                break
        except Exception:
            time.sleep(0.15)
    else:
        proc.kill()
        raise RuntimeError("서버가 뜨지 않았습니다.")
    return proc, port


def stop_server(proc):
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    except Exception:
        pass


def http_call(port: int, method: str, path: str, body=None, token: str | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    hdrs = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    conn.request(method, path, body=data, headers=hdrs)
    resp = conn.getresponse()
    raw = resp.read()
    status = resp.status
    conn.close()
    try:
        return status, json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        return status, raw


def read_doc(name: str) -> str:
    return open(os.path.join(DOCS, name), encoding="utf-8").read()


class StaticV224Test(unittest.TestCase):
    def test_01_index_html_youtube_ui(self):
        idx = read_doc("index.html")
        for needle in ("cue-yt-bar", "yt-link-modal", "yt-link-input", "yt-suggest-modal",
                       "yt-suggest-body", "panel-youtube", "set-youtube-channel", "set-youtube-save"):
            self.assertIn(needle, idx, needle)

    def test_02_app_js_wires_safe_links_and_apply_button(self):
        app = read_doc("app.js")
        for needle in ("ytSafeUrl", "ytItemBadgeHtml", "renderCueYtBar", "openYtLinkModal",
                       "openYtSuggestModal", "applyYtSuggestion", "data-yt-apply", "정확 일치",
                       "noopener noreferrer", "API.setCueYoutube", "API.setCueItemYoutube",
                       "API.youtubeSuggest", "bindYoutubeReplay"):
            self.assertIn(needle, app, needle)
        # 위험한 스킴을 url 로 그대로 쓰지 않는다 — ytSafeUrl 검증을 거친 href 만 만든다
        self.assertIn("function ytWatchAttrs(u)", app)
        self.assertNotIn("javascript:alert", app)

    def test_03_sync_and_print_and_css(self):
        sync = read_doc("sync.js")
        self.assertGreaterEqual(sync.count("async setCueYoutube("), 2)
        self.assertGreaterEqual(sync.count("async setCueItemYoutube("), 2)
        self.assertGreaterEqual(sync.count("async youtubeSuggest("), 2)
        self.assertGreaterEqual(sync.count("async youtubeFeed("), 2)
        self.assertIn("function ytSafeUrlLocal", sync)
        pr = read_doc("print.js")
        self.assertIn("ytMiniBadge", pr)
        self.assertIn("noopener noreferrer", pr)
        css = open(os.path.join(DOCS, "styles_v2.css"), encoding="utf-8").read()
        for needle in (".cue-yt-bar", ".yt-badge", ".yt-cand.exact", ".yt-suggest-card", ".yt-mini"):
            self.assertIn(needle, css, needle)


class LiveApiV224Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_v224_api_")
        cls.proc, cls.port = start_server(cls.data)
        s, b = http_call(cls.port, "POST", "/api/setup", {"password": ADMIN_PW})
        assert s == 200, (s, b)
        s, b = http_call(cls.port, "POST", "/api/auth/login", {"mode": "admin", "password": ADMIN_PW})
        assert s == 200 and b.get("token"), (s, b)
        cls.adm = b["token"]
        for name, pin, role in (("김기자", "1111", "reporter"), ("박아나", "2222", "anchor"),
                                ("이보기", "3333", "viewer")):
            s, b = http_call(cls.port, "POST", "/api/users",
                             {"name": name, "pin": pin, "role": role}, cls.adm)
            assert s == 201, (s, b)
        cls.rep = http_call(cls.port, "POST", "/api/auth/login", {"name": "김기자", "pin": "1111"})[1]["token"]
        cls.anchor = http_call(cls.port, "POST", "/api/auth/login", {"name": "박아나", "pin": "2222"})[1]["token"]
        cls.viewer = http_call(cls.port, "POST", "/api/auth/login", {"name": "이보기", "pin": "3333"})[1]["token"]
        cls.date = "2027-01-01"
        cls.news = "news1"
        s, b = http_call(cls.port, "POST", "/api/articles", {
            "title": "울산 공영주차장 확충", "type": "리포트",
            "anchor": "울산 공영주차장 확충 소식입니다.", "body": "본문입니다. " * 10,
            "air_date": cls.date,
        }, cls.rep)
        assert s == 201, (s, b)
        cls.article_id = b["article"]["id"]
        s, b = http_call(cls.port, "POST", f"/api/articles/{cls.article_id}/submit", {}, cls.rep)
        assert s == 200, (s, b)
        s, b = http_call(cls.port, "POST", f"/api/articles/{cls.article_id}/review",
                         {"decision": "approve", "note": "승인"}, cls.adm)
        assert s == 200, (s, b)
        s, b = http_call(cls.port, "POST", f"/api/cuesheets/{cls.date}/{cls.news}/items",
                         {"article_id": cls.article_id}, cls.adm)
        assert s in (200, 201), (s, b)
        cls.item_id = b["cuesheet"]["items"][0]["id"]

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc)
        shutil.rmtree(cls.data, ignore_errors=True)

    def test_01_cue_and_item_youtube_api_lifecycle(self):
        url = "https://youtu.be/" + VID + "?t=120"
        s, b = http_call(self.port, "PUT", f"/api/cuesheets/{self.date}/{self.news}/youtube",
                         {"url": url}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["youtube_url"], "https://www.youtube.com/watch?v=" + VID + "&t=120")
        s, b = http_call(self.port, "POST",
                         f"/api/cuesheets/{self.date}/{self.news}/items/{self.item_id}/youtube",
                         {"url": "https://www.youtube.com/watch?v=" + VID}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["items"][0]["youtube_url"], "https://www.youtube.com/watch?v=" + VID)
        # 읽기 전용(아나운서)도 큐시트에서 링크를 본다
        s, b = http_call(self.port, "GET", f"/api/cuesheets/{self.date}/{self.news}", token=self.anchor)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["youtube_url"], "https://www.youtube.com/watch?v=" + VID + "&t=120")
        self.assertEqual(b["cuesheet"]["items"][0]["youtube_url"], "https://www.youtube.com/watch?v=" + VID)
        # 기사 상세에도 연결된다
        s, b = http_call(self.port, "GET", f"/api/articles/{self.article_id}", token=self.viewer)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["article"]["youtube_url"], "https://www.youtube.com/watch?v=" + VID)

    def test_02_api_permissions_and_dangerous_urls(self):
        path_cue = f"/api/cuesheets/{self.date}/{self.news}/youtube"
        path_item = f"/api/cuesheets/{self.date}/{self.news}/items/{self.item_id}/youtube"
        for token, role in ((self.rep, "reporter"), (self.anchor, "anchor")):
            with self.subTest(role=role):
                s, b = http_call(self.port, "PUT", path_cue, {"url": "https://youtu.be/" + VID}, token)
                self.assertEqual(s, 403, b)
                s, b = http_call(self.port, "POST", path_item, {"url": "https://youtu.be/" + VID}, token)
                self.assertEqual(s, 403, b)
        for bad in ("javascript:alert(1)", "data:text/html,hi", "https://evil.com/watch?v=" + VID):
            with self.subTest(bad=bad):
                s, b = http_call(self.port, "PUT", path_cue, {"url": bad}, self.adm)
                self.assertEqual(s, 422, b)
                s, b = http_call(self.port, "POST", path_item, {"url": bad}, self.adm)
                self.assertEqual(s, 422, b)

    def test_03_locked_cue_still_accepts_link_from_desk(self):
        s, b = http_call(self.port, "POST", f"/api/cuesheets/{self.date}/{self.news}/confirm", {}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertTrue(b["cuesheet"]["locked"])
        s, b = http_call(self.port, "POST", f"/api/cuesheets/{self.date}/{self.news}/complete", {}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertTrue(b["cuesheet"]["finalized"])
        s, b = http_call(self.port, "PUT", f"/api/cuesheets/{self.date}/{self.news}/youtube",
                         {"url": "https://www.youtube.com/watch?v=" + VID}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["cuesheet"]["youtube_url"], "https://www.youtube.com/watch?v=" + VID)
        self.assertTrue(b["cuesheet"]["finalized"])

    def test_04_settings_channel_id_and_suggest_without_channel(self):
        # 채널 ID 없음 → 추천·피드 모두 200 + 친절한 ok:false (화면 멈춤 없음)
        s, b = http_call(self.port, "GET", f"/api/cuesheets/{self.date}/{self.news}/youtube-suggest",
                         token=self.adm)
        self.assertEqual(s, 200, b)
        self.assertFalse(b["ok"])
        self.assertEqual(b["broadcast"], [])
        self.assertEqual(b["items"], [])
        self.assertIn("채널", b["message"])
        s, b = http_call(self.port, "GET", "/api/youtube/feed", token=self.adm)
        self.assertEqual(s, 200, b)
        self.assertFalse(b["ok"])
        self.assertEqual(b["videos"], [])
        # 잘못된 채널 ID → 422 (요청 자체를 거부)
        s, b = http_call(self.port, "PUT", "/api/settings", {"youtube_channel_id": "https://evil.com/x"}, self.adm)
        self.assertEqual(s, 422, b)
        s, b = http_call(self.port, "GET", "/api/youtube/feed?channel_id=not-a-channel", token=self.adm)
        self.assertEqual(s, 422, b)
        s, b = http_call(self.port, "PUT", "/api/settings", {"youtube_channel_id": VALID_CID}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["settings"]["youtube_channel_id"], VALID_CID)
        s, b = http_call(self.port, "GET", "/api/youtube/feed?channel_id=" + "UC" + "x" * 21, token=self.adm)
        self.assertEqual(s, 422, b)
        # 설정을 비워 둔다
        s, b = http_call(self.port, "PUT", "/api/settings", {"youtube_channel_id": ""}, self.adm)
        self.assertEqual(s, 200, b)
        self.assertEqual(b["settings"]["youtube_channel_id"], "")


if __name__ == "__main__":
    unittest.main()
