"""v1.59.2 (owner): "copy caption" for a video CMP has NOT downloaded.

``caption_for_url(url)`` reads the platform's own caption with yt-dlp (no download) and runs it through the same
caption pipeline as a download (``captions.make_caption``: Original rules -> DeepSeek -> External API; the video
steps (Gemini video / Local AI) need the file, so they are skipped). Results are cached for the session, so a second
click copies at once. Never raises.
"""

from __future__ import annotations

import threading

_CACHE: dict[str, tuple[str, str]] = {}
_LOCK = threading.Lock()


def cached(url: str) -> str:
    with _LOCK:
        return _CACHE.get(url, ("", ""))[0]


def caption_for_url(url: str, fetch=None, make=None, settings=None) -> tuple[str, str]:
    """-> ``(caption, source)`` (source: rules | ai | original | title | none). ``fetch(url) -> (raw, title)`` and
    ``make(raw, settings) -> CaptionResult`` are for tests."""
    url = (url or "").strip()
    with _LOCK:
        if url in _CACHE:
            return _CACHE[url]
    try:
        if fetch is None:
            from app.services.downloader import fetch_original_caption as fetch
        raw, title = fetch(url)
    except Exception:  # noqa: BLE001
        raw, title = "", ""
    text, source = "", "none"
    if raw:
        try:
            from app.services import captions

            if settings is None:
                from app.services.download_settings import caption_settings

                settings = caption_settings()
            result = (make or captions.make_caption)(raw, settings)
            text, source = (result.text or "").strip(), result.source
        except Exception:  # noqa: BLE001
            text, source = raw.strip(), "original"
    if not text and title:
        text, source = title.strip(), "title"
    if text:
        with _LOCK:
            _CACHE[url] = (text, source)
    return text, source
