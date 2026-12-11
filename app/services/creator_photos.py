"""Linked-creator profile photos for My Assets (v1.15.0).

`CreatorPhotoIndex` resolves a linked @handle to its saved creator (creator id, name, photo_path, palette) so the asset
card and Asset Details draw the same picture. `is_generic_photo` spots a missing / unreadable / tiny / flat
placeholder picture; `refresh_creator_photo` re-downloads it with the existing profile sync (platform_profiles) and
saves it to creator_photos + creators.db. Drawing uses widgets.assets.round_photo (lru cache keyed on file mtime).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path


def handle_key(handle: str) -> str:
    return (handle or "").strip().lstrip("@").strip().lower()


@dataclass(frozen=True)
class LinkedPhoto:
    handle: str
    name: str
    photo_path: str = ""
    palette: int = 0
    creator_id: int | None = None


class CreatorPhotoIndex:
    def __init__(self, creators=()):
        self.by_key: dict[str, object] = {}
        for creator in creators:
            key = handle_key(getattr(creator, "username", ""))
            if key and key not in self.by_key:
                self.by_key[key] = creator

    def creator(self, handle: str):
        return self.by_key.get(handle_key(handle))

    def lookup(self, handle: str) -> LinkedPhoto:
        text = "@" + handle_key(handle) if handle_key(handle) else str(handle or "")
        creator = self.creator(handle)
        if creator is None:
            return LinkedPhoto(text, text.lstrip("@") or "?")
        return creator_photo(creator, text)


def creator_photo(creator, handle: str = "") -> LinkedPhoto:
    """Name / saved photo / palette / id of one saved creator object (v1.22.0: also used by the creator picker,
    which resolves each creator by its own row - so same-name or same-handle creators keep their own picture)."""
    key = handle_key(handle or getattr(creator, "username", ""))
    text = "@" + key if key else str(handle or "")
    name = (getattr(creator, "display_name", "") or "").strip() or text.lstrip("@") or "?"
    path = getattr(creator, "photo_path", "") or ""
    if path and not Path(path).is_file():
        path = ""
    return LinkedPhoto(text, name, path, int(getattr(creator, "avatar", 0) or 0), getattr(creator, "id", None))


def is_generic_photo(path: str) -> bool:
    """True when there is no usable real photo: missing/unreadable file, tiny image or a flat placeholder."""
    if not path or not Path(path).is_file():
        return True
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    image = QImage(path)
    if image.isNull() or min(image.width(), image.height()) < 64:
        return True
    small = image.scaled(24, 24, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    colours = {small.pixel(x, y) >> 4 & 0x0F0F0F for x in range(24) for y in range(24)}
    return len(colours) < 10  # grey silhouette / single-colour default avatar


PROFILE_URLS = {
    "instagram": "https://www.instagram.com/{}/",
    "tiktok": "https://www.tiktok.com/@{}",
    "youtube": "https://www.youtube.com/@{}",
    "facebook": "https://www.facebook.com/{}",
}


def refresh_creator_photo(creator, fetch=None, download=None, store=None) -> str:
    """Blocking (run off the UI thread). Fetches the profile, saves the highest-resolution picture the platform
    gives, updates the creator row and returns the new photo path ("" when nothing better was found)."""
    from app.services.import_links import detect_link
    from app.services.platform_profiles import download_picture, fetch_profile
    from app.services.platforms import creator_platform
    from app.storage.creator_store import creator_store, normalize_username, photos_dir

    fetch = fetch or fetch_profile
    download = download or download_picture
    store = store or creator_store()
    username = handle_key(getattr(creator, "username", ""))
    platform = creator_platform(creator)   # v1.37.0: saved platform -> profile URL; no Instagram guess
    url = getattr(creator, "profile_url", "") or PROFILE_URLS.get(platform, "").format(username)
    if not username or not url:
        return ""
    link = detect_link(url)
    profile = fetch(link)
    data = profile.picture_bytes or (download(profile.avatar_url, link.url) if profile.avatar_url else b"")
    if not data:
        return ""
    target = photos_dir() / f"{platform}_{normalize_username(username) or 'creator'}_{datetime.now():%Y%m%d%H%M%S%f}.jpg"
    target.write_bytes(data)
    if is_generic_photo(str(target)):
        target.unlink(missing_ok=True)
        return ""
    old = getattr(creator, "photo_path", "") or ""
    store.update(replace(creator, photo_path=str(target)))
    if old and Path(old) != target:
        try:
            if Path(old).resolve().parent == photos_dir().resolve():
                Path(old).unlink(missing_ok=True)
        except OSError:
            pass
    return str(target)
