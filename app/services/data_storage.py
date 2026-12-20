"""v1.58.0 Settings > General: what CMP's data folder holds and a SAFE "Clean temp & cache" (Qt-free).

``usage(folder)`` sizes the data folder (``creator_store.data_dir()``) in four groups:

* ``database``    the SQLite files (``*.db`` + ``-wal`` / ``-shm``) - creators, library, marks, online scrape
* ``thumbnails``  ``video_thumbnails``, ``creator_photos``, ``asset_photos``
* ``cache``       browser caches of CMP's own browser profiles (``WebView2`` = the in-app creator browser and video
                  preview, ``gemini_chrome_profile`` = the Gemini login): only the folders in ``CACHE_DIRS``, plus
                  CMP's leftover temp folders in the system temp folder (``cmp_lai_*``, ``cmp_ytdlp_*``)
* ``other``       everything else (browser logins / cookies, Local AI models, tools, logs, settings backups)

``clean_cache(folder)`` deletes ONLY the ``cache`` group. Downloads (they live in the master folder, never here), the
databases, thumbnails, settings, the browser profiles' cookies / logins and the Local AI models are never touched.
Files a running browser keeps open are skipped (counted, no error).
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time

CACHE_DIRS = {"cache", "code cache", "gpucache", "shadercache", "grshadercache", "gpupersistentcache",
              "dawngraphitecache", "dawnwebgpucache"}
PROFILE_DIRS = ("WebView2", "gemini_chrome_profile")
THUMB_DIRS = ("video_thumbnails", "creator_photos", "asset_photos")
TEMP_PREFIXES = ("cmp_lai_", "cmp_ytdlp_")
TEMP_MIN_AGE_S = 3600          # a temp folder younger than this may still be in use (a caption / yt-dlp update)


def _tree_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def cache_dirs(folder: str) -> list[str]:
    """The browser cache folders inside CMP's own browser profiles (outermost only)."""
    found = []
    for profile in PROFILE_DIRS:
        base = os.path.join(folder, profile)
        if not os.path.isdir(base):
            continue
        for root, dirs, _files in os.walk(base):
            keep = []
            for name in dirs:
                if name.lower() in CACHE_DIRS:
                    found.append(os.path.join(root, name))
                else:
                    keep.append(name)
            dirs[:] = keep                      # never walk into a cache folder again
    return found


def temp_dirs(temp_root: str | None = None, now: float | None = None) -> list[str]:
    """CMP's leftover temp folders (older than ``TEMP_MIN_AGE_S``) in the system temp folder."""
    root = temp_root or tempfile.gettempdir()
    now = time.time() if now is None else now
    result = []
    try:
        names = os.listdir(root)
    except OSError:
        return []
    for name in names:
        path = os.path.join(root, name)
        if name.lower().startswith(TEMP_PREFIXES) and os.path.isdir(path):
            try:
                if now - os.path.getmtime(path) >= TEMP_MIN_AGE_S:
                    result.append(path)
            except OSError:
                pass
    return result


def usage(folder: str, temp_root: str | None = None) -> dict:
    """``{"database", "thumbnails", "cache", "other", "total"}`` in bytes (``total`` = the data folder + CMP temp)."""
    folder = str(folder)
    total = _tree_size(folder) if os.path.isdir(folder) else 0
    database = 0
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if name.lower().endswith((".db", ".db-wal", ".db-shm", ".db-journal")):
                try:
                    database += os.path.getsize(os.path.join(folder, name))
                except OSError:
                    pass
    thumbnails = sum(_tree_size(os.path.join(folder, name)) for name in THUMB_DIRS
                     if os.path.isdir(os.path.join(folder, name)))
    in_folder_cache = sum(_tree_size(path) for path in cache_dirs(folder))
    temp = sum(_tree_size(path) for path in temp_dirs(temp_root))
    other = max(0, total - database - thumbnails - in_folder_cache)
    return {"database": database, "thumbnails": thumbnails, "cache": in_folder_cache + temp, "other": other,
            "total": total + temp}


def _remove_contents(path: str) -> tuple[int, int]:
    """Delete what is inside ``path`` (the folder itself stays). Returns (bytes freed, files skipped)."""
    freed = skipped = 0
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files:
            item = os.path.join(root, name)
            try:
                size = os.path.getsize(item)
                os.remove(item)
                freed += size
            except OSError:
                skipped += 1                    # open in a running browser: left alone
        for name in dirs:
            try:
                os.rmdir(os.path.join(root, name))
            except OSError:
                pass
    return freed, skipped


def clean_cache(folder: str, temp_root: str | None = None) -> dict:
    """Delete the ``cache`` group only. Returns ``{"freed": bytes, "skipped": files in use}``."""
    freed = skipped = 0
    for path in cache_dirs(str(folder)):
        got, miss = _remove_contents(path)
        freed += got
        skipped += miss
    for path in temp_dirs(temp_root):
        got, miss = _remove_contents(path)
        freed += got
        skipped += miss
        if not miss:
            shutil.rmtree(path, ignore_errors=True)
    return {"freed": freed, "skipped": skipped}


def fmt_size(n: int) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.1f} GB"
    if n >= 1e6:
        return f"{n / 1e6:.0f} MB"
    if n >= 1e3:
        return f"{n / 1e3:.0f} KB"
    return f"{n} B"
