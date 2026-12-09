"""Video Manager > Import Excel dialog (v1.19.0, redesigned in v1.21.0 to the owner's mockup).

Layout (v1.21.0)::

    Import Videos from Excel                                                  [x]
    [X] file.xlsx | Sheet: [My Videos v]   688 rows                    [Change File]
    +-- Column Mapping ----- Reset --+-- Video Preview ------- Assign unmatched: [..v] --+
    | Title      [Title v]           | (All 7) (Ready 3) (Needs creator 3) (Duplicate 1) |
    | Video URL  [URL v]             | [ ] Video            Views Likes Status Creator Result
    | ...                            | [x] Funny moment...  3M    11.7K  ...   [@ali v] Ready
    | > Optional fields (2)          |                                                   |
    +--------------------------------+---------------------------------------------------+
    3 of 7 selected · 3 ready · ...                              [Cancel] [Import 3 Videos]

* Mapping: one combo per field (editable); "Auto" / "Manual" / "Required" badge per field; Reset = detection.
* Rows whose creator matched a saved creator (Profile + Platform) are ticked and Ready. Rows without a creator start
  unticked ("Needs creator"); picking a creator in the row (or "Assign unmatched") ticks them.
* Duplicates (URL already in the library, or repeated in the file) are marked "Duplicate" and never imported.
* v1.22.0: "Assign unmatched" is a searchable picker (``app/widgets/creator_picker.py``): search name or @username,
  avatar + platform badge per creator, Up / Down / Enter / Esc; the choice is kept by saved creator ID.

Logic lives in ``app/services/video_import.py``; styles in ``app/styles/video_import.qss`` (scoped to this dialog).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.pages.creator_dialog import CreatorComboBox
from app.widgets.creator_picker import CreatorPicker
from app.resources.icons import icon, pixmap
from app.services import video_import as vi
from app.widgets.common import Pill
from app.widgets.niche_fields import AccentCheckBox

NOT_MAPPED = "— Not mapped —"
SELECT_CREATOR = "Choose creator"
ASSIGN_PLACEHOLDER = "Select creator…"
MAPPING_FIELDS = (*vi.CORE_FIELDS, *vi.OPTIONAL_FIELDS)
STATUS_PILLS = {
    "Pending": ("#FFF4DF", "#A77A38"), "Downloading": ("#E1F4FD", "#3486A0"),
    "Downloaded": ("#E7FBD2", "#5A7F35"), "Failed": ("#FFE6E4", "#B5544E"),
    "Scheduled": ("#E1F4FD", "#3486A0"), "Uploaded": ("#E7FBD2", "#5A7F35"),
}
STATE_PILLS = {
    "Ready": ("#E7FBD2", "#4E7A26"),
    "Needs creator": ("#FFF1DC", "#A2682B"),
    "Duplicate": ("#EFEFEA", "#5F5F58"),
    "Missing title": ("#FFE6E4", "#B5544E"),
    "Missing URL": ("#FFE6E4", "#B5544E"),
    "Skipped": ("#F4F4EF", "#8A8A80"),
}
SHORT_PLATFORM = {"Instagram": "IG", "TikTok": "TikTok", "YouTube": "YT", "Facebook": "FB"}
PLATFORM_ICONS = {
    "Instagram": ("instagram", "#D6336C"), "TikTok": ("tiktok", "#111111"),
    "YouTube": ("youtube", "#E62117"), "Facebook": ("facebook", "#1877F2"),
}
COLUMNS = ("", "Video", "Views", "Likes", "Video Status", "Creator", "Result")
COLUMN_WIDTHS = (46, 0, 64, 60, 110, 236, 116)   # 0 = stretch
FILTERS = (("all", "All"), ("ready", "Ready"), ("needs", "Needs creator"), ("duplicate", "Duplicate"))
EAGER_ROWS = 60          # files up to this size build every row's widgets at once; bigger ones build rows as they scroll in
STYLE_PATH = Path(__file__).resolve().parents[1] / "styles" / "video_import.qss"


def _style_sheet() -> str:
    try:
        return STYLE_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


class ElidedLabel(QLabel):
    """One-line label that ends in "…" when narrower than its text (full text in the tooltip)."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(10)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.setFont(self.font())
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.end()


class VideoImportDialog(QDialog):
    def __init__(self, path: str | Path, creators: list[vi.CreatorOption], existing_urls: set[str] | None = None,
                 parent: QWidget | None = None, sheet: vi.Sheet | None = None):
        super().__init__(parent)
        self.setObjectName("VideoImportDialog")
        self.setWindowTitle("Import Videos from Excel")
        self.setModal(True)
        self.setStyleSheet(_style_sheet())
        self.resize(1320, 820)
        self.setMinimumSize(980, 620)
        self.path = Path(path)
        self.options = sorted(creators, key=lambda option: option.username.lower())
        self.existing_urls = set(existing_urls or ())
        self.sheet = sheet or vi.read_sheet(self.path)
        self.mapping = vi.detect_mapping(self.sheet.headers, self.sheet.rows)
        self.auto_mapping = dict(self.mapping)
        self.rows: list[vi.ImportRow] = []
        self.records = []
        self.creator_combos: list[QComboBox | None] = []
        self.checks: list[AccentCheckBox | None] = []
        self.state_cells: list[QLabel | None] = []
        self.filter_key = "all"
        self._building = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 22)
        outer.setSpacing(16)
        outer.addLayout(self._build_header())
        outer.addWidget(self._build_file_bar())
        body = QFrame()
        body.setObjectName("VideoImportBody")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        body_layout.addWidget(self._build_mapping_panel())
        divider = QFrame()
        divider.setObjectName("VideoImportVLine")
        divider.setFixedWidth(1)
        body_layout.addWidget(divider)
        body_layout.addWidget(self._build_preview_panel(), stretch=1)
        outer.addWidget(body, stretch=1)
        outer.addWidget(self._build_footer())
        self.rebuild_rows()

    # ------------------------------------------------------------------ layout
    def _build_header(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(12)
        title = QLabel("Import Videos from Excel")
        title.setObjectName("VideoImportTitle")
        layout.addWidget(title)
        layout.addStretch()
        close = QPushButton()
        close.setObjectName("VideoImportClose")
        close.setIcon(icon("close", "#2A2A25", 20))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(36, 36)
        close.setToolTip("Close")
        close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        return layout

    def _build_file_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("VideoImportFileBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(12)
        badge = QLabel("X")
        badge.setObjectName("VideoImportExcelBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(32, 32)
        layout.addWidget(badge)
        self.file_name_label = QLabel()
        self.file_name_label.setObjectName("VideoImportFileName")
        layout.addWidget(self.file_name_label)
        line = QFrame()
        line.setObjectName("VideoImportVLine")
        line.setFixedSize(1, 26)
        layout.addWidget(line)
        sheet_label = QLabel("Sheet:")
        sheet_label.setObjectName("VideoImportFieldLabel")
        layout.addWidget(sheet_label)
        self.sheet_combo = CreatorComboBox()
        self.sheet_combo.setObjectName("VideoImportCombo")
        self.sheet_combo.setFixedSize(230, 36)
        self.sheet_combo.currentTextChanged.connect(self._sheet_picked)
        layout.addWidget(self.sheet_combo)
        self.file_label = QLabel()
        self.file_label.setObjectName("VideoImportHint")
        layout.addWidget(self.file_label)
        layout.addStretch()
        change = QPushButton("  Change File")
        change.setObjectName("VideoImportOutlineButton")
        change.setIcon(icon("folder", "#1A1A17", 17))
        change.setFixedHeight(36)
        change.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        change.clicked.connect(self.change_file)
        layout.addWidget(change)
        self._fill_sheet_combo()
        return bar

    def _fill_sheet_combo(self) -> None:
        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        self.sheet_combo.addItems(self.sheet.sheet_names or [self.sheet.sheet_name or self.path.stem])
        self.sheet_combo.setCurrentText(self.sheet.sheet_name)
        self.sheet_combo.setToolTip("" if len(self.sheet.sheet_names) > 1 else "This file has one sheet")
        self.sheet_combo.blockSignals(False)
        self.file_name_label.setText(self.path.name)
        self.file_name_label.setToolTip(str(self.path))

    def _mapping_row(self, grid: QGridLayout, row: int, key: str) -> None:
        text = QVBoxLayout()
        text.setSpacing(2)
        required = " *" if key in vi.REQUIRED_FIELDS else ""
        label = QLabel(vi.FIELD_LABELS[key] + required)
        label.setObjectName("VideoImportMapLabel")
        text.addWidget(label)
        badge = QLabel()
        badge.setObjectName("VideoImportBadge")
        text.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)
        grid.addLayout(text, row, 0)
        combo = CreatorComboBox()
        combo.setObjectName("VideoImportCombo")
        combo.setFixedHeight(36)
        combo.setMinimumWidth(150)
        combo.currentIndexChanged.connect(lambda _=0, name=key: self.change_mapping(name))
        grid.addWidget(combo, row, 1)
        self.mapping_combos[key] = combo
        self.mapping_badges[key] = badge

    def _build_mapping_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("VideoImportMapPanel")
        panel.setFixedWidth(318)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        head = QHBoxLayout()
        title = QLabel("Column Mapping")
        title.setObjectName("VideoImportCardTitle")
        head.addWidget(title)
        head.addStretch()
        reset = QPushButton(" Reset")
        reset.setObjectName("VideoImportLinkButton")
        reset.setIcon(icon("refresh", "#5A9A1E", 15))
        reset.setToolTip("Back to the detected columns")
        reset.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset.clicked.connect(self.reset_mapping)
        head.addWidget(reset)
        layout.addLayout(head)
        hint = QLabel("Detected from your headers and sample values. Change any field if it is wrong.")
        hint.setObjectName("VideoImportHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.mapping_combos: dict[str, QComboBox] = {}
        self.mapping_badges: dict[str, QLabel] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        for row, key in enumerate(vi.CORE_FIELDS):
            self._mapping_row(grid, row, key)
        layout.addLayout(grid)
        line = QFrame()
        line.setObjectName("VideoImportHLine")
        line.setFixedHeight(1)
        layout.addWidget(line)

        self.optional_toggle = QPushButton(f"  Optional fields ({len(vi.OPTIONAL_FIELDS)})")
        self.optional_toggle.setObjectName("VideoImportOptionalToggle")
        self.optional_toggle.setCheckable(True)
        self.optional_toggle.setFixedHeight(40)
        self.optional_toggle.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.optional_toggle.toggled.connect(self._toggle_optional)
        layout.addWidget(self.optional_toggle)
        self.optional_box = QWidget()
        optional_grid = QGridLayout(self.optional_box)
        optional_grid.setContentsMargins(0, 2, 0, 0)
        optional_grid.setHorizontalSpacing(12)
        optional_grid.setVerticalSpacing(12)
        optional_grid.setColumnStretch(1, 1)
        for row, key in enumerate(vi.OPTIONAL_FIELDS):
            self._mapping_row(optional_grid, row, key)
        layout.addWidget(self.optional_box)
        layout.addStretch()
        self.ignored_label = QLabel()
        self.ignored_label.setObjectName("VideoImportHint")
        self.ignored_label.setWordWrap(True)
        layout.addWidget(self.ignored_label)
        self._fill_mapping_combos()
        # open the optional fields when the file actually has one of them
        self.optional_toggle.setChecked(any(self.mapping.get(key) is not None for key in vi.OPTIONAL_FIELDS))
        self._toggle_optional(self.optional_toggle.isChecked())
        return panel

    def _toggle_optional(self, opened: bool) -> None:
        self.optional_box.setVisible(opened)
        self.optional_toggle.setIcon(icon("chevron-down" if opened else "chevron-right", "#1A1A17", 16))

    def _build_preview_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("VideoImportPreviewPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(22, 18, 20, 14)
        layout.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel("Video Preview")
        title.setObjectName("VideoImportCardTitle")
        head.addWidget(title)
        head.addStretch()
        bulk_label = QLabel("Assign unmatched:")
        bulk_label.setObjectName("VideoImportFieldLabel")
        head.addWidget(bulk_label)
        self.bulk_creator = CreatorPicker(self.options, ASSIGN_PLACEHOLDER)   # v1.22.0 searchable picker
        self.bulk_creator.setFixedSize(250, 36)
        self.bulk_creator.setToolTip("Give every row that has no creator yet this creator (and tick it)")
        self.bulk_creator.currentIndexChanged.connect(lambda _=0: self.apply_bulk_creator())
        self.bulk_creator.activated.connect(lambda _=0: self.apply_bulk_creator())   # same creator picked again
        head.addWidget(self.bulk_creator)
        layout.addLayout(head)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_chips: dict[str, QPushButton] = {}
        for key, _label in FILTERS:
            chip = QPushButton()
            chip.setObjectName("VideoImportChip")
            chip.setCheckable(True)
            chip.setFixedHeight(32)
            chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chip.clicked.connect(lambda _=False, name=key: self.set_filter(name))
            self.filter_group.addButton(chip)
            chips.addWidget(chip)
            self.filter_chips[key] = chip
        self.filter_chips["all"].setChecked(True)
        chips.addStretch()
        layout.addLayout(chips)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setObjectName("VideoImportTable")
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(54)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setFixedHeight(40)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column, width in enumerate(COLUMN_WIDTHS):
            if width:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(column, width)
            else:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        self.select_all = AccentCheckBox(header)
        self.select_all.setObjectName("FilterCheckBox")
        self.select_all.setToolTip("Tick / untick every row that can be imported")
        self.select_all.clicked.connect(self.toggle_all)
        header.sectionResized.connect(lambda *_: self._place_select_all())
        header.geometriesChanged.connect(self._place_select_all)
        self.table.verticalScrollBar().valueChanged.connect(lambda _=0: self._build_visible())
        layout.addWidget(self.table, stretch=1)
        self.empty_label = QLabel("No video rows found. Map the Title and Video URL columns.")
        self.empty_label.setObjectName("VideoImportHint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_label)
        return panel

    def _place_select_all(self) -> None:
        header = self.table.horizontalHeader()
        size = self.select_all.sizeHint()
        x = header.sectionViewportPosition(0) + (header.sectionSize(0) - size.width()) // 2
        self.select_all.setGeometry(x, (header.height() - size.height()) // 2, size.width(), size.height())

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        self._place_select_all()
        self._build_visible()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._build_visible()

    def _build_footer(self) -> QWidget:
        footer = QFrame()
        footer.setObjectName("VideoImportFooter")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.selected_label = QLabel()
        self.selected_label.setObjectName("VideoImportSelected")
        text.addWidget(self.selected_label)
        self.summary_label = QLabel()
        self.summary_label.setObjectName("VideoImportSummary")
        self.summary_label.setWordWrap(True)
        text.addWidget(self.summary_label)
        layout.addLayout(text, stretch=1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("VideoImportCancel")
        cancel.setFixedSize(140, 44)
        cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)
        self.import_button = QPushButton("Import")
        self.import_button.setObjectName("VideoImportPrimary")
        self.import_button.setFixedHeight(44)
        self.import_button.setMinimumWidth(190)
        self.import_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.import_button.clicked.connect(self.accept)
        layout.addWidget(self.import_button)
        return footer

    def _creator_combo(self, current: vi.CreatorOption | None, suggestions=(),
                       placeholder: str = SELECT_CREATOR) -> QComboBox:
        combo = CreatorComboBox()
        combo.setObjectName("VideoImportCreatorCombo")
        combo.addItem(placeholder, None)
        listed = []
        for option in suggestions:
            listed.append(option)
            combo.addItem(f"{option.username} · {SHORT_PLATFORM.get(option.platform, option.platform)} (suggested)", option)
        for option in self.options:
            if option not in listed:
                combo.addItem(f"{option.username} · {SHORT_PLATFORM.get(option.platform, option.platform)}", option)
        if current is not None:
            index = self._option_index(combo, current)
            if index >= 0:
                combo.setCurrentIndex(index)
        return combo

    @staticmethod
    def _option_index(combo, option: vi.CreatorOption) -> int:
        """Index of ``option`` in a creator combo, matched by saved creator ID first (same-name creators differ)."""
        for index in range(combo.count()):
            data = combo.itemData(index)
            if data is None:
                continue
            if option.creator_id is not None and data.creator_id is not None:
                if data.creator_id == option.creator_id:
                    return index
            elif data == option:
                return index
        return -1

    # ------------------------------------------------------------------ mapping
    def _fill_mapping_combos(self) -> None:
        for combo in self.mapping_combos.values():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(NOT_MAPPED, None)
            for index, header in enumerate(self.sheet.headers):
                combo.addItem(header, index)
            combo.blockSignals(False)
        self._sync_mapping_combos()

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
        used = {index for index in self.mapping.values() if index is not None}
        unused = [header for index, header in enumerate(self.sheet.headers) if index not in used]
        self.ignored_label.setText(("Not imported: " + ", ".join(unused)) if unused else "Every column is mapped.")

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

    def _load(self, sheet: vi.Sheet) -> None:
        self.sheet = sheet
        self.mapping = vi.detect_mapping(self.sheet.headers, self.sheet.rows)
        self.auto_mapping = dict(self.mapping)
        self.rows = []
        self._fill_sheet_combo()
        self._fill_mapping_combos()
        self.rebuild_rows()

    def _sheet_picked(self, name: str) -> None:
        if name and name != self.sheet.sheet_name:
            self.change_sheet(name)

    def change_sheet(self, name: str) -> None:
        self._load(vi.read_sheet(self.path, name))

    def change_file(self, path: str = "") -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Import Videos from Excel", str(self.path.parent),
                "Spreadsheets (*.xlsx *.xlsm *.csv);;All files (*)")
        if not path:
            return
        try:
            sheet = vi.read_sheet(path)
        except Exception as error:  # noqa: BLE001
            QMessageBox.warning(self, "Import Excel", f"Could not read this file.\n\n{error}")
            return
        self.path = Path(path)
        self._load(sheet)

    # ------------------------------------------------------------------ rows
    def rebuild_rows(self) -> None:
        previous = {row.index: row for row in self.rows}
        self.rows = vi.build_rows(self.sheet, self.mapping, self.options, self.existing_urls, previous)
        for row in self.rows:
            if row.index not in previous and row.creator is None:
                row.include = False   # no creator yet: unticked until one is picked (mockup: "3 of 7 selected")
        self._fill_table()
        self.refresh_summary()

    def _row_state(self, row: vi.ImportRow) -> str:
        if row.duplicate:
            return "Duplicate"
        if row.problem:
            return row.problem
        if row.creator is None:
            return "Needs creator"
        if not row.include:
            return "Skipped"
        return "Ready"

    def _row_tip(self, row: vi.ImportRow) -> str:
        if row.problem == "Already saved":
            return "This video URL is already in your library - it will not be imported again."
        if row.problem == "Duplicate in file":
            return "The same video URL appears earlier in this file - only the first one is imported."
        if row.problem:
            return row.problem
        if row.creator is None:
            found = f"'{row.creator_text}' on {row.platform}" if row.creator_text else "No creator in the file"
            if row.match.suggestions:
                names = ", ".join(f"{o.username} ({o.platform})" for o in row.match.suggestions)
                return f"{found} is not a saved creator. Similar: {names}. Pick one in the Creator list."
            return f"{found} is not a saved creator. Pick one in the Creator list (or Assign unmatched)."
        return f"Matched {row.creator.username} ({row.creator.platform})"

    def _video_cell(self, row: vi.ImportRow) -> QWidget:
        cell = QWidget()
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(4, 6, 10, 6)
        layout.setSpacing(2)
        title = ElidedLabel(row.title or "—")
        title.setObjectName("VideoImportRowTitle")
        title.setToolTip(row.title)
        layout.addWidget(title)
        source = QHBoxLayout()
        source.setSpacing(6)
        name, color = PLATFORM_ICONS.get(row.platform, ("link", "#77776F"))
        logo = QLabel()
        logo.setPixmap(pixmap(name, color, 14))
        logo.setFixedSize(14, 14)
        source.addWidget(logo)
        host = vi.url_key(row.url).split("/")[0] if row.url else "no link"
        link = ElidedLabel(host)
        link.setObjectName("VideoImportRowHost")
        link.setToolTip(row.url)
        source.addWidget(link, stretch=1)
        layout.addLayout(source)
        return cell

    def _fill_table(self) -> None:
        """Cheap part for every row (counts); the row widgets are built for the rows on screen (see _build_row)."""
        self._building = True
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.rows))
        count = len(self.rows)
        self.creator_combos = [None] * count
        self.checks = [None] * count
        self.state_cells = [None] * count
        for position, row in enumerate(self.rows):
            for column, value in ((2, row.views), (3, row.likes)):
                item = QTableWidgetItem(vi.format_count(value) or "—")
                item.setToolTip("" if value is None else f"{value:,}")
                self.table.setItem(position, column, item)
        self.table.setVisible(bool(self.rows))
        self.empty_label.setVisible(not self.rows)
        self._building = False
        self._apply_filter()
        if count <= EAGER_ROWS:
            for position in range(count):
                self._build_row(position)
        else:
            self._build_visible(minimum=24)
        self.table.setUpdatesEnabled(True)

    def _build_visible(self, minimum: int = 0) -> None:
        """Build the widgets of the rows in (and just below) the visible part of the table."""
        if not self.rows or not hasattr(self, "table"):
            return
        first = self.table.rowAt(0)
        last = self.table.rowAt(max(self.table.viewport().height() - 1, 0))
        first = 0 if first < 0 else first
        last = len(self.rows) - 1 if last < 0 else last
        built, position = 0, max(first - 4, 0)
        while position < len(self.rows) and (position <= last + 12 or built < minimum):
            if not self.table.isRowHidden(position):
                self._build_row(position)
                built += 1
            position += 1

    def _build_row(self, position: int) -> None:
        if self.checks[position] is not None:
            return
        self._building = True
        row = self.rows[position]
        check = AccentCheckBox()
        check.setObjectName("FilterCheckBox")
        check.setChecked(row.include and not row.problem)
        check.setEnabled(not row.problem)
        check.toggled.connect(lambda checked, p=position: self.set_include(p, checked))
        self.table.setCellWidget(position, 0, self._centered(check))
        self.checks[position] = check
        self.table.setCellWidget(position, 1, self._video_cell(row))
        shown = row.upload_status if row.upload_status != "Pending" else row.download_status  # Uploaded => downloaded
        pill = Pill(shown, *STATUS_PILLS[shown])
        pill.setToolTip(f"Download: {row.download_status} · Upload: {row.upload_status}")
        self.table.setCellWidget(position, 4, self._left(pill))
        combo = self._creator_combo(row.creator, row.match.suggestions)
        combo.setFixedHeight(34)
        combo.setEnabled(not row.problem)
        combo.setToolTip(f"In file: {row.creator_text} ({row.platform})" if row.creator_text else "No creator in file")
        combo.currentIndexChanged.connect(lambda _=0, p=position: self.set_creator(p))
        self.table.setCellWidget(position, 5, self._padded(combo))
        self.creator_combos[position] = combo
        state_pill = Pill("")
        state_pill.setObjectName("VideoImportState")
        self.table.setCellWidget(position, 6, self._left(state_pill))
        self.state_cells[position] = state_pill
        self._set_state_pill(position)
        self._building = False

    def checkbox(self, position: int) -> AccentCheckBox:
        self._build_row(position)
        return self.checks[position]

    def creator_combo(self, position: int) -> QComboBox:
        self._build_row(position)
        return self.creator_combos[position]

    @staticmethod
    def _centered(widget: QWidget) -> QWidget:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        return host

    @staticmethod
    def _left(widget: QWidget) -> QWidget:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.addWidget(widget)
        layout.addStretch()
        return host

    @staticmethod
    def _padded(widget: QWidget) -> QWidget:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(2, 0, 12, 0)
        layout.addWidget(widget)
        return host

    def _set_state_pill(self, position: int) -> None:
        """Update the row's one Result pill in place (no new widget, so nothing stacks on top)."""
        row = self.rows[position]
        state = self._row_state(row)
        background, color = STATE_PILLS.get(state, ("#EFEFEA", "#6A6A62"))
        pill = self.state_cells[position]
        if pill is None:
            return  # row not built yet: it reads the row's state when it is
        pill.setText(state)
        pill.setToolTip(self._row_tip(row))
        pill.setStyleSheet(f"background: {background}; color: {color}; border-radius: 7px; "
                           "padding: 4px 10px; font-size: 12px; font-weight: 600;")
        pill.adjustSize()

    def _matches_filter(self, row: vi.ImportRow) -> bool:
        if self.filter_key == "ready":
            return row.ready
        if self.filter_key == "needs":
            return not row.problem and row.creator is None
        if self.filter_key == "duplicate":
            return row.duplicate
        return True

    def set_filter(self, key: str) -> None:
        self.filter_key = key
        self.filter_chips[key].setChecked(True)
        self._apply_filter()

    def _apply_filter(self) -> None:
        for position, row in enumerate(self.rows):
            self.table.setRowHidden(position, not self._matches_filter(row))
        self._build_visible()

    def visible_rows(self) -> list[vi.ImportRow]:
        return [row for position, row in enumerate(self.rows) if not self.table.isRowHidden(position)]

    def set_include(self, position: int, checked: bool) -> None:
        self.rows[position].include = checked
        self._set_state_pill(position)
        self.refresh_summary()

    def toggle_all(self, checked: bool) -> None:
        for position, row in enumerate(self.rows):
            if row.problem or self.table.isRowHidden(position):
                continue
            row.include = checked
            check = self.checks[position]
            if check is not None:
                check.blockSignals(True)
                check.setChecked(checked)
                check.blockSignals(False)
                self._set_state_pill(position)
        self.refresh_summary()

    def set_creator(self, position: int) -> None:
        if self._building:
            return
        row = self.rows[position]
        row.creator = self.creator_combos[position].currentData()
        if row.creator is not None and not row.include:
            self.checks[position].setChecked(True)          # picking a creator selects the row (set_include)
        self._set_state_pill(position)
        self.refresh_summary()

    def apply_bulk_creator(self) -> None:
        option = self.bulk_creator.currentData()
        if option is None or self._building:
            return
        for position, row in enumerate(self.rows):
            if row.problem or row.creator is not None:
                continue
            row.creator, row.include = option, True            # assign + tick
            combo, check = self.creator_combos[position], self.checks[position]
            if combo is not None:
                combo.blockSignals(True)
                index = self._option_index(combo, option)
                if index >= 0:
                    combo.setCurrentIndex(index)
                combo.blockSignals(False)
                check.blockSignals(True)
                check.setChecked(True)
                check.blockSignals(False)
                self._set_state_pill(position)
        self.refresh_summary()
        self._apply_filter()

    # ------------------------------------------------------------------ summary / accept
    def counts(self) -> dict[str, int]:
        counts = vi.summary(self.rows)
        counts["unassigned"] = sum(1 for row in self.rows if not row.problem and row.creator is None)
        return counts

    def refresh_summary(self) -> None:
        counts = self.counts()
        more = f" (first {vi.PREVIEW_LIMIT})" if self.sheet.truncated else ""
        self.file_label.setText(f"{counts['total']} rows{more}")
        for key, label in FILTERS:
            number = {"all": counts["total"], "ready": counts["ready"], "needs": counts["unassigned"],
                      "duplicate": counts["duplicates"]}[key]
            self.filter_chips[key].setText(f"{label} ({number})")
        self.selected_label.setText(f"{counts['selected']} of {counts['total']} selected")
        parts = [f"{counts['ready']} ready"]
        if counts["unassigned"]:
            parts.append(f"{counts['unassigned']} need a creator")
        if counts["duplicates"]:
            parts.append(f"{counts['duplicates']} duplicate{'s' if counts['duplicates'] != 1 else ''} skipped")
        other = counts["skipped"] - counts["duplicates"] - sum(1 for r in self.rows if not r.problem and not r.include)
        if other:
            parts.append(f"{other} with missing data")
        missing = [vi.FIELD_LABELS[key] for key in vi.REQUIRED_FIELDS if self.mapping.get(key) is None]
        if missing:
            parts.append("map " + " and ".join(missing) + " first")
        elif counts["needs_creator"]:
            parts.append(f"{counts['needs_creator']} ticked row{'s' if counts['needs_creator'] != 1 else ''} "
                         "still need a creator")
        self.summary_label.setText(" · ".join(parts))
        ok = counts["ready"] > 0 and counts["needs_creator"] == 0 and not missing
        self.import_button.setEnabled(ok)
        self.import_button.setText(f"Import {counts['ready']} Video{'s' if counts['ready'] != 1 else ''}")
        self.bulk_creator.setEnabled(counts["unassigned"] > 0)
        selectable = [row for row in self.rows if not row.problem]
        self.select_all.blockSignals(True)
        self.select_all.setChecked(bool(selectable) and all(row.include for row in selectable))
        self.select_all.blockSignals(False)

    def ready_rows(self) -> list[vi.ImportRow]:
        return [row for row in self.rows if row.ready]

    def accept(self) -> None:
        if not self.import_button.isEnabled():
            return
        super().accept()
