"""Which asset folder a creator's downloads go to (v1.44.0).

- creator linked to no asset   -> "" (= <Master>\\_Unassigned\\<creator>)
- linked to exactly one asset  -> that asset
- linked to several assets     -> the asset remembered for that creator (Settings), else ``chooser(handle, names)`` is
                                  asked once and its answer is remembered (None = the user cancelled)

Links = saved assets (``library_store.assets.linked_creators``) plus the built-in demo assets that were not deleted.
"""

from __future__ import annotations

from app.services import download_settings
from app.services.creator_links import handle_key, parse_links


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
