"""v1.64.0 Quick Creator Analytics in the in-app browser (owner request 2026-12-22, owner's own mockup).

``QuickAnalyticsController`` (one per ``ProfileBrowserPanel``) polls the page every ``POLL_MS``:

1. ``card.POLL_JS`` -> page URL, whether the card is on the page, a pressed "+ Add & Link Creator";
2. on an Instagram profile (``instagram.com/<user>/`` and its tabs) it draws the card at once ("Reading real
   data…"), starts the in-page reader (``quick_analytics_ig.read_js``) and polls it until done; the raw data is turned
   into the 10 metrics by ``quick_analytics.compute`` and drawn (the result is kept per user for this session);
3. Instagram redraws its page often (SPA): a missing card is drawn again from the kept result;
4. "+ Add & Link Creator" emits ``addRequested(summary, asset_ids)``; the Creators page saves the creator and links
   the assets, then calls ``saved(...)`` which updates the card.

Platforms: Instagram profiles, YouTube channels (``quick_analytics_yt``), TikTok and Facebook (see their readers).
"""

from __future__ import annotations

import json
import re
import time

from PySide6.QtCore import QObject, QTimer, Signal

from app.services import quick_analytics as qa
from app.services import quick_analytics_card as card
from app.services import quick_analytics_ig as ig

POLL_MS = 1200
READ_TIMEOUT_S = 60
IG_RESERVED = {"p", "reel", "reels", "explore", "stories", "accounts", "direct", "tv", "about", "legal", "developer",
               "challenge", "web", "graphql", "api", "emails", "session", "notifications", "your_activity"}


FB_RESERVED = {"watch", "reel", "reels", "groups", "events", "marketplace", "login", "login.php", "photo", "photo.php",
               "story.php", "permalink.php", "gaming", "pages", "settings", "notifications", "messages", "friends",
               "home.php", "search", "bookmarks", "saved", "memories", "help", "privacy", "policies", "ads", "business",
               "live", "stories", "hashtag", "share", "sharer", "dialog", "plugins", "media", "people"}


def _ignore(_result) -> None:
    pass


def profile_of(url: str) -> tuple[str, str]:
    """(platform, username) of a creator profile page, or ("", "")."""
    match = re.match(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?(?:(?:reels|tagged|saved|featured)/?)?"
                     r"(?:[?#].*)?$", url or "")
    if match and match.group(1).lower() not in IG_RESERVED:
        return "instagram", match.group(1)
    match = re.match(r"https?://(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9._]{2,24})/?(?:[?#].*)?$", url or "")
    if match:
        return "tiktok", match.group(1)
    match = re.match(r"https?://(?:www\.|m\.|web\.)?facebook\.com/(profile\.php\?id=\d+|[A-Za-z0-9.]{3,80})"
                     r"/?(?:(?:reels|videos|about|photos)/?)?(?:[?#].*)?$", url or "")
    if match and match.group(1).split("?")[0].lower() not in FB_RESERVED:
        return "facebook", match.group(1)
    from app.services.channel_insights import channel_base

    base = channel_base(url or "")
    if base:
        return "youtube", base.split("youtube.com/", 1)[1]
    return "", ""


def reader_js(platform: str, username: str) -> str:
    if platform == "facebook":
        from app.services import quick_analytics_fb as fb

        return fb.read_js("https://www.facebook.com/" + username)
    if platform == "tiktok":
        from app.services import quick_analytics_tt as tt

        return tt.read_js(username)
    if platform == "youtube":
        from app.services import quick_analytics_yt as yt

        return yt.read_js("https://www.youtube.com/" + username)
    return ig.read_js(username)


_PHOTO_CACHE: dict[tuple[str, float], str] = {}


def _photo_uri(path: str, size: int = 56) -> str:
    """An asset's own picture as a small data: URL (the page cannot load local files)."""
    import base64
    import os

    if not path or not os.path.isfile(path):
        return ""
    key = (path, os.path.getmtime(path))
    if key not in _PHOTO_CACHE:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
        from PySide6.QtGui import QImage

        image = QImage(path)
        if image.isNull():
            _PHOTO_CACHE[key] = ""
        else:
            image = image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer, "JPEG", 85)
            _PHOTO_CACHE[key] = "data:image/jpeg;base64," + base64.b64encode(bytes(data)).decode("ascii")
    return _PHOTO_CACHE[key]


def _assets() -> list[dict]:
    """CMP's assets for the Link Assets list: name, platform key and the asset's real picture (v1.64.1)."""
    try:
        from app.storage.library_store import library_store

        out = []
        for a in library_store().list_assets():
            if a.id is None:
                continue
            platform = (getattr(a, "platform", "") or "").strip().lower()
            out.append({"id": int(a.id), "name": a.name or a.handle or f"Asset {a.id}", "platform": platform,
                        "photo": _photo_uri(getattr(a, "avatar_path", "") or "")})
        return out
    except Exception:  # noqa: BLE001
        return []


class QuickAnalyticsController(QObject):
    addRequested = Signal(object, object)       # summary dict, [asset ids]
    postsReady = Signal(str, object, object)    # key, raw page read, posts (from the worker thread)

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self.key = ""                    # "instagram:<user>" on screen
        self.results: dict[str, dict] = {}   # key -> {"state", "metrics", "user", "error"}
        self.reading: dict[str, float] = {}  # key -> start time of the in-page read
        self.status: dict[str, str] = {}
        self.in_cmp: dict[str, bool] = {}
        self.busy_keys: set[str] = set()
        self.selected: dict[str, list[int]] = {}
        self._busy = False
        self.in_cmp_check = None             # callable(platform, username) -> bool (the Creators page sets it)
        self.can_add = False                 # True where "+ Add & Link Creator" is handled (the Creators page)
        self.postsReady.connect(self._posts_done)

    # ----- session
    def start(self) -> None:
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
        self.key = ""
        self._busy = False
        self.reading.clear()

    # ----- polling
    def poll(self) -> None:
        panel = self.panel
        if self._busy or not panel.page_ready() or not panel.isVisible():
            return
        self._busy = True
        script = card.POLL_JS
        if self.key in self.reading:
            script = "(() => { const p = " + card.POLL_JS.strip() + "; const r = " + ig.POLL_JS + \
                     "; return JSON.stringify({page: JSON.parse(p), read: r}); })()"
        try:
            panel.view.runJavaScript(script, self._polled)
        except (RuntimeError, TypeError, AttributeError):
            self._busy = False

    def _polled(self, result) -> None:
        self._busy = False
        data = ig.parse_poll(result)
        if "page" in data:
            self.handle(data.get("page") or {}, ig.parse_poll(data.get("read")))
        else:
            self.handle(data, None)

    def _run(self, script: str) -> bool:
        try:
            self.panel.view.runJavaScript(script, _ignore)   # the Qt WebView2 plugin needs a callback
            return True
        except (RuntimeError, TypeError, AttributeError):
            return False

    def handle(self, page: dict, read: dict | None = None) -> str:
        """One poll -> the script that was run ("" when nothing had to be sent)."""
        platform, username = profile_of(page.get("href") or "")
        key = f"{platform}:{username.lstrip('@').lower()}" if platform else ""
        if key != self.key:
            self.key = key
            if not key:
                return card.REMOVE_JS if self._run(card.REMOVE_JS) else ""
        if not key:
            return ""
        if key in self.reading:
            if read and read.get("done"):
                self.reading.pop(key, None)
                if read.get("needsPosts") and read.get("state") == "done":
                    self._fetch_posts(key, username, read)
                else:
                    self._finish(key, read)
            elif time.monotonic() - self.reading[key] > READ_TIMEOUT_S:
                self.reading.pop(key, None)
                self.results[key] = {"state": "error", "error": "Instagram did not answer in time - reopen the profile"}
            else:
                if not page.get("present") and page.get("header"):
                    return self._draw(key)
                return ""
        action = page.get("action")
        if isinstance(action, dict) and action.get("type") == "add" and key in self.results:
            return self._add(key, [int(x) for x in action.get("assets") or [] if str(x).lstrip("-").isdigit()])
        if key not in self.results:
            if not page.get("header"):
                return ""                       # the profile is still loading
            self.results[key] = {"state": "loading"}
            self.reading[key] = time.monotonic()
            self._run(reader_js(platform, username))
            return self._draw(key)
        if not page.get("present") and page.get("header"):
            return self._draw(key)
        return ""

    fetch_posts = None          # tests swap it: callable(platform, username) -> list of raw posts

    def _fetch_posts(self, key: str, username: str, read: dict) -> None:
        """TikTok: the page gave the profile numbers, the newest videos come from a worker thread."""
        import threading

        platform = key.partition(":")[0]
        self.reading[key] = time.monotonic()               # still "reading" (the card keeps its loading line)

        def work():
            try:
                fetch = self.fetch_posts
                if fetch is None:
                    from app.services import quick_analytics_fb as fb
                    from app.services import quick_analytics_tt as tt

                    fetch = lambda plat, name: (fb.reels("https://www.facebook.com/" + name)  # noqa: E731
                                                if plat == "facebook" else tt.videos(name))
                posts = fetch(platform, username)
            except Exception as error:  # noqa: BLE001
                posts = error
            self.postsReady.emit(key, read, posts)

        threading.Thread(target=work, daemon=True).start()

    def _posts_done(self, key: str, read: dict, posts) -> None:
        self.reading.pop(key, None)
        read = dict(read)
        if isinstance(posts, Exception):
            read["posts"] = []
            self.status[key] = f"Videos could not be read: {str(posts)[:80]}"
        else:
            read["posts"] = list(posts or [])
        self._finish(key, read)

    def _finish(self, key: str, read: dict) -> None:
        if read.get("state") != "done" or not read.get("user"):
            error = read.get("error") or "unknown"
            text = {"signed_out": "Sign in to Instagram (Settings > Platform Accounts) to read this profile",
                    "no_user": "This profile could not be found", "rate_limited":
                    "Instagram is busy (rate limit) - try again in a few minutes"}.get(error, f"Could not read: {error}")
            self.results[key] = {"state": "error", "error": text}
        else:
            try:
                computed = qa.compute(read)
            except Exception as error:  # noqa: BLE001
                self.results[key] = {"state": "error", "error": f"Could not compute: {error}"}
            else:
                computed["user"]["platform"] = key.partition(":")[0]
                self.results[key] = {"state": "ready", **computed}
        self._draw(key)

    def payload(self, key: str) -> dict:
        result = self.results.get(key) or {"state": "loading"}
        platform, _sep, username = key.partition(":")
        if key not in self.in_cmp and self.in_cmp_check is not None:
            try:
                self.in_cmp[key] = bool(self.in_cmp_check(platform, username))
            except Exception:  # noqa: BLE001
                self.in_cmp[key] = False
        return {"key": key, "state": result.get("state"), "metrics": result.get("metrics") or [],
                "error": result.get("error") or "", "assets": _assets(), "selected": self.selected.get(key, []),
                "inCmp": self.in_cmp.get(key, False), "busy": key in self.busy_keys,
                "status": self.status.get(key, ""), "reset": key in self.status}

    def _draw(self, key: str) -> str:
        script = card.render_js(self.payload(key))
        return script if self._run(script) else ""

    def _add(self, key: str, asset_ids: list[int]) -> str:
        result = self.results.get(key) or {}
        if result.get("state") != "ready":
            return ""
        self.selected[key] = asset_ids
        if not self.can_add:
            self.status[key] = "Open this profile from Creators to add it"
            return self._draw(key) and "blocked"
        self.busy_keys.add(key)
        self._draw(key)
        self.addRequested.emit(dict(result.get("user") or {}), list(asset_ids))
        return "add"

    def saved(self, platform: str, username: str, ok: bool, message: str) -> None:
        """The Creators page finished an add: update the card (button, status line)."""
        key = f"{platform}:{username.lstrip('@').lower()}"
        self.busy_keys.discard(key)
        if ok:
            self.in_cmp[key] = True
        self.status[key] = message
        if key == self.key:
            self._draw(key)

    def results_for(self, platform: str, username: str) -> dict:
        return self.results.get(f"{platform}:{username.lower()}", {})

    def dump(self) -> str:
        return json.dumps(self.results, default=str)[:2000]
