/* 뉴스 데스크 — TTS 오디오 초안 리허설(Web Speech API, 외부 API 키·패키지 없음)
   기사 작성기 · 프롬프터 · 큐시트에서 공용으로 쓴다.
   ko-KR 음성 선택 · 재생/일시정지/정지 · 배속 0.8~1.3× · 순차 낭독(현재 행 강조) */
(function (global) {
  'use strict';
  const RATES = [0.8, 0.9, 1.0, 1.1, 1.2, 1.3];
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function supported() {
    return typeof global.speechSynthesis !== 'undefined' && typeof global.SpeechSynthesisUtterance !== 'undefined';
  }
  function getVoices() {
    if (!supported()) return [];
    try { return Array.from(global.speechSynthesis.getVoices() || []); } catch (e) { return []; }
  }
  function koreanVoices() {
    const all = getVoices();
    const ko = all.filter(v => /^ko([-_]|$)/i.test(String(v.lang || '')));
    return ko.length ? ko : all;
  }
  function pickVoice(name) {
    if (!supported()) return null;
    const all = getVoices();
    if (!all.length) return null;
    if (name) { const hit = all.find(v => v.name === name); if (hit) return hit; }
    return all.find(v => /^ko[-_]KR$/i.test(String(v.lang || '')))
      || all.find(v => /^ko([-_]|$)/i.test(String(v.lang || ''))) || null;
  }

  /* 긴 문장을 문장·문단 경계로 잘게 나눈다 — 일부 브라우저·안드로이드 WebView 에서 긴 발화가 중간에 끊기는 것을 막는다. */
  function splitChunks(text) {
    const paras = String(text || '').replace(/\r/g, '').split(/\n+/)
      .map(s => s.replace(/[ \t]+/g, ' ').trim()).filter(Boolean);
    const chunks = [];
    for (const p of paras) {
      const pieces = p.match(/[^.!?。！？]+[.!?。！？]?/g) || [p];
      let buf = '';
      for (let s of pieces) {
        s = s.trim();
        if (!s) continue;
        while (s.length > 160) {
          if (buf) { chunks.push(buf); buf = ''; }
          chunks.push(s.slice(0, 160));
          s = s.slice(160);
        }
        if (buf && (buf + ' ' + s).length > 160) { chunks.push(buf); buf = s; }
        else buf = buf ? (buf + ' ' + s) : s;
      }
      if (buf) chunks.push(buf);
    }
    return chunks;
  }

  function createPlayer(opts) {
    opts = opts || {};
    let state = 'idle';
    let segs = [];
    let idx = -1;
    let chunks = [];
    let chunkPos = 0;
    let gen = 0;
    let rate = Number(opts.rate) || 1.0;
    let voiceName = opts.voice || '';
    let utter = null;

    function setState(s) { state = s; try { opts.onState && opts.onState(s); } catch (e) {} }
    function setIndex(i, seg) { idx = i; try { opts.onIndex && opts.onIndex(i, seg || null); } catch (e) {} }

    function speakNext() {
      if (state !== 'playing') return;
      if (idx < 0 || idx >= segs.length) { setIndex(-1, null); setState('ended'); return; }
      if (chunkPos >= chunks.length) { startSegment(idx + 1); return; }
      const g = gen;
      let u;
      try { u = new global.SpeechSynthesisUtterance(chunks[chunkPos]); } catch (e) {
        setState('idle'); try { opts.onError && opts.onError('음성 낭독을 시작할 수 없습니다.'); } catch (err) {}
        return;
      }
      u.lang = 'ko-KR';
      u.rate = Math.max(0.5, Math.min(2, rate));
      u.pitch = 1;
      const v = pickVoice(voiceName);
      if (v) { try { u.voice = v; } catch (e) {} }
      u.onstart = () => { if (g !== gen) return; if (state === 'paused') return; setState('playing'); };
      u.onend = () => {
        if (g !== gen || state !== 'playing') return;
        chunkPos += 1;
        speakNext();
      };
      u.onerror = (ev) => {
        if (g !== gen) return;
        const err = ev && ev.error;
        if (err === 'interrupted' || err === 'canceled') return;
        setState('idle');
        try { opts.onError && opts.onError('음성 낭독 오류: ' + (err || '알 수 없음')); } catch (e) {}
      };
      utter = u;
      try { global.speechSynthesis.speak(u); } catch (e) {
        setState('idle');
        try { opts.onError && opts.onError('이 브라우저에서는 음성 낭독을 실행하지 못했습니다.'); } catch (err) {}
      }
    }

    function startSegment(i) {
      if (i < 0 || i >= segs.length) { setIndex(-1, null); setState('ended'); return; }
      while (i < segs.length && !splitChunks(segs[i].text).length) i += 1;
      if (i >= segs.length) { setIndex(-1, null); setState('ended'); return; }
      setIndex(i, segs[i]);
      chunks = splitChunks(segs[i].text);
      chunkPos = 0;
      setState('playing');
      speakNext();
    }

    function stop(silent) {
      gen += 1;
      chunks = []; chunkPos = 0; utter = null;
      try { if (supported()) global.speechSynthesis.cancel(); } catch (e) {}
      if (!silent) { setIndex(-1, null); setState('idle'); }
      else { idx = -1; state = 'idle'; }
    }

    function setSegments(list) {
      stop(true);
      segs = (Array.isArray(list) ? list : []).map((s, i) => ({
        id: s && s.id != null ? String(s.id) : String(i),
        title: (s && s.title) || '',
        text: String((s && s.text) || '').trim(),
      }));
      return segs.length;
    }
    function play(fromIdx) {
      if (!supported()) { try { opts.onError && opts.onError('이 브라우저는 음성 낭독(Web Speech)을 지원하지 않습니다.'); } catch (e) {} return false; }
      if (!segs.length) { try { opts.onError && opts.onError('읽을 원고가 없습니다.'); } catch (e) {} return false; }
      let start = (fromIdx === undefined || fromIdx === null) ? 0 : Number(fromIdx);
      if (!Number.isFinite(start) || start < 0) start = 0;
      stop(true);
      gen += 1;
      startSegment(Math.min(segs.length - 1, Math.floor(start)));
      return true;
    }
    function pause() {
      if (!supported() || state !== 'playing') return false;
      try { global.speechSynthesis.pause(); } catch (e) {}
      setState('paused');
      return true;
    }
    function resume() {
      if (!supported() || state !== 'paused') return false;
      try { global.speechSynthesis.resume(); } catch (e) {}
      setState('playing');
      return true;
    }
    function toggle(fromIdx) {
      if (state === 'playing') { pause(); return 'paused'; }
      if (state === 'paused') { resume(); return 'playing'; }
      play(fromIdx);
      return state;
    }
    function setRate(r) {
      const n = Math.max(0.5, Math.min(2, Number(r) || 1));
      rate = n;
      if (state === 'playing' || state === 'paused') {
        const cur = idx;
        const wasPlaying = state === 'playing';
        stop(true);
        play(cur);
        if (!wasPlaying) { try { global.speechSynthesis.pause(); } catch (e) {} setState('paused'); }
      }
    }
    function setVoice(name) {
      voiceName = String(name || '');
      if (state === 'playing' || state === 'paused') {
        const cur = idx;
        stop(true);
        play(cur);
      }
    }
    return {
      play, pause, resume, toggle, stop: () => stop(false), setSegments, setRate, setVoice,
      getState: () => state, getIndex: () => idx, getSegments: () => segs,
    };
  }

  const STATUS_LABEL = { idle: '대기', playing: '낭독 중', paused: '일시정지', ended: '낭독 끝' };

  /* 페이지에 재생 바를 붙인다 — [▶ 재생/⏸] [■ 정지] 현재 항목 · 속도(0.8~1.3×) · 한국어 음성 */
  function mountBar(barEl, opts) {
    opts = opts || {};
    if (!barEl) return null;
    const rateKey = opts.rateKey || 'nd.tts.rate';
    const voiceKey = opts.voiceKey || 'nd.tts.voice';
    let savedRate = 1.0, savedVoice = '';
    try { const r = Number(localStorage.getItem(rateKey)); if (RATES.includes(r)) savedRate = r; } catch (e) {}
    try { savedVoice = localStorage.getItem(voiceKey) || ''; } catch (e) {}
    barEl.classList.add('ttsbar');
    barEl.innerHTML = `<button type="button" class="tts-toggle" title="TTS 미리듣기 재생/일시정지">🔊 재생</button>`
      + `<button type="button" class="tts-stop" title="정지">■ 정지</button>`
      + `<span class="tts-now">—</span>`
      + `<label class="tts-rate-lbl">속도 <select class="tts-rate">${RATES.map(r => `<option value="${r}" ${r === savedRate ? 'selected' : ''}>${r.toFixed(1)}×</option>`).join('')}</select></label>`
      + `<label class="tts-voice-lbl">음성 <select class="tts-voice"><option value="">자동 (ko-KR)</option></select></label>`
      + `<span class="tts-status">대기</span>`;
    const btnToggle = barEl.querySelector('.tts-toggle');
    const btnStop = barEl.querySelector('.tts-stop');
    const nowEl = barEl.querySelector('.tts-now');
    const rateSel = barEl.querySelector('.tts-rate');
    const voiceSel = barEl.querySelector('.tts-voice');
    const statusEl = barEl.querySelector('.tts-status');

    let lastMsg = '';
    function refreshVoices() {
      if (!voiceSel) return;
      const list = koreanVoices();
      const optsHtml = ['<option value="">자동 (ko-KR)</option>'].concat(
        list.map(v => `<option value="${esc(v.name)}">${esc(v.name)} (${esc(v.lang || '')})</option>`)).join('');
      voiceSel.innerHTML = optsHtml;
      if (savedVoice && list.some(v => v.name === savedVoice)) voiceSel.value = savedVoice;
      voiceSel.disabled = !supported() || !list.length;
    }

    function refreshUi() {
      const st = player ? player.getState() : 'idle';
      btnToggle.textContent = st === 'playing' ? '⏸ 일시정지' : (st === 'paused' ? '▶ 이어 듣기' : '🔊 재생');
      btnToggle.setAttribute('aria-pressed', st === 'playing' ? 'true' : 'false');
      statusEl.textContent = lastMsg || STATUS_LABEL[st] || st;
      statusEl.className = 'tts-status ' + (lastMsg ? 'err' : st);
      if (!supported()) { statusEl.textContent = '이 브라우저는 음성 낭독(Web Speech)을 지원하지 않습니다.'; statusEl.className = 'tts-status err'; }
    }

    const player = createPlayer({
      rate: savedRate, voice: savedVoice,
      onState: (st) => {
        if (st === 'idle' || st === 'ended') { nowEl.textContent = '—'; if (st === 'ended') lastMsg = '낭독을 마쳤습니다.'; }
        refreshUi();
        try { opts.onState && opts.onState(st); } catch (e) {}
      },
      onIndex: (i, seg) => {
        if (seg) { nowEl.textContent = (seg.title ? seg.title : ('#' + (i + 1))); lastMsg = ''; }
        refreshUi();
        try { opts.onIndex && opts.onIndex(i, seg); } catch (e) {}
      },
      onError: (msg) => {
        lastMsg = msg || '낭독할 수 없습니다.';
        statusEl.textContent = lastMsg; statusEl.className = 'tts-status err';
        try { opts.onError && opts.onError(msg); } catch (e) {}
      },
    });

    function getStartIndex() {
      try { return opts.getStartIndex ? opts.getStartIndex() : 0; } catch (e) { return 0; }
    }
    function toggle() {
      lastMsg = '';
      if (!supported()) {
        statusEl.textContent = '이 브라우저는 음성 낭독(Web Speech)을 지원하지 않습니다.';
        statusEl.className = 'tts-status err';
        try { opts.onError && opts.onError('이 브라우저는 음성 낭독(Web Speech)을 지원하지 않습니다.'); } catch (e) {}
        return;
      }
      const st = player.getState();
      if (st === 'playing') { player.pause(); return; }
      if (st === 'paused') { player.resume(); return; }
      const list = (opts.getSegments ? opts.getSegments() : []) || [];
      const usable = list.filter(s => s && String(s.text || '').trim());
      if (!usable.length) {
        lastMsg = opts.emptyMessage || '읽을 원고가 없습니다.';
        statusEl.textContent = lastMsg; statusEl.className = 'tts-status err';
        try { opts.onError && opts.onError(lastMsg); } catch (e) {}
        return;
      }
      player.setSegments(list);
      player.play(Math.max(0, Number(getStartIndex()) || 0));
    }
    function stop() { lastMsg = ''; player.stop(); refreshUi(); }
    function restart() {
      const list = (opts.getSegments ? opts.getSegments() : []) || [];
      const usable = list.filter(s => s && String(s.text || '').trim());
      if (!usable.length) { stop(); return; }
      player.setSegments(list);
      player.play(Math.max(0, Number(getStartIndex()) || 0));
    }

    btnToggle.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); toggle(); });
    btnStop.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); stop(); });
    rateSel.addEventListener('change', () => {
      const r = Number(rateSel.value) || 1.0;
      savedRate = r; try { localStorage.setItem(rateKey, String(r)); } catch (e) {}
      player.setRate(r);
    });
    voiceSel.addEventListener('change', () => {
      savedVoice = voiceSel.value || ''; try { localStorage.setItem(voiceKey, savedVoice); } catch (e) {}
      player.setVoice(savedVoice);
    });
    if (supported() && typeof global.speechSynthesis.addEventListener === 'function') {
      try { global.speechSynthesis.addEventListener('voiceschanged', refreshVoices); } catch (e) {}
    }
    refreshVoices();
    refreshUi();
    return { player, toggle, stop, restart, refresh: refreshUi, refreshVoices, isPlaying: () => player.getState() === 'playing' || player.getState() === 'paused' };
  }

  global.NDTTS = { supported, getVoices, koreanVoices, pickVoice, splitChunks, createPlayer, mountBar, RATES };
})(window);
