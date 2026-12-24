# -*- coding: utf-8 -*-
"""v2.1 사진 첨부 · CG실 작업 의뢰 · 인앱 알림(양방향) · E-VCR 재생목록 내보내기 테스트.

실행: python3 -m pytest tests/test_attachments_cg.py -q
"""
from __future__ import annotations

import base64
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
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
sys.path.insert(0, os.path.join(ROOT, "desktop"))

import exporters  # noqa: E402
import store as store_mod  # noqa: E402

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")

# 작은 유효 이미지 샘플(매직바이트 포함)
PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
JPEG_B64 = ("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
            "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA"
            "AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q==")
GIF_B64 = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
WEBP_B64 = "UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA"


def free_port() -> int:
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


class AttachCgTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="nd_att_cg_")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, NEWSDESK_QUIET="1", PYTHONIOENCODING="utf-8", NEWSDESK_NO_SAMPLE_SEED="1")
        cls.proc = subprocess.Popen([sys.executable, SERVER, "--port", str(cls.port), "--no-browser",
                                     "--data", cls.data, "--host", "127.0.0.1"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
        cls.api = Api(cls.base)
        for _ in range(80):
            try:
                if cls.api.call("/api/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("서버가 뜨지 않았습니다.")
        cls.api.call("/api/setup", "POST", {"password": "1234"})
        cls.adm = cls._login({"mode": "admin", "password": "1234"})
        for name, pin, role in (("김기자", "1111", "reporter"), ("박기자", "2222", "reporter"),
                                ("이송출", "3333", "editor"), ("최앵커", "4444", "anchor"),
                                ("정데스크", "5555", "desk"), ("박피디", "6666", "reporter"),
                                ("최기자", "7777", "reporter")):
            cls.api.call("/api/users", "POST", {"name": name, "pin": pin, "role": role}, cls.adm)
        cls.kim = cls._login({"name": "김기자", "pin": "1111"})
        cls.park = cls._login({"name": "박기자", "pin": "2222"})
        cls.editor = cls._login({"name": "이송출", "pin": "3333"})
        cls.anchor = cls._login({"name": "최앵커", "pin": "4444"})
        cls.desk = cls._login({"name": "정데스크", "pin": "5555"})
        cls.pd = cls._login({"name": "박피디", "pin": "6666"})
        cls.other = cls._login({"name": "최기자", "pin": "7777"})
        # 기사 1건 + 오늘 모닝와이드 큐시트(PD = 박피디)
        st, b = cls.api.call("/api/articles", "POST", {
            "title": "부산시, 시내버스 노선 다음 달부터 개편", "type": "리포트",
            "anchor": "시내버스 노선이 다음 달부터 바뀝니다.", "body": "주요 노선 12개의 배차가 조정됩니다.",
            "clip_id": "1223_1R_01.mp4", "air_date": TODAY,
            "subtitles": "시내버스 노선 개편\n다음 달 1일부터 적용",
        }, cls.kim)
        assert st == 201, b
        cls.article = b["article"]
        cls.article_id = cls.article["id"]
        st, b = cls.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {
            "staff": {"pd": "박피디", "writer": "정데스크", "anchor": "최앵커", "td": "이송출"},
        }, cls.adm)
        assert st == 200, b
        st, b = cls.api.call(f"/api/cuesheets/{TODAY}/news1/items", "POST",
                             {"article_id": cls.article_id}, cls.adm)
        assert st == 201, b
        # 큐시트의 PD 이름이 새어진 상태 재확인
        cls.api.call(f"/api/cuesheets/{TODAY}/news1", "PUT", {"staff": {"pd": "박피디"}}, cls.adm)

    @classmethod
    def _login(cls, body):
        st, b = cls.api.call("/api/auth/login", "POST", body)
        assert st == 200, b
        return b["token"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data, ignore_errors=True)

    def upload(self, token, filename, b64, mime=None, caption="", extra=None):
        body = {"filename": filename, "data_base64": b64, "caption": caption}
        if mime:
            body["mime"] = mime
        if extra:
            body.update(extra)
        return self.api.call("/api/attachments", "POST", body, token)

    # ── 1. 사진 첨부: 업로드·조회·캡션·재열기 유지 ──────────────────────
    def test_01_upload_article_attach_reopen(self):
        st, b = self.upload(self.kim, "현장사진.png", PNG_B64, "image/png", "시내버스 정류소 현장")
        self.assertEqual(st, 201, b)
        att = b["attachment"]
        self.assertTrue(att["id"].startswith("att_"))
        self.assertEqual(att["mime"], "image/png")
        self.assertEqual(att["url"], f"/api/attachments/{att['id']}")
        self.assertEqual(att["caption"], "시내버스 정류소 현장")
        # JPG·GIF·WEBP 도 허용
        for fn, b64, mime in (("a.jpg", JPEG_B64, "image/jpeg"), ("b.gif", GIF_B64, "image/gif"),
                              ("c.webp", WEBP_B64, "image/webp")):
            st, b2 = self.upload(self.kim, fn, b64, mime)
            self.assertEqual(st, 201, (fn, b2))
        # 사진을 붙여 기사 생성
        st, b = self.api.call("/api/articles", "POST", {
            "title": "사진 첨부 기사", "type": "리포트", "anchor": "멘트", "body": "본문",
            "air_date": TODAY, "attachments": [{"id": att["id"], "caption": att["caption"]}],
        }, self.kim)
        self.assertEqual(st, 201, b)
        art = b["article"]
        self.assertEqual(len(art["attachments"]), 1)
        self.assertEqual(art["attachments"][0]["url"], f"/api/attachments/{att['id']}")
        # 재오픈(조회) 해도 첨부 유지
        st, b = self.api.call(f"/api/articles/{art['id']}", token=self.kim)
        self.assertEqual(st, 200)
        self.assertEqual(len(b["article"]["attachments"]), 1)
        self.assertEqual(b["article"]["attachments"][0]["caption"], "시내버스 정류소 현장")
        # 목록 요약에도 개수
        st, b = self.api.call("/api/articles?q=사진 첨부 기사", token=self.kim)
        self.assertEqual(b["articles"][0]["attachment_count"], 1)
        # 설명 수정 + 원고 저장 후에도 유지
        st, b = self.api.call(f"/api/articles/{art['id']}", "PUT", {
            "body": "본문 수정", "attachments": [{"id": att["id"], "caption": "캡션 수정됨"}],
        }, self.kim)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["article"]["attachments"][0]["caption"], "캡션 수정됨")
        # 원본 파일 내려받기 — 토큰으로 접근
        st, raw, headers = self.api.call(f"/api/attachments/{att['id']}?token={self.kim}", raw=True)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertEqual(raw, base64.b64decode(PNG_B64))
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")

    # ── 2. 사진 첨부: 비정상 파일·경로 조작·RBAC 차단 ───────────────────
    def test_02_upload_rejects_bad_files_and_rbac(self):
        # 허용하지 않는 확장자
        st, b = self.upload(self.kim, "evil.svg", base64.b64encode(b"<svg/>").decode())
        self.assertEqual(st, 422, b)
        st, b = self.upload(self.kim, "evil.exe", PNG_B64)
        self.assertEqual(st, 422, b)
        # 확장자 위장(내용은 PNG 인데 .jpg)
        st, b = self.upload(self.kim, "fake.jpg", PNG_B64, "image/jpeg")
        self.assertEqual(st, 422, b)
        # 내용이 이미지가 아님
        st, b = self.upload(self.kim, "fake.png", base64.b64encode(b"not an image at all").decode())
        self.assertEqual(st, 422, b)
        # 선언 MIME 불일치
        st, b = self.upload(self.kim, "ok.png", PNG_B64, "text/html")
        self.assertEqual(st, 422, b)
        # 경로 조작(상위 폴더, 슬래시)
        for bad in ("../../evil.png", "..\\..\\evil.png", "sub/dir.png"):
            st, b = self.upload(self.kim, bad, PNG_B64)
            self.assertEqual(st, 422, (bad, b))
        # 경로 조작을 섞은 주소는 404
        st, raw, _ = self.api.call("/api/attachments/..%2F..%2Fsettings.json", raw=True)
        self.assertEqual(st, 404)
        # 무권한(아나운서)은 업로드·조회·삭제 모두 403
        st, b = self.upload(self.anchor, "a.png", PNG_B64, "image/png")
        self.assertEqual(st, 403, b)
        st, b = self.api.call("/api/articles", "POST", {"title": "x"}, self.anchor)
        self.assertEqual(st, 403, b)
        # 아나운서는 첨부 사진 열람 불가(기사 보기 권한 없음)
        st, b = self.upload(self.kim, "secret.png", PNG_B64, "image/png")
        att_id = b["attachment"]["id"]
        st, b = self.api.call("/api/articles", "POST", {
            "title": "김기자 사진 기사", "type": "단신", "anchor": "ㅇ", "body": "ㅇ", "air_date": TODAY,
            "attachments": [{"id": att_id}],
        }, self.kim)
        self.assertEqual(st, 201, b)
        secret_art_id = b["article"]["id"]
        st, _ = self.api.call(f"/api/attachments/{att_id}", token=self.anchor)
        self.assertEqual(st, 403)
        # 토큰 없으면 401
        st, _ = self.api.call(f"/api/attachments/{att_id}")
        self.assertEqual(st, 401)
        # 남의 기사 사진은 삭제 불가, 본인은 삭제 가능
        st, _ = self.api.call(f"/api/attachments/{att_id}", "DELETE", None, self.park)
        self.assertEqual(st, 403)
        st, _ = self.api.call(f"/api/attachments/{att_id}", "DELETE", None, self.anchor)
        self.assertEqual(st, 403)
        st, b = self.api.call(f"/api/attachments/{att_id}", "DELETE", None, self.kim)
        self.assertEqual(st, 200, b)
        st, _ = self.api.call(f"/api/attachments/{att_id}", token=self.kim)
        self.assertEqual(st, 404)
        self.api.call(f"/api/articles/{secret_art_id}", "DELETE", None, self.kim)
        # 분리된(어느 기사에도 없는) 미참조 업로드 파일은 관리자 정리로 지울 수 있다
        st, b = self.upload(self.kim, "orphan.png", PNG_B64, "image/png")
        orphan_id = b["attachment"]["id"]
        st, _ = self.api.call("/api/attachments/prune", "POST", {}, self.kim)
        self.assertEqual(st, 403)
        st, r = self.api.call("/api/attachments/prune", "POST", {"older_than_sec": 0}, self.adm)
        self.assertEqual(st, 200, r)
        st, _ = self.api.call(f"/api/attachments/{orphan_id}", token=self.kim)
        self.assertEqual(st, 404)

    # ── 3. 사진 첨부: 기사당 20장 제한 · 기사 삭제 시 미참조 파일 정리 ─────
    def test_03_max_20_and_cleanup_on_article_delete(self):
        ids = []
        for i in range(20):
            st, b = self.upload(self.kim, f"p{i}.png", PNG_B64, "image/png")
            self.assertEqual(st, 201, b)
            ids.append(b["attachment"]["id"])
        st, b = self.api.call("/api/articles", "POST", {
            "title": "20장 기사", "type": "단신", "anchor": "ㅇ", "body": "ㅇ", "air_date": TODAY,
            "attachments": [{"id": i} for i in ids],
        }, self.kim)
        self.assertEqual(st, 201, b)
        art_id = b["article"]["id"]
        self.assertEqual(len(b["article"]["attachments"]), 20)
        # 21장째 업로드 차단
        st, b = self.upload(self.kim, "p20.png", PNG_B64, "image/png", extra={"article_id": art_id})
        self.assertEqual(st, 422, b)
        # 21장을 넘는 목록도 저장 거부
        st, b = self.api.call(f"/api/articles/{art_id}", "PUT",
                              {"attachments": [{"id": i} for i in ids + ids[:1]]}, self.kim)
        self.assertEqual(st, 422, b)
        # 사진 하나 빼고 저장하면 그 파일은 정리된다
        dropped = ids[0]
        st, b = self.api.call(f"/api/articles/{art_id}", "PUT",
                              {"attachments": [{"id": i} for i in ids[1:]]}, self.kim)
        self.assertEqual(st, 200, b)
        self.assertEqual(len(b["article"]["attachments"]), 19)
        st, _ = self.api.call(f"/api/attachments/{dropped}", token=self.kim)
        self.assertEqual(st, 404)
        # 기사 삭제 시 참조되지 않는 첨부 파일 정리
        st, b = self.api.call(f"/api/articles/{art_id}", "DELETE", None, self.kim)
        self.assertEqual(st, 200, b)
        for i in ids[1:]:
            st, _ = self.api.call(f"/api/attachments/{i}", token=self.kim)
            self.assertEqual(st, 404, i)
        # 기사 삭제 시 참조되지 않는 첨부 파일 정리 — 파일 목록에도 남아 있으면 안 된다
        names_left = os.listdir(os.path.join(self.data, "attachments"))
        for i in ids:
            self.assertFalse(any(n.startswith(i + ".") for n in names_left), i)

    # ── 4. CG 의뢰: 기사 연동 생성·상태 전환·결과 메모/첨부·필터·RBAC ──
    def test_04_cg_request_lifecycle(self):
        article_file = os.path.join(self.data, "articles", f"art_{self.article_id}.json")
        cue_dir = os.path.join(self.data, "cuesheets")
        cue_files = {n: open(os.path.join(cue_dir, n), "rb").read() for n in os.listdir(cue_dir)}
        before = open(article_file, "rb").read()

        # 아나운서·보기 권한 없는 사람은 불가
        st, b = self.api.call("/api/cg-requests", "POST", {"title": "x", "type": "그래픽"}, self.anchor)
        self.assertEqual(st, 403, b)
        st, _ = self.api.call("/api/cg-requests", token=self.anchor)
        self.assertEqual(st, 403)

        # 기사 연동 의뢰 — 제목·방송일·뉴스·PD 자동, 첨부 참고
        st, b = self.upload(self.kim, "도표참고.png", PNG_B64, "image/png", "참고 도표")
        ref_id = b["attachment"]["id"]
        st, b = self.api.call("/api/cg-requests", "POST", {
            "article_id": self.article_id, "type": "도표", "news_id": "news1",
            "body": "노선 개편 도표 — 자막·수퍼와 함께 3단으로",
            "deadline": TODAY + "T18:00", "assignee": "이송출",
            "attachments": [{"id": ref_id, "caption": "참고 도표"}],
        }, self.kim)
        self.assertEqual(st, 201, b)
        cg = b["request"]
        cg_id = cg["id"]
        self.assertEqual(cg["status"], "요청")
        self.assertEqual(cg["title"], self.article["title"])
        self.assertEqual(cg["article_title"], self.article["title"])
        self.assertEqual(cg["air_date"], TODAY)
        self.assertEqual(cg["news_name"], "모닝와이드")
        self.assertEqual(cg["news_pd"], "박피디")
        self.assertEqual(cg["requester"], "김기자")
        self.assertEqual(cg["assignee"], "이송출")
        self.assertEqual(cg["deadline"], TODAY + " 18:00")
        self.assertEqual(len(cg["attachments"]), 1)

        # 단독 의뢰(기사 없이)도 허용
        st, b = self.api.call("/api/cg-requests", "POST", {
            "title": "날씨 지도 그래픽", "type": "그래픽", "body": "내일 예보용", "news_id": "news1",
        }, self.kim)
        self.assertEqual(st, 201, b)
        solo_id = b["request"]["id"]
        self.assertEqual(b["request"]["article_id"], "")

        # 상태 전환 — 기자는 못 바꾸고, CG 담당(편집/송출, cg.work)은 바꿀 수 있다
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "제작중"}, self.kim)
        self.assertEqual(st, 403, b)
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "제작중"}, self.editor)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "제작중")

        # 완료 파일 첨부 + 결과 메모
        st, b = self.upload(self.editor, "완성도표.png", PNG_B64, "image/png", "최종 도표")
        result_id = b["attachment"]["id"]
        st, b = self.api.call(f"/api/cg-requests/{cg_id}", "PATCH", {
            "result_note": "3단 도표 완성 — 자막 2줄과 함께 내보냄", "result_files": [{"id": result_id}],
        }, self.editor)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["result_note"], "3단 도표 완성 — 자막 2줄과 함께 내보냄")
        self.assertEqual(len(b["request"]["result_files"]), 1)

        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "완료"}, self.editor)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["request"]["status"], "완료")
        self.assertTrue(b["request"]["completed_at"])
        self.assertEqual([h["status"] for h in b["request"]["status_history"]],
                         ["요청", "제작중", "완료"])

        # 필터·검색·카운터
        st, b = self.api.call("/api/cg-requests?status=완료", token=self.kim)
        self.assertEqual(st, 200)
        self.assertEqual([r["id"] for r in b["requests"]], [cg_id])
        self.assertEqual(b["counts"]["all"], 2)
        self.assertEqual(b["counts"]["완료"], 1)
        self.assertEqual(b["counts"]["요청"], 1)
        st, b = self.api.call(f"/api/cg-requests?article_id={self.article_id}", token=self.kim)
        self.assertEqual([r["id"] for r in b["requests"]], [cg_id])
        st, b = self.api.call("/api/cg-requests?q=날씨", token=self.kim)
        self.assertEqual([r["id"] for r in b["requests"]], [solo_id])
        st, b = self.api.call(f"/api/cg-requests?air_date={TODAY}", token=self.kim)
        self.assertEqual(len(b["requests"]), 1)

        # 남의 의뢰 삭제 불가 / 데스크는 삭제 가능
        st, _ = self.api.call(f"/api/cg-requests/{cg_id}", "DELETE", None, self.kim)
        self.assertEqual(st, 403)
        st, _ = self.api.call(f"/api/cg-requests/{cg_id}", "DELETE", None, self.desk)
        self.assertEqual(st, 200)
        st, _ = self.api.call(f"/api/cg-requests/{cg_id}", token=self.kim)
        self.assertEqual(st, 404)

        # 기존 기사·큐시트 파일은 전혀 손상되지 않았다
        self.assertEqual(open(article_file, "rb").read(), before)
        for n, raw in cue_files.items():
            self.assertEqual(open(os.path.join(cue_dir, n), "rb").read(), raw, n)

    # ── 5. 양방향 알림: 기사 송고 → 승인 → (CG 의뢰/수정 → 완료) ──────────
    def test_05_notifications_bidirectional(self):
        # ① 기사 송고 알림
        st, b = self.api.call("/api/articles", "POST", {
            "title": "겨울철 안전 점검 확대", "type": "리포트", "anchor": "멘트", "body": "본문", "air_date": TODAY,
        }, self.park)
        art_id = b["article"]["id"]
        st, b = self.api.call(f"/api/articles/{art_id}/submit", "POST", {}, self.park)
        self.assertEqual(st, 200, b)
        st, n = self.api.call("/api/notifications", token=self.pd)
        listed = [x for x in n["notifications"] if x.get("kind") == "article_submitted"
                  and x.get("article_id") == art_id]
        self.assertEqual(len(listed), 1, n)
        item = listed[0]
        self.assertEqual(item["title"], "겨울철 안전 점검 확대")
        self.assertEqual(item["actor"], "박기자")
        self.assertEqual(item["link"], "articles:" + art_id)
        self.assertTrue(item["at"])
        self.assertFalse(item["read"])
        self.assertGreaterEqual(n["unread"], 1)

        # ② 승인 알림
        st, b = self.api.call(f"/api/articles/{art_id}/review", "POST", {"decision": "approve", "note": "좋음"}, self.desk)
        self.assertEqual(st, 200, b)
        st, n = self.api.call("/api/notifications", token=self.park)
        appr = [x for x in n["notifications"] if x.get("kind") == "article_approved"
                and x.get("article_id") == art_id]
        self.assertEqual(len(appr), 1)
        self.assertEqual(appr[0]["actor"], "정데스크")
        self.assertIn("승인", appr[0]["message"])

        # 읽음 처리 — 다른 사람 알림은 읽을 수 없다
        st, _ = self.api.call(f"/api/notifications/{appr[0]['id']}/read", "POST", {}, self.other)
        self.assertEqual(st, 403)
        before_unread = n["unread"]
        st, r = self.api.call(f"/api/notifications/{appr[0]['id']}/read", "POST", {}, self.park)
        self.assertEqual(st, 200, r)
        self.assertTrue(r["notification"]["read"])
        self.assertEqual(r["unread"], before_unread - 1)
        st, n2 = self.api.call("/api/notifications", token=self.park)
        self.assertEqual([x["read"] for x in n2["notifications"] if x["id"] == appr[0]["id"]], [True])

        # ③ CG 의뢰 생성 → CG 담당자(이송출) 알림
        st, b = self.api.call("/api/cg-requests", "POST", {
            "article_id": art_id, "type": "인포그래픽", "body": "안전 점검 통계 정리", "assignee": "이송출",
        }, self.park)
        self.assertEqual(st, 201, b)
        cg_id = b["request"]["id"]
        st, n = self.api.call("/api/notifications", token=self.editor)
        reqs = [x for x in n["notifications"] if x.get("kind") == "cg_requested" and x.get("cg_id") == cg_id]
        self.assertEqual(len(reqs), 1, n)
        self.assertEqual(reqs[0]["article_title"], "겨울철 안전 점검 확대")
        self.assertEqual(reqs[0]["link"], "cg:" + cg_id)
        self.assertIn("이송출", reqs[0]["assignees"])
        # 관계없는 기자에게는 보이지 않는다
        st, n_other = self.api.call("/api/notifications", token=self.other)
        self.assertFalse(any(x.get("cg_id") == cg_id for x in n_other["notifications"]))

        # ④ 수정 의뢰 → CG 담당자에게 cg_revision_requested
        st, b = self.api.call(f"/api/cg-requests/{cg_id}", "PATCH",
                              {"body": "통계 연도별 2단으로 나눠 주세요"}, self.park)
        self.assertEqual(st, 200, b)
        st, n = self.api.call("/api/notifications", token=self.editor)
        revs = [x for x in n["notifications"] if x.get("kind") == "cg_revision_requested"
                and x.get("cg_id") == cg_id]
        self.assertGreaterEqual(len(revs), 1)
        self.assertIn("수정", revs[0]["message"])

        # ⑤ 완료 → 요청자·뉴스 PD(박피디)·데스크 알림 (제목·기사·완료시각·담당자·완료메모·링크)
        self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "제작중"}, self.editor)
        st, b = self.api.call(f"/api/cg-requests/{cg_id}", "PATCH",
                              {"result_note": "통계 도표 완성", "assignee": "이송출"}, self.editor)
        self.assertEqual(st, 200, b)
        st, b = self.api.call(f"/api/cg-requests/{cg_id}/status", "POST", {"status": "완료"}, self.editor)
        self.assertEqual(st, 200, b)
        done_at = b["request"]["completed_at"]
        for token in (self.park, self.pd, self.desk, self.adm):
            st, n = self.api.call("/api/notifications", token=token)
            done = [x for x in n["notifications"] if x.get("kind") == "cg_completed"
                    and x.get("cg_id") == cg_id]
            self.assertEqual(len(done), 1, token)
            d = done[0]
            self.assertEqual(d["cg_title"], "겨울철 안전 점검 확대")
            self.assertEqual(d["article_title"], "겨울철 안전 점검 확대")
            self.assertEqual(d["completed_at"], done_at)
            self.assertEqual(d["assignee"], "이송출")
            self.assertEqual(d["result_note"], "통계 도표 완성")
            self.assertEqual(d["link"], "cg:" + cg_id)

        # 모두 읽음
        st, r = self.api.call("/api/notifications/read-all", "POST", {}, self.park)
        self.assertEqual(st, 200, r)
        st, n = self.api.call("/api/notifications", token=self.park)
        self.assertEqual(n["unread"], 0)

        # 기사 이벤트 알림 — 작성자(박기자)도 자기 알림을 볼 수 있다
        st, n = self.api.call("/api/notifications", token=self.park)
        kinds = {x["kind"] for x in n["notifications"]}
        self.assertIn("article_submitted", kinds)
        self.assertIn("article_approved", kinds)

    # ── 6. E-VCR 재생목록 내보내기(JSON) — 기존 XML 과 병존 ─────────────
    def test_06_evcr_playlist_export_and_hook(self):
        # 어댑터 직접 확인
        doc = {
            "date": TODAY, "news_id": "news1", "news_name": "모닝와이드", "title": "정오 종합뉴스",
            "status": "confirmed", "generated_at": "2026-12-23T10:00:00+09:00",
            "items": [
                {"order": 1, "article_id": "art_aaaa", "title": "부산시, 시내버스 노선 다음 달부터 개편",
                 "clip_id": "1223_1R_01.mp4", "duration_sec": 95, "type": "리포트", "status": "완료",
                 "start_offset": 0, "fmt": "리포트", "custom": False},
                {"order": 2, "article_id": "", "title": "전타이틀", "clip_id": "", "duration_sec": 5,
                 "type": "전타이틀", "status": "대기", "start_offset": 95, "custom": True},
            ],
        }
        payload = exporters.render_evcr_payload(doc)
        self.assertEqual(payload["format"], "evcr-playlist/1.0")
        self.assertEqual(payload["date"], TODAY)
        self.assertEqual(payload["news_name"], "모닝와이드")
        self.assertEqual(payload["item_count"], 2)
        first = payload["items"][0]
        for key in ("order", "article_id", "title", "clip_id", "duration_sec", "item_type", "status",
                    "title_match_key"):
            self.assertIn(key, first)
        self.assertEqual(first["title_match_key"], "부산시_시내버스_노선_다음_달부터_개편")
        self.assertEqual(first["item_type"], "리포트")
        self.assertEqual(first["duration_sec"], 95)
        self.assertTrue(payload["items"][1]["custom"])
        mp = json.loads(exporters.render(doc, "evcr").decode("utf-8"))
        self.assertEqual(mp["items"][0]["clip_id"], "1223_1R_01.mp4")
        self.assertIn("evcr", exporters.FORMATS)
        # 소니·맥스나인 XML 은 그대로 병존
        self.assertIn("<CUESHEET>", exporters.render(doc, "maxnine").decode("utf-8"))
        self.assertIn("<news>", exporters.render(doc, "sony").decode("utf-8-sig"))

        # API 다운로드 — 파일명·내용
        st, raw, headers = self.api.call(
            f"/api/cuesheets/{TODAY}/news1/export?format=evcr", token=self.kim, raw=True)
        self.assertEqual(st, 200)
        disp = headers.get("Content-Disposition", "")
        self.assertIn("evcr_playlist_", disp)
        self.assertIn(f"evcr_playlist_{TODAY.replace('-', '')}_news1.json", urllib.parse.unquote(disp))
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["date"], TODAY)
        self.assertEqual(body["news_name"], "모닝와이드")
        self.assertGreaterEqual(body["item_count"], 1)
        it = body["items"][0]
        self.assertEqual(it["title"], self.article["title"])
        self.assertEqual(it["order"], 1)
        self.assertEqual(it["article_id"], self.article_id)
        self.assertEqual(it["clip_id"], "1223_1R_01.mp4")
        self.assertEqual(it["item_type"], "리포트")
        self.assertEqual(it["title_match_key"], "부산시_시내버스_노선_다음_달부터_개편")

        # E-VCR 이 직접 읽는 훅 주소
        st, b = self.api.call(f"/api/hooks/evcr?date={TODAY}&news=news1", token=self.editor)
        self.assertEqual(st, 200, b)
        self.assertEqual(b["date"], TODAY)
        self.assertEqual(b["items"][0]["article_id"], self.article_id)
        st, _ = self.api.call(f"/api/hooks/evcr?date={TODAY}&news=news1")
        self.assertEqual(st, 401)


class StoreLimitUnitTest(unittest.TestCase):
    """서버 없이 저장소 수준의 크기 제한·경로 검증."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nd_store_att_")
        self.s = store_mod.Store(self.dir)
        self.kim = {"id": "u_k", "name": "김기자", "role": "reporter"}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_attachment_size_limit_and_id_validation(self):
        old = store_mod.ATTACHMENT_MAX_BYTES
        store_mod.ATTACHMENT_MAX_BYTES = 100
        try:
            big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 200).decode()
            with self.assertRaises(store_mod.ValidationError):
                self.s.save_attachment({"filename": "big.png", "data_base64": big}, self.kim)
            ok = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()
            meta = self.s.save_attachment({"filename": "ok.png", "data_base64": ok}, self.kim)
            self.assertTrue(meta["id"].startswith("att_"))
            self.assertIsNone(self.s._attachment_file("../settings"))
            self.assertIsNone(self.s._attachment_file("../../etc/passwd"))
            with self.assertRaises(store_mod.StoreError):
                self.s.read_attachment("../settings", self.kim)
            with self.assertRaises(store_mod.PermissionDenied):
                self.s.read_attachment(meta["id"], {"id": "u_a", "name": "최앵커", "role": "anchor"})
        finally:
            store_mod.ATTACHMENT_MAX_BYTES = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
