"""Video file folders (v1.44.0): where downloads live, the Uploaded\\ move and its Undo. Qt-free, no network.

Layout (Settings > Downloads > Master folder)::

    <Master>\\<Asset name>\\<Creator handle>\\<platform>_<video id>.mp4   (+ same name .txt = caption sidecar)
    <Master>\\<Asset name>\\<Creator handle>\\Uploaded\\...               (after "Mark uploaded" / a drop)
    <Master>\\_Unassigned\\<Creator handle>\\...                          (creator not linked to any asset)

Names are made safe for Windows (``sanitize_name``). Files are only ever MOVED (never deleted, never overwritten:
a name that is already taken gets " (2)", " (3)" ...).
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

UNASSIGNED = "_Unassigned"
UPLOADED = "Uploaded"
SIDECAR_SUFFIX = ".txt"
MAX_NAME = 80
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def default_master_folder() -> str:
    """D:\\CMP Videos when a D: drive exists (Windows), else <home>\\Videos\\CMP Videos."""
    if os.name == "nt" and os.path.isdir("D:\\"):
        return "D:\\CMP Videos"
    return str(Path.home() / "Videos" / "CMP Videos")


def sanitize_name(name: str, fallback: str = "Unknown") -> str:
    """A single Windows-safe folder / file name: no <>:"/\\|?* or control chars, no trailing dots / spaces,
    no reserved device names (CON, NUL, COM1 ...), at most 80 characters."""
    text = _INVALID.sub("_", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip().strip(".").strip()
    text = text[:MAX_NAME].rstrip(" .")
    if not text or set(text) <= {"_"}:
        text = fallback
    if text.split(".")[0].upper() in _RESERVED:
        text = "_" + text
    return text


def creator_folder_name(handle: str) -> str:
    bare = str(handle or "").strip().lstrip("@").strip()
    return sanitize_name("@" + bare if bare else "", "Unknown creator")


def creator_folder(master: str | Path, asset: str | None, handle: str, structure: str = "asset_creator") -> Path:
    """<Master>\\<Asset>\\<@handle> (asset None / "" -> <Master>\\_Unassigned\\<@handle>).

    v1.49.0 ``structure`` (Settings > Download > Folder structure): "asset_creator" (default, above), "creator"
    (<Master>\\<@handle>) or "asset" (<Master>\\<Asset>, creators without an asset -> <Master>\\_Unassigned)."""
    asset_part = sanitize_name(asset, UNASSIGNED) if (asset or "").strip() else UNASSIGNED
    if structure == "creator":
        return Path(master) / creator_folder_name(handle)
    if structure == "asset":
        return Path(master) / asset_part
    return Path(master) / asset_part / creator_folder_name(handle)


def uploaded_folder(video_path: str | Path) -> Path:
    """The Uploaded\\ folder next to a downloaded video."""
    return Path(video_path).parent / UPLOADED


def is_in_uploaded(video_path: str | Path) -> bool:
    return Path(video_path).parent.name.lower() == UPLOADED.lower()


def sidecar_path(video_path: str | Path) -> Path:
    return Path(video_path).with_suffix(SIDECAR_SUFFIX)


def write_sidecar(video_path: str | Path, caption: str) -> str:
    """Write the caption as <video>.txt (UTF-8) next to the file; returns its path ('' when there is no caption)."""
    if not (caption or "").strip() or not video_path:
        return ""
    path = sidecar_path(video_path)
    path.write_text(caption.strip() + "\n", encoding="utf-8")
    return str(path)


def read_sidecar(video_path: str | Path) -> str:
    try:
        return sidecar_path(video_path).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""


def unique_path(path: str | Path) -> Path:
    """``path`` when it is free, else 'name (2).ext', 'name (3).ext' ... (never overwrite a file)."""
    path = Path(path)
    if not path.exists():
        return path
    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({counter}){path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


@dataclass(frozen=True)
class MoveResult:
    ok: bool
    video_path: str = ""          # where the video is now
    previous_path: str = ""       # where it was (Undo moves it back here)
    sidecar_path: str = ""
    previous_sidecar: str = ""
    error: str = ""


def _move(source: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target = unique_path(target)
    shutil.move(str(source), str(target))
    return target


def move_to_uploaded(video_path: str | Path) -> MoveResult:
    """Move a video (and its .txt caption) into its folder's Uploaded\\ subfolder. Already there -> no move."""
    source = Path(video_path or "")
    if not str(video_path or "") or not source.is_file():
        return MoveResult(False, error="the video file is not on disk")
    if is_in_uploaded(source):
        side = sidecar_path(source)
        return MoveResult(True, str(source), str(source), str(side) if side.exists() else "",
                          str(side) if side.exists() else "")
    try:
        target = _move(source, uploaded_folder(source) / source.name)
    except OSError as error:
        return MoveResult(False, error=f"could not move the file ({error.strerror or error})")
    side, new_side = sidecar_path(source), ""
    if side.is_file():
        try:
            new_side = str(_move(side, sidecar_path(target)))
        except OSError:
            new_side = ""
    return MoveResult(True, str(target), str(source), new_side, str(side) if new_side else "")


def undo_move(result: MoveResult) -> MoveResult:
    """Put a moved video (and caption) back where it was. Returns the reverse move."""
    if not result.ok or not result.previous_path or result.previous_path == result.video_path:
        return MoveResult(True, result.video_path, result.video_path)
    source = Path(result.video_path)
    if not source.is_file():
        return MoveResult(False, error="the moved file is not on disk any more")
    try:
        target = _move(source, Path(result.previous_path))
    except OSError as error:
        return MoveResult(False, error=f"could not move the file back ({error.strerror or error})")
    side = ""
    if result.sidecar_path and Path(result.sidecar_path).is_file():
        try:
            side = str(_move(Path(result.sidecar_path), sidecar_path(target)))
        except OSError:
            side = ""
    return MoveResult(True, str(target), result.video_path, side, result.sidecar_path)


def open_in_explorer(path: str | Path) -> bool:
    """Show a file selected in Explorer (or open a folder). Never raises."""
    import subprocess
    import sys

    target = Path(path or "")
    try:
        if sys.platform == "win32":
            if target.is_file():
                subprocess.Popen(["explorer", "/select,", str(target)])  # noqa: S603,S607
            elif target.is_dir():
                os.startfile(str(target))  # type: ignore[attr-defined]  # noqa: S606
            else:
                return False
            return True
        folder = target if target.is_dir() else target.parent
        if not folder.is_dir():
            return False
        subprocess.Popen(["xdg-open", str(folder)])  # noqa: S603,S607
        return True
    except OSError:
        return False
