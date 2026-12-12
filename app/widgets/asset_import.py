"""My Assets > Add Asset > Auto Import tab: URLs box, Gemini Auto-Analyze card and the Detected Assets table.

Rows come from `app.services.asset_import.AssetImportRunner`; fetching / analysis runs in its thread pool, so the
dialog never blocks. With Gemini Auto-Analyze ON, valid links start fetching shortly after paste / typing
(debounced); with it OFF only Fetch Details fetches (niche / country stay Unknown, editable with the pencil).
"""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import icon, install_value_icons
from app.services import asset_import as ai
from app.services.import_links import parse_count
from app.widgets.assets import avatar_pixmap
from app.widgets.bulk_import import Pill
from app.widgets.common import ElidedLabel
from app.widgets.gemini_card import GeminiLogo, ToggleSwitch

AVATAR_SIZE = 28
DEBOUNCE_MS = 800
STATUS_PILLS = {
    ai.QUEUED: ("Waiting", "skipped", "clock"),
    ai.FETCHING: ("Fetching", "processing", "refresh"),
    ai.ANALYZING: ("Analyzing", "processing", "sparkle"),
    ai.READY: ("Ready", "added", "check"),
    ai.DUPLICATE: ("Duplicate", "queued", "copy"),
    ai.FAILED: ("Failed", "failed", "x-circle"),
    ai.INVALID: ("Invalid", "failed", "info"),
}
COLUMNS = ("Asset / Handle", "Platform", "Followers", "Niche (Gemini)", "Country", "Status", "")


class CellLabel(ElidedLabel):
    """ElidedLabel that elides inside its contents margins (table cells use left / right padding)."""

    def _update_text(self) -> None:
        available = max(0, self.contentsRect().width())
        QLabel.setText(self, self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, available))


class AssetCell(QWidget):
    """28×28 circular avatar (or initials) + bold name over @handle, vertically centred."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetectedAssetCell")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 4, 0)
        row.setSpacing(8)
        self.avatar = QLabel()
        self.avatar.setFixedSize(AVATAR_SIZE, AVATAR_SIZE)
        row.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        texts.addStretch()
        self.name = ElidedLabel()
        self.name.setObjectName("DetectedAssetName")
        texts.addWidget(self.name)
        self.handle = ElidedLabel()
        self.handle.setObjectName("DetectedAssetHandle")
        texts.addWidget(self.handle)
        texts.addStretch()
        row.addLayout(texts, stretch=1)
        self.has_photo = False

    def set_row(self, row: ai.AssetRow) -> None:
        if row.link is None:
            self.name.setText(row.raw)
            self.handle.setText("Not a profile link")
        else:
            self.name.setText(row.name or row.display_handle.lstrip("@") or row.raw)
            self.handle.setText(row.display_handle)
        pixmap, self.has_photo = avatar_pixmap(row.name or row.handle or row.raw, row.avatar_path, AVATAR_SIZE, row.id % 6)
        self.avatar.setPixmap(pixmap)
        tip = row.profile_url or row.raw
        self.name.setToolTip(f"{row.name or row.display_handle}\n{tip}".strip())


class StatusCell(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 0, 0)
        self.pill = Pill()
        row.addWidget(self.pill)
        row.addStretch()

    def set_row(self, row: ai.AssetRow) -> None:
        text, kind, icon_name = STATUS_PILLS.get(row.status, (row.status.title(), "skipped", ""))
        self.pill.set(text, kind, icon_name)
        tip = row.error or row.note
        if row.status == ai.READY and row.edited:
            tip = "Edited by you" + (f"\n{row.note}" if row.note else "")
        self.pill.setToolTip(tip or "")


class AssetEditDialog(QDialog):
    """Fix name / handle / followers / niche / country of a detected row; saving marks it Ready."""

    def __init__(self, row: ai.AssetRow, parent: QWidget | None = None):
        super().__init__(parent)
        from app.data.sample_data import CREATOR_COUNTRIES, CREATOR_NICHES

        self.setObjectName("AssetEditDialog")
        self.setWindowTitle("Edit Asset Details - Creator Manager Pro")
        self.setModal(True)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)
        title = QLabel("Edit Asset Details")
        title.setObjectName("AssetEditTitle")
        layout.addWidget(title)
        sub = QLabel(f"{row.platform or 'Unknown platform'} • {row.profile_url or row.raw}")
        sub.setObjectName("MutedText")
        sub.setWordWrap(True)
        layout.addWidget(sub)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        self.name = self._line(row.name, "Asset name")
        self.handle = self._line(row.display_handle, "@handle or page name")
        followers = row.followers_text or (f"{row.followers:,}" if row.followers is not None else "")
        self.followers = self._line(followers, "e.g. 125K or 125,000 (empty = Unknown)")
        self.niche = self._combo([ai.UNKNOWN, *CREATOR_NICHES], row.niche or ai.UNKNOWN)
        self.country = self._combo([ai.UNKNOWN, *CREATOR_COUNTRIES], row.country or ai.UNKNOWN)
        install_value_icons(self.country, "country")   # v1.39.0: flags (Unknown: neutral flag)
        for label, widget in (("Name", self.name), ("Handle", self.handle), ("Followers", self.followers),
                              ("Niche", self.niche), ("Country", self.country)):
            caption = QLabel(label)
            caption.setObjectName("FieldCaption")
            form.addRow(caption, widget)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("AssetFooterSecondary")
        cancel.setFixedHeight(36)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton("Save && Mark Ready")
        save.setObjectName("AssetFooterPrimary")
        save.setFixedHeight(36)
        save.clicked.connect(self._accept)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    @staticmethod
    def _line(text: str, placeholder: str) -> QLineEdit:
        field = QLineEdit(text or "")
        field.setObjectName("FormField")
        field.setPlaceholderText(placeholder)
        field.setFixedHeight(34)
        return field

    @staticmethod
    def _combo(values: list[str], current: str) -> QComboBox:
        combo = QComboBox()
        combo.setObjectName("FormField")
        combo.setEditable(True)
        combo.addItems(values)
        if combo.findText(current) < 0:
            combo.addItem(current)
        combo.setCurrentText(current)
        combo.setFixedHeight(34)
        return combo

    def values(self) -> dict:
        followers_text = self.followers.text().strip()
        followers = parse_count(followers_text) if followers_text else None
        niche = self.niche.currentText().strip()
        country = self.country.currentText().strip()
        return {
            "name": self.name.text().strip(),
            "handle": self.handle.text().strip().lstrip("@"),
            "followers": followers,
            "followers_text": ai.format_count(followers) if followers is not None else "",
            "niche": "" if niche in ("", ai.UNKNOWN) else niche,
            "country": "" if country in ("", ai.UNKNOWN) else country,
        }

    def _accept(self) -> None:
        values = self.values()
        if not values["name"]:
            QMessageBox.warning(self, "Missing name", "Asset name is required.")
            return
        if self.followers.text().strip() and values["followers"] is None:
            QMessageBox.warning(self, "Followers", "Followers must be a number like 125K, 1.2M or 125,000.")
            return
        self.accept()


class GeminiAutoCard(QFrame):
    toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("GeminiAutoCard")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        row.addWidget(GeminiLogo(26), alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = QLabel("Gemini Auto-Analyze")
        title.setObjectName("GeminiAutoTitle")
        texts.addWidget(title)
        subtitle = QLabel("Auto-fills Name, Niche, Country & Followers")
        subtitle.setObjectName("GeminiAutoSubtitle")
        texts.addWidget(subtitle)
        row.addLayout(texts, stretch=1)
        self.switch = ToggleSwitch()
        self.switch.setChecked(True)
        self.switch.setToolTip("ON: links are fetched and analyzed automatically after you paste them")
        self.switch.toggled.connect(self.toggled.emit)
        row.addWidget(self.switch, alignment=Qt.AlignmentFlag.AlignVCenter)

    def is_on(self) -> bool:
        return self.switch.isChecked()


class AutoImportPanel(QWidget):
    """The Auto Import tab body. `readyCountChanged(n)` drives "Save Assets (n)"."""

    readyCountChanged = Signal(int)

    def __init__(self, runner: ai.AssetImportRunner, exists=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.runner = runner
        self.exists = exists
        self._row_widgets: dict[int, tuple] = {}
        self._lines: list[ai.AssetLine] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        caption = QLabel("Profile, page, or channel URLs")
        caption.setObjectName("AssetFieldTitle")
        layout.addWidget(caption)
        layout.addSpacing(8)
        links_row = QHBoxLayout()
        links_row.setSpacing(12)
        self.links_edit = QPlainTextEdit()
        self.links_edit.setObjectName("AssetLinksEditor")
        self.links_edit.setPlaceholderText("Paste one or more links — one URL per line\n"
                                           "https://www.instagram.com/username\nhttps://www.youtube.com/@channel")
        self.links_edit.setFixedHeight(84)
        self.links_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.links_edit.textChanged.connect(self._on_text_changed)
        links_row.addWidget(self.links_edit, stretch=1)
        self.fetch_button = QPushButton("Fetch Details")
        self.fetch_button.setObjectName("AssetFetchButton")
        self.fetch_button.setFixedHeight(40)
        self.fetch_button.setMinimumWidth(124)
        self.fetch_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.fetch_button.setAutoDefault(False)
        self.fetch_button.clicked.connect(self.fetch_details)
        links_row.addWidget(self.fetch_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(links_row)
        layout.addSpacing(10)

        status_row = QHBoxLayout()
        status_row.setSpacing(18)
        self.status_label = ElidedLabel()
        self.status_label.setObjectName("AssetLinkStatus")
        status_row.addWidget(self.status_label, stretch=1)
        self.paste_button = self._text_button("Paste", self.paste_links)
        self.clear_button = self._text_button("Clear", self.clear_links)
        status_row.addWidget(self.paste_button)
        status_row.addWidget(self.clear_button)
        layout.addLayout(status_row)
        layout.addSpacing(16)

        self.gemini_card = GeminiAutoCard()
        self.gemini_card.toggled.connect(self._on_gemini_toggled)
        layout.addWidget(self.gemini_card)
        layout.addSpacing(18)

        section = QLabel("Detected Assets")
        section.setObjectName("AssetSectionTitle")
        layout.addWidget(section)
        layout.addSpacing(10)
        self.table_frame = QFrame()
        self.table_frame.setObjectName("DetectedTableFrame")
        frame_layout = QVBoxLayout(self.table_frame)
        frame_layout.setContentsMargins(1, 1, 1, 1)
        frame_layout.setSpacing(0)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setObjectName("DetectedAssetsTable")
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(54)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        header.setFixedHeight(38)
        modes = (QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Fixed,
                 QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Fixed,
                 QHeaderView.ResizeMode.Fixed)
        for column, mode in enumerate(modes):
            header.setSectionResizeMode(column, mode)
        for column, width in ((1, 80), (2, 76), (4, 100), (5, 106), (6, 60)):
            self.table.setColumnWidth(column, width)
        frame_layout.addWidget(self.table, stretch=1)
        self.empty_label = QLabel("Detected profiles, pages and channels appear here.")
        self.empty_label.setObjectName("DetectedEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        frame_layout.addWidget(self.empty_label, stretch=1)
        self.table_frame.setMinimumHeight(190)
        layout.addWidget(self.table_frame, stretch=1)

        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(DEBOUNCE_MS)
        self.debounce.timeout.connect(self._sync_and_autostart)
        self.runner.rowsChanged.connect(self._rebuild_table)
        self.runner.rowChanged.connect(self._update_row)
        self._update_status()
        self._rebuild_table()

    @staticmethod
    def _text_button(text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("AssetTextLink")
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setAutoDefault(False)
        button.clicked.connect(slot)
        return button

    # ------------------------------------------------------------------ links
    def gemini_on(self) -> bool:
        return self.gemini_card.is_on()

    def parse(self) -> list[ai.AssetLine]:
        self._lines = ai.parse_asset_lines(self.links_edit.toPlainText(), self.exists)
        return self._lines

    def _update_status(self) -> None:
        lines = self.parse()
        if not lines:
            self.status_label.setText("0 valid links detected • Auto-detect platform")
        else:
            self.status_label.setText(ai.summary_text(lines))
        has_valid = any(line.link and not line.duplicate for line in lines)
        self.status_label.setProperty("state", "ok" if has_valid else ("warn" if lines else "empty"))
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def _on_text_changed(self) -> None:
        self._update_status()
        self.debounce.start()

    def flush(self) -> None:
        """Apply the typed text to the table now (normally done by the debounce timer)."""
        self.debounce.stop()
        self.runner.sync_lines(self.parse())

    def _sync_and_autostart(self) -> None:
        self.flush()
        if self.gemini_on():
            self.runner.start(gemini=True)

    def fetch_details(self) -> None:
        self.flush()
        self.runner.start(gemini=self.gemini_on(), retry_failed=True)

    def _on_gemini_toggled(self, on: bool) -> None:
        if on:
            self.flush()
            self.runner.start(gemini=True)

    def paste_links(self) -> None:
        text = (QGuiApplication.clipboard().text() or "").strip()
        if not text:
            return
        current = self.links_edit.toPlainText().rstrip()
        self.links_edit.setPlainText((current + "\n" if current else "") + text)
        cursor = self.links_edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.links_edit.setTextCursor(cursor)

    def clear_links(self) -> None:
        self.debounce.stop()
        self.links_edit.blockSignals(True)
        self.links_edit.clear()
        self.links_edit.blockSignals(False)
        self.runner.clear()
        self._update_status()

    # ------------------------------------------------------------------ rows
    def remove_row(self, row_id: int) -> None:
        self.flush()
        self.runner.remove_row(row_id)
        self.links_edit.blockSignals(True)
        self.links_edit.setPlainText("\n".join(row.raw for row in self.runner.rows))
        self.links_edit.blockSignals(False)
        self.runner.sync_lines(self.parse())  # duplicates may change after a removal
        self._update_status()

    def edit_row(self, row_id: int) -> None:
        row = self.runner.row(row_id)
        if row is None or row.status in ai.IN_FLIGHT or row.status in (ai.DUPLICATE, ai.INVALID):
            return
        dialog = AssetEditDialog(row, self.window())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        self.runner.update_row(row_id, **values, edited=True, status=ai.READY, error="")

    def _rebuild_table(self) -> None:
        self.table.setRowCount(0)
        self._row_widgets.clear()
        for index, row in enumerate(self.runner.rows):
            self.table.insertRow(index)
            cell = AssetCell()
            platform = self._text_label()
            followers = self._text_label()
            niche = CellLabel()
            niche.setObjectName("DetectedText")
            niche.setContentsMargins(6, 0, 4, 0)
            country = CellLabel()
            country.setObjectName("DetectedText")
            country.setContentsMargins(6, 0, 4, 0)
            status = StatusCell()
            actions = QWidget()
            actions_layout = QHBoxLayout(actions)
            actions_layout.setContentsMargins(0, 0, 8, 0)
            actions_layout.setSpacing(2)
            edit = self._row_button("pencil", "Edit details", lambda _c=False, rid=row.id: self.edit_row(rid))
            remove = self._row_button("close", "Remove", lambda _c=False, rid=row.id: self.remove_row(rid))
            actions_layout.addWidget(edit)
            actions_layout.addWidget(remove)
            for column, widget in enumerate((cell, platform, followers, niche, country, status, actions)):
                self.table.setCellWidget(index, column, widget)
            self._row_widgets[row.id] = (cell, platform, followers, niche, country, status, edit, remove)
            self._fill_row(row)
        has_rows = bool(self.runner.rows)
        self.table.setVisible(has_rows)
        self.empty_label.setVisible(not has_rows)
        self._emit_ready()

    @staticmethod
    def _text_label() -> QLabel:
        label = CellLabel()
        label.setObjectName("DetectedText")
        label.setContentsMargins(6, 0, 4, 0)
        return label

    @staticmethod
    def _row_button(icon_name: str, tip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setObjectName("DetectedRowButton")
        button.setIcon(icon(icon_name, "#2B2B26", 16))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(26, 26)
        button.setToolTip(tip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(slot)
        return button

    def _fill_row(self, row: ai.AssetRow) -> None:
        widgets = self._row_widgets.get(row.id)
        if not widgets:
            return
        cell, platform, followers, niche, country, status, edit, _remove = widgets
        cell.set_row(row)
        pending = row.status in (ai.QUEUED, ai.FETCHING) and not row.edited
        platform.setText(row.platform or "—")
        fetched = row.name or row.followers is not None or row.edited
        if row.link is None or (row.status in (ai.DUPLICATE, ai.FAILED) and not fetched):
            followers.setText("—")
            niche.setText("—")
            country.setText("—")
        elif pending and row.followers is None:
            followers.setText("…" if row.status == ai.FETCHING else "—")
            niche.setText("…" if row.status == ai.FETCHING else "—")
            country.setText("…" if row.status == ai.FETCHING else "—")
        else:
            followers.setText(row.followers_display)
            analyzing = row.status == ai.ANALYZING
            niche.setText("Analyzing…" if analyzing and not row.niche else row.niche_display)
            country.setText("…" if analyzing and not row.country else row.country_display)
        for label in (followers, niche, country):
            label.setProperty("unknown", label.text() == ai.UNKNOWN)
            label.style().unpolish(label)
            label.style().polish(label)
        status.set_row(row)
        edit.setEnabled(row.status not in ai.IN_FLIGHT and row.status not in (ai.DUPLICATE, ai.INVALID))

    def _update_row(self, row_id: int) -> None:
        row = self.runner.row(row_id)
        if row is not None:
            self._fill_row(row)
        self._emit_ready()

    def _emit_ready(self) -> None:
        self.readyCountChanged.emit(len(self.runner.ready_rows()))
