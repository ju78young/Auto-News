/* 큐시트 인쇄(PDF) 페이지 */
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const H = () => window.ND.helpers;
  const esc = (t) => H().esc(t);
  const mmss = (s) => H().mmss(s);
  const qs = new URLSearchParams(location.search);
  let API = null;
  let date = qs.get('date') || '';
  let news = qs.get('news') || '';

  function todayStr() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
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
    try {
      const progs = await API.listPrograms();
      if (!news) news = (progs[0] || {}).id || '';
      $('#pnews').innerHTML = progs.map(p => `<option value="${esc(p.id)}" ${p.id === news ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
    } catch (e) { /* 무시 */ }
    await render();
    if (qs.get('auto') === '1') setTimeout(() => window.print(), 700);
  }

  async function branding() {
    try { return await API.getBranding(); } catch (e) { return null; }
  }

  async function render() {
    let s = null;
    try { s = await API.cueScript(date, news); } catch (e) { s = null; }
    const b = await branding();
    const sheet = $('#sheet');
    if (!s) {
      sheet.innerHTML = '<p class="loading">이 뉴스·날짜의 큐시트가 없습니다.</p>';
      return;
    }
    const target = s.target_sec || 0;
    const diff = target ? target - s.total_duration_sec : null;
    const diffCls = diff === null ? '' : diff < 0 ? 'over' : diff > 0 ? 'under' : '';
    const stf = s.staff || {};
    const staffText = [['작성자', stf.writer], ['아나운서', stf.anchor],
                       ['기술감독(TD)', stf.td], ['뉴스PD', stf.pd]]
      .filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(' · ');
    const READ = { male: '남자', female: '여자', both: '투샷', vcr: 'VCR' };
    const rows = s.items.map(it => `      <tr class="${it.status === 'ON AIR' ? 'onair' : ''} ${it.status === 'SKIP' ? 'skip' : ''} ${it.custom ? 'custom' : ''}">
        <td class="num">${String(it.order).padStart(2, '0')}</td>
        <td class="badge"><span class="bdg ${esc(it.badge || '–')}">${esc(it.badge || '–')}</span></td>
        <td class="rd">${READ[it.read] ? `<span class="rbadge r-${esc(it.read)}">${READ[it.read]}</span>` : ''}</td>
        <td class="title">${it.breaking ? '<span class="brk">속보</span>' : ''}${it.custom ? `<span class="kindbadge">${esc(it.type || '비기사')}</span>` : ''}${esc(it.title)}
          ${it.embargo_at ? `<span class="emb">엠바고 ${esc(it.embargo_at)}</span>` : ''}
          ${it.anchor ? `<div class="anchorline">${esc(it.anchor)}</div>` : ''}
          ${(it.subtitles || []).length ? `<div class="subs">${it.subtitles.map((sub, i) => `<span><i>S${i + 1}</i>${esc(sub)}</span>`).join('')}</div>` : ''}</td>
        <td>${esc(it.author || '')}</td>
        <td class="mono">${esc(it.start_text || mmss(it.start_offset))}</td>
        <td class="mono">${esc(it.duration_text || mmss(it.duration_sec))}</td>
        <td class="st">${esc(it.status)}</td>
        <td class="clip">${esc(it.clip_id || '')}</td>
      </tr>`).join('');

    const subs = [];
    s.items.forEach(it => (it.subtitles || []).forEach((sub, i) => {
      subs.push(`<li><b>${String(it.order).padStart(2, '0')}-${i + 1}</b> ${esc(sub)}</li>`);
    }));

    sheet.innerHTML = `
      <div class="head">
        ${b && b.logo_data ? `<img class="logo on-light" id="plogo" src="${b.logo_data}" alt="로고">` : ''}
        <div class="titles">
          <h1>${esc(s.news_name || '')} 큐시트${s.title ? ' · ' + esc(s.title) : ''}</h1>
          <div class="sub">${esc(s.channel || '')} · ${esc(s.date)} · ${s.items.length}건 · 총 ${mmss(s.total_duration_sec)}</div>
          ${staffText ? `<div class="sub staff">${esc(staffText)}</div>` : ''}
        </div>
        <div class="stamp">
          <b>${s.finalized ? '방송 완료' : (s.status === 'confirmed' ? '확정' : '작성중')}</b>
          ${s.finalized && s.finalized_by ? esc(s.finalized_by) + ' · ' : ''}출력 ${new Date().toLocaleString('ko-KR', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })}
        </div>
      </div>
      <div class="summary">
        <span>총 소요 <b>${mmss(s.total_duration_sec)}</b></span>
        <span>실방송 <b>${mmss(s.used_duration_sec !== undefined ? s.used_duration_sec : s.total_duration_sec)}</b></span>
        <span>자막 <b>${subs.length}건</b></span>
        <span>목표 <b>${target ? mmss(target) : '—'}</b></span>
        <span class="${diffCls}">${diff === null ? '여유/초과' : diff < 0 ? '초과' : diff > 0 ? '여유' : '정확'}
          <b>${diff === null ? '—' : (diff < 0 ? '-' : diff > 0 ? '+' : '±') + mmss(Math.abs(diff))}</b></span>
        <span>방송일 <b>${esc(s.date)}</b></span>
      </div>
      <table>
        <thead><tr>
          <th>순번</th><th>구분</th><th>진행</th><th>제목 / 앵커멘트</th><th>작성자</th>
          <th>시작</th><th>길이</th><th>상태</th><th>클립</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
      ${subs.length ? `<section class="subbox"><h2>자막 · 수퍼 (${subs.length}건)</h2><ol>${subs.join('')}</ol></section>` : ''}
      <div class="sign"><span>데스크</span><span>아나운서</span><span>송출</span></div>
      <div class="foot"><span>${esc(s.channel || '')} · ${esc(s.news_name || '')}</span><span>뉴스 데스크</span></div>`;

    // 흰 종이 위에서는 밝은 로고를 자동으로 어둡게
    const img = $('#plogo');
    if (img) {
      img.onload = () => {
        try {
          const c = document.createElement('canvas'); c.width = 40; c.height = 40;
          const ctx = c.getContext('2d'); ctx.drawImage(img, 0, 0, 40, 40);
          const px = ctx.getImageData(0, 0, 40, 40).data;
          let sum = 0, n = 0;
          for (let i = 0; i < px.length; i += 4) if (px[i + 3] > 40) { sum += 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2]; n++; }
          if (n && sum / n > 140) img.style.filter = 'brightness(0)';
        } catch (e) {}
      };
    }
    document.title = (s.news_name || '') + ' 큐시트 ' + s.date;
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();
