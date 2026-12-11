"""Video Manager one-click clipboard import (v1.36.0): "+ Add Video" reads the clipboard once.

- ``parse_video_link(text)``: platform + canonical URL + duplicate key of one *video* link (Instagram reel / post /
  tv, TikTok video + short links, YouTube watch / shorts / youtu.be / live, Facebook reel / watch / videos / fb.watch /
  share links). Profile links and other sites are invalid.
- ``video_key(url)``: comparable key of a video link (Instagram shortcode, TikTok / YouTube / Facebook video id,
  else ``video_import.url_key``), so ``/reel/X`` and ``/p/X?igsh=…`` are the same video.
- ``split_clipboard(text, saved_keys, inflight_keys)``: new links / invalid pieces / duplicates (in the paste, already
  saved in the library, or already fetching in this session).
- ``ClipboardImportController`` (QObject): ONE import state shared by the Grid and the List View. Each new link is an
  ``ImportItem`` (newest first) that starts as "fetching"; metadata comes from ``video_media.fetch_video_meta`` on a
  QThreadPool (never the UI thread). Success saves a ``VideoRecord`` to ``library_store`` and the item turns "ready";
  failure keeps the item as "failed" with a short reason and ``retry()``.
"""

import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.services import video_import as vi
from app.services import video_media
from app.services.import_links import split_entries

FETCHING = "fetching"
READY = "ready"
FAILED = "failed"

PLATFORM_LABELS = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}

_IG = re.compile(r"^/(?:[A-Za-z0-9_.]+/)?(p|reel|reels|tv)/([A-Za-z0-9_-]{5,})", re.IGNORECASE)
_TT_VIDEO = re.compile(r"^/@([A-Za-z0-9._]{2,24})/(?:video|photo)/(\d{6,})")
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_FB_ID = re.compile(r"^\d{5,}$")
_TRAILING = ".,;:!?)]}>\"'"


class VideoLinkError(ValueError):
    pass


@dataclass(frozen=True)
class VideoLink:
    platform: str      # instagram | tiktok | youtube | facebook
    url: str           # canonical https URL that is fetched and saved
    key: str           # duplicate key (see video_key)
    raw: str = ""

    @property
    def platform_label(self) -> str:
        return PLATFORM_LABELS[self.platform]


def _clean(text: str) -> str:
    return (text or "").strip().strip("<>\"'").rstrip(_TRAILING)


def parse_video_link(text: str) -> VideoLink:
    """One supported video link -> ``VideoLink``; raises ``VideoLinkError`` with a short reason otherwise."""
    raw = _clean(text)
    if not raw:
        raise VideoLinkError("empty")
    candidate = raw if re.match(r"^https?://", raw, re.IGNORECASE) else "https://" + raw
    parsed = urllib.parse.urlparse(candidate)
    host = (parsed.hostname or "").lower()
    for prefix in ("www.", "m.", "web.", "mobile.", "mbasic."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    path = parsed.path or "/"
    query = urllib.parse.parse_qs(parsed.query)

    def ends(*domains: str) -> bool:
        return any(host == domain or host.endswith("." + domain) for domain in domains)

    if ends("instagram.com", "instagr.am"):
        match = _IG.match(path)
        if not match:
            raise VideoLinkError("Instagram link is not a reel / post")
        kind = {"reels": "reel"}.get(match.group(1).lower(), match.group(1).lower())
        code = match.group(2)
        return VideoLink("instagram", f"https://www.instagram.com/{kind}/{code}/", f"instagram:{code}", raw)
    if ends("tiktok.com"):
        match = _TT_VIDEO.match(path)
        if match:
            user, video_id = match.group(1), match.group(2)
            return VideoLink("tiktok", f"https://www.tiktok.com/@{user}/video/{video_id}", f"tiktok:{video_id}", raw)
        parts = [part for part in path.split("/") if part]
        if host in ("vm.tiktok.com", "vt.tiktok.com") and parts:
            return VideoLink("tiktok", f"https://{host}/{parts[0]}/", f"tiktok:{host}/{parts[0]}", raw)
        if parts and parts[0] == "t" and len(parts) > 1:
            return VideoLink("tiktok", f"https://www.tiktok.com/t/{parts[1]}/", f"tiktok:t/{parts[1]}", raw)
        raise VideoLinkError("TikTok link is not a video")
    if ends("youtube.com", "youtu.be"):
        parts = [part for part in path.split("/") if part]
        video_id, shorts = "", False
        if host == "youtu.be" and parts:
            video_id = parts[0]
        elif parts and parts[0] in ("shorts", "live", "embed", "v") and len(parts) > 1:
            video_id, shorts = parts[1], parts[0] == "shorts"
        elif parts and parts[0] == "watch":
            video_id = (query.get("v") or [""])[0]
        if not _YT_ID.match(video_id or ""):
            raise VideoLinkError("YouTube link is not a video")
        url = f"https://www.youtube.com/shorts/{video_id}" if shorts else f"https://www.youtube.com/watch?v={video_id}"
        return VideoLink("youtube", url, f"youtube:{video_id}", raw)
    if ends("facebook.com", "fb.com", "fb.watch"):
        parts = [part for part in path.split("/") if part]
        if host == "fb.watch" and parts:
            return VideoLink("facebook", f"https://fb.watch/{parts[0]}/", f"facebook:watch/{parts[0]}", raw)
        lowered = [part.lower() for part in parts]
        if lowered[:1] in (["reel"], ["reels"]) and len(parts) > 1 and _FB_ID.match(parts[1]):
            return VideoLink("facebook", f"https://www.facebook.com/reel/{parts[1]}", f"facebook:{parts[1]}", raw)
        if lowered[:1] == ["watch"]:
            video_id = (query.get("v") or [""])[0]
            if _FB_ID.match(video_id):
                return VideoLink("facebook", f"https://www.facebook.com/watch/?v={video_id}", f"facebook:{video_id}", raw)
        if "videos" in lowered:
            index = lowered.index("videos")
            ids = [part for part in parts[index + 1:] if _FB_ID.match(part)]
            if ids:
                return VideoLink("facebook", "https://www.facebook.com/" + "/".join(parts[:index + 1] + [ids[-1]]),
                                 f"facebook:{ids[-1]}", raw)
        if lowered[:1] == ["share"] and len(parts) > 2 and lowered[1] in ("v", "r"):
            return VideoLink("facebook", f"https://www.facebook.com/share/{lowered[1]}/{parts[2]}/",
                             f"facebook:share/{parts[2]}", raw)
        raise VideoLinkError("Facebook link is not a video / reel")
    raise VideoLinkError("Not an Instagram, TikTok, YouTube or Facebook link")


def video_key(url: str) -> str:
    """Duplicate key of any stored URL: the video id for supported links, else ``video_import.url_key``."""
    try:
        return parse_video_link(url).key
    except VideoLinkError:
        return vi.url_key(url or "")


def clipboard_pieces(text: str) -> list[str]:
    """Link-like pieces of clipboard text (anything with a dot or a slash); plain words are ignored."""
    pieces = []
    for piece in split_entries(text):
        piece = _clean(piece)
        if piece and ("/" in piece or "." in piece.strip(".")):
            pieces.append(piece)
    return pieces


@dataclass
class ClipboardSplit:
    new: list[VideoLink] = field(default_factory=list)
    invalid: list[tuple[str, str]] = field(default_factory=list)       # (piece, reason)
    duplicates: list[tuple[str, str]] = field(default_factory=list)    # (url, "saved" | "fetching" | "repeated")


def split_clipboard(text: str, saved_keys: set[str] | None = None, inflight_keys: set[str] | None = None
                    ) -> ClipboardSplit:
    result = ClipboardSplit()
    saved_keys = saved_keys or set()
    inflight_keys = inflight_keys or set()
    seen: set[str] = set()
    for piece in clipboard_pieces(text):
        try:
            link = parse_video_link(piece)
        except VideoLinkError as error:
            result.invalid.append((piece, str(error)))
            continue
        if link.key in seen:
            result.duplicates.append((link.url, "repeated"))
        elif link.key in saved_keys:
            result.duplicates.append((link.url, "saved"))
        elif link.key in inflight_keys:
            result.duplicates.append((link.url, "fetching"))
        else:
            result.new.append(link)
        seen.add(link.key)
    return result


# ---------------------------------------------------------------------------------------------- import state
@dataclass
class ImportItem:
    identifier: int            # negative, unique per session (never clashes with demo / saved video ids)
    url: str
    key: str
    platform: str
    state: str = FETCHING
    error: str = ""
    title: str = ""
    thumbnail_url: str = ""
    views: int | None = None
    likes: int | None = None
    handle: str = ""
    saved_id: int | None = None
    attempts: int = 0

    @property
    def platform_label(self) -> str:
        return PLATFORM_LABELS.get(self.platform, "")


class _Signals(QObject):
    done = Signal(int, int, object)     # identifier, attempt, VideoMeta


class _FetchTask(QRunnable):
    def __init__(self, identifier: int, attempt: int, url: str, fetcher: Callable, signals: _Signals):
        super().__init__()
        self.identifier, self.attempt, self.url, self.fetcher, self.signals = identifier, attempt, url, fetcher, signals
        self.setAutoDelete(True)

    def run(self):
        try:
            meta = self.fetcher(self.url)
        except Exception as error:  # noqa: BLE001 - a fetch must never crash the pool
            meta = video_media.VideoMeta(False, self.url, error=video_media._short_error(str(error)))
        self.signals.done.emit(self.identifier, self.attempt, meta)


@dataclass
class ImportResult:
    added: list[ImportItem] = field(default_factory=list)
    invalid: list[tuple[str, str]] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)
    empty: bool = False

    def message(self) -> str:
        """Short toast text ('' when nothing needs saying: every link was new)."""
        if self.empty:
            return "Clipboard is empty — copy one or more video links first."
        if not self.added:
            if self.duplicates and not self.invalid:
                fetching = all(reason == "fetching" for _url, reason in self.duplicates)
                return "These videos are already fetching." if fetching else \
                    "These videos are already in your library."
            if self.duplicates:
                return "No new video links — the rest are duplicates or not supported."
            return "No supported video links found in the clipboard."
        skipped = []
        if self.duplicates:
            skipped.append(f"{len(self.duplicates)} duplicate{'s' if len(self.duplicates) != 1 else ''}")
        if self.invalid:
            skipped.append(f"{len(self.invalid)} invalid")
        if not skipped:
            return ""
        count = len(self.added)
        return f"Fetching {count} video{'s' if count != 1 else ''} · skipped {' · '.join(skipped)}"


class ClipboardImportController(QObject):
    """One import state for the Video Manager (Grid + List). ``changed`` after any item change; ``saved(item)`` after
    a Ready video was written to the library (the page reloads its saved videos then)."""

    changed = Signal()
    saved = Signal(object)

    def __init__(self, parent: QObject | None = None, fetcher: Callable | None = None, store=None,
                 pool: QThreadPool | None = None):
        super().__init__(parent)
        self.items: list[ImportItem] = []        # newest first (= top of the Grid / List)
        self.fetcher = fetcher or video_media.fetch_video_meta
        self._store = store
        self.pool = pool or QThreadPool(self)
        if pool is None:
            self.pool.setMaxThreadCount(3)
        self._signals = _Signals(self)
        self._signals.done.connect(self._fetched)
        self._next_id = -1

    # ------------------------------------------------------------------ store
    def store(self):
        if self._store is None:
            from app.storage.library_store import library_store

            return library_store()
        return self._store

    def saved_keys(self) -> set[str]:
        try:
            return {video_key(record.url) for record in self.store().list_videos() if record.url}
        except Exception:  # noqa: BLE001 - a broken DB must not block the import
            return set()

    def inflight_keys(self) -> set[str]:
        """Links already on screen in this session that are not saved (fetching or failed -> use Retry)."""
        return {item.key for item in self.items if item.state != READY}

    # ------------------------------------------------------------------ queries
    def item(self, identifier: int) -> ImportItem | None:
        return next((item for item in self.items if item.identifier == identifier), None)

    def item_for_saved(self, saved_id: int) -> ImportItem | None:
        return next((item for item in self.items if item.saved_id == saved_id), None)

    def pending(self) -> list[ImportItem]:
        return [item for item in self.items if item.state != READY]

    def busy(self) -> bool:
        return any(item.state == FETCHING for item in self.items)

    # ------------------------------------------------------------------ actions
    def import_text(self, text: str) -> ImportResult:
        """Parse clipboard text once; every new valid link becomes a fetching item at the top and starts fetching."""
        if not (text or "").strip():
            return ImportResult(empty=True)
        split = split_clipboard(text, self.saved_keys(), self.inflight_keys())
        result = ImportResult(invalid=split.invalid, duplicates=split.duplicates)
        for link in split.new:
            item = ImportItem(self._next_id, link.url, link.key, link.platform)
            self._next_id -= 1
            result.added.append(item)
        if result.added:
            self.items[:0] = result.added          # this paste on top, in clipboard order
            for item in result.added:
                self._start(item)
            self.changed.emit()
        return result

    def retry(self, identifier: int) -> bool:
        item = self.item(identifier)
        if item is None or item.state != FAILED:
            return False
        item.state, item.error = FETCHING, ""
        self._start(item)
        self.changed.emit()
        return True

    def _start(self, item: ImportItem) -> None:
        item.attempts += 1
        self.pool.start(_FetchTask(item.identifier, item.attempts, item.url, self.fetcher, self._signals))

    def _fetched(self, identifier: int, attempt: int, meta) -> None:
        item = self.item(identifier)
        if item is None or item.state != FETCHING or attempt != item.attempts:
            return
        if not getattr(meta, "ok", False):
            item.state = FAILED
            item.error = (getattr(meta, "error", "") or "could not fetch this video").strip()
            self.changed.emit()
            return
        item.title = meta.title
        item.thumbnail_url = meta.thumbnail_url
        item.views, item.likes = meta.views, meta.likes
        item.handle = meta.uploader or vi.handle_from_url(item.url)
        try:
            item.saved_id = self._save(item, meta)
        except Exception as error:  # noqa: BLE001 - a DB error is shown on the card, Retry tries again
            item.state, item.error = FAILED, f"could not save to the library ({type(error).__name__})"
            self.changed.emit()
            return
        item.state = READY
        self.saved.emit(item)
        self.changed.emit()

    def _save(self, item: ImportItem, meta) -> int:
        from app.storage.creator_store import display_username
        from app.storage.library_store import VideoRecord

        store = self.store()
        for record in store.list_videos():      # saved meanwhile (Excel import, another paste): reuse that row
            if record.url and video_key(record.url) == item.key:
                return record.id
        record = store.add_video(VideoRecord(
            creator_username=display_username(item.handle) if item.handle else "",
            platform=item.platform_label,
            title=item.title or item.url,
            url=item.url,
            thumbnail_url=item.thumbnail_url,
            views=item.views or 0,
            likes=item.likes or 0,
            published_date=getattr(meta, "published_date", "") or "",
        ))
        return record.id
