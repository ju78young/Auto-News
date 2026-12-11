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
  const TYPE_OPTIONS = ['리포트', '단신', '대담', '스팟', '인터뷰', '영상', '기타'];

  let API = null;
  let cloudRefreshTimer = null;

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
  };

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
          if (S.view === 'planning') await loadPlan();
          if (S.view === 'settings') { await loadSettings(); }
        }, 400);
      });
    }
    if (API.me) await enterApp();
    else showLogin();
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
      if (!data) { el.classList.remove('has-img'); el.textContent = 'ND'; return; }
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
        : '<span class="hint tiny">등록된 로고가 없습니다. 기본 ND 표시.</span>';
    }
  }

  function showLogin() {
    S.me = null;
    $('#app').classList.add('hidden');
    $('#login').classList.remove('hidden');
    $('#who').textContent = '';
  }

  async function enterApp() {
    S.me = API.me;
    $('#login').classList.add('hidden');
    $('#app').classList.remove('hidden');
    $('#who').textContent = S.me ? (S.me.name + (isAdmin() ? ' · 데스크' : '')) : '';
    $('#nav-settings').classList.toggle('hidden', false);
    await Promise.all([loadArticles(), loadNotices(), loadPrograms()]);
    if (isAdmin()) { await loadCue(); await loadSettings(); }
    else { $('#cue-confirm').classList.add('hidden'); $('#cue-unlock').classList.add('hidden'); }
    await refreshStatus();
  }

  async function signOut(silent) {
    try { await API.logout(); } catch (e) {}
    S.me = null; S.articles = []; S.notices = []; S.cue = null; S.settings = null;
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
    S.view = view;
    $$('#mainnav button').forEach(b => b.classList.toggle('on', b.dataset.view === view));
    ['articles', 'cuesheet', 'planning', 'notices', 'settings'].forEach(v => {
      const el = $('#view-' + v);
      if (el) el.classList.toggle('hidden', v !== view);
    });
    if (view === 'cuesheet') loadCue();
    if (view === 'planning') loadPlan();
    if (view === 'notices') loadNotices();
    if (view === 'settings') loadSettings();
  }

  /* ─────────────────────────── 기사 ─────────────────────────── */
  const loadArticles = guard(async () => {
    const f = S.filters;
    S.articles = await API.listArticles({ q: f.q, status: f.status, type: f.type, date: f.date });
    S.articlesLoaded = true;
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
      <article class="acard${a.lock ? ' locked' : ''}" data-id="${esc(a.id)}" tabindex="0">
        <div class="top">
          <span class="badge ${esc(a.badge)}">${esc(a.badge)}</span>
          <span class="title">${a.breaking ? '<span class="chip breaking">속보</span> ' : ''}${esc(a.title)}</span>
          <span class="chip ${esc(a.status)}">${esc(a.status_label)}</span>
        </div>
        <div class="excerpt">${esc(a.excerpt || '본문 없음')}</div>
        <div class="meta">
          <span>${esc(a.author)}</span>
          <span class="dur">${esc(a.duration_text)}</span>
          <span>${esc(a.air_date || '')}</span>
          ${a.clip_id ? `<span>클립 ${esc(a.clip_id)}</span>` : ''}
          ${a.subtitle_count ? `<span class="mini-ic"><svg class="ic"><use href="#i-cc"/></svg>${a.subtitle_count}</span>` : ''}
          ${a.embargo_at ? `<span class="chip embargo"><svg class="ic"><use href="#i-clock"/></svg>${esc(embargoText(a.embargo_at))}</span>` : ''}
          ${a.lock ? `<span class="chip lock"><svg class="ic"><use href="#i-lock"/></svg>${esc(a.lock.name)} 편집 중</span>` : ''}
          <span>${hhmm(a.updated_at)}</span>
        </div>
      </article>`).join('');
    $$('.acard', list).forEach(card => {
      card.addEventListener('click', () => openEditor(card.dataset.id));
      card.addEventListener('keydown', (e) => { if (e.key === 'Enter') openEditor(card.dataset.id); });
    });
  }

  function bindArticleFilters() {
    let t = null;
    $('#f-q').addEventListener('input', (e) => {
      clearTimeout(t);
      t = setTimeout(() => { S.filters.q = e.target.value.trim(); loadArticles(); }, 260);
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
      ${(mine || isAdmin()) ? `<button type="button" class="btn tiny ${mine ? 'ghost' : 'warn'}" id="ed-force-unlock"><svg class="ic"><use href="#i-unlock"/></svg>${mine ? '잠금 해제' : '잠금 해제'}</button>` : ''}`;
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
    const owner = isAdmin() || (S.editing.author_id === (S.me || {}).id);
    $('#ed-save').disabled = !owner || blocked;
    $('#ed-submit').classList.toggle('hidden', !owner || blocked || S.editing.status === 'approved');
  }

  async function openEditor(id) {
    let a;
    if (id) { a = await guard(() => API.getArticle(id))(); if (!a) return; }
    else a = blankArticle();
    S.editing = a; S.edNew = !id; S.edLock = a.lock || null;
    $('#ed-mode').textContent = id ? '기사 수정' : '새 기사';
    $('#ed-title').value = a.title || '';
    $('#ed-type').value = TYPE_OPTIONS.includes(a.type) ? a.type : '기타';
    $('#ed-date').value = a.air_date || todayStr();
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
    updateDuration();
    renderEditorStatus();
    renderFlow(a.status);
    renderLockCard();
    const owner = isAdmin() || a.author_id === (S.me || {}).id;
    $('#ed-save').disabled = !owner;
    $('#ed-submit').classList.toggle('hidden', !owner || a.status === 'approved');
    $('#ed-delete').classList.toggle('hidden', !(owner || isAdmin()) || S.edNew);
    $('#ed-meta').textContent = S.edNew ? '' : `작성자 ${a.author} · 최종수정 ${hhmm(a.updated_at)} · rev ${a.rev}`;
    $('#editor').classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    setTimeout(() => $('#ed-title').focus(), 50);
    stopLockTimer();
    if (!S.edNew && owner) {
      await acquireLock();
      S.edLockTimer = setInterval(() => { if (S.editing && !S.edNew) acquireLock().catch(() => {}); }, 60000);
    }
  }

  function closeEditor() {
    const id = S.editing && S.editing.id;
    const mine = S.edLock && S.edLock.mine;
    stopLockTimer();
    $('#editor').classList.add('hidden');
    document.body.style.overflow = '';
    S.editing = null; S.edLock = null;
    if (id && mine && API.unlockArticle) {
      API.unlockArticle(id).catch(() => {});
    }
    if (S.view === 'articles' && S.articlesLoaded) loadArticles();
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
    const canReview = isAdmin() && !S.edNew && st === 'submitted';
    $('#ed-review-actions').classList.toggle('hidden', !canReview);
    renderFlow(st);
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
    };
  }

  function updateDuration() {
    const d = editorData();
    const cps = Number((S.status && S.status.settings && S.status.settings.read_cps) || 5);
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
  }

  const saveEditor = guard(async (thenSubmit) => {
    const d = editorData();
    if (!d.title) return toast('제목을 입력하세요.');
    if (d.duration_manual && !(d.duration_sec > 0)) return toast('소요시간을 입력하세요.');
    let saved;
    if (S.edNew) {
      saved = await API.createArticle(d);
    } else {
      saved = await API.updateArticle(S.editing.id, d, S.editing.rev);
    }
    S.editing = saved; S.edNew = false;
    if (thenSubmit) {
      if (saved.status !== 'approved') saved = await API.submitArticle(saved.id);
      toast('데스킹 요청을 보냈습니다. 데스크가 확인합니다.');
    } else {
      toast('저장했습니다.');
    }
    stopLockTimer();
    closeEditor();
    await loadArticles();
    if (S.view === 'cuesheet') await loadCue();
  });

  const deleteEditor = guard(async () => {
    if (!S.editing || S.edNew) return;
    const ok = await confirmBox('이 기사를 삭제할까요?\n삭제하면 되돌릴 수 없습니다.', '삭제');
    if (!ok) return;
    await API.deleteArticle(S.editing.id);
    toast('삭제했습니다.');
    stopLockTimer();
    closeEditor();
    await loadArticles();
    if (S.view === 'cuesheet') await loadCue();
  });

  const reviewEditor = guard(async (decision) => {
    if (!S.editing) return;
    const note = ($('#ed-review-note').value || '').trim();
    if (decision === 'reject' && !note) return toast('반려 사유를 적어 주세요.');
    const saved = await API.reviewArticle(S.editing.id, decision, note);
    S.editing = saved;
    renderEditorStatus();
    toast(decision === 'approve' ? '승인 완료로 바꿨습니다.' : '반려했습니다.');
    await loadArticles();
  });

  function bindEditor() {
    $('#ed-close').addEventListener('click', closeEditor);
    $('#ed-save').addEventListener('click', () => saveEditor(false));
    $('#ed-submit').addEventListener('click', () => saveEditor(true));
    $('#ed-delete').addEventListener('click', deleteEditor);
    ['#ed-anchor', '#ed-body', '#ed-subtitles'].forEach(sel => $(sel).addEventListener('input', updateDuration));
    $('#ed-manual').addEventListener('change', (e) => {
      $('#ed-duration-input').disabled = !e.target.checked;
      updateDuration();
    });
    $('#ed-duration-input').addEventListener('input', updateDuration);
    $('#ed-apply-time').addEventListener('click', () => {
      const cps = Number((S.status && S.status.settings && S.status.settings.read_cps) || 5);
      const chars = ($('#ed-anchor').value + $('#ed-body').value).replace(/\s/g, '').length;
      const sec = chars ? Math.max(1, Math.ceil(chars / cps)) : 0;
      if (!sec) return toast('본문이나 앵커 멘트를 먼저 입력하세요.');
      $('#ed-manual').checked = true;
      $('#ed-duration-input').disabled = false;
      $('#ed-duration-input').value = sec;
      updateDuration();
      toast('예상시간 ' + mmss(sec) + '을 소요시간으로 적용했습니다.');
    });
    $('#ed-review-actions').addEventListener('click', (e) => {
      const b = e.target.closest('[data-review]');
      if (b) reviewEditor(b.dataset.review);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !$('#editor').classList.contains('hidden')) closeEditor();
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
  const loadCue = guard(async () => {
    const date = S.cueDate;
    const news = currentNews();
    S.cueSummaries = await API.listCuesheets(date).catch(() => []);
    let cue = null;
    try { cue = await API.getCuesheet(date, news); } catch (e) { cue = null; }
    S.cue = cue || { date, news_id: news, news_name: newsName(news), title: '', status: 'draft',
                     locked: false, target_sec: 0, items: [], rev: 1 };
    $('#cue-date').value = date;
    $('#cue-title').value = S.cue.title || '';
    $('#cue-title').placeholder = '예: ' + newsName(news) + ' 헤드라인';
    $('#cue-target').value = S.cue.target_sec ? mmss(S.cue.target_sec) : '';
    const stf = S.cue.staff || {};
    const myName = (API.me && API.me.name) || '';
    $('#cue-staff-writer').value = stf.writer || (isAdmin() ? myName : '') || '';
    $('#cue-staff-anchor').value = stf.anchor || '';
    $('#cue-staff-td').value = stf.td || '';
    $('#cue-staff-pd').value = stf.pd || '';
    renderNewsTabs();
    renderCue();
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
  };

  function readPicker(it, disabled) {
    const cur = it.read || '';
    const meta = VIDEO_META[cur] || VIDEO_META[''];
    return `<span class="readpick r-${cur || 'none'}" title="VIDEO — ${meta.label}">
      <svg class="ic"><use href="#${meta.icon}"/></svg>
      <select data-act="read" aria-label="VIDEO 아이콘" ${disabled ? 'disabled' : ''}>
        ${Object.keys(VIDEO_META).map(k => `<option value="${k}" ${k === cur ? 'selected' : ''}>${VIDEO_META[k].short}</option>`).join('')}
      </select>
    </span>`;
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
    if (!it.custom) return '';
    const meta = KIND_META[it.type] || { icon: 'i-doc', label: it.type || '비기사' };
    return `<span class="kind k-${esc(it.type || '기타')}"><svg class="ic"><use href="#${meta.icon}"/></svg>${esc(meta.label)}</span>`;
  }

  function renderCue() {
    const c = S.cue || { items: [] };
    const locked = !!(c.locked || c.status === 'confirmed');
    const ro = !isAdmin();
    const wrap = $('#view-cuesheet');
    if (wrap) wrap.classList.toggle('readonly', ro);
    $('#cue-title').disabled = ro || locked;
    $('#cue-target').disabled = ro || locked;
    $('#cue-add-custom').disabled = ro || locked;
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
      sline.innerHTML = [['작성자', staff.writer], ['아나운서', staff.anchor],
                         ['기술감독(TD)', staff.td], ['뉴스PD', staff.pd]]
        .map(([k, v]) => `<span><i>${k}</i>${v ? esc(v) : '–'}</span>`).join('');
    }
    const chip = $('#cue-status');
    chip.textContent = c.finalized ? '방송 완료' : (locked ? '확정·잠금' : '작성중');
    chip.className = 'chip ' + (c.finalized ? 'aired' : (locked ? 'confirmed' : 'draft'));
    $('#cue-confirm').classList.toggle('hidden', locked || !isAdmin());
    $('#cue-unlock').classList.toggle('hidden', !locked || !isAdmin());
    $('#cue-complete').classList.toggle('hidden', !!c.finalized || !isAdmin());
    $('#cue-complete-cancel').classList.toggle('hidden', !c.finalized || !isAdmin());

    // 요약
    const total = (c.items || []).reduce((s, it) => s + (it.duration_sec || 0), 0);
    const target = c.target_sec || 0;
    const diff = target ? target - total : null;
    const sum = $('#cue-summary');
    const used = c.used_duration_sec !== undefined ? c.used_duration_sec : total;
    sum.innerHTML = `
      <div class="sum"><span>뉴스</span><strong style="font-size:14px">${esc(c.news_name || newsName(currentNews()))}</strong></div>
      <div class="sum"><span>항목</span><strong>${(c.items || []).length}건${(c.custom_count || 0) ? ' <i class="of">(비기사 ' + c.custom_count + ')</i>' : ''}</strong></div>
      <div class="sum"><span>총 소요</span><strong>${mmss(total)}</strong></div>
      <div class="sum"><span>실방송</span><strong>${mmss(used)}</strong></div>
      <div class="sum"><span>자막</span><strong>${c.subtitle_count || 0}건</strong></div>
      <div class="sum"><span>목표</span><strong>${target ? mmss(target) : '—'}</strong></div>
      <div class="sum diff ${diff === null ? '' : diff < 0 ? 'over' : diff > 0 ? 'under' : ''}">
        <span>${diff === null ? '여유/초과' : diff < 0 ? '초과' : diff > 0 ? '여유' : '정확'}</span>
        <strong>${diff === null ? '—' : (diff < 0 ? '-' : diff > 0 ? '+' : '±') + mmss(Math.abs(diff))}</strong>
      </div>
      <div class="sum"><span>방송 완료</span><strong>${c.finalized ? (c.finalized_by ? esc(c.finalized_by) : '확정') : '—'}</strong></div>`;

    // 런다운
    const list = $('#rundown-list');
    const empty = $('#rundown-empty');
    if (!(c.items || []).length) {
      list.innerHTML = '';
      empty.classList.remove('hidden');
      return;
    }
    empty.classList.add('hidden');
    let offset = 0;
    list.innerHTML = c.items.map((it, i) => {
      const start = offset; offset += it.duration_sec || 0;
      const cls = [it.status === 'ON AIR' ? 'onair' : '', it.status === 'SKIP' ? 'skip' : '', it.custom ? 'custom' : ''].join(' ');
      return `
      <div class="ritem ${cls}" data-item="${esc(it.id)}" draggable="${locked ? 'false' : 'true'}">
        <div class="handle" title="끌어서 순서 이동"><svg class="ic"><use href="#i-cuesheet"/></svg></div>
        <div class="main">
          <div class="line1">
            <span class="num">${String(i + 1).padStart(2, '0')}</span>
            ${readPicker(it, ro || locked)}
            ${kindBadge(it)}
            <span class="rtitle">${it.breaking ? '<span class="chip breaking">속보</span> ' : ''}${esc(it.title)}</span>
            ${it.embargo_at ? `<span class="chip embargo"><svg class="ic"><use href="#i-clock"/></svg>${esc(embargoText(it.embargo_at))}</span>` : ''}
            ${it.subtitle_count ? `<span class="chip cc"><svg class="ic"><use href="#i-cc"/></svg>${it.subtitle_count}</span>` : ''}
          </div>
          <div class="line2">
            <span class="mono">${mmss(start)}</span>
            <span>·</span>
            <span class="mono">${mmss(it.duration_sec)}</span>
            ${it.author ? `<span>·</span><span>${esc(it.author)}</span>` : ''}
            ${it.clip_id ? `<span>· 클립 ${esc(it.clip_id)}</span>` : ''}
            <span>· ${esc(it.status)}</span>
            ${marksLine(it, ro || locked)}
          </div>
        </div>
        <div class="ctl">
          <button class="iconbtn bolt ${it.breaking ? 'on' : ''}" data-act="breaking" title="긴급 속보 표시"><svg class="ic"><use href="#i-bolt"/></svg></button>
          <select class="rstatus" data-act="status" data-st="${esc(it.status)}" ${(locked || ro) ? 'disabled' : ''}>
            ${ITEM_STATUS.map(s => `<option ${s === it.status ? 'selected' : ''}>${s}</option>`).join('')}
          </select>
          <button class="iconbtn" data-act="up" title="위로"><svg class="ic"><use href="#i-up"/></svg></button>
          <button class="iconbtn" data-act="down" title="아래로"><svg class="ic"><use href="#i-down"/></svg></button>
          <button class="iconbtn del" data-act="del" title="빼기"><svg class="ic"><use href="#i-close"/></svg></button>
        </div>
      </div>`;
    }).join('');

    if (!locked) bindDrag();
  }

  function bindDrag() {
    const rows = $$('#rundown-list .ritem');
    rows.forEach(row => {
      row.addEventListener('dragstart', (e) => {
        S.dragId = row.dataset.item;
        e.dataTransfer.effectAllowed = 'move';
        try { e.dataTransfer.setData('text/plain', S.dragId); } catch (err) {}
        row.style.opacity = '.5';
      });
      row.addEventListener('dragend', () => { row.style.opacity = ''; S.dragId = null; });
      row.addEventListener('dragover', (e) => { e.preventDefault(); row.classList.add('drag-over'); });
      row.addEventListener('dragleave', () => row.classList.remove('drag-over'));
      row.addEventListener('drop', guard(async (e) => {
        e.preventDefault(); row.classList.remove('drag-over');
        const srcId = S.dragId || e.dataTransfer.getData('text/plain');
        const dstId = row.dataset.item;
        if (!srcId || srcId === dstId) return;
        const items = (S.cue.items || []).slice();
        const from = items.findIndex(x => x.id === srcId);
        const to = items.findIndex(x => x.id === dstId);
        if (from < 0 || to < 0) return;
        const [moved] = items.splice(from, 1);
        items.splice(to, 0, moved);
        await persistOrder(items);
      }));
    });
  }

  const persistOrder = guard(async (items) => {
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
    renderCue();
  });

  async function loadPicker() {
    if (!isAdmin()) return;
    const params = { q: S.pickQ };
    if (S.pickStatus) params.status = S.pickStatus;
    let list = [];
    try { list = await API.listArticles(params); } catch (e) { list = []; }
    const used = new Set(((S.cue || {}).items || []).map(i => i.article_id));
    S.pickList = list.filter(a => !used.has(a.id));
    const box = $('#pick-list');
    if (!S.pickList.length) {
      box.innerHTML = `<p class="empty">담을 기사가 없습니다.<br><span class="hint tiny">기사 탭에서 송고하면 여기에 나타납니다.</span></p>`;
      return;
    }
    box.innerHTML = S.pickList.map(a => `
      <div class="pickitem" data-id="${esc(a.id)}">
        <span class="badge ${esc(a.badge)}">${esc(a.badge)}</span>
        <div class="t"><b>${it(a)}</b><span>${esc(a.author)} · ${esc(a.duration_text)} · ${esc(a.status_label)}</span></div>
        <span class="plus">+</span>
      </div>`).join('');
    function it(a) { return esc(a.title); }
    $$('.pickitem', box).forEach(el => el.addEventListener('click', guard(async () => {
      if (!isAdmin()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
      S.cue = await API.addCueItem(S.cueDate, currentNews(), el.dataset.id);
      renderCue();
      await loadPicker();
      toast('큐시트에 담았습니다.');
    })));
  }

  function bindCue() {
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

    $('#cue-prompter').addEventListener('click', () => {
      window.open('prompter.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank');
    });

    $('#cue-date').addEventListener('change', (e) => { S.cueDate = e.target.value || todayStr(); loadCue(); });
    $('#cue-prev').addEventListener('click', () => { S.cueDate = addDays(S.cueDate, -1); loadCue(); });
    $('#cue-next').addEventListener('click', () => { S.cueDate = addDays(S.cueDate, 1); loadCue(); });
    $('#cue-today').addEventListener('click', () => { S.cueDate = todayStr(); loadCue(); });

    let pickTimer = null;
    $('#pick-q').addEventListener('input', (e) => {
      clearTimeout(pickTimer);
      pickTimer = setTimeout(() => { S.pickQ = e.target.value.trim(); loadPicker(); }, 240);
    });
    $('#pick-status').addEventListener('change', (e) => { S.pickStatus = e.target.value; loadPicker(); });

    $('#rundown-list').addEventListener('click', guard(async (e) => {
      const btn = e.target.closest('[data-act]');
      if (!btn) return;
      const row = btn.closest('.ritem');
      const itemId = row.dataset.item;
      const act = btn.dataset.act;
      if (act === 'up' || act === 'down') {
        S.cue = await API.moveCueItem(S.cueDate, currentNews(), itemId, act);
        renderCue();
      } else if (act === 'del') {
        S.cue = await API.removeCueItem(S.cueDate, currentNews(), itemId);
        renderCue(); await loadPicker();
      } else if (act === 'breaking') {
        S.cue = await API.toggleCueBreaking(S.cueDate, currentNews(), itemId);
        renderCue();
      } else if (act === 'prompter') {
        const it = (S.cue.items || []).find(x => x.id === itemId) || {};
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { prompter: !it.prompter });
        renderCue();
      }
    }));
    $('#rundown-list').addEventListener('change', guard(async (e) => {
      const readSel = e.target.closest('select[data-act="read"]');
      if (readSel) {
        const itemId = readSel.closest('.ritem').dataset.item;
        S.cue = await API.setCueRead(S.cueDate, currentNews(), itemId, readSel.value);
        renderCue();
        return;
      }
      const audioSel = e.target.closest('select[data-act="audio"]');
      if (audioSel) {
        const itemId = audioSel.closest('.ritem').dataset.item;
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { audio: audioSel.value });
        renderCue();
        return;
      }
      const slateInp = e.target.closest('input[data-act="slate"]');
      if (slateInp) {
        const itemId = slateInp.closest('.ritem').dataset.item;
        S.cue = await API.setCueMarks(S.cueDate, currentNews(), itemId, { slate: slateInp.value.trim() });
        renderCue();
        return;
      }
      const sel = e.target.closest('select[data-act="status"]');
      if (!sel) return;
      const itemId = sel.closest('.ritem').dataset.item;
      S.cue = await API.setCueItemStatus(S.cueDate, currentNews(), itemId, sel.value);
      renderCue();
    }));

    $('#cue-title').addEventListener('change', guard(async () => {
      if (!isAdmin() || (S.cue.locked)) return;
      S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { title: $('#cue-title').value.trim(), items: plainItems() });
      toast('큐시트 제목을 저장했습니다.');
    }));

    $('#cue-target').addEventListener('change', guard(async () => {
      if (!isAdmin() || S.cue.locked) return;
      const sec = parseMMSS($('#cue-target').value);
      S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { target_sec: sec, items: plainItems() });
      renderCue();
    }));

    // 제작진(작성자·아나운서·기술감독·뉴스PD) — 인쇄·송출 내보내기에도 함께 나간다
    ['cue-staff-writer', 'cue-staff-anchor', 'cue-staff-td', 'cue-staff-pd'].forEach(id => {
      $('#' + id).addEventListener('change', guard(async () => {
        if (!isAdmin() || S.cue.locked) return;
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
      const ok = await confirmBox(newsName(currentNews()) + ' 큐시트를 확정할까요?\n확정하면 잠기고, 송출 폴더에 파일이 저장됩니다.', '확정');
      if (!ok) return;
      S.cue = await API.confirmCue(S.cueDate, currentNews());
      renderCue();
      toast('확정했습니다. 송출 파일을 만들었습니다.');
    }));
    $('#cue-unlock').addEventListener('click', guard(async () => {
      S.cue = await API.unlockCue(S.cueDate, currentNews());
      renderCue();
      toast('잠금을 해제했습니다.');
    }));
    $('#cue-complete').addEventListener('click', guard(async () => {
      if (!(S.cue.items || []).length) return toast('기사를 먼저 담으세요.');
      const ok = await confirmBox(newsName(currentNews()) + ' 큐시트를 방송 완료로 확정할까요?\n구형 큐시트의 ‘방송’ 확정과 같으며 [확정 취소]로 되돌릴 수 있습니다.', '방송 완료');
      if (!ok) return;
      S.cue = await API.completeCue(S.cueDate, currentNews());
      renderCue();
      toast('방송 완료로 확정했습니다.');
    }));
    $('#cue-complete-cancel').addEventListener('click', guard(async () => {
      S.cue = await API.cancelCompleteCue(S.cueDate, currentNews());
      renderCue();
      toast('방송 완료 확정을 취소했습니다.');
    }));
    $('#cue-add-custom').addEventListener('click', (e) => {
      e.stopPropagation();
      if (!isAdmin()) return toast('큐시트 편성은 데스크만 할 수 있습니다.');
      if (S.cue.locked) return toast('확정된 큐시트입니다. 먼저 잠금을 해제하세요.');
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
        $('#cs-custom-type').value = '전타이틀';
        $('#cs-custom-title').value = '';
        $('#cs-custom-dur').value = '';
        $('#custom-sheet').classList.remove('hidden');
        setTimeout(() => $('#cs-custom-title').focus(), 40);
        return;
      }
      const meta = {
        '전타이틀': { dur: 5, title: '전타이틀' },
        '후타이틀': { dur: 5, title: '후타이틀' },
        '광고': { dur: 15, title: '광고(CM)' },
        '오늘의 영상': { dur: 30, title: '오늘의 영상' },
        '주요 단신': { dur: 30, title: '주요 단신' },
      }[preset];
      if (!meta) return;
      const items = ((S.cue || {}).items || []).slice();
      items.push({ id: 'it_' + Math.random().toString(36).slice(2, 10), article_id: '', custom: true,
                   title: meta.title, type: preset, duration_sec: meta.dur, status: '대기',
                   breaking: false, note: '', read: '' });
      S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
      renderCue();
      toast(meta.title + ' 항목을 편성했습니다. (' + meta.dur + '초)');
    }));
    $('#cs-custom-close').addEventListener('click', () => $('#custom-sheet').classList.add('hidden'));
    $('#cs-custom-add').addEventListener('click', guard(async () => {
      const title = $('#cs-custom-title').value.trim();
      if (!title) return toast('제목을 입력하세요.');
      const dur = parseMMSS($('#cs-custom-dur').value);
      const items = ((S.cue || {}).items || []).slice();
      items.push({ id: 'it_' + Math.random().toString(36).slice(2, 10), article_id: '', custom: true,
                   title, type: $('#cs-custom-type').value, duration_sec: dur, status: '대기', breaking: false, note: '', read: '' });
      S.cue = await API.saveCuesheet(S.cueDate, currentNews(), { items: plainItemsOf(items) });
      $('#custom-sheet').classList.add('hidden');
      renderCue();
      toast('비기사 항목을 편성했습니다.');
    }));
    $('#cue-print').addEventListener('click', () => {
      window.open('print.html?date=' + encodeURIComponent(S.cueDate) + '&news=' + encodeURIComponent(currentNews()), '_blank');
    });

    $('#cue-export-menu').addEventListener('click', (e) => {
      e.stopPropagation();
      $('#cue-export-pop').classList.toggle('hidden');
    });
    document.addEventListener('click', () => $('#cue-export-pop').classList.add('hidden'));
    $('#cue-export-pop').addEventListener('click', guard(async (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      $('#cue-export-pop').classList.add('hidden');
      if (b.dataset.export) {
        await API.exportDownload(S.cueDate, currentNews(), b.dataset.export);
        const fmtName = { json: 'JSON', csv: 'CSV', xml: 'XML', txt: 'TXT', maxnine: 'MaxNine 송출 XML', sony: '소니 큐시트 XML' }[b.dataset.export] || b.dataset.export.toUpperCase();
        toast(fmtName + ' 파일을 내려받았습니다.');
      } else if (b.dataset.exportFolder) {
        const r = await API.exportToFolder(S.cueDate, currentNews());
        toast('송출 폴더에 저장했습니다: ' + r.dir);
      }
    }));
  }

  function plainItems() {
    return plainItemsOf((S.cue || {}).items || []);
  }
  function plainItemsOf(items) {
    return (items || []).map(it => it.custom
      ? { id: it.id, article_id: '', title: it.title, type: it.type, duration_sec: it.duration_sec,
          status: it.status, breaking: it.breaking, note: it.note }
      : { id: it.id, article_id: it.article_id, status: it.status, breaking: it.breaking, note: it.note });
  }
  function parseMMSS(text) {
    const t = String(text || '').trim();
    if (!t) return 0;
    if (/^\d+$/.test(t)) return Number(t) * 60; // 분만 입력
    const m = t.match(/^(\d+):(\d{1,2})$/);
    return m ? Number(m[1]) * 60 + Number(m[2]) : 0;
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
      const mine = n.author_id === (S.me || {}).id || isAdmin();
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
    $('#me-info').textContent = S.me.name + ' · ' + (isAdmin() ? '데스크' : '기자');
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
    if ($('#app-version')) $('#app-version').textContent = 'v' + ((S.status && S.status.version) || '1.2.2');
    if ($('#app-ver')) $('#app-ver').textContent = 'v' + ((S.status && S.status.version) || '1.2.2');
    await refreshStatus();
    if (!isAdmin()) return;
    S.settings = await API.getSettings().catch(() => null);
    if (S.settings) {
      $('#set-export-dir').value = S.settings.export_dir || '';
      $('#set-auto-export').checked = S.settings.auto_export !== false;
      $('#set-channel').value = S.settings.channel_title || '';
      $('#set-cps').value = S.settings.read_cps || 5;
      $$('#set-formats input').forEach(el => { el.checked = (S.settings.export_formats || []).includes(el.value); });
      $('#set-sony-body').checked = S.settings.sony_body !== false;
    }
    await loadUsers();
    renderDrive();
    await renderSupabase();
    await renderDeviceCloud();
  });

  const loadUsers = guard(async () => {
    if (!isAdmin()) return;
    S.users = await API.listUsers();
    $('#user-list').innerHTML = S.users.map(u => `
      <div class="urow ${u.active === false ? 'off' : ''}" data-id="${esc(u.id)}">
        <span class="n">${esc(u.name)}</span>
        <span class="role ${u.role === 'admin' ? 'admin' : ''}">${u.role === 'admin' ? '관리자' : '기자'}</span>
        <button class="btn tiny ${u.role === 'admin' ? '' : 'ghost'}" data-uact="role">${u.role === 'admin' ? '기자로' : '관리자로'}</button>
        <button class="btn tiny ghost" data-uact="pin">PIN 초기화</button>
        <button class="btn tiny ghost" data-uact="toggle">${u.active === false ? '사용' : '중지'}</button>
        <button class="btn tiny ghost" data-uact="del">삭제</button>
      </div>`).join('') || '<p class="hint">등록된 기자가 없습니다.</p>';
    $$('#user-list .urow').forEach(row => {
      const id = row.dataset.id;
      $$('[data-uact]', row).forEach(btn => btn.addEventListener('click', guard(async () => {
        const act = btn.dataset.uact;
        if (act === 'role') {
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
      S.settings = await API.saveSettings({ channel_title: $('#set-channel').value.trim(), read_cps: Number($('#set-cps').value) });
      toast('저장했습니다.');
      await refreshStatus();
    }));
    $('#user-add').addEventListener('click', guard(async () => {
      const name = $('#user-name-new').value.trim();
      const pin = $('#user-pin-new').value.trim();
      const role = $('#user-role-new').value === 'admin' ? 'admin' : 'reporter';
      if (!name || !/^\d{4}$/.test(pin)) return toast('이름과 PIN 4자리를 입력하세요.');
      await API.createUser({ name, pin, role });
      $('#user-name-new').value = ''; $('#user-pin-new').value = '';
      $('#user-role-new').value = 'reporter';
      await loadUsers();
      toast(name + (role === 'admin' ? ' 님을 관리자로 추가했습니다.' : ' 기자를 추가했습니다.'));
    }));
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
    if (!isAdmin()) {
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

  /* ─────────────────────────── 공통 이벤트 ─────────────────────────── */
  function bindGlobal() {
    bindLogin();
    bindArticleFilters();
    bindEditor();
    bindCue();
    bindPlan();
    bindNotices();
    bindSettings();
    bindCloud();
    $('#mainnav').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-view]');
      if (b) switchView(b.dataset.view);
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
