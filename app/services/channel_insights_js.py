"""v1.59.0 The page side of Channel insights: one script injected into the in-app browser (``runJavaScript`` only).

``INSIGHTS_JS`` installs ``window.__cmpInsights`` once per document:

* ``apply(payload)``  - ``{"off": 1}`` removes everything; ``{"d": <channel_insights.compute()>, "s": status}`` shows
                        the card under the channel header, an outlier badge + views/day strip on every listed video
                        thumbnail, and (when open) the Details report;
* ``collect()``       - JSON ``{"href", "req": [...], "subs"}``: the page URL, the buttons pressed since the last
                        call (``refresh`` / ``export:<days>``) and the header's subscriber text ("1.35M"), handled by
                        ``InsightsController`` in Qt (yt-dlp's flat listing rarely reports subscribers).

No HTML strings (YouTube enforces Trusted Types): every node is built with createElement / createElementNS.
"""

from __future__ import annotations

import json

INSIGHTS_JS = r"""
(() => {
  if (window.__cmpInsights) { return 'ok'; }
  const NS = 'http://www.w3.org/2000/svg';
  const LIME = '#D4F94E';
  const I = window.__cmpInsights = { data: null, status: '', range: '30', req: [], open: false, collapsed: false,
                                     timer: 0, card: null, modal: null };
  const el = (tag, cls, ...kids) => {
    const n = document.createElement(tag);
    if (cls) { n.className = cls; }
    for (const k of kids) { if (k === null || k === undefined) { continue; } n.append(k.nodeType ? k : String(k)); }
    return n;
  };
  const svg = (tag, attrs) => { const n = document.createElementNS(NS, tag); for (const k in attrs) { n.setAttribute(k, attrs[k]); } return n; };
  const fmt = (n) => {
    if (n === null || n === undefined) { return '\u2014'; }
    const a = Math.abs(n);
    for (const [s, x] of [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']]) {
      if (a >= s) { return (n / s).toFixed(1).replace(/\.0$/, '') + x; }
    }
    return String(Math.round(n));
  };
  const pct = (p, pp) => {
    if (p === null || p === undefined) { return null; }
    const up = p >= 0;
    return el('span', 'cmp-ins-pct ' + (up ? 'up' : 'down'), (up ? '+' : '') + p + (pp ? ' pts' : '%'));
  };
  const keyOf = (href) => {
    const m = /(?:[?&]v=|\/shorts\/|youtu\.be\/)([A-Za-z0-9_-]{11})/.exec(href || '');
    return m ? 'youtube:' + m[1] : '';
  };
  const onChannel = () => {
    const d = I.data;
    if (!d || !d.base) { return false; }
    const path = new URL(d.base).pathname.toLowerCase();
    const here = location.pathname.toLowerCase();
    return here === path || here.startsWith(path + '/');
  };
  const ago = (t) => {
    if (!t) { return ''; }
    const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
    return m < 1 ? 'Updated just now' : m < 60 ? 'Updated ' + m + ' min ago' : 'Updated ' + Math.round(m / 60) + ' h ago';
  };
  const style = () => {
    if (document.getElementById('cmp-ins-style')) { return; }
    const s = document.createElement('style');
    s.id = 'cmp-ins-style';
    s.textContent = `
#cmp-ins-card{font-family:'Segoe UI',Roboto,Arial,sans-serif;background:#fff;border:1px solid #E6E4DC;border-radius:16px;
 box-shadow:0 4px 18px rgba(0,0,0,.06);margin:14px 0 6px;padding:14px 16px;color:#171717;max-width:100%;box-sizing:border-box}
#cmp-ins-card *{box-sizing:border-box}
.cmp-ins-head{display:flex;align-items:center;gap:10px}
.cmp-ins-chip{background:${LIME};color:#171717;font-weight:800;font-size:13px;border-radius:8px;padding:3px 8px;letter-spacing:.3px}
.cmp-ins-title{font-size:17px;font-weight:700}
.cmp-ins-sub{font-size:12px;color:#8A8A80;margin-left:6px}
.cmp-ins-sp{flex:1}
.cmp-ins-btn{font:600 13px 'Segoe UI',Arial;border-radius:10px;border:1px solid #E0DED6;background:#F6F5F0;color:#171717;
 padding:6px 12px;cursor:pointer}
.cmp-ins-btn.lime{background:${LIME};border-color:${LIME}}
.cmp-ins-btn:hover{filter:brightness(.97)}
.cmp-ins-icon{width:32px;height:32px;padding:0;display:inline-flex;align-items:center;justify-content:center;font-size:16px}
.cmp-ins-tiles{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;margin-top:12px}
.cmp-ins-tile{background:#F6F5F0;border-radius:12px;padding:10px 12px;min-width:0}
.cmp-ins-tl{display:flex;justify-content:space-between;font-size:12px;color:#55554F;gap:6px;white-space:nowrap;overflow:hidden}
.cmp-ins-tl i{font-style:normal;color:#9A9A90}
.cmp-ins-tv{display:flex;align-items:center;gap:8px;margin-top:4px;font-size:22px;font-weight:700;white-space:nowrap}
.cmp-ins-pct{font-size:11px;font-weight:700;border-radius:8px;padding:2px 6px}
.cmp-ins-pct.up{background:#E4F8D0;color:#2E7D0E}.cmp-ins-pct.down{background:#FDE2E2;color:#C62828}
.cmp-ins-note{font-size:12px;color:#8A8A80;margin-top:8px}
@media (max-width:1100px){.cmp-ins-tiles{grid-template-columns:repeat(3,minmax(0,1fr))}}
.cmp-ins-badge{position:absolute;top:6px;left:6px;z-index:5;display:flex;align-items:center;gap:5px;background:#fff;
 color:#171717;border-radius:9px;padding:2px 8px 2px 6px;font:800 13px 'Segoe UI',Arial;box-shadow:0 1px 4px rgba(0,0,0,.25);pointer-events:none}
.cmp-ins-badge b{width:8px;height:8px;border-radius:50%;background:#9E9E9E;display:inline-block}
.cmp-ins-badge.hot b{background:#7CC41F}
.cmp-ins-strip{position:absolute;left:6px;right:6px;bottom:6px;z-index:5;background:rgba(20,20,20,.72);color:#fff;
 border-radius:8px;padding:3px 7px;font:600 12px 'Segoe UI',Arial;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}
#cmp-ins-modal{position:fixed;inset:0;z-index:2147483000;background:rgba(23,23,23,.45);display:flex;align-items:center;
 justify-content:center;font-family:'Segoe UI',Roboto,Arial,sans-serif;color:#171717}
#cmp-ins-modal *{box-sizing:border-box}
.cmp-ins-panel{background:#fff;border-radius:22px;width:min(1180px,94vw);max-height:90vh;overflow:auto;padding:22px 24px;
 box-shadow:0 20px 60px rgba(0,0,0,.25)}
.cmp-ins-seg{display:inline-flex;background:#F1F0EA;border-radius:12px;padding:3px}
.cmp-ins-seg button{border:0;background:transparent;font:600 14px 'Segoe UI',Arial;padding:6px 16px;border-radius:10px;cursor:pointer;color:#171717}
.cmp-ins-seg button.on{background:${LIME}}
.cmp-ins-grid2{display:grid;grid-template-columns:1.6fr 1fr;gap:14px;margin-top:14px}
.cmp-ins-box{border:1px solid #ECEBE5;border-radius:16px;padding:14px}
.cmp-ins-box h4{margin:0 0 8px;font-size:16px}
.cmp-ins-table{width:100%;border-collapse:collapse;font-size:13px}
.cmp-ins-table th{text-align:left;color:#55554F;font-weight:600;padding:8px 6px;background:#F6F5F0}
.cmp-ins-table td{padding:6px;border-top:1px solid #F0EFE9;vertical-align:middle}
.cmp-ins-table td.n,.cmp-ins-table th.n{text-align:right}
.cmp-ins-table img{width:76px;height:44px;object-fit:cover;border-radius:6px;display:block}
.cmp-ins-o{display:inline-block;border-radius:8px;padding:2px 8px;font-weight:800;background:#EDEDE8}
.cmp-ins-o.hot{background:${LIME}}
.cmp-ins-foot{display:flex;align-items:center;gap:10px;margin-top:14px;font-size:13px;color:#66665E}
.cmp-ins-table a{color:#171717}
`;
    (document.head || document.documentElement).appendChild(s);
  };
  const header = () => document.querySelector('yt-page-header-renderer, ytd-c4-tabbed-header-renderer, #page-header');
  const tile = (label, period, value, change) => el('div', 'cmp-ins-tile',
      el('div', 'cmp-ins-tl', el('span', '', label), period ? el('i', '', period) : null),
      el('div', 'cmp-ins-tv', el('span', '', value), change));
  const press = (what) => { I.req.push(what); };
  const tiles = (r, d, days, wide) => {
    const r7 = d.ranges['7'] || {};
    return [
      wide ? tile('Views \u00b7 new uploads', days + ' days', fmt(r.views), pct(r.views_pct))
           : tile('Views \u00b7 new uploads', '7 days', fmt(r7.views), pct(r7.views_pct)),
      tile('Subscribers', d.followers_pct === null || d.followers_pct === undefined ? '' : 'change', d.followers_txt || '\u2014', pct(d.followers_pct)),
      tile(r.avg_label || 'Avg / video', days + ' days', fmt(r.avg), null),
      tile('Uploads / week', '', r.per_week === undefined ? '\u2014' : String(r.per_week), null),
      tile('Engagement', days + ' days', r.eng === null || r.eng === undefined ? '\u2014' : r.eng + '%', pct(r.eng_pct, true)),
      tile('Best day', '', r.best || '\u2014', null),
    ];
  };
  const renderCard = () => {
    const d = I.data;
    let card = document.getElementById('cmp-ins-card');
    const hdr = header();
    if (!hdr || !onChannel()) { if (card) { card.remove(); } return; }
    if (!card) { card = el('div'); card.id = 'cmp-ins-card'; }
    if (card.previousElementSibling !== hdr) { hdr.insertAdjacentElement('afterend', card); }
    const sig = JSON.stringify([d.updated, d.listed, d.read, I.status, I.collapsed, d.followers]);
    if (card.dataset.sig === sig) { return; }
    card.dataset.sig = sig;
    card.replaceChildren();
    const details = el('button', 'cmp-ins-btn lime', 'Details');
    details.onclick = () => { I.open = true; renderModal(); };
    const refresh = el('button', 'cmp-ins-btn cmp-ins-icon', '\u21bb');
    refresh.title = 'Read this channel again';
    refresh.onclick = () => { press('refresh'); I.status = 'Reading channel\u2026'; card.dataset.sig = ''; renderCard(); };
    const fold = el('button', 'cmp-ins-btn cmp-ins-icon', I.collapsed ? '\u25be' : '\u25b4');
    fold.title = I.collapsed ? 'Show' : 'Hide';
    fold.onclick = () => { I.collapsed = !I.collapsed; card.dataset.sig = ''; renderCard(); };
    card.append(el('div', 'cmp-ins-head', el('span', 'cmp-ins-chip', 'CMP'), el('span', 'cmp-ins-title', 'CMP Channel Insights'),
                   el('span', 'cmp-ins-sub', I.status || ago(d.updated)), el('span', 'cmp-ins-sp'), details, refresh, fold));
    if (I.collapsed) { return; }
    if (!d.listed) {
      card.append(el('div', 'cmp-ins-note', d.error ? 'Could not read this channel: ' + d.error : 'Reading the channel\u2026'));
      return;
    }
    card.append(el('div', 'cmp-ins-tiles', ...tiles(d.ranges['30'] || {}, d, 30, false)));
    if (d.read < d.listed) {
      card.append(el('div', 'cmp-ins-note', 'Dates and likes read for ' + d.read + ' of ' + d.listed + ' newest videos.'));
    }
  };
  const renderBadges = () => {
    const d = I.data;
    const map = {};
    for (const v of (d && d.videos) || []) { map[v.k] = v; }
    for (const a of document.querySelectorAll('a[href*="/shorts/"], a[href*="watch?v="]')) {
      if (a.closest('#cmp-ins-card, #cmp-ins-modal')) { continue; }
      const img = a.querySelector('img');
      if (!img) { continue; }
      const k = keyOf(a.getAttribute('href'));
      const v = map[k];
      let badge = a.querySelector(':scope > .cmp-ins-badge');
      let strip = a.querySelector(':scope > .cmp-ins-strip');
      if (!v || v.o === null || v.o === undefined || !onChannel()) {
        if (badge) { badge.remove(); } if (strip) { strip.remove(); }
        continue;
      }
      if (getComputedStyle(a).position === 'static') { a.style.position = 'relative'; }
      const text = v.o.toFixed(1) + 'x';
      if (!badge) { badge = el('span', 'cmp-ins-badge', el('b'), el('span')); a.append(badge); }
      badge.classList.toggle('hot', v.o >= 1);
      if (badge.lastChild.textContent !== text) { badge.lastChild.textContent = text; }
      const parts = [];
      if (v.vpd !== null && v.vpd !== undefined) { parts.push('Views/day ' + fmt(v.vpd)); }
      if (v.lp !== null && v.lp !== undefined) { parts.push('Likes ' + v.lp + '%'); }
      if (parts.length) {
        if (!strip) { strip = el('span', 'cmp-ins-strip'); a.append(strip); }
        const s = parts.join(' \u00b7 ');
        if (strip.textContent !== s) { strip.textContent = s; }
      } else if (strip) { strip.remove(); }
    }
  };
  const areaChart = (series) => {
    const W = 640, H = 200, P = 34;
    const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H });
    const max = Math.max(1, ...series.map((p) => p[1]));
    const x = (i) => P + (W - P - 8) * (series.length < 2 ? 0 : i / (series.length - 1));
    const y = (v) => H - 24 - (H - 40) * v / max;
    for (let g = 0; g <= 4; g++) {
      const yy = H - 24 - (H - 40) * g / 4;
      box.append(svg('line', { x1: P, x2: W - 8, y1: yy, y2: yy, stroke: '#EEEDE7' }));
      const t = svg('text', { x: P - 6, y: yy + 4, 'text-anchor': 'end', 'font-size': 10, fill: '#8A8A80' });
      t.textContent = fmt(max * g / 4); box.append(t);
    }
    if (series.length) {
      let dPath = `M ${x(0)} ${y(series[0][1])}`;
      series.forEach((p, i) => { if (i) { dPath += ` L ${x(i)} ${y(p[1])}`; } });
      box.append(svg('path', { d: dPath + ` L ${x(series.length - 1)} ${H - 24} L ${x(0)} ${H - 24} Z`, fill: 'rgba(212,249,78,.35)' }));
      box.append(svg('path', { d: dPath, fill: 'none', stroke: '#8BC34A', 'stroke-width': 2.5 }));
      const step = Math.max(1, Math.round(series.length / 6));
      series.forEach((p, i) => {
        if (i % step) { return; }
        const t = svg('text', { x: x(i), y: H - 6, 'text-anchor': 'middle', 'font-size': 10, fill: '#8A8A80' });
        const dt = new Date(p[0] + 'T00:00:00');
        t.textContent = dt.getDate() + ' ' + dt.toLocaleString('en', { month: 'short' }); box.append(t);
      });
    }
    return box;
  };
  const barChart = (weeks) => {
    const W = 380, H = 200;
    const box = svg('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H });
    const max = Math.max(1, ...weeks.map((w) => w[1]));
    const bw = (W - 20) / Math.max(1, weeks.length);
    weeks.forEach((w, i) => {
      const h = (H - 50) * w[1] / max;
      const x0 = 10 + i * bw + bw * 0.18;
      box.append(svg('rect', { x: x0, y: H - 28 - h, width: bw * 0.64, height: Math.max(1, h), rx: 4, fill: LIME, stroke: '#B5D93A' }));
      const v = svg('text', { x: x0 + bw * 0.32, y: H - 34 - h, 'text-anchor': 'middle', 'font-size': 12, 'font-weight': 700 });
      v.textContent = w[1]; box.append(v);
      const t = svg('text', { x: x0 + bw * 0.32, y: H - 10, 'text-anchor': 'middle', 'font-size': 9, fill: '#8A8A80' });
      t.textContent = w[0]; box.append(t);
    });
    return box;
  };
  const renderModal = () => {
    let m = document.getElementById('cmp-ins-modal');
    if (!I.open || !I.data || !onChannel()) { if (m) { m.remove(); } return; }
    const d = I.data, days = I.range, r = d.ranges[days] || {};
    if (!m) {
      m = el('div'); m.id = 'cmp-ins-modal';
      m.onclick = (e) => { if (e.target === m) { I.open = false; renderModal(); } };
      document.body.appendChild(m);
    }
    const sig = JSON.stringify([d.updated, d.read, days, I.status]);
    if (m.dataset.sig === sig) { return; }
    m.dataset.sig = sig;
    const seg = el('div', 'cmp-ins-seg');
    for (const k of ['7', '30', '90']) {
      const b = el('button', k === days ? 'on' : '', k + 'd');
      b.onclick = () => { I.range = k; renderModal(); };
      seg.append(b);
    }
    const close = el('button', 'cmp-ins-btn cmp-ins-icon', '\u2715');
    close.onclick = () => { I.open = false; renderModal(); };
    const rows = d.videos.filter((v) => v.age !== null && v.age !== undefined && v.age < Number(days))
                         .sort((a, b) => a.age - b.age);
    const table = el('table', 'cmp-ins-table');
    const th = el('tr');
    for (const [h, n] of [['', 0], ['Title', 0], ['Published', 0], ['Views', 1], ['Views/day', 1], ['Likes %', 1], ['Outlier', 1], ['Open', 1]]) {
      th.append(el('th', n ? 'n' : '', h));
    }
    table.append(el('thead', '', th));
    const body = el('tbody');
    for (const v of rows) {
      const img = el('img'); img.src = v.th || ''; img.alt = ''; img.loading = 'lazy';
      const link = el('a', '', '\u2197'); link.href = v.u; link.title = 'Open';
      link.onclick = () => { I.open = false; renderModal(); };
      const o = v.o === null || v.o === undefined ? '\u2014' : el('span', 'cmp-ins-o' + (v.o >= 1 ? ' hot' : ''), v.o.toFixed(1) + 'x');
      body.append(el('tr', '', el('td', '', img), el('td', '', v.t || v.k), el('td', '', v.age === 0 ? 'today' : v.age + ' days ago'),
        el('td', 'n', fmt(v.v)), el('td', 'n', fmt(v.vpd)), el('td', 'n', v.lp === null || v.lp === undefined ? '\u2014' : v.lp + '%'),
        el('td', 'n', o), el('td', 'n', link)));
    }
    if (!rows.length) { body.append(el('tr', '', el('td', '', ''), el('td', '', 'No dated uploads in the last ' + days + ' days.'))); }
    table.append(body);
    const refresh = el('button', 'cmp-ins-btn', '\u21bb  Refresh');
    refresh.onclick = () => { press('refresh'); I.status = 'Reading channel\u2026'; m.dataset.sig = ''; renderModal(); };
    const exp = el('button', 'cmp-ins-btn lime', '\u2b07  Export CSV');
    exp.onclick = () => press('export:' + days);
    const when = d.updated ? new Date(d.updated * 1000).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
    const panel = el('div', 'cmp-ins-panel',
      el('div', 'cmp-ins-head', el('span', 'cmp-ins-chip', 'CMP'), el('span', 'cmp-ins-title', (d.title || 'Channel') + ' \u00b7 Channel Insights'),
         el('span', 'cmp-ins-sp'), seg, close),
      el('div', 'cmp-ins-tiles', ...tiles(r, d, days, true)),
      el('div', 'cmp-ins-grid2', el('div', 'cmp-ins-box', el('h4', '', 'Views by upload day'), areaChart(r.series || [])),
                                 el('div', 'cmp-ins-box', el('h4', '', 'Uploads per week'), barChart(r.weeks || []))),
      el('div', 'cmp-ins-box', el('h4', '', 'Videos (' + days + ' days)'), table),
      el('div', 'cmp-ins-foot', el('span', '', 'Source: CMP scraper' + (when ? ' \u00b7 last update ' + when : '') + (I.status ? ' \u00b7 ' + I.status : '')),
         el('span', 'cmp-ins-sp'), refresh, exp));
    panel.querySelector('.cmp-ins-title').style.fontSize = '20px';
    m.replaceChildren(panel);
  };
  const tick = () => {
    if (!I.data) { return; }
    try { style(); renderCard(); renderBadges(); renderModal(); } catch (e) { /* the page re-rendered mid-way */ }
  };
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && I.open) { I.open = false; renderModal(); } }, true);
  I.apply = (payload) => {
    if (!payload || payload.off) { I.remove(); return 'off'; }
    if (payload.s !== undefined) { I.status = payload.s; }
    if (payload.d) { I.data = payload.d; }
    for (const id of ['cmp-ins-card', 'cmp-ins-modal']) { const n = document.getElementById(id); if (n) { n.dataset.sig = ''; } }
    if (!I.timer) { I.timer = setInterval(tick, 1200); }
    tick();
    return 'ok';
  };
  I.collect = () => {
    const r = I.req; I.req = [];
    const h = header();
    const m = h ? /([\d][\d.,]*\s*[KMB]?)\s+subscribers?/i.exec(h.innerText || '') : null;
    return JSON.stringify({ href: location.href, req: r, subs: m ? m[1].replace(/\s+/g, '') : '' });
  };
  I.remove = () => {
    if (I.timer) { clearInterval(I.timer); I.timer = 0; }
    I.data = null; I.open = false;
    for (const sel of ['#cmp-ins-card', '#cmp-ins-modal', '.cmp-ins-badge', '.cmp-ins-strip']) {
      for (const n of document.querySelectorAll(sel)) { n.remove(); }
    }
  };
  return 'ok';
})()
"""

COLLECT_JS = "(window.__cmpInsights ? window.__cmpInsights.collect() : '')"
REMOVE_JS = "window.__cmpInsights && window.__cmpInsights.remove();"


def apply_js(payload: dict | None = None, status: str | None = None, off: bool = False) -> str:
    """The ``__cmpInsights.apply(...)`` call (``payload`` = ``channel_insights.compute()``)."""
    data: dict = {"off": 1} if off else {}
    if not off:
        if payload is not None:
            data["d"] = payload
        if status is not None:
            data["s"] = status
    return f"window.__cmpInsights && window.__cmpInsights.apply({json.dumps(data, ensure_ascii=True)});"


def parse_collect(result) -> dict:
    """``collect()`` -> ``{"href": str, "req": [str]}`` (empty values when the page answered nothing usable)."""
    try:
        data = json.loads(result) if isinstance(result, str) and result else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    req = [str(item) for item in data.get("req", []) if isinstance(item, str)][:20]
    return {"href": str(data.get("href") or ""), "req": req, "subs": str(data.get("subs") or "")[:20]}
