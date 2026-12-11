"""Video Manager media sources (v1.24.0): local files, cached thumbnails and in-app stream resolution.

- Downloaded videos: ``Video.local_path`` (library_store ``videos.local_path``) or a file named after the video's
  media key in ``<data dir>/video_downloads/`` (e.g. ``ig_DeTUk4sDSp-.mp4``).
- Thumbnails are cached as JPEG in ``<data dir>/video_thumbnails/<key>.jpg`` (see ``app/widgets/video_thumbs.py``).
- Streams: a Source URL (Instagram / TikTok / YouTube / Facebook ...) is resolved to a direct, progressive media URL
  with yt-dlp, using the matching Settings > Platform Accounts cookies **in memory only** (never written to disk,
  never logged). Resolution runs on a worker thread; results are cached for a short time (CDN links expire).

No Qt widgets here, so everything is testable without a display.
"""

import hashlib
import http.cookiejar
import re
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from app.storage.creator_store import data_dir

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")
THUMB_MAX_BYTES = 8 * 1024 * 1024
STREAM_TTL_SECONDS = 25 * 60
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/130.0 Safari/537.36")
IG_SHORTCODE = re.compile(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,})")
PLATFORM_HOSTS = {
    "instagram": ("instagram.com",),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
}
COOKIE_DOMAINS = {"instagram": ".instagram.com", "tiktok": ".tiktok.com", "youtube": ".youtube.com",
                  "facebook": ".facebook.com"}


def remote_media_enabled() -> bool:
    """Network thumbnails on? Off for offscreen test runs (no network in unit tests) unless CMP_ONLINE_MEDIA=1,
    and whenever CMP_OFFLINE_MEDIA=1. The real app (never offscreen) always fetches."""
    import os

    if os.environ.get("CMP_OFFLINE_MEDIA") == "1":
        return False
    if os.environ.get("CMP_ONLINE_MEDIA") == "1":
        return True
    return os.environ.get("QT_QPA_PLATFORM", "") != "offscreen"


# ---------------------------------------------------------------- paths / keys
def downloads_dir() -> Path:
    path = data_dir() / "video_downloads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def thumbs_dir() -> Path:
    path = data_dir() / "video_thumbnails"
    path.mkdir(parents=True, exist_ok=True)
    return path


def media_key(url: str) -> str:
    """Stable, file-name safe key for a Source URL: 'ig_<shortcode>' for Instagram, else 'v_<sha1[:16]>'."""
    url = (url or "").strip()
    match = IG_SHORTCODE.search(url)
    if match:
        return "ig_" + match.group(1)
    if not url:
        return ""
    return "v_" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def platform_for_url(url: str) -> str:
    host = (urlparse((url or "").strip()).hostname or "").lower()
    for platform, domains in PLATFORM_HOSTS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return platform
    return ""


def is_demo_url(url: str) -> bool:
    """The 32 built-in demo rows use fake Reel codes (DEMO0001...) that can never resolve."""
    return bool(re.search(r"/reel/DEMO\d+/?$", url or ""))


def local_video_path(url: str, local_path: str = "") -> str:
    """Existing local video file for a row ('' when the video is not on disk)."""
    if local_path:
        candidate = Path(local_path)
        if candidate.is_file() and candidate.stat().st_size > 0:
            return str(candidate)
    key = media_key(url)
    if not key:
        return ""
    folder = data_dir() / "video_downloads"
    if not folder.is_dir():
        return ""
    for extension in VIDEO_EXTENSIONS:
        candidate = folder / f"{key}{extension}"
        if candidate.is_file() and candidate.stat().st_size > 0:
            return str(candidate)
    return ""


def thumb_cache_key(url: str, local_path: str = "") -> str:
    """Thumbnails of a local file and of its Source URL share one cache entry per video."""
    return media_key(url) or ("f_" + hashlib.sha1(local_path.encode("utf-8")).hexdigest()[:16] if local_path else "")


def thumb_cache_path(key: str) -> Path:
    return thumbs_dir() / f"{key}.jpg"


# ---------------------------------------------------------------- cookies (memory only)
def _cookie(name: str, value: str, domain: str) -> http.cookiejar.Cookie:
    domain = domain if domain.startswith(".") else "." + domain
    return http.cookiejar.Cookie(
        version=0, name=name, value=value, port=None, port_specified=False, domain=domain, domain_specified=True,
        domain_initial_dot=True, path="/", path_specified=True, secure=True, expires=None, discard=True,
        comment=None, comment_url=None, rest={},
    )


def platform_cookies(platform: str) -> list[http.cookiejar.Cookie]:
    """The saved Platform Accounts cookies for one platform as cookie objects (decrypted in memory only)."""
    if platform not in COOKIE_DOMAINS:
        return []
    try:
        from app.services import platform_sessions

        saved = platform_sessions.load_cookies(platform)
    except Exception:  # noqa: BLE001 - no settings / no DPAPI: play without cookies
        return []
    cookies = []
    for entry in saved:
        name = str(entry.get("name") or "")
        value = str(entry.get("value") or "")
        if not name or not value:
            continue
        domain = str(entry.get("domain") or "").strip() or COOKIE_DOMAINS[platform]
        cookies.append(_cookie(name, value, domain))
    return cookies


# ---------------------------------------------------------------- stream resolution
@dataclass(frozen=True)
class StreamInfo:
    ok: bool
    stream_url: str = ""
    thumbnail_url: str = ""
    title: str = ""
    duration: float = 0.0
    error: str = ""
    has_audio: bool = True


class StreamError(Exception):
    pass


def pick_format(formats: list[dict]) -> tuple[str, bool]:
    """(url, has_audio) of the best single-file format QMediaPlayer can play.

    Progressive formats (video + audio in one file) win; DASH-only pages fall back to the best video-only stream.
    yt-dlp reports Instagram's progressive files with unknown codecs (None), so 'none' (= missing track) is what
    excludes a format, not None.
    """
    def playable(item: dict) -> bool:
        protocol = str(item.get("protocol") or "https")
        # Single seekable file only: HLS / DASH-segment / fragmented formats are excluded (v1.25.0: no fragments).
        return bool(item.get("url")) and protocol in ("https", "http") and str(item.get("ext") or "mp4") != "mhtml" \
            and not item.get("fragments")

    candidates = [item for item in formats or [] if playable(item)]
    progressive = [item for item in candidates if item.get("vcodec") != "none" and item.get("acodec") != "none"
                   and not str(item.get("format_id") or "").startswith("dash")]
    if progressive:
        # Facebook lists progressive "sd" / "hd" without heights: prefer "hd" (v1.25.0; was the first = "sd").
        best = max(progressive, key=lambda item: (int(item.get("height") or 0) <= 1920, item.get("height") or 0,
                                                    str(item.get("format_id") or "") == "hd", item.get("tbr") or 0))
        return best["url"], True
    video_only = [item for item in candidates if item.get("vcodec") not in (None, "none")]
    if video_only:
        best = max(video_only, key=lambda item: (int(item.get("height") or 0) <= 1920, item.get("height") or 0))
        return best["url"], False
    return "", False


def _default_extractor(url: str, cookies: list[http.cookiejar.Cookie]) -> dict:
    try:
        import yt_dlp
    except ImportError as error:  # pragma: no cover - requirements.txt installs it
        raise StreamError("yt-dlp is not installed (run RUN_APP.bat or pip install -r requirements.txt).") from error
    options = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 20,
               "logger": _SilentLogger(), "cookiefile": None}
    with yt_dlp.YoutubeDL(options) as ydl:
        for cookie in cookies:
            ydl.cookiejar.set_cookie(cookie)  # memory only: no cookie file is ever written
        try:
            return ydl.extract_info(url, download=False) or {}
        except Exception as error:  # noqa: BLE001 - yt-dlp raises many types
            raise StreamError(_short_error(str(error))) from error


class _SilentLogger:
    def debug(self, _message):
        pass

    def info(self, _message):
        pass

    def warning(self, _message):
        pass

    def error(self, _message):
        pass


def _short_error(text: str) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", text or "").replace("ERROR: ", "").strip()
    text = re.sub(r"https?://\S+", "", text)   # never echo signed URLs
    lowered = text.lower()
    if "login" in lowered or "cookies" in lowered or "rate-limit" in lowered or "rate limit" in lowered:
        return "the platform asked for a login (check Settings > Platform Accounts)"
    if "private" in lowered:
        return "this video is private"
    if "unsupported url" in lowered:
        return "this link is not a supported video page"
    if "not available" in lowered or "unavailable" in lowered or "404" in lowered:
        return "the video is unavailable"
    return (text[:140] + "…") if len(text) > 140 else (text or "unknown error")


_cache: dict[str, tuple[float, StreamInfo]] = {}
_cache_lock = threading.Lock()


def clear_stream_cache() -> None:
    with _cache_lock:
        _cache.clear()


def resolve_stream(url: str, extractor=None, use_cache: bool = True) -> StreamInfo:
    """Resolve a Source URL to a direct media URL. Never raises; failures come back as ``ok=False`` + reason."""
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return StreamInfo(False, error="no valid Source URL")
    if is_demo_url(url):
        return StreamInfo(False, error="this is a demo row without a real video")
    now = time.monotonic()
    if use_cache:
        with _cache_lock:
            hit = _cache.get(url)
        if hit and now - hit[0] < STREAM_TTL_SECONDS:
            return hit[1]
    cookies = platform_cookies(platform_for_url(url))
    try:
        info = (extractor or _default_extractor)(url, cookies)
    except StreamError as error:
        return StreamInfo(False, error=str(error))
    except Exception as error:  # noqa: BLE001
        return StreamInfo(False, error=_short_error(str(error)))
    if info.get("entries"):
        entries = [entry for entry in info["entries"] if isinstance(entry, dict)]
        info = entries[0] if entries else {}
    formats = info.get("formats") or ([info] if info.get("url") else [])
    stream_url, has_audio = pick_format(formats)
    thumbnail = str(info.get("thumbnail") or "")
    if not thumbnail and info.get("thumbnails"):
        thumbnail = str((info["thumbnails"][-1] or {}).get("url") or "")
    result = StreamInfo(bool(stream_url), stream_url, thumbnail, str(info.get("title") or ""),
                        float(info.get("duration") or 0), "" if stream_url else "no playable video format was found",
                        has_audio)
    if result.ok or thumbnail:
        with _cache_lock:
            _cache[url] = (now, result)
    return result


# ---------------------------------------------------------------- thumbnail download
def fetch_image_bytes(url: str, timeout: float = 15.0) -> bytes:
    """Download a thumbnail image (https only, max 8 MB). Raises OSError on failure."""
    parsed = urlparse(url or "")
    if parsed.scheme != "https" or not parsed.hostname:
        raise OSError("thumbnail URL must be https")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "image/avif,image/webp,image/jpeg,image/*;q=0.8"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - https checked above
        content_type = str(response.headers.get("Content-Type") or "")
        if content_type and not content_type.startswith("image/"):
            raise OSError("not an image")
        data = response.read(THUMB_MAX_BYTES + 1)
    if not data or len(data) > THUMB_MAX_BYTES:
        raise OSError("empty or too large image")
    return data


# ---------------------------------------------------------------- v1.36.0 clipboard import: video metadata
@dataclass(frozen=True)
class VideoMeta:
    """Public metadata of one video page (Video Manager "+ Add Video" clipboard import)."""

    ok: bool
    url: str = ""
    title: str = ""
    thumbnail_url: str = ""
    views: int | None = None       # None = the platform did not report it (the card shows "—")
    likes: int | None = None
    uploader: str = ""             # creator handle without "@" ('' = unknown)
    published_date: str = ""       # yyyy-mm-dd or ''
    duration: float = 0.0
    error: str = ""


_HANDLE = re.compile(r"^@?[A-Za-z0-9._\-]{2,40}$")
_GENERIC_TITLE = re.compile(r"^(video|reel|post|photo)s? by\b|^instagram$|^facebook$|^tiktok$", re.IGNORECASE)


def _count(value) -> int | None:
    try:
        return None if value is None or isinstance(value, bool) else max(0, int(value))
    except (TypeError, ValueError):
        return None


def _meta_handle(info: dict, platform: str) -> str:
    keys = ("uploader_id", "channel", "uploader") if platform == "youtube" else \
        ("channel", "uploader", "uploader_id") if platform == "instagram" else ("uploader", "uploader_id", "channel")
    for key in keys:
        value = str(info.get(key) or "").strip()
        if value and _HANDLE.match(value) and not value.lstrip("@").isdigit():
            return value.lstrip("@")
    return ""


def _meta_title(info: dict) -> str:
    title = " ".join(str(info.get("title") or "").split())
    description = str(info.get("description") or "").strip()
    first_line = " ".join(description.splitlines()[0].split()) if description else ""
    text = title if title and not _GENERIC_TITLE.search(title) else (first_line or title)
    return (text[:150].rstrip() + "…") if len(text) > 150 else text


def fetch_video_meta(url: str, extractor=None) -> VideoMeta:
    """Caption, thumbnail, views, likes and creator of a public video page via yt-dlp (no download).

    Same extractor and Settings > Platform Accounts cookies (memory only) as ``resolve_stream``. Never raises:
    failures come back as ``ok=False`` + a short reason."""
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return VideoMeta(False, url, error="not a valid link")
    platform = platform_for_url(url)
    try:
        info = (extractor or _default_extractor)(url, platform_cookies(platform))
    except StreamError as error:
        return VideoMeta(False, url, error=str(error))
    except Exception as error:  # noqa: BLE001
        return VideoMeta(False, url, error=_short_error(str(error)))
    if info.get("entries"):
        entries = [entry for entry in info["entries"] if isinstance(entry, dict)]
        info = entries[0] if entries else {}
    if not info:
        return VideoMeta(False, url, error="no video was found on this page")
    thumbnail = str(info.get("thumbnail") or "")
    if not thumbnail and info.get("thumbnails"):
        thumbnail = str((info["thumbnails"][-1] or {}).get("url") or "")
    date = str(info.get("upload_date") or "")
    published = f"{date[:4]}-{date[4:6]}-{date[6:8]}" if len(date) == 8 and date.isdigit() else ""
    try:
        duration = float(info.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return VideoMeta(True, url, _meta_title(info), thumbnail, _count(info.get("view_count")),
                     _count(info.get("like_count")), _meta_handle(info, platform), published, duration)
