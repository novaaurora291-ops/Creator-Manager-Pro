"""Video Manager > Import Excel dialog (v1.19.0).

Shows the detected column mapping (editable), a preview of every row with parsed values, and a creator
dropdown per row. Rows whose creator matched a saved creator exactly are ready; rows with no creator or an
unclear match must get one from the dropdown (or "Set for all unmatched") before Import is enabled.
Logic lives in ``app/services/video_import.py``.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.pages.creator_dialog import CreatorComboBox
from app.services import video_import as vi
from app.widgets.common import Pill
from app.widgets.niche_fields import AccentCheckBox

NOT_MAPPED = "— Not mapped —"
SELECT_CREATOR = "Select creator…"
MAPPING_FIELDS = ("title", "url", "views", "likes", "status", "upload_status", "creator", "platform")
STATUS_PILLS = {
    "Pending": ("#FFF4DF", "#A77A38"), "Downloading": ("#E1F4FD", "#3486A0"),
    "Downloaded": ("#E7FBD2", "#5A7F35"), "Failed": ("#FFE6E4", "#B5544E"),
    "Scheduled": ("#E1F4FD", "#3486A0"), "Uploaded": ("#E7FBD2", "#5A7F35"),
}
STATE_PILLS = {
    "Ready": ("#E7FBD2", "#4E7A26"),
    "Choose creator": ("#FFF4DF", "#A77A38"),
    "Check creator": ("#FFF4DF", "#A77A38"),
    "Already saved": ("#EFEFEA", "#6A6A62"),
    "Duplicate in file": ("#EFEFEA", "#6A6A62"),
    "Missing title": ("#FFE6E4", "#B5544E"),
    "Missing URL": ("#FFE6E4", "#B5544E"),
    "Skipped": ("#EFEFEA", "#6A6A62"),
}
SHORT_PLATFORM = {"Instagram": "IG", "TikTok": "TikTok", "YouTube": "YT", "Facebook": "FB"}
COLUMNS = ("", "#", "Title", "Video URL", "Views", "Likes", "Status", "Creator", "Result")


class VideoImportDialog(QDialog):
    def __init__(self, path: str | Path, creators: list[vi.CreatorOption], existing_urls: set[str] | None = None,
                 parent: QWidget | None = None, sheet: vi.Sheet | None = None):
        super().__init__(parent)
        self.setObjectName("VideoImportDialog")
        self.setWindowTitle("Import Videos from Excel")
        self.setModal(True)
        self.resize(1180, 760)
        self.setMinimumSize(900, 600)
        self.path = Path(path)
        self.options = sorted(creators, key=lambda option: option.username.lower())
        self.existing_urls = set(existing_urls or ())
        self.sheet = sheet or vi.read_sheet(self.path)
        self.mapping = vi.detect_mapping(self.sheet.headers, self.sheet.rows)
        self.auto_mapping = dict(self.mapping)
        self.rows: list[vi.ImportRow] = []
        self.records = []
        self._building = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 20)
        outer.setSpacing(14)
        outer.addLayout(self._build_header())
        outer.addWidget(self._build_mapping_card())
        outer.addWidget(self._build_preview_card(), stretch=1)
        outer.addWidget(self._build_footer())
        self.rebuild_rows()

    # ------------------------------------------------------------------ layout
    def _build_header(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(3)
        title = QLabel("Import Videos from Excel")
        title.setObjectName("VideoImportTitle")
        text.addWidget(title)
        self.file_label = QLabel()
        self.file_label.setObjectName("VideoImportFile")
        text.addWidget(self.file_label)
        layout.addLayout(text, stretch=1)
        if len(self.sheet.sheet_names) > 1:
            sheet_label = QLabel("Sheet")
            sheet_label.setObjectName("VideoImportFieldLabel")
            layout.addWidget(sheet_label, alignment=Qt.AlignmentFlag.AlignVCenter)
            self.sheet_combo = CreatorComboBox()
            self.sheet_combo.setObjectName("VideoImportCombo")
            self.sheet_combo.addItems(self.sheet.sheet_names)
            self.sheet_combo.setCurrentText(self.sheet.sheet_name)
            self.sheet_combo.setFixedSize(190, 36)
            self.sheet_combo.currentTextChanged.connect(self.change_sheet)
            layout.addWidget(self.sheet_combo, alignment=Qt.AlignmentFlag.AlignVCenter)
        else:
            self.sheet_combo = None
        return layout

    def _build_mapping_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("VideoImportCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)
        head = QHBoxLayout()
        title = QLabel("Column Mapping")
        title.setObjectName("VideoImportCardTitle")
        head.addWidget(title)
        hint = QLabel("Detected from headers and sample values. Change any field if it is wrong.")
        hint.setObjectName("VideoImportHint")
        head.addWidget(hint)
        head.addStretch()
        reset = QPushButton("Reset to detected")
        reset.setObjectName("VideoImportLinkButton")
        reset.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset.clicked.connect(self.reset_mapping)
        head.addWidget(reset)
        layout.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self.mapping_combos: dict[str, QComboBox] = {}
        self.mapping_badges: dict[str, QLabel] = {}
        for position, key in enumerate(MAPPING_FIELDS):
            row, column = divmod(position, 4)
            cell = QWidget()
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(4)
            label_row = QHBoxLayout()
            label_row.setSpacing(6)
            required = " *" if key in vi.REQUIRED_FIELDS else ""
            label = QLabel(vi.FIELD_LABELS[key] + required)
            label.setObjectName("VideoImportFieldLabel")
            label_row.addWidget(label)
            badge = QLabel()
            badge.setObjectName("VideoImportBadge")
            label_row.addWidget(badge)
            label_row.addStretch()
            cell_layout.addLayout(label_row)
            combo = CreatorComboBox()
            combo.setObjectName("VideoImportCombo")
            combo.setFixedHeight(34)
            combo.addItem(NOT_MAPPED, None)
            for index, header in enumerate(self.sheet.headers):
                combo.addItem(header, index)
            combo.currentIndexChanged.connect(lambda _=0, name=key: self.change_mapping(name))
            cell_layout.addWidget(combo)
            grid.addWidget(cell, row, column)
            self.mapping_combos[key] = combo
            self.mapping_badges[key] = badge
        for column in range(4):
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)
        self._sync_mapping_combos()
        return card

    def _build_preview_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("VideoImportCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel("Preview")
        title.setObjectName("VideoImportCardTitle")
        head.addWidget(title)
        self.count_label = QLabel()
        self.count_label.setObjectName("VideoImportHint")
        head.addWidget(self.count_label)
        head.addStretch()
        bulk_label = QLabel("Creator for unmatched rows")
        bulk_label.setObjectName("VideoImportFieldLabel")
        head.addWidget(bulk_label)
        self.bulk_creator = self._creator_combo(None)
        self.bulk_creator.setFixedSize(210, 34)
        head.addWidget(self.bulk_creator)
        self.bulk_apply = QPushButton("Apply")
        self.bulk_apply.setObjectName("SecondaryButton")
        self.bulk_apply.setFixedHeight(34)
        self.bulk_apply.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.bulk_apply.clicked.connect(self.apply_bulk_creator)
        head.addWidget(self.bulk_apply)
        layout.addLayout(head)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setObjectName("VideoImportTable")
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        widths = (38, 40, 0, 220, 70, 70, 120, 230, 132)
        for column, width in enumerate(widths):
            if width:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(column, width)
            else:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, stretch=1)
        self.empty_label = QLabel("No video rows found. Map the Title and Video URL columns.")
        self.empty_label.setObjectName("VideoImportHint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_label)
        return card

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.summary_label = QLabel()
        self.summary_label.setObjectName("VideoImportSummary")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label, stretch=1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("LinkCancelButton")
        cancel.setFixedSize(110, 42)
        cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)
        self.import_button = QPushButton("Import")
        self.import_button.setObjectName("LinkSelectedButton")
        self.import_button.setFixedHeight(42)
        self.import_button.setMinimumWidth(170)
        self.import_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.import_button.clicked.connect(self.accept)
        layout.addWidget(self.import_button)
        return footer

    def _creator_combo(self, current: vi.CreatorOption | None, suggestions=()) -> QComboBox:
        combo = CreatorComboBox()
        combo.setObjectName("VideoImportCreatorCombo")
        combo.addItem(SELECT_CREATOR, None)
        listed = []
        for option in suggestions:
            listed.append(option)
            combo.addItem(f"{option.username} ({SHORT_PLATFORM.get(option.platform, option.platform)}) · suggested", option)
        for option in self.options:
            if option not in listed:
                combo.addItem(f"{option.username} ({SHORT_PLATFORM.get(option.platform, option.platform)})", option)
        if current is not None:
            for index in range(combo.count()):
                if combo.itemData(index) == current:
                    combo.setCurrentIndex(index)
                    break
        return combo

    # ------------------------------------------------------------------ mapping
    def _sync_mapping_combos(self) -> None:
        for key, combo in self.mapping_combos.items():
            combo.blockSignals(True)
            target = self.mapping.get(key)
            combo.setCurrentIndex(0 if target is None else target + 1)
            combo.blockSignals(False)
            badge = self.mapping_badges[key]
            if target is None:
                text, state = ("Required" if key in vi.REQUIRED_FIELDS else "Not found"), "missing"
            elif self.auto_mapping.get(key) == target:
                text, state = "Auto", "auto"
            else:
                text, state = "Manual", "manual"
            badge.setText(text)
            badge.setProperty("state", state)
            badge.style().unpolish(badge)
            badge.style().polish(badge)

    def change_mapping(self, key: str) -> None:
        target = self.mapping_combos[key].currentData()
        if target is not None:
            for other, index in self.mapping.items():
                if other != key and index == target:
                    self.mapping[other] = None  # a column feeds one field only
        self.mapping[key] = target
        self._sync_mapping_combos()
        self.rebuild_rows()

    def reset_mapping(self) -> None:
        self.mapping = dict(self.auto_mapping)
        self._sync_mapping_combos()
        self.rebuild_rows()

    def change_sheet(self, name: str) -> None:
        self.sheet = vi.read_sheet(self.path, name)
        self.mapping = vi.detect_mapping(self.sheet.headers, self.sheet.rows)
        self.auto_mapping = dict(self.mapping)
        for combo in self.mapping_combos.values():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(NOT_MAPPED, None)
            for index, header in enumerate(self.sheet.headers):
                combo.addItem(header, index)
            combo.blockSignals(False)
        self.rows = []
        self._sync_mapping_combos()
        self.rebuild_rows()

    # ------------------------------------------------------------------ rows
    def rebuild_rows(self) -> None:
        previous = {row.index: row for row in self.rows}
        self.rows = vi.build_rows(self.sheet, self.mapping, self.options, self.existing_urls, previous)
        self._fill_table()
        self.refresh_summary()

    def _row_state(self, row: vi.ImportRow) -> str:
        if row.problem:
            return row.problem
        if not row.include:
            return "Skipped"
        if row.creator is None:
            return "Check creator" if row.match.state == "unclear" else "Choose creator"
        return "Ready"

    def _fill_table(self) -> None:
        self._building = True
        self.table.setRowCount(len(self.rows))
        self.creator_combos: list[QComboBox] = []
        self.state_cells: list[QLabel] = []
        for position, row in enumerate(self.rows):
            check = AccentCheckBox()
            check.setObjectName("FilterCheckBox")
            check.setChecked(row.include and not row.problem)
            check.setEnabled(not row.problem)
            check.toggled.connect(lambda checked, p=position: self.set_include(p, checked))
            self.table.setCellWidget(position, 0, self._centered(check))
            number = QTableWidgetItem(str(row.index + 1))
            number.setForeground(Qt.GlobalColor.darkGray)
            self.table.setItem(position, 1, number)
            title = QTableWidgetItem(row.title or "—")
            title.setToolTip(row.title)
            self.table.setItem(position, 2, title)
            url = QTableWidgetItem(row.url.replace("https://", "").replace("www.", "") or "—")
            url.setToolTip(row.url)
            url.setForeground(Qt.GlobalColor.darkGreen)
            self.table.setItem(position, 3, url)
            for column, value in ((4, row.views), (5, row.likes)):
                item = QTableWidgetItem(vi.format_count(value) or "—")
                item.setToolTip("" if value is None else f"{value:,}")
                self.table.setItem(position, column, item)
            status = QWidget()
            status_layout = QHBoxLayout(status)
            status_layout.setContentsMargins(0, 0, 0, 0)
            status_layout.setSpacing(4)
            shown = row.upload_status if row.upload_status != "Pending" else row.download_status  # Uploaded implies downloaded
            pill = Pill(shown, *STATUS_PILLS[shown])
            pill.setToolTip(f"Download: {row.download_status} · Upload: {row.upload_status}")
            status_layout.addWidget(pill)
            status_layout.addStretch()
            self.table.setCellWidget(position, 6, status)
            combo = self._creator_combo(row.creator, row.match.suggestions)
            combo.setFixedHeight(32)
            combo.setEnabled(not row.problem)
            if row.creator_text:
                combo.setToolTip(f"In file: {row.creator_text}")
            combo.currentIndexChanged.connect(lambda _=0, p=position: self.set_creator(p))
            self.table.setCellWidget(position, 7, self._padded(combo))
            self.creator_combos.append(combo)
            state_pill = Pill("")
            state_pill.setObjectName("VideoImportState")
            host = QWidget()
            host_layout = QHBoxLayout(host)
            host_layout.setContentsMargins(0, 0, 0, 0)
            host_layout.addWidget(state_pill)
            host_layout.addStretch()
            self.table.setCellWidget(position, 8, host)
            self.state_cells.append(state_pill)
            self._set_state_pill(position)
        self.table.setVisible(bool(self.rows))
        self.empty_label.setVisible(not self.rows)
        self._building = False

    @staticmethod
    def _centered(widget: QWidget) -> QWidget:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        return host

    @staticmethod
    def _padded(widget: QWidget) -> QWidget:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(2, 0, 8, 0)
        layout.addWidget(widget)
        return host

    def _set_state_pill(self, position: int) -> None:
        """Update the row's one Result pill in place (no new widget, so nothing stacks on top)."""
        state = self._row_state(self.rows[position])
        background, color = STATE_PILLS.get(state, ("#EFEFEA", "#6A6A62"))
        pill = self.state_cells[position]
        pill.setText(state)
        pill.setStyleSheet(f"background: {background}; color: {color}; border-radius: 7px; "
                           "padding: 3px 9px; font-size: 11px; font-weight: 500;")
        pill.adjustSize()

    def set_include(self, position: int, checked: bool) -> None:
        self.rows[position].include = checked
        self._set_state_pill(position)
        self.refresh_summary()

    def set_creator(self, position: int) -> None:
        if self._building:
            return
        self.rows[position].creator = self.creator_combos[position].currentData()
        self._set_state_pill(position)
        self.refresh_summary()

    def apply_bulk_creator(self) -> None:
        option = self.bulk_creator.currentData()
        if option is None:
            return
        for position, row in enumerate(self.rows):
            if row.needs_creator:
                combo = self.creator_combos[position]
                for index in range(combo.count()):
                    if combo.itemData(index) == option:
                        combo.setCurrentIndex(index)  # set_creator() updates the row
                        break

    # ------------------------------------------------------------------ summary / accept
    def refresh_summary(self) -> None:
        counts = vi.summary(self.rows)
        name = self.path.name
        sheet = f" · sheet {self.sheet.sheet_name}" if self.sheet.sheet_name and self.sheet.sheet_name != self.path.stem else ""
        more = f" (first {vi.PREVIEW_LIMIT})" if self.sheet.truncated else ""
        self.file_label.setText(f"{name}{sheet} · {counts['total']} rows{more}")
        self.count_label.setText(f"{counts['total']} rows")
        parts = [f"{counts['ready']} ready"]
        if counts["needs_creator"]:
            parts.append(f"{counts['needs_creator']} need a creator")
        if counts["duplicates"]:
            parts.append(f"{counts['duplicates']} duplicate")
        other = counts["skipped"] - counts["duplicates"]
        if other:
            parts.append(f"{other} skipped")
        missing = [vi.FIELD_LABELS[key] for key in vi.REQUIRED_FIELDS if self.mapping.get(key) is None]
        if missing:
            parts.append("map " + " and ".join(missing) + " first")
        elif counts["needs_creator"]:
            parts.append("choose a creator for those rows or untick them")
        self.summary_label.setText(" · ".join(parts))
        ok = counts["ready"] > 0 and counts["needs_creator"] == 0 and not missing
        self.import_button.setEnabled(ok)
        self.import_button.setText(f"Import {counts['ready']} Video{'s' if counts['ready'] != 1 else ''}")
        self.bulk_apply.setEnabled(counts["needs_creator"] > 0)
        self.bulk_creator.setEnabled(counts["needs_creator"] > 0)

    def ready_rows(self) -> list[vi.ImportRow]:
        return [row for row in self.rows if row.ready]

    def accept(self) -> None:
        if not self.import_button.isEnabled():
            return
        super().accept()
