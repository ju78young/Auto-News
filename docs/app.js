/* 뉴스 데스크 — 화면 로직 (프레임워크 없음) */
(function () {
  'use strict';

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const H = () => window.ND.helpers;
  const esc = (t) => H().esc(t);
  const mmss = (s) => H().mmss(s);
  const STATUS_LABEL = { draft: '작성중', submitted: '송고', approved: '승인', rejected: '반려' };
  const ITEM_STATUS = ['대기', '준비', 'ON AIR', '완료', 'SKIP'];
  const TYPE_OPTIONS = ['리포트', '단신', '스트레이트', '전화', '중계', '자막', '대담', '스팟', '인터뷰', '영상', '기타'];
  const CUE_FORMAT_OPTIONS = ['', '리포트', '단신', '스트레이트', '앵커리드', '전화', '중계', '자막', '대담', '인터뷰', '스팟', '영상'];

  let API = null;
  let cloudRefreshTimer = null;
  /* v2.1.6 — 큐시트 화면 모드: 'basic'(기본 3단 편집, 기본값) / 'b4'(B4 인쇄지 편집). 선택은 localStorage 에 남긴다 */
  const CUE_MODE_KEY = 'nd.cue.mode';
  function cueModeFromStorage() {
    try { return localStorage.getItem(CUE_MODE_KEY) === 'b4' ? 'b4' : 'basic'; } catch (e) { return 'basic'; }
  }

  const S = {
    status: null, me: null, view: 'articles',
    filters: { q: '', status: '', type: '', date: '' },
    articles: [], articlesLoaded: false,
    cueDate: todayStr(), cue: null, programs: [], news: null, cueSummaries: [],
    planDate: todayStr(), plan: null,
    pickQ: '', pickStatus: 'approved', pickList: [],
    notices: [], users: [], settings: null, branding: {}, cloud: null,
    editing: null, edNew: false, noticeEditing: null, updateInfo: null,
    edLock: null, edLockTimer: null,
    dragId: null,
    // v2.0
    icons: null, templates: [], roles: [], inbox: [], archive: [], permissions: [],
    selArticleId: null, selItemId: null, artCache: {}, revCache: {},
    edTab: 'tv', edRevisions: [], edHistId: null,
    ubcStatus: null, bt: null, btTimer: null, archiveOpen: false,
    // v2.0.2 — 아이콘 선택 · 기사 선택 팝업
    iconItemId: null, iconDraft: new Set(), iconDraftFloat: false,
    iconCtx: 'all', iconPrevCtx: null, iconDraftMic: null, anchorVcr: false,
    apMode: null, apItemId: null, apQ: '', apStatus: '', apType: '', apList: [], apUsed: new Set(), apSeq: 0,
    // v2.0.2 UX — 기사 작성 미리보기·저장 여부·기사 선택 상세 미리보기
    edBaseline: '', apDetail: null,
    // v2.1 — 사진 첨부 · CG 작업 의뢰 · 알림함 · E-VCR
    edAttachments: [], edAttBusy: false, cgByArticle: {},
    cg: [], cgCounts: { all: 0, '요청': 0, '작업중': 0, '완료': 0, '확인': 0 },
    cgFilter: { q: '', status: '', air_date: '' },
    cgRefAtts: [], cgEditingId: null, cgHighlight: null,
    notifications: [], notifUnread: 0, notifSeen: {}, notifBooted: false, notifTimer: null, notifOpen: false,
    // v2.2 — 속보 삽입·온에어 긴급 교체 · 실시간 동기화 · TTS 미리듣기
    brk: { mode: 'insert', src: 'instant', articleId: null, article: null, articles: [], q: '', status: 'approved' },
    brkTimer: null, evUnsub: null, evTimer: null, liveTimer: null, lastBreakingSeq: null,
    ttsCue: null, ttsIndex: -1, ttsEditor: null,
    // v2.1.6 — 큐시트 2모드(기본 편집 / B4 인쇄지 편집) · 기사 풀 접기 · 기호 팝오버 · 행 편집 모달
    // v2.1.7 — B4 편집은 시트+우측 '선택 항목 편집' 패널(cueB4Sel) · 패널 접기(cueSideCollapsed)
    cueMode: cueModeFromStorage(),
    cueB4Sel: null, cueB4Row: null, deepItem: '', cuePoolCollapsed: false, cueSideCollapsed: false,
    // v2.2.4 — 유튜브 다시보기 링크 모달·채널 RSS 추천
    ytLink: null, ytSuggest: null,
    // v2.1.8 — E-VCR(Play-Recoder) 클립 목록·선택 모달
    evcr: { loaded: false, status: 'unconfigured', clips: [], count: 0, message: '', fetchedAt: '', serverUrl: '' },
    evcrItemId: null, evcrQ: '',
    // v2.2.0 — 큐시트 실행 취소/재실행(시트별 메모리 스택, 최대 25) · 우클릭 컨텍스트 메뉴
    cueUndo: [], cueRedo: [], cueUndoSheet: '', ctxMenu: null,
    // v2.2 — AI·문단 검색(Ollama+FTS5) · CG 홈 대시보드 · 저장 직후 CG 의뢰 알림 · 큐시트 원클릭/일괄 편성
    aiSearchOn: true, aiEngine: '', aiStatus: null, articleSeq: 0,
    cgPrompt: { article: null, timer: null },
    cgHome: { filter: '', q: '', requests: [], counts: {}, cue: null, cueDate: '', cueNews: '',
              cueSummaries: [], selReq: null, selItem: null, loading: false },
    cgNote: { id: null, requesterSide: false },
    pickSel: new Set(), cghTimer: null,
    // v2.2.1 — 기사 풀 선택 미리보기 · 제작진 명단 · 큐시트 복제 · CG 기본 템플릿 항목
    pickPreviewId: null, crewPresets: [], crewDraft: [], cgItems: [],
    cgTplTemplates: [
      { kind: 'subtitle1', label: '하단 자막 (1줄)', type: '자막', fields: [['text', '자막 내용', 'input']] },
      { kind: 'subtitle2', label: '하단 자막 (2줄)', type: '자막', fields: [['line1', '첫 줄', 'input'], ['line2', '둘째 줄', 'input']] },
      { kind: 'sync', label: '씽크 자막', type: '자막', fields: [['who', '화자 (예: 시민)', 'input'], ['text', '씽크 멘트', 'textarea']] },
      { kind: 'name', label: '네임 자막', type: '자막', fields: [['name', '이름', 'input'], ['title', '직함 · 소속', 'input']] },
      { kind: 'name_sync', label: '네임 + 씽크 자막', type: '자막', fields: [['name', '이름', 'input'], ['title', '직함 · 소속', 'input'], ['text', '씽크 멘트', 'textarea']] },
      { kind: 'title', label: '타이틀 / 코너명', type: '그래픽', fields: [['title', '제목', 'input'], ['sub', '부제 (선택)', 'input']] },
      { kind: 'keyword', label: '강조 / 핵심 키워드', type: '자막', fields: [['text', '키워드', 'input'], ['note', '설명 (선택)', 'input']] },
      { kind: 'chart', label: '그래픽 / 도표·수치', type: '도표', fields: [['title', '표 제목', 'input'], ['data', '항목 · 수치 (줄바꿈으로 구분)', 'textarea']] },
      { kind: 'map', label: '지도 / 위치 안내', type: '그래픽', fields: [['place', '장소', 'input'], ['detail', '설명 (선택)', 'input']] },
      { kind: 'source', label: '출처 / 자료화면 표기', type: '자막', fields: [['text', '출처 표기 (예: 자료화면 · UBC)', 'input']] },
      { kind: 'custom', label: '직접 입력 (자유 형식)', type: '기타', fields: [['title', '제목', 'input'], ['detail', '내용', 'textarea']] },
    ],
  };
  const isDesk = () => {
    const role = (S.me || {}).role || '';
    if (role === 'admin') return true;
    const perms = (S.me && S.me.perms) || [];
    return perms.includes('cue.edit') || (role === 'desk' && !Array.isArray(S.me.perms));
  };
  const can = (perm) => isAdmin() || ((S.me && S.me.perms) || []).includes(perm);
  const canExport = () => ['admin', 'desk', 'editor'].includes((S.me || {}).role || '');
  // v2.2.1 — 터치 기기에서만 기사 풀의 [＋] 버튼을 보여 준다(데스크톱은 더블클릭·드래그)
  const TOUCH_UI = (() => { try { return window.matchMedia('(hover: none), (pointer: coarse)').matches; } catch (e) { return false; } })();
  const roleLabelOf = (role) => {
    const r = S.roles.find(x => x.key === role);
    if (r) return r.label;
    return { admin: '관리자', desk: '데스크', reporter: '기자', editor: '편집/송출', anchor: '앵커/PD', viewer: '보기 전용' }[role] || role || '';
  };
  const pad2 = (n) => String(n).padStart(2, '0');
  const splitList = (v, sep) => String(v || '').split(sep || /[,\s#]+/).map(x => x.trim().replace(/^#/, '')).filter(Boolean);
  /* v2.2.0 — 고빈도 input(검색·필터·미리보기·방송시간 계산)을 한 번에 묶어 DOM 재렌더를 줄이는 공용 debounce */
  function debounce(fn, ms) {
    let timer = null;
    function wrapped(...args) {
      clearTimeout(timer);
      timer = setTimeout(() => { timer = null; fn.apply(this, args); }, Math.max(0, Number(ms) || 0));
    }
    wrapped.cancel = () => { clearTimeout(timer); timer = null; };
    return wrapped;
  }

  function todayStr() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function addDays(dateStr, n) {
    const d = new Date(dateStr + 'T00:00:00');
    d.setDate(d.getDate() + n);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function hhmm(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    const now = new Date();
    const same = d.toDateString() === now.toDateString();
    const t = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    return same ? t : (d.getMonth() + 1) + '/' + d.getDate() + ' ' + t;
  }
  const isAdmin = () => (S.me || {}).role === 'admin';
  /* v2.2 — CG 의뢰 상태 별칭: 옛 저장본('제작중'·'보류')도 새 4단계로 읽는다 */
  const CG_STATUS_LIST = ['요청', '작업중', '완료', '확인'];
  const CG_LEGACY_STATUS = { '제작중': '작업중', '보류': '요청' };
  const normCgStatus = (s) => (CG_STATUS_LIST.includes(s) ? s : (CG_LEGACY_STATUS[s] || '요청'));
  const isCgRole = () => ((S.me || {}).role || '') === 'cg';
  const currentNews = () => S.news || (S.programs[0] || {}).id || '';
  const newsName = (id) => { const p = S.programs.find(x => x.id === id); return p ? p.name : ''; };

  /* ─────────────────────────── 공통 UI ─────────────────────────── */
  let toastTimer = null;
  function toast(msg) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
  }
  function confirmBox(text, okLabel) {
    return new Promise((resolve) => {
      const m = $('#modal');
      $('#modal-text').textContent = text;
      $('#modal-ok').textContent = okLabel || '확인';
      m.classList.remove('hidden');
      const done = (v) => { m.classList.add('hidden'); cleanup(); resolve(v); };
      const ok = () => done(true);
      const cancel = () => done(false);
      const onBackdrop = (e) => { if (e.target === m) done(false); };
      function cleanup() {
        $('#modal-ok').removeEventListener('click', ok);
        $('#modal-cancel').removeEventListener('click', cancel);
        m.removeEventListener('click', onBackdrop);
      }
      $('#modal-ok').addEventListener('click', ok);
      $('#modal-cancel').addEventListener('click', cancel);
      m.addEventListener('click', onBackdrop);
    });
  }
  function guard(fn) {
    return async (...args) => {
      try { return await fn(...args); }
      catch (e) {
        if (e && e.status === 401) { await signOut(true); toast('다시 로그인해 주세요.'); return; }
        toast((e && e.message) || '오류가 발생했습니다.');
        console.warn(e);
      }
    };
  }

  /* ───────────── v2.0.2 라이트 / 다크 테마 (조정실 고대비) ───────────── */
  const THEME_KEY = 'nd.theme';
  function currentTheme() {
    try { return localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light'; } catch (e) { return 'light'; }
  }
  function applyTheme(theme, save) {
    const val = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', val);
    if (document.body) document.body.setAttribute('data-theme', val);
    $$('#theme-seg button[data-theme-set]').forEach(b => b.classList.toggle('on', b.dataset.themeSet === val));
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', val === 'dark' ? '#070c15' : '#111827');
    if (save) { try { localStorage.setItem(THEME_KEY, val); } catch (e) {} }
  }
  function bindTheme() {
    applyTheme(currentTheme(), false);
    const seg = $('#theme-seg');
    if (!seg) return;
    seg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-theme-set]');
      if (!b) return;
      applyTheme(b.dataset.themeSet, true);
    });
  }

  /* ───────────── v2.0.2 UX — 긴 원고 읽기용 미리보기 글자 크기·줄 간격 ───────────── */
  const PV_KEY = 'nd.pv.prefs';
  let PV = { fs: 14, lh: 1.7 };
  try {
    const raw = JSON.parse(localStorage.getItem(PV_KEY) || 'null');
    if (raw) {
      PV.fs = Math.max(11, Math.min(28, Number(raw.fs) || 14));
      PV.lh = Math.max(1.2, Math.min(2.8, Number(raw.lh) || 1.7));
    }
  } catch (e) { /* 기본값 */ }
  function pvClamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function applyPreviewPrefs(save) {
    document.documentElement.style.setProperty('--pv-fs', PV.fs + 'px');
    document.documentElement.style.setProperty('--pv-lh', String(PV.lh));
    $$('[data-pv-val]').forEach(el => { el.textContent = PV.fs + 'px · ' + PV.lh.toFixed(1); });
    if (save) { try { localStorage.setItem(PV_KEY, JSON.stringify(PV)); } catch (e) {} }
  }
  /* v2.1.6 — 큐시트 오른쪽 '선택 기사 미리보기' 기본 글씨 16px(기사 작성기 미리보기와 따로 저장) */
  const CUE_PV_KEY = 'nd.pv.cue';
  let CUE_PV = { fs: 16, lh: 1.7 };
  try {
    const raw = JSON.parse(localStorage.getItem(CUE_PV_KEY) || 'null');
    if (raw) {
      CUE_PV.fs = Math.max(12, Math.min(30, Number(raw.fs) || 16));
      CUE_PV.lh = Math.max(1.2, Math.min(2.8, Number(raw.lh) || 1.7));
    }
  } catch (e) { /* 기본값 16px */ }
  function applyCuePreviewPrefs(save) {
    document.documentElement.style.setProperty('--cue-pv-fs', CUE_PV.fs + 'px');
    document.documentElement.style.setProperty('--cue-pv-lh', String(CUE_PV.lh));
    $$('#cue-preview-card [data-pv-val]').forEach(el => { el.textContent = CUE_PV.fs + 'px · ' + CUE_PV.lh.toFixed(1); });
    if (save) { try { localStorage.setItem(CUE_PV_KEY, JSON.stringify(CUE_PV)); } catch (e) {} }
  }
  function bindPreviewTools() {
    applyPreviewPrefs(false);
    applyCuePreviewPrefs(false);
    document.addEventListener('click', (e) => {
      const b = e.target.closest('[data-pv-act]');
      if (!b) return;
      const act = b.dataset.pvAct;
      if (b.closest('#cue-preview-card')) {
        if (act === 'font-inc') CUE_PV.fs = pvClamp(CUE_PV.fs + 1, 12, 30);
        else if (act === 'font-dec') CUE_PV.fs = pvClamp(CUE_PV.fs - 1, 12, 30);
        else if (act === 'lh-inc') CUE_PV.lh = Math.round(pvClamp(CUE_PV.lh + 0.1, 1.2, 2.8) * 10) / 10;
        else if (act === 'lh-dec') CUE_PV.lh = Math.round(pvClamp(CUE_PV.lh - 0.1, 1.2, 2.8) * 10) / 10;
        applyCuePreviewPrefs(true);
        return;
      }
      if (act === 'font-inc') PV.fs = pvClamp(PV.fs + 1, 11, 28);
      else if (act === 'font-dec') PV.fs = pvClamp(PV.fs - 1, 11, 28);
      else if (act === 'lh-inc') PV.lh = Math.round(pvClamp(PV.lh + 0.1, 1.2, 2.8) * 10) / 10;
      else if (act === 'lh-dec') PV.lh = Math.round(pvClamp(PV.lh - 0.1, 1.2, 2.8) * 10) / 10;
      applyPreviewPrefs(true);
    });
  }

  /* ───────────── v2.1.1 기사 작성기 — 미리보기 숨기기·태블릿 작성/미리보기 전환 ───────────── */
  const PVH_KEY = 'nd.edpv.hidden';
  let pvHidden = false;
  try { pvHidden = localStorage.getItem(PVH_KEY) === '1'; } catch (e) { pvHidden = false; }
  function isTabletPv() {
    try { return window.matchMedia('(min-width: 768px) and (max-width: 1023px)').matches; } catch (e) { return false; }
  }
  function editorPvShown() {
    const wrap = $('#ed-tv-wrap');
    if (!wrap) return true;
    if (isTabletPv()) return wrap.classList.contains('pv-tab-preview');
    return !pvHidden;
  }
  function applyPreviewVisibility() {
    const wrap = $('#ed-tv-wrap');
    if (!wrap) return;
    wrap.classList.toggle('pv-hidden', !!pvHidden);
    const shown = editorPvShown();
    const btn = $('#ed-pv-toggle');
    if (btn) {
      btn.setAttribute('aria-pressed', shown ? 'true' : 'false');
      btn.title = (shown ? '미리보기 숨기기' : '미리보기 보이기') + ' (Alt+P)';
      const use = btn.querySelector('use');
      if (use) use.setAttribute('href', shown ? '#i-eye' : '#i-eye-off');
    }
    const hide = $('#ed-pv-hide');
    if (hide) hide.title = (isTabletPv() ? '작성 화면으로' : '미리보기 숨기기') + ' (Alt+P)';
    const tabPrev = wrap.classList.contains('pv-tab-preview');
    $$('#ed-viewseg button[data-vtab]').forEach(b => {
      b.classList.toggle('on', b.dataset.vtab === 'preview' ? tabPrev : !tabPrev);
    });
  }
  function setPreviewShown(show) {
    const wrap = $('#ed-tv-wrap');
    if (!wrap) return;
    if (isTabletPv()) {
      wrap.classList.toggle('pv-tab-preview', !!show);
    } else {
      pvHidden = !show;
      try { localStorage.setItem(PVH_KEY, pvHidden ? '1' : '0'); } catch (e) { /* 저장 못해도 이번엔 동작 */ }
    }
    applyPreviewVisibility();
  }
  function togglePreview() { setPreviewShown(!editorPvShown()); }
  function resetEditorView() {
    const wrap = $('#ed-tv-wrap');
    if (wrap) wrap.classList.remove('pv-tab-preview');
    applyPreviewVisibility();
  }
  window.addEventListener('resize', () => {
    if ($('#editor') && !$('#editor').classList.contains('hidden')) applyPreviewVisibility();
  });

  /* 기사 복사 — 제목·구분·기자·앵커 멘트·본문·자막·키워드를 한 번에 텍스트로 */
  function copyTextToClipboard(text) {
    window.__NDLastCopied = text;
    const fallback = () => {
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed'; ta.style.left = '-9999px'; ta.style.top = '0';
        document.body.appendChild(ta); ta.focus(); ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        return ok;
      } catch (e) { return false; }
    };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        return navigator.clipboard.writeText(text).then(() => true).catch(() => fallback());
      }
    } catch (e) { /* fallback */ }
    return Promise.resolve(fallback());
  }
  function articleCopyText(src) {
    const s = src || {};
    const out = [];
    out.push('[제목] ' + (s.title || ''));
    const meta = [];
    if (s.type) meta.push('구분 ' + s.type);
    if (s.air_date) meta.push('방송일 ' + s.air_date);
    if (s.author) meta.push('기자 ' + s.author);
    if (s.breaking) meta.push('속보');
    if (s.embargo_at) meta.push('엠바고 ' + embargoText(s.embargo_at));
    if (s.clip_id) meta.push('클립 ' + s.clip_id);
    if (meta.length) out.push('[' + meta.join(' · ') + ']');
    out.push('');
    out.push('[앵커 멘트]');
    out.push(String(s.anchor || '').trim() ? String(s.anchor) : '(없음)');
    out.push('');
    out.push('[리포트 본문]');
    out.push(String(s.body || '').trim() ? String(s.body) : '(없음)');
    const subs = Array.isArray(s.subtitles) ? s.subtitles
      : String(s.subtitles || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    if (subs.length) {
      out.push('');
      out.push('[자막·수퍼]');
      subs.forEach((x, i) => out.push((i + 1) + '. ' + x));
    }
    const keys = Array.isArray(s.keywords) ? s.keywords : splitList(s.keywords);
    if (keys.length) { out.push(''); out.push('[키워드] ' + keys.join(', ')); }
    return out.join('\n');
  }

  /* ─────────────────────────── 시작 ─────────────────────────── */
  async function boot() {
    await window.ND.readyPromise;
    API = window.ND;
    bindGlobal();
    await loadPublicUsers();
    await refreshStatus();
    await loadBranding();
    if (API.mode === 'demo') {
      const foot = document.querySelector('.login-foot');
      if (foot && !document.querySelector('.demo-hint')) {
        const p = document.createElement('p');
        p.className = 'hint tiny demo-hint';
        p.style.gridColumn = '1 / -1';
        p.textContent = '정적 데모 — 기자: 김기자 / 1234, 박기자 / 1234 · 데스크: 0000 (서버에 연결하면 실제 데이터로 동작)';
        foot.after(p);
      }
    }
    if (API.onCloudChange) {
      API.onCloudChange(() => {
        clearTimeout(cloudRefreshTimer);
        cloudRefreshTimer = setTimeout(async () => {
          if (!S.me) return;
          await loadArticles();
          if (S.view === 'notices') await loadNotices();
          if (S.view === 'cuesheet') await loadCue();
          if (S.view === 'cgrequests') await loadCgRequests();
          if (S.view === 'planning') await loadPlan();
          if (S.view === 'inbox') await loadInbox();
          if (S.view === 'settings') { await loadSettings(); }
        }, 400);
      });
    }
    if (API.me) await enterApp();
    else showLogin();
  }

  async function loadIcons() {
    if (!API.icons) { S.icons = null; return; }
    try { S.icons = await API.icons(); } catch (e) { S.icons = null; }
    renderPalette();
  }

  async function loadRoles() {
    if (!API.listRoles) return;
    try { const r = await API.listRoles(); S.roles = r.roles || []; S.permissions = r.permissions || []; } catch (e) { S.roles = []; }
    renderNewUserPerms();
  }

  function defaultPermsForRole(role) {
    const r = S.roles.find(x => x.key === role);
    if (!r) return [];
    if (role === 'admin') return (S.permissions || []).map(p => p.key);
    return r.perms || [];
  }
  function permsGridHtml(selected) {
    const set = new Set(selected || []);
    return (S.permissions || []).map(p =>
      `<label class="${set.has(p.key) ? 'on' : ''}"><input type="checkbox" value="${esc(p.key)}" ${set.has(p.key) ? 'checked' : ''}>${esc(p.label)}</label>`).join('')
      || '<span class="hint tiny">권한 목록을 불러오는 중…</span>';
  }
  function renderNewUserPerms() {
    const box = $('#user-perms-new');
    if (!box) return;
    const role = ($('#user-role-new') || {}).value || 'reporter';
    box.innerHTML = permsGridHtml(defaultPermsForRole(role));
  }
  function selectedPermsFrom(box) {
    return $$('input[type="checkbox"]:checked', box).map(el => el.value);
  }

  async function loadTemplates() {
    // v2.2.3 — API.listTemplates(서버·데모 공통)를 부른다. 없거나 실패하면 멈춘 문구 대신 안내를 보여 준다
    if (!API.listTemplates) { S.templates = []; renderTemplateMenu('템플릿 기능을 사용할 수 없습니다.'); return; }
    try {
      const list = await API.listTemplates();
      S.templates = Array.isArray(list) ? list : [];
      renderTemplateMenu();
    } catch (e) {
      S.templates = [];
      renderTemplateMenu('템플릿을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.');
    }
  }

  function updateNavToday() {
    const el = $('#nav-today');
    if (!el) return;
    const d = S.cueDate || todayStr();
    const wd = ['일', '월', '화', '수', '목', '금', '토'][new Date(d + 'T00:00:00').getDay()] || '';
    el.textContent = `${d.replace(/-/g, '. ')}. (${wd}) · ${newsName(currentNews()) || '뉴스'}`;
    const q = '?date=' + encodeURIComponent(d) + '&news=' + encodeURIComponent(currentNews() || '');
    const np = $('#nav-prompter'); if (np) np.href = 'prompter.html' + q;
    const nv = $('#nav-viewer'); if (nv) nv.href = 'viewer.html' + q;
  }

 async function loadPublicUsers() {
    try {
      const r = await API.publicUsers();
      const dl = $('#user-names');
      dl.innerHTML = (r.users || []).map(u => `<option value="${esc(u.name)}"></option>`).join('');
      if (!r.admin_configured) $('#setup-box').classList.remove('hidden');
      else $('#setup-box').classList.add('hidden');
    } catch (e) { /* 무시 */ }
  }

  function renderServerRole() {
    const host = String(location.hostname || '').toLowerCase();
    const port = String(location.port || '');
    const cur = host + (port && port !== '80' && port !== '443' ? ':' + port : '');
    let cfg = '';
    try { cfg = String(((S.status && S.status.settings) || {}).main_server || (S.settings && S.settings.main_server) || '').trim(); } catch (e) {}
    const norm = (h) => String(h || '').toLowerCase().replace(/^https?:\/\//, '').replace(/\/.*$/, '').replace(/:(80|443)$/, '');
    const localHost = ['127.0.0.1', 'localhost', '::1', '[::1]'].includes(host);
    const isMain = API.mode === 'server' && (localHost || (cfg && (norm(cfg) === norm(cur) || norm(cfg).split(':')[0] === host)));
    const text = isMain ? '🟢 메인 서버' : '🔵 원격 접속 → 메인 서버';
    const cls = 'server-role ' + (isMain ? 'main' : 'remote');
    const chip = $('#server-role-chip');
    if (chip) { chip.textContent = text; chip.className = 'chip ' + cls; chip.title = isMain ? '이 화면이 전산실 메인 서버입니다.' : ('원격 접속입니다' + (cfg ? ' · 메인 서버 ' + cfg : '')); }
    const b2 = $('#main-server-badge-settings');
    if (b2) { b2.textContent = text; b2.className = 'chip ' + cls; }
    const inp = $('#set-main-server');
    if (inp && document.activeElement !== inp) inp.value = cfg;
  }

  async function refreshStatus() {
    try {
      S.status = await API.status();
    } catch (e) {
      S.status = null;
    }
    const mode = API.mode === 'demo' ? 'demo' : (S.status && S.status.mode) || 'local';
    const chip = $('#login-mode-chip');
    const chip2 = $('#mode-chip');
    const isFile = location.protocol === 'file:';
    const isCloud = mode === 'cloud' || mode === 'supabase';
    const label = mode === 'drive' ? '구글 동기화'
      : isCloud ? '클라우드 동기화'
      : mode === 'demo' ? (isFile ? '내장 모드' : '데모') : '사내망 로컬';
    const cls = mode === 'drive' ? 'mode-drive' : isCloud ? 'mode-cloud'
      : mode === 'demo' ? 'mode-demo' : 'mode-local';
    [chip, chip2].forEach(el => { if (el) { el.textContent = label; el.className = 'chip ' + cls; } });
    const ver = (S.status && S.status.version) || '2.2.5';
    if ($('#app-ver')) $('#app-ver').textContent = 'v' + ver;
    if ($('#server-chip')) {
      const okServer = API.mode === 'server';
      const sc = $('#server-chip');
      sc.textContent = okServer ? '● 사내 서버 · 정상' : (API.mode === 'demo' ? '● 정적 데모' : '● 클라우드');
      sc.className = 'chip ' + (okServer ? 'live' : 'blue');
    }
    if ($('#cache-chip')) {
      const cache = S.status && S.status.cache;
      const cc = $('#cache-chip');
      if (cache && cache.enabled) {
        cc.textContent = '로컬 캐시 ' + (cache.docs || 0) + '건' + (cache.interval_sec ? ' · ' + cache.interval_sec + '초' : '');
        cc.className = 'chip blue';
      } else if (cache) {
        cc.textContent = '로컬 캐시 꺼짐'; cc.className = 'chip';
      } else { cc.textContent = '로컬 캐시'; cc.className = 'chip blue'; }
    }
    updateNavToday();
    const lan = (S.status && S.status.server && S.status.server.lan) || {};
    const url = lan.primary_lan_url || '';
    if ($('#login-lan')) $('#login-lan').textContent = API.mode === 'demo' ? '정적 데모' : (lan.local_url || '');
    if ($('#lan-url')) $('#lan-url').textContent = url ? '사내망 주소 ' + url : (API.mode === 'demo' ? '데모 모드' : '');
    if ($('#sync-state')) {
      const s = (S.status && S.status.sync && S.status.sync.last_sync) || '';
      const cloudLast = (S.status && S.status.supabase && S.status.supabase.last_sync) || '';
      $('#sync-state').textContent = mode === 'drive' ? ('드라이브 동기화 ' + (s ? hhmm(s) : '대기'))
        : isCloud ? ('클라우드 동기화 ' + (cloudLast ? hhmm(cloudLast) : '대기')) : '';
    }
    if ($('#cloud-login-open') && window.NDCloudFactory) {
      const hasCfg = !!NDCloudFactory.readConfig();
      $('#cloud-login-open').classList.toggle('hidden', mode === 'server' || hasCfg);
      const st = $('#cloud-login-state');
      if (st) {
        st.classList.toggle('hidden', !hasCfg);
        st.className = 'chip mode-cloud' + (hasCfg ? '' : ' hidden');
        st.textContent = hasCfg ? '클라우드 접속 설정됨' : '';
      }
    }
    const fileMode = location.protocol === 'file:';
    if ($('#lan-primary')) $('#lan-primary').textContent = fileMode ? '내장 화면(오프라인)' : (url || lan.local_url || '-');
    if ($('#lan-primary-rep')) $('#lan-primary-rep').textContent = fileMode ? '내장 화면(오프라인)' : (url || lan.local_url || '-');
    if ($('#lan-all')) {
      $('#lan-all').innerHTML = (lan.lan_urls || []).map((u, i) => `<li>${i === 0 ? '▶ ' : '· '}${esc(u)}</li>`).join('');
    }
    renderServerPanel();
    renderServerRole();
    const st0 = S.status && S.status.stats;
    if ($('#sample-count')) $('#sample-count').textContent = (st0 && st0.samples != null) ? `현재 ${st0.samples}건` : '';
    if ($('#demo-count')) $('#demo-count').textContent = (st0 && st0.demo_articles != null) ? `현재 ${st0.demo_articles}건` : '';
  }

  /* ─────────── 서버 상태 · 사내망 접속(설정 탭) ─────────── */
  function uptimeText(startedIso) {
    if (!startedIso) return '';
    const t = Date.parse(startedIso);
    if (!t) return '';
    const mins = Math.max(0, Math.floor((Date.now() - t) / 60000));
    if (mins < 1) return '방금 시작';
    if (mins < 60) return mins + '분째 실행 중';
    return Math.floor(mins / 60) + '시간 ' + (mins % 60) + '분째 실행 중';
  }

  function renderServerPanel() {
    if (!$('#srv-state')) return;
    const s = S.status;
    const st = (s && s.server) || null;
    const isServer = API.mode === 'server';
    const local = !!(s && s.local_client);
    const dot = $('#srv-dot');
    if (dot) dot.classList.toggle('off', !st);
    if ($('#srv-state')) $('#srv-state').textContent = st ? '서버 실행 중' : '서버에 연결되지 않았습니다';
    if ($('#srv-meta')) {
      if (st) {
        const mt = { drive: '구글 드라이브 동기화', supabase: '클라우드(Supabase) 동기화', local: '이 PC에만 저장' }[s.sync_mode] || '';
        $('#srv-meta').textContent = [`포트 ${st.port}`, mt, st.started_at ? '시작 ' + hhmm(st.started_at) : '', uptimeText(st.started_at)]
          .filter(Boolean).join(' · ');
      } else {
        $('#srv-meta').textContent = '이 PC에서 [뉴스 데스크]를 다시 실행하면 서버가 다시 켜집니다.';
      }
    }
    if ($('#srv-shutdown')) $('#srv-shutdown').classList.toggle('hidden', !(isServer && local && st));
    if ($('#srv-open-app')) {
      const canOpen = !!(s && s.can_open_window);
      $('#srv-open-app').classList.toggle('hidden', !(isServer && canOpen));
      $('#srv-open-app').disabled = !st;
    }
    if ($('#srv-open-web')) $('#srv-open-web').disabled = !st;
    if ($('#lan-copy')) $('#lan-copy').disabled = !st;
    if ($('#srv-rep-meta')) {
      $('#srv-rep-meta').textContent = st ? [`포트 ${st.port}`, uptimeText(st.started_at)].filter(Boolean).join(' · ') : '';
    }
  }

  async function renderStartup() {
    const wrap = $('#srv-startup-wrap');
    if (!wrap || API.mode !== 'server') return;
    try {
      const s = await API.startupState();
      const local = !!(S.status && S.status.local_client);
      wrap.classList.toggle('hidden', !(s.supported && local));
      if ($('#srv-startup')) $('#srv-startup').checked = !!s.enabled;
    } catch (e) {
      wrap.classList.add('hidden');
    }
  }

  async function loadBranding() {
    try { S.branding = await API.getBranding(); } catch (e) { S.branding = {}; }
    applyBranding();
  }
  function applyBranding() {
    const data = S.branding && S.branding.logo_data;
    $$('.logo').forEach(el => {
      if (!data) {
        el.classList.add('has-img'); el.textContent = '';
        el.innerHTML = '<img class="logo-tile" alt="UBC 울산방송" src="assets/ubc_logo.png">';
        return;
      }
      const onLight = !!el.closest('.login-brand');
      el.classList.add('has-img');
      el.innerHTML = `<img class="logo-img${onLight ? ' on-light' : ''}" alt="로고" src="${data}">`;
    });
    // 흰 로고/검은 로고 자동 판별(밝은 배경에서는 자동 반전)
    const img = $('.logo-img');
    if (img) {
      img.onload = () => {
        try {
          const c = document.createElement('canvas');
          c.width = 40; c.height = 40;
          const ctx = c.getContext('2d');
          ctx.drawImage(img, 0, 0, 40, 40);
          const px = ctx.getImageData(0, 0, 40, 40).data;
          let sum = 0, n = 0;
          for (let i = 0; i < px.length; i += 4) {
            if (px[i + 3] > 40) { sum += 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2]; n++; }
          }
          const tone = n && sum / n > 140 ? 'light' : 'dark';
          document.body.dataset.logoTone = tone;
        } catch (e) { /* 캔버스 불가 시 무시 */ }
      };
    }
    if ($('#logo-preview')) {
      $('#logo-preview').innerHTML = data
        ? `<img class="logo-img on-light" src="${data}" alt="현재 로고"><span class="hint tiny">${esc(S.branding.logo_name || '')}</span>`
        : '<img class="logo-tile" src="assets/ubc_logo.png" alt="UBC"><span class="hint tiny">기본 UBC 울산방송 로고 (설정에서 다른 로고로 바꿀 수 있음)</span>';
    }
  }

  function showLogin() {
    S.me = null;
    $('#app').classList.add('hidden');
    $('#login').classList.remove('hidden');
    $('#who').textContent = '';
  }

  function applyRoleUi() {
    const tabs = {
      articles: can('articles.view') || can('article.create'),
      cuesheet: can('cues.view'),
      cghome: can('cg.view'),
      cgrequests: can('cg.view'),
      planning: can('planning.view'),
      inbox: can('inbox.view'),
      notices: can('notice.own') || can('articles.view'),
      settings: isAdmin() || can('settings.view'),
    };
    $$('#mainnav button[data-view]').forEach(b => {
      const v = b.dataset.view;
      if (v in tabs) b.classList.toggle('hidden', !tabs[v]);
    });
    $$('.admin-only').forEach(el => el.classList.toggle('hidden', !isAdmin()));
    const np = $('#nav-prompter'); if (np) np.classList.toggle('hidden', !(can('prompter.open') || can('cues.view')));
    const nv = $('#nav-viewer'); if (nv) nv.classList.toggle('hidden', !(can('viewer.open') || can('cues.view') || can('viewer')));
    if (!tabs[S.view] || S.view === 'articles' && !tabs.articles) {
      S.view = tabs.cghome && isCgRole() ? 'cghome' : (tabs.cuesheet ? 'cuesheet' : (tabs.articles ? 'articles' : 'cuesheet'));
    }
    $$('#mainnav button[data-view]').forEach(b => b.classList.toggle('on', b.dataset.view === S.view));
    document.body.classList.toggle('role-anchor', ((S.me || {}).role || '') === 'anchor');
    document.body.classList.toggle('role-cg', isCgRole());
    VIEW_IDS.forEach(v => {
      const el = $('#view-' + v);
      if (el) el.classList.toggle('hidden', v !== S.view);
    });
  }

  const VIEW_IDS = ['articles', 'cuesheet', 'cghome', 'cgrequests', 'planning', 'inbox', 'notices', 'settings'];

  async function enterApp() {
    S.me = API.me;
    $('#login').classList.add('hidden');
    $('#app').classList.remove('hidden');
    const roleLabel = roleLabelOf(S.me ? S.me.role : '');
    $('#who').textContent = S.me ? (S.me.name + (roleLabel ? ' · ' + roleLabel : '')) : '';
    $('#nav-settings').classList.toggle('hidden', false);
    // v2.0.2 — 역할/개별 권한에 따라 탭·버튼을 먼저 갈라 둔다(아나운서는 큐시트·프롬프터·뷰어만)
    // v2.2 — CG 담당(cg 역할)은 로그인하면 바로 전용 CG 홈 대시보드로 들어간다
    S.view = isCgRole() && can('cg.view') ? 'cghome'
      : ((can('articles.view') || can('article.create')) ? 'articles' : 'cuesheet');
    // v2.1.6 — 프롬프터의 '← 큐시트로' 복귀 주소(?view=cuesheet&date=…&news=…&item=…)를 그대로 이어받는다
    try {
      const qp = new URLSearchParams(location.search);
      const qv = qp.get('view') || '';
      if (qv && document.getElementById('view-' + qv)) S.view = qv;
      const qd = qp.get('date') || '';
      if (/^\d{4}-\d{2}-\d{2}$/.test(qd)) S.cueDate = qd;
      const qn = qp.get('news') || '';
      if (qn) S.news = qn;
      S.deepItem = qp.get('item') || '';
    } catch (e) {}
    applyRoleUi();
    const jobs = [loadPrograms(), loadIcons(), loadRoles(), loadTemplates(), loadCrewPresets()];
    if (can('articles.view') || can('article.create')) jobs.push(loadArticles());
    if (can('notice.own') || can('articles.view')) jobs.push(loadNotices());
    await Promise.all(jobs);
    if (isDesk()) {
      $('#cue-confirm').classList.remove('hidden');
    } else {
      $('#cue-confirm').classList.add('hidden'); $('#cue-unlock').classList.add('hidden');
      $('#cue-complete').classList.add('hidden'); $('#cue-complete-cancel').classList.add('hidden');
    }
    if (isAdmin() || can('settings.view')) { await loadSettings(); }
    if (can('planning.view')) { await loadTodayPlan(); }
    await refreshStatus();
    updateMePerm();
    startBtTimer();
    if (can('articles.view')) loadAiStatus();
    await switchView(S.view);
    // v2.1 — 알림함(미확인 배지 + 새 알림 토스트)
    await loadNotifications(false);
    startNotifTimer();
    initRealtime();
    initCueTts();
    initEditorTts();
    updateLiveChip();
  }

  async function signOut(silent) {
    try { await API.logout(); } catch (e) {}
    S.me = null; S.articles = []; S.notices = []; S.cue = null; S.settings = null;
    S.lastBreakingSeq = null; S.ttsIndex = -1;
    if (S.ttsCue) S.ttsCue.stop();
    if (S.ttsEditor) S.ttsEditor.stop();
    const lc = $('#cue-live-chip'); if (lc) lc.classList.add('hidden');
    if (!silent) showLogin(); else showLogin();
    await loadPublicUsers();
  }

  /* ─────────────────────────── 로그인 ─────────────────────────── */
  function bindLogin() {
    $$('#login-mode button').forEach(btn => btn.addEventListener('click', () => {
      $$('#login-mode button').forEach(b => b.classList.toggle('on', b === btn));
      const admin = btn.dataset.mode === 'admin';
      $('#login-reporter').classList.toggle('hidden', admin);
      $('#login-admin').classList.toggle('hidden', !admin);
    }));

    $('#login-reporter').addEventListener('submit', guard(async (ev) => {
      ev.preventDefault();
      const name = $('#login-name').value.trim();
      const pin = $('#login-pin').value.trim();
      if (!name || !/^\d{4}$/.test(pin)) return toast('이름과 PIN 4자리를 입력하세요.');
      await API.login({ mode: 'reporter', name, pin });
      await enterApp();
      toast(name + ' 님 환영합니다');
    }));

    $('#login-admin').addEventListener('submit', guard(async (ev) => {
      ev.preventDefault();
      const pw = $('#login-pw').value;
      await API.login({ mode: 'admin', password: pw });
      await enterApp();
      await loadPublicUsers();
      toast('데스크 모드로 들어왔습니다');
    }));

    $('#setup-go').addEventListener('click', guard(async () => {
      const pw = $('#setup-pw').value;
      if (pw.length < 4) return toast('4자 이상 입력하세요.');
      await API.setup(pw);
      toast('관리자 비밀번호를 만들었습니다. 이제 로그인하세요.');
      await loadPublicUsers();
      $('#login-pw').value = pw;
    }));

    $('#register-open').addEventListener('click', guard(async () => {
      const name = (window.prompt('등록할 이름을 입력하세요') || '').trim();
      if (!name) return;
      const pin = (window.prompt('사용할 PIN 4자리를 입력하세요') || '').trim();
      if (!/^\d{4}$/.test(pin)) return toast('PIN은 숫자 4자리입니다.');
      await API.register({ name, pin });
      await enterApp();
      await loadPublicUsers();
      toast(name + ' 님 등록 완료');
    }));
    $('#logout').addEventListener('click', () => signOut());

    // 상단 '사내망 로컬' 배지 — 누르면 설정의 [서버 상태 · 사내망 접속]으로 바로 간다
    const modeChip = $('#mode-chip');
    if (modeChip) {
      const goServer = () => {
        switchView('settings');
        setTimeout(() => {
          const el = isAdmin() ? $('#panel-lan-admin') : $('#panel-lan-reporter');
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 80);
      };
      modeChip.addEventListener('click', goServer);
      modeChip.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); goServer(); }
      });
    }
  }

  /* ─────────────────────────── 내비 ─────────────────────────── */
  function switchView(view) {
    const allowed = {
      articles: can('articles.view') || can('article.create'),
      cuesheet: can('cues.view'), cghome: can('cg.view'), cgrequests: can('cg.view'), planning: can('planning.view'),
      inbox: can('inbox.view'),
      notices: can('notice.own') || can('articles.view'), settings: isAdmin() || can('settings.view'),
    };
    if (allowed[view] === false) return;
    S.view = view;
    try { document.body.classList.toggle('view-cuesheet-active', view === 'cuesheet'); } catch (e) {}
    $$('#mainnav button').forEach(b => b.classList.toggle('on', b.dataset.view === view));
    VIEW_IDS.forEach(v => {
      const el = $('#view-' + v);
      if (el) el.classList.toggle('hidden', v !== view);
    });
    if (view === 'articles') { loadTodayPlan(); if (!S.aiStatus) loadAiStatus(); }
    if (view === 'cuesheet') loadCue();
    if (view === 'cghome') loadCgHome();
    if (view === 'cgrequests') loadCgRequests();
    if (view === 'planning') loadPlan();
    if (view === 'inbox') loadInbox();
    if (view === 'notices') loadNotices();
    if (view === 'settings') loadSettings();
  }

  /* ─────────────────────────── 기사 ─────────────────────────── */
  const AI_FIELD_LABELS = { title: '제목', keywords: '키워드', anchor: '앵커', body: '본문', author: '기자', date: '방송일', semantic: '의미' };
  const aiFieldLabel = (f) => AI_FIELD_LABELS[f] || f;

  function setAiEngineBadge(engine, st) {
    S.aiEngine = engine === 'ollama+fts5' ? 'ollama+fts5' : 'fts5';
    const el = $('#f-q-engine');
    if (!el) return;
    const online = S.aiEngine === 'ollama+fts5';
    const o = (st && st.ollama) || ((S.aiStatus && S.aiStatus.ollama) || {});
    el.textContent = online ? 'AI 연결됨' : '스마트 FTS5 검색';
    el.classList.toggle('ai-on', online);
    el.classList.toggle('ai-off', !online);
    el.title = online
      ? ('Ollama 연결됨 · ' + (o.model || '로컬 AI') + ' 임베딩 + FTS5 하이브리드 문단 검색')
      : ('Ollama 미연결 또는 모델 없음 — SQLite FTS5 스마트 문단 검색으로 자동 폴백' + (o.error ? ' (' + o.error + ')' : ''));
  }

  async function loadAiStatus() {
    if (!API.aiStatus || !can('articles.view')) return;
    try { S.aiStatus = await API.aiStatus(); } catch (e) { S.aiStatus = null; }
    const st = S.aiStatus || {};
    setAiEngineBadge(st.ai_online ? 'ollama+fts5' : 'fts5', st);
  }

  const loadArticles = guard(async () => {
    const f = S.filters;
    const seq = ++S.articleSeq;
    // v2.2 — 검색어가 있고 'AI·문단' 토글이 켜져 있으면 스마트 검색(FTS5 + Ollama)으로 문단 스니펫까지 받는다
    if (f.q && S.aiSearchOn && API.smartSearch) {
      try {
        const r = await API.smartSearch({ q: f.q, mode: 'auto', limit: 100, status: f.status, type: f.type, date: f.date });
        if (seq !== S.articleSeq) return;
        const engine = (r && r.engine) || 'fts5';
        setAiEngineBadge(engine, { ollama: (r && r.ai) || {} });
        S.articles = ((r && r.results) || []).map(x => Object.assign({}, x.article || {}, {
          _smart: true, snippet: x.snippet || '', snippet_html: x.snippet_html || '', score: x.score,
          matched_fields: x.matched_fields || [], similarity: x.similarity,
        }));
        S.articlesLoaded = true;
        renderArticles();
        return;
      } catch (e) { /* 옛 서버·오류 → 일반 기사 검색으로 폴백 */ }
    }
    if (seq !== S.articleSeq) return;
    S.articles = await API.listArticles({ q: f.q, status: f.status, type: f.type, date: f.date });
    if (seq !== S.articleSeq) return;
    S.articlesLoaded = true;
    if (!f.q) setAiEngineBadge(S.aiStatus && S.aiStatus.ai_online ? 'ollama+fts5' : 'fts5', S.aiStatus || {});
    renderArticles();
  });

  function renderArticles() {
    const list = $('#article-list');
    const empty = $('#article-empty');
    if (!S.articles.length) {
      list.innerHTML = '';
      empty.classList.remove('hidden');
      return;
    }
    empty.classList.add('hidden');
    list.innerHTML = S.articles.map(a => `
      <article class="acard${a.lock ? ' locked' : ''}${a.id === S.selArticleId ? ' sel' : ''}${a._smart ? ' smart-hit' : ''}" data-id="${esc(a.id)}" tabindex="0">
        <div class="top">
          <span class="badge ${esc(a.badge)}">${esc(a.badge)}</span>
          <span class="chip ${esc(a.status)}">${esc(a.status_label)}</span>
          <span class="title">${a.breaking ? '<span class="chip breaking">속보</span> ' : ''}${esc(a.title)}</span>
          <span class="dur" style="margin-left:auto;font-size:12px;color:#64748b;font-weight:700">${esc(a.duration_text)}</span>
        </div>
        <div class="excerpt">${esc(a.excerpt || '본문 없음')}</div>
        ${a.snippet_html ? `<div class="acard-snippet"><span class="snip-tag">문단</span><span class="snip-text">${a.snippet_html}</span>${(a.matched_fields || []).length ? `<span class="snip-fields">${(a.matched_fields || []).map(f => esc(aiFieldLabel(f))).join(' · ')}</span>` : ''}</div>` : ''}
        <div class="meta">
          <span><b>${esc(a.author)}</b></span>
          <span>${esc(a.type || '')}</span>
          <span>${esc(a.air_date || '')}</span>
          ${a.clip_id ? `<span>클립 ${esc(a.clip_id)}</span>` : ''}
          ${a.subtitle_count ? `<span class="mini-ic"><svg class="ic"><use href="#i-cc"/></svg>${a.subtitle_count}</span>` : ''}
          ${a.attachment_count ? `<span class="mini-ic" title="첨부 사진"><svg class="ic"><use href="#i-image"/></svg>${a.attachment_count}</span>` : ''}
          ${a.has_shorts ? '<span class="chip" style="background:#ede9fe;color:#5b21b6">쇼츠</span>' : ''}
          ${a.has_web ? '<span class="chip" style="background:#e0f2fe;color:#075985">홈</span>' : ''}
          ${a.has_sns ? '<span class="chip" style="background:#fce7f3;color:#9d174d">SNS</span>' : ''}
          ${a.embargo_at ? `<span class="chip embargo"><svg class="ic"><use href="#i-clock"/></svg>${esc(embargoText(a.embargo_at))}</span>` : ''}
          ${a.lock ? `<span class="chip lock"><svg class="ic"><use href="#i-lock"/></svg>${esc(a.lock.name)} 편집 중</span>` : ''}
          ${a._smart && typeof a.score === 'number' ? `<span class="chip smart-score" title="검색 점수">점수 ${a.score.toFixed(2)}</span>` : ''}
          <span>${hhmm(a.updated_at)}</span>
        </div>
      </article>`).join('');
    $$('.acard', list).forEach(card => {
      card.addEventListener('click', () => {
        selectArticlePreview(card.dataset.id);
        openEditor(card.dataset.id);
      });
      card.addEventListener('keydown', (e) => { if (e.key === 'Enter') openEditor(card.dataset.id); });
    });
  }

  /* ── 선택 기사 오른쪽 미리보기 · 원고 이력 · 멀티 출력 상태 ── */
  async function selectArticlePreview(id) {
    S.selArticleId = id;
    $$('#article-list .acard').forEach(c => c.classList.toggle('sel', c.dataset.id === id));
    let art = null;
    try { art = await API.getArticle(id); S.artCache[id] = art; } catch (e) { return; }
    if (S.selArticleId !== id) return;
    await loadCgForArticle(id);
    renderArticleSide(art);
    loadArticleHistory(id);
  }

  function pvSubtitlesHtml(subs, emptyText) {
    const list = Array.isArray(subs) ? subs : [];
    if (!list.length) return `<p class="hint tiny">${emptyText || '입력된 자막·수퍼가 없습니다.'}</p>`;
    return `<div class="pv-subs">${list.map((x, i) => `<div class="pv-sub"><span>${i + 1}</span>${esc(x)}</div>`).join('')}</div>`;
  }

  function renderArticleSide(art) {
    const box = $('#art-preview-body');
    if (!box) return;
    const st = art.status || 'draft';
    const anchor = String(art.anchor || '');
    const body = String(art.body || '');
    const clip = art.clip_id || '';
    const subs = Array.isArray(art.subtitles) ? art.subtitles : [];
    const keys = Array.isArray(art.keywords) ? art.keywords : [];
    const atts = Array.isArray(art.attachments) ? art.attachments : [];
    const cgBadge = cgBadgeHtml(S.cgByArticle[art.id]);
    const ytUrl = ytSafeUrl(art.youtube_url);
    box.innerHTML = `
      <div class="pv-title">${esc(art.title)}</div>
      <div class="pv-meta">
        <span class="badge ${esc(ART_BADGE(art.type))}">${esc(art.type || '기사')}</span>
        <span>${esc(art.author || '')}</span>
        <span>${esc(art.air_date || '')}</span>
        <span>${esc(mmss(art.duration_sec || 0))}</span>
        <span class="chip ${esc(st)}">${esc(art.status_label || STATUS_LABEL[st] || st)}</span>
        ${art.breaking ? '<span class="chip breaking">속보</span>' : ''}
        ${art.embargo_at ? `<span class="chip embargo">엠바고 ${esc(embargoText(art.embargo_at))}</span>` : ''}
        ${cgBadge}
      </div>
      <div class="pv-sec">
        <div class="pv-sec-h">앵커 멘트</div>
        <div class="pv-body pv-script${anchor.trim() ? '' : ' empty'}" id="art-side-anchor">${anchor.trim() ? esc(anchor) : '앵커 멘트가 없습니다.'}</div>
      </div>
      <div class="pv-sec">
        <div class="pv-sec-h">리포트 본문 <span class="pv-sec-n">${body.replace(/\s/g, '').length.toLocaleString()}자</span></div>
        <div class="pv-body pv-script${body.trim() ? '' : ' empty'}" id="art-side-body">${body.trim() ? esc(body) : '본문이 없습니다.'}</div>
      </div>
      <div class="pv-sec">
        <div class="pv-sec-h">자막 · 수퍼 <span class="pv-sec-n">${subs.length}</span></div>
        ${pvSubtitlesHtml(subs)}
      </div>
      <div class="pv-sec" id="art-side-atts">
        <div class="pv-sec-h">첨부 사진 <span class="pv-sec-n">${atts.length}</span></div>
        ${pvAttachmentsHtml(atts, '첨부된 사진이 없습니다.')}
      </div>
      ${clip ? `<div class="clip"><span class="muted">CLIP ID</span><b>${esc(clip)}</b></div>` : ''}
      ${keys.length ? `<div class="pv-kw"><span class="muted">키워드</span>${keys.map(k => `<span class="hook-pill">#${esc(k)}</span>`).join('')}</div>` : ''}
      <div class="row wrap" style="margin-top:4px">
        ${ytUrl ? `<a class="btn tiny yt-watch" ${ytWatchAttrs(ytUrl)} title="유튜브 방송 영상 보기 — 새 탭"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a>` : ''}
        <button type="button" class="btn tiny primary" id="art-side-edit">편집 열기</button>
        <button type="button" class="btn tiny" id="art-side-copytext">기사 복사</button>
        <button type="button" class="btn tiny ghost" id="art-side-copy">복사해 새 기사</button>
      </div>
      <div class="hooks-body" style="margin-top:6px">
        <div class="row wrap">
          <span class="hook-pill on">TV 원고</span>
          <span class="hook-pill ${subs.length ? 'on' : ''}">자막 ${subs.length}</span>
          <span class="hook-pill ${(art.outputs && art.outputs.shorts && (art.outputs.shorts.hook || (art.outputs.shorts.summary_3lines || []).length)) ? 'on' : ''}">쇼츠</span>
          <span class="hook-pill ${(art.outputs && art.outputs.web && art.outputs.web.summary) ? 'on' : ''}">홈페이지</span>
          <span class="hook-pill ${(art.outputs && art.outputs.sns && art.outputs.sns.text) ? 'on' : ''}">SNS</span>
        </div>
      </div>`;
    const hooks = (S.status && S.status.settings && S.status.settings.hooks) || {};
    const lcOn = !!(hooks.livecg_enabled && hooks.livecg_url_set);
    const hk = $('#art-hooks-body');
    if (hk) hk.innerHTML = `<div class="row wrap">
        <span class="hook-pill on">TV 원고</span>
        <span class="hook-pill ${subs.length ? 'on' : ''}">자막/수퍼 ${subs.length}</span>
        <span class="hook-pill ${(art.outputs && art.outputs.shorts && (art.outputs.shorts.hook || (art.outputs.shorts.summary_3lines || []).length)) ? 'on' : ''}">유튜브 쇼츠</span>
        <span class="hook-pill ${(art.outputs && art.outputs.web && art.outputs.web.summary) ? 'on' : ''}">홈페이지</span>
        <span class="hook-pill ${(art.outputs && art.outputs.sns && art.outputs.sns.text) ? 'on' : ''}">SNS</span>
      </div>
      <div class="his"><div class="hrow"><span>LiveCG Studio JSON 훅</span><span class="hook-pill ${lcOn ? 'on' : 'neutral'}">${lcOn ? '활성' : '준비(비활성)'}</span></div>
      <div class="hrow"><span>Shortmaker 쇼츠 훅</span><span class="hook-pill on">/api/hooks/shorts</span></div></div>`;
    $('#art-preview-no').textContent = art.type || '기사';
    const editBtn = $('#art-side-edit');
    if (editBtn) editBtn.addEventListener('click', () => openEditor(art.id));
    const copyTextBtn = $('#art-side-copytext');
    if (copyTextBtn) copyTextBtn.addEventListener('click', guard(async () => {
      const ok = await copyTextToClipboard(articleCopyText(art));
      toast(ok ? '기사를 복사했습니다.' : '클립보드에 복사하지 못했습니다.');
    }));
    const copyBtn = $('#art-side-copy');
    if (copyBtn) copyBtn.addEventListener('click', guard(async () => {
      const created = await API.copyArticle(art.id);
      await loadArticles();
      toast('새 기사 초안으로 복사했습니다.');
      openEditor(created.id);
    }));
  }
  function ART_BADGE(type) {
    return { '리포트': 'R', '단신': 'S', '대담': 'T', '스팟': 'SB', '인터뷰': 'I', '영상': 'V' }[type] || '—';
  }

  async function loadArticleHistory(id) {
    const box = $('#art-history-body');
    if (!box) return;
    if (!API.listRevisions) { box.innerHTML = '<p class="hint tiny">이력 기능을 쓸 수 없습니다.</p>'; return; }
    let rows = S.revCache[id];
    if (!rows) { try { rows = await API.listRevisions(id); S.revCache[id] = rows; } catch (e) { rows = null; } }
    if (!rows) { box.innerHTML = '<p class="hint tiny">본인 기사나 데스크만 이력을 볼 수 있습니다.</p>'; return; }
    if (!rows.length) { box.innerHTML = '<p class="hint tiny">아직 저장 이력이 없습니다. 기사를 저장할 때마다 직전 판이 자동 보관됩니다.</p>'; return; }
    box.innerHTML = `<div class="hrow"><span>원고 이력 · <b>${rows.length}판</b></span><span class="hint tiny">최근 ${Math.min(rows.length, 3)}판</span></div>
      <div id="art-hist-rows">${rows.slice(0, 3).map((r, i) => `
        <div class="hrow"><span>${esc(hhmm(r.saved_at))} <b>${esc(r.saved_by || '')}</b>${i === 0 ? ' · 최근 저장' : ''} · r${esc(r.rev_no)}</span>
          <button type="button" class="undo" data-restore="${esc(r.id)}">↩ 이 판으로 되돌리기</button></div>`).join('')}</div>`;
    $$('#art-hist-rows [data-restore]', box).forEach(btn => btn.addEventListener('click', guard(async () => {
      await restoreRevisionFlow(id, btn.dataset.restore);
    })));
  }

  async function restoreRevisionFlow(articleId, revId) {
    const ok = await confirmBox('이 판으로 원고를 되돌릴까요?\n지금 원고는 이력에 자동 보관됩니다.', '되돌리기');
    if (!ok) return;
    const art = await API.restoreRevision(articleId, revId);
    delete S.artCache[articleId]; delete S.revCache[articleId];
    await loadArticles();
    await selectArticlePreview(articleId);
    if (S.editing && S.editing.id === articleId) { S.editing = art; fillEditorFields(art); renderEditorStatus(); }
    if (S.view === 'cuesheet') { await loadCue(); renderCueSide(S.cue); }
    toast('원고를 되돌렸습니다.');
  }

  async function loadTodayPlan() {
    const box = $('#today-plan-list');
    if (!box || !API.getPlan) return;
    try {
      const p = await API.getPlan(todayStr());
      const rows = [];
      (p.issues || []).slice(0, 3).forEach(it => rows.push(`<div class="prow2"><span class="ptime">${esc(it.priority || '기획')}</span><span class="ptext">${esc(it.title)}</span><span class="ptag">${esc(it.reporter || '')}</span></div>`));
      (p.dispatch || []).slice(0, 3).forEach(it => rows.push(`<div class="prow2"><span class="ptime">${esc(it.time || '--:--')}</span><span class="ptext">${esc(it.destination || '')} <small class="muted">${esc(it.purpose || '')}</small></span><span class="ptag">${esc(it.reporter || '')} · ${esc(it.vehicle || '미배차')}</span></div>`));
      box.innerHTML = rows.join('') || '<p class="hint tiny">오늘의 기획·배차가 아직 없습니다. [기획] 탭에서 올리세요.</p>';
    } catch (e) { box.innerHTML = '<p class="hint tiny">오늘의 기획을 불러오지 못했습니다.</p>'; }
  }

  function renderTemplateMenu(errorText) {
    const pop = $('#tpl-pop');
    if (!pop) return;
    if (errorText) { pop.innerHTML = `<p class="hint tiny" style="padding:4px 8px;margin:0">${esc(errorText)}</p>`; return; }
    if (!S.templates.length) { pop.innerHTML = '<p class="hint tiny" style="padding:4px 8px;margin:0">등록된 템플릿이 없습니다.</p>'; return; }
    pop.innerHTML = S.templates.map(t => `<button type="button" data-tpl="${esc(t.id)}"><b>${esc(t.name)}</b> <i>${esc(t.type || '')}</i></button>`).join('');
  }

  function toggleArchive(open) {
    S.archiveOpen = open !== undefined ? open : !S.archiveOpen;
    const p = $('#archive-panel');
    if (p) p.classList.toggle('hidden', !S.archiveOpen);
  }

  function archiveRangeLastYear() {
    const d = new Date(); d.setFullYear(d.getFullYear() - 1);
    const fmt = (x) => x.getFullYear() + '-' + pad2(x.getMonth() + 1) + '-' + pad2(x.getDate());
    const from = new Date(d); from.setDate(from.getDate() - 7);
    const to = new Date(d); to.setDate(to.getDate() + 7);
    $('#ar-from').value = fmt(from); $('#ar-to').value = fmt(to);
  }

  const runArchiveSearch = guard(async () => {
    const q = $('#ar-q').value.trim(), from = $('#ar-from').value, to = $('#ar-to').value;
    const rows = API.archiveSearch ? await API.archiveSearch({ q, date_from: from, date_to: to })
      : await API.listArticles({ q, date_from: from, date_to: to });
    S.archive = rows;
    const box = $('#archive-list');
    if (!rows.length) { box.innerHTML = '<p class="hint tiny">조건에 맞는 옛 기사가 없습니다.</p>'; return; }
    box.innerHTML = rows.map(a => `
      <div class="archive-item">
        <span class="badge ${esc(a.badge)}">${esc(a.badge)}</span>
        <div class="t"><b>${esc(a.title)}</b><span>${esc(a.air_date || '')} · ${esc(a.author || '')} · ${esc(a.duration_text || '')}</span></div>
        <button type="button" class="btn tiny" data-copy="${esc(a.id)}">복사해 새 기사</button>
      </div>`).join('');
    $$('#archive-list [data-copy]').forEach(btn => btn.addEventListener('click', guard(async () => {
      const created = await API.copyArticle(btn.dataset.copy);
      await loadArticles();
      toast('옛 기사를 새 기사 초안으로 복사했습니다.');
      openEditor(created.id);
    })));
  });

  function bindArticleFilters() {
    $('#f-q').addEventListener('input', debounce((e) => { S.filters.q = e.target.value.trim(); loadArticles(); }, 260));
    const aiBtn = $('#f-q-ai');
    if (aiBtn) aiBtn.addEventListener('click', () => {
      S.aiSearchOn = !S.aiSearchOn;
      aiBtn.classList.toggle('on', S.aiSearchOn);
      aiBtn.setAttribute('aria-pressed', S.aiSearchOn ? 'true' : 'false');
      if (S.aiSearchOn) loadAiStatus();
      loadArticles();
    });
    $('#f-type').addEventListener('change', (e) => { S.filters.type = e.target.value; loadArticles(); });
    $('#f-date').addEventListener('change', (e) => { S.filters.date = e.target.value; loadArticles(); });
    $('#status-chips').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-status]');
      if (!b) return;
      $$('#status-chips button').forEach(x => x.classList.toggle('on', x === b));
      S.filters.status = b.dataset.status;
      loadArticles();
    });
    $('#f-reset').addEventListener('click', () => {
      S.filters = { q: '', status: '', type: '', date: '' };
      $('#f-q').value = ''; $('#f-type').value = ''; $('#f-date').value = '';
      $$('#status-chips button').forEach(x => x.classList.toggle('on', !x.dataset.status));
      loadArticles();
    });
    $('#new-article').addEventListener('click', () => openEditor(null));
    const tplToggle = $('#tpl-toggle');
    if (tplToggle) tplToggle.addEventListener('click', (e) => {
      e.stopPropagation();
      loadTemplates().then(() => $('#tpl-pop').classList.toggle('hidden'));
    });
    const tplPop = $('#tpl-pop');
    if (tplPop) tplPop.addEventListener('click', (e) => {
      const b = e.target.closest('[data-tpl]');
      if (!b) return;
      $('#tpl-pop').classList.add('hidden');
      const tpl = S.templates.find(x => x.id === b.dataset.tpl);
      if (tpl) openEditor(null, tpl);
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('#tpl-pop') && !e.target.closest('#tpl-toggle')) $('#tpl-pop') && $('#tpl-pop').classList.add('hidden');
    });
    const arToggle = $('#archive-toggle');
    if (arToggle) arToggle.addEventListener('click', () => toggleArchive());
    const arForm = $('#archive-form');
    if (arForm) arForm.addEventListener('submit', (e) => { e.preventDefault(); runArchiveSearch(); });
    const arLY = $('#ar-last-year');
    if (arLY) arLY.addEventListener('click', () => { archiveRangeLastYear(); runArchiveSearch(); });
  }

  function embargoText(v) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(String(v || ''));
    return m ? `${Number(m[2])}/${Number(m[3])} ${m[4]}:${m[5]}` : String(v || '');
  }
  function embargoInput(v) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(String(v || ''));
    return m ? `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}` : '';
  }

  /* ─────────────────────────── 기사 편집기 ─────────────────────────── */
  function blankArticle() {
    return {
      id: null, title: '', type: '리포트', air_date: todayStr(), clip_id: '', keywords: [],
      anchor: '', body: '', subtitles: [], embargo_at: '', memo: '', duration_sec: 0,
      duration_manual: false, breaking: false,
      outputs: { shorts: { hook: '', summary_3lines: [], hashtags: [], target_sec: 0 },
                 web: { title: '', summary: '', tags: [] }, sns: { text: '', hashtags: [] } },
      status: 'draft', review_note: '', rev: 1, author: (S.me || {}).name || '', author_id: (S.me || {}).id || '',
    };
  }

  function renderFlow(status) {
    const flow = $('#ed-flow');
    if (!flow) return;
    const st = status || 'draft';
    const steps = [
      ['draft', '작성 중', '기자가 쓰는 중'],
      ['submitted', '데스킹 요청', '데스크 확인 대기'],
      [st === 'rejected' ? 'rejected' : 'approved', st === 'rejected' ? '반려' : '승인 완료', st === 'rejected' ? '사유 확인 후 다시 송고' : '큐시트 편성 가능'],
    ];
    const idx = st === 'draft' ? 0 : st === 'submitted' ? 1 : 2;
    flow.innerHTML = steps.map(([key, label, hint], i) =>
      `<div class="step ${i < idx ? 'done' : ''} ${i === idx ? 'on ' + key : ''}">
        <span class="dot">${i < idx ? '<svg class="ic"><use href="#i-check"/></svg>' : i + 1}</span>
        <b>${label}</b><i>${hint}</i>
      </div>`).join('<span class="flowline"></span>');
  }

  function stopLockTimer() {
    if (S.edLockTimer) { clearInterval(S.edLockTimer); S.edLockTimer = null; }
  }

  function renderLockCard() {
    const card = $('#ed-lock');
    if (!card) return;
    const lk = S.edLock;
    if (!lk) { card.classList.add('hidden'); card.innerHTML = ''; return; }
    card.classList.remove('hidden');
    const mine = !!lk.mine;
    card.className = 'lockcard' + (mine ? ' mine' : '');
    card.innerHTML = `<div class="lockrow">
        <svg class="ic"><use href="#${mine ? 'i-lock' : 'i-lock'}"/></svg>
        <b>${mine ? '내가 편집 중' : esc(lk.name) + ' 편집 중'}</b>
        <span>${mine ? '닫으면 잠금이 풀립니다' : '다른 사람이 저장하면 덮어쓰지 않도록 막았습니다'}</span>
      </div>
      ${(mine || isDesk()) ? `<button type="button" class="btn tiny ${mine ? 'ghost' : 'warn'}" id="ed-force-unlock"><svg class="ic"><use href="#i-unlock"/></svg>${mine ? '잠금 해제' : '잠금 해제'}</button>` : ''}`;
    const btn = $('#ed-force-unlock');
    if (btn) btn.addEventListener('click', guard(async () => {
      await API.unlockArticle(S.editing.id);
      if (mine) { S.edLock = null; renderLockCard(); return; }
      await acquireLock();
      toast('잠금을 해제하고 다시 잡았습니다.');
    }));
  }

  async function acquireLock() {
    if (!S.editing || S.edNew || !S.editing.id) return;
    try {
      const lk = await API.lockArticle(S.editing.id);
      S.edLock = lk;
    } catch (e) {
      if (e.code === 'locked_by_other') {
        const m = /🔒\s*([^\s]+)\s*편집 중/.exec(e.message || '');
        S.edLock = { name: m ? m[1] : '다른 사람', mine: false };
      } else { S.edLock = null; }
    }
    renderLockCard();
    const blocked = S.edLock && !S.edLock.mine;
    const owner = isDesk() || (S.editing.author_id === (S.me || {}).id);
    $('#ed-save').disabled = !owner || blocked;
    $('#ed-submit').classList.toggle('hidden', !owner || blocked || S.editing.status === 'approved');
  }

  async function openEditor(id, preset) {
    let a;
    if (id) { a = await guard(() => API.getArticle(id))(); if (!a) return; }
    else {
      a = blankArticle();
      if (preset) {
        a.title = preset.title || '';
        a.type = preset.type || '리포트';
        a.anchor = preset.anchor || '';
        a.body = preset.body || '';
        a.subtitles = Array.isArray(preset.subtitles) ? preset.subtitles.slice() : [];
        a.keywords = Array.isArray(preset.keywords) ? preset.keywords.slice() : [];
      }
    }
    S.editing = a; S.edNew = !id; S.edLock = a.lock || null;
    S.edAttachments = Array.isArray(a.attachments) ? a.attachments.map(x => ({ ...x })) : [];
    $('#ed-mode').textContent = id ? '기사 수정' : '새 기사';
    fillEditorFields(a);
    renderEditorStatus();
    renderLockCard();
    const owner = isDesk() || a.author_id === (S.me || {}).id;
    $('#ed-save').disabled = !owner;
    $('#ed-submit').classList.toggle('hidden', !owner || a.status === 'approved');
    $('#ed-delete').classList.toggle('hidden', !(owner || isDesk()) || S.edNew);
    $('#editor').classList.remove('hidden');
    resetEditorView();
    document.body.style.overflow = 'hidden';
    // v2.2 — 50ms 뒤 제목 칸 자동 포커스. 사용자가 이미 다른 칸(앵커·본문 등)에 입력 중이면 포커스를 빼앗지 않는다
    setTimeout(() => {
      const t = $('#ed-title');
      if (!t) return;
      const ae = document.activeElement;
      if (!ae || ae === document.body || ae === t || ae === $('#editor')) t.focus();
    }, 50);
    stopLockTimer();
    if (!S.edNew && owner) {
      await acquireLock();
      S.edLockTimer = setInterval(() => { if (S.editing && !S.edNew) acquireLock().catch(() => {}); }, 60000);
      loadEditorRevisions(id);
    } else {
      S.edRevisions = []; S.edHistId = null;
      $('#ed-history-list').innerHTML = '<p class="hint tiny">새 기사입니다. 저장하면 이력이 쌓입니다.</p>';
      $('#ed-history-preview').classList.add('hidden');
    }
    switchEdTab('tv');
  }

  function fillEditorFields(a) {
    const outs = a.outputs || {};
    const sh = outs.shorts || {}, web = outs.web || {}, sns = outs.sns || {};
    $('#ed-title').value = a.title || '';
    $('#ed-type').value = TYPE_OPTIONS.includes(a.type) ? a.type : '기타';
    $('#ed-date').value = a.air_date || todayStr();
    if ($('#ed-author')) $('#ed-author').value = a.author || (S.me || {}).name || '';
    $('#ed-clip').value = a.clip_id || '';
    $('#ed-keywords').value = (a.keywords || []).join(', ');
    $('#ed-subtitles').value = (a.subtitles || []).join('\n');
    $('#ed-anchor').value = a.anchor || '';
    $('#ed-body').value = a.body || '';
    $('#ed-embargo').value = embargoInput(a.embargo_at);
    $('#ed-memo').value = a.memo || '';
    $('#ed-manual').checked = !!a.duration_manual;
    $('#ed-duration-input').value = a.duration_sec || '';
    $('#ed-duration-input').disabled = !a.duration_manual;
    $('#ed-breaking').checked = !!a.breaking;
    if ($('#ed-sh-hook')) $('#ed-sh-hook').value = sh.hook || '';
    if ($('#ed-sh-lines')) $('#ed-sh-lines').value = (sh.summary_3lines || []).join('\n');
    if ($('#ed-sh-tags')) $('#ed-sh-tags').value = (sh.hashtags || []).join(', ');
    if ($('#ed-sh-target')) $('#ed-sh-target').value = sh.target_sec || '';
    if ($('#ed-web-title')) $('#ed-web-title').value = web.title || '';
    if ($('#ed-web-summary')) $('#ed-web-summary').value = web.summary || '';
    if ($('#ed-web-tags')) $('#ed-web-tags').value = (web.tags || []).join(', ');
    if ($('#ed-sns-text')) $('#ed-sns-text').value = sns.text || '';
    if ($('#ed-sns-tags')) $('#ed-sns-tags').value = (sns.hashtags || []).join(', ');
    updateDuration();
    const owner = isDesk() || a.author_id === (S.me || {}).id;
    $('#ed-save').disabled = !owner;
    $('#ed-submit').classList.toggle('hidden', !owner || a.status === 'approved');
    $('#ed-delete').classList.toggle('hidden', !(owner || isDesk()) || S.edNew);
    $('#ed-meta').textContent = S.edNew ? '' : `작성자 ${a.author} · 최종수정 ${hhmm(a.updated_at)} · rev ${a.rev}`;
    S.edAttachments = Array.isArray(a.attachments) ? a.attachments.map(x => ({ ...x })) : [];
    renderEditorAttachments();
    refreshEditorCgBadge(a.id);
    resetEditorBaseline();
    renderEditorPreview();
  }

  /* v2.0.2 UX — 저장 여부 추적 · 방송 원고 실시간 미리보기 */
  function editorSnapshot() { return JSON.stringify(editorData()); }
  function isEditorDirty() { return !!S.editing && editorSnapshot() !== S.edBaseline; }
  function resetEditorBaseline() { S.edBaseline = S.editing ? editorSnapshot() : ''; updateSavedIndicators(); }
  function updateSavedIndicators() {
    const el = $('#edpv-saved');
    const dirty = isEditorDirty();
    const label = dirty ? '저장 안 됨 · 변경 있음' : (S.edNew ? '새 기사 · 아직 저장 전' : '저장됨');
    const cls = dirty ? 'dirty' : (S.edNew ? 'new' : 'ok');
    if (el) {
      el.classList.remove('dirty', 'ok', 'new');
      el.textContent = label;
      el.classList.add(cls);
    }
    const ub = $('#edub-saved');
    if (ub) {
      ub.classList.remove('dirty', 'ok', 'new');
      ub.textContent = label;
      ub.classList.add(cls);
    }
  }
  function editorPreviewStats() {
    const anchor = $('#ed-anchor').value || '';
    const body = $('#ed-body').value || '';
    const cps = Number((S.status && S.status.settings && S.status.settings.read_cps) || 5.5);
    const combined = anchor + body;
    const chars = combined.replace(/\s/g, '').length;
    const charsSpace = combined.replace(/\r/g, '').length;
    const sec = $('#ed-manual').checked
      ? Number($('#ed-duration-input').value || 0)
      : (chars ? Math.max(1, Math.ceil(chars / cps)) : 0);
    return { anchor, body, chars, charsSpace, sec, cps };
  }
  function renderEditorPreview() {
    if (!S.editing) return;
    const t = $('#ed-title').value.trim();
    const type = $('#ed-type').value || '기타';
    const dateV = $('#ed-date').value || '';
    const author = ($('#ed-author') && $('#ed-author').value) || '';
    const clip = $('#ed-clip').value.trim();
    const keys = splitList($('#ed-keywords').value);
    const breaking = $('#ed-breaking').checked;
    const embargo = $('#ed-embargo').value || '';
    const subs = ($('#ed-subtitles').value || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    const st = (S.editing.status || 'draft');
    const { anchor, body, chars, charsSpace, sec } = editorPreviewStats();

    const tEl = $('#edpv-title'); if (tEl) tEl.textContent = t || '제목 없음';
    const mEl = $('#edpv-meta');
    if (mEl) {
      mEl.innerHTML = `<span class="badge ${esc(ART_BADGE(type))}">${esc(type)}</span>`
        + (dateV ? `<span>${esc(dateV)}</span>` : '')
        + (author ? `<span>기자 ${esc(author)}</span>` : '')
        + `<span class="chip ${esc(st)}">${esc(STATUS_LABEL[st] || st)}</span>`
        + (breaking ? '<span class="chip breaking">속보</span>' : '')
        + (embargo ? `<span class="chip embargo">엠바고 ${esc(embargoText(embargo))}</span>` : '')
        + (ytSafeUrl(S.editing && S.editing.youtube_url) ? ` <a class="btn tiny yt-watch edpv-yt" ${ytWatchAttrs(ytSafeUrl(S.editing.youtube_url))} title="유튜브 방송 영상 보기 — 새 탭"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a>` : '');
    }
    const aEl = $('#edpv-anchor');
    if (aEl) { aEl.textContent = anchor.trim() ? anchor : '앵커 멘트를 입력하면 여기에 그대로 보입니다.'; aEl.classList.toggle('empty', !anchor.trim()); }
    const bEl = $('#edpv-body');
    if (bEl) { bEl.textContent = body.trim() ? body : '리포트 본문을 입력하면 여기에 그대로 보입니다.'; bEl.classList.toggle('empty', !body.trim()); }
    const sEl = $('#edpv-subs');
    if (sEl) sEl.innerHTML = subs.length
      ? subs.map((x, i) => `<div class="pv-sub"><span>${i + 1}</span>${esc(x)}</div>`).join('')
      : '<span class="hint tiny">입력된 자막·수퍼가 없습니다.</span>';
    const scEl = $('#edpv-subcount'); if (scEl) scEl.textContent = subs.length;
    renderEditorPreviewAtts();
    const cEl = $('#edpv-clip');
    if (cEl) cEl.innerHTML = clip
      ? `<span class="muted">CLIP ID</span><b>${esc(clip)}</b>`
      : '<span class="muted">CLIP ID</span><span class="hint tiny">없음</span>';
    const kEl = $('#edpv-keywords');
    if (kEl) kEl.innerHTML = keys.length ? keys.map(k => `<span class="hook-pill">#${esc(k)}</span>`).join('') : '';
    const ch = $('#edpv-chars'); if (ch) ch.textContent = '공백 제외 ' + chars.toLocaleString() + '자';
    const cs = $('#edpv-chars-space'); if (cs) cs.textContent = '공백 포함 ' + charsSpace.toLocaleString() + '자';
    const tm = $('#edpv-time'); if (tm) tm.textContent = '예상 ' + mmss(sec);
    updateSavedIndicators();
  }
  function editorChanged() {
    updateDuration();
    renderEditorPreview();
  }

  /* ═══════════ v2.2.5 — 오프라인 맞춤법 검사 (제목 · 앵커 멘트 · 리포트 본문) ═══════════
     서버에 vendored 된 matchum(약 1,200규칙 · 표준 라이브러리만)으로 이 PC 안에서만 검사한다.
     결과는 빨간 원문 → 초록 제안으로 보여 주고, [항목별 적용]·[전체 적용(ERROR 기준)]을 누른 것만
     원고에 반영된다. 닫기만 하면 원본은 그대로다. */
  const SPELL_FIELD_LABELS = { title: '제목', anchor: '앵커 멘트', body: '리포트 본문' };
  const SPELL_CAT_LABELS = { spelling: '맞춤법', spacing: '띄어쓰기', style: '표준어·문체' };
  function spellTargets() {
    return [
      { key: 'title', el: $('#ed-title') },
      { key: 'anchor', el: $('#ed-anchor') },
      { key: 'body', el: $('#ed-body') },
    ].filter(f => f.el);
  }
  // matchum(파이썬) 인덱스는 유니코드 코드포인트 기준 → JS 문자열은 Array.from 으로 코드포인트 배열로 다룬다(이모지 안전)
  function cpArray(text) { return Array.from(String(text == null ? '' : text)); }
  function cpSlice(text, start, end) { return cpArray(text).slice(start, end).join(''); }
  function spellRebuild(fieldKey) {
    const sp = S.spell;
    if (!sp || !sp.base || !(fieldKey in sp.base)) return null;
    const cps = cpArray(sp.base[fieldKey]);
    (sp.appliedItems || []).filter(it => it.field === fieldKey && it.applied)
      .slice().sort((a, b) => b.start - a.start)
      .forEach(it => cps.splice(it.start, Math.max(0, it.end - it.start), ...cpArray(it.suggestion)));
    return cps.join('');
  }
  function spellApplyToField(fieldKey) {
    const target = spellTargets().find(f => f.key === fieldKey);
    if (!target) return;
    const next = spellRebuild(fieldKey);
    if (next == null || target.el.value === next) return;
    target.el.value = next;
    target.el.dispatchEvent(new Event('input', { bubbles: true }));   // 예상 시간·미리보기·변경 표시 갱신
  }
  function spellSummaryHtml() {
    const sp = S.spell;
    if (!sp) return '';
    if (sp.error) return '<span class="spell-count err">검사하지 못했습니다</span>';
    const total = sp.items.length + sp.applied;
    const err = sp.items.filter(x => x.level === 'ERROR').length;
    const warn = sp.items.filter(x => x.level === 'WARNING').length;
    if (!total) return `<span class="spell-ok">✓ 맞춤법 오류가 없습니다.</span> <span class="hint tiny">${Number(sp.checked || 0).toLocaleString()}자 검사</span>`;
    return `<span class="spell-count"><b>${total}</b>건 발견</span> <span class="spell-tag err">ERROR ${err}</span> <span class="spell-tag warn">WARNING ${warn}</span> <span class="hint tiny">${Number(sp.checked || 0).toLocaleString()}자 검사 · 남은 ${sp.items.length}건</span>`;
  }
  function renderSpellModal() {
    const sp = S.spell;
    const box = $('#spell-list');
    if (!sp || !box) return;
    $('#spell-summary').innerHTML = spellSummaryHtml();
    const errLeft = sp.items.filter(x => x.level === 'ERROR').length;
    const foot = $('#spell-foot');
    if (foot) {
      foot.textContent = sp.error ? '닫기만 하면 원본은 그대로입니다.'
        : (sp.items.length ? ('남은 항목 ' + sp.items.length + '건 · ERROR ' + errLeft + '건 · 적용한 항목만 원고에 반영됩니다.')
          : (sp.applied ? '교정 ' + sp.applied + '건을 반영했습니다. [닫기]를 누르면 그대로 원고에 남습니다.' : '고칠 항목이 없습니다. [닫기]를 누르면 원본 그대로입니다.'));
    }
    const btnAll = $('#spell-apply-errors');
    if (btnAll) {
      btnAll.disabled = !errLeft;
      btnAll.textContent = '전체 적용 (ERROR 기준' + (errLeft ? ' · ' + errLeft + '건' : '') + ')';
    }
    if (sp.error) { box.innerHTML = `<div class="spell-empty err">${esc(sp.error)}</div>`; return; }
    if (!sp.items.length) {
      box.innerHTML = `<div class="spell-empty ok">${sp.applied ? '✓ 교정을 모두 적용했습니다.' : '✓ 맞춤법 오류가 없습니다.'}</div>`;
      return;
    }
    box.innerHTML = sp.items.map(it => {
      const warn = it.level === 'WARNING';
      return `<div class="spell-row ${warn ? 'warn' : 'err'}" data-sid="${esc(it.id)}">
        <div class="spell-row-top">
          <span class="spell-lv ${warn ? 'warn' : 'err'}">${esc(it.level)}</span>
          <span class="spell-field">${esc(it.fieldLabel)}</span>
          <span class="spell-diff"><del class="spell-old">${esc(it.original)}</del><span class="spell-arrow" aria-hidden="true">→</span><ins class="spell-new">${esc(it.suggestion)}</ins></span>
          <button type="button" class="btn tiny spell-apply-one" data-spell-apply="${esc(it.id)}">항목별 적용</button>
        </div>
        <div class="spell-msg">${esc(it.message || '')}${it.categoryLabel ? ` <span class="spell-cat">${esc(it.categoryLabel)}</span>` : ''}</div>
      </div>`;
    }).join('');
  }
  function spellApplyIds(ids) {
    const sp = S.spell;
    if (!sp) return 0;
    const set = new Set(ids || []);
    const touched = new Set();
    let n = 0;
    sp.appliedItems = sp.appliedItems || [];
    sp.items.forEach(it => {
      if (!set.has(it.id) || it.applied) return;
      it.applied = true; sp.applied += 1; n += 1; touched.add(it.field); sp.appliedItems.push(it);
    });
    touched.forEach(k => spellApplyToField(k));
    sp.items = sp.items.filter(it => !it.applied);
    renderSpellModal();
    return n;
  }
  function closeSpellModal() {
    const m = $('#spell-modal');
    if (m) m.classList.add('hidden');
    S.spell = null;
  }
  function bindSpellModal() {
    const modal = $('#spell-modal');
    if (!modal) return;
    modal.addEventListener('click', (e) => {
      if (e.target === modal) { closeSpellModal(); return; }
      const b = e.target.closest('[data-spell-apply]');
      if (b) {
        const n = spellApplyIds([b.dataset.spellApply]);
        if (n) toast('교정 ' + n + '건을 원고에 반영했습니다.');
      }
    });
    ['#spell-close', '#spell-close2'].forEach(sel => { const b = $(sel); if (b) b.addEventListener('click', closeSpellModal); });
    const all = $('#spell-apply-errors');
    if (all) all.addEventListener('click', () => {
      const ids = ((S.spell && S.spell.items) || []).filter(x => x.level === 'ERROR').map(x => x.id);
      if (!ids.length) return toast('적용할 ERROR 항목이 없습니다. (WARNING 은 문맥에 따라 맞을 수 있어 남겨 둡니다)');
      const n = spellApplyIds(ids);
      toast('교정 ' + n + '건을 원고에 반영했습니다. (ERROR 기준)');
    });
    // 모달이 열려 있을 때 Esc 는 모달만 닫는다(작성창·입력 내용은 그대로)
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !modal.classList.contains('hidden')) {
        e.preventDefault(); e.stopPropagation(); closeSpellModal();
      }
    }, true);
    document.addEventListener('click', guard(async (e) => {
      const b = e.target.closest('#ed-spell');
      if (!b || !S.editing) return;
      await openSpellModal();
    }));
  }
  async function openSpellModal() {
    if (!S.editing) return;
    const targets = spellTargets();
    if (!targets.some(f => (f.el.value || '').trim())) return toast('검사할 제목·앵커 멘트·본문이 없습니다.');
    S.spell = { base: {}, items: [], appliedItems: [], applied: 0, checked: 0, error: '' };
    targets.forEach(f => { S.spell.base[f.key] = f.el.value || ''; });
    const sub = $('#spell-sub');
    if (sub) sub.textContent = '제목 · 앵커 멘트 · 리포트 본문';
    const modal = $('#spell-modal');
    modal.classList.remove('hidden');
    $('#spell-summary').innerHTML = '<span class="hint tiny">검사 중…</span>';
    $('#spell-list').innerHTML = '<div class="spell-empty">이 PC 안에서 오프라인으로 검사하고 있습니다…</div>';
    const cur = S.spell;
    let results;
    try {
      results = await Promise.all(targets.map(async (f) => {
        const text = cur.base[f.key];
        if (!text.trim()) return { key: f.key, res: { ok: true, checked: '', errors: 0, corrections: [] } };
        return { key: f.key, res: await API.spellcheck(text, false) };
      }));
    } catch (e) {
      if (S.spell === cur) { cur.error = (e && e.message) || '맞춤법 검사를 하지 못했습니다.'; renderSpellModal(); }
      throw e;
    }
    if (S.spell !== cur || modal.classList.contains('hidden')) return;   // 그사이 닫았다
    let seq = 0, checkedChars = 0;
    results.forEach(({ key, res }) => {
      const src = cur.base[key] || '';
      const cpsLen = cpArray(src).length;
      checkedChars += cpsLen;
      ((res && res.corrections) || []).forEach(c => {
        const st = Number(c.start) || 0, en = Number(c.end) || 0;
        cur.items.push({ id: 'sp' + (++seq), field: key, fieldLabel: SPELL_FIELD_LABELS[key] || key,
          start: st, end: en, original: cpSlice(src, st, en) || String(c.original || ''),
          suggestion: String(c.suggestion == null ? '' : c.suggestion), message: String(c.message || ''),
          level: String(c.level || 'ERROR').toUpperCase(), category: String(c.category || ''),
          categoryLabel: SPELL_CAT_LABELS[c.category] || String(c.category || ''), applied: false });
      });
    });
    cur.checked = checkedChars;
    renderSpellModal();
  }

  function switchEdTab(tab) {
    S.edTab = tab;
    $$('#ed-tabs button[data-etab]').forEach(b => b.classList.toggle('on', b.dataset.etab === tab));
    $$('#editor .ed-pane').forEach(p => p.classList.toggle('hidden', p.dataset.epane !== tab));
    const pvBtn = $('#ed-pv-toggle');
    if (pvBtn) pvBtn.classList.toggle('hidden', tab !== 'tv');
    const seg = $('#ed-viewseg');
    if (seg) seg.classList.toggle('hidden', tab !== 'tv');
    if (tab === 'tv') applyPreviewVisibility();
    if (tab === 'supers') renderSupersView();
    if (tab === 'history' && S.editing && !S.edNew) loadEditorRevisions(S.editing.id);
    if (tab === 'history' && S.edNew) $('#ed-history-list').innerHTML = '<p class="hint tiny">새 기사입니다. 먼저 저장하면 이력이 쌓입니다.</p>';
  }

  function renderSupersView() {
    const box = $('#ed-supers-view');
    if (!box) return;
    const lines = ($('#ed-subtitles').value || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    box.innerHTML = lines.length ? lines.map((l, i) => `<div class="sup"><small>LOWER3 · ${i + 1}</small>${esc(l)}</div>`).join('')
      : '<p class="hint tiny">입력된 자막·수퍼가 없습니다. [자막·수퍼 편집하러 가기]에서 입력하세요.</p>';
  }

  async function loadEditorRevisions(id) {
    const box = $('#ed-history-list');
    if (!box || !API.listRevisions) return;
    try { S.edRevisions = await API.listRevisions(id); S.revCache[id] = S.edRevisions; } catch (e) { S.edRevisions = []; }
    const cnt = $('#ed-rev-count'); if (cnt) cnt.textContent = S.edRevisions.length ? '(' + S.edRevisions.length + ')' : '';
    renderEditorHistory();
  }

  function renderEditorHistory() {
    const box = $('#ed-history-list');
    if (!box) return;
    if (!S.edRevisions.length) { box.innerHTML = '<p class="hint tiny">이력이 없습니다. 저장하면 직전 판이 여기에 쌓입니다.</p>'; return; }
    box.innerHTML = S.edRevisions.map(r => `
      <div class="hist-row" data-rev="${esc(r.id)}">
        <span class="hreason ${r.reason === 'restore' ? 'restore' : ''}">${r.reason === 'restore' ? '되돌림' : r.reason === 'restore-before' ? '되돌리기 전' : r.reason === 'review' ? '승인/반려' : '저장'}</span>
        <div class="hmeta"><b>rev ${esc(r.rev_no)} · ${esc(r.saved_by || '')}</b><span>${esc(hhmm(r.saved_at))} · ${esc(r.title || '')} · 본문 ${r.body_len || 0}자</span></div>
        <button type="button" class="btn tiny" data-hact="view">미리보기</button>
        <button type="button" class="btn tiny soft" data-hact="restore">↩ 이 판으로 되돌리기</button>
      </div>`).join('');
    $$('[data-hact]', box).forEach(btn => btn.addEventListener('click', guard(async () => {
      const row = btn.closest('.hist-row');
      const revId = row.dataset.rev;
      if (btn.dataset.hact === 'restore') {
        if (!S.editing || S.edNew) return;
        await restoreRevisionFlow(S.editing.id, revId);
        await loadEditorRevisions(S.editing.id);
        return;
      }
      const entry = await API.getRevision(S.editing.id, revId);
      const snap = entry.snapshot || {};
      const pv = $('#ed-history-preview');
      pv.classList.remove('hidden');
      pv.innerHTML = `<div class="hp-title">rev ${esc(entry.rev_no)} · ${esc(entry.saved_by || '')} · ${esc(hhmm(entry.saved_at))} · <span class="hint tiny">${esc(entry.title || '')}</span></div>
        <div class="hp-body">${snap.anchor ? '[앵커]\n' + esc(snap.anchor) + '\n\n' : ''}${esc(snap.body || '')}</div>
        <div class="row" style="margin-top:6px"><button type="button" class="btn tiny soft" id="hp-restore">↩ 이 판으로 되돌리기</button></div>`;
      const rb = $('#hp-restore');
      if (rb) rb.addEventListener('click', guard(async () => {
        await restoreRevisionFlow(S.editing.id, revId);
        await loadEditorRevisions(S.editing.id);
      }));
    })));
  }

  function editorOutputs() {
    const has = (sel) => !!$(sel);
    return {
      shorts: {
        hook: has('#ed-sh-hook') ? $('#ed-sh-hook').value.trim() : '',
        summary_3lines: has('#ed-sh-lines') ? $('#ed-sh-lines').value : '',
        hashtags: has('#ed-sh-tags') ? $('#ed-sh-tags').value : '',
        target_sec: has('#ed-sh-target') ? Number($('#ed-sh-target').value || 0) : 0,
      },
      web: {
        title: has('#ed-web-title') ? $('#ed-web-title').value.trim() : '',
        summary: has('#ed-web-summary') ? $('#ed-web-summary').value : '',
        tags: has('#ed-web-tags') ? $('#ed-web-tags').value : '',
      },
      sns: {
        text: has('#ed-sns-text') ? $('#ed-sns-text').value : '',
        hashtags: has('#ed-sns-tags') ? $('#ed-sns-tags').value : '',
      },
    };
  }

  function closeEditor() {
    const id = S.editing && S.editing.id;
    const mine = S.edLock && S.edLock.mine;
    stopLockTimer();
    stopEditorTts();
    $('#editor').classList.add('hidden');
    document.body.style.overflow = '';
    S.editing = null; S.edLock = null; S.edBaseline = '';
    if (id && mine && API.unlockArticle) {
      API.unlockArticle(id).catch(() => {});
    }
    if (S.view === 'articles' && S.articlesLoaded) loadArticles();
  }
  /* 저장하지 않은 변경이 있으면 닫기 전에 묻는다 */
  async function requestCloseEditor() {
    if (!S.editing) return;
    if (isEditorDirty()) {
      const ok = await confirmBox('저장하지 않은 변경사항이 있습니다.\n저장하지 않고 닫을까요?', '닫기');
      if (!ok) return;
    }
    closeEditor();
  }

  function renderEditorStatus() {
    const a = S.editing || {};
    const st = a.status || 'draft';
    const chip = $('#ed-status');
    chip.textContent = STATUS_LABEL[st] || st;
    chip.className = 'chip ' + (st === 'draft' ? 'draft' : st);
    const box = $('#ed-review');
    if (a.review_note || st === 'rejected') {
      box.classList.remove('hidden');
      box.className = 'reviewbox ' + (st === 'rejected' ? 'rejected' : 'approved');
      box.innerHTML = `<b>데스크 의견 ${a.reviewed_by ? '· ' + esc(a.reviewed_by) : ''}</b>${esc(a.review_note || '반려되었습니다. 다시 작성 후 송고하세요.')}`;
    } else { box.classList.add('hidden'); box.innerHTML = ''; }
    const canReview = isDesk() && !S.edNew && st === 'submitted';
    $('#ed-review-actions').classList.toggle('hidden', !canReview);
    renderFlow(st);
    if ($('#edpv-meta')) renderEditorPreview();
  }

  function editorData() {
    return {
      title: $('#ed-title').value.trim(),
      type: $('#ed-type').value,
      air_date: $('#ed-date').value || todayStr(),
      clip_id: $('#ed-clip').value.trim(),
      keywords: $('#ed-keywords').value,
      subtitles: $('#ed-subtitles').value,
      anchor: $('#ed-anchor').value,
      body: $('#ed-body').value,
      embargo_at: $('#ed-embargo').value || '',
      memo: $('#ed-memo').value.trim(),
      breaking: $('#ed-breaking').checked,
      duration_manual: $('#ed-manual').checked,
      duration_sec: Number($('#ed-duration-input').value || 0),
      outputs: editorOutputs(),
      attachments: (S.edAttachments || []).map(x => ({
        id: x.id, filename: x.filename || '', mime: x.mime || '', size: Number(x.size) || 0,
        caption: x.caption || '', created_at: x.created_at || '', url: x.url || '',
      })),
    };
  }

  function updateDuration() {
    const d = editorData();
    const cps = Number((S.status && S.status.settings && S.status.settings.read_cps) || 5.5);
    const combined = d.anchor + d.body;
    const chars = combined.replace(/\s/g, '').length;
    const charsSpace = combined.replace(/\r/g, '').length;
    let sec = d.duration_manual ? Number($('#ed-duration-input').value || 0) : (chars ? Math.max(1, Math.ceil(chars / cps)) : 0);
    $('#ed-duration').textContent = mmss(sec);
    $('#ed-chars').textContent = '공백 제외 ' + chars.toLocaleString() + '자';
    $('#ed-cps').textContent = cps.toFixed(1) + '자/초';
    $('#ed-chars-space').textContent = '공백 포함 ' + charsSpace.toLocaleString() + '자';
    $('#ed-speed').textContent = '분당 ' + Math.round(cps * 60) + '자';
    if (!d.duration_manual) $('#ed-duration-input').value = sec;
    const n = d.subtitles.split(/\r?\n/).filter(x => x.trim()).length;
    $('#ed-subcount').textContent = n + '줄 · 큐시트·인쇄·소니 XML의 sscount에 들어갑니다';
    // 하단 고정 유틸리티 바도 같은 숫자로 맞춘다
    const ubT = $('#edub-time'); if (ubT) ubT.textContent = mmss(sec);
    const ubC = $('#edub-chars'); if (ubC) ubC.textContent = '공백 제외 ' + chars.toLocaleString() + '자';
    const ubCS = $('#edub-chars-space'); if (ubCS) ubCS.textContent = '공백 포함 ' + charsSpace.toLocaleString() + '자';
    if (S.edTab === 'supers') renderSupersView();
  }

  const saveEditor = guard(async (thenSubmit) => {
    const d = editorData();
    if (!d.title) return toast('제목을 입력하세요.');
    if (d.duration_manual && !(d.duration_sec > 0)) return toast('소요시간을 입력하세요.');
    if (thenSubmit) {
      const ok = await confirmBox('송고하면 데스크 승인 대기로 넘어갑니다.\n저장하고 송고할까요?', '송고');
      if (!ok) return;
    }
    let saved;
    if (S.edNew) {
      saved = await API.createArticle(d);
    } else {
      saved = await API.updateArticle(S.editing.id, d, S.editing.rev);
    }
    delete S.artCache[saved.id]; delete S.revCache[saved.id];
    S.editing = saved; S.edNew = false;
    resetEditorBaseline();
    if (thenSubmit) {
      if (saved.status !== 'approved') saved = await API.submitArticle(saved.id);
      toast('데스킹 요청을 보냈습니다. 데스크가 확인합니다.');
    } else {
      toast('저장했습니다.');
    }
    stopLockTimer();
    closeEditor();
    // v2.2 — 저장·송고 직후: “이 기사에 필요한 CG 작업이 있나요?” 원클릭 CG 의뢰 알림(비차단)
    showCgPromptToast(saved);
    await loadArticles();
    if (S.view === 'cuesheet') {
      await loadCue();
      renderCueSide(S.cue);
    }
  });

  const deleteEditor = guard(async () => {
    if (!S.editing || S.edNew) return;
    const ok = await confirmBox('이 기사를 삭제할까요?\n삭제하면 되돌릴 수 없습니다.', '삭제');
    if (!ok) return;
    const delId = S.editing.id;
    await API.deleteArticle(delId);
    delete S.artCache[delId]; delete S.revCache[delId];
    toast('삭제했습니다.');
    stopLockTimer();
    S.edBaseline = editorSnapshot();   // 삭제는 의도한 일 — 닫기 경고 없이
    closeEditor();
    await loadArticles();
    if (S.view === 'cuesheet') { await loadCue(); renderCueSide(S.cue); }
  });

  const reviewEditor = guard(async (decision) => {
    if (!S.editing) return;
    const note = ($('#ed-review-note').value || '').trim();
    if (decision === 'reject' && !note) return toast('반려 사유를 적어 주세요.');
    const saved = await API.reviewArticle(S.editing.id, decision, note);
    S.editing = saved;
    delete S.artCache[saved.id]; delete S.revCache[saved.id];
    renderEditorStatus();
    renderEditorPreview();
    toast(decision === 'approve' ? '승인 완료로 바꿨습니다.' : '반려했습니다.');
    await loadArticles();
    if (S.view === 'cuesheet') { await loadCue(); renderCueSide(S.cue); }
  });

  function bindEditor() {
    $('#ed-close').addEventListener('click', requestCloseEditor);
    $('#ed-save').addEventListener('click', () => saveEditor(false));
    $('#ed-submit').addEventListener('click', () => saveEditor(true));
    $('#ed-delete').addEventListener('click', deleteEditor);
    ['#ed-title', '#ed-type', '#ed-date', '#ed-clip', '#ed-keywords', '#ed-memo', '#ed-anchor', '#ed-body',
     '#ed-subtitles', '#ed-embargo', '#ed-breaking'].forEach(sel => {
      const el = $(sel);
      if (!el) return;
      el.addEventListener('input', editorChanged);
      el.addEventListener('change', editorChanged);
    });
    document.addEventListener('click', guard(async (e) => {
      const b = e.target.closest('.js-ed-copy');
      if (!b || !S.editing) return;
      const d = editorData();
      const ok = await copyTextToClipboard(articleCopyText(d));
      toast(ok ? '기사 내용을 복사했습니다.' : '클립보드에 복사하지 못했습니다.');
    }));
    window.addEventListener('beforeunload', (e) => {
      if (S.editing && isEditorDirty()) { e.preventDefault(); e.returnValue = ''; }
    });
    const edTabs = $('#ed-tabs');
    if (edTabs) edTabs.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-etab]');
      if (b) switchEdTab(b.dataset.etab);
      const v = e.target.closest('button[data-vtab]');
      if (v) setPreviewShown(v.dataset.vtab === 'preview');
    });
    // v2.1.1 — 미리보기 숨기기/보이기 (상단 핵심 액션 · 미리보기 헤더 · Alt+P)
    const pvToggle = $('#ed-pv-toggle');
    if (pvToggle) pvToggle.addEventListener('click', togglePreview);
    const pvHide = $('#ed-pv-hide');
    if (pvHide) pvHide.addEventListener('click', togglePreview);
    const histBtn = $('#ed-history-btn');
    if (histBtn) histBtn.addEventListener('click', () => switchEdTab('history'));
    const cgBtn = $('#ed-cg-request');
    if (cgBtn) cgBtn.addEventListener('click', guard(openCgModalForEditor));
    bindSpellModal();   // v2.2.5 — 맞춤법 검사 모달(#ed-spell 열기 포함)
    const gotoS = $('#ed-goto-subs');
    if (gotoS) gotoS.addEventListener('click', () => {
      switchEdTab('tv');
      const el = $('#ed-subtitles');
      if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'center' }); setTimeout(() => el.focus(), 250); }
    });
    $('#ed-manual').addEventListener('change', (e) => {
      $('#ed-duration-input').disabled = !e.target.checked;
      editorChanged();
    });
    $('#ed-duration-input').addEventListener('input', editorChanged);
    $('#ed-apply-time').addEventListener('click', () => {
      const cps = Number((S.status && S.status.settings && S.status.settings.read_cps) || 5.5);
      const chars = ($('#ed-anchor').value + $('#ed-body').value).replace(/\s/g, '').length;
      const sec = chars ? Math.max(1, Math.ceil(chars / cps)) : 0;
      if (!sec) return toast('본문이나 앵커 멘트를 먼저 입력하세요.');
      $('#ed-manual').checked = true;
      $('#ed-duration-input').disabled = false;
      $('#ed-duration-input').value = sec;
      editorChanged();
      toast('예상시간 ' + mmss(sec) + '을 소요시간으로 적용했습니다.');
    });
    $('#ed-review-actions').addEventListener('click', (e) => {
      const b = e.target.closest('[data-review]');
      if (b) reviewEditor(b.dataset.review);
    });
    document.addEventListener('keydown', (e) => {
      if ($('#editor').classList.contains('hidden')) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && !e.shiftKey && !e.altKey && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        if (!$('#ed-save').disabled) saveEditor(false);
        return;
      }
      if (mod && !e.altKey && e.key === 'Enter') {
        e.preventDefault();
        const sb = $('#ed-submit');
        if (sb && !sb.classList.contains('hidden') && !sb.disabled) saveEditor(true);
        return;
      }
      if (e.altKey && !mod && (e.key === 'p' || e.key === 'P')) { e.preventDefault(); togglePreview(); return; }
      if (e.altKey && !mod && /^[1-6]$/.test(e.key)) {
        e.preventDefault();
        const b = $$('#ed-tabs button[data-etab]')[Number(e.key) - 1];
        if (b) switchEdTab(b.dataset.etab);
        return;
      }
      if (e.key === 'Escape') requestCloseEditor();
    });
  }

  /* ─────────────────────────── 뉴스 프로그램 ─────────────────────────── */
  const loadPrograms = guard(async () => {
    S.programs = await API.listPrograms();
    if (!S.news || !S.programs.some(p => p.id === S.news)) S.news = (S.programs[0] || {}).id || '';
    renderNewsTabs();
    renderProgramList();
  });

  function renderNewsTabs() {
    const box = $('#cue-news-tabs');
    if (!box) return;
    const sums = S.cueSummaries || [];
    box.innerHTML = S.programs.map(p => {
      const c = sums.find(x => x.news_id === p.id && x.date === S.cueDate);
      const badge = c ? `<span class="mini ${c.status === 'confirmed' ? 'confirmed' : ''}">${c.status === 'confirmed' ? '확정' : c.count + '건'}</span>` : '';
      return `<button type="button" data-news="${p.id}" class="${p.id === S.news ? 'on' : ''}">${esc(p.name)}${badge}</button>`;
    }).join('') + (isAdmin() ? '<button type="button" class="addnews" data-news-add="1">+ 뉴스</button>' : '');
  }

  function renderProgramList() {
    const box = $('#program-list');
    if (!box || !isAdmin()) return;
    box.innerHTML = S.programs.map(p => `
      <div class="prow" data-pid="${esc(p.id)}">
        <input value="${esc(p.name)}" data-pact="name" aria-label="뉴스 이름">
        <input value="${esc(p.air_time || '')}" data-pact="airtime" class="airtime"
               placeholder="방송시각 0820" inputmode="numeric" maxlength="9" aria-label="방송 시간 HHmm 또는 HHmmHHmm">
        <span class="pid">${esc(p.id)}</span>
        <button class="btn tiny ghost" data-pact="del">삭제</button>
      </div>`).join('') || '<p class="hint">등록된 뉴스가 없습니다.</p>';
    $$('#program-list .prow').forEach(row => {
      const pid = row.dataset.pid;
      $('input', row).addEventListener('change', guard(async (e) => {
        await API.updateProgram(pid, { name: e.target.value.trim() });
        await loadPrograms();
        if (pid === S.news) await loadCue();
        toast('뉴스 이름을 바꿨습니다.');
      }));
      $('[data-pact="airtime"]', row).addEventListener('change', guard(async (e) => {
        const digits = (e.target.value || '').replace(/\D/g, '');
        if (digits && digits.length !== 4 && digits.length !== 8) {
          return toast('방송 시각은 0820(시작) 또는 17101730(시작-끝)처럼 적어 주세요.');
        }
        await API.updateProgram(pid, { air_time: digits });
        await loadPrograms();
        const shown = digits.length === 8
          ? digits.slice(0, 2) + ':' + digits.slice(2, 4) + '-' + digits.slice(4, 6) + ':' + digits.slice(6)
          : digits ? digits.slice(0, 2) + ':' + digits.slice(2) : '';
        toast(digits ? '방송 시간을 ' + shown + ' 으로 저장했습니다.' : '방송 시간을 지웠습니다.');
      }));
      $('[data-pact="del"]', row).addEventListener('click', guard(async () => {
        const ok = await confirmBox('이 뉴스를 지울까요?\n이 뉴스로 만든 큐시트가 있으면 지울 수 없습니다.', '삭제');
        if (!ok) return;
        await API.deleteProgram(pid);
        await loadPrograms();
        await loadCue();
        toast('뉴스를 지웠습니다.');
      }));
    });
  }

  /* ─────────────────────────── 큐시트(뉴스별) ─────────────────────────── */
  let cueLoadSeq = 0;
  const loadCue = guard(async () => {
    // 뉴스 탭·날짜를 빠르게 바꿀 때 늦게 끝난 이전 요청이 새 큐시트를 덮어쓰지 않도록 요청 번호를 매긴다
    const seq = ++cueLoadSeq;
    const date = S.cueDate;
    const news = currentNews();
    const summaries = await API.listCuesheets(date).catch(() => []);
    if (seq !== cueLoadSeq) return;
    S.cueSummaries = summaries;
    let cue = null;
    try { cue = await API.getCuesheet(date, news); } catch (e) { cue = null; }
    if (seq !== cueLoadSeq) return;
    // v2.0.2 — 빈 큐시트(0건)이고 데스크(편집 권한)이면 프로그램 기본 틀을 자동으로 채운다.
    // 이미 항목이 있는 큐시트(≥1건)는 절대 건드리지 않는다(서버도 409 로 막는다).
    if (isDesk() && (!cue || !(cue.items || []).length) && !(cue && cue.skeleton_seeded)) {
      try { cue = await API.applyCueSkeleton(date, news); } catch (e) { /* 권한·잠금 등은 조용히 빈 화면 유지 */ }
    }
    if (seq !== cueLoadSeq) return;
    if (date !== S.cueDate || news !== currentNews()) return;   // 그새 다른 탭·날짜로 바뀌었으면 버린다
    S.cue = cue || { date, news_id: news, news_name: newsName(news), title: '', status: 'draft',
                     locked: false, target_sec: 0, items: [], rev: 1 };
    S.pickPreviewId = null;
    // v2.2.0 — 다른 날짜·뉴스 시트로 바꾸면 실행 취소 스택을 비운다(시트별 메모리)
    if (S.cueUndoSheet !== (date + '|' + news)) resetCueUndo(date + '|' + news);
    if (S.lastBreakingSeq === null || S.lastBreakingSeq === undefined) {
      const be0 = S.cue.breaking_event || {};
      S.lastBreakingSeq = be0.seq || '';
    }
    const itemIds = (S.cue.items || []).map(i => i.id);
    if (S.deepItem) {
      if (itemIds.includes(S.deepItem)) S.selItemId = S.deepItem;
      S.deepItem = '';
    }
    if (!S.selItemId || !itemIds.includes(S.selItemId)) {
      const pick = (S.cue.items || [])[2] || (S.cue.items || [])[0];
      S.selItemId = pick ? pick.id : null;
    }
    $('#cue-date').value = date;
    $('#cue-title').value = S.cue.title || '';
    $('#cue-title').placeholder = '예: ' + newsName(news) + ' 헤드라인';
    $('#cue-target').value = S.cue.target_sec ? mmss(S.cue.target_sec) : '';
    const stf = S.cue.staff || {};
    const myName = (API.me && API.me.name) || '';
    $('#cue-staff-writer').value = stf.writer || (isDesk() ? myName : '') || '';
    $('#cue-staff-anchor').value = stf.anchor || '';
    $('#cue-staff-td').value = stf.td || '';
    $('#cue-staff-pd').value = stf.pd || '';
    renderNewsTabs();
    updateNavToday();
    renderCue();
    loadUbcStatus();
    await loadPicker();
  });

  const VIDEO_META = {
    '': { icon: 'i-read-none', label: '없음', short: '—' },
    male: { icon: 'i-anchor-m', label: '남자 앵커', short: '남' },
    female: { icon: 'i-anchor-f', label: '여자 앵커', short: '여' },
    both: { icon: 'i-two', label: '남+여 투샷', short: '투샷' },
    vcr: { icon: 'i-vcr', label: 'VCR 完', short: 'VCR 完' },
    male_vcr: { icon: 'i-anchor-m', label: '남자 앵커 + VCR', short: '남+VCR', vcr: true },
    female_vcr: { icon: 'i-anchor-f', label: '여자 앵커 + VCR', short: '여+VCR', vcr: true },
    both_vcr: { icon: 'i-two', label: '남+여 투샷 + VCR', short: '투샷+VCR', vcr: true },
  };
  /* AUDIO 칸 — 사진 양식 그대로 A / A S / A/VCR R / VCR 完 */
  const AUDIO_TEXT = { '': '', a: 'A', a_s: 'A S', a_r: 'A R', a_t: 'A T', a_i: 'A I', a_sb: 'A SB',
    a_v: 'A V', a_vcr: 'A/VCR', a_vcr_r: 'A/VCR R', vcr: 'VCR 完' };
  const AUDIO_NAME = { '': '없음', a: 'A (멘트)', a_s: 'A S (단신)', a_r: 'A R (리포트 멘트)',
    a_t: 'A T (대담)', a_i: 'A I (인터뷰)', a_sb: 'A SB (스팟)', a_v: 'A V (영상)',
    a_vcr: 'A/VCR (멘트+영상)', a_vcr_r: 'A/VCR R (리포트)', vcr: 'VCR 完 (완제품)' };
  const KIND_META = {
    '전타이틀': { icon: 'i-title-in', label: '전타이틀' },
    '후타이틀': { icon: 'i-title-out', label: '후타이틀' },
    '광고': { icon: 'i-ad', label: '광고' },
    'CM': { icon: 'i-ad', label: 'CM' },
    '오늘의 영상': { icon: 'i-vod', label: '오늘의 영상' },
    '주요 단신': { icon: 'i-brief', label: '주요 단신' },
    '단신': { icon: 'i-brief', label: '단신' },
    '로고': { icon: 'i-cg', label: '로고' },
    '오프닝 타이틀': { icon: 'i-title-in', label: '오프닝 타이틀' },
    '엔딩 타이틀': { icon: 'i-title-out', label: '엔딩 타이틀' },
    '예고': { icon: 'i-vod', label: '예고·브릿지' },
    '날씨': { icon: 'i-sun', label: '날씨' },
    '시보': { icon: 'i-clock', label: '시보' },
  };

  /* VIDEO 칸 — 남/여/투샷은 보도국 캐릭터 이미지(A-M · A-F · 2S)로 그린다 */
  const READ_IMG = { male: 'assets/icons/anchor_m.png', female: 'assets/icons/anchor_f.png', both: 'assets/icons/anchor_2s.png',
    male_vcr: 'assets/icons/anchor_m.png', female_vcr: 'assets/icons/anchor_f.png', both_vcr: 'assets/icons/anchor_2s.png' };
  function readPicker(it, disabled) {
    const cur = it.read || '';
    const meta = VIDEO_META[cur] || VIDEO_META[''];
    const img = READ_IMG[cur];
    const inner = img ? `<img src="${img}" alt="${esc(meta.short)}">` : `<svg class="ic"><use href="#${meta.icon}"/></svg>`;
    return `<span class="readpick r-${cur || 'none'}" title="VIDEO — ${meta.label} · 캐릭터를 누르면 남→여→투샷 순환">
      <button type="button" class="rp-cycle" data-act="anchor-cycle" title="클릭: 남→여→투샷 순환" ${disabled ? 'disabled' : ''}>${inner}</button>
      <select data-act="read" aria-label="VIDEO 아이콘" ${disabled ? 'disabled' : ''}>
        ${Object.keys(VIDEO_META).map(k => `<option value="${k}" ${k === cur ? 'selected' : ''}>${VIDEO_META[k].short}</option>`).join('')}
      </select>
    </span>`;
  }

  function formatOptions(cur) {
    const list = (!cur || CUE_FORMAT_OPTIONS.includes(cur)) ? CUE_FORMAT_OPTIONS.slice() : CUE_FORMAT_OPTIONS.concat([cur]);
    return list.map(f => `<option value="${esc(f)}" ${f === cur ? 'selected' : ''}>${f ? esc(f) : '형식'}</option>`).join('');
  }

  /* ───────────── v2.0.2 컨텍스트(항목)별 아이콘 그룹 ─────────────
     모든 30종을 한번에 띄우지 않고 누른 칸의 그룹만 보여 준다.
       anchor → 남(A-M)·여(A-F)·투샷(2S) 3개
       video  → 영상·소스 + 현장 중계·전송 11종
       audio  → MIC ON/OFF + 오디오 5종
       status → 편성·상태 + 제보/속보 9종 */
  const PICKER_CTX = {
    anchor: { title: '앵커 선택', sub: '누가 읽는지 — 남(A-M) · 여(A-F) · 투샷(2S) 3개만', keys: [] },
    video: { title: '영상·중계 아이콘', sub: '영상·소스 + 현장 중계·전송',
      keys: ['vcr', 'vcr_done', 'cg', 'arch', 'chart', 'sng', 'lte', 'drone', 'tel', 'zoom', 'cam'] },
    audio: { title: '오디오 · MIC', sub: 'MIC ON(유지) / MIC OFF + 오디오 5종',
      keys: ['nat', 'nar', 'bgm', 'mute', 'trans'] },
    status: { title: '편성·상태 배지', sub: '편성·상태 + 제보/속보',
      keys: ['title', 'head', 'cm', 'float', 'ok', 'emb', 'noclip', 'sns', 'brk'] },
    all: { title: '전체 아이콘', sub: '5그룹 30종', keys: null },
  };
  const PICKER_CTX_CUSTOM_GROUPS = { video: ['field', 'video'], audio: ['audio'], status: ['status'] };
  const ANCHOR_ICON_KEYS = ['am', 'af', '2s'];
  const STATUS_CHIP_KEYS = PICKER_CTX.status.keys.concat(['gst', 'live']);
  const PICKER_CTX_KEYS_FOR_TEST = { anchor: [], video: PICKER_CTX.video.keys.slice(), audio: PICKER_CTX.audio.keys.slice(), status: PICKER_CTX.status.keys.slice() };

  function allIconsList() {
    if (S.icons && S.icons.icons && S.icons.icons.length) return S.icons.icons;
    return (window.NDIcons ? NDIcons.icons.map(i => ({ ...i, custom: false })) : []);
  }
  function iconGroupsList() {
    if (S.icons && S.icons.groups && S.icons.groups.length) return S.icons.groups;
    return (window.NDIcons ? NDIcons.groups : []);
  }
  /* ctx 그룹에 해당하는 아이콘만 골라낸다(커스텀 아이콘은 자기 그룹이 속하면 함께 포함). */
  function iconsInCtx(ctx) {
    const all = allIconsList();
    const def = PICKER_CTX[ctx];
    if (!def || !def.keys) return all;
    const set = new Set(def.keys);
    const cg = PICKER_CTX_CUSTOM_GROUPS[ctx] || [];
    return all.filter(i => set.has(i.key) || (i.custom && cg.includes(i.group)));
  }
  function badgeKeysOf(it) {
    return (it.icon_badges || it.icons || []).filter(k => k !== 'float' && !ANCHOR_ICON_KEYS.includes(k));
  }
  function keysIn(it, keys) { return badgeKeysOf(it).filter(k => keys.includes(k)); }
  function chipBadgesHtml(keys) {
    if (!keys.length || !window.NDIcons) return '<span class="chip-plus">＋</span>';
    const extra = iconsExtraMap();
    return keys.map(k => {
      const info = NDIcons.iconInfo(k, extra);
      if (!info) return '';
      if (info.custom && info.data_url) return `<span class="cbadge custom" title="${escAttr(info.label || info.abbr)}"><img src="${info.data_url}" alt=""></span>`;
      return `<span class="cbadge" title="${escAttr((info.abbr || '') + ' · ' + (info.label || ''))}">${NDIcons.badgeSvg(info, { size: 22 })}</span>`;
    }).join('');
  }
  /* 행 선택 칩 — 누르면 그 항목의 아이콘 팝업만 연다 */
  function anchorChip(it, disabled) {
    const cur = it.read || '';
    const meta = VIDEO_META[cur] || VIDEO_META[''];
    const img = READ_IMG[cur];
    const inner = img ? `<img src="${img}" alt="">` : `<svg class="ic"><use href="#i-user"/></svg>`;
    return `<button type="button" class="rowchip anchor-chip ${cur ? 'on' : 'empty'}" data-act="anchor"
      title="앵커 선택 — 누르면 남(A-M) · 여(A-F) · 투샷(2S) 3개만 나옵니다" ${disabled ? 'disabled' : ''}>
      <span class="chip-ic">${inner}</span><span class="chip-k">앵커</span><b class="chip-v">${cur ? esc(meta.short) : '선택'}</b></button>`;
  }
  function videoChip(it, disabled) {
    const keys = keysIn(it, PICKER_CTX.video.keys);
    return `<button type="button" class="rowchip video-chip ${keys.length ? 'has' : ''}" data-act="video"
      title="영상·소스 · 현장 중계 아이콘 선택 (${keys.length}개 붙음)" ${disabled ? 'disabled' : ''}>
      <span class="chip-k">영상·중계</span><span class="chip-badges">${chipBadgesHtml(keys)}</span></button>`;
  }
  function audioChip(it, disabled) {
    const keys = keysIn(it, PICKER_CTX.audio.keys);
    return `<button type="button" class="rowchip audio-chip ${it.mic_on ? 'mic-on' : 'mic-off'}" data-act="audio"
      title="MIC ON(유지) / MIC OFF · 오디오(NAT·NAR·BGM·무음·통역) 선택" ${disabled ? 'disabled' : ''}>
      <span class="chip-k">MIC</span><b class="chip-v">${it.mic_on ? 'ON' : 'OFF'}</b>
      <span class="chip-k sub">오디오</span><span class="chip-badges">${chipBadgesHtml(keys)}</span></button>`;
  }
  function statusChip(it, disabled) {
    const keys = keysIn(it, STATUS_CHIP_KEYS);
    return `<button type="button" class="rowchip status-chip ${keys.length ? 'has' : ''}" data-act="statusicons"
      title="편성·상태 + 제보/속보 배지 선택 (${keys.length}개 붙음)" ${disabled ? 'disabled' : ''}>
      <span class="chip-k">편성·상태</span><span class="chip-badges">${chipBadgesHtml(keys)}</span></button>`;
  }

  /* 행 표시 — AUDIO(사진 양식의 A/A·VCR 글자) · P(프롬프터) · S(서브·슬레이트 번호) */
  function audioPicker(it, disabled) {
    const cur = it.audio || '';
    return `<span class="audiopick a-${cur || 'none'}" title="AUDIO — ${AUDIO_NAME[cur] || '없음'}">
      <select data-act="audio" aria-label="AUDIO 표시" ${disabled ? 'disabled' : ''}>
        ${Object.keys(AUDIO_TEXT).map(k => `<option value="${k}" ${k === cur ? 'selected' : ''}>${AUDIO_TEXT[k] || 'AUDIO'}</option>`).join('')}
      </select>
    </span>`;
  }

  function marksLine(it, disabled) {
    return `<span class="marks">
      ${audioPicker(it, disabled)}
      <button type="button" class="pchip ${it.prompter ? 'on' : ''}" data-act="prompter" title="프롬프터(P) 표시" ${disabled ? 'disabled' : ''}>P</button>
      <label class="slatebox" title="S — 서브·슬레이트 번호">S
        <input data-act="slate" value="${esc(it.slate || '')}" inputmode="numeric" maxlength="6"
               placeholder="0" ${disabled ? 'disabled' : ''}></label>
    </span>`;
  }

  function kindBadge(it) {
    if (!it.custom || it.placeholder) return '';
    if (it.type === '기타' && (it.fmt || String(it.title || '').includes('멘트'))) return '';
    const meta = KIND_META[it.type] || { icon: 'i-doc', label: it.type || '비기사' };
    return `<span class="kind k-${esc(it.type || '기타')}"><svg class="ic"><use href="#${meta.icon}"/></svg>${esc(meta.label)}</span>`;
  }

  function iconsExtraMap() {
    const map = {};
    ((S.icons && S.icons.icons) || []).forEach(i => { if (i.custom) map[i.key] = i; });
    return map;
  }

  function badgesHtml(keys) {
    const list = (keys || []).filter(k => k !== 'float');
    if (!list.length || !window.NDIcons) return '';
    const extra = iconsExtraMap();
    return list.map(k => {
      const info = NDIcons.iconInfo(k, extra);
      if (!info) return '';
      if (info.custom && info.data_url) return `<span class="cbadge custom" title="${escAttr(info.label || info.abbr)}"><img src="${info.data_url}" alt=""></span>`;
      return `<span class="cbadge" title="${escAttr((info.abbr || '') + ' · ' + (info.label || ''))}">${NDIcons.badgeSvg(info, { size: 28 })}</span>`;
    }).join('');
  }

  function runIconsHtml(it) {
    const keys = (it.icon_badges || it.icons || []).filter(k => k !== 'float');
    const inner = badgesHtml(keys);
    return inner ? `<span class="run-icons">${inner}</span>` : '';
  }
  function escAttr(s) { return String(s || '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

  function renderBtBar(c) {
    const bar = $('#bt-bar');
    if (!bar) return;
    const bt = (c && c.back_timing) || null;
    S.bt = bt;
    if (!bt) { bar.className = 'btbar'; bar.innerHTML = '<span class="bt-lbl">BACK-TIMING</span><span class="bt-val">—</span><span class="bt-meta">목표 종료 시각을 설정하면 오버/언더를 계산합니다.</span>'; return; }
    const state = bt.state && bt.state !== 'none' ? bt.state : (bt.diff_sec > 0 ? 'over' : bt.diff_sec < 0 ? 'under' : 'normal');
    const diff = bt.diff_sec === null || bt.diff_sec === undefined ? '—' : bt.diff_text;
    const kind = bt.diff_sec === null || bt.diff_sec === undefined ? '' : (bt.diff_sec > 0 ? '초과' : bt.diff_sec < 0 ? '여유' : '적정');
    const hasTarget = !!(bt.target_sec && bt.diff_sec !== null && bt.diff_sec !== undefined);
    const badgeCls = !hasTarget ? 'none' : (state === 'over' ? 'over' : state === 'under' ? 'under' : 'normal');
    const badgeWord = !hasTarget ? '' : (state === 'over' ? '초과' : state === 'under' ? '여유' : '적정');
    const badgeHtml = hasTarget ? `<span class="bt-state ${badgeCls}" id="bt-state-badge" title="목표 방송 시간 ${esc(bt.target_text || '')} 대비">${esc(diff)} ${badgeWord}</span>` : '';
    const now = new Date();
    const nowText = pad2(now.getHours()) + ':' + pad2(now.getMinutes()) + ':' + pad2(now.getSeconds());
    const end = bt.target_end || '—';
    const used = bt.used_text || '00:00', target = bt.target_text || '00:00';
    const detail = bt.target_sec ? `누적 ${used} / 목표 ${target} (${kind || '적정'})` : '목표 방송 시간 미설정';
    bar.className = 'btbar ' + (state === 'over' ? 'over' : state === 'under' ? 'under' : state === 'normal' ? 'normal' : '');
    // v2.2.2 — 슬림 상태바 한 줄용: 누적·목표 상세는 요약 칩과 겹치므로 빼고 목표 종료·현재 시각만(간격 분리)
    bar.innerHTML = `<span class="bt-lbl">BACK-TIMING</span><span class="bt-val">${esc(diff)}</span>${badgeHtml}`
      + `<span class="bt-meta">목표 종료 <b>${esc(end)}</b> · 현재 <b class="bt-now">${nowText}</b></span><span class="spacer"></span>`
      + `<span class="bt-tag">FLOAT ${bt.float_count || 0}</span><span class="bt-tag">BREAK ${bt.break_count || 0}</span>`;
  }
  function startBtTimer() {
    if (S.btTimer) clearInterval(S.btTimer);
    S.btTimer = setInterval(() => {
      if (S.view !== 'cuesheet' || !S.bt) return;
      const now = new Date();
      const el = document.querySelector('#bt-bar .bt-now');
      if (el) el.textContent = pad2(now.getHours()) + ':' + pad2(now.getMinutes()) + ':' + pad2(now.getSeconds());
    }, 1000);
  }

  function paletteBadgeHtml(i) {
    let inner;
    if (i.custom && i.data_url) inner = `<img src="${i.data_url}" alt="${escAttr(i.label || i.abbr)}" style="width:100%;height:100%;object-fit:contain;display:block;border-radius:10px">`;
    else if (i.svg) inner = i.svg;
    else inner = NDIcons.badgeSvg(i, { size: 38 });
    const tip = (i.abbr || '') + ' · ' + (i.label || '') + (i.num ? ' · 번호 ' + i.num : '') + (i.custom ? ' · 커스텀' : '');
    return `<button type="button" class="palette-badge${i.custom ? ' custom' : ''}" data-ikey="${esc(i.key)}" data-group="${esc(i.group || '')}" title="${escAttr(tip)}">${inner}</button>`;
  }
  function renderPalette() {
    const box = $('#icon-palette');
    if (!box) return;
    if (!window.NDIcons) { box.innerHTML = ''; return; }
    const ctx = S.iconCtx || 'all';
    box.dataset.ctx = ctx;
    // 앵커는 큰 캐릭터 카드 3장(#ip-anchor)으로 따로 그린다
    if (ctx === 'anchor') { box.innerHTML = ''; return; }
    if (ctx !== 'all') {
      const rows = iconsInCtx(ctx);
      const def = PICKER_CTX[ctx] || {};
      box.innerHTML = `<div class="palette-group ctx-group" data-group="${esc(ctx)}">`
        + `<span class="pg-label">${esc(def.sub || '')} · ${rows.length}종</span>`
        + `<div class="palette-badges">${rows.map(paletteBadgeHtml).join('')}</div></div>`;
      renderPaletteActive();
      return;
    }
    const groups = iconGroupsList();
    const all = allIconsList();
    box.innerHTML = groups.map(g => {
      const rows = all.filter(i => i.group === g.key);
      if (!rows.length) return '';
      return `<div class="palette-group" data-group="${esc(g.key)}"><span class="pg-label">${esc(g.name)} · ${rows.length}종</span><div class="palette-badges">${rows.map(paletteBadgeHtml).join('')}</div></div>`;
    }).join('');
    renderPaletteActive();
  }
  function renderPaletteActive() {
    const box = $('#icon-palette');
    if (!box) return;
    let set;
    if (S.iconItemId) {
      set = new Set(S.iconDraft || []);
      if (S.iconDraftFloat) set.add('float');
    } else {
      const it = (S.cue && S.cue.items || []).find(x => x.id === S.selItemId) || null;
      set = new Set(it ? (it.icons || []) : []);
      if (it && it.float) set.add('float');
    }
    $$('.palette-badge', box).forEach(b => b.classList.toggle('on', set.has(b.dataset.ikey)));
  }

  async function loadUbcStatus() {
    if (!API.ubcStatus) return;
    try { S.ubcStatus = await API.ubcStatus(); } catch (e) { S.ubcStatus = null; }
    renderDelivery();
  }
  function renderDelivery() {
    const box = $('#cue-delivery-body');
    if (!box) return;
    const ubc = S.ubcStatus;
    const hooks = (S.status && S.status.settings && S.status.settings.hooks) || {};
    const set = (id, text, amber) => {
      const el = $('#' + id);
      if (!el) return;
      el.textContent = text;
      el.className = 'val' + (amber ? ' amber' : '');
      const row = el.closest('.strow');
      const dot = row && row.querySelector('.dot');
      if (dot) dot.className = 'dot' + (amber ? ' amber' : '');
    };
    if (!ubc) { set('st-oracle', '상태 확인 중', true); set('st-sony', '상태 확인 중', true); set('st-maxnine', '대기', false); }
    else {
      const oracle = ubc.mode === 'oracle' ? (ubc.oracle && ubc.oracle.configured ? '연결됨' : '환경변수 필요') : '모의 DB 연결됨';
      set('st-oracle', oracle, !(ubc.mode !== 'oracle' || (ubc.oracle && ubc.oracle.configured)));
      const sonyPath = ubc.paths && (ubc.paths.sony_dir || ubc.paths.export_dir);
      set('st-sony', sonyPath ? '쓰기 가능 · 설정됨' : '기본 폴더(data/outbox/ubc)', !sonyPath);
      set('st-maxnine', (ubc.paths && ubc.paths.sch_dir) ? 'Sch 폴더 연결됨' : '파일 수신 대기(기본)', !(ubc.paths && ubc.paths.sch_dir));
    }
    const lc = hooks.livecg_enabled && hooks.livecg_url_set ? 'JSON 훅 활성' : 'JSON 훅 준비(비활성)';
    set('st-livecg', lc, !(hooks.livecg_enabled && hooks.livecg_url_set));
    const fbtn = $('#btn-ubc-finalize');
    if (fbtn) fbtn.textContent = (S.cue && S.cue.finalized) ? '방송완료 취소' : '방송완료 확정';
  }
  function updateMePerm() {
    const box = $('#cue-perm-body');
    if (!box || !S.me) return;
    const role = S.me.role || '';
    const info = S.roles.find(r => r.key === role);
    const desc = info ? info.desc : '';
    box.innerHTML = `<div><b style="color:#111827">${esc(S.me.name)}</b> · ${esc(roleLabelOf(role))}</div><div style="margin-top:3px">${esc(desc)}</div>`;
  }

  /* ═══════════════════ v2.2.0 — 큐시트 SKIP(보류) · 실행 취소 · 시간 오차 바 · 우클릭 메뉴 ═══════════════════ */
  const CUE_UNDO_MAX = 25;
  function cueNewId() { return 'it_' + Math.random().toString(36).slice(2, 10); }
  function blankCueItem(title) {
    return { id: cueNewId(), article_id: '', custom: true, title: title || '빈 줄', type: '기타',
      duration_sec: 0, status: '대기', breaking: false, note: '더블클릭해서 기사 선택', read: '', audio: '',
      prompter: false, slate: '', fmt: '', placeholder: true, mic: '', icons: [], symbols: [],
      float: false, break: false, row_kind: '', skipped: false, evcr_clip: null };
  }
  function cueSheetKey() { return (S.cueDate || '') + '|' + currentNews(); }
  function resetCueUndo(key) { S.cueUndo = []; S.cueRedo = []; S.cueUndoSheet = key || ''; updateCueUndoUi(); }
  function updateCueUndoUi() {
    const has = S.cueUndo.length > 0;
    const last = has ? (S.cueUndo[S.cueUndo.length - 1].label || '') : '';
    const title = has ? ('실행 취소 (Ctrl+Z) — ' + last) : '되돌릴 작업이 없습니다';
    ['#cue-undo-btn'].forEach(sel => {
      const b = $(sel);
      if (!b) return;
      b.disabled = !has;
      b.title = title;
    });
  }
  function pushCueUndo(label) {
    if (!S.cue) return;
    if (S.cueUndoSheet !== cueSheetKey()) resetCueUndo(cueSheetKey());
    S.cueUndo.push({ label: label || '작업', items: JSON.parse(JSON.stringify(plainItems())), selItemId: S.selItemId || null });
    if (S.cueUndo.length > CUE_UNDO_MAX) S.cueUndo.shift();
    S.cueRedo = [];
    updateCueUndoUi();
  }
  const cueApplySnapshot = guard(async (snap, msg) => {
    if (!snap) return;
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: JSON.parse(JSON.stringify(snap.items || [])) });
    const ids = ((S.cue || {}).items || []).map(x => x.id);
    if (snap.selItemId && ids.includes(snap.selItemId)) S.selItemId = snap.selItemId;
    else if (!ids.includes(S.selItemId)) S.selItemId = ids[0] || null;
    if (S.cueB4Sel && !ids.includes(S.cueB4Sel.itemId)) S.cueB4Sel = null;
    renderCue();
    syncPickerUsedBadges();
    toast(msg || '되돌렸습니다.');
  });
  const cueUndo = guard(async () => {
    if (!S.cueUndo.length) return toast('되돌릴 작업이 없습니다.');
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    const snap = S.cueUndo.pop();
    S.cueRedo.push({ label: snap.label, items: JSON.parse(JSON.stringify(plainItems())), selItemId: S.selItemId || null });
    if (S.cueRedo.length > CUE_UNDO_MAX) S.cueRedo.shift();
    await cueApplySnapshot(snap, '되돌렸습니다 · ' + snap.label + ' (Ctrl+Y 재실행)');
  });
  const cueRedo = guard(async () => {
    if (!S.cueRedo.length) return toast('다시 실행할 작업이 없습니다.');
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    const snap = S.cueRedo.pop();
    S.cueUndo.push({ label: snap.label, items: JSON.parse(JSON.stringify(plainItems())), selItemId: S.selItemId || null });
    if (S.cueUndo.length > CUE_UNDO_MAX) S.cueUndo.shift();
    await cueApplySnapshot(snap, '다시 실행했습니다 · ' + snap.label);
  });
  const cueInsertBlankAt = guard(async (anchorId, where) => {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    pushCueUndo(where === 'before' ? '위에 빈 줄 추가' : '아래에 빈 줄 추가');
    const items = plainItems();
    const at = items.findIndex(x => x.id === anchorId);
    const pos = at < 0 ? items.length : (where === 'before' ? at : at + 1);
    const blank = blankCueItem('빈 줄');
    items.splice(pos, 0, blank);
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items });
    S.selItemId = blank.id;
    renderCue(); syncPickerUsedBadges();
    toast(`No.${String(pos + 1).padStart(2, '0')}에 빈 줄을 추가했습니다 · 더블클릭해서 기사 선택`);
  });
  const cueAppendBlank = guard(async () => {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    pushCueUndo('빈 줄 추가');
    const items = plainItems();
    const blank = blankCueItem('빈 줄');
    items.push(blank);
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items });
    S.selItemId = blank.id;
    renderCue(); syncPickerUsedBadges();
    toast('맨 아래에 빈 줄을 추가했습니다 · 더블클릭해서 기사 선택');
  });
  const cueDuplicateItem = guard(async (itemId) => {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    const it = cueItemById(itemId);
    if (!it) return;
    pushCueUndo('복제');
    const items = plainItems();
    const at = items.findIndex(x => x.id === itemId);
    if (at < 0) return;
    const copy = Object.assign({}, JSON.parse(JSON.stringify(items[at])), { id: cueNewId(), evcr_clip: null });
    items.splice(at + 1, 0, copy);
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items });
    S.selItemId = copy.id;
    renderCue(); syncPickerUsedBadges();
    toast('복제했습니다 · ' + (it.title || ''));
  });
  const cueMoveItem = guard(async (itemId, dir) => {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    const items = ((S.cue || {}).items || []);
    const idx = items.findIndex(x => x.id === itemId);
    if (idx < 0) return;
    if (dir === 'up' && idx === 0) return toast('이미 맨 위입니다.');
    if (dir === 'down' && idx === items.length - 1) return toast('이미 맨 아래입니다.');
    pushCueUndo(dir === 'up' ? '위로 이동' : '아래로 이동');
    S.cue = await API.moveCueItem(S.cueDate, currentNews(), itemId, dir);
    S.selItemId = itemId;
    renderCue();
    toast((dir === 'up' ? '위로' : '아래로') + ' 옮겼습니다 · ' + ((cueItemById(itemId) || {}).title || ''));
  });
  const cueRemoveItem = guard(async (itemId, opts) => {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    const it = cueItemById(itemId);
    if (!it) return;
    pushCueUndo('삭제');
    S.cue = await API.removeCueItem(S.cueDate, currentNews(), itemId);
    const ids = ((S.cue || {}).items || []).map(x => x.id);
    if (S.selItemId === itemId) S.selItemId = ids[0] || null;
    if (S.cueB4Sel && S.cueB4Sel.itemId === itemId) S.cueB4Sel = null;
    renderCue(); syncPickerUsedBadges();
    if (!(opts && opts.silent)) toast('삭제했습니다 · ' + (it.title || '') + ' — Ctrl+Z로 되돌리기');
  });
  const cueToggleSkipped = guard(async (itemId) => {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    const it = cueItemById(itemId);
    if (!it) return;
    pushCueUndo(it.skipped ? 'SKIP 해제' : 'SKIP 표시');
    S.cue = await API.setCueFlags(S.cueDate, currentNews(), itemId, { skipped: !it.skipped });
    S.selItemId = itemId;
    renderCue();
    const now = cueItemById(itemId) || {};
    toast(now.skipped ? ('SKIP(보류) — 누적·실방송·초과/여유에서 뺐습니다 · ' + (it.title || ''))
                     : ('SKIP 해제 — 다시 방송 시간에 포함합니다 · ' + (it.title || '')));
  });
  function syncPickerUsedBadges() {
    const used = new Set(((S.cue || {}).items || []).map(i => i.article_id).filter(Boolean));
    S.pickUsed = used;
    const writable = cueWritableNow();
    const box = $('#pick-list');
    if (box) {
      $$('.pickitem', box).forEach(el => {
        const id = el.dataset.id;
        const isUsed = used.has(id);
        el.classList.toggle('used', isUsed);
        el.setAttribute('draggable', (!isUsed && writable) ? 'true' : 'false');
        el.title = isUsed ? '이미 큐시트에 편성된 기사' : '더블클릭: 선택한 줄 아래에 넣기 · 끌어다 놓기 · 체크해서 일괄 편성';
        const chk = el.querySelector('.pk-check');
        if (chk) {
          chk.disabled = isUsed;
          if (isUsed) {
            chk.checked = false;
            if (S.pickSel) S.pickSel.delete(id);
            el.classList.remove('selected');
          }
        }
        const side = el.querySelector('.pk-side');
        if (!side) return;
        const hasBadge = !!side.querySelector('.pk-used');
        if (isUsed && !hasBadge) {
          $$('.pk-grip, .pk-add, .pk-btns', side).forEach(x => x.remove());
          side.insertAdjacentHTML('beforeend', '<span class="pk-used">편성됨</span>');
        } else if (!isUsed && hasBadge) {
          $$('.pk-used', side).forEach(x => x.remove());
          side.insertAdjacentHTML('beforeend', '<span class="pk-grip" title="끌어다 큐시트에 놓기">⋮⋮</span>'
            + ((writable && TOUCH_UI) ? `<span class="pk-btns"><button type="button" class="pk-add" data-add="${escAttr(id)}" title="큐시트 맨 끝에 넣기" aria-label="맨 끝에 넣기">＋</button></span>` : ''));
        }
      });
    }
    const cnt = $('#pick-count');
    if (cnt && Array.isArray(S.pickList) && S.pickList.length) {
      const possible = S.pickList.filter(a => !used.has(a.id)).length;
      cnt.textContent = `${possible}건 가능 · 전체 ${S.pickList.length}건`;
    }
    renderPickBatchBar();
  }
  function renderCueActionbar(c, used, target) {
    // v2.2.1 — 시간 오차 바 대신 간결한 시간 표시만(총 소요 · 목표) + 전송 시각 배지
    const total = (c && c.total_duration_sec !== undefined)
      ? c.total_duration_sec
      : ((c && c.items) || []).reduce((s, it) => s + (it.duration_sec || 0), 0);
    const tEl = $('#cab-total'), gEl = $('#cab-target');
    if (tEl) tEl.textContent = mmss(total);
    if (gEl) gEl.textContent = target ? mmss(target) : '—';
    const st = $('#cue-send-state');
    if (st) {
      if (c && c.sent_at) {
        st.classList.remove('hidden');
        st.textContent = '전송됨 ' + hhmm(c.sent_at);
        st.title = '송출 파일 전송 시각 ' + String(c.sent_at || '').replace('T', ' ').slice(0, 16)
          + (c.sent_by ? ' · ' + c.sent_by : '') + (c.sent_dir ? ' · ' + c.sent_dir : '');
      } else {
        st.classList.add('hidden');
        st.textContent = '';
      }
    }
    updateCueUndoUi();
  }
  const saveCueNow = guard(async () => {
    if (!S.cue) return;
    if (!isDesk()) return toast('큐시트 저장은 데스크만 할 수 있습니다.');
    if (S.cue.locked || S.cue.status === 'confirmed') return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
    const staff = {
      writer: ($('#cue-staff-writer').value || '').trim(), anchor: ($('#cue-staff-anchor').value || '').trim(),
      td: ($('#cue-staff-td').value || '').trim(), pd: ($('#cue-staff-pd').value || '').trim(),
    };
    const target = parseMMSS($('#cue-target').value);
    const title = ($('#cue-title').value || '').trim();
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { title, target_sec: target, staff, items: plainItems() });
    renderCue();
    toast('큐시트를 저장했습니다.');
  });
  function openCustomItemSheet() {
    if (!cueWritableNow()) return toast('큐시트 편집 권한이 없거나 잠긴 상태입니다.');
    $('#cs-custom-type').value = '전타이틀';
    $('#cs-custom-title').value = '';
    $('#cs-custom-dur').value = '';
    $('#custom-sheet').classList.remove('hidden');
    setTimeout(() => { const t = $('#cs-custom-title'); if (t) t.focus(); }, 40);
  }
  function isCueShortcutsActive(e) {
    if (S.view !== 'cuesheet') return false;
    const view = $('#view-cuesheet');
    if (!view || view.classList.contains('hidden')) return false;
    if (isTextEditingTarget(e.target)) return false;
    if (e.target && e.target.closest && e.target.closest('select')) return false;
    const openPop = ['#b4-row-modal', '#article-picker', '#icon-picker', '#evcr-modal', '#breaking-modal', '#custom-sheet', '#modal'].some(sel => {
      const el = $(sel);
      return el && !el.classList.contains('hidden');
    });
    return !openPop;
  }
  function selectedCueItemId() { return S.selItemId || (S.cueB4Sel && S.cueB4Sel.itemId) || null; }
  function bindCueShortcuts() {
    document.addEventListener('keydown', (e) => {
      if (!isCueShortcutsActive(e)) return;
      const mod = e.ctrlKey || e.metaKey;
      const key = String(e.key || '').toLowerCase();
      if (mod && !e.altKey && key === 'z' && !e.shiftKey) { e.preventDefault(); cueUndo(); return; }
      if (mod && !e.altKey && (key === 'y' || (key === 'z' && e.shiftKey))) { e.preventDefault(); cueRedo(); return; }
      if (mod && !e.altKey && key === 's') { e.preventDefault(); saveCueNow(); return; }
      if (mod && !e.altKey && key === 'd') {
        e.preventDefault();
        const id = selectedCueItemId();
        if (!id) return toast('복제할 행을 먼저 고르세요.');
        cueDuplicateItem(id);
        return;
      }
      if (e.altKey && !mod && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
        e.preventDefault();
        const id = selectedCueItemId();
        if (!id) return toast('옮길 행을 먼저 고르세요.');
        cueMoveItem(id, e.key === 'ArrowUp' ? 'up' : 'down');
        return;
      }
      if (!mod && !e.altKey && e.key === 'Delete') {
        const id = selectedCueItemId();
        if (!id) return;
        e.preventDefault();
        cueRemoveItem(id);
      }
    });
  }

  /* ── 기사 목록·기타 화면의 우클릭 동작 헬퍼 ── */
  const addArticleToCueFlow = guard(async (articleId) => {
    if (!can('cue.edit')) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
    const cueDate = S.cueDate || todayStr();
    const news = currentNews();
    const sameSheet = !!(S.cue && S.cue.date === cueDate && (S.cue.news_id || news) === news);
    if (sameSheet && !cueWritableNow()) return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
    const curItems = sameSheet ? ((S.cue || {}).items || []) : [];
    if (curItems.some(it => it.article_id === articleId)) return toast('이미 큐시트에 편성된 기사입니다.');
    if (sameSheet) pushCueUndo('기사 추가');
    const cue = await API.addCueItem(cueDate, news, articleId);
    if (sameSheet || S.cue) {
      S.cue = cue;
      const added = ((cue && cue.items) || []).slice(-1)[0];
      if (added) S.selItemId = added.id;
      renderCue(); syncPickerUsedBadges();
    }
    toast('큐시트에 추가했습니다 · ' + (newsName(news) || '') + ' ' + cueDate);
  });
  const copyArticleFlow = guard(async (id) => {
    const created = await API.copyArticle(id);
    await loadArticles();
    toast('새 기사 초안으로 복사했습니다.');
    openEditor(created.id);
  });
  const reviewArticleFlow = guard(async (id, decision) => {
    let note = '';
    if (decision === 'reject') {
      note = (window.prompt('반려 사유를 입력하세요. (비우면 취소)') || '').trim();
      if (!note) return;
    }
    await API.reviewArticle(id, decision, note);
    toast(decision === 'approve' ? '승인 완료로 바꿨습니다.' : '반려했습니다.');
    await loadArticles();
  });
  const deleteArticleFlow = guard(async (a) => {
    const ok = await confirmBox('기사를 삭제할까요?\n' + (a.title || ''), '삭제');
    if (!ok) return;
    await API.deleteArticle(a.id);
    if (S.selArticleId === a.id) S.selArticleId = null;
    toast('기사를 삭제했습니다.');
    await loadArticles();
  });
  const openCgModalForArticle = guard(async (a) => {
    // v2.2 — 기사 카드 우클릭·큐시트 행 우클릭·저장 직후 알림 모두 같은 사전 채움 흐름을 쓴다
    await openCgModalForArticleData(a);
  });
  function selectCueRow(itemId, b4) {
    if (!itemId) return;
    S.selItemId = itemId;
    S.pickPreviewId = null;
    $$('#pick-list .pickitem.sel').forEach(x => x.classList.remove('sel'));
    if (b4) {
      // v2.2.2 — 우클릭은 행 선택만(속성 패널은 메뉴의 '속성 패널 열기'로 연다)
      applyB4Sel();
      updatePrompterLinks();
    } else {
      $$('#rundown-list .ritem').forEach(r => r.classList.toggle('sel', r.dataset.item === itemId));
      renderPaletteActive();
    }
    if (S.view === 'cuesheet') renderCueSide(S.cue);
  }

  /* ── 우클릭 컨텍스트 메뉴 (앱 전반 공용 1개) ── */
  const CTX_MENU = { el: null, open: false, items: [], lastFocus: null, attachTimer: null };
  function isTextEditingTarget(t) {
    if (!t || !t.closest) return false;
    if (t.isContentEditable) return true;
    return !!t.closest('input, textarea, [contenteditable="true"], [contenteditable=""]');
  }
  function hasActiveTextSelection() {
    try {
      const sel = window.getSelection && window.getSelection();
      return !!(sel && !sel.isCollapsed && String(sel.toString() || '').trim());
    } catch (e) { return false; }
  }
  function ctxMenuEl() {
    if (CTX_MENU.el) return CTX_MENU.el;
    const el = document.createElement('div');
    el.id = 'nd-ctx-menu';
    el.className = 'nd-ctx-menu hidden';
    el.setAttribute('role', 'menu');
    el.setAttribute('aria-label', '우클릭 메뉴');
    el.tabIndex = -1;
    document.body.appendChild(el);
    el.addEventListener('click', (e) => {
      const b = e.target.closest('button.nd-ctx-item');
      if (!b || b.disabled) return;
      e.preventDefault(); e.stopPropagation();
      const item = CTX_MENU.items[Number(b.dataset.ctxI)];
      closeCtxMenu();
      if (item && typeof item.action === 'function') {
        try {
          const r = item.action();
          if (r && r.catch) r.catch(err => toast((err && err.message) || '실행하지 못했습니다.'));
        } catch (err) { toast((err && err.message) || '실행하지 못했습니다.'); }
      }
    });
    el.addEventListener('contextmenu', (e) => e.preventDefault());
    el.addEventListener('mousedown', (e) => e.stopPropagation());
    CTX_MENU.el = el;
    return el;
  }
  function ctxMenuOnScroll(e) {
    const el = CTX_MENU.el;
    if (!el || !CTX_MENU.open) return;
    // 메뉴 자체의 스크롤(항목이 많을 때)은 유지하고, 페이지·바깥 목록이 스크롤되거나 blur·resize 면 닫는다
    if (e && e.type === 'scroll' && e.target && e.target.nodeType === 1 && el.contains(e.target)) return;
    closeCtxMenu();
  }
  function ctxMenuOutsideDown(e) {
    const el = CTX_MENU.el;
    if (el && el.contains(e.target)) return;
    closeCtxMenu();
  }
  function ctxMenuKeydown(e) {
    const el = CTX_MENU.el;
    if (!el || !CTX_MENU.open) return;
    const btns = Array.from(el.querySelectorAll('button.nd-ctx-item:not([disabled])'));
    const cur = btns.indexOf(document.activeElement);
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeCtxMenu(true); return; }
    if (e.key === 'Tab') { closeCtxMenu(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); e.stopPropagation();
      if (!btns.length) return;
      const dir = e.key === 'ArrowDown' ? 1 : -1;
      const next = cur < 0 ? (dir > 0 ? 0 : btns.length - 1) : (cur + dir + btns.length) % btns.length;
      btns[next].focus();
    } else if (e.key === 'Home') { e.preventDefault(); if (btns[0]) btns[0].focus(); }
    else if (e.key === 'End') { e.preventDefault(); if (btns.length) btns[btns.length - 1].focus(); }
  }
  function closeCtxMenu(restoreFocus) {
    const el = CTX_MENU.el;
    if (!el || !CTX_MENU.open) return;
    CTX_MENU.open = false;
    CTX_MENU.items = [];
    el.classList.add('hidden');
    el.innerHTML = '';
    document.removeEventListener('keydown', ctxMenuKeydown, true);
    document.removeEventListener('mousedown', ctxMenuOutsideDown, true);
    clearTimeout(CTX_MENU.attachTimer);
    window.removeEventListener('scroll', ctxMenuOnScroll, true);
    window.removeEventListener('resize', ctxMenuOnScroll);
    window.removeEventListener('blur', ctxMenuOnScroll);
    if (restoreFocus && CTX_MENU.lastFocus && CTX_MENU.lastFocus.focus) { try { CTX_MENU.lastFocus.focus({ preventScroll: true }); } catch (e) {} }
    CTX_MENU.lastFocus = null;
  }
  function openCtxMenu(x, y, items) {
    items = (items || []).filter(Boolean);
    if (!items.length) return;
    if (CTX_MENU.open) closeCtxMenu();
    const el = ctxMenuEl();
    CTX_MENU.lastFocus = document.activeElement;
    CTX_MENU.items = items;
    el.innerHTML = items.map((it, i) => {
      if (it.sep) return '<div class="nd-ctx-sep" role="separator"></div>';
      if (it.header) return `<div class="nd-ctx-head">${esc(it.header)}</div>`;
      const cls = 'nd-ctx-item' + (it.danger ? ' danger' : '') + (it.checked ? ' checked' : '');
      return `<button type="button" role="menuitem" class="${cls}" data-ctx-i="${i}" ${it.disabled ? 'disabled' : ''}>`
        + `<span class="ci-ico" aria-hidden="true">${it.checked ? '✓' : esc(it.icon || '')}</span>`
        + `<span class="ci-lbl">${esc(it.label)}</span>`
        + (it.hint ? `<kbd class="ci-kbd">${esc(it.hint)}</kbd>` : '')
        + '</button>';
    }).join('');
    el.classList.remove('hidden');
    el.style.visibility = 'hidden';
    el.style.left = '0px';
    el.style.top = '0px';
    const vw = window.innerWidth || document.documentElement.clientWidth || 1024;
    const vh = window.innerHeight || document.documentElement.clientHeight || 768;
    const r = el.getBoundingClientRect();
    const w = r.width, h = r.height, pad = 8;
    let left = Number(x) || 0, top = Number(y) || 0;
    if (left + w > vw - pad) left = Math.max(pad, left - w);
    if (top + h > vh - pad) top = Math.max(pad, vh - h - pad);
    left = Math.min(Math.max(pad, left), Math.max(pad, vw - w - pad));
    top = Math.min(Math.max(pad, top), Math.max(pad, vh - h - pad));
    el.style.left = Math.round(left) + 'px';
    el.style.top = Math.round(top) + 'px';
    el.style.visibility = '';
    CTX_MENU.open = true;
    document.addEventListener('keydown', ctxMenuKeydown, true);
    document.addEventListener('mousedown', ctxMenuOutsideDown, true);
    // 포커스 이동이 직후에 스크롤 이벤트를 한 번 일으킬 수 있어, 스크롤·resize·blur 닫기 리스너는 잠깐 뒤에 붙인다
    clearTimeout(CTX_MENU.attachTimer);
    CTX_MENU.attachTimer = setTimeout(() => {
      if (!CTX_MENU.open) return;
      window.addEventListener('scroll', ctxMenuOnScroll, true);
      window.addEventListener('resize', ctxMenuOnScroll);
      window.addEventListener('blur', ctxMenuOnScroll);
    }, 120);
    const first = el.querySelector('button.nd-ctx-item:not([disabled])');
    if (first) setTimeout(() => { if (CTX_MENU.open) { try { first.focus({ preventScroll: true }); } catch (e) {} } }, 0);
  }
  function cueRowCtxItems(itemId) {
    const it = cueItemById(itemId);
    if (!it) return [];
    const list = ((S.cue || {}).items || []);
    const idx = list.findIndex(x => x.id === itemId);
    const writable = cueWritableNow();
    const noEdit = isDesk() ? '잠금된 큐시트 — 먼저 잠금 해제' : '데스크만 편집할 수 있습니다';
    const dis = (flag) => !writable || !!flag;
    const evcr = evcrClipOf(it);
    const ytUrl = ytSafeUrl(it.youtube_url);
    const out = [
      { header: `No.${String(it.order || idx + 1).padStart(2, '0')} · ${String(it.title || '').slice(0, 28)}${it.skipped ? ' · SKIP' : ''}` },
      ...(ytUrl ? [{ label: '▶ 유튜브 다시보기 열기', icon: '▶', action: () => window.open(ytUrl, '_blank', 'noopener,noreferrer') }] : []),
      { label: ytUrl ? '유튜브 링크 수정…' : '유튜브 링크 설정…', icon: '▶', disabled: !can('cue.edit'), hint: can('cue.edit') ? '' : '데스크만 편집할 수 있습니다', action: () => openYtLinkModal('item', itemId) },
      { label: '위에 빈 줄 추가', icon: '＋', disabled: dis(), hint: writable ? '' : noEdit, action: () => cueInsertBlankAt(itemId, 'before') },
      { label: '아래에 빈 줄 추가', icon: '＋', disabled: dis(), hint: writable ? '' : noEdit, action: () => cueInsertBlankAt(itemId, 'after') },
      { label: '복제', icon: '⧉', disabled: dis(), hint: writable ? 'Ctrl+D' : noEdit, action: () => cueDuplicateItem(itemId) },
      { label: '위로 이동', icon: '↑', disabled: dis(idx <= 0), hint: writable ? 'Alt+↑' : noEdit, action: () => cueMoveItem(itemId, 'up') },
      { label: '아래로 이동', icon: '↓', disabled: dis(idx >= list.length - 1), hint: writable ? 'Alt+↓' : noEdit, action: () => cueMoveItem(itemId, 'down') },
      { sep: true },
      { label: it.skipped ? 'SKIP(보류) 해제' : 'SKIP(보류) 표시', icon: '⏭', checked: !!it.skipped, disabled: dis(), hint: writable ? '' : noEdit, action: () => cueToggleSkipped(itemId) },
      { label: it.placeholder ? '기사 선택…' : '기사 선택/변경…', icon: '📄', disabled: dis(), hint: writable ? '' : noEdit, action: () => openArticlePicker(itemId, 'replace') },
      { label: '행 상세 편집…', icon: '✎', disabled: dis(), hint: writable ? '' : noEdit, action: () => openB4RowModal(itemId) },
      ...(S.cueMode === 'b4' ? [{ label: '속성 패널 열기 (아나운서·아이콘)', icon: '🎛', action: () => openB4Panel(itemId, S.ctxB4Group || 'video') }] : []),
      { label: '기사 수정', icon: '📝', disabled: !it.article_id, action: () => { if (it.article_id) openEditor(it.article_id); } },
      { label: 'CG 의뢰…', icon: '🎨', disabled: !it.article_id || !can('cg.create'), hint: it.article_id ? '' : '기사 없음', action: guard(async () => {
        if (!it.article_id) return;
        let art = S.artCache[it.article_id] || null;
        if (!art) { try { art = await API.getArticle(it.article_id); S.artCache[it.article_id] = art; } catch (e) { art = null; } }
        if (!art) return toast('원본 기사를 찾을 수 없습니다.');
        await openCgModalForArticleData(Object.assign({}, art, { air_date: art.air_date || it.air_date || S.cueDate }));
      }) },
      { label: evcr ? 'E-VCR 클립 변경…' : 'E-VCR 클립 지정…', icon: '🎞', disabled: dis(), hint: writable ? '' : noEdit, action: () => openEvcrPicker(itemId) },
    ];
    if (evcr) out.push({ label: 'E-VCR 클립 해제', icon: '✖', disabled: dis(), hint: writable ? '' : noEdit, action: () => assignEvcrClip(itemId, null) });
    out.push({ sep: true }, { label: '삭제', icon: '🗑', danger: true, disabled: dis(), hint: writable ? 'Del' : noEdit, action: () => cueRemoveItem(itemId) });
    return out;
  }
  function cueAreaCtxItems(blankRow) {
    const writable = cueWritableNow();
    const out = [
      { header: `${newsName(currentNews()) || '큐시트'} · ${S.cueDate}` },
    ];
    if (S.cueUndo.length) out.push({ label: '되돌리기', icon: '↩', disabled: !writable, hint: 'Ctrl+Z' + (S.cueUndo[S.cueUndo.length - 1].label ? ' · ' + S.cueUndo[S.cueUndo.length - 1].label : ''), action: () => cueUndo() });
    if (blankRow) out.push({ label: '이 줄에 기사 넣기…', icon: '📄', disabled: !writable, action: () => openArticlePicker(null, 'append') });
    const cueYt = ytSafeUrl((S.cue || {}).youtube_url);
    if (cueYt) out.push({ label: '▶ 전체 방송 유튜브 다시보기 열기', icon: '▶', action: () => window.open(cueYt, '_blank', 'noopener,noreferrer') });
    out.push(
      { label: cueYt ? '전체 방송 유튜브 링크 수정…' : '전체 방송 유튜브 링크 추가…', icon: '▶', disabled: !can('cue.edit'), action: () => openYtLinkModal('cue') },
      { label: '유튜브 채널에서 다시보기 가져오기…', icon: '📺', action: () => openYtSuggestModal() },
      { sep: true },
      { label: '맨 아래에 빈 줄 추가', icon: '＋', disabled: !writable, action: () => cueAppendBlank() },
      { label: '기사 추가 (기사 선택…)', icon: '📄', disabled: !writable, action: () => openArticlePicker(null, 'append') },
      { label: '비기사 항목 추가…', icon: '＋', disabled: !writable, action: () => openCustomItemSheet() },
      { sep: true },
      { label: '새 기사 작성', icon: '✎', action: () => { switchView('articles'); openEditor(null); } },
      { label: '큐시트 저장', icon: '💾', disabled: !writable, hint: 'Ctrl+S', action: () => saveCueNow() },
      { label: '큐시트 새로고침', icon: '↻', action: () => loadCue() },
      { label: '인쇄 미리보기(B4)', icon: '🖨', action: () => window.open('print.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank') },
    );
    return out;
  }
  function pickItemCtxItems(id) {
    const a = (S.pickList || []).find(x => x.id === id) || (S.articles || []).find(x => x.id === id) || null;
    const used = ((S.cue || {}).items || []).some(it => it.article_id === id);
    const writable = cueWritableNow();
    return [
      { header: String((a && a.title) || '기사').slice(0, 30) },
      { label: '상세 미리보기', icon: '👁', action: () => openArticlePicker(null, 'append', id) },
      { label: '큐시트 맨 끝에 추가', icon: '＋', disabled: used || !writable, hint: used ? '이미 편성됨' : (!writable ? '잠김' : ''),
        action: () => dropArticleAt(id, ((S.cue || {}).items || []).length) },
      { label: '기사 수정', icon: '✎', action: () => openEditor(id) },
      ...(can('cg.create') ? [{ label: 'CG 의뢰…', icon: '🎨', action: () => openCgModalForArticleData(a) }] : []),
    ];
  }
  function articleCtxItems(id) {
    const a = (S.articles || []).find(x => x.id === id) || S.artCache[id] || null;
    if (!a) return [];
    const status = a.status || 'draft';
    const out = [
      { header: `${a.type || '기사'} · ${String(a.title || '').slice(0, 28)}` },
      { label: '열기 / 수정', icon: '✎', hint: 'Enter', action: () => openEditor(id) },
      { label: '미리보기', icon: '👁', action: () => selectArticlePreview(id) },
      { label: '큐시트에 추가', icon: '＋', disabled: !cueWritableNow() && S.view === 'cuesheet', action: () => addArticleToCueFlow(id) },
      { label: '복제 (복사해 새 기사)', icon: '⧉', action: () => copyArticleFlow(id) },
      { sep: true },
    ];
    if (can('article.review')) {
      out.push({ label: '승인', icon: '✓', disabled: status === 'approved', action: () => reviewArticleFlow(id, 'approve') });
      out.push({ label: '반려…', icon: '✕', disabled: status === 'rejected', action: () => reviewArticleFlow(id, 'reject') });
    }
    if (can('cg.create')) out.push({ label: 'CG 의뢰…', icon: '🎨', action: () => openCgModalForArticle(a) });
    const mine = a.author_id && S.me && a.author_id === S.me.id;
    if (isDesk() || mine) out.push({ sep: true }, { label: '삭제', icon: '🗑', danger: true, action: () => deleteArticleFlow(a) });
    return out;
  }
  function articleAreaCtxItems() {
    return [
      { header: '기사함' },
      { label: '새 기사 작성', icon: '✎', action: () => openEditor(null) },
      { label: '기사 목록 새로고침', icon: '↻', action: () => loadArticles() },
      { label: '큐시트 열기', icon: '▤', action: () => switchView('cuesheet') },
      { label: '인쇄 미리보기(B4)', icon: '🖨', action: () => window.open('print.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank') },
    ];
  }
  function cgCardCtxItems(card) {
    const id = card.dataset.cgId;
    const r = (S.cg || []).find(x => x.id === id);
    if (!r) return [];
    const out = [{ header: `${r.type || 'CG'} · ${String(r.title || '').slice(0, 26)}` }];
    if (r.article_id && (can('articles.view') || can('article.create'))) {
      out.push({ label: '원본 기사 열기', icon: '📄', action: () => { switchView('articles'); openEditor(r.article_id); } });
    }
    const editBtn = card.querySelector('[data-cg-edit]');
    if (editBtn) out.push({ label: '수정 의뢰…', icon: '✎', action: () => editBtn.click() });
    ['작업중', '완료', '확인', '요청'].forEach(st => {
      const b = card.querySelector(`[data-cg-status-set="${st}"]`);
      if (b) out.push({ label: `상태 → ${st}`, icon: st === '완료' ? '✓' : '•', action: () => b.click() });
    });
    const delBtn = card.querySelector('[data-cg-del]');
    if (delBtn) out.push({ sep: true }, { label: '삭제', icon: '🗑', danger: true, action: () => delBtn.click() });
    return out;
  }
  function inboxCardCtxItems(card) {
    const id = card.dataset.in;
    const it = (S.inbox || []).find(x => x.id === id);
    const out = [{ header: String((it && it.title) || '수신함').slice(0, 28) }];
    const toArt = card.querySelector('[data-iact="to-article"]');
    if (toArt && !toArt.disabled) out.push({ label: '기사 초안으로', icon: '📝', action: () => toArt.click() });
    const arc = card.querySelector('[data-iact="archive"]');
    if (arc) out.push({ label: '보관', icon: '📦', action: () => arc.click() });
    if (it && it.link) out.push({ label: '원문 열기', icon: '🔗', action: () => window.open(it.link, '_blank', 'noopener') });
    const del = card.querySelector('[data-iact="del"]');
    if (del) out.push({ sep: true }, { label: '삭제', icon: '🗑', danger: true, action: () => del.click() });
    return out;
  }
  function noticeCardCtxItems(card) {
    const id = card.dataset.id;
    const n = (S.notices || []).find(x => x.id === id);
    const out = [{ header: String((n && n.title) || '공지').slice(0, 28) }];
    const edit = card.querySelector('[data-nact="edit"]');
    if (edit) out.push({ label: '수정', icon: '✎', action: () => edit.click() });
    const pin = card.querySelector('input[data-nact="pin"]');
    if (pin && !pin.disabled) {
      out.push({ label: (n && n.pinned) ? '상단 고정 해제' : '상단 고정', icon: '📌', checked: !!(n && n.pinned),
        action: guard(async () => { await API.updateNotice(id, { pinned: !(n && n.pinned) }); await loadNotices(); }) });
    }
    const del = card.querySelector('[data-nact="del"]');
    if (del) out.push({ sep: true }, { label: '삭제', icon: '🗑', danger: true, action: () => del.click() });
    return out;
  }
  function notifItemCtxItems(el) {
    const id = el.dataset.notifId;
    const n = (S.notifications || []).find(x => x.id === id);
    if (!n) return [];
    const out = [{ header: String(n.title || n.kind_label || '알림').slice(0, 28) }];
    out.push({ label: '바로 열기', icon: '↗', action: () => { const b = el.querySelector('[data-notif-open]'); if (b) b.click(); else openNotificationLink(n); } });
    if (!n.read) out.push({ label: '읽음 처리', icon: '✓', action: guard(async () => { await API.readNotification(id); await loadNotifications(true); }) });
    return out;
  }
  function planCardCtxItems(card) {
    const out = [{ header: '기획 아이템' }];
    const open = card.querySelector('[data-pact="open"]');
    if (open) out.push({ label: '기사 열기', icon: '📄', action: () => open.click() });
    const conv = card.querySelector('[data-pact="convert"]');
    if (conv) out.push({ label: '기사로 전환', icon: '📝', action: () => conv.click() });
    const del = card.querySelector('[data-pact="del"]');
    if (del) out.push({ sep: true }, { label: '삭제', icon: '🗑', danger: true, action: () => del.click() });
    return out;
  }
  function genericCtxItems() {
    return [
      { header: '빠른 메뉴' },
      { label: '새 기사 작성', icon: '✎', action: () => { switchView('articles'); openEditor(null); } },
      { label: '큐시트 열기', icon: '▤', action: () => switchView('cuesheet') },
      { label: '큐시트 새로고침', icon: '↻', action: () => { if (S.view === 'cuesheet') loadCue(); else switchView('cuesheet'); } },
      { label: '인쇄 미리보기(B4)', icon: '🖨', action: () => window.open('print.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank') },
    ];
  }
  function contextItemsFor(e) {
    const t = e.target;
    if (!t || !t.closest) return null;
    const notif = t.closest('#notif-list .notif-item');
    if (notif) return notifItemCtxItems(notif);
    const view = (id) => { const el = $('#' + id); return !!(el && !el.classList.contains('hidden')); };
    if (view('view-cuesheet')) {
      const b4row = t.closest('#b4-pages tr.b4-row');
      if (b4row) {
        selectCueRow(b4row.dataset.item, true);
        const tdc = t.closest('td');
        S.ctxB4Group = tdc ? (tdc.classList.contains('vid') ? 'video' : tdc.classList.contains('aud') ? 'audio'
          : (tdc.classList.contains('note') || tdc.classList.contains('wr')) ? 'note'
          : tdc.classList.contains('title') ? 'cg' : null) : null;
        return cueRowCtxItems(b4row.dataset.item);
      }
      const crow = t.closest('#rundown-list .ritem');
      if (crow) { selectCueRow(crow.dataset.item, false); return cueRowCtxItems(crow.dataset.item); }
      if (t.closest('#rundown-list, .rundown, #b4-pages, #b4-main, .b4-paper-bar')) return cueAreaCtxItems(!!t.closest('tr.b4-blank'));
      const pick = t.closest('#pick-list .pickitem');
      if (pick) return pickItemCtxItems(pick.dataset.id);
      if (t.closest('#pick-list')) return cueAreaCtxItems(false);
    } else if (view('view-articles')) {
      const acard = t.closest('#article-list .acard');
      if (acard) return articleCtxItems(acard.dataset.id);
      if (t.closest('#article-list')) return articleAreaCtxItems();
    } else if (view('view-cgrequests')) {
      const cg = t.closest('#cg-list .cg-card');
      if (cg) return cgCardCtxItems(cg);
    } else if (view('view-inbox')) {
      const ib = t.closest('#inbox-list .inbox-card');
      if (ib) return inboxCardCtxItems(ib);
    } else if (view('view-notices')) {
      const nc = t.closest('#notice-list .ncard');
      if (nc) return noticeCardCtxItems(nc);
    } else if (view('view-planning')) {
      const pc = t.closest('#plan-board .pcard, .plan-board .pcard, [data-issue].pcard');
      if (pc) return planCardCtxItems(pc);
    }
    return genericCtxItems();
  }
  function bindContextMenu() {
    document.addEventListener('contextmenu', (e) => {
      // 텍스트 입력칸·contenteditable 안에서는 브라우저 기본 복사/붙여넣기 메뉴를 그대로 쓴다
      if (isTextEditingTarget(e.target)) return;
      // 글자를 드래그 선택한 상태에서도 기본 복사 메뉴를 유지한다
      if (hasActiveTextSelection()) return;
      let items = null;
      try { items = contextItemsFor(e); } catch (err) { items = null; }
      if (!items || !items.length) return;
      e.preventDefault();
      openCtxMenu(e.clientX, e.clientY, items);
    });
  }

  /* ───────────── v2.1.8 — E-VCR(Play-Recoder) 클립 사전 지정 ─────────────
     큐시트 항목마다 evcr_clip 을 보관한다. 비어 있으면 빈 슬롯(evcr_clip:null)으로 내보내
     E-VCR(Play-Recoder)에서 채운다. 제 목 칸은 건드리지 않고, 기본 편집 행에는 작은 상태 배지,
     B4 편집은 우측 '선택 항목 편집' 패널에서 고른다. */
  function evcrClipOf(it) {
    const c = it && it.evcr_clip;
    return (c && (c.name || c.id)) ? c : null;
  }
  function evcrTitleMatchKey(t) {
    return String(t || '').replace(/[^0-9A-Za-z가-힣]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 80);
  }
  function evcrClipBadge(it) {
    const clip = evcrClipOf(it);
    const name = clip ? (clip.name || clip.id) : '';
    const title = clip ? ('E-VCR 클립 지정됨: ' + name + ' — 누르면 바꾸기') : '빈 슬롯 — E-VCR에서 채우기 · 누르면 클립 지정';
    return `<button type="button" class="clipbadge ${clip ? 'assigned' : 'empty'}" data-act="evcr-clip" title="${escAttr(title)}" aria-label="E-VCR 클립">`
      + '<span class="cb-ico" aria-hidden="true">🎞</span>'
      + (clip ? `<span class="cb-name">${esc(name)}</span>`
              : '<span class="cb-state">빈 슬롯</span><span class="cb-cta">클립 지정</span>')
      + '</button>';
  }

  /* ───────────── v2.2.4 — 유튜브 다시보기 (전체 · 항목별 · 채널 RSS 추천) ─────────────
     링크는 youtube.com·youtu.be 영상 주소만 허용한다(javascript:·data:·타 도메인 차단).
     채널 RSS 후보는 [적용]을 눌러야만 저장된다 — 자동 덮어쓰기 없음. */
  const YT_HOSTS = ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'youtube-nocookie.com', 'www.youtube-nocookie.com'];
  function ytSafeUrl(raw) {
    const s = String(raw || '').trim();
    if (!s || /\s/.test(s)) return '';
    let u; try { u = new URL(s); } catch (e) { return ''; }
    if (!/^https?:$/.test(u.protocol)) return '';
    if (u.username || u.password) return '';
    const host = u.hostname.toLowerCase().replace(/\.$/, '');
    if (!YT_HOSTS.includes(host)) return '';
    let vid = '';
    if (host === 'youtu.be') { const seg = u.pathname.split('/').filter(Boolean); vid = seg[0] || ''; }
    else if (/^\/watch$/.test(u.pathname)) vid = u.searchParams.get('v') || '';
    else if (host.indexOf('youtube-nocookie.com') >= 0) { const m = /^\/embed\/([A-Za-z0-9_-]+)/.exec(u.pathname); vid = m ? m[1] : ''; }
    else { const m = /^\/(?:shorts|embed|live|v)\/([A-Za-z0-9_-]+)/.exec(u.pathname); vid = m ? m[1] : ''; }
    if (!/^[A-Za-z0-9_-]{6,20}$/.test(vid)) return '';
    const t = (u.searchParams.get('t') || '').trim();
    const tOk = !!t && /^(?:\d{1,2}h)?(?:\d{1,3}m)?(?:\d{1,5}s?)?$/.test(t) && /\d/.test(t);
    return 'https://www.youtube.com/watch?v=' + vid + (tOk ? '&t=' + t.slice(0, 12) : '');
  }
  function ytWatchAttrs(u) { return `href="${escAttr(u)}" target="_blank" rel="noopener noreferrer"`; }
  function ytItemBadgeHtml(it) {
    const u = ytSafeUrl(it && it.youtube_url);
    if (!u) return '';
    return `<a class="yt-badge" ${ytWatchAttrs(u)} title="이 항목 유튜브 다시보기 열기 — 새 탭" aria-label="이 항목 유튜브 다시보기 열기"><span class="yt-play" aria-hidden="true">▶</span><span class="yt-lbl">다시보기</span></a>`;
  }
  function ytCueBarHtml(c) {
    const u = ytSafeUrl(c && c.youtube_url);
    const edit = can('cue.edit');
    const parts = [];
    if (u) {
      parts.push(`<a class="btn tiny yt-watch yt-watch-lg" ${ytWatchAttrs(u)} title="전체 방송 유튜브 다시보기 — 새 탭에서 열기"><span class="yt-play" aria-hidden="true">▶</span>유튜브 다시보기</a>`);
    } else if (edit) {
      parts.push('<button type="button" class="btn tiny soft yt-watch-add" data-yt-act="edit-cue" title="전체 방송 유튜브 다시보기 링크를 추가합니다"><span class="yt-play" aria-hidden="true">▶</span>유튜브 링크 추가</button>');
    } else {
      parts.push('<span class="yt-none hint tiny">유튜브 다시보기 링크가 아직 없습니다.</span>');
    }
    if (edit && u) parts.push('<button type="button" class="btn tiny soft" data-yt-act="edit-cue" title="전체 방송 유튜브 링크 수정">✏ 링크 수정</button>');
    if (edit) parts.push('<button type="button" class="btn tiny ghost" data-yt-act="suggest" title="유튜브 채널 최근 영상에서 제목이 맞는 다시보기를 찾아 [적용]으로 저장">채널에서 가져오기</button>');
    return `<span class="yt-bar-lbl"><span class="yt-play" aria-hidden="true">▶</span> 다시보기</span>` + parts.join('');
  }
  function renderCueYtBar(c) {
    const bar = $('#cue-yt-bar');
    if (bar) bar.innerHTML = ytCueBarHtml(c || {});
  }
  function openYtLinkModal(scope, itemId) {
    if (!can('cue.edit')) return toast('유튜브 링크는 데스크만 편집할 수 있습니다.');
    const it = scope === 'item' ? cueItemById(itemId) : null;
    if (scope === 'item' && !it) return;
    S.ytLink = { scope, itemId: itemId || null };
    const cur = scope === 'item' ? (it.youtube_url || '') : ((S.cue || {}).youtube_url || '');
    $('#yt-link-title').textContent = scope === 'item' ? ('No.' + String(it.order).padStart(2, '0') + ' 항목 유튜브 다시보기') : '전체 방송 유튜브 다시보기';
    $('#yt-link-sub').textContent = scope === 'item' ? (it.title || '') : (((S.cue || {}).news_name || newsName(currentNews()) || '') + ' · ' + (S.cueDate || ''));
    $('#yt-link-input').value = cur || '';
    $('#yt-link-hint').textContent = '유튜브 영상 주소만 저장됩니다. 타임스탬프(t=120)는 그대로 보존합니다.';
    $('#yt-link-remove').classList.toggle('hidden', !cur);
    $('#yt-link-modal').classList.remove('hidden');
    setTimeout(() => { const inp = $('#yt-link-input'); if (inp) { inp.focus(); inp.select(); } }, 30);
  }
  function closeYtLinkModal() {
    S.ytLink = null;
    const m = $('#yt-link-modal');
    if (m) m.classList.add('hidden');
  }
  async function saveYtLink(rawValue) {
    if (!S.ytLink) return false;
    const raw = String(rawValue || '').trim();
    let clean = '';
    if (raw) {
      clean = ytSafeUrl(raw);
      if (!clean) {
        $('#yt-link-hint').textContent = '유튜브(youtube.com · youtu.be) 영상 주소만 넣을 수 있습니다. 예: https://youtu.be/영상ID';
        toast('유튜브 영상 주소만 넣을 수 있습니다.');
        return false;
      }
    }
    const link = S.ytLink;
    try {
      if (link.scope === 'item') S.cue = await API.setCueItemYoutube(S.cueDate, currentNews(), link.itemId, clean);
      else S.cue = await API.setCueYoutube(S.cueDate, currentNews(), clean);
    } catch (err) {
      $('#yt-link-hint').textContent = (err && err.message) || '유튜브 링크를 저장하지 못했습니다.';
      toast((err && err.message) || '유튜브 링크를 저장하지 못했습니다.');
      return false;
    }
    closeYtLinkModal();
    S.artCache = {};
    renderCue();
    if (S.selArticleId) selectArticlePreview(S.selArticleId);
    toast(clean ? '유튜브 다시보기 링크를 저장했습니다.' : '유튜브 다시보기 링크를 삭제했습니다.');
    return true;
  }
  function ytCandidateCardHtml(c, scope, itemId) {
    const u = ytSafeUrl(c.url);
    const applied = scope === 'item'
      ? ytSafeUrl((cueItemById(itemId) || {}).youtube_url) === u
      : ytSafeUrl((S.cue || {}).youtube_url) === u;
    const exact = c.match_type === 'exact';
    const pub = String(c.published || '').slice(0, 10);
    return `<div class="yt-cand${exact ? ' exact' : ''}">
      <div class="yt-cand-main">
        <div class="yt-cand-title">${exact ? '<span class="yt-match exact">정확 일치</span>' : `<span class="yt-match">${esc(c.match_label || '유사')}</span>`} ${esc(c.title || '')}</div>
        <div class="yt-cand-meta">${pub ? esc(pub) + ' · ' : ''}유사도 ${Math.round((Number(c.score) || 0) * 100)}%${applied ? ' · <b class="yt-applied">적용됨</b>' : ''}</div>
      </div>
      <div class="yt-cand-btns">
        ${u ? `<a class="btn tiny ghost" ${ytWatchAttrs(u)} title="새 탭에서 열어 확인">▶ 열기</a>` : ''}
        <button type="button" class="btn tiny ${applied ? '' : 'primary'}" data-yt-apply="1" data-yt-scope="${scope}" data-yt-item="${escAttr(itemId || '')}" data-yt-url="${escAttr(u)}" ${applied || !u ? 'disabled' : ''}>${applied ? '적용됨' : '적용'}</button>
      </div>
    </div>`;
  }
  function renderYtSuggestModal(r) {
    const body = $('#yt-suggest-body');
    if (!body) return;
    r = r || {};
    if (!r.ok) {
      body.innerHTML = `<div class="yt-sg-empty"><div class="yt-sg-ico" aria-hidden="true">▶</div>
        <b>채널에서 다시보기를 가져오지 못했습니다</b>
        <p>${esc(r.message || '유튜브 채널 정보를 가져오지 못했습니다.')}</p>
        <p class="hint tiny">인터넷 연결·사내망 차단을 확인하거나, 설정 → 유튜브 다시보기에 채널 ID(UC… 24자)를 저장해 주세요. 링크는 [유튜브 링크 추가]로 직접 넣을 수도 있습니다.</p></div>`;
      $('#yt-suggest-foot').textContent = '';
      return;
    }
    const b = r.broadcast || [];
    const items = r.items || [];
    let html = '';
    html += `<section class="yt-sg-sec"><div class="yt-sg-h"><b>전체 방송 후보</b><span>${b.length}건 · 날짜·프로그램명·제목 비교</span></div>`;
    html += b.length ? b.map(c => ytCandidateCardHtml(c, 'cue', '')).join('')
      : '<p class="yt-sg-none">큐시트 날짜·프로그램명과 맞는 전체 방송 영상을 찾지 못했습니다. [유튜브 링크 추가]로 직접 넣을 수 있습니다.</p>';
    html += '</section>';
    html += `<section class="yt-sg-sec"><div class="yt-sg-h"><b>항목별 후보</b><span>${items.length}개 항목 · 제목이 같으면 <b>정확 일치</b> 우선</span></div>`;
    if (!items.length) html += '<p class="yt-sg-none">큐시트 항목 제목과 맞는 영상을 찾지 못했습니다.</p>';
    items.forEach(group => {
      html += `<div class="yt-sg-item"><div class="yt-sg-item-h"><span class="yt-sg-no">No.${String(group.order || '').padStart(2, '0')}</span><b>${esc(group.title || '')}</b></div>`
        + (group.candidates || []).map(c => ytCandidateCardHtml(c, 'item', group.item_id)).join('') + '</div>';
    });
    html += '</section>';
    body.innerHTML = html;
    const at = String(r.fetched_at || '').replace('T', ' ').slice(0, 16);
    $('#yt-suggest-foot').textContent = `최근 영상 ${r.videos_count || 0}개 비교${at ? ' · ' + at : ''} · [적용]을 누르면 바로 저장됩니다(자동 저장 없음)`;
  }
  async function openYtSuggestModal() {
    const m = $('#yt-suggest-modal');
    if (!m) return;
    m.classList.remove('hidden');
    $('#yt-suggest-sub').textContent = (((S.cue || {}).news_name || newsName(currentNews()) || '') + ' · ' + (S.cueDate || '') + ' — [적용]을 눌러야 저장됩니다');
    $('#yt-suggest-body').innerHTML = '<div class="yt-sg-loading"><span class="yt-spin" aria-hidden="true">▶</span> 유튜브 채널의 최근 영상을 확인하는 중… <i>(최대 6초)</i></div>';
    $('#yt-suggest-foot').textContent = '';
    let r = null;
    try { r = await API.youtubeSuggest(S.cueDate, currentNews()); }
    catch (e) { r = { ok: false, message: (e && e.message) || '유튜브 채널 정보를 가져오지 못했습니다.' }; }
    if (!r || typeof r !== 'object') r = { ok: false, message: '유튜브 채널 정보를 가져오지 못했습니다.' };
    S.ytSuggest = r;
    renderYtSuggestModal(r);
  }
  function closeYtSuggestModal() {
    S.ytSuggest = null;
    const m = $('#yt-suggest-modal');
    if (m) m.classList.add('hidden');
  }
  async function applyYtSuggestion(btn) {
    if (!can('cue.edit')) return toast('유튜브 링크는 데스크만 편집할 수 있습니다.');
    const url = ytSafeUrl(btn.dataset.ytUrl);
    const scope = btn.dataset.ytScope === 'item' ? 'item' : 'cue';
    const itemId = btn.dataset.ytItem || '';
    if (!url) return toast('올바른 유튜브 주소가 아닙니다.');
    btn.disabled = true;
    try {
      if (scope === 'item') S.cue = await API.setCueItemYoutube(S.cueDate, currentNews(), itemId, url);
      else S.cue = await API.setCueYoutube(S.cueDate, currentNews(), url);
    } catch (err) {
      btn.disabled = false;
      return toast((err && err.message) || '유튜브 링크를 적용하지 못했습니다.');
    }
    S.artCache = {};
    renderCue();
    renderYtSuggestModal(Object.assign({}, S.ytSuggest || {}, { ok: true }));
    toast(scope === 'item' ? '항목에 유튜브 다시보기 링크를 적용했습니다.' : '전체 방송 유튜브 다시보기를 적용했습니다.');
  }
  function bindYoutubeReplay() {
    const bar = $('#cue-yt-bar');
    if (bar) bar.addEventListener('click', (e) => {
      const b = e.target.closest('[data-yt-act]');
      if (!b) return;
      if (b.dataset.ytAct === 'edit-cue') openYtLinkModal('cue');
      else if (b.dataset.ytAct === 'suggest') openYtSuggestModal();
    });
    const linkModal = $('#yt-link-modal');
    if (linkModal) {
      $('#yt-link-close').addEventListener('click', closeYtLinkModal);
      $('#yt-link-cancel').addEventListener('click', closeYtLinkModal);
      linkModal.addEventListener('click', (e) => { if (e.target === linkModal) closeYtLinkModal(); });
      $('#yt-link-save').addEventListener('click', guard(async () => { await saveYtLink($('#yt-link-input').value); }));
      $('#yt-link-remove').addEventListener('click', guard(async () => { await saveYtLink(''); }));
      $('#yt-link-input').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); $('#yt-link-save').click(); }
        else if (e.key === 'Escape') { e.preventDefault(); closeYtLinkModal(); }
      });
    }
    const sgModal = $('#yt-suggest-modal');
    if (sgModal) {
      $('#yt-suggest-close').addEventListener('click', closeYtSuggestModal);
      $('#yt-suggest-close2').addEventListener('click', closeYtSuggestModal);
      sgModal.addEventListener('click', (e) => { if (e.target === sgModal) closeYtSuggestModal(); });
      $('#yt-suggest-refresh').addEventListener('click', guard(async () => { await openYtSuggestModal(); }));
      $('#yt-suggest-body').addEventListener('click', guard(async (e) => {
        const b = e.target.closest('[data-yt-apply]');
        if (b && !b.disabled) await applyYtSuggestion(b);
      }));
    }
    const side = $('#cue-side');
    if (side) side.addEventListener('click', (e) => {
      const b = e.target.closest('#cue-side-yt');
      if (!b) return;
      const id = S.selItemId;
      if (id) openYtLinkModal('item', id);
    });
  }

  function renderCue() {
    const c = S.cue || { items: [] };
    const locked = !!(c.locked || c.status === 'confirmed');
    const ro = !isDesk();
    const b4mode = S.cueMode === 'b4';
    const wrap = $('#view-cuesheet');
    if (wrap) wrap.classList.toggle('readonly', ro);
    $('#cue-title').disabled = ro || locked;
    $('#cue-target').disabled = ro || locked;
    $('#cue-add-custom').disabled = ro || locked;
    const addArtBtn = $('#cue-add-article');
    if (addArtBtn) addArtBtn.disabled = ro || locked;
    const brkBtn = $('#cue-breaking-open');
    if (brkBtn) brkBtn.disabled = ro;
    ['#cue-staff-writer', '#cue-staff-anchor', '#cue-staff-td', '#cue-staff-pd']
      .forEach(sel => { const el = $(sel); if (el) el.disabled = ro || locked; });

    // 머리 — 뉴스·방송일·제목 + 제작진(보는 사람 모두에게 보인다)
    const staff = c.staff || {};
    const head = $('#cue-headline');
    if (head) {
      const d = c.date || S.cueDate;
      const wd = ['일', '월', '화', '수', '목', '금', '토'][new Date(d + 'T00:00:00').getDay()] || '';
      head.innerHTML = `<strong>${esc(c.news_name || newsName(currentNews()))}</strong>`
        + `<span class="d">${esc(d)} (${wd})</span>`
        + (c.title ? `<span class="t">${esc(c.title)}</span>` : '');
    }
    const sline = $('#cue-staff-line');
    if (sline) {
      // v2.1.6 — B4 인쇄지 편집 모드에서는 위 제작진 줄도 클릭해 바로 고친다(기본 편집은 아래 입력칸 그대로)
      const staffEdit = b4mode && !ro && !locked;
      sline.innerHTML = [['작성자', 'writer', staff.writer], ['아나운서', 'anchor', staff.anchor],
                         ['기술감독(TD)', 'td', staff.td], ['뉴스PD', 'pd', staff.pd]]
        .map(([k, key, v]) => staffEdit
          ? `<span><i>${k}</i><b class="staff-v" contenteditable="true" spellcheck="false" data-b4-staff="${key}" title="${k} — 클릭해 수정">${v ? esc(v) : '–'}</b></span>`
          : `<span><i>${k}</i>${v ? esc(v) : '–'}</span>`).join('');
    }
    const chip = $('#cue-status');
    chip.textContent = c.finalized ? '방송 종료 기록됨' : (locked ? '작성 완료 · 잠금' : '작성 중');
    chip.className = 'chip ' + (c.finalized ? 'aired' : (locked ? 'confirmed' : 'draft'));
    $('#cue-confirm').classList.toggle('hidden', locked || !isDesk());
    $('#cue-unlock').classList.toggle('hidden', !locked || !isDesk());
    $('#cue-complete').classList.toggle('hidden', !!c.finalized || !isDesk());
    $('#cue-complete-cancel').classList.toggle('hidden', !c.finalized || !isDesk());
    ['#cue-send', '#cue-clone', '#cue-save'].forEach(sel => {
      const b = $(sel);
      if (b) b.classList.toggle('hidden', !isDesk());
    });

    // 요약
    const total = (c.items || []).reduce((s, it) => s + (it.duration_sec || 0), 0);
    const target = c.target_sec || 0;
    const sum = $('#cue-summary');
    const used = c.used_duration_sec !== undefined ? c.used_duration_sec
      : (c.items || []).reduce((s, it) => s + ((it.status === 'SKIP' || it.float || it.skipped) ? 0 : (it.duration_sec || 0)), 0);
    const estRead = c.est_read_sec !== undefined ? c.est_read_sec : (c.items || []).reduce((s, it) => s + (it.est_read_sec || 0), 0);
    const cpm = c.read_cpm || Math.round(((S.status && S.status.settings && S.status.settings.read_cps) || 5.5) * 60);
    // v2.0 — 요약의 오버/언더도 BACK-TIMING 과 같은 기준(실방송 누적 − 목표)으로 보여 준다(FLOAT 제외)
    const diff = target ? used - target : null;
    // v2.1.6 — 9칸 균일 대형 KPI 바(모든 칸 같은 높이·수직 중앙, 보조 문구는 라벨 옆 인라인)
    const kpiEdit = b4mode && !ro && !locked;
    const targetHtml = kpiEdit
      ? `<strong class="kpi-edit" contenteditable="true" spellcheck="false" data-kpi-edit="target" title="클릭해 목표 방송시간(분:초) 수정">${target ? mmss(target) : '—'}</strong>`
      : `<strong>${target ? mmss(target) : '—'}</strong>`;
    const diffLabel = diff === null ? '초과/여유' : diff > 0 ? '초과' : diff < 0 ? '여유' : '적정';
    sum.innerHTML = `
      <div class="sum"><span class="k">뉴스</span><strong class="k-news">${esc(c.news_name || newsName(currentNews()))}</strong></div>
      <div class="sum"><span class="k">항목${(c.custom_count || 0) ? ` <i class="of">(비기사 ${c.custom_count})</i>` : ''}</span><strong>${(c.items || []).length}건</strong></div>
      <div class="sum"><span class="k">총 소요</span><strong>${mmss(total)}</strong></div>
      <div class="sum"><span class="k">실방송</span><strong>${mmss(used)}</strong></div>
      <div class="sum readtime" title="한국어 낭독 ${cpm}자/분 기준 예상 낭독 시간"><span class="k">예상 낭독 <i class="of">${cpm}자/분</i></span><strong>${mmss(estRead)}</strong></div>
      <div class="sum"><span class="k">자막</span><strong>${c.subtitle_count || 0}건</strong></div>
      <div class="sum kpi-target"><span class="k">목표</span>${targetHtml}</div>
      <div class="sum diff ${diff === null ? '' : diff > 0 ? 'over' : diff < 0 ? 'under' : ''}">
        <span class="k">${diffLabel}</span>
        <strong>${diff === null ? '—' : (diff > 0 ? '+' : diff < 0 ? '-' : '±') + mmss(Math.abs(diff))}</strong>
      </div>
      <div class="sum"><span class="k">방송 완료</span><strong>${c.finalized ? (c.finalized_by ? esc(c.finalized_by) : '확정') : '—'}</strong></div>`;

    // v2.2.1 — 큐시트 표 바로 위 액션 바: 간결한 시간 표시 + 전송 시각 배지
    renderCueActionbar(c, used, target);
    renderCueYtBar(c);
    // BACK-TIMING · 오른쪽 패널 · 팔레트 활성 표시
    renderBtBar(c);
    renderBreakingBanner(c);
    renderDelivery();
    updateMePerm();

    // 런다운
    const list = $('#rundown-list');
    const empty = $('#rundown-empty');
    const addRowHtml = (!ro && !locked)
      ? `<div class="rundown-addrow" id="rundown-addrow" role="button" tabindex="0" title="빈 줄 — 클릭해서 기사 선택"><span class="plus">＋</span><span>빈 줄 — 클릭해서 기사 선택</span></div>`
      : '';
    if (!(c.items || []).length) {
      list.innerHTML = addRowHtml;
      empty.classList.remove('hidden');
      renderPaletteActive();
      renderCueSide(c);
      updatePrompterLinks();
      syncPickerUsedBadges();
      if (b4mode) renderB4Sheet();
      return;
    }
    empty.classList.add('hidden');
    let offset = 0;
    list.innerHTML = c.items.map((it, i) => {
      const start = offset; if (!it.skipped) offset += it.duration_sec || 0;
      const isPh = !!it.placeholder;
      const fmt = it.fmt || '';
      const showFmt = !it.custom || !!fmt || isPh;
      const dis = ro || locked;
      const cls = [it.status === 'ON AIR' ? 'onair' : '', it.status === 'SKIP' ? 'skip' : '',
                   it.skipped ? 'skipped' : '', it.custom ? 'custom' : '',
                   it.id === S.selItemId ? 'sel' : '', it.float ? 'float' : '', it.break ? 'break' : '',
                   isPh ? 'placeholder' : ''].join(' ');      const flags = `${it.float ? '<span class="badge" data-badge="FLOAT">FLOAT</span>' : ''}${it.break ? '<span class="badge" data-badge="BREAK">BREAK</span>' : ''}`;
      const titleHtml = isPh
        ? `<span class="rtitle" title="더블클릭하면 기사 선택"><span class="slot-title">${esc(it.title)}</span><span class="slot-cta">더블클릭으로 기사 선택</span></span>`
        : `<span class="rtitle" title="더블클릭하면 행 수정 · 기사 선택">${it.breaking ? '<span class="chip breaking">속보</span> ' : ''}${esc(it.title)}</span>`;
      return `
      <div class="ritem ${cls}" data-item="${esc(it.id)}" data-idx="${i}" draggable="${(locked || ro) ? 'false' : 'true'}">
        <div class="handle" title="끌어서 순서 이동 (위/아래로 끌어 놓기)">⋮⋮</div>
        <div class="main">
          <div class="line1">
            <span class="num">${String(i + 1).padStart(2, '0')}</span>
            <span class="rtime" title="소요 시간 · 누적 시작"><i>소요</i><b>${isPh ? '—' : mmss(it.duration_sec)}</b><i>누적</i><b>${mmss(start)}</b></span>
            ${titleHtml}
            ${ytItemBadgeHtml(it)}
            ${it.skipped ? '<span class="chip skipchip" title="SKIP(보류) — 누적·실방송·초과/여유에서 제외">SKIP</span>' : ''}
            ${it.embargo_at ? `<span class="chip embargo"><svg class="ic"><use href="#i-clock"/></svg>${esc(embargoText(it.embargo_at))}</span>` : ''}
            ${it.subtitle_count ? `<span class="chip cc"><svg class="ic"><use href="#i-cc"/></svg>${it.subtitle_count}</span>` : ''}
          </div>
          <div class="row2">
            <div class="selectorow">
              ${anchorChip(it, dis)}
              ${videoChip(it, dis)}
              ${audioChip(it, dis)}
              ${statusChip(it, dis)}
              ${showFmt ? `<span class="fmtpick chipsel" title="형식(구분)"><span class="chip-k">형식</span><select data-act="format" aria-label="형식(구분)" ${dis ? 'disabled' : ''}>${formatOptions(fmt)}</select></span>` : ''}
              <select class="rstatus" data-act="status" data-st="${esc(it.status)}" aria-label="진행 상태" ${dis ? 'disabled' : ''}>
                ${ITEM_STATUS.map(s => `<option ${s === it.status ? 'selected' : ''}>${s}</option>`).join('')}
              </select>
            </div>
            <div class="line2">
              ${it.custom ? '' : `<span class="typebadge tb-${esc(it.badge || '–')}" title="구분 ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span>`}
              ${kindBadge(it)}
              ${it.author ? `<span class="meta-a">${esc(it.author)}</span>` : ''}
              ${it.clip_id ? `<span class="meta-clip">클립 ${esc(it.clip_id)}</span>` : ''}
              ${evcrClipBadge(it)}
              ${it.est_read_sec ? `<span class="meta-est" title="공백 제외 ${(it.char_count || 0).toLocaleString()}자 ÷ ${cpm}자/분">낭독 ${esc(it.est_read_text || mmss(it.est_read_sec))}</span>` : ''}
              ${marksLine(it, dis)}
            </div>
          </div>
        </div>
        <div class="ctl">
          ${flags ? `<div class="ctlflags">${flags}</div>` : ''}
          <div class="ctlbtns">
            <button class="flagbtn ${it.float ? 'on float' : ''}" data-act="float" title="FLOAT — 보류·건너뛰기 (소요·XML 제외)" ${(locked || ro) ? 'disabled' : ''}>F</button>
            <button class="flagbtn ${it.break ? 'on break' : ''}" data-act="break" title="BREAK — 광고/브레이크 블록" ${(locked || ro) ? 'disabled' : ''}>B</button>
            <button class="iconbtn bolt ${it.breaking ? 'on' : ''}" data-act="breaking" title="긴급 속보 표시" ${(locked || ro) ? 'disabled' : ''}><svg class="ic"><use href="#i-bolt"/></svg></button>
            <button class="iconbtn" data-act="up" title="위로" ${(locked || ro) ? 'disabled' : ''}><svg class="ic"><use href="#i-up"/></svg></button>
            <button class="iconbtn" data-act="down" title="아래로" ${(locked || ro) ? 'disabled' : ''}><svg class="ic"><use href="#i-down"/></svg></button>
            <button class="iconbtn del" data-act="del" title="빼기" ${(locked || ro) ? 'disabled' : ''}><svg class="ic"><use href="#i-close"/></svg></button>
          </div>
        </div>
      </div>`;
    }).join('') + addRowHtml;

    renderPaletteActive();
    renderCueSide(c);
    applyCueTtsHighlight();
    updatePrompterLinks();
    syncPickerUsedBadges();
    if (b4mode) renderB4Sheet();
    if (!locked) bindDrag();
  }

  /* v2.2.1 — 왼쪽 기사 풀을 한 번 누르면 오른쪽 미리보기 패널에 기사 내용만 보여 준다(삽입 안 함) */
  function renderPickPreview(art) {
    const box = $('#cue-preview-body');
    const noEl = $('#cue-preview-no');
    if (!box || !art) return;
    if (noEl) noEl.textContent = '기사 미리보기';
    if (!can('articles.view')) {
      box.innerHTML = `<div class="pv-title">${esc(art.title || '')}</div><div class="pv-meta"><span class="badge ${esc(ART_BADGE(art.type))}">${esc(art.type || '기사')}</span><span>${esc(art.author || '')}</span><span>${esc(mmss(art.duration_sec || 0))}</span></div><div class="pv-body"><p class="hint tiny">기사 원고 미리보기는 기사 보기 권한이 있을 때 표시됩니다.</p></div>`;
      return;
    }
    const st = art.status || 'draft';
    const subs = Array.isArray(art.subtitles) ? art.subtitles : [];
    const keys = Array.isArray(art.keywords) ? art.keywords : [];
    const atts = Array.isArray(art.attachments) ? art.attachments : [];
    const cgBadge = cgBadgeHtml(S.cgByArticle[art.id]);
    box.innerHTML = `<div class="pick-pv-hint">더블클릭하면 큐시트에 들어갑니다 · 오른쪽 클릭으로 상세 메뉴</div>
      <div class="pv-title">${esc(art.title || '')}</div>
      <div class="pv-meta">
        <span class="badge ${esc(ART_BADGE(art.type))}">${esc(art.type || '기사')}</span>
        <span>${esc(art.author || '')}</span><span>${esc(art.air_date || '')}</span><span>${esc(mmss(art.duration_sec || 0))}</span>
        <span class="chip ${esc(st)}">${esc(art.status_label || STATUS_LABEL[st] || st)}</span>
        ${art.breaking ? '<span class="chip breaking">속보</span>' : ''}${cgBadge}
      </div>
      <div class="pv-sec"><div class="pv-h">앵커 멘트</div><div class="pv-body pv-script${String(art.anchor || '').trim() ? '' : ' empty'}">${String(art.anchor || '').trim() ? esc(art.anchor) : '앵커 멘트가 없습니다.'}</div></div>
      <div class="pv-sec"><div class="pv-h">리포트 본문</div><div class="pv-body pv-script${String(art.body || '').trim() ? '' : ' empty'}">${String(art.body || '').trim() ? esc(art.body) : '본문이 없습니다.'}</div></div>
      <div class="pv-sec"><div class="pv-h">자막 · 수퍼 <span class="pv-sec-n">${subs.length}</span></div>${pvSubtitlesHtml(subs)}</div>
      ${atts.length ? `<div class="pv-sec"><div class="pv-h">첨부 사진 <span class="pv-sec-n">${atts.length}</span></div>${pvAttachmentsHtml(atts, '')}</div>` : ''}
      ${keys.length ? `<div class="pv-kw"><span class="muted">키워드</span>${keys.map(k => `<span class="hook-pill">#${esc(k)}</span>`).join('')}</div>` : ''}
      ${ytSafeUrl(art.youtube_url) ? `<div class="row wrap" style="margin-top:4px"><a class="btn tiny yt-watch" ${ytWatchAttrs(ytSafeUrl(art.youtube_url))} title="유튜브 방송 영상 보기 — 새 탭"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a></div>` : ''}`;
  }
  async function selectPickPreview(articleId) {
    S.pickPreviewId = articleId;
    $$('#pick-list .pickitem').forEach(x => x.classList.toggle('sel', x.dataset.id === articleId));
    let art = (S.pickList || []).find(a => a.id === articleId) || null;
    if (API.getArticle) {
      try { const full = await API.getArticle(articleId); S.artCache[articleId] = full; art = Object.assign({}, art || {}, full); }
      catch (e) { /* 목록 요약만으로 표시 */ }
    }
    if (S.pickPreviewId !== articleId) return;
    renderPickPreview(art);
  }
  async function renderCueSide(c) {
    if (S.pickPreviewId) {
      const pp = S.artCache[S.pickPreviewId] || (S.pickList || []).find(a => a.id === S.pickPreviewId);
      if (pp) { renderPickPreview(pp); return; }
    }
    const it = ((c && c.items) || []).find(x => x.id === S.selItemId) || null;
    const noEl = $('#cue-preview-no');
    const box = $('#cue-preview-body');
    if (!box) return;
    if (!it) {
      if (noEl) noEl.textContent = '—';
      box.innerHTML = '<p class="hint tiny">큐시트 행을 클릭하면 앵커 멘트·본문·클립 ID·원고 이력이 보입니다. 더블클릭하면 수정 창이 열립니다.</p>';
      return;
    }
    if (noEl) noEl.textContent = `No.${it.order}`;
    if (it.custom || !it.article_id) {
      const phHint = it.placeholder ? '클릭해서 기사를 고르면 제목·소요·기자·기본 배지가 바로 채워집니다.' : (it.note || '비기사 항목입니다.');
      const ytCustom = ytSafeUrl(it.youtube_url);
      box.innerHTML = `<div class="pv-title">${esc(it.title)}</div><div class="pv-meta"><span class="badge">–</span><span>${esc(it.fmt_label || it.type || '비기사')}</span><span>${esc(it.placeholder ? '기사 선택 대기' : (it.duration_text || ''))}</span><span>${it.mic_on ? 'MIC ON' : 'MIC OFF'}</span></div><div class="pv-body"><p>${esc(phHint)}</p></div>`
        + `<div class="row wrap" style="margin-top:4px">${ytCustom ? `<a class="btn tiny yt-watch" ${ytWatchAttrs(ytCustom)} title="유튜브 방송 영상 보기 — 새 탭"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a>` : ''}${can('cue.edit') && !it.placeholder ? `<button type="button" class="btn tiny soft" id="cue-side-yt">${ytCustom ? '✏ 유튜브 링크' : '＋ 유튜브 링크'}</button>` : ''}</div>`;
      return;
    }
    // RBAC 유지 — 기사 보기 권한이 없는 사용자(아나운서 등)에게는 본문을 노출하지 않는다
    if (!can('articles.view')) {
      box.innerHTML = `<div class="pv-title">${esc(it.title)}</div><div class="pv-meta"><span class="badge ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span><span>${esc(it.author || '')}</span><span>${esc(mmss(it.duration_sec))}</span></div><div class="pv-body"><p class="hint tiny">기사 원고 미리보기는 기사 보기 권한이 있을 때 표시됩니다. 프롬프터에서 전체 원고를 볼 수 있습니다.</p></div>`;
      return;
    }
    let art = null;
    try { art = await API.getArticle(it.article_id); S.artCache[it.article_id] = art; }
    catch (e) { art = null; }
    if (S.selItemId !== it.id) return;
    if (!art) {
      // 원본 기사가 사라진 경우 — 이전 원고(사본)를 보여 주지 않고 상태만 알린다
      box.innerHTML = `<div class="pv-title">${esc(it.title)}</div>
        <div class="pv-meta"><span class="badge ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span><span>${esc(it.author || '')}</span><span>${esc(mmss(it.duration_sec))}</span></div>
        <div class="state-note err">원본 기사가 삭제되었거나 찾을 수 없습니다. 이전 원고는 표시하지 않습니다.${isDesk() && !(c.locked || c.status === 'confirmed') ? ' 행을 눌러 다른 기사로 바꾸세요.' : ''}</div>`;
      return;
    }
    const st = art.status || 'draft';
    const anchor = String(art.anchor || '');
    const body = String(art.body || '');
    const clip = art.clip_id || it.clip_id || '';
    const subs = Array.isArray(art.subtitles) ? art.subtitles : [];
    const keys = Array.isArray(art.keywords) ? art.keywords : [];
    const atts = Array.isArray(art.attachments) ? art.attachments : [];
    await loadCgForArticle(it.article_id);
    if (S.selItemId !== it.id) return;
    const cgBadge = cgBadgeHtml(S.cgByArticle[it.article_id]);
    const stHint = { draft: '작성 중인 기사입니다. 확정된 원고가 아니면 데스크가 확인하세요.',
      submitted: '데스크 확인을 기다리는 기사입니다.', rejected: '반려된 기사입니다. 사유를 확인한 뒤 재승인하세요.' }[st] || '';
    let revHtml = '<p class="hint tiny">이력을 불러오는 중…</p>';
    if (API.listRevisions) {
      let revs = S.revCache[it.article_id];
      if (!revs) { try { revs = await API.listRevisions(it.article_id); S.revCache[it.article_id] = revs; } catch (e) { revs = null; } }
      if (revs === null) revHtml = '<p class="hint tiny">원고 이력은 본인 기사나 데스크만 볼 수 있습니다.</p>';
      else if (revs.length) {
        revHtml = `<div class="hrow"><span>원고 이력 · <b>${revs.length}판</b></span></div>` + revs.slice(0, 3).map((r, i) => `<div class="hrow"><span>${esc(hhmm(r.saved_at))} <b>${esc(r.saved_by || '')}</b>${i === 0 ? ' · 직전 판' : ''} · r${esc(r.rev_no)}</span><button type="button" class="undo" data-side-restore="${esc(r.id)}">↩ 이 판으로 되돌리기</button></div>`).join('');
      } else revHtml = '<p class="hint tiny">저장 이력이 아직 없습니다.</p>';
    }
    if (S.selItemId !== it.id) return;
    const canEdit = isDesk() || art.author_id === (S.me || {}).id;
    const ytUrl = ytSafeUrl(it.youtube_url) || ytSafeUrl(art.youtube_url);
    box.innerHTML = `<div class="pv-title">${esc(art.title || it.title)}</div>
      <div class="pv-meta">
        <span class="badge ${esc(ART_BADGE(art.type || it.type))}">${esc(art.type || it.type || '기사')}</span>
        <span>${esc(art.author || it.author || '')}</span>
        <span>${esc(art.air_date || '')}</span>
        <span>${esc(mmss(it.duration_sec))}</span>
        <span class="chip ${esc(st)}">${esc(art.status_label || STATUS_LABEL[st] || st)}</span>
        ${it.breaking ? '<span class="chip breaking">속보</span>' : ''}
        ${it.embargo_at ? `<span class="chip embargo">엠바고 ${esc(embargoText(it.embargo_at))}</span>` : ''}
        ${cgBadge}
      </div>
      ${stHint ? `<div class="state-note ${st === 'rejected' ? 'err' : ''}">${esc(stHint)}</div>` : ''}
      <div class="pv-sec">
        <div class="pv-sec-h">앵커 멘트</div>
        <div class="pv-body pv-script${anchor.trim() ? '' : ' empty'}" id="cue-side-anchor">${anchor.trim() ? esc(anchor) : '앵커 멘트가 없습니다.'}</div>
      </div>
      <div class="pv-sec">
        <div class="pv-sec-h">리포트 본문 <span class="pv-sec-n">${body.replace(/\s/g, '').length.toLocaleString()}자</span></div>
        <div class="pv-body pv-script${body.trim() ? '' : ' empty'}" id="cue-side-body">${body.trim() ? esc(body) : '본문이 없습니다.'}</div>
      </div>
      <div class="pv-sec">
        <div class="pv-sec-h">자막 · 수퍼 <span class="pv-sec-n">${subs.length}</span></div>
        ${pvSubtitlesHtml(subs)}
      </div>
      <div class="pv-sec" id="cue-side-atts">
        <div class="pv-sec-h">첨부 사진 <span class="pv-sec-n">${atts.length}</span></div>
        ${pvAttachmentsHtml(atts, '첨부된 사진이 없습니다.')}
      </div>
      ${clip ? `<div class="clip"><span class="muted">CLIP ID</span><b>${esc(clip)}</b></div>` : ''}
      ${keys.length ? `<div class="pv-kw"><span class="muted">키워드</span>${keys.map(k => `<span class="hook-pill">#${esc(k)}</span>`).join('')}</div>` : ''}
      <div class="his" id="cue-side-history">${revHtml}</div>
      <div class="row wrap" style="margin-top:4px">
        ${ytUrl ? `<a class="btn tiny yt-watch" ${ytWatchAttrs(ytUrl)} title="유튜브 방송 영상 보기 — 새 탭"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a>` : ''}
        <button type="button" class="btn tiny primary" id="cue-side-edit" ${canEdit ? '' : 'disabled title="본인 기사나 데스크만 수정할 수 있습니다"'}>기사 수정</button>
        <button type="button" class="btn tiny" id="cue-side-copytext">기사 복사</button>
        ${can('cue.edit') ? `<button type="button" class="btn tiny soft" id="cue-side-yt" title="이 항목의 유튜브 다시보기 링크 설정">${ytUrl ? '✏ 유튜브 링크' : '＋ 유튜브 링크'}</button>` : ''}
      </div>`;
    const hist = $('#cue-side-history');
    if (hist) $$('[data-side-restore]', hist).forEach(btn => btn.addEventListener('click', guard(async () => {
      await restoreRevisionFlow(it.article_id, btn.dataset.sideRestore);
      await loadCue();
    })));
    const editBtn = $('#cue-side-edit');
    if (editBtn) editBtn.addEventListener('click', () => openEditor(it.article_id));
    const copyBtn = $('#cue-side-copytext');
    if (copyBtn) copyBtn.addEventListener('click', guard(async () => {
      const ok = await copyTextToClipboard(articleCopyText(art));
      toast(ok ? '기사를 복사했습니다.' : '클립보드에 복사하지 못했습니다.');
    }));
  }

  /* ───────────── v2.1.4 — 좌우 2패널 드래그 & 드롭 편성 (NRCS 방식) ───────────── */
  function cueWritableNow() {
    if (!isDesk()) return false;
    const c = S.cue || {};
    return !(c.locked || c.status === 'confirmed');
  }
  /* v2.1.6 — 기본 편집(#rundown-list .ritem)과 B4 인쇄지 편집(#b4-pages tr.b4-row) 공용 드롭 계산 */
  function cueDropSurface() {
    if (S.cueMode === 'b4') {
      return { rows: $$('#b4-pages tr.b4-row'), list: $('#b4-pages'), container: $('#b4-main'), line: $('#b4-drop-line') };
    }
    return { rows: $$('#rundown-list .ritem'), list: $('#rundown-list'), container: document.querySelector('.rundown'), line: $('#cue-drop-line') };
  }
  function cueDropGeom(clientY) {
    const surf = cueDropSurface();
    const list = surf.list;
    const rows = surf.rows;
    let idx = rows.length;
    let y = null;
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i].getBoundingClientRect();
      if (clientY < r.top + r.height / 2) { idx = i; y = r.top; break; }
    }
    if (y === null) y = rows.length ? rows[rows.length - 1].getBoundingClientRect().bottom : (list ? list.getBoundingClientRect().top + 6 : 0);
    return { idx, y };
  }
  function showCueDropLine(clientY) {
    const surf = cueDropSurface();
    const line = surf.line;
    const cont = surf.container;
    if (!line || !cont) return;
    const g = cueDropGeom(clientY);
    const rr = cont.getBoundingClientRect();
    line.style.top = Math.max(0, Math.round(g.y - rr.top - 2)) + 'px';
    line.dataset.pos = String(g.idx);
    line.classList.add('show');
    surf.rows.forEach((r, i) => {
      r.classList.toggle('drop-target', i === g.idx);
      r.classList.remove('drop-before', 'drop-after');
    });
  }
  function hideCueDropLine() {
    ['#cue-drop-line', '#b4-drop-line'].forEach(sel => {
      const line = $(sel);
      if (line) { line.classList.remove('show'); delete line.dataset.pos; }
    });
    $$('#rundown-list .ritem, #b4-pages tr.b4-row').forEach(r => r.classList.remove('drop-target', 'drop-before', 'drop-after', 'drag-over', 'dragging'));
    $$('.pickitem.dragging').forEach(x => x.classList.remove('dragging'));
    document.body.classList.remove('cue-dragging-row', 'cue-dragging-article');
  }
  const dropArticleAt = guard(async (articleId, pos) => {
    if (!cueWritableNow()) return toast('기사 편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    const items = (S.cue || {}).items || [];
    if (items.some(it => it.article_id === articleId)) return toast('이미 큐시트에 편성된 기사입니다.');
    const p = Math.max(0, Math.min(items.length, Number(pos) || 0));
    const prevIds = new Set(items.map(x => x.id));
    pushCueUndo('기사 편성');
    S.cue = await API.addCueItem(S.cueDate, currentNews(), articleId, p);
    const added = ((S.cue && S.cue.items) || []).find(it => !prevIds.has(it.id)) || ((S.cue && S.cue.items) || [])[p];
    if (added) S.selItemId = added.id;
    renderCue();
    await loadPicker();
    if (added) toast((p === 0 ? '맨 위' : p + 1 + '번째 줄') + '에 편성했습니다 · ' + added.title);
  });
  const dropRowAt = guard(async (srcId, targetIdx) => {
    if (!cueWritableNow()) return;
    const items = ((S.cue || {}).items || []).slice();
    const from = items.findIndex(x => x.id === srcId);
    if (from < 0) return;
    let insert = targetIdx > from ? targetIdx - 1 : targetIdx;
    insert = Math.max(0, Math.min(items.length - 1, insert));
    if (insert === from) return;
    const [moved] = items.splice(from, 1);
    items.splice(insert, 0, moved);
    S.selItemId = srcId;
    pushCueUndo('순서 이동');
    await persistOrder(items);
    toast(`순서를 ${insert + 1}번째로 옮겼습니다 · ${moved.title}`);
  });

  let cueDnDBound = false;
  function bindDrag() {
    if (cueDnDBound) return;
    cueDnDBound = true;
    const list = $('#rundown-list');
    const pool = $('#pick-list');
    if (list) {
      list.addEventListener('dragstart', (e) => {
        const row = e.target.closest ? e.target.closest('.ritem') : null;
        if (!row) return;
        if (!cueWritableNow()) { e.preventDefault(); return; }
        S.dragId = row.dataset.item;
        S.dragArticleId = null;
        try {
          e.dataTransfer.effectAllowed = 'move';
          e.dataTransfer.setData('text/plain', 'item:' + S.dragId);
        } catch (err) {}
        row.classList.add('dragging');
        document.body.classList.add('cue-dragging-row');
      });
      list.addEventListener('dragend', () => {
        S.dragId = null;
        hideCueDropLine();
      });
      list.addEventListener('dragenter', (e) => {
        if (!S.dragArticleId && !S.dragId) return;
        if (!cueWritableNow()) return;
        e.preventDefault();
        showCueDropLine(e.clientY);
      });
      list.addEventListener('dragover', (e) => {
        if (!S.dragArticleId && !S.dragId) return;
        if (!cueWritableNow()) return;
        e.preventDefault();
        try { e.dataTransfer.dropEffect = S.dragArticleId ? 'copy' : 'move'; } catch (err) {}
        showCueDropLine(e.clientY);
      });
      list.addEventListener('dragleave', (e) => {
        // relatedTarget 이 없으면 좌표로 판정 — 목록 밖으로 나갔을 때만 표시선을 숨긴다
        if (e.relatedTarget && list.contains(e.relatedTarget)) return;
        const r = list.getBoundingClientRect();
        if (e.clientX < r.left - 8 || e.clientX > r.right + 8 || e.clientY < r.top - 8 || e.clientY > r.bottom + 8) hideCueDropLine();
      });
      list.addEventListener('drop', guard(async (e) => {
        const kind = S.dragArticleId ? 'article' : (S.dragId ? 'item' : null);
        const id = S.dragArticleId || S.dragId;
        if (!kind || !id) return;
        e.preventDefault();
        const g = cueDropGeom(e.clientY);
        hideCueDropLine();
        if (kind === 'article') await dropArticleAt(id, g.idx);
        else await dropRowAt(id, g.idx);
      }));
    }
    const b4pages = $('#b4-pages');
    if (b4pages) {
      b4pages.addEventListener('dragstart', (e) => {
        const handle = e.target.closest ? e.target.closest('.b4-handle') : null;
        if (!handle) return;
        const row = handle.closest('tr.b4-row');
        if (!row) return;
        if (!cueWritableNow()) { e.preventDefault(); return; }
        S.dragId = row.dataset.item;
        S.dragArticleId = null;
        try {
          e.dataTransfer.effectAllowed = 'move';
          e.dataTransfer.setData('text/plain', 'item:' + S.dragId);
        } catch (err) {}
        row.classList.add('dragging');
        document.body.classList.add('cue-dragging-row');
      });
      b4pages.addEventListener('dragend', () => {
        S.dragId = null;
        hideCueDropLine();
      });
      b4pages.addEventListener('dragenter', (e) => {
        if (!S.dragArticleId && !S.dragId) return;
        if (!cueWritableNow()) return;
        e.preventDefault();
        showCueDropLine(e.clientY);
      });
      b4pages.addEventListener('dragover', (e) => {
        if (!S.dragArticleId && !S.dragId) return;
        if (!cueWritableNow()) return;
        e.preventDefault();
        try { e.dataTransfer.dropEffect = S.dragArticleId ? 'copy' : 'move'; } catch (err) {}
        showCueDropLine(e.clientY);
      });
      b4pages.addEventListener('dragleave', (e) => {
        if (e.relatedTarget && b4pages.contains(e.relatedTarget)) return;
        const r = b4pages.getBoundingClientRect();
        if (e.clientX < r.left - 8 || e.clientX > r.right + 8 || e.clientY < r.top - 8 || e.clientY > r.bottom + 8) hideCueDropLine();
      });
      b4pages.addEventListener('drop', guard(async (e) => {
        const kind = S.dragArticleId ? 'article' : (S.dragId ? 'item' : null);
        const id = S.dragArticleId || S.dragId;
        if (!kind || !id) return;
        e.preventDefault();
        const g = cueDropGeom(e.clientY);
        hideCueDropLine();
        if (kind === 'article') await dropArticleAt(id, g.idx);
        else await dropRowAt(id, g.idx);
      }));
    }
    if (pool) {
      pool.addEventListener('dragstart', (e) => {
        const el = e.target.closest ? e.target.closest('.pickitem') : null;
        if (!el) return;
        if (el.classList.contains('used') || !cueWritableNow()) { e.preventDefault(); return; }
        S.dragArticleId = el.dataset.id;
        S.dragId = null;
        try {
          e.dataTransfer.effectAllowed = 'copy';
          e.dataTransfer.setData('text/plain', 'article:' + S.dragArticleId);
        } catch (err) {}
        el.classList.add('dragging');
        document.body.classList.add('cue-dragging-article');
      });
      pool.addEventListener('dragend', () => {
        S.dragArticleId = null;
        hideCueDropLine();
      });
      pool.addEventListener('click', guard(async (e) => {
        // v2.2.1 — 터치 기기 전용 [＋] 버튼(데스크톱은 더블클릭·드래그로만 편성)
        const b = e.target.closest ? e.target.closest('.pk-add') : null;
        if (!b) return;
        e.preventDefault();
        e.stopPropagation();
        await dropArticleAt(b.dataset.add, ((S.cue || {}).items || []).length);
      }));
    }
    const batchGo = $('#pick-batch-go');
    if (batchGo) batchGo.addEventListener('click', guard(() => insertSelectedBatch()));
    const batchClear = $('#pick-batch-clear');
    if (batchClear) batchClear.addEventListener('click', () => {
      S.pickSel = new Set();
      $$('#pick-list .pickitem').forEach(el => {
        el.classList.remove('selected');
        const c = el.querySelector('.pk-check'); if (c) c.checked = false;
      });
      renderPickBatchBar();
    });
  }

  const persistOrder = guard(async (items) => {
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
    renderCue();
  });

  /* ═══════════════ v2.1.6 — 큐시트 2모드(기본 편집 / B4 인쇄지 편집) ═══════════════
     · 기본 편집: 기존 3단(승인 기사 풀 + 큐시트 표 + 상세 미리보기)을 그대로 둔다.
     · B4 인쇄지 편집: 왼쪽 승인 기사 풀(접기/펴기) + 오른쪽 실제 B4 인쇄지(print.js 와 같은 템플릿·같은 CSS).
       셀 클릭 → 인라인 수정/기호 팝오버, ⋮⋮ 드래그 → 순서 이동, 두 번 클릭/✎ → 행 편집 모달. */
  let cuePoolLoaded = false;
  function escSel(v) { return String(v || '').replace(/["\\]/g, '\\$&'); }
  function prompterUrl() {
    const q = new URLSearchParams({ date: S.cueDate, news: currentNews(), autostart: '1' });
    if (S.selItemId) q.set('item', S.selItemId);
    return 'prompter.html?' + q.toString();
  }
  function viewerUrl() {
    return 'viewer.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews());
  }
  function updatePrompterLinks() {
    const pu = prompterUrl();
    const np = $('#nav-prompter'); if (np) np.href = pu;
    const gp = $('#cue-go-prompter'); if (gp) gp.href = pu;
    const gv = $('#cue-go-viewer'); if (gv) gv.href = viewerUrl();
    const bp = $('#btn-cue-prompter'); if (bp) bp.dataset.prompterUrl = pu;
  }

  function applyCueMode(mode, save) {
    const m = mode === 'b4' ? 'b4' : 'basic';
    S.cueMode = m;
    if (save) { try { localStorage.setItem(CUE_MODE_KEY, m); } catch (e) {} }
    const view = $('#view-cuesheet');
    if (!view) return;
    view.classList.toggle('b4-mode', m === 'b4');
    document.body.classList.toggle('cue-b4-mode', m === 'b4');
    $$('#cue-mode-toggle button').forEach(b => b.classList.toggle('on', b.dataset.cueMode === m));
    const docker = view.querySelector('.docker');
    const b4 = $('#b4-docker');
    const pool = $('#cue-pool');
    const slot = $('#b4-pool-slot');
    if (m === 'b4') {
      if (docker) docker.classList.add('hidden');
      if (b4) b4.classList.remove('hidden');
      if (pool && slot && pool.parentElement !== slot) slot.appendChild(pool);
      if (!cuePoolLoaded) {
        cuePoolLoaded = true;
        try { S.cuePoolCollapsed = localStorage.getItem('nd.cue.pool') === '1'; } catch (e) { S.cuePoolCollapsed = false; }
      }
      applyPoolCollapsed(false);
      try { S.cueSideCollapsed = localStorage.getItem('nd.cue.side') === '1'; } catch (e) { S.cueSideCollapsed = false; }
      applySideCollapsed(false);
      requestAnimationFrame(() => { fitB4Sheet(); renderB4Sheet(); });
    } else {
      S.cueB4Sel = null;
      if (b4) b4.classList.add('hidden');
      if (docker) {
        docker.classList.remove('hidden');
        if (pool && pool.parentElement !== docker) docker.insertBefore(pool, docker.firstChild);
      }
    }
    if (S.cue) renderCue();
  }

  function applyPoolCollapsed(toggle) {
    const wrap = $('#b4-docker'); if (!wrap) return;
    if (toggle) S.cuePoolCollapsed = !S.cuePoolCollapsed;
    if (typeof S.cuePoolCollapsed !== 'boolean') S.cuePoolCollapsed = false;
    wrap.classList.toggle('pool-collapsed', !!S.cuePoolCollapsed);
    try { localStorage.setItem('nd.cue.pool', S.cuePoolCollapsed ? '1' : '0'); } catch (e) {}
    const btn = $('#b4-pool-toggle');
    if (btn) {
      btn.setAttribute('aria-expanded', S.cuePoolCollapsed ? 'false' : 'true');
      const ico = btn.querySelector('.pt-ico'); const lbl = btn.querySelector('.pt-lbl');
      if (ico) ico.textContent = S.cuePoolCollapsed ? '▶' : '◀';
      if (lbl) lbl.textContent = S.cuePoolCollapsed ? '기사 풀' : '접기';
      btn.title = S.cuePoolCollapsed ? '승인 기사 풀 펴기' : '승인 기사 풀 접기';
    }
    setTimeout(fitB4Sheet, 40);
  }

  /* ───────────── v2.2.2 — 큐시트 3단 레이아웃 폭 조절 · 좌/우 패널 숨김 ─────────────
     경계선을 끌어 기사 풀(220~520px)·미리보기(240~620px) 폭을 바꾸고, 핸들 더블클릭 시 기본값.
     가운데(큐시트) 최소 420px 보장. 토글로 양쪽 패널을 숨기면 큐시트가 넓어진다.
     설정은 localStorage(nd.cue.layout.v1)에 남아 새로고침·재접속 뒤에도 그대로다. */
  const CUE_LAYOUT_KEY = 'nd.cue.layout.v1';
  const CUE_LAYOUT_LIMITS = { leftMin: 220, leftMax: 520, rightMin: 240, rightMax: 620, centerMin: 420, resizer: 8 };
  function loadCueLayout() {
    const lay = { leftW: null, rightW: null, hideLeft: false, hideRight: false };
    try {
      const raw = JSON.parse(localStorage.getItem(CUE_LAYOUT_KEY) || 'null');
      if (raw && typeof raw === 'object') {
        if (raw.leftW !== null && raw.leftW !== undefined && isFinite(Number(raw.leftW))) lay.leftW = Number(raw.leftW);
        if (raw.rightW !== null && raw.rightW !== undefined && isFinite(Number(raw.rightW))) lay.rightW = Number(raw.rightW);
        lay.hideLeft = !!raw.hideLeft; lay.hideRight = !!raw.hideRight;
      }
    } catch (e) {}
    S.cueLayout = lay;
    return lay;
  }
  function saveCueLayout() {
    try { localStorage.setItem(CUE_LAYOUT_KEY, JSON.stringify(S.cueLayout || {})); } catch (e) {}
  }
  function cueDefaultColWidth(side) {
    const w = window.innerWidth || 1920;
    const cl = (v, a, b) => Math.min(b, Math.max(a, v));
    if (w >= 1700) return side === 'left' ? cl(Math.round(w * 0.19), 340, 460) : cl(Math.round(w * 0.22), 380, 540);
    if (w >= 1500) return side === 'left' ? cl(Math.round(w * 0.19), 300, 380) : cl(Math.round(w * 0.21), 320, 440);
    return side === 'left' ? 310 : 330;
  }
  function applyCueLayout() {
    const lay = S.cueLayout || loadCueLayout();
    const dock = document.querySelector('.docker');
    if (!dock) return;
    const L = CUE_LAYOUT_LIMITS;
    if (lay.leftW != null) lay.leftW = Math.min(L.leftMax, Math.max(L.leftMin, Math.round(Number(lay.leftW))));
    if (lay.rightW != null) lay.rightW = Math.min(L.rightMax, Math.max(L.rightMin, Math.round(Number(lay.rightW))));
    // 컨테이너가 좁아졌을 때 가운데(큐시트) 420px 이상 보장 — 오른쪽 → 왼쪽 순으로 줄임
    const total = dock.clientWidth;
    if (total >= 1220) {
      const res = (lay.hideLeft ? 0 : L.resizer) + (lay.hideRight ? 0 : L.resizer);
      const maxSum = total - res - L.centerMin;
      let lw = lay.hideLeft ? 0 : (lay.leftW != null ? lay.leftW : cueDefaultColWidth('left'));
      let rw = lay.hideRight ? 0 : (lay.rightW != null ? lay.rightW : cueDefaultColWidth('right'));
      if (lw + rw > maxSum) {
        if (lay.rightW != null && rw > L.rightMin) rw = Math.max(L.rightMin, maxSum - lw);
        if (lay.leftW != null && lw + rw > maxSum) lw = Math.max(L.leftMin, maxSum - rw);
        if (lay.rightW != null) lay.rightW = Math.round(rw);
        if (lay.leftW != null) lay.leftW = Math.round(lw);
      }
    }
    dock.classList.toggle('hide-left', !!lay.hideLeft);
    dock.classList.toggle('hide-right', !!lay.hideRight);
    if (lay.leftW != null) dock.style.setProperty('--cue-left-w', lay.leftW + 'px'); else dock.style.removeProperty('--cue-left-w');
    if (lay.rightW != null) dock.style.setProperty('--cue-right-w', lay.rightW + 'px'); else dock.style.removeProperty('--cue-right-w');
    const bl = $('#cue-hide-left'), br = $('#cue-hide-right');
    if (bl) {
      bl.setAttribute('aria-pressed', lay.hideLeft ? 'true' : 'false');
      bl.classList.toggle('on', !!lay.hideLeft);
      bl.textContent = lay.hideLeft ? '기사 풀 표시' : '기사 풀 숨김';
    }
    if (br) {
      br.setAttribute('aria-pressed', lay.hideRight ? 'true' : 'false');
      br.classList.toggle('on', !!lay.hideRight);
      br.textContent = lay.hideRight ? '미리보기 표시' : '미리보기 숨김';
    }
    const rsl = $('#cue-rs-left'), rsr = $('#cue-rs-right');
    if (rsl) rsl.setAttribute('aria-valuenow', String(Math.round((lay.leftW != null ? lay.leftW : cueDefaultColWidth('left')))));
    if (rsr) rsr.setAttribute('aria-valuenow', String(Math.round((lay.rightW != null ? lay.rightW : cueDefaultColWidth('right')))));
  }
  function bindCueLayout() {
    loadCueLayout();
    applyCueLayout();
    const dock = document.querySelector('.docker');
    if (!dock) return;
    const bl = $('#cue-hide-left'), br = $('#cue-hide-right');
    if (bl) bl.addEventListener('click', () => { const l = S.cueLayout; l.hideLeft = !l.hideLeft; saveCueLayout(); applyCueLayout(); });
    if (br) br.addEventListener('click', () => { const l = S.cueLayout; l.hideRight = !l.hideRight; saveCueLayout(); applyCueLayout(); });
    const L = CUE_LAYOUT_LIMITS;
    $$('.docker-resizer', dock).forEach(h => {
      const side = h.dataset.resizer === 'right' ? 'right' : 'left';
      const varName = side === 'left' ? '--cue-left-w' : '--cue-right-w';
      const minW = side === 'left' ? L.leftMin : L.rightMin;
      const maxW = side === 'left' ? L.leftMax : L.rightMax;
      const resetWidth = () => { const l = S.cueLayout; if (side === 'left') l.leftW = null; else l.rightW = null; saveCueLayout(); applyCueLayout(); };
      h.addEventListener('dblclick', (e) => {
        e.preventDefault(); e.stopPropagation();
        resetWidth();
        toast(side === 'left' ? '기사 풀 폭을 기본값으로 되돌렸습니다.' : '미리보기 폭을 기본값으로 되돌렸습니다.');
      });
      h.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return;
        e.preventDefault(); e.stopPropagation();
        const lay = S.cueLayout;
        const target = side === 'left' ? $('#cue-pool') : $('#cue-side');
        if (!target) return;
        const other = side === 'left' ? $('#cue-side') : $('#cue-pool');
        const startX = e.clientX;
        const startW = target.getBoundingClientRect().width;
        const otherHidden = side === 'left' ? lay.hideRight : lay.hideLeft;
        const otherW = otherHidden || !other ? 0 : other.getBoundingClientRect().width;
        const res = (lay.hideLeft ? 0 : L.resizer) + (lay.hideRight ? 0 : L.resizer);
        const maxByCenter = dock.clientWidth - res - otherW - L.centerMin;
        const max = Math.max(minW, Math.min(maxW, maxByCenter));
        h.classList.add('dragging');
        document.body.classList.add('cue-resizing');
        try { h.setPointerCapture(e.pointerId); } catch (err) {}
        const move = (ev) => {
          const dx = ev.clientX - startX;
          const w = Math.round(Math.min(max, Math.max(minW, side === 'left' ? startW + dx : startW - dx)));
          if (side === 'left') lay.leftW = w; else lay.rightW = w;
          dock.style.setProperty(varName, w + 'px');
        };
        const up = () => {
          h.classList.remove('dragging');
          document.body.classList.remove('cue-resizing');
          window.removeEventListener('pointermove', move);
          window.removeEventListener('pointerup', up);
          window.removeEventListener('pointercancel', up);
          saveCueLayout();
          applyCueLayout();
        };
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
        window.addEventListener('pointercancel', up);
      });
      h.addEventListener('keydown', (e) => {
        const lay = S.cueLayout;
        const cur = side === 'left'
          ? (lay.leftW != null ? lay.leftW : cueDefaultColWidth('left'))
          : (lay.rightW != null ? lay.rightW : cueDefaultColWidth('right'));
        if (e.key === 'Enter' || e.key === 'Home') { e.preventDefault(); resetWidth(); return; }
        let delta = 0;
        if (e.key === 'ArrowLeft') delta = side === 'left' ? -16 : 16;
        else if (e.key === 'ArrowRight') delta = side === 'left' ? 16 : -16;
        if (!delta) return;
        e.preventDefault();
        const w = Math.min(maxW, Math.max(minW, cur + delta));
        if (side === 'left') lay.leftW = w; else lay.rightW = w;
        saveCueLayout(); applyCueLayout();
      });
    });
    let rzT = null;
    window.addEventListener('resize', () => { clearTimeout(rzT); rzT = setTimeout(applyCueLayout, 100); });
  }

  function fitB4Sheet() {
    const main = $('#b4-main'); const pages = $('#b4-pages');
    if (!main || !pages || S.cueMode !== 'b4') return;
    const avail = Math.max(320, main.clientWidth - 30);
    const zoom = Math.max(0.42, Math.min(1.28, avail / 971));   // B4 257mm ≈ 971px (96dpi)
    pages.style.setProperty('--b4-zoom', zoom.toFixed(3));
    pages.classList.toggle('b4-zoomed', zoom > 1.02);
  }

  function renderB4Sheet() {
    const pagesEl = $('#b4-pages');
    if (!pagesEl) return;
    const NDC = window.NDCueSheet;
    if (!NDC) return;
    const c = S.cue || { items: [] };
    const locked = !!(c.locked || c.status === 'confirmed');
    const ro = !isDesk() || locked;
    const items = c.items || [];
    const prog = S.programs.find(p => p.id === (c.news_id || currentNews())) || {};
    const sheet = Object.assign({}, c, {
      date: c.date || S.cueDate,
      news_name: c.news_name || newsName(currentNews()),
      air_time: c.air_time || prog.air_time || '',
    });
    const N = NDC.ROWS_PER_PAGE;
    const chunks = [];
    for (let i = 0; i < items.length; i += N) chunks.push(items.slice(i, i + N));
    if (!chunks.length) chunks.push([]);
    pagesEl.innerHTML = chunks.map((rows, i) => NDC.pageHtml(sheet, rows, i + 1, chunks.length, { edit: true, readonly: ro })).join('');
    pagesEl.classList.toggle('b4-readonly', ro);
    const cnt = $('#b4-paper-count');
    if (cnt) cnt.textContent = `${items.length}건 · ${chunks.length}장`;
    applyCueTtsHighlight();
    applyB4Sel();
    fitB4Sheet();
    renderB4Panel();
  }

  /* ───────────── v2.1.7 — 우측 '선택 항목 편집' 패널 ─────────────
     시트에서 행이나 칸(제목·VIDEO·AUDIO·비고)을 누르면 그 항목이 패널에 잡히고,
     아나운서(남/여/남녀 2인/없음) · 상태 · 형식 · 방송 아이콘 4그룹을 한 번에 클릭해 바꾼다.
     패널은 .no-print — 인쇄(@media print)에는 시트만 찍힌다. */
  function applyB4Sel() {
    // v2.2.2 — 하이라이트는 행 선택(S.selItemId) 기준. 패널을 열면 openB4Panel 이 S.selItemId 도 함께 맞춘다
    const id = S.selItemId || (S.cueB4Sel && S.cueB4Sel.itemId) || null;
    $$('#b4-pages tr.b4-row').forEach(r => r.classList.toggle('sel', !!id && r.dataset.item === id));
  }
  function applySideCollapsed(toggle) {
    const wrap = $('#b4-docker'); if (!wrap) return;
    if (toggle) S.cueSideCollapsed = !S.cueSideCollapsed;
    wrap.classList.toggle('side-collapsed', !!S.cueSideCollapsed);
    try { localStorage.setItem('nd.cue.side', S.cueSideCollapsed ? '1' : '0'); } catch (e) {}
    const btn = $('#b4-side-toggle');
    if (btn) {
      btn.setAttribute('aria-expanded', S.cueSideCollapsed ? 'false' : 'true');
      const ico = btn.querySelector('.st-ico'); const lbl = btn.querySelector('.st-lbl');
      if (ico) ico.textContent = S.cueSideCollapsed ? '◀' : '▶';
      if (lbl) lbl.textContent = S.cueSideCollapsed ? '선택 항목 편집' : '패널 접기';
    }
    setTimeout(fitB4Sheet, 40);
  }
  /* v2.2.2 — B4 시트에서 단일 클릭 = 행 선택만(하이라이트). 수정은 더블클릭, 속성 패널은 우클릭 메뉴·아이콘 배지로 연다 */
  function selectB4RowOnly(itemId) {
    if (!itemId) return;
    S.selItemId = itemId;
    if (S.cueB4Sel && S.cueB4Sel.itemId !== itemId) { S.cueB4Sel = null; renderB4Panel(); }
    applyB4Sel();
    updatePrompterLinks();
  }
  function openB4Panel(itemId, group) {
    if (!itemId) { closeB4Panel(); return; }
    const prev = S.cueB4Sel && S.cueB4Sel.itemId === itemId ? S.cueB4Sel.group : null;
    S.cueB4Sel = { itemId, group: group || prev || 'video' };
    S.selItemId = itemId;
    applyB4Sel();
    renderB4Panel();
  }
  function closeB4Panel() { S.cueB4Sel = null; applyB4Sel(); renderB4Panel(); }
  function b4SymOn(it, NDC, k) {
    const d = NDC.SYMBOLS[k];
    if (!d) return false;
    if (d.field === 'breaking') return !!it.breaking;
    if (d.field === 'mic') return !!it.mic_on;
    if (d.field === 'break') return !!it.break;
    return (it.symbols || []).includes(k);
  }
  function renderB4Panel() {
    const body = $('#b4-side-body');
    if (!body) return;
    const NDC = window.NDCueSheet;
    const st = S.cueB4Sel;
    const it = st && NDC ? cueItemById(st.itemId) : null;
    if (!NDC || !it) {
      body.dataset.item = '';
      body.innerHTML = '<div class="b4-side-hint"><b>행 더블클릭 또는 우클릭 → 수정</b><br>클릭은 행 선택만 · 수정 창은 더블클릭<br>아나운서 · 상태 · 형식 · 방송 아이콘은 행 우클릭 →<br><b>속성 패널 열기</b>(또는 제목 칸 아이콘 배지)로 고칩니다.</div>';
      return;
    }
    body.dataset.item = it.id;
    const ro = !cueWritableNow();
    const read = String(it.read || '');
    const base = read.replace(/_vcr$/, '');
    const hasVcr = /_vcr$/.test(read) || read === 'vcr';
    const anchors = [
      ['male', '남 앵커', 'assets/icons/anchor_m.png'],
      ['female', '여 앵커', 'assets/icons/anchor_f.png'],
      ['both', '남녀 2인', 'assets/icons/anchor_2s.png'],
      ['none', '없음', ''],
    ];
    const anchorHtml = anchors.map(([k, lbl, img]) => {
      const on = k === 'none' ? (base === '') : (base === k);
      return `<button type="button" class="b4s-anchor${on ? ' on' : ''}" data-b4s-anchor="${k}" aria-pressed="${on ? 'true' : 'false'}" ${ro ? 'disabled' : ''} title="${esc(lbl)}">`
        + (img ? `<img src="${img}" alt="${esc(lbl)}">` : '<span class="b4s-an-emo" aria-hidden="true">✕</span>')
        + `<span>${esc(lbl)}</span></button>`;
    }).join('');
    const stt = it.status || '대기';
    const stCls = { '대기': 'wait', '준비': 'ready', 'ON AIR': 'onair', '완료': 'done', 'SKIP': 'skip' };
    const statusHtml = ITEM_STATUS.map(s => `<button type="button" class="b4s-chip st-${stCls[s] || 'wait'}${s === stt ? ' on' : ''}" data-b4s-status="${escAttr(s)}" aria-pressed="${s === stt ? 'true' : 'false'}" ${ro ? 'disabled' : ''}>${esc(s)}</button>`).join('')
      + `<button type="button" class="b4s-chip st-onair${it.breaking ? ' on' : ''}" data-b4s-toggle="breaking" aria-pressed="${it.breaking ? 'true' : 'false'}" ${ro ? 'disabled' : ''}>🚨 속보</button>`;
    const fmtCur = String(it.fmt || '');
    const fmtOpts = ['', '단신', '리포트', '스트레이트', '앵커리드', '전화', '중계', '대담', '인터뷰', '스팟', '영상', '자막'];
    const fmts = fmtOpts.includes(fmtCur) ? fmtOpts : fmtOpts.concat([fmtCur]);
    const fmtHtml = fmts.map(f => `<button type="button" class="b4s-chip${f === fmtCur ? ' on' : ''}" data-b4s-fmt="${escAttr(f)}" aria-pressed="${f === fmtCur ? 'true' : 'false'}" ${ro ? 'disabled' : ''}>${f ? esc(f) : '형식 없음'}</button>`).join('');
    // v2.1.8 — E-VCR 클립 사전 지정 구역(상태·클립 선택·비우기). 제 목 칸은 건드리지 않는다.
    const evcrClip = evcrClipOf(it);
    const evcrMeta = evcrClip
      ? (evcrClip.manual ? '수동 클립명' : ('ID ' + esc(evcrClip.id || '—') + (evcrClip.duration_s ? ' · ' + mmss(evcrClip.duration_s) : '')))
      : ('제목 매칭 힌트 ' + esc(evcrTitleMatchKey(it.title)));
    const evcrHtml = `
      <section class="b4s-sec b4s-evcr${evcrClip ? ' on' : ''}" data-b4s-evcr>
        <div class="b4s-sec-h"><b>E-VCR 클립</b><span>비우면 빈 슬롯 → E-VCR에서 채움</span></div>
        <div class="b4s-evcr-state ${evcrClip ? 'assigned' : 'empty'}" id="b4s-evcr-state">
          <span class="b4s-evcr-ico" aria-hidden="true">🎞</span>
          <span class="b4s-evcr-txt">
            <b>${evcrClip ? '지정됨' : '빈 슬롯'}</b>
            <span>${evcrClip ? esc(evcrClip.name || evcrClip.id) : 'E-VCR에서 채우기'}</span>
          </span>
        </div>
        <div class="b4s-evcr-btns">
          <button type="button" class="b4s-btn primary" data-b4s="evcr-pick" ${ro ? 'disabled' : ''}>클립 선택…</button>
          <button type="button" class="b4s-btn" data-b4s="evcr-clear" ${ro || !evcrClip ? 'disabled' : ''}>비우기</button>
        </div>
        <div class="b4s-evcr-meta">${evcrMeta}</div>
      </section>`;
    // v2.2.4 — 항목 유튜브 다시보기 링크(확정·방송완료된 큐시트에서도 편집 권한자는 고칠 수 있다)
    const ytU = ytSafeUrl(it.youtube_url);
    const ytHtml = `
      <section class="b4s-sec b4s-yt${ytU ? ' on' : ''}" data-b4s-yt>
        <div class="b4s-sec-h"><b>유튜브 다시보기</b><span>${ytU ? '링크 있음' : '링크 없음'}</span></div>
        <div class="b4s-yt-state">${ytU ? `<a class="yt-watch b4s-yt-link" ${ytWatchAttrs(ytU)} title="새 탭에서 방송 영상 보기"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a>` : '<span class="hint tiny">이 항목의 유튜브 링크가 아직 없습니다.</span>'}</div>
        <div class="b4s-evcr-btns">
          ${can('cue.edit') ? `<button type="button" class="b4s-btn${ytU ? '' : ' primary'}" data-b4s="yt-edit">${ytU ? '✏ 링크 수정…' : '유튜브 링크 설정…'}</button>` : ''}
        </div>
      </section>`;
    const groupsHtml = NDC.SYMBOL_GROUPS.map(g => {
      const active = st.group === g.id;
      const syms = g.keys.map(k => {
        const d = NDC.SYMBOLS[k]; const on = b4SymOn(it, NDC, k);
        return `<button type="button" class="b4s-sym${on ? ' on' : ''}" data-b4s-sym="${k}" aria-pressed="${on ? 'true' : 'false'}" ${ro ? 'disabled' : ''} title="${esc(d.label)}"><span class="emo">${d.glyph}</span><span class="lbl">${esc(d.label)}</span></button>`;
      }).join('');
      return `<section class="b4s-sec${active ? ' active' : ''}" data-b4s-group="${g.id}">
        <div class="b4s-sec-h"><b>${esc(g.title)}</b><span>${esc(g.sub)}</span><button type="button" class="b4s-clr" data-b4s="clear-group" data-group="${g.id}" ${ro ? 'disabled' : ''} title="이 그룹 기호 비우기">비우기</button></div>
        <div class="b4s-syms">${syms}</div>
      </section>`;
    }).join('');
    body.innerHTML = `
      <div class="b4s-item"><span class="b4s-no">No.${String(it.order).padStart(2, '0')}</span><b class="b4s-name" title="${escAttr(it.title || '')}">${esc(it.title || '(제목 없음)')}</b></div>
      ${evcrHtml}
      ${ytHtml}
      <section class="b4s-sec${st.group === 'video' ? ' active' : ''}">
        <div class="b4s-sec-h"><b>아나운서</b><span>VIDEO 칸 — 누가 읽는지</span></div>
        <div class="b4s-anchors">${anchorHtml}</div>
        <div class="b4s-vcrrow"><button type="button" class="b4s-vcr${hasVcr ? ' on' : ''}" data-b4s="vcr" aria-pressed="${hasVcr ? 'true' : 'false'}" ${ro ? 'disabled' : ''}>VCR 完 함께 표시</button></div>
      </section>
      <section class="b4s-sec${st.group === 'cg' ? ' active' : ''}">
        <div class="b4s-sec-h"><b>상태</b><span>왼쪽 편집 열에서도 클릭 전환</span></div>
        <div class="b4s-chips">${statusHtml}</div>
      </section>
      <section class="b4s-sec">
        <div class="b4s-sec-h"><b>형식</b><span>VIDEO 칸에 배지로 찍힘</span></div>
        <div class="b4s-chips">${fmtHtml}</div>
      </section>
      ${groupsHtml}
      <div class="b4s-foot">
        ${it.placeholder ? '<button type="button" class="b4s-btn" data-b4s="pick">기사 선택…</button>' : ''}
        <button type="button" class="b4s-btn" data-b4s="rowedit">행 편집…</button>
        <button type="button" class="b4s-btn" data-b4s="clear">선택 해제</button>
      </div>`;
    /* 다시 그릴 때 패널이 위로 튀지 않게 — 누른 칸의 기호 그룹이 보이도록 스크롤을 맞춘다 */
    const gsec = (st.group && st.group !== 'video') ? body.querySelector(`.b4s-sec[data-b4s-group="${st.group}"]`) : null;
    if (gsec) gsec.scrollIntoView({ block: 'nearest' });
    else body.scrollTop = 0;
  }
  const setB4Anchor = guard(async (itemId, base) => {
    const it = cueItemById(itemId);
    if (!it) return;
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    const cur = String(it.read || '');
    const curBase = cur.replace(/_vcr$/, '');
    const curVcr = /_vcr$/.test(cur) || cur === 'vcr';
    let next;
    if (base === 'none' || base === curBase) next = curVcr ? 'vcr' : '';
    else next = curVcr ? base + '_vcr' : base;
    pushCueUndo('아나운서 변경');
    S.cue = await API.setCueRead(S.cueDate, currentNews(), itemId, next);
    renderCue();
    const lbl = !next ? '없음(앵커 없음)' : next === 'vcr' ? 'VCR 完' : next.replace(/_vcr$/, '') === 'male' ? '남 앵커' : next.replace(/_vcr$/, '') === 'female' ? '여 앵커' : '남녀 2인';
    toast('아나운서 — ' + lbl + (next.endsWith('_vcr') ? ' + VCR' : ''));
  });
  const toggleB4Vcr = guard(async (itemId) => {
    const it = cueItemById(itemId);
    if (!it) return;
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    const cur = String(it.read || '');
    const curBase = cur.replace(/_vcr$/, '');
    const curVcr = /_vcr$/.test(cur) || cur === 'vcr';
    const next = curVcr ? (curBase || '') : (curBase ? curBase + '_vcr' : 'vcr');
    pushCueUndo('VCR 표시 변경');
    S.cue = await API.setCueRead(S.cueDate, currentNews(), itemId, next);
    renderCue();
    toast(next === 'vcr' || next.endsWith('_vcr') ? 'VCR 完을 함께 표시합니다.' : 'VCR 完을 뺐습니다.');
  });
  const setB4Status = guard(async (itemId, status) => {
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    pushCueUndo('진행 상태 변경');
    S.cue = await API.setCueItemStatus(S.cueDate, currentNews(), itemId, status);
    renderCue();
    toast('진행 상태 — ' + status);
  });
  const setB4Format = guard(async (itemId, fmt) => {
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    pushCueUndo('형식 변경');
    S.cue = await API.setCueFormat(S.cueDate, currentNews(), itemId, fmt);
    renderCue();
    toast(fmt ? ('형식을 ' + fmt + '(으)로 바꿨습니다.') : '형식을 비웠습니다.');
  });
  const toggleB4Symbol = guard(async (itemId, key) => {
    const NDC = window.NDCueSheet;
    const it = cueItemById(itemId);
    const def = NDC && NDC.SYMBOLS[key];
    if (!it || !def) return;
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    pushCueUndo('방송 기호 변경');
    if (def.field === 'breaking') {
      S.cue = await API.toggleCueBreaking(S.cueDate, currentNews(), itemId);
      toast('속보 ' + ((cueItemById(itemId) || {}).breaking ? '표시했습니다' : '해제했습니다'));
    } else if (def.field === 'mic') {
      S.cue = await API.setCueMic(S.cueDate, currentNews(), itemId, it.mic_on ? 'off' : 'on');
      toast('MIC ' + (it.mic_on ? 'OFF' : 'ON (유지)'));
    } else if (def.field === 'break') {
      S.cue = await API.setCueFlags(S.cueDate, currentNews(), itemId, { break: !it.break });
    } else {
      const next = new Set(it.symbols || []);
      if (next.has(key)) next.delete(key); else next.add(key);
      S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { symbols: Array.from(next) });
    }
    renderCue();
  });
  const clearB4Group = guard(async (group) => {
    const st = S.cueB4Sel; if (!st) return;
    const NDC = window.NDCueSheet;
    const it = cueItemById(st.itemId);
    if (!it || !NDC) return;
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    pushCueUndo('기호 비우기');
    const keep = (it.symbols || []).filter(k => !(NDC.SYMBOLS[k] && NDC.SYMBOLS[k].g === group));
    S.cue = await API.setCueMarks(S.cueDate, currentNews(), st.itemId, { symbols: keep });
    renderCue();
    toast('이 칸의 기호를 비웠습니다.');
  });

  /* ── B4 인쇄지 셀 인라인 편집 저장 ── */
  function parseB4Dur(text) {
    const t = String(text || '').trim().replace(/\s+/g, '');
    if (!t) return 0;
    if (/^\d+$/.test(t)) return Number(t);                       // 숫자만 → 초
    const m = /^(\d{1,3}):(\d{1,2})$/.exec(t);
    if (m) return Number(m[1]) * 60 + Number(m[2]);
    return null;
  }
  const b4SavePatch = guard(async (itemId, patch) => {
    pushCueUndo('행 편집');
    const items = ((S.cue || {}).items || []).map(it => it.id === itemId ? Object.assign({}, it, patch) : it);
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
    renderCue();
  });
  const b4CommitInline = guard(async (el, opts) => {
    opts = opts || {};
    if (el.dataset.b4Busy === '1') return;
    el.dataset.b4Busy = '1';
    try {
      const kind = el.dataset.b4Edit;
      const tr = el.closest('tr.b4-row');
      const text = (el.textContent || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();
      if (kind === 'cue-title') {
        if (text === String((S.cue || {}).title || '').trim()) return;
        S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { title: text.slice(0, 80), items: plainItems() });
        renderCue();
        toast('큐시트 제목을 저장했습니다.');
        return;
      }
      if (el.dataset.b4Staff) {
        const key = el.dataset.b4Staff;
        const val = text === '—' ? '' : text;
        const staff = Object.assign({}, (S.cue || {}).staff || {});
        if ((staff[key] || '') === val) return;
        staff[key] = val.slice(0, 40);
        S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { staff });
        renderCue();
        toast('제작진을 저장했습니다.');
        return;
      }
      if (el.dataset.kpiEdit === 'target') {
        const raw = text === '—' ? '' : text;
        const sec = raw ? parseMMSS(raw) : 0;
        if (raw && !sec) { toast('목표 방송시간은 15:00 처럼 분:초로 적어 주세요.'); renderCue(); return; }
        if (sec === Number((S.cue || {}).target_sec || 0)) return;
        S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { target_sec: sec, items: plainItems() });
        renderCue();
        toast(sec ? '목표 방송시간을 ' + mmss(sec) + ' 로 저장했습니다.' : '목표 방송시간을 지웠습니다.');
        return;
      }
      if (!tr) return;
      const itemId = tr.dataset.item;
      const it = cueItemById(itemId);
      if (!it) return;
      if (kind === 'title') {
        if (!it.custom) return;
        if (text === String(it.title || '').trim()) return;
        if (!text) { toast('제목은 비울 수 없습니다.'); renderCue(); return; }
        await b4SavePatch(itemId, { title: text.slice(0, 120) });
        toast('제목을 수정했습니다.');
      } else if (kind === 'note') {
        if (text === String(it.note || '').trim()) return;
        await b4SavePatch(itemId, { note: text.slice(0, 300) });
        toast('비고를 저장했습니다.');
      } else if (kind === 'author') {
        if (!it.custom) return;
        if (text === String(it.author || '').trim()) return;
        await b4SavePatch(itemId, { author: text.slice(0, 40) });
      } else if (kind === 'slate') {
        const val = text.slice(0, 6);
        if (val === String(it.slate || '')) return;
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { slate: val });
        renderCue();
      } else if (kind === 'dur') {
        const sec = parseB4Dur(text);
        if (sec === null) { toast('소요 시간은 00:45 처럼 분:초로 적어 주세요.'); renderCue(); return; }
        if (sec === Number(it.duration_sec || 0)) { renderCue(); return; }
        await b4SavePatch(itemId, { duration_sec: sec });
        toast('소요 시간을 ' + mmss(sec) + ' 로 바꿨습니다.');
      }
    } finally {
      el.dataset.b4Busy = '';
      if (opts && opts.blur && document.activeElement === el) el.blur();
    }
  });

  /* ── 행 편집 · 기사 상세 모달(두 번 클릭 / ✎) ── */
  function renderB4RowPreview(it) {
    const box = $('#b4rf-preview');
    if (!box) return;
    if (!it.article_id) {
      box.innerHTML = `<p class="hint tiny">비기사 항목입니다 — 제목·형식·소요·비고를 이 창에서 고칩니다.${it.type ? ' (' + esc(it.type) + ')' : ''}</p>`;
      return;
    }
    if (!can('articles.view')) {
      box.innerHTML = '<p class="hint tiny">기사 원고 미리보기는 기사 보기 권한이 있을 때 표시됩니다.</p>';
      return;
    }
    box.innerHTML = '<p class="hint tiny">기사 원고를 불러오는 중…</p>';
    (async () => {
      let art = S.artCache[it.article_id];
      if (!art) { try { art = await API.getArticle(it.article_id); S.artCache[it.article_id] = art; } catch (e) { art = null; } }
      const b2 = $('#b4rf-preview');
      if (!b2 || S.cueB4Row !== it.id) return;
      if (!art) { b2.innerHTML = '<p class="hint tiny">원본 기사를 불러오지 못했습니다.</p>'; return; }
      const body = String(art.body || '');
      b2.innerHTML = `<div class="b4rf-pv-h">기사 원고 미리보기 <span class="hint tiny">${esc(art.type || '')} · ${esc(art.author || '')} · ${esc(mmss(art.duration_sec || 0))}${art.clip_id ? ' · 클립 ' + esc(art.clip_id) : ''}</span></div>
        <div class="b4rf-pv-t">${esc(art.title || '')}</div>
        <div class="b4rf-pv-b"><b>앵커</b> ${esc(art.anchor || '—')}</div>
        <div class="b4rf-pv-b"><b>본문</b> ${esc(body.slice(0, 600) || '—')}${body.length > 600 ? ' …' : ''}</div>`;
    })();
  }
  function renderB4RowModal() {
    const it = cueItemById(S.cueB4Row);
    if (!it) return closeB4RowModal();
    $('#b4-row-title').textContent = `No.${String(it.order).padStart(2, '0')} 행 편집`;
    $('#b4-row-sub').textContent = it.custom
      ? ('비기사 항목' + (it.type ? ' · ' + it.type : ''))
      : ('기사 · ' + (it.author || '') + (it.placeholder ? ' · 기사 선택 대기' : ''));
    const fmtList = ['', '리포트', '단신', '스트레이트', '앵커리드', '전화', '중계', '자막', '대담', '인터뷰', '스팟', '영상'];
    const fmts = fmtList.includes(it.fmt || '') ? fmtList : fmtList.concat([it.fmt]);
    $('#b4-row-body').innerHTML = `<div class="b4rf-grid">
        <label class="field wide"><span>제목${it.custom ? '' : ' — 기사 원고 제목'}</span><input id="b4rf-title" value="${escAttr(it.title || '')}" ${it.custom ? '' : 'disabled'}></label>
        <label class="field"><span>형식(구분)</span><select id="b4rf-fmt">${fmts.map(f => `<option value="${escAttr(f)}" ${f === (it.fmt || '') ? 'selected' : ''}>${f ? esc(f) : '—'}</option>`).join('')}</select></label>
        <label class="field"><span>소요(분:초)</span><input id="b4rf-dur" value="${escAttr(mmss(it.duration_sec || 0))}" inputmode="numeric" placeholder="00:45"></label>
        <label class="field"><span>상태</span><select id="b4rf-status">${ITEM_STATUS.map(s => `<option ${s === it.status ? 'selected' : ''}>${s}</option>`).join('')}</select></label>
        <label class="field"><span>기자</span><input id="b4rf-author" value="${escAttr(it.author || '')}" ${it.custom ? '' : 'disabled'}></label>
        <label class="field"><span>슬레이트(S)</span><input id="b4rf-slate" value="${escAttr(it.slate || '')}" maxlength="6" inputmode="numeric"></label>
        <label class="field wide"><span>비고</span><textarea id="b4rf-note" rows="2" placeholder="비고 · 특이사항">${esc(it.note || '')}</textarea></label>
        <label class="field wide"><span>유튜브 다시보기 링크 (선택 · youtube.com · youtu.be 영상 주소)</span><input id="b4rf-youtube" value="${escAttr(ytSafeUrl(it.youtube_url))}" placeholder="https://www.youtube.com/watch?v=…" autocapitalize="off" spellcheck="false"></label>
      </div>
      <div class="b4rf-flags">
        <button type="button" class="b4rf-flag${it.breaking ? ' on' : ''}" data-b4rf="breaking">🚨 속보</button>
        <button type="button" class="b4rf-flag${it.float ? ' on' : ''}" data-b4rf="float">FLOAT</button>
        <button type="button" class="b4rf-flag${it.break ? ' on' : ''}" data-b4rf="break">BREAK</button>
        <button type="button" class="b4rf-flag${it.skipped ? ' on' : ''}" data-b4rf="skipped">⏭ SKIP(보류)</button>
        <button type="button" class="b4rf-flag${it.prompter ? ' on' : ''}" data-b4rf="prompter">P 프롬프터</button>
        <button type="button" class="b4rf-flag${it.mic_on ? ' on' : ''}" data-b4rf="mic">${it.mic_on ? '🎤 MIC ON' : '🎤 MIC OFF'}</button>
        <span class="spacer"></span>
        <button type="button" class="b4rf-flag" data-b4rf="up">↑ 위로</button>
        <button type="button" class="b4rf-flag" data-b4rf="down">↓ 아래로</button>
      </div>
      <div class="b4rf-preview" id="b4rf-preview"></div>`;
    renderB4RowPreview(it);
    $('#b4-row-detail').classList.toggle('hidden', !(it.article_id || it.placeholder));
    $('#b4-row-hint').textContent = it.article_id ? '기사 제목·원고는 기사 상세에서 고칩니다.' : '비기사 항목 — 제목·소요·비고를 자유롭게 고칩니다.';
  }
  function openB4RowModal(itemId) {
    const it = cueItemById(itemId);
    if (!it) return;
    if (!isDesk()) return toast('행 편집은 데스크만 할 수 있습니다.');
    if (!cueWritableNow()) return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
    S.cueB4Row = itemId;
    renderB4RowModal();
    $('#b4-row-modal').classList.remove('hidden');
  }
  function closeB4RowModal() {
    S.cueB4Row = null;
    const m = $('#b4-row-modal');
    if (m) m.classList.add('hidden');
  }
  const saveB4RowModal = guard(async () => {
    const it = cueItemById(S.cueB4Row);
    if (!it) return closeB4RowModal();
    const body = $('#b4-row-body');
    const sec = parseB4Dur($('#b4rf-dur').value);
    if (sec === null) return toast('소요 시간은 00:45 처럼 분:초로 적어 주세요.');
    const flagOn = (k) => { const b = body.querySelector(`.b4rf-flag[data-b4rf="${k}"]`); return !!(b && b.classList.contains('on')); };
    const patch = {
      note: ($('#b4rf-note').value || '').trim().slice(0, 300),
      fmt: $('#b4rf-fmt').value,
      duration_sec: sec,
      status: $('#b4rf-status').value,
      slate: ($('#b4rf-slate').value || '').trim().slice(0, 6),
      breaking: flagOn('breaking'), float: flagOn('float'), break: flagOn('break'), prompter: flagOn('prompter'),
      skipped: flagOn('skipped'),
      youtube_url: ($('#b4rf-youtube').value || '').trim(),
    };
    patch.row_kind = patch.float ? 'float' : (patch.break ? 'break' : '');
    if (it.custom) {
      const t = ($('#b4rf-title').value || '').trim();
      if (!t) return toast('제목을 입력하세요.');
      patch.title = t.slice(0, 120);
      patch.author = ($('#b4rf-author').value || '').trim().slice(0, 40);
    }
    const micBtn = body.querySelector('.b4rf-flag[data-b4rf="mic"]');
    if (micBtn && micBtn.dataset.touched === '1') {
      const mv = micBtn.classList.contains('on') ? 'on' : 'off';
      patch.mic = mv; patch.mic_override = mv;
    }
    const items = ((S.cue || {}).items || []).map(x => x.id === it.id ? Object.assign({}, x, patch) : x);
    pushCueUndo('행 저장');
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
    closeB4RowModal();
    renderCue();
    toast('행을 저장했습니다 · ' + (patch.title || it.title || ''));
  });
  const deleteB4Row = guard(async () => {
    const it = cueItemById(S.cueB4Row);
    if (!it) return closeB4RowModal();
    const ok = await confirmBox(`No.${String(it.order).padStart(2, '0')} 행을 큐시트에서 뺄까요?\n${it.title || ''}`, '빼기');
    if (!ok) return;
    closeB4RowModal();
    await cueRemoveItem(it.id);
  });

  function bindB4Editor() {
    const tog = $('#cue-mode-toggle');
    if (tog) tog.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-cue-mode]');
      if (!b || b.dataset.cueMode === S.cueMode) return;
      applyCueMode(b.dataset.cueMode, true);
      toast(b.dataset.cueMode === 'b4' ? 'B4 인쇄지 편집 모드 — 실제 인쇄지 그대로 편집합니다.' : '기본 편집 모드');
    });
    const pt = $('#b4-pool-toggle');
    if (pt) pt.addEventListener('click', () => applyPoolCollapsed(true));
    // 프롬프터로 바로 전환 — 편집 중인 셀이 있으면 먼저 저장(blur)한 뒤 같은 창에서 이동
    document.addEventListener('click', (e) => {
      const go = e.target.closest('#cue-go-prompter, #nav-prompter');
      if (!go) return;
      const ae = document.activeElement;
      if (ae && ae.closest && ae.closest('#b4-pages [contenteditable="true"]')) {
        e.preventDefault();
        ae.blur();
        const href = go.getAttribute('href') || prompterUrl();
        setTimeout(() => { location.href = href; }, 350);
      }
    });

    const pages = $('#b4-pages');
    if (pages) {
      pages.addEventListener('click', guard(async (e) => {
        if (e.target.closest('select, input, .b4-handle')) return;
        const editBtn = e.target.closest('button.b4-edit-btn');
        if (editBtn) {
          const trE = editBtn.closest('tr.b4-row');
          if (trE) openB4RowModal(trE.dataset.item);
          return;
        }
        const stChip = e.target.closest('[data-b4-act="status-cycle"]');
        if (stChip) {
          const trS = stChip.closest('tr.b4-row');
          if (trS) {
            const it0 = cueItemById(trS.dataset.item);
            if (it0) {
              if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
              const i0 = ITEM_STATUS.indexOf(it0.status || '대기');
              const next = ITEM_STATUS[(i0 + 1) % ITEM_STATUS.length];
              S.cue = await API.setCueItemStatus(S.cueDate, currentNews(), it0.id, next);
              renderCue();
              toast('진행 상태 — ' + next);
            }
          }
          return;
        }
        const blank = e.target.closest('[data-b4-blank]');
        if (blank) {
          if (!cueWritableNow()) return;
          openArticlePicker(null, 'append');
          return;
        }
        const syms = e.target.closest('.syms');
        if (syms) {
          const tr0 = syms.closest('tr.b4-row');
          if (tr0) openB4Panel(tr0.dataset.item, syms.dataset.group || 'cg');
          return;
        }
        const tr = e.target.closest('tr.b4-row');
        if (!tr) return;
        const itemId = tr.dataset.item;
        const it = cueItemById(itemId);
        if (!it) return;
        if (e.target.closest('[data-b4-act="prompter"]')) {
          if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
          S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { prompter: !it.prompter });
          renderCue();
          return;
        }
        if (e.target.closest('button')) return;
        // v2.2.2 — 단일 클릭은 행 선택(하이라이트)만. 수정 창은 더블클릭, 속성 패널은 우클릭 메뉴·아이콘 배지.
        // (인라인 contenteditable 셀도 클릭만으로는 속성 패널을 열지 않고 글자 편집만 한다)
        selectB4RowOnly(itemId);
      }));
      pages.addEventListener('dblclick', (e) => {
        if (e.target.closest('button, select, input, [contenteditable="true"], .b4-handle, .syms, [data-b4-act], [data-b4-blank]')) return;
        const tr = e.target.closest('tr.b4-row');
        if (!tr) return;
        const itemId = tr.dataset.item;
        const it = cueItemById(itemId);
        if (!it) return;
        // v2.2.2 — 더블클릭 = 행 수정 창. 빈 칸(기사 선택 대기) 행은 기사 선택 창.
        if (it.placeholder) {
          if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
          openArticlePicker(itemId, 'replace');
          return;
        }
        openB4RowModal(itemId);
      });
      pages.addEventListener('focusin', (e) => {
        const el = e.target.closest('[contenteditable="true"]');
        if (!el) return;
        try { el.dataset.orig = el.textContent || ''; } catch (err) {}
        const tr = el.closest('tr.b4-row');
        // v2.2.2 — 인라인 편집 포커스만으로는 속성 패널을 열지 않는다(행 선택만)
        if (tr && tr.dataset.item !== S.selItemId) selectB4RowOnly(tr.dataset.item);
      });
      pages.addEventListener('keydown', (e) => {
        const el = e.target.closest('[contenteditable="true"]');
        if (!el) return;
        if (e.key === 'Enter') { e.preventDefault(); el.blur(); }
        else if (e.key === 'Escape') {
          e.preventDefault();
          try { el.textContent = el.dataset.orig || ''; } catch (err) {}
          el.blur();
        }
      });
      pages.addEventListener('focusout', (e) => {
        const el = e.target.closest('[contenteditable="true"]');
        if (!el) return;
        b4CommitInline(el);
      });
    }

    /* 우측 '선택 항목 편집' 패널 — 아나운서·상태·형식·방송 아이콘을 한 번에 클릭 */
    const side = $('#b4-side');
    if (side) side.addEventListener('click', guard(async (e) => {
      const tg = e.target.closest('button');
      if (!tg) return;
      if (tg.id === 'b4-side-toggle') { applySideCollapsed(true); return; }
      const st = S.cueB4Sel;
      if (tg.dataset.b4sAnchor) { if (st) await setB4Anchor(st.itemId, tg.dataset.b4sAnchor); return; }
      if (tg.dataset.b4sSym) { if (st) await toggleB4Symbol(st.itemId, tg.dataset.b4sSym); return; }
      if (tg.dataset.b4sStatus) { if (st) await setB4Status(st.itemId, tg.dataset.b4sStatus); return; }
      if (tg.dataset.b4sToggle === 'breaking') { if (st) await toggleB4Symbol(st.itemId, 'breaking'); return; }
      if (tg.hasAttribute('data-b4s-fmt')) { if (st) await setB4Format(st.itemId, tg.dataset.b4sFmt); return; }
      const act = tg.dataset.b4s;
      if (!act) return;
      if (act === 'vcr') { if (st) await toggleB4Vcr(st.itemId); return; }
      if (act === 'yt-edit') { if (st) openYtLinkModal('item', st.itemId); return; }
      if (act === 'clear-group') { await clearB4Group(tg.dataset.group); return; }
      if (act === 'clear') { closeB4Panel(); return; }
      if (act === 'rowedit') { if (st) openB4RowModal(st.itemId); return; }
      if (act === 'pick') { if (st && cueWritableNow()) openArticlePicker(st.itemId, 'replace'); return; }
      if (act === 'evcr-pick') { if (st) openEvcrPicker(st.itemId); return; }
      if (act === 'evcr-clear') { if (st) await assignEvcrClip(st.itemId, null); return; }
    }));
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        const m = $('#b4-row-modal');
        if (m && !m.classList.contains('hidden')) { closeB4RowModal(); return; }
        if (S.cueB4Sel) { e.preventDefault(); closeB4Panel(); }
      }
    });

    const modal = $('#b4-row-modal');
    if (modal) {
      $('#b4-row-close').addEventListener('click', closeB4RowModal);
      $('#b4-row-close2').addEventListener('click', closeB4RowModal);
      $('#b4-row-save').addEventListener('click', saveB4RowModal);
      $('#b4-row-del').addEventListener('click', deleteB4Row);
      modal.addEventListener('click', (e) => { if (e.target === modal) closeB4RowModal(); });
      const body = $('#b4-row-body');
      if (body) body.addEventListener('click', guard(async (e) => {
        const b = e.target.closest('[data-b4rf]');
        if (!b) return;
        const act = b.dataset.b4rf;
        if (act === 'up' || act === 'down') {
          const id = S.cueB4Row; if (!id) return;
          S.cue = await API.moveCueItem(S.cueDate, currentNews(), id, act);
          renderCue();
          renderB4RowModal();
          return;
        }
        if (act === 'mic') {
          b.dataset.touched = '1';
          b.classList.toggle('on');
          b.textContent = b.classList.contains('on') ? '🎤 MIC ON' : '🎤 MIC OFF';
          return;
        }
        b.classList.toggle('on');
      }));
      const detail = $('#b4-row-detail');
      if (detail) detail.addEventListener('click', guard(async () => {
        const it = cueItemById(S.cueB4Row);
        if (!it) return closeB4RowModal();
        closeB4RowModal();
        if (it.article_id) openArticlePicker(it.id, 'replace', it.article_id);
        else if (it.placeholder) openArticlePicker(it.id, 'replace');
      }));
    }
    let rzTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(rzTimer);
      rzTimer = setTimeout(fitB4Sheet, 120);
    });
  }

  /* ───────────── v2.2 — 큐시트 기사 넘기기 3종: 원클릭 →/더블클릭 · 파란 삽입선 드래그 · 다중 체크 일괄 ───────────── */
  function renderPickBatchBar() {
    const bar = $('#pick-batch-bar');
    if (!bar) return;
    const sel = S.pickSel || (S.pickSel = new Set());
    const used = new Set(((S.cue || {}).items || []).map(i => i.article_id).filter(Boolean));
    sel.forEach(id => { if (used.has(id)) sel.delete(id); });
    const n = (S.pickList || []).filter(a => sel.has(a.id) && !used.has(a.id)).length;
    bar.classList.toggle('hidden', n === 0);
    const cnt = $('#pick-batch-count'); if (cnt) cnt.textContent = '선택 ' + n + '건';
    const go = $('#pick-batch-go');
    if (go) { go.textContent = '선택 ' + n + '건 큐시트에 넣기'; go.disabled = !n || !cueWritableNow(); }
  }
  const insertArticleBelowSelected = guard(async (articleId) => {
    if (!cueWritableNow()) return toast('기사 편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    const items = (S.cue || {}).items || [];
    const selIdx = items.findIndex(x => x.id === S.selItemId);
    const pos = selIdx >= 0 ? selIdx + 1 : items.length;
    await dropArticleAt(articleId, pos);
  });
  const insertSelectedBatch = guard(async () => {
    if (!cueWritableNow()) return toast('기사 편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    const items = (S.cue || {}).items || [];
    const used = new Set(items.map(x => x.article_id).filter(Boolean));
    const ids = (S.pickList || []).map(a => a.id).filter(id => S.pickSel && S.pickSel.has(id) && !used.has(id));
    if (!ids.length) return toast('큐시트에 넣을 기사를 먼저 체크하세요.');
    const selIdx = items.findIndex(x => x.id === S.selItemId);
    const pos = selIdx >= 0 ? selIdx + 1 : items.length;
    const prevIds = new Set(items.map(x => x.id));
    pushCueUndo(ids.length + '건 일괄 편성');
    let cue = null;
    if (API.addCueItems) {
      cue = await API.addCueItems(S.cueDate, currentNews(), ids, pos);
    } else {
      for (let i = 0; i < ids.length; i++) cue = await API.addCueItem(S.cueDate, currentNews(), ids[i], pos + i);
    }
    S.cue = cue;
    const added = (((cue && cue.items) || []).filter(it => !prevIds.has(it.id)));
    if (added.length) S.selItemId = added[0].id;
    ids.forEach(id => S.pickSel.delete(id));
    renderCue();
    await loadPicker();
    toast(ids.length + '건을 큐시트에 일괄 편성했습니다 · ' + (pos === 0 ? '맨 위' : (pos + 1) + '번째 줄 아래') + ' — Ctrl+Z로 되돌리기');
  });

  async function loadPicker() {
    if (!isDesk()) return;
    const params = { q: S.pickQ };
    if (S.pickStatus) params.status = S.pickStatus;
    let list = [];
    try { list = await API.listArticles(params); } catch (e) { list = []; }
    const used = new Set(((S.cue || {}).items || []).map(i => i.article_id).filter(Boolean));
    const writable = cueWritableNow();
    // 편성 가능한(아직 안 쓴) 기사를 먼저 보여 주고, 이미 편성된 기사는 '편성됨'으로 아래에 둔다.
    S.pickList = (list || []).slice().sort((a, b) => Number(used.has(a.id)) - Number(used.has(b.id)));
    S.pickUsed = used;
    const sel = S.pickSel || (S.pickSel = new Set());
    const availIds = new Set(S.pickList.filter(a => !used.has(a.id)).map(a => a.id));
    Array.from(sel).forEach(id => { if (!availIds.has(id)) sel.delete(id); });
    const box = $('#pick-list');
    const cnt = $('#pick-count');
    if (cnt) cnt.textContent = `${S.pickList.filter(a => !used.has(a.id)).length}건 가능 · 전체 ${S.pickList.length}건`;
    if (!S.pickList.length) {
      box.innerHTML = `<p class="empty">담을 기사가 없습니다.<br><span class="hint tiny">기사 탭에서 송고하면 여기에 나타납니다.</span></p>`;
      renderPickBatchBar();
      return;
    }
    // 기사 풀: 체크박스=골라서 일괄 편성, → 버튼/더블클릭=선택한 줄 바로 아래에 넣기, 끌어다 놓기=파란 삽입선 자리, ＋=맨 끝.
    box.innerHTML = S.pickList.map(a => {
      const isUsed = used.has(a.id);
      const checked = sel.has(a.id) && !isUsed;
      return `
      <div class="pickitem${isUsed ? ' used' : ''}${checked ? ' selected' : ''}" data-id="${esc(a.id)}" role="button" tabindex="0" draggable="${(!isUsed && writable) ? 'true' : 'false'}" title="${isUsed ? '이미 큐시트에 편성된 기사' : '더블클릭: 선택한 줄 바로 아래에 넣기 · 끌어다 놓기 · 한 번 누르면 미리보기'}">
        <label class="pk-checkwrap" title="골라서 한꺼번에 편성"><input type="checkbox" class="pk-check" data-pick-check="${esc(a.id)}" aria-label="선택" ${isUsed ? 'disabled' : ''} ${checked ? 'checked' : ''}></label>
        <span class="badge ${esc(a.badge)}">${esc(a.badge)}</span>
        <div class="t">
          <b>${esc(a.title)}</b>
          <span>${esc(a.type || '')} · ${esc(a.author)} · ${esc(a.air_date || '')} · ${esc(a.status_label)}</span>
          <em class="pk-ex">${esc(a.excerpt || a.anchor_excerpt || '본문 없음')}</em>
        </div>
        <div class="pk-side">
          <span class="pk-dur">${esc(a.duration_text || mmss(a.duration_sec || 0))}</span>
          ${isUsed ? '<span class="pk-used">편성됨</span>' : `<span class="pk-grip" title="끌어다 큐시트에 놓기">⋮⋮</span>${(writable && TOUCH_UI) ? `<span class="pk-btns"><button type="button" class="pk-add" data-add="${esc(a.id)}" title="큐시트 맨 끝에 넣기" aria-label="맨 끝에 넣기">＋</button></span>` : ''}`}
        </div>
      </div>`;
    }).join('');
    $$('.pickitem', box).forEach(el => {
      const openDetail = () => {
        if (!can('cue.edit')) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
        openArticlePicker(null, 'append', el.dataset.id);
      };
      let clickTimer = null;
      el.addEventListener('click', guard((e) => {
        if (e.target.closest('.pk-add')) return;
        if (e.target.closest('.pk-checkwrap') || e.target.closest('.pk-check')) return;
        // v2.2.1 — 단일 클릭은 선택·미리보기만(오른쪽 미리보기 패널). 더블클릭으로 바로 넣을 때는 잠깐 기다린다
        clearTimeout(clickTimer);
        clickTimer = setTimeout(() => { clickTimer = null; selectPickPreview(el.dataset.id); }, 200);
      }));
      el.addEventListener('dblclick', guard(async (e) => {
        if (e.target.closest('.pk-checkwrap') || e.target.closest('.pk-check')) return;
        if (e.target.closest('.pk-add')) return;
        clearTimeout(clickTimer); clickTimer = null;
        if (el.classList.contains('used')) return toast('이미 큐시트에 편성된 기사입니다.');
        await insertArticleBelowSelected(el.dataset.id);
      }));
      el.addEventListener('keydown', (e) => {
        if (e.target.closest('.pk-add') || e.target.closest('.pk-check')) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openDetail(); }
      });
      const chk = el.querySelector('.pk-check');
      if (chk) {
        chk.addEventListener('click', (e) => e.stopPropagation());
        chk.addEventListener('dblclick', (e) => e.stopPropagation());
        chk.addEventListener('change', () => {
          if (chk.checked) S.pickSel.add(el.dataset.id); else S.pickSel.delete(el.dataset.id);
          el.classList.toggle('selected', chk.checked);
          renderPickBatchBar();
        });
      }
    });
    renderPickBatchBar();
  }

  /* ───────────── v2.0.2 아이콘 선택 팝업 ───────────── */
  function nextAnchorRead(cur) {
    const vcr = cur === 'vcr' || String(cur).endsWith('_vcr');
    if (cur === 'male' || cur === 'male_vcr') return vcr ? 'female_vcr' : 'female';
    if (cur === 'female' || cur === 'female_vcr') return vcr ? 'both_vcr' : 'both';
    return vcr ? 'male_vcr' : 'male';
  }
  function cueItemById(id) { return ((S.cue || {}).items || []).find(x => x.id === id) || null; }

  function renderIconPreview() {
    const box = $('#ip-preview');
    if (!box) return;
    const keys = Array.from(S.iconDraft || []).filter(k => k !== 'float');
    const inner = badgesHtml(keys);
    box.innerHTML = inner || '<span class="ip-empty">선택된 배지 없음</span>';
  }
  function openIconPicker(itemId, ctx) {
    const item = cueItemById(itemId);
    if (!item) return;
    if (!isDesk()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
    if (S.cue.locked || S.cue.status === 'confirmed') return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
    ctx = ctx && PICKER_CTX[ctx] ? ctx : 'all';
    S.selItemId = itemId;
    S.iconItemId = itemId;
    S.iconCtx = ctx;
    S.iconPrevCtx = null;
    S.iconDraft = new Set((item.icons || []).filter(k => k !== 'float'));
    S.iconDraftFloat = !!item.float;
    S.iconDraftMic = item.mic_on ? 'on' : 'off';
    renderIconPicker(item);
    $('#icon-picker').classList.remove('hidden');
  }
  function renderAnchorCards(item) {
    const box = $('#ip-anchor');
    if (!box) return;
    const cur = (item && item.read) || '';
    const base = cur ? cur.replace(/_vcr$/, '') : '';
    S.anchorVcr = /_vcr$/.test(cur);
    $$('.anchor-card', box).forEach(c => c.classList.toggle('on', c.dataset.read === base));
    const vcrBtn = $('#ip-anchor-vcr');
    if (vcrBtn) {
      vcrBtn.classList.toggle('on', S.anchorVcr);
      vcrBtn.setAttribute('aria-pressed', S.anchorVcr ? 'true' : 'false');
    }
  }
  function renderMicDraft(item) {
    $$('#ip-mic .ip-mic-btn').forEach(b => b.classList.toggle('on', b.dataset.mic === S.iconDraftMic));
    const note = $('#ip-mic-note');
    if (note) {
      const on = item && item.mic_on;
      note.textContent = '현재 ' + (on ? 'MIC ON' : 'MIC OFF') + (item && item.mic_manual ? ' (수동 지정)' : ' (형식 연동 자동)');
    }
  }
  function renderIconPicker(item) {
    const ctx = S.iconCtx || 'all';
    const def = PICKER_CTX[ctx] || PICKER_CTX.all;
    const modal = $('#icon-picker');
    if (modal) modal.dataset.ctx = ctx;
    $('#ip-title').textContent = def.title;
    $('#ip-sub').textContent = `No.${item.order} · ${item.title}`;
    const anchorBox = $('#ip-anchor'); if (anchorBox) anchorBox.classList.toggle('hidden', ctx !== 'anchor');
    const micBox = $('#ip-mic'); if (micBox) micBox.classList.toggle('hidden', ctx !== 'audio');
    const applyBtn = $('#ip-apply'); if (applyBtn) applyBtn.classList.toggle('hidden', ctx === 'anchor');
    const resetBtn = $('#ip-reset'); if (resetBtn) resetBtn.classList.toggle('hidden', ctx === 'anchor');
    const allLink = $('#ip-all');
    if (allLink) {
      if (ctx === 'all') {
        const back = S.iconPrevCtx && S.iconPrevCtx !== 'all';
        allLink.textContent = back ? '← 이 항목만 보기' : '';
        allLink.classList.toggle('hidden', !back);
      } else {
        allLink.textContent = '전체 아이콘 보기 (30종)';
        allLink.classList.remove('hidden');
      }
    }
    const hint = $('#ip-hint');
    if (hint) {
      hint.textContent = ctx === 'anchor' ? '앵커를 누르면 바로 반영됩니다.'
        : ctx === 'audio' ? 'MIC 상태와 오디오 배지를 고른 뒤 [적용].'
        : ctx === 'all' ? '전체 5그룹 30종' : '이 항목에 해당하는 배지만 보입니다.';
    }
    if (ctx === 'anchor') renderAnchorCards(item);
    if (ctx === 'audio') { S.iconDraftMic = item.mic_on ? 'on' : 'off'; renderMicDraft(item); }
    renderPalette();
    renderIconPreview();
  }
  function closeIconPicker() {
    S.iconItemId = null; S.iconCtx = 'all'; S.iconPrevCtx = null; S.iconDraftMic = null;
    S.iconDraft = new Set();
    S.iconDraftFloat = false;
    const m = $('#icon-picker'); if (m) m.classList.add('hidden');
    renderPaletteActive();
  }
  const applyIconDraft = guard(async () => {
    const item = cueItemById(S.iconItemId);
    if (!item) return closeIconPicker();
    const next = Array.from(S.iconDraft || []).filter(k => k !== 'float');
    S.cue = await API.setCueIcons(S.cueDate, currentNews(), item.id, next);
    const cur = cueItemById(item.id) || item;
    if (!!S.iconDraftFloat !== !!cur.float) {
      S.cue = await API.setCueFlags(S.cueDate, currentNews(), item.id, { float: !!S.iconDraftFloat });
    }
    const nowMic = ((cueItemById(item.id) || cur).mic_on) ? 'on' : 'off';
    if (S.iconDraftMic && S.iconDraftMic !== nowMic) {
      S.cue = await API.setCueMic(S.cueDate, currentNews(), item.id, S.iconDraftMic);
    }
    closeIconPicker();
    renderCue();
    await loadPicker();
    toast('아이콘을 적용했습니다.');
  });
  /* 앵커 팝업의 3장 카드 — 누르면 즉시 반영(원클릭) */
  const applyAnchorRead = guard(async (itemId, base, vcr) => {
    const item = cueItemById(itemId);
    if (!item) return closeIconPicker();
    const next = base === 'none' ? 'vcr' : (vcr ? base + '_vcr' : base);
    S.cue = await API.setCueRead(S.cueDate, currentNews(), itemId, next);
    closeIconPicker();
    renderCue();
    const m = VIDEO_META[next] || {};
    toast('앵커 — ' + (m.label || next) + (m.short ? ' (' + m.short + ')' : ''));
  });

  /* ───────────── v2.0.2 기사 선택 팝업(빈 줄·행 클릭) — 목록 → 상세 미리보기 → 편성 ───────────── */
  function openArticlePicker(itemId, mode, detailId) {
    if (!isDesk()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
    if (S.cue.locked || S.cue.status === 'confirmed') return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
    S.apMode = itemId ? 'replace' : 'append';
    S.apItemId = itemId || null;
    S.apDetail = null;
    S.apQ = ''; S.apStatus = ''; S.apType = '';
    const q = $('#ap-q'); if (q) q.value = '';
    const st = $('#ap-status'); if (st) st.value = '';
    const ty = $('#ap-type'); if (ty) ty.value = '';
    const item = itemId ? cueItemById(itemId) : null;
    $('#ap-title').textContent = item ? '기사 선택 — 이 행 바꾸기' : '기사 선택 — 빈 줄에 담기';
    $('#ap-sub').textContent = item ? `No.${item.order} · ${item.title}${item.placeholder ? ' (기사 선택 대기)' : ''}` : '빈 줄';
    $('#ap-icon').classList.toggle('hidden', !item);
    showApView('list');
    $('#article-picker').classList.remove('hidden');
    loadApList().then(() => { if (detailId) openApDetail(detailId); });
    setTimeout(() => { if (!detailId && q) q.focus(); }, 40);
  }
  function showApView(view) {
    const card = document.querySelector('#article-picker .picker-card');
    const detail = $('#ap-detail');
    if (card) card.classList.toggle('detail-open', view === 'detail');
    if (detail) detail.classList.toggle('hidden', view !== 'detail');
  }
  function closeArticlePicker() {
    S.apMode = null; S.apItemId = null; S.apDetail = null;
    showApView('list');
    const m = $('#article-picker'); if (m) m.classList.add('hidden');
  }
  const loadApList = guard(async () => {
    const params = { q: S.apQ };
    if (S.apStatus) params.status = S.apStatus;
    if (S.apType) params.type = S.apType;
    let list = [];
    try { list = await API.listArticles(params); } catch (e) { list = []; }
    S.apList = list || [];
    S.apUsed = new Set((((S.cue || {}).items) || []).filter(x => x.id !== S.apItemId).map(x => x.article_id).filter(Boolean));
    renderApList();
  });
  function renderApList() {
    const box = $('#ap-list');
    if (!box) return;
    const list = S.apList || [];
    $('#ap-foot-hint').textContent = `${list.length}건 · 기사를 누르면 상세 미리보기가 먼저 열립니다. 미리보기에서 [이 기사로 편성]을 눌러야 편성됩니다.`;
    if (!list.length) {
      box.innerHTML = `<p class="ap-empty">조건에 맞는 기사가 없습니다.<br><span class="hint tiny">검색어·형식·상태 필터를 바꾸거나 [+ 새 기사]로 추가하세요.</span></p>`;
      return;
    }
    box.innerHTML = list.map(a => {
      const used = S.apUsed.has(a.id);
      const st = a.status || 'draft';
      return `<button type="button" class="ap-item${used ? ' used' : ''}" data-aid="${esc(a.id)}" ${used ? 'title="이미 다른 행에 편성된 기사 — 상세 보기만 가능"' : 'title="상세 미리보기 열기"'}>
        <span class="badge ${esc(a.badge || '–')}">${esc(a.badge || '–')}</span>
        <span class="ap-t">
          <b>${esc(a.title)}</b>
          <small>${esc(a.type || '')} · ${esc(a.author || '')} · ${esc(a.air_date || '')} · <span class="ap-st st-${esc(st)}">${esc(a.status_label || STATUS_LABEL[st] || st)}</span>${(a.is_demo && !a.is_sample) ? ' · 테스트' : ''}</small>
          <em class="ap-ex">${esc(a.excerpt || a.anchor_excerpt || '본문 없음')}</em>
        </span>
        <span class="ap-dur">${esc(a.duration_text || mmss(a.duration_sec || 0))}</span>
        ${used ? '<span class="ap-used">편성됨</span>' : ''}
      </button>`;
    }).join('');
    $$('.ap-item', box).forEach(btn => btn.addEventListener('click', guard(async () => {
      await openApDetail(btn.dataset.aid);
    })));
  }
  /* 상세 미리보기 — 제목·앵커 전체·본문 전체·자막·클립 ID·기자·예상 시간·승인 상태 + 편성/수정/취소 */
  async function openApDetail(articleId) {
    let art = null;
    if (API.getArticle) { try { art = await API.getArticle(articleId); } catch (e) { art = null; } }
    if (!art) art = (S.apList || []).find(x => x.id === articleId) || null;
    if (!art) return toast('기사를 불러오지 못했습니다.');
    S.apDetail = art;
    const used = S.apUsed.has(art.id);
    const st = art.status || 'draft';
    const subs = Array.isArray(art.subtitles) ? art.subtitles : [];
    const keys = Array.isArray(art.keywords) ? art.keywords : [];
    const anchor = String(art.anchor || '');
    const body = String(art.body || '');
    const clip = art.clip_id || '';
    const atts = Array.isArray(art.attachments) ? art.attachments : [];
    await loadCgForArticle(art.id);
    const cgBadge = cgBadgeHtml(S.cgByArticle[art.id]);
    const box = $('#ap-detail');
    box.innerHTML = `
      <div class="apd-scroll">
        <div class="apd-top">
          <span class="badge ${esc(ART_BADGE(art.type))}">${esc(art.type || '기사')}</span>
          <span class="chip ${esc(st)}">${esc(art.status_label || STATUS_LABEL[st] || st)}</span>
          ${art.breaking ? '<span class="chip breaking">속보</span>' : ''}
          ${art.embargo_at ? `<span class="chip embargo">엠바고 ${esc(embargoText(art.embargo_at))}</span>` : ''}
          ${cgBadge}
          ${used ? '<span class="ap-used">이미 다른 행에 편성됨</span>' : ''}
        </div>
        <div class="apd-title">${esc(art.title)}</div>
        <div class="apd-meta">
          <span>기자 <b>${esc(art.author || '')}</b></span>
          <span>방송일 <b>${esc(art.air_date || '')}</b></span>
          <span>소요 <b>${esc(art.duration_text || mmss(art.duration_sec || 0))}</b></span>
          ${clip ? `<span>클립 <b class="mono">${esc(clip)}</b></span>` : '<span>클립 <b>없음</b></span>'}
        </div>
        <div class="apd-sec">
          <div class="apd-h">앵커 멘트</div>
          <div class="pv-body pv-script${anchor.trim() ? '' : ' empty'}" id="ap-detail-anchor">${anchor.trim() ? esc(anchor) : '앵커 멘트가 없습니다.'}</div>
        </div>
        <div class="apd-sec">
          <div class="apd-h">리포트 본문 <span class="pv-sec-n">${body.replace(/\s/g, '').length.toLocaleString()}자</span></div>
          <div class="pv-body pv-script${body.trim() ? '' : ' empty'}" id="ap-detail-body">${body.trim() ? esc(body) : '본문이 없습니다.'}</div>
        </div>
        <div class="apd-sec">
          <div class="apd-h">자막 · 수퍼 <span class="pv-sec-n">${subs.length}</span></div>
          ${pvSubtitlesHtml(subs)}
        </div>
        <div class="apd-sec" id="ap-detail-atts">
          <div class="apd-h">첨부 사진 <span class="pv-sec-n">${atts.length}</span></div>
          ${pvAttachmentsHtml(atts, '첨부된 사진이 없습니다.')}
        </div>
        ${keys.length ? `<div class="pv-kw"><span class="muted">키워드</span>${keys.map(k => `<span class="hook-pill">#${esc(k)}</span>`).join('')}</div>` : ''}
      </div>
      <div class="apd-actions">
        ${ytSafeUrl(art.youtube_url) ? `<a class="btn yt-watch" ${ytWatchAttrs(ytSafeUrl(art.youtube_url))} title="유튜브 방송 영상 보기 — 새 탭"><span class="yt-play" aria-hidden="true">▶</span>방송 영상 보기</a>` : ''}
        <button type="button" class="btn primary" id="ap-detail-choose" ${used ? 'disabled title="이미 다른 행에 편성된 기사입니다"' : ''}><svg class="ic"><use href="#i-plus"/></svg>이 기사로 편성</button>
        <button type="button" class="btn" id="ap-detail-edit">기사 수정</button>
        <button type="button" class="btn ghost" id="ap-detail-cancel">취소</button>
      </div>`;
    showApView('detail');
    if (box.querySelector('.apd-scroll')) box.querySelector('.apd-scroll').scrollTop = 0;
    $('#ap-detail-choose').addEventListener('click', guard(async () => {
      if (used) return toast('이미 다른 행에 편성된 기사입니다.');
      await chooseArticle(art.id);
    }));
    $('#ap-detail-edit').addEventListener('click', guard(async () => {
      closeArticlePicker();
      openEditor(art.id);
    }));
    $('#ap-detail-cancel').addEventListener('click', () => {
      S.apDetail = null;
      showApView('list');
      const q = $('#ap-q'); if (q) q.focus();
    });
  }
  const chooseArticle = guard(async (articleId) => {
    if (!isDesk()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
    pushCueUndo((S.apMode === 'append' || !S.apItemId) ? '기사 추가' : '기사 교체');
    if (S.apMode === 'append' || !S.apItemId) {
      S.cue = await API.addCueItem(S.cueDate, currentNews(), articleId);
      const added = ((S.cue || {}).items || [])[((S.cue || {}).items || []).length - 1];
      if (added) S.selItemId = added.id;
    } else {
      const keepId = S.apItemId;
      S.cue = await API.setCueArticle(S.cueDate, currentNews(), keepId, articleId);
      S.selItemId = keepId;
      delete S.artCache[articleId]; delete S.revCache[articleId];
    }
    const picked = (S.cue && S.cue.items || []).find(x => x.id === S.selItemId) || null;
    closeArticlePicker();
    renderCue();
    await loadPicker();
    toast(picked ? `기사를 연결했습니다 · ${picked.title} · 소요 ${mmss(picked.duration_sec)} · 누적 ${mmss((picked.start_offset || 0) + (picked.duration_sec || 0))}` : '기사를 연결했습니다.');
  });

  function bindArticleAndIconPickers() {
    const ap = $('#article-picker');
    if (!ap) return;
    $('#ap-close').addEventListener('click', closeArticlePicker);
    $('#ap-close2').addEventListener('click', closeArticlePicker);
    ap.addEventListener('click', (e) => { if (e.target === ap) closeArticlePicker(); });
    $('#ap-q').addEventListener('input', debounce((e) => { S.apQ = e.target.value.trim(); loadApList(); }, 220));
    $('#ap-status').addEventListener('change', (e) => { S.apStatus = e.target.value; loadApList(); });
    $('#ap-type').addEventListener('change', (e) => { S.apType = e.target.value; loadApList(); });
    $('#ap-custom').addEventListener('click', () => {
      closeArticlePicker();
      $('#cs-custom-type').value = '전타이틀';
      $('#cs-custom-title').value = '';
      $('#cs-custom-dur').value = '';
      $('#custom-sheet').classList.remove('hidden');
      setTimeout(() => $('#cs-custom-title').focus(), 40);
    });
    $('#ap-icon').addEventListener('click', () => {
      const id = S.apItemId;
      if (!id) return;
      closeArticlePicker();
      openIconPicker(id, 'all');
    });

    const ip = $('#icon-picker');
    if (!ip) return;
    $('#ip-close').addEventListener('click', closeIconPicker);
    $('#ip-close2').addEventListener('click', closeIconPicker);
    ip.addEventListener('click', (e) => { if (e.target === ip) closeIconPicker(); });
    $('#ip-reset').addEventListener('click', () => {
      S.iconDraft = new Set(); S.iconDraftFloat = false;
      renderPaletteActive(); renderIconPreview();
    });
    $('#ip-apply').addEventListener('click', applyIconDraft);
    const allLink = $('#ip-all');
    if (allLink) allLink.addEventListener('click', () => {
      if (!S.iconItemId) return;
      const item = cueItemById(S.iconItemId);
      if (!item) return;
      if (S.iconCtx === 'all') {
        if (!S.iconPrevCtx || S.iconPrevCtx === 'all') return;
        S.iconCtx = S.iconPrevCtx; S.iconPrevCtx = null;
      } else {
        S.iconPrevCtx = S.iconCtx; S.iconCtx = 'all';
      }
      renderIconPicker(item);
    });
    // 앵커 컨텍스트 — 3장 카드 한 번 누르면 즉시 반영(원클릭)
    const anchorBox = $('#ip-anchor');
    if (anchorBox) anchorBox.addEventListener('click', (e) => {
      if (!S.iconItemId) return;
      const card = e.target.closest('.anchor-card');
      if (card) { applyAnchorRead(S.iconItemId, card.dataset.read, !!S.anchorVcr); return; }
      if (e.target.closest('#ip-anchor-vcr')) {
        S.anchorVcr = !S.anchorVcr;
        const v = $('#ip-anchor-vcr');
        if (v) { v.classList.toggle('on', S.anchorVcr); v.setAttribute('aria-pressed', S.anchorVcr ? 'true' : 'false'); }
        toast('앵커에 VCR 完을 ' + (S.anchorVcr ? '함께 표시합니다.' : '뺐습니다.'));
        return;
      }
      if (e.target.closest('#ip-anchor-none')) applyAnchorRead(S.iconItemId, 'none', false);
    });
    // 오디오/MIC 컨텍스트 — MIC ON(유지) / MIC OFF 토글
    const micBox = $('#ip-mic');
    if (micBox) micBox.addEventListener('click', (e) => {
      const b = e.target.closest('.ip-mic-btn');
      if (!b || !S.iconItemId) return;
      S.iconDraftMic = b.dataset.mic;
      renderMicDraft(cueItemById(S.iconItemId));
    });
    const palette = $('#icon-palette');
    if (palette) palette.addEventListener('click', (e) => {
      const btn = e.target.closest('.palette-badge');
      if (!btn || !S.iconItemId) return;
      const key = btn.dataset.ikey;
      if (key === 'float') S.iconDraftFloat = !S.iconDraftFloat;
      else if (S.iconDraft.has(key)) S.iconDraft.delete(key);
      else S.iconDraft.add(key);
      renderPaletteActive(); renderIconPreview();
    });
  }

  /* ───────────── v2.1.8 — E-VCR(Play-Recoder) 클립 선택 모달 · 설정 연동 ───────────── */
  function renderEvcrSettings() {
    const E = S.evcr || {};
    const st = E.status || 'unconfigured';
    const chip = $('#evcr-status');
    if (chip) {
      chip.textContent = st === 'connected' ? ('연결됨 · 클립 ' + (E.count || 0) + '개') : st === 'offline' ? '오프라인' : '미연결';
      chip.className = 'chip evcr-chip ' + (st === 'connected' ? 'ok' : st === 'offline' ? 'off' : 'idle');
    }
    const res = $('#evcr-result');
    if (res) {
      const parts = [];
      if (E.message) parts.push(E.message);
      if (E.serverUrl || E.server_url) parts.push('주소 ' + (E.serverUrl || E.server_url));
      if (E.fetchedAt || E.fetched_at) parts.push('조회 ' + (E.fetchedAt || E.fetched_at));
      res.textContent = parts.join(' · ');
    }
    const prev = $('#evcr-clip-preview');
    if (prev) {
      const clips = E.clips || [];
      prev.innerHTML = clips.length
        ? clips.slice(0, 8).map(c => '<span class="evcr-mini-clip">🎞 ' + esc(c.name || c.id) + '</span>').join('')
          + (clips.length > 8 ? '<span class="evcr-mini-more">외 ' + (clips.length - 8) + '개</span>' : '')
        : '';
    }
  }

  async function refreshEvcrSettings(force) {
    try { S.evcr = Object.assign({ loaded: true }, await API.evcrClips(!!force)); }
    catch (e) {
      S.evcr = { loaded: true, ok: false, status: 'offline', clips: [], count: 0,
                 message: (e && e.message) || 'E-VCR 서버 상태를 확인하지 못했습니다.' };
    }
    S.evcr.loaded = true;
    renderEvcrSettings();
    return S.evcr;
  }

  async function saveEvcrServerUrl() {
    const input = $('#evcr-server-url');
    const url = (input ? input.value : '').trim();
    S.settings = await API.saveSettings({ evcr: { server_url: url } });
    const saved = (S.settings && S.settings.evcr && S.settings.evcr.server_url) || '';
    if (input) input.value = saved;
    return saved;
  }

  const assignEvcrClip = guard(async (itemId, clip) => {
    if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
    pushCueUndo('E-VCR 클립 변경');
    S.cue = await API.setCueEvcrClip(S.cueDate, currentNews(), itemId, clip);
    renderCue();
    const c = evcrClipOf(cueItemById(itemId));
    if (c) toast('E-VCR 클립 지정 — ' + (c.name || c.id));
    else toast('E-VCR 클립을 비웠습니다 — 빈 슬롯(E-VCR에서 채우기)');
  });

  function openEvcrPicker(itemId) {
    const it = cueItemById(itemId);
    const modal = $('#evcr-modal');
    if (!it || !modal) return;
    S.evcrItemId = itemId;
    S.evcrQ = '';
    const q = $('#evcr-search'); if (q) q.value = '';
    const cur = evcrClipOf(it);
    const m = $('#evcr-manual-name'); if (m) m.value = (cur && cur.manual) ? (cur.name || '') : '';
    modal.classList.remove('hidden');
    renderEvcrPicker();
    loadEvcrClipsForPicker(!!S.evcr.loaded);
  }
  function closeEvcrPicker() {
    S.evcrItemId = null;
    const modal = $('#evcr-modal'); if (modal) modal.classList.add('hidden');
  }
  async function loadEvcrClipsForPicker(force) {
    await refreshEvcrSettings(!!force);
    renderEvcrPicker();
  }
  function renderEvcrPicker() {
    const modal = $('#evcr-modal');
    if (!modal || modal.classList.contains('hidden')) return;
    const it = cueItemById(S.evcrItemId);
    const cur = evcrClipOf(it);
    const ro = !cueWritableNow();
    const E = S.evcr || {};
    const st = E.status || 'unconfigured';
    const sub = $('#evcr-sub');
    if (sub) sub.textContent = it ? ('No.' + it.order + ' · ' + (it.title || '')) : '';
    const chip = $('#evcr-modal-status');
    if (chip) {
      chip.textContent = st === 'connected' ? ('연결됨 · 클립 ' + (E.count || 0) + '개') : st === 'offline' ? '오프라인' : '미연결';
      chip.className = 'chip evcr-chip ' + (st === 'connected' ? 'ok' : st === 'offline' ? 'off' : 'idle');
    }
    const curEl = $('#evcr-current');
    if (curEl) {
      curEl.innerHTML = cur
        ? `<span class="evcr-cur-tag assigned">지정됨</span><b class="evcr-cur-name">🎞 ${esc(cur.name || cur.id)}</b>`
          + `<span class="evcr-cur-meta">${cur.manual ? '수동 클립명' : esc((cur.id ? 'ID ' + cur.id : '') + (cur.duration_s ? ' · ' + mmss(cur.duration_s) : ''))}</span>`
        : `<span class="evcr-cur-tag empty">빈 슬롯</span><b class="evcr-cur-name">E-VCR에서 채우기</b>`
          + `<span class="evcr-cur-meta">제목 매칭 힌트 ${esc(evcrTitleMatchKey(it ? it.title : ''))}</span>`;
    }
    const list = $('#evcr-list');
    if (list) {
      const clips = E.clips || [];
      const q = (S.evcrQ || '').trim().toLowerCase();
      const shown = clips.filter(c => !q || (String(c.name || '') + ' ' + String(c.id || '') + ' ' + String(c.path || '')).toLowerCase().includes(q));
      if (st === 'unconfigured') {
        list.innerHTML = '<div class="evcr-notice">E-VCR 서버가 아직 설정되지 않았습니다.<br>설정 탭의 <b>E-VCR 서버 주소</b>를 저장하거나, 아래 <b>수동 클립명 입력</b>으로 지정하세요.<br>클립을 비워 두면 빈 슬롯으로 넘어갑니다.</div>';
      } else if (st === 'offline') {
        list.innerHTML = '<div class="evcr-notice off">' + esc(E.message || 'E-VCR 서버에 연결할 수 없습니다.') + '<br>아래 <b>수동 클립명 입력</b>은 서버 없이도 동작합니다.</div>';
      } else if (!shown.length) {
        list.innerHTML = '<div class="evcr-empty">' + (clips.length ? '검색 결과가 없습니다.' : 'E-VCR 서버에 등록된 클립이 없습니다. 수동 클립명으로 지정할 수 있습니다.') + '</div>';
      } else {
        list.innerHTML = shown.map(c => {
          const idx = clips.indexOf(c);
          const on = cur && !cur.manual && ((cur.id && c.id && cur.id === c.id) || (!cur.id && cur.name === c.name));
          return `<button type="button" class="evcr-item${on ? ' on' : ''}" data-evcr-idx="${idx}" ${ro ? 'disabled' : ''}>`
            + '<span class="evcr-item-ico" aria-hidden="true">🎞</span>'
            + `<span class="evcr-item-t"><b>${esc(c.name || c.id)}</b><small>${esc(c.path || c.id || '')}${c.duration_s ? ' · ' + mmss(c.duration_s) : ''}</small></span>`
            + (on ? '<span class="evcr-on-tag">지정됨</span>' : '<span class="evcr-pick-tag">사전 지정</span>')
            + '</button>';
        }).join('');
      }
    }
    const clr = $('#evcr-clear'); if (clr) clr.disabled = ro;
    const man = $('#evcr-manual-save'); if (man) man.disabled = ro;
    const mi = $('#evcr-manual-name'); if (mi) mi.disabled = ro;
    const hint = $('#evcr-foot-hint');
    if (hint) hint.textContent = ro ? '편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.'
      : '클립을 비우면 빈 슬롯(evcr_clip: null)으로 E-VCR에 전달됩니다.';
  }

  function bindEvcrPicker() {
    const modal = $('#evcr-modal');
    if (!modal) return;
    const close = () => closeEvcrPicker();
    $('#evcr-close').addEventListener('click', close);
    $('#evcr-close2').addEventListener('click', close);
    modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
    modal.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    $('#evcr-search').addEventListener('input', debounce((e) => { S.evcrQ = e.target.value || ''; renderEvcrPicker(); }, 150));
    $('#evcr-refresh').addEventListener('click', guard(async () => {
      await loadEvcrClipsForPicker(true);
      const E = S.evcr || {};
      toast(E.status === 'connected' ? ('E-VCR 클립 목록을 새로고침했습니다 — ' + (E.count || 0) + '개') : (E.message || 'E-VCR 서버에 연결하지 못했습니다.'));
    }));
    $('#evcr-list').addEventListener('click', guard(async (e) => {
      const b = e.target.closest('[data-evcr-idx]');
      if (!b || !S.evcrItemId) return;
      const clips = (S.evcr || {}).clips || [];
      const c = clips[Number(b.dataset.evcrIdx)];
      if (!c) return;
      const id = S.evcrItemId;
      await assignEvcrClip(id, { id: c.id || '', name: c.name || c.id || '', path: c.path || '', duration_s: Number(c.duration_s) || 0 });
      closeEvcrPicker();
    }));
    $('#evcr-manual-save').addEventListener('click', guard(async () => {
      const name = ($('#evcr-manual-name').value || '').trim();
      if (!name) return toast('수동 클립명을 입력하세요.');
      if (!S.evcrItemId) return;
      const id = S.evcrItemId;
      await assignEvcrClip(id, { name, manual: true });
      closeEvcrPicker();
    }));
    const manualInput = $('#evcr-manual-name');
    if (manualInput) manualInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); $('#evcr-manual-save').click(); }
    });
    $('#evcr-clear').addEventListener('click', guard(async () => {
      if (!S.evcrItemId) return;
      const id = S.evcrItemId;
      await assignEvcrClip(id, null);
      closeEvcrPicker();
    }));
  }

  /* ═══════════════ v2.2.1 — 광고/로고 기본 항목 · 큐시트 복제 · 제작진 명단 · CG 템플릿 ═══════════════ */
  function presetMeta(preset) {
    const map = {
      '로고': { dur: 5, title: '로고(LOGO)', type: '로고' },
      '광고': { dur: 15, title: '광고(CM) 15초', type: '광고' },
      '광고30': { dur: 30, title: '광고(CM) 30초', type: '광고' },
      '오프닝 타이틀': { dur: 5, title: '오프닝 타이틀', type: '오프닝 타이틀' },
      '엔딩 타이틀': { dur: 5, title: '엔딩 타이틀', type: '엔딩 타이틀' },
      '예고': { dur: 10, title: '예고 · 브릿지(SB)', type: '예고' },
      '오늘의 영상': { dur: 30, title: '오늘의 영상', type: '오늘의 영상' },
      '주요 단신': { dur: 30, title: '주요 단신', type: '주요 단신' },
      '날씨': { dur: 15, title: '날씨 · 기상', type: '날씨' },
      '시보': { dur: 5, title: '시각 · 시보', type: '시보' },
      '브레이크': { dur: 60, title: '브레이크', type: '브레이크', flags: { break: true } },
      '__float': { dur: 0, title: '보류(FLOAT)', type: '기타', flags: { float: true } },
      '전타이틀': { dur: 5, title: '전타이틀', type: '전타이틀' },
      '후타이틀': { dur: 5, title: '후타이틀', type: '후타이틀' },
    };
    return map[preset] || null;
  }
  const addBasicCueItem = guard(async (meta) => {
    if (!isDesk()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
    if (!S.cue || S.cue.locked || S.cue.status === 'confirmed') return toast('작성 완료된 큐시트입니다. 먼저 [작성 완료 취소]를 누르세요.');
    // 서버 원본 항목(custom 플래그 포함)을 그대로 두고 한 번만 plainItemsOf 로 변환한다
    const items = ((S.cue || {}).items || []).slice();
    const selIdx = ((S.cue || {}).items || []).findIndex(x => x.id === S.selItemId);
    const pos = selIdx >= 0 ? selIdx + 1 : items.length;
    pushCueUndo((meta.title || '비기사') + ' 추가');
    const item = { id: cueNewId(), article_id: '', custom: true, title: meta.title, type: meta.type || '기타',
      duration_sec: Number(meta.dur) || 0, status: '대기', breaking: false, note: '', read: '',
      ...(meta.flags || {}) };
    items.splice(pos, 0, item);
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
    const added = ((S.cue || {}).items || [])[pos];
    if (added) S.selItemId = added.id;
    S.pickPreviewId = null;
    renderCue();
    await loadPicker();
    toast(meta.title + ' 항목을 편성했습니다. (' + (Number(meta.dur) || 0) + '초)');
  });

  /* ── 큐시트 복제하기 ── */
  let cloneSeq = 0;
  function openCueCloneModal() {
    if (!isDesk()) return toast('큐시트 복제는 데스크만 할 수 있습니다.');
    if (!S.cue) return;
    if (S.cue.locked || S.cue.status === 'confirmed') return toast('작성 완료된 큐시트입니다. 먼저 [작성 완료 취소]를 누르세요.');
    const modal = $('#cue-clone-modal'); if (!modal) return;
    $('#clone-date').value = addDays(S.cueDate, -1);
    const sel = $('#clone-news');
    sel.innerHTML = (S.programs || []).map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
    if (currentNews() && (S.programs || []).some(p => p.id === currentNews())) sel.value = currentNews();
    const hasItems = ((S.cue.items || []).length > 0);
    $('#clone-mode-row').classList.toggle('hidden', !hasItems);
    const rAppend = modal.querySelector('input[name="clone-mode"][value="append"]');
    const rRepl = modal.querySelector('input[name="clone-mode"][value="replace"]');
    if (rAppend && rRepl) { rAppend.checked = hasItems; rRepl.checked = !hasItems; }
    $('#clone-target').innerHTML = `<b>현재 큐시트</b> ${esc(S.cueDate)} · ${esc(newsName(currentNews()))} · ${(S.cue.items || []).length}건`;
    $('#clone-info').textContent = '원본을 확인하는 중…';
    $('#cue-clone-go').disabled = true;
    modal.classList.remove('hidden');
    refreshClonePreview();
  }
  function closeCueCloneModal() { const m = $('#cue-clone-modal'); if (m) m.classList.add('hidden'); }
  function updateCloneGoLabel() {
    const only = $('#clone-articles-only') && $('#clone-articles-only').checked;
    const go = $('#cue-clone-go'); if (go) go.textContent = only ? '기사 복사해오기' : '항목 복사해오기';
  }
  const refreshClonePreview = guard(async () => {
    const date = ($('#clone-date') || {}).value || '';
    const news = ($('#clone-news') || {}).value || '';
    const seq = ++cloneSeq;
    const info = $('#clone-info'); const go = $('#cue-clone-go');
    updateCloneGoLabel();
    if (!info) return;
    if (!date || !news) { info.textContent = '원본 날짜와 프로그램을 선택하세요.'; if (go) go.disabled = true; return; }
    if (date === S.cueDate && news === currentNews()) {
      info.innerHTML = '<span class="clone-warn">지금 보고 있는 큐시트와 같은 날짜·프로그램은 복제할 수 없습니다.</span>';
      if (go) go.disabled = true; return;
    }
    info.textContent = '원본 큐시트를 확인하는 중…';
    let src = null;
    try { src = await API.getCuesheet(date, news); } catch (e) { src = null; }
    if (seq !== cloneSeq) return;
    if (!src) {
      info.innerHTML = `<span class="clone-warn">${esc(date)} · ${esc(newsName(news))} 원본 큐시트가 없습니다.</span>`;
      if (go) go.disabled = true; return;
    }
    const arts = (src.items || []).filter(it => it.article_id && !it.placeholder).length;
    const cust = (src.items || []).filter(it => !it.article_id && !it.placeholder).length;
    const only = $('#clone-articles-only').checked;
    const n = only ? arts : (arts + cust);
    info.innerHTML = `<b>원본</b> ${esc(date)} · ${esc(src.news_name || newsName(news))} — 총 ${(src.items || []).length}건 `
      + `(기사 ${arts}건${only ? '' : ' · 비기사 ' + cust + '건'}) → <b class="clone-cnt">${n}건</b> 복사`
      + (!only ? ' <i class="hint">(광고·로고 등 비기사 항목도 함께 복사합니다)</i>' : '');
    if (go) go.disabled = n === 0;
  });

  /* ── 제작진 사전 명단 ── */
  const CREW_KEY = 'nd.crew.presets';
  function crewFromStorage() { try { const v = JSON.parse(localStorage.getItem(CREW_KEY) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; } }
  function crewSaveLocal(list) { try { localStorage.setItem(CREW_KEY, JSON.stringify(list || [])); } catch (e) {} }
  async function loadCrewPresets() {
    let list = null;
    if (API.crewPresets) { try { list = await API.crewPresets(); } catch (e) { list = null; } }
    if (!Array.isArray(list)) list = crewFromStorage();
    S.crewPresets = list || [];
    crewSaveLocal(S.crewPresets);
    renderCrewPresetSelect();
  }
  function renderCrewPresetSelect() {
    const sel = $('#crew-preset-select'); if (!sel) return;
    const cur = sel.value;
    sel.innerHTML = '<option value="">— 선택 —</option>' + (S.crewPresets || []).map(p => {
      const bits = [p.writer, p.anchor, p.td, p.pd].filter(Boolean).join(' / ');
      return `<option value="${esc(p.id)}">${esc(p.label || '제작진')}${bits ? ' · ' + esc(bits) : ''}</option>`;
    }).join('');
    if (cur && (S.crewPresets || []).some(p => p.id === cur)) sel.value = cur;
  }
  function currentCrewValues() {
    return { writer: ($('#cue-staff-writer').value || '').trim(), anchor: ($('#cue-staff-anchor').value || '').trim(),
             td: ($('#cue-staff-td').value || '').trim(), pd: ($('#cue-staff-pd').value || '').trim() };
  }
  const applyCrewPreset = guard(async (preset) => {
    if (!preset) return toast('불러올 제작진 명단을 선택하세요.');
    if (!isDesk()) return toast('제작진 입력은 데스크만 할 수 있습니다.');
    if (!S.cue || S.cue.locked || S.cue.status === 'confirmed') return toast('작성 완료된 큐시트입니다. 먼저 [작성 완료 취소]를 누르세요.');
    ['writer', 'anchor', 'td', 'pd'].forEach(k => { const el = $('#cue-staff-' + k); if (el) el.value = preset[k] || ''; });
    const staff = currentCrewValues();
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { staff });
    renderCue();
    toast('제작진 명단을 불러왔습니다 · ' + (preset.label || '제작진'));
  });
  function openCrewModal() {
    const modal = $('#crew-preset-modal'); if (!modal) return;
    S.crewDraft = JSON.parse(JSON.stringify(S.crewPresets || []));
    renderCrewModal();
    modal.classList.remove('hidden');
  }
  function closeCrewModal() { const m = $('#crew-preset-modal'); if (m) m.classList.add('hidden'); }
  function renderCrewModal() {
    const box = $('#crew-list'); const empty = $('#crew-empty');
    if (!box) return;
    const now = currentCrewValues();
    const nowBox = $('#crew-now-fields');
    if (nowBox) nowBox.textContent = [['작성자', now.writer], ['아나운서', now.anchor], ['기술감독(TD)', now.td], ['뉴스PD', now.pd]]
      .map(([k, v]) => k + ' ' + (v || '—')).join(' · ');
    if (!(S.crewDraft || []).length) { box.innerHTML = ''; if (empty) empty.classList.remove('hidden'); return; }
    if (empty) empty.classList.add('hidden');
    box.innerHTML = S.crewDraft.map((p, i) => `
      <div class="crew-row" data-idx="${i}">
        <div class="crew-row-top">
          <label class="field inline grow"><span>명단 이름</span><input data-crew="label" value="${esc(p.label || '')}" placeholder="예: 모닝와이드 A조" maxlength="40"></label>
          <button type="button" class="btn tiny ghost crew-del" data-crew-del="${i}" title="이 명단 삭제">✕ 삭제</button>
        </div>
        <div class="crew-grid">
          <label class="field"><span>작성자</span><input data-crew="writer" value="${esc(p.writer || '')}" placeholder="예: 김데스크" maxlength="40"></label>
          <label class="field"><span>아나운서</span><input data-crew="anchor" value="${esc(p.anchor || '')}" placeholder="예: 이앵커" maxlength="40"></label>
          <label class="field"><span>기술감독 (TD)</span><input data-crew="td" value="${esc(p.td || '')}" placeholder="예: 박기술" maxlength="40"></label>
          <label class="field"><span>뉴스 PD</span><input data-crew="pd" value="${esc(p.pd || '')}" placeholder="예: 최피디" maxlength="40"></label>
        </div>
      </div>`).join('');
  }
  function collectCrewDraft() {
    const rows = $$('#crew-list .crew-row');
    if (!rows.length) return (S.crewDraft || []).slice();
    return rows.map((row, i) => {
      const base = (S.crewDraft || [])[Number(row.dataset.idx)] || {};
      const out = { id: base.id || ('crew_' + Math.random().toString(36).slice(2, 10)) };
      row.querySelectorAll('[data-crew]').forEach(el => { out[el.dataset.crew] = String(el.value || '').trim().slice(0, 40); });
      out.label = out.label || ('명단 ' + (i + 1));
      return out;
    }).filter(p => p.writer || p.anchor || p.td || p.pd);
  }

  /* ── CG 기본 템플릿 항목 ── */
  function cgTemplateByKind(kind) {
    const list = S.cgTplTemplates || [];
    return list.find(t => t.kind === kind) || list[list.length - 1] || null;
  }
  function cgFieldLabel(kind, key) {
    const t = cgTemplateByKind(kind);
    const f = t && (t.fields || []).find(x => x[0] === key);
    return f ? f[1] : ({ text: '내용', line1: '첫 줄', line2: '둘째 줄', name: '이름', who: '화자', title: '제목', sub: '부제', note: '설명', data: '수치', place: '장소', detail: '내용' }[key] || key);
  }
  function renderCgmTplChips() {
    const box = $('#cgm-tpl-chips'); if (!box) return;
    box.innerHTML = (S.cgTplTemplates || []).map(t =>
      `<button type="button" class="cgm-tpl-chip" data-cg-tpl="${esc(t.kind)}" title="${esc(t.label)} 입력 칸 추가"><svg class="ic"><use href="#i-plus"/></svg>${esc(t.label)}</button>`).join('');
  }
  function newCgItem(kind) {
    const t = cgTemplateByKind(kind) || { kind: 'custom', label: '직접 입력', type: '기타', fields: [['title', '제목', 'input'], ['detail', '내용', 'textarea']] };
    return { id: 'cgi_' + Math.random().toString(36).slice(2, 10), kind: t.kind, label: t.label, type: t.type, fields: {} };
  }
  function renderCgmItems() {
    const box = $('#cgm-tpl-list'); if (!box) return;
    const list = S.cgItems || [];
    if (!list.length) {
      box.innerHTML = '<p class="hint tiny cgm-tpl-empty">아직 추가된 템플릿이 없습니다. 위에서 자막 종류를 눌러 입력 칸을 추가하세요.</p>';
      return;
    }
    box.innerHTML = list.map((it, i) => {
      const t = cgTemplateByKind(it.kind);
      const fields = t ? t.fields : [['text', '내용', 'input']];
      return `<div class="cgm-item" data-cg-item="${i}">
        <div class="cgm-item-head">
          <span class="cgm-item-no">${i + 1}</span>
          <b class="cgm-item-label">${esc(it.label || (t && t.label) || '템플릿')}</b>
          <span class="chip cgm-item-type">${esc(it.type || (t && t.type) || '자막')}</span>
          <span class="spacer"></span>
          <button type="button" class="btn tiny ghost" data-cg-item-move="up" data-idx="${i}" ${i === 0 ? 'disabled' : ''} title="위로">↑</button>
          <button type="button" class="btn tiny ghost" data-cg-item-move="down" data-idx="${i}" ${i === list.length - 1 ? 'disabled' : ''} title="아래로">↓</button>
          <button type="button" class="btn tiny ghost danger" data-cg-item-del="${i}" title="이 항목 삭제">✕</button>
        </div>
        <div class="cgm-item-fields">
          ${fields.map(([key, label, kind]) => {
            const v = (it.fields && it.fields[key]) || '';
            return kind === 'textarea'
              ? `<label class="field grow"><span>${esc(label)}</span><textarea data-cg-field="${esc(key)}" rows="2" placeholder="${esc(label)}">${esc(v)}</textarea></label>`
              : `<label class="field grow"><span>${esc(label)}</span><input data-cg-field="${esc(key)}" value="${esc(v)}" placeholder="${esc(label)}" maxlength="500"></label>`;
          }).join('')}
        </div>
      </div>`;
    }).join('');
    box.querySelectorAll('textarea[data-cg-field]').forEach(cgmGrow);
  }
  function cgmGrow(el) {
    if (!el || el.tagName !== 'TEXTAREA') return;
    el.style.height = 'auto';
    el.style.height = Math.max(46, el.scrollHeight + 2) + 'px';
  }
  function cgItemsHtml(items) {
    const list = Array.isArray(items) ? items : [];
    if (!list.length) return '';
    return `<div class="cg-items"><span class="cg-sec-h">자막 · 그래픽 요청 ${list.length}건</span><div class="cg-items-list">`
      + list.map(it => {
        const fields = it.fields || {};
        const parts = Object.keys(fields).map(k => `<span class="cg-f"><i>${esc(cgFieldLabel(it.kind, k))}</i>${esc(fields[k])}</span>`).join('');
        return `<div class="cg-item"><span class="chip cg-item-kind">${esc(it.label || '템플릿')}</span><span class="cg-item-fields">${parts}</span></div>`;
      }).join('')
      + '</div></div>';
  }

  function bindCueV221() {
    const cloneModal = $('#cue-clone-modal');
    if (cloneModal) {
      $('#cue-clone-close').addEventListener('click', closeCueCloneModal);
      $('#cue-clone-cancel').addEventListener('click', closeCueCloneModal);
      cloneModal.addEventListener('click', (e) => { if (e.target === cloneModal) closeCueCloneModal(); });
      $('#clone-date').addEventListener('change', refreshClonePreview);
      $('#clone-news').addEventListener('change', refreshClonePreview);
      $('#clone-articles-only').addEventListener('change', refreshClonePreview);
      $('#cue-clone-go').addEventListener('click', guard(async () => {
        const from_date = $('#clone-date').value, from_news = $('#clone-news').value;
        if (!from_date || !from_news) return toast('원본 날짜와 프로그램을 선택하세요.');
        const only = $('#clone-articles-only').checked;
        const modeEl = cloneModal.querySelector('input[name="clone-mode"]:checked');
        const hasItems = ((S.cue && S.cue.items || []).length > 0);
        const mode = (hasItems && modeEl) ? modeEl.value : 'replace';
        pushCueUndo('큐시트 복제');
        const r = await API.cloneCue(S.cueDate, currentNews(), {
          from_date, from_news, articles_only: only, mode,
        });
        if (r && r.cuesheet) {
          S.cue = r.cuesheet;
          const ids = (S.cue.items || []).map(x => x.id);
          if (ids.length && r.copied) S.selItemId = ids[Math.max(0, ids.length - r.copied)];
        }
        closeCueCloneModal();
        S.pickPreviewId = null;
        renderCue(); await loadPicker();
        toast((only ? '기사 ' : '항목 ') + (r.copied || 0) + '건을 복사했습니다'
          + (r.skipped ? ' · 이미 편성된 ' + r.skipped + '건은 건너뜀' : '')
          + (mode === 'replace' ? ' · 덮어쓰기' : ' · 뒤에 추가'));
      }));
    }
    const crewModal = $('#crew-preset-modal');
    if (crewModal) {
      $('#crew-preset-close').addEventListener('click', closeCrewModal);
      $('#crew-preset-cancel').addEventListener('click', closeCrewModal);
      crewModal.addEventListener('click', (e) => { if (e.target === crewModal) closeCrewModal(); });
      $('#crew-add-current').addEventListener('click', () => {
        const now = currentCrewValues();
        if (!now.writer && !now.anchor && !now.td && !now.pd) return toast('먼저 큐시트에 제작진 이름을 입력하세요.');
        S.crewDraft = collectCrewDraft();
        S.crewDraft.push({ id: 'crew_' + Math.random().toString(36).slice(2, 10), label: '명단 ' + (S.crewDraft.length + 1), ...now });
        renderCrewModal();
        const rows = $$('#crew-list .crew-row');
        const last = rows[rows.length - 1];
        if (last) { const inp = last.querySelector('[data-crew="label"]'); if (inp) { inp.focus(); inp.select(); } }
      });
      $('#crew-list').addEventListener('click', (e) => {
        const del = e.target.closest('[data-crew-del]');
        if (!del) return;
        S.crewDraft = collectCrewDraft();
        S.crewDraft.splice(Number(del.dataset.crewDel), 1);
        renderCrewModal();
      });
      $('#crew-preset-save').addEventListener('click', guard(async () => {
        const draft = collectCrewDraft();
        let saved = null;
        if (API.saveCrewPresets) {
          try { saved = await API.saveCrewPresets(draft); } catch (e) { saved = null; }
        }
        if (!Array.isArray(saved)) saved = draft;
        S.crewPresets = saved;
        crewSaveLocal(saved);
        renderCrewPresetSelect();
        closeCrewModal();
        toast('제작진 명단 ' + saved.length + '개를 저장했습니다.');
      }));
    }
    const crewSel = $('#crew-preset-select');
    if (crewSel) crewSel.addEventListener('change', () => {
      const p = (S.crewPresets || []).find(x => x.id === crewSel.value);
      if (p) applyCrewPreset(p);
    });
    const crewApply = $('#crew-preset-apply');
    if (crewApply) crewApply.addEventListener('click', () => {
      const p = (S.crewPresets || []).find(x => x.id === ($('#crew-preset-select') || {}).value);
      applyCrewPreset(p);
    });
    const crewManage = $('#crew-preset-manage');
    if (crewManage) crewManage.addEventListener('click', openCrewModal);
  }

  function bindCue() {
    bindCueV221();
    bindB4Editor();
    bindCueLayout();
    bindEvcrPicker();
    bindCueShortcuts();
    ['#cue-undo-btn'].forEach(sel => {
      const b = $(sel);
      if (b) b.addEventListener('click', () => cueUndo());
    });
    applyCueMode(S.cueMode, false);
    $('#cue-news-tabs').addEventListener('click', guard(async (e) => {
      const add = e.target.closest('[data-news-add]');
      if (add) {
        const name = (window.prompt('새 뉴스 제목을 입력하세요\n(예: 주말뉴스)') || '').trim();
        if (!name) return;
        const p = await API.createProgram(name);
        await loadPrograms();
        S.news = p.id;
        await loadCue();
        toast('뉴스를 추가했습니다: ' + p.name);
        return;
      }
      const tab = e.target.closest('button[data-news]');
      if (!tab) return;
      S.news = tab.dataset.news;
      await loadCue();
    }));

    const p1 = $('#cue-prompter');
    if (p1) p1.addEventListener('click', () => {
      window.open('prompter.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank');
    });
    const p2 = $('#btn-cue-prompter');
    if (p2) p2.addEventListener('click', () => {
      // v2.1.6 — 같은 창에서 바로 프롬프터로(팝업 차단 없음 · 현재 큐시트·선택 행 그대로 실행)
      location.href = prompterUrl();
    });

    $('#cue-date').addEventListener('change', (e) => { S.cueDate = e.target.value || todayStr(); loadCue(); });
    $('#cue-prev').addEventListener('click', () => { S.cueDate = addDays(S.cueDate, -1); loadCue(); });
    $('#cue-next').addEventListener('click', () => { S.cueDate = addDays(S.cueDate, 1); loadCue(); });
    $('#cue-today').addEventListener('click', () => { S.cueDate = todayStr(); loadCue(); });

    const addArticleBtn = $('#cue-add-article');
    if (addArticleBtn) addArticleBtn.addEventListener('click', () => {
      if (!isDesk()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
      if (S.cue && (S.cue.locked || S.cue.status === 'confirmed')) return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
      openArticlePicker(null, 'append');
    });
    $('#pick-q').addEventListener('input', debounce((e) => { S.pickQ = e.target.value.trim(); loadPicker(); }, 240));
    $('#pick-status').addEventListener('change', (e) => { S.pickStatus = e.target.value; loadPicker(); });

    $('#rundown-list').addEventListener('click', guard(async (e) => {
      const btn = e.target.closest('[data-act]');
      if (!btn) return;
      const row = btn.closest('.ritem');
      if (!row) return;
      const itemId = row.dataset.item;
      const act = btn.dataset.act;
      if (act === 'icons') {
        openIconPicker(itemId, 'all');
      } else if (act === 'anchor') {
        openIconPicker(itemId, 'anchor');
      } else if (act === 'video') {
        openIconPicker(itemId, 'video');
      } else if (act === 'audio') {
        openIconPicker(itemId, 'audio');
      } else if (act === 'statusicons') {
        openIconPicker(itemId, 'status');
      } else if (act === 'anchor-cycle') {
        const it0 = cueItemById(itemId) || {};
        const next = nextAnchorRead(it0.read || '');
        S.cue = await API.setCueRead(S.cueDate, currentNews(), itemId, next);
        renderCue();
        toast('VIDEO — ' + (VIDEO_META[next] || {}).label + ' (' + (VIDEO_META[next] || {}).short + ')');
      } else if (act === 'mic') {
        const it0 = cueItemById(itemId) || {};
        const next = it0.mic_on ? 'off' : 'on';
        S.cue = await API.setCueMic(S.cueDate, currentNews(), itemId, next);
        renderCue();
        toast('MIC ' + (next === 'on' ? 'ON (유지)' : 'OFF') + ' — 수동 지정');
      } else if (act === 'up' || act === 'down') {
        await cueMoveItem(itemId, act);
      } else if (act === 'del') {
        await cueRemoveItem(itemId);
      } else if (act === 'breaking') {
        pushCueUndo('속보 표시');
        S.cue = await API.toggleCueBreaking(S.cueDate, currentNews(), itemId);
        renderCue();
      } else if (act === 'prompter') {
        const it = cueItemById(itemId) || {};
        pushCueUndo('P 표시');
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { prompter: !it.prompter });
        renderCue();
      } else if (act === 'float') {
        const it = cueItemById(itemId) || {};
        pushCueUndo('FLOAT 토글');
        S.cue = await API.setCueFlags(S.cueDate, currentNews(), itemId, { float: !it.float });
        renderCue();
      } else if (act === 'break') {
        const it = cueItemById(itemId) || {};
        pushCueUndo('BREAK 토글');
        S.cue = await API.setCueFlags(S.cueDate, currentNews(), itemId, { break: !it.break });
        renderCue();
      } else if (act === 'evcr-clip') {
        openEvcrPicker(itemId);
      }
    }));
    // v2.2.2 — 기본 편집 행도 단일 클릭은 선택만(오른쪽 미리보기 갱신). 수정 창은 더블클릭.
    $('#rundown-list').addEventListener('click', (e) => {
      if (e.target.closest('button, select, input, label, a')) return;
      const add = e.target.closest('#rundown-addrow');
      if (add) { if (isDesk() && !(S.cue.locked || S.cue.status === 'confirmed')) openArticlePicker(null, 'append'); return; }
      const row = e.target.closest('.ritem');
      if (!row) return;
      S.selItemId = row.dataset.item;
      $$('#rundown-list .ritem').forEach(r => r.classList.toggle('sel', r === row));
      renderPaletteActive();
      renderCueSide(S.cue);
      updatePrompterLinks();
    });
    $('#rundown-list').addEventListener('dblclick', (e) => {
      if (e.target.closest('button, select, input, label, a, #rundown-addrow')) return;
      const row = e.target.closest('.ritem');
      if (!row) return;
      const itemId = row.dataset.item;
      const it = cueItemById(itemId);
      if (!it) return;
      if (it.placeholder) {
        if (!cueWritableNow()) return toast('편성은 데스크가 편집 가능한 상태(잠금 해제)에서만 됩니다.');
        openArticlePicker(itemId, 'replace');
        return;
      }
      openB4RowModal(itemId);
    });
    $('#rundown-list').addEventListener('keydown', (e) => {
      if ((e.key === 'Enter' || e.key === ' ') && e.target.closest('#rundown-addrow')) {
        e.preventDefault();
        if (isDesk() && !(S.cue.locked || S.cue.status === 'confirmed')) openArticlePicker(null, 'append');
      }
    });
    $('#rundown-list').addEventListener('change', guard(async (e) => {
      const fmtSel = e.target.closest('select[data-act="format"]');
      if (fmtSel) {
        const itemId = fmtSel.closest('.ritem').dataset.item;
        pushCueUndo('형식 변경');
        S.cue = await API.setCueFormat(S.cueDate, currentNews(), itemId, fmtSel.value);
        renderCue();
        toast(fmtSel.value ? ('형식을 ' + fmtSel.value + '(으)로 바꿨습니다.') : '형식을 비웠습니다.');
        return;
      }
      const readSel = e.target.closest('select[data-act="read"]');
      if (readSel) {
        const itemId = readSel.closest('.ritem').dataset.item;
        pushCueUndo('VIDEO 표시 변경');
        S.cue = await API.setCueRead(S.cueDate, currentNews(), itemId, readSel.value);
        renderCue();
        return;
      }
      const audioSel = e.target.closest('select[data-act="audio"]');
      if (audioSel) {
        const itemId = audioSel.closest('.ritem').dataset.item;
        pushCueUndo('AUDIO 표시 변경');
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { audio: audioSel.value });
        renderCue();
        return;
      }
      const slateInp = e.target.closest('input[data-act="slate"]');
      if (slateInp) {
        const itemId = slateInp.closest('.ritem').dataset.item;
        pushCueUndo('S 변경');
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { slate: slateInp.value.trim() });
        renderCue();
        return;
      }
      const sel = e.target.closest('select[data-act="status"]');
      if (!sel) return;
      const itemId = sel.closest('.ritem').dataset.item;
      pushCueUndo('진행 상태 변경');
      S.cue = await API.setCueItemStatus(S.cueDate, currentNews(), itemId, sel.value);
      renderCue();
    }));

    $('#cue-title').addEventListener('change', guard(async () => {
      if (!isDesk() || (S.cue.locked)) return;
      S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { title: $('#cue-title').value.trim(), items: plainItems() });
      toast('큐시트 제목을 저장했습니다.');
    }));

    $('#cue-target').addEventListener('change', guard(async () => {
      if (!isDesk() || S.cue.locked) return;
      const sec = parseMMSS($('#cue-target').value);
      S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { target_sec: sec, items: plainItems() });
      renderCue();
    }));

    // 제작진(작성자·아나운서·기술감독·뉴스PD) — 인쇄·송출 내보내기에도 함께 나간다
    ['cue-staff-writer', 'cue-staff-anchor', 'cue-staff-td', 'cue-staff-pd'].forEach(id => {
      $('#' + id).addEventListener('change', guard(async () => {
        if (!isDesk() || S.cue.locked) return;
        const staff = {
          writer: $('#cue-staff-writer').value.trim(),
          anchor: $('#cue-staff-anchor').value.trim(),
          td: $('#cue-staff-td').value.trim(),
          pd: $('#cue-staff-pd').value.trim(),
        };
        S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { staff });
        renderCue();
        toast('제작진을 저장했습니다.');
      }));
    });

    $('#cue-confirm').addEventListener('click', guard(async () => {
      if (!(S.cue.items || []).length) return toast('기사를 먼저 담으세요.');
      const ok = await confirmBox(newsName(currentNews()) + ' 큐시트 작성을 완료할까요?\n작성 완료하면 잠겨서 수정할 수 없습니다.\n송출 파일은 [큐시트 전송] 버튼으로 따로 보냅니다.', '작성 완료');
      if (!ok) return;
      S.cue = await API.confirmCue(S.cueDate, currentNews());
      renderCue();
      toast('큐시트 작성을 완료했습니다 · [큐시트 전송]으로 송출 파일을 보낼 수 있습니다.');
    }));
    $('#cue-unlock').addEventListener('click', guard(async () => {
      S.cue = await API.unlockCue(S.cueDate, currentNews());
      renderCue();
      toast('작성 완료를 취소했습니다 · 다시 수정할 수 있습니다.');
    }));
    const saveBtn = $('#cue-save');
    if (saveBtn) saveBtn.addEventListener('click', () => saveCueNow());
    const sendBtn = $('#cue-send');
    if (sendBtn) sendBtn.addEventListener('click', guard(async () => {
      if (!isDesk()) return toast('큐시트 전송은 데스크만 할 수 있습니다.');
      if (!(S.cue.items || []).length) return toast('보낼 항목이 없는 빈 큐시트입니다. 먼저 큐시트를 작성하세요.');
      const ok = await confirmBox(newsName(currentNews()) + ' 큐시트를 송출 폴더로 전송할까요?\nXML·큐시트 파일을 저장하고 전송 시각을 기록합니다.', '큐시트 전송');
      if (!ok) return;
      try {
        const r = await API.sendCue(S.cueDate, currentNews());
        if (r && r.cuesheet) S.cue = r.cuesheet;
        renderCue();
        toast('큐시트를 전송했습니다' + (r && r.dir ? ' · ' + r.dir : '') + (r && r.files ? ' · ' + r.files.length + '개 파일' : ''));
      } catch (err) {
        toast((err && err.message) || '송출 폴더가 설정되지 않았습니다. 설정 > 송출용 큐시트 자동 저장에서 폴더를 지정하세요.');
      }
    }));
    const cloneBtn = $('#cue-clone');
    if (cloneBtn) cloneBtn.addEventListener('click', () => openCueCloneModal());
    $('#cue-complete').addEventListener('click', guard(async () => {
      if (!(S.cue.items || []).length) return toast('기사를 먼저 담으세요.');
      const ok = await confirmBox(newsName(currentNews()) + ' 큐시트를 방송 종료 기록으로 남길까요?\n방송이 끝난 큐시트라는 기록으로, [기록 취소]로 되돌릴 수 있습니다.', '방송 종료 기록');
      if (!ok) return;
      S.cue = await API.completeCue(S.cueDate, currentNews());
      renderCue();
      toast('방송 종료 기록을 남겼습니다.');
    }));
    $('#cue-complete-cancel').addEventListener('click', guard(async () => {
      S.cue = await API.cancelCompleteCue(S.cueDate, currentNews());
      renderCue();
      toast('방송 종료 기록을 취소했습니다.');
    }));
    const skBtn = $('#cue-skeleton');
    if (skBtn) skBtn.addEventListener('click', guard(async () => {
      if (!can('cue.edit')) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
      if (S.cue.locked || S.cue.status === 'confirmed') return toast('작성 완료된 큐시트입니다. 먼저 [작성 완료 취소]를 누르세요.');
      if ((S.cue.items || []).length) return toast('이미 항목이 있어 기본 틀로 덮어쓰지 않습니다. 빈 큐시트에서만 채워집니다.');
      pushCueUndo('기본 틀 불러오기');
      S.cue = await API.applyCueSkeleton(S.cueDate, currentNews());
      const first = (S.cue.items || [])[0];
      S.selItemId = first ? first.id : null;
      renderCue(); await loadPicker();
      toast(newsName(currentNews()) + ' 기본 틀을 불러왔습니다.');
    }));
    $('#cue-add-custom').addEventListener('click', (e) => {
      e.stopPropagation();
      if (!isDesk()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
      if (S.cue.locked) return toast('작성 완료된 큐시트입니다. 먼저 [작성 완료 취소]를 누르세요.');
      $('#cue-preset-pop').classList.toggle('hidden');
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('#cue-preset-pop') && !e.target.closest('#cue-add-custom')) {
        $('#cue-preset-pop').classList.add('hidden');
      }
    });
    $('#cue-preset-pop').addEventListener('click', guard(async (e) => {
      const btn = e.target.closest('button[data-preset]');
      if (!btn) return;
      $('#cue-preset-pop').classList.add('hidden');
      const preset = btn.dataset.preset;
      if (preset === '__custom') {
        $('#cs-custom-type').value = '로고';
        $('#cs-custom-title').value = '';
        $('#cs-custom-dur').value = '';
        $('#custom-sheet').classList.remove('hidden');
        setTimeout(() => $('#cs-custom-title').focus(), 40);
        return;
      }
      const meta = presetMeta(preset);
      if (!meta) return;
      await addBasicCueItem(meta);
    }));
    $('#cs-custom-close').addEventListener('click', () => $('#custom-sheet').classList.add('hidden'));
    $('#cs-custom-add').addEventListener('click', guard(async () => {
      const title = $('#cs-custom-title').value.trim();
      if (!title) return toast('제목을 입력하세요.');
      const dur = parseMMSS($('#cs-custom-dur').value);
      await addBasicCueItem({ title, type: $('#cs-custom-type').value, dur });
      $('#custom-sheet').classList.add('hidden');
    }));
    $('#cue-print').addEventListener('click', () => {
      window.open('print.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank');
    });
    const snapBtn = $('#cue-snapshot');
    if (snapBtn) snapBtn.addEventListener('click', guard(async () => {
      const r = await API.snapshotCue(S.cueDate, currentNews());
      toast('비상 스냅샷을 저장했습니다: ' + r.name + ' (.html 인쇄본 + .json)');
    }));
    const ubcActions = [
      ['#btn-ubc-save', async () => {
        const r = await API.ubcSave(S.cueDate, currentNews());
        await loadUbcStatus();
        toast('UBC 모의 DB에 저장했습니다 · ' + r.cue_no);
      }],
      ['#btn-ubc-finalize', async () => {
        const on = !(S.cue && S.cue.finalized);
        const ok = await confirmBox(on ? '방송 완료로 확정할까요?\nUBC 모의 DB에 CUM_DELFLAG=5 · ART_ONAIR=1 로 저장합니다.' : '방송 완료 확정을 취소할까요?', on ? '방송완료' : '취소');
        if (!ok) return;
        const r = await API.ubcFinalize(S.cueDate, currentNews(), on);
        if (r.cuesheet) S.cue = r.cuesheet;
        await loadUbcStatus(); renderCue();
        toast(on ? '방송 완료로 확정했습니다.' : '방송 완료 확정을 취소했습니다.');
      }],
      ['#btn-ubc-sony', async () => {
        const r = await API.ubcExport(S.cueDate, currentNews(), 'sony');
        await loadUbcStatus();
        toast('소니 XML을 저장했습니다: ' + (r.dir || '') + ' · ' + (r.files || []).length + '개');
      }],
      ['#btn-ubc-maxnine', async () => {
        const r = await API.ubcExport(S.cueDate, currentNews(), 'maxnine');
        await loadUbcStatus();
        toast('MaxNine XML을 저장했습니다: ' + (r.dir || '') + ' · ' + (r.files || []).length + '개');
      }],
      ['#btn-livecg', async () => {
        try {
          const r = await API.hookPushLivecg(S.cueDate, currentNews());
          toast('LiveCG Studio 로 자막 JSON 을 보냈습니다 (' + r.sent + '건)');
        } catch (err) {
          toast((err && err.message) || 'LiveCG Studio 연동이 꺼져 있습니다. 설정에서 주소를 켜 주세요.');
        }
      }],
    ];
    ubcActions.forEach(([sel, fn]) => { const el = $(sel); if (el) el.addEventListener('click', guard(fn)); });

    // v2.0.2 — 기본 틀·스냅샷·내보내기는 [⋯ 더보기] 메뉴로 정리
    const moreBtn = $('#cue-more');
    const morePop = $('#cue-more-pop');
    if (moreBtn && morePop) {
      moreBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        morePop.classList.toggle('hidden');
      });
      document.addEventListener('click', (e) => {
        if (!e.target.closest('#cue-more-pop') && !e.target.closest('#cue-more')) morePop.classList.add('hidden');
      });
      morePop.addEventListener('click', guard(async (e) => {
        const b = e.target.closest('button');
        if (!b) return;
        morePop.classList.add('hidden');
        // #cue-skeleton · #cue-snapshot 은 각자 리스너가 처리한다
        if (b.dataset.export) {
          const fmtKey = b.dataset.export;
          let evcrMsg = '';
          if (fmtKey === 'evcr') {
            // v2.1.8 — 사전 지정/빈 슬롯 개수 요약을 토스트에 함께 표시
            const its = ((S.cue || {}).items || []);
            const assigned = its.filter(it => !!evcrClipOf(it)).length;
            evcrMsg = ' — 사전 지정 ' + assigned + '건 · 빈 슬롯 ' + (its.length - assigned) + '건';
          }
          await API.exportDownload(S.cueDate, currentNews(), fmtKey);
          const fmtName = { json: 'JSON', csv: 'CSV', xml: 'XML', txt: 'TXT', maxnine: 'MaxNine 송출 XML', sony: '소니 큐시트 XML', evcr: 'E-VCR 재생목록 JSON' }[fmtKey] || fmtKey.toUpperCase();
          toast(fmtName + ' 파일을 내려받았습니다.' + evcrMsg);
        } else if (b.dataset.exportFolder) {
          const r = await API.exportToFolder(S.cueDate, currentNews());
          toast('송출 폴더에 저장했습니다: ' + r.dir);
        }
      }));
    }
  }

  function plainItems() {
    return plainItemsOf((S.cue || {}).items || []);
  }
  function plainItemsOf(items) {
    return (items || []).map(it => it.custom
      ? { id: it.id, article_id: '', title: it.title, type: it.type, duration_sec: it.duration_sec,
          status: it.status, breaking: !!it.breaking, note: it.note, author: it.author || '',
          clip_id: it.clip_id || '', evcr_clip: it.evcr_clip || null,
          read: it.read || '', audio: it.audio || '', prompter: !!it.prompter, slate: it.slate || '',
          fmt: it.fmt || '', placeholder: !!it.placeholder, mic: it.mic_override || '',
          icons: it.icons || [], symbols: it.symbols || [], float: !!it.float, break: !!it.break,
          row_kind: it.row_kind || '', skipped: !!it.skipped, anchor: it.anchor || '', body: it.body || '' }
      : { id: it.id, article_id: it.article_id, status: it.status, breaking: !!it.breaking, note: it.note,
          duration_sec: it.duration_sec, fmt: it.fmt || '', mic: it.mic_override || '', read: it.read || '', audio: it.audio || '',
          prompter: !!it.prompter, slate: it.slate || '',
          icons: it.icons || [], symbols: it.symbols || [], float: !!it.float, break: !!it.break,
          row_kind: it.row_kind || '', skipped: !!it.skipped, evcr_clip: it.evcr_clip || null,
          clip_id: it.clip_id || '', author: it.author || '' });
  }
  function parseMMSS(text) {
    const t = String(text || '').trim();
    if (!t) return 0;
    if (/^\d+$/.test(t)) return Number(t) * 60; // 분만 입력
    const m = t.match(/^(\d+):(\d{1,2})$/);
    return m ? Number(m[1]) * 60 + Number(m[2]) : 0;
  }

  /* ───────────── v2.2 — 속보 삽입 · 온에어 긴급 교체 · 실시간 동기화 · TTS 미리듣기 ───────────── */
  function cueReadCps() {
    return Number((S.status && S.status.settings && S.status.settings.read_cps)
      || (S.settings && S.settings.read_cps) || 5.5);
  }

  function showLiveToast(kind, label, title) {
    const el = $('#live-toast');
    if (!el) return;
    el.className = 'live-toast ' + (kind === 'general' ? 'general' : kind === 'clear' ? 'clear' : '');
    el.textContent = (kind === 'clear' ? '✅ ' : kind === 'general' ? '⚡ ' : '🚨 ') + label + (title ? ' · ' + title : '');
    el.classList.remove('hidden');
    clearTimeout(S.liveTimer);
    S.liveTimer = setTimeout(() => el.classList.add('hidden'), 8000);
  }

  function updateLiveChip() {
    const chip = $('#cue-live-chip');
    if (!chip) return;
    const on = !!window.NDEvents && ['server', 'demo', 'cloud'].includes(API && API.mode);
    chip.classList.toggle('hidden', !on);
    if (on) chip.title = (API.mode === 'server' ? 'SSE 실시간 스트림 연결' : 'BroadcastChannel·저장소 이벤트 실시간 동기화');
  }

  function renderBreakingBanner(c) {
    const el = $('#cue-breaking-banner');
    if (!el) return;
    const list = (c && (c.breaking_items || (c.items || []).filter(i => i.breaking))) || [];
    if (!list.length) { el.classList.add('hidden'); el.innerHTML = ''; return; }
    const first = list[0];
    el.classList.remove('hidden');
    el.innerHTML = `<span class="bb-tag">🚨 속보 편성 중</span><span class="bb-title">${esc(first.title || '')}</span>`
      + (list.length > 1 ? `<span class="bb-more">외 ${list.length - 1}건</span>` : '')
      + `<button type="button" data-brk-clear="1" title="속보 배지 모두 해제">속보 해제</button>`;
  }

  const clearBreakingAll = guard(async () => {
    if (!isDesk()) return toast('속보 해제는 데스크만 할 수 있습니다.');
    S.cue = await API.breakingCue(S.cueDate, currentNews(), { action: 'clear' });
    const be = S.cue.breaking_event || {};
    if (be.seq) S.lastBreakingSeq = be.seq;
    renderCue();
    toast('속보 표시를 모두 해제했습니다.');
  });

  /* ── TTS 미리듣기 (큐시트·기사 작성기 공용) ── */
  function applyCueTtsHighlight() {
    if (!S.ttsCue) return;
    const st = S.ttsCue.player.getState();
    const active = S.ttsIndex >= 0 && (st === 'playing' || st === 'paused');
    $$('#rundown-list .ritem').forEach((el, i) => el.classList.toggle('tts-now', active && i === S.ttsIndex));
    $$('#b4-pages tr.b4-row').forEach((el, i) => el.classList.toggle('tts-now', active && i === S.ttsIndex));
    const bar = $('#cue-tts-bar');
    if (bar && (st === 'playing' || st === 'paused')) bar.classList.remove('hidden');
  }

  function initCueTts() {
    if (S.ttsCue || !window.NDTTS) return;
    const bar = $('#cue-tts-bar');
    const btn = $('#cue-tts');
    if (!bar) return;
    S.ttsCue = NDTTS.mountBar(bar, {
      rateKey: 'nd.tts.rate', voiceKey: 'nd.tts.voice',
      getSegments: () => ((S.cue && S.cue.items) || []).map(it => ({
        id: it.id || '',
        title: (it.breaking ? '🚨 속보 · ' : '') + (it.title || ''),
        text: [it.anchor || '', it.body || ''].filter(x => String(x).trim()).join('\n'),
      })),
      getStartIndex: () => {
        const items = (S.cue && S.cue.items) || [];
        const i = items.findIndex(x => x.id === S.selItemId);
        return i >= 0 ? i : 0;
      },
      emptyMessage: '읽을 원고가 없습니다.',
      onIndex: (i, seg) => {
        S.ttsIndex = i;
        applyCueTtsHighlight();
        if (seg && i >= 0) {
          const row = document.querySelector(`#rundown-list .ritem[data-idx="${i}"]`)
            || document.querySelector(`#b4-pages tr.b4-row[data-idx="${i}"]`);
          if (row) { try { row.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) {} }
        }
      },
      onState: (st) => { if (st === 'idle' || st === 'ended') S.ttsIndex = -1; applyCueTtsHighlight(); },
      onError: (msg) => toast(msg),
    });
    if (btn) btn.addEventListener('click', (e) => {
      e.preventDefault(); e.stopPropagation();
      bar.classList.remove('hidden');
      S.ttsCue.toggle();
    });
  }

  function stopEditorTts() {
    if (S.ttsEditor) S.ttsEditor.stop();
    const bar = $('#ed-tts-bar'); if (bar) bar.classList.add('hidden');
  }

  function initEditorTts() {
    if (S.ttsEditor || !window.NDTTS) return;
    const bar = $('#ed-tts-bar');
    const btn = $('#ed-tts');
    if (!bar) return;
    S.ttsEditor = NDTTS.mountBar(bar, {
      rateKey: 'nd.ed.tts.rate', voiceKey: 'nd.ed.tts.voice',
      getSegments: () => {
        if (!S.editing) return [];
        return [{
          id: 'article',
          title: ($('#ed-title') && $('#ed-title').value.trim()) || '현재 기사',
          text: [($('#ed-anchor') && $('#ed-anchor').value) || '', ($('#ed-body') && $('#ed-body').value) || '']
            .filter(x => String(x).trim()).join('\n'),
        }];
      },
      getStartIndex: () => 0,
      emptyMessage: '읽을 앵커 멘트·본문이 없습니다.',
      onError: (msg) => toast(msg),
    });
    if (btn) btn.addEventListener('click', (e) => {
      e.preventDefault(); e.stopPropagation();
      bar.classList.remove('hidden');
      S.ttsEditor.toggle();
    });
  }

  function scheduleCueRealtime(ev) {
    clearTimeout(S.evTimer);
    S.evTimer = setTimeout(guard(async () => {
      if (!S.me) return;
      if (ev && ev.type === 'cue_change' && ev.date && ev.news && S.cue && ev.date === S.cue.date
          && ev.news === S.cue.news_id && Number(ev.rev || 0) <= Number(S.cue.rev || 0)) return;
      const prevSeq = S.lastBreakingSeq || '';
      await loadCue();
      const be = (S.cue && S.cue.breaking_event) || {};
      const seq = String(be.seq || '');
      if (seq && seq !== prevSeq) {
        S.lastBreakingSeq = seq;
        const act = String(be.action || '');
        const label = act === 'breaking_replace' ? '큐시트 긴급 변경' : (act === 'breaking_clear' ? '속보 해제됨' : '속보 반영됨');
        showLiveToast(act === 'breaking_clear' ? 'clear' : (act === 'breaking_replace' ? 'general' : 'breaking'), label, be.title || '');
      } else if (ev && ev.type === 'cue_change' && String(ev.action || '').indexOf('breaking') === 0) {
        const act = String(ev.action);
        const label = act === 'breaking_replace' ? '큐시트 긴급 변경' : (act === 'breaking_clear' ? '속보 해제됨' : '속보 반영됨');
        showLiveToast(act === 'breaking_clear' ? 'clear' : (act === 'breaking_replace' ? 'general' : 'breaking'), label, ev.title || '');
      }
    }), 120);
  }

  function onRealtimeEvent(ev) {
    if (!ev || !ev.type || !S.me) return;
    if (ev.type === 'cue_change') {
      const act = String(ev.action || '');
      const isBreaking = act.indexOf('breaking') === 0;
      const sameCue = (!ev.date || ev.date === S.cueDate) && (!ev.news || ev.news === currentNews());
      if (isBreaking) {
        if (sameCue && S.view === 'cuesheet') { scheduleCueRealtime(ev); return; }
        const label = act === 'breaking_replace' ? '큐시트 긴급 변경' : (act === 'breaking_clear' ? '속보 해제됨' : '속보 반영됨');
        showLiveToast(act === 'breaking_clear' ? 'clear' : (act === 'breaking_replace' ? 'general' : 'breaking'), label, ev.title || '');
        if (S.view === 'cgrequests') loadCgRequests();
        return;
      }
      if (sameCue && S.view === 'cuesheet') scheduleCueRealtime(ev);
      if (S.view === 'cghome') {
        clearTimeout(S.cghTimer);
        S.cghTimer = setTimeout(guard(async () => { if (S.me && S.view === 'cghome') await loadCgHome(); }), 300);
      }
      return;
    }
    if (ev.type === 'cg_change') {
      if (S.view === 'cgrequests') loadCgRequests();
      if (S.view === 'cghome') loadCgHome();
      return;
    }
    if (ev.type === 'change') {
      if (S.view === 'cuesheet') scheduleCueRealtime(ev);
      else if (S.view === 'cghome') loadCgHome();
      else if (S.view === 'cgrequests') loadCgRequests();
      else if (S.view === 'articles') loadArticles();
      else if (S.view === 'notices') loadNotices();
      else if (S.view === 'planning') loadPlan();
      else if (S.view === 'inbox') loadInbox();
      return;
    }
    if (ev.type === 'notify_change') { loadNotifications(true); return; }
    if (ev.type === 'article_change' && S.view === 'articles') { loadArticles(); return; }
    if (ev.type === 'notice_change' && S.view === 'notices') loadNotices();
  }

  function initRealtime() {
    if (S.evUnsub || !window.NDEvents) return;
    S.evUnsub = NDEvents.subscribe(onRealtimeEvent);
    updateLiveChip();
  }

  /* ── 속보 삽입 · 온에어 긴급 교체 모달 ── */
  function brkModeUi() {
    const mode = S.brk.mode;
    $$('#breaking-modal [data-brk-mode]').forEach(b => b.classList.toggle('on', b.dataset.brkMode === mode));
    $$('#breaking-modal [data-brk-src]').forEach(b => b.classList.toggle('on', b.dataset.brkSrc === S.brk.src));
    const posWrap = $('#brk-pos-wrap'); const tgtWrap = $('#brk-target-wrap');
    if (posWrap) posWrap.classList.toggle('hidden', mode === 'replace');
    if (tgtWrap) tgtWrap.classList.toggle('hidden', mode !== 'replace');
    const inp = $('#brk-instant'); const art = $('#brk-article');
    if (inp) inp.classList.toggle('hidden', S.brk.src !== 'instant');
    if (art) art.classList.toggle('hidden', S.brk.src !== 'article');
    const submit = $('#brk-submit');
    if (submit) submit.textContent = mode === 'replace' ? '⚡ 온에어 긴급 교체' : '🚨 속보 삽입';
    const hint = $('#brk-hint');
    if (hint) hint.textContent = mode === 'replace'
      ? '선택한 기존 행을 속보로 즉시 바꿔치기합니다. 큐시트·프롬프터·태블릿 뷰어·CG 의뢰 보드에 1초 안에 전파됩니다.'
      : '반영하면 프롬프터 · 태블릿 뷰어 · CG 의뢰 보드에 1초 안에 🚨 속보가 전파됩니다.';
  }

  function updateBrkEst() {
    const el = $('#brk-est');
    if (!el) return;
    const cps = cueReadCps();
    const text = (($('#brk-anchor') && $('#brk-anchor').value) || '') + (($('#brk-body') && $('#brk-body').value) || '');
    const chars = text.replace(/\s/g, '').length;
    const sec = chars ? Math.max(1, Math.ceil(chars / cps)) : 0;
    el.textContent = `예상 낭독 ${mmss(sec)} · ${chars.toLocaleString()}자 (${Math.round(cps * 60)}자/분)`;
  }

  function renderBrkArticles() {
    const box = $('#brk-article-list');
    if (!box) return;
    const list = S.brk.articles || [];
    if (!list.length) { box.innerHTML = '<p class="hint tiny" style="padding:10px">선택할 수 있는 기사가 없습니다. 검색어나 상태를 바꿔 보세요.</p>'; return; }
    box.innerHTML = list.map(a => `<button type="button" class="brk-art${a.id === S.brk.articleId ? ' on' : ''}" data-brk-art="${esc(a.id)}">
        <span class="badge ${esc(a.badge || '–')}">${esc(a.badge || '–')}</span>
        <b class="grow">${esc(a.title || '')}</b>
        <span>${esc(a.author || '')} · ${esc(a.duration_text || mmss(a.duration_sec || 0))}${a.breaking ? ' · 속보' : ''}</span>
      </button>`).join('');
    const hint = $('#brk-article-pick');
    const picked = list.find(x => x.id === S.brk.articleId);
    if (hint) hint.textContent = picked ? `선택됨 · ${picked.title} (${picked.duration_text || ''})` : '기사를 선택하면 속보로 큐시트에 반영됩니다.';
  }

  const loadBrkArticles = guard(async () => {
    const params = { q: S.brk.q || '' };
    if (S.brk.status) params.status = S.brk.status;
    let list = [];
    try { list = await API.listArticles(params); } catch (e) { list = []; }
    S.brk.articles = list || [];
    renderBrkArticles();
  });

  function renderBrkTargets() {
    const sel = $('#brk-target');
    if (!sel) return;
    const items = (S.cue && S.cue.items) || [];
    sel.innerHTML = items.map(it => `<option value="${esc(it.id)}">No.${String(it.order).padStart(2, '0')} · ${esc(it.title || '')} (${esc(mmss(it.duration_sec || 0))})</option>`).join('');
    const pick = items.find(x => x.id === S.selItemId) || items[0];
    if (pick) sel.value = pick.id;
  }

  function openBreakingModal(mode) {
    if (!isDesk()) return toast('속보 편성은 데스크만 할 수 있습니다.');
    S.brk.mode = mode === 'replace' ? 'replace' : 'insert';
    S.brk.src = 'instant'; S.brk.articleId = null; S.brk.article = null; S.brk.q = '';
    const q = $('#brk-q'); if (q) q.value = '';
    const st = $('#brk-status'); if (st) st.value = S.brk.status || 'approved';
    ['#brk-title-in', '#brk-anchor', '#brk-body'].forEach(sel => { const el = $(sel); if (el) el.value = ''; });
    const rd = $('#brk-read'); if (rd) rd.value = 'male';
    const pos = $('#brk-pos');
    if (pos) pos.value = 'top';
    renderBrkTargets();
    brkModeUi();
    updateBrkEst();
    $('#breaking-modal').classList.remove('hidden');
    setTimeout(() => { const el = $('#brk-title-in'); if (el) el.focus(); }, 40);
  }
  function closeBreakingModal() { $('#breaking-modal').classList.add('hidden'); }

  const submitBreaking = guard(async () => {
    if (!isDesk()) return toast('속보 편성은 데스크만 할 수 있습니다.');
    const mode = S.brk.mode === 'replace' ? 'replace' : 'insert';
    const payload = { action: mode };
    let title = '';
    if (S.brk.src === 'article') {
      if (!S.brk.articleId) return toast('속보로 넣을 기사를 선택하세요.');
      payload.article_id = S.brk.articleId;
      const a = (S.brk.articles || []).find(x => x.id === S.brk.articleId);
      title = a ? a.title : '';
    } else {
      const t = ($('#brk-title-in').value || '').trim();
      const anchor = ($('#brk-anchor').value || '').trim();
      const body = ($('#brk-body').value || '').trim();
      if (!t) return toast('속보 제목을 입력하세요.');
      if (!anchor && !body) return toast('속보 앵커 멘트를 입력하세요.');
      payload.title = t; payload.anchor = anchor; payload.body = body;
      payload.read = ($('#brk-read') || {}).value || 'male';
      title = t;
    }
    if (mode === 'replace') {
      const tid = ($('#brk-target') || {}).value || '';
      if (!tid) return toast('교체할 기존 행을 선택하세요.');
      payload.replace_item_id = tid;
    } else {
      const items = (S.cue && S.cue.items) || [];
      const pos = ($('#brk-pos') || {}).value || 'top';
      let idx = 0;
      if (pos === 'selected') { const i = items.findIndex(x => x.id === S.selItemId); idx = i >= 0 ? i : 0; }
      else if (pos === 'end') idx = items.length;
      payload.position = idx;
    }
    S.cue = await API.breakingCue(S.cueDate, currentNews(), payload);
    const be = S.cue.breaking_event || {};
    if (be.seq) S.lastBreakingSeq = be.seq;
    if (be.item_id) S.selItemId = be.item_id;
    closeBreakingModal();
    renderCue();
    await loadPicker();
    toast(mode === 'replace' ? '온에어 긴급 교체를 반영했습니다 · ' + (title || '속보') : '속보를 큐시트에 삽입했습니다 · ' + (title || '속보'));
  });

  function bindBreakingModal() {
    const modal = $('#breaking-modal');
    const openBtn = $('#cue-breaking-open');
    if (openBtn) openBtn.addEventListener('click', () => openBreakingModal('insert'));
    if (!modal) return;
    $('#brk-close').addEventListener('click', closeBreakingModal);
    $('#brk-cancel').addEventListener('click', closeBreakingModal);
    $('#brk-submit').addEventListener('click', submitBreaking);
    modal.addEventListener('click', (e) => { if (e.target === modal) closeBreakingModal(); });
    modal.addEventListener('click', (e) => {
      const m = e.target.closest('[data-brk-mode]');
      if (m) { S.brk.mode = m.dataset.brkMode; brkModeUi(); return; }
      const src = e.target.closest('[data-brk-src]');
      if (src) {
        S.brk.src = src.dataset.brkSrc; brkModeUi();
        if (S.brk.src === 'article' && !(S.brk.articles || []).length) loadBrkArticles();
        return;
      }
      const art = e.target.closest('[data-brk-art]');
      if (art) {
        S.brk.articleId = art.dataset.brkArt;
        renderBrkArticles();
      }
    });
    const q = $('#brk-q');
    if (q) q.addEventListener('input', debounce(() => { S.brk.q = q.value.trim(); loadBrkArticles(); }, 220));
    const st = $('#brk-status');
    if (st) st.addEventListener('change', () => { S.brk.status = st.value; loadBrkArticles(); });
    const brkEstDebounced = debounce(updateBrkEst, 120);
    ['#brk-anchor', '#brk-body'].forEach(sel => { const el = $(sel); if (el) el.addEventListener('input', brkEstDebounced); });
    const banner = $('#cue-breaking-banner');
    if (banner) banner.addEventListener('click', (e) => { if (e.target.closest('[data-brk-clear]')) clearBreakingAll(); });
  }

  /* ─────────────────────────── v2.1 사진 첨부 · CG 작업 의뢰 · 알림함 ─────────────────────────── */
  function attUrl(a) {
    const u = (a && (a.url || a.data_url)) || '';
    if (!u) return '';
    if (u.indexOf('/api/') === 0) {
      const tok = (API && API.token) || '';
      return u + (u.indexOf('?') >= 0 ? '&' : '?') + 'token=' + encodeURIComponent(tok);
    }
    return u;
  }

  function pvAttachmentsHtml(atts, emptyText) {
    const list = Array.isArray(atts) ? atts : [];
    if (!list.length) return `<p class="hint tiny">${esc(emptyText || '첨부된 사진이 없습니다.')}</p>`;
    return `<div class="pv-atts">${list.map((a, i) => `
      <figure class="pv-att">
        <button type="button" class="pv-att-btn" data-att-view="${esc(attUrl(a))}" data-att-cap="${esc(a.caption || '')}" title="누르면 원본 크기로 봅니다">
          <img src="${esc(attUrl(a))}" alt="${esc(a.caption || a.filename || ('사진 ' + (i + 1)))}" loading="lazy">
        </button>
        ${a.caption ? `<figcaption>${esc(a.caption)}</figcaption>` : ''}
      </figure>`).join('')}</div>`;
  }

  function openAttViewer(src, cap) {
    const v = $('#att-viewer');
    if (!v) return;
    $('#att-viewer-img').src = src || '';
    $('#att-viewer-img').alt = cap || '첨부 사진';
    $('#att-viewer-cap').textContent = cap || '';
    v.classList.remove('hidden');
  }

  function bindAttViewer() {
    document.addEventListener('click', (e) => {
      const b = e.target.closest('[data-att-view]');
      if (b) { openAttViewer(b.dataset.attView, b.dataset.attCap || ''); return; }
      if (e.target.closest('#att-viewer-close') || e.target.id === 'att-viewer') {
        const v = $('#att-viewer'); if (v) v.classList.add('hidden');
      }
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { const v = $('#att-viewer'); if (v) v.classList.add('hidden'); }
    });
  }

  /* ── 기사 편집기 안의 사진 첨부 UI ── */
  function renderEditorAttachments() {
    const grid = $('#ed-att-grid');
    const cnt = $('#ed-att-count');
    const list = S.edAttachments || [];
    if (cnt) cnt.textContent = list.length + '/20';
    const topCnt = $('#ed-att-top-count');
    if (topCnt) topCnt.textContent = list.length ? String(list.length) : '';
    if (!grid) return;
    if (!list.length) {
      grid.innerHTML = '<p class="hint tiny">올린 사진이 없습니다. [사진 선택]을 누르거나 여기로 끌어다 놓으세요.</p>';
      return;
    }
    grid.innerHTML = list.map((a, i) => `
      <div class="att-card" data-att-id="${esc(a.id)}">
        <button type="button" class="att-thumb" data-att-view="${esc(attUrl(a))}" data-att-cap="${esc(a.caption || '')}" title="원본 크기로 보기">
          <img src="${esc(attUrl(a))}" alt="${esc(a.filename || ('사진 ' + (i + 1)))} " loading="lazy">
        </button>
        <div class="att-meta">
          <span class="att-name" title="${esc(a.filename || '')}">${esc(a.filename || '사진')}</span>
          <span class="hint tiny">${Math.max(1, Math.round((a.size || 0) / 1024))}KB</span>
          <button type="button" class="btn tiny ghost att-del" data-att-del="${esc(a.id)}" title="사진 빼기">✕</button>
        </div>
        <input type="text" class="att-cap" data-att-cap-input="${esc(a.id)}" value="${esc(a.caption || '')}" placeholder="사진 설명(캡션)" maxlength="300">
      </div>`).join('');
  }

  function renderEditorPreviewAtts() {
    const box = $('#edpv-atts');
    const cnt = $('#edpv-attcount');
    const list = S.edAttachments || [];
    if (cnt) cnt.textContent = list.length;
    if (!box) return;
    box.innerHTML = list.length ? list.map((a, i) => `
      <figure class="pv-att">
        <button type="button" class="pv-att-btn" data-att-view="${esc(attUrl(a))}" data-att-cap="${esc(a.caption || '')}">
          <img src="${esc(attUrl(a))}" alt="${esc(a.caption || a.filename || ('사진 ' + (i + 1)))}" loading="lazy">
        </button>
        ${a.caption ? `<figcaption>${esc(a.caption)}</figcaption>` : ''}
      </figure>`).join('') : '<span class="hint tiny">올린 사진이 없습니다.</span>';
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const rd = new FileReader();
      rd.onload = () => {
        const s = String(rd.result || '');
        const i = s.indexOf(',');
        resolve(i >= 0 ? s.slice(i + 1) : s);
      };
      rd.onerror = () => reject(new Error('파일을 읽지 못했습니다.'));
      rd.readAsDataURL(file);
    });
  }

  const uploadEditorFiles = guard(async (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    if (S.edAttBusy) return toast('사진을 올리는 중입니다. 잠시만 기다려 주세요.');
    const allowed = ['image/jpeg', 'image/png', 'image/webp', 'image/gif'];
    const exts = /\.(jpe?g|png|webp|gif)$/i;
    const remain = 20 - (S.edAttachments || []).length;
    if (remain <= 0) return toast('사진은 기사당 최대 20장까지 첨부할 수 있습니다.');
    const picked = [];
    files.forEach(f => {
      if (!(allowed.includes(f.type) || exts.test(f.name))) { toast('JPG·PNG·WEBP·GIF 이미지만 첨부할 수 있습니다: ' + f.name); return; }
      if (f.size > 15 * 1024 * 1024) { toast('사진 한 장은 15MB 이하만 첨부할 수 있습니다: ' + f.name); return; }
      picked.push(f);
    });
    if (!picked.length) return;
    if (picked.length > remain) toast('사진은 최대 20장까지라 ' + remain + '장만 올렸습니다.');
    const take = picked.slice(0, remain);
    const stateEl = $('#ed-att-state');
    S.edAttBusy = true;
    let ok = 0;
    try {
      for (let i = 0; i < take.length; i++) {
        const f = take[i];
        if (stateEl) stateEl.textContent = '올리는 중… ' + (i + 1) + '/' + take.length;
        const b64 = await readFileAsBase64(f);
        const meta = await API.uploadAttachment({
          filename: f.name, mime: f.type || '', data_base64: b64,
          article_id: (S.editing && !S.edNew && S.editing.id) ? S.editing.id : undefined,
        });
        S.edAttachments.push({ ...meta, caption: meta.caption || '' });
        ok++;
        renderEditorAttachments();
        renderEditorPreviewAtts();
        renderEditorPreview();
      }
    } finally {
      S.edAttBusy = false;
      if (stateEl) stateEl.textContent = '';
    }
    if (ok) toast(ok + '장의 사진을 첨부했습니다. 저장하면 기사에 함께 보관됩니다.');
  });

  function bindEditorAttachments() {
    const field = $('#ed-attach-field');
    const drop = $('#ed-att-drop');
    const input = $('#ed-att-input');
    const pick = $('#ed-att-pick');
    if (pick && input) pick.addEventListener('click', () => input.click());
    const topPick = $('#ed-att-top');
    if (topPick && input) topPick.addEventListener('click', () => input.click());
    if (input) input.addEventListener('change', () => { const files = input.files; uploadEditorFiles(files); input.value = ''; });
    if (field) {
      ['dragenter', 'dragover'].forEach(ev => field.addEventListener(ev, (e) => {
        if (!e.dataTransfer || Array.from(e.dataTransfer.types || []).indexOf('Files') < 0) return;
        e.preventDefault(); e.stopPropagation(); field.classList.add('drag');
      }));
      ['dragleave', 'dragend'].forEach(ev => field.addEventListener(ev, () => field.classList.remove('drag')));
      field.addEventListener('drop', (e) => {
        if (!e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
        e.preventDefault(); e.stopPropagation(); field.classList.remove('drag');
        uploadEditorFiles(e.dataTransfer.files);
      });
    }
    const attCapPreview = debounce(() => { renderEditorPreviewAtts(); updateSavedIndicators(); }, 180);
    document.addEventListener('input', (e) => {
      const inp = e.target.closest('[data-att-cap-input]');
      if (!inp || !$('#editor') || $('#editor').classList.contains('hidden')) return;
      const a = (S.edAttachments || []).find(x => x.id === inp.dataset.attCapInput);
      if (!a) return;
      a.caption = inp.value.slice(0, 300);
      const card = inp.closest('.att-card');
      const th = card && card.querySelector('.att-thumb');
      if (th) th.dataset.attCap = a.caption;   // 확대 보기 캡션을 바로 맞춘다(입력 중 재렌더 없이)
      attCapPreview();
    });
    document.addEventListener('click', guard(async (e) => {
      const del = e.target.closest('[data-att-del]');
      if (!del || !$('#editor') || $('#editor').classList.contains('hidden')) return;
      const id = del.dataset.attDel;
      const idx = (S.edAttachments || []).findIndex(x => x.id === id);
      if (idx < 0) return;
      S.edAttachments.splice(idx, 1);
      renderEditorAttachments(); renderEditorPreviewAtts(); renderEditorPreview();
      toast('사진을 뺐습니다. 저장하면 기사에서 빠집니다.');
    }));
  }

  /* ── CG 진행 배지 (기사 상세·미리보기·편집기) ── */
  function cgBadgeHtml(reqs) {
    const list = Array.isArray(reqs) ? reqs : [];
    if (!list.length) return '';
    const cnt = { '요청': 0, '작업중': 0, '완료': 0, '확인': 0 };
    list.forEach(r => { const st = normCgStatus(r.status); cnt[st] = (cnt[st] || 0) + 1; });
    const parts = [];
    if (cnt['요청']) parts.push(['cg-req', 'CG 요청 ' + cnt['요청']]);
    if (cnt['작업중']) parts.push(['cg-work', 'CG 작업중 ' + cnt['작업중']]);
    if (cnt['완료']) parts.push(['cg-done', 'CG 완료 ' + cnt['완료']]);
    if (cnt['확인']) parts.push(['cg-confirm', 'CG 확인 ' + cnt['확인']]);
    return parts.map(([cls, text]) => `<span class="chip cg-badge ${cls}" title="CG 작업 의뢰 진행">${esc(text)}</span>`).join(' ');
  }

  async function loadCgForArticle(articleId) {
    if (!articleId || !API.listCgRequests) return [];
    try {
      const r = await API.listCgRequests({ article_id: articleId });
      S.cgByArticle[articleId] = (r && r.requests) || [];
    } catch (e) {
      if (!S.cgByArticle[articleId]) S.cgByArticle[articleId] = [];
    }
    return S.cgByArticle[articleId];
  }

  async function refreshEditorCgBadge(articleId) {
    const el = $('#ed-cg-badge');
    if (!el) return;
    if (!articleId) { el.classList.add('hidden'); el.innerHTML = ''; return; }
    const reqs = await loadCgForArticle(articleId);
    const html = cgBadgeHtml(reqs);
    if (html) { el.innerHTML = html; el.classList.remove('hidden'); }
    else { el.classList.add('hidden'); el.innerHTML = ''; }
  }

  /* ── CG 의뢰 보드 ── */
  // v2.2 — 요청 → 작업중 → 완료 → 확인 (옛 '제작중'·'보류'는 normCgStatus 로 읽는다)
  const CG_STATUS_CLS = { '요청': 'cg-req', '작업중': 'cg-work', '완료': 'cg-done', '확인': 'cg-confirm' };

  async function loadCgRequests() {
    if (!API.listCgRequests || !can('cg.view')) return;
    try {
      const r = await API.listCgRequests(S.cgFilter);
      S.cg = (r && r.requests) || [];
      S.cgCounts = (r && r.counts) || S.cgCounts;
    } catch (e) { S.cg = []; }
    renderCgBoard();
  }

  function cgStatusButtons(r, opts) {
    // opts: {prefix:'data-cg-status-set'|'data-cgh-status', idAttr:'data-cg-id'}
    const st = normCgStatus(r.status);
    const prefix = (opts && opts.prefix) || 'data-cg-status-set';
    const idAttr = (opts && opts.idAttr) || 'data-cg-id';
    const canManage = can('cg.manage'), canWork = can('cg.work');
    const myId = (S.me || {}).id || '', myName = (S.me || {}).name || '';
    const isOwner = !!((r.requester_id && myId === r.requester_id) || (!r.requester_id && myName === r.requester));
    const out = [];
    const btn = (status, cls, label, title) => `<button type="button" class="btn tiny ${cls}" ${prefix}="${status}" ${idAttr}="${esc(r.id)}"${title ? ` title="${escAttr(title)}"` : ''}>${label}</button>`;
    if (canWork || canManage) {
      if (st === '요청') out.push(btn('작업중', 'primary', '작업 시작', 'CG 작업을 시작합니다 — 기자에게 작업 시작 알림'));
      if (st === '작업중') out.push(btn('완료', 'ok', '완료 처리', '작업 완료 — 요청자·뉴스 PD·데스크에 완료 알림'));
      if (st === '완료') out.push(btn('작업중', 'ghost', '작업중으로', '다시 작업중으로 되돌리기'));
    }
    if (st === '완료' && (isOwner || canManage)) out.push(btn('확인', 'ok', '확인', '완료된 CG 작업을 요청자가 확인합니다 — CG실에 확인 알림'));
    if (st === '확인' && (canWork || canManage)) out.push(btn('작업중', 'ghost', '재작업', '확인된 의뢰를 다시 작업중으로'));
    if ((isOwner || canManage) && (st === '완료' || st === '확인')) out.push(btn('요청', 'ghost', '재요청', '요청 상태로 되돌리기'));
    return out;
  }

  function renderCgBoard() {
    const counts = S.cgCounts || {};
    const setT = (id, v) => { const el = $(id); if (el) el.textContent = String(v || 0); };
    setT('#cg-count-all', counts.all); setT('#cg-count-req', counts['요청']);
    setT('#cg-count-work', counts['작업중']); setT('#cg-count-done', counts['완료']);
    setT('#cg-count-confirm', counts['확인']);
    $$('#cg-status-chips [data-cg-status]').forEach(b => b.classList.toggle('on', (b.dataset.cgStatus || '') === (S.cgFilter.status || '')));
    const list = $('#cg-list'); const empty = $('#cg-empty');
    if (!list) return;
    const canManage = can('cg.manage'), canWork = can('cg.work'), canCreate = can('cg.create');
    const myId = (S.me || {}).id || '';
    if (!S.cg.length) { list.innerHTML = ''; if (empty) empty.classList.remove('hidden'); return; }
    if (empty) empty.classList.add('hidden');
    list.innerHTML = S.cg.map(r => {
      const st = normCgStatus(r.status);
      const isOwner = !!((r.requester_id && myId === r.requester_id) || (!r.requester_id && (S.me || {}).name === r.requester));
      const statusBtns = cgStatusButtons(r);
      const canEdit = canManage || (canCreate && isOwner && st !== '완료' && st !== '확인');
      const canNote = canManage || canWork || isOwner;
      const metaParts = [];
      if (r.air_date) metaParts.push(`방송일 <b>${esc(r.air_date)}</b>`);
      if (r.news_name) metaParts.push(esc(r.news_name));
      if (r.deadline) metaParts.push(`마감 <b>${esc(r.deadline)}</b>`);
      metaParts.push(`요청자 <b>${esc(r.requester || '–')}</b>`);
      metaParts.push(`담당 <b>${esc(r.assignee || '미지정')}</b>`);
      if (r.news_pd) metaParts.push(`PD ${esc(r.news_pd)}`);
      const refs = (r.attachments || []).length
        ? `<div class="cg-sec"><span class="cg-sec-h">참고 첨부 ${(r.attachments || []).length}</span>${pvAttachmentsHtml(r.attachments, '')}</div>` : '';
      const results = (r.result_files || []).length
        ? `<div class="cg-sec"><span class="cg-sec-h">완료 파일 ${(r.result_files || []).length}</span>${pvAttachmentsHtml(r.result_files, '')}</div>` : '';
      const revLog = Array.isArray(r.revision_log) ? r.revision_log : [];
      const revHtml = (r.revision_note || revLog.length)
        ? `<div class="cg-result cg-revnote"><span class="cg-sec-h">수정 메모${revLog.length > 1 ? ' · ' + revLog.length + '건' : ''}</span>
            ${r.revision_note ? `<div>${esc(r.revision_note)}</div>` : ''}
            ${revLog.length > 1 ? `<details class="cg-revlog"><summary>주고받은 메모 ${revLog.length}건</summary>${revLog.map(x => `<div class="cg-revline"><b>${esc(x.by || '')}</b> <i>${x.role === 'requester' ? '요청자' : 'CG'}</i> ${esc(x.text || '')} <span class="muted">${esc(hhmm(x.at))}</span></div>`).join('')}</details>` : ''}
          </div>` : '';
      return `<article class="cg-card${S.cgHighlight === r.id ? ' hl' : ''}" data-cg-id="${esc(r.id)}">
        <div class="cg-top">
          <span class="chip cg-type">${esc(r.type || '기타')}</span>
          <span class="chip cg-badge ${esc(CG_STATUS_CLS[st] || '')}">${esc(st)}</span>
          <span class="cg-title">${esc(r.title || '')}</span>
          <span class="cg-when">${esc(hhmm(r.updated_at))}</span>
        </div>
        <div class="cg-meta">${metaParts.join(' <i>·</i> ')}</div>
        ${r.article_id ? `<div class="cg-art"><button type="button" class="btn tiny ghost" data-cg-article="${esc(r.article_id)}" ${(can('articles.view') || can('article.create')) ? '' : 'disabled title="기사 보기 권한이 없습니다"'}><svg class="ic"><use href="#i-doc"/></svg>원본 기사 열기: ${esc(r.article_title || r.article_id)}</button></div>` : ''}
        ${r.body ? `<div class="cg-body">${esc(r.body)}</div>` : ''}
        ${cgItemsHtml(r.items)}
        ${revHtml}
        ${refs}
        ${r.result_note ? `<div class="cg-result"><span class="cg-sec-h">결과 메모</span><div>${esc(r.result_note)}</div></div>` : ''}
        ${results}
        <div class="cg-foot"><div class="cg-actions">${statusBtns.join('')}
          ${canNote ? `<button type="button" class="btn tiny soft" data-cg-note="${esc(r.id)}" title="수정 요청 메모 · 답메모 (양방향)">수정 메모</button>` : ''}
          ${canEdit ? `<button type="button" class="btn tiny" data-cg-edit="${esc(r.id)}">수정 의뢰</button>` : ''}
          ${canManage ? `<button type="button" class="btn tiny ghost" data-cg-del="${esc(r.id)}">삭제</button>` : ''}
        </div></div>
      </article>`;
    }).join('');
    if (S.cgHighlight) {
      const el = list.querySelector('[data-cg-id="' + S.cgHighlight + '"]');
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      setTimeout(() => { S.cgHighlight = null; }, 3000);
    }
  }

  const applyCgStatusChange = guard(async (id, status, opts) => {
    if (status === '완료' && !(opts && opts.confirmDone === false)) {
      const ok = await confirmBox('이 CG 의뢰를 [완료]로 바꿀까요?\n요청자·뉴스 PD·데스크에 완료 알림이 갑니다.', '완료');
      if (!ok) return;
    }
    await API.setCgStatus(id, status);
    toast('CG 의뢰 상태를 [' + status + '](으)로 바꿨습니다.');
    S.cgByArticle = {};
    if (S.view === 'cghome') await loadCgHome(true);
    if (S.view === 'cgrequests') await loadCgRequests();
    await loadNotifications(true);
  });

  function bindCgBoard() {
    const view = $('#view-cgrequests');
    if (!view) return;
    const q = $('#cg-q');
    if (q) q.addEventListener('input', debounce(() => { S.cgFilter.q = q.value.trim(); loadCgRequests(); }, 220));
    const ad = $('#cg-air-date');
    if (ad) ad.addEventListener('change', () => { S.cgFilter.air_date = ad.value || ''; loadCgRequests(); });
    const chips = $('#cg-status-chips');
    if (chips) chips.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-cg-status]');
      if (!b) return;
      S.cgFilter.status = b.dataset.cgStatus || '';
      loadCgRequests();
    });
    const ref = $('#cg-refresh'); if (ref) ref.addEventListener('click', () => loadCgRequests());
    const nw = $('#cg-new'); if (nw) nw.addEventListener('click', () => openCgModal(null));
    const list = $('#cg-list');
    if (!list) return;
    list.addEventListener('click', guard(async (e) => {
      const stBtn = e.target.closest('[data-cg-status-set]');
      if (stBtn) {
        await applyCgStatusChange(stBtn.dataset.cgId, stBtn.dataset.cgStatusSet, { confirmDone: true });
        return;
      }
      const noteBtn = e.target.closest('[data-cg-note]');
      if (noteBtn) { openCgNoteModal(noteBtn.dataset.cgNote); return; }
      const artBtn = e.target.closest('[data-cg-article]');
      if (artBtn) { switchView('articles'); openEditor(artBtn.dataset.cgArticle); return; }
      const editBtn = e.target.closest('[data-cg-edit]');
      if (editBtn) { const r = (S.cg || []).find(x => x.id === editBtn.dataset.cgEdit); if (r) openCgModal(r); return; }
      const delBtn = e.target.closest('[data-cg-del]');
      if (delBtn) {
        const ok = await confirmBox('이 CG 의뢰를 삭제할까요?', '삭제');
        if (!ok) return;
        await API.deleteCgRequest(delBtn.dataset.cgDel);
        toast('CG 의뢰를 삭제했습니다.');
        S.cgByArticle = {};
        await loadCgRequests();
      }
    }));
  }

  /* ── CG 작업 의뢰 작성/수정 모달 ── */
  async function fillArticlePickOptions(selectedId) {
    const pick = $('#cgm-article-pick');
    if (!pick) return;
    let arts = [];
    try { arts = API.listArticles ? await API.listArticles({}) : []; } catch (e) { arts = []; }
    S.cgPickArts = {};
    (arts || []).forEach(a => { S.cgPickArts[a.id] = a; });
    const opts = ['<option value="">— 연결 기사 선택 (선택) —</option>'];
    (arts || []).slice(0, 120).forEach(a => opts.push(`<option value="${esc(a.id)}">${esc(a.title)} · ${esc(a.author || '')} · ${esc(a.air_date || '')}</option>`));
    pick.innerHTML = opts.join('');
    if (selectedId) {
      if (!S.cgPickArts[selectedId] && S.cgModalArticle && S.cgModalArticle.id === selectedId) {
        pick.insertAdjacentHTML('beforeend', `<option value="${esc(selectedId)}">${esc(S.cgModalArticle.title || selectedId)}</option>`);
      }
      pick.value = selectedId;
    }
  }

  function renderCgmRefs() {
    const box = $('#cgm-ref-list');
    if (!box) return;
    const list = S.cgRefAtts || [];
    const cnt = $('#cgm-ref-count'); if (cnt) cnt.textContent = list.length;
    box.innerHTML = list.length ? list.map((a, i) => `
      <div class="att-card small">
        <button type="button" class="att-thumb" data-att-view="${esc(attUrl(a))}" data-att-cap="${esc(a.caption || '')}"><img src="${esc(attUrl(a))}" alt=""></button>
        <div class="att-meta"><span class="att-name">${esc(a.filename || '사진')}</span>
          <button type="button" class="btn tiny ghost" data-cgm-ref-del="${i}" title="참고 첨부에서 빼기">✕</button></div>
      </div>`).join('') : '<span class="hint tiny">참고 사진이 없습니다.</span>';
  }

  async function openCgModal(req) {
    if (!can('cg.create')) return toast('CG 작업을 의뢰할 권한이 없습니다.');
    const modal = $('#cg-modal');
    if (!modal) return;
    S.cgEditingId = req ? req.id : null;
    S.cgRefAtts = req ? (req.attachments || []).map(x => ({ ...x })) : [];
    S.cgItems = (req && Array.isArray(req.items)) ? JSON.parse(JSON.stringify(req.items)) : [];
    renderCgmTplChips();
    renderCgmItems();
    S.cgModalArticle = null;
    S.cgPickArts = {};
    $('#cg-modal-title').textContent = req ? 'CG 작업 의뢰 수정' : 'CG 작업 의뢰';
    $('#cgm-save').textContent = req ? '수정 저장' : '의뢰 보내기';
    $('#cgm-msg').textContent = '';
    const newsSel = $('#cgm-news');
    if (newsSel) newsSel.innerHTML = '<option value="">(선택 안 함)</option>'
      + (S.programs || []).map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
    $('#cgm-id').value = req ? req.id : '';
    $('#cgm-requester').value = req ? (req.requester || (S.me || {}).name || '') : ((S.me || {}).name || '');
    $('#cgm-assignee').value = req ? (req.assignee || '') : '';
    $('#cgm-title').value = req ? (req.title || '') : '';
    $('#cgm-type').value = req ? (req.type || '그래픽') : '그래픽';
    $('#cgm-air-date').value = req ? (req.air_date || '') : '';
    $('#cgm-news').value = req ? (req.news_id || '') : '';
    $('#cgm-deadline').value = req ? String(req.deadline || '').replace(' ', 'T').slice(0, 16) : '';
    $('#cgm-body').value = req ? (req.body || '') : '';
    $('#cgm-article-title').value = req ? (req.article_title || '') : '';
    if (req && req.article_id) {
      S.cgModalArticle = { id: req.article_id, title: req.article_title || '' };
      await fillArticlePickOptions(req.article_id);
    } else {
      await fillArticlePickOptions('');
    }
    renderCgmRefs();
    modal.classList.remove('hidden');
    setTimeout(() => { const t = $('#cgm-title'); if (t && !t.value) t.focus(); }, 40);
  }

  async function openCgModalForEditor() {
    if (!S.editing) return;
    if (!can('cg.create')) return toast('CG 작업을 의뢰할 권한이 없습니다.');
    if (S.edNew || !S.editing.id) return toast('기사를 먼저 저장한 뒤 CG 작업을 의뢰할 수 있습니다.');
    const a = S.editing;
    await openCgModal(null);
    const title = ($('#ed-title').value || a.title || '').trim();
    S.cgModalArticle = { id: a.id, title };
    $('#cgm-article-title').value = title;
    $('#cgm-title').value = title;
    $('#cgm-air-date').value = $('#ed-date').value || a.air_date || todayStr();
    if ($('#cgm-news') && currentNews()) $('#cgm-news').value = currentNews();
    const subs = ($('#ed-subtitles').value || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    const atts = (S.edAttachments || []).map(x => ({ ...x }));
    const lines = [];
    lines.push('[연결 기사] ' + title + ' (' + a.id + ')');
    if (subs.length) {
      lines.push('', '[자막·수퍼]');
      subs.forEach((s, i) => lines.push((i + 1) + '. ' + s));
    }
    if (atts.length) {
      lines.push('', '[첨부 사진 ' + atts.length + '장]');
      atts.forEach((x, i) => lines.push('- ' + (x.filename || ('사진 ' + (i + 1))) + (x.caption ? ' — ' + x.caption : '')));
    }
    $('#cgm-body').value = '요청 내용을 적어 주세요.\n\n' + lines.join('\n');
    S.cgRefAtts = atts.map(x => ({ ...x }));
    await fillArticlePickOptions(a.id);
    renderCgmRefs();
    setTimeout(() => { const b = $('#cgm-body'); if (b) b.focus(); }, 60);
  }

  /* v2.2 — 기사 데이터로 CG 의뢰 모달 사전 채움(제목·기자·방송일·본문 발췌·자막·첨부) */
  function bodyExcerptOf(art, maxLen) {
    const body = String((art && art.body) || '').replace(/\s+/g, ' ').trim();
    const anchor = String((art && art.anchor) || '').replace(/\s+/g, ' ').trim();
    const src = body || anchor;
    if (!src) return '';
    const n = Number(maxLen) || 280;
    return src.length > n ? src.slice(0, n).trim() + '…' : src;
  }

  async function openCgModalForArticleData(a) {
    if (!can('cg.create')) return toast('CG 작업을 의뢰할 권한이 없습니다.');
    if (!a) return;
    let art = a;
    if (!art.body && !art.anchor && art.id && API.getArticle) {
      try { art = Object.assign({}, a, await API.getArticle(a.id)); } catch (e) { /* 요약만으로 진행 */ }
    } else if (art.id && !art.attachments && API.getArticle) {
      // 목록 요약은 attachments·subtitles 본문이 없을 수 있다 → 원본을 한 번 읽어 발췌를 채운다
      try { art = Object.assign({}, await API.getArticle(a.id), a); } catch (e) { /* 무시 */ }
    }
    await openCgModal(null);
    const title = String(art.title || '').trim();
    const aid = art.id || '';
    S.cgModalArticle = aid ? { id: aid, title } : null;
    $('#cgm-article-title').value = title;
    $('#cgm-title').value = title;
    $('#cgm-air-date').value = art.air_date || todayStr();
    if ($('#cgm-requester')) $('#cgm-requester').value = art.author || (S.me || {}).name || '';
    if ($('#cgm-news') && currentNews()) $('#cgm-news').value = currentNews();
    const subs = Array.isArray(art.subtitles) ? art.subtitles.map(String)
      : String(art.subtitles || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    const atts = Array.isArray(art.attachments) ? art.attachments.map(x => ({ ...x })) : [];
    const lines = [];
    lines.push('[연결 기사] ' + title + (aid ? ' (' + aid + ')' : ''));
    if (art.author) lines.push('기자: ' + art.author + (art.air_date ? ' · 방송일 ' + art.air_date : ''));
    const ex = bodyExcerptOf(art, 300);
    if (ex) lines.push('', '[본문 발췌]', ex);
    if (subs.length) { lines.push('', '[자막·수퍼]'); subs.forEach((s, i) => lines.push((i + 1) + '. ' + s)); }
    if (atts.length) {
      lines.push('', '[첨부 사진 ' + atts.length + '장]');
      atts.forEach((x, i) => lines.push('- ' + (x.filename || ('사진 ' + (i + 1))) + (x.caption ? ' — ' + x.caption : '')));
    }
    $('#cgm-body').value = '요청 내용을 적어 주세요.\n\n' + lines.join('\n');
    S.cgRefAtts = atts;
    if (aid) await fillArticlePickOptions(aid);
    renderCgmRefs();
    setTimeout(() => { const b = $('#cgm-body'); if (b) b.focus(); }, 60);
  }

  /* ── v2.2 — 기사 저장·송고 직후 원클릭 CG 의뢰 알림(비차단 토스트) ── */
  function cgPromptMutedToday() {
    try { return localStorage.getItem('nd.cg.promptMuted') === todayStr(); } catch (e) { return false; }
  }
  function hideCgPromptToast() {
    const el = $('#cg-prompt-toast');
    if (el) el.classList.add('hidden');
    if (S.cgPrompt.timer) { clearTimeout(S.cgPrompt.timer); S.cgPrompt.timer = null; }
  }
  function showCgPromptToast(article) {
    if (!article || !can('cg.create') || cgPromptMutedToday()) return;
    const el = $('#cg-prompt-toast');
    if (!el) return;
    S.cgPrompt.article = article;
    const sub = $('#cgp-sub');
    if (sub) sub.textContent = '「' + String(article.title || '').slice(0, 40) + '」 · 제목·기자·방송일·본문 발췌가 채워진 CG 의뢰서를 바로 보낼 수 있습니다.';
    el.classList.remove('hidden');
    if (S.cgPrompt.timer) clearTimeout(S.cgPrompt.timer);
    S.cgPrompt.timer = setTimeout(() => { hideCgPromptToast(); }, 15000);
  }
  function bindCgPromptToast() {
    const el = $('#cg-prompt-toast');
    if (!el) return;
    const send = $('#cgp-send');
    if (send) send.addEventListener('click', guard(async () => {
      const art = S.cgPrompt.article;
      hideCgPromptToast();
      if (art) await openCgModalForArticleData(art);
    }));
    const skip = $('#cgp-skip');
    if (skip) skip.addEventListener('click', () => hideCgPromptToast());
    const mute = $('#cgp-mute');
    if (mute) mute.addEventListener('click', () => {
      try { localStorage.setItem('nd.cg.promptMuted', todayStr()); } catch (e) { /* 무시 */ }
      hideCgPromptToast();
      toast('오늘은 CG 의뢰 알림을 다시 묻지 않습니다.');
    });
  }

  /* ── v2.2 — CG 수정 요청 메모(양방향) 모달 ── */
  function openCgNoteModal(id) {
    const r = (S.cg || []).concat(S.cgHome.requests || []).find(x => x.id === id);
    if (!r) return toast('CG 의뢰를 찾을 수 없습니다.');
    const myName = (S.me || {}).name || '', myId = (S.me || {}).id || '';
    const isOwner = !!((r.requester_id && myId === r.requester_id) || (!r.requester_id && myName === r.requester));
    const requesterSide = isOwner && !(can('cg.work') || can('cg.manage'));
    S.cgNote = { id, requesterSide };
    const modal = $('#cg-note-modal');
    if (!modal) return;
    const st = normCgStatus(r.status);
    $('#cgn-title').textContent = requesterSide ? 'CG 수정 요청 메모' : 'CG 답메모';
    $('#cgn-sub').textContent = (r.type || 'CG') + ' · ' + String(r.title || '').slice(0, 40) + ' · ' + st;
    $('#cgn-hint').textContent = requesterSide
      ? ((st === '완료' || st === '확인')
        ? '완료·확인된 의뢰에 수정 메모를 보내면 [요청]으로 올라가 CG실에 재의뢰 알림이 갑니다.'
        : '수정할 내용을 적어 주세요. CG실에 수정 의뢰 알림이 갑니다.')
      : '요청자에게 전달할 답메모를 적어 주세요.';
    $('#cgn-text').value = '';
    modal.classList.remove('hidden');
    setTimeout(() => { const t = $('#cgn-text'); if (t) t.focus(); }, 40);
  }
  function closeCgNoteModal() {
    const m = $('#cg-note-modal'); if (m) m.classList.add('hidden');
    S.cgNote = { id: null, requesterSide: false };
  }
  function bindCgNoteModal() {
    const modal = $('#cg-note-modal');
    if (!modal) return;
    $('#cgn-close').addEventListener('click', closeCgNoteModal);
    $('#cgn-cancel').addEventListener('click', closeCgNoteModal);
    modal.addEventListener('click', (e) => { if (e.target === modal) closeCgNoteModal(); });
    $('#cgn-save').addEventListener('click', guard(async () => {
      const id = S.cgNote.id; if (!id) return;
      const side = S.cgNote.requesterSide;
      const text = ($('#cgn-text').value || '').trim();
      if (!text) return toast('메모 내용을 입력하세요.');
      await API.updateCgRequest(id, { revision_note: text });
      closeCgNoteModal();
      toast(side ? '수정 요청 메모를 보냈습니다.' : 'CG 답메모를 보냈습니다.');
      S.cgByArticle = {};
      if (S.view === 'cghome') await loadCgHome(true);
      if (S.view === 'cgrequests') await loadCgRequests();
      await loadNotifications(true);
    }));
  }

  /* ── v2.2 — CG 담당자 전용 첫 화면(CG 홈 대시보드) ──
     KPI 4칸(신규 요청·작업중·완료·방송 임박) + 왼쪽 작업 의뢰 큐(1클릭 작업 시작/완료/수정 메모)
     + 오른쪽 오늘 방송 큐시트 요약(읽기 전용, CG 의뢰 배지 · 항목을 누르면 연결 의뢰를 큐에서 연다) */
  const CGH_FILTER_LABELS = { '': '전체', new: '신규 요청', working: '작업중', done: '완료', today: '방송 임박(오늘)' };
  function cgTodayStr() { return todayStr(); }
  function cghSortRequests(list) {
    const today = cgTodayStr();
    const order = { '요청': 0, '작업중': 1, '완료': 2, '확인': 3 };
    return (list || []).slice().sort((a, b) => {
      const sa = order[normCgStatus(a.status)] ?? 9, sb = order[normCgStatus(b.status)] ?? 9;
      if (sa !== sb) return sa - sb;
      const ta = (a.air_date === today) ? 0 : 1, tb = (b.air_date === today) ? 0 : 1;
      if (ta !== tb) return ta - tb;
      const da = String(a.deadline || '9999'), db = String(b.deadline || '9999');
      if (da !== db) return da < db ? -1 : 1;
      return String(b.updated_at || '').localeCompare(String(a.updated_at || ''));
    });
  }
  function cghFilteredRequests() {
    const H = S.cgHome; const today = cgTodayStr();
    const q = String(H.q || '').trim().toLowerCase();
    let list = (H.requests || []).slice();
    if (H.filter === 'new') list = list.filter(r => normCgStatus(r.status) === '요청');
    else if (H.filter === 'working') list = list.filter(r => normCgStatus(r.status) === '작업중');
    else if (H.filter === 'done') list = list.filter(r => normCgStatus(r.status) === '완료');
    else if (H.filter === 'today') list = list.filter(r => r.air_date === today && normCgStatus(r.status) !== '확인');
    if (q) {
      const toks = q.split(/\s+/).filter(Boolean);
      list = list.filter(r => {
        const hay = [r.title, r.body, r.article_title, r.requester, r.assignee, r.news_name, r.type, r.revision_note].join(' ').toLowerCase();
        return toks.every(t => hay.includes(t));
      });
    }
    return cghSortRequests(list);
  }
  function renderCgHome() {
    const H = S.cgHome; const today = cgTodayStr();
    const reqs = H.requests || [];
    const countOf = (st) => reqs.filter(r => normCgStatus(r.status) === st).length;
    const setT = (sel, v) => { const el = $(sel); if (el) el.textContent = String(v || 0); };
    setT('#cgh-kpi-new', countOf('요청'));
    setT('#cgh-kpi-work', countOf('작업중'));
    setT('#cgh-kpi-done', countOf('완료'));
    setT('#cgh-kpi-today', reqs.filter(r => r.air_date === today && normCgStatus(r.status) !== '확인').length);
    $$('#cgh-kpis [data-cgh-filter]').forEach(b => b.classList.toggle('on', (b.dataset.cghFilter || '') === (H.filter || '')));
    const chip = $('#cgh-filter-chip');
    if (chip) { chip.textContent = CGH_FILTER_LABELS[H.filter || ''] || '전체'; chip.classList.toggle('hidden', !H.filter); }
    const box = $('#cgh-queue'); const empty = $('#cgh-queue-empty');
    if (!box) return;
    const list = cghFilteredRequests();
    if (!list.length) {
      box.innerHTML = '';
      if (empty) { empty.textContent = reqs.length ? '조건에 맞는 CG 의뢰가 없습니다.' : '아직 CG 작업 의뢰가 없습니다.'; empty.classList.remove('hidden'); }
    } else {
      if (empty) empty.classList.add('hidden');
      box.innerHTML = list.map(r => {
        const st = normCgStatus(r.status);
        const isToday = r.air_date === today;
        const myId = (S.me || {}).id || '', myName = (S.me || {}).name || '';
        const isOwner = !!((r.requester_id && myId === r.requester_id) || (!r.requester_id && myName === r.requester));
        const canNote = can('cg.manage') || can('cg.work') || isOwner;
        const meta = [];
        if (r.air_date) meta.push(`<span class="cgh-m">방송일 <b class="${isToday ? 'today' : ''}">${esc(r.air_date)}${isToday ? ' (오늘)' : ''}</b></span>`);
        if (r.news_name) meta.push(`<span class="cgh-m">${esc(r.news_name)}</span>`);
        if (r.deadline) meta.push(`<span class="cgh-m">마감 <b>${esc(r.deadline)}</b></span>`);
        meta.push(`<span class="cgh-m">요청자 <b>${esc(r.requester || '–')}</b></span>`);
        meta.push(`<span class="cgh-m">담당 <b>${esc(r.assignee || '미지정')}</b></span>`);
        if (r.news_pd) meta.push(`<span class="cgh-m">PD ${esc(r.news_pd)}</span>`);
        const revLog = Array.isArray(r.revision_log) ? r.revision_log : [];
        return `<article class="cgh-card st-${CG_STATUS_CLS[st] || 'cg-req'}${H.selReq === r.id ? ' sel' : ''}" data-cgh-req="${esc(r.id)}" tabindex="0">
          <div class="cgh-card-top">
            <span class="chip cg-type">${esc(r.type || '기타')}</span>
            <span class="chip cg-badge ${esc(CG_STATUS_CLS[st] || '')}">${esc(st)}</span>
            <b class="cgh-title">${esc(r.title || '')}</b>
            <span class="cgh-when">${esc(hhmm(r.updated_at))}</span>
          </div>
          <div class="cgh-meta">${meta.join(' <i>·</i> ')}</div>
          ${r.article_title && r.article_title !== r.title ? `<div class="cgh-art">기사: ${esc(r.article_title)}</div>` : ''}
          ${r.body ? `<div class="cgh-body">${esc(r.body)}</div>` : ''}
          ${cgItemsHtml(r.items)}
          ${(r.revision_note || revLog.length) ? `<div class="cgh-rev"><span class="cg-sec-h">수정 메모${revLog.length > 1 ? ' · ' + revLog.length + '건' : ''}</span> ${esc(r.revision_note || (revLog[revLog.length - 1] || {}).text || '')}</div>` : ''}
          <div class="cgh-actions">${cgStatusButtons(r, { prefix: 'data-cgh-status', idAttr: 'data-cg-id' }).join('')}
            ${canNote ? `<button type="button" class="btn tiny soft" data-cgh-note="${esc(r.id)}" title="수정 요청 메모 · 답메모">수정 메모</button>` : ''}
          </div>
        </article>`;
      }).join('');
    }
    renderCgHomeCue();
  }
  function renderCgHomeCue() {
    const H = S.cgHome;
    const cue = H.cue;
    const sumEl = $('#cgh-cue-summary'), listEl = $('#cgh-cue-list'), empty = $('#cgh-cue-empty');
    if (!sumEl || !listEl) return;
    if (!cue) {
      sumEl.innerHTML = ''; listEl.innerHTML = '';
      if (empty) empty.classList.remove('hidden');
      return;
    }
    if (empty) empty.classList.add('hidden');
    const items = cue.items || [];
    const total = items.reduce((s, it) => s + (it.duration_sec || 0), 0);
    const linkedCount = items.filter(it => it.article_id && (H.requests || []).some(r => r.article_id === it.article_id)).length;
    const stChipCls = cue.finalized ? 'aired' : (cue.status === 'confirmed' ? 'confirmed' : 'draft');
    const stChipTxt = cue.finalized ? '방송 완료' : (cue.status === 'confirmed' ? '확정' : '작성중');
    sumEl.innerHTML = `<div class="cgh-cue-h">
        <strong>${esc(cue.news_name || newsName(H.cueNews) || '뉴스')}</strong>
        <span class="d">${esc(cue.date || H.cueDate)}</span>
        ${cue.title ? `<span class="t">${esc(cue.title)}</span>` : ''}
        <span class="chip ${stChipCls}">${stChipTxt}</span>
      </div>
      <div class="cgh-cue-stats">
        <span>항목 <b>${items.length}건</b></span>
        <span>총 소요 <b>${mmss(total)}</b></span>
        <span>CG 의뢰 <b>${linkedCount}건</b></span>
        <span>자막 <b>${cue.subtitle_count || 0}건</b></span>
      </div>`;
    if (!items.length) {
      listEl.innerHTML = '<p class="hint tiny" style="padding:12px">이 뉴스의 큐시트에는 아직 편성된 항목이 없습니다.</p>';
      return;
    }
    listEl.innerHTML = items.map((it, i) => {
      const reqs = it.article_id ? (H.requests || []).filter(r => r.article_id === it.article_id) : [];
      const badges = reqs.map(r => `<span class="chip cg-badge ${CG_STATUS_CLS[normCgStatus(r.status)]}">${esc(normCgStatus(r.status))}</span>`).join('');
      return `<button type="button" class="cgh-cue-item${reqs.length ? ' has-cg' : ''}${H.selItem === it.id ? ' sel' : ''}" data-cgh-cue-item="${esc(it.id)}" data-article-id="${esc(it.article_id || '')}" title="${reqs.length ? '연결된 CG 의뢰를 큐에서 바로 엽니다' : '연결된 CG 의뢰가 없습니다'}">
        <span class="num">${String(i + 1).padStart(2, '0')}</span>
        <span class="cgh-cue-title">${it.breaking ? '<span class="chip breaking">속보</span> ' : ''}${esc(it.title || '')}</span>
        ${badges}
        <span class="cgh-cue-meta">${esc(it.author || '')}${it.author ? ' · ' : ''}${mmss(it.duration_sec || 0)}</span>
      </button>`;
    }).join('');
  }
  const loadCgHome = guard(async () => {
    if (!API.listCgRequests || !can('cg.view')) return;
    const H = S.cgHome;
    if (!H.cueDate) H.cueDate = todayStr();
    let r = { requests: [], counts: {} };
    try { r = (await API.listCgRequests({})) || r; } catch (e) { r = { requests: [], counts: {} }; }
    H.requests = r.requests || [];
    H.counts = r.counts || {};
    let sums = [];
    try { sums = (await API.listCuesheets(H.cueDate)) || []; } catch (e) { sums = []; }
    H.cueSummaries = sums;
    const newsSel = $('#cgh-cue-news');
    const curNews = H.cueNews || (sums.find(x => x.news_id === currentNews()) || sums[0] || {}).news_id || currentNews() || '';
    H.cueNews = curNews;
    if (newsSel) {
      newsSel.innerHTML = (S.programs || []).map(p => {
        const has = sums.some(x => x.news_id === p.id);
        return `<option value="${esc(p.id)}" ${p.id === curNews ? 'selected' : ''}>${esc(p.name)}${has ? '' : ' (큐시트 없음)'}</option>`;
      }).join('');
    }
    const dateInput = $('#cgh-cue-date'); if (dateInput && dateInput.value !== H.cueDate) dateInput.value = H.cueDate;
    let cue = null;
    if (curNews) { try { cue = await API.getCuesheet(H.cueDate, curNews); } catch (e) { cue = null; } }
    H.cue = cue || null;
    renderCgHome();
  });
  function focusCgHomeCueItem(itemId) {
    const H = S.cgHome;
    const it = (((H.cue || {}).items) || []).find(x => x.id === itemId);
    if (!it) return;
    H.selItem = itemId;
    const reqs = it.article_id ? (H.requests || []).filter(r => r.article_id === it.article_id) : [];
    if (!reqs.length) {
      renderCgHomeCue();
      return toast('이 큐시트 항목에는 연결된 CG 의뢰가 없습니다.');
    }
    const sorted = cghSortRequests(reqs);
    const target = sorted[0];
    const visible = cghFilteredRequests().some(r => r.id === target.id);
    if (!visible) H.filter = '';
    H.selReq = target.id;
    renderCgHome();
    setTimeout(() => {
      const card = document.querySelector('#cgh-queue .cgh-card[data-cgh-req="' + target.id + '"]');
      if (card) {
        card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        card.classList.add('flash');
        setTimeout(() => card.classList.remove('flash'), 1800);
      }
    }, 30);
    toast('연결된 CG 의뢰를 열었습니다 · ' + (target.title || ''));
  }
  function bindCgHome() {
    const view = $('#view-cghome');
    if (!view) return;
    view.addEventListener('click', guard(async (e) => {
      const kpi = e.target.closest('[data-cgh-filter]');
      if (kpi) {
        const f = kpi.dataset.cghFilter || '';
        S.cgHome.filter = (S.cgHome.filter === f) ? '' : f;
        renderCgHome();
        return;
      }
      const stBtn = e.target.closest('[data-cgh-status]');
      if (stBtn) {
        await applyCgStatusChange(stBtn.dataset.cgId, stBtn.dataset.cghStatus, { confirmDone: false });
        return;
      }
      const noteBtn = e.target.closest('[data-cgh-note]');
      if (noteBtn) { openCgNoteModal(noteBtn.dataset.cghNote); return; }
      const cueItem = e.target.closest('[data-cgh-cue-item]');
      if (cueItem) { focusCgHomeCueItem(cueItem.dataset.cghCueItem); return; }
      const card = e.target.closest('.cgh-card[data-cgh-req]');
      if (card) { S.cgHome.selReq = card.dataset.cghReq; renderCgHome(); }
    }));
    const q = $('#cgh-q');
    if (q) q.addEventListener('input', debounce(() => { S.cgHome.q = q.value.trim(); renderCgHome(); }, 180));
    const ref = $('#cgh-refresh'); if (ref) ref.addEventListener('click', () => loadCgHome());
    const nw = $('#cgh-new'); if (nw) nw.addEventListener('click', () => openCgModal(null));
    const nd = $('#cgh-cue-news');
    if (nd) nd.addEventListener('change', () => { S.cgHome.cueNews = nd.value; loadCgHome(); });
    const cd = $('#cgh-cue-date');
    if (cd) cd.addEventListener('change', () => { S.cgHome.cueDate = cd.value || todayStr(); loadCgHome(); });
  }

  function bindCgModal() {
    const modal = $('#cg-modal');
    if (!modal) return;
    const close = () => modal.classList.add('hidden');
    $('#cgm-close').addEventListener('click', close);
    $('#cgm-cancel').addEventListener('click', close);
    modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
    $('#cgm-article-pick').addEventListener('change', (e) => {
      const id = e.target.value;
      const art = (S.cgPickArts || {})[id] || null;
      S.cgModalArticle = art ? { id: art.id, title: art.title } : null;
      $('#cgm-article-title').value = art ? art.title : '';
      if (art && !$('#cgm-title').value.trim()) $('#cgm-title').value = art.title;
      if (art && !$('#cgm-air-date').value) $('#cgm-air-date').value = art.air_date || '';
    });
    $('#cgm-article-clear').addEventListener('click', () => {
      S.cgModalArticle = null;
      $('#cgm-article-pick').value = '';
      $('#cgm-article-title').value = '';
    });
    $('#cgm-ref-pick').addEventListener('click', () => $('#cgm-ref-input').click());
    $('#cgm-ref-input').addEventListener('change', guard(async (e) => {
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      for (const f of files) {
        if (S.cgRefAtts.length >= 20) { toast('참고 첨부는 최대 20장까지입니다.'); break; }
        if (!/^image\/(jpeg|png|webp|gif)$/.test(f.type || '') && !/\.(jpe?g|png|webp|gif)$/i.test(f.name)) {
          toast('JPG·PNG·WEBP·GIF 이미지만 첨부할 수 있습니다.'); continue;
        }
        if (f.size > 15 * 1024 * 1024) { toast('사진 한 장은 15MB 이하만 첨부할 수 있습니다.'); continue; }
        try {
          const b64 = await readFileAsBase64(f);
          const meta = await API.uploadAttachment({
            filename: f.name, mime: f.type || '', data_base64: b64,
            cg_id: S.cgEditingId || undefined,
          });
          S.cgRefAtts.push(meta);
        } catch (err) { toast((err && err.message) || '사진을 올리지 못했습니다.'); }
      }
      renderCgmRefs();
    }));
    $('#cgm-ref-list').addEventListener('click', (e) => {
      const b = e.target.closest('[data-cgm-ref-del]');
      if (!b) return;
      S.cgRefAtts.splice(Number(b.dataset.cgmRefDel), 1);
      renderCgmRefs();
    });
    /* v2.2.1 — CG 기본 템플릿 선택 · 항목 입력 · 삭제 · 순서 이동 */
    const tplChips = $('#cgm-tpl-chips');
    if (tplChips) tplChips.addEventListener('click', (e) => {
      const b = e.target.closest('[data-cg-tpl]');
      if (!b) return;
      S.cgItems = S.cgItems || [];
      S.cgItems.push(newCgItem(b.dataset.cgTpl));
      renderCgmItems();
      const rows = $$('#cgm-tpl-list .cgm-item');
      const last = rows[rows.length - 1];
      if (last) {
        last.scrollIntoView({ block: 'nearest' });
        const f = last.querySelector('[data-cg-field]');
        if (f) f.focus();
      }
    });
    const tplList = $('#cgm-tpl-list');
    if (tplList) {
      tplList.addEventListener('click', (e) => {
        const del = e.target.closest('[data-cg-item-del]');
        if (del) {
          S.cgItems.splice(Number(del.dataset.cgItemDel), 1);
          renderCgmItems();
          return;
        }
        const mv = e.target.closest('[data-cg-item-move]');
        if (mv) {
          const i = Number(mv.dataset.idx), dir = mv.dataset.cgItemMove === 'up' ? -1 : 1;
          const j = i + dir;
          if (j < 0 || j >= S.cgItems.length) return;
          [S.cgItems[i], S.cgItems[j]] = [S.cgItems[j], S.cgItems[i]];
          renderCgmItems();
        }
      });
      tplList.addEventListener('input', (e) => {
        const f = e.target.closest('[data-cg-field]');
        if (!f) return;
        const row = f.closest('.cgm-item');
        const idx = Number(row && row.dataset.cgItem);
        if (!S.cgItems[idx]) return;
        S.cgItems[idx].fields = S.cgItems[idx].fields || {};
        S.cgItems[idx].fields[f.dataset.cgField] = f.value;
        if (f.tagName === 'TEXTAREA') cgmGrow(f);
      });
    }
    $('#cgm-save').addEventListener('click', guard(async () => {
      if (!can('cg.create')) return toast('CG 작업을 의뢰할 권한이 없습니다.');
      const title = $('#cgm-title').value.trim();
      if (!title) return toast('의뢰 제목을 입력하세요.');
      const cleanItems = (S.cgItems || []).map(it => {
        const fields = {};
        Object.keys(it.fields || {}).forEach(k => { const v = String(it.fields[k] || '').trim(); if (v) fields[k] = v; });
        return { id: it.id, kind: it.kind, label: it.label, type: it.type, fields };
      }).filter(it => Object.keys(it.fields).length);
      const payload = {
        article_id: S.cgModalArticle ? S.cgModalArticle.id : '',
        title, type: $('#cgm-type').value, body: $('#cgm-body').value.trim(),
        items: cleanItems,
        air_date: $('#cgm-air-date').value || '', news_id: $('#cgm-news').value || '',
        deadline: $('#cgm-deadline').value || '', requester: $('#cgm-requester').value.trim(),
        assignee: $('#cgm-assignee').value.trim(),
        attachments: (S.cgRefAtts || []).map(a => ({
          id: a.id, filename: a.filename || '', mime: a.mime || '', size: a.size || 0,
          caption: a.caption || '', created_at: a.created_at || '', url: a.url || '',
        })),
      };
      let saved;
      if (S.cgEditingId) {
        saved = await API.updateCgRequest(S.cgEditingId, payload);
        toast('CG 의뢰를 수정해 다시 보냈습니다.');
      } else {
        saved = await API.createCgRequest(payload);
        toast('CG 작업을 의뢰했습니다' + (saved.assignee ? (' · 담당 ' + saved.assignee) : ' · CG실'));
      }
      modal.classList.add('hidden');
      if (saved && saved.article_id) { delete S.cgByArticle[saved.article_id]; }
      if (S.editing && S.editing.id) await refreshEditorCgBadge(S.editing.id);
      if (S.selArticleId) { await selectArticlePreview(S.selArticleId); }
      if (S.view === 'cgrequests') await loadCgRequests();
      await loadNotifications(true);
    }));
  }

  /* ── 알림함(미확인 배지 + 새 알림 토스트 + 읽음) ── */
  function notifKindIcon(kind) {
    return { article_submitted: '📝', article_approved: '✅', cg_completed: '🎨',
             cg_requested: '🆕', cg_revision_requested: '✏️', cg_started: '🎬', cg_confirmed: '✅' }[kind] || '🔔';
  }

  function renderNotifications() {
    const badge = $('#notif-badge');
    const cnt = $('#notif-count');
    const unread = S.notifUnread || 0;
    if (badge) { badge.textContent = unread > 99 ? '99+' : String(unread); badge.classList.toggle('hidden', !unread); }
    if (cnt) cnt.textContent = S.notifications.length ? ('· 안 읽음 ' + unread + ' / ' + S.notifications.length) : '';
    const dot = $('#cg-dot');
    const cgNew = (S.notifications || []).some(n => !n.read && (n.kind === 'cg_requested' || n.kind === 'cg_revision_requested'));
    if (dot) dot.classList.toggle('hidden', !(cgNew && can('cg.view')));
    const list = $('#notif-list');
    if (!list) return;
    if (!S.notifications.length) {
      list.innerHTML = '<p class="hint tiny" style="padding:14px">아직 알림이 없습니다.</p>';
      return;
    }
    list.innerHTML = S.notifications.map(n => {
      const detail = [];
      if (n.kind === 'cg_completed') {
        if (n.article_title) detail.push('기사: ' + esc(n.article_title));
        detail.push('완료 ' + esc(hhmm(n.completed_at || n.at)) + (n.assignee ? ' · 담당 ' + esc(n.assignee) : ''));
        if (n.result_note) detail.push('메모: ' + esc(n.result_note));
      } else if (n.kind === 'cg_requested' || n.kind === 'cg_revision_requested') {
        if (n.article_title) detail.push('기사: ' + esc(n.article_title));
        if (n.assignee) detail.push('담당 ' + esc(n.assignee));
        if (n.request_type) detail.push(esc(n.request_type));
        if (n.revision_note) detail.push('수정 메모: ' + esc(n.revision_note));
      } else if (n.kind === 'cg_started') {
        if (n.article_title) detail.push('기사: ' + esc(n.article_title));
        detail.push('작업 시작 ' + esc(hhmm(n.at)) + (n.assignee ? ' · 담당 ' + esc(n.assignee) : ''));
      } else if (n.kind === 'cg_confirmed') {
        if (n.article_title) detail.push('기사: ' + esc(n.article_title));
        detail.push('요청자 확인 완료 ' + esc(hhmm(n.at)));
      } else if (n.article_title) {
        detail.push('기사: ' + esc(n.article_title));
      }
      return `<div class="notif-item${n.read ? '' : ' unread'}" data-notif-id="${esc(n.id)}">
        <div class="notif-ic">${notifKindIcon(n.kind)}</div>
        <div class="notif-body">
          <div class="notif-top"><span class="chip cg-badge notif-kind">${esc(n.kind_label || n.kind || '알림')}</span><b class="notif-title">${esc(n.title || '')}</b></div>
          <div class="notif-msg">${esc(n.message || '')} <i>· ${esc(hhmm(n.at))}</i>${n.read ? ' <span class="muted">· 읽음</span>' : ''}</div>
          ${detail.length ? `<div class="notif-detail">${detail.join('<br>')}</div>` : ''}
          <div class="notif-act">
            <button type="button" class="btn tiny primary" data-notif-open="${esc(n.id)}">바로 열기</button>
            ${n.read ? '' : `<button type="button" class="btn tiny ghost" data-notif-read="${esc(n.id)}">읽음</button>`}
          </div>
        </div>
      </div>`;
    }).join('');
  }

  async function loadNotifications(silent) {
    if (!API.listNotifications || !S.me) return;
    let r;
    try { r = await API.listNotifications(); } catch (e) { return; }
    const items = (r && r.notifications) || [];
    S.notifications = items;
    S.notifUnread = Number((r && r.unread) || 0);
    const fresh = [];
    items.forEach(n => {
      if (!S.notifSeen[n.id]) { S.notifSeen[n.id] = true; if (S.notifBooted && !n.read) fresh.push(n); }
    });
    S.notifBooted = true;
    renderNotifications();
    if (fresh.length) {
      const n = fresh[0];
      toast('🔔 ' + (n.kind_label || '알림') + ': ' + (n.title || n.message || ''));
    }
    if (!silent && S.notifOpen) renderNotifications();
  }

  function startNotifTimer() {
    if (S.notifTimer) clearInterval(S.notifTimer);
    S.notifTimer = setInterval(() => { if (S.me && !document.hidden) loadNotifications(true); }, 15000);
  }

  async function openNotificationLink(n) {
    const link = String(n.link || '');
    if (link.indexOf('cg:') === 0) {
      const cgId = link.slice(3);
      if (!can('cg.view')) return toast('CG 의뢰 보기 권한이 없습니다.');
      S.cgFilter = { q: '', status: '', air_date: '' };
      const q = $('#cg-q'); if (q) q.value = '';
      const ad = $('#cg-air-date'); if (ad) ad.value = '';
      S.cgHighlight = cgId;
      switchView('cgrequests');
      await loadCgRequests();
      renderCgBoard();
      return;
    }
    if (link.indexOf('articles:') === 0) {
      const aid = link.slice(9);
      switchView('articles');
      if (can('articles.view') || can('article.create')) openEditor(aid);
      return;
    }
  }

  function bindNotif() {
    const btn = $('#notif-btn'); const panel = $('#notif-panel');
    if (!btn || !panel) return;
    const toggle = (open) => {
      S.notifOpen = open === undefined ? !S.notifOpen : open;
      panel.classList.toggle('hidden', !S.notifOpen);
      if (S.notifOpen) loadNotifications(true);
    };
    btn.addEventListener('click', (e) => { e.stopPropagation(); toggle(); });
    $('#notif-close').addEventListener('click', () => toggle(false));
    document.addEventListener('click', (e) => {
      if (S.notifOpen && !e.target.closest('#notif-panel') && !e.target.closest('#notif-btn')) toggle(false);
    });
    $('#notif-read-all').addEventListener('click', guard(async () => {
      await API.readAllNotifications();
      await loadNotifications(true);
      toast('알림을 모두 읽음 처리했습니다.');
    }));
    panel.addEventListener('click', guard(async (e) => {
      const readBtn = e.target.closest('[data-notif-read]');
      if (readBtn) {
        await API.readNotification(readBtn.dataset.notifRead);
        await loadNotifications(true);
        return;
      }
      const openBtn = e.target.closest('[data-notif-open]');
      if (!openBtn) return;
      const id = openBtn.dataset.notifOpen;
      const n = (S.notifications || []).find(x => x.id === id);
      if (!n) return;
      if (!n.read) {
        try { await API.readNotification(id); await loadNotifications(true); } catch (err) { /* 무시 */ }
      }
      toggle(false);
      await openNotificationLink(n);
    }));
  }

  /* ─────────────────────────── 공지 ─────────────────────────── */
  const loadNotices = guard(async () => {
    S.notices = await API.listNotices();
    renderNotices();
    const pinned = S.notices.some(n => n.pinned);
    $('#notice-dot').classList.toggle('hidden', !pinned);
  });

  function renderNotices() {
    const box = $('#notice-list');
    if (!S.notices.length) {
      box.innerHTML = '';
      $('#notice-empty').classList.remove('hidden');
      return;
    }
    $('#notice-empty').classList.add('hidden');
    box.innerHTML = S.notices.map(n => {
      const mine = n.author_id === (S.me || {}).id || isDesk();
      return `
      <article class="ncard ${n.pinned ? 'pinned' : ''}" data-id="${esc(n.id)}">
        <div class="head">
          ${n.pinned ? '<span class="chip" style="background:#ffe9c7;color:#8a5300">중요</span>' : ''}
          <h3>${esc(n.title)}</h3>
          ${mine ? `<button class="btn tiny ghost" data-nact="edit">수정</button>
                    <button class="btn tiny ghost" data-nact="del">삭제</button>` : ''}
        </div>
        <div class="body">${esc(n.body)}</div>
        <div class="meta"><span>${esc(n.author)}</span><span>${hhmm(n.updated_at)}</span>
          <label class="check" style="margin:0"><input type="checkbox" data-nact="pin" ${n.pinned ? 'checked' : ''} ${mine ? '' : 'disabled'}> 상단 고정</label>
        </div>
      </article>`;
    }).join('');
    $$('.ncard', box).forEach(card => {
      const id = card.dataset.id;
      const notice = S.notices.find(n => n.id === id);
      $$('[data-nact]', card).forEach(el => el.addEventListener('click', guard(async (e) => {
        e.stopPropagation();
        const act = el.dataset.nact;
        if (act === 'pin' && el.type === 'checkbox') {
          await API.updateNotice(id, { pinned: el.checked });
          await loadNotices();
        } else if (act === 'edit') {
          openNotice(notice);
        } else if (act === 'del') {
          const ok = await confirmBox('이 공지를 삭제할까요?', '삭제');
          if (!ok) return;
          await API.deleteNotice(id);
          await loadNotices();
          toast('공지를 삭제했습니다.');
        }
      })));
    });
  }

  function openNotice(notice) {
    S.noticeEditing = notice || null;
    $('#nt-mode').textContent = notice ? '공지 수정' : '공지 작성';
    $('#nt-title').value = notice ? notice.title : '';
    $('#nt-body').value = notice ? notice.body : '';
    $('#nt-pin').checked = notice ? !!notice.pinned : false;
    $('#notice-sheet').classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    setTimeout(() => $('#nt-title').focus(), 50);
  }
  function closeNotice() {
    $('#notice-sheet').classList.add('hidden');
    document.body.style.overflow = '';
    S.noticeEditing = null;
  }

  function bindNotices() {
    $('#new-notice').addEventListener('click', () => openNotice(null));
    $('#nt-close').addEventListener('click', closeNotice);
    $('#nt-save').addEventListener('click', guard(async () => {
      const data = { title: $('#nt-title').value.trim(), body: $('#nt-body').value.trim(), pinned: $('#nt-pin').checked };
      if (!data.title || !data.body) return toast('제목과 내용을 입력하세요.');
      if (S.noticeEditing) await API.updateNotice(S.noticeEditing.id, data);
      else await API.createNotice(data);
      closeNotice();
      await loadNotices();
      toast('공지를 올렸습니다.');
    }));
  }

  /* ─────────────────────────── 설정 ─────────────────────────── */
  const loadSettings = guard(async () => {
    if (!S.me) return;
    $('#settings-admin').classList.toggle('hidden', !isAdmin());
    $('#settings-reporter').classList.toggle('hidden', isAdmin());
    renderServerRole();
    $('#me-info').textContent = S.me.name + ' · ' + roleLabelOf(S.me.role);
    const builtinAdmin = !!(S.me && S.me.id === 'admin');
    // 사내망 PC 서버로 쓰는 경우에만 의미 있는 항목(주소·송출 폴더·드라이브·업데이트)
    const isServer = API.mode === 'server';
    ['#panel-lan-admin', '#panel-export', '#panel-update', '#panel-drive', '#panel-lan-reporter'].forEach(sel => {
      const el = $(sel);
      if (el) el.classList.toggle('hidden', !isServer);
    });
    if (isServer) renderDrive();
    if (isServer) await renderStartup();
    if ($('#panel-sync')) $('#panel-sync').classList.toggle('hidden', API.mode === 'cloud');
    if ($('#panel-admin-pw')) $('#panel-admin-pw').classList.toggle('hidden', !builtinAdmin);
    if ($('#panel-my-pin')) $('#panel-my-pin').classList.toggle('hidden', builtinAdmin || !isAdmin());
    if ($('#app-version')) $('#app-version').textContent = 'v' + ((S.status && S.status.version) || '2.2.5');
    if ($('#app-ver')) $('#app-ver').textContent = 'v' + ((S.status && S.status.version) || '2.2.5');
    await refreshStatus();
    if (!isAdmin()) return;
    S.settings = await API.getSettings().catch(() => null);
    if (S.settings) {
      $('#set-export-dir').value = S.settings.export_dir || '';
      $('#set-auto-export').checked = S.settings.auto_export !== false;
      $('#set-channel').value = S.settings.channel_title || '';
      $('#set-cps').value = Math.round((Number(S.settings.read_cps) || 5.5) * 60);
      $$('#set-formats input').forEach(el => { el.checked = (S.settings.export_formats || []).includes(el.value); });
      $('#set-sony-body').checked = S.settings.sony_body !== false;
    }
    fillSettingsNew();
    await loadUsers();
    await loadUbcStatus();
    fillSettingsNew();
    if (S.view === 'settings') refreshEvcrSettings(false);   // 설정 화면일 때만 — 화면 진입을 막지 않게 뒤에서 갱신
    renderDrive();
    await renderSupabase();
    await renderDeviceCloud();
  });

  function renderPermSummary(u) {
    if (u.role === 'admin') return '모든 권한';
    const eff = u.effective_perms || [];
    const labels = (S.permissions || []).filter(p => eff.includes(p.key)).map(p => p.label);
    const custom = Array.isArray(u.perms) ? ' · 사용자 지정' : ' · 역할 기본';
    return (labels.slice(0, 6).join(' · ') || '권한 없음') + (labels.length > 6 ? ` 외 ${labels.length - 6}` : '') + custom;
  }
  let editingPermUserId = null;
  function renderPermEditor(selected) {
    const box = $('#up-perms');
    if (!box) return;
    box.innerHTML = permsGridHtml(selected);
  }
  function openUserPerms(u) {
    editingPermUserId = u.id;
    $('#up-title').textContent = '권한 편집 — ' + u.name;
    $('#up-role').value = u.role || 'reporter';
    const r = S.roles.find(x => x.key === u.role);
    $('#up-role-desc').textContent = r ? r.desc : '';
    const sel = Array.isArray(u.perms) ? u.perms : (u.effective_perms || defaultPermsForRole(u.role));
    renderPermEditor(sel);
    $('#user-perm-sheet').classList.remove('hidden');
  }
  function bindUserPermSheet() {
    const sheet = $('#user-perm-sheet');
    if (!sheet) return;
    $('#up-close').addEventListener('click', () => sheet.classList.add('hidden'));
    $('#up-role').addEventListener('change', () => {
      const role = $('#up-role').value;
      const r = S.roles.find(x => x.key === role);
      $('#up-role-desc').textContent = r ? r.desc : '';
      renderPermEditor(defaultPermsForRole(role));
    });
    $('#up-role-default').addEventListener('click', () => {
      renderPermEditor(defaultPermsForRole($('#up-role').value));
    });
    $('#up-perms').addEventListener('change', (e) => {
      const lab = e.target.closest('label'); if (lab) lab.classList.toggle('on', e.target.checked);
    });
    $('#up-save').addEventListener('click', guard(async () => {
      if (!editingPermUserId) return;
      const role = $('#up-role').value;
      const perms = selectedPermsFrom($('#up-perms'));
      await API.updateUser(editingPermUserId, { role, perms });
      sheet.classList.add('hidden');
      await loadUsers();
      toast('권한을 저장했습니다.');
    }));
    const rn = $('#user-role-new');
    if (rn) rn.addEventListener('change', renderNewUserPerms);
    const un = $('#user-perms-new');
    if (un) un.addEventListener('change', (e) => {
      const lab = e.target.closest('label'); if (lab) lab.classList.toggle('on', e.target.checked);
    });
  }

  const loadUsers = guard(async () => {
    if (!isAdmin()) return;
    S.users = await API.listUsers();
    $('#user-list').innerHTML = S.users.map(u => `
      <div class="urow ${u.active === false ? 'off' : ''}" data-id="${esc(u.id)}">
        <span class="n">${esc(u.name)}</span>
        <span class="role ${u.role === 'admin' ? 'admin' : ''}">${esc(roleLabelOf(u.role))}</span>
        <button class="btn tiny soft" data-uact="perms">권한</button>
        <button class="btn tiny ${u.role === 'admin' ? '' : 'ghost'}" data-uact="role">${u.role === 'admin' ? '기자로' : '관리자로'}</button>
        <button class="btn tiny ghost" data-uact="pin">PIN 초기화</button>
        <button class="btn tiny ghost" data-uact="toggle">${u.active === false ? '사용' : '중지'}</button>
        <button class="btn tiny ghost" data-uact="del">삭제</button>
        <span class="perm-summary">${esc(renderPermSummary(u))}</span>
      </div>`).join('') || '<p class="hint">등록된 기자가 없습니다.</p>';
    $$('#user-list .urow').forEach(row => {
      const id = row.dataset.id;
      $$('[data-uact]', row).forEach(btn => btn.addEventListener('click', guard(async () => {
        const act = btn.dataset.uact;
        if (act === 'perms') {
          const u = S.users.find(x => x.id === id);
          if (u) openUserPerms(u);
        } else if (act === 'role') {
          const u = S.users.find(x => x.id === id);
          const toAdmin = u.role !== 'admin';
          const ok = await confirmBox(toAdmin
            ? `${u.name} 님에게 관리자(데스크) 권한을 줄까요?\n본인 이름 + PIN 으로 로그인해 기사 승인·큐시트 편성·확정·사용자 관리까지 할 수 있습니다.\n승인·편성 기록에는 이 이름이 남습니다.`
            : `${u.name} 님을 기자로 바꿀까요?\n기사 승인·큐시트 편성 권한이 사라집니다.`, toAdmin ? '관리자로' : '기자로');
          if (!ok) return;
          await API.updateUser(id, { role: toAdmin ? 'admin' : 'reporter' });
          await loadUsers();
          toast(toAdmin ? (u.name + ' 님을 관리자로 지정했습니다.') : (u.name + ' 님을 기자로 바꿨습니다.'));
        } else if (act === 'pin') {
          const pin = (window.prompt('새 PIN 4자리를 입력하세요') || '').trim();
          if (!/^\d{4}$/.test(pin)) return toast('PIN은 4자리입니다.');
          await API.updateUser(id, { pin });
          toast('PIN을 바꿨습니다.');
        } else if (act === 'toggle') {
          const u = S.users.find(x => x.id === id);
          await API.updateUser(id, { active: !(u.active !== false) });
          await loadUsers();
        } else if (act === 'del') {
          const ok = await confirmBox('이 사용자를 삭제할까요?', '삭제');
          if (!ok) return;
          await API.deleteUser(id);
          await loadUsers();
        }
      })));
    });
  });

  function renderDrive() {
    const d = (S.status && S.status.drive) || {};
    const connected = !!d.connected;
    const box = $('#drive-box');
    if (!box) return;
    const sync = (S.status && S.status.sync) || {};
    box.innerHTML = connected
      ? `<p><span class="ok">연결됨</span> · ${esc(d.email || '')} · 폴더 NewsDesk_Shared/
           <br><span class="hint tiny">마지막 동기화: ${esc(hhmm(sync.last_sync) || '아직 없음')}</span></p>`
      : `<p><span class="no">연결 안 됨</span> · ${(S.status && S.status.mode === 'supabase') ? 'Supabase 클라우드로 동기화 중입니다.' : '지금은 이 PC(사내망) 안에서만 저장됩니다.'}
           <br><span class="hint tiny">인터넷 되는 이 PC에서 한 번만 구글 로그인하면, 기사·큐시트·공지가 드라이브로 함께 동기화됩니다.</span></p>`;
    if (d.configured === false) {
      box.innerHTML += `<pre>구글 OAuth 클라이언트 정보가 없습니다.
desktop/oauth_client.json 을 두거나
NEWSDESK_GOOGLE_CLIENT_ID / NEWSDESK_GOOGLE_CLIENT_SECRET 환경변수를 설정하세요.</pre>`;
    }
    if (!connected) $('#drive-sync').disabled = true; else $('#drive-sync').disabled = false;
  }

  function bindSettings() {
    $('#set-dir-test').addEventListener('click', guard(async () => {
      const r = await API.testDir($('#set-export-dir').value.trim());
      toast('쓸 수 있는 폴더입니다: ' + r.dir);
      $('#set-export-result').textContent = '확인됨: ' + r.dir;
    }));
    $('#set-dir-save').addEventListener('click', guard(async () => {
      const dir = $('#set-export-dir').value.trim();
      const formats = $$('#set-formats input:checked').map(el => el.value);
      S.settings = await API.saveSettings({ export_dir: dir, auto_export: $('#set-auto-export').checked, export_formats: formats,
                                            sony_body: $('#set-sony-body').checked });
      toast(dir ? '송출 폴더를 저장했습니다.' : '송출 폴더를 비웠습니다.');
      await refreshStatus();
    }));
    $('#set-auto-export').addEventListener('change', guard(async () => {
      await API.saveSettings({ auto_export: $('#set-auto-export').checked });
    }));
    $('#set-sony-body').addEventListener('change', guard(async () => {
      await API.saveSettings({ sony_body: $('#set-sony-body').checked });
      toast($('#set-sony-body').checked ? '소니 XML 본문 포함을 켰습니다.' : '소니 XML 본문을 비웠습니다(원문 규격).');
    }));
    $$('#set-formats input').forEach(el => el.addEventListener('change', guard(async () => {
      const formats = $$('#set-formats input:checked').map(x => x.value);
      await API.saveSettings({ export_formats: formats });
    })));
    $('#set-dir-export').addEventListener('click', guard(async () => {
      const r = await API.exportToFolder(S.cueDate, currentNews());
      $('#set-export-result').textContent = '저장 위치: ' + r.dir + ' · ' + (r.files || []).map(f => f.name).join(', ');
      toast('송출 폴더에 저장했습니다.');
    }));
    $('#set-save-basic').addEventListener('click', guard(async () => {
      const cpm = Number($('#set-cps').value) || 330;
      const cps = Math.max(60, Math.min(420, cpm)) / 60;
      S.settings = await API.saveSettings({ channel_title: $('#set-channel').value.trim(), read_cps: cps });
      $('#set-cps').value = Math.round(cps * 60);
      toast('낭독 속도를 분당 ' + Math.round(cps * 60) + '자로 저장했습니다.');
      await refreshStatus();
    }));
    $('#user-add').addEventListener('click', guard(async () => {
      const name = $('#user-name-new').value.trim();
      const pin = $('#user-pin-new').value.trim();
      const role = $('#user-role-new').value || 'reporter';
      if (!name || !/^\d{4}$/.test(pin)) return toast('이름과 PIN 4자리를 입력하세요.');
      const box = $('#user-perms-new');
      const picked = box ? selectedPermsFrom(box) : [];
      const body = { name, pin, role };
      if (picked.length) body.perms = picked;
      await API.createUser(body);
      $('#user-name-new').value = ''; $('#user-pin-new').value = '';
      $('#user-role-new').value = 'reporter';
      renderNewUserPerms();
      await loadUsers();
      toast(name + ' 님을 ' + roleLabelOf(role) + '(으)로 추가했습니다.');
    }));
    bindUserPermSheet();
    // v2.0.2 — 메인 서버 주소 설정 · 테스트 기사 50건 채우기/비우기
    const msSave = $('#set-main-server-save');
    if (msSave) msSave.addEventListener('click', guard(async () => {
      const v = ($('#set-main-server').value || '').trim();
      S.settings = await API.saveSettings({ main_server: v });
      renderServerRole();
      $('#set-main-server-result').textContent = v ? ('메인 서버 주소를 ' + v + ' (으)로 저장했습니다.') : '메인 서버 주소를 비웠습니다.';
      toast('메인 서버 주소를 저장했습니다.');
    }));
    const msFill = $('#set-main-server-use-lan');
    if (msFill) msFill.addEventListener('click', () => {
      const lan = (S.status && S.status.server && S.status.server.lan) || {};
      const url = lan.primary_lan_url || lan.local_url || '';
      let host = '';
      try { host = url ? new URL(url).host : ''; } catch (e) { host = String(url || '').replace(/^https?:\/\//, '').replace(/\/.*$/, ''); }
      if (host) { $('#set-main-server').value = host; toast('이 서버 주소를 넣었습니다 — [저장]을 누르세요.'); }
      else toast('서버 주소를 찾지 못했습니다.');
    });
    $$('[data-demo]').forEach(btn => btn.addEventListener('click', guard(async () => {
      const act = btn.dataset.demo;
      $('#demo-menu') && $('#demo-menu').classList.add('hidden');
      if (act === 'seed') {
        const r = await API.seedDemoArticles();
        toast(r.added ? `테스트 기사 ${r.added}건을 채웠습니다.` : `테스트 기사 ${r.existing || 0}건이 이미 있습니다.`);
      } else if (act === 'clear') {
        const ok = await confirmBox('테스트 기사(is_demo)만 지웁니다. 실제 운영 기사는 그대로 둡니다. 계속할까요?', '테스트 기사 비우기');
        if (!ok) return;
        const r = await API.clearDemoArticles();
        toast(`테스트 기사 ${r.removed}건을 지웠습니다.` + (r.skipped ? ` (확정 큐시트에 묶인 ${r.skipped}건은 남음)` : ''));
      }
      await loadArticles();
      await refreshStatus();
    })));
    const dmBtn = $('#demo-menu-btn');
    if (dmBtn) dmBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const m = $('#demo-menu'); if (m) m.classList.toggle('hidden');
    });
    document.addEventListener('click', () => { const m = $('#demo-menu'); if (m) m.classList.add('hidden'); });
    // v2.1.2 — 예시 기사 50건(가상 울산 뉴스) · 일반 기사처럼 보이고 삭제된다
    // v2.1.3 — 처음 실행할 때 자동으로 50건이 들어가므로 넣기 버튼은 뺐다(설정 맨 아래 지우기만 남김)
    const afterSampleChange = async () => {
      await loadArticles();
      await refreshStatus();
      if (S.view === 'cuesheet') await loadCue();
      if (S.view === 'cgrequests') await loadCgRequests();
      if (S.view === 'settings') { try { await loadSettings(); } catch (e) {} }
    };
    document.addEventListener('click', (e) => {
      const b = e.target.closest('[data-sample]');
      if (!b) return;
      guard(async () => {
        const ok = await confirmBox('예시 기사만 지웁니다. 실제 운영 기사와 테스트 기사 50건은 그대로 둡니다. 계속할까요?', '예시 기사 지우기');
        if (!ok) return;
        const r = await API.clearDemoSamples();
        toast(`예시 기사 ${r.removed}건을 지웠습니다.` + (r.skipped ? ` (확정 큐시트에 묶인 ${r.skipped}건은 남음)` : ''));
        await afterSampleChange();
      })();
    });
    $('#pw-change').addEventListener('click', guard(async () => {
      await API.changeAdminPassword($('#pw-current').value, $('#pw-new').value);
      $('#pw-current').value = ''; $('#pw-new').value = '';
      toast('관리자 비밀번호를 바꿨습니다.');
    }));
    $('#apin-change').addEventListener('click', guard(async () => {
      await API.changeMyPin($('#apin-current').value, $('#apin-new').value);
      $('#apin-current').value = ''; $('#apin-new').value = '';
      toast('PIN을 바꿨습니다.');
    }));
    $('#mypin-change').addEventListener('click', guard(async () => {
      await API.changeMyPin($('#mypin-current').value, $('#mypin-new').value);
      $('#mypin-current').value = ''; $('#mypin-new').value = '';
      toast('PIN을 바꿨습니다.');
    }));

    $('#drive-connect').addEventListener('click', guard(async () => {
      const r = await API.driveConnect();
      if (r && r.auth_url) window.open(r.auth_url, '_blank', 'width=520,height=680');
      else if (r && r.connected) toast('이미 연결되어 있습니다.');
    }));
    $('#drive-sync').addEventListener('click', guard(async () => {
      toast('동기화 중…');
      const r = await API.driveSync();
      await refreshStatus();
      toast(r.ok ? `동기화 완료 (올림 ${r.pushed} · 내림 ${r.pulled})` : '동기화 오류: ' + ((r.errors || [])[0] || ''));
    }));
    $('#drive-disconnect').addEventListener('click', guard(async () => {
      const ok = await confirmBox('구글 드라이브 연결을 해제할까요?\n로컬 데이터는 그대로 남습니다.', '해제');
      if (!ok) return;
      await API.driveDisconnect();
      await refreshStatus();
      renderDrive();
      toast('연결을 해제했습니다.');
    }));

    $('#lan-copy').addEventListener('click', () => {
      const url = ((S.status && S.status.server && S.status.server.lan && S.status.server.lan.primary_lan_url) || '')
        || ((S.status && S.status.server && S.status.server.lan && S.status.server.lan.local_url) || '');
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(() => toast('주소를 복사했습니다.')).catch(() => toast(url));
      else toast(url);
    });

    // [웹 브라우저로 열기] — 일반 탭으로 열기(다른 PC·폰에서는 그 주소 그대로)
    $('#srv-open-web').addEventListener('click', () => {
      const url = location.origin + '/';
      window.open(url, '_blank', 'noopener');
      toast('웹 브라우저로 열었습니다: ' + url);
    });

    // [전용 창으로 열기] — 실행기(launcher)가 같은 프로세스에서 앱 창을 다시 연다
    $('#srv-open-app').addEventListener('click', guard(async () => {
      const r = await API.openAppWindow();
      toast((r && r.message) || '전용 창을 열었습니다.');
    }));

    // [서버 완전 종료] — 이 PC에서만 보인다. 사내망 전체가 끊기므로 한 번 더 확인
    $('#srv-shutdown').addEventListener('click', guard(async () => {
      const ok = await confirmBox('뉴스 데스크 서버를 완전히 종료할까요?\n\n' +
        '사내망의 다른 PC·폰·프롬프터가 모두 끊깁니다.\n' +
        '(창을 그냥 닫는 것만으로는 서버가 꺼지지 않습니다.)', '서버 종료');
      if (!ok) return;
      try { await API.shutdownServer(); } catch (e) { /* 종료 중 연결이 끊길 수 있다 */ }
      S.status = null;
      renderServerPanel();
      if ($('#srv-state')) $('#srv-state').textContent = '서버를 종료했습니다';
      if ($('#srv-meta')) $('#srv-meta').textContent = '다시 켜려면 바탕화면의 [뉴스 데스크] 아이콘을 누르세요.';
      toast('서버를 종료했습니다. 다시 켜려면 [뉴스 데스크] 아이콘을 누르세요.');
    }));

    $('#srv-startup').addEventListener('change', guard(async (e) => {
      const on = e.target.checked;
      try {
        await API.setStartup(on);
        toast(on ? 'Windows 시작 시 자동 실행으로 등록했습니다.' : '자동 실행을 해제했습니다.');
      } catch (err) {
        e.target.checked = !on;
        toast(err.message || '설정을 저장하지 못했습니다.');
      }
    }));

    $('#set-logo-input').addEventListener('change', () => {
      const f = $('#set-logo-input').files[0];
      if (!f) return;
      if (f.size > 1024 * 1024) return toast('1MB 이하 이미지로 올려 주세요.');
      const reader = new FileReader();
      reader.onload = guard(async () => {
        S.branding = await API.setBranding(reader.result, f.name);
        applyBranding();
        toast('로고를 올렸습니다.');
      });
      reader.readAsDataURL(f);
    });
    $('#set-logo-clear').addEventListener('click', guard(async () => {
      await API.clearBranding();
      S.branding = {};
      applyBranding();
      toast('로고를 지웠습니다.');
    }));

    $('#program-add').addEventListener('click', guard(async () => {
      const name = $('#program-new').value.trim();
      if (!name) return toast('뉴스 제목을 입력하세요.');
      await API.createProgram(name);
      $('#program-new').value = '';
      await loadPrograms();
      toast('뉴스를 추가했습니다.');
    }));

    $('#update-check').addEventListener('click', guard(async () => {
      $('#update-result').textContent = '확인 중…';
      const r = await API.checkUpdate(true);
      if (r.update_available) {
        $('#update-result').textContent = `새 버전 v${r.latest} 이 있습니다. (현재 v${r.current})`;
        $('#update-apply').classList.remove('hidden');
        $('#update-apply').dataset.latest = r.latest;
      } else {
        $('#update-result').textContent = `최신 버전입니다. (v${r.current})`;
        $('#update-apply').classList.add('hidden');
      }
    }));
    $('#update-apply').addEventListener('click', guard(async () => {
      const ok = await confirmBox('새 버전으로 업데이트할까요?\n서버가 잠시 다시 시작됩니다(작성 중인 내용은 먼저 저장하세요).', '업데이트');
      if (!ok) return;
      const r = await API.applyUpdate();
      $('#update-result').textContent = r.message || '업데이트를 시작했습니다.';
      $('#update-apply').classList.add('hidden');
      toast('업데이트를 시작합니다. 잠시 후 새로고침하세요.');
    }));
  }


  /* ─────────────────────────── 클라우드(Supabase) ─────────────────────────── */
  const PAGES_URL = 'https://ju78young.github.io/Auto-News/';
  const SYNC_LABEL = { supabase: 'Supabase 클라우드 DB', drive: '구글 드라이브', local: '로컬 전용' };

  async function loadCloudInfo() {
    try { S.cloud = await API.cloudInfo(); } catch (e) { S.cloud = { configured: false, mode: API.mode }; }
    return S.cloud;
  }

  function copyText(text, okMsg) {
    const done = () => toast(okMsg || '복사했습니다.');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(() => fallback());
    } else fallback();
    function fallback() {
      const t = document.createElement('textarea');
      t.value = text; t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.appendChild(t); t.select();
      try { document.execCommand('copy'); done(); } catch (e) { window.prompt('복사하세요:', text); }
      t.remove();
    }
  }

  function inviteLinkFor(url, key) {
    if (!url || !key) return '';
    const base = /github\.io$/.test(location.hostname) || location.protocol === 'file:'
      ? location.origin + location.pathname : PAGES_URL;
    const raw = btoa(unescape(encodeURIComponent(String(url).replace(/\/+$/, '') + '|' + String(key).trim())));
    return base.split('#')[0] + '#setup=' + encodeURIComponent(raw);
  }

  async function renderSupabase() {
    if (!isAdmin() || !$('#sb-box')) return;
    const info = await loadCloudInfo();
    const st = (S.status && S.status.supabase) || {};
    const configured = !!info.configured;
    const last = info.sync && info.sync.last_result;
    $('#sb-url').value = info.url || '';
    $('#sb-key').value = info.anon_key || '';
    if (document.activeElement !== $('#sb-auto')) $('#sb-auto').value = info.auto_sync_sec || st.auto_sync_sec || 12;
    $('#sb-box').innerHTML = configured
      ? `<p><span class="ok">연결됨</span> · ${esc(info.url || '')}
           <br>마지막 동기화: ${esc(hhmm((info.sync || {}).last_sync) || '아직 없음')}
           ${last ? ` · 올림 ${last.pushed || 0} · 내림 ${last.pulled || 0}` : ''}
           ${last && (last.errors || []).length ? `<br><span class="no">오류: ${esc(last.errors[0])}</span>` : ''}</p>`
      : `<p><span class="no">연결 안 됨</span> · Supabase 프로젝트의 Project URL 과 anon public 키를 넣고 [저장 · 연결 확인]을 눌러 주세요.
           <br>아직 프로젝트가 없으면 <a href="https://supabase.com/dashboard" target="_blank" rel="noopener">supabase.com</a> 에서 무료로 만들 수 있습니다(카드 등록 없음).</p>`;
    const mode = (S.status && S.status.sync_mode) || '';
    $$('input[name=syncmode]').forEach(r => { r.checked = r.value === (mode || (configured ? 'supabase' : 'local')); });
    $('#sync-mode-state').textContent = '지금: ' + (SYNC_LABEL[mode] || (configured ? SYNC_LABEL.supabase : SYNC_LABEL.local));
    $('#sb-sync').disabled = !configured;
    $('#sb-invite').disabled = !configured;
    $('#sb-key').type = 'password';
  }

  async function renderDeviceCloud() {
    const host = $('#d-sb-state');
    if (!host) return;
    const mode = API.mode;
    if (mode === 'server') {
      const sm = (S.status && S.status.sync_mode) || 'local';
      host.innerHTML = '이 화면은 사내망 PC 서버를 거쳐 씁니다. 서버가 <b>' + esc(SYNC_LABEL[sm] || sm) + '</b> 로 동기화하고 있습니다.';
      $('#d-sb-form').classList.add('hidden');
      $('#d-sb-out').classList.add('hidden');
      $('#d-sb-sync').classList.add('hidden');
      return;
    }
    if (mode === 'cloud') {
      const info = await loadCloudInfo();
      host.innerHTML = '클라우드에 연결되어 있습니다.<br><span class="hint tiny">' + esc(info.url || '')
        + ' · 마지막 동기화 ' + esc(hhmm((info.sync || {}).last_sync) || '대기') + '</span>';
      $('#d-sb-form').classList.add('hidden');
      $('#d-sb-out').classList.remove('hidden');
      $('#d-sb-sync').classList.remove('hidden');
      return;
    }
    host.textContent = '아직 클라우드에 연결되어 있지 않습니다. 데스크에게 받은 Project URL 과 anon 키를 넣으면, 구글 로그인 없이 이름 + PIN 으로 바로 씁니다.';
    $('#d-sb-form').classList.remove('hidden');
    $('#d-sb-out').classList.add('hidden');
    $('#d-sb-sync').classList.add('hidden');
  }

  async function saveDeviceCloud(url, key) {
    if (!url || !key) { toast('Project URL 과 anon 키를 입력하세요.'); return; }
    if (API.mode === 'cloud' && API.cloudSave) { await API.cloudSave({ url, anon_key: key }); }
    else if (window.NDCloudFactory) { NDCloudFactory.saveConfig({ url, key }); }
    else { toast('이 화면에서는 저장할 수 없습니다.'); return; }
    toast('저장했습니다. 새로 불러옵니다.');
    setTimeout(() => location.reload(), 700);
  }

  function bindCloud() {
    $('#cloud-login-open').addEventListener('click', () => {
      $('#cloud-sheet').classList.remove('hidden');
      if (window.NDCloudFactory) {
        const cfg = NDCloudFactory.readConfig();
        if (cfg) { $('#cs-url').value = cfg.url || ''; $('#cs-key').value = cfg.key || ''; }
      }
    });
    $('#cs-close').addEventListener('click', () => $('#cloud-sheet').classList.add('hidden'));
    $('#cs-save').addEventListener('click', guard(async () => {
      await saveDeviceCloud($('#cs-url').value.trim(), $('#cs-key').value.trim());
    }));

    $('#sync-mode-save').addEventListener('click', guard(async () => {
      const picked = $$('input[name=syncmode]').find(r => r.checked);
      const v = picked ? picked.value : 'local';
      if (API.mode !== 'server') return toast('동기화 방식은 사내망 PC 서버에서 바꿉니다.');
      await API.saveSettings({ sync_mode: v });
      await refreshStatus();
      await renderSupabase();
      toast('동기화 방식을 저장했습니다: ' + (SYNC_LABEL[v] || v));
    }));

    $('#sb-save').addEventListener('click', guard(async () => {
      const url = $('#sb-url').value.trim();
      const key = $('#sb-key').value.trim();
      const auto = Number($('#sb-auto').value) || 12;
      if (!url || !key) return toast('Project URL 과 anon 키를 입력하세요.');
      $('#sb-result').textContent = '연결 확인 중…';
      const r = await API.cloudConfigure({ url, anon_key: key, auto_sync_sec: auto });
      if (r && r.reload) { toast('저장했습니다. 새로 불러옵니다.'); setTimeout(() => location.reload(), 600); return; }
      const msg = (r && r.check && r.check.message) || '';
      $('#sb-result').textContent = msg;
      await refreshStatus();
      await renderSupabase();
      toast(r && r.ok ? '클라우드에 연결했습니다.' : (msg || '연결하지 못했습니다.'));
    }));

    $('#sb-sync').addEventListener('click', guard(async () => {
      toast('동기화 중…');
      const r = await API.cloudSyncNow();
      await refreshStatus();
      await renderSupabase();
      toast(r && r.ok ? `동기화 완료 (올림 ${r.pushed || 0} · 내림 ${r.pulled || 0})`
        : '동기화 오류: ' + (((r && r.errors) || [])[0] || ''));
    }));

    $('#sb-sql').addEventListener('click', guard(async () => {
      let sql = '';
      try {
        const res = await fetch('supabase_schema.sql', { cache: 'no-store' });
        if (res.ok) sql = await res.text();
      } catch (e) { /* 무시 */ }
      if (!sql) return toast('supabase_schema.sql 파일을 찾을 수 없습니다.');
      copyText(sql, 'SQL을 복사했습니다. Supabase → SQL Editor 에 붙여넣고 RUN 하세요.');
    }));

    $('#sb-invite').addEventListener('click', guard(async () => {
      const info = await loadCloudInfo();
      const link = inviteLinkFor(info.url, info.anon_key);
      if (!link) return toast('먼저 주소·키를 저장하세요.');
      copyText(link, '직원용 접속 링크를 복사했습니다. 기자에게 보내면 한 번에 연결됩니다.');
    }));

    $('#sb-clear').addEventListener('click', guard(async () => {
      const ok = await confirmBox('Supabase 연결을 해제할까요?\n이 PC의 데이터는 그대로 남고, 동기화만 멈춥니다.', '해제');
      if (!ok) return;
      await API.cloudDisconnect();
      await refreshStatus();
      await renderSupabase();
      toast('클라우드 연결을 해제했습니다.');
    }));

    $('#d-sb-save').addEventListener('click', guard(async () => {
      await saveDeviceCloud($('#d-sb-url').value.trim(), $('#d-sb-key').value.trim());
    }));
    $('#d-sb-sync').addEventListener('click', guard(async () => {
      toast('동기화 중…');
      const r = await API.cloudSyncNow();
      await refreshStatus();
      await renderDeviceCloud();
      toast(r && r.ok ? `동기화 완료 (올림 ${r.pushed || 0} · 내림 ${r.pulled || 0})` : '동기화에 실패했습니다.');
    }));
    $('#d-sb-out').addEventListener('click', guard(async () => {
      const ok = await confirmBox('이 기기에서 클라우드 연결을 해제할까요?', '해제');
      if (!ok) return;
      await API.cloudDisconnect();
      setTimeout(() => location.reload(), 500);
    }));
  }

  /* ─────────────────────────── 기획 · 이슈 보드 ─────────────────────────── */
  const loadPlan = guard(async () => {
    S.plan = await API.getPlan(S.planDate);
    $('#plan-date').value = S.planDate;
    renderPlan();
  });

  function renderPlan() {
    const p = S.plan || { issues: [], dispatch: [] };
    const issues = p.issues || [];
    const dispatch = p.dispatch || [];
    $('#plan-counts').textContent = `아이템 ${issues.length}건 · 기사화 ${issues.filter(i => i.article_id).length} · 배차 ${dispatch.length}`;
    const board = $('#plan-board');
    $('#plan-empty').classList.toggle('hidden', !!issues.length);
    board.innerHTML = issues.map(it => `
      <article class="pcard pri-${esc(it.priority)}" data-issue="${esc(it.id)}">
        <div class="ptop">
          <span class="pri">${esc(it.priority)}</span>
          <span class="chip ${it.status === '기사화' ? 'approved' : it.status === '취재중' ? 'submitted' : 'draft'}">${esc(it.status)}</span>
          ${it.article_id ? '<span class="chip cc"><svg class="ic"><use href="#i-doc"/></svg>기사</span>' : ''}
        </div>
        <input class="ptitle" data-pact="title" value="${esc(it.title)}" maxlength="160" aria-label="기획 제목">
        <textarea class="pnote" data-pact="note" rows="2" placeholder="메모 · 취재 포인트" aria-label="메모">${esc(it.note || '')}</textarea>
        <div class="prow2">
          <label class="mini"><svg class="ic"><use href="#i-user"/></svg><input data-pact="reporter" value="${esc(it.reporter || '')}" placeholder="기자" maxlength="40"></label>
          <select data-pact="priority" aria-label="중요도">${['보통', '중요', '긴급'].map(x => `<option ${x === it.priority ? 'selected' : ''}>${x}</option>`).join('')}</select>
          <select data-pact="status" aria-label="상태">${['아이디어', '취재중', '기사화', '보류'].map(x => `<option ${x === it.status ? 'selected' : ''}>${x}</option>`).join('')}</select>
        </div>
        <div class="pactions">
          ${it.article_id
            ? `<button type="button" class="btn tiny" data-pact="open"><svg class="ic"><use href="#i-articles"/></svg>기사 열기</button>`
            : `<button type="button" class="btn tiny primary" data-pact="convert"><svg class="ic"><use href="#i-plus"/></svg>기사로 전환</button>`}
          <button type="button" class="btn tiny ghost" data-pact="del"><svg class="ic"><use href="#i-trash"/></svg>삭제</button>
        </div>
      </article>`).join('');

    const box = $('#dispatch-table');
    $('#dispatch-empty').classList.toggle('hidden', !!dispatch.length);
    box.innerHTML = dispatch.length ? `
      <div class="dprow dphead"><span>시간</span><span>기자</span><span>차량</span><span>행선지</span><span>취재 내용</span><span>상태</span><span></span></div>
      ${dispatch.map(it => `
      <div class="dprow" data-dp="${esc(it.id)}">
        <input data-dact="time" value="${esc(it.time || '')}" placeholder="09:30" maxlength="5" aria-label="시간">
        <input data-dact="reporter" value="${esc(it.reporter || '')}" aria-label="기자">
        <input data-dact="vehicle" value="${esc(it.vehicle || '')}" aria-label="차량">
        <input data-dact="destination" value="${esc(it.destination || '')}" aria-label="행선지">
        <input data-dact="purpose" value="${esc(it.purpose || '')}" aria-label="취재 내용">
        <select data-dact="status" aria-label="상태">${['예정', '진행', '완료', '취소'].map(x => `<option ${x === it.status ? 'selected' : ''}>${x}</option>`).join('')}</select>
        <button type="button" class="iconbtn del" data-dact="del" title="배차 삭제"><svg class="ic"><use href="#i-close"/></svg></button>
      </div>`).join('')}` : '';
    if (!isDesk()) {
      $$('#dispatch-table input, #dispatch-table select').forEach(el => { el.disabled = true; });
      $$('#dispatch-table [data-dact="del"]').forEach(el => el.classList.add('hidden'));
      $('#dispatch-add-form').classList.add('hidden');
    } else {
      $('#dispatch-add-form').classList.remove('hidden');
    }
  }

  function bindPlan() {
    $('#plan-date').addEventListener('change', (e) => { S.planDate = e.target.value || todayStr(); loadPlan(); });
    $('#plan-prev').addEventListener('click', () => { S.planDate = addDays(S.planDate, -1); loadPlan(); });
    $('#plan-next').addEventListener('click', () => { S.planDate = addDays(S.planDate, 1); loadPlan(); });
    $('#plan-today').addEventListener('click', () => { S.planDate = todayStr(); loadPlan(); });
    $('#plan-refresh').addEventListener('click', () => loadPlan());
    $('#plan-add-form').addEventListener('submit', guard(async (e) => {
      e.preventDefault();
      const title = $('#plan-title').value.trim();
      if (!title) return toast('기획 아이템 제목을 입력하세요.');
      S.plan = await API.addPlanIssue(S.planDate, {
        title, reporter: $('#plan-reporter').value.trim(),
        priority: $('#plan-priority').value, note: $('#plan-note').value.trim(),
      });
      $('#plan-title').value = ''; $('#plan-note').value = '';
      renderPlan();
      toast('기획 아이템을 올렸습니다.');
    }));
    $('#plan-board').addEventListener('change', guard(async (e) => {
      const el = e.target.closest('[data-pact]');
      if (!el) return;
      const card = el.closest('[data-issue]');
      const id = card.dataset.issue;
      const act = el.dataset.pact;
      if (['title', 'note', 'reporter', 'priority', 'status'].includes(act)) {
        S.plan = await API.updatePlanIssue(S.planDate, id, { [act]: el.value });
        renderPlan();
      }
    }));
    $('#plan-board').addEventListener('click', guard(async (e) => {
      const btn = e.target.closest('button[data-pact]');
      if (!btn) return;
      const card = btn.closest('[data-issue]');
      const id = card.dataset.issue;
      const act = btn.dataset.pact;
      if (act === 'convert') {
        const r = await API.planIssueToArticle(S.planDate, id);
        S.plan = r.plan;
        renderPlan();
        toast('기사로 전환했습니다. 내용을 이어서 쓰세요.');
        await loadArticles();
        if (r.article) openEditor(r.article.id);
      } else if (act === 'open') {
        const it = (S.plan.issues || []).find(x => x.id === id);
        if (it && it.article_id) openEditor(it.article_id);
      } else if (act === 'del') {
        const ok = await confirmBox('이 기획 아이템을 지울까요?', '삭제');
        if (!ok) return;
        S.plan = await API.deletePlanIssue(S.planDate, id);
        renderPlan();
        toast('지웠습니다.');
      }
    }));
    $('#dispatch-add-form').addEventListener('submit', guard(async (e) => {
      e.preventDefault();
      const destination = $('#dp-destination').value.trim();
      if (!destination) return toast('행선지를 입력하세요.');
      S.plan = await API.addDispatch(S.planDate, {
        time: $('#dp-time').value.trim(), reporter: $('#dp-reporter').value.trim(),
        vehicle: $('#dp-vehicle').value.trim(), destination, purpose: $('#dp-purpose').value.trim(),
      });
      ['#dp-time', '#dp-reporter', '#dp-vehicle', '#dp-destination', '#dp-purpose'].forEach(s => { $(s).value = ''; });
      renderPlan();
      toast('배차를 추가했습니다.');
    }));
    $('#dispatch-table').addEventListener('change', guard(async (e) => {
      const el = e.target.closest('[data-dact]');
      if (!el || el.dataset.dact === 'del') return;
      const row = el.closest('[data-dp]');
      S.plan = await API.updateDispatch(S.planDate, row.dataset.dp, { [el.dataset.dact]: el.value });
      renderPlan();
    }));
    $('#dispatch-table').addEventListener('click', guard(async (e) => {
      const btn = e.target.closest('[data-dact="del"]');
      if (!btn) return;
      S.plan = await API.deleteDispatch(S.planDate, btn.closest('[data-dp]').dataset.dp);
      renderPlan();
      toast('배차를 지웠습니다.');
    }));
  }

  /* ─────────────────────────── 보도자료·와이어 수신함 ─────────────────────────── */
  const loadInbox = guard(async () => {
    if (!API.inboxList) return;
    const r = await API.inboxList();
    S.inbox = r.inbox || [];
    S.inboxMeta = r.imap || {};
    renderInbox();
  });

  function renderInbox() {
    const box = $('#inbox-list');
    const empty = $('#inbox-empty');
    if (!box) return;
    if (!S.inbox.length) {
      box.innerHTML = '';
      if (empty) empty.classList.remove('hidden');
      return;
    }
    if (empty) empty.classList.add('hidden');
    box.innerHTML = S.inbox.map(it => {
      const canArticle = ['admin', 'desk', 'reporter'].includes((S.me || {}).role || '');
      return `
      <article class="inbox-card" data-in="${esc(it.id)}">
        <div class="i-top">
          <span class="i-src ${esc(it.source || '수동')}">${esc(it.source || '수동')}</span>
          <span class="chip ${it.status === '기사화' ? 'approved' : it.status === '보관' ? '' : 'draft'}">${esc(it.status || '새글')}</span>
          <h3>${esc(it.title)}</h3>
        </div>
        <div class="i-meta"><span>${esc(it.sender || '—')}</span><span>${esc(it.received_at || it.created_at || '')}</span>${it.link ? `<a href="${esc(it.link)}" target="_blank" rel="noopener">원문</a>` : ''}</div>
        <div class="i-body">${esc(it.body || '')}</div>
        <div class="i-actions">
          ${canArticle ? `<button type="button" class="btn tiny primary" data-iact="to-article" ${it.status === '기사화' ? 'disabled' : ''}>기사 초안으로</button>` : ''}
          <button type="button" class="btn tiny" data-iact="archive">보관</button>
          <button type="button" class="btn tiny ghost" data-iact="del">삭제</button>
        </div>
      </article>`;
    }).join('');
    $$('.inbox-card', box).forEach(card => {
      const id = card.dataset.in;
      $$('[data-iact]', card).forEach(btn => btn.addEventListener('click', guard(async () => {
        const act = btn.dataset.iact;
        if (act === 'to-article') {
          const r = await API.inboxToArticle(id);
          toast('기사 초안으로 전환했습니다.');
          await loadInbox();
          await loadArticles();
          if (r.article) openEditor(r.article.id);
        } else if (act === 'archive') {
          await API.updateInbox(id, { status: '보관' });
          await loadInbox();
          toast('보관했습니다.');
        } else if (act === 'del') {
          const ok = await confirmBox('이 수신함 항목을 지울까요?', '삭제');
          if (!ok) return;
          await API.deleteInbox(id);
          await loadInbox();
          toast('삭제했습니다.');
        }
      })));
    });
  }

  function bindInbox() {
    const refresh = $('#inbox-refresh');
    if (refresh) refresh.addEventListener('click', () => loadInbox());
    const fetchBtn = $('#inbox-fetch');
    if (fetchBtn) fetchBtn.addEventListener('click', guard(async () => {
      const r = await API.fetchInbox();
      toast(r.added ? (r.added + '건을 메일함에서 가져왔습니다.') : '새 보도자료 메일이 없습니다.');
      await loadInbox();
    }));
    const form = $('#inbox-add-form');
    if (form) form.addEventListener('submit', guard(async (e) => {
      e.preventDefault();
      const title = $('#in-title').value.trim();
      if (!title) return toast('제목을 입력하세요.');
      await API.addInbox({
        source: $('#in-source').value, sender: $('#in-sender').value.trim(), title,
        body: $('#in-body').value, link: $('#in-link').value.trim(),
      });
      ['#in-sender', '#in-title', '#in-body', '#in-link'].forEach(s => { $(s).value = ''; });
      toast('수신함에 넣었습니다.');
      await loadInbox();
    }));
  }

  /* ── v2.0 설정: 안전장치 · 훅 · UBC · 메일 · 커스텀 아이콘 ── */
  function renderCustomIcons() {
    const box = $('#custom-icon-list');
    if (!box) return;
    const all = (S.icons && S.icons.icons) || [];
    const custom = all.filter(i => i.custom);
    if (!custom.length) { box.innerHTML = '<p class="hint tiny">추가한 커스텀 아이콘이 없습니다. 아래에서 추가하세요.</p>'; return; }
    box.innerHTML = custom.map(i => `
      <div class="custom-icon-row">
        <span class="cbadge custom">${i.data_url ? `<img src="${i.data_url}" alt="">` : (i.svg || '')}</span>
        <div><div class="ci-name">${esc(i.label || i.abbr)}</div><div class="ci-sub">${esc(i.key)} · ${esc(i.abbr)} · ${esc(i.group_name || i.group || '')}</div></div>
        <button type="button" class="btn tiny ghost" data-del-icon="${esc(i.key)}">삭제</button>
      </div>`).join('');
    $$('#custom-icon-list [data-del-icon]').forEach(btn => btn.addEventListener('click', guard(async () => {
      const ok = await confirmBox('이 커스텀 아이콘을 지울까요?', '삭제');
      if (!ok) return;
      await API.deleteIcon(btn.dataset.delIcon);
      await loadIcons(); renderCustomIcons();
      toast('커스텀 아이콘을 지웠습니다.');
    })));
  }

  function renderSettingsUbcStatus() {
    const box = $('#ubc-status-box');
    if (!box) return;
    const u = S.ubcStatus;
    if (!u) { box.innerHTML = '<span class="no">상태를 보고 있지 않습니다.</span>'; return; }
    const ev = (u.mock && u.mock.events || []).slice(0, 3).map(e => `<div class="hint tiny">· ${esc(e.at || '')} ${esc(e.kind || '')} ${esc(e.cue_no || '')} ${esc(e.by || '')}</div>`).join('');
    box.innerHTML = `<p><span class="${u.connected ? 'ok' : 'no'}">${u.connected ? '연결됨' : '연결 안 됨'}</span> · 모드 <b>${esc(u.mode || 'mock')}</b> · 모의 DB 큐시트 ${u.mock ? u.mock.cues : 0}건(방송완료 ${u.mock ? u.mock.finalized : 0})</p>
      <div class="hint tiny">${esc((u.oracle && u.oracle.message) || '')}</div>${ev}`;
  }

  function fillSettingsNew() {
    const s = S.settings;
    if (!s) return;
    const setv = (sel, v) => { const el = $(sel); if (el && v !== undefined && v !== null) el.value = v; };
    const setc = (sel, v) => { const el = $(sel); if (el) el.checked = !!v; };
    setv('#set-rev-keep', s.revision_keep); setv('#set-rev-days', s.revision_days);
    setv('#set-snap-days', s.snapshot_keep_days); setv('#set-snap-before', s.snapshot_min_before);
    setc('#set-auto-snapshot', s.auto_snapshot !== false);
    const cache = s.local_cache || (s.public && s.public.local_cache) || {};
    setv('#set-cache-sec', cache.interval_sec || 12);
    setc('#set-cache-enabled', cache.enabled !== false);
    const hooks = s.hooks || {};
    setv('#hook-livecg-url', hooks.livecg_url || ''); setc('#hook-livecg-enabled', hooks.livecg_enabled);
    setv('#hook-shorts-url', hooks.shorts_url || '');
    const ubc = s.ubc || {};
    setv('#set-ubc-mode', ubc.mode || 'mock'); setv('#set-ubc-out', ubc.out_dir || '');
    setv('#set-ubc-sony', ubc.sony_dir || ''); setv('#set-ubc-sch', ubc.sch_dir || '');
    const inbox = s.inbox || {};
    setv('#set-imap-host', inbox.imap_host || ''); setv('#set-imap-port', inbox.imap_port || 993);
    setv('#set-imap-user', inbox.imap_user || ''); setc('#set-imap-enabled', inbox.imap_enabled);
    const evcr = s.evcr || {};
    setv('#evcr-server-url', evcr.server_url || '');
    setv('#set-youtube-channel', s.youtube_channel_id || (s.public && s.public.youtube_channel_id) || '');
    renderCustomIcons();
    renderSettingsUbcStatus();
    renderEvcrSettings();
  }

  function bindSettingsV2() {
    const safetySave = $('#set-safety-save');
    if (safetySave) safetySave.addEventListener('click', guard(async () => {
      S.settings = await API.saveSettings({
        revision_keep: Number($('#set-rev-keep').value || 20), revision_days: Number($('#set-rev-days').value || 7),
        snapshot_keep_days: Number($('#set-snap-days').value || 30), snapshot_min_before: Number($('#set-snap-before').value || 10),
        auto_snapshot: $('#set-auto-snapshot').checked,
        local_cache: { enabled: $('#set-cache-enabled').checked, interval_sec: Number($('#set-cache-sec').value || 12) },
      });
      toast('안전장치 · 로컬 캐시 설정을 저장했습니다.');
      await refreshStatus();
      if (S.ubcStatus) loadUbcStatus();
    }));
    const cacheSync = $('#set-cache-sync');
    if (cacheSync) cacheSync.addEventListener('click', guard(async () => {
      const r = await API.cacheSync();
      toast('로컬 SQLite 캐시를 맞췄습니다 (' + (r.docs || 0) + '건)');
      await refreshStatus();
    }));
    const hookSave = $('#hook-save');
    if (hookSave) hookSave.addEventListener('click', guard(async () => {
      S.settings = await API.saveSettings({ hooks: {
        livecg_url: $('#hook-livecg-url').value.trim(), livecg_enabled: $('#hook-livecg-enabled').checked,
        shorts_url: $('#hook-shorts-url').value.trim(),
      } });
      toast('LiveCG Studio · Shortmaker 연동 설정을 저장했습니다.');
      await refreshStatus(); renderDelivery();
    }));
    const ubcSave = $('#set-ubc-save');
    if (ubcSave) ubcSave.addEventListener('click', guard(async () => {
      S.settings = await API.saveSettings({ ubc: {
        mode: $('#set-ubc-mode').value, out_dir: $('#set-ubc-out').value.trim(),
        sony_dir: $('#set-ubc-sony').value.trim(), sch_dir: $('#set-ubc-sch').value.trim(),
      } });
      await loadUbcStatus();
      toast('UBC 송출 어댑터 설정을 저장했습니다.');
    }));
    const inboxSave = $('#set-inbox-save');
    if (inboxSave) inboxSave.addEventListener('click', guard(async () => {
      S.settings = await API.saveSettings({ inbox: {
        imap_host: $('#set-imap-host').value.trim(), imap_port: Number($('#set-imap-port').value || 993),
        imap_user: $('#set-imap-user').value.trim(), imap_enabled: $('#set-imap-enabled').checked,
      } });
      toast('메일 수신함 설정을 저장했습니다. 비밀번호는 NEWSDESK_INBOX_PASSWORD 환경변수로 넣어 주세요.');
    }));
    // v2.1.8 — E-VCR(Play-Recoder) 서버 주소 저장 · 연결 테스트/클립 목록 새로고침
    const evcrSave = $('#evcr-save');
    if (evcrSave) evcrSave.addEventListener('click', guard(async () => {
      await saveEvcrServerUrl();
      toast('E-VCR 서버 주소를 저장했습니다.');
      await refreshEvcrSettings(false);
    }));
    const evcrTest = $('#evcr-test');
    if (evcrTest) evcrTest.addEventListener('click', guard(async () => {
      const inputVal = ($('#evcr-server-url').value || '').trim();
      const savedVal = (S.settings && S.settings.evcr && S.settings.evcr.server_url) || '';
      if (inputVal !== savedVal) await saveEvcrServerUrl();
      const E = await refreshEvcrSettings(true);
      toast(E.status === 'connected' ? ('E-VCR 연결됨 · 클립 ' + (E.count || 0) + '개') : (E.message || 'E-VCR 서버에 연결하지 못했습니다.'));
    }));
    // v2.2.4 — 유튜브 다시보기 채널 ID 저장 · 최근 영상 확인
    const ytSaveBtn = $('#set-youtube-save');
    if (ytSaveBtn) ytSaveBtn.addEventListener('click', guard(async () => {
      const raw = ($('#set-youtube-channel').value || '').trim();
      const res = $('#set-youtube-result');
      try {
        S.settings = await API.saveSettings({ youtube_channel_id: raw });
        const saved = (S.settings && S.settings.youtube_channel_id) || '';
        const inp = $('#set-youtube-channel'); if (inp) inp.value = saved;
        if (res) res.textContent = saved ? ('유튜브 채널 ID를 저장했습니다: ' + saved) : '채널 ID를 비웠습니다 — 자동 가져오기를 쓰지 않습니다.';
        toast(saved ? '유튜브 채널 ID를 저장했습니다.' : '유튜브 채널 ID를 비웠습니다.');
      } catch (e) {
        if (res) res.textContent = (e && e.message) || '채널 ID를 저장하지 못했습니다.';
        toast((e && e.message) || '채널 ID를 저장하지 못했습니다.');
      }
    }));
    const ytTestBtn = $('#set-youtube-test');
    if (ytTestBtn) ytTestBtn.addEventListener('click', guard(async () => {
      const res = $('#set-youtube-result');
      const raw = ($('#set-youtube-channel').value || '').trim();
      const saved = (S.settings && S.settings.youtube_channel_id) || '';
      if (raw !== saved) {
        try { S.settings = await API.saveSettings({ youtube_channel_id: raw }); }
        catch (e) { if (res) res.textContent = (e && e.message) || '채널 ID를 저장하지 못했습니다.'; return; }
      }
      if (res) res.textContent = '유튜브 채널의 최근 영상을 확인하는 중…';
      let r = null;
      try { r = await API.youtubeFeed(true); }
      catch (e) { r = { ok: false, message: (e && e.message) || '유튜브 채널 정보를 가져오지 못했습니다.' }; }
      if (!r || !r.ok) {
        if (res) res.textContent = (r && r.message) || '유튜브 채널 정보를 가져오지 못했습니다.';
        return toast((r && r.message) || '유튜브 채널 정보를 가져오지 못했습니다.');
      }
      const first = (r.videos || [])[0];
      if (res) res.textContent = '최근 영상 ' + (r.count || (r.videos || []).length) + '개를 불러왔습니다.' + (first ? (' 첫 영상: ' + first.title) : '');
      toast('유튜브 채널 영상 ' + (r.count || (r.videos || []).length) + '개를 불러왔습니다.');
    }));
    const icoFile = $('#ico-file');
    let icoDataUrl = '';
    if (icoFile) icoFile.addEventListener('change', () => {
      const f = icoFile.files[0]; if (!f) return;
      if (f.size > 300 * 1024) { toast('300KB 이하 아이콘으로 줄여 주세요.'); icoFile.value = ''; return; }
      const rd = new FileReader();
      rd.onload = () => { icoDataUrl = String(rd.result || ''); toast('아이콘 파일을 읽었습니다: ' + f.name); };
      rd.readAsDataURL(f);
    });
    const icoForm = $('#icon-add-form');
    if (icoForm) icoForm.addEventListener('submit', guard(async (e) => {
      e.preventDefault();
      const key = $('#ico-key').value.trim().toLowerCase();
      const abbr = $('#ico-abbr').value.trim();
      if (!key || !abbr) return toast('키와 약어를 입력하세요.');
      if (!icoDataUrl) return toast('SVG 또는 PNG 파일을 선택하세요.');
      await API.saveIcon({ key, abbr, label: $('#ico-label').value.trim() || abbr, group: $('#ico-group').value,
                           color: $('#ico-color').value, data_url: icoDataUrl });
      icoForm.reset(); icoDataUrl = '';
      await loadIcons(); renderCustomIcons(); renderPalette();
      toast('커스텀 아이콘을 추가했습니다.');
    }));
  }

  /* ─────────────────────────── 공통 이벤트 ─────────────────────────── */
  function bindGlobal() {
    bindTheme();
    bindPreviewTools();
    bindLogin();
    bindArticleFilters();
    bindEditor();
    bindCue();
    bindContextMenu();
    bindYoutubeReplay();
    bindArticleAndIconPickers();
    bindPlan();
    bindNotices();
    bindInbox();
    bindSettings();
    bindSettingsV2();
    bindCloud();
    bindEditorAttachments();
    bindCgBoard();
    bindCgModal();
    bindCgPromptToast();
    bindCgNoteModal();
    bindCgHome();
    bindBreakingModal();
    bindNotif();
    bindAttViewer();
    $('#mainnav').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-view]');
      if (b) switchView(b.dataset.view);
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
