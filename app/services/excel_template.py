"""Creator Manager Pro Excel template: sheet layout, styling and validation.

The workbook has exactly four sheets (Videos, Creators, My Assets, Sync History). Each sheet has its header in
row 1 (frozen, filtered, coloured), data-validation dropdowns, hyperlink columns, status conditional formatting
and alternating row colours. ``create_template(path)`` writes a clean, empty workbook;
``validate_workbook(path)`` checks an existing workbook and returns a :class:`TemplateHealth`.

Regenerate the template shipped in the repo with::

    python -m app.services.excel_template templates/Creator_Manager_Pro.xlsx
"""

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

TEMPLATE_VERSION = "1.0.0"
TEMPLATE_NAME = "Creator Manager Pro"
VERSION_PROPERTY = "CMP_Template_Version"
STYLED_ROWS = 300          # data rows pre-formatted in a new template (rows 2..301)
RULE_ROWS = 5000           # validations / conditional formats cover rows 2..5001

PLATFORMS = ("Instagram", "TikTok", "YouTube", "Facebook")
DOWNLOAD_STATUSES = ("Pending", "Downloading", "Downloaded", "Failed")
UPLOAD_STATUSES = ("Pending", "Scheduled", "Uploaded")
YT_STATUSES = ("Yes", "No", "Unknown")
ASSET_TYPES = ("YouTube Channel", "Instagram", "TikTok", "Facebook Page")
MONETIZATION = ("Monetized", "Not Monetized", "Monetization Suspended")
HISTORY_ACTIONS = ("Added", "Updated", "Deleted", "Linked", "Conflict", "Skipped", "Sync")
HISTORY_STATUSES = ("Success", "Failed", "Conflict", "Skipped")

# header fills (light tints, as in the reference design)
BLUE, LAVENDER, GREEN, YELLOW, PINK, SALMON, GREY, LIME = (
    "BDE0FE", "E2D4F5", "C9F0CF", "FFE89A", "F8D7EC", "F9D3CF", "E7E6E6", "DDF5B5")
BAND_FILL = "F4F8FC"
BORDER = "D6DCE4"
LINK_BLUE = "0563C1"

# status colours: value -> (fill, font)
OK = ("C6EFCE", "006100")
WARN = ("FFEB9C", "9C5700")
BAD = ("FFC7CE", "9C0006")
INFO = ("DDEBF7", "1F4E79")
NEUTRAL = ("EDEDED", "595959")


@dataclass(frozen=True)
class Column:
    header: str
    width: float
    fill: str = BLUE
    kind: str = "text"            # text | id | int | money | date | datetime | url | choice | handle
    choices: tuple[str, ...] = ()
    required: bool = False
    align: str = "left"
    statuses: tuple[tuple[str, tuple[str, str]], ...] = ()


@dataclass(frozen=True)
class SheetSpec:
    name: str
    columns: tuple[Column, ...]
    tab_color: str
    id_header: str
    freeze: str = "A2"

    @property
    def headers(self) -> list[str]:
        return [column.header for column in self.columns]

    @property
    def last_letter(self) -> str:
        from openpyxl.utils import get_column_letter

        return get_column_letter(len(self.columns))

    def column(self, header: str) -> Column:
        return next(column for column in self.columns if column.header == header)


COUNT_FORMAT = '[>=1000000]0.0,,"M";[>=1000]0.0,"K";0'
MONEY_FORMAT = '"$"#,##0.##'

VIDEOS = SheetSpec("Videos", (
    Column("Video ID", 12, kind="id", align="center"),
    Column("Video Title", 32, required=True),
    Column("Creator ID", 12, kind="id", align="center"),
    Column("Creator Handle", 20, kind="handle"),
    Column("Creator Country", 17),
    Column("Asset ID (Target)", 13, LAVENDER, kind="id", align="center"),
    Column("Asset Name (Target)", 20, LAVENDER),
    Column("Platform", 13, kind="choice", choices=PLATFORMS, required=True),
    Column("Source URL (Video Link)", 34, kind="url"),
    Column("Niche", 16),
    Column("Views", 11, GREEN, kind="int", align="center"),
    Column("Likes", 11, GREEN, kind="int", align="center"),
    Column("Download Status", 16, YELLOW, kind="choice", choices=DOWNLOAD_STATUSES, align="center",
           statuses=(("Downloaded", OK), ("Pending", WARN), ("Downloading", INFO), ("Failed", BAD))),
    Column("Upload Status", 15, YELLOW, kind="choice", choices=UPLOAD_STATUSES, align="center",
           statuses=(("Uploaded", OK), ("Pending", WARN), ("Scheduled", INFO))),
    Column("Published Date", 15, kind="date", align="center"),
    Column("Notes", 28),
), "2F75B5", "Video ID")

CREATORS = SheetSpec("Creators", (
    Column("Creator ID", 13, kind="id", align="center"),
    Column("Creator Handle", 24, kind="handle", required=True),
    Column("Creator Country", 19),
    Column("Platform", 14, kind="choice", choices=PLATFORMS, required=True),
    Column("Profile URL", 38, kind="url"),
    Column("Niche", 18),
    Column("Followers", 13, GREEN, kind="int", align="center"),
    Column("Creator YT Status", 18, LAVENDER, kind="choice", choices=YT_STATUSES, align="center",
           statuses=(("Yes", OK), ("No", BAD), ("Unknown", NEUTRAL))),
    Column("Notes", 30),
), "548235", "Creator ID")

ASSETS = SheetSpec("My Assets", (
    Column("#", 6, GREY, kind="int", align="center"),
    Column("Asset ID", 12, kind="id", align="center"),
    Column("Asset Name", 24, required=True),
    Column("Asset Type", 19, GREEN, kind="choice", choices=ASSET_TYPES, required=True),
    Column("Link (URL)", 32, YELLOW, kind="url"),
    Column("Monetization Status", 25, PINK, kind="choice", choices=MONETIZATION, align="center",
           statuses=(("Monetized", OK), ("Not Monetized", WARN), ("Monetization Suspended", BAD))),
    Column("Followers / Subscribers", 15, GREEN, kind="int", align="center"),
    Column("Monthly Average Earnings", 16, GREEN, kind="money", align="center"),
    Column("Linked Creators", 32, SALMON),
    Column("Notes", 26),
), "7030A0", "Asset ID")

HISTORY = SheetSpec("Sync History", (
    Column("Sync ID", 13, LIME, kind="id", align="center"),
    Column("Date & Time", 19, LIME, kind="datetime", align="center"),
    Column("Sheet", 13, LIME, align="center"),
    Column("Record ID", 13, LIME, align="center"),
    Column("Action", 13, LIME, kind="choice", choices=HISTORY_ACTIONS, align="center",
           statuses=(("Added", OK), ("Updated", INFO), ("Deleted", BAD), ("Conflict", WARN), ("Skipped", NEUTRAL))),
    Column("Updated Fields", 34, LIME),
    Column("Status", 12, LIME, kind="choice", choices=HISTORY_STATUSES, align="center",
           statuses=(("Success", OK), ("Failed", BAD), ("Conflict", WARN), ("Skipped", NEUTRAL))),
    Column("Details", 48, LIME),
), "BF8F00", "Sync ID")

SHEETS: tuple[SheetSpec, ...] = (VIDEOS, CREATORS, ASSETS, HISTORY)
SHEETS_BY_NAME = {sheet.name: sheet for sheet in SHEETS}
DATA_SHEETS = ("Videos", "Creators", "My Assets")


def normalize_header(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


# ---------------------------------------------------------------------------------------------------- styling
def _styles():
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    side = Side(style="thin", color=BORDER)
    return {
        "border": Border(left=side, right=side, top=side, bottom=side),
        "header_font": Font(name="Calibri", size=11, bold=True, color="1F1F1F"),
        "font": Font(name="Calibri", size=11, color="1F1F1F"),
        "link_font": Font(name="Calibri", size=11, color=LINK_BLUE, underline="single"),
        "fill": lambda color: PatternFill("solid", start_color=color, end_color=color),
        "align": lambda horizontal, wrap=False: Alignment(horizontal=horizontal, vertical="center", wrap_text=wrap),
    }


def number_format(column: Column) -> str:
    return {"int": COUNT_FORMAT if column.header != "#" else "0", "money": MONEY_FORMAT, "date": "yyyy-mm-dd",
            "datetime": "yyyy-mm-dd hh:mm"}.get(column.kind, "General")


def style_data_cell(cell, column: Column) -> None:
    """Apply the template's data-cell style for ``column`` to ``cell``."""
    s = _styles()
    cell.font = s["link_font"] if column.kind == "url" else s["font"]
    cell.border = s["border"]
    cell.alignment = s["align"](column.align)
    cell.number_format = number_format(column)


def style_header_cell(cell, column: Column) -> None:
    s = _styles()
    cell.value = column.header
    cell.font = s["header_font"]
    cell.fill = s["fill"](column.fill)
    cell.border = s["border"]
    cell.alignment = s["align"]("center", wrap=True)


def _add_rules(ws, spec: SheetSpec) -> None:
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    last = RULE_ROWS + 1
    for index, column in enumerate(spec.columns, start=1):
        letter = get_column_letter(index)
        area = f"{letter}2:{letter}{last}"
        validation = None
        if column.kind == "choice" and spec is not HISTORY:
            validation = DataValidation(type="list", formula1='"' + ",".join(column.choices) + '"', allow_blank=True,
                                        showErrorMessage=True, errorTitle=column.header,
                                        error="Pick a value from the list.")
        elif column.kind in ("int", "money") and column.header != "#":
            validation = DataValidation(type="whole" if column.kind == "int" else "decimal", operator="greaterThanOrEqual",
                                        formula1="0", allow_blank=True, showErrorMessage=True,
                                        errorTitle=column.header, error="Enter a number (0 or more).")
        elif column.kind == "date":
            validation = DataValidation(type="date", operator="greaterThan", formula1="1", allow_blank=True,
                                        showErrorMessage=True, errorTitle=column.header, error="Enter a date (yyyy-mm-dd).")
        if validation is not None:
            validation.add(area)
            ws.add_data_validation(validation)
        for value, (fill, font) in column.statuses:
            ws.conditional_formatting.add(area, CellIsRule(
                operator="equal", formula=[f'"{value}"'], stopIfTrue=True,
                fill=PatternFill("solid", start_color=fill, end_color=fill, bgColor=fill),
                font=Font(color=font, bold=True)))
    # alternating rows (lowest priority: added last, status rules stop first)
    ws.conditional_formatting.add(f"A2:{spec.last_letter}{last}", FormulaRule(
        formula=["AND(LEN($A2&$B2&$C2)>0,MOD(ROW(),2)=1)"],
        fill=PatternFill("solid", start_color=BAND_FILL, end_color=BAND_FILL, bgColor=BAND_FILL)))


def build_sheet(ws, spec: SheetSpec, styled_rows: int = STYLED_ROWS) -> None:
    from openpyxl.utils import get_column_letter

    ws.title = spec.name
    ws.sheet_properties.tabColor = spec.tab_color
    for index, column in enumerate(spec.columns, start=1):
        style_header_cell(ws.cell(row=1, column=index), column)
        ws.column_dimensions[get_column_letter(index)].width = column.width
        for row in range(2, styled_rows + 2):
            style_data_cell(ws.cell(row=row, column=index), column)
    ws.row_dimensions[1].height = 36
    ws.freeze_panes = spec.freeze
    ws.auto_filter.ref = f"A1:{spec.last_letter}1"
    ws.sheet_view.zoomScale = 100
    _add_rules(ws, spec)


def create_template(path: str | Path) -> Path:
    """Write a clean, empty Creator Manager Pro workbook (4 sheets, no data rows)."""
    from openpyxl import Workbook
    from openpyxl.packaging.custom import StringProperty

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    first = wb.active
    for index, spec in enumerate(SHEETS):
        ws = first if index == 0 else wb.create_sheet()
        build_sheet(ws, spec)
    wb.active = 0
    wb.properties.title = f"{TEMPLATE_NAME} Workbook"
    wb.properties.creator = TEMPLATE_NAME
    wb.custom_doc_props.append(StringProperty(name=VERSION_PROPERTY, value=TEMPLATE_VERSION))
    wb.save(path)
    return path


def template_version(wb) -> str:
    try:
        for prop in wb.custom_doc_props.props:
            if prop.name == VERSION_PROPERTY:
                return str(prop.value)
    except AttributeError:
        pass
    return ""


# ---------------------------------------------------------------------------------------------------- validation
@dataclass
class TemplateHealth:
    path: str = ""
    version: str = ""
    sheets_found: list[str] = field(default_factory=list)
    missing_sheets: list[str] = field(default_factory=list)
    unexpected_sheets: list[str] = field(default_factory=list)
    missing_columns: dict[str, list[str]] = field(default_factory=dict)
    order_issues: dict[str, list[str]] = field(default_factory=dict)
    duplicate_ids: dict[str, list[str]] = field(default_factory=dict)
    missing_required: dict[str, int] = field(default_factory=dict)
    rows: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def sheets_ok(self) -> bool:
        return not self.missing_sheets

    @property
    def order_ok(self) -> bool:
        return not any(self.order_issues.values()) and not any(self.missing_columns.values())

    @property
    def duplicates_ok(self) -> bool:
        return not any(self.duplicate_ids.values())

    @property
    def missing_required_total(self) -> int:
        return sum(self.missing_required.values())

    @property
    def ok(self) -> bool:
        return not self.errors and self.sheets_ok and not any(self.missing_columns.values()) and self.duplicates_ok

    def sheet_mapped(self, sheet: str) -> bool:
        return sheet in self.sheets_found and not self.missing_columns.get(sheet)

    def issues(self) -> list[str]:
        lines = list(self.errors)
        for sheet in self.missing_sheets:
            lines.append(f"Sheet '{sheet}' not found")
        for sheet in self.unexpected_sheets:
            lines.append(f"Extra sheet '{sheet}' (ignored)")
        for sheet, columns in self.missing_columns.items():
            if columns:
                lines.append(f"{sheet}: missing column(s) {', '.join(columns)}")
        for sheet, issues in self.order_issues.items():
            if issues:
                lines.append(f"{sheet}: column order changed ({', '.join(issues)})")
        for sheet, ids in self.duplicate_ids.items():
            if ids:
                lines.append(f"{sheet}: duplicate ID(s) {', '.join(ids[:6])}")
        for sheet, count in self.missing_required.items():
            if count:
                lines.append(f"{sheet}: {count} row(s) missing required fields")
        return lines


def header_map(ws) -> dict[str, int]:
    """Normalized header text -> 1-based column index (first occurrence)."""
    found: dict[str, int] = {}
    for index, cell in enumerate(next(ws.iter_rows(min_row=1, max_row=1), ()), start=1):
        key = normalize_header(cell.value)
        if key and key not in found:
            found[key] = index
    return found


def row_is_empty(values) -> bool:
    return all(value is None or (isinstance(value, str) and not value.strip()) for value in values)


def inspect_workbook(wb, path: str = "") -> TemplateHealth:
    health = TemplateHealth(path=str(path), version=template_version(wb))
    names = {normalize_header(name): name for name in wb.sheetnames}
    expected = {normalize_header(spec.name) for spec in SHEETS}
    health.unexpected_sheets = [name for key, name in names.items() if key not in expected]
    for spec in SHEETS:
        actual = names.get(normalize_header(spec.name))
        if actual is None:
            health.missing_sheets.append(spec.name)
            continue
        health.sheets_found.append(spec.name)
        ws = wb[actual]
        headers = header_map(ws)
        wanted = [normalize_header(header) for header in spec.headers]
        health.missing_columns[spec.name] = [spec.headers[i] for i, key in enumerate(wanted) if key not in headers]
        health.order_issues[spec.name] = [spec.headers[i] for i, key in enumerate(wanted)
                                          if key in headers and headers[key] != i + 1]
        id_col = headers.get(normalize_header(spec.id_header))
        required = [headers[normalize_header(c.header)] for c in spec.columns if c.required and normalize_header(c.header) in headers]
        seen: set[str] = set()
        duplicates: list[str] = []
        rows = 0
        missing = 0
        for values in ws.iter_rows(min_row=2, values_only=True):
            if row_is_empty(values):
                continue
            rows += 1
            if id_col and spec is not HISTORY:
                raw = values[id_col - 1] if id_col - 1 < len(values) else None
                key = str(raw).strip().upper() if raw not in (None, "") else ""
                if key:
                    if key in seen and key not in duplicates:
                        duplicates.append(key)
                    seen.add(key)
            if any(index - 1 >= len(values) or row_is_empty([values[index - 1]]) for index in required):
                missing += 1
        health.rows[spec.name] = rows
        health.duplicate_ids[spec.name] = duplicates
        health.missing_required[spec.name] = missing
    return health


def caused_by_permission(error: BaseException | None) -> bool:
    """True when ``error`` or anything in its cause/context chain is a PermissionError (file locked)."""
    seen = 0
    while error is not None and seen < 10:
        if isinstance(error, PermissionError):
            return True
        error = error.__cause__ or error.__context__
        seen += 1
    return False


def validate_workbook(path: str | Path) -> TemplateHealth:
    """Open ``path`` read-only and check sheets, columns, duplicate IDs and required fields."""
    from openpyxl import load_workbook

    path = Path(path)
    if not path.is_file():
        return TemplateHealth(path=str(path), errors=[f"Workbook not found: {path}"])
    try:
        wb = load_workbook(path)
    except Exception as error:  # locked (also when wrapped in BadZipFile), not an xlsx, corrupted, ...
        if caused_by_permission(error):
            return TemplateHealth(path=str(path), errors=["Workbook is locked by another program — close it in Excel."])
        return TemplateHealth(path=str(path), errors=[f"Not a valid .xlsx workbook ({type(error).__name__})."])
    try:
        return inspect_workbook(wb, str(path))
    finally:
        wb.close()


def _main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[2] / "templates" / "Creator_Manager_Pro.xlsx"
    create_template(target)
    health = validate_workbook(target)
    print(f"Template written: {target} (version {health.version}, ok={health.ok})")
    for line in health.issues():
        print(" -", line)
    return 0 if health.ok else 1


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
