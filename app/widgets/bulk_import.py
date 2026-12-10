"""Add Creator > Auto Import (bulk) panel (v1.10.0 layout): URL Queue (textarea + queued URL list) on the left,
Import Results (live queue table) with Import Settings + Gemini Analysis cards on the right, and the footer.

All data shown is real: the queue rows come from `app.services.import_queue.ImportQueue` (persisted in
creators.db); the table never contains demo rows. The heavy work runs in the queue's thread pool.
"""

import re
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QFont, QGuiApplication, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources import icons as _icons
from app.resources.icons import icon, pixmap
from app.services import import_queue as iq
from app.services.import_links import LinkError, LinkReport, analyze_links, extract_links_from_file, split_entries
from app.storage import import_queue_store as qs
from app.storage.import_queue_store import ImportSettings
from app.widgets.avatar import Avatar
from app.widgets.common import ElidedLabel, IconLabel
from app.widgets.gemini_card import ToggleSwitch

PLATFORM_ICONS = {
    "instagram": ("instagram", "#E1306C"),
    "tiktok": ("tiktok", "#171717"),
    "youtube": ("youtube", "#FF0000"),
    "facebook": ("facebook", "#1877F2"),
}
STATUS_PILLS = {
    qs.ADDED: ("Added", "added", "check-circle"),
    qs.UPDATED: ("Updated", "added", "check-circle"),
    qs.FETCHING: ("Fetching", "processing", "refresh"),
    qs.ANALYZING: ("Analyzing", "processing", "sparkle"),
    qs.SAVING: ("Saving", "processing", "refresh"),
    qs.QUEUED: ("Queued", "queued", "clock"),
    qs.FAILED: ("Failed", "failed", "x-circle"),
    qs.READY: ("Ready to review", "ready", "eye"),
    qs.SKIPPED_MIN: ("Skipped (below min)", "skipped", "info"),
    qs.DUPLICATE: ("Duplicate", "skipped", "copy"),
    qs.CANCELLED: ("Cancelled", "skipped", "stop"),
    qs.SKIPPED: ("Skipped", "skipped", "info"),
    qs.INVALID: ("Invalid link", "failed", "x-circle"),
}
PILL_COLORS = {
    "added": ("#EEF9DD", "#3E7D12"),
    "processing": ("#EAF1FF", "#2F5E9E"),
    "queued": ("#FFF1E4", "#C06A14"),
    "failed": ("#FDECEC", "#C24040"),
    "ready": ("#F1EEFF", "#5B4FD6"),
    "skipped": ("#F2F2EC", "#6B6B63"),
    "total": ("#F4F4EE", "#171717"),
}
# Footer failure icon: a circle with "!" in the same stroke style as the shared icon set (registered here so this
# change stays inside the bulk import widget).
_icons._PATHS.setdefault("alert-circle", '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/>')
_icons._PATHS.setdefault("link", '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7.1-7.1l-1.7 1.7"/>'
                                 '<path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7.1 7.1l1.7-1.7"/>')
FAILED_RED = PILL_COLORS["failed"][1]
REASON_MAX_CHARS = 48
PLATFORM_NAMES = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}
AI_LABELS = {
    "analyzed": ("Analyzed", "sparkle", "ai"),
    "analyzing": ("Analyzing…", "loader", "processing"),
    "queued": ("Queued", "clock", "plain"),
    "failed": ("Failed", "x-circle", "failed"),
    "skipped": ("Skipped", "info", "plain"),
    "off": ("Off", "", "plain"),
}
SAVING_MODES = (
    ("review", "Review before saving"),
    ("auto", "Auto-save verified creators"),
)
# v1.10.0: these Import Settings are no longer shown in the dialog. Their saved values (creators.db
# `import_queue_meta` settings JSON, same keys as before) are kept and still applied by every import.
HIDDEN_OPTIONS = ("download_photos", "detect_audio", "skip_duplicates", "detect_niche", "detect_country")


def _ellipsize(text: str, limit: int = REASON_MAX_CHARS) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip(" ,.;:—-") + "…"


def short_failure_reason(error: str, platform: str = "") -> str:
    """Short footer text for a Failed row's error, e.g. "Instagram session expired" (full text goes in the tooltip)."""
    text = " ".join((error or "").split())
    lowered = text.lower()
    name = PLATFORM_NAMES.get(platform, "")

    def with_platform(reason: str) -> str:
        return f"{name} {reason}" if name else reason[:1].upper() + reason[1:]

    if not text:
        return "Import failed"
    if lowered.startswith("ai analysis failed") or "gemini" in lowered:
        if "quota" in lowered:
            return "Gemini quota exceeded"
        if "api key" in lowered:
            return "Gemini API key rejected"
        if "not connected" in lowered or "isn't connected" in lowered:
            return "Gemini not connected"
        if "could not reach" in lowered or "network" in lowered or "internet" in lowered:
            return "Gemini network error"
        return "Gemini error"
    if "expired" in lowered:
        return with_platform("session expired")
    if "not found" in lowered or "404" in lowered or "didn't return this profile" in lowered:
        return with_platform("profile not found")
    if "private" in lowered:
        return "Private profile"
    if any(word in lowered for word in ("rate limit", "rate-limit", "429", "verification", "limited")):
        return with_platform("rate limited")
    if "isn't connected" in lowered or "not connected" in lowered:
        return with_platform("not connected")
    if "login" in lowered or "cookies" in lowered:
        return with_platform("login required")
    if any(word in lowered for word in ("could not reach", "network", "internet", "could not open", "server error",
                                        "timed out", "timeout")):
        return "Network error"
    if lowered.startswith("unexpected error"):
        return "Unexpected error"
    first = re.split(r"(?<=[.!?])\s|\s[—–]\s|\s\(", text, maxsplit=1)[0].rstrip(" .!?:;")
    return _ellipsize(first or text)


def _button(text: str, icon_name: str, name: str = "BulkButton", primary: bool = False) -> QPushButton:
    button = QPushButton(("  " + text) if icon_name else text)
    button.setObjectName("BulkPrimaryButton" if primary else name)
    if icon_name:
        button.setIcon(icon(icon_name, "#171717", 16))
        button.setIconSize(QSize(16, 16))
    button.setFixedHeight(36)
    button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    return button


class Pill(QFrame):
    """Rounded status pill: small icon + text, colors by kind."""

    def __init__(self, text: str = "", kind: str = "skipped", icon_name: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("QueuePill")
        self.setProperty("cmpNoScale", "size")  # v1.30.0: width measured from its (already scaled) text
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 0, 10, 0)
        row.setSpacing(6)
        self.icon = QLabel()
        self.icon.setFixedSize(14, 14)
        row.addWidget(self.icon)
        self.label = QLabel()
        row.addWidget(self.label)
        self._key = None
        self.set(text, kind, icon_name)

    def text(self) -> str:
        return self.label.text()

    def set(self, text: str, kind: str, icon_name: str = "", transparent: bool = False) -> None:
        key = (text, kind, icon_name, transparent)
        if key == self._key:
            return
        self._key = key
        background, color = PILL_COLORS.get(kind, PILL_COLORS["skipped"])
        if transparent:
            background = "transparent"
        self.icon.setVisible(bool(icon_name))
        if icon_name:
            self.icon.setPixmap(icon(icon_name, color, 14).pixmap(14, 14))
        self.label.setText(text)
        self.setStyleSheet(f"QFrame#QueuePill {{ background:{background}; border-radius:7px; }}"
                           f" QLabel {{ background:transparent; color:{color}; font-size:12px; font-weight:500; }}")
        self.setFixedWidth(self.sizeHint().width())


class CounterPill(QFrame):
    """'24  Total' style counter in the queue header."""

    def __init__(self, label: str, kind: str, parent: QWidget | None = None):
        super().__init__(parent)
        background, color = PILL_COLORS[kind]
        self.setObjectName("CounterPill")
        self.setStyleSheet(f"QFrame#CounterPill {{ background:{background}; border-radius:7px; }}"
                           f" QLabel {{ background:transparent; color:{color}; }}")
        self.setFixedHeight(30)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(6)
        self.value = QLabel("0")
        self.value.setStyleSheet("font-size:14px;font-weight:600;")
        row.addWidget(self.value)
        caption = QLabel(label)
        caption.setStyleSheet("font-size:12px;")
        row.addWidget(caption)


class CreatorCell(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("QueueCell")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(9)
        self.avatar = Avatar(32, 0)
        row.addWidget(self.avatar)
        self.platform = QLabel()
        self.platform.setFixedSize(18, 18)
        row.addWidget(self.platform)
        self.handle = ElidedLabel()
        self.handle.setObjectName("QueueHandle")
        self.handle.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        row.addWidget(self.handle, stretch=1)
        self._photo = None

    def set_row(self, row: qs.ImportRow, display: str) -> None:
        name, color = PLATFORM_ICONS.get(row.platform, ("info", "#A3A39B"))
        self.platform.setPixmap(icon(name, color, 18).pixmap(18, 18))
        self.handle.setText(display)
        tip = row.display_name or ""
        self.handle.setToolTip(f"{tip}\n{row.url or row.raw}".strip())  # after setText (ElidedLabel sets a tooltip)
        if row.photo_path != self._photo:
            self._photo = row.photo_path
            if row.photo_path and Path(row.photo_path).is_file():
                self.avatar.set_image(row.photo_path)
            else:
                self.avatar.clear_image()
                self.avatar.set_placeholder(row.position % 6)


class AiCell(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.pill = Pill("—", "skipped")
        self.dash = QLabel("—")
        self.dash.setObjectName("QueueText")
        row.addWidget(self.pill)
        row.addWidget(self.dash)
        row.addStretch()

    def set_status(self, status: str) -> None:
        if status not in AI_LABELS:
            self.pill.setVisible(False)
            self.dash.setVisible(True)
            return
        text, icon_name, kind = AI_LABELS[status]
        if kind == "plain":
            self.pill.set(text, "skipped", icon_name, transparent=True)
        elif kind == "ai":
            self.pill.set(text, "ready", icon_name)
        else:
            self.pill.set(text, kind, icon_name)
        self.pill.setVisible(True)
        self.dash.setVisible(False)


class StatusCell(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.pill = Pill()
        row.addWidget(self.pill)
        row.addStretch()

    def set_status(self, row: qs.ImportRow) -> None:
        text, kind, icon_name = STATUS_PILLS.get(row.status, (row.status.title(), "skipped", ""))
        self.pill.set(text, kind, icon_name)
        self.pill.setToolTip(row.error or "")


class BulkImportPanel(QWidget):
    """The Auto Import tab (v1.10.0 layout): URL Queue (left) | Import Results + Import Settings / Gemini Analysis.

    `footer` is a separate widget the dialog puts at the bottom. Both panels read the same persisted queue.
    """

    closeRequested = Signal()
    creatorsChanged = Signal()

    def __init__(self, queue: iq.ImportQueue, exists=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.queue = queue
        self.exists = exists  # (platform_label, username) -> bool
        self.report = LinkReport()
        self._row_widgets: dict[int, tuple] = {}
        self._url_rows: dict[int, int] = {}  # row id -> URL list row
        self._layout_mode = ""
        self._fail_order: dict[int, int] = {}  # row id -> order its failure was seen (tie-break for same-second failures)
        self._fail_seq = 0
        self._footer_failed: bool | None = None
        self._kept_note = ""  # inline note after Add to Queue kept invalid lines
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self.url_card = self._build_url_card()
        self.queue_card = self._build_queue_card()
        self.settings_card = self._build_settings_card()
        self.gemini_card = self._build_gemini_card()
        self.bottom = QWidget()
        bottom = QHBoxLayout(self.bottom)
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(14)
        bottom.addWidget(self.settings_card, stretch=1)
        bottom.addWidget(self.gemini_card, stretch=1)
        layout.addWidget(self.body, stretch=1)
        self.footer = self._build_footer()
        self._load_settings(queue.settings)

        queue.rowsReset.connect(self._rebuild_table)
        queue.rowChanged.connect(self._update_row)
        queue.stateChanged.connect(lambda _state: self._refresh_controls())
        queue.creatorSaved.connect(lambda _id: self.creatorsChanged.emit())
        self._rebuild_table()
        self._validate_links()
        self.reflow(1280)
        self._install_spin_arrows()

    def _install_spin_arrows(self) -> None:
        """Spin / combo arrows (code-drawn icons saved to the temp folder, no binary assets in the repo)."""
        from PySide6.QtCore import QDir

        folder = Path(QDir.tempPath())
        images = {"up": ("chevron-up", "#171717", 12), "down": ("chevron-down", "#171717", 12)}
        paths = {}
        try:
            for key, (name, color, size) in images.items():
                path = folder / f"cmp_bulk_{key}_v2.png"
                if not path.exists():
                    pixmap(name, color, size).save(str(path), "PNG")
                paths[key] = path.as_posix()
        except OSError:
            return
        self.settings_card.setStyleSheet(
            "QSpinBox#BulkSpin { padding-right: 20px; }"
            "QSpinBox#BulkSpin::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 18px;"
            " border: none; background: transparent; margin-top: 3px; margin-right: 3px; }"
            "QSpinBox#BulkSpin::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 18px;"
            " border: none; background: transparent; margin-bottom: 3px; margin-right: 3px; }"
            f'QSpinBox#BulkSpin::up-arrow {{ image: url("{paths['up']}"); width: 10px; height: 10px; }}'
            f'QSpinBox#BulkSpin::down-arrow {{ image: url("{paths['down']}"); width: 10px; height: 10px; }}'
            "QSpinBox#BulkSpin::up-button:hover, QSpinBox#BulkSpin::down-button:hover { background: #F0F2E8; border-radius: 4px; }"
            f'QComboBox#BulkCombo::down-arrow {{ image: url("{paths['down']}"); width: 10px; height: 10px; }}'
        )

    # ------------------------------------------------------------------ build
    def _card(self, title: str, icon_name: str) -> tuple[QFrame, QVBoxLayout, QHBoxLayout]:
        card = QFrame()
        card.setObjectName("BulkCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        head = QFrame()
        head.setObjectName("BulkCardHeader")
        head.setFixedHeight(50)
        header = QHBoxLayout(head)
        header.setContentsMargins(15, 0, 14, 0)
        header.setSpacing(9)
        header.addWidget(IconLabel(icon_name, 20, "#171717"))
        label = QLabel(title)
        label.setObjectName("BulkCardTitle")
        header.addWidget(label)
        header.addStretch()
        outer.addWidget(head)
        body = QVBoxLayout()
        body.setContentsMargins(15, 12, 15, 14)
        body.setSpacing(12)
        outer.addLayout(body, stretch=1)
        card.title_label = label
        return card, body, header

    def _build_url_card(self) -> QFrame:
        card, layout, _header = self._card("URL Queue", "link")
        self.links_edit = QPlainTextEdit()
        self.links_edit.setObjectName("LinksEditor")
        self.links_edit.setPlaceholderText("Paste profile links, one per line…")
        self.links_edit.setToolTip("Instagram, TikTok, YouTube and Facebook profile links — one per line "
                                   "(commas and spaces work too).")
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(9)
        self.links_edit.setFont(mono)
        self.links_edit.setMinimumHeight(150)
        self.links_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.links_edit.textChanged.connect(self._validate_links)
        layout.addWidget(self.links_edit, stretch=2)
        self.validation_bar = QFrame()
        self.validation_bar.setObjectName("ValidationBar")
        bar = QHBoxLayout(self.validation_bar)
        bar.setContentsMargins(9, 5, 9, 5)
        bar.setSpacing(7)
        self.validation_icon = QLabel()
        self.validation_icon.setFixedSize(16, 16)
        bar.addWidget(self.validation_icon)
        self.validation_label = QLabel()
        self.validation_label.setObjectName("ValidationText")
        self.validation_label.setWordWrap(True)
        bar.addWidget(self.validation_label, stretch=1)
        layout.addWidget(self.validation_bar)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.paste_button = _button("Paste List", "clipboard", "BulkSmallButton")
        self.paste_button.clicked.connect(self.paste_list)
        self.file_button = _button("Import File", "file", "BulkSmallButton")
        self.file_button.setToolTip("Load links from an Excel (.xlsx), CSV or TXT file into the box above")
        self.file_button.clicked.connect(self.import_file)
        self.clear_button = _button("Clear", "trash", "BulkSmallButton")
        self.clear_button.setToolTip("Clear the text box (the queue is not changed)")
        self.clear_button.clicked.connect(self.clear_links)
        self.add_button = _button("Add to Queue", "plus", primary=True)
        self.add_button.setToolTip("Add the valid links above to the queue")
        self.add_button.clicked.connect(self.add_to_queue)
        for button in (self.paste_button, self.file_button, self.clear_button, self.add_button):
            button.setText(button.text().strip())
            button.setIconSize(QSize(15, 15))
            button.setMinimumWidth(button.sizeHint().width())  # never clip the labels; the card grows instead
            button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            buttons.addWidget(button, stretch=1 if button is not self.add_button else 0)
        layout.addLayout(buttons)
        self.url_table = QTableWidget(0, 2)
        self.url_table.setObjectName("UrlTable")
        self.url_table.setHorizontalHeaderLabels(["#", "URL (0)"])
        self.url_table.verticalHeader().setVisible(False)
        self.url_table.verticalHeader().setDefaultSectionSize(40)
        self.url_table.setShowGrid(False)
        self.url_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.url_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.url_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.url_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.url_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.url_table.setWordWrap(False)
        self.url_table.setIconSize(QSize(18, 18))
        self.url_table.setMinimumHeight(150)
        url_header = self.url_table.horizontalHeader()
        url_header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        url_header.setHighlightSections(False)
        url_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        url_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.url_table.setColumnWidth(0, 40)
        layout.addWidget(self.url_table, stretch=3)
        return card

    def _build_queue_card(self) -> QFrame:
        card, layout, header = self._card("Import Results", "list-ordered")
        self.counter_pills = {}
        for key, label, kind in (("total", "Total", "total"), ("ready", "Ready", "added"), ("processing", "Processing", "processing"),
                                 ("queued", "Queued", "queued"), ("failed", "Failed", "failed")):
            pill = CounterPill(label, kind)
            header.addWidget(pill)
            self.counter_pills[key] = pill
        self.counter_pills["ready"].setToolTip("Verified creators waiting for review (Save All saves them)")
        self.restore_banner = QLabel()
        self.restore_banner.setObjectName("RestoreBanner")
        self.restore_banner.setWordWrap(True)
        self.restore_banner.setVisible(False)
        layout.addWidget(self.restore_banner)
        progress = QHBoxLayout()
        progress.setSpacing(16)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("BulkProgress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(10)
        progress.addWidget(self.progress_bar, stretch=1)
        self.progress_label = QLabel("0 of 0 completed")
        self.progress_label.setObjectName("ProgressCaption")
        progress.addWidget(self.progress_label)
        layout.addLayout(progress)
        self.queue_table = QTableWidget(0, 7)
        self.queue_table.setObjectName("QueueTable")
        self.queue_table.setHorizontalHeaderLabels(["#", "Creator", "Followers", "Niche / Sub-niche", "AI Analysis", "Status", ""])
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.verticalHeader().setDefaultSectionSize(48)
        self.queue_table.setShowGrid(False)
        self.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.queue_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_table.setMinimumHeight(240)
        header_view = self.queue_table.horizontalHeader()
        header_view.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header_view.setHighlightSections(False)
        for column, mode in enumerate((QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Stretch,
                                       QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Stretch,
                                       QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Fixed,
                                       QHeaderView.ResizeMode.Fixed)):
            header_view.setSectionResizeMode(column, mode)
        for column, width in ((0, 32), (2, 80), (4, 114), (5, 142), (6, 44)):
            self.queue_table.setColumnWidth(column, width)
        self.empty_label = QLabel("No creators in the queue yet. Paste links on the left, press Add to Queue, "
                                  "then Start Import.")
        self.empty_label.setObjectName("QueueEmpty")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.queue_table, stretch=1)
        layout.addWidget(self.empty_label, stretch=1)
        return card

    def _build_settings_card(self) -> QFrame:
        card, layout, _header = self._card("Import Settings", "settings")
        row = QHBoxLayout()
        row.setSpacing(10)
        caption = QLabel("Minimum followers")
        caption.setObjectName("SettingCaption")
        row.addWidget(caption)
        self.min_spin = QSpinBox()
        self.min_spin.setObjectName("BulkSpin")
        self.min_spin.setRange(0, 1_000_000_000)
        self.min_spin.setSingleStep(1000)
        self.min_spin.setGroupSeparatorShown(True)
        self.min_spin.setFixedHeight(34)
        self.min_spin.setFixedWidth(108)
        self.min_spin.setToolTip("Creators with fewer followers are skipped (not saved). 0 = no minimum.")
        row.addWidget(self.min_spin)
        row.addSpacing(6)
        row.addWidget(IconLabel("zap", 18, "#171717"))
        caption = QLabel("Parallel workers")
        caption.setObjectName("SettingCaption")
        row.addWidget(caption)
        self.workers_spin = QSpinBox()
        self.workers_spin.setObjectName("BulkSpin")
        self.workers_spin.setRange(1, 10)
        self.workers_spin.setValue(3)
        self.workers_spin.setFixedHeight(34)
        self.workers_spin.setFixedWidth(64)
        self.workers_spin.setToolTip("Creators processed at the same time (1–10). Instagram/TikTok browser fetches are "
                                     "capped at 2 and Gemini Web Chat analyses one at a time.")
        row.addWidget(self.workers_spin)
        row.addStretch()
        layout.addLayout(row)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        caption = QLabel("Saving mode")
        caption.setObjectName("SettingCaption")
        caption.setMinimumWidth(caption.sizeHint().width() + 14)
        mode_row.addWidget(caption)
        self.saving_mode = QComboBox()
        self.saving_mode.setObjectName("BulkCombo")
        for key, text in SAVING_MODES:
            self.saving_mode.addItem(text, key)
        self.saving_mode.setFixedHeight(34)
        self.saving_mode.setMinimumWidth(210)
        self.saving_mode.setToolTip("Review before saving: verified creators wait as “Ready to review” (Save All).\n"
                                    "Auto-save verified creators: saved to Creators as soon as they are verified.")
        mode_row.addWidget(self.saving_mode, stretch=1)
        mode_row.addStretch()
        layout.addLayout(mode_row)
        layout.addStretch()
        self.min_spin.valueChanged.connect(self._settings_changed)
        self.workers_spin.valueChanged.connect(self._settings_changed)
        self.saving_mode.currentIndexChanged.connect(self._settings_changed)
        return card

    def _toggle_row(self, text: str, tip: str) -> tuple[QHBoxLayout, ToggleSwitch, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(12)
        switch = ToggleSwitch()
        switch.setToolTip(tip)
        row.addWidget(switch)
        label = QLabel(text)
        label.setObjectName("SettingToggleText")
        label.setToolTip(tip)
        row.addWidget(label)
        row.addStretch()
        switch.toggled.connect(self._settings_changed)
        return row, switch, label

    def _build_gemini_card(self) -> QFrame:
        card, layout, _header = self._card("Gemini Analysis", "sparkle")
        row, self.gemini_switch, _label = self._toggle_row(
            "Gemini AI analysis", "Detect niche, sub-niches, audio type, country and language with Gemini.")
        layout.addLayout(row)
        row, self.headless_switch, self.headless_label = self._toggle_row(
            "Headless mode", "Gemini Web Chat: ON = Chrome runs hidden in the background, OFF = a visible Chrome "
            "window opens for each analysis. (No effect in Gemini API mode.)")
        layout.addLayout(row)
        layout.addStretch()
        return card

    def _build_footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("DialogFooter")
        row = QHBoxLayout(footer)
        row.setContentsMargins(26, 12, 26, 16)
        row.setSpacing(10)
        self.saved_icon = IconLabel("check-circle", 20, "#3E8E1C")
        row.addWidget(self.saved_icon)
        self.saved_label = QLabel("Progress saved • Resume any time")
        self.saved_label.setObjectName("SavedNote")
        self.saved_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.saved_label.setMinimumWidth(120)
        row.addWidget(self.saved_label, stretch=1)
        self.save_all_button = _button("Save All (0)", "check")
        self.save_all_button.setToolTip("Save every “Ready to review” creator")
        self.save_all_button.clicked.connect(self.save_all_ready)
        self.retry_button = _button("Retry Failed", "refresh")
        self.retry_button.clicked.connect(self.retry_failed)
        self.stop_button = _button("Stop", "stop")
        self.stop_button.clicked.connect(self.stop_import)
        self.pause_button = _button("Pause", "pause")
        self.pause_button.setMinimumWidth(92)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.start_button = _button("Start Import", "play", primary=True)
        self.start_button.setMinimumWidth(122)
        self.start_button.clicked.connect(self.start_import)
        self.close_button = _button("Close", "")
        self.close_button.setMinimumWidth(80)
        self.close_button.clicked.connect(self.closeRequested.emit)
        for button in (self.save_all_button, self.retry_button, self.stop_button, self.pause_button, self.start_button, self.close_button):
            row.addWidget(button)
        return footer

    # ------------------------------------------------------------------ settings
    def _load_settings(self, settings: ImportSettings) -> None:
        self._loading = True
        self.min_spin.setValue(settings.min_followers)
        self.workers_spin.setValue(settings.workers)
        review = settings.review_before_saving or not settings.auto_save
        self.saving_mode.setCurrentIndex(0 if review else 1)
        self.gemini_switch.setChecked(bool(settings.gemini))
        self.headless_switch.setChecked(bool(settings.gemini_headless))
        self._loading = False
        self._sync_option_states()

    def saving_mode_key(self) -> str:
        return self.saving_mode.currentData() or "review"

    def settings(self) -> ImportSettings:
        """Visible controls on top of the saved settings: the hidden options keep their saved values."""
        base = self.queue.settings or ImportSettings()
        review = self.saving_mode_key() == "review"
        return replace(base, min_followers=self.min_spin.value(), workers=self.workers_spin.value(),
                       gemini=self.gemini_switch.isChecked(), gemini_headless=self.headless_switch.isChecked(),
                       review_before_saving=review, auto_save=True if not review else base.auto_save)

    def _sync_option_states(self) -> None:
        on = self.gemini_switch.isChecked()
        self.headless_switch.setEnabled(on)
        self.headless_label.setEnabled(on)

    def _settings_changed(self, *_args) -> None:
        if getattr(self, "_loading", False):
            return
        self._sync_option_states()
        self.queue.set_settings(self.settings())
        self._validate_links()

    # ------------------------------------------------------------------ links
    def _exists(self, platform: str, username: str) -> bool:
        return bool(self.exists and self.exists(platform, username))

    def _validate_links(self) -> None:
        self.report = analyze_links(self.links_edit.toPlainText(), self._exists)
        invalid = self.report.invalid
        if not self.report.entries:
            self.validation_bar.setVisible(False)
            self._kept_note = ""
        else:
            if invalid and not self.report.valid and not self.report.duplicates and self._kept_note:
                text, state, color, icon_name = self._kept_note, "warn", "#8A6A12", "info"
            elif invalid or not self.report.valid:
                text, state, color, icon_name = self.report.summary(), "warn", "#8A6A12", "info"
            else:
                text, state, color, icon_name = self.report.summary(), "ok", "#3E8E1C", "check-circle"
            if invalid:
                first = invalid[0]
                text += f" — “{first.raw[:40]}”: {first.error}" if len(invalid) == 1 else " (highlighted)"
            self.validation_bar.setVisible(True)
            self.validation_bar.setProperty("state", state)
            self.validation_bar.style().unpolish(self.validation_bar)
            self.validation_bar.style().polish(self.validation_bar)
            self.validation_icon.setPixmap(icon(icon_name, color, 16).pixmap(16, 16))
            self.validation_label.setText(text)
            self.validation_label.setStyleSheet(f"color:{color};")
        tips = [f"Line “{entry.raw[:60]}”: {entry.error}" for entry in invalid[:12]]
        tips += [f"“{entry.raw[:60]}”: {'already saved' if entry.duplicate == 'saved' else 'repeated in the list'}"
                 for entry in self.report.duplicates[:12]]
        self.validation_bar.setToolTip("\n".join(tips))
        self._highlight_invalid({entry.raw for entry in invalid})
        self._refresh_controls()

    def _highlight_invalid(self, invalid: set[str]) -> None:
        """Inline note: lines with an invalid link get a soft red background."""
        selections = []
        if invalid:
            block = self.links_edit.document().firstBlock()
            while block.isValid():
                if any(piece in invalid for piece in split_entries(block.text())):
                    selection = QTextEdit.ExtraSelection()
                    selection.format.setBackground(QColor("#FDECEC"))
                    selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                    cursor = QTextCursor(block)
                    cursor.clearSelection()
                    selection.cursor = cursor
                    selections.append(selection)
                block = block.next()
        self.links_edit.setExtraSelections(selections)

    def invalid_line_count(self) -> int:
        return len(self.links_edit.extraSelections())

    def paste_list(self) -> None:
        text = QGuiApplication.clipboard().text().strip()
        if not text:
            return
        current = self.links_edit.toPlainText().rstrip()
        self.links_edit.setPlainText((current + "\n" if current else "") + text)

    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Creator Links", "",
                                              "Lists (*.xlsx *.csv *.txt);;Excel (*.xlsx);;CSV (*.csv);;Text (*.txt)")
        if path:
            self.load_file(path)

    def load_file(self, path: str) -> int:
        try:
            links = extract_links_from_file(path)
        except (LinkError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Import File", f"Could not read the file: {error}")
            return 0
        except Exception as error:  # corrupt xlsx etc.
            QMessageBox.warning(self, "Import File", f"Could not read the file ({type(error).__name__}).")
            return 0
        if not links:
            QMessageBox.information(self, "Import File", "No Instagram, TikTok, YouTube or Facebook links were found in this file.")
            return 0
        current = self.links_edit.toPlainText().rstrip()
        self.links_edit.setPlainText((current + "\n" if current else "") + "\n".join(links))
        return len(links)

    def clear_links(self) -> None:
        """Clear only the text box; the queue (URL list and results) is left as it is."""
        self._kept_note = ""
        self.links_edit.clear()

    def add_to_queue(self) -> int:
        """Queue the links in the text box. Added / duplicate links leave the box; invalid lines stay with a note."""
        if self.queue.state == iq.STOPPING:
            return 0
        self.queue.set_settings(self.settings())
        report = analyze_links(self.links_edit.toPlainText(), self._exists)
        keep = report.invalid
        linked = LinkReport([entry for entry in report.entries if entry.link is not None])
        added = self.queue.add_links(linked) if linked.entries else 0
        skipped = len(linked.entries) - added
        if keep:
            parts = [f"{len(keep)} line{'s' if len(keep) != 1 else ''} not added (not a profile link)"]
            if linked.entries:
                parts.insert(0, f"{added} added")
            if skipped:
                parts.insert(1, f"{skipped} duplicate{'s' if skipped != 1 else ''}")
            self._kept_note = " • ".join(parts)
        else:
            self._kept_note = ""
        self.links_edit.blockSignals(True)
        self.links_edit.setPlainText("\n".join(entry.raw for entry in keep))
        self.links_edit.blockSignals(False)
        self._validate_links()
        return added

    # ------------------------------------------------------------------ actions
    def start_import(self) -> None:
        """Start Import: links still in the text box are added first, then the queue is processed."""
        if self.queue.state in (iq.STOPPING, iq.RUNNING):
            return
        self.queue.set_settings(self.settings())
        if self.report.valid or self.report.duplicates:
            self.add_to_queue()
        if any(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows):
            self.queue.start()
        self._refresh_controls()

    def toggle_pause(self) -> None:
        if self.queue.state == iq.RUNNING:
            self.pause_import()
        else:
            self.resume_import()

    def pause_import(self) -> None:
        self.queue.pause()
        self._refresh_controls()

    def resume_import(self) -> None:
        if self.queue.state in (iq.RUNNING, iq.STOPPING):
            return
        if any(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows):
            self.queue.set_settings(self.settings())
            self.queue.start()
        self._refresh_controls()

    def stop_import(self) -> None:
        self.queue.stop()
        self._refresh_controls()

    def retry_failed(self) -> None:
        self.queue.set_settings(self.settings())
        self.queue.retry_failed()
        self._refresh_controls()

    def save_all_ready(self) -> None:
        errors = []
        for row in list(self.queue.ready_rows()):
            message = self.queue.save_ready(row.id)
            if message:
                errors.append(f"{row.handle}: {message}")
        if errors:
            QMessageBox.warning(self, "Some creators were not saved", "\n".join(errors[:10]))
        self._refresh_controls()

    def review_row(self, row_id: int) -> None:
        from app.data.sample_data import Creator
        from app.pages.creator_dialog import CreatorDialog

        row = self.queue.row(row_id)
        if row is None or row.status != qs.READY:
            return
        values = dict((row.payload or {}).get("values") or {})
        if not values:
            return
        draft = Creator(**{**values, "sub_niches": tuple(values.get("sub_niches") or ()),
                           "audio_types": tuple(values.get("audio_types") or ())},
                        views="0", videos=0, pending=0, avatar=row.position % 6, joined="")
        dialog = CreatorDialog(draft, self.window(), duplicate_check=None, review=True)
        dialog.ai_analysis = dict((row.payload or {}).get("ai") or {})
        if dialog.exec() != CreatorDialog.DialogCode.Accepted:
            return
        edited = dialog.values()
        message = self.queue.save_ready(row_id, {**values, **edited})
        if message:
            QMessageBox.warning(self, "Creator Not Saved", message)

    def _row_menu(self, row_id: int, button: QToolButton) -> None:
        row = self.queue.row(row_id)
        if row is None:
            return
        menu = QMenu(self)
        if row.url:
            menu.addAction("Open profile", lambda: QDesktopServices.openUrl(QUrl(row.url)))
        if row.status == qs.READY:
            menu.addAction("Review && edit…", lambda: self.review_row(row_id))
            menu.addAction("Save", lambda: self._save_one(row_id))
            menu.addAction("Skip", lambda: self.queue.skip_ready(row_id))
        if row.status == qs.FAILED:
            menu.addAction("Retry", lambda: self._retry_one(row_id))
        if row.error:
            info = menu.addAction(f"ⓘ {row.error[:90]}")
            info.setEnabled(False)
        if row.status not in qs.IN_FLIGHT:
            menu.addSeparator()
            menu.addAction("Remove from queue", lambda: self.queue.remove_row(row_id))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _save_one(self, row_id: int) -> None:
        message = self.queue.save_ready(row_id)
        if message:
            QMessageBox.warning(self, "Creator Not Saved", message)

    def _retry_one(self, row_id: int) -> None:
        row = self.queue.row(row_id)
        if row is None or row.status != qs.FAILED:
            return
        row.status, row.error = qs.QUEUED, ""
        self.queue.store.save_rows([row])
        self.queue.rowChanged.emit(row_id)
        if self.queue.state != iq.RUNNING:
            self.queue.start()
        else:
            self.queue._dispatch()

    # ------------------------------------------------------------------ tables
    def _url_rows_source(self) -> list[qs.ImportRow]:
        return [row for row in self.queue.rows if row.status != qs.INVALID]

    def _rebuild_url_list(self) -> None:
        rows = self._url_rows_source()
        self.url_table.setRowCount(len(rows))
        self._url_rows.clear()
        for index, row in enumerate(rows):
            number = QTableWidgetItem(str(index + 1))
            number.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            name, color = PLATFORM_ICONS.get(row.platform, ("info", "#A3A39B"))
            url = QTableWidgetItem(icon(name, color, 18), row.url or row.raw)
            self.url_table.setItem(index, 0, number)
            self.url_table.setItem(index, 1, url)
            self._url_rows[row.id] = index
            self._fill_url_row(row)
        self.url_table.setHorizontalHeaderLabels(["#", f"URL ({len(rows)})"])

    def _fill_url_row(self, row: qs.ImportRow) -> None:
        index = self._url_rows.get(row.id)
        item = self.url_table.item(index, 1) if index is not None else None
        if item is None:
            return
        status = STATUS_PILLS.get(row.status, (row.status.title(),))[0]
        item.setToolTip(f"{row.url or row.raw}\n{status}" + (f" — {row.error}" if row.error else ""))

    def url_list_texts(self) -> list[str]:
        return [self.url_table.item(index, 1).text() for index in range(self.url_table.rowCount())]

    def _rebuild_table(self) -> None:
        self._rebuild_url_list()
        self.queue_table.setRowCount(0)
        self._row_widgets.clear()
        for index, row in enumerate(self.queue.rows):
            self.queue_table.insertRow(index)
            number = QLabel(str(index + 1))
            number.setObjectName("QueueText")
            creator = CreatorCell()
            followers = QLabel()
            followers.setObjectName("QueueText")
            niche = ElidedLabel()
            niche.setObjectName("QueueText")
            ai = AiCell()
            status = StatusCell()
            more = QToolButton()
            more.setObjectName("RowMenuButton")
            more.setIcon(icon("more", "#171717", 18))
            more.setFixedSize(30, 28)
            more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            more.clicked.connect(lambda _checked=False, rid=row.id, button=more: self._row_menu(rid, button))
            holder = QWidget()
            holder_layout = QHBoxLayout(holder)
            holder_layout.setContentsMargins(0, 0, 6, 0)
            holder_layout.addWidget(more)
            for column, widget in enumerate((number, creator, followers, niche, ai, status, holder)):
                if isinstance(widget, QLabel) and not isinstance(widget, ElidedLabel):
                    widget.setContentsMargins(8 if column == 0 else 4, 0, 4, 0)
                self.queue_table.setCellWidget(index, column, widget)
            self._row_widgets[row.id] = (index, creator, followers, niche, ai, status)
            self._fill_row(row)
        self.empty_label.setVisible(not self.queue.rows)
        self.queue_table.setVisible(bool(self.queue.rows))
        self._refresh_controls()

    def _display_handle(self, row: qs.ImportRow) -> str:
        link = iq.link_for_row(row)
        if row.status == qs.INVALID or link is None:
            return row.raw[:48]
        if row.handle and row.platform != "facebook":
            return "@" + row.handle.lstrip("@")
        return link.display_handle if row.platform != "facebook" else ("@" + row.handle if not row.handle.isdigit() else link.display_handle)

    def _fill_row(self, row: qs.ImportRow) -> None:
        widgets = self._row_widgets.get(row.id)
        if not widgets:
            return
        _index, creator, followers, niche, ai, status = widgets
        creator.set_row(row, self._display_handle(row))
        followers.setText(row.followers_text or ("—" if row.status not in (qs.QUEUED, qs.FETCHING) else ""))
        subs = " / ".join(row.sub_niches[:2])
        niche_text = f"{row.niche} / {subs}" if row.niche and subs else row.niche or "—"
        niche.setText(niche_text)
        ai.set_status(row.ai_status)
        status.set_status(row)

    def _update_row(self, row_id: int) -> None:
        row = self.queue.row(row_id)
        if row is not None:
            self._fill_row(row)
            self._fill_url_row(row)
        self._refresh_controls()

    # ------------------------------------------------------------------ state
    def _refresh_controls(self) -> None:
        counts = self.queue.counts()
        for key, pill in self.counter_pills.items():
            pill.value.setText(str(counts[key]))
        total = counts["total"]
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(counts["completed"])
        self.progress_label.setText(f"{counts['completed']} of {total} completed")
        state = self.queue.state
        has_pending = any(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows)
        has_links = bool(self.report.valid or self.report.duplicates)
        running = state == iq.RUNNING
        self.add_button.setEnabled(has_links and state != iq.STOPPING)
        self.start_button.setText("  Running…" if running else "  Start Import")
        self.start_button.setIcon(icon("play", "#8A8A80" if running else "#171717", 16))
        self.start_button.setEnabled(not running and state != iq.STOPPING and (has_links or has_pending))
        paused = state in (iq.PAUSED, iq.STOPPED) and has_pending
        self.pause_button.setText("  Resume" if paused else "  Pause")
        self.pause_button.setIcon(icon("play" if paused else "pause", "#171717", 16))
        self.pause_button.setEnabled(running or paused)
        self.stop_button.setEnabled(state in (iq.RUNNING, iq.PAUSED) and (has_pending or bool(self.queue._active)))
        self.retry_button.setEnabled(counts["failed"] > 0 and state != iq.STOPPING)
        self.save_all_button.setText(f"  Save All ({counts['ready']})")
        self.save_all_button.setEnabled(counts["ready"] > 0)
        restored = self.queue.restored and (has_pending or counts["failed"] > 0)
        if restored and not has_pending:
            self.restore_banner.setText(f"{counts['failed']} creator{'s' if counts['failed'] != 1 else ''} failed last time — "
                                        "press Retry Failed to try again (hover a Failed pill for the reason).")
        elif restored:
            left = sum(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows)
            self.restore_banner.setText(f"Unfinished import restored — {left} creator{'s' if left != 1 else ''} left. "
                                        "Press Resume to continue where it stopped.")
        self.restore_banner.setVisible(restored)
        self._refresh_footer_status(state)
        for box in (self.min_spin, self.workers_spin):
            box.setEnabled(state not in (iq.RUNNING, iq.STOPPING))

    def latest_failed_row(self) -> qs.ImportRow | None:
        """The Failed row that failed most recently (updated_at is stamped when the failure is saved, also persisted)."""
        failed = [row for row in self.queue.rows if row.status == qs.FAILED]
        live = {row.id for row in failed}
        for row_id in [row_id for row_id in self._fail_order if row_id not in live]:
            del self._fail_order[row_id]
        for row in failed:
            if row.id not in self._fail_order:
                self._fail_seq += 1
                self._fail_order[row.id] = self._fail_seq
        if not failed:
            return None
        return max(failed, key=lambda row: (row.updated_at or "", self._fail_order[row.id], row.id))

    def _refresh_footer_status(self, state: str) -> None:
        """Bottom-left footer line: latest failure reason (red alert icon) while a Failed row exists, else progress."""
        failed_row = self.latest_failed_row()
        if failed_row is not None:
            if self._footer_failed is not True:
                self.saved_icon.setPixmap(pixmap("alert-circle", FAILED_RED, 20))
                self._footer_failed = True
            wait = iq.cooldown_left(failed_row)
            suffix = f" — Retry Failed in {int(wait + 0.999)}s" if wait else ""
            self.saved_label.setText(short_failure_reason(failed_row.error, failed_row.platform) + suffix)
            full = failed_row.error or "Import failed"
            tip = f"{self._display_handle(failed_row)}: {full}"
            self.saved_label.setToolTip(tip)
            self.saved_icon.setToolTip(tip)
            return
        if self._footer_failed is not False:
            self.saved_icon.setPixmap(pixmap("check-circle", "#3E8E1C", 20))
            self.saved_label.setToolTip("")
            self.saved_icon.setToolTip("")
            self._footer_failed = False
        if state == iq.STOPPING:
            self.saved_label.setText("Stopping… in-flight creators finish safely")
        elif state == iq.RUNNING:
            self.saved_label.setText("Importing in the background • Progress saved")
        else:
            self.saved_label.setText("Progress saved • Resume any time")

    # ------------------------------------------------------------------ layout
    def reflow(self, width: int) -> None:
        """Side by side (URL Queue | Results + settings) from 1100 px dialog width, stacked below."""
        mode = "side" if width >= 1100 else "stacked"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        for widget in (self.url_card, self.queue_card, self.bottom):
            self.grid.removeWidget(widget)
        for column in range(2):
            self.grid.setColumnStretch(column, 0)
        for row in range(3):
            self.grid.setRowStretch(row, 0)
        if mode == "side":
            self.url_card.setMinimumWidth(max(420, self.url_card.minimumSizeHint().width()))
            self.url_card.setMaximumWidth(480)
            self.grid.addWidget(self.url_card, 0, 0, 2, 1)
            self.grid.addWidget(self.queue_card, 0, 1)
            self.grid.addWidget(self.bottom, 1, 1)
            self.grid.setColumnStretch(0, 5)
            self.grid.setColumnStretch(1, 11)
            self.grid.setRowStretch(0, 1)
        else:
            self.url_card.setMinimumWidth(0)
            self.url_card.setMaximumWidth(16777215)
            self.grid.addWidget(self.url_card, 0, 0)
            self.grid.addWidget(self.queue_card, 1, 0)
            self.grid.addWidget(self.bottom, 2, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setRowStretch(1, 1)
