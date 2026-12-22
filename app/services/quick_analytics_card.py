"""v1.64.0 Quick Creator Analytics card: the in-page card (owner mockup 2026-12-22) under the profile header.

``CARD_JS`` installs ``window.__cmpQaCard`` once per page: ``render(payload)`` draws / updates the card right under
the profile's ``<header>``; the header holds the "Link Assets" multi-select (CMP's own assets, chips) and the lime
"+ Add & Link Creator" button. A click is stored in ``action`` and read (and cleared) by ``POLL_JS`` - Python does
the saving. Everything is plain DOM in its own element (``#cmp-qa-card``), styled inline, so Instagram's CSS and
click handlers never touch it.

payload = {state: loading | ready | error, title, metrics: [10 x {label, value, sub}], assets: [{id, name, platform}],
           selected: [ids], inCmp: bool, busy: bool, status: text, error: text}
"""

import json

# where the card goes: right after the profile header of each platform (first match in the document)
ANCHORS = "main header, #page-header, ytd-c4-tabbed-header-renderer, [data-e2e='user-page'] [class*='ShareLayoutHeader'], div[role='main'] div[role='tablist']"

CARD_JS = r"""
(() => {
  if (window.__cmpQaCard) { return; }
  const C = window.__cmpQaCard = {payload: null, selected: [], open: false, action: null};
  const esc = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const LIME = '#D4F94E';
  let policy = null;                                  // YouTube enforces Trusted Types for innerHTML
  try { if (window.trustedTypes && window.trustedTypes.createPolicy) {
    policy = window.trustedTypes.createPolicy('cmpQaCard', {createHTML: (t) => t}); } } catch (e) { policy = null; }
  const setHtml = (el, html) => { el.innerHTML = policy ? policy.createHTML(html) : html; };
  const css = {
    card: 'box-sizing:border-box;margin:18px auto 8px;max-width:935px;width:calc(100% - 24px);background:#fff;border:1px solid #E5E5DE;border-radius:16px;padding:16px 18px 18px;font-family:Segoe UI,Arial,sans-serif;color:#171717;box-shadow:0 2px 10px rgba(0,0,0,.05);position:relative;z-index:1;',
    head: 'display:flex;align-items:center;gap:12px;margin-bottom:14px;flex-wrap:wrap;',
    logo: 'width:30px;height:30px;border-radius:8px;background:#171717;display:flex;align-items:center;justify-content:center;flex:none;',
    title: 'font-size:16px;font-weight:700;line-height:1.1;', by: 'font-size:11px;color:#77776F;',
    grid: 'display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;',
    tile: 'border:1px solid #E5E5DE;border-radius:12px;padding:10px 12px;min-width:0;background:#FFFFFF;',
    label: 'font-size:12px;color:#66665E;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;',
    value: 'font-size:21px;font-weight:700;margin:4px 0 2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;',
    sub: 'font-size:11px;color:#8A8A80;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;',
    pick: 'display:flex;align-items:center;gap:6px;border:1px solid #DCDCD4;border-radius:10px;padding:5px 8px;min-height:34px;box-sizing:border-box;cursor:pointer;background:#fff;max-width:420px;flex-wrap:wrap;',
    chip: 'display:inline-flex;align-items:center;gap:4px;background:#F0FFCC;border:1px solid #C9DE9E;border-radius:7px;padding:2px 6px;font-size:12px;font-weight:600;',
    btn: 'border:none;border-radius:10px;background:' + LIME + ';color:#111;font-weight:700;font-size:13px;padding:9px 14px;cursor:pointer;white-space:nowrap;',
    menu: 'position:absolute;right:170px;top:58px;background:#fff;border:1px solid #DCDCD4;border-radius:12px;box-shadow:0 8px 24px rgba(0,0,0,.12);padding:6px;min-width:280px;max-height:320px;overflow:auto;z-index:5;',
    item: 'display:flex;align-items:center;gap:8px;padding:7px 8px;border-radius:8px;font-size:13px;cursor:pointer;',
  };
  const BRAND = {
    youtube: '<svg width="16" height="16" viewBox="0 0 24 24"><rect x="1.5" y="5" width="21" height="14.5" rx="4.2" fill="#FF0000"/><path d="M10 9.2v6l5.2-3z" fill="#fff"/></svg>',
    facebook: '<svg width="16" height="16" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#1877F2"/><path d="M13.3 20v-6.4h2.2l.3-2.6h-2.5V9.4c0-.7.2-1.3 1.3-1.3h1.3V5.8c-.2 0-1-.1-1.9-.1-1.9 0-3.2 1.2-3.2 3.3V11H8.6v2.6h2.2V20z" fill="#fff"/></svg>',
    instagram: '<svg width="16" height="16" viewBox="0 0 24 24"><defs><linearGradient id="cmpig" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#FEDA75"/><stop offset=".5" stop-color="#D62976"/><stop offset="1" stop-color="#4F5BD5"/></linearGradient></defs><rect x="2" y="2" width="20" height="20" rx="6" fill="url(#cmpig)"/><circle cx="12" cy="12" r="4.3" fill="none" stroke="#fff" stroke-width="2"/><circle cx="17.4" cy="6.6" r="1.3" fill="#fff"/></svg>',
    tiktok: '<svg width="16" height="16" viewBox="0 0 24 24"><rect x="1" y="1" width="22" height="22" rx="6" fill="#111"/><path d="M14.2 5h2.4c.2 1.6 1.2 2.7 2.8 2.9v2.4c-1.1 0-2-.3-2.8-.8v4.9c0 2.7-2.1 4.6-4.6 4.6S7.4 17.1 7.4 14.6c0-2.6 2.2-4.6 4.9-4.4v2.5c-1.2-.2-2.4.6-2.4 1.9 0 1.1.9 2 2 2s2.2-.9 2.2-2.2z" fill="#fff"/></svg>',
  };
  const brand = (p) => BRAND[(p || '').toLowerCase()] || '';
  const photo = (a, px) => a.photo ? '<img src="' + a.photo + '" style="width:' + px + 'px;height:' + px + 'px;border-radius:50%;object-fit:cover;flex:none;border:1px solid #E5E5DE">'
    : '<span style="width:' + px + 'px;height:' + px + 'px;border-radius:50%;background:#EEF3DD;color:#4B5A22;font-size:' + Math.round(px * 0.45) + 'px;font-weight:700;display:inline-flex;align-items:center;justify-content:center;flex:none">' + esc((a.name || '?').slice(0, 1).toUpperCase()) + '</span>';
  const crown = '<svg width="18" height="18" viewBox="0 0 24 24"><path d="m3 6 4 4 5-7 5 7 4-4-2 13H5Z" fill="' + LIME + '"/></svg>';
  C.mount = () => {
    let card = document.getElementById('cmp-qa-card');
    let header = document.querySelector(%ANCHORS%);
    if (!header) { return null; }
    const fb = /facebook\.com$/.test(location.hostname);
    while (fb && header.parentElement && header.offsetWidth && header.offsetWidth < 700 && header.parentElement !== document.body) {
      header = header.parentElement;                  // a narrow anchor (Facebook's tab row): use its wide block
    }
    const beside = (el) => { const r = el.getBoundingClientRect(); return [...el.parentElement.children].some((c) => {
      if (c === el || c.id === 'cmp-qa-card') { return false; } const q = c.getBoundingClientRect();
      return q.width > 0 && q.height > 0 && q.top < r.bottom - 2 && q.bottom > r.top + 2; }); };
    for (let i = 0; fb && i < 5 && header.parentElement && header.parentElement !== document.body && beside(header); i++) {
      header = header.parentElement;                  // never sit inside a row beside other buttons (Facebook "...")
    }
    if (card && card.isConnected) { return card; }
    card = document.createElement('div');
    card.id = 'cmp-qa-card';
    card.style.cssText = css.card;
    card.addEventListener('click', (e) => e.stopPropagation());
    const tiles = /facebook\.com$/.test(location.hostname) && document.querySelector("div[data-pagelet='ProfileTilesFeed_0']");
    if (tiles) {                                      // Facebook: above the Intro | Posts columns, full width
      let block = tiles;
      while (block.parentElement && block.offsetWidth < 900 && block.parentElement !== document.body) { block = block.parentElement; }
      block.insertAdjacentElement('beforebegin', card);
      return card;
    }
    header.insertAdjacentElement('afterend', card);
    return card;
  };
  C.draw = () => {
    const p = C.payload; if (!p) { return; }
    const card = C.mount(); if (!card) { return; }
    const assets = p.assets || [];
    const chips = C.selected.map((id) => { const a = assets.find((x) => x.id === id); return a ?
      '<span style="' + css.chip + '">' + photo(a, 16) + esc(a.name) + '<b data-x="' + id + '" style="cursor:pointer;color:#55554E">×</b></span>' : ''; }).join('');
    let body = '';
    if (p.state === 'ready') {
      body = '<div style="' + css.grid + '">' + (p.metrics || []).map((m) =>
        '<div style="' + css.tile + '" title="' + esc(m.label + ': ' + m.value + (m.sub ? ' (' + m.sub + ')' : '')) + '">' +
        '<div style="' + css.label + '">' + esc(m.label) + '</div><div style="' + css.value + 'font-size:' + (String(m.value).length > 12 ? 15 : String(m.value).length > 9 ? 17 : 21) + 'px">' + esc(m.value) +
        '</div><div style="' + css.sub + '">' + esc(m.sub) + '</div></div>').join('') + '</div>';
    } else if (p.state === 'error') {
      body = '<div style="font-size:13px;color:#B23F3F;padding:8px 2px">' + esc(p.error || 'Could not read this profile') + '</div>';
    } else {
      body = '<div style="font-size:13px;color:#77776F;padding:8px 2px">Reading real data from this profile…</div>';
    }
    const label = p.busy ? 'Saving…' : (p.inCmp ? 'Update & Link' : '+ Add & Link Creator');
    setHtml(card, '<div style="' + css.head + '"><div style="' + css.logo + '">' + crown + '</div>' +
      '<div style="flex:1;min-width:160px"><div style="' + css.title + '">Quick Creator Analytics</div><div style="' + css.by + '">' +
      esc(p.status || 'by CMP Analytics · real data from this page') + '</div></div>' +
      '<div style="display:flex;align-items:center;gap:8px"><span style="font-size:13px;color:#55554E">Link Assets:</span>' +
      '<div id="cmp-qa-pick" style="' + css.pick + '">' + (chips || '<span style="font-size:12px;color:#8A8A80">Choose assets</span>') +
      '<span style="margin-left:auto;color:#77776F;font-size:11px">▼</span></div></div>' +
      '<button id="cmp-qa-add" style="' + css.btn + (p.busy || p.state !== 'ready' ? 'opacity:.55;cursor:default;' : '') + '">' + label + '</button></div>' + body +
      (C.open ? '<div id="cmp-qa-menu" style="' + css.menu + '">' + (assets.length ? assets.map((a) =>
        '<div data-id="' + a.id + '" style="' + css.item + (C.selected.includes(a.id) ? 'background:#F0FFCC;' : '') + '">' +
        '<span style="width:16px;height:16px;border-radius:4px;border:1.5px solid ' + (C.selected.includes(a.id) ? '#8AB82E;background:' + LIME : '#BDBDB5') + ';display:inline-block;flex:none"></span>' +
        photo(a, 26) + '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(a.name) + '</span>' +
        '<span title="' + esc(a.platform || '') + '" style="margin-left:auto;display:inline-flex;flex:none">' + brand(a.platform) + '</span></div>').join('')
        : '<div style="padding:8px;font-size:12px;color:#8A8A80">No assets yet (My Assets)</div>') + '</div>' : ''));
    card.querySelector('#cmp-qa-pick').onclick = (e) => {
      const x = e.target && e.target.getAttribute && e.target.getAttribute('data-x');
      if (x) { C.selected = C.selected.filter((id) => String(id) !== x); } else { C.open = !C.open; }
      C.draw();
    };
    card.querySelectorAll('#cmp-qa-menu [data-id]').forEach((el) => { el.onclick = () => {
      const id = Number(el.getAttribute('data-id'));
      C.selected = C.selected.includes(id) ? C.selected.filter((x) => x !== id) : C.selected.concat([id]);
      C.draw(); }; });
    card.querySelector('#cmp-qa-add').onclick = () => {
      if (p.busy || p.state !== 'ready') { return; }
      C.open = false; C.action = {type: 'add', assets: C.selected.slice()};
      p.busy = true; C.draw();
    };
  };
  C.render = (payload) => {
    const first = !C.payload || (C.payload.key !== payload.key);
    C.payload = payload;
    if (first || (payload.selected && payload.reset)) { C.selected = (payload.selected || []).slice(); }
    C.draw();
  };
  C.remove = () => { const c = document.getElementById('cmp-qa-card'); if (c) { c.remove(); } C.payload = null; };
})();
"""

POLL_JS = r"""
(() => {
  const C = window.__cmpQaCard;
  let action = null;
  if (C && C.action) { action = C.action; C.action = null; }
  const card = document.getElementById('cmp-qa-card');
  return JSON.stringify({href: location.href, present: !!(card && card.isConnected), action: action,
                         header: !!document.querySelector(%ANCHORS%)});
})()
"""


CARD_JS = CARD_JS.replace("%ANCHORS%", json.dumps(ANCHORS))
POLL_JS = POLL_JS.replace("%ANCHORS%", json.dumps(ANCHORS))


def render_js(payload: dict) -> str:
    return CARD_JS + "\n;window.__cmpQaCard.render(" + json.dumps(payload) + ");"


REMOVE_JS = "window.__cmpQaCard && window.__cmpQaCard.remove();"
