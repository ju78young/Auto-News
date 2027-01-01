/* 프롬프터 — 큐시트(뉴스별) 연동. 데스크 편성 변경을 주기적으로 받아 자동 반영한다. */
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  /* v2.1.1 — 컨트롤 버튼을 아이콘 + 짧은 한글 라벨로 바꿔 끼운다(기존 ID·클래스 유지) */
  function setBtn(btn, icon, label) {
    if (!btn) return;
    btn.innerHTML = `<svg class="pic" aria-hidden="true"><use href="#${icon}"/></svg><span class="plbl">${label}</span>`;
    if (label) btn.setAttribute('aria-label', label);
  }
  const H = () => window.ND.helpers;
  const esc = (t) => H().esc(t);
  const mmss = (s) => H().mmss(s);
  const qs = new URLSearchParams(location.search);

  let API = null;
  let news = qs.get('news') || '';
  let date = qs.get('date') || '';
  // v2.1.6 — 큐시트의 ▷ 프롬프터 버튼에서 바로 넘어오면(autostart=1) 그 큐시트로 즉시 실행한다
  const autostart = qs.get('autostart') === '1';
  let startItem = qs.get('item') || qs.get('start') || '';
  let autoStarted = false;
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
  let ttsCtl = null;
  let ttsIndex = -1;
  let liveTimer = null;
  let liveSeq = '';
  let evTimer = null;
  let liveUnsub = null;

  /* ───────── v2.0.2 — 프롬프터 보강 · 음성 자동 스크롤 3단(꺼짐/볼륨 감지/단어 추적) ───────── */
  const ANCHOR_IMG = {
    male: 'assets/icons/anchor_m.png', female: 'assets/icons/anchor_f.png', both: 'assets/icons/anchor_2s.png',
    male_vcr: 'assets/icons/anchor_m.png', female_vcr: 'assets/icons/anchor_f.png', both_vcr: 'assets/icons/anchor_2s.png',
  };
  let pOnly = localStorage.getItem('nd.p.only') === '1';
  let shownItems = [];
  let voiceMode = localStorage.getItem('nd.p.voice') || 'off';
  if (!['off', 'volume', 'word'].includes(voiceMode)) voiceMode = 'off';
  // v2.2.5 — 열면 항상 '수동 대기'로 시작한다. 마지막 음성 방식(볼륨 감지/단어 추적)은 기억해 두었다가 [음성] 을 누를 때 바로 켠다.
  let lastVoiceFlavor = localStorage.getItem('nd.p.vlast') || 'volume';
  if (!['volume', 'word'].includes(lastVoiceFlavor)) lastVoiceFlavor = 'volume';
  if (voiceMode !== 'off') { lastVoiceFlavor = voiceMode; voiceMode = 'off'; }
  let jumpPin = null;               // 방금 넘긴 꼭지 — 짧은 꼭지 옆에서 detectActive 가 다음 꼭지로 넘겨짚지 않게 고정
  let voicePausedByUser = false;
  let voiceHoldUntil = 0;          // 휠/터치 조작 직후 잠시 수동 제어 우선
  let wordHoldUntil = 0;
  let wordCursor = 0;              // 단어 추적 전진 전용 기준선(문서 Y)
  let wordStream = null, wordCtx = null, wordAnalyser = null, wordBuf = null, wordRaf = 0;
  let wordThreshold = Number(localStorage.getItem('nd.p.vthr') || 16);
  let wordMicId = localStorage.getItem('nd.p.mic') || '';
  let wordRec = null, wordRecActive = false;
  let wordLastPartial = '';
  /* 향후 로컬 Whisper 서버 연동 어댑터 슬롯(사내 오프라인용):
     localStorage 'nd.p.whisper' 에 ws:// 또는 http:// 주소를 넣으면 쓸 수 있는 자리만 잡아 둔다. */
  const LOCAL_WHISPER_ENDPOINT = localStorage.getItem('nd.p.whisper') || '';
  function connectLocalWhisper() {
    if (!LOCAL_WHISPER_ENDPOINT) return null;
    try {
      if (/^wss?:\/\//i.test(LOCAL_WHISPER_ENDPOINT) && window.WebSocket) {
        const ws = new WebSocket(LOCAL_WHISPER_ENDPOINT);
        ws.onmessage = (ev) => { try { const d = JSON.parse(ev.data); if (d && d.text) wordAdvanceFromText(d.text); } catch (e) {} };
        return ws;
      }
    } catch (e) {}
    return null;
  }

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
    const thrEl = $('#pvoice-threshold');
    if (thrEl) { thrEl.value = wordThreshold; $('#pvoice-threshold-val').textContent = wordThreshold; }
    const mark = $('#pvoice-thr-mark'); if (mark) mark.style.left = Math.round(wordThreshold / 60 * 100) + '%';
    bind();
    syncHeader();
    window.addEventListener('resize', syncHeader);
    if (window.ResizeObserver) new ResizeObserver(syncHeader).observe($('#ptop'));
    await loadBranding();
    await loadNewsList();
    await loadScript(true);
    liveSeq = (script && script.breaking_event && script.breaking_event.seq) || '';
    initTts();
    watchEvents();
    startPolling();
    setTimeout(applyAutoStart, 80);
  }

  /* 큐시트에서 넘어온 즉시 실행: 선택한 행부터 보여 주고 autostart=1 이면 자동 스크롤을 바로 시작 */
  function applyAutoStart() {
    if (autoStarted) return;
    autoStarted = true;
    const items = shownItems || [];
    if (startItem) {
      let idx = items.findIndex(it => String(it.item_id || it.id || '') === String(startItem));
      if (idx < 0) idx = items.findIndex(it => String(it.article_id || '') === String(startItem));
      if (idx >= 0) {
        const el = document.getElementById('it-' + idx);
        if (el) {
          document.querySelectorAll('.item.start-focus').forEach(x => x.classList.remove('start-focus'));
          el.classList.add('start-focus');
          window.scrollTo(0, itemTargetTop(el));
          jumpPin = { idx, y: window.scrollY };
          activeIndex = idx;
          document.body.dataset.activeIndex = String(idx);
          document.querySelectorAll('#jump button').forEach((b, i) => b.classList.toggle('on', i === idx));
          window.__activeIndex = idx;
          updateNowInfo();
        }
      }
    }
    if (autostart && items.length && voiceMode === 'off') {
      play();
      toast('큐시트에서 바로 왔습니다 — 자동 스크롤 실행 중');
    }
  }

  function bind() {
    $('#pplay').addEventListener('click', togglePlay);
    $('#pprev').addEventListener('click', () => jumpItem(activeIndex - 1));
    $('#pnext').addEventListener('click', () => jumpItem(activeIndex + 1));
    $('#pspeed').addEventListener('input', (e) => {
      speed = Number(e.target.value); $('#pspeed-val').textContent = speed;
      localStorage.setItem('nd.p.speed', String(speed));
    });
    $('#pspeed-dec').addEventListener('click', () => setSpeed(speed - 4));
    $('#pspeed-inc').addEventListener('click', () => setSpeed(speed + 4));
    $('#pfont').addEventListener('input', (e) => {
      fontSize = Number(e.target.value); $('#pfont-val').textContent = fontSize;
      localStorage.setItem('nd.p.font', String(fontSize)); applyFont();
    });
    $('#pfont-dec').addEventListener('click', () => setFontSize(fontSize - 4));
    $('#pfont-inc').addEventListener('click', () => setFontSize(fontSize + 4));
    $('#pmirror').addEventListener('click', () => {
      mirrored = !mirrored; localStorage.setItem('nd.p.mirror', mirrored ? '1' : '0');
      applyMirror();
    });
    $('#pfull').addEventListener('click', toggleFullscreen);
    $('#ponly').addEventListener('click', () => {
      pOnly = !pOnly;
      localStorage.setItem('nd.p.only', pOnly ? '1' : '0');
      updateOnlyBtn(); render();
      toast(pOnly ? 'P(프롬프터) 표시 항목만 봅니다.' : '전체 항목을 봅니다.');
    });
    const vseg = $('#pvoice-mode');
    if (vseg) vseg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-vmode]');
      if (b) setVoiceMode(b.dataset.vmode);
    });
    // v2.2.5 — 수동 / 자동 / 음성 원클릭 전환
    const mbar = $('#pmode');
    if (mbar) mbar.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-mode]');
      if (b) selectMode(b.dataset.mode);
    });
    const thr = $('#pvoice-threshold');
    if (thr) thr.addEventListener('input', () => {
      wordThreshold = Math.max(4, Math.min(60, Number(thr.value) || 16));
      $('#pvoice-threshold-val').textContent = wordThreshold;
      $('#pvoice-thr-mark').style.left = Math.round(wordThreshold / 60 * 100) + '%';
      localStorage.setItem('nd.p.vthr', String(wordThreshold));
    });
    const msel = $('#pmic-sel');
    if (msel) msel.addEventListener('change', () => {
      wordMicId = msel.value || '';
      localStorage.setItem('nd.p.mic', wordMicId);
      if (voiceMode === 'volume') startVolumeMode();
    });
    $('#prefresh').addEventListener('click', () => loadScript(false, true));
    $('#pclose').addEventListener('click', () => window.close());
    const gotop = $('#pgotop');
    if (gotop) gotop.addEventListener('click', () => {
      pause();
      jumpPin = null;
      window.scrollTo({ top: 0, behavior: 'smooth' });
      if (voiceMode !== 'off') { voiceHoldUntil = 0; wordHoldUntil = 0; wordCursor = window.innerHeight * 0.28; }
      detectActive();
    });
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
      if (e.repeat && action === 'toggle') return;   // Space 꾹 누름으로 재생/정지가 연달아 뒤집히지 않게
      e.preventDefault();
      runAction(action);
    });
    // 버튼을 눌러 포커스가 남은 상태에서 Space/Enter 를 놓을 때 그 버튼이 또 눌리지 않게(넘기기 두 번·튕김 방지)
    document.addEventListener('keyup', (e) => {
      if (capturing) return;
      const tag = (e.target.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      if (keyMap()[e.code]) e.preventDefault();
    });
    // 손으로 스크롤하면 즉시 수동으로 잡는다(아나운서가 위치를 잡을 때) — 자동 스크롤은 멈추고, 음성 추적은 잠시 양보
    const manualYield = () => {
      if (playing) pause();
      if (voiceMode !== 'off') {
        voiceHoldUntil = performance.now() + 2500;
        wordHoldUntil = performance.now() + 3000;
        if (voiceMode === 'word') wordCursor = window.scrollY + window.innerHeight * 0.28;
        setVoiceState('수동 제어 우선', 'warn');
      }
      updateModeUi();
    };
    window.addEventListener('wheel', manualYield, { passive: true });
    window.addEventListener('touchmove', manualYield, { passive: true });
    window.addEventListener('scroll', onScroll, { passive: true });
    document.addEventListener('fullscreenchange', () => {
      const b = $('#pfull');
      if (b) setBtn(b, document.fullscreenElement ? 'p-full-exit' : 'p-full', document.fullscreenElement ? '전체화면 해제' : '전체화면');
    });
    renderKeys();
    refreshHint();
    updateOnlyBtn();
    applyVoiceUi();
  }

  function setFontSize(v) {
    fontSize = Math.max(26, Math.min(110, Math.round(v)));
    $('#pfont').value = fontSize; $('#pfont-val').textContent = fontSize;
    localStorage.setItem('nd.p.font', String(fontSize)); applyFont();
  }
  function toggleFullscreen() {
    const el = document.documentElement;
    if (!document.fullscreenElement) {
      if (el.requestFullscreen) el.requestFullscreen().catch(() => toast('이 브라우저에서는 전체화면을 열 수 없습니다.'));
    } else if (document.exitFullscreen) document.exitFullscreen().catch(() => {});
  }
  function updateOnlyBtn() {
    const b = $('#ponly'); if (!b) return;
    b.classList.toggle('on', pOnly);
    setBtn(b, pOnly ? 'p-eye' : 'p-filter', pOnly ? '전체 보기' : 'P만 보기');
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
    // '← 큐시트로' — 보던 날짜·뉴스의 큐시트로 정확히 돌아간다
    const bk = $('#pback');
    if (bk) bk.href = 'index.html?view=cuesheet&date=' + encodeURIComponent(date) + '&news=' + encodeURIComponent(news);
  }

  async function loadBranding() {
    const el = $('#plogo');
    const useDefault = () => {
      if (!el) return;
      el.innerHTML = '<img class="plogo-img" src="assets/ubc_logo.png" alt="UBC 울산방송">';
      el.classList.add('has-img');
    };
    try {
      const b = await API.getBranding();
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
      } else { useDefault(); }
    } catch (e) { useDefault(); }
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

  /* v2.0.2 UX — 원고 내용(제목·앵커·본문·자막·순서) 변경 감지용 로컬 서명.
     서버가 content_sig 를 주지 않는 옛 서버·클라우드 구버전도 본문 변경을 놓치지 않게 한다. */
  function localSig(items) {
    return JSON.stringify((items || []).map(it => [it.order, it.item_id || it.id, it.article_id, !!it.custom,
      it.title || '', it.type || '', it.anchor || '', it.body || '', it.subtitles || [], it.clip_id || '',
      it.embargo_at || '', it.status || '', !!it.breaking, !!it.prompter, it.fmt || '', it.mic || '',
      it.article_status || '', !!it.article_missing, Number(it.duration_sec) || 0, it.note || '']));
  }

  /* 읽던 위치(화면 32% 줄)에 있던 꼭지를 기억해 두었다가 다시 그린 뒤 같은 자리로 돌린다.
     전체를 다시 그려도 아나운서가 보던 위치·재생 지점이 첫 줄로 튀지 않는다. */
  function captureReadingAnchor() {
    const secs = Array.from(document.querySelectorAll('#script .item'));
    if (!secs.length) return null;
    const line = window.innerHeight * 0.32;
    let cur = secs[0];
    for (const s of secs) { if (s.getBoundingClientRect().top <= line) cur = s; else break; }
    return { itemId: cur.dataset.itemId || '', articleId: cur.dataset.articleId || '', title: cur.dataset.title || '',
             offset: cur.getBoundingClientRect().top, scrollY: window.scrollY };
  }
  function restoreReadingAnchor(anchor) {
    if (!anchor) return;
    const secs = Array.from(document.querySelectorAll('#script .item'));
    if (!secs.length) return;
    let target = null;
    if (anchor.itemId) target = secs.find(s => (s.dataset.itemId || '') === anchor.itemId) || null;
    if (!target && anchor.articleId) {
      target = secs.find(s => (s.dataset.articleId || '') === anchor.articleId && (s.dataset.title || '') === anchor.title)
        || secs.find(s => (s.dataset.articleId || '') === anchor.articleId) || null;
    }
    if (!target && anchor.title) target = secs.find(s => (s.dataset.title || '') === anchor.title) || null;
    if (!target) { window.scrollTo(0, Math.max(0, anchor.scrollY || 0)); return; }
    const top = target.getBoundingClientRect().top + window.scrollY;
    window.scrollTo(0, Math.max(0, top - anchor.offset));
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
    // 날짜·뉴스가 정확히 일치하는 큐시트만 표시한다(다른 프로그램 원고가 섞여 나오는 것을 막는다)
    if (data && (String(data.date || '') !== String(date || '') ||
                 (news && data.news_id && String(data.news_id) !== String(news)))) {
      renderMismatch(data);
      return;
    }
    const items = data.items || [];
    const sig = [data.updated_at, data.rev, data.status, items.length,
                 data.content_sig || localSig(items)].join('|');
    const changed = sig !== signature;
    script = data;
    signature = sig;
    liveSeq = liveSeq || ((data.breaking_event && data.breaking_event.seq) || '');
    $('#pnews').textContent = data.news_name || '';
    const st = data.staff || {};
    const staffParts = [['작성', st.writer], ['아나운서', st.anchor], ['TD', st.td], ['PD', st.pd]]
      .filter(([, v]) => v).map(([k, v]) => k + ' ' + v);
    if ($('#pstaff')) $('#pstaff').textContent = staffParts.length ? staffParts.join(' · ') : '—';
    syncHeader();
    $('#pstatus').textContent = (data.status === 'confirmed' ? '확정' : '작성중') + ' · ' +
      items.length + '건 · ' + mmss(data.total_duration_sec) + (pOnly ? ' · P만 보기' : '');
    $('#pstatus').className = 'pchip ' + (data.status === 'confirmed' ? 'ok' : '');
    $('#psync').textContent = '동기화 ' + new Date().toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    if (changed || resetScroll) {
      const anchor = resetScroll ? null : captureReadingAnchor();
      render(anchor);
      if (resetScroll) window.scrollTo(0, 0);
      if (manual) toast('큐시트를 새로 불러왔습니다.');
      else if (!resetScroll && changed) toast('최신 원고가 반영되었습니다.');
      applyTtsHighlight();
    }
  }

  /* ───────── v2.2 실시간 속보 반영 · TTS 오디오 초안 리허설 ───────── */
  function showLive(action, title) {
    const el = $('#plive');
    if (!el) return;
    const map = { breaking_insert: ['🚨', '속보 반영됨', 'breaking'], breaking_on: ['🚨', '속보 반영됨', 'breaking'],
                  breaking_replace: ['⚡', '큐시트 긴급 변경', 'breaking'], breaking_clear: ['✅', '속보 해제됨', 'clear'] };
    const m = map[action] || ['⚡', '큐시트 긴급 변경', 'breaking'];
    el.className = 'plive ' + m[2];
    el.innerHTML = `<b>${m[0]} ${m[1]}</b>${title ? ` · <span>${esc(title)}</span>` : ''}`;
    el.classList.remove('hidden');
    clearTimeout(liveTimer);
    liveTimer = setTimeout(() => el.classList.add('hidden'), 8000);
    toast(m[0] + ' ' + m[1] + (title ? ' · ' + title : ''));
  }

  async function handleRealtimeCue(ev) {
    const prevSeq = liveSeq;
    await loadScript(false);
    if (!script) return;
    const be = script.breaking_event || {};
    const seq = String(be.seq || '');
    if (seq && seq !== prevSeq) {
      liveSeq = seq;
      showLive(be.action || 'cue_update', be.title || '');
    } else if (ev && ev.type === 'cue_change' && ev.action && String(ev.action).startsWith('breaking')) {
      showLive(ev.action, ev.title || '');
    }
  }

  function watchEvents() {
    if (!window.NDEvents) return;
    liveUnsub = NDEvents.subscribe((ev) => {
      if (!ev || !ev.type) return;
      if (ev.type === 'cue_change') {
        if (ev.date && date && ev.date !== date) return;
        if (ev.news && news && ev.news !== news) return;
        clearTimeout(evTimer);
        evTimer = setTimeout(() => handleRealtimeCue(ev), 60);
      } else if (ev.type === 'change') {
        clearTimeout(evTimer);
        evTimer = setTimeout(() => handleRealtimeCue(ev), 120);
      }
    });
  }

  function applyTtsHighlight() {
    const st = ttsCtl ? ttsCtl.player.getState() : 'idle';
    const active = ttsIndex >= 0 && (st === 'playing' || st === 'paused');
    $$('#script .item').forEach((el, i) => el.classList.toggle('tts-now', active && i === ttsIndex));
    const bar = $('#ptts-bar');
    if (bar && (st === 'playing' || st === 'paused')) bar.classList.remove('hidden');
  }

  function initTts() {
    const bar = $('#ptts-bar');
    if (!bar || !window.NDTTS) return;
    ttsCtl = NDTTS.mountBar(bar, {
      rateKey: 'nd.p.tts.rate', voiceKey: 'nd.p.tts.voice',
      getSegments: () => shownItems.map(it => ({
        id: it.item_id || it.id || '',
        title: (it.breaking ? '🚨 속보 · ' : '') + (it.title || ''),
        text: [it.anchor || '', it.body || ''].filter(x => String(x).trim()).join('\n'),
      })),
      getStartIndex: () => (activeIndex >= 0 ? activeIndex : 0),
      emptyMessage: '읽을 원고가 없습니다.',
      onIndex: (i, seg) => {
        ttsIndex = i;
        applyTtsHighlight();
        if (seg && i >= 0) {
          const el = document.querySelector(`#script .item[data-idx="${i}"]`);
          if (el) { try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) {} }
        }
      },
      onState: (st) => { if (st === 'idle' || st === 'ended') ttsIndex = -1; applyTtsHighlight(); },
      onError: (msg) => toast(msg),
    });
    const btn = $('#ptts');
    if (btn) btn.addEventListener('click', (e) => {
      e.preventDefault(); e.stopPropagation();
      bar.classList.remove('hidden');
      ttsCtl.toggle();
    });
    bar.addEventListener('click', (e) => e.stopPropagation());
    bar.addEventListener('keydown', (e) => e.stopPropagation());
  }

  function filterBarHtml(totalCount, shownCount) {
    if (!pOnly) return '<div id="pfilter" class="pfilter hidden"></div>';
    return `<div id="pfilter" class="pfilter" role="status">`
      + `P(프롬프터) 표시 항목만 보기 — 전체 ${totalCount}건 중 ${shownCount}건만 표시 중`
      + `<span class="pf-hint">[전체 보기]를 누르면 전체 큐시트가 보입니다.</span></div>`;
  }

  function renderEmpty() {
    $('#script').innerHTML = '<div id="pfilter" class="pfilter hidden"></div>'
      + '<p class="loading">이 뉴스·날짜의 큐시트가 아직 없습니다.<br>데스크에서 기사를 편성하고 확정하면 여기에 나타납니다.</p>';
    $('#jump').innerHTML = '';
    shownItems = []; activeIndex = -1; jumpPin = null;
    updateNowInfo();
  }

  function renderMismatch(data) {
    script = null; signature = ''; shownItems = []; activeIndex = -1; jumpPin = null;
    $('#script').innerHTML = '<div id="pfilter" class="pfilter hidden"></div>'
      + `<p class="loading">요청한 날짜·뉴스와 다른 큐시트입니다. 표시하지 않았습니다.<br>`
      + `요청 ${esc(date)} · ${esc(news)} / 받은 ${esc((data && data.date) || '')} · ${esc((data && data.news_id) || '')}</p>`;
    $('#jump').innerHTML = '';
    $('#psync').textContent = '날짜·뉴스 불일치';
    updateNowInfo();
  }

  function render(anchor) {
    if (anchor === undefined) anchor = captureReadingAnchor();
    const allItems = (script && script.items) || [];
    const items = pOnly ? allItems.filter(x => x.prompter) : allItems;
    shownItems = items;
    // 머리 상태줄에도 현재 필터 상태를 분명히 적는다(P만 보기로 일부만 보이는 중임을 오해하지 않게)
    const stEl = $('#pstatus');
    if (stEl && script) {
      stEl.textContent = (script.status === 'confirmed' ? '확정' : '작성중') + ' · ' +
        allItems.length + '건 · ' + mmss(script.total_duration_sec) +
        (pOnly ? ' · P만 보기 ' + items.length + '/' + allItems.length : '');
    }
    if (!allItems.length) return renderEmpty();
    if (!items.length) {
      $('#jump').innerHTML = '';
      $('#script').innerHTML = filterBarHtml(allItems.length, 0)
        + '<p class="loading">프롬프터(P) 표시가 켜진 항목이 없습니다.<br>[전체 보기]를 누르면 전체 큐시트가 보입니다.</p>';
      restoreReadingAnchor(anchor);
      activeIndex = -1; updateNowInfo();
      return;
    }
    const READ = { male: '남자 앵커', female: '여자 앵커', both: '남+여 투샷', vcr: 'VCR 완제품',
                   male_vcr: '남자 앵커·VCR', female_vcr: '여자 앵커·VCR', both_vcr: '투샷·VCR' };
    $('#jump').innerHTML = items.map((it, i) => `
      <button type="button" data-idx="${i}" class="${it.status === 'ON AIR' ? 'onair' : ''}">
        <b>${String(it.order).padStart(2, '0')}</b> ${esc(it.title)}
      </button>`).join('');

    const html = items.map((it, i) => {
      const paras = paragraphs(it.body);
      const aimg = ANCHOR_IMG[it.read] ? `<img class="panchor" src="${ANCHOR_IMG[it.read]}" alt="${esc((READ[it.read] || '').slice(0, 2))}" title="${esc(READ[it.read] || '')}">` : '';
      const fmt = it.fmt || (it.custom ? (it.type && it.type !== '기타' ? it.type : '') : '');
      const micOn = (it.mic === 'on') || it.mic_on === true;
      const stChip = it.article_missing
        ? '<span class="stchip err" title="원본 기사가 삭제되어 이전 원고를 표시하지 않습니다">원본 기사 삭제됨</span>'
        : (it.article_status && it.article_status !== 'approved'
          ? `<span class="stchip st-${esc(it.article_status)}" title="기사 상태">${esc(it.article_status_label || STATUS_LABEL_P[it.article_status] || it.article_status)}</span>` : '');
      return `
      <section class="item ${it.status === 'SKIP' ? 'skip' : ''} ${it.skipped ? 'skipped' : ''} ${it.status === 'ON AIR' ? 'onair' : ''}" data-idx="${i}" id="it-${i}" data-item-id="${esc(it.item_id || it.id || '')}" data-article-id="${esc(it.article_id || '')}" data-title="${esc(it.title || '')}">
        <div class="ihead">
          <span class="onum">${String(it.order).padStart(2, '0')}</span>
          ${aimg}
          <span class="badge ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span>
          ${fmt ? `<span class="fmtchip f-${esc(fmt)}">${esc(fmt)}</span>` : ''}
          <span class="micchip ${micOn ? 'on' : 'off'}" title="마이크 ${micOn ? '유지 (말하는 중)' : '끔'}">${micOn ? 'MIC ON · 유지' : 'MIC OFF'}</span>
          ${it.read ? `<span class="readchip r-${esc(it.read)}">${READ[it.read] || ''}</span>` : ''}
          ${it.custom && !it.placeholder && it.type && it.type !== it.title && !(it.type === '기타' && fmt) ? `<span class="kindchip">${esc(it.type || '비기사')}</span>` : ''}
          <span class="ititle">${esc(it.title)}</span>
          ${it.breaking ? '<span class="brk">속보</span>' : ''}
          ${it.skipped ? '<span class="brk skipbrk">SKIP</span>' : ''}
          ${stChip}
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
    $('#script').innerHTML = filterBarHtml(allItems.length, items.length) + html;
    restoreReadingAnchor(anchor);
    resetWordCursor();
    detectActive();
  }
  const STATUS_LABEL_P = { draft: '작성중', submitted: '데스킹 요청', approved: '승인 완료', rejected: '반려' };

  function splitBody(body) {
    return String(body || '').split(/\n+/).map(s => s.trim()).filter(Boolean);
  }
  function paragraphs(text) {
    return splitBody(text).map(p => `<p>${esc(p)}</p>`).join('');
  }

  function updatePlayBtn() {
    const btn = $('#pplay');
    if (!btn) return;
    const on = voiceMode !== 'off' ? !voicePausedByUser : playing;
    setBtn(btn, on ? 'p-pause' : 'p-play', on ? '일시정지' : '재생');
    btn.classList.toggle('on', on);
    updateModeUi();
  }
  /* ── v2.2.5 — 스크롤 모드(수동 대기 / 자동 스크롤 / 음성 추적) ── */
  function chromeH() {
    const top = $('#ptop') ? $('#ptop').offsetHeight : 58;
    const jump = $('#jump') ? $('#jump').offsetHeight : 0;
    return top + jump;
  }
  // 새 꼭지의 맨 위가 고정 헤더·목표 바 바로 아래에 오도록 하는 목표 스크롤 위치
  function itemTargetTop(el) {
    return Math.max(0, el.getBoundingClientRect().top + window.scrollY - chromeH() - 6);
  }
  // 읽고 있는 줄(현재 꼭지 판정 기준) — 상단 바 아래쪽부터 잡고, 큰 화면에서는 화면 32% 줄
  function readingLine() {
    return Math.max(chromeH() + 60, window.innerHeight * 0.32);
  }
  function modeKey() { return voiceMode !== 'off' ? 'voice' : (playing ? 'auto' : 'manual'); }
  function updateNowInfo() {
    const num = $('#pitnum'), nx = $('#pitnext');
    if (!num) return;
    const n = (shownItems || []).length;
    if (!n) { num.textContent = '– / –'; if (nx) { nx.textContent = ''; nx.className = 'pitnext'; } return; }
    const i = Math.max(0, Math.min(n - 1, activeIndex < 0 ? 0 : activeIndex));
    num.textContent = (i + 1) + ' / ' + n;
    if (nx) {
      const nxt = shownItems[i + 1];
      nx.textContent = nxt ? ('다음 ▸ ' + (nxt.title || '제목 없음')) : '마지막 꼭지';
      nx.className = 'pitnext' + (nxt ? '' : ' end');
    }
  }
  function updateModeUi() {
    const m = modeKey();
    $$('#pmode button[data-mode]').forEach(b => {
      const on = b.dataset.mode === m;
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const badge = $('#pmode-badge');
    if (badge) {
      let txt = '수동 대기', cls = 'manual';
      if (m === 'auto') { txt = '자동 스크롤'; cls = 'auto'; }
      else if (m === 'voice') {
        txt = voicePausedByUser ? '음성 추적 · 일시정지' : '음성 추적';
        cls = 'voice' + (voicePausedByUser ? ' paused' : '');
      }
      badge.textContent = txt;
      badge.className = 'pmode-badge ' + cls;
      badge.dataset.mode = m;
    }
    document.body.dataset.pmode = m;
    updateNowInfo();
  }
  function rememberFlavor(mode) {
    if (mode !== 'volume' && mode !== 'word') return;
    lastVoiceFlavor = mode;
    try { localStorage.setItem('nd.p.vlast', mode); } catch (e) { /* 저장 실패해도 이번만은 동작 */ }
  }
  function stopVoiceQuietly() {
    stopVoiceEngines();
    voiceMode = 'off'; voicePausedByUser = false;
    voiceHoldUntil = 0; wordHoldUntil = 0;
    localStorage.setItem('nd.p.voice', 'off');
    applyVoiceUi();
    const lv = $('#pvoice-level'); if (lv) lv.style.width = '0%';
    setVoiceState('꺼짐 — 수동 제어', '');
  }
  /* 원클릭 전환 — 수동: 자동·음성 모두 끄고 대기 / 자동: 음성을 끄고 일정 속도 스크롤 / 음성: 기억한 음성 방식으로 추적 */
  function selectMode(mode) {
    if (mode === 'manual') {
      if (modeKey() === 'manual' && voiceMode === 'off') { updateModeUi(); return; }
      if (playing) pause();
      if (voiceMode !== 'off') stopVoiceQuietly();
      updateModeUi();
      toast('수동 대기 — 휠·Space·페달로 직접 움직입니다.');
      return;
    }
    if (mode === 'auto') {
      if (voiceMode !== 'off') stopVoiceQuietly();
      if (!playing) {
        play();
        if (playing) toast('자동 스크롤 — 속도 ' + speed + '로 내려갑니다.');
      }
      updateModeUi();
      return;
    }
    if (mode === 'voice') {
      if (voiceMode !== 'off') {
        if (voicePausedByUser) togglePlay();   // 일시정지 상태에서 [음성]을 다시 누르면 이어서 추적
        updateModeUi();
        return;
      }
      if (playing) pause();
      setVoiceMode(lastVoiceFlavor);
    }
  }
  /* ── 자동 스크롤 ── */
  function togglePlay() {
    if (voiceMode !== 'off') {
      // 음성 모드에서도 Space/재생 버튼은 언제나 수동 우선 — 즉시 일시정지/재개
      voicePausedByUser = !voicePausedByUser;
      voiceHoldUntil = 0; wordHoldUntil = 0;
      if (!voicePausedByUser) {
        resetWordCursor();
        if (voiceMode === 'word' && wordRec && !wordRecActive) { try { wordRec.start(); } catch (e) {} }
      }
      updatePlayBtn();
      setVoiceState(voicePausedByUser ? '일시정지 (수동)' : (voiceMode === 'volume' ? '음량 감지 중' : '단어 추적 중'), voicePausedByUser ? 'warn' : 'live');
      return;
    }
    playing ? pause() : play();
  }
  function play() {
    if (!script || !(script.items || []).length) return;
    playing = true;
    updatePlayBtn();
    lastTs = performance.now();
    lastY = window.scrollY;
    rafId = requestAnimationFrame(tick);
  }
  function pause() {
    playing = false;
    updatePlayBtn();
    if (rafId) cancelAnimationFrame(rafId);
    rafId = null;
  }
  function tick(ts) {
    if (!playing) return;
    const dt = Math.min(0.1, (ts - lastTs) / 1000);
    lastTs = ts;
    const max = document.body.scrollHeight - window.innerHeight;
    if (window.scrollY >= max - 1) { pause(); toast('끝까지 내려왔습니다 — 수동 대기'); return; }
    const next = Math.min(max, window.scrollY + speed * dt);
    window.scrollTo(0, next);
    rafId = requestAnimationFrame(tick);
  }

  function onScroll() { detectActive(); }

  function detectActive() {
    const secs = Array.from(document.querySelectorAll('.item'));
    if (!secs.length) return;
    const line = readingLine();
    let idx = 0;
    secs.forEach((sec, i) => { if (sec.getBoundingClientRect().top <= line) idx = i; });
    // 방금 넘긴 자리에 그대로 있으면(맨 아래 꼭지 등) 넘긴 꼭지를 그대로 유지한다
    if (jumpPin && Math.abs(window.scrollY - jumpPin.y) < 3) idx = Math.min(secs.length - 1, jumpPin.idx);
    else if (jumpPin) jumpPin = null;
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
    updateNowInfo();
  }

  /* 바로 다음/이전 기사 넘기기 — 자동·음성 모드 중에도 즉시 새 꼭지 맨 위로 정확히 내리고 모드는 그대로 이어 간다 */
  function jumpItem(i) {
    if (!shownItems || !shownItems.length) return;
    const clamped = Math.max(0, Math.min(shownItems.length - 1, i));
    const el = document.getElementById('it-' + clamped);
    if (!el) return;
    const wasAuto = playing;
    if (wasAuto) pause();                              // 진행 중 tick 을 먼저 멈춰 스크롤 충돌을 없앤다
    const target = itemTargetTop(el);
    jumpPin = { idx: clamped, y: target };             // scrollTo 직후 실제 위치로 아래에서 보정
    window.scrollTo(0, target);                        // 생방송에서 바로 넘기도록 즉시(애니메이션 없이) 정확히
    jumpPin.y = window.scrollY;
    activeIndex = clamped;
    document.body.dataset.activeIndex = String(activeIndex);   // 현재 꼭지(점검·자동화용)
    window.__activeIndex = clamped;
    document.querySelectorAll('#jump button').forEach((b, k) => {
      const on = k === clamped;
      b.classList.toggle('on', on);
      if (on && b.parentElement) {
        const p = b.parentElement;
        if (b.offsetLeft < p.scrollLeft || b.offsetLeft + b.offsetWidth > p.scrollLeft + p.clientWidth) {
          p.scrollTo({ left: Math.max(0, b.offsetLeft - 40), behavior: 'smooth' });
        }
      }
    });
    // 음성 추적: 새 꼭지 기준으로 추적 기준선을 다시 잡고 휠 유예를 풀어 바로 따라가게
    if (voiceMode !== 'off') {
      voiceHoldUntil = 0; wordHoldUntil = 0;
      if (voiceMode === 'word') wordCursor = target + window.innerHeight * 0.28;
    }
    updateModeUi();
    if (wasAuto) play();                              // 자동 스크롤이었으면 새 꼭지 맨 위부터 그대로 이어 간다
  }

  /* ═══════════ v2.0.2 — 음성 자동 스크롤 3단 ═══════════ */
  function setVoiceState(text, cls) {
    const el = (voiceMode === 'word' ? $('#pword-state') : $('#pvoice-state')) || $('#pvoice-state');
    if (!el) return;
    el.textContent = text;
    el.className = 'vstate' + (cls ? ' ' + cls : '');
  }
  function applyVoiceUi() {
    $$('#pvoice-mode button[data-vmode]').forEach(b => b.classList.toggle('on', b.dataset.vmode === voiceMode));
    const v = $('#pvoice-volume'), w = $('#pvoice-word');
    if (v) v.classList.toggle('hidden', voiceMode !== 'volume');
    if (w) w.classList.toggle('hidden', voiceMode !== 'word');
    updatePlayBtn();
  }  function stopVoiceEngines() {
    if (wordRaf) { cancelAnimationFrame(wordRaf); wordRaf = 0; }
    if (wordStream) { try { wordStream.getTracks().forEach(t => t.stop()); } catch (e) {} wordStream = null; }
    if (wordCtx) { try { wordCtx.close(); } catch (e) {} wordCtx = null; }
    wordAnalyser = null; wordBuf = null;
    if (wordRec) { wordRecActive = false; try { wordRec.stop(); } catch (e) {} }
    wordLastPartial = '';
  }
  async function setVoiceMode(mode) {
    if (!['off', 'volume', 'word'].includes(mode)) mode = 'off';
    stopVoiceEngines();
    voiceMode = mode;
    voicePausedByUser = false;
    voiceHoldUntil = 0; wordHoldUntil = 0;
    localStorage.setItem('nd.p.voice', mode);
    if (mode !== 'off') rememberFlavor(mode);
    if (playing) pause();
    applyVoiceUi();
    updateModeUi();
    const lv = $('#pvoice-level'); if (lv) lv.style.width = '0%';
    if (mode === 'off') {
      setVoiceState('꺼짐 — 수동 제어', '');
      toast('음성 자동 스크롤을 껐습니다. (수동 대기 — Space·휠·페달로 제어)');
      return;
    }
    if (mode === 'volume') { await startVolumeMode(); }
    else if (mode === 'word') { startWordMode(); }
  }

  /* ── 볼륨 감지(100% 오프라인 · 조정실 라인 입력) ──
     오디오는 마이크가 아니라 믹서 라인 입력을 쓴다. 브라우저가 임의로 보정(에코 제거·노이즈 억제·자동 게인)을
     걸면 무음 구간 노이즈가 증폭돼 오작동하므로, 원음(RMS) 보존을 위해 세 옵션을 모두 명시적으로 끈다. */
  const LINE_INPUT_CONSTRAINTS = { echoCancellation: false, noiseSuppression: false, autoGainControl: false };
  async function startVolumeMode() {
    const state = $('#pvoice-state');
    const md = navigator.mediaDevices;
    if (!md || !md.getUserMedia) {
      if (state) { state.textContent = '오디오 입력 장치 없음 — 꺼짐으로 복귀'; state.className = 'vstate err'; }
      toast('이 브라우저에서는 오디오 입력(라인/마이크)을 쓸 수 없습니다.');
      return fallbackOff();
    }
    try {
      const constraints = { audio: { ...LINE_INPUT_CONSTRAINTS } };
      if (wordMicId) constraints.audio.deviceId = { exact: wordMicId };
      wordStream = await md.getUserMedia(constraints);
    } catch (e) {
      if (state) { state.textContent = '오디오 입력 권한 거부/장치 없음 — 꺼짐'; state.className = 'vstate err'; }
      toast('오디오 입력 권한이 없습니다. 꺼짐(수동)으로 돌아갑니다.');
      return fallbackOff();
    }
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      wordCtx = new AC();
      if (wordCtx.state === 'suspended' && wordCtx.resume) { try { await wordCtx.resume(); } catch (e) {} }
      const src = wordCtx.createMediaStreamSource(wordStream);
      wordAnalyser = wordCtx.createAnalyser();
      wordAnalyser.fftSize = 1024;
      wordAnalyser.smoothingTimeConstant = 0.55;
      src.connect(wordAnalyser);
      wordBuf = new Float32Array(wordAnalyser.fftSize);
    } catch (e) {
      toast('오디오 분석기를 열지 못했습니다.');
      return fallbackOff();
    }
    try {
      const devs = await md.enumerateDevices();
      const sel = $('#pmic-sel');
      if (sel) {
        const inputs = (devs || []).filter(d => d.kind === 'audioinput');
        const cur = wordStream.getAudioTracks()[0] && wordStream.getAudioTracks()[0].getSettings
          ? (wordStream.getAudioTracks()[0].getSettings().deviceId || '') : '';
        // 장치 이름에 Line · USB · Audio · 마이크가 들어 있으면 그대로 보여 주고, 이름이 없을 때만 번호로 부른다.
        sel.innerHTML = '<option value="">오디오 입력 (라인/마이크)</option>' + inputs.map((d, i) =>
          `<option value="${esc(d.deviceId)}" ${d.deviceId === wordMicId ? 'selected' : ''}>${esc(d.label || ('오디오 입력 ' + (i + 1)))}</option>`).join('');
      }
    } catch (e) { /* 장치 목록은 선택 사항 */ }
    if (!voiceMode || voiceMode !== 'volume') return;
    if (state) { state.textContent = '음량 감지 중'; state.className = 'vstate live'; }
    let lastTs = performance.now();
    const loop = (ts) => {
      if (voiceMode !== 'volume' || !wordAnalyser) return;
      const dt = Math.min(0.1, (ts - lastTs) / 1000); lastTs = ts;
      wordAnalyser.getFloatTimeDomainData(wordBuf);
      let sum = 0;
      for (let i = 0; i < wordBuf.length; i++) sum += wordBuf[i] * wordBuf[i];
      const rms = Math.sqrt(sum / wordBuf.length);
      const level = Math.min(100, Math.round(rms * 320));
      const bar = $('#pvoice-level'); if (bar) bar.style.width = level + '%';
      const now = performance.now();
      const held = now < voiceHoldUntil;
      const speaking = level >= wordThreshold && !voicePausedByUser && !held;
      if (state) {
        if (held) { state.textContent = '수동 제어 우선'; state.className = 'vstate warn'; }
        else if (voicePausedByUser) { state.textContent = '일시정지 (수동)'; state.className = 'vstate warn'; }
        else if (speaking) { state.textContent = '말하는 중 → 스크롤'; state.className = 'vstate live'; }
        else { state.textContent = '소리 대기'; state.className = 'vstate'; }
      }
      if (speaking) {
        const max = document.body.scrollHeight - window.innerHeight;
        if (window.scrollY < max - 1) window.scrollTo(0, Math.min(max, window.scrollY + speed * dt));
      }
      wordRaf = requestAnimationFrame(loop);
    };
    wordRaf = requestAnimationFrame(loop);
  }
  function fallbackOff() {
    stopVoiceEngines();
    voiceMode = 'off'; voicePausedByUser = false;
    localStorage.setItem('nd.p.voice', 'off');
    applyVoiceUi();
    updateModeUi();
    const st = $('#pvoice-state'); if (st) { st.textContent = '꺼짐 (수동)'; st.className = 'vstate'; }
  }

  /* ── 단어 추적(브라우저 SpeechRecognition ko-KR · 전진 전용) ── */
  function normalizeWords(text) {
    return String(text || '').toLowerCase().replace(/[^\uac00-\ud7a3a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
  }
  function bigramsOf(text) {
    const out = new Set();
    normalizeWords(text).split(' ').forEach(w => {
      if (w.length >= 2) out.add(w);
      for (let i = 0; i < w.length - 1; i++) out.add(w.slice(i, i + 2));
    });
    out.delete('');
    return out;
  }
  /* 단어 매칭은 '지금 화면보다 아래(앞쪽)' 문장만 보고, 뒤로는 절대 돌아가지 않는다(역행 방지). */
  function pickForwardY(candidates, grams, floor, limit) {
    const list = Array.from(candidates || []).slice().sort((a, b) => a.y - b.y);
    for (const c of list) {
      if (c.y <= floor) continue;         // 이미 지난 줄(뒤)은 건너뛴다 — 역행 금지
      if (c.y > limit) break;             // 너무 먼 문장은 이번 차례에 넘긴다
      const norm = normalizeWords(c.text);
      for (const g of grams) {
        if (norm.includes(g)) return { y: c.y, hit: g };
      }
    }
    return null;
  }
  function wordAdvanceFromText(text) {
    if (voiceMode !== 'word' || voicePausedByUser) return;
    if (performance.now() < wordHoldUntil) return;
    const grams = bigramsOf(text || wordLastPartial);
    if (!grams.size) return;
    const anchorY = window.scrollY + 108;
    if (!wordCursor) wordCursor = window.scrollY + window.innerHeight * 0.28;
    const floor = Math.max(wordCursor, anchorY + window.innerHeight * 0.12);
    const limit = wordCursor + window.innerHeight * 4.5;
    const ps = Array.from(document.querySelectorAll('#script .item .anchor p, #script .item .body p, #script .item .note'));
    const cands = ps.map(p => ({ y: p.getBoundingClientRect().top + window.scrollY, text: p.textContent }))
      .filter(c => c.y <= limit);
    const best = pickForwardY(cands, grams, floor, limit);
    if (!best) return;
    wordCursor = best.y;
    const target = Math.max(0, best.y - window.innerHeight * 0.28);
    window.scrollTo({ top: target, behavior: 'smooth' });
    setVoiceState('단어 추적 → "' + best.hit + '"', 'live');
  }
  function resetWordCursor() {
    wordCursor = window.scrollY + window.innerHeight * 0.28;
  }
  function startWordMode() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const hint = $('#pword-hint');
    if (!SR) {
      setVoiceState('단어 추적 미지원 브라우저', 'warn');
      if (hint) hint.textContent = '이 브라우저는 음성 인식을 지원하지 않습니다. 크롬·엣지(인터넷 필요)에서 쓰거나, 사내 오프라인이면 로컬 Whisper 서버 연결(준비 중)을 사용하세요. 지금은 수동(Space·휠)으로 제어됩니다.';
      return;
    }
    if (LOCAL_WHISPER_ENDPOINT) { connectLocalWhisper(); }
    try {
      wordRec = new SR();
      wordRec.lang = 'ko-KR';
      wordRec.continuous = true;
      wordRec.interimResults = true;
      wordRec.maxAlternatives = 1;
      wordRec.onstart = () => { wordRecActive = true; setVoiceState('단어 추적 중 (ko-KR)', 'live'); };
      wordRec.onerror = (e) => {
        wordRecActive = false;
        if (e && (e.error === 'not-allowed' || e.error === 'service-not-allowed')) {
          setVoiceState('마이크 권한 거부 — 수동 제어', 'err');
          if (hint) hint.textContent = '브라우저 음성 인식 권한이 거부되었습니다. 수동(Space·휠)으로 제어하거나 볼륨 감지(오프라인)를 쓰세요.';
        } else if (e && e.error === 'network') {
          if (hint) hint.textContent = '음성 인식 서버에 연결할 수 없습니다(오프라인?). 대신 [볼륨 감지]는 100% 오프라인으로 동작합니다.';
          setVoiceState('오프라인 — 볼륨 감지를 쓰세요', 'warn');
        } else {
          setVoiceState('단어 추적 대기', 'warn');
        }
      };
      wordRec.onend = () => {
        wordRecActive = false;
        if (voiceMode === 'word' && !voicePausedByUser && !document.hidden) {
          setTimeout(() => { if (voiceMode === 'word' && wordRec && !wordRecActive) { try { wordRec.start(); } catch (e) {} } }, 600);
        }
      };
      wordRec.onresult = (ev) => {
        let interim = '';
        for (let i = ev.resultIndex; i < ev.results.length; i++) {
          const r = ev.results[i];
          if (r.isFinal) { wordLastPartial = ''; wordAdvanceFromText(r[0].transcript); }
          else interim += ' ' + r[0].transcript;
        }
        if (interim.trim()) {
          wordLastPartial = interim.trim();
          wordAdvanceFromText(wordLastPartial);
        }
      };
      if (hint) hint.textContent = '브라우저 음성 인식(ko-KR) — 현재 화면보다 앞쪽 문장에서 단어를 찾아 부드럽게 내려갑니다.';
      wordRec.start();
    } catch (e) {
      setVoiceState('단어 추적을 시작하지 못했습니다', 'err');
    }
  }

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => { if (!document.hidden) loadScript(false); }, 8000);
  }

  // 테스트/점검용 훅 — 단어 매칭 전진 전용 규칙·모드 전환을 브라우저에서 직접 검증한다.
  window.__NDPrompter = { bigramsOf, normalizeWords, pickForwardY, setVoiceMode, getVoiceMode: () => voiceMode,
                          selectMode, getMode: () => modeKey(), jumpItem, getActiveIndex: () => activeIndex,
                          localSig, captureReadingAnchor, getSignature: () => signature };
  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
