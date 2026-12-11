"""Excel Sync page: connect the Creator Manager Pro workbook and sync it both ways with the tool.

All numbers on this page come from the real workbook, the tool's databases and the persisted sync state
(``<data dir>/excel_sync_state.json``). The sync logic lives in ``app/services/excel_sync.py``.
"""

import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal, QFileSystemWatcher
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.resources.icons import icon
from app.services import excel_sync as xs
from app.services import excel_template as tpl
from app.widgets.excel_sync import (
    PREVIEW_COLUMNS,
    SHEET_COLUMNS,
    ActivityRow,
    DecisionCombo,
    DetailRow,
    HealthRow,
    PreviewRow,
    QuickButton,
    ReflowButtons,
    RuleTile,
    SheetStatusRow,
    TickBox,
    StatTile,
    XsCard,
    friendly_time,
    header_row,
)

SHEETS = ("Videos", "Creators", "My Assets", "Sync History")
RULES = (
    ("match_ids_only", "Match records by stable IDs only",
     "On: rows are matched only by Creator / Video / Asset ID. A new row that looks like an existing record "
     "(same platform + handle, link or name) is shown as a Duplicate for you to link or skip.\n"
     "Off: such rows are linked to the existing record automatically."),
    ("preserve_structure", "Preserve sheet structure",
     "On: columns are never added, moved or renamed; a sheet with missing columns is not synced.\n"
     "Off: missing template columns are added at the end of the sheet."),
    ("add_new_rows", "Add new rows automatically",
     "On: new records on either side are added to the other side.\nOff: new records wait for your decision."),
    ("backup_before_sync", "Create backup before sync",
     "Copies the workbook and the tool database into the backups folder before every sync."),
    ("log_history", "Log every sync in history",
     "Writes each change to the Sync History sheet and to the tool's sync history (Reports)."),
)
PREVIEW_LIMIT = 6
ACTIVITY_LIMIT = 5
DEBOUNCE_MS = 1500


class ChangesDialog(QDialog):
    """Every pending change with per-field Excel / Tool values and a decision per item."""

    def __init__(self, plan: xs.SyncPlan, on_decision, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("All Changes")
        self.resize(980, 560)
        layout = QVBoxLayout(self)
        summary = QLabel(ExcelSyncPage.plan_summary(plan))
        summary.setObjectName("XsCardSubtitle")
        layout.addWidget(summary)
        self.table = QTableWidget(0, 7)
        self.table.setObjectName("XsChangesTable")
        self.table.setHorizontalHeaderLabels(["Sheet", "Record ID", "Action", "Field", "Excel value", "Tool value",
                                              "Decision"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for item in plan.items:
            changes = item.fields or [xs.FieldChange("", item.note, "", "", "info")]
            first_row = self.table.rowCount()
            for change in changes:
                row = self.table.rowCount()
                self.table.insertRow(row)
                values = (item.sheet, item.record_id, item.action, change.label, change.excel, change.tool)
                for column, value in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(value if row == first_row or column >= 3 else ""))
            combo = DecisionCombo(item)
            combo.decisionChanged.connect(on_decision)
            self.table.setCellWidget(first_row, 6, combo)
        layout.addWidget(self.table)
        close = QPushButton("Close")
        close.setObjectName("XsButton")
        close.clicked.connect(self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)


class ActivityDialog(QDialog):
    def __init__(self, entries: list[dict], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Recent Activity")
        self.resize(640, 480)
        layout = QVBoxLayout(self)
        table = QTableWidget(len(entries), 2)
        table.setHorizontalHeaderLabels(["Time", "Activity"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for row, entry in enumerate(entries):
            table.setItem(row, 0, QTableWidgetItem(friendly_time(entry.get("time", ""))))
            table.setItem(row, 1, QTableWidgetItem(entry.get("text", "")))
        table.resizeColumnToContents(0)
        layout.addWidget(table)


class ExcelSyncPage(QWidget):
    navigateRequested = Signal(str)
    syncFinished = Signal(object)  # SyncResult

    def __init__(self, base_dir: str | Path | None = None, creators=None, library=None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ExcelSyncPage")
        self._base_dir = Path(base_dir) if base_dir else None
        self._creators = creators
        self._library = library
        self.state = xs.SyncState.load(self.base_dir)
        self.plan: xs.SyncPlan | None = None
        self.health: tpl.TemplateHealth | None = None
        self.file_status = "Not linked"
        self.reviewed_keys: set[str] = set()
        self._own_signature = ""
        self._tool_signature = ""
        self._dirty = True
        self._layout_mode = ""
        self._busy = False

        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self._file_changed)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(DEBOUNCE_MS)
        self.debounce.timeout.connect(self.auto_check)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 20)
        outer.setSpacing(14)
        outer.addWidget(self._build_header())
        self.banner = self._build_banner()
        outer.addWidget(self.banner)

        self.stats = {
            "workbook": StatTile("Workbook"),
            "sheets": StatTile("Sheets Linked", "layers"),
            "rows": StatTile("Rows Synced", "list"),
            "last": StatTile("Last Sync", "check-circle"),
        }
        self.stats_grid = QGridLayout()
        self.stats_grid.setSpacing(12)
        self.stats_widget = QWidget()
        self.stats_widget.setLayout(self.stats_grid)
        self.stats_grid.setContentsMargins(0, 0, 0, 0)

        self.sheet_card = self._build_sheet_status()
        self.preview_card = self._build_preview()
        self.rules_card = self._build_rules()
        self.details_card = self._build_details()
        self.health_card = self._build_health()
        self.activity_card = self._build_activity()
        self.quick_card = self._build_quick_actions()

        self.body = QGridLayout()
        self.body.setHorizontalSpacing(16)
        self.body.setVerticalSpacing(14)
        self.left = QVBoxLayout()
        self.left.setSpacing(14)
        self.right = QVBoxLayout()
        self.right.setSpacing(14)
        outer.addLayout(self.body)
        outer.addStretch()
        self._apply_layout(1400)
        self.refresh(preview=True)
        self._watch()

    # ------------------------------------------------------------------ stores
    @property
    def base_dir(self) -> Path:
        if self._base_dir is None:
            from app.storage.creator_store import data_dir

            self._base_dir = data_dir()
        return self._base_dir

    @property
    def creators(self):
        if self._creators is None:
            from app.storage.creator_store import creator_store

            self._creators = creator_store()
        return self._creators

    @property
    def library(self):
        if self._library is None:
            from app.storage.library_store import library_store

            self._library = library_store()
        return self._library

    @property
    def workbook(self) -> Path | None:
        return Path(self.state.workbook) if self.state.workbook else None

    def engine(self) -> xs.ExcelSync:
        engine = xs.ExcelSync(self.workbook, self.creators, self.library, self.base_dir, self.state.sync_rules())
        engine.write_history_sheet = self.state.auto.get("Sync History", True)
        return engine

    # ------------------------------------------------------------------ build: header + banner
    def _build_header(self) -> QWidget:
        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Excel Sync")
        title.setObjectName("XsPageTitle")
        subtitle = QLabel("Sync your Excel workbook with videos, creators, assets and sync history data.")
        subtitle.setObjectName("XsPageSubtitle")
        subtitle.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        layout.addLayout(titles, 1)

        self.select_button = QuickButton("Select Workbook", "file")
        menu = QMenu(self.select_button)
        menu.addAction("Choose existing workbook…", self.choose_workbook)
        menu.addAction("Create new workbook from template…", self.create_workbook)
        self.select_button.setMenu(menu)
        self.folder_button = QuickButton("Open Folder", "folder")
        self.folder_button.clicked.connect(self.open_folder)
        self.run_button = QuickButton("Run Sync", "play", primary=True)
        self.run_button.setObjectName("XsRunButton")
        self.run_button.clicked.connect(lambda: self.run_sync())
        for button in (self.select_button, self.folder_button, self.run_button):
            button.setMinimumHeight(44)
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        return header

    def _build_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("XsBanner")
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(14, 9, 10, 9)
        self.banner_text = QLabel("")
        self.banner_text.setObjectName("XsBannerText")
        self.banner_text.setWordWrap(True)
        layout.addWidget(self.banner_text, 1)
        close = QToolButton()
        close.setObjectName("XsRowAction")
        close.setIcon(icon("close", "#171717", 14))
        close.setToolTip("Dismiss")
        close.clicked.connect(banner.hide)
        layout.addWidget(close)
        banner.hide()
        return banner

    def show_banner(self, text: str, kind: str = "info") -> None:
        self.banner.setProperty("kind", kind)
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)
        self.banner_text.setText(text)
        self.banner.show()

    # ------------------------------------------------------------------ build: cards
    def _build_sheet_status(self) -> XsCard:
        card = XsCard("Sheet Sync Status", "Mapping and sync status for each linked sheet in your workbook.")
        table = QFrame()
        table.setObjectName("XsTable")
        layout = QVBoxLayout(table)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.all_check = TickBox()
        self.all_check.setToolTip("Select all sheets (Run Sync syncs only the selected sheets when any is selected)")
        self.all_check.toggled.connect(self._select_all)
        head = header_row(SHEET_COLUMNS, first=self.all_check)
        layout.addWidget(head)
        self.sheet_rows: dict[str, SheetStatusRow] = {}
        for index, sheet in enumerate(SHEETS, start=1):
            row = SheetStatusRow(index, sheet)
            row.runRequested.connect(lambda name: self.run_sync((name,)))
            row.editRequested.connect(lambda name: self.open_workbook())
            row.menuRequested.connect(self._sheet_menu)
            row.autoToggled.connect(self.set_auto)
            row.checkedChanged.connect(self._update_run_label)
            self.sheet_rows[sheet] = row
            layout.addWidget(row)
        card.body.addWidget(table)
        return card

    def _build_preview(self) -> XsCard:
        card = XsCard("Change Preview", "Preview pending changes that will be applied during the next sync.")
        self.preview_subtitle = card.subtitle
        self.discard_button = QPushButton("Discard")
        self.discard_button.setObjectName("XsButton")
        self.discard_button.clicked.connect(self.discard_preview)
        self.apply_button = QPushButton("Apply Changes")
        self.apply_button.setObjectName("XsSmallPrimary")
        self.apply_button.clicked.connect(lambda: self.run_sync(apply_now=True))
        self.view_all_button = QPushButton("View All Changes  →")
        self.view_all_button.setObjectName("XsButton")
        self.view_all_button.clicked.connect(self.show_all_changes)
        for button in (self.discard_button, self.apply_button, self.view_all_button):
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            card.header.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        table = QFrame()
        table.setObjectName("XsTable")
        self.preview_layout = QVBoxLayout(table)
        self.preview_layout.setContentsMargins(0, 0, 0, 0)
        self.preview_layout.setSpacing(0)
        self.preview_layout.addWidget(header_row(PREVIEW_COLUMNS))
        self.preview_rows = QVBoxLayout()
        self.preview_rows.setSpacing(0)
        self.preview_layout.addLayout(self.preview_rows)
        self.preview_more = QLabel("")
        self.preview_more.setObjectName("XsCellMuted")
        self.preview_more.setContentsMargins(10, 6, 10, 6)
        self.preview_layout.addWidget(self.preview_more)
        card.body.addWidget(table)
        return card

    def _build_rules(self) -> XsCard:
        card = XsCard("Sync Rules", "Configure how Excel data is matched, applied and recorded during sync.")
        self.rules_grid = QGridLayout()
        self.rules_grid.setSpacing(10)
        self.rule_tiles = {key: RuleTile(key, text, tip) for key, text, tip in RULES}
        for tile in self.rule_tiles.values():
            tile.toggled.connect(self.set_rule)
        card.body.addLayout(self.rules_grid)
        return card

    def _build_details(self) -> XsCard:
        card = XsCard("Workbook Details")
        self.details = {
            "name": DetailRow("file", "Workbook Name"),
            "location": DetailRow("folder", "Location"),
            "version": DetailRow("layers", "Template Version"),
            "mode": DetailRow("refresh", "Sync Mode"),
            "backup": DetailRow("database", "Last Backup"),
            "status": DetailRow("shield", "File Status"),
        }
        for row in self.details.values():
            card.body.addWidget(row)
        return card

    def _build_health(self) -> XsCard:
        card = XsCard("Template Health")
        self.health_rows = [HealthRow() for _ in range(4)]
        for row in self.health_rows:
            card.body.addWidget(row)
        self.health_issues = QLabel("")
        self.health_issues.setObjectName("XsIssues")
        self.health_issues.setWordWrap(True)
        card.body.addWidget(self.health_issues)
        return card

    def _build_activity(self) -> XsCard:
        card = XsCard("Recent Activity")
        view_all = QPushButton("View All  →")
        view_all.setObjectName("XsButton")
        view_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        view_all.clicked.connect(lambda: ActivityDialog(self.state.activity, self).exec())
        card.header.addWidget(view_all)
        self.activity_layout = QVBoxLayout()
        self.activity_layout.setSpacing(6)
        card.body.addLayout(self.activity_layout)
        return card

    def _build_quick_actions(self) -> XsCard:
        card = XsCard("Quick Actions")
        self.validate_button = QuickButton("Validate Template", "check-circle", primary=True)
        self.validate_button.clicked.connect(self.validate_template)
        self.open_button = QuickButton("Open Workbook", "folder")
        self.open_button.clicked.connect(self.open_workbook)
        self.export_button = QuickButton("Export Backup", "download")
        self.export_button.clicked.connect(self.export_backup)
        for button in (self.validate_button, self.open_button, self.export_button):
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.quick_buttons = ReflowButtons((self.validate_button, self.open_button, self.export_button))
        card.body.addWidget(self.quick_buttons)
        return card

    # ------------------------------------------------------------------ refresh
    def refresh(self, preview: bool = False) -> None:
        """Re-read the workbook health / status; with preview=True also recompute the dry-run preview."""
        path = self.workbook
        self.health = None
        if path is None:
            self.file_status = "Not linked"
            self.plan = None
        elif not path.is_file():
            self.file_status = "Missing"
            self.plan = None
        else:
            self.health = tpl.validate_workbook(path)
            if self.health.errors:
                self.file_status = "Locked" if "locked" in " ".join(self.health.errors).lower() else "Invalid"
            else:
                try:
                    xs.ensure_writable(path)
                    self.file_status = "Healthy" if self.health.ok else "Needs attention"
                except xs.ExcelSyncError:
                    self.file_status = "Locked"
            if preview:
                self.compute_preview()
        self._dirty = False
        self._update_all()

    def compute_preview(self, sheets=None) -> xs.SyncPlan | None:
        if self.workbook is None or not self.workbook.is_file():
            self.plan = None
            return None
        previous = {item.item_key: item.decision for item in (self.plan.items if self.plan else [])}
        try:
            plan = self.engine().preview(sheets or self.selected_sheets())
        except xs.ExcelSyncError as error:
            self.plan = None
            self.show_banner(str(error), "error")
            return None
        for item in plan.items:
            if item.item_key in previous and previous[item.item_key] in item.choices:
                item.decision = previous[item.item_key]
        self.plan = plan
        return plan

    def selected_sheets(self) -> tuple[str, ...]:
        chosen = tuple(sheet for sheet, row in self.sheet_rows.items() if row.check.isChecked()
                       and sheet != "Sync History")
        return chosen or xs.SHEET_ORDER

    def _update_all(self) -> None:
        self._update_stats()
        self._update_sheet_rows()
        self._update_preview()
        self._update_rules()
        self._update_details()
        self._update_health()
        self._update_activity()
        self._update_run_label()

    def _update_stats(self) -> None:
        path = self.workbook
        connected = path is not None and path.is_file()
        tile = self.stats["workbook"]
        tile.badge.set_connected(connected)
        tile.set_values("Connected" if connected else ("Missing" if path else "Not connected"),
                        path.name if path else "Select a workbook")
        linked = sum(1 for sheet in SHEETS if self.health and self.health.sheet_mapped(sheet))
        self.stats["sheets"].set_values(str(linked), f"of {len(SHEETS)} sheets mapped" if connected else "")
        rows = xs.SnapshotStore(self.library.path).count(xs.workbook_key(path)) if path else 0
        self.stats["rows"].set_values(f"{rows:,}", "records matched by ID" if connected else "")
        status = self.state.last_status or "Never"
        self.stats["last"].set_values(status, friendly_time(self.state.last_sync) if self.state.last_sync else "No sync yet")

    def _update_sheet_rows(self) -> None:
        for sheet, row in self.sheet_rows.items():
            if self.health is None:
                mapping, rows = ("Not linked" if self.workbook is None else self.file_status), None
            elif sheet not in self.health.sheets_found:
                mapping, rows = "Not found", None
            elif self.health.missing_columns.get(sheet):
                mapping, rows = "Missing columns", self.health.rows.get(sheet, 0)
            else:
                mapping, rows = "Mapped", self.health.rows.get(sheet, 0)
            row.set_status(mapping, rows, self.state.sheet_synced.get(sheet, ""), mapping in ("Mapped", "Missing columns"))
            row.mapping.setToolTip(", ".join(self.health.missing_columns.get(sheet, [])) if self.health else "")
            row.set_auto(self.state.auto.get(sheet, False))

    @staticmethod
    def plan_summary(plan: xs.SyncPlan | None) -> str:
        if plan is None:
            return "Select a workbook to preview changes."
        parts = []
        counts = plan.counts()
        for action in (xs.UPDATE, xs.ADD_TOOL, xs.ADD_EXCEL, xs.LINK, xs.CONFLICT, xs.MISSING_EXCEL, xs.MISSING_TOOL,
                       xs.DUPLICATE, xs.INVALID):
            if counts.get(action):
                parts.append(f"{counts[action]} {action[0].lower()}{action[1:]}")
        blocked = [f"{sheet} not synced: {reason}" for sheet, reason in plan.blocked.items()]
        if not parts and not blocked:
            return f"Everything is in sync (checked {friendly_time(plan.created_at)})."
        text = " · ".join(parts)
        undecided = len(plan.undecided)
        if undecided:
            text += f" — {undecided} need{'s' if undecided == 1 else ''} your decision"
        if blocked:
            text = (text + "\n" if text else "") + "\n".join(blocked)
        return text

    def _update_preview(self) -> None:
        while self.preview_rows.count():
            widget = self.preview_rows.takeAt(0).widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()
        self.preview_subtitle.setText(self.plan_summary(self.plan) if self.workbook else
                                      "Preview pending changes that will be applied during the next sync.")
        items = self.plan.items if self.plan else []
        for index, item in enumerate(items[:PREVIEW_LIMIT], start=1):
            row = PreviewRow(index, item)
            row.decisionChanged.connect(self.set_decision)
            self.preview_rows.addWidget(row)
        if not items:
            empty = QLabel("No pending changes." if self.plan else "No workbook connected yet — use Select Workbook.")
            empty.setObjectName("XsEmpty")
            empty.setContentsMargins(12, 14, 12, 14)
            self.preview_rows.addWidget(empty)
        hidden = len(items) - PREVIEW_LIMIT
        self.preview_more.setText(f"+ {hidden} more change{'s' if hidden != 1 else ''} — View All Changes" if hidden > 0 else "")
        self.preview_more.setVisible(hidden > 0)
        has_items = bool(items)
        self.apply_button.setVisible(has_items)
        self.discard_button.setVisible(has_items)
        self.view_all_button.setEnabled(has_items)
        if has_items:
            self.apply_button.setText(f"Apply {len(self.plan.pending)} Change{'s' if len(self.plan.pending) != 1 else ''}")

    def _update_rules(self) -> None:
        for key, tile in self.rule_tiles.items():
            tile.set_checked(self.state.rules.get(key, True))

    def _update_details(self) -> None:
        path = self.workbook
        self.details["name"].set_value(path.name if path else "—")
        self.details["location"].set_value(str(path.parent) if path else "—")
        self.details["location"].value.setToolTip(str(path) if path else "")
        self.details["version"].set_value(f"v{self.health.version}" if self.health and self.health.version else
                                          ("Unknown (not created by the tool)" if self.health else "—"))
        auto = [sheet for sheet in xs.SHEET_ORDER if self.state.auto.get(sheet)]
        self.details["mode"].set_value(f"Auto Update ({', '.join(auto)})" if auto else "One-click Manual")
        self.details["backup"].set_value(friendly_time(self.state.last_backup_at) if self.state.last_backup_at else "No backup yet")
        self.details["backup"].value.setToolTip(self.state.last_backup)
        self.details["status"].set_pill(self.file_status)

    def _update_health(self) -> None:
        h = self.health
        if h is None:
            texts = ("Required sheets", "Column order", "Duplicate IDs", "Missing required fields")
            for row, text in zip(self.health_rows, texts):
                row.set_state(None, f"{text}: no workbook" if self.workbook is None else f"{text}: {self.file_status}")
            self.health_issues.setText("")
            return
        if h.errors:
            for row in self.health_rows:
                row.set_state(False, "Can't read the workbook")
            self.health_issues.setText("\n".join(h.errors))
            return
        self.health_rows[0].set_state(h.sheets_ok, "Required sheets found" if h.sheets_ok else
                                      f"Missing sheet(s): {', '.join(h.missing_sheets)}")
        self.health_rows[1].set_state(h.order_ok, "Column order valid" if h.order_ok else "Columns missing or moved")
        self.health_rows[2].set_state(h.duplicates_ok, "Duplicate IDs not found" if h.duplicates_ok else
                                      "Duplicate IDs found")
        self.health_rows[3].set_state(h.missing_required_total == 0, f"Missing required fields: {h.missing_required_total}")
        issues = [line for line in h.issues() if not line.startswith("Extra sheet")] + \
                 [line for line in h.issues() if line.startswith("Extra sheet")]
        self.health_issues.setText("\n".join(f"• {line}" for line in issues))
        self.health_issues.setVisible(bool(issues))

    def _update_activity(self) -> None:
        while self.activity_layout.count():
            widget = self.activity_layout.takeAt(0).widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()
        entries = self.state.activity[:ACTIVITY_LIMIT]
        for entry in entries:
            self.activity_layout.addWidget(ActivityRow(entry))
        if not entries:
            empty = QLabel("No sync activity yet.")
            empty.setObjectName("XsEmpty")
            self.activity_layout.addWidget(empty)

    def _update_run_label(self) -> None:
        pending = self.plan is not None and bool(self.plan.items) and self.plan.items[0].item_key in self.reviewed_keys
        chosen = [sheet for sheet, row in self.sheet_rows.items() if row.check.isChecked() and sheet != "Sync History"]
        label = "Apply Sync" if pending else "Run Sync"
        if chosen and len(chosen) < 3:
            label += f" ({len(chosen)})"
        self.run_button.setText(label)
        self.run_button.setEnabled(self.workbook is not None)

    # ------------------------------------------------------------------ actions: workbook
    def choose_workbook(self) -> None:
        start = str(self.workbook.parent) if self.workbook else str(Path.home() / "Documents")
        path, _ = QFileDialog.getOpenFileName(self, "Select Workbook", start, "Excel workbook (*.xlsx)")
        if path:
            self.set_workbook(path)

    def create_workbook(self) -> None:
        start = str(Path.home() / "Documents" / "Creator_Manager_Pro.xlsx")
        path, _ = QFileDialog.getSaveFileName(self, "Create Workbook from Template", start, "Excel workbook (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            tpl.create_template(path)
        except PermissionError:
            self.show_banner(xs.LOCKED_MESSAGE, "error")
            return
        self.state.log("workbook", f"New workbook created from template ({Path(path).name})")
        self.set_workbook(path)

    def set_workbook(self, path: str | Path) -> None:
        self.state.workbook = str(Path(path))
        self.state.log("workbook", f"Workbook connected ({Path(path).name})")
        self.state.save(self.base_dir)
        self.plan = None
        self.reviewed_keys.clear()
        self._watch()
        self.refresh(preview=True)
        if self.health and not self.health.ok:
            self.show_banner("Template Health found problems — see Template Health.", "warning")
        else:
            self.banner.hide()

    def open_folder(self) -> None:
        folder = self.workbook.parent if self.workbook else xs.backups_dir(self.base_dir)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_workbook(self) -> None:
        if self.workbook and self.workbook.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.workbook)))
        else:
            self.show_banner("No workbook connected — use Select Workbook first.", "warning")

    def validate_template(self) -> tpl.TemplateHealth | None:
        if self.workbook is None:
            self.show_banner("No workbook connected — use Select Workbook first.", "warning")
            return None
        self.refresh(preview=False)
        health = self.health
        if health is None:
            self.show_banner(f"Workbook not found: {self.workbook}", "error")
            return None
        if health.ok:
            text = "Template valid — all 4 sheets and columns found, no duplicate IDs."
            if health.missing_required_total:
                text += f" {health.missing_required_total} row(s) miss required fields."
            self.state.log("validate", "Template validated: OK")
            self.show_banner(text, "success")
        else:
            problems = health.issues()
            self.state.log("error", f"Template validation failed ({len(problems)} issue(s))")
            self.show_banner("Template has problems: " + "; ".join(problems[:4]), "error")
        self.state.save(self.base_dir)
        self._update_activity()
        return health

    def export_backup(self) -> None:
        if self.workbook is None or not self.workbook.is_file():
            self.show_banner("No workbook connected — use Select Workbook first.", "warning")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        start = str(self.workbook.with_name(f"{self.workbook.stem}_backup_{stamp}.xlsx"))
        path, _ = QFileDialog.getSaveFileName(self, "Export Backup", start, "Excel workbook (*.xlsx)")
        if not path:
            return
        try:
            shutil.copy2(self.workbook, path)
        except PermissionError:
            self.show_banner("Couldn't write the backup — the target file is open in another program.", "error")
            return
        except OSError as error:
            self.show_banner(f"Backup failed: {error}", "error")
            return
        now = datetime.now().isoformat(timespec="seconds")
        self.state.last_backup, self.state.last_backup_at = path, now
        self.state.log("backup", f"Backup exported ({Path(path).name})", now)
        self.state.save(self.base_dir)
        self.show_banner(f"Backup saved: {path}", "success")
        self._update_details()
        self._update_activity()

    # ------------------------------------------------------------------ actions: sync
    def set_decision(self, key: str, decision: str) -> None:
        if not self.plan:
            return
        for item in self.plan.items:
            if item.item_key == key:
                item.decision = decision
        self.apply_button.setText(f"Apply {len(self.plan.pending)} Change{'s' if len(self.plan.pending) != 1 else ''}")

    def discard_preview(self) -> None:
        self.reviewed_keys.clear()
        self.plan = None
        self.compute_preview()  # fresh preview with default decisions
        self._update_preview()
        self._update_run_label()
        self.show_banner("Preview reset. Nothing was changed.", "info")

    def show_all_changes(self) -> None:
        if self.plan and self.plan.items:
            ChangesDialog(self.plan, self.set_decision, self).exec()
            self._update_preview()

    def run_sync(self, sheets: tuple[str, ...] | None = None, apply_now: bool = False) -> xs.SyncResult | None:
        """Run Sync: dry-run preview first; apply once the preview was shown (or apply_now from the preview card)."""
        if self.workbook is None:
            self.show_banner("No workbook connected — use Select Workbook first.", "warning")
            return None
        if self._busy:
            return None
        shown = self.plan
        plan = self.compute_preview(sheets)
        if plan is None:
            self._update_all()
            return None
        if shown is not None:  # keep decisions the user picked on the visible preview
            picked = {item.item_key: item.decision for item in shown.items}
            for item in plan.items:
                if item.item_key in picked and picked[item.item_key] in item.choices:
                    item.decision = picked[item.item_key]
        same_as_shown = shown is not None and {i.item_key for i in shown.items} == {i.item_key for i in plan.items} \
            and plan.items and plan.items[0].item_key in self.reviewed_keys
        if not plan.items:
            now = datetime.now().isoformat(timespec="seconds")
            self.state.last_sync, self.state.last_status = now, "Success"
            self.state.last_message = "Everything already in sync"
            for sheet in plan.sheets:
                if sheet not in plan.blocked:
                    self.state.sheet_synced[sheet] = now
            self.state.log("sync", "Sync checked — everything already in sync" +
                           (f" ({len(plan.blocked)} sheet(s) blocked)" if plan.blocked else ""), now)
            self.state.save(self.base_dir)
            self.refresh(preview=False)
            if plan.blocked:
                self.show_banner("Some sheets were not synced: " + " ".join(plan.blocked.values()), "error")
            else:
                self.show_banner("Everything is already in sync.", "success")
            return None
        if not (apply_now or same_as_shown):
            self.reviewed_keys = {item.item_key for item in plan.items}
            self.refresh(preview=False)
            undecided = len(plan.undecided)
            text = f"Review {len(plan.items)} change(s) in Change Preview, then press Apply Sync."
            if undecided:
                text += f" {undecided} item(s) need your decision (Keep Excel / Keep Tool / Skip)."
            self.show_banner(text, "info")
            return None
        return self.apply_plan(plan, interactive=True)

    def apply_plan(self, plan: xs.SyncPlan, interactive: bool = False) -> xs.SyncResult | None:
        deletions = [i for i in plan.items if i.decision in (xs.DELETE_TOOL, xs.DELETE_EXCEL)]
        if interactive and deletions:
            answer = QMessageBox.question(
                self, "Delete records?",
                f"{len(deletions)} record(s) will be deleted ({', '.join(i.record_id for i in deletions[:5])}). "
                "A backup is made first. Continue?")
            if answer != QMessageBox.StandardButton.Yes:
                return None
        self._busy = True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = self.engine().apply(plan)
        except xs.StalePreviewError as error:
            self.compute_preview()
            self.reviewed_keys.clear()
            self._update_all()
            self.show_banner(str(error), "warning")
            return None
        except xs.ExcelSyncError as error:
            self._sync_failed(str(error), interactive)
            return None
        except Exception as error:  # unexpected: report, never crash the app
            self._sync_failed(f"Sync failed: {type(error).__name__}: {error}", interactive)
            return None
        finally:
            QApplication.restoreOverrideCursor()
            self._busy = False
        self.state.record_result(result)
        self.state.save(self.base_dir)
        self.reviewed_keys.clear()
        self._remember_signatures()
        self.refresh(preview=True)
        text = f"Sync {result.sync_id} complete — {result.summary}."
        if result.backup_workbook:
            text += " Backup saved."
        if result.failed:
            text += " Failed: " + "; ".join(f"{i.record_id}: {m}" for i, m in result.failed[:3])
        self.show_banner(text, "error" if result.failed else "success")
        self.syncFinished.emit(result)
        return result

    def _sync_failed(self, message: str, interactive: bool) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.state.last_sync, self.state.last_status, self.state.last_message = now, "Failed", message
        self.state.log("error", message, now)
        self.state.save(self.base_dir)
        self.refresh(preview=False)
        self.show_banner(message, "error")
        if interactive:
            QMessageBox.warning(self, "Excel Sync", message)

    # ------------------------------------------------------------------ settings
    def set_auto(self, sheet: str, on: bool) -> None:
        self.state.auto[sheet] = on
        self.state.log("auto", f"Auto Update {'on' if on else 'off'} for {sheet}")
        self.state.save(self.base_dir)
        self._remember_signatures()
        self._watch()
        self._update_details()
        self._update_activity()

    def set_rule(self, key: str, on: bool) -> None:
        self.state.rules[key] = on
        self.state.save(self.base_dir)
        if self.workbook:
            self.compute_preview()
            self._update_all()

    def _select_all(self, on: bool) -> None:
        for sheet, row in self.sheet_rows.items():
            if row.check.isEnabled():
                row.check.blockSignals(True)
                row.check.setChecked(on)
                row.check.blockSignals(False)
        self._update_run_label()

    def _sheet_menu(self, sheet: str, anchor) -> None:
        menu = QMenu(self)
        menu.addAction(f"Preview {sheet} changes", lambda: self._preview_sheet(sheet))
        menu.addAction("Open workbook in Excel", self.open_workbook)
        menu.addAction("Validate template", self.validate_template)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _preview_sheet(self, sheet: str) -> None:
        if sheet in xs.SHEET_ORDER:
            self.compute_preview((sheet,))
            self._update_all()

    # ------------------------------------------------------------------ auto update
    def _watch(self) -> None:
        files = self.watcher.files()
        if files:
            self.watcher.removePaths(files)
        if self.workbook and self.workbook.is_file():
            self.watcher.addPath(str(self.workbook))
        if any(self.state.auto.get(sheet) for sheet in xs.SHEET_ORDER) and self.library.path.is_file():
            self.watcher.addPath(str(self.library.path))

    def _remember_signatures(self) -> None:
        try:
            self._own_signature = xs.file_signature(self.workbook) if self.workbook and self.workbook.is_file() else ""
        except xs.ExcelSyncError:
            self._own_signature = ""
        self._tool_signature = xs.tool_signature(self.creators, self.library)

    def _file_changed(self, path: str) -> None:
        if path not in self.watcher.files() and Path(path).is_file():
            self.watcher.addPath(path)  # editors replace the file: watch the new one
        self.debounce.start()

    def auto_check(self) -> xs.SyncResult | None:
        """Debounced reaction to a workbook / database change. Applies only safe, decided changes."""
        if self.workbook is None or self._busy:
            return None
        if not self.workbook.is_file():
            self.refresh()
            return None
        self._watch()
        try:
            signature = xs.file_signature(self.workbook)
        except xs.ExcelSyncError:
            self.file_status = "Locked"
            self._update_details()
            QTimer.singleShot(3000, self.debounce.start)
            return None
        tool_sig = xs.tool_signature(self.creators, self.library)
        if signature == self._own_signature and tool_sig == self._tool_signature:
            return None
        self._own_signature, self._tool_signature = signature, tool_sig
        auto = [sheet for sheet in xs.SHEET_ORDER if self.state.auto.get(sheet)]
        if not auto:
            if self.isVisible() or not self._dirty:
                self.refresh(preview=True)
            else:
                self._dirty = True
            return None
        try:
            plan = self.engine().preview(xs.SHEET_ORDER)
        except xs.ExcelSyncError as error:
            self.state.log("error", f"Auto Update: {error}")
            self.state.save(self.base_dir)
            self.show_banner(f"Auto Update: {error}", "error")
            self.refresh(preview=False)
            return None
        self.plan = plan
        part = xs.sub_plan(plan, auto)
        review = xs.needs_review(part.items)
        safe = [item for item in part.items if all(item is not other for other in review)]
        if review:
            self.reviewed_keys = {item.item_key for item in plan.items}
        if not safe:
            if review:
                self.state.log("auto", f"Auto Update waiting — {len(review)} item(s) need your decision")
                self.state.save(self.base_dir)
                self.show_banner(f"Auto Update found {len(review)} item(s) that need your decision "
                                 "(conflicts / missing rows). Review them in Change Preview.", "warning")
            self.refresh(preview=False)
            return None
        for item in review:  # never decided automatically: left exactly as they are
            item.decision = xs.SKIP
            item.quiet = True
        result = self.apply_plan(part)
        if result:
            text = f"Auto Update synced {', '.join(part.sheets)} ({len(safe)} change{'s' if len(safe) != 1 else ''})"
            self.state.log("auto", text, result.finished_at)
            self.state.save(self.base_dir)
            self._update_activity()
            if review:
                self.show_banner(f"{text}. {len(review)} item(s) still need your decision in Change Preview.", "warning")
        return result

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty or self.workbook:
            self.refresh(preview=True)

    # ------------------------------------------------------------------ layout
    def _apply_layout(self, width: int) -> None:
        width = ui_scale.design_width(width)  # v1.34.0: breakpoints in design px (the UI may be scaled)
        wide = width >= 1300
        main_width = width * (0.64 if wide else 1.0)
        stats_columns = 4 if main_width >= 900 else 2
        rule_columns = 5 if main_width >= 1000 else 3
        mode = f"{wide}-{stats_columns}-{rule_columns}"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        for index, tile in enumerate(self.stats.values()):
            self.stats_grid.addWidget(tile, index // stats_columns, index % stats_columns)
        for index, tile in enumerate(self.rule_tiles.values()):
            self.rules_grid.addWidget(tile, index // rule_columns, index % rule_columns)
        for layout in (self.left, self.right):
            while layout.count():
                layout.takeAt(0)
        while self.body.count():
            self.body.takeAt(0)
        left_widgets = (self.stats_widget, self.sheet_card, self.preview_card, self.rules_card)
        right_widgets = (self.details_card, self.health_card, self.activity_card, self.quick_card)
        if wide:
            for widget in left_widgets:
                self.left.addWidget(widget)
            self.left.addStretch()
            for widget in right_widgets:
                self.right.addWidget(widget)
            self.right.addStretch()
            self.body.addLayout(self.left, 0, 0)
            self.body.addLayout(self.right, 0, 1)
            self.body.setColumnStretch(0, 64)
            self.body.setColumnStretch(1, 36)
            for widget in right_widgets:
                widget.setMaximumWidth(600)
                widget.setMinimumWidth(390)
        else:
            for widget in (self.stats_widget, self.details_card, self.sheet_card, self.preview_card,
                           self.health_card, self.rules_card, self.activity_card, self.quick_card):
                self.left.addWidget(widget)
            for widget in right_widgets:
                widget.setMaximumWidth(16777215)
                widget.setMinimumWidth(0)
            self.body.addLayout(self.left, 0, 0)
            self.body.setColumnStretch(0, 1)
            self.body.setColumnStretch(1, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(event.size().width())

    def minimumSizeHint(self) -> QSize:
        return QSize(700, super().minimumSizeHint().height())

class ExcelSyncScrollArea(QScrollArea):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ExcelSyncScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page = ExcelSyncPage()
        self.setWidget(self.page)
