-- =============================================================
--  뉴스 데스크 — Supabase 클라우드 DB 테이블 (v1.2.0)
-- =============================================================
--  사용 방법
--   1) https://supabase.com 에서 무료 프로젝트를 만듭니다.
--   2) 왼쪽 메뉴 SQL Editor → New query → 이 파일 내용을 모두 붙여 넣고 RUN.
--   3) Project Settings → API 에서
--        · Project URL          (예: https://abcdefghijkl.supabase.co)
--        · anon public API key  (eyJhbGci... 로 시작하는 긴 문자열)
--      두 값을 프로그램의 [설정 → 동기화 방식 → Supabase 클라우드 DB] 에 넣습니다.
--      (service_role 키는 절대 넣지 마세요. 그 키는 모든 권한을 가집니다.)
--
--  보안 안내
--   * 이 앱은 구글 로그인 없이 `이름 + PIN` 만으로 쓰도록 만들었기 때문에,
--     테이블 접근 권한은 anon 키를 가진 사람에게 열려 있습니다(아래 정책).
--     즉 anon 키는 '우리 팀 공용 비밀번호'와 같습니다. 기자·데스크에게만 나눠 주세요.
--   * 기사/공지의 '본인 글만 삭제' 같은 권한 규칙은 프로그램이 지키며,
--     데이터베이스 차원의 사용자 구분은 하지 않습니다(익명 접속 방식).
--   * anon 키는 공개 저장소·블로그·메신저 공개방에 올리지 마세요.
-- =============================================================

create table if not exists public.nd_articles (
  id           text primary key,
  title        text,
  category     text,
  status       text,
  author       text,
  clip_id      text,
  anchor_ment  text,
  body         text,
  duration_sec integer default 0,
  breaking     boolean default false,
  updated_at   timestamptz default now(),
  deleted      boolean default false,
  data         jsonb
);

create table if not exists public.nd_cuesheets (
  id         text primary key,          -- '<날짜>_<뉴스ID>'  예: 2026-12-10_news2
  news_id    text,
  news_date  date,
  locked     boolean default false,
  updated_at timestamptz default now(),
  data       jsonb
);

create table if not exists public.nd_notices (
  id         text primary key,
  title      text,
  body       text,
  author     text,
  pinned     boolean default false,
  updated_at timestamptz default now(),
  deleted    boolean default false,
  data       jsonb
);

create table if not exists public.nd_meta (
  key        text primary key,          -- users / programs / branding / admin / settings / locks
  updated_at timestamptz default now(),
  data       jsonb
);

-- v1.2.0: 기획 보드·취재 배차(날짜별 1행)
create table if not exists public.nd_plans (
  id         text primary key,          -- 날짜(YYYY-MM-DD)
  news_date  date,
  updated_at timestamptz default now(),
  data       jsonb
);

-- v2.1: CG실 작업 의뢰(의뢰 1건 = 행 1개)
create table if not exists public.nd_cg_requests (
  id         text primary key,
  title      text,
  status     text,
  article_id text,
  updated_at timestamptz default now(),
  data       jsonb
);

-- 동기화 속도용 인덱스
create index if not exists nd_articles_updated_idx on public.nd_articles (updated_at);
create index if not exists nd_notices_updated_idx  on public.nd_notices  (updated_at);
create index if not exists nd_cuesheets_date_idx   on public.nd_cuesheets (news_date, news_id);
create index if not exists nd_cuesheets_updated_idx on public.nd_cuesheets (updated_at);
create index if not exists nd_plans_updated_idx    on public.nd_plans    (updated_at);
create index if not exists nd_cg_requests_updated_idx on public.nd_cg_requests (updated_at);

-- -------------------------------------------------------------
--  접근 권한 (anon 키 = 기자용 키)
-- -------------------------------------------------------------
alter table public.nd_articles  enable row level security;
alter table public.nd_cuesheets enable row level security;
alter table public.nd_notices   enable row level security;
alter table public.nd_meta      enable row level security;
alter table public.nd_plans     enable row level security;
alter table public.nd_cg_requests enable row level security;

grant usage on schema public to anon, authenticated;
grant select, insert, update, delete on public.nd_articles  to anon, authenticated;
grant select, insert, update, delete on public.nd_cuesheets to anon, authenticated;
grant select, insert, update, delete on public.nd_notices   to anon, authenticated;
grant select, insert, update, delete on public.nd_meta      to anon, authenticated;
grant select, insert, update, delete on public.nd_plans     to anon, authenticated;
grant select, insert, update, delete on public.nd_cg_requests to anon, authenticated;

drop policy if exists nd_articles_all on public.nd_articles;
create policy nd_articles_all on public.nd_articles
  for all to anon, authenticated using (true) with check (true);

drop policy if exists nd_cuesheets_all on public.nd_cuesheets;
create policy nd_cuesheets_all on public.nd_cuesheets
  for all to anon, authenticated using (true) with check (true);

drop policy if exists nd_notices_all on public.nd_notices;
create policy nd_notices_all on public.nd_notices
  for all to anon, authenticated using (true) with check (true);

drop policy if exists nd_meta_all on public.nd_meta;
create policy nd_meta_all on public.nd_meta
  for all to anon, authenticated using (true) with check (true);

drop policy if exists nd_plans_all on public.nd_plans;
create policy nd_plans_all on public.nd_plans
  for all to anon, authenticated using (true) with check (true);

drop policy if exists nd_cg_requests_all on public.nd_cg_requests;
create policy nd_cg_requests_all on public.nd_cg_requests
  for all to anon, authenticated using (true) with check (true);

-- 확인: 아래 두 줄은 각각 0 을 돌려주면 정상입니다(테이블이 만들어짐).
-- select count(*) from public.nd_articles;
-- select count(*) from public.nd_meta;
