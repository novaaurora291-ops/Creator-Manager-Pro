"""v1.61.0 (owner, mockup mk175/mock_k1) "CMP list": the creator's whole video list, read in the background from
the platform's own list API (no page scrolling), so the Creators page can open straight at the owner's last
uploaded video and show the videos before / after it.

Instagram only for now. The list is read INSIDE the creator page's own browser (the WebView2 view that is already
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

PAGE_SIZE = 50          # clips/user page size (feed/user caps at 33)
PAGE_PAUSE_MS = 700     # between list requests: gentle on Instagram's rate limit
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
  const cookie = (name) => { const m = document.cookie.match('(?:^|; )' + name + '=([^;]*)'); return m ? decodeURIComponent(m[1]) : ''; };
  const H = {'X-IG-App-ID': '936619743392459', 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': cookie('csrftoken'),
             'Accept': '*/*'};
  const pick = (m) => {
    if (!m || !m.code) { return null; }
    const video = m.media_type === 2 || m.product_type === 'clips' || !!m.video_versions;
    if (!video) { return null; }
    const cands = ((m.image_versions2 || {}).candidates || []).slice().sort((a, b) => a.width - b.width);
    const thumb = (cands.find((c) => c.width >= 320) || cands[cands.length - 1] || {}).url || '';
    const views = m.play_count ?? m.ig_play_count ?? m.view_count ?? m.video_view_count ?? null;
    return {code: m.code, thumb: thumb, views: views, likes: m.like_count ?? null, t: m.taken_at || 0,
            cap: ((m.caption || {}).text || '').slice(0, 300)};
  };
  const add = (list) => {
    let hitKnown = false;
    for (const m of list) {
      const it = pick(m);
      if (!it) { continue; }
      const pinned = ((m.clips_tab_pinned_user_ids || []).length + (m.timeline_pinned_user_ids || []).length) > 0;
      if (known.has(it.code)) { if (!pinned) { hitKnown = true; } continue; }
      if (!S.items.some((x) => x.code === it.code)) { S.items.push(it); }
    }
    return hitKnown;
  };
  const fail = (text) => { S.state = 'error'; S.error = text; S.done = true; };
  (async () => {
    try {
      let r = await fetch('/api/v1/users/web_profile_info/?username=' + encodeURIComponent(ARGS.user),
                          {headers: H, credentials: 'include'});
      if (r.status === 429) { return fail('rate_limited'); }
      if (!r.ok) { return fail('profile_' + r.status); }
      const user = ((await r.json()).data || {}).user || {};
      if (!user.id) { return fail('no_user'); }
      if (user.is_private && !user.followed_by_viewer) { return fail('private'); }
      S.total = (user.edge_owner_to_timeline_media || {}).count || 0;
      let route = 'clips', maxId = '', guard = 0;
      while (!S.stop && guard++ < 400) {
        let list = [], more = false, next = '';
        if (route === 'clips') {
          const body = new URLSearchParams({target_user_id: user.id, page_size: String(ARGS.size), include_feed_video: 'true'});
          if (maxId) { body.set('max_id', maxId); }
          r = await fetch('/api/v1/clips/user/', {method: 'POST', headers: Object.assign({'Content-Type':
                          'application/x-www-form-urlencoded'}, H), body: body.toString(), credentials: 'include'});
          if (!r.ok && !maxId && r.status !== 429) { route = 'feed'; continue; }
          if (r.status === 429) { return fail('rate_limited'); }
          if (!r.ok) { return fail('list_' + r.status); }
          const j = await r.json();
          list = (j.items || []).map((x) => x.media || x);
          if (!maxId && !list.length) { route = 'feed'; continue; }
          more = !!(j.paging_info || {}).more_available; next = (j.paging_info || {}).max_id || '';
        } else {
          r = await fetch('/api/v1/feed/user/' + user.id + '/?count=33' + (maxId ? '&max_id=' + encodeURIComponent(maxId) : ''),
                          {headers: H, credentials: 'include'});
          if (r.status === 429) { return fail('rate_limited'); }
          if (!r.ok) { return fail('list_' + r.status); }
          const j = await r.json();
          list = j.items || [];
          more = !!j.more_available; next = j.next_max_id || '';
        }
        S.pages += 1; S.route = route;
        // a refresh stops at the page that reached a (not pinned) post CMP already has
        if (add(list)) { break; }
        if (!more || !next) { S.complete = true; break; }
        maxId = next;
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


def start_js(username: str, known_codes=(), size: int = PAGE_SIZE, pause_ms: int = PAGE_PAUSE_MS) -> str:
    args = {"user": (username or "").lstrip("@"), "known": list(known_codes or ()), "size": int(size),
            "pause": int(pause_ms)}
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
    if code.startswith("profile_4") or code == "no_user":
        return "Instagram did not return this profile (are you signed in on the Instagram page?)"
    if code.startswith("list_4"):
        return "Instagram asked for a sign-in - open the Instagram view and sign in, then Refresh"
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
