/* 큐시트 표준 벡터 배지 팔레트 — 5그룹 30종 (v2.0)
   desktop/icons.py 와 같은 정의. 외부 CDN 없음.
   남앵커(A-M) · 여앵커(A-F) · 투샷(2S)은 보도국 캐릭터 이미지(assets/icons/anchor_*.png)로 그린다. */
(function (global) {
  'use strict';
  const GROUPS = [
  {
    "key": "host",
    "name": "진행·출연",
    "color": "#1D4ED8",
    "bg": "#EFF6FF",
    "line": "#BFDBFE"
  },
  {
    "key": "field",
    "name": "현장 중계·전송",
    "color": "#C2410C",
    "bg": "#FFF7ED",
    "line": "#FED7AA"
  },
  {
    "key": "video",
    "name": "영상·소스",
    "color": "#6D28D9",
    "bg": "#F5F3FF",
    "line": "#DDD6FE"
  },
  {
    "key": "audio",
    "name": "오디오",
    "color": "#047857",
    "bg": "#ECFDF5",
    "line": "#A7F3D0"
  },
  {
    "key": "status",
    "name": "편성·상태",
    "color": "#334155",
    "bg": "#F1F5F9",
    "line": "#CBD5E1"
  }
];
  const ICONS = [
  {
    "key": "am",
    "abbr": "A-M",
    "label": "남앵커",
    "group": "host",
    "color": "",
    "num": "01",
    "sym": "<circle cx=\"12\" cy=\"8\" r=\"3.2\"/><path d=\"M5.5 20v-1.2a6.5 6.5 0 0 1 13 0V20\"/>",
    "image": "assets/icons/anchor_m.png"
  },
  {
    "key": "af",
    "abbr": "A-F",
    "label": "여앵커",
    "group": "host",
    "color": "",
    "num": "07",
    "sym": "<circle cx=\"12\" cy=\"8.4\" r=\"3.1\"/><path d=\"M8.6 8.2a3.4 3.4 0 0 1 6.8 0\"/><path d=\"M8.8 10v2M15.2 10v2\"/><path d=\"M5.5 20v-1.2a6.5 6.5 0 0 1 13 0V20\"/>",
    "image": "assets/icons/anchor_f.png"
  },
  {
    "key": "2s",
    "abbr": "2S",
    "label": "투샷",
    "group": "host",
    "color": "",
    "num": "04",
    "sym": "<circle cx=\"8.2\" cy=\"8.4\" r=\"2.8\"/><path d=\"M3.4 20v-1a4.9 4.9 0 0 1 9.2-2\"/><circle cx=\"16\" cy=\"8.4\" r=\"2.8\"/><path d=\"M14.4 17.4a4.7 4.7 0 0 1 6.2 1.8V20\"/>",
    "image": "assets/icons/anchor_2s.png"
  },
  {
    "key": "gst",
    "abbr": "GST",
    "label": "게스트",
    "group": "host",
    "color": "",
    "num": "10",
    "sym": "<circle cx=\"9.6\" cy=\"8.2\" r=\"3\"/><path d=\"M4 20v-1a5.6 5.6 0 0 1 9.4-4.1\"/><rect x=\"15.2\" y=\"9.4\" width=\"4.2\" height=\"7.2\" rx=\"2.1\"/><path d=\"M17.3 16.6v1.6a2 2 0 0 0 4 0v-1.4\"/>",
    "image": ""
  },
  {
    "key": "live",
    "abbr": "LIVE",
    "label": "현장 생중계",
    "group": "host",
    "color": "#DC2626",
    "num": "32",
    "sym": "<circle cx=\"12\" cy=\"12\" r=\"2.2\"/><path d=\"M8.4 8.4a5.1 5.1 0 0 0 0 7.2M15.6 8.4a5.1 5.1 0 0 1 0 7.2\"/><path d=\"M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8\"/>",
    "image": ""
  },
  {
    "key": "sng",
    "abbr": "SNG/OB",
    "label": "중계차·위성",
    "group": "field",
    "color": "",
    "num": "26",
    "sym": "<path d=\"M2.5 16.6v-4a1.5 1.5 0 0 1 1.5-1.5h8.4l2.5 2.8H20a1.5 1.5 0 0 1 1.5 1.5v1.2\"/><circle cx=\"6.8\" cy=\"17.6\" r=\"2.1\"/><circle cx=\"17.2\" cy=\"17.6\" r=\"2.1\"/><path d=\"M8.9 17.6h6.2\"/><path d=\"M11.4 11V6\"/><path d=\"M8.2 6a5 5 0 0 1 6.4 0\"/>",
    "image": ""
  },
  {
    "key": "lte",
    "abbr": "LTE/5G",
    "label": "무선 백팩(LiveU/MNG)",
    "group": "field",
    "color": "",
    "num": "27",
    "sym": "<rect x=\"8.8\" y=\"13.6\" width=\"6.4\" height=\"7.2\" rx=\"1.6\"/><path d=\"M12 13.6V9.4\"/><path d=\"M9.2 8.4a4 4 0 0 1 5.6 0\"/><path d=\"M6.8 5.6a7.6 7.6 0 0 1 10.4 0\"/>",
    "image": ""
  },
  {
    "key": "drone",
    "abbr": "DRONE",
    "label": "드론 항공",
    "group": "field",
    "color": "",
    "num": "28",
    "sym": "<circle cx=\"5\" cy=\"5.8\" r=\"2.1\"/><circle cx=\"19\" cy=\"5.8\" r=\"2.1\"/><circle cx=\"5\" cy=\"18.2\" r=\"2.1\"/><circle cx=\"19\" cy=\"18.2\" r=\"2.1\"/><path d=\"M6.6 7.3l3 2.7M17.4 7.3l-3 2.7M6.6 16.7l3-2.7M17.4 16.7l-3-2.7\"/><rect x=\"9.3\" y=\"9.6\" width=\"5.4\" height=\"4.8\" rx=\"1.3\"/>",
    "image": ""
  },
  {
    "key": "tel",
    "abbr": "TEL",
    "label": "전화 연결",
    "group": "field",
    "color": "",
    "num": "29",
    "sym": "<path d=\"M5 4.4h3.4l1.6 4.1-2.2 1.6a12.2 12.2 0 0 0 6.1 6.1l1.6-2.2 4.1 1.6V19a1.6 1.6 0 0 1-1.7 1.6C10.4 20 4 13.6 3.4 6.1A1.6 1.6 0 0 1 5 4.4z\"/>",
    "image": ""
  },
  {
    "key": "zoom",
    "abbr": "ZOOM",
    "label": "화상 연결",
    "group": "field",
    "color": "",
    "num": "30",
    "sym": "<rect x=\"2.5\" y=\"6\" width=\"13.4\" height=\"12\" rx=\"2.2\"/><path d=\"M15.9 10.2l5.6-3v9.6l-5.6-3z\"/><circle cx=\"8\" cy=\"11\" r=\"1.5\"/><path d=\"M5.6 15.4a2.9 2.9 0 0 1 4.8 0\"/>",
    "image": ""
  },
  {
    "key": "cam",
    "abbr": "CAM/ST",
    "label": "스튜디오 카메라",
    "group": "field",
    "color": "",
    "num": "31",
    "sym": "<rect x=\"2.5\" y=\"8\" width=\"12.4\" height=\"9.6\" rx=\"2\"/><circle cx=\"8.7\" cy=\"12.8\" r=\"2.5\"/><path d=\"M14.9 10.6l5.2-2.7v9.6l-5.2-2.7\"/><path d=\"M5.8 5.4h5.6v2.6\"/>",
    "image": ""
  },
  {
    "key": "vcr",
    "abbr": "VCR",
    "label": "영상 테이프",
    "group": "video",
    "color": "",
    "num": "13",
    "sym": "<rect x=\"2.5\" y=\"5.6\" width=\"19\" height=\"12.2\" rx=\"2.2\"/><circle cx=\"7.6\" cy=\"11.7\" r=\"2.1\"/><circle cx=\"16.4\" cy=\"11.7\" r=\"2.1\"/><path d=\"M7.6 11.7h8.8\"/><path d=\"M6.4 17.8l-1.2 2.2M17.6 17.8l1.2 2.2\"/>",
    "image": ""
  },
  {
    "key": "vcr_done",
    "abbr": "VCR 完",
    "label": "완제품",
    "group": "video",
    "color": "",
    "num": "25",
    "sym": "<rect x=\"2.5\" y=\"5.4\" width=\"19\" height=\"10.4\" rx=\"2\"/><path d=\"M6.6 20l1-4M17.4 20l-1-4\"/><path d=\"M8.4 10.9l2.4 2.4 4.8-4.8\"/>",
    "image": ""
  },
  {
    "key": "cg",
    "abbr": "CG",
    "label": "자막·수퍼",
    "group": "video",
    "color": "",
    "num": "17",
    "sym": "<rect x=\"2.5\" y=\"4.5\" width=\"19\" height=\"15\" rx=\"2.2\"/><rect x=\"5.6\" y=\"13.4\" width=\"12.8\" height=\"3.4\" rx=\"0.9\" fill=\"currentColor\" stroke=\"none\"/>",
    "image": ""
  },
  {
    "key": "arch",
    "abbr": "자료",
    "label": "자료화면",
    "group": "video",
    "color": "",
    "num": "18",
    "sym": "<rect x=\"2.5\" y=\"4.5\" width=\"19\" height=\"15\" rx=\"2.2\"/><circle cx=\"8\" cy=\"9.5\" r=\"1.6\"/><path d=\"M21.5 15.5l-5.2-5.2-8.8 8.8\"/>",
    "image": ""
  },
  {
    "key": "chart",
    "abbr": "그래프",
    "label": "그래프·지도",
    "group": "video",
    "color": "",
    "num": "",
    "sym": "<path d=\"M4 3.6V20h16.4\"/><rect x=\"7\" y=\"12.8\" width=\"2.8\" height=\"5\" rx=\"0.6\"/><rect x=\"11.5\" y=\"9.4\" width=\"2.8\" height=\"8.4\" rx=\"0.6\"/><rect x=\"16\" y=\"6.4\" width=\"2.8\" height=\"11.4\" rx=\"0.6\"/>",
    "image": ""
  },
  {
    "key": "sns",
    "abbr": "제보",
    "label": "제보·SNS",
    "group": "video",
    "color": "",
    "num": "",
    "sym": "<path d=\"M9.5 4l-1.5 16M16 4l-1.5 16M4.5 9h16M3.5 15h16\"/>",
    "image": ""
  },
  {
    "key": "brk",
    "abbr": "속보",
    "label": "속보(BREAKING)",
    "group": "video",
    "color": "#B91C1C",
    "num": "",
    "sym": "<path d=\"M13.2 2.4L4.6 13.6h6.2l-1 8L18.8 10h-6.2z\"/>",
    "image": ""
  },
  {
    "key": "nat",
    "abbr": "NAT",
    "label": "현장음",
    "group": "audio",
    "color": "",
    "num": "33",
    "sym": "<rect x=\"9\" y=\"2.8\" width=\"6\" height=\"11\" rx=\"3\"/><path d=\"M5.5 11.4a6.5 6.5 0 0 0 13 0\"/><path d=\"M12 18v3.2M8.5 21.2h7\"/>",
    "image": ""
  },
  {
    "key": "nar",
    "abbr": "NAR",
    "label": "더빙·내레이션",
    "group": "audio",
    "color": "",
    "num": "34",
    "sym": "<path d=\"M4 10v4M8 7v10M12 4.2v15.6M16 7v10M20 10v4\" stroke-width=\"2.4\"/>",
    "image": ""
  },
  {
    "key": "bgm",
    "abbr": "BGM",
    "label": "배경음악",
    "group": "audio",
    "color": "",
    "num": "35",
    "sym": "<path d=\"M9 18V5l11-2v13\"/><circle cx=\"6.5\" cy=\"18\" r=\"2.6\"/><circle cx=\"17.5\" cy=\"16\" r=\"2.6\"/>",
    "image": ""
  },
  {
    "key": "mute",
    "abbr": "무음",
    "label": "무음",
    "group": "audio",
    "color": "",
    "num": "36",
    "sym": "<path d=\"M4 9.5h3.5L12 5.5v13l-4.5-4H4z\"/><path d=\"M16 9.5l5 5M21 9.5l-5 5\"/>",
    "image": ""
  },
  {
    "key": "trans",
    "abbr": "통역",
    "label": "통역",
    "group": "audio",
    "color": "",
    "num": "37",
    "sym": "<path d=\"M3 4.8h9.4V11.6H7.2L4.8 13.8v-2.2H3z\"/><path d=\"M10.2 12.2h10.8v6.4h-2.4v2.2l-2.6-2.2h-5.8z\"/>",
    "image": ""
  },
  {
    "key": "title",
    "abbr": "TITLE",
    "label": "전·후타이틀",
    "group": "status",
    "color": "",
    "num": "",
    "sym": "<rect x=\"2.5\" y=\"4.5\" width=\"19\" height=\"15\" rx=\"2.2\"/><path d=\"M8 9.2h8M12 9.2v6.6\"/>",
    "image": ""
  },
  {
    "key": "head",
    "abbr": "HEAD",
    "label": "헤드라인",
    "group": "status",
    "color": "",
    "num": "",
    "sym": "<path d=\"M4 5h16M4 10h16M4 15h10M4 20h6\"/>",
    "image": ""
  },
  {
    "key": "cm",
    "abbr": "CM",
    "label": "광고",
    "group": "status",
    "color": "",
    "num": "",
    "sym": "<path d=\"M4 10v4l3.2 1L17 19.4V4.6L7.2 9z\"/><path d=\"M17 9a4 4 0 0 1 0 6\"/><path d=\"M7.2 15l1 4.4h3l-.9-4\"/>",
    "image": ""
  },
  {
    "key": "float",
    "abbr": "FLOAT",
    "label": "보류·건너뛰기",
    "group": "status",
    "color": "#B45309",
    "num": "",
    "sym": "<rect x=\"6\" y=\"4.4\" width=\"4.2\" height=\"15.2\" rx=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><rect x=\"13.8\" y=\"4.4\" width=\"4.2\" height=\"15.2\" rx=\"1.2\" fill=\"currentColor\" stroke=\"none\"/>",
    "image": ""
  },
  {
    "key": "ok",
    "abbr": "OK",
    "label": "승인",
    "group": "status",
    "color": "#15803D",
    "num": "",
    "sym": "<circle cx=\"12\" cy=\"12\" r=\"8.6\"/><path d=\"M7.8 12.3l2.9 2.9 5.5-6\"/>",
    "image": ""
  },
  {
    "key": "emb",
    "abbr": "EMB",
    "label": "엠바고",
    "group": "status",
    "color": "#9A3412",
    "num": "",
    "sym": "<rect x=\"4.5\" y=\"10.4\" width=\"15\" height=\"10\" rx=\"2\"/><path d=\"M8 10.4V7.6a4 4 0 0 1 8 0v2.8\"/><circle cx=\"12\" cy=\"15.4\" r=\"1.4\"/>",
    "image": ""
  },
  {
    "key": "noclip",
    "abbr": "NoClip",
    "label": "클립 누락",
    "group": "status",
    "color": "#991B1B",
    "num": "",
    "sym": "<rect x=\"3\" y=\"5.5\" width=\"18\" height=\"13\" rx=\"2\"/><path d=\"M9.8 9.6l5.2 2.9-5.2 2.9z\" fill=\"currentColor\" stroke=\"none\"/><path d=\"M3.6 20.4L20.4 3.6\"/>",
    "image": ""
  }
];
  const GROUP_BY_KEY = {}; GROUPS.forEach(g => GROUP_BY_KEY[g.key] = g);
  const BY_KEY = {}; ICONS.forEach(i => BY_KEY[i.key] = i);
  const esc = s => String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');

  function badgeSvg(key, opts) {
    opts = opts || {};
    const icon = typeof key === 'string' ? BY_KEY[key] : key;
    if (!icon) return '';
    if (icon.image) {
      return `<span class="achip" style="font-size:${Math.max(7, Math.round((opts.size || 36) * 0.23))}px"><img src="${icon.image}" alt="${esc(icon.abbr)}"><b>${esc(icon.abbr)}</b></span>`;
    }
    const g = GROUP_BY_KEY[icon.group] || GROUPS[GROUPS.length - 1];
    const color = opts.color || icon.color || g.color;
    const mono = !!opts.mono;
    const fill = mono ? '#FFFFFF' : color;
    const fg = mono ? '#111827' : '#FFFFFF';
    const border = mono ? '#111827' : color;
    const bw = mono ? 3 : 2;
    const abbr = String(icon.abbr || '');
    const n = abbr.length;
    let fs = n <= 3 ? 30 : (n <= 5 ? 24 : 21);
    if (n <= 3 && /[가-힣]/.test(abbr)) fs = 27;
    const size = opts.size || 120;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 120 120" class="cue-badge-svg" style="color:${fg}">`
      + `<rect x="2.4" y="2.4" width="115.2" height="115.2" rx="23" fill="${fill}" stroke="${border}" stroke-width="${bw}"/>`
      + `<g transform="translate(30,11) scale(2.5)" fill="none" stroke="${fg}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icon.sym}</g>`
      + `<text x="60" y="108" text-anchor="middle" font-family="Noto Sans KR, sans-serif" font-weight="700" font-size="${fs}" fill="${fg}">${esc(abbr)}</text>`
      + `</svg>`;
  }
  function iconInfo(key, extra) {
    if (extra && extra[key]) return extra[key];
    const i = BY_KEY[key];
    if (!i) return null;
    const g = GROUP_BY_KEY[i.group] || {};
    return { key: i.key, abbr: i.abbr, label: i.label, group: i.group, group_name: g.name,
             color: i.color || g.color, bg: g.bg, line: g.line, num: i.num || '', image: i.image || '' };
  }
  function badgeHtml(key, opts, extra) {
    opts = opts || {};
    const info = iconInfo(key, extra);
    if (!info) return '';
    if (info.image) return `<span class="cbadge" title="${esc((info.abbr ? info.abbr + ' · ' : '') + (info.label || ''))}">${badgeSvg(info, opts)}</span>`;
    if (info.custom && info.data_url) {
      return `<span class="cbadge custom" title="${esc(info.label || info.abbr)}"><img src="${info.data_url}" alt=""></span>`;
    }
    return `<span class="cbadge" title="${esc((info.abbr ? info.abbr + ' · ' : '') + (info.label || ''))}">${badgeSvg(info, opts)}</span>`;
  }
  global.NDIcons = { groups: GROUPS, icons: ICONS, byKey: BY_KEY, groupByKey: GROUP_BY_KEY,
                     badgeSvg, badgeHtml, iconInfo, escAttr: esc };
})(window);
