"""Supabase 클라우드 모드 화면 테스트 (Playwright).

    · 모의 PostgREST 서버(tests/mock_supabase.py)를 띄우고 `docs/` 를 정적 서빙한다
      → GitHub Pages 처럼 '사내망 PC 서버 없이' 웹앱이 열린다.
    · 기자가 폰에서 구글 로그인 없이 이름+PIN 으로 들어와 기사를 쓰고,
      그 기사가 사내망 PC 서버로 내려오는 것까지 확인한다.
    · 데스크 설정 화면(Supabase 연결 상태)은 스크린샷으로 남긴다.

실행:
    LD_LIBRARY_PATH=/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu \\
    LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/workspace/.pwlibs/root/lib/x86_64-linux-gnu \\
    python3 tests/e2e_cloud.py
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
import urllib.error
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright, expect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "desktop", "server.py")
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.path.join(ROOT, "tests", "screenshots")
os.makedirs(SHOTS, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_supabase import MockPostgrest   # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def today_str() -> str:
    return time.strftime("%Y-%m-%d")


class Api:
    def __init__(self, base):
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
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


def seed(api: Api):
    api.call("/api/setup", "POST", {"password": "1234"})
    adm = api.call("/api/auth/login", "POST", {"mode": "admin", "password": "1234"})[1]["token"]
    for name, pin in (("김기자", "1111"), ("박기자", "2222")):
        api.call("/api/users", "POST", {"name": name, "pin": pin}, adm)
    kim = api.call("/api/auth/login", "POST", {"name": "김기자", "pin": "1111"})[1]["token"]
    art = api.call("/api/articles", "POST", {
        "title": "부산시, 시내버스 노선 다음 달부터 개편", "type": "리포트",
        "anchor": "다음 달부터 시내버스 12개 노선이 조정됩니다.",
        "body": "부산시가 다음 달 1일부터 시내버스 12개 노선을 조정합니다.\n출퇴근 시간대 배차 간격이 평균 3분 줄어듭니다.",
        "keywords": "버스,교통", "clip_id": "1210_1R_02.mp4", "air_date": today_str(),
    }, kim)[1]["article"]
    api.call(f"/api/articles/{art['id']}/submit", "POST", {}, kim)
    api.call(f"/api/articles/{art['id']}/review", "POST", {"decision": "approve", "note": "좋습니다"}, adm)
    api.call("/api/cuesheets/%s/news2/items" % today_str(), "POST", {"article_id": art["id"]}, adm)
    api.call("/api/notices", "POST", {"title": "오늘 데스크 브리핑 10:30",
                                      "body": "속보 대비 클립 ID를 먼저 확인해 주세요.", "pinned": True}, adm)
    return adm, kim, art["id"]


def main() -> int:
    data_dir = tempfile.mkdtemp(prefix="nd_cloud_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEWSDESK_QUIET="1")
    proc = subprocess.Popen([sys.executable, SERVER, "--port", str(port), "--no-browser",
                             "--data", data_dir, "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    mock = MockPostgrest(key="test-anon-key", serve_dir=DOCS).start()
    errors: list[str] = []
    results: list[tuple[str, float]] = []
    api = Api(base)

    for _ in range(80):
        try:
            if api.call("/api/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.2)

    def step(name, fn):
        t0 = time.time()
        fn()
        results.append((name, time.time() - t0))
        print(f"PASS {name} ({time.time() - t0:.1f}s)")

    try:
        adm, kim, article_id = seed(api)

        # ── 1) PC 서버를 Supabase(모의)에 연결
        def server_connect():
            s, b = api.call("/api/supabase/config", "POST",
                            {"url": mock.url, "anon_key": "test-anon-key", "auto_sync_sec": 5}, adm)
            assert s == 200 and b["ok"], b
            assert mock.rows("nd_articles"), "기사가 클라우드로 올라가야 함"
            assert mock.row("nd_meta", "users"), "사용자 목록이 클라우드로 올라가야 함"
            api.call("/api/settings", "PUT", {"sync_mode": "supabase"}, adm)
            s, b = api.call("/api/supabase/sync", "POST", {}, adm)
            assert s == 200 and b["ok"], b
        step("PC 서버 → Supabase 연결·업로드", server_connect)

        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ── 2) 폰: 서버 없이 클라우드로 바로 (GitHub Pages 흉내)
            phone = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                        is_mobile=True, has_touch=True, locale="ko-KR")
            phone.add_init_script("""
                localStorage.setItem('nd.cloud', JSON.stringify({url: %s, key: 'test-anon-key', poll: 5}));
            """ % json.dumps(mock.url))
            pg = phone.new_page()
            pg.on("pageerror", lambda e: errors.append(f"cloud pageerror: {e}"))
            pg.on("console", lambda m: errors.append(f"cloud console: {m.text}")
                  if m.type == "error" and "Failed to load resource" not in m.text else None)

            def cloud_login():
                pg.goto(mock.url + "/", wait_until="networkidle")
                expect(pg.locator("#login")).to_be_visible()
                expect(pg.locator("#login-mode-chip")).to_contain_text("클라우드")
                pg.fill("#login-name", "김기자")
                pg.fill("#login-pin", "1111")
                pg.click("#login-go")
                expect(pg.locator("#app")).to_be_visible()
                expect(pg.locator(".topbar")).to_contain_text("김기자")
                expect(pg.locator(".acard").first).to_contain_text("시내버스")
                pg.screenshot(path=os.path.join(SHOTS, "60_cloud_phone_articles.png"))
            step("폰: 클라우드 로그인(이름+PIN) · 기사 목록", cloud_login)

            def cloud_write_article():
                pg.click("#new-article")
                expect(pg.locator("#editor")).to_be_visible()
                pg.fill("#ed-title", "클라우드에서 쓴 기사 · 태풍 대비")
                pg.select_option("#ed-type", "단신")
                pg.fill("#ed-anchor", "태풍 대비 회의가 열렸습니다.")
                pg.fill("#ed-body", "시는 배수 시설과 야외 시설을 미리 점검했습니다. " * 8)
                pg.screenshot(path=os.path.join(SHOTS, "61_cloud_phone_editor.png"))
                pg.click("#ed-save")
                expect(pg.locator("#editor")).to_be_hidden()
                expect(pg.locator(".acard").first).to_contain_text("태풍 대비")
            step("폰: 클라우드에서 기사 작성", cloud_write_article)

            def cloud_push_to_cloud():
                deadline = time.time() + 15
                found = None
                while time.time() < deadline:
                    for row in mock.rows("nd_articles"):
                        if "태풍 대비" in (row.get("title") or ""):
                            found = row
                            break
                    if found:
                        break
                    time.sleep(0.4)
                assert found, "폰에서 쓴 기사가 클라우드에 올라가지 않았습니다"
                assert found["author"] == "김기자", found
                assert found["category"] == "단신"
            step("클라우드: 폰이 쓴 기사가 표에 저장됨", cloud_push_to_cloud)

            def server_pulls_cloud_article():
                s, b = api.call("/api/supabase/sync", "POST", {}, adm)
                assert s == 200 and b["ok"], b
                s, b = api.call("/api/articles?q=태풍 대비", token=adm)
                assert len(b["articles"]) == 1, b
                assert b["articles"][0]["author"] == "김기자"
            step("PC 서버: 클라우드 기사를 내려받음", server_pulls_cloud_article)

            def cloud_notices_and_cue():
                pg.click('#mainnav button[data-view="notices"]')
                expect(pg.locator(".ncard").first).to_contain_text("브리핑")
                pg.screenshot(path=os.path.join(SHOTS, "62_cloud_phone_notices.png"))
                pg.click('#mainnav button[data-view="cuesheet"]')
                expect(pg.locator("#cue-news-tabs button").first).to_be_visible()
                pg.click('#cue-news-tabs button:has-text("뉴스투데이")')
                expect(pg.locator("#rundown-list")).to_contain_text("시내버스")
                pg.screenshot(path=os.path.join(SHOTS, "63_cloud_phone_cuesheet.png"))
            step("폰: 클라우드 공지·큐시트 조회", cloud_notices_and_cue)

            def cloud_planning():
                pg.click('#mainnav button[data-view="planning"]')
                expect(pg.locator("#view-planning")).to_be_visible()
                pg.fill("#plan-title", "클라우드 기획 아이템")
                pg.fill("#plan-note", "현장 취재")
                pg.click("#plan-add-form button[type=submit]")
                expect(pg.locator("#plan-board .pcard").first.locator('input[data-pact="title"]')).to_have_value("클라우드 기획 아이템")
                pg.screenshot(path=os.path.join(SHOTS, "63b_cloud_phone_planning.png"))
                deadline = time.time() + 15
                found = False
                while time.time() < deadline:
                    for row in mock.rows("nd_plans"):
                        if "클라우드 기획 아이템" in json.dumps(row.get("data") or {}, ensure_ascii=False):
                            found = True
                            break
                    if found:
                        break
                    time.sleep(0.4)
                assert found, "기획 보드가 클라우드 nd_plans 표에 올라가지 않았습니다"
            step("폰: 클라우드 기획 보드(nd_plans)", cloud_planning)

            phone.close()

            # ── 3) 데스크: 클라우드에서 큐시트 편성(권한 유지 확인)
            desk = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            desk.add_init_script("""
                localStorage.setItem('nd.cloud', JSON.stringify({url: %s, key: 'test-anon-key', poll: 5}));
            """ % json.dumps(mock.url))
            dp = desk.new_page()
            dp.on("pageerror", lambda e: errors.append(f"desk pageerror: {e}"))

            def cloud_desk_cue():
                dp.goto(mock.url + "/", wait_until="networkidle")
                dp.click('#login-mode button[data-mode="admin"]')
                dp.fill("#login-pw", "1234")
                dp.click('#login-admin button[type="submit"]')
                expect(dp.locator("#app")).to_be_visible()
                dp.click('#mainnav button[data-view="cuesheet"]')
                dp.click('#cue-news-tabs button:has-text("뉴스투데이")')
                expect(dp.locator("#rundown-list .ritem").first).to_be_visible()
                dp.locator("#rundown-list .ritem").first.locator('select[data-act="status"]').select_option("ON AIR")
                dp.wait_for_timeout(900)
                rows = mock.rows("nd_cuesheets")
                assert rows, "큐시트가 클라우드에 있어야 함"
                assert rows[0]["data"]["items"][0]["status"] == "ON AIR", rows[0]["data"]["items"][0]
                dp.screenshot(path=os.path.join(SHOTS, "64_cloud_desk_cuesheet.png"))
            step("데스크: 클라우드에서 큐시트 편성(ON AIR)", cloud_desk_cue)

            def cloud_article_edit_refreshes_cue_and_prompter():
                """v2.0.2 UX — 클라우드에서 기사 본문을 고치면 큐시트 사본·프롬프터 스크립트도 바로 바뀐다."""
                date_js = json.dumps(today_str())
                before = dp.evaluate("""async ([d]) => {
                    const sc = await ND.cueScript(d, 'news2');
                    const cue = await ND.getCuesheet(d, 'news2');
                    return { sig: sc.content_sig, body: sc.items[0].body, cueRev: cue.rev,
                             cueBody: (cue.items[0].body || '') };
                }""", [today_str()])
                dp.click('#mainnav button[data-view="articles"]')
                dp.wait_for_timeout(400)
                dp.locator(".acard", has_text="시내버스").first.click()
                dp.wait_for_selector("#editor:not(.hidden)")
                new_body = before["body"] + "\n클라우드에서 고친 본문 문장."
                dp.fill("#ed-body", new_body)
                dp.click("#ed-save")
                dp.wait_for_selector("#editor.hidden", state="attached")
                dp.wait_for_timeout(900)
                after = dp.evaluate("""async ([d]) => {
                    const sc = await ND.cueScript(d, 'news2');
                    const cue = await ND.getCuesheet(d, 'news2');
                    return { sig: sc.content_sig, body: sc.items[0].body, cueRev: cue.rev,
                             cueBody: (cue.items[0].body || '') };
                }""", [today_str()])
                assert after["body"] == new_body, after["body"]
                assert after["cueBody"] == new_body, after["cueBody"]
                assert after["sig"] != before["sig"], (before["sig"], after["sig"])
                assert after["cueRev"] > before["cueRev"], (before["cueRev"], after["cueRev"])
            step("클라우드: 기사 수정 → 큐시트 사본·프롬프터 서명 갱신", cloud_article_edit_refreshes_cue_and_prompter)

            def cloud_settings_screen():
                dp.click('#mainnav button[data-view="settings"]')
                expect(dp.locator("#panel-supabase")).to_be_visible()
                expect(dp.locator("#sb-box")).to_contain_text("연결됨")
                dp.screenshot(path=os.path.join(SHOTS, "65_cloud_settings.png"), full_page=True)
            step("데스크: 클라우드 설정 화면", cloud_settings_screen)

            def cloud_role_admin():
                # 부장·데스크가 각자 이름 계정으로 관리자 권한을 받는 흐름
                row = dp.locator("#user-list .urow", has_text="박기자")
                row.locator('[data-uact="role"]').click()
                expect(dp.locator("#modal")).to_be_visible()
                dp.click("#modal-ok")
                dp.wait_for_timeout(1500)
                expect(dp.locator("#user-list .urow", has_text="박기자").locator(".role")).to_have_text("관리자")
                dp.screenshot(path=os.path.join(SHOTS, "69_cloud_roles.png"))

                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
                ctx.add_init_script("""
                    localStorage.setItem('nd.cloud', JSON.stringify({url: %s, key: 'test-anon-key', poll: 5}));
                """ % json.dumps(mock.url))
                pp = ctx.new_page()
                pp.on("pageerror", lambda e: errors.append(f"role pageerror: {e}"))
                pp.goto(mock.url + "/", wait_until="networkidle")
                pp.fill("#login-name", "박기자")
                pp.fill("#login-pin", "2222")
                pp.click("#login-go")
                expect(pp.locator("#app")).to_be_visible()
                expect(pp.locator("#who")).to_contain_text("관리자")     # 본인 이름 + 관리자 권한 (v2.0.2 역할 표시)
                pp.click('#mainnav button[data-view="settings"]')
                expect(pp.locator("#settings-admin")).to_be_visible()
                expect(pp.locator("#panel-my-pin")).to_be_visible()      # 본인 PIN 변경 가능
                pp.screenshot(path=os.path.join(SHOTS, "70_cloud_person_admin.png"), full_page=True)
                ctx.close()
            step("클라우드: 박기자 → 관리자 지정 후 본인 이름으로 데스크 로그인", cloud_role_admin)
            desk.close()

            # ── 4) 초대 링크 한 번으로 설정되는지
            def invite_link():
                ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
                ip = ctx.new_page()
                raw = json.dumps({"u": mock.url, "k": "test-anon-key"})
                # 초대 링크 만들기(웹이 만드는 값과 같은 형식: base64(url|key))
                import base64
                link = mock.url + "/#setup=" + urllib.parse.quote(
                    base64.b64encode(f"{mock.url}|test-anon-key".encode()).decode())
                ip.goto(link, wait_until="networkidle")
                expect(ip.locator("#login")).to_be_visible()
                expect(ip.locator("#login-mode-chip")).to_contain_text("클라우드")
                expect(ip.locator("#cloud-login-state")).to_contain_text("설정됨")
                ip.screenshot(path=os.path.join(SHOTS, "66_cloud_invite_link.png"))
                ctx.close()
            step("초대 링크로 클라우드 자동 설정", invite_link)

            # ── 5) 아무 설정이 없는 기기는 기존처럼 데모 (회귀 확인)
            def plain_demo():
                ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
                pg2 = ctx.new_page()
                pg2.goto(mock.url + "/", wait_until="networkidle")
                expect(pg2.locator("#login-mode-chip")).to_contain_text("데모")
                expect(pg2.locator("#cloud-login-open")).to_be_visible()
                pg2.screenshot(path=os.path.join(SHOTS, "67_demo_with_cloud_button.png"))
                ctx.close()
            step("설정 없는 기기: 데모 모드 + 클라우드 접속 버튼", plain_demo)

            # ── 6) PIN 해시(PBKDF2)가 PC 서버(Python)와 같은지
            def pin_hash_parity():
                ctx = browser.new_context()
                hp = ctx.new_page()
                hp.goto(mock.url + "/", wait_until="networkidle")
                salt = "00112233445566778899aabbccddeeff"
                js_hash = hp.evaluate("([salt]) => window.NDCloudFactory.pbkdf2Hex('1111', salt, 120000)", [salt])
                import hashlib
                py_hash = hashlib.pbkdf2_hmac("sha256", b"1111", bytes.fromhex(salt), 120000).hex()
                assert js_hash == py_hash, (js_hash, py_hash)
                # crypto.subtle 없이(순수 JS) 계산한 값도 같아야 한다
                js_pure = hp.evaluate("([salt]) => { const b = NDCloudFactory.pbkdf2Js('1111', "
                                      "NDCloudFactory.sha256(new Uint8Array(0)).constructor.from("
                                      "salt.match(/../g).map(h=>parseInt(h,16))), 120000); "
                                      "return Array.from(b).map(x=>x.toString(16).padStart(2,'0')).join(''); }", [salt])
                assert js_pure == py_hash, (js_pure[:16], py_hash[:16])
                ctx.close()
            step("PIN 해시: 브라우저 PBKDF2 == PC 서버(Python) PBKDF2", pin_hash_parity)

            browser.close()

        # ── 7) PC 서버 설정 화면 스크린샷 (Supabase 연결 상태)
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
            sp = ctx.new_page()
            sp.on("pageerror", lambda e: errors.append(f"server pageerror: {e}"))
            sp.goto(base + "/", wait_until="networkidle")
            sp.click('#login-mode button[data-mode="admin"]')
            sp.fill("#login-pw", "1234")
            sp.click('#login-admin button[type="submit"]')
            expect(sp.locator("#app")).to_be_visible()
            sp.click('#mainnav button[data-view="settings"]')
            expect(sp.locator("#sb-box")).to_contain_text("연결됨")
            sp.click('#sm-supabase')
            sp.screenshot(path=os.path.join(SHOTS, "68_server_supabase_settings.png"), full_page=True)
            ctx.close()
            b.close()
        print("PASS PC 서버 설정 화면(Supabase 연결) 스크린샷")

        # ── 8) 삭제 권한: 기자가 남의 기사를 지울 수 없다(클라우드에서도)
        # (앞 단계에서 박기자를 관리자로 올렸으니) 기자로 되돌린 뒤 권한을 확인한다
        s, users = api.call("/api/users", token=adm)
        park = [u for u in users["users"] if u["name"] == "박기자"][0]
        api.call(f"/api/users/{park['id']}", "PATCH", {"role": "reporter"}, adm)
        s, b = api.call("/api/articles?q=시내버스", token=adm)
        target = [a for a in b["articles"] if a["author"] == "김기자"][0]
        other = api.call("/api/auth/login", "POST", {"name": "박기자", "pin": "2222"})[1]["token"]
        s, b = api.call(f"/api/articles/{target['id']}", "DELETE", None, other)
        assert s == 403, (s, b)
        print("PASS 기자 삭제 권한 차단(클라우드 동기화 상태)")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        mock.stop()
        shutil.rmtree(data_dir, ignore_errors=True)

    print("\n--- 결과 ---")
    for name, dt in results:
        print(f"  {name}: {dt:.1f}s")
    if errors:
        print("\nJS 오류:")
        for e in errors[:20]:
            print("  ", e)
        return 1
    print("\nALL PASS — 스크린샷:", SHOTS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
