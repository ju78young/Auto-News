#!/usr/bin/env python3
"""뉴스 데스크 서버 — 인터넷 되는 PC 1대에서 실행하는 사내망 중계 서버.

  * 웹 UI(docs/) 제공: 기사 작성·검색, 뉴스별 큐시트 편성, 프롬프터, 공지, 설정
  * 로컬 데이터(data/)를 REST API 로 서빙 → 사내망 다른 PC·태블릿·폰이 접속
  * 구글 드라이브(NewsDesk_Shared/)와 주기적/수동 양방향 동기화
  * 확정·저장 때마다 송출용 큐시트 파일을 지정 폴더(네트워크 공유 포함)에 자동 저장

표준 라이브러리만 사용한다(외부 패키지 설치 불필요, 오프라인 동작).
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import platform
import queue
import re
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

import auth          # noqa: E402
import ai_search as ai_search_mod   # noqa: E402
import drive as drive_mod   # noqa: E402
import evcr_bridge   # noqa: E402
import exporters     # noqa: E402
import icons as icons_mod   # noqa: E402
import laninfo       # noqa: E402
import local_cache as local_cache_mod   # noqa: E402
import store as store_mod   # noqa: E402
import supabase as supabase_mod   # noqa: E402
import ubc_adapter   # noqa: E402
import updater       # noqa: E402
import youtube_replay   # noqa: E402
from vendor import matchum as matchum_mod   # noqa: E402  (v2.2.5 — 오프라인 맞춤법 검사, 외부 전송 0)

VERSION = "2.2.5"
# v2.2.5 — 맞춤법 검사 한 번에 허용하는 최대 글자 수(오남용·과부하 방어)
SPELLCHECK_MAX_CHARS = 50_000
APP_NAME = "NewsDesk"
KST = timezone(timedelta(hours=9))
DATE_RX = r"\d{4}-\d{2}-\d{2}"
NEWS_RX = r"[a-z0-9_]{1,24}"
# v2.2.3 — 로컬 전용 제어 API(/api/shutdown·/api/startup·/api/open-window) CSRF 방어용 실행기 헤더
LAUNCHER_HEADER = "X-NewsDesk-Launcher"
LAUNCHER_HEADER_VALUE = "newsdesk-desktop"
LOCAL_CONTROL_MESSAGES = {
    "/api/shutdown": "서버 종료는 이 PC(127.0.0.1)에서만 할 수 있습니다.",
    "/api/open-window": "창 열기는 이 PC(127.0.0.1)에서만 할 수 있습니다.",
    "/api/startup": "시작프로그램 설정은 이 PC(127.0.0.1)에서만 할 수 있습니다.",
}

# v2.2.0 (1단계 최적화) — 정적 자산·JSON 응답 gzip 압축과 ETag/304 캐시 검증
GZIP_MIN_BYTES = 1024
GZIP_MIME_EXACT = {
    "application/json", "application/javascript", "application/x-javascript",
    "image/svg+xml", "application/manifest+json", "application/xml", "text/xml",
}


def is_compressible_mime(content_type: str) -> bool:
    """gzip 으로 줄일 수 있는 글자 기반 MIME 인가(PNG·JPEG·ZIP·SSE 등은 제외)."""
    mt = str(content_type or "").split(";")[0].strip().lower()
    if not mt:
        return False
    if mt.startswith("text/"):
        return True
    if mt in GZIP_MIME_EXACT:
        return True
    return mt.endswith("+json") or mt.endswith("+xml")


def accepts_gzip(header_value: str) -> bool:
    """Accept-Encoding 헤더에 gzip(또는 *)이 q=0 이 아니게 들어 있는지."""
    for part in str(header_value or "").split(","):
        bits = [b.strip() for b in part.split(";") if b.strip()]
        if not bits or bits[0].lower() not in ("gzip", "*"):
            continue
        zero = False
        for b in bits[1:]:
            if b.replace(" ", "").lower().startswith("q="):
                try:
                    zero = float(b.split("=", 1)[1]) <= 0
                except ValueError:
                    zero = False
        if not zero:
            return True
    return False


def etag_matches(header_value: str, etag: str) -> bool:
    """If-None-Match 헤더가 ETag 와 일치하는지(약한 비교 W/ 지원, 목록·* 허용)."""
    if not header_value:
        return False
    want = etag[2:] if etag.startswith("W/") else etag
    for token in str(header_value).split(","):
        t = token.strip()
        if t == "*":
            return True
        if t.startswith("W/"):
            t = t[2:]
        if t == want:
            return True
    return False


def log(*args) -> None:
    print(*args, flush=True)


# ---------------------------------------------------------------- 실행 환경
STARTUP_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE = "NewsDesk"


def is_local_ip(ip: str) -> bool:
    """이 PC에서 접속한 요청인가(서버 종료·시작프로그램 같은 PC 설정용)."""
    ip = str(ip or "").strip()
    return ip in ("127.0.0.1", "::1", "localhost") or ip.startswith("127.") or ip.startswith("::ffff:127.")


def startup_command() -> str:
    """Windows 시작프로그램에 넣을 명령 — 콘솔 없는 pythonw 로 실행기를 띄운다."""
    exe = sys.executable or ""
    if os.name == "nt" and exe.lower().endswith("python.exe"):
        cand = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(cand):
            exe = cand
    launcher = os.path.join(BASE_DIR, "launcher.py")
    return f'"{exe}" "{launcher}"'


def startup_state() -> dict:
    if os.name != "nt":
        return {"supported": False, "enabled": False, "command": ""}
    import winreg
    value = ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, STARTUP_VALUE)
    except OSError:
        value = ""
    return {"supported": True, "enabled": bool(value), "command": value or startup_command()}


def set_startup(enabled: bool) -> dict:
    if os.name != "nt":
        raise ApiError(400, "unsupported", "Windows에서만 사용할 수 있습니다.")
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, STARTUP_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, STARTUP_VALUE, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, STARTUP_VALUE)
            except OSError:
                pass
    return startup_state()


# ---------------------------------------------------------------- 실시간 이벤트(SSE)
class EventHub:
    """큐시트·CG·알림 변경을 열려 있는 프롬프터·태블릿 뷰어·화면으로 즉시 내보낸다(1초 내외)."""

    def __init__(self, keep: int = 80):
        self._lock = threading.Lock()
        self._subs: list[queue.Queue] = []
        self._seq = 0
        self._recent: list[dict] = []
        self._keep = keep

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=128)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            try:
                self._subs.remove(q)
            except ValueError:
                pass

    def publish(self, event: dict | None) -> dict:
        with self._lock:
            self._seq += 1
            payload = dict(event or {})
            payload.setdefault("id", self._seq)
            payload.setdefault("at", datetime.now(KST).isoformat(timespec="seconds"))
            subs = list(self._subs)
            self._recent.append(payload)
            if len(self._recent) > self._keep:
                self._recent = self._recent[-self._keep:]
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except Exception:
                    pass
        return payload

    def recent(self, limit: int = 20) -> list[dict]:
        with self._lock:
            return list(self._recent[-limit:])

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)


# ---------------------------------------------------------------- 애플리케이션
class App:
    def __init__(self, data_dir: str, docs_dir: str, host: str, port: int, demo: bool = False):
        self.data_dir = os.path.abspath(data_dir)
        self.docs_dir = os.path.abspath(docs_dir)
        self.host = host
        self.port = port
        self.started_at = datetime.now(KST).isoformat(timespec="seconds")
        self.store = store_mod.Store(self.data_dir)
        self.events = EventHub()
        self.store.on_event = self._on_store_event
        # v2.1.3 — 처음 시작(빈 DB) 때 예시 기사 50건(오늘 큐시트 10건·CG 7건 포함)을 자동으로 1회 채운다.
        # 빈 DB 가 필요한 기능 회귀 테스트는 NEWSDESK_NO_SAMPLE_SEED=1 로 끈다.
        if os.environ.get("NEWSDESK_NO_SAMPLE_SEED", "").strip().lower() not in ("1", "true", "yes"):
            try:
                seeded = self.store.auto_seed_samples_once()
                if seeded:
                    log(f"[sample] 예시 기사 {seeded}건을 빈 DB에 처음으로 채웠습니다.")
            except Exception as exc:  # pragma: no cover
                log(f"[sample] 예시 기사 자동 채우기 실패: {exc!r}")
        self.ubc = ubc_adapter.UbcAdapter(self.store)
        # v2.2 — AI 문단·의미 검색: SQLite FTS5 인덱스 + Ollama 임베딩 캐시(local_cache.sqlite3)
        self.ai_search = ai_search_mod.AISearch(self.store)
        self.local_cache = local_cache_mod.LocalCache(self.store, ai_search=self.ai_search)
        self.throttle = auth.LoginThrottle()
        self.demo = demo
        root_name = self.store.settings.get("drive", {}).get("folder_name") or "NewsDesk_Shared"
        self.drive = drive_mod.GoogleDrive(os.path.join(self.data_dir, "drive_token.json"), BASE_DIR, root_name)
        self.sync = drive_mod.DriveSync(self.store, self.drive, self.store.sync_path, logger=log)
        self.supabase = supabase_mod.SupabaseClient.from_settings(self.store.settings)
        self.sb_sync = supabase_mod.SupabaseSync(self.store, self.supabase, logger=log)
        self.store.on_change = self._on_store_change
        self._push_timer: threading.Timer | None = None
        self._sb_timer: threading.Timer | None = None
        self._cache_timer: threading.Timer | None = None
        self._oauth_states: dict[str, float] = {}
        self._sync_guard = threading.Lock()
        self._update_cache: dict | None = None
        self._update_checked_at = 0.0
        # v2.1.8 — E-VCR(Play-Recoder) 클립 목록 프록시 캐시
        self._evcr_cache: dict = {"url": "", "clips": [], "fetched_at": 0.0, "at": "", "error": ""}
        self._evcr_lock = threading.Lock()
        # v2.2.4 — 유튜브 채널 RSS 피드 캐시(채널 ID별 · 5분) · 동시 요청 잠금
        self._yt_feed_cache: dict = {"channel_id": "", "videos": [], "fetched_at": 0.0, "at": ""}
        self._yt_lock = threading.Lock()
        self.httpd = None                     # 실행기(launcher)·main 이 연결한다
        self.open_window = None               # 실행기가 연결한다(전용 창 다시 열기)
        self.shutdown_requested = threading.Event()
        if demo:
            self.store.settings["demo_mode"] = True
        try:
            self.local_cache.sync()
        except Exception as exc:  # pragma: no cover
            log(f"[cache] 첫 캐시 실패: {exc!r}")
        self._start_auto_sync()
        self._start_supabase_loop()
        self._start_cache_loop()
        self._start_snapshot_loop()
        self._start_hook_push_loop()

    # ------------------------------------------------------------ 종료·시작프로그램
    def attach_server(self, httpd) -> None:
        """HTTP 서버를 연결한다(설정의 [서버 완전 종료] 처리에 쓴다)."""
        self.httpd = httpd

    def open_main_window(self) -> dict:
        """실행기(launcher)로 띄운 경우에만: 뉴스 데스크 전용 창을 다시 연다.

        서버만 따로(`server.py`) 띄웠을 때는 열 수 있는 창이 없다 → 안내만 한다.
        """
        opener = self.open_window
        if not callable(opener):
            raise ApiError(400, "no_launcher",
                           "실행기([뉴스 데스크] 아이콘·run_newsdesk.bat)로 시작했을 때만 창을 열 수 있습니다.")
        try:
            opened = bool(opener())
        except Exception as exc:  # pragma: no cover - 브라우저 실행 실패
            raise ApiError(500, "open_failed", f"창을 열지 못했습니다: {exc}")
        if not opened:
            raise ApiError(500, "open_failed", "창을 열지 못했습니다. 바탕화면의 [뉴스 데스크] 아이콘을 눌러 보세요.")
        return {"ok": True, "message": "뉴스 데스크 창을 열었습니다."}

    def request_shutdown(self, delay: float = 0.4) -> None:
        """서버 정상 종료 — 설정의 [서버 완전 종료] 버튼에서만 부른다.

        [서버 완전 종료] 응답이 브라우저에 먼저 도착하도록 잠깐 기다렸다가 멈춘다.
        """
        self.shutdown_requested.set()
        httpd = self.httpd
        if httpd is None:
            return

        def _stop():
            time.sleep(delay)
            httpd.shutdown()

        threading.Thread(target=_stop, daemon=True, name="newsdesk-shutdown").start()

    # ------------------------------------------------------------ v2.2.4 유튜브 채널 RSS
    def youtube_feed(self, channel_id: str | None = None, refresh: bool = False) -> dict:
        """유튜브 채널 RSS 최근 영상 — 실패해도 예외 대신 친절한 JSON(ok:false)으로 답한다.

        요청 주소는 youtube_replay.feed_url 이 검증된 채널 ID로 만든 유튜브 공식 피드 하나뿐이다.
        """
        raw_cid = channel_id if channel_id not in (None, "") else (self.store.settings.get("youtube_channel_id") or "")
        try:
            cid = youtube_replay.normalize_channel_id(raw_cid)
        except youtube_replay.YouTubeURLError as exc:
            raise ApiError(422, "invalid_channel_id", str(exc)) from exc
        if not cid:
            return {"ok": False, "channel_id": "", "videos": [], "count": 0, "cached": False,
                    "message": "설정 → 유튜브 다시보기에 채널 ID(UC…)를 먼저 저장해 주세요."}
        now = time.time()
        with self._yt_lock:
            cache = dict(self._yt_feed_cache)
        if (not refresh and cache.get("channel_id") == cid and cache.get("videos")
                and now - float(cache.get("fetched_at") or 0) < 300):
            return {"ok": True, "channel_id": cid, "videos": cache["videos"], "count": len(cache["videos"]),
                    "cached": True, "fetched_at": cache.get("at") or "",
                    "message": "최근 유튜브 영상 " + str(len(cache["videos"])) + "개를 불러왔습니다."}
        try:
            videos = youtube_replay.fetch_feed(cid, timeout=youtube_replay.FEED_TIMEOUT_SEC)
        except youtube_replay.YouTubeURLError as exc:
            raise ApiError(422, "invalid_channel_id", str(exc)) from exc
        except youtube_replay.FeedError as exc:
            return {"ok": False, "channel_id": cid, "videos": [], "count": 0, "cached": False,
                    "message": str(exc)}
        at = datetime.now(KST).isoformat(timespec="seconds")
        with self._yt_lock:
            self._yt_feed_cache = {"channel_id": cid, "videos": videos, "fetched_at": time.time(), "at": at}
        return {"ok": True, "channel_id": cid, "videos": videos, "count": len(videos),
                "cached": False, "fetched_at": at,
                "message": "최근 유튜브 영상 " + str(len(videos)) + "개를 불러왔습니다."}

    # ------------------------------------------------------------ 동기화 예약
    def sync_mode(self) -> str:
        """설정에서 고른 동기화 방식(비어 있으면 연결 상태로 자동 판단)."""
        mode = (self.store.settings.get("sync_mode") or "").strip()
        if mode in ("drive", "supabase", "local"):
            return mode
        return "drive" if self.drive.connected else "local"

    def _on_store_event(self, ev: dict) -> None:
        """Store 가 큐시트 변경 등 상세 이벤트를 내보내면 열려 있는 모든 화면으로 전파한다."""
        try:
            self.events.publish(ev)
        except Exception:
            pass

    def _on_store_change(self, key: str) -> None:
        """파일이 바뀌면 잠시 뒤 클라우드로 올리고, 로컬 SQLite 캐시도 따라 맞춘다."""
        # v2.2 — 큐시트 외 변경(CG 의뢰·알림·기사)도 실시간으로 알린다(큐시트 상세 이벤트는 store 가 직접 보냄)
        try:
            if key.startswith("cg_requests/"):
                self.events.publish({"type": "cg_change", "key": key})
            elif key == "notifications.json":
                self.events.publish({"type": "notify_change", "key": key})
            elif key.startswith("notices/"):
                self.events.publish({"type": "notice_change", "key": key})
            elif key.startswith("articles/"):
                self.events.publish({"type": "article_change", "key": key})
        except Exception:
            pass
        if getattr(self, "local_cache", None) is not None:
            if self._cache_timer:
                self._cache_timer.cancel()
            self._cache_timer = threading.Timer(1.2, self._sync_cache_safe)
            self._cache_timer.daemon = True
            self._cache_timer.start()
        mode = self.sync_mode()
        if mode == "supabase" and self.supabase.configured:
            if self._sb_timer:
                self._sb_timer.cancel()
            self._sb_timer = threading.Timer(2.0, self.supabase_sync_now, kwargs={"reason": "change:" + key})
            self._sb_timer.daemon = True
            self._sb_timer.start()
            return
        if mode != "drive" or not self.drive.connected:
            return
        if self._push_timer:
            self._push_timer.cancel()
        self._push_timer = threading.Timer(3.0, self.sync_now, kwargs={"reason": "change:" + key})
        self._push_timer.daemon = True
        self._push_timer.start()

    def _start_auto_sync(self) -> None:
        minutes = int(self.store.settings.get("drive", {}).get("auto_sync_min") or 0)
        if not minutes:
            return

        def loop():
            while True:
                time.sleep(minutes * 60)
                if self.drive.connected:
                    self.sync_now(reason="auto")

        threading.Thread(target=loop, daemon=True).start()

    def sync_now(self, reason: str = "manual") -> dict:
        if not self.drive.connected:
            return {"ok": False, "errors": ["구글 드라이브에 연결되어 있지 않습니다. (오프라인 데모 모드)"]}
        if not self._sync_guard.acquire(blocking=False):
            return {"ok": False, "errors": ["동기화가 이미 진행 중입니다."]}
        try:
            result = self.sync.sync()
            result["reason"] = reason
            return result
        finally:
            self._sync_guard.release()

    # ------------------------------------------------------------ Supabase
    # ------------------------------------------------------------ 로컬 캐시·스냅샷 루프
    def _sync_cache_safe(self) -> None:
        try:
            self.local_cache.sync()
        except Exception as exc:  # pragma: no cover
            log(f"[cache] 동기화 실패: {exc!r}")

    def _start_cache_loop(self) -> None:
        """전산실 중계서버 로컬 SQLite 캐시 — 12초 주기(5~300초 설정)."""
        def loop():
            while True:
                time.sleep(self.local_cache.interval_sec)
                if self.local_cache.enabled:
                    self._sync_cache_safe()
        threading.Thread(target=loop, daemon=True, name="newsdesk-cache").start()

    def _start_snapshot_loop(self) -> None:
        """방송 시작 10분 전 비상 스냅샷 자동 점검(20초마다)."""
        def loop():
            while True:
                time.sleep(20)
                try:
                    self.store.check_auto_snapshots(docs_dir=self.docs_dir)
                except Exception as exc:  # pragma: no cover
                    log(f"[snapshot] 자동 스냅샷 점검 실패: {exc!r}")
        threading.Thread(target=loop, daemon=True, name="newsdesk-snapshot").start()

    def _start_hook_push_loop(self) -> None:
        """LiveCG Studio 훅 URL 이 설정·활성화된 경우에만 5초마다 변경분을 가볍게 알린다."""
        def loop():
            while True:
                time.sleep(5)
                hooks = self.store.settings.get("hooks") or {}
                if not (hooks.get("livecg_enabled") and hooks.get("livecg_url")):
                    continue
                try:
                    self.push_livecg()
                except Exception as exc:  # pragma: no cover
                    log(f"[hooks] LiveCG 푸시 실패: {exc!r}")
        threading.Thread(target=loop, daemon=True, name="newsdesk-hooks").start()

    def evcr_clips(self, refresh: bool = False) -> dict:
        """설정된 E-VCR 서버의 GET /api/clips 를 조회해 돌려준다 — 미설정·오프라인도 JSON 상태로 답한다."""
        evcr = self.store.settings.get("evcr") or {}
        url = evcr_bridge.normalize_server_url(evcr.get("server_url"))
        base = {"server_url": url, "clips": [], "count": 0, "cached": False, "fetched_at": ""}
        if not url:
            return {**base, "ok": False, "status": "unconfigured",
                    "message": "E-VCR 서버 주소가 설정되지 않았습니다. 설정 탭에서 주소를 입력하세요."}
        try:
            timeout = max(1.0, min(15.0, float(evcr.get("timeout_sec") or 3)))
        except (TypeError, ValueError):
            timeout = 3.0
        try:
            cache_sec = max(5, min(300, int(evcr.get("cache_sec") or 30)))
        except (TypeError, ValueError):
            cache_sec = 30
        with self._evcr_lock:
            cache = self._evcr_cache or {}
            same = cache.get("url") == url
            fresh = same and (time.time() - float(cache.get("fetched_at") or 0)) < cache_sec
            if same and fresh and not refresh:
                clips = list(cache.get("clips") or [])
                return {**base, "ok": True, "status": "connected", "clips": clips, "count": len(clips),
                        "cached": True, "fetched_at": cache.get("at") or "",
                        "message": f"연결됨 · 클립 {len(clips)}개"}
            try:
                clips = evcr_bridge.fetch_clips(url, timeout=timeout)
            except evcr_bridge.EvcrBridgeError as exc:
                old = list(cache.get("clips") or []) if same else []
                at = (cache.get("at") or "") if same else ""
                message = str(exc)
                if old:
                    message += f" · 마지막으로 불러온 클립 {len(old)}개를 보여 줍니다."
                return {**base, "ok": False, "status": "offline", "clips": old, "count": len(old),
                        "cached": bool(old), "fetched_at": at, "message": message}
            at = datetime.now(KST).isoformat(timespec="seconds")
            self._evcr_cache = {"url": url, "clips": clips, "fetched_at": time.time(), "at": at, "error": ""}
            return {**base, "ok": True, "status": "connected", "clips": clips, "count": len(clips),
                    "cached": False, "fetched_at": at,
                    "message": f"연결됨 · 클립 {len(clips)}개"}

    def push_livecg(self, date: str | None = None, news_id: str | None = None) -> dict:
        """설정의 LiveCG Studio URL 로 현재 큐시트 자막 JSON 을 POST 한다(기본 비활성)."""
        hooks = self.store.settings.get("hooks") or {}
        url = str(hooks.get("livecg_url") or "").strip()
        if not (hooks.get("livecg_enabled") and url):
            raise ApiError(400, "hook_disabled", "LiveCG Studio 연동이 꺼져 있거나 URL 이 없습니다.")
        if not re.match(r"^https?://", url):
            raise ApiError(422, "bad_hook_url", "LiveCG Studio 주소는 http(s):// 로 시작해야 합니다.")
        date = date or datetime.now(KST).strftime("%Y-%m-%d")
        payload = self.store.hooks_livecg(date, news_id)
        import urllib.request
        req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=6) as r:
                ok = 200 <= getattr(r, "status", 200) < 300
        except Exception as exc:
            raise ApiError(502, "hook_failed", f"LiveCG Studio 로 보내지 못했습니다: {exc}")
        return {"ok": bool(ok), "sent": len(payload.get("items") or []), "url": url,
                "date": date, "news_id": payload.get("news_id", "")}

    def _start_supabase_loop(self) -> None:
        def loop():
            while True:
                try:
                    sec = int((self.store.settings.get("supabase") or {}).get("auto_sync_sec") or 12)
                except (TypeError, ValueError):
                    sec = 12
                time.sleep(max(5, min(300, sec)))
                if self.sync_mode() == "supabase" and self.supabase.configured:
                    try:
                        self.supabase_sync_now(reason="auto")
                    except Exception as exc:  # pragma: no cover - 네트워크 오류
                        log(f"[supabase] 자동 동기화 실패: {exc!r}")

        threading.Thread(target=loop, daemon=True).start()

    def supabase_sync_now(self, reason: str = "manual") -> dict:
        result = self.sb_sync.sync()
        result["reason"] = reason
        return result

    def apply_supabase_config(self, url: str, anon_key: str, auto_sync_sec=None) -> dict:
        """설정을 저장하고 새 클라이언트로 연결을 확인한다."""
        old = dict(self.store.settings.get("supabase") or {})
        patch = {"supabase": {"url": url, "anon_key": anon_key}}
        if auto_sync_sec is not None:
            patch["supabase"]["auto_sync_sec"] = auto_sync_sec
        self.store.update_settings(patch, {"id": "admin", "name": "데스크", "role": "admin"})
        self.supabase = supabase_mod.SupabaseClient.from_settings(self.store.settings)
        self.sb_sync = supabase_mod.SupabaseSync(self.store, self.supabase, logger=log)
        if (old.get("url") or "") != self.supabase.url or (old.get("anon_key") or "") != self.supabase.key:
            self.sb_sync.reset_tracking()
        check = self.supabase.ping()
        if check.get("ok"):
            try:
                self.supabase_sync_now(reason="config")
            except Exception as exc:  # pragma: no cover
                log(f"[supabase] 첫 동기화 실패: {exc!r}")
        return check

    # ------------------------------------------------------------ 상태
    def status(self) -> dict:
        mode = self.sync_mode()
        if self.demo:
            mode = "demo"
        elif mode == "supabase" and not self.supabase.configured:
            mode = "local"
        elif mode == "drive" and not self.drive.connected:
            mode = "local"
        sb = self.supabase.status()
        sb_status = self.sb_sync.status()
        return {
            "app": APP_NAME,
            "version": VERSION,
            "time": datetime.now(KST).isoformat(timespec="seconds"),
            "mode": mode,
            "sync_mode": self.sync_mode(),
            "first_run": not self.store.admin_configured,
            "server": {
                "host": self.host,
                "port": self.port,
                "started_at": self.started_at,
                "lan": laninfo.access_urls(self.port),
                "platform": platform.system(),
                "python": platform.python_version(),
            },
            "settings": self.store.settings_public(),
            "drive": self.drive.status(),
            "sync": self.sync.status(),
            "supabase": {"configured": self.supabase.configured,
                         "last_sync": sb_status.get("last_sync"),
                         "last_result": sb_status.get("last_result"),
                         "auto_sync_sec": int((self.store.settings.get("supabase") or {}).get("auto_sync_sec") or 12)},
            "stats": self.store.db_stats(),
            "cache": self.local_cache.status(),
            "ubc": {"mode": self.ubc._cfg()["mode"], "connected": True},
            "update": ({"latest": self._update_cache.get("latest"),
                        "update_available": self._update_cache.get("update_available")}
                       if self._update_cache else None),
        }

    def issue_token(self, actor: dict) -> str:
        return auth.make_token(self.store.server_key,
                               {"sub": actor["id"], "name": actor["name"], "role": actor["role"]})

    # ------------------------------------------------------------ 업데이트
    def check_update(self, force: bool = False) -> dict:
        if not force and self._update_cache and time.time() - self._update_checked_at < 600:
            return self._update_cache
        result = updater.check(VERSION)
        self._update_cache = result
        self._update_checked_at = time.time()
        return result


# ---------------------------------------------------------------- 라우팅
ROUTES: list[tuple[str, re.Pattern, str]] = []


def route(method: str, pattern: str):
    def wrap(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn.__name__))
        return fn
    return wrap


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def need_auth(ctx: dict) -> dict:
    if not ctx.get("actor"):
        raise ApiError(401, "unauthorized", "로그인이 필요합니다.")
    return ctx["actor"]


def need_admin(ctx: dict) -> dict:
    actor = need_auth(ctx)
    if actor.get("role") != "admin":
        raise ApiError(403, "forbidden", "데스크(관리자) 권한이 필요합니다.")
    return actor


def need_perm(ctx: dict, perm: str, message: str = "이 작업을 할 권한이 없습니다.") -> dict:
    actor = need_auth(ctx)
    if not store_mod.has_perm(actor, perm):
        raise ApiError(403, "forbidden", message)
    return actor


def need_desk(ctx: dict, perm: str = "cue.edit",
              message: str = "데스크(관리자) 권한이 필요합니다.") -> dict:
    """큐시트 편집 권한 — 기본은 데스크·관리자지만, 관리자가 준 개별 권한(cue.edit)도 따른다."""
    return need_perm(ctx, perm, message)


def need_export(ctx: dict) -> dict:
    actor = need_auth(ctx)
    if not (store_mod.has_perm(actor, "export") or store_mod.has_perm(actor, "ubc")
            or store_mod.has_perm(actor, "ubc.export")):
        raise ApiError(403, "forbidden", "송출 내보내기 권한이 없습니다.")
    return actor


class Handler(BaseHTTPRequestHandler):
    server_version = f"NewsDesk/{VERSION}"
    protocol_version = "HTTP/1.1"
    app: App  # 서버 생성 시 주입

    # ------------------------------------------------------------ 공통
    _TOKEN_QS_RX = re.compile(r"([?&]token=)[^&\s\"]+")

    def log_message(self, fmt, *args):
        if os.environ.get("NEWSDESK_QUIET"):
            return
        msg = fmt % args
        # v2.2.3 — SSE 토큰(?token=…)이 서버 로그에 그대로 남지 않게 가린다
        msg = self._TOKEN_QS_RX.sub(r"\1[REDACTED]", msg)
        log(f"{self.address_string()} - {msg}")

    # ------------------------------------------------------------ 로컬 제어 API 방어
    @staticmethod
    def _origin_matches_host(origin: str, host_header: str) -> bool:
        """Origin 헤더가 요청 Host(호스트+포트)와 같은 출처인지 확인한다."""
        try:
            o = urllib.parse.urlsplit(origin)
            h = urllib.parse.urlsplit("http://" + host_header)
        except ValueError:
            return False
        if o.scheme not in ("http", "https") or not o.hostname or not h.hostname:
            return False
        if o.hostname.lower() != h.hostname.lower():
            return False
        o_port = o.port if o.port is not None else (443 if o.scheme == "https" else 80)
        h_port = h.port if h.port is not None else 80
        return o_port == h_port

    def _guard_local_control(self, ctx: dict, local_message: str) -> None:
        """로컬 전용 제어 API CSRF 방어(v2.2.3).

        브라우저의 교차 사이트 요청(simple request·form·no-cors fetch)을 막는다.
          · 이 PC(127.0.0.1) 에서 온 요청만
          · Content-Type: application/json 만 허용(아니면 415) — 교차 사이트 simple request 는 preflight 없이 이 형식을 못 보낸다
          · Sec-Fetch-Site: cross-site → 403, Origin 이 있으면 Host 와 같은 출처여야 한다
          · 관리자 토큰 · 로컬 실행기 헤더 · 같은 출처(same-origin) 요청 중 하나여야 통과
        """
        ip = str(ctx.get("ip") or "")
        if not is_local_ip(ip):
            raise ApiError(403, "local_only", local_message)
        headers = ctx.get("headers") if ctx.get("headers") is not None else self.headers
        ctype = str(headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise ApiError(415, "unsupported_media_type", "Content-Type: application/json 으로 보내 주세요.")
        site = str(headers.get("Sec-Fetch-Site") or "").strip().lower()
        if site == "cross-site":
            raise ApiError(403, "cross_site", "다른 사이트에서 보낸 요청은 허용하지 않습니다.")
        origin = str(headers.get("Origin") or "").strip()
        host_header = str(headers.get("Host") or "").strip()
        if origin:
            if not self._origin_matches_host(origin, host_header):
                raise ApiError(403, "forbidden_origin", "허용되지 않는 출처의 요청입니다.")
            if site and site not in ("same-origin", "none"):
                raise ApiError(403, "cross_site", "다른 사이트에서 보낸 요청은 허용하지 않습니다.")
        # 1) 관리자 토큰이 있는 요청 — 토큰이 있는데 관리자가 아니면 허용하지 않는다
        if str(headers.get("Authorization") or "").strip() or (ctx.get("query") or {}).get("token"):
            actor = ctx.get("actor")
            if not actor:
                raise ApiError(401, "unauthorized", "로그인이 필요합니다.")
            if actor.get("role") != "admin":
                raise ApiError(403, "forbidden", "데스크(관리자) 권한이 필요합니다.")
            return
        # 2) 로컬 데스크톱 실행기(launcher.py) 헤더
        if secrets.compare_digest(str(headers.get(LAUNCHER_HEADER) or ""), LAUNCHER_HEADER_VALUE):
            return
        # 3) 같은 출처(same-origin) 브라우저 요청
        if site == "same-origin":
            return
        raise ApiError(403, "forbidden", "허용되지 않은 요청입니다. 데스크 화면에서 다시 시도해 주세요.")

    def _json(self, status: int, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        # v2.2.0 — 큰 JSON 응답도 gzip(SSE /api/events 는 _json 을 거치지 않아 압축·버퍼링하지 않는다)
        if accepts_gzip(self.headers.get("Accept-Encoding", "")) and len(body) >= GZIP_MIN_BYTES:
            body = gzip.compress(body, compresslevel=6)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Vary", "Accept-Encoding")
        else:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Vary", "Accept-Encoding")
        self.end_headers()
        self.wfile.write(body)

    def _binary(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        headers = {"Content-Type": content_type, "Vary": "Accept-Encoding"}
        if (accepts_gzip(self.headers.get("Accept-Encoding", "")) and is_compressible_mime(content_type)
                and len(body) >= GZIP_MIN_BYTES):
            body = gzip.compress(body, compresslevel=6)
            headers["Content-Encoding"] = "gzip"
        headers["Content-Length"] = str(len(body))
        headers.update(extra or {})
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self, max_bytes: int = 16 * 1024 * 1024) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > max_bytes:
            raise ApiError(413, "too_large", "요청이 너무 큽니다.")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError(400, "bad_json", "JSON 형식이 올바르지 않습니다.")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "JSON 객체를 보내 주세요.")
        return data

    def _actor(self) -> dict | None:
        header = self.headers.get("Authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if not token:
            token = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("token", [""])[0]
        if not token:
            return None
        payload = auth.verify_token(self.app.store.server_key, token)
        if not payload:
            return None
        if payload.get("sub") == "admin":
            return {"id": "admin", "name": payload.get("name") or "데스크", "role": "admin"}
        user = self.app.store.get_user(payload.get("sub", ""))
        if not user or not user.get("active", True):
            return None
        # 역할은 토큰이 아니라 명단의 현재 값을 쓴다(관리자 지정·해제가 바로 반영)
        role = user.get("role") or "reporter"
        eff = sorted(store_mod.effective_perms({"role": role, "perms": user.get("perms")}) - {"*"})
        return {"id": user["id"], "name": user.get("name") or payload.get("name"), "role": role,
                "perms": eff}

    def _dispatch(self, method: str) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        # v2.2 — SSE 실시간 이벤트 스트림(프롬프터·태블릿 뷰어·CG 의뢰 보드 즉시 갱신)
        if method == "GET" and path == "/api/events":
            return self._events_stream()
        if method == "GET" and not path.startswith("/api/") and not path.startswith("/oauth2callback"):
            return self._serve_static(path)
        if method == "GET" and path == "/oauth2callback":
            return self._oauth_callback(parsed)
        for m, rx, fname in ROUTES:
            if m != method:
                continue
            match = rx.match(path)
            if not match:
                continue
            ctx = {
                "app": self.app,
                "params": match.groupdict(),
                "query": {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()},
                "actor": None if path == "/api/auth/login" else self._actor(),
                "ip": self.client_address[0],
                "headers": self.headers,
            }
            try:
                # v2.2.3 — 로컬 제어 API 는 본문을 읽기 전에 Content-Type·출처를 먼저 검사한다(교차 사이트 요청은 415/403)
                if method == "POST" and path in LOCAL_CONTROL_MESSAGES:
                    try:
                        self._guard_local_control(ctx, LOCAL_CONTROL_MESSAGES[path])
                    except ApiError:
                        self.close_connection = True   # 안 읽은 요청 본문이 남지 않게 연결을 닫는다
                        raise
                if method in ("POST", "PUT", "PATCH", "DELETE"):
                    # 사진 첨부 업로드(Base64)는 한 장 15MB → 본문 24MB 까지 허용
                    limit = 24 * 1024 * 1024 if path == "/api/attachments" else 16 * 1024 * 1024
                    ctx["body"] = self._read_body(limit)
                else:
                    ctx["body"] = {}
                result = getattr(self, fname)(ctx)
                if result is None:
                    return
                status, payload = result if isinstance(result, tuple) else (200, result)
                return self._json(status, payload)
            except ApiError as exc:
                return self._json(exc.status, {"error": exc.code, "message": exc.message})
            except store_mod.StoreError as exc:
                return self._json(exc.status, {"error": exc.code, "message": exc.message})
            except drive_mod.DriveError as exc:
                return self._json(502, {"error": "drive_error", "message": str(exc)})
            except updater.Error as exc:
                return self._json(400, {"error": "update_error", "message": str(exc)})
            except BrokenPipeError:
                return
            except Exception as exc:  # pragma: no cover - 예상 못한 오류
                log(f"[error] {method} {path}: {exc!r}")
                return self._json(500, {"error": "server_error", "message": f"서버 오류: {exc}"})
        return self._json(404, {"error": "not_found", "message": f"없는 주소입니다: {path}"})

    def do_GET(self):    # noqa: N802
        self._dispatch("GET")

    def do_POST(self):   # noqa: N802
        self._dispatch("POST")

    def do_PUT(self):    # noqa: N802
        self._dispatch("PUT")

    def do_PATCH(self):  # noqa: N802
        self._dispatch("PATCH")

    def do_DELETE(self):  # noqa: N802
        self._dispatch("DELETE")

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self.send_header("Allow", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.end_headers()

    # ------------------------------------------------------------ 정적 파일
    CONTENT_TYPES = {
        ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
        ".webmanifest": "application/manifest+json", ".txt": "text/plain; charset=utf-8",
    }

    def _events_stream(self) -> None:
        """text/event-stream — 로그인한 화면에 큐시트·속보·CG 변경을 즉시 푸시한다."""
        actor = self._actor()
        if not actor:
            return self._json(401, {"error": "unauthorized", "message": "로그인이 필요합니다."})
        allowed = any(store_mod.has_perm(actor, p)
                      for p in ("cues.view", "prompter.open", "viewer.open", "cg.view"))
        if not allowed:
            return self._json(403, {"error": "forbidden", "message": "실시간 이벤트를 받을 권한이 없습니다."})
        hub: EventHub = self.app.events
        q = hub.subscribe()
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            hello = {"type": "hello", "app": APP_NAME, "version": VERSION,
                     "at": datetime.now(KST).isoformat(timespec="seconds")}
            self.wfile.write(("retry: 1500\ndata: " + json.dumps(hello, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()
            while not self.app.shutdown_requested.is_set():
                try:
                    ev = q.get(timeout=12)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                line = "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
            pass
        finally:
            hub.unsubscribe(q)
        return None

    def _serve_static(self, path: str) -> None:
        if path in ("/", ""):
            path = "/index.html"
        # v2.0 — 태블릿 생방송 큐시트 뷰어(/viewer)
        if path in ("/viewer", "/viewer/"):
            path = "/viewer.html"
        rel = path.lstrip("/")
        target = os.path.normpath(os.path.join(self.app.docs_dir, rel))
        # v2.2.3 — 접두사 비교 대신 실제 경로(realpath)의 공통 상위 경로로 확인(같은 접두사의 형제 폴더 차단)
        docs_root = os.path.realpath(self.app.docs_dir)
        try:
            inside = os.path.commonpath([docs_root, os.path.realpath(target)]) == docs_root
        except ValueError:
            inside = False
        if not inside:
            return self._json(403, {"error": "forbidden", "message": "허용되지 않는 경로입니다."})
        if not os.path.isfile(target):
            if "." not in os.path.basename(rel):
                target = os.path.join(self.app.docs_dir, "index.html")
            else:
                return self._json(404, {"error": "not_found", "message": "파일이 없습니다."})
        ext = os.path.splitext(target)[1].lower()
        ctype = self.CONTENT_TYPES.get(ext, "application/octet-stream")
        try:
            st = os.stat(target)
        except OSError:
            return self._json(404, {"error": "not_found", "message": "파일이 없습니다."})
        base_etag = f'"{st.st_size:x}-{st.st_mtime_ns:x}"'
        use_gzip = (accepts_gzip(self.headers.get("Accept-Encoding", ""))
                    and is_compressible_mime(ctype) and st.st_size >= GZIP_MIN_BYTES)
        etag = base_etag[:-1] + '-gz"' if use_gzip else base_etag
        inm = self.headers.get("If-None-Match", "")
        if etag_matches(inm, etag) or etag_matches(inm, base_etag):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with open(target, "rb") as f:
            body = f.read()
        if use_gzip:
            body = gzip.compress(body, compresslevel=6)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # no-cache + ETag → 브라우저가 매번 재검증(바뀌면 새로, 그대로면 304)해 항상 최신을 본다
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", etag)
        self.send_header("Vary", "Accept-Encoding")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)

    # ------------------------------------------------------------ OAuth 콜백
    def _oauth_callback(self, parsed) -> None:
        q = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        state = q.get("state", "")
        expires = self.app._oauth_states.pop(state, 0)
        if not state or expires < time.time():
            return self._redirect("/?drive=error&message=state")
        if q.get("error"):
            return self._redirect("/?drive=error&message=" + urllib.parse.quote(q["error"]))
        redirect_uri = f"http://127.0.0.1:{self.app.port}/oauth2callback"
        try:
            self.app.drive.exchange_code(q.get("code", ""), redirect_uri)
        except Exception as exc:
            log(f"[drive] 토큰 교환 실패: {exc}")
            return self._redirect("/?drive=error&message=" + urllib.parse.quote(str(exc)[:200]))
        try:
            self.app.sync_now(reason="connect")
        except Exception:
            pass
        return self._redirect("/?drive=connected")

    def _redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ------------------------------------------------------------ 기본
    @route("GET", r"/api/health")
    def api_health(self, ctx):
        return {"ok": True, "app": APP_NAME, "version": VERSION,
                "time": datetime.now(KST).isoformat(timespec="seconds")}

    @route("GET", r"/api/status")
    def api_status(self, ctx):
        payload = ctx["app"].status()
        payload["me"] = ctx.get("actor")
        # 이 PC(서버가 도는 컴퓨터)에서 연 화면인가 — [서버 완전 종료]·[전용 창] 노출 판단
        payload["local_client"] = bool(is_local_ip(ctx.get("ip")))
        payload["can_open_window"] = callable(getattr(ctx["app"], "open_window", None))
        return payload

    @route("POST", r"/api/shutdown")
    def api_shutdown(self, ctx):
        """이 PC에서만: 서버를 정상 종료한다(설정 → [서버 완전 종료]).

        창을 닫는 것(X)만으로는 여기에 오지 않으므로, 실수로 서버가 꺼지지 않는다.
        v2.2.3 — CSRF 방어: JSON Content-Type + (관리자 토큰 · 실행기 헤더 · 같은 출처) 확인.
        """
        self._guard_local_control(ctx, "서버 종료는 이 PC(127.0.0.1)에서만 할 수 있습니다.")
        ctx["app"].request_shutdown()
        return {"ok": True, "message": "서버를 종료합니다."}

    @route("POST", r"/api/open-window")
    def api_open_window(self, ctx):
        """이 PC에서만: 뉴스 데스크 전용 창을 다시 연다(실행기로 시작했을 때)."""
        self._guard_local_control(ctx, "창 열기는 이 PC(127.0.0.1)에서만 할 수 있습니다.")
        return ctx["app"].open_main_window()

    @route("GET", r"/api/startup")
    def api_startup_get(self, ctx):
        return startup_state()

    @route("POST", r"/api/startup")
    def api_startup_set(self, ctx):
        self._guard_local_control(ctx, "시작프로그램 설정은 이 PC(127.0.0.1)에서만 할 수 있습니다.")
        enabled = bool((ctx.get("body") or {}).get("enabled"))
        return set_startup(enabled)

    @route("GET", r"/api/users/public")
    def api_users_public(self, ctx):
        # v2.2.3 — 로그인 전 이름 선택에 필요한 최소 필드만(id·name·role·active) 내보낸다
        users = [{"id": u.get("id"), "name": u.get("name"),
                  "role": u.get("role", "reporter"), "active": bool(u.get("active", True))}
                 for u in ctx["app"].store.list_users()]
        return {"users": users, "admin_configured": ctx["app"].store.admin_configured}

    @route("GET", r"/api/programs")
    def api_programs(self, ctx):
        need_auth(ctx)
        return {"programs": ctx["app"].store.list_programs()}

    @route("POST", r"/api/programs")
    def api_program_create(self, ctx):
        actor = need_admin(ctx)
        body = ctx["body"]
        return 201, {"program": ctx["app"].store.create_program(
            str(body.get("name") or ""), actor, body.get("id") or None)}

    @route("PATCH", r"/api/programs/(?P<pid>" + NEWS_RX + r")")
    def api_program_update(self, ctx):
        actor = need_admin(ctx)
        return {"program": ctx["app"].store.update_program(ctx["params"]["pid"], ctx["body"], actor)}

    @route("DELETE", r"/api/programs/(?P<pid>" + NEWS_RX + r")")
    def api_program_delete(self, ctx):
        actor = need_admin(ctx)
        ctx["app"].store.delete_program(ctx["params"]["pid"], actor)
        return {"ok": True}

    # ------------------------------------------------------------ 인증
    @route("POST", r"/api/auth/login")
    def api_login(self, ctx):
        body = ctx["body"]
        app: App = ctx["app"]
        key = ctx["ip"]
        blocked = app.throttle.check(key)
        if blocked:
            raise ApiError(429, "too_many_attempts", f"로그인 시도가 많습니다. {blocked}초 후 다시 시도하세요.")
        if body.get("mode") == "admin":
            if not app.store.admin_configured:
                raise ApiError(409, "setup_required", "관리자 비밀번호가 아직 없습니다. 먼저 초기 설정을 해 주세요.")
            if not app.store.verify_admin_password(str(body.get("password") or "")):
                app.throttle.fail(key)
                raise ApiError(401, "bad_password", "관리자 비밀번호가 맞지 않습니다.")
            actor = {"id": "admin", "name": "데스크", "role": "admin"}
        else:
            try:
                actor = app.store.verify_user_pin(str(body.get("name") or ""), str(body.get("pin") or ""))
            except store_mod.Unauthorized as exc:
                app.throttle.fail(key)
                raise ApiError(401, exc.code, exc.message)
        app.throttle.reset(key)
        token = app.issue_token(actor)
        return {"token": token, "user": actor, "status": app.status()}

    @route("POST", r"/api/auth/register")
    def api_register(self, ctx):
        body = ctx["body"]
        app: App = ctx["app"]
        actor = app.store.create_user(str(body.get("name") or ""), str(body.get("pin") or ""), "reporter")
        actor["perms"] = sorted(store_mod.effective_perms(actor) - {"*"})
        return {"token": app.issue_token(actor), "user": actor}

    @route("POST", r"/api/auth/logout")
    def api_logout(self, ctx):
        return {"ok": True}

    @route("GET", r"/api/me")
    def api_me(self, ctx):
        return {"user": need_auth(ctx), "status": ctx["app"].status()}

    @route("POST", r"/api/me/pin")
    def api_me_pin(self, ctx):
        actor = need_auth(ctx)
        if actor["id"] == "admin":
            raise ApiError(400, "admin_account", "데스크는 '관리자 비밀번호 변경'을 사용하세요.")
        body = ctx["body"]
        ctx["app"].store.change_own_pin(actor["id"], str(body.get("current") or ""), str(body.get("new") or ""))
        return {"ok": True}

    @route("POST", r"/api/setup")
    def api_setup(self, ctx):
        app: App = ctx["app"]
        if app.store.admin_configured:
            raise ApiError(409, "already_setup", "관리자 비밀번호가 이미 설정되어 있습니다.")
        app.store.set_admin_password(str(ctx["body"].get("password") or ""))
        log("[setup] 관리자 비밀번호가 설정되었습니다.")
        return {"ok": True}

    @route("POST", r"/api/admin/password")
    def api_admin_password(self, ctx):
        need_admin(ctx)
        body = ctx["body"]
        ctx["app"].store.change_admin_password(str(body.get("current") or ""), str(body.get("new") or ""))
        return {"ok": True}

    # ------------------------------------------------------------ 기사
    @route("GET", r"/api/articles")
    def api_articles(self, ctx):
        actor = need_perm(ctx, "articles.view", "기사 보기 권한이 없습니다.")
        q = ctx["query"]
        return {"articles": ctx["app"].store.list_articles(
            q=q.get("q", ""), author=q.get("author", ""), date=q.get("date", ""),
            type_=q.get("type", ""), status=q.get("status", ""), actor=actor,
            date_from=q.get("date_from", ""), date_to=q.get("date_to", ""))}

    @route("GET", r"/api/articles/search/smart")
    def api_articles_search_smart(self, ctx):
        """v2.2 — AI 문단·의미 검색(Ollama 우선 + FTS5 자동 폴백). 문단 스니펫·점수·engine 반환."""
        actor = need_perm(ctx, "articles.view", "기사 보기 권한이 없습니다.")
        q = ctx["query"]
        filters = {"status": q.get("status", ""), "type": q.get("type", ""),
                   "date": q.get("date", ""), "author": q.get("author", "")}
        return ctx["app"].ai_search.search(
            q.get("q", ""), mode=q.get("mode", "auto"), limit=q.get("limit", 20),
            actor=actor, filters=filters)

    @route("GET", r"/api/ai/status")
    def api_ai_status(self, ctx):
        """Ollama 연결·모델·FTS5 인덱스·임베딩 캐시 현황 — 솔직한 상태(가짜 성공 없음)."""
        need_auth(ctx)
        return ctx["app"].ai_search.status(probe=True, use_cache=False)

    @route("POST", r"/api/articles")
    def api_article_create(self, ctx):
        actor = need_auth(ctx)
        return 201, {"article": ctx["app"].store.create_article(ctx["body"], actor)}

    @route("GET", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)")
    def api_article_get(self, ctx):
        actor = need_perm(ctx, "articles.view", "기사 보기 권한이 없습니다.")
        return {"article": ctx["app"].store.get_article_public(ctx["params"]["id"], actor)}

    @route("PUT", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)")
    def api_article_update(self, ctx):
        actor = need_auth(ctx)
        base_rev = ctx["body"].pop("base_rev", None)
        return {"article": ctx["app"].store.update_article(
            ctx["params"]["id"], ctx["body"], actor, int(base_rev) if base_rev is not None else None)}

    @route("DELETE", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)")
    def api_article_delete(self, ctx):
        actor = need_auth(ctx)
        ctx["app"].store.delete_article(ctx["params"]["id"], actor)
        return {"ok": True}

    @route("POST", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/copy")
    def api_article_copy(self, ctx):
        """아카이브에서 [복사해 새 기사] — 옛 기사 양식을 새 초안으로 가져온다."""
        actor = need_perm(ctx, "article.create", "기사를 작성할 권한이 없습니다.")
        return 201, {"article": ctx["app"].store.copy_article(ctx["params"]["id"], actor)}

    @route("GET", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/revisions")
    def api_article_revisions(self, ctx):
        actor = need_perm(ctx, "articles.view", "기사 보기 권한이 없습니다.")
        return {"revisions": ctx["app"].store.list_revisions(ctx["params"]["id"], actor)}

    @route("GET", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/revisions/(?P<rid>rev_[0-9]+)")
    def api_article_revision_get(self, ctx):
        need_auth(ctx)
        return {"revision": ctx["app"].store.get_revision(ctx["params"]["id"], ctx["params"]["rid"])}

    @route("POST", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/revisions/(?P<rid>rev_[0-9]+)/restore")
    def api_article_revision_restore(self, ctx):
        actor = need_auth(ctx)
        return {"article": ctx["app"].store.restore_revision(
            ctx["params"]["id"], ctx["params"]["rid"], actor)}

    @route("GET", r"/api/archive")
    def api_archive(self, ctx):
        actor = need_perm(ctx, "articles.view", "기사 보기 권한이 없습니다.")
        q = ctx["query"]
        return {"articles": ctx["app"].store.archive_search(
            q=q.get("q", ""), date_from=q.get("date_from", ""), date_to=q.get("date_to", ""),
            type_=q.get("type", ""), limit=int(q.get("limit") or 50), actor=actor)}

    @route("POST", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/submit")
    def api_article_submit(self, ctx):
        actor = need_auth(ctx)
        return {"article": ctx["app"].store.submit_article(ctx["params"]["id"], actor)}

    @route("POST", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/review")
    def api_article_review(self, ctx):
        actor = need_perm(ctx, "article.review", "데스크(관리자) 권한이 필요합니다.")
        body = ctx["body"]
        return {"article": ctx["app"].store.review_article(
            ctx["params"]["id"], str(body.get("decision") or ""), str(body.get("note") or ""), actor)}

    @route("POST", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/lock")
    def api_article_lock(self, ctx):
        actor = need_auth(ctx)
        lock = ctx["app"].store.lock_article(ctx["params"]["id"], actor)
        return {"lock": {**lock, "mine": True}}

    @route("POST", r"/api/articles/(?P<id>[A-Za-z0-9_\-]+)/unlock")
    def api_article_unlock(self, ctx):
        actor = need_auth(ctx)
        ctx["app"].store.unlock_article(ctx["params"]["id"], actor)
        return {"ok": True}

    # ------------------------------------------------------------ 큐시트(뉴스별)
    @route("GET", r"/api/cuesheets")
    def api_cuesheets(self, ctx):
        need_perm(ctx, "cues.view", "큐시트 보기 권한이 없습니다.")
        return {"cuesheets": ctx["app"].store.list_cuesheets(ctx["query"].get("date") or None)}

    @route("GET", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")")
    def api_cue_get(self, ctx):
        need_perm(ctx, "cues.view", "큐시트 보기 권한이 없습니다.")
        try:
            return {"cuesheet": ctx["app"].store.get_cuesheet(ctx["params"]["date"], ctx["params"]["news"], create=False)}
        except store_mod.NotFound:
            # 화면이 빈 큐시트를 확인할 때는 404 대신 null 로 답한다(브라우저 콘솔 404 오류 방지)
            if str(ctx["query"].get("probe") or "") in ("1", "true", "yes"):
                return {"cuesheet": None}
            raise

    @route("PUT", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")")
    def api_cue_save(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.save_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], ctx["body"], actor)}

    @route("DELETE", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")")
    def api_cue_delete(self, ctx):
        actor = need_desk(ctx)
        ctx["app"].store.delete_cuesheet(ctx["params"]["date"], ctx["params"]["news"], actor)
        return {"ok": True}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/batch")
    def api_cue_add_batch(self, ctx):
        """v2.2 — 선택한 여러 기사를 한 번에(선택한 줄 아래/맨 끝) 순서대로 편성한다(한 번의 되돌리기)."""
        actor = need_desk(ctx)
        body = ctx["body"]
        ids = body.get("article_ids")
        if not isinstance(ids, list):
            ids = []
        return 201, {"cuesheet": ctx["app"].store.add_cue_items(
            ctx["params"]["date"], ctx["params"]["news"], [str(x) for x in ids], actor, body.get("position"))}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items")
    def api_cue_add(self, ctx):
        actor = need_desk(ctx)
        body = ctx["body"]
        return 201, {"cuesheet": ctx["app"].store.add_cue_item(
            ctx["params"]["date"], ctx["params"]["news"], str(body.get("article_id") or ""), actor,
            body.get("position"))}

    @route("DELETE", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)")
    def api_cue_item_delete(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.remove_cue_item(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"], actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/move")
    def api_cue_item_move(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.move_cue_item(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            str(ctx["body"].get("direction") or "down"), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/status")
    def api_cue_item_status(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.set_item_status(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            str(ctx["body"].get("status") or ""), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/breaking")
    def api_cue_breaking(self, ctx):
        """v2.2 — 속보 삽입·온에어 긴급 교체·속보 해제(1초 내외 실시간 전파)."""
        actor = need_desk(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"cuesheet": ctx["app"].store.breaking_action(
            ctx["params"]["date"], ctx["params"]["news"], body, actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/breaking")
    def api_cue_item_breaking(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.toggle_item_breaking(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"], actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/read")
    def api_cue_item_read(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.set_item_read(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            str(ctx["body"].get("read") or ""), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/marks")
    def api_cue_item_marks(self, ctx):
        """행 표시(VIDEO·AUDIO·P·S·표준 아이콘·FLOAT/BREAK)를 한 번에 — 큐시트 인쇄 양식의 아이콘 줄."""
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.set_item_marks(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            ctx["body"] if isinstance(ctx["body"], dict) else {}, actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/icons")
    def api_cue_item_icons(self, ctx):
        actor = need_desk(ctx)
        body = ctx["body"]
        return {"cuesheet": ctx["app"].store.set_item_icons(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            body.get("icons") if isinstance(body, dict) else [], actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/flags")
    def api_cue_item_flags(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.set_item_flags(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            ctx["body"] if isinstance(ctx["body"], dict) else {}, actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/skeleton")
    def api_cue_skeleton(self, ctx):
        """빈 큐시트(0건)에 프로그램 기본 틀을 채운다 — 항목이 있으면 덮어쓰지 않는다(409)."""
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.apply_cue_skeleton(
            ctx["params"]["date"], ctx["params"]["news"], actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/article")
    def api_cue_item_article(self, ctx):
        """행(빈칸·기존 행)을 고른 기사로 채운다 — 제목·소요·기자·기본 배지·누적 시간 즉시 반영."""
        actor = need_desk(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"cuesheet": ctx["app"].store.set_item_article(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            str(body.get("article_id") or ""), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/format")
    def api_cue_item_format(self, ctx):
        """행 형식(구분) 변경 — 리포트/단신/스트레이트/앵커리드/전화/중계/자막 등."""
        actor = need_desk(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"cuesheet": ctx["app"].store.set_item_format(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"],
            str(body.get("fmt") or ""), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/mic")
    def api_cue_item_mic(self, ctx):
        """MIC ON/OFF 수동 지정 — 빈 값이면 형식 연동 자동값으로 되돌린다."""
        actor = need_desk(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"cuesheet": ctx["app"].store.set_item_mic(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"], body.get("mic"), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/evcr-clip")
    def api_cue_item_evcr_clip(self, ctx):
        """v2.1.8 — 큐시트 항목의 E-VCR 클립 사전 지정(빈 값이면 빈 슬롯으로 비우기)."""
        actor = need_desk(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        clip = body.get("clip") if "clip" in body else body.get("evcr_clip")
        return {"cuesheet": ctx["app"].store.set_item_evcr_clip(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"], clip, actor)}

    # ───────────────────────── v2.2.4 — 유튜브 다시보기 링크 · 채널 RSS 추천 ─────────────────────────
    @route("PUT", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/youtube")
    def api_cue_youtube(self, ctx):
        """큐시트 전체(방송) 유튜브 다시보기 링크 저장·수정·삭제 — 편집 권한자(cue.edit), 확정본도 허용."""
        actor = need_desk(ctx, message="유튜브 링크는 데스크만 편집할 수 있습니다.")
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"cuesheet": ctx["app"].store.set_cue_youtube(
            ctx["params"]["date"], ctx["params"]["news"], body.get("url"), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/items/(?P<item>[A-Za-z0-9_\-]+)/youtube")
    def api_cue_item_youtube(self, ctx):
        """큐시트 항목 하나의 유튜브 다시보기 링크 저장·수정·삭제 — 편집 권한자(cue.edit), 확정본도 허용."""
        actor = need_desk(ctx, message="유튜브 링크는 데스크만 편집할 수 있습니다.")
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"cuesheet": ctx["app"].store.set_item_youtube(
            ctx["params"]["date"], ctx["params"]["news"], ctx["params"]["item"], body.get("url"), actor)}

    @route("GET", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/youtube-suggest")
    def api_cue_youtube_suggest(self, ctx):
        """v2.2.4 — 채널 RSS 최근 영상으로 전체 방송·항목별 유튜브 후보를 추천(저장하지 않음)."""
        need_perm(ctx, "cues.view", "큐시트 보기 권한이 없습니다.")
        app: App = ctx["app"]
        cue = app.store.get_cuesheet(ctx["params"]["date"], ctx["params"]["news"], create=False)
        feed = app.youtube_feed()
        if not feed.get("ok"):
            return {"ok": False, "channel_id": feed.get("channel_id", ""), "videos_count": 0,
                    "broadcast": [], "items": [], "message": feed.get("message") or "유튜브 채널 정보를 가져오지 못했습니다."}
        sug = youtube_replay.suggest_for_cue(cue, feed.get("videos") or [])
        return {"ok": True, "channel_id": feed.get("channel_id", ""), "videos_count": sug.get("videos_count", 0),
                "cached": bool(feed.get("cached")), "fetched_at": feed.get("fetched_at", ""),
                "broadcast": sug.get("broadcast") or [], "items": sug.get("items") or [],
                "message": feed.get("message") or ""}

    @route("GET", r"/api/youtube/feed")
    def api_youtube_feed_get(self, ctx):
        """유튜브 채널 RSS 최근 15개 — channel_id 미지정이면 설정값, 실패도 친절한 JSON(ok:false)."""
        need_perm(ctx, "cues.view", "큐시트 보기 권한이 없습니다.")
        q = ctx["query"]
        refresh = str(q.get("refresh") or "").strip().lower() in ("1", "true", "yes")
        return ctx["app"].youtube_feed(q.get("channel_id") or None, refresh=refresh)

    @route("POST", r"/api/youtube/feed")
    def api_youtube_feed_post(self, ctx):
        need_perm(ctx, "cues.view", "큐시트 보기 권한이 없습니다.")
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        refresh = bool(body.get("refresh", True))
        return ctx["app"].youtube_feed(body.get("channel_id") or None, refresh=refresh)

    @route("GET", r"/api/evcr/clips")
    def api_evcr_clips(self, ctx):
        """v2.1.8 — E-VCR(Play-Recoder) 클립 목록 프록시 — 미설정·오프라인도 명확한 JSON 상태(200)."""
        need_auth(ctx)
        refresh = str(ctx["query"].get("refresh") or "").strip().lower() in ("1", "true", "yes")
        return ctx["app"].evcr_clips(refresh=refresh)

    @route("GET", r"/api/cue-presets")
    def api_cue_presets(self, ctx):
        need_auth(ctx)
        return {"presets": store_mod.CUSTOM_PRESETS,
                "read": [{"value": k, "label": store_mod.READ_LABELS[k],
                          "short": store_mod.READ_SHORT[k]} for k in store_mod.READ_OPTIONS],
                "audio": [{"value": k, "label": store_mod.AUDIO_LABELS[k],
                           "text": store_mod.AUDIO_TEXT[k]} for k in store_mod.AUDIO_OPTIONS],
                "role": store_mod.ROLES,
                "icon_groups": icons_mod.GROUPS, "icon_count": len(icons_mod.ICONS),
                "crew_presets": ctx["app"].store.crew_presets(),
                "cg_templates": [{"kind": k, "label": store_mod.CG_ITEM_LABELS[k],
                                  "type": store_mod.CG_ITEM_SUBTYPE[k]} for k in store_mod.CG_ITEM_KINDS]}

    # v2.2.1 — 제작진 사전 명단(불러오기·저장)
    @route("GET", r"/api/crew-presets")
    def api_crew_presets(self, ctx):
        need_auth(ctx)
        return {"presets": ctx["app"].store.crew_presets()}

    @route("PUT", r"/api/crew-presets")
    def api_crew_presets_save(self, ctx):
        actor = need_perm(ctx, "cue.edit", "제작진 명단은 데스크만 저장할 수 있습니다.")
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"presets": ctx["app"].store.save_crew_presets(body.get("presets"), actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/confirm")
    def api_cue_confirm(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.confirm_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], actor)}

    # v2.2.1 — '큐시트 전송'(파일 저장·전송 기록)과 '큐시트 복제하기'(다른 날짜·프로그램 기사만 복사)
    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/send")
    def api_cue_send(self, ctx):
        actor = need_desk(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return ctx["app"].store.send_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], actor, body.get("dir") or None)

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/clone")
    def api_cue_clone(self, ctx):
        actor = need_desk(ctx)
        return ctx["app"].store.clone_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], ctx["body"], actor)

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/unlock")
    def api_cue_unlock(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.unlock_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], actor)}

    @route("GET", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/script")
    def api_cue_script(self, ctx):
        actor = need_auth(ctx)
        if not (store_mod.has_perm(actor, "cues.view") or store_mod.has_perm(actor, "prompter.open")):
            raise ApiError(403, "forbidden", "프롬프터 열기 권한이 없습니다.")
        return {"script": ctx["app"].store.cuesheet_script(ctx["params"]["date"], ctx["params"]["news"])}

    @route("GET", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/export")
    def api_cue_export_download(self, ctx):
        need_auth(ctx)
        fmt = (ctx["query"].get("format") or "json").lower()
        try:
            adapter = exporters.get_adapter(fmt)
        except ValueError as exc:
            raise ApiError(400, "bad_format", str(exc))
        doc = ctx["app"].store.broadcast_doc(ctx["params"]["date"], ctx["params"]["news"])
        body = exporters.render(doc, fmt)
        # 맥스나인·소니는 CMS 규칙 파일명(프로그램_날짜_시각_판.xml / 날짜_프로그램_cuesheet.xml)으로 내려 준다
        names = adapter.filenames(doc)
        if fmt in ("maxnine", "sony"):
            filename = names[0] if names else f"cuesheet_{doc['date']}_{doc['news_id']}.{adapter.ext}"
        elif fmt == "evcr":
            # E-VCR 재생목록 — 날짜·뉴스별 파일명(evcr_playlist_<날짜>_<뉴스>.json)
            filename = names[1] if len(names) > 1 else names[0]
        else:
            filename = f"cuesheet_{doc['date']}_{doc['news_id']}.{adapter.ext}"
        # 한글 파일명은 HTTP 헤더에 그대로 못 넣는다 → ASCII 대체명 + RFC 5987(filename*)
        ascii_name = filename.encode("ascii", "ignore").decode().strip()
        if not ascii_name or ascii_name.startswith("."):
            ascii_name = f"cuesheet_{doc['date']}_{doc['news_id']}.{adapter.ext}".encode("ascii", "ignore").decode()
        disposition = (f'attachment; filename="{ascii_name}"; '
                       f"filename*=UTF-8''{urllib.parse.quote(filename)}")
        self._binary(200, body, self.CONTENT_TYPES.get("." + adapter.ext, "application/octet-stream"), {
            "Content-Disposition": disposition,
            "Cache-Control": "no-store",
        })
        return None

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/export")
    def api_cue_export_folder(self, ctx):
        actor = need_auth(ctx)
        body = ctx["body"]
        formats = body.get("formats")
        if formats is not None and not isinstance(formats, list):
            raise ApiError(400, "bad_format", "formats 는 목록이어야 합니다.")
        if actor.get("role") != "admin" and body.get("dir"):
            raise ApiError(403, "forbidden", "폴더 지정은 데스크만 할 수 있습니다.")
        return ctx["app"].store.export_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], formats, body.get("dir") or None)

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/complete")
    def api_cue_complete(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.complete_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/complete-cancel")
    def api_cue_complete_cancel(self, ctx):
        actor = need_desk(ctx)
        return {"cuesheet": ctx["app"].store.cancel_complete_cuesheet(
            ctx["params"]["date"], ctx["params"]["news"], actor)}

    @route("POST", r"/api/cuesheets/(?P<date>" + DATE_RX + r")/(?P<news>" + NEWS_RX + r")/snapshot")
    def api_cue_snapshot(self, ctx):
        actor = need_desk(ctx)
        return ctx["app"].store.create_snapshot(
            ctx["params"]["date"], ctx["params"]["news"], actor, trigger="manual",
            docs_dir=ctx["app"].docs_dir)

    @route("GET", r"/api/snapshots")
    def api_snapshots(self, ctx):
        need_auth(ctx)
        return {"snapshots": ctx["app"].store.list_snapshots()}

    # ------------------------------------------------------------ 기획 보드·취재 배차
    @route("GET", r"/api/planning/(?P<date>" + DATE_RX + r")")
    def api_plan_get(self, ctx):
        need_perm(ctx, "planning.view", "기획 보기 권한이 없습니다.")
        return {"plan": ctx["app"].store.get_plan(ctx["params"]["date"])}

    @route("POST", r"/api/planning/(?P<date>" + DATE_RX + r")/issues")
    def api_plan_issue_add(self, ctx):
        actor = need_auth(ctx)
        return 201, {"plan": ctx["app"].store.add_issue(
            ctx["params"]["date"], ctx["body"], actor)}

    @route("PATCH", r"/api/planning/(?P<date>" + DATE_RX + r")/issues/(?P<issue>[A-Za-z0-9_\-]+)")
    def api_plan_issue_update(self, ctx):
        actor = need_auth(ctx)
        return {"plan": ctx["app"].store.update_issue(
            ctx["params"]["date"], ctx["params"]["issue"], ctx["body"], actor)}

    @route("DELETE", r"/api/planning/(?P<date>" + DATE_RX + r")/issues/(?P<issue>[A-Za-z0-9_\-]+)")
    def api_plan_issue_delete(self, ctx):
        actor = need_auth(ctx)
        return {"plan": ctx["app"].store.delete_issue(
            ctx["params"]["date"], ctx["params"]["issue"], actor)}

    @route("POST", r"/api/planning/(?P<date>" + DATE_RX + r")/issues/(?P<issue>[A-Za-z0-9_\-]+)/article")
    def api_plan_issue_article(self, ctx):
        actor = need_auth(ctx)
        return 201, ctx["app"].store.issue_to_article(
            ctx["params"]["date"], ctx["params"]["issue"], actor)

    @route("POST", r"/api/planning/(?P<date>" + DATE_RX + r")/dispatch")
    def api_plan_dispatch_add(self, ctx):
        actor = need_desk(ctx)
        return 201, {"plan": ctx["app"].store.add_dispatch(
            ctx["params"]["date"], ctx["body"], actor)}

    @route("PATCH", r"/api/planning/(?P<date>" + DATE_RX + r")/dispatch/(?P<item>[A-Za-z0-9_\-]+)")
    def api_plan_dispatch_update(self, ctx):
        actor = need_desk(ctx)
        return {"plan": ctx["app"].store.update_dispatch(
            ctx["params"]["date"], ctx["params"]["item"], ctx["body"], actor)}

    @route("DELETE", r"/api/planning/(?P<date>" + DATE_RX + r")/dispatch/(?P<item>[A-Za-z0-9_\-]+)")
    def api_plan_dispatch_delete(self, ctx):
        actor = need_desk(ctx)
        return {"plan": ctx["app"].store.delete_dispatch(
            ctx["params"]["date"], ctx["params"]["item"], actor)}

    # ------------------------------------------------------------ 공지사항
    @route("GET", r"/api/notices")
    def api_notices(self, ctx):
        need_auth(ctx)
        return {"notices": ctx["app"].store.list_notices()}

    @route("POST", r"/api/notices")
    def api_notice_create(self, ctx):
        actor = need_auth(ctx)
        return 201, {"notice": ctx["app"].store.create_notice(ctx["body"], actor)}

    @route("PUT", r"/api/notices/(?P<id>[A-Za-z0-9_\-]+)")
    def api_notice_update(self, ctx):
        actor = need_auth(ctx)
        return {"notice": ctx["app"].store.update_notice(ctx["params"]["id"], ctx["body"], actor)}

    @route("DELETE", r"/api/notices/(?P<id>[A-Za-z0-9_\-]+)")
    def api_notice_delete(self, ctx):
        actor = need_auth(ctx)
        ctx["app"].store.delete_notice(ctx["params"]["id"], actor)
        return {"ok": True}

    # ------------------------------------------------------------ 사용자 관리
    @route("GET", r"/api/users")
    def api_users(self, ctx):
        need_admin(ctx)
        return {"users": ctx["app"].store.list_users(include_admin=True)}

    @route("POST", r"/api/users")
    def api_user_create(self, ctx):
        actor = need_admin(ctx)
        body = ctx["body"]
        return 201, {"user": ctx["app"].store.create_user(
            str(body.get("name") or ""), str(body.get("pin") or ""),
            str(body.get("role") or "reporter"), actor,
            perms=body.get("perms") if isinstance(body.get("perms"), list) else None)}

    @route("PATCH", r"/api/users/(?P<id>[A-Za-z0-9_\-]+)")
    def api_user_update(self, ctx):
        actor = need_admin(ctx)
        return {"user": ctx["app"].store.update_user(ctx["params"]["id"], ctx["body"], actor)}

    @route("DELETE", r"/api/users/(?P<id>[A-Za-z0-9_\-]+)")
    def api_user_delete(self, ctx):
        actor = need_admin(ctx)
        ctx["app"].store.delete_user(ctx["params"]["id"], actor)
        return {"ok": True}

    # ------------------------------------------------------------ 설정
    @route("GET", r"/api/settings")
    def api_settings(self, ctx):
        actor = need_auth(ctx)
        if actor.get("role") != "admin" and not store_mod.has_perm(actor, "settings.view"):
            raise ApiError(403, "forbidden", "데스크(관리자) 권한이 필요합니다.")
        app: App = ctx["app"]
        settings = dict(app.store.settings)
        settings.pop("admin", None)
        settings.pop("_server_key", None)
        settings["public"] = app.store.settings_public()
        settings["lan"] = laninfo.access_urls(app.port)
        return settings

    @route("PUT", r"/api/settings")
    def api_settings_update(self, ctx):
        actor = need_admin(ctx)
        return {"settings": ctx["app"].store.update_settings(ctx["body"], actor)}

    @route("POST", r"/api/settings/test-dir")
    def api_test_dir(self, ctx):
        need_admin(ctx)
        return ctx["app"].store.test_export_dir(str(ctx["body"].get("dir") or ""))

    # ------------------------------------------------------------ 로고
    @route("GET", r"/api/branding")
    def api_branding(self, ctx):
        return ctx["app"].store.get_branding()

    @route("PUT", r"/api/branding")
    def api_branding_set(self, ctx):
        actor = need_admin(ctx)
        body = ctx["body"]
        return ctx["app"].store.set_branding(str(body.get("logo_data") or ""),
                                             str(body.get("logo_name") or ""), actor)

    @route("DELETE", r"/api/branding")
    def api_branding_clear(self, ctx):
        actor = need_admin(ctx)
        ctx["app"].store.clear_branding(actor)
        return {"ok": True}

    # ------------------------------------------------------------ 드라이브
    @route("GET", r"/api/drive")
    def api_drive_status(self, ctx):
        need_auth(ctx)
        app: App = ctx["app"]
        return {"drive": app.drive.status(), "sync": app.sync.status(), "mode": app.status()["mode"]}

    @route("POST", r"/api/drive/connect")
    def api_drive_connect(self, ctx):
        need_admin(ctx)
        app: App = ctx["app"]
        if app.drive.connected:
            return {"connected": True, "message": "이미 연결되어 있습니다."}
        state = secrets.token_urlsafe(16)
        app._oauth_states[state] = time.time() + 900
        redirect_uri = f"http://127.0.0.1:{app.port}/oauth2callback"
        try:
            url = app.drive.auth_url(redirect_uri, state)
        except drive_mod.DriveError as exc:
            raise ApiError(400, "drive_not_configured", str(exc))
        return {"auth_url": url, "redirect_uri": redirect_uri}

    @route("POST", r"/api/drive/disconnect")
    def api_drive_disconnect(self, ctx):
        need_admin(ctx)
        ctx["app"].drive.disconnect()
        ctx["app"].store.settings["drive"]["connected"] = False
        ctx["app"].store.settings["drive"]["email"] = ""
        ctx["app"].store._save_settings()
        return {"ok": True}

    @route("POST", r"/api/drive/sync")
    def api_drive_sync(self, ctx):
        need_admin(ctx)
        return ctx["app"].sync_now(reason="manual")

    # ------------------------------------------------------------ Supabase
    @route("GET", r"/api/supabase")
    def api_supabase_status(self, ctx):
        need_admin(ctx)
        app: App = ctx["app"]
        block = app.store.settings.get("supabase") or {}
        return {
            "configured": app.supabase.configured,
            "url": block.get("url", ""),
            "anon_key": block.get("anon_key", ""),
            "auto_sync_sec": int(block.get("auto_sync_sec") or 12),
            "sync_mode": app.sync_mode(),
            "sync": app.sb_sync.status(),
            "tables": list(supabase_mod.TABLES),
        }

    @route("POST", r"/api/supabase/config")
    def api_supabase_config(self, ctx):
        need_admin(ctx)
        app: App = ctx["app"]
        body = ctx["body"]
        url = supabase_mod.normalize_url(str(body.get("url") or ""))
        key = str(body.get("anon_key") or "").strip()
        if not url or not key:
            raise ApiError(422, "validation_error", "Supabase 주소(Project URL)와 anon 키를 모두 입력해 주세요.")
        if "service_role" in key:
            raise ApiError(422, "service_role_key", "service_role 키는 쓰면 안 됩니다. anon public 키를 넣어 주세요.")
        check = app.apply_supabase_config(url, key, body.get("auto_sync_sec"))
        return {"ok": bool(check.get("ok")), "check": check,
                "supabase": {"configured": app.supabase.configured, "url": app.supabase.url},
                "status": app.status()}

    @route("POST", r"/api/supabase/sync")
    def api_supabase_sync(self, ctx):
        need_admin(ctx)
        app: App = ctx["app"]
        if not app.supabase.configured:
            raise ApiError(400, "not_configured", "Supabase 주소·anon 키를 먼저 저장해 주세요.")
        return app.supabase_sync_now(reason="manual")

    @route("DELETE", r"/api/supabase")
    def api_supabase_clear(self, ctx):
        need_admin(ctx)
        app: App = ctx["app"]
        app.store.update_settings({"supabase": {"url": "", "anon_key": ""}, "sync_mode": "local"},
                                  {"id": "admin", "name": "데스크", "role": "admin"})
        app.supabase = supabase_mod.SupabaseClient.from_settings(app.store.settings)
        app.sb_sync = supabase_mod.SupabaseSync(app.store, app.supabase, logger=log)
        return {"ok": True}

    # ------------------------------------------------------------ v2.0 표준 아이콘 · 역할
    @route("GET", r"/api/icons")
    def api_icons(self, ctx):
        """5그룹 30종 표준 벡터 배지 + 설정에서 추가한 커스텀 아이콘."""
        return ctx["app"].store.list_icons()

    @route("POST", r"/api/icons")
    def api_icon_save(self, ctx):
        actor = need_admin(ctx)
        return 201, {"icon": ctx["app"].store.save_custom_icon(ctx["body"], actor)}

    @route("DELETE", r"/api/icons/(?P<key>[a-z0-9_]{2,24})")
    def api_icon_delete(self, ctx):
        actor = need_admin(ctx)
        ctx["app"].store.delete_custom_icon(ctx["params"]["key"], actor)
        return {"ok": True}

    @route("GET", r"/api/roles")
    def api_roles(self, ctx):
        return {"roles": ctx["app"].store.roles_payload(),
                "permissions": ctx["app"].store.permissions_catalog()}

    # ------------------------------------------------------------ v2.0.2 테스트 기사 50건 시드
    @route("POST", r"/api/demo/articles/seed")
    def api_demo_seed(self, ctx):
        actor = need_admin(ctx)
        return {"ok": True, **ctx["app"].store.seed_demo_articles(actor)}

    @route("POST", r"/api/demo/articles/clear")
    def api_demo_clear(self, ctx):
        actor = need_admin(ctx)
        return {"ok": True, **ctx["app"].store.clear_demo_articles(actor)}

    # ------------------------------------------------------------ v2.1.2 예시 기사 50건(가상 울산 지역 방송 뉴스)
    @route("POST", r"/api/demo/samples/seed")
    def api_demo_samples_seed(self, ctx):
        actor = need_admin(ctx)
        return {"ok": True, **ctx["app"].store.seed_demo_samples(actor)}

    @route("POST", r"/api/demo/samples/clear")
    def api_demo_samples_clear(self, ctx):
        actor = need_admin(ctx)
        return {"ok": True, **ctx["app"].store.clear_demo_samples(actor)}

    # ------------------------------------------------------------ v2.0 태블릿 생방송 뷰어
    def _viewer_news(self, q: dict) -> str:
        news = str(q.get("news") or q.get("program") or "").strip()
        progs = self.app.store.list_programs()
        if any(p["id"] == news for p in progs):
            return news
        for p in progs:
            if p.get("name") == news:
                return p["id"]
        return self.app.store.default_program_id()

    @route("GET", r"/api/viewer")
    def api_viewer(self, ctx):
        actor = need_auth(ctx)
        if not (store_mod.has_perm(actor, "cues.view") or store_mod.has_perm(actor, "viewer.open")):
            raise ApiError(403, "forbidden", "태블릿 뷰어 권한이 없습니다.")
        q = ctx["query"]
        date = q.get("date") or datetime.now(KST).strftime("%Y-%m-%d")
        return self.app.store.viewer_state(date, self._viewer_news(q))

    @route("POST", r"/api/viewer/check")
    def api_viewer_check(self, ctx):
        actor = need_perm(ctx, "viewer", "뷰어 진행 체크 권한이 없습니다.")
        body = ctx["body"]
        date = str(body.get("date") or datetime.now(KST).strftime("%Y-%m-%d"))
        news = self._viewer_news({"news": body.get("news") or ""})
        item_id = str(body.get("item_id") or "")
        patch = {k: body[k] for k in ("checked", "memo") if k in body}
        if not patch:
            raise ApiError(422, "validation_error", "checked 또는 memo 를 보내 주세요.")
        return self.app.store.set_viewer_check(date, news, item_id, patch, actor)

    # ------------------------------------------------------------ v2.0 확장 슬롯 JSON 훅
    @route("GET", r"/api/hooks/livecg")
    def api_hook_livecg(self, ctx):
        q = ctx["query"]
        date = q.get("date") or datetime.now(KST).strftime("%Y-%m-%d")
        return self.app.store.hooks_livecg(date, self._viewer_news(q))

    @route("POST", r"/api/hooks/livecg/ack")
    def api_hook_livecg_ack(self, ctx):
        actor = ctx.get("actor") or {"id": "livecg", "name": "LiveCG", "role": "viewer"}
        return self.app.store.record_livecg_ack(ctx["body"], actor)

    @route("POST", r"/api/hooks/livecg/push")
    def api_hook_livecg_push(self, ctx):
        need_perm(ctx, "hooks", "LiveCG 훅을 보낼 권한이 없습니다.")
        body = ctx["body"]
        date = str(body.get("date") or datetime.now(KST).strftime("%Y-%m-%d"))
        news = self._viewer_news({"news": body.get("news") or ""})
        return self.app.push_livecg(date, news)

    @route("GET", r"/api/hooks/shorts")
    def api_hook_shorts(self, ctx):
        q = ctx["query"]
        date = q.get("date") or datetime.now(KST).strftime("%Y-%m-%d")
        return self.app.store.hooks_shorts(date, self._viewer_news(q))

    @route("GET", r"/api/hooks/evcr")
    def api_hook_evcr(self, ctx):
        """E-VCR 연계 브리지 — 큐시트 순서를 그대로 옮긴 재생목록 JSON(파일명 매칭 힌트 포함)."""
        need_auth(ctx)
        q = ctx["query"]
        date = q.get("date") or datetime.now(KST).strftime("%Y-%m-%d")
        doc = self.app.store.broadcast_doc(date, self._viewer_news(q))
        return exporters.render_evcr_payload(doc)

    # ------------------------------------------------------------ v2.1 사진 첨부
    @route("POST", r"/api/attachments")
    def api_attachment_upload(self, ctx):
        """사진 1장 업로드(Base64) — 확장자·MIME·매직바이트·15MB·경로 조작 검사를 거쳐 저장한다."""
        actor = need_auth(ctx)
        if not (store_mod.has_perm(actor, "article.create") or store_mod.has_perm(actor, "cg.manage")
                or store_mod.has_perm(actor, "cg.work")):
            raise ApiError(403, "forbidden", "사진을 첨부할 권한이 없습니다.")
        meta = ctx["app"].store.save_attachment(ctx["body"], actor)
        return 201, {"attachment": meta}

    @route("GET", r"/api/attachments/(?P<id>[A-Za-z0-9_\-]+)")
    def api_attachment_get(self, ctx):
        actor = need_auth(ctx)
        data, mime = ctx["app"].store.read_attachment(ctx["params"]["id"], actor)
        self._binary(200, data, mime, {
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        })
        return None

    @route("DELETE", r"/api/attachments/(?P<id>[A-Za-z0-9_\-]+)")
    def api_attachment_delete(self, ctx):
        actor = need_auth(ctx)
        return ctx["app"].store.delete_attachment(ctx["params"]["id"], actor)

    @route("POST", r"/api/attachments/prune")
    def api_attachment_prune(self, ctx):
        need_admin(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        try:
            age = max(0, min(7 * 86400, int(body.get("older_than_sec", 3600))))
        except (TypeError, ValueError):
            age = 3600
        return ctx["app"].store.prune_attachments(min_age_sec=age)

    # ------------------------------------------------------------ v2.1 CG실 작업 의뢰
    @route("GET", r"/api/cg-requests")
    def api_cg_list(self, ctx):
        actor = need_perm(ctx, "cg.view", "CG 의뢰 보기 권한이 없습니다.")
        q = ctx["query"]
        return ctx["app"].store.list_cg_requests(
            q=q.get("q", ""), status=q.get("status", ""), air_date=q.get("air_date", ""),
            article_id=q.get("article_id", ""), actor=actor)

    @route("POST", r"/api/cg-requests")
    def api_cg_create(self, ctx):
        actor = need_perm(ctx, "cg.create", "CG 작업을 의뢰할 권한이 없습니다.")
        return 201, {"request": ctx["app"].store.create_cg_request(ctx["body"], actor)}

    @route("GET", r"/api/cg-requests/(?P<id>[A-Za-z0-9_\-]+)")
    def api_cg_get(self, ctx):
        actor = need_perm(ctx, "cg.view", "CG 의뢰 보기 권한이 없습니다.")
        return {"request": ctx["app"].store._public_cg(ctx["app"].store.get_cg_request(ctx["params"]["id"]))}

    @route("PATCH", r"/api/cg-requests/(?P<id>[A-Za-z0-9_\-]+)")
    def api_cg_update(self, ctx):
        actor = need_auth(ctx)
        return {"request": ctx["app"].store.update_cg_request(ctx["params"]["id"], ctx["body"], actor)}

    @route("POST", r"/api/cg-requests/(?P<id>[A-Za-z0-9_\-]+)/status")
    def api_cg_status(self, ctx):
        actor = need_auth(ctx)
        body = ctx["body"] if isinstance(ctx["body"], dict) else {}
        return {"request": ctx["app"].store.set_cg_status(
            ctx["params"]["id"], str(body.get("status") or ""), actor)}

    @route("DELETE", r"/api/cg-requests/(?P<id>[A-Za-z0-9_\-]+)")
    def api_cg_delete(self, ctx):
        actor = need_auth(ctx)
        ctx["app"].store.delete_cg_request(ctx["params"]["id"], actor)
        return {"ok": True}

    # ------------------------------------------------------------ v2.1 인앱 알림(알림함)
    @route("GET", r"/api/notifications")
    def api_notifications(self, ctx):
        actor = need_auth(ctx)
        return ctx["app"].store.list_notifications(actor)

    @route("POST", r"/api/notifications/read-all")
    def api_notifications_read_all(self, ctx):
        actor = need_auth(ctx)
        return ctx["app"].store.mark_all_notifications_read(actor)

    @route("POST", r"/api/notifications/(?P<id>[A-Za-z0-9_\-]+)/read")
    def api_notification_read(self, ctx):
        actor = need_auth(ctx)
        return ctx["app"].store.mark_notification_read(ctx["params"]["id"], actor)

    # ------------------------------------------------------------ v2.0 보도자료·와이어 수신함
    @route("GET", r"/api/inbox")
    def api_inbox(self, ctx):
        need_perm(ctx, "inbox.view", "수신함 보기 권한이 없습니다.")
        cfg = self.app.store.settings.get("inbox") or {}
        return {"inbox": self.app.store.list_inbox(),
                "imap": {"enabled": bool(cfg.get("imap_enabled")), "host_set": bool(cfg.get("imap_host")),
                         "user_set": bool(cfg.get("imap_user")), "password_env": bool(os.environ.get("NEWSDESK_INBOX_PASSWORD"))}}

    @route("POST", r"/api/inbox")
    def api_inbox_add(self, ctx):
        actor = need_perm(ctx, "inbox.add", "수신함에 넣을 권한이 없습니다.")
        return 201, {"item": self.app.store.add_inbox(ctx["body"], actor)}

    @route("PATCH", r"/api/inbox/(?P<id>[A-Za-z0-9_\-]+)")
    def api_inbox_update(self, ctx):
        actor = need_auth(ctx)
        return {"item": self.app.store.update_inbox(ctx["params"]["id"], ctx["body"], actor)}

    @route("DELETE", r"/api/inbox/(?P<id>[A-Za-z0-9_\-]+)")
    def api_inbox_delete(self, ctx):
        actor = need_auth(ctx)
        self.app.store.delete_inbox(ctx["params"]["id"], actor)
        return {"ok": True}

    @route("POST", r"/api/inbox/(?P<id>[A-Za-z0-9_\-]+)/article")
    def api_inbox_to_article(self, ctx):
        actor = need_perm(ctx, "article.create", "기사를 작성할 권한이 없습니다.")
        return 201, self.app.store.inbox_to_article(ctx["params"]["id"], actor)

    @route("POST", r"/api/inbox/fetch")
    def api_inbox_fetch(self, ctx):
        actor = need_perm(ctx, "inbox.add", "수신함 권한이 없습니다.")
        return self.app.store.fetch_inbox_imap(actor)

    # ------------------------------------------------------------ v2.0 단골 템플릿 · 아카이브
    @route("GET", r"/api/templates")
    def api_templates(self, ctx):
        need_auth(ctx)
        return {"templates": self.app.store.list_templates()}

    @route("POST", r"/api/templates")
    def api_template_create(self, ctx):
        actor = need_perm(ctx, "templates.manage", "템플릿 관리는 데스크만 할 수 있습니다.")
        return 201, {"template": self.app.store.save_template(ctx["body"], actor)}

    @route("PUT", r"/api/templates/(?P<id>[A-Za-z0-9_\-]+)")
    def api_template_update(self, ctx):
        actor = need_perm(ctx, "templates.manage", "템플릿 관리는 데스크만 할 수 있습니다.")
        body = {**ctx["body"], "id": ctx["params"]["id"]}
        return {"template": self.app.store.save_template(body, actor)}

    @route("DELETE", r"/api/templates/(?P<id>[A-Za-z0-9_\-]+)")
    def api_template_delete(self, ctx):
        actor = need_perm(ctx, "templates.manage", "템플릿 관리는 데스크만 할 수 있습니다.")
        self.app.store.delete_template(ctx["params"]["id"], actor)
        return {"ok": True}

    # ------------------------------------------------------------ v2.0 로컬 SQLite 캐시
    @route("GET", r"/api/cache")
    def api_cache_status(self, ctx):
        need_auth(ctx)
        return {"cache": self.app.local_cache.status()}

    @route("POST", r"/api/cache/sync")
    def api_cache_sync(self, ctx):
        need_admin(ctx)
        return self.app.local_cache.sync()

    # ------------------------------------------------------------ v2.0 UBC-CueSheet 송출 어댑터
    @route("GET", r"/api/ubc/status")
    def api_ubc_status(self, ctx):
        need_auth(ctx)
        return self.app.ubc.status()

    @route("GET", r"/api/ubc/cuesheets")
    def api_ubc_cuesheets(self, ctx):
        need_auth(ctx)
        return {"cuesheets": self.app.ubc.repo.list_cues(ctx["query"].get("date") or None)}

    @route("GET", r"/api/ubc/cuesheets/(?P<cue_no>[0-9A-Za-z_/]+)")
    def api_ubc_cue_get(self, ctx):
        need_auth(ctx)
        row = self.app.ubc.repo.get_cue(ctx["params"]["cue_no"])
        if not row:
            raise ApiError(404, "not_found", "모의 DB에 없는 큐시트입니다.")
        return {"cuesheet": row}

    @route("POST", r"/api/ubc/save")
    def api_ubc_save(self, ctx):
        actor = need_perm(ctx, "ubc", "UBC 송출 저장은 데스크만 할 수 있습니다.")
        body = ctx["body"]
        date = str(body.get("date") or datetime.now(KST).strftime("%Y-%m-%d"))
        news = self._viewer_news({"news": body.get("news") or ""})
        return self.app.ubc.save(date, news, actor)

    @route("POST", r"/api/ubc/finalize")
    def api_ubc_finalize(self, ctx):
        actor = need_desk(ctx)
        body = ctx["body"]
        date = str(body.get("date") or datetime.now(KST).strftime("%Y-%m-%d"))
        news = self._viewer_news({"news": body.get("news") or ""})
        on = bool(body.get("on", True))
        res = self.app.ubc.finalize(date, news, on, actor)
        try:
            cue = self.app.store.get_cuesheet(date, news, create=True)
            if on and not cue.get("finalized"):
                self.app.store.complete_cuesheet(date, news, actor)
            elif not on and cue.get("finalized"):
                self.app.store.cancel_complete_cuesheet(date, news, actor)
            res["cuesheet"] = self.app.store.get_cuesheet(date, news)
        except store_mod.StoreError as exc:
            res["warning"] = exc.message
        return res

    @route("POST", r"/api/ubc/export")
    def api_ubc_export(self, ctx):
        actor = need_export(ctx)
        body = ctx["body"]
        date = str(body.get("date") or datetime.now(KST).strftime("%Y-%m-%d"))
        news = self._viewer_news({"news": body.get("news") or ""})
        fmt = str(body.get("format") or "sony")
        return self.app.ubc.export_xml(date, news, fmt, actor)

    @route("GET", r"/api/ubc/xml/(?P<fmt>sony|maxnine)")
    def api_ubc_xml_download(self, ctx):
        need_auth(ctx)
        q = ctx["query"]
        date = q.get("date") or datetime.now(KST).strftime("%Y-%m-%d")
        sub = {**ctx, "params": {"date": date, "news": self._viewer_news(q)}, "query": {"format": ctx["params"]["fmt"]}}
        return self.api_cue_export_download(sub)

    # ------------------------------------------------------------ 업데이트
    @route("GET", r"/api/update/check")
    def api_update_check(self, ctx):
        need_admin(ctx)
        try:
            return ctx["app"].check_update(force=ctx["query"].get("force") == "1")
        except updater.Error as exc:
            raise ApiError(400, "update_error", str(exc))

    @route("POST", r"/api/update/apply")
    def api_update_apply(self, ctx):
        need_admin(ctx)
        app: App = ctx["app"]
        info = app.check_update(force=True)
        if not info.get("update_available"):
            return {"ok": True, "message": "이미 최신 버전입니다.", "restarting": False}
        asset = info.get("portable")
        if not asset:
            raise ApiError(400, "no_asset", "업데이트용 ZIP 파일이 릴리즈에 없습니다.")
        tmp_dir = os.path.join(tempfile_dir(), "newsdesk_update")
        try:
            zip_path = updater.download(asset["url"], tmp_dir)
            result = updater.apply_update(zip_path, BASE_DIR)
        except updater.Error as exc:
            raise ApiError(400, "update_error", str(exc))
        log(f"[update] {info['latest']} 적용 예약: {result}")
        # 응답을 보낸 뒤 이 프로세스만 종료한다(다른 프로그램은 건드리지 않음).
        threading.Timer(3.0, lambda: os._exit(0)).start()
        return {"ok": True, "message": f"v{info['latest']} 로 업데이트합니다. 잠시 후 이 페이지만 새로고침하세요.",
                "restarting": True, "latest": info["latest"]}

    @route("GET", r"/api/export/formats")
    def api_formats(self, ctx):
        return {"formats": exporters.FORMATS}

    @route("POST", r"/api/spellcheck")
    def api_spellcheck(self, ctx):
        """v2.2.5 — 오프라인 한국어 맞춤법 검사(vendored matchum · 표준 라이브러리만 · 외부 전송 0회).

        요청: { text, apply_warnings? }  · 응답: { ok, checked, errors, corrections: [...] }
        """
        need_auth(ctx)
        body = ctx.get("body") or {}
        text = body.get("text", "")
        if text is None:
            text = ""
        if not isinstance(text, str):
            raise ApiError(422, "bad_text", "검사할 글은 문자열이어야 합니다.")
        if len(text) > SPELLCHECK_MAX_CHARS:
            raise ApiError(422, "too_long", f"맞춤법 검사는 한 번에 {SPELLCHECK_MAX_CHARS:,}자까지 할 수 있습니다.")
        apply_warnings = bool(body.get("apply_warnings"))
        try:
            result = matchum_mod.check(text, apply_warnings=apply_warnings)
        except Exception as exc:  # pragma: no cover - 규칙 엔진 내부 오류
            log(f"[spellcheck] {exc!r}")
            raise ApiError(500, "spellcheck_failed", "맞춤법 검사 중 오류가 났습니다.")
        corrections = [{
            "original": c.original,
            "suggestion": c.suggestion,
            "message": c.message,
            "level": c.level.value.upper(),      # ERROR(바로 교정 가능) / WARNING(문맥에 따라 맞을 수 있음)
            "category": c.category.value,
            "start": c.start,
            "end": c.end,
        } for c in result.corrections]
        return {"ok": True, "checked": result.checked, "errors": result.errors, "corrections": corrections}


def tempfile_dir() -> str:
    import tempfile
    return tempfile.gettempdir()


# ---------------------------------------------------------------- 실행
def pick_port(host: str, preferred: int) -> int:
    for port in [preferred] + [preferred + i for i in range(1, 12)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    raise SystemExit(f"포트 {preferred} 근처에서 빈 포트를 찾지 못했습니다.")


def print_banner(app: App, port: int) -> None:
    lan = laninfo.access_urls(port)
    line = "=" * 66
    mode = app.sync_mode()
    if app.demo:
        mode_text = "오프라인 모드 (이 PC 안에서 모든 기능 사용)"
    elif mode == "supabase" and app.supabase.configured:
        mode_text = "Supabase 클라우드 DB 동기화 (외부 기자·폰과 실시간)"
    elif mode == "supabase":
        mode_text = "Supabase 선택됨 — 주소·키를 설정 화면에서 입력하세요"
    elif app.drive.connected and mode == "drive":
        mode_text = "구글 드라이브 연결됨 (양방향 동기화)"
    else:
        mode_text = "로컬 모드 (이 PC 안에서만 저장)"
    print(line)
    print(f"  뉴스 데스크 서버  v{VERSION}")
    print("  " + mode_text)
    print(line)
    print(f"  이 PC에서 :  {lan['local_url']}")
    if lan["lan_urls"]:
        for i, url in enumerate(lan["lan_urls"]):
            label = "사내망에서" if i == 0 else "            "
            print(f"  {label}:  {url}")
    else:
        print("  사내망 주소를 찾지 못했습니다. 네트워크 연결을 확인하세요.")
    print(line)
    print("  사내망 다른 PC·태블릿·폰 브라우저에서 위 주소를 입력하세요.")
    print("  (같은 공유기/사내망에 연결되어 있어야 합니다. 방화벽은 이 포트를 허용하세요.)")
    print(line)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="뉴스 데스크 서버 (기사·큐시트·프롬프터·송출 리스트)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("NEWSDESK_PORT", "8765")))
    parser.add_argument("--host", default=os.environ.get("NEWSDESK_HOST", "0.0.0.0"),
                        help="0.0.0.0 = 사내망 공개(기본), 127.0.0.1 = 이 PC만")
    parser.add_argument("--data", default=os.environ.get("NEWSDESK_DATA", os.path.join(BASE_DIR, "..", "data")))
    parser.add_argument("--docs", default=os.path.join(BASE_DIR, "..", "docs"))
    parser.add_argument("--demo", action="store_true", help="오프라인 모드로 시작")
    parser.add_argument("--no-browser", action="store_true", help="시작할 때 브라우저를 열지 않음")
    parser.add_argument("--local-only", action="store_true", help="이 PC에서만 접속 허용(127.0.0.1)")
    args = parser.parse_args(argv)

    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    host = "127.0.0.1" if args.local_only else args.host
    port = pick_port("0.0.0.0" if host == "0.0.0.0" else host, args.port)
    os.makedirs(args.data, exist_ok=True)
    app = App(args.data, args.docs, host, port, demo=args.demo)
    Handler.app = app
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    app.attach_server(httpd)

    print_banner(app, port)
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
