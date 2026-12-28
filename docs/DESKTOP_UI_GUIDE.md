# 방송 데스크톱 UI 설계 가이드 (DESKTOP UI GUIDE)

> UBC 뉴스 데스크 계열 PC 프로그램 — **Auto-News(뉴스 데스크)** · **LiveCG Studio(자막·CG)** ·
> **Play-Recoder(VTR·스위처)** · **Master-Control-Room(SDI 감시)** — 의 화면을 만들거나 고칠 때
> 바로 적용하는 공통 기준. v2.1.1 Auto-News 기사 작성기 개편(2026-12-24)에서 정리했고,
> 앞으로 모든 PC UI 작업의 출발점으로 쓴다.

---

## 1. 상용 NRCS · 데스크톱 에디터 조사 요약

실제 방송국 뉴스 제작 시스템(NRCS)과 모던 데스크톱 에디터가 공통으로 지키는 원칙만 추렸다.

| 제품 | 현장에서 확인되는 핵심 특징 | 우리 화면에 가져올 점 |
|---|---|---|
| **AP ENPS** | 기사 단위(story-centric) 작성. 메타데이터(슬러그·기자·길이·상태)는 상단의 얇은 줄이나 호버 정보로 두고, 기자는 본문에 집중. 런다운(큐시트)과 원고가 같은 데이터를 공유. | 메타는 상단 1~2줄 얇은 바로 압축, 제목·앵커·본문이 주인공. 기사 하나를 고치면 큐시트·프롬프터가 같은 원본을 본다. |
| **Avid iNEWS (MediaCentral)** | 키보드 중심 조작(단축키로 저장·송고·행 이동). 명령어/키 하나로 상태 전환. 원고가 길어도 스크롤·미리보기로 전체를 놓치지 않게. | `Ctrl+S 저장`, `Ctrl+Enter 승인 요청`, `Alt+P 미리보기`, `Alt+1~6 탭`, `Esc 닫기`. 하단 바로 단축키를 상시 안내. |
| **Octopus 11/12** | 조정실·저조도 환경을 고려한 다크 모드, 접고 펼칠 수 있는 패널, 리사이즈 가능한 영역. 패널을 접으면 작업 영역이 넓어진다. | 미리보기 숨기기 토글(편집기 100%), 드래그 리사이즈(본문), 다크 테마에서 입력칸·버튼 대비 확보. |
| **Dalet Galaxy / Pyramid** | 원고 중심의 단일 작업 화면. 웹·모바일과 같은 데이터로 동시 협업. 화면마다 같은 용어·같은 색 규칙. | PC·태블릿·폰이 같은 HTML/CSS를 쓰고, 상태(작성중·승인 등) 색·라벨을 화면마다 동일하게. |

**모던 데스크톱 에디터 기준(공통)**
- 2열 기본 분할: 편집기 **56~68%** / 실시간 미리보기 **32~44%**, 미리보기는 토글로 접어 **100% 집중 작성**.
- 메타데이터 레일(세로 1열 스택) 금지. 상단 얇은 헤더 바 또는 접이식 패널.
- 하단 고정 유틸리티 바: 글자 수(공백 포함/제외), 예상 소요시간, 저장 상태, 단축키 힌트를 한 줄에.
- 반응형 브레이크포인트: Desktop(≥1024px) 분할 편집 / Tablet(768~1023px) `작성 | 미리보기` 탭 / Mobile(<768px) 단일 전체 시트.

---

## 2. PC 방송 프로그램 UI 핵심 설계 원칙

### 2.1 화면 크기별 기준

| 폭 | 레이아웃 | 확인 기준 |
|---|---|---|
| **1920×1080** (조정실 모니터) | 2열 분할, 편집기 65~68% · 미리보기 32~35% (미리보기 최대 820px). 시트·목록 모두 **유동 100% 폭** | 여백이 늘어도 편집기·미리보기 비율이 유지되고, 글꼴·입력칸이 한 단계 커져 화면이 꽉 차 보인다. |
| **2560×1440** (대형 모니터·시연 화면) | 2열 분할 약 67 / 33 (미리보기 최대 1020px), **유동 100% 폭** | 좌우에 큰 회색 여백이 생기지 않고, 편집기 글꼴 20px·제목 27px·미리보기 제목 28px로 비례 확대된다. |
| **1440×900** (데스크 PC 기본) | 2열 분할 **약 64 / 36** | **스크롤 없이** 제목 + 메타 + 앵커 멘트 + 리포트 본문(10줄) + 미리보기가 하단 바 위로 전부 보인다. |
| **1280×800** (노트북·최소 지원) | 2열 분할 **약 64 / 36** | 위와 동일하게 첫 화면에 본문까지 보인다. 가로 스크롤 0. |
| **1280×720** (1920×1080 @150%) · **1366×768** | 2열 분할 유지 + **짧은 화면 압축 규칙**(`max-height:790px`) | 첫 화면에 제목 + 메타 + 앵커 멘트 + 리포트 본문이 하단 바 위로 모두 보인다. 가로 넘침 0. |
| **1536×864** (1920×1080 @125%) | 2열 분할 **약 64 / 36**, 노트북 기본 스케일 | 1280×800과 같이 첫 화면에 본문까지 보인다. |
| **1024×768~900** (작은 노트북) | 2열 분할 유지, 좁아진 편집기 폭에 맞춰 메타 4열 → 2열 | 가로 넘침 0. |
| **768~1023** (태블릿) | 단일 열 + `작성 \| 미리보기` 탭 전환 | 한 번에 한 패널만. 상단 [미리보기] 버튼도 같은 전환. |
| **<768** (폰) | 단일 시트, 편집기 아래 미리보기 | 가로 넘침 0. 핵심 버튼은 줄바꿈되어 모두 보인다. |

### 2.2 시각 위계 — Primary / Secondary

- **Primary(가장 먼저 눈에 들어와야 함)**: 제목, 앵커 멘트, 리포트 본문, 승인 요청(파랑), 저장(밝은 회색).
- **Secondary(자주 쓰지만 한 단계 낮춤)**: 상단 핵심 액션(사진=청록, CG 의뢰=보라, 미리보기=파랑 토글, 복사·이력·삭제=고스트).
- **Tertiary(시끄럽지 않게 회색톤)**: 구분·방송 날짜·기자 이름·보도유예·클립 ID·키워드·기획 메모 — 상단 2줄(4열 + 3열) 그리드, 연한 회색 배경·작은 라벨.
- 강조는 **한 화면에 2개 이하의 채도 높은 색**. 나머지는 중성 회색과 선으로 구분.
- 라벨에는 작은 선 아이콘(인라인 SVG, 24×24 viewBox, stroke 1.7~1.9)을 붙여 글자를 읽기 전에 위치를 알아채게 한다.

### 2.3 직관성 · 핵심 기능 아이콘화

- 자주 누르는 기능은 **아이콘 + 짧은 한글 라벨**을 함께 둔다. 아이콘만 두면 처음 보는 사람이 모르고, 글자만 두면 훑을 때 늦다.
  - 좋은 예: `💾 저장`(아이콘 SVG), `📨 승인 요청`, `🖼 사진`, `🎨 CG 의뢰`, `👁 미리보기`, `📋 복사`, `↶ 이력`, `🗑 삭제`.
  - 라벨은 2~4글자로 자른다: "CG 작업 의뢰" → **CG 의뢰**, "임시 저장" → **저장**, "송고 (승인 요청)" → **승인 요청**.
- 입력 구역 헤더에도 아이콘: `제목`(문서), `예상 소요시간`(시계), `앵커 멘트`(마이크), `리포트 본문`(문서), `자막·수퍼`(CC), `사진`(이미지), `긴급 속보`(번개).
- 아이콘은 **이모지 대신 일관된 선 SVG**(stroke·round)를 기본으로 한다. 색·굵기·모서리를 같은 세트에서 고른다.
- 같은 동작은 화면 어디서든 같은 아이콘·같은 이름(예: 미리보기 토글은 상단 바·미리보기 헤더·`Alt+P`가 모두 같은 동작).

### 2.4 고밀도 · 저인지부하

- "한눈에"가 먼저다. 정보를 숨기지 말고 **우선순위를 낮춰** 정리한다.
- 덜 쓰는 항목은 접거나(접이식), 작게(11.5~13.5px), 회색으로 낮춘다.
- 빈 기둥·죽은 공간을 남기지 않는다. 남는 폭은 본문·큐시트·영상 화면(16:9)에 준다.
- 숫자는 고정폭 숫자(`font-variant-numeric: tabular-nums`)로 흔들림 없이.

### 2.5 키보드 동선 · 하단 유틸리티 바

- 저장 `Ctrl/⌘+S`, 주 동작(승인 요청·송출·적용) `Ctrl/⌘+Enter`, 미리보기 `Alt+P`, 탭 `Alt+1~6`, 닫기 `Esc`.
- 하단 고정 바 한 줄: `예상 시간` · `공백 제외/포함 글자 수` · `저장 상태` · `단축키 힌트`.
- 단축키는 입력칸 안에서도 동작해야 한다(단, 조합키 없는 단일 키는 입력칸에서 무시).
- Tab 순서는 화면의 시각 순서와 같게: 제목 → 예상시간 → 구분 → 날짜 → 기자 → 엠바고 → 클립 → 키워드 → 메모 → 앵커 → 본문 → 자막 → 사진.

### 2.6 다크 모드 · 저조도 대비

- 배경 `#0a0d12~#121b2a`, 본문 `#eef3f9`, 보조 `#98a6b8`, 선 `#223044~#33425b`.
- 본문 글자 대비 4.5:1 이상, 큰 글씨·아이콘 3:1 이상. 상태색(파랑=진행, 초록=완료, 노랑=주의, 빨강=속보/위험)은 다크에서도 채도만 낮춰 유지.
- 라이트 테마에서만 흰 배경을 가정하지 않는다. 입력칸·버튼·미리보기 카드·하단 바 모두 다크 규칙을 쌍으로 정의한다.
- 초점 표시(`:focus-visible`)를 지우지 않는다 — 키보드 사용자가 현재 위치를 잃지 않게 3px 링.

### 2.7 방송 프롬프터 · 모니터 화면 기준

- **프롬프터**: 어두운 바탕(`#0a0d12`), 큰 본문 글씨(기본 46px, 폰 34px), 앵커 멘트는 앰버색 강조 막대.
  하단 컨트롤은 **높이 42px 이상 버튼 + 아이콘 + 짧은 한글 라벨**(이전·재생/일시정지·다음·속도·글씨·좌우반전·전체화면·P만 보기·맨 위로·단축키). 재생 중에는 색이 붉어지고 라벨이 "일시정지"로 바뀐다.
  컨트롤은 **한 줄** 유지(폭이 좁으면 힌트를 접고, 폰에서는 가로 스크롤 한 줄). 버튼이 본문을 덮지 않게 하단 여백을 컨트롤 높이에 맞춘다.
- **모니터·감시 화면**(SDI 멀티뷰어·LiveCG·Play-Recoder): 16:9 영상이 주인공, 컨트롤은 가장자리로. 상태는 색 + 아이콘 + 글자 3중 표시(색맹·저조도 대비). ON AIR·속보는 화면에서 가장 채도 높은 한 색만 사용.
- 프로젝터·시연 화면도 같은 기준: 글씨 최소 14px 이상, 핵심 버튼 40px 이상, 채도 높은 색은 위험/송출 상태에만.

### 2.8 큰 모니터(1920/2560+) 유동 폭·비례 확대 기준 (휑한 여백 금지)

노트북(1280~1536 CSS px)에서 맞춘 치수를 큰 모니터에 그대로 쓰면 **양옆·아래가 휑하게 빈다**. 아래 기준을 따른다.

- **좁은 max-width 금지**: 편집 시트(`#editor .sheet-body`)는 `max-width:none; width:100%`, 목록의 `main`·`.articles-grid`도 1500px 이상에서는 상한을 풀고 남는 폭은 목록·보조 패널에 준다. 1차 콘텐츠는 화면 폭의 **96~100%**를 쓴다.
- **미리보기 열은 비율 + 넉넉한 상한**: `clamp(320px, 36%, 600px)`(기본) → **1700px 이상 `clamp(420px, 34%, 820px)`** → **2200px 이상 `clamp(560px, 33%, 1020px)`**. 편집기 비율 62~68% / 미리보기 32~38%는 모든 폭에서 유지한다.
- **비례 확대 2단계**:
  - `@media (min-width: 1700px)` (1920×1080 100%): 제목 22px · 라벨 15.5px · 메타 입력 15px/44px · 본문 textarea 17px/1.55 · 앵커 min-height 208px · 본문 min-height 318px · 미리보기 제목 23px · 미리보기 본문 `--pv-scale: 1.16` · 하단 바 12.5px.
  - `@media (min-width: 2200px)` (2560×1440 100%): 제목 27px/66px · 라벨 18px · 메타 입력 17px/52px · 본문 textarea 20px/1.6 · 앵커 min-height 252px · 본문 min-height 500px · 미리보기 제목 28px · `--pv-scale: 1.32` · 하단 바 14.5px. 패딩·간격도 함께 키운다.
- **미리보기 하단 보정**: 큰 화면에서는 헤더·흐름 바가 커져 미리보기 카드가 하단 바를 넘기 쉽다. 1700px 이상 `max-height: calc(100vh - 192px)`, 2200px 이상 `calc(100vh - 232px)`로 맞춘다.
- **짧은 화면 압축**: `@media (min-width:1024px) and (max-height:790px)`에서 흐름 바·탭·메타 입력 높이를 줄이고 수치 통계 줄(`.ed-meter-stats`)을 접어 첫 화면에 본문이 들어오게 한다.
- **미리보기 글자 크기 연동**: 미리보기 본문은 `calc(var(--pv-fs) * var(--pv-scale))`로 사용자가 고른 글꼴 크기(`가-`/`가+`)를 그대로 유지하면서 큰 화면에서만 비례 확대한다.
- **검증 뷰포트**: 1280×720 · 1366×768 · 1536×864 · 1280×800 · 1440×900 · 1920×1080 · 2560×1440에서 `가로 넘침 0`, `본문 하단 ≤ 하단 바`, `미리보기 하단 ≤ 하단 바`를 Playwright로 확인하고 1920/2560 스크린샷을 남긴다.

---

## 3. 절대 금지 안티패턴

| 안티패턴 | 왜 나쁜가 | 대신 |
|---|---|---|
| **폰 UI를 늘려 놓은 1열 스택** | PC의 넓은 화면을 버리고 모든 입력칸을 세로로 쌓아 스크롤 지옥 | 2열 분할 + 상단 메타 그리드 |
| **빈 중간 기둥** | 요약 박스 하나가 260px 기둥을 차지하고 아래가 텅 빔 | 요약(예상 소요시간)은 제목 옆 슬림 박스로 |
| **편집기보다 큰 미리보기** | 미리보기가 45%를 차지해 원고 쓰는 폭이 330px로 줄어듦 | 편집기 62~68% / 미리보기 32~38% (최소 320px, 최대 600px) |
| **첫 화면에서 본문 가려짐** | 제목·메타만 보이고 정작 리포트 본문은 스크롤 한참 아래 → "기사가 안 보임" | 1280×800에서 본문 하단이 하단 바 위로 들어오게 치수 검증 |
| **텍스트만 있는 버튼** | 처음 보는 사람이 "CG 의뢰"가 눌리는 버튼인지 알기 어려움 | 아이콘 + 짧은 라벨 + hover title |
| **모든 항목을 같은 강도로** | 메타 7개가 제목·본문과 같은 크기·색이라 시선이 분산 | Primary/Secondary/Tertiary 3단 위계 |
| **아이콘만 있는 버튼** | 의미를 모름(특히 신규 사용자·현장) | 아이콘 + 2~4글자 라벨, 툴팁 |
| **다크에서 흰 입력칸** | 조정실 저조도에서 눈부심, 대비 붕괴 | 다크 입력칸·버튼·카드 쌍으로 정의 |
| **큰 모니터에서 좁은 max-width** | 2560 화면에서 시트가 1760px·본문이 600px에 묶여 양옆이 회색 벽처럼 휑하다 | 100% 유동 폭 + 1700/2200px에서 글꼴·패딩·입력칸 비례 확대 |
| **컨트롤이 여러 줄로 넘쳐 본문을 덮음** | 프롬프터·감시 화면에서 원고/영상이 가려짐 | 한 줄 고정(좁으면 힌트 접기·가로 스크롤) + 하단 여백 동기화 |

---

## 4. 재사용 체크리스트

### 첫 화면 가시 영역
- [ ] 기준 뷰포트 **1280×800 / 1440×900 / 1920×1080**에서 스크롤 0 상태로 **핵심 콘텐츠(제목 + 본문)** 가 고정 바 위까지 온전히 보이는가?
- [ ] 측정: `el.getBoundingClientRect().bottom <= utilbar.getBoundingClientRect().top` (Playwright 자동 검증)
- [ ] 가로 넘침 0: `document.documentElement.scrollWidth <= innerWidth + 1`
- [ ] 주 패널 비율: 편집 62~68% / 보조 32~38% (1920 포함)
- [ ] 요약·상태 박스가 죽은 공간을 만들지 않는가?

### 직관성 · 아이콘 · 위계
- [ ] 자주 누르는 버튼에 **아이콘 + 짧은 한글 라벨**이 있는가?
- [ ] 입력 구역 헤더에 구분 아이콘이 있는가?
- [ ] 채도 높은 색은 한 화면에 1~2개(Primary)로 제한했는가?
- [ ] 덜 쓰는 메타는 회색톤·작은 글씨로 낮췄는가?
- [ ] 아이콘 세트가 통일(stroke·round·24 viewBox)됐는가? 이모지 남용이 없는가?

### Tab 순서 · 키보드
- [ ] Tab 순서가 시각 순서와 일치하는가?
- [ ] `Ctrl/⌘+S`(저장), `Ctrl/⌘+Enter`(주 동작), `Alt+P`(미리보기), `Esc`(닫기)가 동작하는가?
- [ ] 하단 바에 글자 수·예상 시간·저장 상태·단축키 힌트가 한 줄로 있는가?
- [ ] `:focus-visible` 링이 보이는가?

### 다크 모드 대비
- [ ] 라이트/다크 모두에서 입력칸·버튼·카드·하단 바 색이 정의됐는가?
- [ ] 본문 대비 4.5:1, 큰 글씨·아이콘 3:1 이상인가?
- [ ] 상태색(파랑/초록/노랑/빨강)이 다크에서도 구분되는가?
- [ ] 다크에서도 인쇄·미리보기 종이는 항상 흰 종이인가?

### 고해상도 · 반응형
- [ ] **1920×1080 · 2560×1440**에서 시트·목록이 유동 100% 폭을 쓰고, 글꼴·입력칸이 비례 확대되어 좌우·아래가 휑하지 않은가?
- [ ] 미리보기 열 상한(1700px↑ 820px · 2200px↑ 1020px)이 편집기 비율 62~68%를 해치지 않는가?
- [ ] **1280×720(@150%) · 1366×768 · 1536×864(@125%)**에서 짧은 화면 압축이 걸려 제목·앵커·본문이 첫 화면에 보이는가?
- [ ] 1024px 부근에서 그리드가 접히고(4열→2열) 넘침이 없는가?
- [ ] 768~1023px: 태블릿 `작성 | 미리보기` 탭 전환이 되는가?
- [ ] <768px: 단일 시트, 가로 넘침 0, 핵심 버튼 모두 보이는가?
- [ ] 125%/150% OS 배율(고해상도)에서 글자·버튼이 겹치지 않는가?
- [ ] Playwright 스크린샷으로 **개편 전후 비교**를 남겼는가? (1920·2560 포함)

### 릴리즈 전
- [ ] 기존 기능 ID·바인딩 100% 유지(기능 누락 없음) — 기존 pytest 전건 통과 + 새 레이아웃 테스트 추가
- [ ] 레이아웃만 바꾸고 데이터·저장 형식·권한은 건드리지 않았다
- [ ] 사용자 화면 확인 전에는 원격 푸시·태그·릴리즈를 하지 않는다

---

## 5. v2.1.1~v2.1.2 Auto-News 적용 기록 (참고)

- 파일: `docs/index.html` · `docs/styles_v2.css` · `docs/app.js` · `docs/prompter.html` · `docs/prompter.css` · `docs/prompter.js` · `docs/demo_samples.js`
- 서버: `desktop/store.py` · `desktop/server.py` · `desktop/demo_samples.py` (예시 기사 50건 · `/api/demo/samples/seed|clear` · 정적/클라우드 모드 클라이언트 폴백)
- 측정 스크립트: `tests/make_v211_editor_shots.py` / 테스트: `tests/test_v211_editor_layout.py` · `tests/test_v212_samples_wide.py`
- 기준 수치(1280×800 · 1440×900): 편집기 63.7% / 미리보기 36.3%, 본문 하단 = 하단 바 위 10px, 미리보기 하단 ≤ 하단 바
- v2.1.2 큰 화면: 1920×1080 편집기 65.7% / 미리보기 34.3% (미리보기 633px) · 편집기 17px / 제목 22px / 미리보기 제목 23px, 2560×1440 편집기 66.7% / 미리보기 33.3% (814px) · 편집기 20px / 제목 27px / 미리보기 제목 28px. 두 화면 모두 가로 넘침 0, 본문·미리보기 하단 ≤ 하단 바.
- 예시 기사: `demo_samples.py` 50건(리포트 20·단신 17·스트레이트 7·인터뷰 2·스팟 2·대담 1·영상 1, 작성중 7·데스킹요청 12·승인완료 31) — 오늘 기본 큐시트(news1) 대표 10건 + CG 의뢰 7건. 대표 10건은 앵커 6~8줄(250~350자)·본문 11~18줄(400~600자). 화면에는 `시연` 배지 없이 일반 기사와 똑같이 보이고 통상 삭제 기능으로 지워진다.

---

## 6. v2.1.3 Auto-News 적용 기록 (참고)

- 사용자 요청: 상단 `예시 기사 넣기` 버튼을 빼고, 처음 실행할 때 예시 기사 50건을 알아서 채워 둔다.
- `docs/index.html`: 상단 `#demo-sample-seed` 버튼과 드롭다운 `[data-sample="seed"]` 제거. 설정 맨 아래(`#panel-demo-samples`)에 `예시 기사 지우기` + 현재 건수만 조용히 유지. `styles_v2.css`·`demo_samples.js`·`sync.js`·`app.js` 에 `?v=2.1.3` 캐시 버스팅.
- 서버(`desktop/store.py`): `Store.auto_seed_samples_once()` — 빈 DB(기사 0건)이고 `settings.sample_seeded_once` 가 거짓일 때만 1회 `seed_demo_samples()`(예시 50건 + 오늘 모닝와이드 큐시트 10건 + CG 의뢰 7건) 실행 후 플래그 저장. 기사가 있는 DB 는 보존하고, 지운 뒤 다시 열어도 되살아나지 않는다. `desktop/server.py` 앱 초기화에서 호출(테스트용 `NEWSDESK_NO_SAMPLE_SEED=1` 로 끔).
- 정적/클라우드/안드로이드(`docs/sync.js`): `autoSeedSamplesOnce()` — `articles.length === 0 && !meta.sample_seeded_once` 일 때만 50건을 자동 1회 채우고 플래그 저장. 정적 데모 기본 시드도 빈 기사로 시작.
- 실행기(`desktop/launcher.py`): `find_running(port, version=server.VERSION)` — `/api/health` 버전이 다르면 `/api/shutdown` → 포트 해제 대기 → 새 버전 기동. 재설치·업데이트 뒤 옛 서버가 포트를 잡아 `없는 주소입니다 (404)` 가 이어지던 문제를 없앤다.
- 테스트: `tests/test_v213_auto_samples.py` 9건 (자동 50건·1회성·기존 기사 보존·버튼 제거·버전 불일치 교체 기동). 전체 pytest 통과.


## 7. v2.1.4 Auto-News 적용 기록 (참고)

- 사용자 요청: "기사 선택 버튼이 너무 작아서 안 보이고, 드래그로도 되게 해야 되는데 안 된다" + "칸은 넓은데 빈 공간도 많고" + "화면 최적화 기능이 다른 탭에는 작동 안 했나".
- `docs/index.html` · `docs/styles_v2.css` · `docs/app.js`: 큐시트 화면을 **왼쪽 승인 기사 풀 + 가운데 촘촘한 큐시트 표 + 오른쪽 미리보기** 3단으로 재구성.
  - `＋ 기사 추가`(파란 primary, 46~58px)·기사 선택 팝업의 `이 기사로 편성`(52~66px) 버튼 확대.
  - 기사 풀 → 큐시트 행 사이 드래그 & 드롭(`API.addCueItem(pos)` 로 원하는 위치 삽입 · 파란 `#cue-drop-line` 표시선 · `편성됨` 배지 · `＋` 맨 끝 바로 넣기).
  - 큐시트 행 `⋮⋮` 핸들 드래그로 순서 변경(`persistOrder` → `saveCuesheet`) · ▲/▼ 버튼 유지.
  - 행 높이 130px대 → 60~80px대(1920 기준 ~60px), 제목 17.5px · 21.5px(2560)로 확대, 상단 머리(뉴스명·작성자·요약·BACK-TIMING) 세로 여백 압축.
- 전체 탭 넓은 화면 최적화: `main` 1500px 이상 100% 폭, 기사 목록 툴바 한 줄 정리 · CG 의뢰 2열(2560 3열) · 수신함 440/540px 보조열 · 설정 2열 보드 · 1700/2200px에서 글꼴·입력칸 비례 확대.
- `docs/sync.js`: 정적/클라우드 `addCueItem(date, news, articleId, position)` 위치 삽입 지원. 버전 2.1.4 (Android versionCode 14) · 캐시 버스팅 `?v=2.1.4`.
- 테스트: `tests/test_v214_cuesheet_dnd.py` — Playwright로 ① 기사 풀→큐시트 드롭 삽입 ② 행↔행 드래그 순서 변경 ③ 새로고침 후 영속성 ④ 큰 기사 추가/편성 버튼 클릭 ⑤ 1440/1920/2560 전 탭 넘침 0·96% 폭 사용 검증. 전체 pytest 통과.
- 스크린샷: `/workspace/downloads/an_v214_cuesheet_1920.png`, `/workspace/downloads/an_v214_cuesheet_drag.png`.

## 8. v2.1.5 Auto-News 적용 기록 (참고)

- 사용자 요청: 현장에서 쓸 **속보·긴급 교체**, 열린 화면 사이 **실시간 동기화**, 한국어 **낭독 시간 자동 계산**, **TTS 미리듣기**.
- 속보(`docs/app.js`·`docs/sync.js`·`desktop/store.py`·`desktop/server.py`): 큐시트 툴바 `🚨 속보 삽입` → 즉석 속보 카드 / 기사로 속보, 맨 위·선택 행 앞·맨 끝 삽입, 긴급 교체(자리·ON AIR 상태 유지), 빨간 `속보` 배지 + 상단 배너, 잠금·확정 큐시트에서도 데스크 응급 예외.
- 실시간: 서버 SSE `/api/events`(토큰 인증, heartbeat, 자동 재연결), 정적 데모 `BroadcastChannel('nd-events')` + `localStorage` storage 이벤트. 프롬프터·태블릿 뷰어에 `🚨 속보 반영됨`·`⚡ 큐시트 긴급 변경` 배너.
- 낭독 시간: 기본 분당 330자(5.5자/초), 설정에서 조정. 기사 작성기 예상 낭독 시간 배지, 큐시트 행별 `낭독 mm:ss` 칩, 목표 시간 대비 초과/적정/여유 표시.
- TTS(`docs/tts.js`): Web Speech API, 외부 키·패키지 없음. 기사 작성기·프롬프터 순차 낭독·큐시트 리허설, 재생/일시정지/이어듣기/정지·배속 0.8~1.3×·ko-KR 음성 선택.
- 버전 2.1.5 (Android versionCode 15) · 캐시 버스팅 `?v=2.1.5` (index·prompter·viewer의 css/js 전부).
- 테스트: `tests/test_feat2_breaking_tts.py` 신규 — 전체 pytest 통과.

## 9. v2.1.6 Auto-News 적용 기록 (참고)

- 사용자 요청: 큐시트를 **B4 인쇄지 그대로 보면서 편집**, 칸별 **방송 기호**, 큰 머리줄·KPI, **프롬프터 즉시 전환**, Windows 기동 지연 해소.
- 큐시트 2모드(`docs/app.js`·`docs/index.html`·`docs/styles_v2.css`): 상단 `기본 편집` / `B4 인쇄지 편집` 토글. 선택은 `localStorage nd.cue.mode` 에 저장(기본값 `basic` — 기존 3단 화면 유지).
- B4 인쇄지 편집: 왼쪽 승인 기사 풀(24%, 접기/펴기 `cuePoolCollapsed`) + 오른쪽 `#b4-pages.cs-scope` 시트. `print.js` 의 `headHtml`·`rowHtml`·`blankRow`·`pageHtml`(`window.NDCueSheet`)과 `print.css`·`print_v2.css` `.cs-scope` 규칙을 인쇄와 공용.
  - 셀 클릭 인라인 편집, `⋮⋮` 드래그 순서 이동, 기사 풀→행 드래그 삽입(`#b4-drop-line`), 행 두 번 클릭/✎ → `#b4-row-modal`.
  - 칸별 이모티콘·방송 기호 팝오버(`#b4-sym-pop`) 25종 — 형식/송출 · CG/그래픽 · 오디오/진행 · 비고/상태, `item.symbols` 로 저장·인쇄 표시. 편집 도구는 `.no-print`.
- 상단 머리줄 확대 + 9칸 균일 대형 KPI 바(예상 낭독 `자/분` 라벨 인라인), 선택 기사 미리보기 기본 16px(`--cue-pv-fs`, `CUE_PV_KEY`).
- 큰 `▷ 프롬프터`(`#cue-go-prompter`) · `▤ 태블릿 뷰어`(`#cue-go-viewer`) 버튼. 프롬프터는 같은 창에서 `prompter.html?date&news&autostart=1&item=` 로 즉시 전환, `docs/prompter.js`·`prompter.css` 에 `← 큐시트로` 복귀 버튼.
- `desktop/launcher.py`: 기동 시 포트 스캔을 1회 병렬 프로브(TCP 0.05s timeout 후 열린 포트만 `/api/health`)로 통합 — Windows 닫힌 포트 순차 확인(12×2×1.2s ≈ 28.8s) 제거.
- 버전 2.1.6 (Android versionCode 16) · 캐시 버스팅 `?v=2.1.6` (index·prompter·viewer·print 전부).
- 테스트: `tests/test_v216_b4_wysiwyg.py` 신규(정적 + Playwright 6단계), `test_launcher.py` 병렬 스캔 회귀 테스트 추가 — 전체 pytest 통과.

## 10. v2.1.7 Auto-News 적용 기록 (참고)

- 사용자 요청: B4 인쇄지 머리말이 왼쪽으로 치우침 → **가운데 정렬**, `제 목`/`AUDIO`/`VIDEO` 칸 글자 잘림·경계 겹침 정리.
- 머리말(`docs/print.js headHtml`·`docs/print.css`): `68mm | 1fr | 68mm` 3열 — 좌 UBC 로고, 가운데 프로그램명(gothic 스택 명시: `"Malgun Gothic", "Pretendard", "Noto Sans KR", …`) + 큐시트 제목 + `MC·TD·PD` 중앙 정렬, 우 결재란.
- `제 목` 칸: 속보 배지 + 기사 제목만. VIDEO/AUDIO/형식/상태 select·`＋` 버튼은 제거 → 열 폭 재배분(no 8 / 소요 12 / 누적 12 / 제목 93 / VIDEO 27 / AUDIO 24 / 기자 17 / 비고 28 / P 7.5 / S 8.5mm + 편집 열 9mm, 합 246.5mm).
- `VIDEO` 칸: 앵커 캐릭터 이미지 + `VCR 完/VCR` + 형식 배지(`리포트·단신·스트레이트·앵커리드`…) + 송출·현장 연결 배지(`중계차·LTE·VCR·전화·대담`, CG·자료), flex-wrap 2줄 제한.
- `AUDIO` 칸: `.audwrap` flex-wrap 으로 글자 + `MIC ON/OFF` 배치(오른쪽 잘림 0).
- B4 편집 모드 3단: 기사 풀 | `#b4-pages.cs-scope` 시트 | 우측 `선택 항목 편집` 패널(`#b4-side`). 패널 = 아나운서 2×2(`남 앵커`/`여 앵커`/`남녀 2인`/`없음` + `VCR 完 함께 표시`) · 상태(`대기·준비·ON AIR·완료·SKIP`) · 형식 · 방송 아이콘 4그룹(중계차 `ob`·LTE `lte` 추가) · `행 편집…`/`선택 해제`. 왼쪽 편집 열 `.b4-gut` 에 `⋮⋮`·`✎`·상태 배지(`data-b4-act="status-cycle"`). 팝오버(`#b4-sym-pop`)는 제거.
- 28줄/장 유지(`--rowh 9.85mm`·머리말 여백 조정), `@media print` 에서 편집 요소 전부 숨김.
- `desktop/store.py _cue_snapshot_item`: 큐시트 저장 시 사용자가 고른 형식(`CUE_FORMATS`)을 기사 종류로 되돌리던 버그 수정.
- 버전 2.1.7 (Android versionCode 17) · 캐시 버스팅 `?v=2.1.7` (index·prompter·viewer·print 전부).
- 테스트: `tests/test_v216_b4_wysiwyg.py` 새 패널 UX·레이아웃 회귀(머리말 중심좌표·제목 가시 폭·잘림 0·인쇄 편집요소 0) 갱신 — 전체 pytest 통과.

## 11. v2.1.8 Auto-News 적용 기록 (참고)

- 사용자 요청: Auto-News(뉴스데스크)에서 **E-VCR(Play-Recoder) 서버의 클립 목록을 조회해 큐시트 항목별로 사전 지정**하고, 비워 둔 항목은 **빈 슬롯**으로 E-VCR 에 넘겨 E-VCR 에서 채우게 한다. (`Play-Recoder` 저장소는 수정하지 않음 — 연동 규약은 `docs/EVCR_BRIDGE.md`.)
- `desktop/evcr_bridge.py`(신규): `GET {E-VCR}/api/clips` 조회(`fetch_clips`)·응답 정규화(`normalize_clip` — `id/name/path/duration_s` 별칭 허용)·큐시트 저장값 정리(`clean_cue_clip` — 비면 `None`)·집계(`summarize`).
- `desktop/store.py`: `DEFAULT_SETTINGS["evcr"] = {server_url:"", timeout_sec:3, cache_sec:30}` · 설정 저장/공개(`settings_public.evcr`) · 항목 필드 `evcr_clip`/`evcr_slot` 보존(`_normalize_cue`·`_cue_snapshot_item`·`_cue_custom_item`·`save_cuesheet`·`cuesheet_script`) · `set_item_evcr_clip()`.
- `desktop/server.py`: `GET /api/evcr/clips`(프록시·캐시 30초·`?refresh=1`, 미설정 `unconfigured`·실패 `offline`+캐시 폴백, 항상 200 JSON) · `POST /api/cuesheets/<date>/<news>/items/<item>/evcr-clip`(데스크).
- `desktop/exporters.py render_evcr_payload`: 항목별 `slot_status`(`assigned`/`empty`) · `evcr_clip`(객체/`null`) · `summary {total, assigned, empty}` 추가(기존 필드 유지). `docs/sync.js` 정적 데모 엔진·`renderExport('evcr')` 도 같은 규칙으로 맞춤.
- `docs/index.html`: 설정 탭 `#panel-evcr`(서버 주소·연결 테스트/새로고침·상태 칩·클립 미리보기) · `#evcr-modal`(검색·목록·사전 지정·`빈 슬롯으로 두기`·수동 클립명).
- `docs/app.js`: 기본 편집 행 `clipbadge`(`빈 슬롯 · 클립 지정` / `클립명`) · B4 우측 패널 `E-VCR 클립` 구역(`data-b4s="evcr-pick"` / `"evcr-clear"`) · `openEvcrPicker`/`renderEvcrPicker`/`assignEvcrClip` · 내보내기 토스트에 `사전 지정 N건 · 빈 슬롯 M건`.
- `docs/styles_v2.css`: `.clipbadge`·`.b4s-evcr-*`·`.evcr-*` + 다크 테마 규칙.
- 버전 2.1.8 (Android versionCode 18) · 캐시 버스팅 `?v=2.1.8` (index·prompter·viewer·print 전부).
- 테스트: `tests/test_v218_evcr_bridge.py` 신규(정적 · 가짜 E-VCR HTTP 서버 API · 오프라인 폴백 · Playwright 스크린샷 `an_evcr_settings.png`·`an_evcr_b4_panel.png`(+dark)·`an_evcr_picker.png`·`an_evcr_picker_offline.png`) — 전체 pytest 통과.

## 12. v2.1.9 Auto-News 적용 기록 (참고)

- 사용자 요청: "오토뉴스 최적화한번하자" → 카드 선택 `⚡ 1단계: 체감 속도·경량화(gzip·ETag·DB 인덱스·icon.svg·debounce·실명 제거)` + "큐시트작성 하는데. 마우스오른쪽버튼 안먹어 삭제. 추가 버튼같은거".
- 1단계 최적화(`desktop/server.py`·`desktop/local_cache.py`·`docs/app.js`·`docs/icon.svg`): 정적 자산·JSON 응답 `gzip`(>=1 KB, `Accept-Encoding: gzip` 협상, SSE `/api/events`·PNG·ZIP 등 비압축 MIME 제외 — 전송량 `app.js` −75% · `styles_v2.css` −81% · `index.html` −77%) · 정적 파일 `ETag`/`If-None-Match` → `304`(`Cache-Control: no-cache`, `Vary: Accept-Encoding`) · SQLite `idx_docs_kind`·`idx_docs_kind_updated`·`idx_docs_updated`·`idx_docs_rev` 4개(`IF NOT EXISTS`, 기존 DB에도 추가) · `icon.svg` 경량화(300 KB → 14.6 KB, −95%) · 공용 `debounce()` 로 검색·필터·미리보기·방송시간 계산 `input` 8곳 묶음 · 테스트 표본의 실명을 중립 이름으로 교체.
- 우클릭 컨텍스트 메뉴(`docs/app.js` `bindContextMenu`·`openCtxMenu`·`contextItemsFor`): `#nd-ctx-menu` 하나를 뷰포트 안으로 클램프해 띄우고 바깥 클릭·`Escape`·스크롤·창 blur 시 닫음(키보드 포커스 이동). 기본 편집·B4 큐시트 행(빈 줄 위/아래·복제·위/아래 이동·SKIP·기사 선택·행 상세·기사 수정·E-VCR 클립·삭제) · 큐시트 빈 여백(되돌리기·빈 줄·기사 추가·비기사 항목·새 기사·저장·새로고침·B4 인쇄 미리보기) · 기사 풀 · 기사함 · CG 의뢰 카드 · 수신함 · 공지 · 알림 · 기획 카드 · 화면 공통 빠른 메뉴. 입력칸·`contenteditable`·글자 드래그 선택은 브라우저 기본 메뉴 유지.
- PD/TD 큐시트 편의 5종: `Ctrl+Z`/`Ctrl+Y` 실행 취소·다시 실행(`CUE_UNDO_MAX = 25`) · 단축키 `Alt+↑/↓`·`Ctrl+D`·`Delete`·`Ctrl+S`(입력칸·모달 열림 시 비활성) · `SKIP(보류)` 비파괴 플래그(`item.skipped` — 상태 `SKIP` 와 별개로 누적 시작·실방송 시간·BACK-TIMING·초과/여유 계산에서 제외, 인쇄·프롬프터·뷰어·내보내기 반영) · 왼쪽 기사 풀 `.pk-used` `편성됨` 배지(편성 즉시 반영, 미편성 기사를 위로) · `#cue-delta-bar` 상단 고정 시간 오차 바(`+MM:SS 초과` 빨강 · `-MM:SS 여유` 파랑 · `딱 맞음` 초록, `SKIP N건 제외`·`되돌리기` 버튼).
- 버전 2.1.9 (Android versionCode 19) · 캐시 버스팅 `?v=2.1.9` (index·prompter·viewer·print 전부).
- 테스트: `tests/test_v219_optimize_ux.py` 신규(gzip·ETag/304·인덱스·debounce·우클릭 메뉴·단축키·SKIP·오차 바·편성됨 배지) — 전체 pytest 통과.

## 13. v2.2.0 Auto-News 적용 기록 (참고)

- 사용자 요청: "Ai 활용해서 문단이나 키워드 등. 검색하면 나와야해"(→ `Ollama 우선 + FTS5 자동 폴백`) · "CG실 작업의뢰. 절차돛다시 한번 손보고 / 기자가 기사작성후 CG의뢰서를 보내기 편하게 알림도.뜨고" · "CG. 담당자가 로그인시 큐시트낮작업의뢰서 같은게 한눈에 보기편하게" · "큐시트도 손봐. 불편하더라 넘기는. 방식이 / 좋은방법 없나"(→ `3가지 전부: 좌우 분할 원클릭(→)/더블클릭 + 삽입선 드래그 + 다중 체크 일괄 편성`).
- **AI 문단·의미 검색(`desktop/ai_search.py` 신규 · `desktop/local_cache.py` · `desktop/server.py`)**: `article_index`(기사 메타·본문·앵커·키워드·작성자·방송일) + `article_fts`(SQLite **FTS5**, `tokenize='trigram'` 우선·미지원 시 `unicode61`) + `article_embeddings`(PK `article_id, content_hash, model`; `doc_vec`·`para_vecs` JSON) · 기사 저장/수정/삭제 때 증분 동기화, 인덱스·FTS 표가 비어 있거나 어긋나면 자동 전체 재구축 · `OllamaClient`는 `GET /api/tags`(도달·모델 확인) + `POST /api/embed`(배치, 실패 시 `/api/embeddings`) · 설정 `ai`(`enabled`·`ollama_url` 기본 `http://127.0.0.1:11434`·`model` 기본 `bge-m3`·`timeout_sec` 기본 1.5초, 0.2~10) · `GET /api/articles/search/smart?q=&mode=auto|ai|fts&limit=`는 가중 하이브리드(의미 0.65 + FTS 0.35), 문단 스니펫 `<mark>` 강조(HTML 이스케이프), 점수·`matched_fields`(`title`·`anchor`·`body`·`keywords`·`author`·`date`·`semantic`) 반환. Ollama가 꺼져 있거나 모델이 없으면 **`engine: "fts5"`로 솔직하게 자동 폴백**(`ai.used=false`, `ai.reachable`, `ai.error` 포함). `GET /api/ai/status`는 도달 여부·모델·인덱스·임베딩 수·토크나이저를 사실대로 보고. 프론트(`docs/index.html`·`app.js`·`styles_v2.css`): 검색창 `✨ AI·문단` 토글 + 엔진 배지(`AI 연결됨` / `스마트 FTS5 검색`), 히트 카드 아래 `.acard-snippet` 문단 스니펫·일치 필드·점수 칩.
- **CG 의뢰 절차 개편(`desktop/store.py`·`docs/app.js`·`sync.js`)**: `CG_STATUSES = 요청 → 작업중 → 완료 → 확인`(옛 `제작중`→`작업중`, `보류`→`요청` 별칭 정규화) · `revision_note`/`revision_log`(요청자 `revision`·CG `reply`, 확인 뒤 메모는 `요청`으로 재의뢰) · `확인`은 `완료` 뒤에만(요청자·관리자, 아니면 409 `not_completed`) · SSE 양방향 알림 종류 `cg_started`·`cg_completed`·`cg_confirmed`·`cg_revision_requested` · 기사 저장·송고 직후 비차단 토스트 `#cg-prompt-toast`("방금 저장한 기사에 필요한 CG 작업이 있나요?" — `CG 의뢰서 바로 보내기`/`건너뛰기`/`오늘 다시 묻지 않기`) → 제목·기자·방송일·본문 발췌·자막·첨부가 채워진 `#cg-modal` · 기사·큐시트 행 우클릭 `CG 의뢰…`도 같은 `openCgModalForArticleData`.
- **CG 담당자 전용 첫 화면**: 새 역할 `cg`("CG 담당", `cg.view`·`cg.create`·`cg.work`·`articles.view`·`cues.view`·`prompter.open`·`viewer.open`) · `cg` 역할로 로그인하면 `#view-cghome`(CG 홈 대시보드)로 바로 진입 · KPI 4칸(`신규 요청`·`작업중`·`완료`·`방송 임박(오늘)`, 클릭 필터) · 왼쪽 `.cgh-card` 의뢰 큐(긴급도·방송 시각 정렬, 1클릭 `작업 시작`/`완료 처리`·`수정 메모`) · 오른쪽 `#cgh-cue-list` 오늘 방송 큐시트 요약(읽기 전용, CG 배지 항목 클릭 → 연결 의뢰 선택) · 상단 내비로 기사·큐시트 열람 가능.
- **큐시트 기사 넘기기 3종**: 왼쪽 기사 풀에 체크박스(`.pk-check`)·`→` 버튼(`.pk-ins`) 추가(원클릭·카드 더블클릭 → 선택한 줄 바로 아래에 팝업 없이 편성) · 드래그 중 `#cue-drop-line` 파란 삽입선으로 자리 표시 후 그 인덱스에 편성 · 여러 건 체크 → 화면 하단 고정 `.pick-batch`("선택 N건 큐시트에 넣기", `POST /api/cuesheets/<날짜>/<뉴스>/items/batch`, 한 번의 저장·한 번의 `Ctrl+Z`) · 기본 편집 모드 왼쪽 풀은 `position: sticky`·내부 스크롤로 화면에 붙어 있음.
- 버전 2.2.0 (Android versionCode 20) · 캐시 버스팅 `?v=2.2.0` (index·prompter·viewer·print 전부).
- 테스트: `tests/test_v220_ai_cg_cuesheet.py` 신규(FTS5 한국어 문단 검색·스니펫·XSS 이스케이프·오프라인 폴백 · Mock Ollama 하이브리드 랭킹·임베딩 캐시 적중 · CG 4단계 전이·권한·수정 메모·SSE · 일괄 편성 API · Playwright E2E 4종과 스크린샷 `an_v220_ai_search.png`·`an_v220_cg_dashboard.png`·`an_v220_cuesheet_transfer.png`·`an_v220_cg_prompt_toast.png`) — 전체 pytest 통과.
