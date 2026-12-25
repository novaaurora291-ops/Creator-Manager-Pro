"""Drag & drop / Add Folder: files aur folders ko video files ki list mein badlo (UI ke bagair testable)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"}
_SKIP_DIRS = {"$recycle.bin", "system volume information", "__pycache__", "node_modules", ".git"}


def expand_video_paths(paths: Iterable[str | Path], recursive: bool = True, skip_suffix: str = "",
                       limit: int = 5000) -> list[str]:
    """Files + folders -> unique video files (folder ke andar sub-folders bhi). Order: jaise chhore gaye,
    folder ke andar naam ke hisaab se. skip_suffix: app ke apne output (_newmusic) dobara add na hon."""
    out: list[str] = []
    seen: set[str] = set()

    def take(f: Path):
        if f.suffix.lower() not in VIDEO_EXT:
            return
        if skip_suffix and f.stem.endswith(skip_suffix):
            return
        try:
            key = os.path.normcase(str(f.resolve()))
        except OSError:
            key = os.path.normcase(str(f))
        if key in seen:
            return
        seen.add(key)
        out.append(str(f))

    for raw in paths:
        if len(out) >= limit:
            break
        p = Path(str(raw).strip().strip('"'))
        if not str(p):
            continue
        if p.is_dir():
            if recursive:
                for root, dirs, files in os.walk(p):
                    dirs[:] = sorted(d for d in dirs if d.lower() not in _SKIP_DIRS and not d.startswith("."))
                    for name in sorted(files, key=str.lower):
                        take(Path(root) / name)
                        if len(out) >= limit:
                            break
            else:
                for f in sorted(p.iterdir(), key=lambda x: x.name.lower()):
                    if f.is_file():
                        take(f)
        elif p.is_file():
            take(p)
    return out


def paths_from_mime(mime) -> list[str]:
    """QMimeData -> local paths. Explorer 'file:///' URLs deta hai; kuch apps sirf text mein path dete hain."""
    if mime is None:
        return []
    paths: list[str] = []
    try:
        if mime.hasUrls():
            for u in mime.urls():
                if u.isLocalFile():
                    lp = u.toLocalFile()
                    if lp:
                        paths.append(lp)
    except Exception:
        pass
    if not paths:
        try:
            if mime.hasText():
                for line in mime.text().splitlines():
                    line = line.strip().strip('"')
                    if line.lower().startswith("file:///"):
                        from urllib.parse import unquote, urlparse
                        line = unquote(urlparse(line).path).lstrip("/") if os.name == "nt" else unquote(urlparse(line).path)
                    if line and (Path(line).is_dir() or Path(line).suffix.lower() in VIDEO_EXT) and Path(line).exists():
                        paths.append(line)
        except Exception:
            pass
    return [p for p in paths if Path(p).is_dir() or Path(p).suffix.lower() in VIDEO_EXT]
