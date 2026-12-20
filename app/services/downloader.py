"""Real video downloads (v1.44.0): yt-dlp with Clipro's per-platform options. Qt-free, runs on a worker thread.

Ported from clipro ec6107c ``modules/{youtube,tiktok,instagram,facebook}.get_ydl_opts`` and the error helpers of
``workers/download_worker.py``; Clipro's config / cookie-pool / licence / telemetry parts are replaced by CMP's own:

- cookies = Settings > Platform Accounts (``video_media.platform_cookies``), put into yt-dlp's cookie jar **in memory
  only** (no cookie file is written, nothing is logged);
- TikTok uses ``curl_cffi`` browser impersonation (``impersonate=chrome``) when curl_cffi is installed, plus Clipro's
  rotated desktop headers; Facebook / Instagram send Clipro's desktop browser headers;
- Facebook reels whose metadata has no caption get one cookie-less public read (Clipro ``fetch_public_caption``);
- formats: best H.264 MP4 (merged with ffmpeg when ffmpeg is on PATH, else the best single progressive file);
- the file is saved as ``<folder>/<platform>_<video id>.<ext>`` (never overwritten: ``nooverwrites``).

v1.48.1: runs through the standalone ``<data dir>/tools/yt-dlp.exe`` (``app.services.ytdlp_exe``, the same options
as command-line flags, progress parsed from its output) and falls back to the library when the exe is missing/broken.
"""

from __future__ import annotations

import os
import random
import re
import shutil
import threading
from dataclasses import dataclass, field

from app.services import video_media

PREFIX = {"instagram": "ig", "tiktok": "tt", "youtube": "yt", "facebook": "fb"}
DESKTOP_HEADERS = {
    "User-Agent": video_media.USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
_TIKTOK_UAS = (   # Clipro modules/tiktok.py USER_AGENTS (Windows Chrome / Edge)
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 "
    "Edg/123.0.2420.65",
)


class Cancelled(Exception):
    pass


@dataclass
class DownloadResult:
    ok: bool
    path: str = ""
    video_id: str = ""
    title: str = ""
    original_caption: str = ""
    error: str = ""
    info: dict = field(default_factory=dict)   # small metadata subset (id, title, description, uploader, duration)
    raw_error: str = ""           # v1.48.0: yt-dlp's own text (network-error detection for retries; never shown)
    already: bool = False         # v1.48.0: the file was already in the folder (no download, sidecar kept)
    skipped: bool = False         # v1.56.0: a photo / slideshow post (no video) - not downloaded, not a success


# ---------------------------------------------------------------- environment
def ffmpeg_path() -> str:
    """ffmpeg on PATH, else (v1.56.1, fresh installs had none) the same fallbacks as the caption pipeline: the
    imageio-ffmpeg binary, ``<data dir>/tools/ffmpeg.exe``, Clipro's ``%LOCALAPPDATA%\\Clipro\\bin\\ffmpeg.exe``."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        from app.services.gemini_caption import ffmpeg_exe

        return ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return ""


def ffmpeg_location(ffmpeg: str) -> str:
    """yt-dlp ``ffmpeg_location``: the folder for a normal ``ffmpeg.exe``, the file itself for a binary with another
    name (imageio-ffmpeg's ``ffmpeg-win-x86_64-v7.1.exe``; yt-dlp accepts the path of the binary)."""
    name = os.path.basename(ffmpeg).lower()
    return os.path.dirname(ffmpeg) if name in ("ffmpeg", "ffmpeg.exe") else ffmpeg


def curl_cffi_available() -> bool:
    try:
        import curl_cffi  # noqa: F401
    except ImportError:
        return False
    return True


def _impersonate_target():
    try:
        from yt_dlp.networking.impersonate import ImpersonateTarget

        return ImpersonateTarget.from_str("chrome")
    except Exception:  # noqa: BLE001 - old yt-dlp: no impersonation
        return None


def impersonate_value():
    """v1.48.1: TikTok browser impersonation - "chrome" for the exe (it bundles curl_cffi; the flag is only passed
    when the exe lists the target), the library's ImpersonateTarget when curl_cffi is installed, else None."""
    try:
        from app.services import ytdlp_exe

        if ytdlp_exe.backend() == "exe":
            return "chrome"
    except Exception:  # noqa: BLE001
        pass
    if curl_cffi_available():
        return _impersonate_target()
    return None


# ---------------------------------------------------------------- options (Clipro get_ydl_opts, ported)
# v1.56.0 Clipro's per-resolution format strings (modules/tiktok|instagram|facebook get_ydl_opts), used exactly for
# those platforms; YouTube keeps Clipro's ``bv*+ba/b`` + format_sort res:N (Clipro modules/youtube).
CLIPRO_FORMATS = {
    ("tiktok", "1080"): "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best",
    ("tiktok", "720"): "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best",
    ("tiktok", "best"): "bestvideo+bestaudio/best",
    ("instagram", "1080"): ("bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
                            "bestvideo[height<=1080]+bestaudio/best"),
    ("instagram", "720"): "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best",
    ("instagram", "best"): "best[ext=mp4]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
    ("facebook", "1080"): ("bestvideo[height<=1080][vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/"
                           "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best"),
    ("facebook", "720"): ("bestvideo[height<=720][vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/"
                          "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best"),
    ("facebook", "best"): ("bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/"
                           "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"),
}
AUDIO_EXTENSIONS = (".m4a", ".mp3", ".aac", ".opus", ".ogg", ".wav", ".flac", ".weba")
PHOTO_POST_ERROR = "photo / slideshow post (no video) - skipped"


def clipro_format(platform: str, resolution: str) -> str:
    """v1.56.0 Clipro's format string for TikTok / Instagram / Facebook at this resolution ('' = other platform)."""
    key = str(resolution or "1080")
    return CLIPRO_FORMATS.get((platform, key if key in ("1080", "720") else "best"), "")


def _formats(platform: str, can_merge: bool) -> str:
    if not can_merge:   # no ffmpeg: a single file that already has video + audio
        return "best[ext=mp4][vcodec!=none][acodec!=none]/best[vcodec!=none][acodec!=none]/best"
    if platform == "youtube":
        return "bv*+ba/b"
    if platform == "facebook":
        return ("bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best")
    if platform == "instagram":
        return "best[ext=mp4]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
    return "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"


def resolution_setting() -> str:
    """v1.49.0 Settings > Download > Resolution: "best" | "1080" | "720" (default 1080). Never raises."""
    try:
        from app.services.download_settings import resolution

        return resolution()
    except Exception:  # noqa: BLE001 - no settings store (tests / scripts)
        return "1080"


def build_ydl_opts(platform: str, out_dir: str, progress_hook=None, logger=None, resolution: str | None = None) -> dict:
    """``resolution`` "1080" / "720" -> yt-dlp format sort ``res:N`` first (the best format up to that height,
    a smaller one only when nothing fits); "best" / None (= the saved setting) keeps the platform default."""
    ffmpeg = ffmpeg_path()
    resolution = resolution_setting() if resolution is None else str(resolution)
    prefix = PREFIX.get(platform, "video")
    opts: dict = {
        "format": _formats(platform, bool(ffmpeg)),
        "outtmpl": os.path.join(out_dir, f"{prefix}_%(id)s.%(ext)s"),
        "retries": 10 if platform == "youtube" else 5,
        "fragment_retries": 10 if platform == "youtube" else 5,
        "ignoreerrors": False,
        "noplaylist": True,
        "nooverwrites": True,
        "windowsfilenames": True,
        "outtmpl_na_placeholder": "Unknown",
        "concurrent_fragment_downloads": 4,
        "socket_timeout": 30,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "cookiefile": None,           # cookies go into the in-memory jar only
    }
    if logger is not None:
        opts["logger"] = logger
    if ffmpeg:
        opts["merge_output_format"] = "mp4"
        opts["ffmpeg_location"] = ffmpeg_location(ffmpeg)
    if platform == "youtube":
        opts["format_sort"] = ["res", "fps", "+codec:avc:m4a"]
        opts["format_sort_force"] = True
        opts["remote_components"] = {"ejs:github"}     # Clipro: lets yt-dlp solve YouTube JS challenges
        runtimes = {name: {} for name in ("deno", "node") if shutil.which(name)}
        if runtimes:
            opts["js_runtimes"] = runtimes
        if ffmpeg:
            opts["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}]
    elif platform == "tiktok":
        opts["http_headers"] = {**DESKTOP_HEADERS, "User-Agent": random.choice(_TIKTOK_UAS)}
        opts["extractor_args"] = {"tiktok": {"webpage_download": ["1"]}}
        target = impersonate_value()
        if target is not None:
            opts["impersonate"] = target
    elif platform in ("facebook", "instagram"):
        opts["http_headers"] = dict(DESKTOP_HEADERS)
    clipro = clipro_format(platform, resolution) if ffmpeg else ""
    if clipro:
        opts["format"] = clipro                    # v1.56.0 Clipro: format string only, no format_sort
    elif resolution in ("1080", "720"):            # v1.49.0
        sort = [item for item in opts.get("format_sort", []) if not str(item).startswith("res")]
        opts["format_sort"] = [f"res:{resolution}", *sort]
    if progress_hook is not None:
        opts["progress_hooks"] = [progress_hook]
    return opts


# ---------------------------------------------------------------- errors (Clipro _classify_error / _friendly_error)
def friendly_error(text: str) -> str:
    text = re.sub(r"^(ERROR:\s*)?\[[\w:]+\]\s*[\w-]+:\s*", "", (text or "").strip())   # "[TikTok] 674…: " prefix
    lowered = text.lower()
    if "cancelled" in lowered:
        return "cancelled"
    if "403" in lowered or "forbidden" in lowered:
        return "the platform refused the download (403) - check Settings > Platform Accounts"
    if "geo" in lowered and "block" in lowered:
        return "the video is blocked in this country"
    if "ffmpeg" in lowered and ("not found" in lowered or "not installed" in lowered):
        return "ffmpeg is needed to merge this video (install ffmpeg)"
    if "no video formats" in lowered:
        return "no downloadable video format was found"
    return video_media._short_error(text)


class _QuietLogger(video_media._SilentLogger):
    pass


# ---------------------------------------------------------------- download
def _final_path(info: dict, ydl) -> str:
    for entry in info.get("requested_downloads") or []:
        path = entry.get("filepath") or entry.get("_filename")
        if path and os.path.isfile(path):
            return path
    for key in ("filepath", "_filename"):
        path = info.get(key)
        if path and os.path.isfile(path):
            return path
    try:
        path = ydl.prepare_filename(info)
    except Exception:  # noqa: BLE001
        return ""
    if os.path.isfile(path):
        return path
    base = os.path.splitext(path)[0]
    for extension in video_media.VIDEO_EXTENSIONS:
        if os.path.isfile(base + extension):
            return base + extension
    return ""


def _remove_quietly(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def is_audio_only(path: str, info: dict | None = None) -> bool:
    """v1.56.0 the downloaded file has no video stream (an audio-only extension, or yt-dlp reports vcodec none for
    every requested format)."""
    if str(path or "").lower().endswith(AUDIO_EXTENSIONS):
        return True
    info = info or {}
    formats = [item for item in info.get("requested_formats") or [] if isinstance(item, dict)]
    if formats:
        return all(str(item.get("vcodec") or "") == "none" for item in formats)
    return str(info.get("vcodec") or "") == "none" and bool(info.get("acodec"))


def video_codec(path: str, ffmpeg: str | None = None) -> str:
    """The first video stream's codec name from ``ffmpeg -i`` ('' = unknown). Clipro reads it with ffprobe; CMP ships
    no ffprobe, so ffmpeg's stream summary ("Stream #0:0...: Video: av1 ...") is read instead. Never raises."""
    import subprocess

    ffmpeg = ffmpeg or ffmpeg_path()
    if not ffmpeg or not os.path.isfile(path):
        return ""
    try:
        done = subprocess.run([ffmpeg, "-hide_banner", "-i", path], capture_output=True, text=True, timeout=30,
                              errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001
        return ""
    match = re.search(r"Stream #\d+:\d+.*?: Video: ([A-Za-z0-9_]+)", done.stderr or "")
    return match.group(1).lower() if match else ""


def ensure_h264(path: str, ffmpeg: str | None = None, run=None) -> str:
    """Clipro ``modules/facebook.ensure_h264``: a Facebook video that is not H.264 (e.g. the AV1 1080p Clipro's format
    string picks) is re-encoded in place with ``libx264 -crf 23 -preset fast``, AAC audio, ``+faststart``. A failed
    re-encode keeps the original file. Returns the path."""
    import subprocess

    ffmpeg = ffmpeg or ffmpeg_path()
    codec = video_codec(path, ffmpeg)
    if not ffmpeg or not codec or codec in ("h264", "avc1", "avc"):
        return path
    temp = path + ".h264_tmp.mp4"
    try:
        (run or subprocess.run)([ffmpeg, "-y", "-i", path, "-c:v", "libx264", "-crf", "23", "-preset", "fast",
                                 "-c:a", "aac", "-movflags", "+faststart", temp],
                                capture_output=True, timeout=3600,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if os.path.isfile(temp) and os.path.getsize(temp) > 0:
            os.replace(temp, path)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _remove_quietly(temp) if os.path.isfile(temp) else None
    return path


def public_facebook_caption(url: str, ydl_class=None) -> str:
    """Clipro ``fetch_public_caption``: with cookies Facebook often returns title "Facebook" and no description;
    the public (cookie-less) page still has the caption. Metadata only, never raises."""
    try:
        if ydl_class is None:
            from app.services import ytdlp_exe

            ydl_class = ytdlp_exe.youtube_dl_class()
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "http_headers": DESKTOP_HEADERS,
                "socket_timeout": 20, "retries": 1, "extractor_retries": 1, "noplaylist": True,
                "logger": _QuietLogger()}
        with ydl_class(opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
    except Exception:  # noqa: BLE001
        return ""
    from app.services.captions import original_caption

    return original_caption(info, "facebook")


def download_video(url: str, out_dir: str, progress=None, cancel: threading.Event | None = None,
                   ydl_class=None, cookies=None, resolution: str | None = None) -> DownloadResult:
    """Download one video into ``out_dir``. ``progress(percent:int)`` is called from this thread. Never raises.
    ``resolution`` (v1.55.0): best | 1080 | 720 for this download only; None = Settings > Download > Resolution."""
    from app.services.captions import original_caption

    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return DownloadResult(False, error="no valid Source URL")
    if video_media.is_demo_url(url):
        return DownloadResult(False, error="this is a demo row without a real video")
    platform = video_media.platform_for_url(url)
    if platform == "tiktok" and re.search(r"tiktok\.com/@[^/]+/photo/", url, re.I):
        return DownloadResult(False, error=PHOTO_POST_ERROR, skipped=True)   # v1.56.0 owner: no photo posts
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as error:
        return DownloadResult(False, error=f"cannot create the folder {out_dir} ({error.strerror or error})")
    if ydl_class is None:
        try:   # v1.48.1: the standalone yt-dlp.exe (tools folder) when it works, else the library
            from app.services import ytdlp_exe

            ydl_class = ytdlp_exe.youtube_dl_class()
        except ImportError:
            return DownloadResult(False, error="yt-dlp is not installed (run RUN_APP.bat)")
    last = {"pct": -1}

    def hook(data: dict) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled("Cancelled by user")
        if data.get("status") == "downloading" and progress is not None:
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            done = data.get("downloaded_bytes") or 0
            pct = int(done * 100 / total) if total else 0
            pct = max(0, min(99, pct))
            if pct != last["pct"]:
                last["pct"] = pct
                progress(pct)

    opts = build_ydl_opts(platform, out_dir, hook, _QuietLogger(), resolution=resolution or None)
    jar = video_media.platform_cookies(platform) if cookies is None else cookies
    try:
        with ydl_class(opts) as ydl:
            if hasattr(ydl, "cancel_event"):        # v1.48.1 exe: Cancel also stops the extraction phase
                ydl.cancel_event = cancel
            for cookie in jar:
                ydl.cookiejar.set_cookie(cookie)     # library: memory only; exe: a temp file deleted after the run
            info = ydl.extract_info(url, download=True) or {}
            if info.get("entries"):
                entries = [entry for entry in info["entries"] if isinstance(entry, dict)]
                info = entries[0] if entries else {}
            path = _final_path(info, ydl)
    except Cancelled:
        return DownloadResult(False, error="cancelled")
    except Exception as error:  # noqa: BLE001 - yt-dlp raises many types
        return DownloadResult(False, error=friendly_error(str(error)), raw_error=str(error)[:500])
    if not path:
        return DownloadResult(False, error="the download finished but no video file was found")
    if is_audio_only(path, info):
        # v1.56.0 (owner): a TikTok / Instagram / Facebook photo or slideshow post downloads as audio only (.m4a) -
        # it is not a video: the file is removed and the job is reported as skipped, never as a success.
        _remove_quietly(path)
        return DownloadResult(False, error=PHOTO_POST_ERROR, skipped=True)
    if platform == "facebook":
        path = ensure_h264(path)                   # v1.56.0 Clipro modules/facebook.ensure_h264
    caption = original_caption(info, platform)
    if not caption and platform == "facebook":
        caption = public_facebook_caption(url)
    if progress is not None:
        progress(100)
    keep = {key: info.get(key) for key in ("id", "title", "description", "uploader", "duration", "webpage_url")}
    return DownloadResult(True, path, str(info.get("id") or ""), str(info.get("title") or ""), caption, "", keep)


def fetch_original_caption(url: str, ydl_class=None, cookies=None) -> tuple[str, str]:
    """v1.59.2 the platform's own caption of one video WITHOUT downloading it -> ``(caption, title)``; ("", "") on
    any error. Same options / cookies / Facebook public fallback as ``download_video``. Never raises."""
    from app.services.captions import original_caption

    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")) or video_media.is_demo_url(url):
        return "", ""
    platform = video_media.platform_for_url(url)
    try:
        if ydl_class is None:
            from app.services import ytdlp_exe

            ydl_class = ytdlp_exe.youtube_dl_class()
        import tempfile

        opts = build_ydl_opts(platform, tempfile.gettempdir(), None, _QuietLogger(), resolution="best")
        opts.update({"skip_download": True, "socket_timeout": 20, "retries": 2, "extractor_retries": 2})
        opts.pop("postprocessors", None)
        jar = video_media.platform_cookies(platform) if cookies is None else cookies
        with ydl_class(opts) as ydl:
            for cookie in jar:
                ydl.cookiejar.set_cookie(cookie)
            info = ydl.extract_info(url, download=False) or {}
        if info.get("entries"):
            entries = [entry for entry in info["entries"] if isinstance(entry, dict)]
            info = entries[0] if entries else {}
    except Exception:  # noqa: BLE001
        info = {}
    caption = original_caption(info, platform)
    if not caption and platform == "facebook":
        caption = public_facebook_caption(url)
    return caption, str(info.get("title") or "")
