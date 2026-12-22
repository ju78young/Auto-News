/* 큐시트 인쇄(PDF) — 방송 현장에서 쓰는 B4(257×364mm, JIS B4 세로) 큐시트 양식
   한 장에 28줄 고정. 화면은 종이 미리보기, 인쇄는 B4 세로 한 장씩.
   상단 용지 선택에서 A4 로 바꿀 수 있지만 기본값은 B4 다. */
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const H = () => window.ND.helpers;
  const esc = (t) => H().esc(t);
  const mmss = (s) => H().mmss(s);
  const qs = new URLSearchParams(location.search);
  const ROWS_PER_PAGE = 28;
  let API = null;
  let date = qs.get('date') || '';
  let news = qs.get('news') || '';
  let paper = qs.get('paper') === 'a4' ? 'a4' : 'b4';   // 기본 용지: B4(257×364mm)

  const WEEK = ['일', '월', '화', '수', '목', '금', '토'];
  const PRINTED_AT = new Date();

  /* ── VIDEO 칸 그림(앵커) — 인쇄에서 작고 또렷하게 보이도록 실루엣으로 그린다 ── */
  const ANCHOR_SVG = {
    male: '<svg class="aicon" viewBox="0 0 24 24" aria-hidden="true">'
      + '<circle cx="12" cy="6.6" r="4.1" fill="currentColor"/>'
      + '<path d="M3.4 21.4c0-4.8 3.9-7.9 8.6-7.9s8.6 3.1 8.6 7.9z" fill="currentColor"/>'
      + '<path d="M10.4 13.9 12 16.1l1.6-2.2" fill="none" stroke="#fff" stroke-width="1.5"/></svg>',
    female: '<svg class="aicon" viewBox="0 0 24 24" aria-hidden="true">'
      + '<path d="M6.9 8.2c0-4.1 2.3-6.3 5.1-6.3s5.1 2.2 5.1 6.3c0 1.1-.3 2.1-.7 2.7H7.6c-.4-.6-.7-1.6-.7-2.7z" fill="currentColor"/>'
      + '<circle cx="12" cy="8.4" r="3.5" fill="currentColor"/>'
      + '<path d="M4.2 21.4c0-4.7 3.7-7.7 7.8-7.7s7.8 3 7.8 7.7z" fill="currentColor"/></svg>',
    both: '<svg class="aicon" viewBox="0 0 24 24" aria-hidden="true">'
      + '<circle cx="7.4" cy="7.6" r="3.3" fill="currentColor"/>'
      + '<path d="M1.4 21c0-4 2.8-6.5 6-6.5s6 2.5 6 6.5z" fill="currentColor"/>'
      + '<circle cx="16.8" cy="7.6" r="3.3" fill="currentColor"/>'
      + '<path d="M11.2 21c0-4 2.8-6.5 6-6.5s6 2.5 6 6.5z" fill="currentColor"/></svg>'
  };
  const KAN = '<span class="kan">完</span>';

  function todayStr() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function weekdayOf(ymd) {
    const d = new Date(String(ymd).slice(0, 10) + 'T00:00:00');
    return isNaN(d.getTime()) ? '' : WEEK[d.getDay()];
  }
  function koreanDate(ymd) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ymd || ''));
    if (!m) return String(ymd || '');
    return `${m[1]}년${Number(m[2])}월${Number(m[3])}일`;
  }
  /* 방송시간 — 프로그램에 저장된 네 자리(1710)나 여덟 자리(17101730) 숫자를 17:10 / 17:10-17:30 으로 */
  function airRange(digits) {
    const d = String(digits || '').replace(/\D/g, '');
    if (d.length === 8) return `${d.slice(0, 2)}:${d.slice(2, 4)}-${d.slice(4, 6)}:${d.slice(6, 8)}`;
    if (d.length === 4) return `${d.slice(0, 2)}:${d.slice(2, 4)}`;
    return '';
  }
  function printedAt() {
    return `${String(PRINTED_AT.getMonth() + 1).padStart(2, '0')}월${String(PRINTED_AT.getDate()).padStart(2, '0')}일 `
      + `${String(PRINTED_AT.getHours()).padStart(2, '0')}:${String(PRINTED_AT.getMinutes()).padStart(2, '0')}`;
  }
  /* 프로그램 제목 — 채널 이름이 프로그램명과 다르면 앞에 붙인다(사내 채널 설정 → '<채널> 뉴스 (오후)') */
  function programTitle(script) {
    const name = String(script.news_name || '').trim();
    const ch = String(script.channel || '').trim();
    if (!name) return ch || '큐시트';
    if (!ch || name.indexOf(ch) === 0) return name;
    if (ch === '뉴스 데스크') return name;   // 기본 채널 이름은 앱 이름이라 그대로 둔다
    return ch + ' ' + name;
  }

  async function boot() {
    await window.ND.readyPromise;
    API = window.ND;
    if (!API.me) { location.href = 'index.html'; return; }
    if (!date) date = todayStr();
    $('#pdate').value = date;
    $('#pdo').addEventListener('click', () => window.print());
    $('#pback').addEventListener('click', () => window.close());
    $('#pdate').addEventListener('change', (e) => { date = e.target.value || todayStr(); render(); });
    $('#pnews').addEventListener('change', (e) => { news = e.target.value; render(); });
    const ppaper = $('#ppaper');
    if (ppaper) ppaper.addEventListener('change', (e) => applyPaper(e.target.value));
    applyPaper(paper);
    try {
      const progs = await API.listPrograms();
      if (!news) news = (progs[0] || {}).id || '';
      $('#pnews').innerHTML = progs.map(p => `<option value="${esc(p.id)}" ${p.id === news ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
    } catch (e) { /* 무시 */ }
    await render();
    fitScreen();
    window.addEventListener('resize', fitScreen);
    if (qs.get('auto') === '1') setTimeout(() => window.print(), 700);
  }

  /* 용지 규격 적용 — 기본 B4(257×364mm), A4 를 고르면 시트 크기·글씨 배율(body.paper-a4)과
     @page 규격을 바꾼다. @page 는 CSS 변수를 쓸 수 없어 규칙을 직접 넣는다. */
  function applyPaper(p) {
    paper = p === 'a4' ? 'a4' : 'b4';
    document.body.classList.toggle('paper-a4', paper === 'a4');
    let st = document.getElementById('page-rule');
    if (!st) { st = document.createElement('style'); st.id = 'page-rule'; document.head.appendChild(st); }
    st.textContent = paper === 'a4'
      ? '@page { size: 210mm 297mm; margin: 9mm 9mm 8mm; }'
      : '';
    const sel = $('#ppaper');
    if (sel) sel.value = paper;
    fitScreen();
  }

  /* 좁은 화면에서는 종이를 비율대로 줄여 보여 준다(내용·인쇄는 그대로) */
  function fitScreen() {
    const pages = $('#pages');
    if (!pages || !pages.firstElementChild) return;
    const paperW = pages.firstElementChild.offsetWidth || 971;   // B4 257mm ≈ 971px
    const avail = pages.parentElement.clientWidth - 16;
    const scale = Math.min(1, avail / paperW);
    pages.style.setProperty('--zoom', String(scale));
  }

  async function branding() {
    try { return await API.getBranding(); } catch (e) { return null; }
  }

  function iconAbbr(key) {
    if (window.NDIcons) {
      const row = NDIcons.byKey[key];
      if (row && row.abbr) return row.abbr;
    }
    return String(key || '').toUpperCase();
  }

  function headHtml(s, page, pages) {
    const st = s.staff || {};
    const air = airRange(s.air_time);
    const title = programTitle(s);
    const airLine = '방송일: ' + koreanDate(s.date) + (air ? ' ' + air : '') + ' (' + weekdayOf(s.date) + '요일)';
    const headline = String(s.title || '').trim();
    const staff = [['MC', st.anchor], ['TD', st.td], ['PD', st.pd]]
      .map(([k, v]) => `<span class="who"><b>${k}:</b>${esc(v || '—')}</span>`).join('');
    const bt = s.back_timing || {};
    const btLine = bt.target_end ? `<div class="cs-bt">BACK-TIMING 목표 종료 ${esc(bt.target_end)} · ${esc(bt.diff_text || '—')} · FLOAT ${bt.float_count || 0} · BREAK ${bt.break_count || 0}</div>` : '';
    return `
      <div class="cs-head">
        <div class="cs-titlebar">
          <div class="cs-brand"><img src="assets/ubc_logo.png" alt="UBC"><span class="cs-ubc">UBC 울산방송</span><span class="cs-sys">통합 보도정보시스템</span></div>
          <h1 class="cs-title">${esc(title)}</h1>
          <div class="cs-staff">${staff}</div>
          ${headline && headline !== title ? `<div class="cs-headline">${esc(headline)}</div>` : ''}
          ${btLine}
        </div>
        <div class="cs-sign">
          <table>
            <thead><tr><th>담당</th><th>팀장</th><th>국장</th></tr></thead>
            <tbody><tr><td></td><td></td><td></td></tr></tbody>
          </table>
        </div>
        <div class="cs-meta">
          <span class="air">${esc(airLine)}</span>
          <span class="prt">인쇄일: ${printedAt()}</span>
          <span class="pg">Page: ${page} / ${pages}</span>
        </div>
      </div>`;
  }

  const PRINT_ANCHOR_IMG = { male: 'assets/icons/anchor_m.png', female: 'assets/icons/anchor_f.png', both: 'assets/icons/anchor_2s.png' };
  const PRINT_BADGE_IMG = { am: 'assets/icons/anchor_m.png', af: 'assets/icons/anchor_f.png', '2s': 'assets/icons/anchor_2s.png' };

  function videoCell(it) {
    const out = [];
    const anchor = it.video_anchor || '';
    if (anchor && PRINT_ANCHOR_IMG[anchor]) out.push(`<img class="panchor" src="${PRINT_ANCHOR_IMG[anchor]}" alt="${esc(anchor)}">`);
    else if (anchor && ANCHOR_SVG[anchor]) out.push(ANCHOR_SVG[anchor]);
    const vcr = it.video_vcr !== undefined ? it.video_vcr : /vcr/.test(String(it.read || ''));
    if (vcr) out.push('<span class="vcr">VCR</span>' + (anchor ? '' : KAN));
    return out.join('');
  }

  function audioCell(it) {
    const text = it.audio_text !== undefined ? it.audio_text : '';
    const micOn = (it.mic === 'on') || it.mic_on === true;
    const mic = `<span class="pmic ${micOn ? 'on' : 'off'}">${micOn ? 'MIC ON' : 'MIC OFF'}</span>`;
    if (!text) return mic;
    if (/^VCR/.test(text)) return '<span class="vcr">VCR</span>' + KAN + mic;
    return '<span class="atxt">' + esc(text) + '</span>' + mic;
  }

  function rowHtml(it) {
    const cls = [it.status === 'SKIP' ? 'skip' : '', it.status === 'ON AIR' ? 'onair' : '',
                 it.float ? 'float' : '', it.break ? 'break' : ''].join(' ');
    const badges = (it.icon_badges || []).filter(k => k !== 'float').map(k => PRINT_BADGE_IMG[k]
      ? `<img class="pbi" src="${PRINT_BADGE_IMG[k]}" alt="${esc(iconAbbr(k))}">`
      : `<span class="pb">${esc(iconAbbr(k))}</span>`).join('');
    const badgeGroup = badges ? `<span class="pbadges">${badges}</span>` : '';
    return `<tr class="${cls}">
      <td class="c no">${String(it.order).padStart(2, '0')}</td>
      <td class="c mono">${esc(it.duration_text || mmss(it.duration_sec))}</td>
      <td class="c mono">${esc(mmss((it.start_offset || 0) + (it.duration_sec || 0)))}</td>
      <td class="t title">${it.breaking ? '<b class="brk">속보</b> ' : ''}${it.float ? '<b class="brk">FLOAT</b> ' : ''}${it.break ? '<b class="brk brk-b">BREAK</b> ' : ''}${badgeGroup}${esc(it.title || '')}</td>
      <td class="c vid">${videoCell(it)}</td>
      <td class="c aud">${audioCell(it)}</td>
      <td class="c wr">${esc(it.author || '')}</td>
      <td class="note"><div class="notebox">${esc(it.note || '')}</div></td>
      <td class="c p">${it.prompter ? '<b>P</b>' : ''}</td>
      <td class="c s">${esc(it.slate || '')}</td>
    </tr>`;
  }

  function blankRow(n) {
    return `<tr class="blank">
      <td class="c no">${String(n).padStart(2, '0')}</td><td class="c mono dim">:</td><td class="c mono dim">:</td>
      <td class="t title"></td><td class="c vid"></td><td class="c aud"></td>
      <td class="c wr"></td><td class="note"></td><td class="c p"></td><td class="c s"></td>
    </tr>`;
  }

  function pageHtml(s, rows, page, pages) {
    const body = rows.map(rowHtml).join('');
    const base = (page - 1) * ROWS_PER_PAGE + rows.length;   // 빈 줄 번호는 앞 장에서 이어진다
    const blanks = Array.from({ length: ROWS_PER_PAGE - rows.length },
      (_, i) => blankRow(base + i + 1)).join('');
    return `<article class="page">
      ${headHtml(s, page, pages)}
      <table class="cs-table">
        <colgroup>
          <col class="w-no"><col class="w-dur"><col class="w-cum"><col class="w-title">
          <col class="w-video"><col class="w-audio"><col class="w-writer"><col class="w-note">
          <col class="w-p"><col class="w-s">
        </colgroup>
        <thead><tr>
          <th>NO</th><th>소요</th><th>누적</th><th>제&nbsp;&nbsp;목</th><th>VIDEO</th><th>AUDIO</th>
          <th>기자</th><th>비&nbsp;&nbsp;고</th><th>P</th><th>S</th>
        </tr></thead>
        <tbody>${body}${blanks}</tbody>
      </table>
    </article>`;
  }

  async function render() {
    const sheet = $('#pages');
    let s = null;
    try { s = await API.cueScript(date, news); } catch (e) { s = null; }
    if (!s) {
      sheet.innerHTML = '<p class="loading">이 뉴스·날짜의 큐시트가 없습니다.</p>';
      return;
    }
    const items = s.items || [];
    const chunks = [];
    for (let i = 0; i < items.length; i += ROWS_PER_PAGE) chunks.push(items.slice(i, i + ROWS_PER_PAGE));
    if (!chunks.length) chunks.push([]);
    sheet.innerHTML = chunks.map((rows, i) => pageHtml(s, rows, i + 1, chunks.length)).join('');
    document.title = programTitle(s) + ' ' + s.date + ' 큐시트';
    const sum = $('#psum');
    if (sum) {
      const target = s.target_sec || 0;
      const usedSec = (s.used_duration_sec !== undefined ? s.used_duration_sec : s.total_duration_sec) || 0;
      const diff = target ? usedSec - target : null;
      sum.textContent = `총 소요 ${mmss(s.total_duration_sec)} · 실방송 ${mmss(s.used_duration_sec)}`
        + (target ? ` · 목표 ${mmss(target)} (${diff > 0 ? '오버 +' : diff < 0 ? '언더 -' : '정상 ±'}${mmss(Math.abs(diff))})` : '')
        + ` · ${items.length}건 · ${chunks.length}장`;
    }
    fitScreen();
    // 개인용 로고가 있으면 인쇄 여백에 얹지 않고 화면 상단 표시용으로만 쓴다
    await branding();
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
