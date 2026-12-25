# E-VCR(Play-Recoder) 연계 규약 — v2.1.8

Auto-News 뉴스데스크의 큐시트에서 **E-VCR(Play-Recoder)** 에 등록된 클립을 항목별로 미리 지정하고,
`evcr-playlist/1.0` 재생목록으로 내보내는 경계 규약입니다.
지정하지 않은 항목은 **빈 슬롯**으로 전달되어 E-VCR 쪽에서 채울 수 있습니다.
(Play-Recoder 저장소는 이 규약을 읽어서 구현합니다. Auto-News 쪽은 이 문서와 내보내기만 담당합니다.)

---

## 1. 설정 (Auto-News `설정` 탭 → `E-VCR 클립 연동`)

| 항목 | 저장 위치 | 설명 |
|---|---|---|
| `evcr.server_url` | `data/settings.json` | E-VCR 서버 주소. 예: `http://E-VCR-서버IP:8780` (스킴 생략 시 `http://` 자동) |
| `evcr.timeout_sec` | 〃 | 조회 타임아웃(1~15초, 기본 3) |
| `evcr.cache_sec` | 〃 | 클립 목록 캐시 TTL(5~300초, 기본 30) |

* 주소는 저장소에 하드코딩하지 않습니다(사내 IP는 설정 화면·설정 파일에만).
* `[연결 테스트 / 클립 목록 새로고침]` 버튼은 입력한 주소를 저장한 뒤 `GET /api/evcr/clips?refresh=1` 을 호출합니다.

---

## 2. E-VCR 쪽이 제공해야 할 API — `GET {E-VCR 서버}/api/clips`

Auto-News 백엔드가 설정된 주소의 `/api/clips` 를 조회합니다(브라우저가 아니라 Auto-News 서버가 호출하므로 CORS 불필요).

### 기대 응답 (200, `application/json`)

```json
{
  "clips": [
    {
      "id": "VTR-0921",
      "name": "1225_기상특보_VTR",
      "path": "D:\\VTR\\2026\\12\\VTR-0921.mxf",
      "duration_s": 95
    },
    {
      "id": "VTR-0922",
      "name": "1225_수도권_눈",
      "path": "D:\\VTR\\2026\\12\\VTR-0922.mxf",
      "duration_s": 132
    }
  ]
}
```

* 루트가 배열(`[...]`)이거나 `{ "items": [...] }` · `{ "list": [...] }` · `{ "data": [...] }` 여도 읽습니다.
* 필드 별칭 허용:
  * `id` ← `clip_id` · `clipId` · `uid` · `key`
  * `name` ← `title` · `filename` · `file_name` · `label`
  * `path` ← `file` · `filepath` · `file_path` · `uri` · `url`
  * `duration_s` ← `duration_sec` · `duration` · `length_s` · `length` · `sec`
* `id`·`name` 이 둘 다 비면 그 항목은 버립니다. 이름이 비면 `id` 로 대신합니다.
* 오류 시: HTTP 4xx/5xx 또는 연결 거부 → Auto-News 가 `status: "offline"` 으로 받아 안내 메시지를 표시합니다(앱은 깨지지 않음).

---

## 3. Auto-News 프록시 — `GET /api/evcr/clips` (로그인 필요)

쿼리 `?refresh=1` 이면 캐시를 건너뛰고 새로 조회합니다. **항상 200 JSON** 으로 상태를 돌려줍니다.

### 연결됨

```json
{
  "ok": true,
  "status": "connected",
  "server_url": "http://E-VCR-서버IP:8780",
  "count": 2,
  "cached": false,
  "fetched_at": "2026-12-25T12:30:00+09:00",
  "message": "연결됨 · 클립 2개",
  "clips": [
    { "id": "VTR-0921", "name": "1225_기상특보_VTR", "path": "D:\\VTR\\2026\\12\\VTR-0921.mxf", "duration_s": 95 }
  ]
}
```

### 미설정 (`server_url` 빈 값)

```json
{ "ok": false, "status": "unconfigured", "server_url": "", "count": 0, "cached": false,
  "fetched_at": "", "clips": [],
  "message": "E-VCR 서버 주소가 설정되지 않았습니다. 설정 탭에서 주소를 입력하세요." }
```

### 오프라인 (연결 실패 · 타임아웃 · 응답 오류)

```json
{ "ok": false, "status": "offline", "server_url": "http://E-VCR-서버IP:8780",
  "count": 2, "cached": true, "fetched_at": "2026-12-25T12:30:00+09:00",
  "clips": [ { "id": "VTR-0921", "name": "1225_기상특보_VTR", "path": "…", "duration_s": 95 } ],
  "message": "E-VCR 서버에 연결할 수 없습니다: … · 마지막으로 불러온 클립 2개를 보여 줍니다." }
```

* 같은 주소로 이전에 받아 둔 클립이 있으면 `cached: true` 로 함께 돌려줍니다. 없으면 `clips: []`.

---

## 4. 큐시트 항목의 클립 사전 지정 — `evcr_clip`

`data/cuesheets/cue_<날짜>_<뉴스>.json` 의 각 항목(items[])이 가집니다.

```json
{
  "id": "it_ab12cd34",
  "title": "기상특보",
  "order": 3,
  "clip_id": "",
  "evcr_clip": {
    "id": "VTR-0921",
    "name": "1225_기상특보_VTR",
    "path": "D:\\VTR\\2026\\12\\VTR-0921.mxf",
    "duration_s": 95,
    "status": "assigned"
  },
  "evcr_slot": "assigned"
}
```

* **비워 둔 항목(빈 슬롯)**: `"evcr_clip": null`, `"evcr_slot": "empty"`.
* **수동 클립명 입력**(E-VCR 서버 미연결·오프라인에서도 가능):
  `{ "id": "", "name": "수동 클립명", "path": "", "duration_s": 0, "status": "assigned", "manual": true }`
* `clip_id`(기존 MaxNine·소니 XML 의 `<video1>`)와 `evcr_clip` 은 별개입니다. `title_match_key` 규칙도 그대로 유지됩니다.

### 지정·비우기 API (데스크)

```
POST /api/cuesheets/<YYYY-MM-DD>/<뉴스ID>/items/<항목ID>/evcr-clip
Content-Type: application/json

지정:  { "clip": { "id": "VTR-0921", "name": "1225_기상특보_VTR", "path": "…", "duration_s": 95 } }
수동:  { "clip": { "name": "1225_프라임뉴스_기상특보_VTR0921", "manual": true } }
비우기: { "clip": null }
```

응답: `{ "cuesheet": { …큐시트 전체… } }` (다른 큐시트 편집 API와 같은 모양)

---

## 5. 내보내기 — `evcr-playlist/1.0`

* `GET /api/cuesheets/<날짜>/<뉴스>/export?format=evcr` → 파일 다운로드(`evcr_playlist_<YYYYMMDD>_<뉴스ID>.json`)
* `GET /api/hooks/evcr?date=<날짜>&news=<뉴스ID>` → 같은 JSON (로그인 필요)
* 큐시트 `⋯ 더보기 → E-VCR 재생목록 내보내기 (JSON)` → 다운로드 + 사전 지정/빈 슬롯 개수 토스트

```json
{
  "format": "evcr-playlist/1.0",
  "kind": "evcr_playlist",
  "date": "2026-12-25",
  "news_id": "news1",
  "news_name": "모닝와이드",
  "title": "정오 종합뉴스",
  "status": "draft",
  "generated_at": "2026-12-25T12:30:00+09:00",
  "item_count": 2,
  "summary": { "total": 2, "assigned": 1, "empty": 1 },
  "items": [
    {
      "order": 1,
      "article_id": "art_001",
      "title": "기상특보",
      "clip_id": "",
      "duration_sec": 95,
      "item_type": "리포트",
      "status": "대기",
      "title_match_key": "기상특보",
      "start_sec": 0,
      "start_text": "00:00",
      "fmt": "리포트",
      "custom": false,
      "float": false,
      "break": false,
      "slot_status": "assigned",
      "evcr_clip": {
        "id": "VTR-0921",
        "name": "1225_기상특보_VTR",
        "path": "D:\\VTR\\2026\\12\\VTR-0921.mxf",
        "duration_s": 95,
        "status": "assigned"
      }
    },
    {
      "order": 2,
      "article_id": "art_002",
      "title": "수도권 눈",
      "clip_id": "",
      "duration_sec": 60,
      "item_type": "단신",
      "status": "대기",
      "title_match_key": "수도권_눈",
      "start_sec": 95,
      "start_text": "01:35",
      "fmt": "단신",
      "custom": false,
      "float": false,
      "break": false,
      "slot_status": "empty",
      "evcr_clip": null
    }
  ]
}
```

### 항목별 필드 요약

| 필드 | 값 | 의미 |
|---|---|---|
| `slot_status` | `"assigned"` / `"empty"` | 클립이 사전 지정됨 / 비어 있음(빈 슬롯) |
| `evcr_clip` | 객체 / `null` | 지정 시 `{id, name, path, duration_s, status:"assigned"}`(+ 수동이면 `manual:true`), 미지정 시 `null` |
| `title_match_key` | 문자열 | 기존 규칙 — 클립 미지정 시 E-VCR 가 파일명 매칭 힌트로 활용 |
| `summary` | `{total, assigned, empty}` | 큐시트 전체 집계 (기존 필드 하위 호환 유지) |

### E-VCR 쪽 처리 권장

1. `slot_status == "assigned"` → `evcr_clip.path`/`id` 로 클립을 재생 목록에 그대로 넣는다.
2. `slot_status == "empty"` → 빈 슬롯으로 두고, `title_match_key` 로 파일명이 같은 완성 영상을 찾아 채운다.
3. `evcr_clip.manual == true` → 서버 클립 ID 가 아닌 이름만 지정된 것 — E-VCR 에서 이름으로 매칭한다.
