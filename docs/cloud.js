/* 뉴스 데스크 — Supabase 클라우드 모드 (서버 없이 폰·웹에서 직접)
   ---------------------------------------------------------------
   GitHub Pages·안드로이드 내장 화면처럼 사내망 PC 서버가 없을 때,
   Supabase(PostgREST) 표에 브라우저가 직접 붙어 기사·공지·큐시트를 함께 쓴다.
   · 로그인: 이름 + PIN 4자리 (구글 로그인 없음)
   · PIN 은 PBKDF2-HMAC-SHA256(120,000회) 해시로만 저장한다(PC 서버와 같은 형식).
   · 외부 라이브러리 없음 — fetch 만 쓴다.
   · 주소·anon 키는 이 기기 브라우저 저장소에만 있고, 저장소(깃)에는 들어가지 않는다.
*/
(function (global) {
  'use strict';

  const CFG_KEY = 'nd.cloud';           // { url, key }
  const CACHE_KEY = 'nd.cloud.cache';   // 마지막으로 받은 데이터(오프라인 대비)
  const VERSION = '1.2.2';
  const PBKDF2_ITER = 120000;
  const DEFAULT_POLL_SEC = 12;

  class CloudError extends Error {
    constructor(message, status, code) { super(message); this.status = status; this.code = code; }
  }

  function nowISO() {
    const d = new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
    return d.toISOString().slice(0, 19) + '+09:00';
  }
  function ts(value) {
    if (!value) return 0;
    const t = Date.parse(String(value));
    return isNaN(t) ? 0 : t;
  }
  function normalizeUrl(url) {
    let u = String(url || '').trim();
    if (!u) return '';
    if (!/^https?:\/\//.test(u)) u = 'https://' + u;
    u = u.replace(/\/+$/, '');
    u = u.replace(/\/rest(\/v1)?$/, '');
    return u;
  }

  /* ───────────────────────── 설정(이 기기) ───────────────────────── */
  function readConfig() {
    try {
      const c = JSON.parse(localStorage.getItem(CFG_KEY) || 'null');
      if (c && c.url && c.key) return { url: normalizeUrl(c.url), key: c.key, poll: Number(c.poll) || DEFAULT_POLL_SEC };
    } catch (e) { /* 무시 */ }
    return fromInvite();
  }
  /** 초대 링크(#setup=...)로 들어온 경우 그 자리에서 저장한다. */
  function fromInvite() {
    const m = /[#&]setup=([^&]+)/.exec(location.hash || '');
    if (!m) return null;
    try {
      const raw = decodeURIComponent(m[1]);
      const bin = atob(raw.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(raw.length / 4) * 4, '='));
      const text = decodeURIComponent(escape(bin));
      const [url, key] = text.split('|');
      if (!url || !key) return null;
      const cfg = { url: normalizeUrl(url), key: key.trim(), poll: DEFAULT_POLL_SEC };
      saveConfig(cfg);
      try { history.replaceState(null, '', location.pathname + location.search); } catch (e) {}
      return cfg;
    } catch (e) { return null; }
  }
  function saveConfig(cfg) {
    localStorage.setItem(CFG_KEY, JSON.stringify({ url: normalizeUrl(cfg.url), key: String(cfg.key || '').trim(), poll: cfg.poll || DEFAULT_POLL_SEC }));
  }
  function clearConfig() { localStorage.removeItem(CFG_KEY); }
  function inviteLink() {
    const cfg = readConfig();
    if (!cfg) return '';
    const raw = btoa(unescape(encodeURIComponent(cfg.url + '|' + cfg.key)));
    return location.origin + location.pathname + '#setup=' + encodeURIComponent(raw);
  }

  /* ───────────────────────── SHA-256 / PBKDF2 ─────────────────────────
     crypto.subtle 은 https·localhost 에서만 쓸 수 있다. 안드로이드 내장 화면(file://)처럼
     쓸 수 없는 곳에서는 같은 결과를 내는 순수 JS 구현으로 계산한다. */
  const K256 = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ]);

  function rotr(x, n) { return ((x >>> n) | (x << (32 - n))) >>> 0; }

  function sha256(bytes) {
    const H = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    const len = bytes.length;
    const padded = new Uint8Array((((len + 8) >> 6) + 1) << 6);
    padded.set(bytes);
    padded[len] = 0x80;
    const dv = new DataView(padded.buffer);
    dv.setUint32(padded.length - 8, Math.floor(len / 0x20000000));
    dv.setUint32(padded.length - 4, (len << 3) >>> 0);
    const w = new Uint32Array(64);
    for (let i = 0; i < padded.length; i += 64) {
      for (let t = 0; t < 16; t++) w[t] = dv.getUint32(i + t * 4);
      for (let t = 16; t < 64; t++) {
        const s0 = (rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ (w[t - 15] >>> 3)) >>> 0;
        const s1 = (rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ (w[t - 2] >>> 10)) >>> 0;
        w[t] = (w[t - 16] + s0 + w[t - 7] + s1) >>> 0;
      }
      let a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (let t = 0; t < 64; t++) {
        const S1 = (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) >>> 0;
        const ch = ((e & f) ^ (~e & g)) >>> 0;
        const t1 = (h + S1 + ch + K256[t] + w[t]) >>> 0;
        const S0 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) >>> 0;
        const maj = ((a & b) ^ (a & c) ^ (b & c)) >>> 0;
        const t2 = (S0 + maj) >>> 0;
        h = g; g = f; f = e; e = (d + t1) >>> 0;
        d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      H[0] = (H[0] + a) >>> 0; H[1] = (H[1] + b) >>> 0; H[2] = (H[2] + c) >>> 0; H[3] = (H[3] + d) >>> 0;
      H[4] = (H[4] + e) >>> 0; H[5] = (H[5] + f) >>> 0; H[6] = (H[6] + g) >>> 0; H[7] = (H[7] + h) >>> 0;
    }
    const out = new Uint8Array(32);
    const odv = new DataView(out.buffer);
    for (let i = 0; i < 8; i++) odv.setUint32(i * 4, H[i]);
    return out;
  }

  function concat(a, b) {
    const out = new Uint8Array(a.length + b.length);
    out.set(a); out.set(b, a.length);
    return out;
  }

  function hmacSha256(keyBytes, msgBytes) {
    const key = keyBytes.length > 64 ? sha256(keyBytes) : keyBytes;
    const k = new Uint8Array(64); k.set(key);
    const ipad = new Uint8Array(64), opad = new Uint8Array(64);
    for (let i = 0; i < 64; i++) { ipad[i] = k[i] ^ 0x36; opad[i] = k[i] ^ 0x5c; }
    return sha256(concat(opad, sha256(concat(ipad, msgBytes))));
  }

  function pbkdf2Js(password, saltBytes, iterations) {
    const pw = new TextEncoder().encode(password);
    const block = new Uint8Array(saltBytes.length + 4);
    block.set(saltBytes);
    block[saltBytes.length + 3] = 1;
    let u = hmacSha256(pw, block);
    const out = u.slice(0);
    for (let i = 1; i < iterations; i++) {
      u = hmacSha256(pw, u);
      for (let j = 0; j < 32; j++) out[j] ^= u[j];
    }
    return out;
  }

  function hexToBytes(hex) {
    const clean = String(hex || '').replace(/[^0-9a-f]/gi, '');
    const out = new Uint8Array(clean.length >> 1);
    for (let i = 0; i < out.length; i++) out[i] = parseInt(clean.substr(i * 2, 2), 16);
    return out;
  }
  function bytesToHex(bytes) {
    let s = '';
    for (let i = 0; i < bytes.length; i++) s += bytes[i].toString(16).padStart(2, '0');
    return s;
  }
  function randomHex(n) {
    const bytes = new Uint8Array(n);
    if (global.crypto && crypto.getRandomValues) crypto.getRandomValues(bytes);
    else for (let i = 0; i < n; i++) bytes[i] = Math.floor(Math.random() * 256);
    return bytesToHex(bytes);
  }

  async function pbkdf2Hex(pin, saltHex, iterations) {
    const iter = Number(iterations) || PBKDF2_ITER;
    const subtle = global.crypto && crypto.subtle;
    if (subtle && subtle.importKey) {
      try {
        const key = await subtle.importKey('raw', new TextEncoder().encode(String(pin)), 'PBKDF2', false, ['deriveBits']);
        const bits = await subtle.deriveBits(
          { name: 'PBKDF2', salt: hexToBytes(saltHex), iterations: iter, hash: 'SHA-256' }, key, 256);
        return bytesToHex(new Uint8Array(bits));
      } catch (e) { /* 아래 순수 JS 로 */ }
    }
    return bytesToHex(pbkdf2Js(String(pin), hexToBytes(saltHex), iter));
  }

  /** 기자 PIN — PC 서버(desktop/auth.py)와 같은 PBKDF2 형식 */
  const WebPin = {
    async fields(pin) {
      const salt = randomHex(16);
      return { pin_hash: await pbkdf2Hex(pin, salt), pin_salt: salt, pin_iter: PBKDF2_ITER };
    },
    async verify(pin, user) {
      if (!user || !user.pin_salt || !user.pin_hash) return false;
      return (await pbkdf2Hex(pin, user.pin_salt, user.pin_iter || PBKDF2_ITER)) === user.pin_hash;
    },
  };

  /** 데스크 비밀번호 — PC 서버 설정(admin.hash/salt)과 같은 형식 */
  const WebAdmin = {
    async fields(password) {
      const salt = randomHex(16);
      return { hash: await pbkdf2Hex(password, salt), salt, iter: PBKDF2_ITER, updated_at: nowISO() };
    },
    async verify(password, admin) {
      if (!admin || !admin.salt || !admin.hash) return false;
      return (await pbkdf2Hex(password, admin.salt, admin.iter || PBKDF2_ITER)) === admin.hash;
    },
  };

  /* ───────────────────────── REST(PostgREST) ───────────────────────── */
  function makeRest(config) {
    const base = normalizeUrl(config.url);
    const key = String(config.key || '').trim();

    async function req(method, path, body, extraHeaders) {
      const headers = {
        apikey: key,
        Authorization: 'Bearer ' + key,
        'Content-Type': 'application/json',
        Accept: 'application/json',
        ...(extraHeaders || {}),
      };
      let res;
      try {
        res = await fetch(base + '/rest/v1/' + path, {
          method, headers, cache: 'no-store',
          body: body === undefined ? undefined : JSON.stringify(body),
        });
      } catch (e) {
        throw new CloudError('클라우드에 연결할 수 없습니다(인터넷 확인).', 0, 'network');
      }
      const text = await res.text();
      let data = null;
      try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
      if (!res.ok) {
        const msg = (data && (data.message || data.hint)) || ('클라우드 오류 ' + res.status);
        throw new CloudError(String(msg), res.status, data && data.code);
      }
      return data;
    }

    return {
      base, key,
      async selectAll(table, params) {
        const rows = [];
        let offset = 0;
        const page = 500;
        for (;;) {
          const q = new URLSearchParams({ select: '*', order: 'updated_at.asc', limit: String(page), offset: String(offset) });
          Object.keys(params || {}).forEach(k => q.set(k, params[k]));
          const chunk = await req('GET', table + '?' + q.toString());
          if (!Array.isArray(chunk)) break;
          rows.push(...chunk);
          if (chunk.length < page) break;
          offset += page;
        }
        return rows;
      },
      upsert(table, rows) {
        return req('POST', table + '?on_conflict=id', rows,
          { Prefer: 'resolution=merge-duplicates,return=minimal' });
      },
      update(table, id, fields) {
        return req('PATCH', table + '?id=eq.' + encodeURIComponent(id), fields, { Prefer: 'return=minimal' });
      },
      remove(table, id) {
        return req('DELETE', table + '?id=eq.' + encodeURIComponent(id), undefined, { Prefer: 'return=minimal' });
      },
      async ping() {
        const rows = await req('GET', 'nd_meta?select=key&limit=1');
        return { ok: true, rows: Array.isArray(rows) ? rows.length : 0 };
      },
    };
  }

  /* ───────────────────────── 클라우드 저장소 ───────────────────────── */
  function blankSeed() {
    return {
      version: 4,
      users: [], admin: null,
      programs: [
        { id: 'news1', name: '모닝와이드', order: 1, active: true },
        { id: 'news2', name: '뉴스투데이', order: 2, active: true },
        { id: 'news3', name: '뉴스라인', order: 3, active: true },
        { id: 'news4', name: '프라임뉴스', order: 4, active: true },
      ],
      articles: [], cuesheets: [], notices: [], plans: [], cg_requests: [], notifications: [], locks: {},
      branding: { logo_data: '', logo_name: '', updated_at: null, rev: 0 },
      settings: {
        channel_title: '뉴스 데스크', read_cps: 5, export_dir_set: false, auto_export: true,
        export_formats: ['json', 'csv', 'xml', 'txt'], admin_configured: false, demo_mode: false,
        drive: { connected: false, email: '', folder_name: 'NewsDesk_Shared', last_sync: null, auto_sync_min: 5 },
      },
      session: null,
    };
  }

  function articleRow(a) {
    return {
      id: a.id, title: a.title || '', category: a.type || '', status: a.status || 'draft',
      author: a.author || '', clip_id: a.clip_id || '', anchor_ment: a.anchor || '',
      body: a.body || '', duration_sec: Math.round(Number(a.duration_sec) || 0),
      breaking: !!a.breaking, updated_at: a.updated_at || nowISO(), deleted: false, data: a,
    };
  }
  function noticeRow(n) {
    return {
      id: n.id, title: n.title || '', body: n.body || '', author: n.author || '',
      pinned: !!n.pinned, updated_at: n.updated_at || nowISO(), deleted: false, data: n,
    };
  }
  function cueRow(c) {
    return {
      id: c.date + '_' + c.news_id, news_id: c.news_id || '', news_date: c.date,
      locked: !!c.locked, updated_at: c.updated_at || nowISO(), data: c,
    };
  }
  function planRow(p) {
    return {
      id: p.date, news_date: p.date, updated_at: p.updated_at || nowISO(), data: p,
    };
  }
  function cgRow(c) {
    return {
      id: c.id, title: c.title || '', status: c.status || '요청', article_id: c.article_id || '',
      updated_at: c.updated_at || nowISO(), data: c,
    };
  }

  function createCloudStore(rest, opts) {
    opts = opts || {};
    let db = null;
    const synced = {};                 // 'a:<id>' / 'n:<id>' / 'c:<id>' / 'm:<key>' → 마지막으로 맞춘 값
    const metaStamp = {};              // 공유 설정이 마지막으로 바뀐 시각
    const pulledAt = {};
    let pushTimer = null, pushing = false, pushQueued = false;
    let pollTimer = null, listeners = [];
    let last = { pulled: 0, pushed: 0, errors: [], at: '' };

    function readCache() {
      try {
        const d = JSON.parse(localStorage.getItem(CACHE_KEY) || 'null');
        if (d && d.version === 4) return d;
      } catch (e) { /* 무시 */ }
      return null;
    }
    function persist() {
      try { localStorage.setItem(CACHE_KEY, JSON.stringify(db)); } catch (e) { /* 용량 초과 무시 */ }
    }

    /* ── 받아오기 ── */
    function mergeArticles(rows) {
      let changed = 0;
      rows.forEach(row => {
        const key = 'a:' + row.id;
        const idx = db.articles.findIndex(a => a.id === row.id);
        if (row.deleted) {
          if (idx >= 0 && ts(db.articles[idx].updated_at) <= ts(row.updated_at)) {
            db.articles.splice(idx, 1); delete synced[key]; changed++;
          }
          return;
        }
        const doc = (row.data && row.data.id) ? row.data : null;
        if (!doc) return;
        if (idx < 0) {
          db.articles.push(doc); synced[key] = doc.updated_at || row.updated_at; changed++;
        } else {
          const l = ts(db.articles[idx].updated_at), r = ts(row.updated_at);
          if (l < r) { db.articles[idx] = doc; synced[key] = doc.updated_at || row.updated_at; changed++; }
          else if (l === r) synced[key] = doc.updated_at || row.updated_at;
        }
      });
      return changed;
    }

    function mergeNotices(rows) {
      let changed = 0;
      rows.forEach(row => {
        const key = 'n:' + row.id;
        const idx = db.notices.findIndex(n => n.id === row.id);
        if (row.deleted) {
          if (idx >= 0 && ts(db.notices[idx].updated_at) <= ts(row.updated_at)) {
            db.notices.splice(idx, 1); delete synced[key]; changed++;
          }
          return;
        }
        const doc = (row.data && row.data.id) ? row.data : null;
        if (!doc) return;
        if (idx < 0) { db.notices.push(doc); synced[key] = doc.updated_at || row.updated_at; changed++; }
        else {
          const l = ts(db.notices[idx].updated_at), r = ts(row.updated_at);
          if (l < r) { db.notices[idx] = doc; synced[key] = doc.updated_at || row.updated_at; changed++; }
          else if (l === r) synced[key] = doc.updated_at || row.updated_at;
        }
      });
      return changed;
    }

    function mergeCuesheets(rows) {
      let changed = 0;
      const seen = new Set();
      rows.forEach(row => {
        const key = 'c:' + row.id;
        seen.add(row.id);
        const doc = (row.data && row.data.date) ? row.data : null;
        if (!doc) return;
        const idx = db.cuesheets.findIndex(c => c.date === doc.date && c.news_id === doc.news_id);
        if (idx < 0) { db.cuesheets.push(doc); synced[key] = doc.updated_at || row.updated_at; changed++; }
        else {
          const l = ts(db.cuesheets[idx].updated_at), r = ts(row.updated_at);
          if (l < r) { db.cuesheets[idx] = doc; synced[key] = doc.updated_at || row.updated_at; changed++; }
          else if (l === r) synced[key] = doc.updated_at || row.updated_at;
        }
      });
      // 클라우드에서 지워진 큐시트(행이 사라짐)는 이 기기에서도 지운다
      const keep = [];
      db.cuesheets.forEach(c => {
        const id = c.date + '_' + c.news_id;
        if (seen.has(id) || !synced['c:' + id]) { keep.push(c); return; }
        delete synced['c:' + id]; changed++;
      });
      db.cuesheets = keep;
      return changed;
    }

    function mergePlans(rows) {
      let changed = 0;
      if (!Array.isArray(db.plans)) db.plans = [];
      rows.forEach(row => {
        const doc = (row.data && row.data.date) ? row.data : null;
        if (!doc) return;
        const key = 'p:' + doc.date;
        const idx = db.plans.findIndex(p => p.date === doc.date);
        if (idx < 0) { db.plans.push(doc); synced[key] = doc.updated_at || row.updated_at; changed++; }
        else {
          const l = ts(db.plans[idx].updated_at), r = ts(row.updated_at);
          if (l < r) { db.plans[idx] = doc; synced[key] = doc.updated_at || row.updated_at; changed++; }
          else if (l === r) synced[key] = doc.updated_at || row.updated_at;
        }
      });
      return changed;
    }

    function mergeCgRequests(rows) {
      let changed = 0;
      if (!Array.isArray(db.cg_requests)) db.cg_requests = [];
      rows.forEach(row => {
        const doc = (row.data && row.data.id) ? row.data : null;
        if (!doc) return;
        const key = 'g:' + doc.id;
        const idx = db.cg_requests.findIndex(c => c.id === doc.id);
        if (idx < 0) { db.cg_requests.push(doc); synced[key] = doc.updated_at || row.updated_at; changed++; }
        else {
          const l = ts(db.cg_requests[idx].updated_at), r = ts(row.updated_at);
          if (l < r) { db.cg_requests[idx] = doc; synced[key] = doc.updated_at || row.updated_at; changed++; }
          else if (l === r) synced[key] = doc.updated_at || row.updated_at;
        }
      });
      return changed;
    }

    function mergeMeta(rows) {
      let changed = 0;
      rows.forEach(row => {
        const key = row.key;
        const data = row.data || {};
        const remoteTs = row.updated_at || data.updated_at;
        if (key === 'users') {
          if (ts(remoteTs) >= ts(metaStamp.users) && Array.isArray(data.users)) {
            if (JSON.stringify(data.users) !== JSON.stringify(db.users)) { db.users = data.users; changed++; }
            metaStamp.users = remoteTs; synced['m:users'] = sigMeta('users', data.users);
          }
        } else if (key === 'programs') {
          if (Array.isArray(data.programs) && ts(remoteTs) >= ts(metaStamp.programs)
              && JSON.stringify(data.programs) !== JSON.stringify(db.programs)) {
            db.programs = data.programs; metaStamp.programs = remoteTs;
            synced['m:programs'] = sigMeta('programs', db.programs); changed++;
          }
        } else if (key === 'branding') {
          if (ts(remoteTs) >= ts(metaStamp.branding)) {
            const same = (db.branding || {}).logo_data === (data.logo_data || '')
              && (db.branding || {}).logo_name === (data.logo_name || '');
            if (!same) {
              db.branding = { logo_data: data.logo_data || '', logo_name: data.logo_name || '',
                              updated_at: remoteTs, rev: (db.branding || {}).rev || 1 };
              changed++;
            }
            metaStamp.branding = remoteTs;
            synced['m:branding'] = sigMeta('branding', { logo_data: data.logo_data || '', logo_name: data.logo_name || '' });
          }
        } else if (key === 'admin') {
          if (data.hash && data.salt && ts(remoteTs) >= ts(metaStamp.admin)) {
            const same = db.admin && db.admin.hash === data.hash && db.admin.salt === data.salt;
            if (!same) { db.admin = { hash: data.hash, salt: data.salt, iter: data.iter || PBKDF2_ITER, updated_at: remoteTs }; changed++; }
            metaStamp.admin = remoteTs;
            synced['m:admin'] = sigMeta('admin', { hash: data.hash, salt: data.salt });
          }
        } else if (key === 'locks') {
          if (ts(remoteTs) >= ts(metaStamp.locks)) {
            const locks = data.locks || {};
            if (JSON.stringify(locks) !== JSON.stringify(db.locks || {})) { db.locks = locks; changed++; }
            metaStamp.locks = remoteTs;
            synced['m:locks'] = sigMeta('locks', locks);
          }
        } else if (key === 'settings') {
          if (ts(remoteTs) >= ts(metaStamp.settings)) {
            const t = data.channel_title || db.settings.channel_title;
            const c = Number(data.read_cps) || db.settings.read_cps;
            if (t !== db.settings.channel_title || c !== db.settings.read_cps) changed++;
            db.settings.channel_title = t; db.settings.read_cps = c;
            metaStamp.settings = remoteTs;
            synced['m:settings'] = sigMeta('settings', { channel_title: t, read_cps: c });
          }
        }
      });
      return changed;
    }

    function deltaSince(table) {
      if (!pulledAt[table]) return {};
      const from = new Date(ts(pulledAt[table]) - 180000).toISOString();
      return { updated_at: 'gte.' + from };
    }

    async function pull(full) {
      if (!db) return 0;
      let changed = 0;
      try {
        const aRows = await rest.selectAll('nd_articles', full ? {} : deltaSince('articles'));
        pulledAt.articles = nowISO();
        changed += mergeArticles(aRows || []);
        const nRows = await rest.selectAll('nd_notices', full ? {} : deltaSince('notices'));
        pulledAt.notices = nowISO();
        changed += mergeNotices(nRows || []);
        const mRows = await rest.selectAll('nd_meta', full ? {} : deltaSince('meta'));
        pulledAt.meta = nowISO();
        changed += mergeMeta(mRows || []);
        const cRows = await rest.selectAll('nd_cuesheets', {});   // 큐시트는 지워진 것도 알아야 해서 전체
        changed += mergeCuesheets(cRows || []);
        try {
          const pRows = await rest.selectAll('nd_plans', full ? {} : deltaSince('plans'));
          pulledAt.plans = nowISO();
          changed += mergePlans(pRows || []);
        } catch (e) {
          // nd_plans 표가 아직 없어도(구 스키마) 다른 데이터 동기화는 계속된다
          console.warn('[cloud] nd_plans:', e.message);
        }
        try {
          const gRows = await rest.selectAll('nd_cg_requests', full ? {} : deltaSince('cg'));
          pulledAt.cg = nowISO();
          changed += mergeCgRequests(gRows || []);
        } catch (e) {
          // nd_cg_requests 표가 아직 없어도(구 스키마) 다른 데이터 동기화는 계속된다
          console.warn('[cloud] nd_cg_requests:', e.message);
        }
        last.errors = [];
      } catch (e) {
        last.errors = [e.message || String(e)];
        return 0;
      }
      last.at = nowISO();
      if (changed) {
        persist();
        listeners.forEach(fn => { try { fn(changed); } catch (err) { console.warn(err); } });
      }
      return changed;
    }

    /* ── 올리기 ── */
    function sigMeta(key, value) { return JSON.stringify([key, value]); }

    function metaBuild() {
      const out = {};
      out.users = { rev: 1, updated_at: metaStamp.users || nowISO(), users: db.users || [] };
      out.programs = { rev: 1, updated_at: metaStamp.programs || nowISO(), programs: db.programs || [] };
      const brand = db.branding || {};
      if (brand.logo_data || synced['m:branding']) {
        out.branding = { rev: brand.rev || 1, updated_at: brand.updated_at || metaStamp.branding || nowISO(),
                         logo_data: brand.logo_data || '', logo_name: brand.logo_name || '' };
      }
      if (db.admin && db.admin.hash) {
        out.admin = { hash: db.admin.hash, salt: db.admin.salt,
                      updated_at: db.admin.updated_at || metaStamp.admin || nowISO() };
      }
      out.settings = { channel_title: db.settings.channel_title || '', read_cps: db.settings.read_cps || 5.5,
                       updated_at: metaStamp.settings || nowISO() };
      if ((db.locks && Object.keys(db.locks).length) || synced['m:locks']) {
        out.locks = { rev: 1, updated_at: metaStamp.locks || nowISO(), locks: db.locks || {} };
      }
      return out;
    }

    async function push() {
      if (!db) return { pushed: 0, errors: [] };
      const errors = [];
      let pushed = 0;
      try {
        const aRows = [];
        db.articles.forEach(a => {
          const key = 'a:' + a.id;
          if (ts(a.updated_at || '') > ts(synced[key])) aRows.push(articleRow(a));
        });
        if (aRows.length) {
          await rest.upsert('nd_articles', aRows);
          aRows.forEach(r => { synced['a:' + r.id] = r.updated_at; });
          pushed += aRows.length;
        }
        const nRows = [];
        db.notices.forEach(n => {
          const key = 'n:' + n.id;
          if (ts(n.updated_at || '') > ts(synced[key])) nRows.push(noticeRow(n));
        });
        if (nRows.length) {
          await rest.upsert('nd_notices', nRows);
          nRows.forEach(r => { synced['n:' + r.id] = r.updated_at; });
          pushed += nRows.length;
        }
        const cRows = [];
        (db.cuesheets || []).forEach(c => {
          const key = 'c:' + c.date + '_' + c.news_id;
          if (ts(c.updated_at || '') > ts(synced[key])) cRows.push(cueRow(c));
        });
        if (cRows.length) {
          await rest.upsert('nd_cuesheets', cRows);
          cRows.forEach(r => { synced['c:' + r.id] = r.updated_at; });
          pushed += cRows.length;
        }
        const pRows = [];
        (db.plans || []).forEach(p => {
          const key = 'p:' + p.date;
          if (ts(p.updated_at || '') > ts(synced[key])) pRows.push(planRow(p));
        });
        if (pRows.length) {
          try {
            await rest.upsert('nd_plans', pRows);
            pRows.forEach(r => { synced['p:' + r.id] = r.updated_at; });
            pushed += pRows.length;
          } catch (e) {
            errors.push('기획 보드 올리기: ' + e.message);
          }
        }
        const gRows = [];
        (db.cg_requests || []).forEach(c => {
          const key = 'g:' + c.id;
          if (ts(c.updated_at || '') > ts(synced[key])) gRows.push(cgRow(c));
        });
        if (gRows.length) {
          try {
            await rest.upsert('nd_cg_requests', gRows);
            gRows.forEach(r => { synced['g:' + r.id] = r.updated_at; });
            pushed += gRows.length;
          } catch (e) {
            errors.push('CG 의뢰 올리기: ' + e.message);
          }
        }

        // 이 기기에서 지운 것
        const liveArticles = new Set(db.articles.map(a => a.id));
        for (const key of Object.keys(synced)) {
          if (key.startsWith('a:') && !liveArticles.has(key.slice(2))) {
            try { await rest.update('nd_articles', key.slice(2), { deleted: true, updated_at: nowISO() }); }
            catch (e) { errors.push(e.message); }
            delete synced[key];
          }
        }
        const liveNotices = new Set(db.notices.map(n => n.id));
        for (const key of Object.keys(synced)) {
          if (key.startsWith('n:') && !liveNotices.has(key.slice(2))) {
            try { await rest.update('nd_notices', key.slice(2), { deleted: true, updated_at: nowISO() }); }
            catch (e) { errors.push(e.message); }
            delete synced[key];
          }
        }
        const liveCues = new Set((db.cuesheets || []).map(c => c.date + '_' + c.news_id));
        for (const key of Object.keys(synced)) {
          if (key.startsWith('c:') && !liveCues.has(key.slice(2))) {
            try { await rest.remove('nd_cuesheets', key.slice(2)); }
            catch (e) { errors.push(e.message); }
            delete synced[key];
          }
        }

        // 공유 설정
        const metas = metaBuild();
        const rows = [];
        Object.keys(metas).forEach(name => {
          const payload = metas[name];
          const content = JSON.stringify(Object.assign({}, payload, { updated_at: undefined }));
          if (synced['m:' + name] === content) return;
          payload.updated_at = nowISO();
          metaStamp[name] = payload.updated_at;
          rows.push({ key: name, updated_at: payload.updated_at, data: payload });
          synced['m:' + name] = content;
        });
        if (rows.length) {
          await rest.upsert('nd_meta', rows);
          pushed += rows.length;
        }
      } catch (e) {
        errors.push(e.message || String(e));
      }
      last.pushed = pushed;
      last.errors = errors;
      last.at = nowISO();
      persist();
      return { pushed, errors };
    }

    function schedulePush() {
      if (pushTimer) clearTimeout(pushTimer);
      pushTimer = setTimeout(runPush, 600);
    }
    async function runPush() {
      if (pushing) { pushQueued = true; return; }
      pushing = true;
      try { await push(); } finally {
        pushing = false;
        if (pushQueued) { pushQueued = false; schedulePush(); }
      }
    }

    /* ── 수명 ── */
    async function init() {
      db = readCache() || blankSeed();
      await pull(true);
      if (!pullOk()) {
        // 첫 연결 실패 → 캐시로 계속 쓸 수 있게 둔다(오프라인 시작)
      }
      return db;
    }
    function pullOk() { return !(last.errors && last.errors.length); }

    function status() {
      return { last_sync: last.at, last_result: { pulled: last.pulled, pushed: last.pushed, errors: last.errors }, url: rest.base };
    }

    async function syncNow() {
      const pulled = await pull(false);
      await push();
      return { ok: !(last.errors || []).length, pulled, pushed: last.pushed, errors: last.errors || [] };
    }

    function startPolling(seconds) {
      stopPolling();
      const sec = Math.max(5, Number(seconds) || DEFAULT_POLL_SEC);
      pollTimer = setInterval(() => {
        if (document.hidden) return;
        if (pushing) return;
        pull(false);
      }, sec * 1000);
      document.addEventListener('visibilitychange', () => {
        if (!document.hidden) pull(false);
      });
    }
    function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

    return {
      init, load: () => db, save: (d) => { db = d; persist(); schedulePush(); },
      pull, push, syncNow, status, startPolling, stopPolling,
      onRemote(fn) { listeners.push(fn); },
      lastResult: () => ({ pulled: last.pulled, pushed: last.pushed, errors: last.errors, at: last.at }),
    };
  }

  /* ───────────────────────── 팩토리 ───────────────────────── */
  async function create(makeLocalApi) {
    const cfg = readConfig();
    if (!cfg || !cfg.url || !cfg.key) return null;
    const rest = makeRest(cfg);
    const store = createCloudStore(rest, {});
    await store.init();
    const api = makeLocalApi({
      storage: { load: store.load, save: store.save },
      pin: WebPin, admin: WebAdmin,
      mode: 'cloud', version: VERSION,
      seed: blankSeed,
      statusExtra: () => ({
        sync_mode: 'supabase',
        sync: { last_sync: store.lastResult().at },
        supabase: Object.assign({ configured: true, url: rest.base }, store.status()),
      }),
    });
    api.cloudInfo = () => ({
      configured: true, mode: 'cloud', url: rest.base, anon_key: rest.key,
      auto_sync_sec: cfg.poll, sync: store.status(),
      invite: inviteLink(),
    });
    api.cloudSyncNow = () => store.syncNow();
    api.cloudSave = async (patch) => {
      saveConfig({ url: patch.url, key: patch.anon_key, poll: patch.auto_sync_sec });
      return { ok: true, reload: true };
    };
    api.cloudDisconnect = async () => { clearConfig(); return { ok: true, reload: true }; };
    api.onCloudChange = (fn) => store.onRemote(fn);
    store.startPolling(cfg.poll);
    return api;
  }

  global.NDCloudFactory = {
    create, readConfig, saveConfig, clearConfig, inviteLink, normalizeUrl,
    pbkdf2Hex, sha256, pbkdf2Js, WebPin, WebAdmin, ACHIEVED_VERSION: VERSION,
  };
})(window);
