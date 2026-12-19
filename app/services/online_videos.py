"""v1.46.0 "Online mix": a linked creator's latest videos read from their profile page (Qt-free, no widgets).

When an Asset is picked in the Video Manager, each linked creator's ONLINE videos are listed next to the Excel /
library (DB) videos. This module lists one creator's profile videos; ``app.services.online_queue`` runs it on worker
threads and the page mixes the results in.

Code paths reused (no new scraper where the app already has one):
- YouTube + TikTok: yt-dlp ``extract_flat`` (= ``--flat-playlist``) on the profile URL, with the SAME options the
  v1.24 / v1.44 code uses: Settings > Platform Accounts cookies put into yt-dlp's in-memory cookie jar
  (``video_media.platform_cookies``, never written to disk / logged), ``video_media._SilentLogger``, TikTok
  ``curl_cffi`` impersonation + rotated desktop UA and FB / IG desktop headers from ``downloader``. YouTube reads the
  channel's /shorts tab, falling back to /videos when the channel has no Shorts.
- Instagram: ``instagram_profile.fetch_instagram_profile`` (saved Instagram session in headless Edge / Chrome, else the
  public web_profile_info API) - the same fetch Bulk Import uses; yt-dlp's instagram:user extractor is broken.
- Facebook: yt-dlp has no page / profile video list ("Unsupported URL"), so the page's own /videos/ tab is read like
  ``platform_profiles.fetch_facebook`` does (``platform_sessions._request`` + NAVIGATE_HEADERS + saved Facebook cookies)
  and the video nodes in its embedded JSON are parsed (id, permalink, thumbnail, play count, reactions, duration).

Per creator at most ``ONLINE_LIMIT`` videos (newest first). Results are cached as JSON under
``<data dir>/online_videos/`` (CMP_DATA_DIR-aware) for ``CACHE_TTL_S``; "Refresh online" bypasses the cache.
Every function here returns a result instead of raising: a blocked / login-only profile becomes ``error`` text.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

ONLINE_LIMIT = 30                 # newest videos per creator (owner: "latest 30")
CACHE_TTL_S = 6 * 3600            # disk cache lifetime; "Refresh online" re-fetches at once
FETCH_PARALLEL = 2                # creators fetched at the same time
CACHE_VERSION = 1
PLATFORM_LABELS = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}
_YT_TABS = ("videos", "shorts", "streams", "featured", "playlists", "community", "about", "live", "podcasts")


@dataclass
class OnlineVideo:
    platform: str                  # instagram | tiktok | youtube | facebook
    video_id: str
    url: str
    title: str = ""
    thumbnail_url: str = ""
    views: int | None = None       # None = the platform did not report it
    likes: int | None = None
    duration: float = 0.0
    published: str = ""            # yyyy-mm-dd or ""
    kind: str = ""                 # v1.47.0 YouTube: short | video | live ("" = not known / other platforms)
    comments: int | None = None    # v1.51.0 filled by the per-video stats pass (None = not read)
    stats_at: float = 0.0          # v1.51.0 time.time() the per-video stats were read (0 = never; listing counts only)

    @property
    def needs_stats(self) -> bool:
        """v1.51.0: a listed video whose views or likes are missing and whose own page was not read yet."""
        return self.stats_at <= 0 and bool(self.url) and (self.views is None or self.likes is None)

    @property
    def key(self) -> str:
        """Duplicate key, same form as ``clipboard_import.video_key`` ("youtube:<id>")."""
        return f"{self.platform}:{self.video_id}"


@dataclass
class OnlineTarget:
    """Which profile to read for one linked creator (built by the page from the creator record)."""

    handle: str                    # "@name" as the creator filter lists it
    platform: str = ""
    url: str = ""
    error: str = ""                # no usable profile (shown instead of fetching)


@dataclass
class OnlineResult:
    handle: str
    platform: str = ""
    profile_url: str = ""
    videos: list[OnlineVideo] = field(default_factory=list)
    error: str = ""
    fetched_at: float = 0.0        # time.time() of the fetch
    # v1.47.0 scrape filter + Clipro-style counters (found = listed, checked = count-filtered, matched = kept)
    filter_key: str = ""
    found: int = 0
    checked: int = 0
    matched: int = 0
    complete: bool = False         # the whole profile was listed
    stopped: bool = False          # Stop pressed: what was found is kept
    full: bool = False             # a "Full scrape" run
    source: str = "network"        # network | stored (served from online_scrape.db, no new scrape)
    note: str = ""                 # v1.53.0: why the browser scroll was skipped (e.g. "session expired"), not cached

    @property
    def ok(self) -> bool:
        return not self.error

    def to_dict(self) -> dict:
        return {"version": CACHE_VERSION, "handle": self.handle, "platform": self.platform,
                "profile_url": self.profile_url, "fetched_at": self.fetched_at, "filter_key": self.filter_key,
                "complete": self.complete, "videos": [asdict(video) for video in self.videos]}

    @classmethod
    def from_dict(cls, data: dict) -> "OnlineResult":
        videos = []
        for item in data.get("videos") or []:
            try:
                videos.append(OnlineVideo(**{key: item.get(key) for key in OnlineVideo.__dataclass_fields__
                                             if key in item}))
            except TypeError:
                continue
        result = cls(str(data.get("handle") or ""), str(data.get("platform") or ""),
                     str(data.get("profile_url") or ""), videos, "", float(data.get("fetched_at") or 0))
        result.filter_key = str(data.get("filter_key") or "")
        result.complete = bool(data.get("complete"))
        result.matched = len(videos)
        return result


def handle_key(handle) -> str:
    return str(handle or "").strip().lstrip("@").strip().lower()


def format_count(value: int | None) -> str:
    """'124K' style (same as the library cards); None -> '—' (not reported)."""
    if value is None:
        return "—"
    from app.services.video_import import format_count as fmt

    return fmt(int(value)) or "0"


# ---------------------------------------------------------------- targets
def target_for(handle: str, creator) -> OnlineTarget:
    """The profile to read for a linked creator (``creator`` = saved / demo record or None)."""
    if creator is None:
        return OnlineTarget(handle, error="no saved creator profile (add the creator on the Creators page)")
    from app.services.profile_urls import resolve_creator

    target = resolve_creator(creator)
    if not target.ok:
        return OnlineTarget(handle, target.platform, error="no profile URL saved for this creator")
    return OnlineTarget(handle, target.platform, target.url)


# ---------------------------------------------------------------- cache
def cache_dir() -> Path:
    from app.storage.creator_store import data_dir

    return data_dir() / "online_videos"


def cache_path(target: OnlineTarget) -> Path:
    digest = hashlib.sha1(f"{target.platform}|{target.url}".encode("utf-8")).hexdigest()[:12]
    safe = re.sub(r"[^a-z0-9._-]+", "_", handle_key(target.handle))[:40] or "creator"
    return cache_dir() / f"{target.platform or 'x'}_{safe}_{digest}.json"


def load_cached(target: OnlineTarget, max_age: float = CACHE_TTL_S, now: float | None = None,
                filter_key: str | None = None) -> OnlineResult | None:
    """A fresh cached result (younger than ``max_age``) or None. v1.47.0: with ``filter_key`` only a result read with
    that scrape filter counts (a v1.46 file without a key counts as the default Top 30)."""
    path = cache_path(target)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return None
    result = OnlineResult.from_dict(data)
    current = time.time() if now is None else now
    if result.fetched_at <= 0 or current - result.fetched_at > max_age or current < result.fetched_at - 60:
        return None
    if filter_key is not None:
        from app.services.scrape_filter import DEFAULT_FILTER

        if (result.filter_key or DEFAULT_FILTER.key()) != filter_key:
            return None
    result.handle = target.handle
    return result


def save_cached(target: OnlineTarget, result: OnlineResult) -> None:
    """Only successful fetches are cached (an error is retried on the next look)."""
    if not result.ok:
        return
    try:
        folder = cache_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = cache_path(target)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(result.to_dict(), ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass


# ---------------------------------------------------------------- yt-dlp profile lists (YouTube, TikTok)
def _thumb(entry: dict) -> str:
    url = str(entry.get("thumbnail") or "")
    if url:
        return url
    thumbs = [item for item in entry.get("thumbnails") or [] if isinstance(item, dict) and item.get("url")]
    if not thumbs:
        return ""
    best = max(thumbs, key=lambda item: (int(item.get("width") or 0) * int(item.get("height") or 0),
                                         thumbs.index(item)))
    return str(best.get("url") or "")


def _count(value) -> int | None:
    try:
        return None if value is None or isinstance(value, bool) else max(0, int(value))
    except (TypeError, ValueError):
        return None


def _date(entry: dict) -> str:
    raw = str(entry.get("upload_date") or "")
    if len(raw) == 8 and raw.isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    stamp = entry.get("timestamp") or entry.get("release_timestamp")
    try:
        return datetime.fromtimestamp(int(stamp)).strftime("%Y-%m-%d") if stamp else ""
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _entry_url(entry: dict, platform: str, handle: str) -> str:
    url = str(entry.get("url") or entry.get("webpage_url") or "")
    if url.startswith(("http://", "https://")):
        return url
    video_id = str(entry.get("id") or "")
    if platform == "youtube" and video_id:
        return f"https://www.youtube.com/watch?v={video_id}"
    if platform == "tiktok" and video_id:
        return f"https://www.tiktok.com/@{handle_key(handle)}/video/{video_id}"
    return ""


def entries_to_videos(info: dict, platform: str, handle: str, limit: int = ONLINE_LIMIT) -> list[OnlineVideo]:
    """Flat-playlist entries -> OnlineVideo (nested tab playlists are flattened; repeats dropped)."""
    videos: list[OnlineVideo] = []
    seen: set[str] = set()

    def walk(node: dict) -> None:
        for entry in node.get("entries") or []:
            if len(videos) >= limit:
                return
            if not isinstance(entry, dict):
                continue
            if entry.get("entries"):
                walk(entry)
                continue
            video_id = str(entry.get("id") or "")
            url = _entry_url(entry, platform, handle)
            if not video_id or not url or video_id in seen:
                continue
            if platform == "youtube" and not re.match(r"^[A-Za-z0-9_-]{11}$", video_id):
                continue          # a channel / playlist row, not a video
            seen.add(video_id)
            title = " ".join(str(entry.get("title") or entry.get("description") or "").split())
            try:
                duration = float(entry.get("duration") or 0)
            except (TypeError, ValueError):
                duration = 0.0
            videos.append(OnlineVideo(platform, video_id, url, title[:300], _thumb(entry),
                                      _count(entry.get("view_count")), _count(entry.get("like_count")), duration,
                                      _date(entry)))

    walk(info or {})
    return videos


def ytdlp_list_options(platform: str, limit: int) -> dict:
    from app.services import downloader, video_media

    opts: dict = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": "in_playlist",
                  "playlistend": int(limit), "socket_timeout": 20, "extractor_retries": 1, "retries": 2,
                  "logger": video_media._SilentLogger(), "cookiefile": None, "lazy_playlist": True}
    if platform == "tiktok":
        opts["http_headers"] = {**downloader.DESKTOP_HEADERS, "User-Agent": random.choice(downloader._TIKTOK_UAS)}
        target = downloader.impersonate_value()
        if target is not None:
            opts["impersonate"] = target
    elif platform in ("facebook", "instagram"):
        opts["http_headers"] = dict(downloader.DESKTOP_HEADERS)
    return opts


def youtube_tab_urls(profile_url: str) -> list[str]:
    """Channel URL -> [/shorts, /videos] (the owner's library is short-form first)."""
    base = profile_url.split("?")[0].rstrip("/")
    parts = base.split("/")
    if parts and parts[-1].lower() in _YT_TABS:
        base = "/".join(parts[:-1])
    return [f"{base}/shorts", f"{base}/videos"]


def list_with_ytdlp(platform: str, urls: list[str], handle: str, limit: int = ONLINE_LIMIT, ydl_class=None,
                    cookies=None) -> tuple[list[OnlineVideo], str]:
    """(videos, error). Tries each URL in order and stops at the first that lists videos."""
    from app.services import video_media

    if ydl_class is None:
        try:
            ydl_class = _yt_dlp_class(None)
        except ImportError:
            return [], "yt-dlp is not installed (run RUN_APP.bat)"
    jar = video_media.platform_cookies(platform) if cookies is None else cookies
    error = ""
    for url in urls:
        try:
            with ydl_class(ytdlp_list_options(platform, limit)) as ydl:
                for cookie in jar:
                    ydl.cookiejar.set_cookie(cookie)     # memory only, like the downloads
                info = ydl.extract_info(url, download=False) or {}
        except Exception as exc:  # noqa: BLE001 - yt-dlp raises many types
            error = friendly_error(str(exc))
            continue
        videos = entries_to_videos(info, platform, handle, limit)
        if videos:
            return videos, ""
        error = error or "no public videos on this profile"
    return [], error or "no public videos on this profile"


def friendly_error(text: str) -> str:
    from app.services import video_media

    lowered = (text or "").lower()
    if "ip address is blocked" in lowered or ("blocked" in lowered and "ip" in lowered):
        return "the platform blocked this connection (IP blocked)"
    if "429" in lowered or "too many requests" in lowered:
        return "the platform is rate-limiting (try Refresh online later)"
    if "unable to extract" in lowered and "secuid" in lowered:
        return "TikTok did not return this profile (blocked or login needed)"
    if "does not exist" in lowered or "404" in lowered or "not found" in lowered:
        return "profile not found"
    return video_media._short_error(text)


# ---------------------------------------------------------------- Facebook page /videos/ tab
_FB_NODE = re.compile(r'\{"node":\{"id":"(\d{6,20})"')
_FB_ATTACH = re.compile(r'"__typename":"Video","id":"(\d{6,20})"')


def _js(text: str) -> str:
    try:
        return json.loads(f'"{text}"')
    except ValueError:
        return text.replace("\\/", "/")


def _first(pattern: str, chunk: str) -> str:
    match = re.search(pattern, chunk)
    return match.group(1) if match else ""


def facebook_videos_url(profile_url: str) -> str:
    base = profile_url.split("?")[0].rstrip("/")
    for tab in ("/videos", "/reels", "/posts", "/about"):
        if base.lower().endswith(tab):
            base = base[: -len(tab)]
    return base + "/videos/"


def parse_facebook_videos(html: str, page_url: str, limit: int = ONLINE_LIMIT) -> list[OnlineVideo]:
    """Video nodes of a Facebook page's /videos/ tab (the JSON the page embeds for its first screen)."""
    page = page_url.split("?")[0].rstrip("/")
    if page.endswith("/videos"):
        page = page[: -len("/videos")]
    videos: list[OnlineVideo] = []
    seen: set[str] = set()
    matches = list(_FB_NODE.finditer(html))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else min(len(html), match.start() + 20000)
        chunk = html[match.start():end]
        if '"playable_duration"' not in chunk and '"play_count"' not in chunk:
            continue          # not a video node (another kind of list on the page)
        video_id = match.group(1)
        if video_id in seen:
            continue
        seen.add(video_id)
        link = _js(_first(r'"canonical_uri_with_fallback":"((?:[^"\\]|\\.)+)"', chunk)) or \
            _js(_first(r'"permalink_url":"((?:[^"\\]|\\.)+)"', chunk))
        if not link.startswith("https://") or "facebook.com" not in link:
            link = f"{page}/videos/{video_id}/"
        if video_id not in link:
            link = f"{page}/videos/{video_id}/"
        title = _js(_first(r'"savable_title":\{"text":"((?:[^"\\]|\\.)*)"', chunk)) or \
            _js(_first(r'"video_title":\{"text":"((?:[^"\\]|\\.)*)"', chunk)) or \
            _js(_first(r'"message":\{"text":"((?:[^"\\]|\\.)*)"', chunk))
        title = " ".join(title.split())
        thumb = _js(_first(r'"image":\{"uri":"((?:[^"\\]|\\.)+)"', chunk)) or \
            _js(_first(r'"preferred_thumbnail":\{"image":\{"uri":"((?:[^"\\]|\\.)+)"', chunk))
        views = _count(_first(r'"play_count":(\d+)', chunk) or None)
        likes = _count(_first(r'"reaction_count":\{"count":(\d+)\}', chunk) or None)
        try:
            duration = float(_first(r'"playable_duration":(\d+)', chunk) or 0)
        except ValueError:
            duration = 0.0
        published = _date({"timestamp": _first(r'"publish_time":(\d+)', chunk) or None})
        videos.append(OnlineVideo("facebook", video_id, link, title[:300], thumb, views, likes, duration, published))
        if len(videos) >= limit:
            return videos
    if not videos:        # older page layout: only post attachments carry the videos
        for match in _FB_ATTACH.finditer(html):
            video_id = match.group(1)
            if video_id in seen:
                continue
            chunk = html[match.start():match.start() + 6000]
            if '"playable_url"' not in chunk:
                continue
            seen.add(video_id)
            title = " ".join(_js(_first(r'"video_title":\{"text":"((?:[^"\\]|\\.)*)"', chunk)).split())
            thumb = _js(_first(r'"preferred_thumbnail":\{"image":\{"uri":"((?:[^"\\]|\\.)+)"', chunk))
            videos.append(OnlineVideo("facebook", video_id, f"{page}/videos/{video_id}/", title[:300], thumb))
            if len(videos) >= limit:
                break
    return videos


def browser_scrape_enabled() -> bool:
    """v1.53.0: the Clipro browser scroll (Instagram / Facebook) runs in the real app; unit tests (CMP_OFFLINE_MEDIA=1)
    never open a browser."""
    import os

    return os.environ.get("CMP_OFFLINE_MEDIA") != "1"


def _scrolled_videos(platform: str, items: list[dict]) -> list[OnlineVideo]:
    videos = []
    for item in items:
        if platform == "instagram" and item.get("is_video") is False:
            continue                                     # a photo post (only on a profile grid, not the reels tab)
        videos.append(OnlineVideo(platform, str(item["id"]), item["url"], " ".join(str(item.get("caption") or "").split())[:300],
                                  item.get("thumbnail") or "", _count(item.get("views")), _count(item.get("likes")),
                                  published=str(item.get("published") or ""), kind="reel",
                                  comments=_count(item.get("comments"))))   # v1.56.0 Clipro: Facebook comments
    return videos


def scroll_profile(platform: str, profile_url: str, limit: int, cookies=None, cancel=None, progress=None,
                   match_cap: int = 0, passes=None) -> tuple[list[OnlineVideo] | None, bool, str]:
    """v1.53.0 Clipro route: scroll the creator's reels tab in the browser with the saved session
    (``profile_scrape``). Returns (videos or None when the route is not available, complete, note)."""
    from app.services import platform_sessions, profile_scrape

    if not browser_scrape_enabled():
        return None, False, ""
    jar = platform_sessions.load_cookies(platform) if cookies is None else cookies
    if not profile_scrape.has_session(platform, jar):
        return None, False, ""
    scrape = profile_scrape.scrape_instagram if platform == "instagram" else profile_scrape.scrape_facebook
    try:
        if match_cap and passes is not None:   # v1.56.0 stop once Max N matching videos are found
            items, complete = scrape(profile_url, max(1, int(limit)), jar, cancel, progress, match_cap=match_cap,
                                     passes=passes)
        else:
            items, complete = scrape(profile_url, max(1, int(limit)), jar, cancel, progress)
    except profile_scrape.ScrapeBlocked as exc:
        return None, False, str(exc)
    except Exception as exc:  # noqa: BLE001 - the old route still answers
        return None, False, friendly_error(str(exc))
    videos = _scrolled_videos(platform, items)
    return (videos, complete, "") if videos else (None, False, "")


def list_facebook(profile_url: str, limit: int = ONLINE_LIMIT, fetch=None, cookies=None) -> tuple[list[OnlineVideo], str]:
    from app.services import platform_sessions

    url = facebook_videos_url(profile_url)
    jar = platform_sessions.load_cookies("facebook") if cookies is None else cookies
    stop = lambda location: any(part in location.lower() for part in ("/login", "/checkpoint"))  # noqa: E731
    try:
        response = platform_sessions._request(fetch or platform_sessions.urllib_fetch, url, jar,
                                              platform_sessions.NAVIGATE_HEADERS, stop=stop)
    except platform_sessions.NetworkError:
        return [], "could not reach Facebook"
    except Exception as exc:  # noqa: BLE001
        return [], friendly_error(str(exc))
    if response.location and stop(response.location):
        return [], "Facebook asked for a login (refresh the Facebook cookies in Settings > Platform Accounts)"
    if response.status == 404:
        return [], "page not found"
    if response.status == 429:
        return [], "Facebook is rate-limiting (try Refresh online later)"
    if response.status >= 400:
        return [], f"Facebook returned HTTP {response.status}"
    videos = parse_facebook_videos(response.body, url, limit)
    if videos:
        return videos, ""
    if "This content isn't available" in response.body or "content_not_found" in response.body:
        return [], "page not found"
    return [], "no public videos found (Facebook may need a login - Settings > Platform Accounts)"


# ---------------------------------------------------------------- Instagram (existing Bulk Import fetch)
def list_instagram(handle: str, limit: int = ONLINE_LIMIT, fetch=None) -> tuple[list[OnlineVideo], str]:
    from app.services import instagram_profile

    try:
        profile = (fetch or instagram_profile.fetch_instagram_profile)(handle_key(handle))
    except instagram_profile.InstagramFetchError as exc:
        return [], str(exc)
    except Exception as exc:  # noqa: BLE001
        return [], friendly_error(str(exc))
    if getattr(profile, "is_private", False):
        return [], "this Instagram account is private"
    videos = []
    for post in profile.posts:
        if not post.is_video or not post.shortcode:
            continue
        videos.append(OnlineVideo("instagram", post.shortcode, f"https://www.instagram.com/reel/{post.shortcode}/",
                                  " ".join(post.caption.split())[:300], "", post.views or None))
        if len(videos) >= limit:
            break
    return videos, ("" if videos else "no public reels returned (Instagram may need a login)")


# ---------------------------------------------------------------- v1.47.0 Clipro scrapers (YouTube, TikTok)
# ported from clipro ec6107c workers/extract_worker.py (_extract_youtube, _tiktok_options, _tiktok_listing,
# _tiktok_video_counts, _extract_tiktok) - Qt-free, cookies in yt-dlp's in-memory jar instead of a cookie file
# (AGENTS rule 5), the filter passed in as a ScrapeFilter instead of Clipro's global config.
TIKTOK_LISTING_TRIES = 3          # Clipro: an empty TikTok listing is tried again, 2 s then 4 s later
_NO_RETRY_WORDS = ("ip address is blocked", "does not exist", "404", "not found", "private", "unsupported url")


class _Stats:
    def __init__(self):
        self.found = self.checked = self.matched = 0
        self.complete = False
        self.stopped = False


def _cancelled(cancel) -> bool:
    try:
        return bool(cancel()) if callable(cancel) else bool(cancel is not None and cancel.is_set())
    except Exception:  # noqa: BLE001
        return False


def youtube_base_url(profile_url: str) -> str:
    base = profile_url.split("?")[0].rstrip("/")
    parts = base.split("/")
    if parts and parts[-1].lower() in _YT_TABS:
        base = "/".join(parts[:-1])
    return base


def youtube_scrape_urls(profile_url: str, kind: str) -> list[str]:
    """Type -> the channel tabs listed, in Clipro's order (Videos -> Shorts -> Live). Each tab is read lazily and the
    next one is opened only while the cap is not reached (a channel home would make yt-dlp resolve every tab in full
    first - about 2 minutes for a big channel such as @NASA)."""
    base = youtube_base_url(profile_url)
    tab = youtube_url_tab(profile_url)
    if tab:
        # v1.56.0 (owner, Clipro reads the URL as given): a tab URL lists ONLY that tab - /shorts gives Shorts only,
        # never Videos / Live first. A bare channel URL keeps the Videos -> Shorts -> Live walk (Clipro's channel home).
        return [f"{base}/{tab}"]
    if kind == "shorts":
        return [f"{base}/shorts"]
    if kind == "videos":
        return [f"{base}/videos"]
    return [f"{base}/videos", f"{base}/shorts", f"{base}/streams"]


def youtube_url_tab(profile_url: str) -> str:
    """v1.56.0 the listing tab a channel URL names: shorts | videos | streams ('' = channel home / other)."""
    parts = str(profile_url or "").split("?")[0].split("#")[0].rstrip("/").split("/")
    last = parts[-1].lower() if parts else ""
    if last in ("shorts", "videos", "streams"):
        return last
    return "streams" if last == "live" and len(parts) > 4 else ""


def _tab_kind(text) -> str:
    lowered = str(text or "").lower().rstrip("/")
    if lowered.endswith("shorts"):
        return "short"
    if lowered.endswith(("live", "streams")):
        return "live"
    if lowered.endswith("videos"):
        return "video"
    return ""


def _is_tab_url(url) -> bool:
    url = str(url or "").split("?")[0].rstrip("/").lower()
    return "youtube.com/" in url and url.rsplit("/", 1)[-1] in ("videos", "shorts", "streams", "live")


def _youtube_walk(ydl, info: dict, tab: str = "", depth: int = 0):
    """Clipro ``_entries``: video entries in order; a channel home lists its tabs as nested playlists (walked in
    order). A tab that comes back as a plain URL entry (flat mode) is opened with the same session."""
    raw = info.get("entries") if isinstance(info, dict) else None
    if raw is None:
        if isinstance(info, dict):
            yield tab, info
        return
    for entry in raw:
        if not entry:
            continue
        if entry.get("_type") == "playlist" and entry.get("entries") is not None:
            yield from _youtube_walk(ydl, entry, _tab_kind(entry.get("title") or entry.get("webpage_url")) or tab,
                                     depth + 1)
        elif depth < 2 and _is_tab_url(entry.get("url") or entry.get("webpage_url")):
            url = entry.get("url") or entry.get("webpage_url")
            try:
                sub = _lazy_listing(ydl, url, 0) or {}
            except Exception:  # noqa: BLE001 - one tab failing must not stop the others
                continue
            yield from _youtube_walk(ydl, sub, _tab_kind(url), depth + 1)
        else:
            yield tab, entry


def is_tiktok_photo_entry(entry: dict) -> bool:
    """v1.56.0 a TikTok photo / slideshow post in the flat profile listing. yt-dlp builds the entry's thumbnails from
    the item's ``video`` covers; a real video always has a ``dynamicCover`` (animated preview), a photo post (its
    ``video`` holds only the cover image, duration 0) never does - checked on 236 posts of 3 profiles, 0 misses.
    No thumbnails at all = unknown = kept (the download step still refuses an audio-only result)."""
    thumbs = [item for item in (entry.get("thumbnails") or []) if isinstance(item, dict)]
    if not thumbs or not any(item.get("id") for item in thumbs):
        return False
    return not any(item.get("id") == "dynamicCover" for item in thumbs)


def entry_to_video(entry: dict, platform: str, handle: str, tab: str = "") -> OnlineVideo | None:
    """One flat-listing entry -> OnlineVideo (None = not a video, e.g. a channel / tab row)."""
    if not isinstance(entry, dict):
        return None
    video_id = str(entry.get("id") or "")
    url = _entry_url(entry, platform, handle)
    if platform == "youtube":
        if not re.match(r"^[A-Za-z0-9_-]{11}$", video_id):
            match = re.search(r"(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{11})", url)
            video_id = match.group(1) if match else ""
        if not video_id:
            return None
        if not url or ("/watch" not in url and "/shorts/" not in url):
            url = f"https://www.youtube.com/watch?v={video_id}"
    elif platform == "tiktok":
        url = url.split("?")[0]
        if is_tiktok_photo_entry(entry) or "/photo/" in url:
            return None                    # v1.56.0 (owner): photo / slideshow posts are skipped, never counted
    if not video_id or not url:
        return None
    title = " ".join(str(entry.get("title") or entry.get("description") or "").split())
    try:
        duration = float(entry.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    kind = ""
    if platform == "youtube":
        kind = tab or ("short" if "/shorts/" in url else "video")
    return OnlineVideo(platform, video_id, url, title[:300], _thumb(entry), _count(entry.get("view_count")),
                       _count(entry.get("like_count")), duration, _date(entry), kind,
                       comments=_count(entry.get("comment_count")))   # v1.56.0 Clipro passes TikTok comments


def _scan(entries, platform: str, handle: str, flt, stats: _Stats, progress=None, cancel=None, lookup=None
          ) -> list[OnlineVideo]:
    """Read listing entries with Clipro's stop rules: Top N = the first N videos; All = the whole profile, stopping
    at Max videos (no filter: first N listed; with a filter: first N matching). Returns every LISTED video (counts
    filled in by ``lookup`` when the filter needs a missing one) - the filter itself is applied by the caller."""
    listed: list[OnlineVideo] = []
    seen: set[str] = set()
    scan_cap = flt.scan_cap()
    match_cap = flt.match_cap()
    shown_cap = 0 if scan_cap >= 9999 else scan_cap
    exhausted = True
    for item in entries:
        tab, entry = item if isinstance(item, tuple) else ("", item)
        if _cancelled(cancel):
            stats.stopped = True
            exhausted = False
            break
        video = entry_to_video(entry, platform, handle, tab)
        if video is None or video.video_id in seen or not flt.kind_ok(platform, video.kind):
            continue
        seen.add(video.video_id)
        if flt.filtering and lookup is not None and flt.needs_lookup(video.views, video.likes):
            counts = lookup(video.url) or {}
            if video.views is None:
                video.views = _count(counts.get("views"))
            if video.likes is None:
                video.likes = _count(counts.get("likes"))
        listed.append(video)
        stats.found += 1
        if flt.filtering:
            stats.checked += 1
        if flt.passes(video.views, video.likes):
            stats.matched += 1
        if progress is not None:
            try:
                progress(stats.found, stats.checked, stats.matched, shown_cap)
            except Exception:  # noqa: BLE001
                pass
        if stats.found >= scan_cap or (match_cap and stats.matched >= match_cap):
            exhausted = False
            break
    stats.complete = exhausted and not stats.stopped
    return listed


def _ydl(ydl_class, options: dict, jar):
    ydl = ydl_class(options)
    for cookie in jar or []:
        try:
            ydl.cookiejar.set_cookie(cookie)     # memory only, never a cookie file
        except Exception:  # noqa: BLE001
            pass
    return ydl


def _yt_dlp_class(ydl_class):
    if ydl_class is not None:
        return ydl_class
    from app.services import ytdlp_exe   # v1.48.1: standalone yt-dlp.exe, library fallback

    return ytdlp_exe.youtube_dl_class()


def youtube_options() -> dict:
    """Clipro _extract_youtube options (flat + lazy, player_client web,tv) + CMP's silent logger."""
    from app.services import video_media

    return {"quiet": True, "no_warnings": True, "skip_download": True, "ignoreerrors": True, "extract_flat": True,
            "lazy_playlist": True, "extractor_args": {"youtube": {"player_client": ["web", "tv"]}},
            "socket_timeout": 20, "logger": video_media._SilentLogger(), "cookiefile": None}


def tiktok_options() -> dict:
    """Clipro _tiktok_options: flat listing, browser identity (curl_cffi impersonation), cookies from memory."""
    from app.services import downloader, video_media

    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "ignoreerrors": True, "extract_flat": True,
            "socket_timeout": 20, "logger": video_media._SilentLogger(), "cookiefile": None,
            "http_headers": {**downloader.DESKTOP_HEADERS, "User-Agent": random.choice(downloader._TIKTOK_UAS)}}
    target = downloader.impersonate_value()
    if target is not None:
        opts["impersonate"] = target
    return opts


def _lazy_listing(ydl, url: str, cap: int) -> dict | None:
    """The tab's listing with its entries still LAZY (``process=False``: yt-dlp fetches the next page only when the
    scan asks for it, so Top 30 of a 5,000-video channel reads one page instead of all - measured 107 s -> ~2 s for
    @NASA). A redirect result (no entries) falls back to the normal processed listing, capped by ``playlistend``."""
    try:
        info = ydl.extract_info(url, download=False, process=False)
    except TypeError:          # a stand-in without the process keyword
        info = None
    if isinstance(info, dict) and info.get("entries") is not None:
        return info
    if cap and cap < 9999:
        try:
            ydl.params["playlistend"] = int(cap)
        except Exception:  # noqa: BLE001
            pass
    return ydl.extract_info(url, download=False)


def scrape_youtube(url: str, handle: str, flt, stats: _Stats, progress=None, cancel=None, ydl_class=None,
                   cookies=None) -> tuple[list[OnlineVideo], str]:
    """[YT FLAT ONLY] (Clipro): titles, ids and the listing's rounded views; no per-video request, no likes. The Type's
    tabs are walked in order in one yt-dlp session; a missing tab (no Shorts / Live) is skipped."""
    from app.services import video_media

    try:
        ydl_class = _yt_dlp_class(ydl_class)
    except ImportError:
        return [], "yt-dlp is not installed (run RUN_APP.bat)"
    jar = video_media.platform_cookies("youtube") if cookies is None else cookies
    errors: list[str] = []
    try:
        with _ydl(ydl_class, youtube_options(), jar) as ydl:
            def entries():
                for tab_url in youtube_scrape_urls(url, flt.kind):
                    if _cancelled(cancel):
                        return
                    try:
                        info = _lazy_listing(ydl, tab_url, flt.scan_cap())
                    except Exception as exc:  # noqa: BLE001 - yt-dlp raises many types
                        errors.append(str(exc))
                        if "ip address is blocked" in str(exc).lower():
                            return
                        continue
                    if info:
                        yield from _youtube_walk(ydl, info, _tab_kind(tab_url))

            listed = _scan(entries(), "youtube", handle, flt, stats, progress, cancel)
    except Exception as exc:  # noqa: BLE001
        return [], friendly_error(str(exc))
    if listed or stats.stopped:
        return listed, ""
    return [], friendly_error(errors[0]) if errors else "no public videos on this profile"


def video_counts(platform: str, video_url: str, ydl_class=None, cookies=None, cancel=None) -> dict:
    """v1.51.0 views / likes / comments of ONE video (yt-dlp, ``extract_flat`` off, the listing's options + the saved
    Platform Accounts cookies in memory). No format is picked (``process=False`` + ignore-no-formats), so a video
    without playable formats still reports its counts. Raises on failure (callers log / swallow it)."""
    from app.services import video_media

    if platform == "tiktok":
        opts = tiktok_options()
    elif platform == "youtube":
        opts = youtube_options()
        opts.pop("extractor_args", None)   # the listing's player_client web,tv breaks single videos in yt-dlp 2026.x
    else:
        opts = ytdlp_list_options(platform, 1)
        opts.pop("playlistend", None)
        opts.pop("lazy_playlist", None)
    opts["extract_flat"] = False
    opts["ignoreerrors"] = False
    opts["ignore_no_formats_error"] = True
    jar = video_media.platform_cookies(platform) if cookies is None else cookies
    with _ydl(_yt_dlp_class(ydl_class), opts, jar) as ydl:
        if cancel is not None and hasattr(ydl, "cancel_event"):
            ydl.cancel_event = cancel          # yt-dlp.exe: Stop / app close kills the process
        try:
            data = ydl.extract_info(video_url, download=False, process=False)
        except TypeError:                      # a stand-in without the process keyword
            data = ydl.extract_info(video_url, download=False)
    data = data if isinstance(data, dict) else {}
    return {"views": _count(data.get("view_count")), "likes": _count(data.get("like_count")),
            "comments": _count(data.get("comment_count"))}


def fetch_video_stats(video: OnlineVideo, cancel=None, ydl_class=None, cookies=None) -> dict:
    """v1.51.0 Online mix stats pass: the counts of one listed video ({} = nothing reported). Raises on errors."""
    counts = video_counts(video.platform, video.url, ydl_class, cookies, cancel)
    return {key: value for key, value in counts.items() if value is not None}


def tiktok_video_counts(video_url: str, ydl_class=None, cookies=None) -> dict:
    """Clipro _tiktok_video_counts: views / likes / comments of one video ({} when it cannot be read)."""
    try:
        return video_counts("tiktok", video_url, ydl_class, cookies)
    except Exception:  # noqa: BLE001
        return {}


def scrape_tiktok(url: str, handle: str, flt, stats: _Stats, progress=None, cancel=None, ydl_class=None,
                  cookies=None, sleep=time.sleep, tries: int = TIKTOK_LISTING_TRIES) -> tuple[list[OnlineVideo], str]:
    """Clipro _extract_tiktok: yt-dlp listing with impersonation, up to 3 tries (2 s / 4 s backoff) when it comes
    back empty, one per-video count lookup only when the filter needs a count the listing lacks."""
    from app.services import video_media

    try:
        ydl_class = _yt_dlp_class(ydl_class)
    except ImportError:
        return [], "yt-dlp is not installed (run RUN_APP.bat)"
    jar = video_media.platform_cookies("tiktok") if cookies is None else cookies
    error = ""
    for attempt in range(max(1, tries)):
        if _cancelled(cancel):
            stats.stopped = True
            break
        if attempt:
            sleep(2 * attempt)
        try:
            with _ydl(ydl_class, tiktok_options(), jar) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    error = ""
                    continue
                entries = info.get("entries")
                rows = [("", info)] if entries is None else (("", entry) for entry in entries)
                local = _Stats()
                listed = _scan(rows, "tiktok", handle, flt, local, progress, cancel,
                               lookup=lambda video_url: tiktok_video_counts(video_url, ydl_class, jar))
        except Exception as exc:  # noqa: BLE001
            error = friendly_error(str(exc))
            if any(word in str(exc).lower() for word in _NO_RETRY_WORDS):
                break
            continue
        if listed or local.stopped:
            stats.__dict__.update(local.__dict__)
            return listed, ""
        error = ""                                   # an empty listing: Clipro tries again
    return [], error or (f"TikTok did not list any videos after {max(1, tries)} tries (blocked or login needed - "
                         "refresh the TikTok cookies in Settings > Platform Accounts)")


# ---------------------------------------------------------------- one creator
def _stored_serves(stored, flt, now: float) -> bool:
    """Stored rows answer the filter without a new scrape: a complete profile (a Full scrape) answers "All" at any
    age; Top N needs rows younger than ``CACHE_TTL_S`` that cover it."""
    rows = [video for video in stored.videos if flt.kind_ok(video.platform, video.kind)]
    if flt.mode == "all":
        if stored.complete:
            return True
        matched = sum(1 for video in rows if flt.passes(video.views, video.likes))
        return flt.served_by(len(rows), False, matched) and now - stored.updated_at <= CACHE_TTL_S
    if now - stored.updated_at > CACHE_TTL_S:
        return False
    return flt.served_by(len(rows), stored.complete)


def scrape_creator(target: OnlineTarget, flt=None, *, full: bool = False, force: bool = False, progress=None,
                   cancel=None, ydl_class=None, use_store: bool = True, sleep=time.sleep) -> OnlineResult:
    """v1.47.0 one creator with a ScrapeFilter (worker thread, never raises).

    ``full`` = "Full scrape": the whole profile is listed (no count filter, the filter's Type), stored complete, and
    the shown videos are ``flt`` applied to it. Without ``force`` stored rows that answer ``flt`` are used (no
    network). YouTube / TikTok use the Clipro listings; Instagram / Facebook keep the v1.46 fetch (filter applied
    to what it returns)."""
    from app.services.scrape_filter import DEFAULT_FILTER, full_scan_of

    flt = (flt or DEFAULT_FILTER).normalized()
    result = OnlineResult(target.handle, target.platform, target.url, fetched_at=time.time(), filter_key=flt.key(),
                          full=full)
    if target.error or not target.url:
        result.error = target.error or "no profile URL saved for this creator"
        return result
    store = key = None
    if use_store:
        try:
            from app.storage.online_store import online_store, target_key

            store = online_store()
            key = target_key(target.platform, target.url, flt.kind)
            stored = None if (force or full) else store.load(key)
        except Exception:  # noqa: BLE001 - the store is an add-on; scraping still works without it
            store = stored = None
        if stored is not None and _stored_serves(stored, flt, time.time()):
            result.videos = flt.apply(stored.videos)
            result.found = len(stored.videos)
            result.matched = len(result.videos)
            result.complete = stored.complete
            result.source = "stored"
            if not result.videos:
                result.error = "no videos match the scrape filter"
            return result
    scan = full_scan_of(flt) if full else flt
    stats = _Stats()
    run_id = None
    if store is not None:
        try:
            run_id = store.start_run(key, target.handle, target.platform, target.url, flt.kind,
                                     "full" if full else "quick", scan.key())
        except Exception:  # noqa: BLE001
            run_id = None
    try:
        if target.platform == "youtube":
            listed, error = scrape_youtube(target.url, target.handle, scan, stats, progress, cancel, ydl_class)
        elif target.platform == "tiktok":
            from app.services.profile_scrape import profile_tab_url   # v1.53.0: profile URL, no video / query

            listed, error = scrape_tiktok(profile_tab_url("tiktok", target.url), target.handle, scan, stats, progress,
                                          cancel, ydl_class, sleep=sleep)
        elif target.platform in ("facebook", "instagram"):
            limit = min(scan.scan_cap(), 500)
            # v1.53.0 (owner bug "only 9-10 videos"): the old routes read only the first page (Instagram's first 12
            # posts, Facebook's first screen). With a saved session the reels tab is scrolled like Clipro does.
            report = None
            if progress is not None:
                report = lambda n: progress(n, 0, n, 0 if limit >= 500 else limit)  # noqa: E731
            match_cap = scan.match_cap() if scan.filtering else 0
            listed, scrolled_complete, note = scroll_profile(target.platform, target.url, limit, cancel=cancel,
                                                             progress=report, match_cap=match_cap,
                                                             passes=scan.passes if match_cap else None)
            if listed is not None:
                error = ""
                stats.complete = scrolled_complete
            elif target.platform == "facebook":
                listed, error = list_facebook(target.url, limit)
            else:
                listed, error = list_instagram(target.handle, limit)
            if note:
                result.note = note
                import logging

                logging.getLogger("cmp.online").warning("%s scroll skipped for %s: %s", target.platform,
                                                        target.handle, note)
                if not listed:
                    error = note
            stats.found = len(listed)
            stats.matched = sum(1 for video in listed if scan.passes(video.views, video.likes))
        else:
            listed, error = [], "unsupported platform"
    except Exception as exc:  # noqa: BLE001 - a fetch must never crash the page
        listed, error = [], friendly_error(str(exc))
    saved = None
    if store is not None and listed:
        try:
            saved = store.save(key, listed, stats.complete, full, reset_stats=full or force)
        except Exception:  # noqa: BLE001
            saved = None
    rows = saved.videos if saved is not None else listed
    result.videos = flt.apply(rows)
    result.found, result.checked, result.matched = stats.found, stats.checked, len(result.videos)
    result.complete = bool(saved.complete if saved is not None else stats.complete)
    result.stopped = stats.stopped
    if not listed:
        result.error = "stopped" if stats.stopped else (error or "no videos found")
    elif not result.videos:
        result.error = "no videos match the scrape filter"
    if store is not None and run_id is not None:
        try:
            status = "stopped" if stats.stopped else ("failed" if not listed else "done")
            store.finish_run(run_id, status, stats.found, stats.checked, result.matched, result.complete,
                             result.error)
        except Exception:  # noqa: BLE001
            pass
    return result


def fetch_creator(target: OnlineTarget, limit: int = ONLINE_LIMIT, ydl_class=None) -> OnlineResult:
    """Blocking (worker thread). Never raises. v1.46 entry point = Top ``limit``, no store (scripts / tests)."""
    from app.services.scrape_filter import ScrapeFilter

    return scrape_creator(target, ScrapeFilter(top_n=limit), ydl_class=ydl_class, use_store=False)
