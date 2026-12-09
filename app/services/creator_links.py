"""Creator <-> asset links (v1.20.0): one place for the handle rules and the change notification.

An asset's linked creators are stored as comma-separated @handles in `library_store.assets.linked_creators`.
Handles compare case- and @-insensitively, so "@Ali.Reels" and "ali.reels" are the same creator (no duplicates).
Linking / unlinking only touches that column: creators and assets themselves are never deleted.

`link_events()` is an app-wide Qt notifier. Whoever changes links (Creators page "Link to Asset", the My Assets
Manage dialog) emits `changed(asset_store_id, source)`; My Assets reloads its saved assets when another page made the
change, so the Asset Details sidebar ("Linked Creators (N)", avatar grid, Basic Information) is current at once.
"""

from PySide6.QtCore import QObject, Signal


def handle_key(handle) -> str:
    return str(handle or "").strip().lstrip("@").strip().lower()


def clean_handle(handle) -> str:
    bare = str(handle or "").strip().lstrip("@").strip()
    return f"@{bare}" if bare else ""


def parse_links(text) -> tuple[str, ...]:
    return tuple(part.strip() for part in str(text or "").split(",") if part.strip())


def format_links(handles) -> str:
    return ", ".join(handles)


def merge_links(existing, handles) -> tuple[tuple[str, ...], list[str]]:
    """(new links, added): existing order kept, new handles appended once, duplicates (any case / @) skipped."""
    current = list(existing)
    seen = {handle_key(h) for h in current}
    added: list[str] = []
    for handle in handles:
        key = handle_key(handle)
        if key and key not in seen:
            seen.add(key)
            added.append(clean_handle(handle))
    return tuple(current + added), added


def remove_links(existing, handles) -> tuple[tuple[str, ...], list[str]]:
    """(new links, removed): drop every existing handle matching one of `handles`."""
    drop = {handle_key(h) for h in handles if handle_key(h)}
    kept, removed = [], []
    for handle in existing:
        (removed if handle_key(handle) in drop else kept).append(handle)
    return tuple(kept), removed


class LinkEvents(QObject):
    changed = Signal(int, object)  # asset store id, source object (who made the change)


_events: LinkEvents | None = None


def link_events() -> LinkEvents:
    global _events
    if _events is None:
        _events = LinkEvents()
    return _events


def notify_changed(asset_store_id: int, source=None) -> None:
    link_events().changed.emit(int(asset_store_id), source)
