/* 큐시트 인쇄(PDF) — 방송 현장에서 쓰는 B4(257×364mm, JIS B4 세로) 큐시트 양식
   한 장에 28줄 고정. 화면은 종이 미리보기, 인쇄는 B4 세로 한 장씩.
   상단 용지 선택에서 A4 로 바꿀 수 있지만 기본값은 B4 다.

   v2.1.6 — 이 파일의 시트 템플릿(headHtml · rowHtml · blankRow · pageHtml)은
   print.html(인쇄)과 index.html 의 'B4 인쇄지 편집' 모드(app.js)가 **같은 함수·같은 클래스**로
   함께 쓴다(화면에서 보는 그대로 인쇄). window.NDCueSheet 로 내보낸다. */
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

  /* ───────── v2.1.6 — B4 인쇄지 칸별 이모티콘 · 방송 기호 ─────────
     셀을 누르면 그 칸에 맞는 기호 팔레트가 뜬다. 고른 기호는 item.symbols 에 저장되고
     화면(B4 편집)과 인쇄(print.html)에 똑같이 그려진다.
     field:true 인 기호(🚨 속보 · 🎤 마이크 · ⏸️ 브레이크)는 기존 큐시트 필드(breaking/mic/break)를
     그대로 토글해 기본 편집·프롬프터·뷰어와도 바로 연동된다. */
  const SYMBOLS = {
    /* v2.1.7 — VIDEO 칸은 '앵커 아이콘 + 형식 배지 + 송출·현장 연결 배지'로 구분한다.
       anchor·report·live 는 예전 큐시트에 저장된 기호를 그대로 보여 주기 위한 호환 항목이다. */
    anchor: { g: 'video', glyph: '🎙️', label: '앵커' },
    report: { g: 'video', glyph: '📺', label: '리포트' },
    ob: { g: 'video', glyph: '🚐', label: '중계차' },
    lte: { g: 'video', glyph: '📶', label: 'LTE' },
    vcr: { g: 'video', glyph: '🎬', label: 'VCR' },
    live: { g: 'video', glyph: '📡', label: '중계' },
    tel: { g: 'video', glyph: '☎️', label: '전화' },
    breaking: { g: 'video', glyph: '🚨', label: '속보', field: 'breaking' },
    talk: { g: 'video', glyph: '🗣️', label: '대담' },
    cg: { g: 'cg', glyph: '🎨', label: 'CG' },
    cc: { g: 'cg', glyph: '📝', label: '자막' },
    chart: { g: 'cg', glyph: '📊', label: '도표' },
    photo: { g: 'cg', glyph: '🖼️', label: '사진' },
    map: { g: 'cg', glyph: '🗺️', label: '지도' },
    full: { g: 'cg', glyph: '✨', label: '풀화면' },
    sound: { g: 'audio', glyph: '🔊', label: '음향' },
    mic: { g: 'audio', glyph: '🎤', label: '마이크', field: 'mic' },
    bgm: { g: 'audio', glyph: '🎵', label: 'BGM' },
    mute: { g: 'audio', glyph: '🔕', label: '무음' },
    brk: { g: 'audio', glyph: '⏸️', label: '브레이크', field: 'break' },
    timewarn: { g: 'audio', glyph: '⏱️', label: '시간주의' },
    check: { g: 'audio', glyph: '⚠️', label: '확인필요' },
    pin: { g: 'note', glyph: '📌', label: '고정' },
    swap: { g: 'note', glyph: '🔁', label: '교체' },
    done: { g: 'note', glyph: '✅', label: '완료' },
    hot: { g: 'note', glyph: '🔥', label: '주요' },
    attach: { g: 'note', glyph: '📎', label: '첨부' }
  };
  const SYMBOL_GROUPS = [
    { id: 'video', title: '형식 · 송출', sub: 'VIDEO 칸 — 현장 연결·소스', keys: ['ob', 'lte', 'vcr', 'tel', 'talk'] },
    { id: 'cg', title: 'CG · 그래픽 · 자료', sub: 'VIDEO 칸 — 자료 표시', keys: ['cg', 'cc', 'chart', 'photo', 'map', 'full'] },
    { id: 'audio', title: '오디오 · 진행', sub: 'AUDIO 칸', keys: ['sound', 'mic', 'bgm', 'mute', 'brk', 'timewarn', 'check'] },
    { id: 'note', title: '비고 · 상태', sub: '비고 칸', keys: ['pin', 'swap', 'done', 'hot', 'attach'] }
  ];
  const SYMBOL_KEYS = Object.keys(SYMBOLS);
  function cleanSymbols(keys) {
    const out = [];
    (Array.isArray(keys) ? keys : []).forEach(k => {
      const key = String(k || '');
      if (SYMBOLS[key] && !SYMBOLS[key].field && !out.includes(key)) out.push(key);
    });
    return out.slice(0, 12);
  }
  function symbolsHtml(keys, group) {
    if (!group) return '';
    const list = cleanSymbols(keys).filter(k => SYMBOLS[k].g === group);
    if (!list.length) return '';
    return `<span class="syms syms-${group}" data-group="${group}">`
      + list.map(k => `<span class="sym" data-sym="${k}" title="${esc(SYMBOLS[k].label)}">${SYMBOLS[k].glyph}</span>`).join('')
      + '</span>';
  }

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

  /* ─────────────────── 공용 시트 템플릿(인쇄 · B4 편집 공용) ─────────────────── */
  const PRINT_ANCHOR_IMG = { male: 'assets/icons/anchor_m.png', female: 'assets/icons/anchor_f.png', both: 'assets/icons/anchor_2s.png' };
  const PRINT_BADGE_IMG = { am: 'assets/icons/anchor_m.png', af: 'assets/icons/anchor_f.png', '2s': 'assets/icons/anchor_2s.png' };
  const ITEM_STATUS_LIST = ['대기', '준비', 'ON AIR', '완료', 'SKIP'];
  const FMT_LIST = ['', '리포트', '단신', '스트레이트', '앵커리드', '전화', '중계', '자막', '대담', '인터뷰', '스팟', '영상'];

  function escAttr(s) { return String(s || '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
  /* v2.2.4 — 항목 유튜브 다시보기 배지(화면 B4 편집 모드 전용 · 인쇄에는 찍히지 않는다) */
  function ytMiniHref(raw) {
    const s = String(raw || '').trim();
    if (!/^https?:\/\//i.test(s)) return '';
    let u; try { u = new URL(s); } catch (e) { return ''; }
    if (!['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'youtube-nocookie.com', 'www.youtube-nocookie.com'].includes(u.hostname.toLowerCase())) return '';
    return u.href;
  }
  function ytMiniBadge(it) {
    const u = ytMiniHref(it && it.youtube_url);
    if (!u) return '';
    return `<a class="yt-mini no-print" href="${escAttr(u)}" target="_blank" rel="noopener noreferrer" title="유튜브 다시보기 열기 — 새 탭" aria-label="유튜브 다시보기 열기">▶<span class="yt-mini-l">다시보기</span></a>`;
  }

  function iconAbbr(key) {
    if (window.NDIcons) {
      const row = NDIcons.byKey[key];
      if (row && row.abbr) return row.abbr;
    }
    return String(key || '').toUpperCase();
  }

  /* 머리말 — 인쇄: headHtml(s, page, pages) / 편집: headHtml(s, page, pages, {edit:true})
     v2.1.7 — 좌 UBC 로고 · 가운데 프로그램명(고딕)+큐시트 제목(가운데 정렬) · 우 결재란, 아래 방송일/인쇄일/Page */
  function headHtml(s, page, pages, opts) {
    opts = opts || {};
    const edit = !!opts.edit;
    const st = s.staff || {};
    const air = airRange(s.air_time);
    const title = programTitle(s);
    const airLine = '방송일: ' + koreanDate(s.date) + (air ? ' ' + air : '') + ' (' + weekdayOf(s.date) + '요일)';
    const headline = String(s.title || '').trim();
    const staffKeys = [['MC', 'anchor', st.anchor], ['TD', 'td', st.td], ['PD', 'pd', st.pd]];
    const staff = staffKeys.map(([k, key, v]) => edit
      ? `<span class="who"><b>${k}:</b><span class="who-v" contenteditable="true" data-b4-staff="${key}" title="${k} 이름 — 클릭해 수정">${esc(v || '—')}</span></span>`
      : `<span class="who"><b>${k}:</b>${esc(v || '—')}</span>`).join('');
    const bt = s.back_timing || {};
    const btLine = bt.target_end ? `<div class="cs-bt">BACK-TIMING 목표 종료 ${esc(bt.target_end)} · ${esc(bt.diff_text || '—')} · FLOAT ${bt.float_count || 0} · BREAK ${bt.break_count || 0}</div>` : '';
    const headlineHtml = edit
      ? `<div class="cs-headline b4-titleedit" contenteditable="true" data-b4-edit="cue-title" data-placeholder="큐시트 제목 — 클릭해 입력">${headline && headline !== title ? esc(headline) : ''}</div>`
      : (headline && headline !== title ? `<div class="cs-headline">${esc(headline)}</div>` : '');
    return `
      <div class="cs-head">
        <div class="cs-brand"><img src="assets/ubc_logo.png" alt="UBC"><span class="cs-ubc">UBC 울산방송</span><span class="cs-sys">통합 보도정보시스템</span></div>
        <div class="cs-titlebar">
          <h1 class="cs-title">${esc(title)}</h1>
          ${headlineHtml}
          <div class="cs-staff">${staff}</div>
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

  /* v2.1.7 — VIDEO 칸: 앵커 아이콘 + 형식 배지(리포트·단신·스트레이트·앵커리드…) + 송출·현장 연결 배지(중계차·LTE·VCR·전화·대담 + CG·자료)
     + 예전 표준 아이콘 배지(HEAD·TITLE·CM…)를 한 줄에 flex-wrap 으로 — 인쇄와 B4 편집이 똑같이 쓴다. */
  function videoSourceTags(it) {
    const out = [];
    const seen = new Set();
    const fmt = String(it.fmt || '').trim();
    (it.symbols || []).forEach(k => {
      const d = SYMBOLS[k];
      if (!d || d.field) return;
      if (d.g !== 'video' && d.g !== 'cg') return;
      const label = d.label;
      if (seen.has(label) || (fmt && label === fmt)) return;
      seen.add(label);
      out.push(label);
    });
    return out;
  }
  function videoCell(it, opts) {
    opts = opts || {};
    const out = [];
    const used = new Set();
    const anchor = it.video_anchor || '';
    if (anchor && PRINT_ANCHOR_IMG[anchor]) out.push(`<img class="panchor" src="${PRINT_ANCHOR_IMG[anchor]}" alt="${esc(anchor)}">`);
    else if (anchor && ANCHOR_SVG[anchor]) out.push(ANCHOR_SVG[anchor]);
    const vcr = it.video_vcr !== undefined ? it.video_vcr : /vcr/.test(String(it.read || ''));
    if (vcr) { out.push(`<span class="vtag vcr">${anchor ? 'VCR' : 'VCR 完'}</span>`); used.add('VCR'); }
    const fmt = String(it.fmt || '').trim();
    if (fmt && !used.has(fmt)) { out.push(`<span class="vtag fmt">${esc(fmt)}</span>`); used.add(fmt); }
    videoSourceTags(it).forEach(lbl => {
      if (used.has(lbl)) return;
      used.add(lbl);
      out.push(`<span class="vtag src">${esc(lbl)}</span>`);
    });
    const legacy = (it.icon_badges || []).filter(k => !['am', 'af', '2s', 'vcr', 'vcr_done', 'float'].includes(k));
    if (legacy.length) {
      out.push('<span class="pbadges">' + legacy.map(k => PRINT_BADGE_IMG[k]
        ? `<img class="pbi" src="${PRINT_BADGE_IMG[k]}" alt="${esc(iconAbbr(k))}">`
        : `<span class="pb">${esc(iconAbbr(k))}</span>`).join('') + '</span>');
    }
    return `<span class="vwrap">${out.join('')}</span>`;
  }

  /* AUDIO 칸 — 글자(예 A/VCR R)와 MIC 배지를 flex-wrap 한 덩어리로: 폭이 모자라면 MIC 가 아래 줄로 내려가 절대 잘리지 않는다. */
  function audioCell(it, opts) {
    opts = opts || {};
    const text = it.audio_text !== undefined ? it.audio_text : '';
    const micOn = (it.mic === 'on') || it.mic_on === true;
    const mic = `<span class="pmic ${micOn ? 'on' : 'off'}">${micOn ? 'MIC ON' : 'MIC OFF'}</span>`;
    const syms = symbolsHtml(it.symbols, 'audio');
    let main = '';
    if (text) main = /^VCR/.test(text) ? ('<span class="vcr">VCR</span>' + KAN) : ('<span class="atxt">' + esc(text) + '</span>');
    return `<span class="audwrap">${main}${mic}${syms}</span>`;
  }

  const STATUS_CLASS = { '대기': 'wait', '준비': 'ready', 'ON AIR': 'onair', '완료': 'done', 'SKIP': 'skip' };

  /* 한 줄. opts.edit = B4 인쇄지 편집 모드(손잡이 · 상태 배지 · 인라인 편집 힌트는 모두 .no-print 라 인쇄에는 안 나온다)
     v2.1.7 — 제 목 칸은 기사 제목(+ 속보 배지)만. 앵커·형식·송출·아이콘 배지는 모두 VIDEO 칸으로 옮겼다. */
  function rowHtml(it, opts) {
    opts = opts || {};
    const edit = !!opts.edit;
    const ro = !!opts.readonly;
    const idx = opts.idx !== undefined ? opts.idx : '';
    const cls = [it.status === 'SKIP' ? 'skip' : '', it.status === 'ON AIR' ? 'onair' : '',
                 it.float ? 'float' : '', it.break ? 'break' : '', it.skipped ? 'skipped' : '',
                 edit ? 'b4-row' : ''].join(' ').replace(/\s+/g, ' ').trim();
    const durText = esc(it.duration_text || mmss(it.duration_sec));
    const cumText = esc(mmss((it.start_offset || 0) + (it.skipped ? 0 : (it.duration_sec || 0))));
    const trAttr = edit ? ` data-item="${escAttr(it.id || '')}" data-idx="${idx}"` : '';
    const stt = it.status || '대기';
    const sttKey = STATUS_CLASS[stt] || 'wait';
    const gut = edit
      ? `<td class="gut no-print b4-gut"><span class="b4-gut-top">`
        + `<span class="b4-handle" draggable="${ro ? 'false' : 'true'}" title="끌어서 순서 이동">⋮⋮</span>`
        + `<button type="button" class="b4-edit-btn" data-b4-act="edit" title="행 편집 · 기사 상세">✎</button></span>`
        + (ro ? `<span class="b4-stchip st-${sttKey}">${esc(stt)}</span>`
              : `<button type="button" class="b4-stchip st-${sttKey}" data-b4-act="status-cycle" title="상태: ${escAttr(stt)} — 클릭해서 바꾸기">${esc(stt)}</button>`)
        + `</td>`
      : '';
    const titleEdit = edit && !ro && it.custom && !it.placeholder
      ? `<span class="b4-titletext" data-b4-edit="title" contenteditable="true" spellcheck="false">${esc(it.title || '')}</span>`
      : `<span class="b4-titletext">${esc(it.title || '')}</span>`;
    const noteSyms = symbolsHtml(it.symbols, 'note');
    const vidCls = 'c vid' + (edit ? ' b4-cell' : '');
    const audCls = 'c aud' + (edit ? ' b4-cell' : '');
    const noteBody = edit && !ro
      ? `<div class="notebox b4-inline" data-b4-edit="note" contenteditable="true" spellcheck="false" data-placeholder="비고…">${esc(it.note || '')}</div>`
      : `<div class="notebox">${esc(it.note || '')}</div>`;
    const wrBody = edit && !ro && it.custom
      ? `<span class="b4-inline" data-b4-edit="author" contenteditable="true" spellcheck="false" data-placeholder="기자">${esc(it.author || '')}</span>`
      : esc(it.author || '');
    const slateBody = edit && !ro
      ? `<span class="b4-inline b4-slate" data-b4-edit="slate" contenteditable="true" spellcheck="false" data-placeholder="">${esc(it.slate || '')}</span>`
      : esc(it.slate || '');
    if (!edit) {
      /* 인쇄 — 기존 B4 양식 그대로(제 목 = 제목 + 속보만, VIDEO = 앵커·형식·송출 배지) */
      return `<tr class="${cls}">
      <td class="c no">${String(it.order).padStart(2, '0')}</td>
      <td class="c mono">${durText}</td>
      <td class="c mono">${cumText}</td>
      <td class="t title">${it.breaking ? '<b class="brk">속보</b> ' : ''}${it.float ? '<b class="brk">FLOAT</b> ' : ''}${it.break ? '<b class="brk brk-b">BREAK</b> ' : ''}${it.skipped ? '<b class="brk brk-skip">SKIP</b> ' : ''}${esc(it.title || '')}</td>
      <td class="c vid">${videoCell(it)}</td>
      <td class="c aud">${audioCell(it)}</td>
      <td class="c wr">${esc(it.author || '')}</td>
      <td class="note">${noteSyms}<div class="notebox">${esc(it.note || '')}</div></td>
      <td class="c p">${it.prompter ? '<b>P</b>' : ''}</td>
      <td class="c s">${esc(it.slate || '')}</td>
    </tr>`;
    }
    return `<tr class="${cls}"${trAttr}>
      ${gut}
      <td class="c no"><span class="no-num">${String(it.order).padStart(2, '0')}</span></td>
      <td class="c mono dur"><span class="b4-inline b4-dur" data-b4-edit="dur" contenteditable="true" spellcheck="false" title="클릭해 소요 시간(분:초) 수정 — 예 01:30">${durText}</span></td>
      <td class="c mono cum">${cumText}</td>
      <td class="t title">${it.breaking ? '<b class="brk brk-live">🚨 속보</b> ' : ''}${it.float ? '<b class="brk">FLOAT</b> ' : ''}${it.break ? '<b class="brk brk-b">BREAK</b> ' : ''}${it.skipped ? '<b class="brk brk-skip">SKIP</b> ' : ''}${titleEdit}${ytMiniBadge(it)}</td>
      <td class="${vidCls}" data-b4-cell="video">${videoCell(it)}</td>
      <td class="${audCls}" data-b4-cell="audio">${audioCell(it)}</td>
      <td class="c wr">${wrBody}</td>
      <td class="note">${noteSyms}${noteBody}</td>
      <td class="c p${edit ? ' b4-toggle' : ''}" data-b4-act="prompter" title="프롬프터(P) 표시">${it.prompter ? '<b>P</b>' : (edit && !ro ? '<span class="no-print onoff">P</span>' : '')}</td>
      <td class="c s">${slateBody}</td>
    </tr>`;
  }

  function blankRow(n, opts) {
    opts = opts || {};
    const edit = !!opts.edit;
    const ro = !!opts.readonly;
    if (!edit) {
      return `<tr class="blank">
      <td class="c no">${String(n).padStart(2, '0')}</td><td class="c mono dim">:</td><td class="c mono dim">:</td>
      <td class="t title"></td><td class="c vid"></td><td class="c aud"></td>
      <td class="c wr"></td><td class="note"></td><td class="c p"></td><td class="c s"></td>
    </tr>`;
    }
    return `<tr class="blank b4-blank"${ro ? '' : ' data-b4-blank="1"'}>
      <td class="gut no-print"></td>
      <td class="c no"><span class="no-num">${String(n).padStart(2, '0')}</span></td><td class="c mono dim">:</td><td class="c mono dim">:</td>
      <td class="t title">${ro ? '' : '<span class="no-print b4-blank-add">＋ 빈 줄 — 클릭해서 기사 넣기</span>'}</td>
      <td class="c vid"></td><td class="c aud"></td>
      <td class="c wr"></td><td class="note"></td><td class="c p"></td><td class="c s"></td>
    </tr>`;
  }

  function pageHtml(s, rows, page, pages, opts) {
    opts = opts || {};
    const edit = !!opts.edit;
    const body = rows.map((it, i) => rowHtml(it, { edit, readonly: opts.readonly, idx: (page - 1) * ROWS_PER_PAGE + i })).join('');
    const base = (page - 1) * ROWS_PER_PAGE + rows.length;   // 빈 줄 번호는 앞 장에서 이어진다
    const blanks = Array.from({ length: Math.max(0, ROWS_PER_PAGE - rows.length) },
      (_, i) => blankRow(base + i + 1, { edit, readonly: opts.readonly })).join('');
    return `<article class="page${edit ? ' b4-edit-page' : ''}">
      ${headHtml(s, page, pages, opts)}
      <table class="cs-table">
        <colgroup>
          ${edit ? '<col class="w-gut">' : ''}${edit ? '' : ''}<col class="w-no"><col class="w-dur"><col class="w-cum"><col class="w-title">
          <col class="w-video"><col class="w-audio"><col class="w-writer"><col class="w-note">
          <col class="w-p"><col class="w-s">
        </colgroup>
        <thead><tr>
          ${edit ? '<th class="gut no-print">편집</th>' : ''}<th>NO</th><th>소요</th><th>누적</th><th>제&nbsp;&nbsp;목</th><th>VIDEO</th><th>AUDIO</th>
          <th>기자</th><th>비&nbsp;&nbsp;고</th><th>P</th><th>S</th>
        </tr></thead>
        <tbody>${body}${blanks}</tbody>
      </table>
    </article>`;
  }

  /* ─────────────────── print.html 전용(인쇄 페이지) ─────────────────── */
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

  /* 공용 내보내기 — index.html 의 B4 인쇄지 편집 모드도 같은 템플릿을 쓴다 */
  window.NDCueSheet = {
    ROWS_PER_PAGE, SYMBOLS, SYMBOL_GROUPS, SYMBOL_KEYS, cleanSymbols, symbolsHtml,
    programTitle, koreanDate, weekdayOf, airRange, printedAt,
    headHtml, rowHtml, blankRow, pageHtml, videoCell, audioCell,
  };

  /* print.html 에서만 인쇄 페이지를 띄운다(index.html 에서는 템플릿만 쓰임) */
  if (document.getElementById('pages')) {
    document.addEventListener('DOMContentLoaded', boot);
    if (document.readyState !== 'loading') boot();
  }
})();
