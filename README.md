# 뉴스 데스크 (Auto-News)

방송 뉴스 제작을 위한 **기사 작성 · 뉴스별 큐시트(런다운) · 프롬프터 · 송출 리스트** 프로그램입니다.
인터넷이 되는 PC **1대**를 사내망 중계 서버로 세우고, 나머지 PC·태블릿·폰은 브라우저로 접속해 씁니다.
기사·큐시트·공지는 **구글 드라이브** 또는 **Supabase 클라우드 DB**와 양방향 동기화됩니다(설정에서 선택).

> **밖에서 쓰는 기자 20명** — Supabase 클라우드 DB를 쓰면 기자가 폰·노트북·GitHub Pages 웹에서
> **구글 로그인 없이 `이름 + PIN`** 만으로 기사를 쓰고, 공지를 올리고, 큐시트를 볼 수 있습니다(v1.1.0).

> **외부 의존성 0** — CDN·외부 폰트·외부 JS 라이브러리를 쓰지 않습니다. 인터넷이 막힌 사내망에서도 그대로 동작합니다.

---

## 주요 기능

### 1. 기사 작성 (기자)
- 제목, 구분(**R** 리포트 / **S** 단신 / **T** 대담 / **SB** 스팟 / 인터뷰 / 영상), 작성자, 방송 날짜
- **앵커 멘트 / 리포트 본문** 입력, **예상 소요시간 자동 계산**(공백 제외 글자 수 ÷ 초당 글자 수, 초 단위)
- **클립·영상 파일명(ID)** 칸 — CG 연동 없이 송출 서버가 매칭할 값
- 키워드·날짜·작성자·상태 검색, **긴급 속보** 표시
- 상태 흐름: **작성중 → 송고 → 데스크 승인 / 반려**(반려 사유 표시, 수정하면 다시 작성중)
- 권한: 기자는 본인 기사만 수정·삭제, **다른 기자 기사/확정 큐시트에 편성된 기사는 삭제 불가**(UI·서버 양쪽 차단)
- **사용자 역할(기자 / 관리자)**: 설정 → 사용자 관리에서 추가할 때 역할을 고르고, 목록에서 `관리자로`/`기자로` 버튼으로 바꿉니다.
  부장·데스크가 **각자 본인 이름 + PIN 으로 관리자 계정**을 쓰면 승인자·편성자 기록(`reviewed_by`, 큐시트 `updated_by`)이 사람별로 남습니다.

### 2. 뉴스별 큐시트 (데스크)
- **뉴스 프로그램 단위**로 큐시트를 따로 만듭니다. 기본 4개: `모닝와이드` · `뉴스투데이` · `뉴스라인` · `프라임뉴스`
  (설정에서 이름 변경·추가·삭제, 드라이브 공용 설정으로 모든 기기에 동기화)
- 날짜 × 뉴스별로 **아이템 담기 · 순서 이동(위/아래·끌어 놓기) · 상태 토글 · 속보 표시 · 빼기**
- 항목 상태: **대기 / 준비 / ON AIR / 완료 / SKIP**
- **누적 시작시간**과 **목표 방송시간 대비 초과/여유** 자동 표시
- **확정 → 잠금**(잠금 해제는 데스크만), 확정본은 수정·삭제 불가
- **인쇄(PDF)** 보기 — A4 런다운 표

### 3. 프롬프터 (아나운서)
- 큐시트와 **실시간 연동**(8초 주기 자동 새로고침) — 데스크가 순서를 바꾸거나 SKIP 처리하면 그대로 반영
- 큰 글씨, 글씨 크기·자동 스크롤 속도 조절, 재생/일시정지, **좌우 반전(거울)**
- 앵커 멘트/본문 구분 강조, 배지(R/S/T/SB)·속보·클립 표시
- **꼭지 바로 점프**, 단축키: `Space` 재생/일시정지, `↑/↓` 속도, `N/P` 다음/이전 꼭지, `M` 거울

### 4. 공지사항
- 데스크·기자 모두 작성, **중요 공지 상단 고정**, 작성자·시간 표시
- 본인 공지만 수정·삭제(데스크는 전체 관리), 드라이브 `notices/` 로 동기화

### 5. 송출 리스트 내보내기
- 선택한 **뉴스 큐시트** 기준으로 **JSON / CSV / XML / TXT** 다운로드
- **송출 폴더 자동 저장**: 설정에 경로(로컬 또는 `\\서버\공유`)를 넣어 두면 저장·확정 때마다
  `cuesheet_<뉴스ID>_latest.{json,csv,xml,txt}` 와 `cue_<날짜>_<뉴스ID>.*` 를 자동 갱신
- 포맷 추가는 `desktop/exporters.py` 에 어댑터 하나만 등록하면 됩니다(실제 송출 규격 분석 후 확장).

### 6. 클라우드 동기화 (v1.1.0)
- **동기화 방식 선택**: 설정 → 동기화 방식 → `Supabase 클라우드 DB` / `구글 드라이브` / `로컬 전용`
- **Supabase(PostgREST) 연동**: 외부 라이브러리 없이 `fetch`(브라우저)·`urllib`(PC)만 사용
- **사내망 중계**: 인터넷 되는 메인 PC 1대만 클라우드와 동기화(기본 12초 간격 + 저장 즉시) →
  인터넷이 없는 데스크·프롬프터·송출 PC는 그 PC(`http://내부IP:8765`)에서 같은 데이터를 그대로 봄
- **외부 직접 접속**: 폰·노트북·GitHub Pages 웹은 클라우드에 직접 붙어 `이름 + PIN` 으로 로그인
- **권한 유지**: 기자는 본인 기사·공지만 삭제, 데스크는 전체 관리(확정 큐시트 잠금 포함)
- **SQL 복사 버튼**: 설정 화면에서 테이블 생성 SQL(`supabase_schema.sql`)을 복사해 Supabase SQL Editor에 붙여넣기
- **직원용 접속 링크**: 한 번 누르면 기자 기기에 주소·키가 설정되는 링크를 만들어 전달

### 7. 운영 기능
- **사내망 중계 서버**: `0.0.0.0` 바인딩, 시작 배너·설정 화면에 `http://192.168.x.x:포트` 자동 표시
- **구글 드라이브 백업/공유**: 기사 1건 = 파일 1개(`articles/art_*.json`)라 여러 명이 동시에 써도 덮어쓰기 충돌이 없습니다.
- **방송 로고 업로드**: 헤더·프롬프터·인쇄물에 표시, 드라이브 공용 설정으로 전 기기 동기화
- **앱 내 자동 업데이트**: GitHub 릴리즈 확인 → ZIP 내려받기 → **자기 프로세스만** 종료·교체·재시작
- **오프라인 모드**: 구글 연결 없이도 이 PC 안에서 모든 기능 사용

---

## 안드로이드 앱 (APK)

폰·태블릿에서도 같은 화면을 씁니다. `docs/` 웹앱을 WebView 로 감싼 앱입니다.

- **설치**: 릴리즈의 `NewsDesk_Android_v<버전>.apk` → 폰에서 열어 설치(알 수 없는 앱 설치 허용)
- **쓰는 방법 두 가지**
  1. **사내망 PC 서버 연결** — 설정 → 휴대폰 설정 → `http://192.168.x.x:8765` 입력 → 실데이터로 사용
  2. **내장 화면(오프라인)** — 서버가 없어도 기사 작성·큐시트 열람·프롬프터를 폰 안에서 사용
- **구글 드라이브 백업** — 폰이 사내망 밖일 때 작성 내용을 내 드라이브(앱 전용 공간)에 백업/복원.
  구글 클라이언트 ID는 PC와 같은 값(데스크톱 앱 유형)을 앱 설정에 붙여 넣으면 됩니다.
- **자동 업데이트** — 앱 안 [업데이트 확인] → 새 APK 내려받기 → 안드로이드 설치 화면
- 빌드: `python3 android/build_apk.py --version 1.0.0` (JDK17 + Android SDK 필요)
  `NEWSDESK_GOOGLE_CLIENT_ID` 환경변수나 `android/oauth.properties` 로 클라이언트 ID를 넣으면
  앱에 기본값으로 들어갑니다(코드·깃에는 남지 않음).

---

## 폴더 구조

```
news-desk-app/
├─ supabase_schema.sql       Supabase 테이블 생성 SQL (docs/ 에도 같은 파일)
├─ docs/                     웹 UI (그대로 GitHub Pages 배포 가능)
│  ├─ index.html  app.js  sync.js  styles.css
│  ├─ cloud.js               Supabase 클라우드 모드(서버 없이 브라우저가 직접)
│  ├─ supabase_schema.sql    [SQL 복사] 버튼이 읽는 파일
│  ├─ prompter.html/.js/.css   프롬프터
│  ├─ print.html/.js/.css      큐시트 인쇄(PDF)
│  └─ icon.svg  manifest.webmanifest
├─ desktop/                  PC 서버 + 실행기
│  ├─ server.py              HTTP 서버 · REST API · 정적 파일 · LAN 배너
│  ├─ store.py               파일 저장소(기사/큐시트/공지/사용자/설정) · 권한
│  ├─ supabase.py            Supabase(PostgREST) 클라이언트 + 양방향 동기화
│  ├─ drive.py               구글 드라이브(OAuth) + 양방향 동기화
│  ├─ exporters.py           송출 포맷 어댑터(JSON/CSV/XML/TXT)
│  ├─ auth.py                PIN/비밀번호 해시, 세션 토큰
│  ├─ laninfo.py             사내망 IP 자동 감지
│  ├─ updater.py             GitHub 릴리즈 확인 · 교체 · 재시작
│  ├─ build_pc.py            포터블 ZIP 빌드
│  ├─ build_setup.py         Windows 설치파일(NSIS) 빌드
│  └─ oauth_client.example.json
├─ android/                  안드로이드 앱(WebView + 네이티브 OAuth/드라이브/업데이트)
├─ tests/                    단위 · API · Playwright 화면 테스트 (+ mock_supabase.py)
└─ data/                     (런타임 생성) 실제 데이터 — 깃에 올리지 않음
```

### 데이터 파일 (구글 드라이브 `NewsDesk_Shared/` 와 같은 모양)
```
data/
├─ articles/art_<id>.json          기사 1건 = 파일 1개
├─ cuesheets/cue_<날짜>_<뉴스ID>.json   뉴스별 큐시트
├─ notices/notice_<id>.json        공지
├─ users.json                      기자 명단·권한
├─ programs.json                   뉴스 프로그램 목록
├─ branding.json                   로고(선택)
├─ deleted.json                    삭제 기록(동기화용)
├─ settings.json                   이 PC 전용(관리자 비밀번호·송출 폴더) — 동기화 안 함
└─ drive_token.json                구글 토큰 — 이 PC 전용
```

---

## 실행 방법

### A. 포터블 ZIP (설치 불필요, 권장)
1. `NewsDesk_Portable_vX.zip` 압축 해제
2. `run_newsdesk.bat` 더블클릭
3. 콘솔에 표시되는 주소 확인
   ```
   이 PC에서 :  http://127.0.0.1:8765
   사내망에서:  http://192.168.0.12:8765
   ```
4. 처음 한 번 **관리자 비밀번호(4자 이상)** 를 만들고, 기자 이름+PIN(4자리)을 등록합니다.

> 포터블 패키지에는 Windows용 Python 런타임이 들어 있어 별도 설치가 필요 없습니다.

### B. Windows 설치파일
`NewsDesk_Setup_vX.exe` 실행 → 설치 → 시작 메뉴/바탕화면의 **뉴스 데스크** 실행.

### C. 소스로 직접 실행 (개발·테스트)
```bash
python3 desktop/server.py --port 8765 --no-browser
# 옵션: --data <폴더>  --docs <폴더>  --local-only(이 PC만)  --demo
```

---

## 사내망에서 같이 쓰기 (인터넷 1대 구조)

```
[인터넷 되는 PC 1대]  ── 구글 드라이브 ⇄ (동기화)
   server.py :8765
        │  사내 LAN
   ┌────┴──────────────┬───────────────┐
[데스크 PC]        [프롬프터 PC]     [태블릿·폰]
 브라우저로 접속 → 기사·큐시트·프롬프터·송출 내보내기 모두 사용
```

1. 인터넷 되는 PC에서 서버를 켭니다(기본이 사내망 공개 `0.0.0.0`).
2. **Windows 방화벽 → 고급 설정 → 인바운드 규칙 → 새 규칙 → 포트 8765(TCP) 허용**
3. 다른 PC 브라우저에서 배너에 나온 `http://<서버IP>:8765` 접속
4. 송출 서버는 서버 PC의 **지정 폴더(네트워크 공유)** 에서 `cuesheet_<뉴스ID>_latest.json` 을 읽습니다.

> 보안: 사내망 전체가 접속할 수 있으므로 **관리자 비밀번호를 반드시 바꾸고**, 기자별 PIN을 나눠 주세요.
> 외부 인터넷에 포트를 열지 마세요(공유기 포트포워딩 금지). 이 PC만 쓰려면 `--local-only`.

---

## Supabase 클라우드 DB (외부 기자 20명, 구글 로그인 없이)

기자가 **사내망 밖(폰 LTE·집 노트북·GitHub Pages 웹)** 에서도 같은 기사·큐시트·공지를 쓰게 하는 방식입니다.
구글 계정을 20명이 함께 쓰면 구글이 접속을 막기 때문에, 데이터를 무료 클라우드 DB(Supabase)로 옮기고
앱은 `이름 + PIN` 으로만 로그인합니다.

```
[외부 기자 폰·노트북·웹]  ──(https)──▶  Supabase (nd_articles · nd_cuesheets · nd_notices · nd_meta)
        (이름+PIN)                              ▲
                                                │ 12초마다·저장 즉시 양방향
                                    [인터넷 되는 메인 PC 1대] server.py :8765
                                                │  사내 LAN
                                ┌───────────────┼────────────────┐
                          [데스크 PC]     [프롬프터 PC]      [송출 PC]
```

### 1) Supabase 프로젝트 만들기 (한 번만)
1. <https://supabase.com> → 무료 프로젝트 생성(카드 등록 없음)
2. 왼쪽 **SQL Editor → New query** → `supabase_schema.sql` 전체를 붙여넣고 **RUN**
   (프로그램 설정 화면의 **[SQL 복사]** 버튼을 쓰면 그대로 붙여넣을 수 있습니다)
3. **Project Settings → API** 에서 `Project URL` 과 `anon public` 키를 복사

### 2) PC(메인 서버)에 연결
- 설정 → **동기화 방식 → Supabase 클라우드 DB** 선택 → 저장
- 설정 → **Supabase 클라우드 DB** 에 URL·anon 키 입력 → **[저장 · 연결 확인]**
  - 성공하면 바로 첫 동기화가 돌고, 이후 저장할 때마다(2초 뒤) + 12초마다 양방향으로 맞춥니다.
  - `nd_meta` 가 없다는 안내가 나오면 1)-2 의 SQL을 아직 실행하지 않은 것입니다.

### 3) 기자 폰·노트북 연결 (한 번만)
- **직원용 접속 링크**를 복사해 보내면, 기자가 그 링크를 여는 것만으로 주소·키가 설정됩니다.
  (링크를 못 쓰는 경우: 로그인 화면 → **☁️ 클라우드(Supabase)로 접속** → URL·anon 키 입력)
- 기자는 **이름 등록**(이름 + PIN 4자리) 후 로그인 → 기사 작성·공지 확인·큐시트 열람
- 안드로이드 앱도 같은 화면을 쓰므로, 앱 안에서 한 번만 설정하면 LTE에서 바로 붙습니다.

### 4) 보안·운영 메모
- **anon 키는 이 팀만의 공용 비밀번호와 같습니다.** 기자·데스크에게만 나누고, 공개 저장소·블로그·공개 메신저방에는 올리지 마세요.
  (`service_role` 키는 모든 권한을 가지므로 절대 넣지 마세요 — 프로그램이 거부합니다.)
- 사용자 구분은 데이터베이스가 아니라 **프로그램이** 합니다(익명 접속 방식). 기자는 본인 기사·공지만 삭제,
  데스크만 큐시트 편성·확정·사용자 관리. 즉 앱을 거치지 않고 API를 직접 호출하는 사람까지 막지는 못합니다.
- PIN 은 평문으로 저장하지 않습니다. 브라우저·PC 모두 **PBKDF2-HMAC-SHA256(120,000회)** 해시만 저장하고,
  PC에서 만든 계정과 웹에서 만든 계정이 서로 그대로 로그인됩니다.
- 무료 한도(2026년 기준): DB 500MB · 월 활성 사용자 50,000 — 텍스트 기사만 쓰는 뉴스 데스크에는 충분합니다.
  사용하지 않는 오래된 기사는 데스크에서 정리하거나, Supabase 표에서 `deleted=true` 행을 지우면 됩니다.
- 주소·키는 `data/settings.json`(PC)과 기기 브라우저 저장소에만 저장되며 **깃에는 들어가지 않습니다.**

### 5) 동기화 규칙
- 표 1개 = 문서 1건: `nd_articles`(기사), `nd_cuesheets`(날짜·뉴스별 큐시트), `nd_notices`(공지), `nd_meta`(사용자·뉴스 목록·로고·관리자·채널 설정)
- **최신 `updated_at` 우선**(마지막에 고친 쪽이 남음), 삭제는 기사·공지 `deleted=true` / 큐시트는 행 삭제로 알립니다.
- 각 문서의 전체 내용은 `data`(jsonb) 열에 그대로 들어 있어, 화면·권한 규칙이 드라이브 모드와 똑같이 동작합니다.

---

## 구글 드라이브 연결 (선택, 백업·공유)

1. Google Cloud Console → 프로젝트 생성 → **Google Drive API** 사용 설정
2. **OAuth 동의 화면** 구성(외부/내부) → 테스트 사용자에 사용할 계정 추가
3. **사용자 인증 정보 → OAuth 클라이언트 ID → 애플리케이션 유형: 데스크톱 앱**
4. 발급된 값으로 `desktop/oauth_client.json` 작성(깃 제외) 또는 환경변수:
   ```json
   { "installed": { "client_id": "YOUR_ID", "client_secret": "YOUR_SECRET" } }
   ```
   ```bat
   set NEWSDESK_GOOGLE_CLIENT_ID=...
   set NEWSDESK_GOOGLE_CLIENT_SECRET=...
   ```
5. 프로그램 → **설정 → 구글 드라이브 동기화 → 연결** → 열린 창에서 로그인·허용
6. 이후 저장할 때 3초 뒤 자동 업로드, 5분마다 양방향 동기화

- 스코프: `drive.file`(이 앱이 만든 파일만 접근) — `include_granted_scopes` 는 **요청하지 않습니다**(다른 앱 스코프 충돌 방지).
- 이미 만들어 둔 공유 폴더를 그대로 쓰려면 `NEWSDESK_DRIVE_SCOPE=https://www.googleapis.com/auth/drive` 로 실행하세요.
- 리프레시 토큰은 `data/drive_token.json`(로컬 전용)에만 저장됩니다.

---

## 송출 파일 규격

| 형식 | 파일 | 내용 |
|---|---|---|
| JSON | `cuesheet_<뉴스ID>_latest.json` | 전체 구조(뉴스·날짜·상태·누적·본문) |
| CSV | `cuesheet_<뉴스ID>_latest.csv` | 엑셀용(UTF-8 BOM), 뉴스/순번/시작/구분/제목/작성자/길이/상태/앵커/본문 |
| XML | `cuesheet_<뉴스ID>_latest.xml` | `<cuesheet newsId=…><item …><anchor/><body/>` |
| TXT | `cuesheet_<뉴스ID>_latest.txt` | 탭 구분 송출 리스트(`#` 주석 줄) |

같은 내용이 `cue_<날짜>_<뉴스ID>.*` 로도 저장됩니다.
실제 송출 프로그램 규격이 정해지면 `desktop/exporters.py` 에 `ExportAdapter` 를 상속해 하나 추가하고
`ADAPTERS` 에 등록하면 UI·서버 수정 없이 바로 쓸 수 있습니다.

---

## 백업 · 복구
- 데이터는 전부 `data/` 폴더의 JSON 파일입니다. 폴더째 복사하면 백업 끝.
- 구글 연결 시 드라이브가 자동 백업본 역할을 합니다.
- `settings.json`(관리자 비밀번호·송출 폴더)과 `drive_token.json` 은 PC별 값이라 동기화하지 않습니다.

---

## 테스트

```bash
python3 tests/test_units.py      # 저장소·권한·시간계산·내보내기·드라이브·Supabase 동기화·업데이트 (30개)
python3 tests/test_api.py        # 실제 서버 API 통합 + Supabase 연동 (8개)
python3 tests/e2e_playwright.py  # 폰 390×844 / PC 1440×900 화면 19단계 (Playwright)
python3 tests/e2e_cloud.py       # Supabase 클라우드 모드 13단계 (모의 PostgREST + Playwright)
```
`tests/mock_supabase.py` 는 실제 Supabase 없이 표 동작을 흉내 내는 테스트용 서버입니다
(`rest/v1/<표>` select·upsert·PATCH·DELETE, 정적 파일 서빙).
Playwright 실행에는 브라우저 라이브러리가 필요합니다(Linux 기준 `libnspr4` 등).

---

## 빌드 & 배포

```bash
# 포터블 ZIP (파이썬 런타임 포함)
python3 desktop/build_pc.py --version 1.1.0

# 개인용(로고 미리 적용) — 공개 배포물에는 절대 포함하지 않음
python3 desktop/build_pc.py --version 1.1.0 --brand-logo path/to/logo.png --personal

# Windows 설치파일 (NSIS 필요)
python3 desktop/build_setup.py --version 1.1.0
```

릴리즈 자산 이름 규칙: `NewsDesk_Portable_v<버전>.zip`, `NewsDesk_Setup_v<버전>.exe`
앱 내 업데이트는 `ju78young/Auto-News` 의 **최신 릴리즈**에서 `*Portable*.zip` 을 찾아 `app/` 폴더만 교체합니다.
(저장소가 비공개면 기자 PC에서 내려받을 수 없으므로 공개 저장소이거나 `NEWSDESK_GITHUB_TOKEN` 이 필요합니다.)

### GitHub Pages (웹 UI 미리보기) — https://ju78young.github.io/Auto-News/
`docs/` 는 서버 없이도 열리도록 만들어져 있습니다(브라우저 저장소 데모 모드).
저장소 **Settings → Pages → Branch: `main` / 폴더 `/docs`** 로 지정하면
`https://<사용자>.github.io/Auto-News/` 에서 화면을 그대로 볼 수 있습니다.
※ 비공개 저장소는 GitHub 유료 플랜에서만 Pages를 쓸 수 있고, 실사용(기사 공유·저장)은
   사내망 PC 서버 주소로 접속해야 합니다.

---

## 보안·개인정보 원칙
- 특정 방송사명·사내 IP·실제 OAuth 키는 코드·문서에 넣지 않습니다(로고도 설정 업로드 방식).
- 관리자 비밀번호는 PBKDF2-HMAC-SHA256, 기자 PIN도 해시로만 저장합니다.
- 세션 토큰은 서버 비밀키로 서명하며 12시간 후 만료됩니다.
- 로그인 실패가 반복되면 IP 단위로 잠시 차단합니다.
- 사내망 서버는 인터넷에 노출하지 마세요.

## 라이선스
MIT — `LICENSE` 참고.
