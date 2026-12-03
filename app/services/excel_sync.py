"""Two-way sync between the Creator Manager Pro workbook and the tool's databases.

Tool side: creators from ``creator_store`` (creators.db); videos, assets and sync history from ``library_store``.
Excel side: the 4-sheet workbook described in ``app.services.excel_template``.

How a sync works
----------------
1. ``ExcelSync.preview()`` is a dry run. Rows are matched by stable ID (``CRE-001`` / ``VID-001`` / ``AST-001`` =
   the tool's database id). For every matched record and field we keep the hash of the last-synced value on each
   side (``excel_sync_snapshot`` table), so we know which side changed:
   Excel-only change -> update the tool, tool-only change -> update Excel, both changed differently -> CONFLICT.
   Records with no snapshot yet and different values are conflicts too (nothing is ever overwritten silently).
   New rows / records on one side are added to the other; rows deleted on one side are reported as
   "Missing in Excel" / "Missing in Tool" and are only deleted or restored on an explicit decision.
2. ``ExcelSync.apply(plan)`` re-checks that the workbook did not change since the preview, refuses a locked
   workbook, backs up the workbook + database, applies the decisions (cells are edited in place so styles,
   validations, conditional formats and hyperlinks stay), appends Sync History rows (workbook + library_store),
   saves atomically and stores the new snapshot. If saving the workbook fails the database is restored.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
from copy import copy
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime
from pathlib import Path

from app.services import excel_template as tpl
from app.services.excel_template import normalize_header

# ---------------------------------------------------------------------------------------------------- errors


class ExcelSyncError(Exception):
    """A problem the user can fix; ``str(error)`` is a ready-to-show message."""


class WorkbookLockedError(ExcelSyncError):
    pass


class TemplateError(ExcelSyncError):
    pass


class StalePreviewError(ExcelSyncError):
    pass


LOCKED_MESSAGE = ("The workbook is open in another program (Excel?). Close the workbook in Excel, "
                  "then run the sync again.")

# ---------------------------------------------------------------------------------------------------- actions
UPDATE = "Update"
ADD_TOOL = "Add to Tool"
ADD_EXCEL = "Add to Excel"
CONFLICT = "Conflict"
MISSING_EXCEL = "Missing in Excel"
MISSING_TOOL = "Missing in Tool"
DUPLICATE = "Duplicate"
LINK = "Link"
INVALID = "Invalid"

APPLY, SKIP = "Apply", "Skip"
ADD = "Add"
KEEP_EXCEL, KEEP_TOOL = "Keep Excel", "Keep Tool"
RESTORE_EXCEL, DELETE_TOOL = "Restore to Excel", "Delete from Tool"
RESTORE_TOOL, DELETE_EXCEL = "Restore to Tool", "Delete from Excel"
LINK_EXISTING, ADD_NEW = "Link to existing", "Add as new"

SHEET_ORDER = ("Creators", "My Assets", "Videos")   # apply order: refs (creators, assets) before videos
ID_PREFIX = {"Creators": "CRE", "My Assets": "AST", "Videos": "VID"}

# ---------------------------------------------------------------------------------------------------- values


def parse_count(value) -> int | None:
    """125K -> 125000, 1.2M -> 1200000, '9,411,839' -> 9411839, 42.0 -> 42. None when not a number."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(value))
    text = str(value).strip().replace(",", "").replace(" ", "").upper()
    if not text:
        return None
    match = re.fullmatch(r"\$?(\d+(?:\.\d+)?)([KMB]?)\+?", text)
    if not match:
        return None
    number = float(match.group(1)) * {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[match.group(2)]
    return int(round(number))


def compact_count(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}".rstrip("0").rstrip(".") + "K"
    return str(value)


def _money_text(value: float) -> str:
    return f"{round(float(value), 2):.2f}".rstrip("0").rstrip(".")


def _date_text(value) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return ""
    try:
        return datetime.fromisoformat(text.replace("Z", "")).date().isoformat()
    except ValueError:
        pass
    for pattern in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return text


def display_handle(value) -> str:
    name = str(value or "").strip().lstrip("@").strip()
    return f"@{name}" if name else ""


def handle_key(value) -> str:
    return str(value or "").strip().lstrip("@").strip().lower()


def url_key(value) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^https?://(www\.|m\.)?", "", text)
    return text.rstrip("/")


@dataclass(frozen=True)
class FieldSpec:
    key: str
    header: str
    kind: str = "text"          # text | handle | int | money | date | url | choice | ref
    choices: tuple[str, ...] = ()
    default: str = ""
    required: bool = False


def normalize(spec: FieldSpec, value) -> str:
    """Canonical text used for comparing and hashing a value from either side."""
    if value is None:
        text = ""
    elif spec.kind == "int":
        number = parse_count(value)
        text = str(number) if number is not None else str(value).strip()
    elif spec.kind == "money":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            text = _money_text(value)
        else:
            raw = str(value).strip().replace("$", "").replace(",", "")
            try:
                text = _money_text(float(raw)) if raw else ""
            except ValueError:
                text = str(value).strip()
    elif spec.kind == "date":
        text = _date_text(value)
    elif spec.kind == "handle":
        text = display_handle(value)
    else:
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        text = str(value).strip()
        if spec.kind == "choice" and text:
            text = next((choice for choice in spec.choices if choice.lower() == text.lower()), text)
    return text or spec.default


def field_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def excel_value(spec: FieldSpec, text: str):
    """Typed cell value for a normalized value."""
    if text == "":
        return None
    if spec.kind == "int" and re.fullmatch(r"-?\d+", text):
        return int(text)
    if spec.kind == "money":
        try:
            number = float(text)
            return int(number) if number.is_integer() else number
        except ValueError:
            return text
    if spec.kind == "date":
        try:
            return date.fromisoformat(text)
        except ValueError:
            return text
    return text


def format_id(sheet: str, number: int) -> str:
    return f"{ID_PREFIX[sheet]}-{number:03d}"


def parse_id(sheet: str, value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    text = str(value).strip().upper()
    prefixes = {"Creators": "CRE|CR|CRT", "My Assets": "AST|AS|A", "Videos": "VID|V"}[sheet]
    match = re.fullmatch(rf"(?:(?:{prefixes})[-_ ]?)?0*(\d+)", text)
    return int(match.group(1)) if match and int(match.group(1)) > 0 else None


# ---------------------------------------------------------------------------------------------------- sheet fields
CREATOR_FIELDS = (
    FieldSpec("handle", "Creator Handle", "handle", required=True),
    FieldSpec("country", "Creator Country", default="Unknown"),
    FieldSpec("platform", "Platform", "choice", tpl.PLATFORMS, required=True),
    FieldSpec("profile_url", "Profile URL", "url"),
    FieldSpec("niche", "Niche"),
    FieldSpec("followers", "Followers", "int"),
    FieldSpec("yt_status", "Creator YT Status", "choice", tpl.YT_STATUSES, default="Unknown"),
    FieldSpec("notes", "Notes"),
)
VIDEO_FIELDS = (
    FieldSpec("title", "Video Title", required=True),
    FieldSpec("creator", "Creator Handle", "handle"),
    FieldSpec("asset", "Asset ID (Target)", "ref"),
    FieldSpec("platform", "Platform", "choice", tpl.PLATFORMS, required=True),
    FieldSpec("url", "Source URL (Video Link)", "url"),
    FieldSpec("niche", "Niche"),
    FieldSpec("views", "Views", "int", default="0"),
    FieldSpec("likes", "Likes", "int", default="0"),
    FieldSpec("download_status", "Download Status", "choice", tpl.DOWNLOAD_STATUSES, default="Pending"),
    FieldSpec("upload_status", "Upload Status", "choice", tpl.UPLOAD_STATUSES, default="Pending"),
    FieldSpec("published_date", "Published Date", "date"),
    FieldSpec("notes", "Notes"),
)
ASSET_FIELDS = (
    FieldSpec("name", "Asset Name", required=True),
    FieldSpec("asset_type", "Asset Type", "choice", tpl.ASSET_TYPES, required=True),
    FieldSpec("url", "Link (URL)", "url"),
    FieldSpec("monetization", "Monetization Status", "choice", tpl.MONETIZATION, default="Not Monetized"),
    FieldSpec("followers", "Followers / Subscribers", "int", default="0"),
    FieldSpec("earnings", "Monthly Average Earnings", "money", default="0"),
    FieldSpec("linked_creators", "Linked Creators"),
    FieldSpec("notes", "Notes"),
)
SHEET_FIELDS = {"Creators": CREATOR_FIELDS, "Videos": VIDEO_FIELDS, "My Assets": ASSET_FIELDS}
FIELD_LABELS = {sheet: {f.key: f.header.replace(" (Target)", "").replace(" (Video Link)", "") for f in fields}
                for sheet, fields in SHEET_FIELDS.items()}
FIELD_LABELS["Videos"]["creator"] = "Creator"
FIELD_LABELS["Videos"]["asset"] = "Target Asset"

PLATFORM_TO_TYPE = {"YouTube": "YouTube Channel", "Instagram": "Instagram", "TikTok": "TikTok",
                    "Facebook": "Facebook Page"}


def type_to_platform(asset_type: str) -> str:
    lowered = asset_type.lower()
    for platform in ("YouTube", "Instagram", "TikTok", "Facebook"):
        if platform.lower() in lowered:
            return platform
    return asset_type


# ---------------------------------------------------------------------------------------------------- plan model
@dataclass
class FieldChange:
    key: str
    label: str
    excel: str
    tool: str
    direction: str  # "to_tool" | "to_excel" | "conflict" | "info"


@dataclass
class ChangeItem:
    sheet: str
    record_id: str
    action: str
    fields: list[FieldChange] = field(default_factory=list)
    row: int | None = None             # Excel row (1-based) when the record has one
    tool_id: int | None = None
    choices: tuple[str, ...] = ()
    decision: str = ""
    note: str = ""
    values: dict = field(default_factory=dict)   # normalized Excel values (new rows / restore)
    item_key: str = ""
    quiet: bool = False   # left alone by Auto Update: skipped without a Sync History row

    @property
    def needs_decision(self) -> bool:
        return not self.decision

    @property
    def field_names(self) -> str:
        return ", ".join(change.label for change in self.fields) or self.note

    @property
    def direction_text(self) -> str:
        directions = {change.direction for change in self.fields}
        if self.action == UPDATE:
            if directions == {"to_tool"}:
                return "Excel → Tool"
            if directions == {"to_excel"}:
                return "Tool → Excel"
            return "Both ways"
        return {ADD_TOOL: "Excel → Tool", ADD_EXCEL: "Tool → Excel"}.get(self.action, "")


@dataclass
class SyncPlan:
    workbook: str
    signature: str
    created_at: str
    sheets: tuple[str, ...]
    items: list[ChangeItem] = field(default_factory=list)
    blocked: dict[str, str] = field(default_factory=dict)
    rows: dict[str, int] = field(default_factory=dict)
    matched: dict[str, int] = field(default_factory=dict)
    health: tpl.TemplateHealth | None = None
    history_pending: int = 0

    @property
    def pending(self) -> list[ChangeItem]:
        return [item for item in self.items if item.decision and item.decision != SKIP]

    @property
    def undecided(self) -> list[ChangeItem]:
        return [item for item in self.items if item.needs_decision]

    @property
    def conflicts(self) -> list[ChangeItem]:
        return [item for item in self.items if item.action == CONFLICT]

    @property
    def is_empty(self) -> bool:
        return not self.items

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for item in self.items:
            result[item.action] = result.get(item.action, 0) + 1
        return result


@dataclass
class SyncResult:
    sync_id: str
    finished_at: str
    applied: list[ChangeItem] = field(default_factory=list)
    skipped: list[ChangeItem] = field(default_factory=list)
    failed: list[tuple[ChangeItem, str]] = field(default_factory=list)
    backup_workbook: str = ""
    backup_database: str = ""
    history_rows: int = 0
    rows_synced: int = 0
    sheets: tuple[str, ...] = ()

    @property
    def summary(self) -> str:
        parts = [f"{len(self.applied)} applied"]
        if self.skipped:
            parts.append(f"{len(self.skipped)} skipped")
        if self.failed:
            parts.append(f"{len(self.failed)} failed")
        return ", ".join(parts)


@dataclass
class SyncRules:
    match_ids_only: bool = True
    preserve_structure: bool = True
    add_new_rows: bool = True
    backup_before_sync: bool = True
    log_history: bool = True


# ---------------------------------------------------------------------------------------------------- snapshot
_SNAPSHOT_SCHEMA = """
CREATE TABLE IF NOT EXISTS excel_sync_snapshot (
    workbook   TEXT NOT NULL,
    sheet      TEXT NOT NULL,
    record_id  TEXT NOT NULL,
    fields     TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (workbook, sheet, record_id)
);
"""


def workbook_key(path: str | Path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


class SnapshotStore:
    """Per record + field: (excel_hash, tool_hash) of the last synced values. Lives in creators.db."""

    def __init__(self, db_path: str | Path):
        self.path = Path(db_path)
        with self._connect() as db:
            db.executescript(_SNAPSHOT_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def load(self, workbook: str, sheet: str) -> dict[str, dict[str, list[str]]]:
        with self._connect() as db:
            rows = db.execute("SELECT record_id, fields FROM excel_sync_snapshot WHERE workbook = ? AND sheet = ?",
                              (workbook, sheet)).fetchall()
        return {record_id: json.loads(fields or "{}") for record_id, fields in rows}

    def replace_sheet(self, workbook: str, sheet: str, records: dict[str, dict[str, list[str]]]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute("DELETE FROM excel_sync_snapshot WHERE workbook = ? AND sheet = ?", (workbook, sheet))
            db.executemany(
                "INSERT INTO excel_sync_snapshot (workbook, sheet, record_id, fields, updated_at) VALUES (?, ?, ?, ?, ?)",
                [(workbook, sheet, record_id, json.dumps(fields), now) for record_id, fields in records.items()])

    def count(self, workbook: str) -> int:
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM excel_sync_snapshot WHERE workbook = ?", (workbook,)).fetchone()[0]

    def clear(self, workbook: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM excel_sync_snapshot WHERE workbook = ?", (workbook,))


# ---------------------------------------------------------------------------------------------------- helpers
def file_signature(path: str | Path) -> str:
    digest = hashlib.sha1()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 16), b""):
                digest.update(chunk)
    except PermissionError as error:
        raise WorkbookLockedError(LOCKED_MESSAGE) from error
    except FileNotFoundError as error:
        raise ExcelSyncError(f"Workbook not found: {path}") from error
    return digest.hexdigest()


def ensure_writable(path: str | Path) -> None:
    """Raise WorkbookLockedError when another program (Excel) holds the file."""
    try:
        with open(path, "r+b"):
            pass
    except PermissionError as error:
        raise WorkbookLockedError(LOCKED_MESSAGE) from error
    except FileNotFoundError as error:
        raise ExcelSyncError(f"Workbook not found: {path}") from error


def load_workbook_safe(path: str | Path):
    from openpyxl import load_workbook

    path = Path(path)
    if not path.is_file():
        raise ExcelSyncError(f"Workbook not found: {path}")
    try:
        return load_workbook(path)
    except Exception as error:
        if tpl.caused_by_permission(error):
            raise WorkbookLockedError(LOCKED_MESSAGE) from error
        raise TemplateError(f"'{path.name}' is not a valid .xlsx workbook ({type(error).__name__}).") from error


def backups_dir(base: Path) -> Path:
    path = base / "excel_backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]


def backup_workbook(path: str | Path, base: Path) -> Path:
    path = Path(path)
    target = backups_dir(base) / f"{path.stem}_backup_{_stamp()}{path.suffix}"
    try:
        shutil.copy2(path, target)
    except PermissionError as error:
        raise WorkbookLockedError(LOCKED_MESSAGE) from error
    return target


def backup_database(db_path: str | Path, base: Path) -> Path:
    target = backups_dir(base) / f"{Path(db_path).stem}_backup_{_stamp()}.db"
    source = sqlite3.connect(db_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def restore_database(backup: str | Path, db_path: str | Path) -> None:
    source = sqlite3.connect(backup)
    destination = sqlite3.connect(db_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()


# ---------------------------------------------------------------------------------------------------- tool side
@dataclass
class ToolRecord:
    number: int
    values: dict[str, str]
    obj: object = None


class ToolData:
    """Snapshot of the tool's databases with lookups, re-read after every write batch."""

    def __init__(self, creators, library):
        self.creators_store = creators
        self.library = library
        self.reload()

    def reload(self) -> None:
        self.creators = {c.id: c for c in self.creators_store.list_creators()}
        self.extras = self.library.creator_extras()
        self.assets = {a.id: a for a in self.library.list_assets()}
        self.videos = {v.id: v for v in self.library.list_videos()}
        self.by_handle: dict[str, list] = {}
        for creator in self.creators.values():
            self.by_handle.setdefault(handle_key(creator.username), []).append(creator)
        self.asset_by_name = {a.name.strip().lower(): a for a in self.assets.values() if a.name.strip()}

    def creator_for(self, handle: str, platform: str = ""):
        matches = self.by_handle.get(handle_key(handle), [])
        same = [c for c in matches if c.platform.lower() == platform.lower()]
        return (same or matches or [None])[0]

    def records(self, sheet: str) -> dict[int, ToolRecord]:
        if sheet == "Creators":
            return {cid: ToolRecord(cid, self.creator_values(c), c) for cid, c in self.creators.items()}
        if sheet == "My Assets":
            return {aid: ToolRecord(aid, self.asset_values(a), a) for aid, a in self.assets.items()}
        return {vid: ToolRecord(vid, self.video_values(v), v) for vid, v in self.videos.items()}

    def creator_values(self, c) -> dict[str, str]:
        extra = self.extras.get(c.id, {})
        raw = {"handle": c.username, "country": c.country, "platform": c.platform, "profile_url": c.profile_url,
               "niche": c.niche, "followers": c.followers, "yt_status": extra.get("yt_status", ""),
               "notes": extra.get("notes", "")}
        return {spec.key: normalize(spec, raw[spec.key]) for spec in CREATOR_FIELDS}

    def video_values(self, v) -> dict[str, str]:
        raw = {"title": v.title, "creator": v.creator_username,
               "asset": format_id("My Assets", v.asset_id) if v.asset_id else "", "platform": v.platform,
               "url": v.url, "niche": v.niche, "views": v.views, "likes": v.likes,
               "download_status": v.download_status, "upload_status": v.upload_status,
               "published_date": v.published_date, "notes": v.notes}
        return {spec.key: normalize(spec, raw[spec.key]) for spec in VIDEO_FIELDS}

    def asset_values(self, a) -> dict[str, str]:
        monetization = "Monetization Suspended" if a.monetization_status == "Suspended" else a.monetization_status
        raw = {"name": a.name, "asset_type": a.asset_type or PLATFORM_TO_TYPE.get(a.platform, a.platform),
               "url": a.url, "monetization": monetization, "followers": a.followers, "earnings": a.monthly_earnings,
               "linked_creators": a.linked_creators, "notes": a.notes}
        return {spec.key: normalize(spec, raw[spec.key]) for spec in ASSET_FIELDS}

    # ---------------------------------------------------------------- keys for duplicate detection
    @staticmethod
    def dedupe_key(sheet: str, values: dict[str, str]) -> str:
        if sheet == "Creators":
            handle = handle_key(values.get("handle"))
            return f"{values.get('platform', '').lower()}:{handle}" if handle else ""
        if sheet == "Videos":
            return url_key(values.get("url")) if values.get("url") else ""
        if values.get("url"):
            return url_key(values["url"])
        name = values.get("name", "").strip().lower()
        return f"{values.get('asset_type', '').lower()}:{name}" if name else ""

    # ---------------------------------------------------------------- writes
    def resolve_asset(self, ref: str) -> int | None:
        if not ref:
            return None
        if ref.startswith("name:"):
            asset = self.asset_by_name.get(ref[5:])
            return asset.id if asset else None
        number = parse_id("My Assets", ref)
        return number if number in self.assets else None

    def _tool_changes(self, sheet: str, values: dict[str, str]) -> dict:
        changes: dict = {}
        if sheet == "Creators":
            mapping = {"handle": "username", "country": "country", "platform": "platform",
                       "profile_url": "profile_url", "niche": "niche"}
            for key, text in values.items():
                if key in mapping:
                    changes[mapping[key]] = text if key != "country" else (text or "Unknown")
                elif key == "followers":
                    number = parse_count(text)
                    changes["followers"] = compact_count(number) if number is not None else text
            return changes
        if sheet == "Videos":
            for key, text in values.items():
                if key == "creator":
                    changes["creator_username"] = display_handle(text)
                elif key == "asset":
                    changes["asset_id"] = self.resolve_asset(text)
                elif key in ("views", "likes"):
                    changes[key] = parse_count(text) or 0
                else:
                    changes[key] = text
            return changes
        for key, text in values.items():
            if key == "asset_type":
                changes["asset_type"] = text
                changes["platform"] = type_to_platform(text)
            elif key == "monetization":
                changes["monetization_status"] = "Suspended" if text == "Monetization Suspended" else text
            elif key == "followers":
                changes["followers"] = parse_count(text) or 0
            elif key == "earnings":
                try:
                    changes["monthly_earnings"] = float(text or 0)
                except ValueError:
                    changes["monthly_earnings"] = 0.0
            else:
                changes[key] = text
        return changes

    def update(self, sheet: str, number: int, values: dict[str, str]) -> None:
        if not values:
            return
        if sheet == "Creators":
            extras = {k: values.pop(k) for k in ("yt_status", "notes") if k in values}
            if values:
                creator = self.creators_store.get(number)
                if creator is None:
                    raise ExcelSyncError(f"{format_id(sheet, number)} no longer exists in the tool.")
                self.creators_store.update(replace(creator, **self._tool_changes(sheet, values)))
            if extras:
                self.library.set_creator_extras(number, **extras)
        elif sheet == "Videos":
            self.library.update_video(number, **self._tool_changes(sheet, values))
        else:
            self.library.update_asset(number, **self._tool_changes(sheet, values))

    def add(self, sheet: str, values: dict[str, str]) -> int:
        if sheet == "Creators":
            from app.data.sample_data import Creator

            changes = self._tool_changes(sheet, {k: v for k, v in values.items() if k not in ("yt_status", "notes")})
            creator = Creator(username=changes.get("username", ""), niche=changes.get("niche", ""),
                              followers=changes.get("followers", ""), views="0", videos=0, pending=0, avatar=0,
                              platform=changes.get("platform", ""), country=changes.get("country") or "Unknown",
                              profile_url=changes.get("profile_url", ""), source="manual")
            saved = self.creators_store.add(creator)
            if values.get("yt_status", "Unknown") != "Unknown" or values.get("notes"):
                self.library.set_creator_extras(saved.id, yt_status=values.get("yt_status", "Unknown"),
                                                notes=values.get("notes", ""))
            return saved.id
        from app.storage.library_store import AssetRecord, VideoRecord

        changes = self._tool_changes(sheet, values)
        if sheet == "Videos":
            return self.library.add_video(VideoRecord(**changes)).id
        return self.library.add_asset(AssetRecord(**changes)).id

    def delete(self, sheet: str, number: int) -> None:
        if sheet == "Creators":
            self.creators_store.delete(number, remove_photo=False)
            self.library.delete_creator_extras(number)
        elif sheet == "Videos":
            self.library.delete_video(number)
        else:
            self.library.delete_asset(number)


# ---------------------------------------------------------------------------------------------------- excel side
@dataclass
class ExcelRow:
    row: int
    raw_id: object
    number: int | None
    values: dict[str, str]
    present: set[str]


class SheetView:
    """Reads and edits one worksheet by header name (in place: styles, validations and links stay)."""

    def __init__(self, ws, sheet: str):
        self.ws = ws
        self.sheet = sheet
        self.spec = tpl.SHEETS_BY_NAME[sheet]
        self.refresh_headers()

    def refresh_headers(self) -> None:
        self.headers = tpl.header_map(self.ws)

    def col(self, header: str) -> int | None:
        return self.headers.get(normalize_header(header))

    def missing_headers(self) -> list[str]:
        return [h for h in self.spec.headers if self.col(h) is None]

    def add_missing_columns(self) -> list[str]:
        added = []
        for header in self.missing_headers():
            index = max(self.headers.values(), default=0) + 1
            tpl.style_header_cell(self.ws.cell(row=1, column=index), self.spec.column(header))
            from openpyxl.utils import get_column_letter

            self.ws.column_dimensions[get_column_letter(index)].width = self.spec.column(header).width
            added.append(header)
            self.refresh_headers()
        return added

    def cell_value(self, row: int, header: str):
        index = self.col(header)
        return self.ws.cell(row=row, column=index).value if index else None

    def data_rows(self) -> list[int]:
        rows = []
        columns = sorted(self.headers.values())
        for row in range(2, self.ws.max_row + 1):
            values = [self.ws.cell(row=row, column=c).value for c in columns]
            if not tpl.row_is_empty(values):
                rows.append(row)
        return rows

    def last_data_row(self) -> int:
        rows = self.data_rows()
        return rows[-1] if rows else 1

    def _style_like_template(self, cell, header: str) -> None:
        if cell.has_style and cell.border.left.style:
            return
        index = self.col(header)
        source = self.ws.cell(row=2, column=index)
        if cell.row != 2 and source.has_style and source.border.left.style:
            cell._style = copy(source._style)
        else:
            tpl.style_data_cell(cell, self.spec.column(header))

    def set(self, row: int, header: str, value) -> bool:
        index = self.col(header)
        if index is None:
            return False
        cell = self.ws.cell(row=row, column=index)
        self._style_like_template(cell, header)
        column = self.spec.column(header)
        if cell.value == value and (column.kind != "url" or (cell.hyperlink.target if cell.hyperlink else None) == (value or None)):
            return False
        cell.value = value
        if column.kind == "url":
            cell.hyperlink = str(value) if value else None
        return True

    def delete_row(self, row: int) -> None:
        """Remove a data row by shifting the rows below up (values + links only, styles stay per row)."""
        last = self.last_data_row()
        columns = sorted(self.headers.values())
        for current in range(row, last):
            for c in columns:
                below = self.ws.cell(row=current + 1, column=c)
                cell = self.ws.cell(row=current, column=c)
                cell.value = below.value
                cell.hyperlink = copy(below.hyperlink) if below.hyperlink else None
        for c in columns:
            cell = self.ws.cell(row=last, column=c)
            cell.value = None
            cell.hyperlink = None

    def update_filter(self) -> None:
        from openpyxl.utils import get_column_letter

        last_col = get_column_letter(max(self.headers.values(), default=len(self.spec.columns)))
        self.ws.auto_filter.ref = f"A1:{last_col}{max(1, self.last_data_row())}"


# ---------------------------------------------------------------------------------------------------- engine
class ExcelSync:
    def __init__(self, workbook: str | Path, creators=None, library=None, base_dir: str | Path | None = None,
                 rules: SyncRules | None = None):
        from app.storage.creator_store import creator_store, data_dir
        from app.storage.library_store import library_store

        self.path = Path(workbook)
        self.creators = creators or creator_store()
        self.library = library or library_store()
        self.base_dir = Path(base_dir) if base_dir else data_dir()
        self.rules = rules or SyncRules()
        self.snapshots = SnapshotStore(self.library.path)
        self.write_history_sheet = True   # Sync History sheet "Auto Update": append history rows to the workbook
        self.key = workbook_key(self.path)

    # ------------------------------------------------------------------ preview
    def preview(self, sheets: tuple[str, ...] | list[str] | None = None) -> SyncPlan:
        wb = load_workbook_safe(self.path)
        try:
            signature = file_signature(self.path)
            health = tpl.inspect_workbook(wb, str(self.path))
            selected = tuple(s for s in SHEET_ORDER if not sheets or s in sheets)
            plan = SyncPlan(str(self.path), signature, datetime.now().isoformat(timespec="seconds"), selected,
                            health=health)
            tool = ToolData(self.creators, self.library)
            for sheet in selected:
                view = self._view(wb, sheet, health, plan)
                if view is None:
                    continue
                plan.items.extend(self._diff_sheet(sheet, view, tool, plan))
            plan.rows["Sync History"] = health.rows.get("Sync History", 0)
            for index, item in enumerate(plan.items):
                item.item_key = f"{item.sheet}|{item.record_id}|{item.action}|{item.row}|{item.tool_id}"
            return plan
        finally:
            wb.close()

    def _view(self, wb, sheet: str, health: tpl.TemplateHealth, plan: SyncPlan) -> SheetView | None:
        names = {normalize_header(name): name for name in wb.sheetnames}
        actual = names.get(normalize_header(sheet))
        if actual is None:
            plan.blocked[sheet] = f"Sheet '{sheet}' not found in the workbook (renamed or deleted?)."
            return None
        view = SheetView(wb[actual], sheet)
        missing = view.missing_headers()
        spec = tpl.SHEETS_BY_NAME[sheet]
        if spec.id_header in missing:
            plan.blocked[sheet] = f"Column '{spec.id_header}' is missing — the sheet can't be matched by ID."
            return None
        if missing and self.rules.preserve_structure:
            plan.blocked[sheet] = (f"Missing column(s): {', '.join(missing)}. Restore them or turn off "
                                   "'Preserve sheet structure' to let the sync add them.")
            return None
        return view

    def _excel_rows(self, sheet: str, view: SheetView, tool: ToolData) -> list[ExcelRow]:
        spec = tpl.SHEETS_BY_NAME[sheet]
        rows = []
        for row in view.data_rows():
            raw_id = view.cell_value(row, spec.id_header)
            values: dict[str, str] = {}
            present: set[str] = set()
            for f in SHEET_FIELDS[sheet]:
                if view.col(f.header) is None and f.kind != "ref" and not (sheet == "Videos" and f.key == "creator"):
                    continue
                present.add(f.key)
                values[f.key] = self._excel_field(sheet, f, view, row, tool)
            rows.append(ExcelRow(row, raw_id, parse_id(sheet, raw_id), values, present))
        return rows

    @staticmethod
    def _excel_field(sheet: str, f: FieldSpec, view: SheetView, row: int, tool: ToolData) -> str:
        if sheet == "Videos" and f.key == "creator":
            number = parse_id("Creators", view.cell_value(row, "Creator ID"))
            if number and number in tool.creators:
                return display_handle(tool.creators[number].username)
            return normalize(f, view.cell_value(row, "Creator Handle"))
        if sheet == "Videos" and f.key == "asset":
            raw = view.cell_value(row, "Asset ID (Target)")
            number = parse_id("My Assets", raw)
            if number:
                return format_id("My Assets", number)
            name = str(view.cell_value(row, "Asset Name (Target)") or "").strip()
            if name:
                asset = tool.asset_by_name.get(name.lower())
                return format_id("My Assets", asset.id) if asset else f"name:{name.lower()}"
            return ""
        return normalize(f, view.cell_value(row, f.header))

    def _diff_sheet(self, sheet: str, view: SheetView, tool: ToolData, plan: SyncPlan) -> list[ChangeItem]:
        fields = {f.key: f for f in SHEET_FIELDS[sheet]}
        labels = FIELD_LABELS[sheet]
        records = tool.records(sheet)
        snapshot = self.snapshots.load(self.key, sheet)
        excel_rows = self._excel_rows(sheet, view, tool)
        plan.rows[sheet] = len(excel_rows)
        items: list[ChangeItem] = []
        matched: dict[int, ExcelRow] = {}
        unmatched_rows: list[ExcelRow] = []
        seen_ids: dict[int, int] = {}

        for erow in excel_rows:
            number = erow.number
            if number is not None and number in seen_ids:
                items.append(ChangeItem(sheet, format_id(sheet, number), DUPLICATE, row=erow.row,
                                        choices=(SKIP, ADD_NEW), values=erow.values,
                                        note=f"Same ID as Excel row {seen_ids[number]}"))
                continue
            if number is not None:
                seen_ids[number] = erow.row
            if number is not None and number in records:
                matched[number] = erow
            elif number is not None and format_id(sheet, number) in snapshot:
                items.append(ChangeItem(sheet, format_id(sheet, number), MISSING_TOOL, row=erow.row,
                                        choices=(SKIP, RESTORE_TOOL, DELETE_EXCEL), decision=SKIP,
                                        values=erow.values, note="Deleted in the tool"))
            else:
                unmatched_rows.append(erow)

        # rows without a known ID: duplicate check (platform + handle / URL / name) or new
        tool_keys: dict[str, int] = {}
        in_excel: dict[str, int] = {}
        for number, record in records.items():
            key = tool.dedupe_key(sheet, record.values)
            if key and number not in matched:
                tool_keys.setdefault(key, number)
            elif key:
                in_excel.setdefault(key, number)
        new_keys: set[str] = set()
        for erow in unmatched_rows:
            key = tool.dedupe_key(sheet, erow.values)
            label = format_id(sheet, erow.number) if erow.number else f"Row {erow.row}"
            missing = [labels[f.key] for f in SHEET_FIELDS[sheet] if f.required and not erow.values.get(f.key)]
            if key and key in in_excel:
                existing = in_excel[key]
                items.append(ChangeItem(sheet, label, DUPLICATE, row=erow.row, tool_id=None, choices=(SKIP,),
                                        decision="", values=erow.values,
                                        note=f"Same as {format_id(sheet, existing)} (already in Excel row "
                                             f"{matched[existing].row}) — remove one of the rows"))
                continue
            if key and key in tool_keys:
                existing = tool_keys.pop(key)
                if self.rules.match_ids_only:
                    items.append(ChangeItem(sheet, label, DUPLICATE, row=erow.row, tool_id=existing,
                                            choices=(SKIP, LINK_EXISTING), values=erow.values,
                                            note=f"Same as {format_id(sheet, existing)} in the tool"))
                    records.pop(existing, None)
                else:
                    items.append(ChangeItem(sheet, format_id(sheet, existing), LINK, row=erow.row, tool_id=existing,
                                            choices=(APPLY, SKIP), decision=APPLY, values=erow.values,
                                            note=f"Excel row {erow.row} = {format_id(sheet, existing)} (same "
                                                 f"{'handle' if sheet == 'Creators' else 'link/name'})"))
                    records.pop(existing, None)
                continue
            if missing:
                items.append(ChangeItem(sheet, label, INVALID, row=erow.row, choices=(SKIP,), decision=SKIP,
                                        values=erow.values, note="Missing " + ", ".join(missing)))
                continue
            if key and key in new_keys:
                items.append(ChangeItem(sheet, label, DUPLICATE, row=erow.row, choices=(SKIP, ADD_NEW),
                                        values=erow.values, note="Same record twice in Excel"))
                continue
            if key:
                new_keys.add(key)
            items.append(ChangeItem(sheet, label, ADD_TOOL, row=erow.row, choices=(ADD, SKIP),
                                    decision=ADD if self.rules.add_new_rows else "",
                                    values=erow.values,
                                    fields=[FieldChange(k, labels[k], v, "", "to_tool")
                                            for k, v in erow.values.items() if v and v != fields[k].default]))

        # tool records not in Excel
        for number, record in records.items():
            if number in matched:
                continue
            rid = format_id(sheet, number)
            if rid in snapshot:
                items.append(ChangeItem(sheet, rid, MISSING_EXCEL, tool_id=number,
                                        choices=(SKIP, RESTORE_EXCEL, DELETE_TOOL), decision=SKIP,
                                        note="Row deleted in Excel"))
            else:
                items.append(ChangeItem(sheet, rid, ADD_EXCEL, tool_id=number, choices=(ADD, SKIP),
                                        decision=ADD if self.rules.add_new_rows else "",
                                        fields=[FieldChange(k, labels[k], "", v, "to_excel")
                                                for k, v in record.values.items() if v and v != fields[k].default]))

        # matched pairs: three-way compare per field
        plan.matched[sheet] = len(matched)
        for number, erow in matched.items():
            record = records[number]
            base = snapshot.get(format_id(sheet, number), {})
            updates: list[FieldChange] = []
            conflicts: list[FieldChange] = []
            for key in erow.present:
                excel_text = erow.values.get(key, "")
                tool_text = record.values.get(key, "")
                if excel_text == tool_text:
                    continue
                if view.col(fields[key].header) is None and key not in ("asset", "creator"):
                    updates.append(FieldChange(key, labels[key], excel_text, tool_text, "to_excel"))
                    continue
                if excel_text.startswith("name:"):
                    continue  # target asset named but not created yet: resolved on a later sync
                pair = base.get(key)
                if not pair:
                    conflicts.append(FieldChange(key, labels[key], excel_text, tool_text, "conflict"))
                    continue
                excel_changed = field_hash(excel_text) != pair[0]
                tool_changed = field_hash(tool_text) != pair[1]
                if excel_changed and tool_changed:
                    conflicts.append(FieldChange(key, labels[key], excel_text, tool_text, "conflict"))
                elif excel_changed:
                    updates.append(FieldChange(key, labels[key], excel_text, tool_text, "to_tool"))
                elif tool_changed:
                    updates.append(FieldChange(key, labels[key], excel_text, tool_text, "to_excel"))
            rid = format_id(sheet, number)
            if updates:
                items.append(ChangeItem(sheet, rid, UPDATE, updates, row=erow.row, tool_id=number,
                                        choices=(APPLY, SKIP), decision=APPLY))
            if conflicts:
                items.append(ChangeItem(sheet, rid, CONFLICT, conflicts, row=erow.row, tool_id=number,
                                        choices=(KEEP_EXCEL, KEEP_TOOL, SKIP),
                                        note="Changed in Excel and in the tool"))
        return items

    # ------------------------------------------------------------------ apply
    def apply(self, plan: SyncPlan) -> SyncResult:
        if Path(plan.workbook) != self.path:
            raise ExcelSyncError("This preview belongs to another workbook.")
        if file_signature(self.path) != plan.signature:
            raise StalePreviewError("The workbook changed after the preview. Review the new preview, then apply.")
        ensure_writable(self.path)
        result = SyncResult(self._next_sync_id(), "", sheets=plan.sheets)
        if self.rules.backup_before_sync:
            result.backup_workbook = str(backup_workbook(self.path, self.base_dir))
            result.backup_database = str(backup_database(self.library.path, self.base_dir))
        db_backup = result.backup_database or str(backup_database(self.library.path, self.base_dir / "excel_backups" / "tmp"))
        wb = load_workbook_safe(self.path)
        try:
            tool = ToolData(self.creators, self.library)
            applied_fields: dict[str, dict[str, set[str]]] = {}
            keep_snapshot: dict[str, set[str]] = {}
            drop_snapshot: dict[str, set[str]] = {}
            for sheet in plan.sheets:
                if sheet in plan.blocked:
                    continue
                view = self._view(wb, sheet, tpl.inspect_workbook(wb), SyncPlan("", "", "", ()))
                if view is None:
                    if not self.rules.preserve_structure:
                        continue
                    raise TemplateError(f"Sheet '{sheet}' changed during the sync.")
                if not self.rules.preserve_structure:
                    view.add_missing_columns()
                items = [i for i in plan.items if i.sheet == sheet]
                self._apply_sheet(sheet, view, tool, items, result, applied_fields.setdefault(sheet, {}),
                                  keep_snapshot.setdefault(sheet, set()), drop_snapshot.setdefault(sheet, set()))
                tool.reload()
                self._refresh_derived(sheet, view, tool)
                view.update_filter()
            result.finished_at = datetime.now().isoformat(timespec="seconds")
            if self.rules.log_history and self.write_history_sheet:
                result.history_rows = self._write_history(wb, result)
            self._save(wb)
        except Exception:
            wb.close()
            restore_database(db_backup, self.library.path)
            raise
        wb.close()
        if not result.backup_database:
            Path(db_backup).unlink(missing_ok=True)
        self._store_snapshot(plan, applied_fields, keep_snapshot, drop_snapshot)
        result.rows_synced = self.snapshots.count(self.key)
        if self.rules.log_history:
            self._log_library(result)
        return result

    def _apply_sheet(self, sheet, view: SheetView, tool: ToolData, items, result: SyncResult,
                     applied: dict[str, set[str]], keep: set[str], drop: set[str]) -> None:
        spec = tpl.SHEETS_BY_NAME[sheet]
        fields = {f.key: f for f in SHEET_FIELDS[sheet]}
        deletes: list[int] = []
        next_row = view.last_data_row() + 1

        def write_values(row: int, values: dict[str, str]) -> None:
            for key, text in values.items():
                f = fields[key]
                if sheet == "Videos" and key == "creator":
                    view.set(row, "Creator Handle", text or None)
                    creator = tool.creator_for(text, values.get("platform", ""))
                    view.set(row, "Creator ID", format_id("Creators", creator.id) if creator else None)
                    continue
                if sheet == "Videos" and key == "asset":
                    number = tool.resolve_asset(text)
                    view.set(row, "Asset ID (Target)", format_id("My Assets", number) if number else None)
                    view.set(row, "Asset Name (Target)", tool.assets[number].name if number in tool.assets else None)
                    continue
                view.set(row, f.header, excel_value(f, text))

        for item in items:
            decision = item.decision
            rid = item.record_id
            try:
                if not decision or decision == SKIP:
                    result.skipped.append(item)
                    if item.action in (MISSING_EXCEL, MISSING_TOOL):
                        keep.add(rid)
                    continue
                if item.action == UPDATE:
                    to_tool = {c.key: c.excel for c in item.fields if c.direction == "to_tool"}
                    to_excel = {c.key: c.tool for c in item.fields if c.direction == "to_excel"}
                    tool.update(sheet, item.tool_id, dict(to_tool))
                    tool.reload()
                    write_values(item.row, to_excel)
                    applied.setdefault(rid, set()).update(c.key for c in item.fields)
                elif item.action == CONFLICT:
                    if decision == KEEP_EXCEL:
                        tool.update(sheet, item.tool_id, {c.key: c.excel for c in item.fields})
                        tool.reload()
                    else:
                        write_values(item.row, {c.key: c.tool for c in item.fields})
                    applied.setdefault(rid, set()).update(c.key for c in item.fields)
                elif item.action in (ADD_TOOL, MISSING_TOOL) or (item.action == DUPLICATE and decision == ADD_NEW):
                    if item.action == MISSING_TOOL and decision == DELETE_EXCEL:
                        deletes.append(item.row)
                        drop.add(rid)
                        result.applied.append(item)
                        continue
                    number = tool.add(sheet, dict(item.values))
                    tool.reload()
                    view.set(item.row, spec.id_header, format_id(sheet, number))
                    if item.action == MISSING_TOOL:
                        drop.add(rid)
                    item.record_id = format_id(sheet, number)
                    applied[item.record_id] = set(fields)
                elif item.action == ADD_EXCEL or (item.action == MISSING_EXCEL and decision == RESTORE_EXCEL):
                    record = tool.records(sheet)[item.tool_id]
                    view.set(next_row, spec.id_header, format_id(sheet, item.tool_id))
                    write_values(next_row, {k: v for k, v in record.values.items() if view.col(fields[k].header)
                                            or k in ("creator", "asset")})
                    item.row = next_row
                    next_row += 1
                    applied[rid] = set(fields)
                elif item.action == MISSING_EXCEL and decision == DELETE_TOOL:
                    tool.delete(sheet, item.tool_id)
                    tool.reload()
                    drop.add(rid)
                elif item.action in (DUPLICATE, LINK) and decision in (LINK_EXISTING, APPLY):
                    view.set(item.row, spec.id_header, format_id(sheet, item.tool_id))
                    item.record_id = format_id(sheet, item.tool_id)
                result.applied.append(item)
            except Exception as error:  # one bad record must not stop the others
                message = str(error) or type(error).__name__
                result.failed.append((item, message))
        for row in sorted(deletes, reverse=True):
            view.delete_row(row)

    def _refresh_derived(self, sheet: str, view: SheetView, tool: ToolData) -> None:
        """Keep read-only helper columns (IDs, #, creator/asset names) in line with the tool."""
        spec = tpl.SHEETS_BY_NAME[sheet]
        url_columns = [c.header for c in spec.columns if c.kind == "url" and view.col(c.header)]
        for position, row in enumerate(view.data_rows(), start=1):
            if sheet == "My Assets" and view.col("#"):
                view.set(row, "#", position)
            for header in url_columns:  # typed links become clickable
                link_cell = view.ws.cell(row=row, column=view.col(header))
                text = str(link_cell.value or "").strip()
                if text.lower().startswith(("http://", "https://", "www.")) and not link_cell.hyperlink:
                    link_cell.hyperlink = text if not text.lower().startswith("www.") else "https://" + text
            number = parse_id(sheet, view.cell_value(row, spec.id_header))
            if number:
                view.set(row, spec.id_header, format_id(sheet, number))
            if sheet != "Videos" or number not in tool.videos:
                continue
            video = tool.videos[number]
            handle_cell = normalize(FieldSpec("h", "", "handle"), view.cell_value(row, "Creator Handle"))
            creator = tool.creator_for(video.creator_username, video.platform)
            if handle_key(handle_cell) == handle_key(video.creator_username):
                view.set(row, "Creator ID", format_id("Creators", creator.id) if creator else None)
                if view.col("Creator Country"):
                    view.set(row, "Creator Country", creator.country if creator else None)
            asset_cell = parse_id("My Assets", view.cell_value(row, "Asset ID (Target)"))
            if video.asset_id and asset_cell in (None, video.asset_id) and video.asset_id in tool.assets:
                view.set(row, "Asset ID (Target)", format_id("My Assets", video.asset_id))
                view.set(row, "Asset Name (Target)", tool.assets[video.asset_id].name)

    def _store_snapshot(self, plan: SyncPlan, applied_fields, keep, drop) -> None:
        """Hash both sides per field. A field gets a new base only when both sides are equal or this run synced
        it; otherwise the old base stays (or none), so unresolved differences show up again next time."""
        wb = load_workbook_safe(self.path)
        try:
            tool = ToolData(self.creators, self.library)
            for sheet in plan.sheets:
                if sheet in plan.blocked:
                    continue
                names = {normalize_header(name): name for name in wb.sheetnames}
                view = SheetView(wb[names[normalize_header(sheet)]], sheet)
                old = self.snapshots.load(self.key, sheet)
                records = tool.records(sheet)
                new: dict[str, dict[str, list[str]]] = {}
                seen: set[int] = set()
                for erow in self._excel_rows(sheet, view, tool):
                    if erow.number is None or erow.number not in records or erow.number in seen:
                        continue
                    seen.add(erow.number)
                    rid = format_id(sheet, erow.number)
                    synced = applied_fields.get(sheet, {}).get(rid, set())
                    fields = {}
                    for key in erow.present:
                        excel_text = erow.values.get(key, "")
                        tool_text = records[erow.number].values.get(key, "")
                        if excel_text == tool_text or key in synced:
                            fields[key] = [field_hash(excel_text), field_hash(tool_text)]
                        elif key in old.get(rid, {}):
                            fields[key] = old[rid][key]
                    new[rid] = fields
                for rid in keep.get(sheet, set()):
                    if rid in old and rid not in new:
                        new[rid] = old[rid]
                for rid in drop.get(sheet, set()):
                    if rid not in {format_id(sheet, n) for n in seen}:
                        new.pop(rid, None)
                self.snapshots.replace_sheet(self.key, sheet, new)
        finally:
            wb.close()

    # ------------------------------------------------------------------ history + save
    def _next_sync_id(self) -> str:
        numbers = [0]
        for record in self.library.list_sync():
            match = re.search(r"SYN-(\d+)", record.details)
            if match:
                numbers.append(int(match.group(1)))
        return f"SYN-{max(numbers) + 1:04d}"

    def _write_history(self, wb, result: SyncResult) -> int:
        names = {normalize_header(name): name for name in wb.sheetnames}
        actual = names.get(normalize_header("Sync History"))
        if actual is None:
            return 0
        view = SheetView(wb[actual], "Sync History")
        if view.missing_headers():
            if self.rules.preserve_structure:
                return 0
            view.add_missing_columns()
        stamp = datetime.fromisoformat(result.finished_at)
        rows = []
        action_names = {UPDATE: "Updated", ADD_TOOL: "Added", ADD_EXCEL: "Added", LINK: "Linked",
                        MISSING_EXCEL: "Deleted", MISSING_TOOL: "Deleted", DUPLICATE: "Linked", CONFLICT: "Updated"}
        for item in result.applied:
            action = action_names.get(item.action, "Updated")
            if item.decision in (RESTORE_EXCEL, RESTORE_TOOL, ADD_NEW):
                action = "Added"
            details = f"{item.action}: {item.decision}"
            if item.direction_text:
                details += f" ({item.direction_text})"
            rows.append((item.sheet, item.record_id, action, item.field_names, "Success", details))
        for item in result.skipped:
            if item.quiet:
                continue
            status = "Conflict" if item.action == CONFLICT else "Skipped"
            rows.append((item.sheet, item.record_id, "Conflict" if item.action == CONFLICT else "Skipped",
                         item.field_names, status, f"{item.action}: {'not decided' if not item.decision else 'skipped'}"))
        for item, message in result.failed:
            rows.append((item.sheet, item.record_id, "Skipped", item.field_names, "Failed", message[:200]))
        rows.append(("All", "—", "Sync", ", ".join(result.sheets), "Success" if not result.failed else "Failed",
                     f"{result.summary}. Backup: {Path(result.backup_workbook).name if result.backup_workbook else 'off'}"))
        row = view.last_data_row() + 1
        for sheet, record_id, action, fields, status, details in rows:
            for header, value in zip(tpl.HISTORY.headers, (result.sync_id, stamp, sheet, record_id, action, fields,
                                                           status, details)):
                view.set(row, header, value)
            row += 1
        view.update_filter()
        return len(rows)

    def _save(self, wb) -> None:
        temp = self.path.with_name(f".{self.path.stem}.cmp-sync-tmp{self.path.suffix}")
        try:
            wb.save(temp)
            os.replace(temp, self.path)
        except PermissionError as error:
            temp.unlink(missing_ok=True)
            raise WorkbookLockedError(LOCKED_MESSAGE) from error
        except Exception:
            temp.unlink(missing_ok=True)
            raise

    def _log_library(self, result: SyncResult) -> None:
        per_sheet: dict[str, int] = {}
        for item in result.applied:
            per_sheet[item.sheet] = per_sheet.get(item.sheet, 0) + 1
        details = f"{result.sync_id} · {self.path.name}: {result.summary}"
        if per_sheet:
            details += " (" + ", ".join(f"{sheet} {count}" for sheet, count in per_sheet.items()) + ")"
        self.library.log_sync("Excel Sync", details, "Failed" if result.failed else "Success",
                              timestamp=result.finished_at)


def tool_signature(creators, library) -> str:
    """Hash of every synced tool value: changes when a creator / video / asset changes in the tool."""
    tool = ToolData(creators, library)
    digest = hashlib.sha1()
    for sheet in SHEET_ORDER:
        for number, record in sorted(tool.records(sheet).items()):
            digest.update(f"{sheet}|{number}|{json.dumps(record.values, sort_keys=True)}".encode("utf-8"))
    return digest.hexdigest()


def sub_plan(plan: SyncPlan, sheets) -> SyncPlan:
    """The part of ``plan`` that touches ``sheets`` (used by Auto Update)."""
    sheets = tuple(s for s in plan.sheets if s in sheets)
    return replace(plan, sheets=sheets, items=[i for i in plan.items if i.sheet in sheets],
                   blocked={k: v for k, v in plan.blocked.items() if k in sheets})


NEEDS_REVIEW = (CONFLICT, MISSING_EXCEL, MISSING_TOOL, DUPLICATE, INVALID)


def needs_review(items) -> list[ChangeItem]:
    """Items Auto Update must never decide on its own."""
    return [i for i in items if i.action in NEEDS_REVIEW or not i.decision]


# ---------------------------------------------------------------------------------------------------- page state
STATE_FILE = "excel_sync_state.json"
AUTO_SHEETS = ("Videos", "Creators", "My Assets", "Sync History")


@dataclass
class SyncState:
    workbook: str = ""
    auto: dict[str, bool] = field(default_factory=lambda: {sheet: sheet == "Sync History" for sheet in AUTO_SHEETS})
    rules: dict[str, bool] = field(default_factory=lambda: asdict(SyncRules()))
    last_sync: str = ""
    last_status: str = ""
    last_message: str = ""
    sheet_synced: dict[str, str] = field(default_factory=dict)
    last_backup: str = ""
    last_backup_at: str = ""
    rows_synced: int = 0
    activity: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, base: Path) -> "SyncState":
        path = Path(base) / STATE_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        state = cls()
        for key, value in data.items():
            if hasattr(state, key):
                setattr(state, key, value)
        state.auto = {sheet: bool(state.auto.get(sheet, sheet == "Sync History")) for sheet in AUTO_SHEETS}
        state.rules = {**asdict(SyncRules()), **{k: bool(v) for k, v in state.rules.items() if k in asdict(SyncRules())}}
        return state

    def save(self, base: Path) -> None:
        path = Path(base) / STATE_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(temp, path)

    def sync_rules(self) -> SyncRules:
        return SyncRules(**self.rules)

    def log(self, kind: str, text: str, when: str = "") -> None:
        self.activity.insert(0, {"time": when or datetime.now().isoformat(timespec="seconds"), "kind": kind,
                                 "text": text})
        del self.activity[100:]

    def record_result(self, result: SyncResult) -> None:
        self.last_sync = result.finished_at
        self.last_status = "Failed" if result.failed else "Success"
        self.last_message = result.summary
        self.rows_synced = result.rows_synced
        for sheet in result.sheets:
            self.sheet_synced[sheet] = result.finished_at
        if result.history_rows:
            self.sheet_synced["Sync History"] = result.finished_at
        if result.backup_workbook:
            self.last_backup = result.backup_workbook
            self.last_backup_at = result.finished_at
            self.log("backup", f"Backup created ({Path(result.backup_workbook).name})", result.finished_at)
        per_sheet: dict[str, int] = {}
        for item in result.applied:
            per_sheet[item.sheet] = per_sheet.get(item.sheet, 0) + 1
        for sheet, count in per_sheet.items():
            self.log(sheet, f"{sheet}: {count} change{'s' if count != 1 else ''} applied", result.finished_at)
        if result.history_rows:
            self.log("history", f"Sync History written ({result.history_rows} rows)", result.finished_at)
        self.log("sync", f"{result.sync_id} finished — {result.summary}", result.finished_at)
