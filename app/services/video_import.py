"""Video Manager "Import Excel": read any spreadsheet of videos, auto-detect its columns, match creators.

Pure logic (no Qt) so it is easy to test. The dialog lives in ``app/widgets/video_import.py``.

Flow::

    sheet = read_sheet(path)                       # .xlsx / .xlsm / .csv -> headers + rows
    mapping = detect_mapping(sheet.headers, sheet.rows)   # field -> column index (headers AND sample values)
    rows = build_rows(sheet, mapping, creators, existing_urls)  # parsed values + creator match per row
    records = to_records(rows)                     # VideoRecord list for library_store

Columns can have any name and any order: every column is scored on its header words *and* on what its first
values look like (links, 3M / 11.7K counts, status words, @handles, long text), then each field takes the best
column. Views vs likes without clear headers: the column with the bigger numbers is Views.
"""

from __future__ import annotations

import csv
import difflib
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

from app.services.import_links import LinkError, detect_link, parse_count
from app.storage.creator_store import normalize_username
from app.storage.library_store import VideoRecord

FIELDS = ("title", "url", "views", "likes", "status", "upload_status", "creator", "platform")
FIELD_LABELS = {
    "title": "Title",
    "url": "Video URL",
    "views": "Views",
    "likes": "Likes",
    "status": "Status",
    "upload_status": "Upload Status",
    "creator": "Creator",
    "platform": "Platform",
}
REQUIRED_FIELDS = ("title", "url")
PREVIEW_LIMIT = 2000      # rows read from one file
SAMPLE_ROWS = 25          # values looked at per column for detection

_HEADER_WORDS = {
    "title": ("title", "caption", "video title", "name", "description", "topic", "heading", "post"),
    "url": ("url", "link", "video link", "source", "source url", "href", "reel", "permalink"),
    "views": ("views", "view", "plays", "play count", "view count", "impressions", "reach", "watch"),
    "likes": ("likes", "like", "hearts", "reactions", "like count", "favourites", "favorites"),
    "status": ("status", "download status", "download", "state", "progress"),
    "upload_status": ("upload status", "upload", "uploaded", "posted", "publish status"),
    "creator": ("creator", "creator handle", "handle", "username", "user", "account", "channel", "author",
                "profile", "creator name", "influencer", "page", "who", "by", "owner"),
    "platform": ("platform", "network", "site", "app", "source platform"),
}
_NEGATIVE_WORDS = {
    "title": ("id", "url", "link", "date", "views", "likes", "status", "handle", "platform", "country", "niche"),
    "url": ("profile", "thumbnail", "image", "photo", "avatar"),
    "views": ("like",),
    "likes": ("view",),
    "creator": ("id", "country", "url", "link"),
}

DOWNLOAD_WORDS = {
    "Downloaded": ("downloaded", "done", "complete", "completed", "saved", "yes", "ok", "ready"),
    "Downloading": ("downloading", "in progress", "processing", "running"),
    "Failed": ("failed", "fail", "error", "broken", "missing"),
    "Pending": ("pending", "todo", "to do", "new", "queued", "waiting", "not downloaded", "no", "not started"),
}
UPLOAD_WORDS = {
    "Uploaded": ("uploaded", "posted", "published", "live", "public"),
    "Scheduled": ("scheduled", "planned", "queued for upload"),
    "Pending": ("pending upload", "not uploaded", "draft"),
}
PLATFORM_WORDS = {
    "Instagram": ("instagram", "ig", "insta", "reels"),
    "TikTok": ("tiktok", "tik tok", "tt"),
    "YouTube": ("youtube", "yt", "shorts"),
    "Facebook": ("facebook", "fb", "meta"),
}
_URL_RE = re.compile(r"^(https?://|www\.)\S+|^(instagram|tiktok|youtube|youtu|facebook|fb)\.(com|be|watch)/\S+",
                     re.IGNORECASE)
_COUNT_RE = re.compile(r"^\s*\d[\d,.\s]*\s*(k|m|b|thousand|million|billion)?\s*(views|likes|plays)?\s*$",
                       re.IGNORECASE)
_HANDLE_RE = re.compile(r"^@?[A-Za-z0-9._-]{2,40}$")


# ---------------------------------------------------------------------------------------- reading
@dataclass
class Sheet:
    path: str
    sheet_name: str
    headers: list[str]
    rows: list[list[str]]
    sheet_names: list[str] = field(default_factory=list)
    truncated: bool = False


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value).strip()


def _header_row(rows: list[list[str]]) -> int:
    """First row (of the first 10) that looks like headers: >=2 non-empty text cells and no links / big numbers."""
    for index, row in enumerate(rows[:10]):
        cells = [cell for cell in row if cell]
        if len(cells) < 2:
            continue
        if any(_URL_RE.match(cell) for cell in cells):
            return -1  # data starts right away: no header row
        texty = sum(1 for cell in cells if not _COUNT_RE.match(cell))
        if texty >= max(2, len(cells) // 2):
            return index
        return -1
    return -1


def _finish(path: Path, sheet_name: str, raw: list[list[str]], sheet_names: list[str]) -> Sheet:
    raw = [row for row in raw if any(cell for cell in row)]
    width = max((len(row) for row in raw), default=0)
    raw = [row + [""] * (width - len(row)) for row in raw]
    header_index = _header_row(raw)
    if header_index >= 0:
        headers = [cell or f"Column {i + 1}" for i, cell in enumerate(raw[header_index])]
        body = raw[header_index + 1:]
    else:
        headers = [f"Column {i + 1}" for i in range(width)]
        body = raw
    # drop columns that are empty in header and body
    keep = [i for i in range(width) if raw and (any(row[i] for row in body) or not headers[i].startswith("Column "))]
    headers = [headers[i] for i in keep]
    body = [[row[i] for i in keep] for row in body]
    truncated = len(body) > PREVIEW_LIMIT
    return Sheet(str(path), sheet_name, headers, body[:PREVIEW_LIMIT], sheet_names, truncated)


def _xlsx_rows(ws) -> list[list[str]]:
    rows = []
    for row in ws.iter_rows():
        values = []
        for cell in row:
            link = getattr(cell, "hyperlink", None)
            target = getattr(link, "target", None) if link else None
            text = _text(cell.value)
            values.append(target if target and not _URL_RE.match(text) and text else text)
        rows.append(values)
        if len(rows) > PREVIEW_LIMIT + 20:
            break
    return rows


def read_sheet(path: str | Path, sheet_name: str | None = None) -> Sheet:
    """Read .xlsx/.xlsm/.csv/.tsv. Picks ``sheet_name``, else a sheet called "Videos", else the best-scoring sheet."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv", ".txt"):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
        rows = [[cell.strip() for cell in row] for row in csv.reader(text.splitlines(), dialect)]
        return _finish(path, path.stem, rows, [path.stem])
    if suffix not in (".xlsx", ".xlsm"):
        raise ValueError(f"Unsupported file type {suffix or '(none)'}. Use .xlsx, .xlsm or .csv")
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=False, data_only=True)
    try:
        names = list(workbook.sheetnames)
        if sheet_name and sheet_name in names:
            return _finish(path, sheet_name, _xlsx_rows(workbook[sheet_name]), names)
        preferred = next((name for name in names if name.strip().lower() == "videos"), None)
        if preferred:
            sheet = _finish(path, preferred, _xlsx_rows(workbook[preferred]), names)
            if sheet.rows:
                return sheet
        best, best_score = None, -1.0
        for name in names:
            sheet = _finish(path, name, _xlsx_rows(workbook[name]), names)
            mapping = detect_mapping(sheet.headers, sheet.rows)
            score = sum(1 for key in ("title", "url", "views", "likes") if mapping.get(key) is not None) * 10
            score += min(len(sheet.rows), 9)
            if score > best_score:
                best, best_score = sheet, score
        return best or Sheet(str(path), "", [], [], names)
    finally:
        workbook.close()


# ---------------------------------------------------------------------------------------- detection
def _norm_header(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _header_score(header: str, key: str) -> float:
    name = _norm_header(header)
    if not name or name.startswith("column "):
        return 0.0
    score = 0.0
    for word in _HEADER_WORDS[key]:
        if name == word:
            score = max(score, 6.0)
        elif re.search(rf"\b{re.escape(word)}\b", name):
            score = max(score, 4.0 if " " in word else 3.0)
    for word in _NEGATIVE_WORDS.get(key, ()):
        if re.search(rf"\b{re.escape(word)}\b", name):
            score -= 3.0
    return score


def _status_kind(value: str) -> str:
    """'download' | 'upload' | '' for one status word."""
    text = value.strip().lower()
    if not text:
        return ""
    for words in UPLOAD_WORDS.values():
        if text in words:
            return "upload"
    for words in DOWNLOAD_WORDS.values():
        if text in words:
            return "download"
    return ""


def _value_profile(values: list[str]) -> dict[str, float]:
    filled = [value for value in values if value]
    if not filled:
        return {}
    count = len(filled)
    urls = sum(1 for value in filled if _URL_RE.match(value)) / count
    counts = [parse_count(value) for value in filled if _COUNT_RE.match(value)]
    numeric = len(counts) / count
    suffixed = sum(1 for value in filled if re.search(r"\d\s*[kmb]\b", value, re.IGNORECASE)) / count
    status = sum(1 for value in filled if _status_kind(value)) / count
    platform = sum(1 for value in filled if normalize_platform(value)) / count
    handles = sum(1 for value in filled if value.startswith("@") and _HANDLE_RE.match(value)) / count
    plain_handles = sum(1 for value in filled if _HANDLE_RE.match(value) and not value.isdigit()) / count
    avg_words = sum(len(value.split()) for value in filled) / count
    unique = len(set(filled)) / count
    return {
        "urls": urls, "numeric": numeric, "suffixed": suffixed, "status": status, "platform": platform,
        "handles": handles, "plain_handles": plain_handles, "avg_words": avg_words, "unique": unique,
        "median": float(median([c for c in counts if c is not None])) if any(c is not None for c in counts) else 0.0,
    }


def _value_score(profile: dict[str, float], key: str) -> float:
    if not profile:
        return 0.0
    if key == "url":
        return profile["urls"] * 6
    if key in ("views", "likes"):
        return (profile["numeric"] * 4 + profile["suffixed"] * 1.5) if profile["numeric"] >= 0.6 else 0.0
    if key in ("status", "upload_status"):
        return profile["status"] * 5
    if key == "platform":
        return profile["platform"] * 5 if profile["urls"] < 0.3 else 0.0
    if key == "creator":
        if profile["urls"] > 0.3 or profile["numeric"] > 0.5 or profile["status"] > 0.5:
            return 0.0
        return profile["handles"] * 5 + (2.0 if profile["plain_handles"] > 0.8 and profile["avg_words"] <= 1.2 else 0)
    if key == "title":
        if profile["urls"] > 0.3 or profile["numeric"] > 0.5 or profile["status"] > 0.5 or profile["handles"] > 0.5:
            return 0.0
        single_tokens = profile["plain_handles"] > 0.8 and profile["avg_words"] <= 1.2
        return 1.5 + min(profile["avg_words"], 8) * 0.5 + profile["unique"] - (1.5 if single_tokens else 0)
    return 0.0


def detect_mapping(headers: list[str], rows: list[list[str]]) -> dict[str, int | None]:
    """field -> column index (or None). Each column is used once, best scores first."""
    columns = range(len(headers))
    profiles = [_value_profile([row[i] if i < len(row) else "" for row in rows[:SAMPLE_ROWS]]) for i in columns]
    scores: list[tuple[float, str, int]] = []
    for key in FIELDS:
        for index in columns:
            header = _header_score(headers[index], key)
            value = _value_score(profiles[index], key)
            if key in ("views", "likes") and header <= 0 and value <= 0:
                continue
            total = header + value
            # a header that clearly names another field wins over values that merely look similar
            if header < 0 and value > 0:
                total = value + header
            if total >= 3.0:
                scores.append((total, key, index))
    scores.sort(key=lambda item: -item[0])
    mapping: dict[str, int | None] = {key: None for key in FIELDS}
    used: set[int] = set()
    for total, key, index in scores:
        if mapping[key] is None and index not in used:
            mapping[key] = index
            used.add(index)
    _fix_views_likes(mapping, headers, profiles, used)
    return mapping


def _fix_views_likes(mapping, headers, profiles, used) -> None:
    """Two count columns with no clear header: the one with bigger numbers is Views."""
    views, likes = mapping["views"], mapping["likes"]
    if views is not None and likes is not None:
        clear = _header_score(headers[views], "views") >= 3 or _header_score(headers[likes], "likes") >= 3
        if not clear and profiles[likes].get("median", 0) > profiles[views].get("median", 0):
            mapping["views"], mapping["likes"] = likes, views
        return
    numeric = [i for i, p in enumerate(profiles) if p and p["numeric"] >= 0.6 and i not in used]
    if views is None and likes is None and len(numeric) >= 2:
        first, second = sorted(numeric[:2], key=lambda i: -profiles[i]["median"])
        mapping["views"], mapping["likes"] = first, second
    elif views is None and likes is None and len(numeric) == 1:
        mapping["views"] = numeric[0]


# ---------------------------------------------------------------------------------------- values
def normalize_platform(value: str) -> str:
    text = value.strip().lower()
    for label, words in PLATFORM_WORDS.items():
        if text in words:
            return label
    return ""


def platform_from_url(url: str) -> str:
    host = urllib.parse.urlparse(url if "://" in url else "https://" + url).netloc.lower()
    if "instagram" in host or "instagr.am" in host:
        return "Instagram"
    if "tiktok" in host:
        return "TikTok"
    if "youtube" in host or "youtu.be" in host:
        return "YouTube"
    if "facebook" in host or "fb.watch" in host or host.endswith("fb.com"):
        return "Facebook"
    return ""


def normalize_url(url: str) -> str:
    url = url.strip().strip("<>\"'")
    if url and not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    return url


def url_key(url: str) -> str:
    """Comparable form of a video URL (no scheme, www, query or trailing slash) for duplicate checks."""
    parsed = urllib.parse.urlparse(normalize_url(url))
    host = parsed.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    query = urllib.parse.parse_qs(parsed.query)
    keep = f"?v={query['v'][0]}" if "v" in query else ""
    return f"{host}{parsed.path.rstrip('/')}{keep}".lower()


def handle_from_url(url: str) -> str:
    """Creator handle inside a video URL when the URL carries one (TikTok /@user/video, YouTube /@handle)."""
    parsed = urllib.parse.urlparse(normalize_url(url))
    parts = [part for part in parsed.path.split("/") if part]
    host = parsed.netloc.lower()
    if parts and parts[0].startswith("@") and ("tiktok" in host or "youtube" in host):
        return parts[0][1:].lower()
    return ""


def parse_status(download_text: str, upload_text: str = "") -> tuple[str, str]:
    """-> (download_status, upload_status). One "Status" column may hold either kind of word."""
    download, upload = "Pending", "Pending"
    for text in (download_text, upload_text):
        value = (text or "").strip().lower()
        if not value:
            continue
        matched = False
        for label, words in UPLOAD_WORDS.items():
            if value in words or any(re.search(rf"\b{re.escape(w)}\b", value) for w in words if " " not in w and len(w) > 4):
                upload = label
                if label in ("Uploaded", "Scheduled"):
                    download = "Downloaded"
                matched = True
                break
        if matched:
            continue
        for label, words in DOWNLOAD_WORDS.items():
            if value in words or any(re.search(rf"\b{re.escape(w)}\b", value) for w in words if len(w) > 4):
                download = label
                break
    return download, upload


def format_count(value: int | None) -> str:
    if value is None:
        return ""
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if value >= limit:
            text = f"{value / limit:.1f}".rstrip("0").rstrip(".")
            return f"{text}{suffix}"
    return str(value)


# ---------------------------------------------------------------------------------------- creators
@dataclass(frozen=True)
class CreatorOption:
    """A saved creator the dialog can match / offer in the dropdown."""
    key: str            # normalized username
    username: str       # "@name"
    platform: str
    creator_id: int | None = None


def creator_key_from_text(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    if "/" in text or "." in text and " " not in text and re.search(r"\.(com|be)\b", text):
        try:
            return normalize_username(detect_link(text).store_username)
        except LinkError:
            handle = handle_from_url(text)
            if handle:
                return handle
    return normalize_username(text)


@dataclass
class CreatorMatch:
    option: CreatorOption | None
    state: str              # "matched" | "unclear" | "missing"
    suggestions: tuple[CreatorOption, ...] = ()


def match_creator(value: str, url: str, platform: str, options: list[CreatorOption]) -> CreatorMatch:
    """Exact username (same platform first) = matched. Anything else must be chosen by the user."""
    key = creator_key_from_text(value) or handle_from_url(url)
    if not key:
        return CreatorMatch(None, "missing")
    exact = [option for option in options if option.key == key]
    if len(exact) > 1 and platform:
        same = [option for option in exact if option.platform == platform]
        exact = same or exact
    if len(exact) == 1:
        return CreatorMatch(exact[0], "matched")
    if len(exact) > 1:
        return CreatorMatch(None, "unclear", tuple(exact))
    keys = [option.key for option in options]
    close = difflib.get_close_matches(key, keys, n=3, cutoff=0.72)
    suggestions = tuple(option for k in close for option in options if option.key == k)
    return CreatorMatch(None, "unclear" if suggestions else "missing", suggestions)


# ---------------------------------------------------------------------------------------- rows
@dataclass
class ImportRow:
    index: int                  # 0-based row number in the sheet body
    title: str
    url: str
    views: int | None
    likes: int | None
    download_status: str
    upload_status: str
    platform: str
    creator_text: str
    match: CreatorMatch
    creator: CreatorOption | None = None     # current choice (auto or picked)
    problem: str = ""           # "Missing title" / "Missing URL" / "Already saved" / "Duplicate in file"
    include: bool = True

    @property
    def ready(self) -> bool:
        return self.include and not self.problem and self.creator is not None

    @property
    def needs_creator(self) -> bool:
        return self.include and not self.problem and self.creator is None


def _cell(row: list[str], index: int | None) -> str:
    return row[index].strip() if index is not None and index < len(row) and row[index] else ""


def build_rows(sheet: Sheet, mapping: dict[str, int | None], options: list[CreatorOption],
               existing_urls: set[str] | None = None, previous: dict[int, ImportRow] | None = None) -> list[ImportRow]:
    """Parse every body row with ``mapping``. ``previous`` keeps creator picks / include flags across re-mapping."""
    existing = existing_urls or set()
    seen: set[str] = set()
    rows = []
    for index, raw in enumerate(sheet.rows):
        title = _cell(raw, mapping.get("title"))
        url = normalize_url(_cell(raw, mapping.get("url")))
        platform = normalize_platform(_cell(raw, mapping.get("platform"))) or platform_from_url(url)
        download, upload = parse_status(_cell(raw, mapping.get("status")), _cell(raw, mapping.get("upload_status")))
        creator_text = _cell(raw, mapping.get("creator"))
        match = match_creator(creator_text, url, platform, options)
        row = ImportRow(index, title, url, parse_count(_cell(raw, mapping.get("views")) or None),
                        parse_count(_cell(raw, mapping.get("likes")) or None), download, upload,
                        platform or "Instagram", creator_text, match, match.option)
        if not title and not url:
            continue
        key = url_key(url) if url else ""
        if not title:
            row.problem = "Missing title"
        elif not url:
            row.problem = "Missing URL"
        elif key in existing:
            row.problem = "Already saved"
        elif key in seen:
            row.problem = "Duplicate in file"
        if key:
            seen.add(key)
        old = (previous or {}).get(index)
        if old is not None:
            row.include = old.include
            if old.creator is not None and old.creator != old.match.option:
                row.creator = old.creator  # the user's own pick survives a re-mapping
        rows.append(row)
    return rows


def summary(rows: list[ImportRow]) -> dict[str, int]:
    return {
        "total": len(rows),
        "ready": sum(row.ready for row in rows),
        "needs_creator": sum(row.needs_creator for row in rows),
        "skipped": sum(1 for row in rows if row.problem or not row.include),
        "duplicates": sum(1 for row in rows if row.problem in ("Already saved", "Duplicate in file")),
    }


def to_records(rows: list[ImportRow], creator_niches: dict[str, str] | None = None) -> list[VideoRecord]:
    niches = creator_niches or {}
    return [
        VideoRecord(
            creator_username=row.creator.username,
            platform=row.platform,
            title=row.title,
            url=row.url,
            views=row.views or 0,
            likes=row.likes or 0,
            download_status=row.download_status,
            upload_status=row.upload_status,
            niche=niches.get(row.creator.key, ""),
            notes="Imported from Excel",
        )
        for row in rows if row.ready
    ]
