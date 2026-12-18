"""Which asset folder a creator's downloads go to (v1.44.0).

- creator linked to no asset   -> "" (= <Master>\\_Unassigned\\<creator>)
- linked to exactly one asset  -> that asset
- linked to several assets     -> the asset remembered for that creator (Settings), else ``chooser(handle, names)`` is
                                  asked once and its answer is remembered (None = the user cancelled)

Links = saved assets (``library_store.assets.linked_creators``) plus the built-in demo assets that were not deleted.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services import download_settings
from app.services.creator_links import clean_handle, handle_key, parse_links


@dataclass(frozen=True)
class AssetLink:
    """An asset of My Assets with its linked creators (v1.45.0 Video Manager asset filter)."""

    name: str
    platform: str = ""
    handles: tuple[str, ...] = ()    # "@handle"s in the asset's own order, no duplicates (any case / "@")
    avatar_path: str = ""            # v1.45.1: the asset's saved profile picture (same file My Assets shows), "" = none
    palette: int = 0                 # v1.45.1: My Assets initials-circle palette (``Asset.color``)


def asset_links() -> list[AssetLink]:
    """Every asset (saved assets, then the demo assets that were not deleted) with its linked creators - the same
    links ``linked_asset_names`` reads. Assets with the same name are merged (links appended once)."""
    found: dict[str, tuple[str, list[str]]] = {}
    pictures: dict[str, tuple[str, int]] = {}   # v1.45.1: name -> (avatar_path, palette), first asset wins

    def add(name, platform, handles, avatar_path="", palette=0) -> None:
        name = str(name or "").strip()
        if not name:
            return
        entry = found.setdefault(name, (str(platform or ""), []))
        avatar_path = str(avatar_path or "")
        if name not in pictures:
            pictures[name] = (avatar_path, int(palette or 0))
        elif avatar_path and not pictures[name][0]:     # a merged asset without a picture takes the next one's
            pictures[name] = (avatar_path, pictures[name][1])
        seen = {handle_key(h) for h in entry[1]}
        for handle in handles:
            key = handle_key(handle)
            if key and key not in seen:
                seen.add(key)
                entry[1].append(clean_handle(handle))

    hidden: set[int] = set()
    try:
        from app.storage.library_store import library_store

        store = library_store()
        try:
            from app.services.asset_import import STORE_ID_OFFSET as offset
        except Exception:  # noqa: BLE001
            offset = 0
        for asset in store.list_assets():
            # same picture + palette My Assets shows (``asset_import.asset_from_record``): a local file only
            add(asset.name, asset.platform, parse_links(asset.linked_creators), asset.avatar_path,
                (offset + int(asset.id or 0)) % 6)
        hidden = store.deleted_demo_assets()
    except Exception:  # noqa: BLE001 - a broken DB must not break the Video Manager
        pass
    try:
        from app.data.asset_data import demo_asset_records   # v1.46.2: [] unless CMP_DEMO_DATA=1

        for asset in demo_asset_records():
            if asset.identifier not in hidden:
                add(asset.name, asset.platform, asset.creators, getattr(asset, "avatar_path", ""),
                    getattr(asset, "color", 0))
    except Exception:  # noqa: BLE001
        pass
    return [AssetLink(name, platform, tuple(handles), *pictures.get(name, ("", 0)))
            for name, (platform, handles) in found.items()]


def linked_asset_names(handle: str) -> list[str]:
    key = handle_key(handle)
    if not key:
        return []
    names: list[str] = []
    try:
        from app.storage.library_store import library_store

        store = library_store()
        for asset in store.list_assets():
            if key in {handle_key(h) for h in parse_links(asset.linked_creators)} and asset.name.strip():
                names.append(asset.name.strip())
        hidden = store.deleted_demo_assets()
    except Exception:  # noqa: BLE001 - a broken DB must not stop a download
        hidden = set()
    try:
        from app.data.asset_data import demo_asset_records   # v1.46.2: [] unless CMP_DEMO_DATA=1

        for asset in demo_asset_records():
            if asset.identifier not in hidden and key in {handle_key(h) for h in asset.creators}:
                names.append(asset.name.strip())
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(name for name in names if name))


def resolve_asset(handle: str, chooser=None) -> str | None:
    """Asset name for a creator's downloads ('' = _Unassigned, None = the chooser was cancelled)."""
    names = linked_asset_names(handle)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    remembered = download_settings.remembered_asset(handle)
    if remembered in names:
        return remembered
    if chooser is None:
        return names[0]
    choice = chooser(handle, names)
    if not choice:
        return None
    download_settings.remember_asset(handle, choice)
    return choice
