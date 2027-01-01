# -*- coding: utf-8 -*-
"""v2.2.4 — 유튜브 다시보기 링크 검증 · 채널 RSS 가져오기 · 제목 매칭 추천 (표준 라이브러리만 사용).

설계 원칙
* 링크 검증: youtube.com · www.youtube.com · m.youtube.com · youtu.be · youtube-nocookie.com 의
  http(s) 영상 주소만 허용한다. `javascript:` · `data:` · 다른 도메인은 저장·렌더링 전에 모두 거부한다.
* RSS 가져오기: 채널 ID(`UC` + 22자)를 정규식으로 검증한 뒤
  `https://www.youtube.com/feeds/videos.xml?channel_id=<ID>` **하나만** 요청한다(API 키·비용 없음, SSRF 차단).
* 제목 매칭: 앞뒤 말머리(`[단독]` · `[속보]` · `(영상)` …)와 채널 꼬리말(`| UBC` · `- UBC 뉴스` …)을
  걷어 낸 정규화 제목이 똑같으면 **정확 일치(1.0)** 로 최우선 추천하고, 완전 일치가 없을 때만
  포함(부분 일치)·토큰 Jaccard 유사도로 후보를 낸다.
* 자동 덮어쓰기 금지: 이 모듈은 **후보만** 만든다. 저장은 사용자가 화면에서 [적용]을 눌러야 일어난다.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ALLOWED_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
})
VIDEO_ID_RX = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
CHANNEL_ID_RX = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
CHANNEL_URL_RX = re.compile(r"youtube\.com/channel/(UC[A-Za-z0-9_-]{22})(?:[/?#]|$)")
T_PARAM_RX = re.compile(r"^(?:\d{1,2}h)?(?:\d{1,3}m)?(?:\d{1,5}s?)?$")
FEED_BASE = "https://www.youtube.com/feeds/videos.xml?channel_id="
FEED_TIMEOUT_SEC = 6.0
MAX_FEED_BYTES = 2 * 1024 * 1024
ATOM_NS = "http://www.w3.org/2005/Atom"
YT_NS = "http://www.youtube.com/xml/schemas/2015"

MATCH_EXACT = "exact"
MATCH_LABEL = {
    "exact": "정확 일치",
    "contains": "부분 일치",
    "tokens": "토큰 유사",
    "program_date": "프로그램·날짜 일치",
    "program": "프로그램 일치",
    "date": "날짜 일치",
    "replay": "다시보기 영상",
    "title": "제목 유사",
}


class YouTubeURLError(ValueError):
    """허용되지 않는 유튜브 링크임."""


class FeedError(RuntimeError):
    """채널 RSS를 가져오지 못했음(오프라인·차단·형식 오류)."""


# ─────────────────────────────── 링크 검증 ───────────────────────────────
def normalize_youtube_url(raw) -> str:
    """유튜브 영상 주소를 검증하고 깔끔한 https 표준 주소로 돌려준다. 빈 값은 ''.

    타임스탬프(`?t=` · `&t=`, 예: 120 · 1m30s)는 보존한다.
    """
    s = str(raw or "").strip()
    if not s:
        return ""
    if len(s) > 500:
        raise YouTubeURLError("유튜브 주소가 너무 깁니다.")
    if any(ord(ch) < 32 for ch in s) or " " in s:
        raise YouTubeURLError("유튜브 주소에 공백이나 제어문자가 있습니다.")
    try:
        parts = urllib.parse.urlsplit(s)
    except ValueError as exc:
        raise YouTubeURLError("유튜브 주소 형식이 올바르지 않습니다.") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise YouTubeURLError("https:// 로 시작하는 유튜브 주소만 넣을 수 있습니다.")
    if parts.username or parts.password:
        raise YouTubeURLError("유튜브 주소 형식이 올바르지 않습니다.")
    host = (parts.hostname or "").lower().rstrip(".")
    if host not in ALLOWED_HOSTS:
        raise YouTubeURLError("유튜브(youtube.com · youtu.be) 주소만 넣을 수 있습니다.")
    try:
        port = parts.port
    except ValueError as exc:
        raise YouTubeURLError("유튜브 주소 형식이 올바르지 않습니다.") from exc
    if port not in (None, 80, 443):
        raise YouTubeURLError("유튜브 주소 형식이 올바르지 않습니다.")

    path = parts.path or ""
    vid = ""
    if host == "youtu.be":
        seg = [x for x in path.split("/") if x]
        if seg:
            vid = seg[0]
    elif host.endswith("youtube-nocookie.com"):
        m = re.match(r"^/embed/([A-Za-z0-9_-]+)", path)
        if m:
            vid = m.group(1)
    elif path == "/watch":
        q = urllib.parse.parse_qs(parts.query)
        vid = (q.get("v") or [""])[0].strip()
    else:
        m = re.match(r"^/(?:shorts|embed|live|v)/([A-Za-z0-9_-]+)", path)
        if m:
            vid = m.group(1)
    if not vid or not VIDEO_ID_RX.fullmatch(vid):
        raise YouTubeURLError("유튜브 영상 주소가 아닙니다. https://youtu.be/영상ID 또는 "
                             "https://www.youtube.com/watch?v=영상ID 형식으로 넣어 주세요.")

    q = urllib.parse.parse_qs(parts.query)
    tval = (q.get("t") or [""])[0].strip()
    t = ""
    if tval and any(ch.isdigit() for ch in tval) and T_PARAM_RX.fullmatch(tval):
        t = tval[:12]
    base = f"https://www.youtube.com/watch?v={vid}"
    return base + (f"&t={t}" if t else "")


def validate_youtube_url(raw) -> str:
    """빈 값은 '' — 값이 있으면 검증하고 표준 주소를 돌려준다(잘못되면 YouTubeURLError)."""
    return normalize_youtube_url(raw)


def safe_youtube_url(raw) -> str:
    """저장된 옛 데이터를 읽을 때 — 잘못된 링크는 조용히 '' 로 무시한다(렌더링 차단)."""
    try:
        return normalize_youtube_url(raw)
    except YouTubeURLError:
        return ""


def is_safe_youtube_url(raw) -> bool:
    try:
        normalize_youtube_url(raw)
        return True
    except YouTubeURLError:
        return False


def parse_video_id(raw) -> str:
    """유튜브 주소에서 영상 ID만 뽑는다(아니면 '')."""
    try:
        url = normalize_youtube_url(raw)
    except YouTubeURLError:
        return ""
    m = re.search(r"[?&]v=([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else ""


# ─────────────────────────────── 채널 RSS ───────────────────────────────
def normalize_channel_id(raw) -> str:
    """채널 ID(UC + 22자)를 검증한다. 빈 값은 ''. 채널 주소(/channel/UC…)도 받아 준다."""
    s = str(raw or "").strip()
    if not s:
        return ""
    m = CHANNEL_URL_RX.search(s)
    if m:
        s = m.group(1)
    if not CHANNEL_ID_RX.fullmatch(s):
        raise YouTubeURLError("유튜브 채널 ID는 UC로 시작하는 24자(UC + 22자)입니다. "
                              "유튜브 채널 주소의 /channel/UC… 값을 넣어 주세요.")
    return s


def feed_url(channel_id: str) -> str:
    """검증된 채널 ID로만 RSS 주소를 만든다(다른 호스트·경로로는 절대 만들 수 없다)."""
    cid = normalize_channel_id(channel_id)
    if not cid:
        raise YouTubeURLError("유튜브 채널 ID가 비어 있습니다.")
    return FEED_BASE + cid


def parse_feed(xml_text: str, limit: int = 15) -> list[dict]:
    """YouTube 채널 Atom RSS XML → 최근 영상 최대 limit 개(video_id·title·published·url)."""
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, TypeError, ValueError) as exc:
        raise FeedError("유튜브 채널 정보를 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.") from exc
    out: list[dict] = []
    try:
        entries = root.findall(f"{{{ATOM_NS}}}entry")
    except Exception:
        entries = []
    lim = max(1, int(limit or 15))
    for entry in entries:
        vid = (entry.findtext(f"{{{YT_NS}}}videoId") or "").strip()
        if not VIDEO_ID_RX.fullmatch(vid):
            continue
        title = " ".join((entry.findtext(f"{{{ATOM_NS}}}title") or "").split())
        if not title:
            continue
        published = (entry.findtext(f"{{{ATOM_NS}}}published") or "").strip()[:40]
        link = ""
        for ln in entry.findall(f"{{{ATOM_NS}}}link"):
            if (ln.get("rel") or "alternate") == "alternate" and ln.get("href"):
                link = str(ln.get("href") or "")
                break
        url = safe_youtube_url(link) or f"https://www.youtube.com/watch?v={vid}"
        out.append({"video_id": vid, "title": title[:200], "published": published, "url": url})
        if len(out) >= lim:
            break
    return out


def fetch_feed(channel_id: str, timeout: float = FEED_TIMEOUT_SEC, limit: int = 15) -> list[dict]:
    """유튜브 채널 RSS를 가져와 파싱한다. 요청 주소는 검증된 채널 ID의 공식 피드 하나뿐이다."""
    url = feed_url(channel_id)
    req = urllib.request.Request(url, headers={
        "User-Agent": "NewsDesk-YouTubeReplay/1.0",
        "Accept": "application/atom+xml, application/xml, text/xml",
    })
    try:
        with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
            final = str(resp.geturl() or url)
            fp = urllib.parse.urlsplit(final)
            if fp.scheme != "https" or (fp.hostname or "").lower() not in ALLOWED_HOSTS:
                raise FeedError("유튜브 채널 정보를 안전하게 가져오지 못했습니다.")
            raw = resp.read(MAX_FEED_BYTES + 1)
            if len(raw) > MAX_FEED_BYTES:
                raise FeedError("유튜브 채널 정보가 너무 큽니다.")
    except FeedError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise FeedError("유튜브 채널을 찾지 못했습니다. 설정의 채널 ID(UC…)를 확인해 주세요.") from exc
        raise FeedError(f"유튜브가 응답하지 않았습니다(HTTP {exc.code}). 잠시 뒤 다시 시도해 주세요.") from exc
    except Exception as exc:  # URLError · timeout · socket.error · OSError
        raise FeedError("유튜브 채널 정보를 가져오지 못했습니다. 인터넷 연결이나 사내망 차단 여부를 확인해 주세요.") from exc
    return parse_feed(raw.decode("utf-8", "replace"), limit=limit)


# ─────────────────────────── 제목 정규화 · 매칭 점수 ───────────────────────────
_PREFIX_BRACKET_RX = re.compile(
    r"^\s*(?:\[[^\[\]]{1,24}\]|\([^()]{1,24}\)|【[^【】]{1,24}】|◀[^▶]{1,24}▶|<[^<>]{1,24}>)\s*")
_SUFFIX_BRACKET_RX = re.compile(
    r"\s*(?:\[[^\[\]]{1,24}\]|\([^()]{1,24}\)|【[^【】]{1,24}】|◀[^▶]{1,24}▶)\s*$")
_TAIL_PIPE_RX = re.compile(r"\s*[|｜]\s*[^|｜]{1,40}\s*$")
_TAIL_CHANNEL_RX = re.compile(
    r"\s*[-–—:]\s*(?:UBC|울산방송)(?:\s+[^\s]{1,12}){0,3}\s*$", re.I)
_PUNCT_RX = re.compile(r"[\[\](){}<>【】◀▶|｜,.;:!?\"'“”‘’`~·ㆍ/\\\-–—]+")


def _strip_markers(text: str) -> str:
    s = str(text or "").strip()
    prev = None
    while prev != s:
        prev = s
        s = _PREFIX_BRACKET_RX.sub("", s).strip()
        s = _SUFFIX_BRACKET_RX.sub("", s).strip()
        s = _TAIL_PIPE_RX.sub("", s).strip()
        s = _TAIL_CHANNEL_RX.sub("", s).strip()
    return s


def norm_title(raw) -> str:
    """말머리·채널 꼬리말·공백·특수문자를 걷어 낸 비교용 제목(소문자 영숫자·한글만)."""
    s = _strip_markers(str(raw or "")).lower()
    return re.sub(r"[^0-9a-z가-힣]+", "", s)


def _title_tokens(raw) -> list[str]:
    s = _strip_markers(str(raw or "")).lower()
    s = _PUNCT_RX.sub(" ", s)
    return [t for t in (x.strip() for x in s.split()) if t]


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(max(0, len(s) - 1))}


def score_title_pair(query_raw, video_raw) -> dict | None:
    """제목 두 개의 매칭 점수.

    1순위 정확 일치(정규화 후 같음) → 1.0 · `exact`
    2순위 부분 일치(한쪽이 다른 쪽에 포함) → 0.6~0.95 · `contains`
    3순위 토큰 Jaccard(글자 2-gram 보조) → 0~0.8 · `tokens`
    """
    nq, nv = norm_title(query_raw), norm_title(video_raw)
    if not nq or not nv:
        return None
    if nq == nv:
        return {"score": 1.0, "match_type": MATCH_EXACT, "match_label": MATCH_LABEL[MATCH_EXACT]}
    short, long_ = (nq, nv) if len(nq) <= len(nv) else (nv, nq)
    if len(short) >= 2 and short in long_:
        ratio = len(short) / float(len(long_))
        return {"score": round(min(0.95, 0.6 + 0.35 * ratio), 3),
                "match_type": "contains", "match_label": MATCH_LABEL["contains"]}
    ta, tb = set(_title_tokens(query_raw)), set(_title_tokens(video_raw))
    jac = (len(ta & tb) / float(len(ta | tb))) if (ta | tb) else 0.0
    ga, gb = _bigrams(nq), _bigrams(nv)
    gj = (len(ga & gb) / float(len(ga | gb))) if (ga | gb) else 0.0
    score = round(max(jac, gj * 0.8), 3)
    if score <= 0:
        return None
    return {"score": score, "match_type": "tokens", "match_label": MATCH_LABEL["tokens"]}


def _rank_candidates(cands: list[dict], limit: int) -> list[dict]:
    cands = sorted(cands, key=lambda c: str(c.get("published") or ""), reverse=True)
    cands.sort(key=lambda c: (0 if c.get("match_type") == MATCH_EXACT else 1, -float(c.get("score") or 0)))
    return cands[:max(1, int(limit or 5))]


def match_videos(query_title: str, videos: list[dict], limit: int = 5, min_score: float = 0.3) -> list[dict]:
    """항목(리포트 제목) 하나에 대한 영상 후보 — 정확 일치가 있으면 항상 맨 앞."""
    out = []
    for v in videos or []:
        if not isinstance(v, dict):
            continue
        m = score_title_pair(query_title, v.get("title", ""))
        if not m or m["score"] < min_score:
            continue
        out.append({**v, **m})
    return _rank_candidates(out, limit)


def _date_forms(date: str) -> list[str]:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(date or ""))
    if not m:
        return []
    y, mo, d = m.group(1), m.group(2), m.group(3)
    moi, di = str(int(mo)), str(int(d))
    return [f"{y}-{mo}-{d}", f"{y}.{mo}.{d}", f"{y}.{moi}.{di}", f"{y}.{mo}.{di}", f"{y}.{moi}.{d}",
            f"{y}년 {moi}월 {di}일", f"{y}년{moi}월{di}일",
            f"{moi}월 {di}일", f"{moi}월{di}일",
            f"{mo}/{di}", f"{moi}/{di}"]


def suggest_broadcast(cue: dict, videos: list[dict], limit: int = 5, min_score: float = 0.4) -> list[dict]:
    """큐시트 날짜·프로그램명·제목과 유사도가 높은 영상을 전체 방송 후보로 추천한다."""
    cue = cue if isinstance(cue, dict) else {}
    program = str(cue.get("news_name") or "")
    cue_title = str(cue.get("title") or "")
    np = norm_title(program)
    forms = [f.lower() for f in _date_forms(str(cue.get("date") or "")) if f]
    out = []
    for v in videos or []:
        if not isinstance(v, dict):
            continue
        vt = str(v.get("title") or "")
        nv = norm_title(vt)
        if not nv:
            continue
        if cue_title and norm_title(cue_title) == nv:
            out.append({**v, "score": 1.0, "match_type": MATCH_EXACT,
                        "match_label": MATCH_LABEL[MATCH_EXACT]})
            continue
        score = 0.0
        tags: list[str] = []
        if np and np in nv:
            score += 0.5
            tags.append("program")
        if any(f in vt.lower() for f in forms):
            score += 0.35
            tags.append("date")
        if re.search(r"다시보기|전체\s*(?:영상|방송)|풀영상|\bfull\b", vt, re.I):
            score += 0.15
            tags.append("replay")
        if cue_title:
            st = score_title_pair(cue_title, vt)
            if st and st["score"] >= 0.5:
                score += st["score"] * 0.4
                if "title" not in tags:
                    tags.append("title")
        score = round(min(0.99, score), 3)
        if score < min_score or not tags:
            continue
        if "program" in tags and "date" in tags:
            mt = "program_date"
        else:
            mt = next((t for t in tags if t != "replay"), tags[0])
        out.append({**v, "score": score, "match_type": mt, "match_label": MATCH_LABEL.get(mt, "유사")})
    return _rank_candidates(out, limit)


def suggest_for_cue(cue: dict, videos: list[dict], item_limit: int = 3, broadcast_limit: int = 5,
                    min_score: float = 0.3) -> dict:
    """큐시트 전체 후보 + 항목별 후보(저장은 하지 않는다 — 사용자가 [적용]을 눌러야 저장)."""
    cue = cue if isinstance(cue, dict) else {}
    items_out = []
    for it in cue.get("items") or []:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()
        if not title or it.get("placeholder"):
            continue
        cands = match_videos(title, videos, limit=item_limit, min_score=min_score)
        if cands:
            items_out.append({
                "item_id": str(it.get("id") or ""), "order": it.get("order"),
                "title": title, "article_id": str(it.get("article_id") or ""),
                "candidates": cands,
            })
    return {
        "broadcast": suggest_broadcast(cue, videos, limit=broadcast_limit),
        "items": items_out,
        "videos_count": len(videos or []),
    }
