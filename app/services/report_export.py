"""Reports: calculations from the real SQLite data + Excel / PDF export.

Everything is computed from saved rows only (creators table + library_store tables).
An empty database gives zeros; nothing is ever invented.

* ``build_report(filters)``   -> ``ReportData`` (summary metrics with trends, assets overview,
  platform summary, top videos, earnings breakdown, action items, sync history)
* ``export_xlsx(report, path)`` -> writes an .xlsx workbook (needs ``openpyxl``)
* ``export_pdf(report, path)``  -> writes a PDF via QTextDocument + QPdfWriter (needs a QGuiApplication)
"""

import html
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

from app.storage.library_store import AssetRecord, LibraryStore, SyncRecord, VideoRecord

DATE_PRESETS = ("Last 7 Days", "Last 30 Days", "Last 90 Days", "This Month", "All Time", "Custom")
DEFAULT_PRESET = "Last 30 Days"
# v1.39.0: the Reports date popover's presets (left column); "Custom" = the Custom Range mode
POPOVER_PRESETS = ("Today", "Last 7 Days", "Last 30 Days", "This Month", "Custom")
CUSTOM_LABEL = "Custom Range"


def preset_label(preset: str) -> str:
    return CUSTOM_LABEL if preset == "Custom" else preset
PLATFORM_ORDER = ("YouTube", "Instagram", "TikTok", "Facebook")


# --------------------------------------------------------------------------- helpers

def parse_count(text) -> int:
    """'48.2K' -> 48200, '1.2M' -> 1200000, '3,100' -> 3100. Unknown -> 0."""
    if isinstance(text, (int, float)):
        return int(text)
    value = str(text or "").strip().replace(",", "").replace(" ", "").upper()
    if not value:
        return 0
    multiplier = 1
    if value[-1] in "KMB":
        multiplier = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[value[-1]]
        value = value[:-1]
    try:
        return int(round(float(value) * multiplier))
    except ValueError:
        return 0


def format_count(value: int) -> str:
    value = int(value)
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if abs(value) >= limit:
            return f"{value / limit:.1f}".rstrip("0").rstrip(".") + suffix
    return f"{value:,}"


def format_money(value: float) -> str:
    return f"${value:,.0f}" if abs(value - round(value)) < 0.005 else f"${value:,.2f}"


def normalize_username(name: str) -> str:
    return (name or "").strip().lstrip("@").strip().lower()


def _parse_dt(text: str) -> datetime | None:
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _fmt_day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


# --------------------------------------------------------------------------- filters / periods

@dataclass(frozen=True)
class Period:
    start: datetime | None  # inclusive
    end: datetime | None    # exclusive
    label: str

    @property
    def bounded(self) -> bool:
        return self.start is not None and self.end is not None

    @property
    def range_text(self) -> str:
        if not self.bounded:
            return self.label
        last = (self.end - timedelta(seconds=1)).date()
        return f"{self.label} ({_fmt_day(self.start.date())} - {_fmt_day(last)})"

    def previous(self) -> "Period | None":
        if not self.bounded:
            return None
        length = self.end - self.start
        return Period(self.start - length, self.start, "Previous period")

    def contains(self, moment: datetime | None) -> bool:
        if not self.bounded:
            return True
        return moment is not None and self.start <= moment < self.end


def make_period(preset: str, custom_start: date | None = None, custom_end: date | None = None,
                today: date | None = None) -> Period:
    today = today or date.today()
    tomorrow = datetime.combine(today + timedelta(days=1), time.min)
    days = {"Today": 1, "Last 7 Days": 7, "Last 30 Days": 30, "Last 90 Days": 90}   # v1.39.0: + Today
    if preset in days:
        return Period(tomorrow - timedelta(days=days[preset]), tomorrow, preset)
    if preset == "This Month":
        return Period(datetime.combine(today.replace(day=1), time.min), tomorrow, preset)
    if preset == "Custom" and custom_start and custom_end:
        start, end = sorted((custom_start, custom_end))
        return Period(datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min),
                      CUSTOM_LABEL)
    return Period(None, None, "All Time")


@dataclass(frozen=True)
class ReportFilters:
    platform: str | None = None        # None = all platforms
    creator: str | None = None         # creator username, None = all creators
    asset_id: int | None = None        # None = all assets
    preset: str = DEFAULT_PRESET
    custom_start: date | None = None
    custom_end: date | None = None

    def period(self, today: date | None = None) -> Period:
        return make_period(self.preset, self.custom_start, self.custom_end, today)


# --------------------------------------------------------------------------- report model

@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    value: float
    display: str
    caption: str
    trend: float | None = None  # percent vs previous equal period; None = hidden


@dataclass(frozen=True)
class PlatformRow:
    platform: str
    total_assets: int
    followers: int
    monetized: int
    not_monetized: int
    suspended: int


@dataclass(frozen=True)
class EarningRow:
    platform: str
    amount: float
    percent: float


@dataclass
class ReportData:
    period: Period
    filters: ReportFilters
    generated_at: datetime
    metrics: list[Metric]
    status_counts: dict[str, int]
    platforms: list[PlatformRow]
    top_videos: list[VideoRecord]
    earnings: list[EarningRow]
    actions: dict[str, int]
    sync: list[SyncRecord]
    total_earnings: float = 0.0
    creator_names: list[str] = field(default_factory=list)
    asset_choices: list[tuple[int, str]] = field(default_factory=list)
    platform_choices: list[str] = field(default_factory=list)
    # v1.39.0: Reports filter menus - username -> (display name, saved photo path, avatar palette);
    # asset id -> (name, saved channel / page picture path, palette)
    creator_photos: dict[str, tuple[str, str, int]] = field(default_factory=dict)
    asset_photos: dict[int, tuple[str, str, int]] = field(default_factory=dict)

    @property
    def total_assets(self) -> int:
        return sum(self.status_counts.values())

    def metric(self, key: str) -> Metric:
        return next(m for m in self.metrics if m.key == key)

    def status_percent(self, status: str) -> int:
        total = self.total_assets
        return round(self.status_counts.get(status, 0) * 100 / total) if total else 0


# --------------------------------------------------------------------------- data access

@dataclass(frozen=True)
class _CreatorRow:
    username: str
    platform: str
    status: str
    created_at: datetime | None


def _load_creators(db_path: Path) -> list[_CreatorRow]:
    """Real creators only (the creators table). Demo records are never used here."""
    try:
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        with connection:
            rows = connection.execute("SELECT username, platform, status, created_at FROM creators ORDER BY id").fetchall()
        connection.close()
    except sqlite3.Error:  # table not created yet
        return []
    return [_CreatorRow(r["username"], r["platform"], r["status"], _parse_dt(r["created_at"])) for r in rows]


def _load_creator_photos(db_path: Path) -> dict[str, tuple[str, str, int]]:
    """username -> (display name, saved photo path, avatar palette) for the Reports creator menu (v1.39.0)."""
    try:
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        with connection:
            rows = connection.execute("SELECT * FROM creators ORDER BY id").fetchall()
        connection.close()
    except sqlite3.Error:
        return {}
    photos: dict[str, tuple[str, str, int]] = {}
    for row in rows:
        keys = row.keys()
        username = row["username"] if "username" in keys else ""
        if not username or username in photos:
            continue
        name = (row["display_name"] if "display_name" in keys else "") or username.lstrip("@")
        path = (row["photo_path"] if "photo_path" in keys else "") or ""
        palette = row["avatar"] if "avatar" in keys else 0
        photos[username] = (name, path, int(palette or 0))
    return photos


def _trend(current: float, previous: float | None) -> float | None:
    if previous is None or previous <= 0:
        return None
    return round((current - previous) * 100 / previous)


def _platform_key(name: str) -> tuple[int, str]:
    return (PLATFORM_ORDER.index(name) if name in PLATFORM_ORDER else len(PLATFORM_ORDER), name)


# --------------------------------------------------------------------------- report builder

def build_report(filters: ReportFilters | None = None, store: LibraryStore | None = None,
                 today: date | None = None) -> ReportData:
    from app.storage.library_store import library_store

    filters = filters or ReportFilters()
    store = store or library_store()
    period = filters.period(today)
    previous = period.previous()

    creators = _load_creators(store.path)
    videos = store.list_videos()
    assets = store.list_assets()
    sync_all = store.list_sync()

    # ----- filter choices (independent of the current selection)
    creator_names = sorted({c.username for c in creators if c.username}, key=str.lower)
    platform_choices = sorted(({c.platform for c in creators} | {v.platform for v in videos} | {a.platform for a in assets})
                              - {""}, key=_platform_key)
    asset_choices = [(a.id, a.name or f"Asset #{a.id}") for a in assets]

    # ----- dimension filters (platform / creator / asset)
    wanted_creator = normalize_username(filters.creator) if filters.creator else None
    if filters.platform:
        creators = [c for c in creators if c.platform == filters.platform]
        videos = [v for v in videos if v.platform == filters.platform]
        assets = [a for a in assets if a.platform == filters.platform]
    if wanted_creator:
        creators = [c for c in creators if normalize_username(c.username) == wanted_creator]
        videos = [v for v in videos if normalize_username(v.creator_username) == wanted_creator]
    if filters.asset_id is not None:
        assets = [a for a in assets if a.id == filters.asset_id]
        videos = [v for v in videos if v.asset_id == filters.asset_id]

    # ----- time filters
    def existing_at(items, moment: datetime | None, getter):
        """Stock: rows that existed by `moment` (rows without a date always count)."""
        if moment is None:
            return list(items)
        return [i for i in items if getter(i) is None or getter(i) < moment]

    def created_in(items, span: Period | None, getter):
        if span is None:
            return []
        return [i for i in items if span.contains(getter(i))]

    video_dt = lambda v: _parse_dt(v.created_at)  # noqa: E731
    asset_dt = lambda a: _parse_dt(a.created_at)  # noqa: E731
    creator_dt = lambda c: c.created_at  # noqa: E731

    cur_creators = existing_at(creators, period.end, creator_dt)
    cur_assets = existing_at(assets, period.end, asset_dt)
    cur_videos = created_in(videos, period, video_dt)
    has_prev = previous is not None
    prev_creators = existing_at(creators, previous.end, creator_dt) if has_prev else None
    prev_assets = existing_at(assets, previous.end, asset_dt) if has_prev else None
    prev_videos = created_in(videos, previous, video_dt) if has_prev else None

    def video_counts(items: list[VideoRecord]) -> tuple[int, int, int, int]:
        return (len(items), sum(v.is_downloaded for v in items), sum(v.is_uploaded for v in items),
                sum(v.is_pending_upload for v in items))

    cur_v = video_counts(cur_videos)
    prev_v = video_counts(prev_videos) if prev_videos is not None else None
    earnings_now = sum(a.monthly_earnings for a in cur_assets)
    earnings_prev = sum(a.monthly_earnings for a in prev_assets) if prev_assets is not None else None

    def p(index: int) -> float | None:
        return prev_v[index] if prev_v is not None else None

    metrics = [
        Metric("creators", "Total Creators", len(cur_creators), f"{len(cur_creators):,}", "Active creators in your list",
               _trend(len(cur_creators), len(prev_creators) if prev_creators is not None else None)),
        Metric("videos", "Total Videos", cur_v[0], f"{cur_v[0]:,}", "From imported lists", _trend(cur_v[0], p(0))),
        Metric("downloaded", "Downloaded", cur_v[1], f"{cur_v[1]:,}", "Videos downloaded", _trend(cur_v[1], p(1))),
        Metric("uploaded", "Uploaded", cur_v[2], f"{cur_v[2]:,}", "Videos uploaded", _trend(cur_v[2], p(2))),
        Metric("pending", "Pending", cur_v[3], f"{cur_v[3]:,}", "Pending upload", _trend(cur_v[3], p(3))),
        Metric("assets", "Total Assets", len(cur_assets), f"{len(cur_assets):,}", "Managed accounts",
               _trend(len(cur_assets), len(prev_assets) if prev_assets is not None else None)),
        Metric("earnings", "Monthly Avg. Earnings", earnings_now, format_money(earnings_now), "Based on your saved data",
               _trend(earnings_now, earnings_prev)),
    ]

    # ----- assets overview + platform summary
    status_counts = {status: sum(a.monetization_status == status for a in cur_assets)
                     for status in ("Monetized", "Not Monetized", "Suspended")}
    by_platform: dict[str, list[AssetRecord]] = {}
    for asset in cur_assets:
        by_platform.setdefault(asset.platform or "Other", []).append(asset)
    platforms = [
        PlatformRow(
            name, len(items), sum(a.followers for a in items),
            sum(a.monetization_status == "Monetized" for a in items),
            sum(a.monetization_status == "Not Monetized" for a in items),
            sum(a.monetization_status == "Suspended" for a in items),
        )
        for name, items in sorted(by_platform.items(), key=lambda kv: _platform_key(kv[0]))
    ]
    earnings = []
    for row in platforms:
        amount = sum(a.monthly_earnings for a in by_platform[row.platform])
        earnings.append(EarningRow(row.platform, amount, round(amount * 100 / earnings_now) if earnings_now else 0))
    earnings.sort(key=lambda e: (-e.amount, _platform_key(e.platform)))

    top_videos = sorted(cur_videos, key=lambda v: (-v.views, -v.likes, v.id or 0))[:5]
    actions = {
        "suspended": status_counts["Suspended"],
        "not_monetized": status_counts["Not Monetized"],
        "incomplete": sum(a.is_incomplete for a in cur_assets),
        "pending_upload": cur_v[3],
    }
    sync = [s for s in sync_all if period.contains(_parse_dt(s.timestamp))]

    return ReportData(
        period=period, filters=filters, generated_at=datetime.now(), metrics=metrics,
        status_counts=status_counts, platforms=platforms, top_videos=top_videos, earnings=earnings,
        actions=actions, sync=sync, total_earnings=earnings_now, creator_names=creator_names,
        asset_choices=asset_choices, platform_choices=platform_choices,
        creator_photos=_load_creator_photos(store.path),
        asset_photos={a.id: (a.name or f"Asset #{a.id}", a.avatar_path or "", (a.id or 0) % 6) for a in assets},
    )


def format_timestamp(text: str) -> str:
    moment = _parse_dt(text)
    return f"{moment.day:02d} {moment:%b %Y, %I:%M %p}" if moment else (text or "")


def filters_text(report: ReportData) -> str:
    f = report.filters
    asset = next((name for i, name in report.asset_choices if i == f.asset_id), None) if f.asset_id is not None else None
    return " | ".join((
        f"Platform: {f.platform or 'All Platforms'}",
        f"Creator: {f.creator or 'All Creators'}",
        f"Asset: {asset or 'All Assets'}",
        f"Period: {report.period.range_text}",
    ))


def _trend_text(metric: Metric) -> str:
    if metric.trend is None:
        return ""
    return f"{'+' if metric.trend >= 0 else ''}{metric.trend:.0f}%"


# --------------------------------------------------------------------------- Excel export

def export_xlsx(report: ReportData, path: str | Path) -> Path:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as error:  # pragma: no cover - depends on the venv
        raise RuntimeError("Excel export needs the 'openpyxl' package (pip install openpyxl).") from error

    path = Path(path)
    workbook = Workbook()
    header_font = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="D7FF59")

    def sheet(title: str, headers: list[str], rows: list[list], first: bool = False):
        ws = workbook.active if first else workbook.create_sheet()
        ws.title = title
        ws.append(headers)
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="center")
        for row in rows:
            ws.append(row)
        for column in ws.columns:
            width = max(len(str(c.value)) if c.value is not None else 0 for c in column)
            ws.column_dimensions[column[0].column_letter].width = min(60, max(10, width + 2))
        return ws

    summary = sheet("Summary", ["Metric", "Value", "Trend vs previous period", "Note"],
                    [[m.label, m.value, _trend_text(m), m.caption] for m in report.metrics], first=True)
    summary.append([])
    summary.append(["Filters", filters_text(report)])
    summary.append(["Generated", report.generated_at.strftime("%d %b %Y %H:%M")])
    summary.append([])
    summary.append(["Assets overview", "Count", "% of total"])
    for status, count in report.status_counts.items():
        summary.append([status, count, f"{report.status_percent(status)}%"])
    summary.append([])
    summary.append(["Action required", "Count"])
    for label, key in (("Suspended Assets", "suspended"), ("Assets Not Monetized", "not_monetized"),
                       ("Assets with Incomplete Info", "incomplete"), ("Videos Pending Upload", "pending_upload")):
        summary.append([label, report.actions[key]])

    sheet("Platforms", ["Platform", "Total Assets", "Total Followers / Subscribers", "Monetized", "Not Monetized", "Suspended"],
          [[r.platform, r.total_assets, r.followers, r.monetized, r.not_monetized, r.suspended] for r in report.platforms])
    sheet("Top Videos", ["#", "Title", "Creator", "Platform", "Views", "Likes", "URL"],
          [[i, v.title, v.creator_username, v.platform, v.views, v.likes, v.url] for i, v in enumerate(report.top_videos, 1)])
    sheet("Earnings", ["Platform", "Monthly Earnings (USD)", "% of total"],
          [[e.platform, round(e.amount, 2), f"{e.percent:.0f}%"] for e in report.earnings]
          + ([["Total", round(report.total_earnings, 2), "100%" if report.total_earnings else "0%"]] if report.earnings else []))
    sheet("Sync History", ["Date & Time", "Source", "Details", "Status"],
          [[format_timestamp(s.timestamp), s.source, s.details, s.status] for s in report.sync])
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


# --------------------------------------------------------------------------- PDF export

def report_html(report: ReportData) -> str:
    e = html.escape

    def table(headers: list[str], rows: list[list], empty: str) -> str:
        if not rows:
            return f'<p style="color:#77776F;">{e(empty)}</p>'
        head = "".join(f'<th align="left" bgcolor="#F1FFD5">{e(h)}</th>' for h in headers)
        body = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in row) + "</tr>" for row in rows)
        return f'<table width="100%" cellspacing="0" cellpadding="5" border="1" style="border-color:#E5E5DE;' \
               f'border-collapse:collapse;"><tr>{head}</tr>{body}</table>'

    metrics = [[m.label, m.display, _trend_text(m) or "-", m.caption] for m in report.metrics]
    status = [[s, c, f"{report.status_percent(s)}%"] for s, c in report.status_counts.items()]
    platforms = [[r.platform, r.total_assets, format_count(r.followers), r.monetized, r.not_monetized, r.suspended]
                 for r in report.platforms]
    videos = [[i, v.title, v.creator_username, v.platform, format_count(v.views), format_count(v.likes)]
              for i, v in enumerate(report.top_videos, 1)]
    earnings = [[r.platform, format_money(r.amount), f"{r.percent:.0f}%"] for r in report.earnings]
    actions = [["Suspended Assets", report.actions["suspended"]], ["Assets Not Monetized", report.actions["not_monetized"]],
               ["Assets with Incomplete Info", report.actions["incomplete"]],
               ["Videos Pending Upload", report.actions["pending_upload"]]]
    sync = [[format_timestamp(s.timestamp), s.source, s.details, s.status] for s in report.sync]
    return f"""
<html><body style="font-family:'Segoe UI'; font-size:10pt; color:#171717;">
<h1 style="margin-bottom:0;">Reports</h1>
<p style="color:#77776F;">Creator Manager Pro &middot; {e(filters_text(report))}<br/>
Generated {e(report.generated_at.strftime('%d %b %Y %H:%M'))}</p>
<h2>Summary</h2>{table(["Metric", "Value", "Trend", "Note"], metrics, "No data.")}
<h2>Assets Overview</h2>{table(["Status", "Assets", "% of total"], status, "No assets saved yet.")}
<h2>Platform Summary</h2>{table(["Platform", "Total Assets", "Followers / Subscribers", "Monetized", "Not Monetized",
                                  "Suspended"], platforms, "No assets saved yet.")}
<h2>Top 5 Videos</h2>{table(["#", "Title", "Creator", "Platform", "Views", "Likes"], videos, "No videos saved yet.")}
<h2>Earnings Breakdown</h2>{table(["Platform", "Monthly Earnings", "% of total"], earnings, "No earnings saved yet.")}
<h2>Action Required</h2>{table(["Item", "Count"], actions, "Nothing to do.")}
<h2>Sync History</h2>{table(["Date &amp; Time", "Source", "Details", "Status"], sync, "No sync history yet.")}
</body></html>"""


def export_pdf(report: ReportData, path: str | Path) -> Path:
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = QPdfWriter(str(path))
    writer.setTitle("Creator Manager Pro Report")
    writer.setCreator("Creator Manager Pro")
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(14, 14, 14, 14), QPageLayout.Unit.Millimeter)
    writer.setResolution(96)
    document = QTextDocument()
    document.setHtml(report_html(report))
    rect = writer.pageLayout().paintRectPixels(writer.resolution())
    document.setPageSize(QSizeF(rect.width(), rect.height()))
    document.print_(writer)
    del writer  # flushes the file
    return path
