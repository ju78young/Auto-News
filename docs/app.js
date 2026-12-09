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

  const S = {
    status: null, me: null, view: 'articles',
    filters: { q: '', status: '', type: '', date: '' },
    articles: [], articlesLoaded: false,
    cueDate: todayStr(), cue: null, programs: [], news: null, cueSummaries: [],
    pickQ: '', pickStatus: 'approved', pickList: [],
    notices: [], users: [], settings: null, branding: {},
    editing: null, edNew: false, noticeEditing: null, updateInfo: null,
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
    const label = mode === 'drive' ? '구글 동기화' : mode === 'demo' ? (isFile ? '내장 모드' : '데모') : '사내망 로컬';
    const cls = mode === 'drive' ? 'mode-drive' : mode === 'demo' ? 'mode-demo' : 'mode-local';
    [chip, chip2].forEach(el => { if (el) { el.textContent = label; el.className = 'chip ' + cls; } });
    const lan = (S.status && S.status.server && S.status.server.lan) || {};
    const url = lan.primary_lan_url || '';
    if ($('#login-lan')) $('#login-lan').textContent = API.mode === 'demo' ? '정적 데모' : (lan.local_url || '');
    if ($('#lan-url')) $('#lan-url').textContent = url ? '사내망 주소 ' + url : (API.mode === 'demo' ? '데모 모드' : '');
    if ($('#sync-state')) {
      const s = (S.status && S.status.sync && S.status.sync.last_sync) || '';
      $('#sync-state').textContent = mode === 'drive' ? ('드라이브 동기화 ' + (s ? hhmm(s) : '대기')) : '';
    }
    const fileMode = location.protocol === 'file:';
    if ($('#lan-primary')) $('#lan-primary').textContent = fileMode ? '내장 화면(오프라인)' : (url || lan.local_url || '-');
    if ($('#lan-primary-rep')) $('#lan-primary-rep').textContent = fileMode ? '내장 화면(오프라인)' : (url || lan.local_url || '-');
    if ($('#lan-all')) {
      $('#lan-all').innerHTML = (lan.lan_urls || []).map((u, i) => `<li>${i === 0 ? '▶ ' : '· '}${esc(u)}</li>`).join('');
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
  }

  /* ─────────────────────────── 내비 ─────────────────────────── */
  function switchView(view) {
    S.view = view;
    $$('#mainnav button').forEach(b => b.classList.toggle('on', b.dataset.view === view));
    ['articles', 'cuesheet', 'notices', 'settings'].forEach(v => {
      $('#view-' + v).classList.toggle('hidden', v !== view);
    });
    if (view === 'cuesheet') loadCue();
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
      <article class="acard" data-id="${esc(a.id)}" tabindex="0">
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

  /* ─────────────────────────── 기사 편집기 ─────────────────────────── */
  function blankArticle() {
    return {
      id: null, title: '', type: '리포트', air_date: todayStr(), clip_id: '', keywords: [],
      anchor: '', body: '', duration_sec: 0, duration_manual: false, breaking: false,
      status: 'draft', review_note: '', rev: 1, author: (S.me || {}).name || '', author_id: (S.me || {}).id || '',
    };
  }

  async function openEditor(id) {
    let a;
    if (id) { a = await guard(() => API.getArticle(id))(); if (!a) return; }
    else a = blankArticle();
    S.editing = a; S.edNew = !id;
    $('#ed-mode').textContent = id ? '기사 수정' : '새 기사';
    $('#ed-title').value = a.title || '';
    $('#ed-type').value = TYPE_OPTIONS.includes(a.type) ? a.type : '기타';
    $('#ed-date').value = a.air_date || todayStr();
    $('#ed-clip').value = a.clip_id || '';
    $('#ed-keywords').value = (a.keywords || []).join(', ');
    $('#ed-anchor').value = a.anchor || '';
    $('#ed-body').value = a.body || '';
    $('#ed-manual').checked = !!a.duration_manual;
    $('#ed-duration-input').value = a.duration_sec || '';
    $('#ed-duration-input').disabled = !a.duration_manual;
    $('#ed-breaking').checked = !!a.breaking;
    updateDuration();
    renderEditorStatus();
    const owner = isAdmin() || a.author_id === (S.me || {}).id;
    $('#ed-save').disabled = !owner;
    $('#ed-submit').classList.toggle('hidden', !owner || a.status === 'approved');
    $('#ed-delete').classList.toggle('hidden', !(owner || isAdmin()) || S.edNew);
    $('#ed-meta').textContent = S.edNew ? '' : `작성자 ${a.author} · 최종수정 ${hhmm(a.updated_at)} · rev ${a.rev}`;
    $('#editor').classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    setTimeout(() => $('#ed-title').focus(), 50);
  }

  function closeEditor() {
    $('#editor').classList.add('hidden');
    document.body.style.overflow = '';
    S.editing = null;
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
      box.innerHTML = `<b>데스크 의견</b>${esc(a.review_note || '반려되었습니다. 다시 작성 후 송고하세요.')}`;
    } else { box.classList.add('hidden'); box.innerHTML = ''; }
    const canReview = isAdmin() && !S.edNew && st === 'submitted';
    $('#ed-review-actions').classList.toggle('hidden', !canReview);
  }

  function editorData() {
    return {
      title: $('#ed-title').value.trim(),
      type: $('#ed-type').value,
      air_date: $('#ed-date').value || todayStr(),
      clip_id: $('#ed-clip').value.trim(),
      keywords: $('#ed-keywords').value,
      anchor: $('#ed-anchor').value,
      body: $('#ed-body').value,
      breaking: $('#ed-breaking').checked,
      duration_manual: $('#ed-manual').checked,
      duration_sec: Number($('#ed-duration-input').value || 0),
    };
  }

  function updateDuration() {
    const d = editorData();
    const cps = Number((S.status && S.status.settings && S.status.settings.read_cps) || 5);
    const chars = (d.anchor + d.body).replace(/\s/g, '').length;
    let sec = d.duration_manual ? Number($('#ed-duration-input').value || 0) : (chars ? Math.max(1, Math.ceil(chars / cps)) : 0);
    $('#ed-duration').textContent = mmss(sec);
    $('#ed-chars').textContent = chars.toLocaleString() + '자';
    $('#ed-cps').textContent = cps.toFixed(1) + '자/초';
    if (!d.duration_manual) $('#ed-duration-input').value = sec;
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
      toast('송고했습니다. 데스크가 확인합니다.');
    } else {
      toast('저장했습니다.');
    }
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
    closeEditor();
    await loadArticles();
    if (S.view === 'cuesheet') await loadCue();
  });

  const reviewEditor = guard(async (decision) => {
    if (!S.editing) return;
    const note = decision === 'reject' ? (window.prompt('반려 사유를 적어 주세요') || '') : (window.prompt('데스크 의견(선택)') || '');
    const saved = await API.reviewArticle(S.editing.id, decision, note);
    S.editing = saved;
    renderEditorStatus();
    toast(decision === 'approve' ? '승인했습니다.' : '반려했습니다.');
    await loadArticles();
  });

  function bindEditor() {
    $('#ed-close').addEventListener('click', closeEditor);
    $('#ed-save').addEventListener('click', () => saveEditor(false));
    $('#ed-submit').addEventListener('click', () => saveEditor(true));
    $('#ed-delete').addEventListener('click', deleteEditor);
    ['#ed-anchor', '#ed-body'].forEach(sel => $(sel).addEventListener('input', updateDuration));
    $('#ed-manual').addEventListener('change', (e) => {
      $('#ed-duration-input').disabled = !e.target.checked;
      updateDuration();
    });
    $('#ed-duration-input').addEventListener('input', updateDuration);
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
    renderNewsTabs();
    renderCue();
    await loadPicker();
  });

  function renderCue() {
    const c = S.cue || { items: [] };
    const locked = !!(c.locked || c.status === 'confirmed');
    const ro = !isAdmin();
    const wrap = $('#view-cuesheet');
    if (wrap) wrap.classList.toggle('readonly', ro);
    $('#cue-title').disabled = ro || locked;
    $('#cue-target').disabled = ro || locked;
    const chip = $('#cue-status');
    chip.textContent = locked ? '확정·잠금' : '작성중';
    chip.className = 'chip ' + (locked ? 'confirmed' : 'draft');
    $('#cue-confirm').classList.toggle('hidden', locked || !isAdmin());
    $('#cue-unlock').classList.toggle('hidden', !locked || !isAdmin());

    // 요약
    const total = (c.items || []).reduce((s, it) => s + (it.duration_sec || 0), 0);
    const target = c.target_sec || 0;
    const diff = target ? target - total : null;
    const sum = $('#cue-summary');
    sum.innerHTML = `
      <div class="sum"><span>뉴스</span><strong style="font-size:14px">${esc(c.news_name || newsName(currentNews()))}</strong></div>
      <div class="sum"><span>항목</span><strong>${(c.items || []).length}건</strong></div>
      <div class="sum"><span>총 소요</span><strong>${mmss(total)}</strong></div>
      <div class="sum"><span>목표</span><strong>${target ? mmss(target) : '—'}</strong></div>
      <div class="sum diff ${diff === null ? '' : diff < 0 ? 'over' : diff > 0 ? 'under' : ''}">
        <span>${diff === null ? '여유/초과' : diff < 0 ? '초과' : diff > 0 ? '여유' : '정확'}</span>
        <strong>${diff === null ? '—' : (diff < 0 ? '-' : diff > 0 ? '+' : '±') + mmss(Math.abs(diff))}</strong>
      </div>`;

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
      const cls = [it.status === 'ON AIR' ? 'onair' : '', it.status === 'SKIP' ? 'skip' : ''].join(' ');
      return `
      <div class="ritem ${cls}" data-item="${esc(it.id)}" draggable="${locked ? 'false' : 'true'}">
        <div class="handle" title="끌어서 순서 이동">⠿</div>
        <div class="main">
          <div class="line1">
            <span class="num">${String(i + 1).padStart(2, '0')}</span>
            <span class="badge ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span>
            <span class="rtitle">${it.breaking ? '<span class="chip breaking">속보</span> ' : ''}${esc(it.title)}</span>
          </div>
          <div class="line2">
            <span class="mono">${mmss(start)}</span>
            <span>·</span>
            <span class="mono">${mmss(it.duration_sec)}</span>
            <span>·</span>
            <span>${esc(it.author || '')}</span>
            ${it.clip_id ? `<span>· 클립 ${esc(it.clip_id)}</span>` : ''}
            <span>· ${esc(it.status)}</span>
          </div>
        </div>
        <div class="ctl">
          <button class="iconbtn bolt ${it.breaking ? 'on' : ''}" data-act="breaking" title="긴급 속보 표시">⚡</button>
          <select class="rstatus" data-act="status" data-st="${esc(it.status)}" ${locked ? 'disabled' : ''}>
            ${ITEM_STATUS.map(s => `<option ${s === it.status ? 'selected' : ''}>${s}</option>`).join('')}
          </select>
          <button class="iconbtn" data-act="up" title="위로">↑</button>
          <button class="iconbtn" data-act="down" title="아래로">↓</button>
          <button class="iconbtn del" data-act="del" title="빼기">✕</button>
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
    const payload = { items: items.map(it => ({ id: it.id, article_id: it.article_id, status: it.status, breaking: it.breaking, note: it.note })) };
    S.cue = await API.saveCuesheet(S.cueDate, currentNews(), payload);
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
      }
    }));
    $('#rundown-list').addEventListener('change', guard(async (e) => {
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
        toast(b.dataset.export.toUpperCase() + ' 파일을 내려받았습니다.');
      } else if (b.dataset.exportFolder) {
        const r = await API.exportToFolder(S.cueDate, currentNews());
        toast('송출 폴더에 저장했습니다: ' + r.dir);
      }
    }));
  }

  function plainItems() {
    return ((S.cue || {}).items || []).map(it => ({ id: it.id, article_id: it.article_id, status: it.status, breaking: it.breaking, note: it.note }));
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
    if ($('#app-version')) $('#app-version').textContent = 'v' + ((S.status && S.status.version) || '1.0.0');
    await refreshStatus();
    if (!isAdmin()) return;
    S.settings = await API.getSettings().catch(() => null);
    if (S.settings) {
      $('#set-export-dir').value = S.settings.export_dir || '';
      $('#set-auto-export').checked = S.settings.auto_export !== false;
      $('#set-channel').value = S.settings.channel_title || '';
      $('#set-cps').value = S.settings.read_cps || 5;
      $$('#set-formats input').forEach(el => { el.checked = (S.settings.export_formats || []).includes(el.value); });
    }
    await loadUsers();
    renderDrive();
  });

  const loadUsers = guard(async () => {
    if (!isAdmin()) return;
    S.users = await API.listUsers();
    $('#user-list').innerHTML = S.users.map(u => `
      <div class="urow ${u.active === false ? 'off' : ''}" data-id="${esc(u.id)}">
        <span class="n">${esc(u.name)}</span>
        <span class="role">${u.role === 'admin' ? '관리자' : '기자'}</span>
        <button class="btn tiny ghost" data-uact="pin">PIN 초기화</button>
        <button class="btn tiny ghost" data-uact="toggle">${u.active === false ? '사용' : '중지'}</button>
        <button class="btn tiny ghost" data-uact="del">삭제</button>
      </div>`).join('') || '<p class="hint">등록된 기자가 없습니다.</p>';
    $$('#user-list .urow').forEach(row => {
      const id = row.dataset.id;
      $$('[data-uact]', row).forEach(btn => btn.addEventListener('click', guard(async () => {
        const act = btn.dataset.uact;
        if (act === 'pin') {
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
      : `<p><span class="no">연결 안 됨</span> · 지금은 이 PC(사내망) 안에서만 저장됩니다.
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
      S.settings = await API.saveSettings({ export_dir: dir, auto_export: $('#set-auto-export').checked, export_formats: formats });
      toast(dir ? '송출 폴더를 저장했습니다.' : '송출 폴더를 비웠습니다.');
      await refreshStatus();
    }));
    $('#set-auto-export').addEventListener('change', guard(async () => {
      await API.saveSettings({ auto_export: $('#set-auto-export').checked });
    }));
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
      if (!name || !/^\d{4}$/.test(pin)) return toast('이름과 PIN 4자리를 입력하세요.');
      await API.createUser({ name, pin });
      $('#user-name-new').value = ''; $('#user-pin-new').value = '';
      await loadUsers();
      toast(name + ' 기자를 추가했습니다.');
    }));
    $('#pw-change').addEventListener('click', guard(async () => {
      await API.changeAdminPassword($('#pw-current').value, $('#pw-new').value);
      $('#pw-current').value = ''; $('#pw-new').value = '';
      toast('관리자 비밀번호를 바꿨습니다.');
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

  /* ─────────────────────────── 공통 이벤트 ─────────────────────────── */
  function bindGlobal() {
    bindLogin();
    bindArticleFilters();
    bindEditor();
    bindCue();
    bindNotices();
    bindSettings();
    $('#mainnav').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-view]');
      if (b) switchView(b.dataset.view);
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
