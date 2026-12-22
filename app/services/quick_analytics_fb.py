"""v1.64.0 Quick Creator Analytics - Facebook reader (Pages and profiles, in the in-app browser page).

Facebook gives no open API: the reader takes what the signed-in page itself shows.
* profile: the name (``h1``), "N followers" / "N likes" of the header, the Intro text (bio, category, "Lives in" /
  "From" / address lines -> country);
* recent reels: the page's own Reels tab is loaded in a hidden same-origin frame and its tiles are read (reel link +
  the play count Facebook prints on each tile). Facebook shows no likes / comments / length / date on those tiles,
  so engagement, length and pace stay "—" (stated on the card) instead of being guessed.
Signed out, Facebook hides the Reels tab: the card says so.
"""

import json

READ_JS = r"""
(() => {
  const S = window.__cmpQa = {state: 'running', error: '', done: false, user: null, posts: [], reels: []};
  const BASE = %BASE%;
  const num = (t) => { if (t == null) { return null; } const m = String(t).replace(/,/g, '').match(/([\d.]+)\s*([KMB])?/i);
    if (!m) { return null; } const f = {K: 1e3, M: 1e6, B: 1e9}[(m[2] || '').toUpperCase()] || 1; return Math.round(parseFloat(m[1]) * f); };
  const fail = (code) => { S.state = 'error'; S.error = code; S.done = true; };
  (async () => {
    try {
      const card = document.getElementById('cmp-qa-card');
      let body = document.body.innerText || '';
      if (card && card.innerText) { body = body.replace(card.innerText, ''); }
      const lines = body.split('\n').map((x) => x.replace(/\u00a0/g, ' ').trim()).filter(Boolean);
      const fi = lines.findIndex((x) => /^[\d.,]+\s*[KMB]?\s+(followers|likes)\b/i.test(x));
      let h1 = ((document.querySelector('h1') || {}).textContent || '').replace(/\u00a0/g, ' ').trim();
      if (!h1 && fi > 0) { h1 = lines[fi - 1]; }        // signed-in layout (2026): no <h1>, name above "N followers"
      if (!h1) { return fail('no_user'); }
      const STOP = /^(Message|Follow|Following|Like|Liked|Search|All|Posts|About|Reels|Photos|Videos|More|Mentions|Details|Intro|Add friend|Friends)$/i;
      const head = [];
      for (let i = fi + 1; fi >= 0 && i < lines.length && head.length < 6; i++) {
        if (STOP.test(lines[i])) { if (head.length || i > fi + 3) { break; } continue; }
        head.push(lines[i]);
      }
      const introAt = lines.findIndex((x) => /^(Intro|Details)$/.test(x));
      const intro = (introAt >= 0 ? lines.slice(introAt + 1, introAt + 14) : []).filter((x) => !/^(Photos|See all photos|Links|Contact info)$/.test(x)).join('\n');
      const all = head.join('\n') + '\n' + intro;
      const place = (all.match(/(?:Lives in|From|Located in)\s+([^\n]+)/) || [])[1] || '';
      const slug = BASE.replace(/\/$/, '').split('/').pop();
      S.user = {id: slug, username: slug.replace(/^profile\.php\?id=/, ''), full_name: h1.replace(/\s*Verified account\s*$/, '').trim(),
        followers: num(((lines[fi] || '').match(/([\d.,]+\s*[KMB]?)\s+followers/i) || body.match(/([\d.,]+\s*[KMB]?)\s+followers/i) || [])[1]),
        posts: null, bio: all.slice(0, 500), category: head.length > 1 ? head[head.length - 1] : '',
        city: place, country: '', url: '', pic: ((document.querySelector('svg image') || {}).href || {}).baseVal || '',
        note: 'Facebook does not show it', profile: BASE, signedOut: /\bLog In\b/.test(body.slice(0, 400)) && /Forgot Account\?/.test(body)};
      const frame = document.createElement('iframe');
      frame.style.cssText = 'position:fixed;left:-3000px;top:0;width:1280px;height:2400px;opacity:0;pointer-events:none;';
      frame.src = BASE.includes('profile.php') ? BASE + '&sk=reels_tab' : BASE.replace(/\/$/, '') + '/reels/';
      document.body.appendChild(frame);
      const t0 = Date.now(); let tiles = [];
      while (Date.now() - t0 < 20000) {
        await new Promise((r) => setTimeout(r, 1000));
        try {
          const d = frame.contentDocument;
          tiles = d ? [...d.querySelectorAll('a[href*="/reel/"]')] : [];
          if (tiles.length >= 12) { break; }
          if (tiles.length && d.scrollingElement) { d.scrollingElement.scrollTop += 1500; }
        } catch (e) { break; }
      }
      const seen = new Set();
      for (const a of tiles) {
        const id = (a.href.match(/\/reel\/(\d+)/) || [])[1]; if (!id || seen.has(id)) { continue; } seen.add(id);
        S.reels.push({code: id, views: num((a.innerText || '').split('\n').find((x) => /^[\d.,]+\s*[KMB]?$/i.test(x.trim()))), pinned: false});
        if (S.reels.length >= 12) { break; }
      }
      frame.remove();
      S.state = 'done'; S.done = true;
    } catch (e) { fail(String(e && e.message || e)); }
  })();
  return 'started';
})()
"""


def read_js(base: str) -> str:
    return READ_JS.replace("%BASE%", json.dumps(base))
