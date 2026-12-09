"""Bulk Import link parsing (Add Creator > Auto Import).

Pure functions, no Qt and no network:
- `split_entries(text)`: one link per line, also comma / whitespace separated.
- `detect_link(text)`: platform + normalized handle from a profile URL (Instagram, TikTok, YouTube, Facebook).
- `analyze_links(text, exists)`: valid / duplicate-in-list / already-saved / invalid counts for the validation line.
- `extract_links_from_file(path)`: URLs from any cell of an .xlsx sheet, any CSV cell or any TXT line.
- `parse_count(text)`: "51M followers" / "1,234" / "12.5K" -> int (None when unknown).
"""

import csv
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

PLATFORM_LABELS = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}

_IG_USER = re.compile(r"^[A-Za-z0-9._]{1,30}$")
_TT_USER = re.compile(r"^[A-Za-z0-9._]{2,24}$")
_YT_HANDLE = re.compile(r"^[A-Za-z0-9._\-·]{3,30}$")
_YT_CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_\-]{22}$")
_YT_LEGACY = re.compile(r"^[A-Za-z0-9._\-]{1,100}$")
_FB_NAME = re.compile(r"^[A-Za-z0-9.\-]{2,80}$")
_URL_IN_TEXT = re.compile(
    r"(?:https?://)?(?:[a-z0-9\-]+\.)*(?:instagram\.com|instagr\.am|tiktok\.com|youtube\.com|youtu\.be|facebook\.com|fb\.com)"
    r"/[^\s,;\"'<>()\[\]]*",
    re.IGNORECASE,
)

_IG_RESERVED = {"p", "reel", "reels", "explore", "stories", "accounts", "tv", "direct", "about", "legal", "developer"}
_TT_RESERVED = {"video", "tag", "music", "discover", "explore", "foryou", "following", "live", "search", "login", "upload"}
_YT_RESERVED = {"watch", "shorts", "playlist", "results", "feed", "embed", "live", "hashtag", "post", "redirect"}
_FB_RESERVED = {
    "watch", "groups", "events", "marketplace", "gaming", "photo", "photo.php", "story.php", "permalink.php", "share",
    "sharer", "sharer.php", "login", "login.php", "reel", "reels", "videos", "hashtag", "help", "pages", "posts",
    "home.php", "messages", "notifications", "settings", "privacy", "policies", "plugins", "dialog", "l.php",
}


class LinkError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedLink:
    platform: str  # instagram | tiktok | youtube | facebook
    handle: str  # normalized: lowercase username / "@handle" / "channel/UC…" / numeric id
    url: str  # canonical profile URL
    raw: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.platform, self.handle.lower()

    @property
    def platform_label(self) -> str:
        return PLATFORM_LABELS[self.platform]

    @property
    def display_handle(self) -> str:
        if self.platform == "youtube" and self.handle.startswith("channel/"):
            return self.handle.split("/", 1)[1]
        if self.platform == "youtube" and self.handle.startswith(("c/", "user/")):
            return "@" + self.handle.split("/", 1)[1]
        if self.platform == "facebook" and self.handle.isdigit():
            return f"id {self.handle}"
        return "@" + self.handle.lstrip("@")

    @property
    def store_username(self) -> str:
        """The username saved in creators.db (and used for duplicate checks)."""
        if self.platform == "youtube":
            return self.handle.split("/", 1)[1] if "/" in self.handle else self.handle.lstrip("@")
        return self.handle.lstrip("@")


def split_entries(text: str) -> list[str]:
    """Lines, commas, semicolons and whitespace all separate entries. Empty pieces are dropped."""
    return [piece.strip() for piece in re.split(r"[\s,;]+", text or "") if piece.strip()]


def _host(parsed: urllib.parse.ParseResult) -> str:
    host = parsed.netloc.lower().split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def detect_link(text: str) -> ParsedLink:
    """Platform + normalized handle. Raises LinkError for anything that is not a creator profile link."""
    raw = (text or "").strip().strip("<>\"'")
    if not raw:
        raise LinkError("Empty line")
    candidate = raw if re.match(r"^https?://", raw, re.IGNORECASE) else "https://" + raw
    parsed = urllib.parse.urlparse(candidate)
    host = _host(parsed)
    parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    query = urllib.parse.parse_qs(parsed.query)

    def ends(*domains: str) -> bool:
        return any(host == domain or host.endswith("." + domain) for domain in domains)

    if ends("instagram.com", "instagr.am"):
        if not parts or parts[0].lower() in _IG_RESERVED:
            raise LinkError("Instagram link is not a profile (post / reel links are not supported)")
        name = parts[0].lstrip("@")
        if not _IG_USER.match(name):
            raise LinkError("Invalid Instagram username")
        name = name.lower()
        return ParsedLink("instagram", name, f"https://www.instagram.com/{name}/", raw)
    if ends("tiktok.com"):
        if not parts or not parts[0].startswith("@"):
            raise LinkError("TikTok link must look like tiktok.com/@username")
        name = parts[0][1:]
        if not _TT_USER.match(name) or name.lower() in _TT_RESERVED:
            raise LinkError("Invalid TikTok username")
        name = name.lower()
        return ParsedLink("tiktok", name, f"https://www.tiktok.com/@{name}", raw)
    if ends("youtube.com"):
        if not parts or parts[0].lower() in _YT_RESERVED:
            raise LinkError("YouTube link is not a channel (video links are not supported)")
        first = parts[0]
        if first.startswith("@"):
            name = first[1:]
            if not _YT_HANDLE.match(name):
                raise LinkError("Invalid YouTube handle")
            return ParsedLink("youtube", "@" + name.lower(), f"https://www.youtube.com/@{name}", raw)
        if first.lower() == "channel" and len(parts) > 1 and _YT_CHANNEL_ID.match(parts[1]):
            return ParsedLink("youtube", f"channel/{parts[1]}", f"https://www.youtube.com/channel/{parts[1]}", raw)
        if first.lower() in ("c", "user") and len(parts) > 1 and _YT_LEGACY.match(parts[1]):
            kind = first.lower()
            return ParsedLink("youtube", f"{kind}/{parts[1].lower()}", f"https://www.youtube.com/{kind}/{parts[1]}", raw)
        raise LinkError("YouTube link must be youtube.com/@handle, /channel/UC…, /c/name or /user/name")
    if ends("facebook.com", "fb.com"):
        if parts and parts[0].lower() == "profile.php":
            user_id = (query.get("id") or [""])[0]
            if not user_id.isdigit():
                raise LinkError("Facebook profile.php link needs a numeric id")
            return ParsedLink("facebook", user_id, f"https://www.facebook.com/profile.php?id={user_id}", raw)
        if parts and parts[0].lower() == "people" and len(parts) >= 3 and parts[2].isdigit():
            return ParsedLink("facebook", parts[2], f"https://www.facebook.com/profile.php?id={parts[2]}", raw)
        if parts and parts[0].lower() == "pg" and len(parts) > 1:
            parts = parts[1:]
        if not parts or parts[0].lower() in _FB_RESERVED or not _FB_NAME.match(parts[0]):
            raise LinkError("Facebook link is not a page / profile")
        name = parts[0].lower()
        return ParsedLink("facebook", name, f"https://www.facebook.com/{name}", raw)
    raise LinkError("Not an Instagram, TikTok, YouTube or Facebook link")


@dataclass
class LinkEntry:
    raw: str
    link: ParsedLink | None = None
    error: str = ""
    duplicate: str = ""  # "" | "list" (repeated in the pasted list) | "saved" (already in creators.db)


@dataclass
class LinkReport:
    entries: list[LinkEntry] = field(default_factory=list)

    @property
    def valid(self) -> list[LinkEntry]:
        return [entry for entry in self.entries if entry.link and not entry.duplicate]

    @property
    def duplicates(self) -> list[LinkEntry]:
        return [entry for entry in self.entries if entry.link and entry.duplicate]

    @property
    def invalid(self) -> list[LinkEntry]:
        return [entry for entry in self.entries if entry.link is None]

    def platform_counts(self) -> dict[str, int]:
        counts = {key: 0 for key in PLATFORM_LABELS}
        for entry in self.valid:
            counts[entry.link.platform] += 1
        return counts

    def summary(self) -> str:
        if not self.entries:
            return "Paste profile links — one per line"
        parts = [f"{len(self.valid)} valid link{'s' if len(self.valid) != 1 else ''}"]
        if self.duplicates:
            parts.append(f"{len(self.duplicates)} duplicate{'s' if len(self.duplicates) != 1 else ''}")
        if self.invalid:
            parts.append(f"{len(self.invalid)} invalid")
        return " • ".join(parts)


def analyze_links(text: str, exists: Callable[[str, str], bool] | None = None) -> LinkReport:
    """`exists(platform_label, store_username)` -> True when the creator is already saved."""
    report = LinkReport()
    seen: set[tuple[str, str]] = set()
    for raw in split_entries(text):
        try:
            link = detect_link(raw)
        except LinkError as error:
            report.entries.append(LinkEntry(raw, None, str(error)))
            continue
        entry = LinkEntry(raw, link)
        if link.key in seen:
            entry.duplicate = "list"
        elif exists is not None and exists(link.platform_label, link.store_username):
            entry.duplicate = "saved"
        seen.add(link.key)
        report.entries.append(entry)
    return report


def clipboard_entries(text: str) -> list[str]:
    """v1.17.0 Quick Add: link-like pieces of clipboard text (anything with a dot or a slash).

    Plain words around the links ("check these:") are ignored; link-like pieces that are not creator profile
    links (a post URL, google.com/…) stay in so they are reported as invalid with a short reason."""
    return [piece for piece in split_entries(text) if "." in piece.strip(".") or "/" in piece]


def link_for_row_display(row) -> str:
    """'@handle' for an import queue row (falls back to '' when the row's link can't be parsed)."""
    try:
        return detect_link(getattr(row, "url", "") or getattr(row, "raw", "")).display_handle
    except LinkError:
        return ""


def short_reason(entry: LinkEntry) -> str:
    """One short reason for a skipped Quick Add entry."""
    if entry.link is None:
        error = entry.error or "Invalid link"
        if error.startswith("Not an Instagram"):
            return "not a supported platform"
        if "post / reel" in error or "video links" in error:
            return "not a profile link"
        return error[0].lower() + error[1:]
    if entry.duplicate == "list":
        return "repeated in the clipboard"
    if entry.duplicate == "saved":
        return "already in Creators"
    return ""


# ---------------------------------------------------------------- files
def _cells_from_xlsx(path: Path) -> list[str]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    cells: list[str] = []
    try:
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    value = getattr(cell, "value", None)
                    if value is not None:
                        cells.append(str(value))
                    link = getattr(getattr(cell, "hyperlink", None), "target", None)
                    if link:
                        cells.append(str(link))
    finally:
        workbook.close()
    return cells


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            continue
    return data.decode("utf-8", "replace")


def extract_links_from_text(text: str) -> list[str]:
    """Every platform URL found anywhere in free text, in order, without exact repeats."""
    found: list[str] = []
    for match in _URL_IN_TEXT.finditer(text or ""):
        url = match.group(0).rstrip(".")
        if url not in found:
            found.append(url)
    return found


def extract_links_from_file(path: str | Path) -> list[str]:
    """URLs from an .xlsx (any sheet / cell, incl. hyperlinks), .csv (any cell) or .txt (any line)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        text = "\n".join(_cells_from_xlsx(path))
    elif suffix == ".csv":
        content = _read_text(path)
        try:
            dialect = csv.Sniffer().sniff(content[:4096], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = csv.reader(content.splitlines(), dialect)
        text = "\n".join(cell for row in rows for cell in row)
    elif suffix in (".txt", ".text", ".list", ""):
        text = _read_text(path)
    else:
        raise LinkError(f"Unsupported file type {suffix} — use .xlsx, .csv or .txt")
    return extract_links_from_text(text)


# ---------------------------------------------------------------- numbers
def parse_count(text: str | int | None) -> int | None:
    """'51M followers' -> 51_000_000, '1,234' -> 1234, '12.5K' -> 12500, '' / 'Unknown' -> None."""
    if text is None:
        return None
    if isinstance(text, int):
        return text
    match = re.search(r"(\d[\d,.\s]*)\s*(thousand|million|billion|[KkMmBb])?\b", str(text))
    if not match:
        return None
    number = match.group(1).replace(",", "").replace(" ", "").rstrip(".")
    try:
        value = float(number)
    except ValueError:
        return None
    unit = (match.group(2) or "").lower()
    factor = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}.get(unit, 1)
    return int(round(value * factor))
