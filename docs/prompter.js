/* 프롬프터 — 큐시트(뉴스별) 연동. 데스크 편성 변경을 주기적으로 받아 자동 반영한다. */
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const H = () => window.ND.helpers;
  const esc = (t) => H().esc(t);
  const mmss = (s) => H().mmss(s);
  const qs = new URLSearchParams(location.search);

  let API = null;
  let news = qs.get('news') || '';
  let date = qs.get('date') || '';
  let script = null;
  let playing = false;
  let speed = Number(localStorage.getItem('nd.p.speed') || 40);
  const storedFont = localStorage.getItem('nd.p.font');
  let fontSize = storedFont ? Number(storedFont) : (window.innerWidth < 760 ? 34 : 46);
  let mirrored = localStorage.getItem('nd.p.mirror') === '1';
  let lastY = 0;
  let rafId = null;
  let lastTs = 0;
  let pollTimer = null;
  let signature = '';
  let activeIndex = -1;

  /* ───────────── 단축키(넘패드·방향키·페이지키, 사용자가 바꿀 수 있음) ─────────────
     키는 event.code 로 구분한다 → 넘패드 4(Numpad4)와 숫자 4(Digit4)를 따로 쓸 수 있다. */
  const KEY_STORE = 'nd.p.keys';
  const KEY_ACTIONS = [
    { id: 'prev', label: '이전 기사' },
    { id: 'next', label: '다음 기사' },
    { id: 'speed_up', label: '속도 빠르게' },
    { id: 'speed_down', label: '속도 느리게' },
    { id: 'toggle', label: '재생 / 일시정지' },
    { id: 'mirror', label: '좌우 반전(거울)' },
  ];
  const DEFAULT_KEYS = {
    prev: ['KeyP', 'ArrowLeft', 'PageUp', 'Digit4', 'Numpad4'],
    next: ['KeyN', 'ArrowRight', 'PageDown', 'Digit6', 'Numpad6'],
    speed_up: ['ArrowUp', 'Digit8', 'Numpad8', 'Equal', 'NumpadAdd'],
    speed_down: ['ArrowDown', 'Digit2', 'Numpad2', 'Minus', 'NumpadSubtract'],
    toggle: ['Space', 'Enter', 'NumpadEnter', 'Digit0', 'Digit5', 'Numpad0', 'Numpad5'],
    mirror: ['KeyM'],
  };
  let customKeys = {};
  try { customKeys = JSON.parse(localStorage.getItem(KEY_STORE) || '{}') || {}; } catch (e) { customKeys = {}; }
  let capturing = null;   // 단축키 지정 중인 동작 id

  function keyMap() {
    // 사용자가 지정한 키가 기본값보다 먼저(우선) 잡힌다 → 같은 키가 두 동작을 부르지 않는다
    const map = {};
    KEY_ACTIONS.forEach(a => (customKeys[a.id] || []).forEach(code => { if (!map[code]) map[code] = a.id; }));
    KEY_ACTIONS.forEach(a => (DEFAULT_KEYS[a.id] || []).forEach(code => { if (!map[code]) map[code] = a.id; }));
    return map;
  }

  function keyLabel(code) {
    const named = {
      Space: 'Space', Enter: 'Enter', NumpadEnter: '넘패드Enter', Escape: 'Esc',
      ArrowLeft: '←', ArrowRight: '→', ArrowUp: '↑', ArrowDown: '↓',
      PageUp: 'PageUp', PageDown: 'PageDown', Home: 'Home', End: 'End',
      Equal: '=', Minus: '-', NumpadAdd: '넘패드+', NumpadSubtract: '넘패드-',
      NumpadMultiply: '넘패드*', NumpadDivide: '넘패드/', NumpadDecimal: '넘패드.',
      Backspace: 'Backspace', Tab: 'Tab', Comma: ',', Period: '.', Slash: '/',
    };
    if (named[code]) return named[code];
    let m = /^Key([A-Z])$/.exec(code);
    if (m) return m[1];
    m = /^Digit(\d)$/.exec(code);
    if (m) return m[1];
    m = /^Numpad(\d)$/.exec(code);
    if (m) return '넘패드' + m[1];
    return String(code || '').replace(/^Numpad/, '넘패드');
  }

  function actionKeys(id) {
    const mine = customKeys[id];
    return (mine && mine.length) ? mine : (DEFAULT_KEYS[id] || []);
  }

  function runAction(id) {
    if (id === 'prev') jumpItem(activeIndex - 1);
    else if (id === 'next') jumpItem(activeIndex + 1);
    else if (id === 'speed_up') setSpeed(speed + 4);
    else if (id === 'speed_down') setSpeed(speed - 4);
    else if (id === 'toggle') togglePlay();
    else if (id === 'mirror') $('#pmirror').click();
  }

  function renderKeys() {
    const list = $('#ks-list');
    if (!list) return;
    list.innerHTML = KEY_ACTIONS.map(a => {
      const isCustom = !!(customKeys[a.id] && customKeys[a.id].length);
      const chips = actionKeys(a.id)
        .map(c => `<span class="kchip${isCustom ? ' custom' : ''}">${esc(keyLabel(c))}</span>`).join('');
      const cap = capturing === a.id;
      return `<div class="ksrow${cap ? ' capturing' : ''}" data-act="${a.id}">
        <span class="ksname">${esc(a.label)}</span>
        <span class="kskeys">${cap ? '<i>키를 누르세요… (Esc 취소)</i>' : chips}</span>
        <button type="button" class="kbtn" data-bind="${a.id}">키 지정</button>
      </div>`;
    }).join('');
    const sheet = $('#keysheet');
    if (sheet) sheet.classList.toggle('hidden', sheet.dataset.open !== '1');
  }

  function refreshHint() {
    const hint = $('#phint');
    if (!hint) return;
    const pick = (id, n) => actionKeys(id).slice(0, n).map(keyLabel).join('/');
    hint.textContent = `이전 ${pick('prev', 3)} · 재생 ${pick('toggle', 2)} · 다음 ${pick('next', 3)}`
      + ` · 속도 ${pick('speed_up', 2)}/${pick('speed_down', 2)} · 거울 ${pick('mirror', 1)}`;
  }

  function openKeys(open) {
    const sheet = $('#keysheet');
    if (!sheet) return;
    sheet.dataset.open = open ? '1' : '0';
    sheet.classList.toggle('hidden', !open);
    capturing = null;
    renderKeys();
  }

  function todayStr() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function toast(msg) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.add('show');
    setTimeout(() => el.classList.remove('show'), 1800);
  }

  async function boot() {
    await window.ND.readyPromise;
    API = window.ND;
    if (!API.me) {
      // 기자·데스크 로그인 없이 열 수 있도록 로그인 화면으로 보낸다(로그인 후 돌아옴).
      location.href = 'index.html?next=' + encodeURIComponent(location.pathname.split('/').pop() + location.search);
      return;
    }
    if (!date) date = todayStr();
    $('#pdate').value = date;
    applyFont();
    applyMirror();
    $('#pspeed').value = speed; $('#pspeed-val').textContent = speed;
    $('#pfont').value = fontSize; $('#pfont-val').textContent = fontSize;
    bind();
    syncHeader();
    window.addEventListener('resize', syncHeader);
    if (window.ResizeObserver) new ResizeObserver(syncHeader).observe($('#ptop'));
    await loadBranding();
    await loadNewsList();
    await loadScript(true);
    startPolling();
  }

  function bind() {
    $('#pplay').addEventListener('click', togglePlay);
    $('#pprev').addEventListener('click', () => jumpItem(activeIndex - 1));
    $('#pnext').addEventListener('click', () => jumpItem(activeIndex + 1));
    $('#pspeed').addEventListener('input', (e) => {
      speed = Number(e.target.value); $('#pspeed-val').textContent = speed;
      localStorage.setItem('nd.p.speed', String(speed));
    });
    $('#pfont').addEventListener('input', (e) => {
      fontSize = Number(e.target.value); $('#pfont-val').textContent = fontSize;
      localStorage.setItem('nd.p.font', String(fontSize)); applyFont();
    });
    $('#pmirror').addEventListener('click', () => {
      mirrored = !mirrored; localStorage.setItem('nd.p.mirror', mirrored ? '1' : '0');
      applyMirror();
    });
    $('#prefresh').addEventListener('click', () => loadScript(false, true));
    $('#pclose').addEventListener('click', () => window.close());
    $('#pnews-sel').addEventListener('change', async (e) => {
      news = e.target.value;
      refreshUrl();
      await loadScript(true);
    });
    $('#pdate').addEventListener('change', async (e) => {
      date = e.target.value || todayStr();
      refreshUrl();
      await loadScript(true);
    });
    $('#jump').addEventListener('click', (e) => {
      const b = e.target.closest('[data-idx]');
      if (b) jumpItem(Number(b.dataset.idx));
    });
    // 단축키 패널
    $('#pkeys').addEventListener('click', () => openKeys($('#keysheet').dataset.open !== '1'));
    $('#ks-close').addEventListener('click', () => openKeys(false));
    $('#ks-reset').addEventListener('click', () => {
      customKeys = {};
      localStorage.removeItem(KEY_STORE);
      renderKeys(); refreshHint();
      toast('단축키를 기본값으로 되돌렸습니다.');
    });
    $('#ks-list').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-bind]');
      if (!btn) return;
      capturing = btn.dataset.bind;
      renderKeys();
    });

    document.addEventListener('keydown', (e) => {
      // 단축키 지정 중 — 눌린 키를 그 동작에 저장한다(넘패드·펑션키·일반키 모두)
      if (capturing) {
        e.preventDefault();
        e.stopPropagation();
        if (e.code === 'Escape') { capturing = null; renderKeys(); return; }
        const id = capturing;
        customKeys[id] = [e.code];
        try { localStorage.setItem(KEY_STORE, JSON.stringify(customKeys)); } catch (err) { /* 저장 실패해도 이번엔 동작 */ }
        capturing = null;
        renderKeys(); refreshHint();
        const act = KEY_ACTIONS.find(a => a.id === id);
        toast((act ? act.label : id) + ' → ' + keyLabel(e.code) + ' 로 바꿨습니다.');
        return;
      }
      const tag = (e.target.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      if ($('#keysheet') && $('#keysheet').dataset.open === '1') {
        if (e.code === 'Escape') { e.preventDefault(); openKeys(false); }
        return;
      }
      const action = keyMap()[e.code];
      if (!action) return;
      e.preventDefault();
      runAction(action);
    });
    // 손으로 스크롤하면 잠시 멈춘다(아나운서가 위치를 잡을 때)
    window.addEventListener('wheel', () => { if (playing) pause(); }, { passive: true });
    window.addEventListener('touchmove', () => { if (playing) pause(); }, { passive: true });
    window.addEventListener('scroll', onScroll, { passive: true });
    renderKeys();
    refreshHint();
  }

  function setSpeed(v) {
    speed = Math.max(8, Math.min(140, Math.round(v)));
    $('#pspeed').value = speed; $('#pspeed-val').textContent = speed;
    localStorage.setItem('nd.p.speed', String(speed));
  }
  function applyFont() { document.documentElement.style.setProperty('--fs', fontSize + 'px'); }
  function syncHeader() {
    const h = $('#ptop').offsetHeight || 58;
    document.documentElement.style.setProperty('--hdr', h + 'px');
  }
  function applyMirror() { document.body.classList.toggle('mirror', mirrored); }
  function refreshUrl() {
    const u = new URL(location.href);
    u.searchParams.set('date', date);
    u.searchParams.set('news', news);
    history.replaceState(null, '', u.toString());
  }

  async function loadBranding() {
    try {
      const b = await API.getBranding();
      const el = $('#plogo');
      if (b && b.logo_data) {
        el.innerHTML = `<img class="plogo-img" src="${b.logo_data}" alt="로고">`;
        el.classList.add('has-img');
        const img = el.querySelector('img');
        img.addEventListener('load', () => {
          try {
            const c = document.createElement('canvas'); c.width = 40; c.height = 40;
            const ctx = c.getContext('2d'); ctx.drawImage(img, 0, 0, 40, 40);
            const px = ctx.getImageData(0, 0, 40, 40).data;
            let sum = 0, n = 0;
            for (let i = 0; i < px.length; i += 4) if (px[i + 3] > 40) { sum += 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2]; n++; }
            if (n && sum / n < 140) img.style.filter = 'brightness(0) invert(1)';
          } catch (e) {}
        });
      }
    } catch (e) { /* 무시 */ }
  }

  async function loadNewsList() {
    const sel = $('#pnews-sel');
    try {
      const progs = await API.listPrograms();
      if (!news) news = (progs[0] || {}).id || '';
      sel.innerHTML = progs.map(p => `<option value="${esc(p.id)}" ${p.id === news ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
      refreshUrl();
    } catch (e) {
      sel.innerHTML = '<option>뉴스 없음</option>';
    }
  }

  async function loadScript(resetScroll, manual) {
    $('#psync').textContent = '불러오는 중';
    let data;
    try {
      data = await API.cueScript(date, news);
    } catch (e) {
      if (e.status === 404) {
        renderEmpty();
        $('#psync').textContent = '큐시트 없음';
        return;
      }
      $('#psync').textContent = '오류';
      toast(e.message || '불러오지 못했습니다.');
      return;
    }
    const sig = [data.updated_at, data.rev, data.items.length, data.status].join('|');
    const changed = sig !== signature;
    script = data;
    signature = sig;
    $('#pnews').textContent = data.news_name || '';
    const st = data.staff || {};
    const staffParts = [['작성', st.writer], ['아나운서', st.anchor], ['TD', st.td], ['PD', st.pd]]
      .filter(([, v]) => v).map(([k, v]) => k + ' ' + v);
    if ($('#pstaff')) $('#pstaff').textContent = staffParts.length ? staffParts.join(' · ') : '—';
    syncHeader();
    $('#pstatus').textContent = (data.status === 'confirmed' ? '확정' : '작성중') + ' · ' +
      data.items.length + '건 · ' + mmss(data.total_duration_sec);
    $('#pstatus').className = 'pchip ' + (data.status === 'confirmed' ? 'ok' : '');
    $('#psync').textContent = '동기화 ' + new Date().toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    if (changed || resetScroll) {
      const ratio = resetScroll ? 0 : (document.body.scrollHeight - innerHeight > 0
        ? window.scrollY / (document.body.scrollHeight - innerHeight) : 0);
      render();
      if (resetScroll) window.scrollTo(0, 0);
      else if (ratio > 0) window.scrollTo(0, ratio * (document.body.scrollHeight - innerHeight));
      if (manual) toast('큐시트를 새로 불러왔습니다.');
      else if (!resetScroll) toast('데스크 편성이 반영되었습니다.');
    }
  }

  function renderEmpty() {
    $('#script').innerHTML = '<p class="loading">이 뉴스·날짜의 큐시트가 아직 없습니다.<br>데스크에서 기사를 편성하고 확정하면 여기에 나타납니다.</p>';
    $('#jump').innerHTML = '';
  }

  function render() {
    const items = script.items || [];
    if (!items.length) return renderEmpty();
    const READ = { male: '남자 앵커', female: '여자 앵커', both: '남+여 투샷', vcr: 'VCR 완제품',
                   male_vcr: '남자 앵커·VCR', female_vcr: '여자 앵커·VCR', both_vcr: '투샷·VCR' };
    $('#jump').innerHTML = items.map((it, i) => `
      <button type="button" data-idx="${i}" class="${it.status === 'ON AIR' ? 'onair' : ''}">
        <b>${String(it.order).padStart(2, '0')}</b> ${esc(it.title)}
      </button>`).join('');

    const html = items.map((it, i) => {
      const paras = paragraphs(it.body);
      return `
      <section class="item ${it.status === 'SKIP' ? 'skip' : ''} ${it.status === 'ON AIR' ? 'onair' : ''}" data-idx="${i}" id="it-${i}">
        <div class="ihead">
          <span class="onum">${String(it.order).padStart(2, '0')}</span>
          <span class="badge ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span>
          ${it.read ? `<span class="readchip r-${esc(it.read)}">${READ[it.read] || ''}</span>` : ''}
          ${it.custom ? `<span class="kindchip">${esc(it.type || '비기사')}</span>` : ''}
          <span class="ititle">${esc(it.title)}</span>
          ${it.breaking ? '<span class="brk">속보</span>' : ''}
          <span class="idur">${esc(it.duration_text)} · ${esc(it.start_text)}</span>
          <span class="ist">${esc(it.status)}</span>
        </div>
        ${it.clip_id ? `<div class="clip">클립 ${esc(it.clip_id)}</div>` : ''}
        ${(it.subtitles || []).length ? `<div class="cc">${it.subtitles.map(s => `<span>${esc(s)}</span>`).join('')}</div>` : ''}
        ${it.anchor ? `<div class="anchor"><span class="tag">앵커</span>${paragraphs(it.anchor)}</div>` : ''}
        ${paras ? `<div class="body">${paras}</div>` : ''}
        ${it.note ? `<div class="note">${esc(it.note)}</div>` : ''}
      </section>`;
    }).join('<div class="sep"></div>');
    $('#script').innerHTML = html;
    detectActive();
  }

  function splitBody(body) {
    return String(body || '').split(/\n+/).map(s => s.trim()).filter(Boolean);
  }
  function paragraphs(text) {
    return splitBody(text).map(p => `<p>${esc(p)}</p>`).join('');
  }

  /* ── 자동 스크롤 ── */
  function togglePlay() { playing ? pause() : play(); }
  function play() {
    if (!script || !(script.items || []).length) return;
    playing = true;
    $('#pplay').textContent = '❚❚';
    $('#pplay').classList.add('on');
    lastTs = performance.now();
    lastY = window.scrollY;
    rafId = requestAnimationFrame(tick);
  }
  function pause() {
    playing = false;
    $('#pplay').textContent = '▶';
    $('#pplay').classList.remove('on');
    if (rafId) cancelAnimationFrame(rafId);
    rafId = null;
  }
  function tick(ts) {
    if (!playing) return;
    const dt = Math.min(0.1, (ts - lastTs) / 1000);
    lastTs = ts;
    const max = document.body.scrollHeight - window.innerHeight;
    if (window.scrollY >= max - 1) { pause(); return; }
    const next = Math.min(max, window.scrollY + speed * dt);
    window.scrollTo(0, next);
    rafId = requestAnimationFrame(tick);
  }

  function onScroll() { detectActive(); }

  function detectActive() {
    const secs = Array.from(document.querySelectorAll('.item'));
    if (!secs.length) return;
    const line = window.innerHeight * 0.32;
    let idx = 0;
    secs.forEach((sec, i) => { if (sec.getBoundingClientRect().top <= line) idx = i; });
    if (idx !== activeIndex) {
      activeIndex = idx;
      document.body.dataset.activeIndex = String(activeIndex);
      document.querySelectorAll('#jump button').forEach((b, i) => b.classList.toggle('on', i === idx));
      const jb = document.querySelector('#jump button.on');
      if (jb && jb.parentElement) {
        const p = jb.parentElement;
        if (jb.offsetLeft < p.scrollLeft || jb.offsetLeft + jb.offsetWidth > p.scrollLeft + p.clientWidth) {
          p.scrollTo({ left: jb.offsetLeft - 40, behavior: 'smooth' });
        }
      }
    }
    window.__activeIndex = idx;
  }

  function jumpItem(i) {
    if (!script || !script.items) return;
    const items = script.items;
    const clamped = Math.max(0, Math.min(items.length - 1, i));
    const el = document.getElementById('it-' + clamped);
    if (!el) return;
    pause();
    activeIndex = clamped;
    document.body.dataset.activeIndex = String(activeIndex);   // 현재 꼭지(점검·자동화용)
    window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 108, behavior: 'smooth' });
    setTimeout(detectActive, 320);
  }

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => { if (!document.hidden) loadScript(false); }, 8000);
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
