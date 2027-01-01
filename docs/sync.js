/* 뉴스 데스크 — API 클라이언트
   ---------------------------------------------------------------
   1) 사내망 서버 모드: 같은 서버의 /api/* 를 호출한다(기본).
   2) 정적 데모 모드: 서버가 없으면(GitHub Pages 등) 브라우저 저장소로
      같은 기능을 흉내 낸다. 화면·권한 흐름을 그대로 시험할 수 있다.
   외부 라이브러리 없음. */
(function (global) {
  'use strict';

  const TOKEN_KEY = 'nd.token';
  const USER_KEY = 'nd.user';
  const DEMO_KEY = 'nd.demo.v4';

  let mode = 'server';
  let token = localStorage.getItem(TOKEN_KEY) || '';
  let me = null;
  try { me = JSON.parse(localStorage.getItem(USER_KEY) || 'null'); } catch (e) { me = null; }

  class ApiError extends Error {
    constructor(message, status, code) { super(message); this.status = status; this.code = code; }
  }

  /* ─────────────────────────── 서버 모드 ─────────────────────────── */
  const ServerApi = {
    mode: 'server',
    get token() { return token; },
    get me() { return me; },

    async _fetch(path, opts = {}) {
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers.Authorization = 'Bearer ' + token;
      let res;
      try {
        res = await fetch(path, { ...opts, headers: { ...headers, ...(opts.headers || {}) } });
      } catch (e) {
        throw new ApiError('서버에 연결할 수 없습니다. 사내망/서버 실행 상태를 확인하세요.', 0, 'network');
      }
      const ct = res.headers.get('content-type') || '';
      const data = ct.indexOf('json') >= 0 ? await res.json() : await res.text();
      if (!res.ok) {
        const msg = (data && data.message) || (data && data.error) || ('오류 ' + res.status);
        if (res.status === 401 && !/login/.test(path)) clearSession();
        throw new ApiError(msg, res.status, data && data.error);
      }
      return data;
    },
    _json(path, method, body) {
      return this._fetch(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
    },

    async status() { return this._json('/api/status', 'GET'); },
    async startupState() { return this._json('/api/startup', 'GET'); },
    async setStartup(enabled) { return this._json('/api/startup', 'POST', { enabled }); },
    async shutdownServer() { return this._json('/api/shutdown', 'POST', {}); },
    async openAppWindow() { return this._json('/api/open-window', 'POST', {}); },
    async publicUsers() { return this._json('/api/users/public', 'GET'); },
    async login(body) {
      const r = await this._json('/api/auth/login', 'POST', body);
      setSession(r.token, r.user); return r;
    },
    async register(body) {
      const r = await this._json('/api/auth/register', 'POST', body);
      setSession(r.token, r.user); return r;
    },
    async logout() { try { await this._json('/api/auth/logout', 'POST', {}); } catch (e) {} clearSession(); },
    async setup(password) { return this._json('/api/setup', 'POST', { password }); },
    async changeAdminPassword(current, next) { return this._json('/api/admin/password', 'POST', { current, new: next }); },
    async changeMyPin(current, next) { return this._json('/api/me/pin', 'POST', { current, new: next }); },

    async listArticles(params) {
      const q = new URLSearchParams();
      Object.keys(params || {}).forEach(k => { if (params[k]) q.set(k, params[k]); });
      return (await this._json('/api/articles?' + q.toString(), 'GET')).articles;
    },
    /* v2.2 — AI 문단·의미 검색(Ollama 우선 + FTS5 자동 폴백) · AI 상태 */
    async smartSearch(params) {
      const q = new URLSearchParams();
      Object.keys(params || {}).forEach(k => {
        if (params[k] !== undefined && params[k] !== null && params[k] !== '') q.set(k, params[k]);
      });
      return this._json('/api/articles/search/smart?' + q.toString(), 'GET');
    },
    async aiStatus() { return this._json('/api/ai/status', 'GET'); },
    /* v2.2.5 — 오프라인 한국어 맞춤법 검사(서버에 vendored 된 matchum · 외부 서버 전송 0회) */
    async spellcheck(text, applyWarnings) {
      return this._json('/api/spellcheck', 'POST', { text: text == null ? '' : text, apply_warnings: !!applyWarnings });
    },
    async getArticle(id) { return (await this._json('/api/articles/' + id, 'GET')).article; },
    async createArticle(data) { return (await this._json('/api/articles', 'POST', data)).article; },
    async updateArticle(id, data, baseRev) {
      const body = { ...data }; if (baseRev != null) body.base_rev = baseRev;
      return (await this._json('/api/articles/' + id, 'PUT', body)).article;
    },
    async deleteArticle(id) { return this._json('/api/articles/' + id, 'DELETE'); },
    async submitArticle(id) { return (await this._json('/api/articles/' + id + '/submit', 'POST', {})).article; },
    async reviewArticle(id, decision, note) {
      return (await this._json('/api/articles/' + id + '/review', 'POST', { decision, note })).article;
    },
    async lockArticle(id) { return (await this._json('/api/articles/' + id + '/lock', 'POST', {})).lock; },
    async unlockArticle(id) { return this._json('/api/articles/' + id + '/unlock', 'POST', {}); },
    /* v2.0 — 아카이브·복사·원고 수정 이력 */
    async archiveSearch(params) {
      const q = new URLSearchParams();
      Object.keys(params || {}).forEach(k => { if (params[k]) q.set(k, params[k]); });
      return (await this._json('/api/archive?' + q.toString(), 'GET')).articles;
    },
    async copyArticle(id) { return (await this._json('/api/articles/' + id + '/copy', 'POST', {})).article; },
    async listRevisions(id) { return (await this._json('/api/articles/' + id + '/revisions', 'GET')).revisions; },
    async getRevision(id, rid) { return (await this._json('/api/articles/' + id + '/revisions/' + rid, 'GET')).revision; },
    async restoreRevision(id, rid) { return (await this._json('/api/articles/' + id + '/revisions/' + rid + '/restore', 'POST', {})).article; },

    /* v2.1 — 기사 사진 첨부 · CG실 작업 의뢰 · 인앱 알림(알림함) */
    async uploadAttachment(data) { return (await this._json('/api/attachments', 'POST', data)).attachment; },
    async deleteAttachment(id) { return this._json('/api/attachments/' + id, 'DELETE'); },
    async listCgRequests(params) {
      const q = new URLSearchParams();
      Object.keys(params || {}).forEach(k => { if (params[k]) q.set(k, params[k]); });
      const qs = q.toString();
      return this._json('/api/cg-requests' + (qs ? '?' + qs : ''), 'GET');
    },
    async createCgRequest(data) { return (await this._json('/api/cg-requests', 'POST', data)).request; },
    async getCgRequest(id) { return (await this._json('/api/cg-requests/' + id, 'GET')).request; },
    async updateCgRequest(id, patch) { return (await this._json('/api/cg-requests/' + id, 'PATCH', patch)).request; },
    async setCgStatus(id, status) { return (await this._json('/api/cg-requests/' + id + '/status', 'POST', { status })).request; },
    async deleteCgRequest(id) { return this._json('/api/cg-requests/' + id, 'DELETE'); },
    async listNotifications() { return this._json('/api/notifications', 'GET'); },
    async readNotification(id) { return this._json('/api/notifications/' + id + '/read', 'POST', {}); },
    async readAllNotifications() { return this._json('/api/notifications/read-all', 'POST', {}); },

    /* v2.0 — 표준 아이콘·역할·템플릿·수신함 */
    async icons() { return this._json('/api/icons', 'GET'); },
    async saveIcon(data) { return (await this._json('/api/icons', 'POST', data)).icon; },
    async deleteIcon(key) { return this._json('/api/icons/' + key, 'DELETE'); },
    async listRoles() { return this._json('/api/roles', 'GET'); },
    async listTemplates() { return (await this._json('/api/templates', 'GET')).templates; },
    async saveTemplate(data) { return (await this._json('/api/templates' + (data.id ? '/' + data.id : ''), data.id ? 'PUT' : 'POST', data)).template; },
    async deleteTemplate(id) { return this._json('/api/templates/' + id, 'DELETE'); },
    async inboxList() { return this._json('/api/inbox', 'GET'); },
    async addInbox(data) { return (await this._json('/api/inbox', 'POST', data)).item; },
    async updateInbox(id, patch) { return (await this._json('/api/inbox/' + id, 'PATCH', patch)).item; },
    async deleteInbox(id) { return this._json('/api/inbox/' + id, 'DELETE'); },
    async inboxToArticle(id) { return this._json('/api/inbox/' + id + '/article', 'POST', {}); },
    async fetchInbox() { return this._json('/api/inbox/fetch', 'POST', {}); },
    async cacheSync() { return this._json('/api/cache/sync', 'POST', {}); },
    async ubcStatus() { return this._json('/api/ubc/status', 'GET'); },
    async ubcSave(date, news) { return this._json('/api/ubc/save', 'POST', { date, news }); },
    async ubcFinalize(date, news, on) { return this._json('/api/ubc/finalize', 'POST', { date, news, on }); },
    async ubcExport(date, news, format) { return this._json('/api/ubc/export', 'POST', { date, news, format }); },
    async hookPushLivecg(date, news) { return this._json('/api/hooks/livecg/push', 'POST', { date, news }); },

    /* 뉴스 프로그램 */
    async listPrograms() { return (await this._json('/api/programs', 'GET')).programs; },
    async createProgram(name, id) { return (await this._json('/api/programs', 'POST', { name, id })).program; },
    async updateProgram(id, patch) { return (await this._json('/api/programs/' + id, 'PATCH', patch)).program; },
    async deleteProgram(id) { return this._json('/api/programs/' + id, 'DELETE'); },

    /* 뉴스별 큐시트 */
    async listCuesheets(date) {
      return (await this._json('/api/cuesheets' + (date ? '?date=' + encodeURIComponent(date) : ''), 'GET')).cuesheets;
    },
    async getCuesheet(date, news) {
      try { return (await this._json(`/api/cuesheets/${date}/${news}?probe=1`, 'GET')).cuesheet; }
      catch (e) { if (e.status === 404) return null; throw e; }
    },
    async saveCuesheet(date, news, patch) { return (await this._json(`/api/cuesheets/${date}/${news}`, 'PUT', patch)).cuesheet; },
    async deleteCuesheet(date, news) { return this._json(`/api/cuesheets/${date}/${news}`, 'DELETE'); },
    async addCueItem(date, news, articleId, position) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items`, 'POST', { article_id: articleId, position })).cuesheet;
    },
    /* v2.2 — 선택한 여러 기사를 한 번에 순서대로 편성(선택 N건 큐시트에 넣기) */
    async addCueItems(date, news, articleIds, position) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/batch`, 'POST',
        { article_ids: articleIds || [], position })).cuesheet;
    },
    async removeCueItem(date, news, itemId) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}`, 'DELETE')).cuesheet;
    },
    async moveCueItem(date, news, itemId, direction) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/move`, 'POST', { direction })).cuesheet;
    },
    async setCueItemStatus(date, news, itemId, status) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/status`, 'POST', { status })).cuesheet;
    },
    async toggleCueBreaking(date, news, itemId) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/breaking`, 'POST', {})).cuesheet;
    },
    /* v2.2 — 속보 삽입 · 온에어 긴급 교체 · 속보 해제 */
    async breakingCue(date, news, payload) {
      return (await this._json(`/api/cuesheets/${date}/${news}/breaking`, 'POST', payload || {})).cuesheet;
    },
    async setCueRead(date, news, itemId, read) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/read`, 'POST', { read })).cuesheet;
    },
    async setCueMarks(date, news, itemId, patch) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/marks`, 'POST', patch)).cuesheet;
    },
    async setCueIcons(date, news, itemId, icons) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/icons`, 'POST', { icons })).cuesheet;
    },
    async setCueFlags(date, news, itemId, patch) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/flags`, 'POST', patch)).cuesheet;
    },
    async applyCueSkeleton(date, news) {
      return (await this._json(`/api/cuesheets/${date}/${news}/skeleton`, 'POST', {})).cuesheet;
    },
    async setCueArticle(date, news, itemId, articleId) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/article`, 'POST', { article_id: articleId })).cuesheet;
    },
    async setCueFormat(date, news, itemId, fmt) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/format`, 'POST', { fmt })).cuesheet;
    },
    async setCueMic(date, news, itemId, mic) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/mic`, 'POST', { mic })).cuesheet;
    },
    /* v2.1.8 — E-VCR 클립 사전 지정 · 클립 목록 프록시 */
    async setCueEvcrClip(date, news, itemId, clip) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/evcr-clip`, 'POST', { clip })).cuesheet;
    },
    /* v2.2.4 — 큐시트 전체·개별 항목 유튜브 다시보기 링크 · 채널 RSS 추천 */
    async setCueYoutube(date, news, url) {
      return (await this._json(`/api/cuesheets/${date}/${news}/youtube`, 'PUT', { url })).cuesheet;
    },
    async setCueItemYoutube(date, news, itemId, url) {
      return (await this._json(`/api/cuesheets/${date}/${news}/items/${itemId}/youtube`, 'POST', { url })).cuesheet;
    },
    async youtubeFeed(refresh, channelId) {
      const q = new URLSearchParams();
      if (refresh) q.set('refresh', '1');
      if (channelId) q.set('channel_id', channelId);
      const qs = q.toString();
      return this._json('/api/youtube/feed' + (qs ? '?' + qs : ''), 'GET');
    },
    async youtubeSuggest(date, news) {
      return this._json(`/api/cuesheets/${date}/${news}/youtube-suggest`, 'GET');
    },
    async evcrClips(refresh) { return this._json('/api/evcr/clips' + (refresh ? '?refresh=1' : ''), 'GET'); },
    async seedDemoArticles() { return this._json('/api/demo/articles/seed', 'POST', {}); },
    async clearDemoArticles() { return this._json('/api/demo/articles/clear', 'POST', {}); },
    async seedDemoSamples() { return this._json('/api/demo/samples/seed', 'POST', {}); },
    async clearDemoSamples() { return this._json('/api/demo/samples/clear', 'POST', {}); },
    async snapshotCue(date, news) { return this._json(`/api/cuesheets/${date}/${news}/snapshot`, 'POST', {}); },
    async listSnapshots() { return (await this._json('/api/snapshots', 'GET')).snapshots; },
    async viewerState(date, news) { return this._json(`/api/viewer?date=${encodeURIComponent(date || '')}&news=${encodeURIComponent(news || '')}`, 'GET'); },
    async viewerCheck(body) { return this._json('/api/viewer/check', 'POST', body); },
    async cuePresets() { return this._json('/api/cue-presets', 'GET'); },
    // v2.2.1 — 제작진 사전 명단 · 큐시트 전송 · 큐시트 복제
    async crewPresets() { return (await this._json('/api/crew-presets', 'GET')).presets || []; },
    async saveCrewPresets(presets) { return (await this._json('/api/crew-presets', 'PUT', { presets: presets || [] })).presets || []; },
    async sendCue(date, news) { return this._json(`/api/cuesheets/${date}/${news}/send`, 'POST', {}); },
    async cloneCue(date, news, data) { return this._json(`/api/cuesheets/${date}/${news}/clone`, 'POST', data || {}); },
    async confirmCue(date, news) { return (await this._json(`/api/cuesheets/${date}/${news}/confirm`, 'POST', {})).cuesheet; },
    async unlockCue(date, news) { return (await this._json(`/api/cuesheets/${date}/${news}/unlock`, 'POST', {})).cuesheet; },
    async completeCue(date, news) { return (await this._json(`/api/cuesheets/${date}/${news}/complete`, 'POST', {})).cuesheet; },
    async cancelCompleteCue(date, news) { return (await this._json(`/api/cuesheets/${date}/${news}/complete-cancel`, 'POST', {})).cuesheet; },
    async cueScript(date, news) { return (await this._json(`/api/cuesheets/${date}/${news}/script`, 'GET')).script; },
    async exportToFolder(date, news, formats) { return this._json(`/api/cuesheets/${date}/${news}/export`, 'POST', { formats }); },

    /* 기획 보드·취재 배차 */
    async getPlan(date) { return (await this._json('/api/planning/' + date, 'GET')).plan; },
    async addPlanIssue(date, data) { return (await this._json('/api/planning/' + date + '/issues', 'POST', data)).plan; },
    async updatePlanIssue(date, id, patch) { return (await this._json('/api/planning/' + date + '/issues/' + id, 'PATCH', patch)).plan; },
    async deletePlanIssue(date, id) { return (await this._json('/api/planning/' + date + '/issues/' + id, 'DELETE')).plan; },
    async planIssueToArticle(date, id) { return this._json('/api/planning/' + date + '/issues/' + id + '/article', 'POST', {}); },
    async addDispatch(date, data) { return (await this._json('/api/planning/' + date + '/dispatch', 'POST', data)).plan; },
    async updateDispatch(date, id, patch) { return (await this._json('/api/planning/' + date + '/dispatch/' + id, 'PATCH', patch)).plan; },
    async deleteDispatch(date, id) { return (await this._json('/api/planning/' + date + '/dispatch/' + id, 'DELETE')).plan; },
    async exportDownload(date, news, fmt) {
      const res = await fetch(`/api/cuesheets/${date}/${news}/export?format=${fmt}`,
        { headers: token ? { Authorization: 'Bearer ' + token } : {} });
      if (!res.ok) {
        let msg = '내보내기에 실패했습니다.';
        try { msg = (await res.json()).message || msg; } catch (e) {}
        throw new ApiError(msg, res.status);
      }
      const blob = await res.blob();
      // 서버가 알려 준 파일명(맥스나인은 CMS 규칙 이름)을 그대로 쓴다
      let name = `cuesheet_${date}_${news}.${fmt === 'maxnine' ? 'xml' : fmt}`;
      const cd = res.headers.get('Content-Disposition') || '';
      const star = /filename\*=UTF-8''([^;]+)/i.exec(cd);
      const plainName = /filename="([^"]+)"/i.exec(cd);
      if (star) { try { name = decodeURIComponent(star[1]); } catch (e) {} }
      else if (plainName && plainName[1]) name = plainName[1];
      downloadBlob(blob, name, mimeFor(fmt));
    },

    async listNotices() { return (await this._json('/api/notices', 'GET')).notices; },
    async createNotice(data) { return (await this._json('/api/notices', 'POST', data)).notice; },
    async updateNotice(id, data) { return (await this._json('/api/notices/' + id, 'PUT', data)).notice; },
    async deleteNotice(id) { return this._json('/api/notices/' + id, 'DELETE'); },

    async getSettings() { return this._json('/api/settings', 'GET'); },
    async saveSettings(patch) { return (await this._json('/api/settings', 'PUT', patch)).settings; },
    async testDir(dir) { return this._json('/api/settings/test-dir', 'POST', { dir }); },
    async listUsers() { return (await this._json('/api/users', 'GET')).users; },
    async createUser(data) { return (await this._json('/api/users', 'POST', data)).user; },
    async updateUser(id, patch) { return (await this._json('/api/users/' + id, 'PATCH', patch)).user; },
    async deleteUser(id) { return this._json('/api/users/' + id, 'DELETE'); },

    async getBranding() { return this._json('/api/branding', 'GET'); },
    async setBranding(logoData, logoName) { return this._json('/api/branding', 'PUT', { logo_data: logoData, logo_name: logoName }); },
    async clearBranding() { return this._json('/api/branding', 'DELETE'); },

    async cloudInfo() { return this._json('/api/supabase', 'GET'); },
    async cloudConfigure(body) { return this._json('/api/supabase/config', 'POST', body); },
    async cloudSyncNow() { return this._json('/api/supabase/sync', 'POST', {}); },
    async cloudDisconnect() { return this._json('/api/supabase', 'DELETE'); },

    async driveStatus() { return this._json('/api/drive', 'GET'); },
    async driveConnect() { return this._json('/api/drive/connect', 'POST', {}); },
    async driveSync() { return this._json('/api/drive/sync', 'POST', {}); },
    async driveDisconnect() { return this._json('/api/drive/disconnect', 'POST', {}); },

    async checkUpdate(force) { return this._json('/api/update/check' + (force ? '?force=1' : ''), 'GET'); },
    async applyUpdate() { return this._json('/api/update/apply', 'POST', {}); },
  };

  /* ─────────────────── 로컬 엔진 (정적 데모 · Supabase 클라우드 공용) ───────────────────
     저장소(storage)와 PIN 방식만 바꾸면 같은 화면·같은 권한 규칙을 그대로 쓴다.
       · 정적 데모(Demo)  : 브라우저 저장소 + 평문 PIN(이 기기 안에서만)
       · 클라우드(Cloud)  : Supabase 표 + 해시 PIN (docs/cloud.js) */
  const PlainPin = {
    fields(pin) { return { pin }; },
    async verify(pin, user) { return !!user && user.pin === pin; },
  };
  const PlainAdmin = {
    fields(pw) { return { password: pw }; },
    async verify(pw, admin) { return !!admin && admin.password === pw; },
  };
  const defaultStorage = {
    load() { try { return JSON.parse(localStorage.getItem(DEMO_KEY) || 'null'); } catch (e) { return null; } },
    save(d) { localStorage.setItem(DEMO_KEY, JSON.stringify(d)); },
  };

  /* v2.1.8 — E-VCR 클립 지정 값 정리({id, name, path, duration_s, status:'assigned'}). 비면 null(빈 슬롯) */
  function cleanCueClip(raw) {
    if (raw === null || raw === undefined || raw === '' || raw === false) return null;
    if (typeof raw === 'string') raw = { name: raw };
    if (typeof raw !== 'object' || Array.isArray(raw)) return null;
    const cid = String(raw.id || raw.clip_id || '').trim().slice(0, 80);
    const name = String(raw.name || raw.title || raw.filename || cid || '').trim().slice(0, 200);
    if (!name && !cid) return null;
    const path = String(raw.path || raw.file || '').trim().slice(0, 400);
    const dur = Math.max(0, Math.min(86400, Math.round(Number(raw.duration_s || raw.duration_sec || 0) || 0)));
    const out = { id: cid, name: name || cid, path, duration_s: dur, status: 'assigned' };
    if (raw.manual || (!cid && !path)) out.manual = true;
    return out;
  }

  function makeLocalApi(opts) {
    opts = opts || {};
    const storage = opts.storage || defaultStorage;
    const PIN = opts.pin || PlainPin;
    const ADMIN = opts.admin || PlainAdmin;
    const nowISO = () => {
      const d = new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
      return d.toISOString().slice(0, 19) + '+09:00';
    };
    const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const uid = (p) => p + Math.random().toString(36).slice(2, 8);
    const BADGE = { '리포트': 'R', '단신': 'S', '대담': 'T', '스팟': 'SB', '인터뷰': 'I', '영상': 'V', '기타': '–' };
    const ITEM_STATUS = ['대기', '준비', 'ON AIR', '완료', 'SKIP'];
    const CUSTOM_TYPES = ['전타이틀', '후타이틀', '광고', 'CM', '오늘의 영상', '주요 단신', '단신', '타이틀', '기타'];
    const READ_LABELS = { '': '없음', male: '남자 앵커', female: '여자 앵커', both: '남+여 투샷', vcr: 'VCR 完(완제품)',
      male_vcr: '남자 앵커 + VCR', female_vcr: '여자 앵커 + VCR', both_vcr: '남+여 투샷 + VCR' };
    const READ_SHORT = { '': '', male: '남', female: '여', both: '투샷', vcr: 'VCR 完',
      male_vcr: '남+VCR', female_vcr: '여+VCR', both_vcr: '투샷+VCR' };
    const READ_ANCHOR = { male: 'male', female: 'female', both: 'both',
      male_vcr: 'male', female_vcr: 'female', both_vcr: 'both' };
    const AUDIO_LABELS = { '': '없음', a: 'A (멘트)', a_s: 'A S (멘트·단신)', a_r: 'A R (멘트·리포트)',
      a_t: 'A T (멘트·대담)', a_i: 'A I (멘트·인터뷰)', a_sb: 'A SB (멘트·스팟)', a_v: 'A V (멘트·영상)',
      a_vcr: 'A/VCR (멘트+영상)', a_vcr_r: 'A/VCR R (멘트+영상·리포트)', vcr: 'VCR 完 (완제품)' };
    const AUDIO_TEXT = { '': '', a: 'A', a_s: 'A S', a_r: 'A R', a_t: 'A T', a_i: 'A I', a_sb: 'A SB',
      a_v: 'A V', a_vcr: 'A/VCR', a_vcr_r: 'A/VCR R', vcr: 'VCR 完' };
    const AUDIO_BY_TYPE = { '리포트': 'a_vcr_r', '단신': 'a_s', '대담': 'a_t', '인터뷰': 'a_i',
      '스팟': 'a_sb', '영상': 'a_vcr', '기타': 'a' };
    const VCR_ITEM_TYPES = ['전타이틀', '후타이틀', '타이틀', '광고', 'CM', '오늘의 영상',
      '로고', '오프닝 타이틀', '엔딩 타이틀', '예고'];
    function defaultMarks(type, custom, read, audio) {
      const baseRead = custom ? (VCR_ITEM_TYPES.includes(type) ? 'vcr' : '') : '';
      const baseAudio = custom ? (VCR_ITEM_TYPES.includes(type) ? 'vcr' : '') : (AUDIO_BY_TYPE[type] || 'a');
      return { read: read === undefined ? baseRead : read,
               audio: audio === undefined ? baseAudio : audio,
               prompter: !custom };
    }
    const PRESETS = [
      { type: '전타이틀', label: '전타이틀', duration_sec: 5 },
      { type: '후타이틀', label: '후타이틀', duration_sec: 5 },
      { type: '광고', label: '광고(CM)', duration_sec: 15 },
      { type: '오늘의 영상', label: '오늘의 영상', duration_sec: 30 },
      { type: '주요 단신', label: '주요 단신', duration_sec: 30 },
    ];
    const LOCK_TTL_MS = 180000;
    const STATUS_LABEL = { draft: '작성중', submitted: '데스킹 요청', approved: '승인 완료', rejected: '반려' };
    const PROGRAMS = [
      { id: 'news1', name: '모닝와이드', order: 1, active: true },
      { id: 'news2', name: '뉴스투데이', order: 2, active: true },
      { id: 'news3', name: '뉴스라인', order: 3, active: true },
      { id: 'news4', name: '프라임뉴스', order: 4, active: true },
    ];

    function load() { return storage.load(); }
    function seed() { if (opts.seed) return opts.seed(); return demoSeed(); }
    function demoSeed() {
      // v2.1.3 — 정적 데모도 서버처럼 빈 기사에서 시작해 첫 로드 때 예시 기사 50건을 자동으로 채운다.
      return {
        version: 4,
        users: [
          { id: 'u_demo1', name: '김기자', role: 'reporter', active: true, pin: '1234' },
          { id: 'u_demo2', name: '박기자', role: 'reporter', active: true, pin: '1234' },
        ],
        admin: { password: '0000' },
        programs: PROGRAMS.slice(),
        articles: [],
        cuesheets: [],
        meta: { sample_seeded_once: false },
        notices: [{
          id: 'n_demo1', title: '오늘 데스크 브리핑 10:30', body: '오늘 데스크 브리핑은 10시 30분에 진행합니다.\n속보 대비 클립 ID를 미리 확인해 주세요.',
          pinned: true, author: '데스크', author_id: 'admin', created_at: nowISO(), updated_at: nowISO(), rev: 1,
        }],
        branding: { logo_data: '', logo_name: '', updated_at: null, rev: 0 },
        settings: { channel_title: '뉴스 데스크', read_cps: 5.5, export_dir_set: false, auto_export: true,
                    export_formats: ['json', 'csv', 'xml', 'txt'], admin_configured: true, demo_mode: true,
                    evcr: { server_url: '', timeout_sec: 3, cache_sec: 30 },
                    drive: { connected: false, email: '', folder_name: 'NewsDesk_Shared', last_sync: null, auto_sync_min: 5 } },
        session: null,
      };
    }
    function db() {
      let d = load();
      if (!d || d.version !== 4) { d = seed(); save(d); }
      // v2.1.3 — 기사 0건 && 아직 한 번도 판단하지 않은 DB(첫 실행)이면 예시 50건을 자동 1회 채운다.
      if (autoSeedSamplesOnce(d)) save(d);
      return d;
    }
    function save(d) {
      storage.save(d);
      if (opts.onSave) { try { opts.onSave(d); } catch (e) { console.warn(e); } }
      fireLocalEvent({ type: 'change', mode: api.mode, at: Date.now(), nonce: Math.random() });
    }

    function cleanSubtitles(raw) {
      let lines = [];
      if (typeof raw === 'string') lines = raw.split(/\r?\n/);
      else if (Array.isArray(raw)) lines = raw.map(String);
      return lines.map(x => String(x || '').trim().slice(0, 120)).filter(Boolean).slice(0, 30);
    }
    function cleanEmbargo(raw) {
      return String(raw || '').trim().replace('T', ' ').slice(0, 16);
    }
    function lockOf(d, id) {
      const l = (d.locks || {})[id];
      if (!l || !l.user_id) return null;
      const at = Date.parse(l.at || '');
      if (!isNaN(at) && Date.now() - at > LOCK_TTL_MS) return null;
      return { user_id: l.user_id, name: l.name || '', at: l.at, mine: !!(d.session && l.user_id === d.session.id) };
    }

    function ytSafeUrlLocal(raw) {
      /* v2.2.4 — 유튜브 영상 주소만 허용(서버 youtube_replay.normalize_youtube_url 과 같은 규칙) */
      const s = String(raw || '').trim();
      if (!s || /\s/.test(s)) return '';
      let u; try { u = new URL(s); } catch (e) { return ''; }
      if (!/^https?:$/.test(u.protocol)) return '';
      if (u.username || u.password) return '';
      const host = u.hostname.toLowerCase().replace(/\.$/, '');
      if (!['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'youtube-nocookie.com', 'www.youtube-nocookie.com'].includes(host)) return '';
      let vid = '';
      if (host === 'youtu.be') { const seg = u.pathname.split('/').filter(Boolean); vid = seg[0] || ''; }
      else if (/^\/watch$/.test(u.pathname)) vid = u.searchParams.get('v') || '';
      else if (host.indexOf('youtube-nocookie.com') >= 0) { const m = /^\/embed\/([A-Za-z0-9_-]+)/.exec(u.pathname); vid = m ? m[1] : ''; }
      else { const m = /^\/(?:shorts|embed|live|v)\/([A-Za-z0-9_-]+)/.exec(u.pathname); vid = m ? m[1] : ''; }
      if (!/^[A-Za-z0-9_-]{6,20}$/.test(vid)) return '';
      const t = (u.searchParams.get('t') || '').trim();
      const tOk = !!t && /^(?:\d{1,2}h)?(?:\d{1,3}m)?(?:\d{1,5}s?)?$/.test(t) && /\d/.test(t);
      return 'https://www.youtube.com/watch?v=' + vid + (tOk ? '&t=' + t.slice(0, 12) : '');
    }
    function normalizeCue(doc) {
      let total = 0, live = 0, used = 0;
      doc.youtube_url = ytSafeUrlLocal(doc.youtube_url);
      const cps = Number((db().settings && db().settings.read_cps) || 5.5);
      doc.items = (doc.items || []).map((it, i) => {
        const custom = !it.article_id;
        const hasRead = Object.prototype.hasOwnProperty.call(it, 'read') && Object.prototype.hasOwnProperty.call(READ_LABELS, it.read);
        const hasAudio = Object.prototype.hasOwnProperty.call(it, 'audio') && Object.prototype.hasOwnProperty.call(AUDIO_TEXT, it.audio);
        const marks = defaultMarks(it.type, custom, hasRead ? it.read : undefined, hasAudio ? it.audio : undefined);
        const o = { ...it, order: i + 1, article_id: it.article_id || '', custom, skipped: !!it.skipped,
          badge: custom ? '–' : (BADGE[it.type] || '–'),
          read: marks.read, audio: marks.audio,
          prompter: it.prompter === undefined || it.prompter === null ? marks.prompter : !!it.prompter,
          slate: String(it.slate || '').slice(0, 6),
          subtitles: custom ? [] : cleanSubtitles(it.subtitles),
          embargo_at: it.embargo_at || '', clip_id: it.clip_id || '', note: it.note || '',
          evcr_clip: cleanCueClip(it.evcr_clip), evcr_slot: cleanCueClip(it.evcr_clip) ? 'assigned' : 'empty',
          youtube_url: ytSafeUrlLocal(it.youtube_url),
          anchor: it.anchor || '', body: it.body || '', breaking: !!it.breaking,
          duration_sec: Number(it.duration_sec) || 0, start_offset: live };
        o.subtitle_count = o.subtitles.length;
        o.read_label = READ_LABELS[o.read]; o.read_short = READ_SHORT[o.read];
        o.video_anchor = READ_ANCHOR[o.read] || ''; o.video_vcr = /vcr/.test(o.read);
        o.audio_text = AUDIO_TEXT[o.audio] || '';
        const ch = (o.anchor + o.body).replace(/\s/g, '').length;
        o.char_count = ch; o.est_read_sec = ch ? Math.max(1, Math.ceil(ch / cps)) : 0;
        o.est_read_text = mmss(o.est_read_sec);
        o.start_text = mmss(live); o.duration_text = mmss(o.duration_sec); total += o.duration_sec;
        if (!o.skipped) live += o.duration_sec;
        if (o.status !== 'SKIP' && !o.float && !o.skipped) used += o.duration_sec;
        return o;
      });
      doc.total_duration_sec = total; doc.total_duration_text = mmss(total);
      doc.used_duration_sec = used; doc.used_duration_text = mmss(used);
      doc.skipped_count = doc.items.filter(i => i.skipped).length;
      doc.est_read_sec = doc.items.reduce((s, i) => s + (i.est_read_sec || 0), 0);
      doc.est_read_text = mmss(doc.est_read_sec);
      doc.read_cps = cps; doc.read_cpm = Math.round(cps * 60);
      doc.breaking_count = doc.items.filter(i => i.breaking).length;
      doc.has_breaking = doc.breaking_count > 0;
      doc.breaking_items = doc.items.filter(i => i.breaking).map(i => ({ id: i.id, order: i.order, title: i.title, article_id: i.article_id || '' }));
      if (!doc.breaking_event || typeof doc.breaking_event !== 'object') doc.breaking_event = {};
      doc.article_count = doc.items.filter(i => !i.custom).length;
      doc.custom_count = doc.items.filter(i => i.custom).length;
      doc.subtitle_count = doc.items.reduce((s, i) => s + (i.subtitle_count || 0), 0);
      doc.finalized = !!doc.finalized; doc.finalized_at = doc.finalized_at || ''; doc.finalized_by = doc.finalized_by || '';
      doc.target_sec = doc.target_sec || 0; doc.target_text = mmss(doc.target_sec);
      if (doc.target_sec) {
        const diff = doc.target_sec - total;
        doc.diff_sec = diff; doc.diff_text = (diff > 0 ? '+' : diff < 0 ? '-' : '±') + mmss(Math.abs(diff));
        doc.diff_state = diff < 0 ? 'over' : diff > 0 ? 'under' : 'exact';
      } else { doc.diff_sec = null; doc.diff_text = ''; doc.diff_state = 'none'; }
      const bdiff = doc.target_sec ? used - doc.target_sec : null;
      doc.back_timing = {
        target_sec: doc.target_sec, target_text: mmss(doc.target_sec), used_sec: used, used_text: mmss(used),
        total_sec: total, total_text: mmss(total), diff_sec: bdiff,
        diff_text: bdiff === null ? '' : (bdiff > 0 ? '+' : bdiff < 0 ? '-' : '±') + mmss(Math.abs(bdiff)),
        state: bdiff === null ? 'none' : (Math.abs(bdiff) <= 3 ? 'normal' : bdiff > 0 ? 'over' : 'under'),
        target_end: '', float_count: doc.items.filter(i => i.float).length,
        break_count: doc.items.filter(i => i.break).length,
      };
      return doc;
    }
    function summary(a, lock) {
      return {
        id: a.id, title: a.title, type: a.type, badge: BADGE[a.type] || '–', author: a.author,
        author_id: a.author_id, air_date: a.air_date, duration_sec: a.duration_sec,
        duration_text: mmss(a.duration_sec), keywords: a.keywords || [], updated_at: a.updated_at,
        created_at: a.created_at, rev: a.rev, status: a.status, status_label: STATUS_LABEL[a.status] || a.status,
        breaking: !!a.breaking, clip_id: a.clip_id || '',
        excerpt: String(a.body || a.anchor || '').trim().replace(/\n/g, ' ').slice(0, 140),
        anchor_excerpt: String(a.anchor || '').trim().replace(/\n/g, ' ').slice(0, 90),
        subtitle_count: (a.subtitles || []).length, embargo_at: a.embargo_at || '', plan_ref: a.plan_ref || '',
        attachment_count: (a.attachments || []).length, lock: lock || undefined,
        is_demo: !!a.is_demo, is_sample: !!a.is_sample, youtube_url: ytSafeUrlLocal(a.youtube_url),
      };
    }
    function dur(anchor, body, cps) {
      const n = ((anchor || '') + (body || '')).replace(/\s/g, '').length;
      return n ? Math.max(1, Math.ceil(n / (cps || 5.5))) : 0;
    }
    /* v2.0.2 UX — 프롬프터·뷰어가 원고 내용 변경을 감지하는 서명(서버 cue_content_signature 와 같은 취지) */
    function contentSig(items) {
      const parts = (items || []).map(it => [
        it.order, it.item_id || it.id, it.article_id, !!it.custom, it.title || '', it.type || '', it.badge || '',
        it.author || '', it.anchor || '', it.body || '', it.subtitles || [], it.clip_id || '', it.embargo_at || '',
        !!it.breaking, it.status || '', !!it.prompter, it.fmt || '', it.mic || '', it.audio || '', it.read || '',
        it.icons || [], !!it.float, !!it.break, !!it.placeholder, Number(it.duration_sec) || 0,
        Number(it.start_offset) || 0, it.note || '', it.article_status || '', !!it.article_missing,
      ]);
      const raw = JSON.stringify(parts);
      let h = 0;
      for (let i = 0; i < raw.length; i++) { h = ((h << 5) - h + raw.charCodeAt(i)) | 0; }
      return 'js' + (h >>> 0).toString(16).padStart(8, '0') + raw.length.toString(16);
    }
    function articleSnap(a) {
      return { title: a.title || '', type: a.type || '', badge: BADGE[a.type] || '–', author: a.author || '',
        duration_sec: Number(a.duration_sec) || 0, clip_id: a.clip_id || '', subtitles: cleanSubtitles(a.subtitles),
        embargo_at: a.embargo_at || '', anchor: a.anchor || '', body: a.body || '',
        article_rev: Number(a.rev) || 0, article_updated_at: a.updated_at || '' };
    }
    function mustAdmin() { const d = db(); if (!d.session || d.session.role !== 'admin') throw new ApiError('데스크 권한이 필요합니다.', 403); }
    function hasPermLocal(u, perm) { const ps = permsFor(u); return ps.includes('*') || ps.includes(perm); }
    /* v2.1 — 사진 첨부(CG) · 알림 로컬 엔진(데모/클라우드) */
    const CG_TYPES_L = ['자막', '그래픽', '도표', '인포그래픽', '사진 보정', '기타'];
    // v2.2 — CG 절차: 요청 → 작업중 → 완료 → 확인 (옛 저장본 '제작중'·'보류'는 별칭으로 읽는다)
    const CG_STATUSES_L = ['요청', '작업중', '완료', '확인'];
    const CG_LEGACY_STATUS_L = { '제작중': '작업중', '보류': '요청' };
    function normCgStatusL(s) { return CG_STATUSES_L.includes(s) ? s : (CG_LEGACY_STATUS_L[s] || '요청'); }
    // v2.2.1 — CG 기본 템플릿 항목 정리(서버 clean_cg_items 와 같은 규칙)
    function cleanCgItemsL(raw) {
      if (!Array.isArray(raw)) return [];
      const out = [];
      raw.forEach(it => {
        if (!it || typeof it !== 'object') return;
        const f = {};
        Object.keys(it.fields || {}).forEach(k => { const v = String((it.fields || {})[k] || '').trim().slice(0, 1200); if (v) f[k] = v; });
        if (!Object.keys(f).length) return;
        out.push({ id: String(it.id || ('cgi_' + Math.random().toString(36).slice(2, 10))).slice(0, 32),
          kind: String(it.kind || 'custom').slice(0, 30), label: String(it.label || '항목').slice(0, 60),
          type: CG_TYPES_L.includes(it.type) ? it.type : '자막', fields: f });
      });
      return out.slice(0, 30);
    }
    const NOTIF_LABELS_L = { article_submitted: '기사 송고', article_approved: '기사 승인',
      cg_completed: 'CG 작업 완료', cg_requested: 'CG 작업 신규 의뢰', cg_revision_requested: 'CG 수정 의뢰',
      cg_started: 'CG 작업 시작', cg_confirmed: 'CG 확인 완료' };
    const ATT_EXT_MIME_L = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', gif: 'image/gif' };
    const ATT_MIME_EXT_L = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif' };
    const ATT_MAX_LOCAL = 3 * 1024 * 1024;   // 브라우저(데모·클라우드)는 기사 JSON 에 base64 로 들어가므로 3MB
    const ATT_MAX_COUNT = 20;
    function nowNotif(prefix) { return prefix + Date.now().toString(36) + Math.random().toString(36).slice(2, 6); }
    function pushNotif(d, item) { d.notifications = d.notifications || []; d.notifications.unshift(item); d.notifications = d.notifications.slice(0, 300); return item; }
    function notifVisible(item, u) {
      if (!u) return false;
      if (u.role === 'admin' || u.role === 'desk') return true;
      if (u.id && u.id === item.requester_id) return true;
      if (u.name && (u.name === item.requester || (item.pd_names || []).includes(u.name) || (item.assignees || []).includes(u.name))) return true;
      if ((item.audience || []).includes('cg') && hasPermLocal(u, 'cg.work')) return true;
      return false;
    }
    function publicNotif(item, u) {
      const key = (u && (u.id || u.name)) || '';
      return { ...item, read: (item.read_by || []).includes(key), kind_label: NOTIF_LABELS_L[item.kind] || item.kind };
    }
    function cuePdName(d, date, newsId) {
      if (!date) return '';
      const c = (d.cuesheets || []).find(x => x.date === date && (!newsId || x.news_id === newsId))
        || (d.cuesheets || []).find(x => x.date === date);
      return (c && c.staff && String(c.staff.pd || '').trim()) || '';
    }
    function pdNamesForArticle(d, art) {
      const names = [];
      (d.cuesheets || []).forEach(c => {
        if (!c.staff || !c.staff.pd) return;
        const pd = String(c.staff.pd).trim();
        const hit = art.id && (c.items || []).some(i => i.article_id === art.id);
        if (hit && !names.includes(pd)) names.push(pd);
      });
      if (!names.length) {
        (d.cuesheets || []).forEach(c => {
          if (c.date === art.air_date && c.staff && c.staff.pd && !names.includes(c.staff.pd)) names.push(c.staff.pd);
        });
      }
      return names.slice(0, 5);
    }
    function notifyArticle(d, kind, art, actor, word) {
      const at = nowISO();
      pushNotif(d, { id: nowNotif('ntf_'), kind, event: kind, kind_label: NOTIF_LABELS_L[kind],
        title: art.title || '', article_id: art.id, article_title: art.title || '', cg_id: '', cg_title: '',
        actor: actor.name || '', actor_id: actor.id || '', requester_id: art.author_id || '', requester: art.author || '',
        pd_names: pdNamesForArticle(d, art), assignees: [], audience: ['pd', 'requester', 'desk'],
        message: `${actor.name || ''} 님이 ${word}`, at, created_at: at, read_by: [], link: 'articles:' + art.id });
    }
    function notifyCg(d, cg, kind, actor, word) {
      const at = nowISO();
      const cgSide = kind === 'cg_requested' || kind === 'cg_revision_requested' || kind === 'cg_confirmed';
      const assignees = cg.assignee ? [cg.assignee] : [];
      const pd = String(cg.news_pd || '').trim() || cuePdName(d, cg.air_date, cg.news_id);
      pushNotif(d, { id: nowNotif('ntf_'), kind, event: kind, kind_label: NOTIF_LABELS_L[kind],
        title: cg.title || '', cg_id: cg.id, cg_title: cg.title || '', article_id: cg.article_id || '', article_title: cg.article_title || '',
        actor: actor.name || '', actor_id: actor.id || '', requester_id: cg.requester_id || '', requester: cg.requester || '',
        assignee: cg.assignee || '', assignees, pd_names: pd ? [pd] : [],
        audience: cgSide ? ['cg'] : ['requester', 'pd', 'desk'],
        completed_at: kind === 'cg_completed' ? (cg.completed_at || '') : '',
        result_note: kind === 'cg_completed' ? (cg.result_note || '') : '',
        revision_note: kind === 'cg_revision_requested' ? (cg.revision_note || '') : '',
        request_type: cg.type || '', status: normCgStatusL(cg.status),
        message: `${actor.name || ''} 님이 ${word}`, at, created_at: at, read_by: [], link: 'cg:' + cg.id });
    }
    function sniffImage(bytes) {
      const b = (i) => bytes[i] & 0xff;
      if (b(0) === 0xff && b(1) === 0xd8 && b(2) === 0xff) return 'image/jpeg';
      if (b(0) === 0x89 && b(1) === 0x50 && b(2) === 0x4e && b(3) === 0x47) return 'image/png';
      if (b(0) === 0x47 && b(1) === 0x49 && b(2) === 0x46 && b(3) === 0x38) return 'image/gif';
      if (b(0) === 0x52 && b(1) === 0x49 && b(2) === 0x46 && b(3) === 0x46 && b(8) === 0x57 && b(9) === 0x45 && b(10) === 0x42 && b(11) === 0x50) return 'image/webp';
      return '';
    }
    function cleanAttsLocal(d, raw, limit) {
      if (!Array.isArray(raw)) return [];
      const out = [];
      raw.forEach(item => {
        if (!item || typeof item !== 'object') return;
        const id = String(item.id || '');
        if (!/^att_[a-z0-9]{8,32}$/.test(id)) return;
        if (out.some(x => x.id === id)) return;
        const found = null;
        const url = String(item.url || item.data_url || '');
        if (!url) return;
        out.push({ id, filename: String(item.filename || (found && found.filename) || 'photo').slice(0, 120),
          mime: String(item.mime || (found && found.mime) || 'image/jpeg'), size: Number(item.size || (found && found.size) || 0),
          caption: String(item.caption || '').slice(0, 300), created_at: item.created_at || nowISO(), url });
      });
      return out.slice(0, limit || ATT_MAX_COUNT);
    }

    const ROLE_PERMS_LOCAL = {
      admin: ['*'],
      desk: ['articles.view', 'article.create', 'article.edit_all', 'article.review', 'cues.view', 'prompter.open', 'viewer.open', 'cue.edit', 'cue.confirm', 'export', 'planning.view', 'planning.edit_all', 'inbox.view', 'inbox.add', 'notice.own', 'viewer', 'cg.view', 'cg.create', 'cg.work', 'cg.manage'],
      reporter: ['articles.view', 'article.create', 'cues.view', 'prompter.open', 'viewer.open', 'planning.view', 'planning.own', 'inbox.view', 'inbox.add', 'notice.own', 'viewer', 'cg.view', 'cg.create'],
      editor: ['articles.view', 'cues.view', 'prompter.open', 'viewer.open', 'export', 'viewer', 'cg.view', 'cg.work'],
      cg: ['cg.view', 'cg.create', 'cg.work', 'articles.view', 'cues.view', 'prompter.open', 'viewer.open'],
      anchor: ['cues.view', 'prompter.open', 'viewer.open', 'viewer'],
      viewer: ['articles.view', 'cues.view', 'prompter.open', 'viewer.open', 'cg.view'],
    };
    function permsFor(u) {
      if (!u) return [];
      if (u.role === 'admin') return ['*'];
      return Array.isArray(u.perms) ? u.perms.slice() : (ROLE_PERMS_LOCAL[u.role] || []);
    }

    /* v2.1.3 — 예시 기사 50건(가상의 울산 지역 방송 뉴스)을 DB(d)에 채운다.
       권한 검사·저장(save)은 호출하는 쪽이 맡는다. 기존 기사·큐시트는 건드리지 않는다. */
    function seedSamplesInto(d, me) {
      d.articles = d.articles || []; d.cg_requests = d.cg_requests || [];
      const rows = (global.ND_DEMO_SAMPLES || []);
      const cgRows = (global.ND_DEMO_CG_SAMPLES || []);
      if (!Array.isArray(rows) || !rows.length) throw new ApiError('예시 기사 데이터를 불러오지 못했습니다.', 500);
      const date = today();
      const newsId = (d.programs && d.programs[0] && d.programs[0].id) || 'news1';
      const dateFor = (off) => { const t = new Date(); t.setDate(t.getDate() + Number(off || 0));
        return t.getFullYear() + '-' + String(t.getMonth() + 1).padStart(2, '0') + '-' + String(t.getDate()).padStart(2, '0'); };
      const cps = Number((d.settings || {}).read_cps) || 5.5;
      me = me || d.session || { id: 'admin', name: '데스크' };
      const oldByTitle = {};
      d.articles.forEach(a => { if (a.is_sample && a.title && !oldByTitle[a.title]) oldByTitle[a.title] = a; });
      const had = Object.keys(oldByTitle).length;
      let added = 0, refreshed = 0;
      const lead = [];
      rows.forEach((row, idx) => {
        const airDate = dateFor(row.day);
        const ts = nowISO();
        const common = { title: row.title, type: row.type, anchor: row.anchor, body: row.body,
          keywords: (row.keywords || []).slice(), air_date: airDate, clip_id: row.clip_id || '', breaking: !!row.breaking,
          duration_sec: dur(row.anchor, row.body, cps), duration_manual: false,
          subtitles: cleanSubtitles(row.subtitles), embargo_at: '', memo: row.memo || '', outputs: {},
          status: ['draft', 'submitted', 'approved'].includes(row.status) ? row.status : 'approved', review_note: '',
          author: row.author || '기자', author_id: 'sample_author_' + (row.author || 'sample'),
          is_demo: false, is_sample: true, badge: BADGE[row.type] || '–' };
        const old = oldByTitle[row.title];
        let doc;
        if (old) {
          const keys = ['type', 'anchor', 'body', 'keywords', 'air_date', 'clip_id', 'breaking', 'subtitles', 'memo', 'status', 'author', 'is_demo', 'is_sample'];
          if (keys.some(k => JSON.stringify(old[k]) !== JSON.stringify(common[k]))) {
            Object.assign(old, common); old.updated_at = ts; old.rev = (Number(old.rev) || 1) + 1; refreshed += 1;
          }
          doc = old;
        } else {
          doc = Object.assign({ id: uid('sample_'), attachments: [], plan_ref: '', copied_from: '',
            created_at: ts, updated_at: ts, rev: 1 }, common);
          d.articles.unshift(doc); added += 1;
        }
        if (row.cue) lead.push([Number(row.cue), doc]);
      });
      // 오늘 기본 뉴스 큐시트 — 대표 기사만, 이미 담긴 기사는 건너뛴다
      let cueAdded = 0;
      d.cuesheets = d.cuesheets || [];
      let cue = d.cuesheets.find(c => c.date === date && c.news_id === newsId);
      if (!cue) {
        cue = { date, news_id: newsId, news_name: ((d.programs || []).find(p => p.id === newsId) || {}).name || newsId,
                title: '', status: 'draft', locked: false, target_sec: 0, items: [],
                created_at: nowISO(), updated_at: nowISO(), rev: 1 };
        d.cuesheets.push(cue);
      }
      if (!cue.locked && !cue.finalized) {
        const inCue = new Set((cue.items || []).map(i => i.article_id));
        lead.sort((a, b) => a[0] - b[0]).forEach(([, doc]) => {
          if (inCue.has(doc.id)) return;
          cue.items.push({ id: uid('it_'), article_id: doc.id, title: doc.title, type: doc.type, author: doc.author,
            duration_sec: doc.duration_sec, status: '대기', breaking: !!doc.breaking, note: '',
            subtitles: cleanSubtitles(doc.subtitles), embargo_at: '', clip_id: doc.clip_id || '',
            anchor: doc.anchor || '', body: doc.body || '', article_rev: Number(doc.rev) || 0,
            article_updated_at: doc.updated_at || '', article_breaking: !!doc.breaking });
          inCue.add(doc.id); cueAdded += 1;
        });
        if (cueAdded) { cue.updated_at = nowISO(); cue.rev = (Number(cue.rev) || 1) + 1; }
      }
      // CG 의뢰 보드 예시
      let cgAdded = 0;
      const haveCg = new Set(d.cg_requests.map(c => c.title));
      cgRows.forEach((t) => {
        const [idx, type_, title, cgBody, status] = t;
        if (haveCg.has(title) || idx >= rows.length) return;
        const art = d.articles.find(a => a.is_sample && a.title === rows[idx].title);
        if (!art) return;
        const at = nowISO();
        const cg = { id: nowNotif('cg_'), article_id: art.id, article_title: art.title, title, type: type_,
          body: cgBody || '', attachments: [], air_date: date, news_id: newsId,
          news_name: ((d.programs || []).find(p => p.id === newsId) || {}).name || '', deadline: '',
          requester: me.name || '데스크', requester_id: me.id || 'admin', assignee: '', news_pd: '',
          status: '요청', result_note: '', result_files: [], created_at: at, updated_at: at, rev: 1,
          status_history: [{ status: '요청', at, by: me.name || '' }], completed_at: '', completed_by: '' };
        if (status && status !== '요청') {
          cg.status = status; cg.status_history.push({ status, at, by: me.name || '' });
          if (status === '완료') { cg.completed_at = at; cg.completed_by = me.name || ''; }
        }
        d.cg_requests.unshift(cg); cgAdded += 1;
      });
      return { added, updated: refreshed, existing: had, total: d.articles.filter(a => a.is_sample).length,
               cue_added: cueAdded, cg_added: cgAdded, date, news_id: newsId };
    }

    /* v2.1.3 — 첫 로드 때만(기사 0건 && !meta.sample_seeded_once) 예시 50건을 자동으로 1회 채운다.
       한 번 판단하면 meta.sample_seeded_once=true 를 저장해, 기사를 지우고 다시 열어도 되살리지 않는다. */
    function autoSeedSamplesOnce(d) {
      if (!d.meta || typeof d.meta !== 'object') d.meta = {};
      if (d.meta.sample_seeded_once) return false;
      d.meta.sample_seeded_once = true;
      d.meta.sample_seeded_at = nowISO();
      if ((d.articles || []).length === 0) {
        try { seedSamplesInto(d, null); } catch (e) { console.warn('[samples] 자동 채우기 실패', e); }
      }
      return true;
    }

    const api = {
      mode: opts.mode || 'demo',
      get token() { return this.mode; },
      get me() { return db().session; },
      async status() {
        const d = db();
        const extra = opts.statusExtra ? (opts.statusExtra(d) || {}) : {};
        return {
          app: 'NewsDesk', version: opts.version || '2.2.5', mode: api.mode, first_run: false,
          server: { host: '0.0.0.0', port: 0, lan: { local_url: location.href, lan_urls: [], primary_lan_url: null } },
          settings: d.settings, drive: d.settings.drive, sync: { last_sync: null },
          stats: { articles: d.articles.length, cuesheets: d.cuesheets.length, notices: d.notices.length, users: d.users.length,
                   samples: (d.articles || []).filter(a => a.is_sample).length, demo_articles: (d.articles || []).filter(a => a.is_demo && !a.is_sample).length },
          me: d.session, ...extra,
        };
      },
      async publicUsers() {
        const d = db();
        return { users: d.users.filter(u => u.active).map(u => ({ id: u.id, name: u.name, role: u.role })),
                 admin_configured: !!(d.admin && (d.admin.hash || d.admin.password)) };
      },
      async login(body) {
        const d = db();
        if (body.mode === 'admin') {
          if (!d.admin) throw new ApiError('관리자 비밀번호가 아직 없습니다. 먼저 초기 설정을 해 주세요.', 409);
          if (!(await ADMIN.verify(String(body.password || ''), d.admin))) {
            throw new ApiError('관리자 비밀번호가 맞지 않습니다.', 401);
          }
          d.session = { id: 'admin', name: '데스크', role: 'admin', perms: ['*'] };
        } else {
          const u = d.users.find(x => x.name === body.name && x.active);
          if (!u) throw new ApiError('등록되지 않은 이름입니다.', 401);
          if (!(await PIN.verify(String(body.pin || ''), u))) throw new ApiError('PIN이 맞지 않습니다.', 401);
          d.session = { id: u.id, name: u.name, role: u.role, perms: permsFor(u) };
        }
        save(d); setSession(api.mode, d.session);
        return { token: api.mode, user: d.session };
      },
      async register(body) {
        const d = db();
        if (!/^\d{4}$/.test(body.pin)) throw new ApiError('PIN은 숫자 4자리여야 합니다.', 422);
        if (!String(body.name || '').trim()) throw new ApiError('이름을 입력해 주세요.', 422);
        if (d.users.some(u => u.name === body.name)) throw new ApiError('이미 등록된 이름입니다.', 409);
        const u = { id: uid('u_'), name: body.name, role: 'reporter', active: true,
                    created_at: nowISO(), ...(await PIN.fields(String(body.pin))) };
        d.users.push(u); d.session = { id: u.id, name: u.name, role: u.role, perms: permsFor(u) }; save(d);
        setSession(api.mode, d.session);
        return { token: api.mode, user: d.session };
      },
      async logout() { const d = db(); d.session = null; save(d); clearSession(); },
      async setup(password) {
        const d = db();
        if (d.admin && (d.admin.hash || d.admin.password)) throw new ApiError('관리자 비밀번호가 이미 설정되어 있습니다.', 409);
        if (String(password || '').length < 4) throw new ApiError('관리자 비밀번호는 4자 이상이어야 합니다.', 422);
        d.admin = await ADMIN.fields(String(password)); save(d);
      },
      async changeAdminPassword(c, n) {
        const d = db();
        if (!(await ADMIN.verify(String(c || ''), d.admin))) throw new ApiError('현재 비밀번호가 맞지 않습니다.', 401);
        if (String(n || '').length < 4) throw new ApiError('관리자 비밀번호는 4자 이상이어야 합니다.', 422);
        d.admin = await ADMIN.fields(String(n)); save(d);
      },
      async changeMyPin(c, n) {
        const d = db(); const u = d.users.find(x => x.id === (d.session || {}).id);
        if (!u) throw new ApiError('기자 계정에서만 바꿀 수 있습니다.', 403);
        if (!(await PIN.verify(String(c || ''), u))) throw new ApiError('현재 PIN이 맞지 않습니다.', 401);
        if (!/^\d{4}$/.test(n)) throw new ApiError('PIN은 4자리입니다.', 422);
        Object.assign(u, await PIN.fields(String(n))); save(d);
      },

      async listPrograms() { return db().programs.slice().sort((a, b) => a.order - b.order); },
      async createProgram(name, id) {
        mustAdmin(); const d = db();
        if (d.programs.some(p => p.name === name)) throw new ApiError('같은 이름의 뉴스가 이미 있습니다.', 409);
        const p = { id: id || uid('p'), name, order: d.programs.length + 1, active: true };
        d.programs.push(p); save(d); return p;
      },
      async updateProgram(id, patch) {
        mustAdmin(); const d = db(); const p = d.programs.find(x => x.id === id);
        if (!p) throw new ApiError('뉴스를 찾을 수 없습니다.', 404);
        Object.assign(p, patch); save(d); return p;
      },
      async deleteProgram(id) {
        mustAdmin(); const d = db();
        if (d.programs.length <= 1) throw new ApiError('뉴스가 하나뿐이면 지울 수 없습니다.', 422);
        if (d.cuesheets.some(c => c.news_id === id)) throw new ApiError('이 뉴스로 만든 큐시트가 있어 지울 수 없습니다.', 409);
        d.programs = d.programs.filter(p => p.id !== id); save(d);
      },

      async listArticles(p = {}) {
        const d = db(); let list = d.articles.slice();
        if (p.status) list = list.filter(a => a.status === p.status);
        if (p.type) list = list.filter(a => a.type === p.type);
        if (p.date) list = list.filter(a => a.air_date === p.date);
        if (p.author) list = list.filter(a => (a.author || '').includes(p.author));
        if (p.q) {
          const toks = p.q.toLowerCase().split(/\s+/).filter(Boolean);
          list = list.filter(a => {
            const hay = [a.title, a.body, a.anchor, (a.keywords || []).join(' '), a.author, a.clip_id].join(' ').toLowerCase();
            return toks.every(t => hay.includes(t));
          });
        }
        return list.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || '')).map(a => summary(a, lockOf(d, a.id)));
      },
      /* v2.2 — 데모·클라우드 브라우저 엔진의 문단 검색(서버 모드는 FTS5+Ollama, 여기는 솔직하게 fts5 아님) */
      async smartSearch(p = {}) {
        const d = db(); const q = String(p.q || '').trim();
        const toks = q.toLowerCase().split(/\s+/).filter(Boolean);
        const escH = (s) => String(s || '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
        const hl = (t) => {
          let s = escH(t);
          toks.forEach(tok => {
            if (!tok) return;
            const r = new RegExp('(' + tok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi');
            s = s.replace(r, '<mark>$1</mark>');
          });
          return s;
        };
        let list = d.articles.slice();
        if (p.status) list = list.filter(a => a.status === p.status);
        if (p.type) list = list.filter(a => a.type === p.type);
        if (p.date) list = list.filter(a => a.air_date === p.date);
        const results = [];
        list.forEach(a => {
          const paras = String(a.body || '').split(/\n+/).map(x => x.trim()).filter(Boolean)
            .concat(String(a.anchor || '').split(/\n+/).map(x => x.trim()).filter(Boolean));
          const hay = [a.title, (a.keywords || []).join(' '), a.body, a.anchor, a.author].join(' ').toLowerCase();
          if (toks.length && !toks.every(t => hay.includes(t))) return;
          const lowTok = toks[0] || '';
          const bestPara = paras.find(x => lowTok && x.toLowerCase().includes(lowTok)) || paras[0] || String(a.title || '');
          const snipText = bestPara.length > 220 ? bestPara.slice(0, 220) + '…' : bestPara;
          results.push({ article: summary(a, lockOf(d, a.id)), score: 0.35, keyword_score: 0.35, similarity: null,
            snippet: snipText, snippet_html: hl(snipText), snippet_field: 'body', matched_fields: ['body'] });
        });
        return { query: q, mode: p.mode || 'auto', engine: 'fts5', count: results.length,
          results: results.slice(0, Number(p.limit) || 20),
          ai: { used: false, enabled: false, reachable: false, model: '', error: '데모·클라우드 브라우저 모드에서는 로컬 Ollama를 쓰지 않습니다.' },
          fts: { available: false, tokenizer: 'local-demo', candidates: results.length, indexed: d.articles.length }, took_ms: 0 };
      },
      async aiStatus() {
        const d = db();
        return { ok: true, engine: 'fts5', ai_online: false, enabled: false,
          ollama: { url: '', reachable: false, model: '', model_found: false, models: [], error: '브라우저 모드에서는 로컬 Ollama를 쓸 수 없습니다.', probed: false },
          index: { fts5: false, tokenizer: 'local-demo', indexed: (d.articles || []).length, articles: (d.articles || []).length, embeddings: 0, embeddings_for_model: 0 } };
      },
      /* v2.2.5 — 브라우저 데모 모드에는 맞춤법 검사 엔진이 없다(프로그램·사내 서버 모드에서만 오프라인 동작). */
      async spellcheck() {
        throw new ApiError('맞춤법 검사는 프로그램(사내 서버) 모드에서 동작합니다. 외부로는 어떤 글도 보내지 않습니다.', 400, 'spellcheck_unavailable');
      },
      async getArticle(id) {
        const d = db(); const a = d.articles.find(x => x.id === id);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        let yt = ytSafeUrlLocal(a.youtube_url);
        if (!yt) {
          for (const c of (d.cuesheets || [])) {
            const hit = (c.items || []).find(it => it.article_id === id && ytSafeUrlLocal(it.youtube_url));
            if (hit) { yt = ytSafeUrlLocal(hit.youtube_url); break; }
          }
        }
        return { ...a, youtube_url: yt, lock: lockOf(d, id) };
      },
      async lockArticle(id) {
        const d = db(); const a = d.articles.find(x => x.id === id);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        const cur = lockOf(d, id);
        if (cur && !cur.mine) {
          throw new ApiError(`🔒 ${cur.name} 편집 중입니다. 잠금이 풀린 뒤 다시 시도하세요.`, 409, 'locked_by_other');
        }
        d.locks = d.locks || {};
        d.locks[id] = { user_id: d.session.id, name: d.session.name, at: nowISO() };
        save(d); return { ...d.locks[id], mine: true };
      },
      async unlockArticle(id) {
        const d = db(); const cur = lockOf(d, id);
        if (!cur) return { ok: true };
        if (d.session.role !== 'admin' && !cur.mine) throw new ApiError('다른 사람이 잡은 편집 잠금은 데스크만 해제할 수 있습니다.', 403);
        delete d.locks[id]; save(d); return { ok: true };
      },
      async createArticle(data) {
        const d = db(); const a = {
          ...data, id: uid(''), author: d.session.name, author_id: d.session.id,
          status: 'draft', review_note: '', created_at: nowISO(), updated_at: nowISO(), rev: 1,
          subtitles: cleanSubtitles(data.subtitles), embargo_at: cleanEmbargo(data.embargo_at || data.embargo),
          memo: data.memo || '', plan_ref: data.plan_ref || '',
          attachments: cleanAttsLocal(d, data.attachments),
          duration_sec: data.duration_manual ? data.duration_sec : dur(data.anchor, data.body, d.settings.read_cps),
          badge: BADGE[data.type] || '–',
        };
        d.articles.unshift(a); save(d); return a;
      },
      async updateArticle(id, data) {
        const d = db(); const a = d.articles.find(x => x.id === id);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        if (d.session.role !== 'admin' && a.author_id !== d.session.id) throw new ApiError('다른 기자의 기사는 수정할 수 없습니다.', 403);
        const cur = lockOf(d, id);
        if (cur && !cur.mine) {
          throw new ApiError(`🔒 ${cur.name} 편집 중입니다. 잠금이 풀린 뒤 다시 시도하세요.`, 409, 'locked_by_other');
        }
        Object.assign(a, data);
        a.subtitles = cleanSubtitles(a.subtitles);
        a.attachments = cleanAttsLocal(d, a.attachments);
        a.embargo_at = cleanEmbargo(a.embargo_at || a.embargo);
        if (d.session.role !== 'admin' && ['approved', 'submitted', 'rejected'].includes(a.status)) { a.status = 'draft'; a.review_note = ''; }
        a.duration_sec = a.duration_manual ? a.duration_sec : dur(a.anchor, a.body, d.settings.read_cps);
        a.updated_at = nowISO(); a.rev++;
        // v2.0.2 UX — 이 기사를 참조하는 모든 큐시트 행의 원고 사본을 맞추고 rev·updated_at 을 올린다
        (d.cuesheets || []).forEach(c => {
          let touched = false;
          const snap = articleSnap(a);
          (c.items || []).forEach(it => {
            if (it.article_id !== id) return;
            Object.keys(snap).forEach(k => {
              if (JSON.stringify(it[k]) !== JSON.stringify(snap[k])) { it[k] = snap[k]; touched = true; }
            });
            const prevSrc = it.article_breaking;
            if (prevSrc === undefined || !!it.breaking === !!prevSrc) {
              if (!!it.breaking !== !!a.breaking) { it.breaking = !!a.breaking; touched = true; }
            }
            if (prevSrc !== !!a.breaking) { it.article_breaking = !!a.breaking; touched = true; }
          });
          if (touched) { c.updated_at = nowISO(); c.rev = (c.rev || 1) + 1; }
        });
        save(d); return a;
      },
      async deleteArticle(id) {
        const d = db(); const a = d.articles.find(x => x.id === id);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        if (d.session.role !== 'admin' && a.author_id !== d.session.id) throw new ApiError('본인 기사만 삭제할 수 있습니다.', 403);
        if (d.cuesheets.some(c => c.items.some(i => i.article_id === id))) throw new ApiError('큐시트에 편성된 기사는 삭제할 수 없습니다.', 409);
        d.articles = d.articles.filter(x => x.id !== id); save(d);
      },
      async submitArticle(id) {
        const d = db(); const a = d.articles.find(x => x.id === id);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        a.status = 'submitted'; a.updated_at = nowISO(); a.rev++;
        if (d.locks) delete d.locks[id];
        notifyArticle(d, 'article_submitted', a, d.session, '기사를 송고했습니다');
        save(d); return a;
      },
      async reviewArticle(id, decision, note) {
        mustAdmin(); const d = db(); const a = d.articles.find(x => x.id === id);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        a.status = decision === 'approve' ? 'approved' : 'rejected';
        a.review_note = note || ''; a.reviewed_by = d.session.name; a.reviewed_at = nowISO();
        a.updated_at = nowISO(); a.rev++;
        if (d.locks) delete d.locks[id];
        if (decision === 'approve') notifyArticle(d, 'article_approved', a, d.session, '기사를 승인했습니다');
        save(d); return a;
      },

      /* ── v2.1 사진 첨부(로컬 엔진) — 메타데이터 + data URL 을 기사 안에 보관 --------- */
      async uploadAttachment(data) {
        const d = db(); const me = d.session;
        if (!me || !(hasPermLocal(me, 'article.create') || hasPermLocal(me, 'cg.manage') || hasPermLocal(me, 'cg.work'))) {
          throw new ApiError('사진을 첨부할 권한이 없습니다.', 403);
        }
        const filename = String(data.filename || '');
        if (/[\/\\]|\.\./.test(filename)) throw new ApiError('파일 이름에 경로를 넣을 수 없습니다.', 422);
        const m = /\.([A-Za-z0-9]+)$/.exec(filename);
        const ext = m ? m[1].toLowerCase() : '';
        if (!ATT_EXT_MIME_L[ext]) throw new ApiError('JPG·PNG·WEBP·GIF 이미지만 첨부할 수 있습니다.', 422);
        let b64 = String(data.data_base64 || '');
        if (b64.startsWith('data:') && b64.includes(',')) b64 = b64.split(',')[1];
        if (!b64) throw new ApiError('이미지 데이터가 비어 있습니다.', 422);
        const size = Math.floor(b64.length * 3 / 4);
        if (size > ATT_MAX_LOCAL) throw new ApiError('브라우저(데모·클라우드) 모드에서는 사진 한 장 3MB 이하만 첨부할 수 있습니다.', 422);
        let mime = '';
        try {
          const head = atob(b64.slice(0, 32));
          const bytes = []; for (let i = 0; i < head.length; i++) bytes.push(head.charCodeAt(i));
          mime = sniffImage(bytes);
        } catch (e) { mime = ''; }
        if (!mime) throw new ApiError('JPG·PNG·WEBP·GIF 이미지 파일 내용만 첨부할 수 있습니다.', 422);
        if (ATT_EXT_MIME_L[ext] !== mime) throw new ApiError('파일 확장자와 실제 이미지 형식이 다릅니다.', 422);
        const declared = String(data.mime || '').toLowerCase();
        if (declared && declared !== 'application/octet-stream' && declared !== mime) {
          throw new ApiError('파일 형식(MIME)이 실제 이미지와 다릅니다.', 422);
        }
        const id = 'att_' + Array.from({ length: 16 }, () => Math.floor(Math.random() * 16).toString(16)).join('');
        const base = filename.replace(/\.[A-Za-z0-9]+$/, '') + '.' + ATT_MIME_EXT_L[mime];
        return { id, filename: base, mime, size, caption: String(data.caption || '').slice(0, 300),
                 created_at: nowISO(), url: 'data:' + mime + ';base64,' + b64 };
      },
      async deleteAttachment(id) {
        const d = db(); const me = d.session;
        let hit = false;
        (d.articles || []).forEach(a => {
          if ((a.attachments || []).some(x => x.id === id)) {
            if (!hasPermLocal(me, 'article.edit_all') && a.author_id !== me.id) throw new ApiError('다른 기자의 첨부 사진은 삭제할 수 없습니다.', 403);
            a.attachments = (a.attachments || []).filter(x => x.id !== id); a.updated_at = nowISO(); a.rev++; hit = true;
          }
        });
        (d.cg_requests || []).forEach(cg => {
          ['attachments', 'result_files'].forEach(k => {
            if ((cg[k] || []).some(x => x.id === id)) {
              if (!(hasPermLocal(me, 'cg.manage') || hasPermLocal(me, 'cg.work') || (k === 'attachments' && cg.requester_id === me.id))) {
                throw new ApiError('이 CG 의뢰의 첨부 사진을 삭제할 권한이 없습니다.', 403);
              }
              cg[k] = (cg[k] || []).filter(x => x.id !== id); cg.updated_at = nowISO(); cg.rev++; hit = true;
            }
          });
        });
        if (hit) save(d);
        return { ok: true, id };
      },

      /* ── v2.1 CG실 작업 의뢰(로컬 엔진) ---------------------------------- */
      async listCgRequests(p = {}) {
        const d = db(); const me = d.session;
        if (!me || !hasPermLocal(me, 'cg.view')) throw new ApiError('CG 의뢰 보기 권한이 없습니다.', 403);
        d.cg_requests = d.cg_requests || [];
        d.cg_requests.forEach(r => { r.status = normCgStatusL(r.status); });
        const counts = { all: d.cg_requests.length, '요청': 0, '작업중': 0, '완료': 0, '확인': 0 };
        d.cg_requests.forEach(r => { counts[r.status] = (counts[r.status] || 0) + 1; });
        const q = String(p.q || '').trim().toLowerCase();
        let list = d.cg_requests.slice();
        if (p.status) list = list.filter(r => r.status === normCgStatusL(p.status));
        if (p.air_date) list = list.filter(r => r.air_date === p.air_date);
        if (p.article_id) list = list.filter(r => r.article_id === p.article_id);
        if (q) {
          const toks = q.split(/\s+/).filter(Boolean);
          list = list.filter(r => {
            const hay = [r.title, r.body, r.article_title, r.requester, r.assignee, r.news_name, r.type, r.revision_note].join(' ').toLowerCase();
            return toks.every(t => hay.includes(t));
          });
        }
        list.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''));
        return { requests: list, counts };
      },
      async getCgRequest(id) {
        const d = db(); const me = d.session;
        if (!me || !hasPermLocal(me, 'cg.view')) throw new ApiError('CG 의뢰 보기 권한이 없습니다.', 403);
        const r = (d.cg_requests || []).find(x => x.id === id);
        if (!r) throw new ApiError('CG 의뢰를 찾을 수 없습니다.', 404);
        return r;
      },
      async createCgRequest(data) {
        const d = db(); const me = d.session;
        if (!me || !hasPermLocal(me, 'cg.create')) throw new ApiError('CG 작업을 의뢰할 권한이 없습니다.', 403);
        d.cg_requests = d.cg_requests || [];
        const art = data.article_id ? d.articles.find(x => x.id === data.article_id) : null;
        if (data.article_id && !art) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        const title = String(data.title || '').trim().slice(0, 200) || (art ? art.title : '');
        if (!title) throw new ApiError('의뢰 제목을 입력해 주세요.', 422);
        const type = CG_TYPES_L.includes(data.type) ? data.type : '기타';
        const newsId = String(data.news_id || '');
        const newsName = (d.programs.find(x => x.id === newsId) || {}).name || '';
        const airDate = String(data.air_date || (art ? art.air_date : '') || '');
        const at = nowISO();
        const cg = {
          id: nowNotif('cg_'), article_id: art ? art.id : '', article_title: art ? art.title : '',
          title, type, body: String(data.body || '').trim().slice(0, 5000),
          items: cleanCgItemsL(data.items),
          attachments: cleanAttsLocal(d, data.attachments, ATT_MAX_COUNT),
          air_date: airDate, news_id: newsId, news_name: newsName,
          deadline: String(data.deadline || '').replace('T', ' ').slice(0, 16),
          requester: String(data.requester || me.name || '').slice(0, 40), requester_id: me.id,
          assignee: String(data.assignee || '').trim().slice(0, 40),
          news_pd: String(data.news_pd || '').trim().slice(0, 40) || cuePdName(d, airDate, newsId),
          status: '요청', result_note: '', result_files: [], created_at: at, updated_at: at, rev: 1,
          revision_note: '', revision_log: [],
          status_history: [{ status: '요청', at, by: me.name || '' }],
          completed_at: '', completed_by: '', confirmed_at: '', confirmed_by: '',
        };
        d.cg_requests.unshift(cg);
        notifyCg(d, cg, 'cg_requested', me, 'CG 작업을 새로 의뢰했습니다');
        save(d); return cg;
      },
      async updateCgRequest(id, patch) {
        const d = db(); const me = d.session; patch = patch || {};
        const cg = (d.cg_requests || []).find(x => x.id === id);
        if (!cg) throw new ApiError('CG 의뢰를 찾을 수 없습니다.', 404);
        const isManager = hasPermLocal(me, 'cg.manage'), isWorker = hasPermLocal(me, 'cg.work');
        const isOwner = cg.requester_id === me.id || (!cg.requester_id && cg.requester === me.name);
        if (!(isManager || isWorker || (isOwner && hasPermLocal(me, 'cg.create')))) throw new ApiError('이 CG 의뢰를 수정할 권한이 없습니다.', 403);
        const oldStatus = normCgStatusL(cg.status);
        cg.revision_log = cg.revision_log || [];
        let ownerNoteAdded = false;
        if ('revision_note' in patch) {
          const text = String(patch.revision_note || '').trim().slice(0, 2000);
          cg.revision_note = text;
          if (text) {
            const requesterSide = isOwner && !(isManager || isWorker);
            cg.revision_log.push({ id: nowNotif('cgn_'), at: nowISO(), by: me.name || '', by_id: me.id || '',
              role: requesterSide ? 'requester' : 'cg', kind: requesterSide ? 'revision' : 'reply', text });
            if (requesterSide) ownerNoteAdded = true;
          }
        }
        const snapOf = (c) => JSON.stringify({ t: c.title, ty: c.type, b: c.body, d: c.deadline,
          a: (isManager || isWorker) ? '' : c.assignee, ad: c.air_date, n: c.news_id, at: c.attachments });
        const old = snapOf(cg);
        if (isManager || (isOwner && hasPermLocal(me, 'cg.create'))) {
          ['title', 'body', 'assignee', 'news_pd', 'requester'].forEach(k => { if (k in patch) cg[k] = String(patch[k] || '').trim(); });
          if (patch.type && CG_TYPES_L.includes(patch.type)) cg.type = patch.type;
          if ('article_id' in patch) { const a = d.articles.find(x => x.id === patch.article_id); cg.article_id = a ? a.id : ''; cg.article_title = a ? a.title : ''; }
          if ('air_date' in patch) cg.air_date = String(patch.air_date || '');
          if ('news_id' in patch) { cg.news_id = String(patch.news_id || ''); cg.news_name = (d.programs.find(x => x.id === cg.news_id) || {}).name || ''; }
          if ('deadline' in patch) cg.deadline = String(patch.deadline || '').replace('T', ' ').slice(0, 16);
          if ('attachments' in patch) cg.attachments = cleanAttsLocal(d, patch.attachments, ATT_MAX_COUNT);
          if ('items' in patch) cg.items = cleanCgItemsL(patch.items);
        }
        let justCompleted = false, justStarted = false, justConfirmed = false;
        const pushStatus = (st) => {
          cg.status = st; cg.status_history = cg.status_history || [];
          cg.status_history.push({ status: st, at: nowISO(), by: me.name || '' });
          if (st === '완료') { cg.completed_at = nowISO(); cg.completed_by = me.name || ''; justCompleted = true; }
          if (st === '확인') { cg.confirmed_at = nowISO(); cg.confirmed_by = me.name || ''; justConfirmed = true; }
          if (st === '작업중') justStarted = true;
        };
        if (isManager || isWorker) {
          if ('result_note' in patch) cg.result_note = String(patch.result_note || '').trim().slice(0, 2000);
          if ('result_files' in patch) cg.result_files = cleanAttsLocal(d, patch.result_files, ATT_MAX_COUNT);
          if ('assignee' in patch) cg.assignee = String(patch.assignee || '').trim().slice(0, 40);
          if (patch.status) {
            const st = normCgStatusL(patch.status);
            if ((CG_STATUSES_L.includes(patch.status) || CG_LEGACY_STATUS_L[patch.status]) && st !== oldStatus) pushStatus(st);
          }
        }
        const now = snapOf(cg);
        const contentChanged = old !== now || ownerNoteAdded;
        if (contentChanged && oldStatus !== '요청' && ['완료', '확인'].includes(oldStatus) && !(isManager || isWorker)) pushStatus('요청');
        cg.updated_at = nowISO(); cg.rev = (cg.rev || 1) + 1;
        if (contentChanged && cg.status !== '완료') notifyCg(d, cg, 'cg_revision_requested', me, 'CG 작업 내용을 수정해 다시 의뢰했습니다');
        if (justStarted) notifyCg(d, cg, 'cg_started', me, 'CG 작업을 시작했습니다');
        if (justCompleted) notifyCg(d, cg, 'cg_completed', me, 'CG 작업을 완료했습니다');
        if (justConfirmed) notifyCg(d, cg, 'cg_confirmed', me, 'CG 완료를 확인했습니다');
        save(d); return cg;
      },
      async setCgStatus(id, status) {
        const d = db(); const me = d.session;
        if (!CG_STATUSES_L.includes(status) && !CG_LEGACY_STATUS_L[status]) throw new ApiError('상태가 올바르지 않습니다.', 422);
        const next = normCgStatusL(status);
        const cg = (d.cg_requests || []).find(x => x.id === id);
        if (!cg) throw new ApiError('CG 의뢰를 찾을 수 없습니다.', 404);
        const oldStatus = normCgStatusL(cg.status);
        const isOwner = cg.requester_id === me.id || cg.requester === me.name;
        const allowed = hasPermLocal(me, 'cg.manage') || hasPermLocal(me, 'cg.work')
          || (isOwner && (next === '요청' || next === '확인'));
        if (!allowed) throw new ApiError('CG 의뢰 상태를 바꿀 권한이 없습니다.', 403);
        if (next === '확인' && oldStatus !== '완료' && oldStatus !== '확인' && !hasPermLocal(me, 'cg.manage')) {
          throw new ApiError('CG 담당자가 [완료]로 처리한 뒤에 확인할 수 있습니다.', 409, 'not_completed');
        }
        if (cg.status !== next) {
          cg.status = next; cg.status_history = cg.status_history || [];
          cg.status_history.push({ status: next, at: nowISO(), by: me.name || '' });
          cg.updated_at = nowISO(); cg.rev = (cg.rev || 1) + 1;
          if (next === '작업중' && oldStatus !== '작업중') notifyCg(d, cg, 'cg_started', me, 'CG 작업을 시작했습니다');
          if (next === '완료') {
            cg.completed_at = nowISO(); cg.completed_by = me.name || '';
            notifyCg(d, cg, 'cg_completed', me, 'CG 작업을 완료했습니다');
          }
          if (next === '확인') {
            cg.confirmed_at = nowISO(); cg.confirmed_by = me.name || '';
            notifyCg(d, cg, 'cg_confirmed', me, 'CG 완료를 확인했습니다');
          }
          save(d);
        }
        return cg;
      },
      async deleteCgRequest(id) {
        const d = db(); const me = d.session;
        if (!hasPermLocal(me, 'cg.manage')) throw new ApiError('CG 의뢰 삭제는 데스크(관리자)만 할 수 있습니다.', 403);
        d.cg_requests = (d.cg_requests || []).filter(x => x.id !== id); save(d); return { ok: true };
      },

      /* ── v2.1 인앱 알림(로컬 엔진) -------------------------------------- */
      async listNotifications() {
        const d = db(); const me = d.session;
        const items = (d.notifications || []).filter(it => notifVisible(it, me))
          .sort((a, b) => String(b.at || '').localeCompare(String(a.at || '')))
          .map(it => publicNotif(it, me));
        return { notifications: items.slice(0, 100), unread: items.filter(x => !x.read).length };
      },
      async readNotification(id) {
        const d = db(); const me = d.session; const key = me && (me.id || me.name);
        const it = (d.notifications || []).find(x => x.id === id);
        if (!it) throw new ApiError('알림을 찾을 수 없습니다.', 404);
        if (!notifVisible(it, me)) throw new ApiError('이 알림을 볼 권한이 없습니다.', 403);
        it.read_by = it.read_by || []; if (!it.read_by.includes(key)) it.read_by.push(key);
        save(d);
        const items = (d.notifications || []).filter(x => notifVisible(x, me)).map(x => publicNotif(x, me));
        return { ok: true, notification: publicNotif(it, me), unread: items.filter(x => !x.read).length };
      },
      async readAllNotifications() {
        const d = db(); const me = d.session; const key = me && (me.id || me.name);
        (d.notifications || []).forEach(it => {
          if (!notifVisible(it, me)) return;
          it.read_by = it.read_by || []; if (!it.read_by.includes(key)) it.read_by.push(key);
        });
        save(d); return { ok: true, unread: 0 };
      },

      async listCuesheets(date) {
        const d = db();
        return d.cuesheets.filter(c => !date || c.date === date)
          .sort((a, b) => (b.date + b.news_id).localeCompare(a.date + a.news_id))
          .map(c => { normalizeCue(c); return { date: c.date, news_id: c.news_id, news_name: c.news_name, title: c.title,
            status: c.status, locked: c.locked, count: c.items.length, total_duration_sec: c.total_duration_sec,
            total_duration_text: c.total_duration_text, finalized: !!c.finalized, subtitle_count: c.subtitle_count,
            target_sec: c.target_sec, updated_at: c.updated_at }; });
      },
      async getCuesheet(date, news) {
        const d = db(); const c = d.cuesheets.find(x => x.date === date && x.news_id === news);
        if (!c) return null;
        c.news_name = (d.programs.find(p => p.id === news) || {}).name || c.news_name;
        return normalizeCue(c);
      },
      async _cue(date, news, create) {
        const d = db(); let c = d.cuesheets.find(x => x.date === date && x.news_id === news);
        if (!c && create) {
          c = { date, news_id: news, news_name: (d.programs.find(p => p.id === news) || {}).name || news,
                title: '', status: 'draft', locked: false, target_sec: 0, items: [], created_at: nowISO(), updated_at: nowISO(), rev: 1 };
          d.cuesheets.push(c);
        }
        if (!c) throw new ApiError('해당 뉴스·날짜의 큐시트가 없습니다.', 404);
        return c;
      },
      async saveCuesheet(date, news, patch) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다. 잠금을 먼저 해제하세요.', 409);
        if (patch.title !== undefined) c.title = patch.title;
        if (patch.target_sec !== undefined) c.target_sec = Number(patch.target_sec) || 0;
        if (patch.youtube_url !== undefined) {
          const rawYt = String(patch.youtube_url || '').trim();
          if (rawYt && !ytSafeUrlLocal(rawYt)) throw new ApiError('유튜브(youtube.com · youtu.be) 영상 주소만 넣을 수 있습니다.', 422);
          c.youtube_url = rawYt ? ytSafeUrlLocal(rawYt) : '';
        }
        if (patch.items) {
          c.items = patch.items.map(raw => {
            const a = d.articles.find(x => x.id === raw.article_id);
            const base = (c.items || []).find(i => i.id === raw.id) || {};
            if (!a) {
              // 기사가 없는 항목은 비기사 아이템(타이틀·CM·단신)일 때만 남긴다
              if (!raw.article_id && String(raw.title || '').trim()) {
                const type = CUSTOM_TYPES.includes(raw.type) ? raw.type : (base.type || '타이틀');
                return { id: base.id || uid('it_'), article_id: '', title: String(raw.title).slice(0, 120), type,
                         author: raw.author || base.author || '', duration_sec: Number(raw.duration_sec || base.duration_sec || 0),
                         status: ITEM_STATUS.includes(raw.status) ? raw.status : (base.status || '대기'),
                         breaking: raw.breaking !== undefined ? !!raw.breaking : !!base.breaking, note: raw.note || base.note || '',
                         anchor: raw.anchor !== undefined ? String(raw.anchor || '').slice(0, 20000) : (base.anchor || ''),
                         body: raw.body !== undefined ? String(raw.body || '').slice(0, 60000) : (base.body || ''),
                         read: READ_LABELS.hasOwnProperty(raw.read) ? raw.read : base.read,
                         audio: AUDIO_TEXT.hasOwnProperty(raw.audio) ? raw.audio : base.audio,
                         prompter: raw.prompter !== undefined ? !!raw.prompter : base.prompter,
                         slate: raw.slate !== undefined ? String(raw.slate || '').slice(0, 6) : base.slate,
                        evcr_clip: cleanCueClip(raw.evcr_clip !== undefined ? raw.evcr_clip : base.evcr_clip),
                         fmt: raw.fmt !== undefined ? raw.fmt : (base.fmt || ''), placeholder: !!(raw.placeholder !== undefined ? raw.placeholder : base.placeholder),
                         skipped: raw.skipped !== undefined ? !!raw.skipped : !!base.skipped,
                         youtube_url: ytSafeUrlLocal(raw.youtube_url !== undefined ? raw.youtube_url : base.youtube_url) };
              }
              return null;
            }
            return { id: base.id || uid('it_'), article_id: a.id, title: a.title, type: a.type, author: a.author,
                     duration_sec: a.duration_sec, status: ITEM_STATUS.includes(raw.status) ? raw.status : '대기',
                     breaking: raw.breaking !== undefined ? !!raw.breaking : !!base.breaking, note: raw.note || '',
                     subtitles: cleanSubtitles(a.subtitles), embargo_at: a.embargo_at || '', clip_id: a.clip_id || '',
                     anchor: a.anchor || '', body: a.body || '', article_rev: Number(a.rev) || 0,
                     article_updated_at: a.updated_at || '', article_breaking: !!a.breaking,
                     read: READ_LABELS.hasOwnProperty(raw.read) ? raw.read : base.read,
                     audio: AUDIO_TEXT.hasOwnProperty(raw.audio) ? raw.audio : base.audio,
                     prompter: raw.prompter !== undefined ? !!raw.prompter : base.prompter,
                     evcr_clip: cleanCueClip(raw.evcr_clip !== undefined ? raw.evcr_clip : base.evcr_clip),
                     slate: raw.slate !== undefined ? String(raw.slate || '').slice(0, 6) : base.slate,
                     skipped: raw.skipped !== undefined ? !!raw.skipped : !!base.skipped,
                     youtube_url: ytSafeUrlLocal(raw.youtube_url !== undefined ? raw.youtube_url : base.youtube_url) };
          }).filter(Boolean);
        }
        c.status = 'draft'; c.locked = false; c.updated_at = nowISO(); c.rev++;
        save(d); return normalizeCue(c);
      },
      async addCueItem(date, news, articleId, position) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다.', 409);
        if (c.items.some(i => i.article_id === articleId)) throw new ApiError('이미 담긴 기사입니다.', 409);
        const a = d.articles.find(x => x.id === articleId);
        const item = { id: uid('it_'), article_id: a.id, title: a.title, type: a.type, author: a.author,
                       duration_sec: a.duration_sec, status: '대기', breaking: !!a.breaking, note: '',
                       subtitles: cleanSubtitles(a.subtitles), embargo_at: a.embargo_at || '', clip_id: a.clip_id || '',
                       anchor: a.anchor || '', body: a.body || '', article_rev: Number(a.rev) || 0,
                       article_updated_at: a.updated_at || '', article_breaking: !!a.breaking };
        // v2.1.4 — 드래그로 놓은 위치(position)에 끼워 넣는다. 없으면 맨 끝.
        if (position !== undefined && position !== null && /^\d+$/.test(String(position))) {
          c.items.splice(Math.max(0, Math.min(c.items.length, Number(position))), 0, item);
        } else {
          c.items.push(item);
        }
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      /* v2.2 — 여러 기사를 한 번에 순서대로 편성 */
      async addCueItems(date, news, articleIds, position) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다.', 409);
        const newItems = [];
        (articleIds || []).forEach(aid => {
          if (c.items.some(i => i.article_id === aid) || newItems.some(i => i.article_id === aid)) return;
          const a = d.articles.find(x => x.id === aid); if (!a) return;
          newItems.push({ id: uid('it_'), article_id: a.id, title: a.title, type: a.type, author: a.author,
            duration_sec: a.duration_sec, status: '대기', breaking: !!a.breaking, note: '',
            subtitles: cleanSubtitles(a.subtitles), embargo_at: a.embargo_at || '', clip_id: a.clip_id || '',
            anchor: a.anchor || '', body: a.body || '', article_rev: Number(a.rev) || 0,
            article_updated_at: a.updated_at || '', article_breaking: !!a.breaking });
        });
        if (!newItems.length) throw new ApiError('이미 담긴 기사입니다.', 409);
        let pos = c.items.length;
        if (position !== undefined && position !== null && /^\d+$/.test(String(position))) {
          pos = Math.max(0, Math.min(c.items.length, Number(position)));
        }
        c.items.splice(pos, 0, ...newItems);
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async removeCueItem(date, news, itemId) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다.', 409);
        c.items = c.items.filter(i => i.id !== itemId); c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async moveCueItem(date, news, itemId, direction) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다.', 409);
        const i = c.items.findIndex(x => x.id === itemId); const j = direction === 'up' ? i - 1 : i + 1;
        if (i >= 0 && j >= 0 && j < c.items.length) { const t = c.items[i]; c.items[i] = c.items[j]; c.items[j] = t; }
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueItemStatus(date, news, itemId, status) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId); if (it) it.status = status;
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueRead(date, news, itemId, read) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId);
        if (it) it.read = Object.prototype.hasOwnProperty.call(READ_LABELS, read) ? read : '';
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueMarks(date, news, itemId, patch) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId);
        if (!it) throw new ApiError('큐시트 항목을 찾을 수 없습니다.', 404);
        if (patch.read !== undefined && Object.prototype.hasOwnProperty.call(READ_LABELS, patch.read)) it.read = patch.read;
        if (patch.audio !== undefined && Object.prototype.hasOwnProperty.call(AUDIO_TEXT, patch.audio)) it.audio = patch.audio;
        if (patch.prompter !== undefined) it.prompter = !!patch.prompter;
        if (patch.slate !== undefined) it.slate = String(patch.slate || '').slice(0, 6);
        if (patch.symbols !== undefined) it.symbols = Array.isArray(patch.symbols) ? patch.symbols.slice(0, 12).map(k => String(k).slice(0, 20)) : [];
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueEvcrClip(date, news, itemId, clip) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다.', 409);
        const it = c.items.find(x => x.id === itemId);
        if (!it) throw new ApiError('큐시트 항목을 찾을 수 없습니다.', 404);
        it.evcr_clip = cleanCueClip(clip);
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async evcrClips() {
        return { ok: false, status: 'unconfigured', server_url: '', clips: [], count: 0, cached: false, fetched_at: '',
                 message: '정적(데모) 모드에서는 E-VCR 서버에 연결할 수 없습니다. 수동 클립명 입력을 쓰세요.' };
      },
      async cuePresets() {
        return { presets: PRESETS,
                 read: Object.keys(READ_LABELS).map(k => ({ value: k, label: READ_LABELS[k], short: READ_SHORT[k] })),
                 audio: Object.keys(AUDIO_TEXT).map(k => ({ value: k, label: AUDIO_LABELS[k], text: AUDIO_TEXT[k] })) };
      },
      async crewPresets() {
        const d = db(); return (d.settings && Array.isArray(d.settings.crew_presets)) ? d.settings.crew_presets : [];
      },
      async saveCrewPresets(presets) {
        mustAdmin(); const d = db();
        d.settings = d.settings || {};
        d.settings.crew_presets = Array.isArray(presets) ? presets : [];
        save(d); return d.settings.crew_presets;
      },
      async sendCue(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (!c.items.length) throw new ApiError('보낼 항목이 없는 빈 큐시트입니다. 먼저 큐시트를 작성하세요.', 422);
        c.sent_at = nowISO(); c.sent_by = d.session.name || ''; c.sent_dir = ''; c.sent_files = [];
        c.updated_at = nowISO(); c.rev++; save(d);
        return { cuesheet: normalizeCue(c), dir: '', files: [] };
      },
      async cloneCue(date, news, data) {
        mustAdmin(); const d = db(); data = data || {};
        const target = await this._cue(date, news, true);
        if (target.locked || target.status === 'confirmed') throw new ApiError('확정·잠금된 큐시트입니다. 먼저 잠금을 해제하세요.', 409);
        const src = d.cuesheets.find(c => c.date === data.from_date && c.news_id === data.from_news);
        if (!src) throw new ApiError('선택한 날짜·프로그램의 원본 큐시트가 없습니다.', 404);
        const articlesOnly = data.articles_only !== false;
        const mode = data.mode === 'replace' ? 'replace' : 'append';
        const curIds = new Set(target.items.map(x => x.article_id).filter(Boolean));
        const cands = (src.items || []).filter(it => !it.placeholder && (articlesOnly ? !!it.article_id : true));
        if (!cands.length) throw new ApiError(articlesOnly ? '원본 큐시트에 복사할 기사가 없습니다.' : '원본 큐시트에 복사할 항목이 없습니다.', 422);
        const out = []; let skipped = 0; const seen = new Set();
        cands.forEach(it => {
          if (it.article_id) {
            if ((mode === 'append' && curIds.has(it.article_id)) || seen.has(it.article_id)) { skipped++; return; }
            seen.add(it.article_id);
            const a = d.articles.find(x => x.id === it.article_id);
            if (!a) { skipped++; return; }
            out.push({ ...articleSnap(a), id: uid('it_'), article_id: a.id, type: a.type || it.type, status: '대기',
                       breaking: false, skipped: false, float: false, note: '', evcr_clip: null });
          } else {
            out.push({ ...JSON.parse(JSON.stringify(it)), id: uid('it_'), article_id: '', custom: true, status: '대기',
                       breaking: false, skipped: false, float: false, evcr_clip: null });
          }
        });
        if (!out.length) throw new ApiError('이미 현재 큐시트에 같은 기사가 모두 편성되어 있습니다.', 409);
        target.items = mode === 'replace' ? out : target.items.concat(out);
        target.updated_at = nowISO(); target.rev++; save(d);
        return { cuesheet: normalizeCue(target), copied: out.length, skipped,
                 source: { date: src.date, news_id: src.news_id, news_name: src.news_name || '', articles_only: articlesOnly, mode } };
      },
      async toggleCueBreaking(date, news, itemId) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId); if (it) it.breaking = !it.breaking;
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async breakingCue(date, news, payload) {
        mustAdmin(); const d = db();
        let c = d.cuesheets.find(x => x.date === date && x.news_id === news);
        if (!c) {
          c = { date, news_id: news, news_name: (d.programs.find(p => p.id === news) || {}).name || news,
                title: '', status: 'draft', locked: false, target_sec: 0, items: [], created_at: nowISO(), updated_at: nowISO(), rev: 1 };
          d.cuesheets.push(c);
        }
        const p = payload || {}; const action = String(p.action || 'insert').toLowerCase();
        const items = c.items;
        if (action === 'clear') {
          let last = null;
          if (p.item_id) { const it = items.find(x => x.id === p.item_id); if (it && it.breaking) { it.breaking = false; last = it; } }
          else items.forEach(it => { if (it.breaking) { it.breaking = false; last = it; } });
          if (last) { c.updated_at = nowISO(); c.rev++; c.breaking_event = { action: 'breaking_clear', at: c.updated_at, by: d.session.name, title: last.title, item_id: last.id, rev: c.rev, breaking: false, seq: c.rev + '-' + Date.now() }; save(d); }
          return normalizeCue(c);
        }
        const cps = Number((d.settings && d.settings.read_cps) || 5.5);
        let item = null; let title = ''; const aid = String(p.article_id || '').trim();
        if (aid) {
          const a = d.articles.find(x => x.id === aid); if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
          item = { id: uid('it_'), article_id: a.id, title: a.title, type: a.type, author: a.author,
                   duration_sec: a.duration_sec, status: '대기', breaking: true, note: p.note || '속보',
                   subtitles: cleanSubtitles(a.subtitles), embargo_at: a.embargo_at || '', clip_id: a.clip_id || '',
                   anchor: a.anchor || '', body: a.body || '', article_rev: Number(a.rev) || 0,
                   article_updated_at: a.updated_at || '', article_breaking: !!a.breaking,
                   read: READ_LABELS.hasOwnProperty(p.read) ? p.read : (a.read || 'male'), audio: 'a', fmt: '앵커리드', prompter: true };
          title = item.title;
        } else {
          title = String(p.title || '').trim().slice(0, 120);
          const anchor = String(p.anchor || p.script || '').trim().slice(0, 20000);
          const body = String(p.body || '').trim().slice(0, 60000);
          if (!title) throw new ApiError('속보 제목을 입력해 주세요.', 422);
          if (!anchor && !body) throw new ApiError('속보 앵커 멘트를 입력해 주세요.', 422);
          const chars = (anchor + body).replace(/\s/g, '').length;
          const dur = Number(p.duration_sec) > 0 ? Number(p.duration_sec) : (chars ? Math.max(1, Math.ceil(chars / cps)) : 15);
          item = { id: uid('it_'), article_id: '', title, type: '기타', author: String(p.author || '속보').slice(0, 40),
                   duration_sec: dur, status: '대기', breaking: true, note: String(p.note || '속보').slice(0, 300),
                   anchor, body, subtitles: [], embargo_at: '', clip_id: '', read: READ_LABELS.hasOwnProperty(p.read) ? p.read : 'male',
                   audio: 'a', fmt: '앵커리드', prompter: true };
        }
        if (action === 'replace') {
          const tid = String(p.replace_item_id || p.item_id || '').trim();
          const target = items.find(x => x.id === tid);
          if (!target) throw new ApiError('교체할 큐시트 항목을 찾을 수 없습니다.', 404);
          if (aid) { for (let i = items.length - 1; i >= 0; i--) if (items[i] !== target && items[i].article_id === aid) items.splice(i, 1); }
          const idx = items.indexOf(target);
          if (ITEM_STATUS.includes(target.status)) item.status = target.status;
          items[idx] = item;
        } else {
          if (aid) { for (let i = items.length - 1; i >= 0; i--) if (items[i].article_id === aid) items.splice(i, 1); }
          let pos = Number(p.position); if (!Number.isFinite(pos)) pos = 0;
          pos = Math.max(0, Math.min(items.length, pos));
          items.splice(pos, 0, item);
        }
        c.updated_at = nowISO(); c.rev++;
        c.breaking_event = { action: action === 'replace' ? 'breaking_replace' : 'breaking_insert', at: c.updated_at,
                             by: d.session.name, title, item_id: item.id, rev: c.rev, breaking: true, seq: c.rev + '-' + Date.now() };
        save(d); return normalizeCue(c);
      },
      async confirmCue(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (!c.items.length) throw new ApiError('빈 큐시트는 확정할 수 없습니다.', 422);
        c.status = 'confirmed'; c.locked = true; c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async unlockCue(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        c.status = 'draft'; c.locked = false; c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async completeCue(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (!c.items.length) throw new ApiError('빈 큐시트는 방송 완료로 확정할 수 없습니다.', 422);
        c.finalized = true; c.finalized_at = nowISO(); c.finalized_by = d.session.name;
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async cancelCompleteCue(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        c.finalized = false; c.finalized_at = ''; c.finalized_by = '';
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async deleteCuesheet(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, false);
        if (c.locked) throw new ApiError('확정된 큐시트는 삭제할 수 없습니다.', 409);
        d.cuesheets = d.cuesheets.filter(x => !(x.date === date && x.news_id === news)); save(d);
      },
      async cueScript(date, news) {
        const d = db(); const c = await this._cue(date, news, false); normalizeCue(c);
        const items = c.items.map(it => {
          const hasRef = !!it.article_id;
          const a = hasRef ? (d.articles.find(x => x.id === it.article_id) || null) : null;
          const missing = hasRef && !a;
          const art = a || {};
          const subs = it.custom ? [] : (a ? cleanSubtitles(art.subtitles) : []);
          const dur = it.duration_sec;
          return { ...it, item_id: it.id, article_id: it.article_id || '',
                   title: a ? art.title : it.title, type: a ? art.type : it.type,
                   badge: it.custom ? '–' : (BADGE[a ? art.type : it.type] || '–'),
                   author: a ? (art.author || '') : (it.author || ''),
                   duration_sec: dur, duration_text: mmss(dur),
                   clip_id: a ? (art.clip_id || it.clip_id || '') : (missing ? (it.clip_id || '') : (it.clip_id || '')),
                   anchor: a ? (art.anchor || '') : (missing ? '' : (it.anchor || '')),
                   body: a ? (art.body || '') : (missing ? '' : (it.body || '')),
                   subtitles: subs, subtitle_count: subs.length,
                   embargo_at: a ? (art.embargo_at || '') : (missing ? '' : (it.embargo_at || '')),
                   article_status: a ? (art.status || 'draft') : '',
                   article_status_label: a ? (STATUS_LABEL[art.status || 'draft'] || '') : '',
                   article_missing: missing, article_rev: a ? (Number(art.rev) || 0) : 0,
                   article_updated_at: a ? (art.updated_at || '') : '',
                   read: it.read || '', read_label: READ_LABELS[it.read || ''], read_short: READ_SHORT[it.read || ''],
                   audio: it.audio || '', audio_text: AUDIO_TEXT[it.audio || ''],
                   video_anchor: READ_ANCHOR[it.read || ''] || '', video_vcr: /vcr/.test(it.read || ''),
                   prompter: !!it.prompter, slate: it.slate || '',
                   start_text: mmss(it.start_offset), breaking: !!it.breaking };
        });
        return { date: c.date, news_id: c.news_id, news_name: c.news_name, title: c.title,
                 status: c.status, locked: c.locked, channel: d.settings.channel_title, staff: c.staff || {},
                 total_duration_sec: c.total_duration_sec, total_duration_text: c.total_duration_text,
                 used_duration_sec: c.used_duration_sec, used_duration_text: c.used_duration_text,
                 article_count: c.article_count, custom_count: c.custom_count, subtitle_count: c.subtitle_count,
                 finalized: !!c.finalized, finalized_at: c.finalized_at || '', finalized_by: c.finalized_by || '',
                 target_sec: c.target_sec, target_text: c.target_text, diff_sec: c.diff_sec,
                 diff_text: c.diff_text, diff_state: c.diff_state,
                 breaking_count: c.breaking_count || 0, has_breaking: !!c.has_breaking,
                 breaking_items: c.breaking_items || [], breaking_event: c.breaking_event || {},
                 read_cps: c.read_cps, read_cpm: c.read_cpm, est_read_sec: c.est_read_sec || 0,
                 est_read_text: c.est_read_text || '00:00', back_timing: c.back_timing || null, items,
                 updated_at: c.updated_at, rev: c.rev || 1, content_sig: contentSig(items) };
      },
      async exportToFolder() { throw new ApiError('데모 모드에서는 다운로드만 됩니다. PC 서버에서 폴더 내보내기를 쓰세요.', 400); },
      async exportDownload(date, news, fmt) {
        const script = await this.cueScript(date, news);
        const doc = { channel: script.channel, date: script.date, news_id: script.news_id, news_name: script.news_name,
                      title: script.title, status: script.status, locked: script.locked,
                      air_time: script.air_time || '', board: script.board || 90,
                      finalized: script.finalized, sony_body: true,
                      total_duration_sec: script.total_duration_sec, generated_at: nowISO(), items: script.items };
        const text = renderExport(doc, fmt);
        let name = `cuesheet_${date}_${news}.${fmt === 'maxnine' || fmt === 'sony' ? 'xml' : (fmt === 'evcr' ? 'json' : fmt)}`;
        if (fmt === 'maxnine') {
          const d8 = String(date || '').replace(/-/g, '');
          const air = String(doc.air_time || '').replace(/\D/g, '').padEnd(4, '0').slice(0, 4);
          name = `${doc.news_name || '뉴스'}_${d8}_${air}_90.xml`;
        } else if (fmt === 'sony') {
          name = `${String(date || '').replace(/-/g, '')}_${doc.news_name || '뉴스'}_cuesheet.xml`;
        } else if (fmt === 'evcr') {
          name = `evcr_playlist_${String(date || '').replace(/-/g, '')}_${news}.json`;
        }
        downloadBlob(new Blob([text], { type: mimeFor(fmt) }), name, mimeFor(fmt));
      },

      /* ── 기획 보드·취재 배차 ── */
      async _plan(date, create) {
        const d = db(); d.plans = d.plans || [];
        let p = d.plans.find(x => x.date === date);
        if (!p && create) {
          p = { id: date, date, issues: [], dispatch: [], note: '', created_at: nowISO(), updated_at: nowISO(), rev: 1 };
          d.plans.push(p);
        }
        if (!p) throw new ApiError('해당 날짜의 기획 보드가 없습니다.', 404);
        return p;
      },
      _planNorm(p) {
        p.issues = (p.issues || []).slice().sort((a, b) => (a.created_at || '').localeCompare(b.created_at || ''))
          .map((it, i) => ({ ...it, order: i + 1, priority: it.priority || '보통', status: it.status || '아이디어' }));
        p.dispatch = (p.dispatch || []).slice().sort((a, b) => (a.time || '99:99').localeCompare(b.time || '99:99'))
          .map((it, i) => ({ ...it, order: i + 1, status: it.status || '예정' }));
        p.issue_count = p.issues.length; p.dispatch_count = p.dispatch.length;
        p.planned_count = p.issues.filter(i => i.article_id).length;
        return p;
      },
      async getPlan(date) {
        const d = db(); const p = await this._plan(date, false).catch(() => null);
        if (p) return this._planNorm(p);
        return this._planNorm({ date, issues: [], dispatch: [], note: '', updated_at: nowISO(), rev: 0 });
      },
      async addPlanIssue(date, data) {
        const d = db(); const p = await this._plan(date, true);
        if (!String(data.title || '').trim()) throw new ApiError('기획 아이템 제목을 입력해 주세요.', 422);
        p.issues.push({ id: uid('is_'), title: String(data.title).trim().slice(0, 160), note: data.note || '',
          reporter: (data.reporter || d.session.name || '').slice(0, 40), priority: data.priority || '보통',
          status: data.status || '아이디어', article_id: '', author_id: d.session.id,
          created_at: nowISO(), updated_at: nowISO() });
        p.updated_at = nowISO(); p.rev = (p.rev || 0) + 1; save(d); return this._planNorm(p);
      },
      async updatePlanIssue(date, id, patch) {
        const d = db(); const p = await this._plan(date, true);
        const it = p.issues.find(x => x.id === id);
        if (!it) throw new ApiError('기획 아이템을 찾을 수 없습니다.', 404);
        if (d.session.role !== 'admin' && it.author_id !== d.session.id) throw new ApiError('본인이 올린 기획 아이템만 고칠 수 있습니다.', 403);
        ['title', 'note', 'reporter', 'priority', 'status'].forEach(k => { if (patch[k] !== undefined) it[k] = patch[k]; });
        it.updated_at = nowISO(); p.updated_at = nowISO(); p.rev++; save(d); return this._planNorm(p);
      },
      async deletePlanIssue(date, id) {
        const d = db(); const p = await this._plan(date, true);
        const it = p.issues.find(x => x.id === id);
        if (!it) throw new ApiError('기획 아이템을 찾을 수 없습니다.', 404);
        if (d.session.role !== 'admin' && it.author_id !== d.session.id) throw new ApiError('본인이 올린 기획 아이템만 지울 수 있습니다.', 403);
        p.issues = p.issues.filter(x => x.id !== id); p.updated_at = nowISO(); p.rev++; save(d); return this._planNorm(p);
      },
      async planIssueToArticle(date, id) {
        const p = await this._plan(date, true);
        const it = p.issues.find(x => x.id === id);
        if (!it) throw new ApiError('기획 아이템을 찾을 수 없습니다.', 404);
        if (it.article_id) throw new ApiError('이미 기사로 전환한 아이템입니다.', 409);
        const a = await this.createArticle({ title: it.title, type: '리포트', air_date: date, keywords: ['기획'],
                                             memo: it.note || '', anchor: '', body: '' });
        it.article_id = a.id; it.status = '기사화'; it.updated_at = nowISO();
        const d = db(); p.updated_at = nowISO(); p.rev++; save(d);
        return { article: a, plan: this._planNorm(p) };
      },
      async addDispatch(date, data) {
        mustAdmin(); const d = db(); const p = await this._plan(date, true);
        p.dispatch.push({ id: uid('dp_'), time: data.time || '', reporter: data.reporter || '',
          vehicle: data.vehicle || '', destination: data.destination || '', purpose: data.purpose || '',
          status: data.status || '예정', note: data.note || '' });
        p.updated_at = nowISO(); p.rev++; save(d); return this._planNorm(p);
      },
      async updateDispatch(date, id, patch) {
        mustAdmin(); const d = db(); const p = await this._plan(date, true);
        const it = p.dispatch.find(x => x.id === id);
        if (!it) throw new ApiError('배차 항목을 찾을 수 없습니다.', 404);
        ['time', 'reporter', 'vehicle', 'destination', 'purpose', 'status', 'note'].forEach(k => { if (patch[k] !== undefined) it[k] = patch[k]; });
        p.updated_at = nowISO(); p.rev++; save(d); return this._planNorm(p);
      },
      async deleteDispatch(date, id) {
        mustAdmin(); const d = db(); const p = await this._plan(date, true);
        p.dispatch = p.dispatch.filter(x => x.id !== id); p.updated_at = nowISO(); p.rev++; save(d); return this._planNorm(p);
      },

      async listNotices() {
        const d = db();
        return d.notices.slice().sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || (b.updated_at || '').localeCompare(a.updated_at || ''));
      },
      async createNotice(data) {
        const d = db(); const n = { id: uid('n_'), title: data.title, body: data.body, pinned: !!data.pinned,
          author: d.session.name, author_id: d.session.id, created_at: nowISO(), updated_at: nowISO(), rev: 1 };
        d.notices.unshift(n); save(d); return n;
      },
      async updateNotice(id, data) {
        const d = db(); const n = d.notices.find(x => x.id === id);
        if (!n) throw new ApiError('공지를 찾을 수 없습니다.', 404);
        if (d.session.role !== 'admin' && n.author_id !== d.session.id) throw new ApiError('본인 공지만 수정할 수 있습니다.', 403);
        Object.assign(n, data); n.updated_at = nowISO(); n.rev++; save(d); return n;
      },
      async deleteNotice(id) {
        const d = db(); const n = d.notices.find(x => x.id === id);
        if (!n) throw new ApiError('공지를 찾을 수 없습니다.', 404);
        if (d.session.role !== 'admin' && n.author_id !== d.session.id) throw new ApiError('본인 공지만 삭제할 수 있습니다.', 403);
        d.notices = d.notices.filter(x => x.id !== id); save(d);
      },
      async getSettings() {
        mustAdmin(); const d = db();
        return { ...d.settings, public: d.settings, lan: { local_url: location.href, lan_urls: [], primary_lan_url: null }, admin: null };
      },
      async saveSettings(patch) { mustAdmin(); const d = db(); Object.assign(d.settings, patch); save(d); return d.settings; },
      async testDir() { throw new ApiError('데모에서는 폴더를 확인할 수 없습니다.', 400); },
      async listUsers() {
        mustAdmin(); const d = db();
        return d.users.map(u => ({ ...u, pin: undefined, pin_hash: undefined, pin_salt: undefined }));
      },
      async createUser(data) {
        mustAdmin(); const d = db();
        if (!/^\d{4}$/.test(data.pin || '')) throw new ApiError('PIN은 4자리입니다.', 422);
        if (d.users.some(u => u.name === data.name)) throw new ApiError('이미 있는 이름입니다.', 409);
        const role = ['admin', 'desk', 'reporter', 'editor', 'cg', 'anchor', 'viewer'].includes(data.role) ? data.role : 'reporter';
        const u = { id: uid('u_'), name: data.name, role, active: true,
                    created_at: nowISO(), ...(await PIN.fields(String(data.pin))) };
        d.users.push(u); save(d); return { ...u, pin: undefined, pin_hash: undefined, pin_salt: undefined };
      },
      async updateUser(id, patch) {
        mustAdmin(); const d = db(); const u = d.users.find(x => x.id === id);
        if (!u) throw new ApiError('사용자를 찾을 수 없습니다.', 404);
        if (patch.pin) Object.assign(u, await PIN.fields(String(patch.pin)));
        if (patch.active !== undefined) u.active = !!patch.active;
        if (['admin', 'desk', 'reporter', 'editor', 'cg', 'anchor', 'viewer'].includes(patch.role)) u.role = patch.role;
        save(d); return { ...u, pin: undefined, pin_hash: undefined, pin_salt: undefined };
      },
      async deleteUser(id) { mustAdmin(); const d = db(); d.users = d.users.filter(x => x.id !== id); save(d); },
      async getBranding() { return db().branding; },
      async setBranding(data, name) { mustAdmin(); const d = db(); d.branding = { logo_data: data, logo_name: name, updated_at: nowISO(), rev: (d.branding.rev || 0) + 1 }; save(d); return d.branding; },
      async clearBranding() { mustAdmin(); const d = db(); d.branding = { logo_data: '', logo_name: '', updated_at: nowISO(), rev: 0 }; save(d); },
      async cloudInfo() {
        return { configured: false, mode: api.mode, url: '', sync_mode: '', sync: { last_sync: null } };
      },
      async cloudConfigure() { throw new ApiError('이 화면에서는 클라우드 주소를 저장할 수 없습니다. PC 서버 설정에서 하세요.', 400); },
      async cloudSyncNow() { throw new ApiError('클라우드에 연결되어 있지 않습니다.', 400); },
      async cloudDisconnect() { throw new ApiError('클라우드에 연결되어 있지 않습니다.', 400); },
      async driveStatus() { const d = db(); return { drive: d.settings.drive, sync: { last_sync: null }, mode: api.mode }; },
      async driveConnect() { throw new ApiError('데모 모드에서는 구글 연결을 쓸 수 없습니다. PC 서버에서 연결하세요.', 400); },
      async driveSync() { throw new ApiError('데모 모드에서는 동기화할 드라이브가 없습니다.', 400); },
      async driveDisconnect() { throw new ApiError('데모 모드입니다.', 400); },
      async checkUpdate() { return { current: opts.version || '2.2.5', latest: opts.version || '2.2.5', update_available: false, demo: true }; },
      async applyUpdate() { throw new ApiError('데모 모드에서는 업데이트할 수 없습니다.', 400); },
      async startupState() { return { supported: false, enabled: false, command: '' }; },
      async setStartup() { throw new ApiError('서버로 실행할 때만 설정할 수 있습니다.', 400); },
      async shutdownServer() { throw new ApiError('서버로 실행할 때만 종료할 수 있습니다.', 400); },
      async openAppWindow() { throw new ApiError('PC 실행기로 켜야 창을 열 수 있습니다.', 400); },
      /* v2.0 로컬(데모·클라우드) 스텁 */
      async archiveSearch(params) {
        const all = await api.listArticles({ q: (params || {}).q || '' });
        return all.filter(a => (!params || !params.date_from || (a.air_date || '') >= params.date_from)
          && (!params || !params.date_to || (a.air_date || '') <= params.date_to));
      },
      async copyArticle(id) {
        const a = await api.getArticle(id);
        return api.createArticle({ title: a.title, type: a.type, air_date: today(), clip_id: a.clip_id || '',
          keywords: a.keywords || [], anchor: a.anchor || '', body: a.body || '', subtitles: a.subtitles || [],
          memo: a.memo || '', outputs: a.outputs || {} });
      },
      async listRevisions() { return []; },
      async getRevision() { throw new ApiError('이력이 없습니다.', 404); },
      async restoreRevision() { throw new ApiError('되돌릴 이력이 없습니다.', 400); },
      async icons() {
        const d = db(); const custom = d.customIcons || [];
        if (window.NDIcons) {
          const builtin = NDIcons.icons.map(i => ({ ...i, custom: false, svg: NDIcons.badgeSvg(i, { size: 38 }) }));
          return { groups: NDIcons.groups, icons: builtin.concat(custom) };
        }
        return { groups: [], icons: custom };
      },
      async saveIcon(data) { mustAdmin(); const d = db(); d.customIcons = d.customIcons || [];
        const g = window.NDIcons ? NDIcons.groupByKey[data.group] : { color: '#2563eb', name: '' };
        const row = { ...data, custom: true, group_name: g.name, color: data.color || g.color,
          created_at: nowISO(), updated_by: (d.session || {}).name || '관리자' };
        d.customIcons = d.customIcons.filter(x => x.key !== row.key).concat([row]); save(d); return row; },
      async deleteIcon(key) { mustAdmin(); const d = db(); d.customIcons = (d.customIcons || []).filter(x => x.key !== key); save(d); },
      async listRoles() { return { roles: [
        { key: 'admin', label: '관리자', desc: '모든 권한' }, { key: 'desk', label: '데스크', desc: '기사 승인·큐시트 편성·송출 확정' },
        { key: 'reporter', label: '기자', desc: '기사 작성·송고' }, { key: 'editor', label: '편집/송출', desc: '큐시트 PDF·XML 내보내기' },
        { key: 'cg', label: 'CG 담당', desc: 'CG 작업 의뢰 처리·시작/완료' },
        { key: 'anchor', label: '앵커/PD', desc: '기사·큐시트 열람' }, { key: 'viewer', label: '보기 전용', desc: '큐시트·기사 읽기' } ] }; },
      async listTemplates() { const d = db(); if (!d.templates) d.templates = [
        { id: 'tpl_report', name: '리포트', category: '기사', type: '리포트', title: '', anchor: '', body: '', subtitles: [], keywords: [], note: '앵커 멘트 → 현장 VCR → 마무리' },
        { id: 'tpl_brief', name: '단신', category: '기사', type: '단신', title: '', anchor: '', body: '', subtitles: [], keywords: [], note: '35초 이내 · 자막 1줄' },
        { id: 'tpl_weather', name: '날씨', category: '기사', type: '단신', title: '내일의 날씨', anchor: '', body: '', subtitles: ['내일 날씨'], keywords: ['날씨'], note: '' } ]; save(d); return d.templates; },
      async saveTemplate(data) { mustAdmin(); const d = db(); d.templates = d.templates || [];
        const tpl = { ...data, id: data.id || uid('tpl_'), updated_at: nowISO() };
        const i = d.templates.findIndex(x => x.id === tpl.id); if (i >= 0) d.templates[i] = tpl; else d.templates.push(tpl); save(d); return tpl; },
      async deleteTemplate(id) { mustAdmin(); const d = db(); d.templates = (d.templates || []).filter(x => x.id !== id); save(d); },
      async inboxList() { const d = db(); return { inbox: d.inbox || [], imap: { enabled: false, host_set: false, user_set: false, password_env: false } }; },
      async addInbox(data) { const d = db(); d.inbox = d.inbox || [];
        const item = { id: uid('in_'), source: data.source || '수동', sender: data.sender || '', title: data.title || '', body: data.body || '', link: data.link || '', received_at: nowISO(), status: '새글', article_id: '', created_at: nowISO(), created_by: (d.session || {}).name || '' };
        d.inbox.unshift(item); save(d); return item; },
      async updateInbox(id, patch) { const d = db(); const it = (d.inbox || []).find(x => x.id === id); if (!it) throw new ApiError('수신함 항목을 찾을 수 없습니다.', 404); Object.assign(it, patch); save(d); return it; },
      async deleteInbox(id) { const d = db(); d.inbox = (d.inbox || []).filter(x => x.id !== id); save(d); },
      async inboxToArticle(id) { const d = db(); const it = (d.inbox || []).find(x => x.id === id); if (!it) throw new ApiError('수신함 항목을 찾을 수 없습니다.', 404);
        const a = await api.createArticle({ title: it.title, type: '리포트', anchor: '', body: it.body, keywords: [it.source || '보도자료'], air_date: today() });
        it.status = '기사화'; it.article_id = a.id; save(d); return { inbox: it, article: a }; },
      async fetchInbox() { throw new ApiError('데모에서는 메일함을 읽을 수 없습니다.', 400); },
      async cacheSync() { return { ok: true, docs: 0 }; },
      async setCueIcons(date, news, itemId, iconsList) { const cue = await api.getCuesheet(date, news); const it = ((cue || {}).items || []).find(x => x.id === itemId); if (it) { it.icons = iconsList; it.icon_badges = iconsList; } return cue; },
      async setCueFlags(date, news, itemId, patch) { mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = (c.items || []).find(x => x.id === itemId);
        if (it) { Object.assign(it, patch); if ('skipped' in patch) it.skipped = !!patch.skipped; }
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c); },
      async applyCueSkeleton(date, news) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if ((c.items || []).length) throw new ApiError('이미 편성된 항목이 있어 기본 틀을 덮어쓰지 않습니다.', 409);
        const SK = window.ND_CUE_SKELETON || null;
        const prof = { news1: { slots: 6, target: 3600, open: 40, close: 25, w: 40, b: 60 },
          news2: { slots: 5, target: 1800, open: 30, close: 20, w: 30, b: 45 },
          news3: { slots: 4, target: 1500, open: 25, close: 20, w: 25, b: 30 },
          news4: { slots: 6, target: 1800, open: 30, close: 25, w: 30, b: 60 } }[news]
          || { slots: 4, target: 1800, open: 25, close: 20, w: 25, b: 30 };
        const reads = ['male_vcr', 'female_vcr', 'both_vcr'];
        const items = [
          { title: '전타이틀', type: '전타이틀', duration_sec: 5, read: 'vcr', audio: 'vcr', icons: ['title'], custom: true },
          { title: '오프닝멘트', type: '기타', duration_sec: prof.open, read: 'male', audio: 'a', icons: ['am', 'head'], fmt: '앵커리드', custom: true },
        ];
        for (let i = 0; i < prof.slots; i++) items.push({ title: '리포트 ' + (i + 1), type: '기타', duration_sec: 0, read: reads[i % 3], audio: 'a_vcr_r', icons: [], fmt: '리포트', placeholder: true, custom: true });
        items.push({ title: '날씨', type: '단신', duration_sec: prof.w, read: 'female', audio: 'a_s', icons: ['chart'], fmt: '단신', custom: true });
        items.push({ title: '브레이크(광고)', type: '브레이크', duration_sec: prof.b, read: 'vcr', audio: 'vcr', icons: ['cm'], break: true, custom: true });
        items.push({ title: '클로징멘트', type: '기타', duration_sec: prof.close, read: 'female', audio: 'a', icons: ['af', 'head'], fmt: '앵커리드', custom: true });
        items.push({ title: '후타이틀', type: '후타이틀', duration_sec: 5, read: 'vcr', audio: 'vcr', icons: ['title'], custom: true });
        c.items = items.map(it => ({ ...it, id: uid('it_'), article_id: '', status: '대기' }));
        if (!c.target_sec) c.target_sec = prof.target;
        c.skeleton_seeded = true; c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueArticle(date, news, itemId, articleId) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        if (c.locked) throw new ApiError('확정된 큐시트입니다.', 409);
        const idx = c.items.findIndex(x => x.id === itemId);
        if (idx < 0) throw new ApiError('큐시트 항목을 찾을 수 없습니다.', 404);
        if (c.items.some(x => x.id !== itemId && x.article_id === articleId)) throw new ApiError('이미 담긴 기사입니다.', 409);
        const a = d.articles.find(x => x.id === articleId);
        if (!a) throw new ApiError('기사를 찾을 수 없습니다.', 404);
        const old = c.items[idx];
        c.items[idx] = { id: old.id, article_id: a.id, title: a.title, type: a.type, author: a.author,
          duration_sec: a.duration_sec, status: old.status || '대기', breaking: !!a.breaking, note: old.note || '',
          subtitles: cleanSubtitles(a.subtitles), embargo_at: a.embargo_at || '', clip_id: a.clip_id || '',
          anchor: a.anchor || '', body: a.body || '', article_rev: Number(a.rev) || 0,
          article_updated_at: a.updated_at || '', article_breaking: !!a.breaking, skipped: !!old.skipped,
          fmt: ['리포트', '단신'].includes(a.type) ? a.type : (old.fmt || ''), placeholder: false };
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueFormat(date, news, itemId, fmt) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId); if (!it) throw new ApiError('큐시트 항목을 찾을 수 없습니다.', 404);
        it.fmt = fmt || '';
        const AUD = { '리포트': 'a_vcr_r', '단신': 'a_s', '스트레이트': 'a_s', '앵커리드': 'a', '전화': 'a', '중계': 'a_vcr', '자막': 'a_s' };
        if (AUD[fmt]) it.audio = AUD[fmt];
        if (!it.article_id && ['리포트', '단신', '스트레이트', '앵커리드', '전화', '중계', '자막'].includes(fmt)) it.type = fmt;
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueMic(date, news, itemId, mic) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId); if (!it) throw new ApiError('큐시트 항목을 찾을 수 없습니다.', 404);
        it.mic = ['on', 'off'].includes(mic) ? mic : '';
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      /* v2.2.4 — 유튜브 다시보기 링크(전체·항목) · 채널 RSS는 PC 서버에서만 직접 가져온다 */
      async setCueYoutube(date, news, url) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const rawYt = String(url || '').trim();
        if (rawYt && !ytSafeUrlLocal(rawYt)) throw new ApiError('유튜브(youtube.com · youtu.be) 영상 주소만 넣을 수 있습니다.', 422);
        c.youtube_url = rawYt ? ytSafeUrlLocal(rawYt) : '';
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async setCueItemYoutube(date, news, itemId, url) {
        mustAdmin(); const d = db(); const c = await this._cue(date, news, true);
        const it = c.items.find(x => x.id === itemId); if (!it) throw new ApiError('큐시트 항목을 찾을 수 없습니다.', 404);
        const rawYt = String(url || '').trim();
        if (rawYt && !ytSafeUrlLocal(rawYt)) throw new ApiError('유튜브(youtube.com · youtu.be) 영상 주소만 넣을 수 있습니다.', 422);
        it.youtube_url = rawYt ? ytSafeUrlLocal(rawYt) : '';
        if (it.article_id) {
          const a = d.articles.find(x => x.id === it.article_id);
          if (a) a.youtube_url = it.youtube_url;
        }
        c.updated_at = nowISO(); c.rev++; save(d); return normalizeCue(c);
      },
      async youtubeFeed() {
        return { ok: false, channel_id: '', videos: [], count: 0, cached: false,
          message: '브라우저(데모·클라우드) 모드에서는 유튜브 채널 RSS를 직접 가져올 수 없습니다. PC 서버에서 사용해 주세요.' };
      },
      async youtubeSuggest() {
        return { ok: false, channel_id: '', videos_count: 0, broadcast: [], items: [],
          message: '브라우저(데모·클라우드) 모드에서는 유튜브 채널 RSS를 직접 가져올 수 없습니다. PC 서버에서 사용해 주세요.' };
      },
      async seedDemoArticles() { throw new ApiError('테스트 기사 채우기는 PC 서버(관리자)에서만 됩니다.', 400); },
      async clearDemoArticles() { throw new ApiError('테스트 기사 비우기는 PC 서버(관리자)에서만 됩니다.', 400); },
      /* v2.1.2 — 예시 기사 50건 넣기/지우기(정적 데모·클라우드에서도 동작, docs/demo_samples.js 사용) */
      async _seedSamplesLocal() {
        mustAdmin();
        const d = db();
        const r = seedSamplesInto(d, d.session);
        save(d);
        return Object.assign({ ok: true }, r);
      },
      async seedDemoSamples() { const r = await api._seedSamplesLocal(); return r; },
      async clearDemoSamples() {
        mustAdmin(); const d = db();
        const ids = new Set((d.articles || []).filter(a => a.is_sample).map(a => a.id));
        if (!ids.size) return { ok: true, removed: 0, skipped: 0, remaining: 0, cg_removed: 0 };
        let cgRemoved = 0;
        d.cg_requests = (d.cg_requests || []).filter(cg => { if (ids.has(cg.article_id)) { cgRemoved++; return false; } return true; });
        (d.cuesheets || []).forEach(c => {
          if (c.locked || c.finalized) return;
          const before = (c.items || []).length;
          c.items = (c.items || []).filter(it => !ids.has(it.article_id));
          if (c.items.length !== before) { c.updated_at = nowISO(); c.rev = (Number(c.rev) || 1) + 1; }
        });
        const lockedIds = new Set();
        (d.cuesheets || []).forEach(c => { if (c.locked || c.finalized) (c.items || []).forEach(it => { if (ids.has(it.article_id)) lockedIds.add(it.article_id); }); });
        const removable = new Set([...ids].filter(id => !lockedIds.has(id)));
        d.articles = (d.articles || []).filter(a => !removable.has(a.id));
        save(d);
        return { ok: true, removed: removable.size, skipped: ids.size - removable.size,
                 remaining: d.articles.filter(a => a.is_sample).length, cg_removed: cgRemoved };
      },
      async snapshotCue() { return { ok: true, name: 'demo_snapshot' }; },
      async listSnapshots() { return []; },
      async viewerState(date, news) {
        const d = db(); const cue = (await api.getCuesheet(date, news)) || { date, news_id: news, items: [] };
        return { date, news_id: news, checks_rev: 1, checks: (d.viewerChecks || {})[date + '_' + news] || {}, cuesheet: cue,
                 back_timing: cue.back_timing || { diff_sec: null, diff_text: '—', target_end: '', state: 'none', float_count: cue.float_count || 0, break_count: cue.break_count || 0 }, server_time: nowISO() };
      },
      async viewerCheck(body) {
        const d = db(); const key = (body.date || today()) + '_' + (body.news || '');
        d.viewerChecks = d.viewerChecks || {}; d.viewerChecks[key] = d.viewerChecks[key] || {};
        const cur = d.viewerChecks[key][body.item_id] || {};
        if ('checked' in body) cur.checked = !!body.checked;
        if ('memo' in body) cur.memo = String(body.memo || '').slice(0, 80);
        d.viewerChecks[key][body.item_id] = cur; save(d);
        return { ok: true, item_id: body.item_id, check: cur, checks_rev: 2 };
      },
      async ubcStatus() { return { connected: true, mode: 'mock', oracle: { configured: false, message: '데모에서는 모의 DB만 씁니다.' }, paths: {}, mock: { cues: 0, finalized: 0, events: [] } }; },
      async ubcSave(date) { return { ok: true, cue_no: date.replace(/-/g, '/') + '00001' }; },
      async ubcFinalize(date, news, on) { return { ok: true, finalized: !!on, cue_no: date.replace(/-/g, '/') + '00001' }; },
      async ubcExport() { return { ok: true, dir: 'demo', files: [] }; },
      async hookPushLivecg() { throw new ApiError('LiveCG Studio 연동은 사내 서버에서만 보낼 수 있습니다.', 400); },
    };
    return api;
  }

  const Demo = makeLocalApi({});

  /* ─────────────────────────── 공용 도우미 ─────────────────────────── */
  function setSession(t, u) {
    token = t || ''; me = u || null;
    if (token) localStorage.setItem(TOKEN_KEY, token); else localStorage.removeItem(TOKEN_KEY);
    if (me) localStorage.setItem(USER_KEY, JSON.stringify(me)); else localStorage.removeItem(USER_KEY);
    // v2.2.3 — 새 세션으로 로그인하면 실시간 이벤트 스트림을 다시 연다
    if (token && mode === 'server') attachEventSource();
  }
  function clearSession() {
    token = ''; me = null;
    localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(USER_KEY);
    // v2.2.3 — 로그아웃·401 때 SSE 연결을 닫고 재연결 예약도 취소한다
    closeEventSource();
  }
  function mmss(s) { s = Math.max(0, Math.floor(s || 0)); return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); }
  function mimeFor(fmt) { return { json: 'application/json', csv: 'text/csv', xml: 'application/xml', sony: 'application/xml', txt: 'text/plain', evcr: 'application/json' }[fmt] || 'application/octet-stream'; }
  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1500);
  }
  function esc(t) { return String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
  function cdata(t) { return '<![CDATA[' + String(t || '').replace(/]]>/g, ']]]]><![CDATA[>') + ']]>'; }
  function renderExport(doc, fmt) {
    const rd = it => ({ male: '남자앵커', female: '여자앵커', both: '투샷', vcr: 'VCR' }[it.read] || '');
    if (fmt === 'evcr') {
      const key = t => String(t || '').replace(/[^0-9A-Za-z가-힣]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 80);
      const items = (doc.items || []).map((it, i) => {
        const clip = cleanCueClip(it.evcr_clip);
        return {
          order: Number(it.order) || i + 1, article_id: String(it.article_id || ''), title: String(it.title || ''),
          clip_id: String(it.clip_id || ''), duration_sec: Number(it.duration_sec) || 0,
          item_type: String(it.type || (it.article_id ? '' : '비기사')), status: String(it.status || '대기'),
          title_match_key: key(it.title), start_sec: Number(it.start_offset) || 0, start_text: mmss(it.start_offset),
          fmt: String(it.fmt || ''), custom: !it.article_id, float: !!it.float, break: !!it.break, skipped: !!it.skipped,
          slot_status: clip ? 'assigned' : 'empty', evcr_clip: clip,
        };
      });
      const assigned = items.filter(x => x.slot_status === 'assigned').length;
      return JSON.stringify({ format: 'evcr-playlist/1.0', kind: 'evcr_playlist', date: String(doc.date || ''),
        news_id: String(doc.news_id || ''), news_name: String(doc.news_name || ''), title: String(doc.title || ''),
        status: String(doc.status || 'draft'), generated_at: doc.generated_at || nowISO(), item_count: items.length,
        summary: { total: items.length, assigned, empty: items.length - assigned }, items }, null, 2) + '\n';
    }
    if (fmt === 'json') return JSON.stringify({ format: 'newsdesk-cuesheet/1.0', ...doc }, null, 2) + '\n';
    if (fmt === 'csv') {
      const head = ['뉴스', '순번', '시작', '구분', '제목', '작성자', '길이(초)', '길이', '상태', '비고', '앵커멘트', '본문', '자막', '진행'];
      const cell = v => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
      const lines = [head.map(cell).join(',')];
      doc.items.forEach(it => lines.push([doc.news_name || '', it.order, mmss(it.start_offset), it.type, it.title,
        it.author, it.duration_sec, mmss(it.duration_sec), it.status, it.note || '', it.anchor || '', it.body || '',
        (it.subtitles || []).join(' | '), rd(it)].map(cell).join(',')));
      return '\ufeff' + lines.join('\r\n') + '\r\n';
    }
    if (fmt === 'sony') {
      // 소니 큐시트 XML — 기존 news_cue_sony.pbl 규격(탭 구분·BOM·줄바꿈 없음)
      const a = t => String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      const cd = t => String(t == null ? '' : t).replace(/]]>/g, ']] >');
      const p2 = n => String(Math.max(0, Math.trunc(n || 0))).padStart(2, '0');
      const ms = sec => p2(Math.trunc(Math.max(0, sec || 0) / 60)) + ':' + p2(Math.max(0, sec || 0) % 60);
      const now = new Date();
      const stamp = String(now.getFullYear()) + p2(now.getMonth() + 1) + p2(now.getDate())
        + p2(now.getHours()) + p2(now.getMinutes()) + p2(now.getSeconds());
      const date8 = String(doc.date || '');
      const out = ['<?xml version="1.0" encoding="utf-8"?>', '\t<news>', '\t<updatetime>' + stamp + '</updatetime>'];
      let offset = 0;
      (doc.items || []).forEach((it, idx) => {
        const dur = Math.max(0, Math.trunc(it.duration_sec || 0)); offset += dur;
        const title = String(it.title || '');
        const artId = String(it.article_id || '');
        const newsId = artId || title;
        const body = doc.sony_body ? ((it.anchor || '') + ((it.anchor && it.body) ? '\n' : '') + (it.body || '')) : '';
        out.push('\t<item>');
        out.push('<row>' + (idx + 1) + '</row> ');
        out.push('<title><![CDATA[' + cd(title) + ']]></title> ');
        out.push('\t<date>' + a(artId ? date8 + ' 00:00:00' : '') + '</date>');
        out.push('\t<news_id>' + a(newsId) + '</news_id>');
        out.push('\t<reporter>' + a(it.author || '') + '</reporter>');
        out.push('\t<start_time>' + ms(dur) + '</start_time>');
        out.push('\t<end_time>' + ms(offset) + '</end_time>');
        out.push('\t<news_gubun>' + (artId ? (({ '리포트': 1, '스팟': 1 })[it.type] || 0) : 3) + '</news_gubun>');
        out.push('\t<prompt>' + (it.anchor ? '1' : '0') + '</prompt>');
        out.push('\t<sscount>' + ((it.subtitles || []).length) + '</sscount>');
        out.push('\t<video1>' + a(it.clip_id || '') + '</video1>\t<video2></video2>\t<video3></video3>');
        out.push('\t<audio1></audio1>\t<audio2></audio2>\t<audio3></audio3>');
        out.push('\t<comment>' + a((rd(it) ? '[' + rd(it) + '] ' : '') + (it.note || '')) + '</comment>');
        out.push('<body><![CDATA[' + cd(body) + '  ' + ']]></body>');
        out.push('</item>');
      });
      out.push('</news> ');
      return '\ufeff' + out.join('');
    }
    if (fmt === 'xml') {
      const a = t => String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
      const out = ['<?xml version="1.0" encoding="UTF-8"?>'];
      out.push(`<cuesheet format="newsdesk-cuesheet/1.0" date="${a(doc.date)}" newsId="${a(doc.news_id)}" news="${a(doc.news_name)}" channel="${a(doc.channel)}" status="${a(doc.status)}" totalDuration="${doc.total_duration_sec}" generatedAt="${a(doc.generated_at)}">`);
      out.push('  <title>' + cdata(doc.title) + '</title>');
      doc.items.forEach(it => {
        out.push(`  <item order="${it.order}" type="${a(it.type)}" author="${a(it.author)}" duration="${it.duration_sec}" startOffset="${it.start_offset || 0}" status="${a(it.status)}" articleId="${a(it.article_id)}">`);
        out.push('    <title>' + cdata(it.title) + '</title>');
        out.push('    <anchor>' + cdata(it.anchor) + '</anchor>');
        out.push('    <body>' + cdata(it.body) + '</body>');
        out.push('  </item>');
      });
      out.push('</cuesheet>');
      return out.join('\r\n') + '\r\n';
    }
    if (fmt === 'maxnine') {
      // 맥스나인 뉴스송출서버 호환 큐시트 XML (desktop/exporters.py 와 같은 규칙)
      const FPS = 30;
      const a = t => String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      const pad = n => String(n).padStart(2, '0');
      const plain = sec => { sec = Math.max(0, Math.trunc(sec || 0)); return pad(Math.trunc(sec / 60)) + pad(sec % 60); };
      const tc = frames => {
        frames = Math.max(0, Math.trunc(frames));
        const s2 = Math.trunc(frames / FPS);
        return pad(Math.trunc(s2 / 3600)) + ':' + pad(Math.trunc(s2 / 60) % 60) + ':' + pad(s2 % 60) + ':' + pad(frames % FPS);
      };
      const tag = (ind, name, value) => (value == null || String(value) === '')
        ? `${ind}<${name}>\r\n    </${name}>\r\n`
        : `${ind}<${name}>${a(value)}</${name}>\r\n`;
      const plainTag = (ind, name, value) => (value == null || String(value) === '')
        ? `${ind}<${name} />\r\n`
        : `${ind}<${name}>${a(value)}</${name}>\r\n`;
      const typeOf = it => {
        if (!it.article_id) return 3;
        return ({ '리포트': 1, '스팟': 1 })[it.type] || 0;
      };
      const date8 = String(doc.date || '').replace(/-/g, '').slice(0, 8);
      const air = String(doc.air_time || '').replace(/\D/g, '').padEnd(4, '0').slice(0, 4);
      const board = String(parseInt(doc.board, 10) || 90).padStart(2, '0');
      const out = ['<CUESHEET>\r\n'];
      out.push('  <PGMKEY1>' + (crypto.randomUUID ? crypto.randomUUID() : String(Date.now())) + '</PGMKEY1>\r\n');
      out.push('  <PGMKEY2>\r\n  </PGMKEY2>\r\n');
      out.push('  <PGMKEY3>\r\n  </PGMKEY3>\r\n');
      out.push(`  <TITLE>${a(doc.news_name || '')}</TITLE>\r\n`);
      out.push(`  <ONAIRDATE>${a(date8)}</ONAIRDATE>\r\n`);
      out.push(`  <ONAIRTIME>${air}</ONAIRTIME>\r\n`);
      out.push(`  <BOARD>${board}</BOARD>\r\n`);
      out.push(`  <DURATION>${plain(doc.target_sec || doc.total_duration_sec || 0)}</DURATION>\r\n`);
      out.push(`  <FIXED>${doc.status === 'confirmed' ? 'Y' : 'N'}</FIXED>\r\n`);
      for (let i = 1; i <= 4; i++) out.push(`  <EXTDATA${i} />\r\n`);
      let num = 0;
      (doc.items || []).forEach(it => {
        if (String(it.status || '대기') === 'SKIP') return;   // SKIP 은 큐시트 XML 에 없다
        num += 1;
        const artId = String(it.article_id || '').trim();
        const storyId = /^\d{19}$/.test(artId) ? artId.padEnd(21, ' ') : (artId || String(it.title || ''));
        const dur = Math.max(0, Math.trunc(it.duration_sec || 0));
        const frames = Math.max(1, Math.round(dur * FPS));
        out.push('  <STORY>\r\n');
        out.push(plainTag('    ', 'ID', storyId));
        out.push(`    <NUM>${num}</NUM>\r\n`);
        out.push(plainTag('    ', 'TITLE', it.title || ''));
        out.push(`    <TYPE>${typeOf(it)}</TYPE>\r\n`);
        out.push(`    <TIME>${plain(dur)}</TIME>\r\n`);
        out.push('    <DVE>0</DVE>\r\n');
        out.push(tag('    ', 'SUPER', ''));
        out.push(tag('    ', 'EXT1', it.author || ''));
        out.push(tag('    ', 'EXT2', rd(it)));
        for (let k = 3; k <= 5; k++) out.push(tag('    ', 'EXT' + k, ''));
        const clipId = String(it.clip_id || '').trim();
        if (!clipId) {
          out.push('    <CLIPS />\r\n');
        } else {
          out.push('    <CLIPS>\r\n      <CLIP>\r\n');
          out.push(`        <CLIPID>${a(clipId)}</CLIPID>\r\n`);
          out.push(plainTag('        ', 'TITLE', it.clip_title || it.title || ''));
          out.push('        <SOM>00:00:00:00</SOM>\r\n');
          out.push(`        <EOM>${tc(frames - 1)}</EOM>\r\n`);
          out.push(`        <DUR>${tc(frames)}</DUR>\r\n`);
          out.push('        <TCTYPE>DF</TCTYPE>\r\n');
          out.push('      </CLIP>\r\n    </CLIPS>\r\n');
        }
        out.push('  </STORY>\r\n');
      });
      out.push('</CUESHEET>');
      return out.join('');
    }
    const lines = [`# ${doc.channel} 송출 리스트 — ${doc.news_name || ''} (${doc.news_id || ''})`,
      `# 날짜: ${doc.date}  상태: ${doc.status === 'confirmed' ? '확정' : '작성중'}  총 길이: ${mmss(doc.total_duration_sec)}  항목: ${doc.items.length}건`,
      `# 생성: ${doc.generated_at}`, '# 순번\t시작\t구분\t제목\t작성자\t길이(초)\t길이\t상태\t비고'];
    doc.items.forEach(it => lines.push([String(it.order).padStart(3, '0'), mmss(it.start_offset), it.type,
      String(it.title || '').replace(/\t/g, ' '), it.author, it.duration_sec, mmss(it.duration_sec), it.status,
      String(it.note || '').replace(/\t/g, ' '), rd(it)].join('\t')));
    return lines.join('\r\n') + '\r\n';
  }

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  async function probe() {
    try {
      const ctl = new AbortController();
      const t = setTimeout(() => ctl.abort(), 2500);
      const res = await fetch('api/health', { cache: 'no-store', signal: ctl.signal });
      clearTimeout(t);
      if (res.ok) { const d = await res.json(); if (d && d.app === 'NewsDesk') return 'server'; }
    } catch (e) { /* 정적 데모 */ }
    return 'demo';
  }

  const ready = (async () => {
    mode = await probe();
    let api;
    if (mode === 'server') {
      api = ServerApi;
    } else if (global.NDCloudFactory) {
      // 서버가 없고 Supabase 설정이 저장돼 있으면 브라우저가 클라우드에 직접 붙는다
      try { api = await global.NDCloudFactory.create(makeLocalApi); } catch (e) { console.warn('[cloud]', e); api = null; }
      if (api) mode = 'cloud'; else api = Demo;
    } else {
      api = Demo;
    }
    api.mode = mode;
    if (mode === 'demo') { token = 'demo'; me = Demo.me; }
    if (mode === 'cloud') { token = 'cloud'; me = api.me; }
    global.ND = api;
    global.ND.ready = true;
    global.ND.ApiError = ApiError;
    global.ND.helpers = { mmss, esc, downloadBlob, mimeFor, renderExport };
    global.ND.makeLocalApi = makeLocalApi;
    global.ND.PlainPin = PlainPin;
    global.ND.PlainAdmin = PlainAdmin;
    return api;
  })();

  /* ─────────────────────────── v2.2 실시간 이벤트 ───────────────────────────
     서버 모드: SSE(/api/events) 로 1초 내외 즉시 수신.
     정적·클라우드 폴백: BroadcastChannel + localStorage storage 이벤트로 같은 브라우저 탭끼리 동기화. */
  const LOCAL_EVENT_KEY = 'nd.events.v1';
  const eventSubs = [];
  let eventSource = null, bcChannel = null, localBound = false, cloudHooked = false;
  // v2.2.3 — SSE 재연결은 지수 백오프 + 최대 횟수 제한(401/미인증 무한 1.5초 재연결 방지)
  const EVENT_RETRY_MIN_MS = 1500, EVENT_RETRY_MAX_MS = 30000, EVENT_RETRY_MAX_TRIES = 5;
  let eventRetryTimer = null, eventRetryMs = 0, eventRetryTries = 0;
  function closeEventSource() {
    if (eventRetryTimer) { clearTimeout(eventRetryTimer); eventRetryTimer = null; }
    if (eventSource) { try { eventSource.close(); } catch (e) { /* 무시 */ } eventSource = null; }
    eventRetryMs = 0; eventRetryTries = 0;
  }
  async function scheduleEventReconnect() {
    if (eventRetryTimer || mode !== 'server' || !token) return;
    // 토큰이 만료·무효(401/403)면 재연결을 멈춘다(다음 일반 API 호출의 401 이 세션을 정리한다)
    try {
      const res = await fetch('/api/me', { headers: { Authorization: 'Bearer ' + token } });
      if (res.status === 401 || res.status === 403) { eventRetryTries = 0; eventRetryMs = 0; return; }
    } catch (e) { /* 네트워크 오류면 백오프로 다시 시도 */ }
    if (eventRetryTimer || mode !== 'server' || !token) return;
    eventRetryTries += 1;
    if (eventRetryTries > EVENT_RETRY_MAX_TRIES) { eventRetryMs = 0; eventRetryTries = 0; return; }
    eventRetryMs = eventRetryMs ? Math.min(eventRetryMs * 2, EVENT_RETRY_MAX_MS) : EVENT_RETRY_MIN_MS;
    const wait = eventRetryMs;
    eventRetryTimer = setTimeout(() => { eventRetryTimer = null; attachEventSource(); }, wait);
  }
  try { if (typeof BroadcastChannel !== 'undefined') bcChannel = new BroadcastChannel('nd-events'); } catch (e) { bcChannel = null; }
  function dispatchEvent(ev) {
    if (!ev || !ev.type) return;
    eventSubs.slice().forEach(fn => { try { fn(ev); } catch (err) { console.warn('[events]', err); } });
  }
  function fireLocalEvent(ev) {
    const msg = { ...(ev || {}), at: Date.now(), nonce: Math.random().toString(36).slice(2) };
    try { if (bcChannel) bcChannel.postMessage(msg); } catch (e) { /* 무시 */ }
    try { localStorage.setItem(LOCAL_EVENT_KEY, JSON.stringify(msg)); } catch (e) { /* 무시 */ }
  }
  function attachEventSource() {
    if (eventSource || eventRetryTimer || mode !== 'server' || !token) return;
    try {
      eventSource = new EventSource('/api/events?token=' + encodeURIComponent(token));
      eventSource.onopen = () => { eventRetryMs = 0; eventRetryTries = 0; };
      eventSource.onmessage = (e) => {
        try { const d = JSON.parse(e.data); if (d && d.type) dispatchEvent(d); } catch (err) { /* 무시 */ }
      };
      eventSource.onerror = () => {
        if (eventSource && eventSource.readyState === 2) {
          try { eventSource.close(); } catch (e) { /* 무시 */ }
          eventSource = null;
          scheduleEventReconnect();
        }
      };
    } catch (e) { eventSource = null; scheduleEventReconnect(); }
  }
  function bindLocalEvents() {
    if (localBound) return;
    localBound = true;
    if (bcChannel) bcChannel.onmessage = (e) => { if (e && e.data && e.data.type) dispatchEvent(e.data); };
    global.addEventListener('storage', (e) => {
      if (e.key === LOCAL_EVENT_KEY) {
        try { const d = JSON.parse(e.newValue || 'null'); if (d && d.type) { dispatchEvent(d); return; } } catch (err) { /* 무시 */ }
      }
      if (e.key === DEMO_KEY || e.key === 'nd.cloud.cache' || e.key === LOCAL_EVENT_KEY) {
        dispatchEvent({ type: 'change', source: 'storage', at: Date.now() });
      }
    });
  }

  global.ND = global.ND || {};
  global.ND.readyPromise = ready;
  global.NDEvents = {
    subscribe(fn) {
      if (typeof fn !== 'function') return () => {};
      eventSubs.push(fn);
      bindLocalEvents();
      if (mode === 'server') attachEventSource();
      if (mode === 'cloud' && !cloudHooked && global.ND && typeof global.ND.onCloudChange === 'function') {
        cloudHooked = true;
        global.ND.onCloudChange((changed) => dispatchEvent({ type: 'change', source: 'cloud', changed: changed || null, at: Date.now() }));
      }
      return () => { const i = eventSubs.indexOf(fn); if (i >= 0) eventSubs.splice(i, 1); };
    },
    publish: fireLocalEvent,
    isStreaming: () => !!(eventSource && eventSource.readyState === 1),
  };
  global.ND.makeLocalApi = makeLocalApi;
  global.ND.PlainPin = PlainPin;
  global.ND.PlainAdmin = PlainAdmin;
  global.ND.getMode = () => mode;
})(window);
