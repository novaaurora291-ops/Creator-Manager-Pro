"""Download robustness ported from Clipro (v1.48.0). Qt-free, used by ``download_queue.run_job`` on worker threads.

Ported from the read-only Clipro clone (``E:\\ToolProjects\\Downloading Tester - Creator Manager Pro\\clipro``):

- ``core/net_recovery.py``: network-error word list, a cached TCP probe (``is_online``), ``offline_failure`` and
  ``wait_for_internet`` (poll every 3 s, try anyway after 60 s, cancel-aware);
- ``workers/download_worker.py``: up to 3 attempts for a transient network error with a 3 s cancel-aware pause
  between them; an offline wait (no internet at all) does NOT use up an attempt - the same attempt runs again when
  the connection is back (yt-dlp resumes its ``.part`` file);
- ``workers/bulk_download_worker.py`` ``_PACE``: video starts on TikTok (1.5-2.5 s) and Instagram (0.8-1.4 s) are
  spaced out across all parallel workers, plus a TikTok cool-down after each finished download;
- "skip already downloaded": a file ``<prefix>_<video id>.<ext>`` that is already in the target folder is reused
  (no network request) - CMP's own DB check (status Downloaded + file exists) runs before this in the page.

Not ported (BACKLOG): aria2c for big files, cookie-pool account rotation, Facebook H.264 transcode.
"""

from __future__ import annotations

import os
import random
import re
import socket
import threading
import time
from pathlib import Path
from typing import Callable

ATTEMPTS = 3                      # Clipro max_retries (network errors)
RETRY_DELAY_S = 3.0               # Clipro: time.sleep(3) between network retries
PACE = {"tiktok": (1.5, 2.5), "instagram": (0.8, 1.4)}   # Clipro bulk _PACE (seconds between video starts)
POLL_SECONDS = 3.0
RETRY_ANYWAY_SECONDS = 60.0
PROBE_TIMEOUT = 3.0
_PROBE_CACHE_SECONDS = 2.0
PROBE_HOSTS = (("www.google.com", 443), ("one.one.one.one", 443), ("www.msftconnecttest.com", 80))
WAITING_TEXT = "Waiting for internet"

_NET_WORDS = (   # Clipro core/net_recovery._NET_WORDS
    "timed out", "timeout", "connection reset", "connection aborted", "connection refused",
    "connection error", "connectionerror", "remote end closed", "remotedisconnected",
    "unable to download webpage", "unable to download video data", "unable to download json",
    "urlopen error", "network is unreachable", "network unreachable", "host is unreachable",
    "no route to host", "broken pipe", "eof occurred", "incomplete read", "incompleteread",
    "content too short", "did not get any data blocks", "more expected",
    "getaddrinfo failed",
    "name or service not known", "temporary failure in name resolution", "failed to resolve",
    "could not resolve host", "nodename nor servname", "no address associated",
    "max retries exceeded", "failed to establish a new connection", "newconnectionerror",
    "failed to connect", "recv failure", "send failure", "ssl: unexpected_eof",
    "unexpected eof", "giving up after", "errno 11001", "errno 11002", "errno 11004",
    "winerror 10050", "winerror 10051", "winerror 10053", "winerror 10054", "winerror 10060",
    "winerror 10061", "winerror 10065", "curl: (6)", "curl: (7)", "curl: (28)", "curl: (35)",
    "curl: (52)", "curl: (55)", "curl: (56)",
)

_probe_lock = threading.Lock()
_probe_at = 0.0
_probe_ok = True


# ---------------------------------------------------------------- network
def looks_like_network_error(text) -> bool:
    message = str(text or "").lower()
    if not message or "http error 4" in message or "403" in message:   # an HTTP 4xx answer is not a network drop
        return False
    return any(word in message for word in _NET_WORDS)


def _probe() -> bool:
    for host, port in PROBE_HOSTS:
        try:
            with socket.create_connection((host, port), timeout=PROBE_TIMEOUT):
                return True
        except OSError:
            continue
    return False


def is_online(force: bool = False) -> bool:
    """Real TCP connect (DNS included); cached ~2 s across worker threads."""
    global _probe_at, _probe_ok
    with _probe_lock:
        now = time.monotonic()
        if force or now - _probe_at >= _PROBE_CACHE_SECONDS:
            _probe_ok = _probe()
            _probe_at = time.monotonic()
        return _probe_ok


def offline_failure(text) -> bool:
    """The download failed because the internet is gone (network error AND no connection). Never raises."""
    try:
        return looks_like_network_error(text) and not is_online(force=True)
    except Exception:  # noqa: BLE001
        return False


def cancel_wait(seconds: float, cancel: threading.Event | None, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Cancel-aware pause. False = cancelled while waiting."""
    left = max(0.0, float(seconds))
    while left > 0:
        if cancel is not None and cancel.is_set():
            return False
        step = min(0.25, left)
        sleep(step)
        left -= step
    return not (cancel is not None and cancel.is_set())


def wait_for_internet(cancel: threading.Event | None, online: Callable[[], bool] | None = None,
                      sleep: Callable[[float], None] = time.sleep, poll: float = POLL_SECONDS,
                      retry_anyway: float = RETRY_ANYWAY_SECONDS) -> bool:
    """Block until the connection is back (or ``retry_anyway`` seconds passed). False = cancelled."""
    online = online or (lambda: is_online(force=True))
    waited = 0.0
    while True:
        if not cancel_wait(poll, cancel, sleep):
            return False
        waited += poll
        if online() or waited >= retry_anyway:
            return True


# ---------------------------------------------------------------- pacing (Clipro bulk _PACE)
class Pacer:
    """Spaces out video starts per rate-limited platform, shared by every parallel worker of one queue."""

    def __init__(self, gaps: dict | None = None, clock: Callable[[], float] = time.monotonic):
        self.gaps = dict(PACE if gaps is None else gaps)
        self.clock = clock
        self._lock = threading.Lock()
        self._next: dict[str, float] = {}

    def delay(self, platform: str) -> float:
        """Reserve the next start slot for ``platform``; returns how long this start must wait."""
        gap = self.gaps.get(platform)
        if not gap:
            return 0.0
        with self._lock:
            now = self.clock()
            start = max(now, self._next.get(platform, 0.0))
            self._next[platform] = start + random.uniform(*gap)
        return max(0.0, start - now)

    def release(self, platform: str) -> None:
        """TikTok: keep a cool-down after a download finishes (Clipro ``_pace_release``)."""
        if platform != "tiktok" or "tiktok" not in self.gaps:
            return
        with self._lock:
            until = self.clock() + random.uniform(*self.gaps["tiktok"])
            self._next[platform] = max(self._next.get(platform, 0.0), until)


# ---------------------------------------------------------------- skip already downloaded
_ID_PATTERNS = {
    "youtube": (r"[?&]v=([A-Za-z0-9_-]{6,})", r"youtu\.be/([A-Za-z0-9_-]{6,})", r"/(?:shorts|live|embed)/([A-Za-z0-9_-]{6,})"),
    "tiktok": (r"/video/(\d{6,})", r"/photo/(\d{6,})"),
    "instagram": (r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,})",),
    "facebook": (r"/(?:reel|videos)/(?:[^/?#]+/)?(\d{6,})", r"[?&]v=(\d{6,})"),
}


def video_id_from_url(url: str, platform: str) -> str:
    for pattern in _ID_PATTERNS.get(platform, ()):
        match = re.search(pattern, url or "")
        if match:
            return match.group(1)
    return ""


def existing_download(url: str, out_dir: str) -> str:
    """Path of a finished ``<prefix>_<id>.<ext>`` file for this URL in ``out_dir`` ('' = none)."""
    from app.services import downloader, video_media

    platform = video_media.platform_for_url(url)
    video_id = video_id_from_url(url, platform)
    if not video_id or not out_dir:
        return ""
    stem = f"{downloader.PREFIX.get(platform, 'video')}_{video_id}"
    folder = Path(out_dir)
    for extension in video_media.VIDEO_EXTENSIONS:
        candidate = folder / (stem + extension)
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return str(candidate)
        except OSError:
            continue
    return ""


_RANGE_ERROR = re.compile(r"\b416\b|range not satisfiable", re.I)
_PARTIAL_ENDINGS = (".part", ".ytdl")


def remove_partials(url: str, out_dir: str) -> int:
    """v1.54.1 delete this video's leftover ``<prefix>_<id>*.part`` / ``.ytdl`` files (only this video's stem).
    Returns how many were removed. Never raises."""
    from app.services import downloader, video_media

    platform = video_media.platform_for_url(url)
    video_id = video_id_from_url(url, platform)
    if not video_id or not out_dir:
        return 0
    stem = f"{downloader.PREFIX.get(platform, 'video')}_{video_id}"
    removed = 0
    try:
        names = os.listdir(out_dir)
    except OSError:
        return 0
    for name in names:
        lowered = name.lower()
        if name.startswith(stem + ".") and (lowered.endswith(_PARTIAL_ENDINGS) or ".part-frag" in lowered):
            try:
                os.remove(os.path.join(out_dir, name))
                removed += 1
            except OSError:
                continue
    return removed


# ---------------------------------------------------------------- the robust download
def download_with_retries(url: str, out_dir: str, download_fn, progress=None, cancel: threading.Event | None = None,
                          status: Callable[[str], None] | None = None, pacer: Pacer | None = None,
                          sleep: Callable[[float], None] = time.sleep, offline: Callable[[str], bool] | None = None,
                          online: Callable[[], bool] | None = None, attempts: int = ATTEMPTS,
                          retry_delay: float = RETRY_DELAY_S, skip_existing: bool = True):
    """Clipro-style download: skip a file already there, pace the start, retry network errors (3 attempts),
    wait for the internet without counting the attempt. Returns ``downloader.DownloadResult``; never raises."""
    from app.services import video_media
    from app.services.downloader import DownloadResult

    def say(text: str) -> None:
        if status is not None:
            try:
                status(text)
            except Exception:  # noqa: BLE001
                pass

    offline = offline or offline_failure
    if skip_existing:
        found = existing_download(url, out_dir)
        if found:
            if progress is not None:
                progress(100)
            return DownloadResult(True, found, already=True)
    platform = video_media.platform_for_url(url)
    if pacer is not None:
        wait = pacer.delay(platform)
        if wait > 0.05:
            say(f"Starting in {wait:.0f}s" if wait >= 1 else "Starting…")
            if not cancel_wait(wait, cancel, sleep):
                return DownloadResult(False, error="cancelled")
    attempt = 0
    restarted = False
    result = DownloadResult(False, error="download failed")
    try:
        while attempt < max(1, attempts):
            if cancel is not None and cancel.is_set():
                return DownloadResult(False, error="cancelled")
            try:
                result = download_fn(url, out_dir, progress=progress, cancel=cancel)
            except Exception as error:  # noqa: BLE001
                result = DownloadResult(False, error=f"download failed ({type(error).__name__})", raw_error=str(error))
            if result.ok or result.error == "cancelled":
                return result
            raw = getattr(result, "raw_error", "") or result.error
            if offline(raw):              # no internet at all: wait, then the SAME attempt runs again
                say(WAITING_TEXT)
                if not wait_for_internet(cancel, online, sleep):
                    return DownloadResult(False, error="cancelled")
                say("")
                continue
            if not restarted and _RANGE_ERROR.search(raw or "") and remove_partials(url, out_dir):
                # v1.54.1 (real Facebook test): a leftover .part the server will not resume (HTTP 416) failed every
                # later try in ~4 s - start this video once more from zero.
                restarted = True
                say("Restarting download")
                continue
            if not looks_like_network_error(raw):
                return result
            attempt += 1
            if attempt >= attempts:
                return result
            say(f"Network error · retry {attempt}/{attempts - 1}")
            if not cancel_wait(retry_delay, cancel, sleep):
                return DownloadResult(False, error="cancelled")
        return result
    finally:
        if pacer is not None:
            pacer.release(platform)
