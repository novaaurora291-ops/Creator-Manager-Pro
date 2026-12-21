"""v1.62.0 reel seek bar (owner 2026-12-22, mockup s1 approved): Instagram's own player cannot be moved forward /
back, so CMP lays a compact bar over the bottom of the reel the mouse is on: time, a lime seek line (click or drag)
and one volume icon. Nothing else.

``SEEK_JS`` is injected with the in-app browser's URL poll (``ProfileBrowserPanel._poll_url``): it installs itself
once per page (Instagram only), keeps no state in Python and only touches the HTML5 ``<video>`` element
(``currentTime`` / ``muted``). The bar lives in its own fixed layer on ``document.body`` so Instagram's click
handlers (pause / open) never see clicks on it.
"""

SEEK_JS = r"""
(() => {
  if (window.__cmpSeek || !/(^|\.)instagram\.com$/.test(location.hostname)) { return; }
  const S = window.__cmpSeek = {video: null, drag: false, over: false, hideAt: 0, mx: -1, my: -1};
  const bar = document.createElement('div');
  bar.id = 'cmp-seek';
  bar.style.cssText = 'position:fixed;z-index:2147483646;display:none;height:34px;box-sizing:border-box;' +
    'padding:0 10px;align-items:center;gap:10px;font:600 12px Segoe UI,Arial,sans-serif;color:#fff;' +
    'background:linear-gradient(to bottom,rgba(0,0,0,0),rgba(0,0,0,.72));user-select:none;';
  bar.innerHTML = '<span class="t" style="white-space:nowrap;min-width:74px">0:00 / 0:00</span>' +
    '<div class="tr" style="position:relative;flex:1;height:16px;cursor:pointer">' +
      '<div style="position:absolute;left:0;right:0;top:7px;height:3px;border-radius:2px;background:rgba(255,255,255,.45)"></div>' +
      '<div class="f" style="position:absolute;left:0;top:7px;height:3px;width:0;border-radius:2px;background:#D4F94E"></div>' +
      '<div class="k" style="position:absolute;top:2px;width:12px;height:12px;margin-left:-6px;border-radius:50%;background:#D4F94E;box-shadow:0 0 3px rgba(0,0,0,.5)"></div>' +
    '</div>' +
    '<span class="v" title="Mute / unmute" style="cursor:pointer;display:flex;width:20px;justify-content:center"></span>';
  const time = bar.querySelector('.t'), track = bar.querySelector('.tr'), fill = bar.querySelector('.f'),
        knob = bar.querySelector('.k'), vol = bar.querySelector('.v');
  const ICON_ON = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"><path d="M11 5 6 9H2v6h4l5 4z" fill="#fff"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/></svg>';
  const ICON_OFF = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"><path d="M11 5 6 9H2v6h4l5 4z" fill="#fff"/><path d="m22 9-6 6M16 9l6 6"/></svg>';
  (document.body || document.documentElement).appendChild(bar);
  const fmt = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
  const length = (v) => {
    if (isFinite(v.duration) && v.duration > 0) { return v.duration; }
    try { return v.seekable.length ? v.seekable.end(v.seekable.length - 1) : 0; } catch (e) { return 0; }
  };
  const visible = (r) => r.width > 80 && r.height > 80 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
  const pick = () => {
    // the video under the mouse; else the largest playing one on screen
    let best = null, area = 0;
    for (const v of document.querySelectorAll('video')) {
      const r = v.getBoundingClientRect();
      if (!visible(r)) { continue; }
      if (S.mx >= r.left && S.mx <= r.right && S.my >= r.top && S.my <= r.bottom) { return v; }
      const a = r.width * r.height;
      if (!v.paused && a > area) { best = v; area = a; }
    }
    return best;
  };
  const seekTo = (clientX) => {
    const v = S.video; if (!v) { return; }
    const r = track.getBoundingClientRect(), total = length(v);
    if (!total || r.width <= 0) { return; }
    v.currentTime = Math.min(Math.max((clientX - r.left) / r.width, 0), 1) * total;
    draw();
  };
  const draw = () => {
    const v = S.video; if (!v) { return; }
    const total = length(v), pos = total ? Math.min(v.currentTime / total, 1) : 0;
    time.textContent = fmt(v.currentTime) + ' / ' + fmt(total);
    fill.style.width = (pos * 100) + '%'; knob.style.left = (pos * 100) + '%';
    const muted = v.muted || v.volume === 0;
    if (vol.dataset.m !== String(muted)) { vol.dataset.m = String(muted); vol.innerHTML = muted ? ICON_OFF : ICON_ON; }
  };
  const place = () => {
    const v = S.video;
    if (!v || !v.isConnected) { bar.style.display = 'none'; return; }
    const r = v.getBoundingClientRect();
    if (!visible(r)) { bar.style.display = 'none'; return; }
    const top = Math.min(r.bottom, innerHeight) - 34;
    bar.style.left = Math.max(r.left, 0) + 'px'; bar.style.top = top + 'px';
    bar.style.width = (Math.min(r.right, innerWidth) - Math.max(r.left, 0)) + 'px';
    bar.style.display = 'flex';
  };
  addEventListener('mousemove', (e) => {
    S.mx = e.clientX; S.my = e.clientY;
    if (S.drag) { seekTo(e.clientX); return; }
    const v = pick();
    if (v) { S.video = v; S.hideAt = Date.now() + 1500; place(); draw(); }
  }, true);
  track.addEventListener('mousedown', (e) => { S.drag = true; seekTo(e.clientX); e.preventDefault(); e.stopPropagation(); });
  addEventListener('mouseup', () => { S.drag = false; }, true);
  bar.addEventListener('mouseenter', () => { S.over = true; });
  bar.addEventListener('mouseleave', () => { S.over = false; S.hideAt = Date.now() + 1500; });
  bar.addEventListener('click', (e) => { e.stopPropagation(); });
  vol.addEventListener('click', (e) => {
    e.stopPropagation();
    const v = S.video; if (!v) { return; }
    v.muted = !v.muted; if (!v.muted && v.volume === 0) { v.volume = 1; }
    draw();
  });
  const tick = () => {
    if (bar.style.display !== 'none') {
      if (!S.over && !S.drag && Date.now() > S.hideAt) { bar.style.display = 'none'; }
      else { place(); draw(); }
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
})();
"""
