/* 안드로이드 앱에서만 동작하는 휴대폰 설정 패널.
   브라우저(PC·Pages)에서는 window.NewsDeskNative 가 없어 아무 일도 하지 않는다. */
(function () {
  'use strict';
  const N = window.NewsDeskNative;
  if (!N) return;

  const $ = (s, r) => (r || document).querySelector(s);
  const all = (name) => Array.from(document.querySelectorAll('[data-nat="' + name + '"]'));
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let state = { server: '', google: { configured: false, connected: false, email: '' }, version: '1.2.0' };

  const PANEL = `
  <div class="panel" data-nat="panel">
    <h2 class="h2">휴대폰 설정</h2>
    <p class="hint" data-nat="mode"></p>

    <label class="field"><span>사내망 PC 서버 주소</span>
      <input data-nat="server" placeholder="예: http://192.168.0.12:8765" inputmode="url" autocapitalize="off">
    </label>
    <div class="row">
      <button type="button" class="btn tiny primary" data-nat="connect">서버 연결</button>
      <button type="button" class="btn tiny ghost" data-nat="offline">오프라인 화면으로</button>
    </div>
    <p class="hint tiny">인터넷 되는 PC에서 뉴스 데스크 서버를 켜고, 같은 사내망에 연결된 폰에서 그 주소를 넣으면 실데이터로 동작합니다.</p>

    <hr style="border:0;border-top:1px solid var(--line-2);margin:12px 0">

    <div data-nat="google-box">
      <p class="hint" data-nat="google"></p>
      <div class="row">
        <button type="button" class="btn tiny" data-nat="google-in">구글 연결</button>
        <button type="button" class="btn tiny ghost" data-nat="google-out">연결 해제</button>
      </div>
      <label class="field"><span>구글 클라이언트 ID (PC와 같은 값, 선택)</span>
        <input data-nat="client-id" placeholder="예: 1234-abc.apps.googleusercontent.com" autocapitalize="off">
      </label>
      <div class="row" style="margin-bottom:6px">
        <button type="button" class="btn tiny ghost" data-nat="client-save">ID 저장</button>
      </div>
      <p class="hint tiny">폰이 사내망에 없을 때도 작성 내용을 내 구글 드라이브(앱 전용 공간)에 백업합니다.</p>
      <div class="row">
        <button type="button" class="btn tiny" data-nat="backup">드라이브로 백업</button>
        <button type="button" class="btn tiny ghost" data-nat="restore">백업에서 복원</button>
      </div>
    </div>

    <hr style="border:0;border-top:1px solid var(--line-2);margin:12px 0">

    <div class="row">
      <strong data-nat="version">v-</strong>
      <button type="button" class="btn tiny" data-nat="update">업데이트 확인</button>
      <button type="button" class="btn tiny primary hidden" data-nat="install">설치</button>
    </div>
    <p class="hint tiny" data-nat="update-msg"></p>
  </div>`;

  function toast(msg) {
    const el = document.getElementById('toast');
    if (!el) return alert(msg);
    el.textContent = msg;
    el.classList.add('show');
    setTimeout(() => el.classList.remove('show'), 2600);
  }

  function render() {
    const serv = state.server || '';
    all('mode').forEach(el => {
      el.textContent = serv
        ? '지금은 사내망 PC 서버(' + serv + ')에 연결되어 있습니다.'
        : '지금은 내장(오프라인) 화면입니다. 기사는 이 폰에 저장되며, 서버에 연결하면 서버 데이터로 바뀝니다.';
    });
    all('server').forEach(inp => { if (document.activeElement !== inp) inp.value = serv; });
    const g = state.google || {};
    all('google').forEach(el => {
      el.textContent = g.connected
        ? ('구글 연결됨' + (g.email ? ' · ' + g.email : ''))
        : (g.configured ? '구글에 연결되어 있지 않습니다.' : '구글 클라이언트 ID가 빌드에 없습니다(관리자 빌드 필요).');
    });
    all('google-in').forEach(b => b.disabled = !!g.connected);
    all('google-out').forEach(b => b.disabled = !g.connected);
    all('backup').forEach(b => b.disabled = !g.connected);
    all('restore').forEach(b => b.disabled = !g.connected);
    all('version').forEach(el => el.textContent = 'v' + state.version);
    all('client-id').forEach(inp => {
      if (document.activeElement !== inp && !inp.value) {
        try { inp.value = N.getGoogleClientId ? N.getGoogleClientId() : ''; } catch (e) {}
      }
    });
  }

  function refresh() {
    try {
      state.server = N.getServerUrl() || '';
      state.google = JSON.parse(N.googleStatus() || '{}');
      state.version = N.appVersion();
    } catch (e) { /* 무시 */ }
    render();
  }

  function collectBackup() {
    const data = {};
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && (k.startsWith('nd.demo') || k.startsWith('nd.'))) {
        if (k === 'nd.token' || k === 'nd.user') continue;
        data[k] = localStorage.getItem(k);
      }
    }
    return JSON.stringify({ app: 'newsdesk', platform: 'android', version: state.version, savedAt: new Date().toISOString(), data });
  }

  function bind() {
    all('connect').forEach(btn => btn.addEventListener('click', () => {
      const panel = btn.closest('[data-nat="panel"]');
      const inp = panel ? panel.querySelector('[data-nat="server"]') : null;
      const v = ((inp && inp.value) || '').trim();
      if (!v) return toast('PC 서버 주소를 입력하세요.');
      N.setServerUrl(v);
    }));
    all('offline').forEach(btn => btn.addEventListener('click', () => N.clearServerUrl()));
    all('google-in').forEach(btn => btn.addEventListener('click', () => { N.googleSignIn(); toast('구글 창을 여는 중…'); }));
    all('google-out').forEach(btn => btn.addEventListener('click', () => N.googleSignOut()));
    all('client-save').forEach(btn => btn.addEventListener('click', () => {
      const panel = btn.closest('[data-nat="panel"]');
      const inp = panel ? panel.querySelector('[data-nat="client-id"]') : null;
      const v = ((inp && inp.value) || '').trim();
      if (!v) return toast('클라이언트 ID를 입력하세요.');
      if (N.setGoogleClientId) N.setGoogleClientId(v);
    }));
    all('backup').forEach(btn => btn.addEventListener('click', () => {
      toast('드라이브로 백업 중…');
      N.backupToDrive(collectBackup());
    }));
    all('restore').forEach(btn => btn.addEventListener('click', () => {
      if (!confirm('드라이브 백업으로 이 폰의 내용을 덮어쓸까요?')) return;
      N.restoreFromDrive();
    }));
    all('update').forEach(btn => btn.addEventListener('click', () => {
      all('update-msg').forEach(el => el.textContent = '확인 중…');
      N.checkUpdate();
    }));
    all('install').forEach(btn => btn.addEventListener('click', () => {
      const url = btn.dataset.url;
      if (url) {
        all('update-msg').forEach(el => el.textContent = '내려받는 중…');
        N.installUpdate(url);
      }
    }));
  }

  function inject() {
    ['#settings-admin', '#settings-reporter'].forEach(sel => {
      const host = $(sel);
      if (host && !host.querySelector('[data-nat="panel"]')) host.insertAdjacentHTML('afterbegin', PANEL);
    });
    bind();
    refresh();
  }

  window.NDNativeEvent = function (type, payload) {
    payload = payload || {};
    if (type === 'google') {
      toast(payload.message || (payload.ok ? '구글 연결됨' : '구글 연결 실패'));
      refresh();
    } else if (type === 'backup') {
      toast(payload.ok ? '드라이브에 백업했습니다.' : ('백업 실패: ' + (payload.message || '')));
    } else if (type === 'restore') {
      if (payload.ok && payload.data) {
        try {
          const pack = JSON.parse(payload.data);
          Object.keys(pack.data || {}).forEach(k => localStorage.setItem(k, pack.data[k]));
          toast('복원했습니다. 새로 불러옵니다.');
          setTimeout(() => location.reload(), 700);
        } catch (e) { toast('백업 파일을 읽을 수 없습니다.'); }
      } else {
        toast(payload.message || '복원할 백업이 없습니다.');
      }
    } else if (type === 'update') {
      if (!payload.ok) { all('update-msg').forEach(el => el.textContent = payload.message || '확인 실패'); return; }
      if (payload.updateAvailable) {
        all('update-msg').forEach(el => el.textContent = '새 버전 v' + payload.latest + ' 이 있습니다. (현재 v' + payload.current + ')');
        all('install').forEach(btn => { btn.classList.remove('hidden'); btn.dataset.url = payload.apkUrl; });
      } else {
        all('update-msg').forEach(el => el.textContent = '최신 버전입니다. (v' + payload.current + ')');
        all('install').forEach(btn => btn.classList.add('hidden'));
      }
    } else if (type === 'updateInstalled') {
      if (!payload.ok) toast(payload.message || '설치 실패');
    }
  };

  document.addEventListener('DOMContentLoaded', inject);
  if (document.readyState !== 'loading') inject();
})();
