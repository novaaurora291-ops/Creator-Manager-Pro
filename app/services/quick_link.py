"""v1.47.0 Quick Link (owner mockup mock_5): My Assets > Asset Details > Linked Creators > "Quick Link".

Reads a creator profile URL from the clipboard (YouTube / TikTok / Instagram / Facebook), adds the creator to the
Creators DB when it is not saved yet and returns the @handle to link. Qt-free: the page reads the clipboard and does
the linking (``AssetsPage.quick_link``), so the link goes through the normal link path (cards, Asset Details and the
app-wide link event refresh).

Parsing = the Creators page's own parser (``import_links.clipboard_entries`` + ``detect_link``, the same one Quick
Add / Auto Import use). Saving = ``import_queue.save_creator_values`` (the Add Creator save path) with the basics the
link gives (platform, username, profile URL); niche / followers / photo can be filled later from Creators (Edit or
Auto Import). Duplicate check = ``creator_store.find_duplicate`` (case / @ / platform-alias insensitive).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.import_links import LinkError, ParsedLink, clipboard_entries, detect_link


@dataclass
class QuickLinkResult:
    ok: bool
    handle: str = ""          # "@name" to link to the asset
    added: bool = False       # True = the creator was added to Creators now
    message: str = ""         # toast text
    link: ParsedLink | None = None


def parse_clipboard(text: str) -> tuple[ParsedLink | None, str]:
    """(first creator profile link in the text, error text)."""
    text = (text or "").strip()
    if not text:
        return None, "Clipboard is empty - copy a creator's profile link first."
    reasons = []
    for entry in clipboard_entries(text) or [text]:
        try:
            return detect_link(entry), ""
        except LinkError as error:
            reasons.append(str(error))
    reason = reasons[0] if reasons else "no link found"
    return None, f"No creator profile link in the clipboard ({reason})."


def short_clip(text: str, limit: int = 40) -> str:
    """Tooltip preview of the clipboard ("instagram.com/somebarber")."""
    line = " ".join((text or "").split())
    for prefix in ("https://", "http://", "www."):
        if line.lower().startswith(prefix):
            line = line[len(prefix):]
    return line if len(line) <= limit else line[: limit - 1] + "…"


def handle_for(link: ParsedLink) -> str:
    return "@" + link.store_username.lstrip("@")


def ensure_creator(link: ParsedLink, store=None, save=None):
    """(creator, added). An existing creator (same platform + username) is reused; otherwise the basics are saved."""
    from app.data.sample_data import COUNTRY_UNKNOWN
    from app.storage.creator_store import creator_store

    store = store or creator_store()
    existing = store.find_duplicate(link.platform_label, link.store_username)
    if existing is not None:
        return existing, False
    if save is None:
        from app.services.import_queue import save_creator_values as save
    values = {
        "username": handle_for(link),
        "niche": "",
        "sub_niches": (),
        "audio_types": (),
        "platform": link.platform_label,
        "country": COUNTRY_UNKNOWN,
        "followers": "",
        "status": "Active",
        "photo_path": "",
        "display_name": "",
        "bio": "",
        "posts": "",
        "language": "",
        "profile_url": link.url,
        "source": "manual",
    }
    return save(values), True


def quick_link(text: str, linked_handles=(), store=None, save=None) -> QuickLinkResult:
    """Parse ``text`` (the clipboard), make sure the creator is in Creators, and say what to link. Never raises."""
    from app.services.creator_links import handle_key

    link, error = parse_clipboard(text)
    if link is None:
        return QuickLinkResult(False, message=error)
    try:
        creator, added = ensure_creator(link, store, save)
    except Exception as exc:  # noqa: BLE001 - a broken DB must not crash My Assets
        return QuickLinkResult(False, message=f"Could not add {link.display_handle} to Creators ({exc}).", link=link)
    handle = getattr(creator, "username", "") or handle_for(link)
    handle = "@" + str(handle).lstrip("@")
    already_linked = handle_key(handle) in {handle_key(item) for item in linked_handles}
    where = "added to Creators" if added else "already in Creators"
    if already_linked:
        return QuickLinkResult(True, handle, added, f"{handle} is already linked · {where}", link)
    return QuickLinkResult(True, handle, added, f"Linked {handle} · {where}", link)
