"""v1.61.0 (owner, mockup mk175/mock_k1) "CMP list": the creator's whole video list, read in the background from
the platform's own list API (no page scrolling), so the Creators page can open straight at the owner's last
uploaded video and show the videos before / after it.

Instagram only for now (its GraphQL reels-tab query, 12 per request). The list is read INSIDE the creator page's own browser (the WebView2 view that is already
signed in to Instagram): ``start_js`` starts an async reader in the page (same-origin ``fetch`` with the page's
cookies), ``POLL_JS`` returns its progress and the items read so far. Qt-free: the widget runs the scripts.

Order: newest first (index 0 = newest post). A refresh reads only until it reaches a post the list already has,
so after the first full read a refresh is one or two requests.
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from app.storage.creator_store import data_dir

REELS_DOC_ID = "30449546781305106"   # PolarisProfileReelsTabContentQuery_connection as of 2026-12-21 (fallback)
PAGE_PAUSE_MS = 350     # between list requests (12 reels each, ~0.6 s per request): gentle on the rate limit
WINDOW = 30             # videos shown on each side of the last uploaded video


@dataclass
class FeedItem:
    code: str                  # Instagram shortcode
    url: str
    thumb: str = ""
    views: int | None = None
    likes: int | None = None
    taken_at: int = 0          # unix seconds (0 = unknown)
    caption: str = ""

    @property
    def key(self) -> str:
        return f"instagram:{self.code}"

    def date_text(self) -> str:
        if not self.taken_at:
            return ""
        stamp = time.localtime(self.taken_at)
        return time.strftime("%b %d", stamp).replace(" 0", " ") + (
            "" if stamp.tm_year == time.localtime().tm_year else time.strftime(", %Y", stamp))


def format_views(value) -> str:
    if value is None:
        return ""
    value = int(value)
    for size, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if value >= size:
            text = f"{value / size:.1f}".rstrip("0").rstrip(".")
            return f"{text}{suffix}"
    return str(value)


# ---------------------------------------------------------------- the in-page reader
_READER_JS = r"""
(() => {
  const S = window.__cmpFeed = {state: 'running', items: [], error: '', done: false, pages: 0, stop: false};
  const ARGS = %ARGS%;
  const known = new Set(ARGS.known || []);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const grab = (text, re) => ((text || '').match(re) || [])[1] || '';
  // v1.61.1 (tested on the owner's PC 2026-12-21): Instagram's old REST list endpoints answer 404 now; the reels tab
  // itself uses the GraphQL query PolarisProfileReelsTabContentQuery_connection (12 reels per page). Its doc id comes
  // from the page's own module (falls back to the id seen on 2026-12-21), the tokens from the page's HTML.
  const pick = (node) => {
    const m = (node && (node.media || node)) || {};
    if (!m.code) { return null; }
    const cands = ((m.image_versions2 || {}).candidates || []).slice().sort((a, b) => a.width - b.width);
    const thumb = (cands.find((c) => c.width >= 320) || cands[cands.length - 1] || {}).url || '';
    let t = m.taken_at || 0;
    if (!t && m.pk) { try { t = Math.floor((Number(BigInt(m.pk) >> 23n) + 1314220021721) / 1000); } catch (e) { t = 0; } }
    const views = m.play_count ?? m.ig_play_count ?? m.view_count ?? null;
    return {code: m.code, thumb: thumb, views: views, likes: m.like_count ?? null, t: t,
            cap: ((m.caption || {}).text || '').slice(0, 300),
            pinned: (m.clips_tab_pinned_user_ids || []).length > 0};
  };
  const fail = (text) => { S.state = 'error'; S.error = text; S.done = true; };
  (async () => {
    try {
      let doc = '';
      try { doc = String(window.require('PolarisProfileReelsTabContentQuery_connection_instagramRelayOperation')); }
      catch (e) { doc = ''; }
      if (!/^\d+$/.test(doc)) { doc = ARGS.doc; }
      const html = document.documentElement.innerHTML;
      const dt = grab(html, /"DTSGInitialData",\[\],\{"token":"([^"]+)"/);
      const lsd = grab(html, /"LSD",\[\],\{"token":"([^"]+)"/);
      const csrf = decodeURIComponent(grab(document.cookie, /(?:^|; )csrftoken=([^;]*)/));
      if (!dt) { return fail('signed_out'); }
      let uid = location.pathname.toLowerCase().startsWith('/' + ARGS.user.toLowerCase() + '/')
        ? grab(html, /"profile_id":"(\d+)"/) : '';
      if (!uid) {
        const r = await fetch('/' + encodeURIComponent(ARGS.user) + '/', {credentials: 'include'});
        if (r.status === 429) { return fail('rate_limited'); }
        uid = grab(await r.text(), /"profile_id":"(\d+)"/);
      }
      if (!uid) { return fail('no_user'); }
      let after = null, guard = 0;
      while (!S.stop && guard++ < 600) {
        const vars = {after: after, before: null, data: {include_feed_video: true, page_size: 12, target_user_id: uid},
          first: 12, last: null, showProductTagBadge: true, id: uid,
          __relay_internal__pv__PolarisProductTagIndicatorEnabledrelayprovider: true,
          __relay_internal__pv__PolarisFeaturesViewCountEnabledrelayprovider: true,
          __relay_internal__pv__PolarisShortDramaEnabledrelayprovider: true};
        const body = new URLSearchParams({fb_dtsg: dt, lsd: lsd, doc_id: doc, variables: JSON.stringify(vars),
          fb_api_req_friendly_name: 'PolarisProfileReelsTabContentQuery_connection', fb_api_caller_class: 'RelayModern',
          server_timestamps: 'true', __a: '1', __comet_req: '7'});
        const r = await fetch('/graphql/query', {method: 'POST', credentials: 'include', body: body.toString(),
          headers: {'Content-Type': 'application/x-www-form-urlencoded', 'X-FB-LSD': lsd, 'X-CSRFToken': csrf,
                    'X-IG-App-ID': '936619743392459',
                    'X-FB-Friendly-Name': 'PolarisProfileReelsTabContentQuery_connection'}});
        if (r.status === 429) { return fail('rate_limited'); }
        if (!r.ok) { return fail('list_' + r.status); }
        let conn = null;
        try { conn = (await r.json()).data.fetch__XDTUserDict.clips_connection; } catch (e) { conn = null; }
        if (!conn) { return fail(S.pages ? 'rate_limited' : 'list_format'); }
        S.pages += 1;
        let hitKnown = false;
        for (const edge of conn.edges || []) {
          const it = pick(edge && edge.node);
          if (!it) { continue; }
          if (known.has(it.code)) { if (!it.pinned) { hitKnown = true; } continue; }
          if (!S.items.some((x) => x.code === it.code)) { S.items.push(it); }
        }
        if (hitKnown) { break; }                      // a refresh: reached the posts CMP already has
        const info = conn.page_info || {};
        if (!info.has_next_page || !info.end_cursor) { S.complete = true; break; }
        after = info.end_cursor;
        await sleep(ARGS.pause);
      }
      S.state = S.stop ? 'stopped' : 'done'; S.done = true;
    } catch (e) { fail('error: ' + (e && e.message || e)); }
  })();
  return 'started';
})()
"""

POLL_JS = ("(() => { const S = window.__cmpFeed; if (!S) { return ''; } "
           "return JSON.stringify({state: S.state, error: S.error, done: S.done, pages: S.pages, total: S.total || 0, "
           "complete: !!S.complete, items: S.items}); })()")
STOP_JS = "window.__cmpFeed && (window.__cmpFeed.stop = true);"


def start_js(username: str, known_codes=(), pause_ms: int = PAGE_PAUSE_MS, doc_id: str = REELS_DOC_ID) -> str:
    args = {"user": (username or "").lstrip("@"), "known": list(known_codes or ()), "pause": int(pause_ms),
            "doc": str(doc_id)}
    return _READER_JS.replace("%ARGS%", json.dumps(args, ensure_ascii=True))


def parse_poll(result) -> dict:
    """The reader's progress: ``{"state", "error", "done", "pages", "total", "complete", "items": [FeedItem]}``
    ({} = no reader in the page)."""
    if not result:
        return {}
    try:
        data = json.loads(result) if isinstance(result, str) else dict(result)
    except (TypeError, ValueError):
        return {}
    items = []
    for raw in data.get("items") or []:
        code = str((raw or {}).get("code") or "")
        if not code:
            continue
        items.append(FeedItem(code, f"https://www.instagram.com/reel/{code}/", str(raw.get("thumb") or ""),
                              _int(raw.get("views")), _int(raw.get("likes")), _int(raw.get("t")) or 0,
                              " ".join(str(raw.get("cap") or "").split())))
    data["items"] = items
    return data


def _int(value):
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def error_text(code: str) -> str:
    if code == "rate_limited":
        return "Instagram is limiting requests right now - try Refresh in a few minutes"
    if code == "private":
        return "This account is private"
    if code == "signed_out":
        return "Instagram is not signed in here - open the Instagram view, sign in, then Refresh"
    if code == "no_user":
        return "Instagram did not return this profile"
    if code.startswith("list_4") or code == "list_format":
        return "Instagram did not return the reels list (" + code + ") - try Refresh in a minute"
    return "Could not read the video list (" + code + ")"


# ---------------------------------------------------------------- order helpers
def merge(old: list[FeedItem], fresh: list[FeedItem], full: bool) -> list[FeedItem]:
    """New list, newest first. ``full`` = ``fresh`` is the whole list (replaces ``old``); else ``fresh`` holds only
    posts newer than ``old`` (a refresh) and goes on top. Counts / thumbnails of known posts are not re-read."""
    if full:
        merged, seen = [], set()
        for item in fresh:
            if item.code not in seen:
                seen.add(item.code)
                merged.append(item)
    else:
        codes = {item.code for item in old}
        merged = [item for item in fresh if item.code not in codes] + list(old)
    merged.sort(key=lambda item: item.taken_at or 0, reverse=True)   # pinned posts fall back into date order
    return merged


def index_of(items: list[FeedItem], key: str) -> int:
    code = (key or "").partition(":")[2]
    for index, item in enumerate(items):
        if item.code == code:
            return index
    return -1


def window(items: list[FeedItem], anchor: int, direction: str = "older", size: int = WINDOW) -> list[FeedItem]:
    """The videos shown around the last uploaded one (``anchor``, -1 = none): the anchor itself first, then
    ``size`` OLDER posts (below it on the creator's page) or ``size`` NEWER posts (above it, nearest first)."""
    if anchor < 0:
        return list(items[:size])
    if direction == "newer":
        start = max(0, anchor - size)
        return [items[anchor]] + list(reversed(items[start:anchor]))
    return list(items[anchor:anchor + size + 1])


# ---------------------------------------------------------------- store
_SCHEMA = """
CREATE TABLE IF NOT EXISTS feed_items (
    creator_key TEXT NOT NULL,
    code        TEXT NOT NULL,
    thumb       TEXT NOT NULL DEFAULT '',
    views       INTEGER,
    likes       INTEGER,
    taken_at    INTEGER NOT NULL DEFAULT 0,
    caption     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (creator_key, code)
);
CREATE TABLE IF NOT EXISTS feed_meta (
    creator_key TEXT PRIMARY KEY,
    updated_at  REAL NOT NULL DEFAULT 0,
    complete    INTEGER NOT NULL DEFAULT 0,
    total       INTEGER NOT NULL DEFAULT 0
);
"""


class FeedStore:
    """``<data dir>\\creator_feed.db`` (own file: never touches creators.db)."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "creator_feed.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def load(self, key: str) -> list[FeedItem]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM feed_items WHERE creator_key = ? ORDER BY taken_at DESC, rowid ASC",
                              (key,)).fetchall()
        return [FeedItem(row["code"], f"https://www.instagram.com/reel/{row['code']}/", row["thumb"], row["views"],
                         row["likes"], row["taken_at"], row["caption"]) for row in rows]

    def meta(self, key: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT * FROM feed_meta WHERE creator_key = ?", (key,)).fetchone()
        return dict(row) if row else {}

    def save(self, key: str, items: list[FeedItem], complete: bool, total: int = 0, now: float | None = None) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM feed_items WHERE creator_key = ?", (key,))
            db.executemany("INSERT OR REPLACE INTO feed_items (creator_key, code, thumb, views, likes, taken_at, caption) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)",
                           [(key, item.code, item.thumb, item.views, item.likes, item.taken_at, item.caption)
                            for item in items])
            db.execute("INSERT OR REPLACE INTO feed_meta (creator_key, updated_at, complete, total) VALUES (?, ?, ?, ?)",
                       (key, time.time() if now is None else now, 1 if complete else 0, int(total or 0)))

    def forget(self, key: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM feed_items WHERE creator_key = ?", (key,))
            db.execute("DELETE FROM feed_meta WHERE creator_key = ?", (key,))


def feed_store() -> FeedStore:
    return FeedStore()


def updated_text(updated_at: float, now: float | None = None) -> str:
    if not updated_at:
        return "never read"
    seconds = max(0, int((time.time() if now is None else now) - updated_at))
    if seconds < 60:
        return "list updated just now"
    if seconds < 3600:
        return f"list updated {seconds // 60} min ago"
    if seconds < 86400:
        return f"list updated {seconds // 3600} h ago"
    return f"list updated {seconds // 86400} d ago"
