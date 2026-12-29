/* UBC 울산방송 — 태블릿 생방송 큐시트 뷰어 (/viewer)
   다크 고대비 기본 · ON AIR 강조 · BACK-TIMING · 큰 표준 아이콘 배지 · Wake Lock · 완료 체크/짧은 메모 · 자동 새로고침 */
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const pad2 = (n) => String(n).padStart(2, '0');
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const WEEK = ['일', '월', '화', '수', '목', '금', '토'];
  function todayKST() {
    try { return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date()); }
    catch (e) { const d = new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
  }
  function clockNow() {
    try {
      const s = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(new Date());
      return s.slice(0, 8);
    } catch (e) { const d = new Date(); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds()); }
  }
  function metaDate(ymd) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(ymd || '');
    if (!m) return ymd || '';
    const wd = WEEK[new Date(m[1] + '-' + m[2] + '-' + m[3] + 'T00:00:00Z').getUTCDay()] || '';
    return `${m[1]}. ${Number(m[2])}. ${Number(m[3])}. (${wd})`;
  }
  function fmtSigned(sec) {
    if (sec === null || sec === undefined) return '—';
    const a = Math.abs(Math.round(sec));
    const body = pad2(Math.floor(a / 60)) + ':' + pad2(a % 60);
    return sec > 0 ? '+' + body : sec < 0 ? '-' + body : '±00:00';
  }

  let API = null;
  const V = {
    date: '', news: '', state: null, sig: '', checks: {}, items: [], iconsByKey: {},
    programs: [], roles: [], memoItem: null, poll: null, wakeLock: null, wakeTried: false,
    toastTimer: null, lastSync: null, longTimer: null, longFired: false, firstRender: true,
    lastBreakingSeq: '', evTimer: null, liveTimer: null,
  };

  function toast(msg) {
    const el = $('#v-toast');
    if (!el) return;
    el.textContent = msg; el.classList.remove('hidden');
    clearTimeout(V.toastTimer);
    V.toastTimer = setTimeout(() => el.classList.add('hidden'), 2200);
  }

  /* ───────────── 로그인 ───────────── */
  async function showLogin() {
    $('#v-app').classList.add('hidden');
    $('#v-login').classList.remove('hidden');
    let users = [];
    try { const r = await API.publicUsers(); users = (r && r.users) || (Array.isArray(r) ? r : []); } catch (e) { users = []; }
    const sel = $('#v-user');
    sel.innerHTML = users.length ? users.map(u => `<option value="${esc(u.name)}">${esc(u.name)}</option>`).join('')
      : '<option value="">계정 없음</option>';
    if (!users.length) $('#v-login-err').textContent = '등록된 계정이 없습니다. PC 화면에서 데스크가 이름+PIN 계정을 먼저 만들어 주세요.';
    $('#v-login-form').addEventListener('submit', guard(async (e) => {
      e.preventDefault();
      $('#v-login-err').textContent = '';
      const name = sel.value, pin = $('#v-pin').value.trim();
      if (!name) return toast('계정을 선택하세요.');
      if (!/^\d{4}$/.test(pin)) { $('#v-login-err').textContent = 'PIN은 4자리 숫자입니다.'; return; }
      try {
        await API.login({ mode: 'reporter', name, pin });
        await startViewer();
      } catch (err) {
        $('#v-login-err').textContent = (err && err.message) || '이름 또는 PIN을 확인하세요.';
      }
    }));
  }

  /* ───────────── 시작 ───────────── */
  function bindStatic() {
    $('#v-chip-theme').addEventListener('click', toggleTheme);
    $('#v-chip-wake').addEventListener('click', () => toggleWake(true));
    const meta = $('#v-meta');
    meta.addEventListener('click', () => $('#v-picker').classList.toggle('hidden'));
    meta.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') $('#v-picker').classList.toggle('hidden'); });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('#v-picker') && !e.target.closest('#v-meta')) $('#v-picker').classList.add('hidden');
    });
    $('#v-refresh-now').addEventListener('click', () => { $('#v-picker').classList.add('hidden'); fetchState(true); });
    $('#v-date').addEventListener('change', (e) => { V.date = e.target.value || todayKST(); $('#v-picker').classList.add('hidden'); V.firstRender = true; fetchState(true); });
    $('#v-news').addEventListener('change', (e) => { V.news = e.target.value; $('#v-picker').classList.add('hidden'); V.firstRender = true; fetchState(true); });

    const list = $('#v-list');
    list.addEventListener('pointerdown', (e) => {
      if (e.target.closest('.chk')) return;
      const row = e.target.closest('.vrow');
      if (!row) return;
      V.longFired = false;
      const id = row.dataset.item;
      clearTimeout(V.longTimer);
      V.longTimer = setTimeout(() => { V.longFired = true; openMemo(id); }, 550);
    });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(ev => list.addEventListener(ev, () => clearTimeout(V.longTimer)));
    list.addEventListener('pointermove', (e) => { if (e.movementX && (Math.abs(e.movementX) > 4 || Math.abs(e.movementY) > 4)) clearTimeout(V.longTimer); });
    list.addEventListener('contextmenu', (e) => {
      const row = e.target.closest('.vrow');
      if (row) { e.preventDefault(); clearTimeout(V.longTimer); V.longFired = true; openMemo(row.dataset.item); }
    });
    list.addEventListener('click', (e) => {
      if (V.longFired) { V.longFired = false; return; }
      const chk = e.target.closest('.chk');
      if (chk) { toggleCheck(chk.dataset.chk); return; }
      const row = e.target.closest('.vrow');
      if (row) toggleCheck(row.dataset.item);
    });

    $('#v-memo-save').addEventListener('click', () => saveMemo(false));
    $('#v-memo-clear').addEventListener('click', () => saveMemo(true));
    $('#v-memo-cancel').addEventListener('click', closeMemo);
    $('#v-memo-modal').addEventListener('click', (e) => { if (e.target.id === 'v-memo-modal') closeMemo(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMemo(); });
    document.addEventListener('pointerdown', () => { if (!V.wakeTried && !V.wakeLock) toggleWake(false); }, { once: true });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) fetchState(false); });
  }

  function loadTheme() {
    let t = 'dark';
    try { t = localStorage.getItem('nd.viewer.theme') || 'dark'; } catch (e) {}
    document.body.classList.toggle('light', t === 'light');
  }
  function toggleTheme() {
    const light = !document.body.classList.contains('light');
    document.body.classList.toggle('light', light);
    try { localStorage.setItem('nd.viewer.theme', light ? 'light' : 'dark'); } catch (e) {}
  }

  async function startViewer() {
    $('#v-login').classList.add('hidden');
    $('#v-app').classList.remove('hidden');
    try { const r = await API.icons(); V.iconsByKey = {}; (r.icons || []).forEach(i => { V.iconsByKey[i.key] = i; }); } catch (e) { V.iconsByKey = {}; }
    try { V.programs = await API.listPrograms(); } catch (e) { V.programs = []; }
    try { const r = await API.listRoles(); V.roles = r.roles || []; } catch (e) { V.roles = []; }
    $('#v-news').innerHTML = V.programs.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
    if (!V.news) V.news = (V.programs[0] && V.programs[0].id) || 'news1';
    $('#v-news').value = V.news;
    $('#v-date').value = V.date;
    const me = API.me || {};
    const role = V.roles.find(r => r.key === me.role);
    $('#v-chip-role').textContent = `${me.name || ''}${role ? ' · ' + role.label : ''} · 읽기 전용`;
    $('#v-chip-role').title = '완료 체크·메모만 저장됩니다. 편성 변경은 데스크만 할 수 있습니다.';
    await fetchState(true);
    const cue0 = V.state && V.state.cuesheet ? V.state.cuesheet : {};
    V.lastBreakingSeq = String((cue0.breaking_event && cue0.breaking_event.seq) || '');
    if (V.poll) clearInterval(V.poll);
    V.poll = setInterval(() => { if (!document.hidden) fetchState(false); }, 3000);
    watchEvents();
    updateWakeChip();
  }

  /* ───────── v2.2 실시간 동기화 — SSE·BroadcastChannel ───────── */
  function showLive(action, title) {
    const el = $('#v-live-banner');
    if (!el) return;
    const map = { breaking_insert: ['🚨', '속보 반영됨', 'breaking'], breaking_on: ['🚨', '속보 반영됨', 'breaking'],
                  breaking_replace: ['⚡', '큐시트 긴급 변경', 'breaking'], breaking_clear: ['✅', '속보 해제됨', 'clear'] };
    const m = map[action] || ['⚡', '큐시트 긴급 변경', 'breaking'];
    el.className = 'vlive ' + (m[2] === 'clear' ? 'clear' : '');
    el.innerHTML = `<b>${m[0]} ${m[1]}</b>${title ? ` · <span>${esc(title)}</span>` : ''}`;
    el.classList.remove('hidden');
    clearTimeout(V.liveTimer);
    V.liveTimer = setTimeout(() => el.classList.add('hidden'), 8000);
  }
  async function handleRealtimeCue(ev) {
    const prev = V.lastBreakingSeq;
    await fetchState(false);
    const be = ((V.state || {}).cuesheet || {}).breaking_event || {};
    const seq = String(be.seq || '');
    if (seq && seq !== prev) {
      V.lastBreakingSeq = seq;
      showLive(be.action || 'cue_update', be.title || '');
    } else if (ev && ev.type === 'cue_change' && ev.action && String(ev.action).startsWith('breaking')) {
      showLive(ev.action, ev.title || '');
    }
  }
  function watchEvents() {
    if (!window.NDEvents) return;
    NDEvents.subscribe((ev) => {
      if (!ev || !ev.type) return;
      if (ev.type === 'cue_change') {
        if (ev.date && V.date && ev.date !== V.date) return;
        if (ev.news && V.news && ev.news !== V.news) return;
        clearTimeout(V.evTimer);
        V.evTimer = setTimeout(() => handleRealtimeCue(ev), 60);
      } else if (ev.type === 'change') {
        clearTimeout(V.evTimer);
        V.evTimer = setTimeout(() => handleRealtimeCue(ev), 120);
      }
    });
  }

  async function fetchState(force) {
    if (!V.date || !V.news) return;
    try {
      const r = await API.viewerState(V.date, V.news);
      if (!r) return;
      if (r.news_id && r.news_id !== V.news) { V.news = r.news_id; $('#v-news').value = V.news; }
      V.state = r;
      V.checks = r.checks || {};
      V.items = (r.cuesheet && r.cuesheet.items) || [];
      V.lastSync = new Date();
      const sig = JSON.stringify([r.news_id, r.checks_rev, r.cuesheet && r.cuesheet.rev,
        (r.cuesheet && r.cuesheet.breaking_event && r.cuesheet.breaking_event.seq) || '',
        V.items.map(i => [i.id, i.status, i.duration_sec, i.icons, i.icon_badges, i.float, i.break, i.breaking, i.updated_at, i.title])]);
      if (force || sig !== V.sig) { V.sig = sig; render(); }
      else updateStatusLine();
    } catch (e) {
      if (force) toast((e && e.message) || '큐시트를 불러오지 못했습니다.');
    }
  }

  /* ───────────── 표준 아이콘 배지 ───────────── */
  function badgeHtml(key) {
    let info = V.iconsByKey[key];
    if (!info && window.NDIcons) {
      const r = NDIcons.byKey[key];
      if (r) { const g = NDIcons.groupByKey[r.group] || {}; info = { ...r, color: r.color || g.color, custom: false, svg: NDIcons.badgeSvg(r, { size: 40 }) }; }
    }
    if (!info) return '';
    if (info.custom && info.data_url) return `<span class="cb" title="${esc(info.label || info.abbr || '')}"><img src="${info.data_url}" alt=""></span>`;
    const svg = info.svg || (window.NDIcons ? NDIcons.badgeSvg(info, { size: 40 }) : '');
    return `<span class="cb" title="${esc((info.abbr || '') + ' · ' + (info.label || ''))}">${svg}</span>`;
  }
  function badgesOf(it) {
    const keys = (it.icon_badges || it.icons || []).filter(k => k !== 'float');
    return keys.map(badgeHtml).filter(Boolean).join('');
  }

  /* ───────────── 그리기 ───────────── */
  function isDone(it) {
    const ck = V.checks[it.id];
    return !!(ck && ck.checked) || it.status === '완료';
  }

  function render() {
    const st = V.state || {};
    const c = st.cuesheet || { items: [] };
    const items = V.items || [];
    const bt = st.back_timing || c.back_timing || {};

    // 머리말(날짜·프로그램) · v2.2.2 상단 고정 뉴스 타이틀 바
    $('#v-meta').textContent = `${metaDate(c.date || V.date)} · ${c.news_name || ''}`;
    if ($('#v-news-title')) $('#v-news-title').textContent = c.news_name || '뉴스';
    if ($('#v-news-date')) $('#v-news-date').textContent = metaDate(c.date || V.date);
    if ($('#v-news-count')) $('#v-news-count').textContent = `${items.length}건` + (c.target_sec ? ` · 목표 ${mmssShort(c.target_sec)}` : '');
    $('#v-date').value = c.date || V.date;
    document.title = `${c.news_name || '뉴스'} · UBC 생방송 큐시트 뷰어`;

    let nowIdx = items.findIndex(it => it.status === 'ON AIR');
    let nextIdx = -1;
    if (nowIdx >= 0) {
      for (let i = nowIdx + 1; i < items.length; i++) {
        if (items[i].status !== 'SKIP' && !items[i].float && !items[i].skipped) { nextIdx = i; break; }
      }
    } else {
      for (let i = 0; i < items.length; i++) {
        if (!isDone(items[i]) && items[i].status !== 'SKIP' && !items[i].skipped) { nextIdx = i; break; }
      }
    }

    // 상단 칩
    const airChip = $('#v-chip-air');
    if (nowIdx >= 0) { airChip.className = 'vchip onair'; airChip.textContent = '● ON AIR'; }
    else if (c.finalized) { airChip.className = 'vchip onair idle'; airChip.textContent = '방송 완료'; }
    else { airChip.className = 'vchip onair idle'; airChip.textContent = '● 방송 대기'; }

    // BACK-TIMING
    const hasTarget = bt.target_sec && bt.diff_sec !== null && bt.diff_sec !== undefined;
    const btVal = hasTarget ? (bt.diff_text || fmtSigned(bt.diff_sec)) : '—';
    const stateCls = hasTarget ? (bt.state === 'normal' ? 'normal' : bt.state === 'over' ? 'over' : bt.state === 'under' ? 'under' : '') : '';
    const btHead = $('#v-bt');
    btHead.className = 'btheader ' + stateCls;
    $('#v-bt-val').textContent = btVal;
    const kind = !hasTarget ? '' : bt.diff_sec > 3 ? '오버' : bt.diff_sec < -3 ? '언더' : '정상';
    $('#v-bt-meta').innerHTML = hasTarget
      ? `${esc(kind)} · 목표 종료 <b>${esc(bt.target_end || '—')}</b> · 현재 <b class="vnow">${clockNow()}</b><br>누적 ${esc((bt.used_sec || 0) ? mmssOf(bt.used_sec) : (bt.used_text || '00:00'))} / 목표 ${esc(bt.target_text || mmssOf(bt.target_sec || 0))} · FLOAT ${bt.float_count || 0} · BREAK ${bt.break_count || 0}`
      : `목표 종료 시각이 설정되지 않았습니다 · 현재 <b class="vnow">${clockNow()}</b><br>FLOAT ${bt.float_count || 0} · BREAK ${bt.break_count || 0}`;
    $('#v-chip-bt').textContent = 'BACK-TIMING ' + btVal;
    $('#v-chip-bt').className = 'vchip ' + (hasTarget && bt.state === 'normal' ? 'green' : hasTarget && bt.state === 'under' ? 'gray' : 'amber');
    const doneCount = items.filter(isDone).length;
    const progNo = nowIdx >= 0 ? Math.min(items.length, Math.max(nowIdx + 1, doneCount)) : doneCount;
    const remaining = Math.max(0, items.length - progNo);
    const pct = items.length ? Math.round(progNo / items.length * 100) : 0;
    $('#v-bt-prog').innerHTML = `진행 <b>${progNo} / ${items.length}</b> · 남은 항목 ${remaining}`;
    $('#v-prog').style.width = pct + '%';

    // 목록
    const list = $('#v-list');
    const empty = $('#v-empty');
    if (!items.length) {
      list.innerHTML = '';
      empty.classList.remove('hidden');
    } else {
      empty.classList.add('hidden');
      list.innerHTML = items.map((it, i) => {
        const done = isDone(it);
        const cls = [done ? 'done' : '', i === nowIdx ? 'onair' : '', i === nextIdx && i !== nowIdx ? 'next' : '',
                     it.float ? 'float' : '', it.break ? 'break' : '', it.skipped ? 'skipped' : ''].join(' ');
        const ck = V.checks[it.id] || {};
        const memo = ck.memo || it.note || '';
        const nsub = it.subtitle_count !== undefined ? it.subtitle_count : (it.subtitles || []).length;
        let sub;
        if (i === nowIdx) sub = '● ON AIR' + (memo ? ' · ' + memo : '') + (nsub ? ` · 자막 ${nsub}건` : '');
        else if (i === nextIdx) sub = 'NEXT' + (it.author ? ' · ' + it.author : '') + (it.note ? ' · ' + it.note : '');
        else sub = [it.author || (it.custom ? '비기사 프리셋' : ''), memo, nsub ? `자막 ${nsub}건` : ''].filter(Boolean).join(' · ');
        const tags = (it.breaking ? '<span class="tag on">속보</span>' : '')
          + (it.skipped ? '<span class="tag skp">SKIP</span>' : '')
          + (it.float ? '<span class="tag fx">FLOAT</span>' : '')
          + (it.break ? '<span class="tag brk">BREAK</span>' : '')
          + (it.fmt ? `<span class="tag fmt">${esc(it.fmt)}</span>` : '')
          + `<span class="tag mic ${it.mic_on ? 'on' : 'off'}" title="마이크 ${it.mic_on ? '유지' : '끔'}">${it.mic_on ? 'MIC 유지' : 'MIC OFF'}</span>`;
        return `
        <div class="vrow ${cls}" data-item="${esc(it.id)}">
          <span class="no">${i + 1}</span>
          <span class="dur">${esc(mmssShort(it.duration_sec || 0))}</span>
          <span class="ttl">${tags}${esc(it.title || '')}${sub ? `<small class="tsub">${esc(sub)}</small>` : ''}</span>
          <span class="bds">${badgesOf(it)}</span>
          <button type="button" class="chk" data-chk="${esc(it.id)}" aria-label="완료 체크" aria-pressed="${done ? 'true' : 'false'}">${done ? '✓' : ''}</button>
        </div>`;
      }).join('');
    }
    if (V.firstRender || nowIdx >= 0) {
      const row = list.querySelector('.vrow.onair');
      if (row && V.firstRender) requestAnimationFrame(() => { try { row.scrollIntoView({ block: 'nearest' }); } catch (e) {} });
      V.firstRender = false;
    }

    // 오른쪽 패널
    renderNowCard(items, nowIdx, nextIdx);
    updateStatusLine();
  }

  function renderNowCard(items, nowIdx, nextIdx) {
    const nowIt = nowIdx >= 0 ? items[nowIdx] : (nextIdx >= 0 ? null : null);
    const nowBox = $('#v-now');
    if (nowIt) {
      nowBox.classList.add('now');
      $('#v-now-label').textContent = `● NOW ON AIR — No.${nowIdx + 1}`;
      $('#v-now-title').textContent = nowIt.title || '';
      $('#v-now-badges').innerHTML = badgesOf(nowIt);
      const ck = V.checks[nowIt.id] || {};
      const memoText = ck.memo || nowIt.note || '메모 없음 — 행을 길게 눌러 남기세요.';
      const who = ck.memo_by ? ` <b>메모 · ${esc(ck.memo_by)}</b>` : (ck.memo ? ' <b>메모</b>' : '');
      const when = ck.memo_at ? ` <span style="opacity:.7">(${esc(hhmmLocal(ck.memo_at))})</span>` : '';
      $('#v-now-memo').innerHTML = `<b>${nowIt.breaking ? '속보 · ' : ''}</b>${who ? who + when + ' ' : ''}${esc(memoText)}`;
    } else {
      nowBox.classList.remove('now');
      $('#v-now-label').textContent = items.length ? '● 대기 — 아직 ON AIR 전' : '● 대기';
      $('#v-now-title').textContent = items.length ? (nextIdx >= 0 ? (items[nextIdx].title || '') : '모든 항목 완료') : '큐시트 없음';
      $('#v-now-badges').innerHTML = (nextIdx >= 0 && items[nextIdx]) ? badgesOf(items[nextIdx]) : '';
      $('#v-now-memo').textContent = items.length ? '데스크가 [ON AIR]로 표시하면 이 카드가 지금 방송 중인 항목을 크게 보여 줍니다.' : '데스크가 편성하면 자동으로 반영됩니다.';
    }
    const nextIt = nextIdx >= 0 ? items[nextIdx] : null;
    $('#v-next-label').textContent = nextIt ? `NEXT — No.${nextIdx + 1}` : 'NEXT';
    $('#v-next-title').textContent = nextIt ? (nextIt.title || '') : (nowIt ? '다음 항목 없음' : '—');
    $('#v-next-badges').innerHTML = nextIt ? badgesOf(nextIt) : '';
  }

  function updateStatusLine() {
    const el = $('#v-status-hint');
    if (!el) return;
    const wake = V.wakeLock ? '<b>Wake Lock 켜짐</b>' : (V.wakeTried ? '<b>Wake Lock 대기</b>' : '<b>Wake Lock 준비</b>');
    const sync = V.lastSync ? hhmmLocal(V.lastSync.toISOString()) : '—';
    el.innerHTML = `· 데스크 편성 변경 <b>3초 자동 반영</b><br>· 화면 꺼짐 방지 ${wake}<br>· 다크/라이트 고대비 전환<br>· 마지막 반영 <b>${esc(sync)}</b> · 종이 인쇄본 · <b>10분 전 자동 스냅샷</b>과 병행`;
  }

  /* ───────────── 완료 체크·메모 저장 ───────────── */
  async function toggleCheck(id) {
    const it = V.items.find(x => x.id === id);
    if (!it) return;
    const prev = JSON.parse(JSON.stringify(V.checks[id] || {}));
    const nextVal = !(V.checks[id] && V.checks[id].checked);
    V.checks[id] = { ...(V.checks[id] || {}), checked: nextVal,
      checked_by: nextVal ? ((API.me && API.me.name) || '') : '', checked_at: nextVal ? new Date().toISOString() : '' };
    render();
    try {
      const r = await API.viewerCheck({ date: V.date, news: V.news, item_id: id, checked: nextVal });
      V.checks[id] = { ...(V.checks[id] || {}), ...(r.check || {}), checked: nextVal };
      render();
      const nextRow = document.querySelector(`.vrow[data-item="${id}"]`);
      if (nextRow && nextVal) {
        const nx = nextRow.nextElementSibling;
        if (nx && nx.classList.contains('vrow')) {
          try { nx.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } catch (e) {}
        }
      }
    } catch (e) {
      V.checks[id] = prev; render();
      toast((e && e.message) || '체크를 저장하지 못했습니다.');
    }
  }

  function openMemo(id) {
    const it = V.items.find(x => x.id === id);
    if (!it) return;
    V.memoItem = id;
    const ck = V.checks[id] || {};
    $('#v-memo-head').textContent = `짧은 메모 · No.${it.order || ''} ${it.title || ''}`;
    $('#v-memo-input').value = ck.memo || '';
    $('#v-memo-modal').classList.remove('hidden');
    setTimeout(() => { const inp = $('#v-memo-input'); inp.focus(); inp.select(); }, 30);
  }
  function closeMemo() {
    $('#v-memo-modal').classList.add('hidden');
    V.memoItem = null;
  }
  async function saveMemo(clear) {
    const id = V.memoItem;
    if (!id) return closeMemo();
    const val = clear ? '' : $('#v-memo-input').value.trim().slice(0, 80);
    const prev = JSON.parse(JSON.stringify(V.checks[id] || {}));
    V.checks[id] = { ...(V.checks[id] || {}), memo: val };
    closeMemo();
    render();
    try {
      const r = await API.viewerCheck({ date: V.date, news: V.news, item_id: id, memo: val });
      V.checks[id] = { ...(V.checks[id] || {}), ...(r.check || {}), memo: val };
      render();
      toast(val ? '메모를 저장했습니다.' : '메모를 지웠습니다.');
    } catch (e) {
      V.checks[id] = prev; render();
      toast((e && e.message) || '메모를 저장하지 못했습니다.');
    }
  }

  /* ───────────── Wake Lock ───────────── */
  function updateWakeChip() {
    const chip = $('#v-chip-wake');
    if (!chip) return;
    if (V.wakeLock) { chip.className = 'vchip green'; chip.textContent = '화면 켜짐 유지'; }
    else if (!('wakeLock' in navigator)) { chip.className = 'vchip gray'; chip.textContent = '화면 유지 미지원'; }
    else if (V.wakeTried) { chip.className = 'vchip amber'; chip.textContent = '탭하면 화면 유지'; }
    else { chip.className = 'vchip green'; chip.textContent = '화면 켜짐 유지'; }
  }
  async function toggleWake(fromClick) {
    if (!('wakeLock' in navigator)) { V.wakeTried = true; updateWakeChip(); if (fromClick) toast('이 브라우저는 화면 켜짐 유지를 지원하지 않습니다.'); return; }
    try {
      if (V.wakeLock && fromClick) {
        await V.wakeLock.release(); V.wakeLock = null; V.wakeTried = true; updateWakeChip(); toast('화면 켜짐 유지를 껐습니다.'); return;
      }
      V.wakeTried = true;
      V.wakeLock = await navigator.wakeLock.request('screen');
      V.wakeLock.addEventListener('release', () => { V.wakeLock = null; updateWakeChip(); });
      updateWakeChip();
      if (fromClick) toast('화면 켜짐 유지를 켰습니다.');
    } catch (e) {
      V.wakeLock = null; V.wakeTried = true; updateWakeChip();
      if (fromClick) toast('화면 켜짐 유지를 켤 수 없습니다: ' + ((e && e.message) || ''));
    }
    updateStatusLine();
  }

  /* ───────────── 도우미 ───────────── */
  function mmssOf(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    return pad2(Math.floor(sec / 60)) + ':' + pad2(sec % 60);
  }
  function mmssShort(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    return Math.floor(sec / 60) + ':' + pad2(sec % 60);
  }
  function hhmmLocal(iso) {
    if (!iso) return '';
    const m = /T(\d{2}):(\d{2})/.exec(String(iso));
    return m ? m[1] + ':' + m[2] : String(iso).slice(11, 16);
  }
  function guard(fn) {
    return async function (e) {
      try { return await fn(e); }
      catch (err) { console.error(err); toast((err && err.message) || '처리하지 못했습니다.'); }
    };
  }

  // BACK-TIMING 헤더 현재 시각 1초 갱신
  setInterval(() => {
    const el = document.querySelector('#v-bt-meta .vnow');
    if (el) el.textContent = clockNow();
  }, 1000);

  async function init() {
    loadTheme();
    bindStatic();
    try { await window.ND.readyPromise; } catch (e) {}
    API = window.ND;
    if (!API) { return; }
    const q = new URLSearchParams(location.search);
    V.date = q.get('date') || todayKST();
    V.news = q.get('news') || '';
    if (!API.me) { await showLogin(); return; }
    await startViewer();
  }
  document.addEventListener('DOMContentLoaded', init);
  if (document.readyState !== 'loading') init();
})();
