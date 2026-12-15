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


def asset_links() -> list[AssetLink]:
    """Every asset (saved assets, then the demo assets that were not deleted) with its linked creators - the same
    links ``linked_asset_names`` reads. Assets with the same name are merged (links appended once)."""
    found: dict[str, tuple[str, list[str]]] = {}

    def add(name, platform, handles) -> None:
        name = str(name or "").strip()
        if not name:
            return
        entry = found.setdefault(name, (str(platform or ""), []))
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
        for asset in store.list_assets():
            add(asset.name, asset.platform, parse_links(asset.linked_creators))
        hidden = store.deleted_demo_assets()
    except Exception:  # noqa: BLE001 - a broken DB must not break the Video Manager
        pass
    try:
        from app.data.asset_data import ASSET_RECORDS

        for asset in ASSET_RECORDS:
            if asset.identifier not in hidden:
                add(asset.name, asset.platform, asset.creators)
    except Exception:  # noqa: BLE001
        pass
    return [AssetLink(name, platform, tuple(handles)) for name, (platform, handles) in found.items()]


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
        from app.data.asset_data import ASSET_RECORDS

        for asset in ASSET_RECORDS:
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
