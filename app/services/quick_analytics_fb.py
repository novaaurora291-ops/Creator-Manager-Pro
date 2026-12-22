"""v1.64.0 Quick Creator Analytics - Facebook reader (Pages and profiles, in the in-app browser page).

Facebook gives no open API: the reader takes what the signed-in page itself shows.
* profile: the name (``h1``), "N followers" / "N likes" of the header, the Intro text (bio, category, "Lives in" /
  "From" / address lines -> country);
* recent reels (``reels``, worker thread, v1.64.2): a hidden headless browser with the saved Facebook session opens
  ``<page>/reels/`` and reads the newest 12 tiles (reel id + the play count on the tile); each reel page is then
  fetched as a normal page load (``Sec-Fetch-Mode: navigate`` - an in-page fetch gets an empty shell) and its own
  ``creation_time``, ``unified_reactors.count``, ``total_comment_count`` and ``playable_duration_in_ms`` are read
  (the first match is the reel itself; probed live 2026-12-22 on MrBeast6000: 7,271 reactions / 715 comments /
  2026-07-07, same as the post on the page). The Reels tab cannot be framed (X-Frame) or fetched in-page.
Signed out, Facebook hides the Reels tab: the card says so.
"""

import json
import re

READ_JS = r"""
(() => {
  const S = window.__cmpQa = {state: 'running', error: '', done: false, user: null, posts: [], reels: [], needsPosts: false};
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
        note: '', profile: BASE, signedOut: /\bLog In\b/.test(body.slice(0, 400)) && /Forgot Account\?/.test(body)};
      S.needsPosts = !S.user.signedOut;            // the reels come from CMP (reels())
      S.state = 'done'; S.done = true;
    } catch (e) { fail(String(e && e.message || e)); }
  })();
  return 'started';
})()
"""


def read_js(base: str) -> str:
    return READ_JS.replace("%BASE%", json.dumps(base))


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
      "Safari/537.36")
_RE = {"t": re.compile(r'"creation_time":(\d{9,11})'), "likes": re.compile(r'"unified_reactors":\{"count":(\d+)\}'),
       "comments": re.compile(r'"total_comment_count":(\d+)'), "ms": re.compile(r'"playable_duration_in_ms":(\d+)')}


def _count(text: str):
    match = re.match(r"\s*([\d.,]+)\s*([KMB])?", text or "", re.I)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(round(value * {"K": 1e3, "M": 1e6, "B": 1e9}.get((match.group(2) or "").upper(), 1)))


def parse_reel_page(html: str) -> dict:
    """The reel's own numbers from its page (first match = the reel itself)."""
    found = {key: (pattern.search(html or "") or [None, None])[1] for key, pattern in _RE.items()}
    return {"t": int(found["t"] or 0), "likes": int(found["likes"]) if found["likes"] else None,
            "comments": int(found["comments"]) if found["comments"] else None,
            "duration": round(int(found["ms"]) / 1000, 1) if found["ms"] else None}


def reel_tiles(base: str, cookies, limit: int = 12, open_browser=None) -> list[dict]:
    """The newest reels on the page's Reels tab: [{code, views}], read in a hidden browser."""
    if open_browser is None:
        from app.services import profile_scrape

        open_browser = profile_scrape.open_browser
        close = profile_scrape._close
    else:
        close = lambda *_args: None  # noqa: E731
    manager, browser, _context, page = open_browser(cookies or [], ".facebook.com")
    try:
        page.set_viewport_size({"width": 1280, "height": 1400})
        url = base + "&sk=reels_tab" if "profile.php" in base else base.rstrip("/") + "/reels/"
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        tiles = []
        for _ in range(8):
            page.wait_for_timeout(1500)
            tiles = page.evaluate("""() => [...document.querySelectorAll('a[href*="/reel/"]')]
                .map(a => ({h: a.getAttribute('href') || '', t: (a.innerText || '').trim()}))""") or []
            if sum(1 for t in tiles if re.search(r"/reel/\d+", t["h"])) >= limit:
                break
            page.mouse.wheel(0, 2000)
    finally:
        close(manager, browser)
    out, seen = [], set()
    for tile in tiles:
        match = re.search(r"/reel/(\d+)", tile.get("h") or "")
        if not match or match.group(1) in seen:
            continue
        seen.add(match.group(1))
        views = next((_count(line) for line in (tile.get("t") or "").splitlines()
                      if re.fullmatch(r"\s*[\d.,]+\s*[KMB]?\s*", line, re.I)), None)
        out.append({"code": match.group(1), "views": views})
        if len(out) >= limit:
            break
    return out


def fetch_reel(code: str, cookies, fetch=None) -> dict:
    """One reel page as a normal page load with the saved session."""
    import urllib.request

    headers = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
               "Accept-Language": "en-US,en;q=0.9", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document",
               "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1", "Upgrade-Insecure-Requests": "1",
               "Cookie": "; ".join(f"{c['name']}={c['value']}" for c in (cookies or []) if c.get("name"))}
    url = f"https://www.facebook.com/reel/{code}/"
    if fetch is not None:
        return parse_reel_page(fetch(url, headers))
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        return parse_reel_page(response.read().decode("utf-8", "replace"))


def reels(base: str, cookies=None, limit: int = 12, open_browser=None, fetch=None) -> list[dict]:
    """The page's newest reels as raw posts (views, likes, comments, length, date). Blocking - worker thread."""
    from concurrent.futures import ThreadPoolExecutor

    if cookies is None:
        from app.services import platform_sessions

        cookies = platform_sessions.load_cookies("facebook")
    tiles = reel_tiles(base, cookies, limit, open_browser=open_browser)

    def one(tile):
        try:
            info = fetch_reel(tile["code"], cookies, fetch=fetch)
        except Exception:  # noqa: BLE001 - one reel failing keeps the others
            info = {"t": 0, "likes": None, "comments": None, "duration": None}
        return {"code": tile["code"], "type": 2, "views": tile["views"], "likes": info["likes"],
                "comments": info["comments"], "duration": info["duration"], "t": info["t"], "caption": "",
                "audio": "", "location": "", "pinned": False}

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(one, tiles))
