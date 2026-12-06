"""Add Creator > Auto Import (bulk) panel: Import Creators + Import Settings cards, live Import Queue and footer.

All data shown is real: the queue rows come from `app.services.import_queue.ImportQueue` (persisted in
creators.db); the table never contains demo rows. The heavy work runs in the queue's thread pool.
"""

import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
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
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources import icons as _icons
from app.resources.icons import icon, pixmap
from app.services import import_queue as iq
from app.services.import_links import LinkError, LinkReport, analyze_links, extract_links_from_file
from app.storage import import_queue_store as qs
from app.storage.import_queue_store import ImportSettings
from app.widgets.avatar import Avatar
from app.widgets.common import ElidedLabel, IconLabel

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
OPTION_LABELS = (
    ("download_photos", "Download profile photos", 0, 0),
    ("detect_audio", "Detect audio type", 0, 1),
    ("gemini", "Gemini AI analysis", 1, 0),
    ("skip_duplicates", "Skip duplicates", 1, 1),
    ("detect_niche", "Detect niche && sub-niches", 2, 0),
    ("auto_save", "Auto-save verified creators", 2, 1),
    ("detect_country", "Detect country && language", 3, 0),
    ("review_before_saving", "Review before saving", 4, 0),
)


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
    """The Auto Import tab. `footer` is a separate widget the dialog puts at the bottom."""

    closeRequested = Signal()
    creatorsChanged = Signal()

    def __init__(self, queue: iq.ImportQueue, exists=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.queue = queue
        self.exists = exists  # (platform_label, username) -> bool
        self.report = LinkReport()
        self._row_widgets: dict[int, tuple] = {}
        self._layout_mode = ""
        self._fail_order: dict[int, int] = {}  # row id -> order its failure was seen (tie-break for same-second failures)
        self._fail_seq = 0
        self._footer_failed: bool | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self.top = QWidget()
        self.top_grid = QGridLayout(self.top)
        self.top_grid.setContentsMargins(0, 0, 0, 0)
        self.top_grid.setHorizontalSpacing(14)
        self.top_grid.setVerticalSpacing(14)
        self.import_card = self._build_import_card()
        self.settings_card = self._build_settings_card()
        layout.addWidget(self.top)
        self.queue_card = self._build_queue_card()
        layout.addWidget(self.queue_card, stretch=1)
        self.footer = self._build_footer()
        self._load_settings(queue.settings)

        queue.rowsReset.connect(self._rebuild_table)
        queue.rowChanged.connect(self._update_row)
        queue.stateChanged.connect(lambda _state: self._refresh_controls())
        queue.creatorSaved.connect(lambda _id: self.creatorsChanged.emit())
        self._rebuild_table()
        self._validate_links()
        self.reflow(1000)
        self._install_check_mark()

    def _install_check_mark(self) -> None:
        """White check mark + spin arrows (code-drawn icons saved to the temp folder, no binary assets in the repo)."""
        from PySide6.QtCore import QDir

        from app.resources.icons import pixmap

        folder = Path(QDir.tempPath())
        images = {"check": ("check", "#FFFFFF", 14), "up": ("chevron-up", "#171717", 12), "down": ("chevron-down", "#171717", 12)}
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
            f'QCheckBox#BulkCheck::indicator:checked {{ image: url("{paths['check']}"); }}'
            "QSpinBox#BulkSpin { padding-right: 20px; }"
            "QSpinBox#BulkSpin::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 18px;"
            " border: none; background: transparent; margin-top: 3px; margin-right: 3px; }"
            "QSpinBox#BulkSpin::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 18px;"
            " border: none; background: transparent; margin-bottom: 3px; margin-right: 3px; }"
            f'QSpinBox#BulkSpin::up-arrow {{ image: url("{paths['up']}"); width: 10px; height: 10px; }}'
            f'QSpinBox#BulkSpin::down-arrow {{ image: url("{paths['down']}"); width: 10px; height: 10px; }}'
            "QSpinBox#BulkSpin::up-button:hover, QSpinBox#BulkSpin::down-button:hover { background: #F0F2E8; border-radius: 4px; }"
        )

    # ------------------------------------------------------------------ build
    def _card(self, title: str, icon_name: str) -> tuple[QFrame, QVBoxLayout, QHBoxLayout]:
        card = QFrame()
        card.setObjectName("BulkCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(9)
        header.addWidget(IconLabel(icon_name, 20, "#171717"))
        label = QLabel(title)
        label.setObjectName("BulkCardTitle")
        header.addWidget(label)
        header.addStretch()
        layout.addLayout(header)
        return card, layout, header

    def _build_import_card(self) -> QFrame:
        card, layout, header = self._card("Import Creators", "user")
        self.platform_counts: dict[str, QLabel] = {}
        for index, key in enumerate(("instagram", "tiktok", "youtube", "facebook")):
            if index:
                dot = QLabel("•")
                dot.setObjectName("CounterDot")
                header.addWidget(dot)
            name, color = PLATFORM_ICONS[key]
            header.addWidget(IconLabel(name, 16, color))
            count = QLabel("0")
            count.setObjectName("PlatformCount")
            header.addWidget(count)
            self.platform_counts[key] = count
        self.links_edit = QPlainTextEdit()
        self.links_edit.setObjectName("LinksEditor")
        self.links_edit.setPlaceholderText(
            "Paste creator profile links — one per line (commas and spaces work too)\n"
            "https://www.instagram.com/username/\nhttps://www.tiktok.com/@username\n"
            "https://www.youtube.com/@channel\nhttps://www.facebook.com/page")
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(9)
        self.links_edit.setFont(mono)
        self.links_edit.setMinimumHeight(130)
        self.links_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.links_edit.textChanged.connect(self._validate_links)
        layout.addWidget(self.links_edit, stretch=1)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.paste_button = _button("Paste List", "clipboard")
        self.paste_button.clicked.connect(self.paste_list)
        self.file_button = _button("Import Excel / CSV / TXT", "file")
        self.file_button.clicked.connect(self.import_file)
        self.clear_button = _button("Clear", "trash")
        self.clear_button.clicked.connect(self.clear_links)
        buttons.addWidget(self.paste_button, stretch=2)
        buttons.addWidget(self.file_button, stretch=3)
        buttons.addWidget(self.clear_button, stretch=2)
        layout.addLayout(buttons)
        self.validation_bar = QFrame()
        self.validation_bar.setObjectName("ValidationBar")
        bar = QHBoxLayout(self.validation_bar)
        bar.setContentsMargins(10, 6, 10, 6)
        bar.setSpacing(8)
        self.validation_icon = QLabel()
        self.validation_icon.setFixedSize(18, 18)
        bar.addWidget(self.validation_icon)
        self.validation_label = QLabel()
        self.validation_label.setObjectName("ValidationText")
        bar.addWidget(self.validation_label, stretch=1)
        layout.addWidget(self.validation_bar)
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
        self.min_spin.setFixedWidth(116)
        self.min_spin.setToolTip("Creators with fewer followers are skipped (not saved). 0 = no minimum.")
        row.addWidget(self.min_spin)
        row.addSpacing(8)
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
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(12)
        self.option_boxes: dict[str, QCheckBox] = {}
        for key, text, grid_row, column in OPTION_LABELS:
            box = QCheckBox(text)
            box.setObjectName("BulkCheck")
            box.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            box.toggled.connect(self._settings_changed)
            self.option_boxes[key] = box
            if key == "review_before_saving":
                grid.setRowMinimumHeight(grid_row, 34)
            grid.addWidget(box, grid_row, column)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)
        layout.addStretch()
        self.min_spin.valueChanged.connect(self._settings_changed)
        self.workers_spin.valueChanged.connect(self._settings_changed)
        return card

    def _build_queue_card(self) -> QFrame:
        card, layout, header = self._card("Import Queue", "list-ordered")
        self.counter_pills = {}
        for key, label, kind in (("total", "Total", "total"), ("added", "Added", "added"), ("processing", "Processing", "processing"),
                                 ("queued", "Queued", "queued"), ("failed", "Failed", "failed")):
            pill = CounterPill(label, kind)
            header.addWidget(pill)
            self.counter_pills[key] = pill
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
        self.progress_bar.setFixedHeight(12)
        progress.addWidget(self.progress_bar, stretch=1)
        self.progress_label = QLabel("0 of 0 completed")
        self.progress_label.setObjectName("ProgressCaption")
        progress.addWidget(self.progress_label)
        layout.addLayout(progress)
        self.queue_table = QTableWidget(0, 7)
        self.queue_table.setObjectName("QueueTable")
        self.queue_table.setHorizontalHeaderLabels(["#", "Creator", "Followers", "Niche / Sub-niche", "AI Analysis", "Status", ""])
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.verticalHeader().setDefaultSectionSize(46)
        self.queue_table.setShowGrid(False)
        self.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.queue_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_table.setMinimumHeight(250)
        header_view = self.queue_table.horizontalHeader()
        header_view.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header_view.setHighlightSections(False)
        for column, mode in enumerate((QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Stretch,
                                       QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Stretch,
                                       QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Fixed,
                                       QHeaderView.ResizeMode.Fixed)):
            header_view.setSectionResizeMode(column, mode)
        for column, width in ((0, 36), (2, 92), (4, 132), (5, 168), (6, 48)):
            self.queue_table.setColumnWidth(column, width)
        self.empty_label = QLabel("No creators in the queue yet. Paste links above and press Start Import.")
        self.empty_label.setObjectName("QueueEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.queue_table, stretch=1)
        layout.addWidget(self.empty_label, stretch=1)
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
        row.addWidget(self.saved_label)
        row.addStretch()
        self.save_all_button = _button("Save All", "check")
        self.save_all_button.clicked.connect(self.save_all_ready)
        self.retry_button = _button("Retry Failed", "refresh")
        self.retry_button.clicked.connect(self.retry_failed)
        self.stop_button = _button("Stop", "stop")
        self.stop_button.clicked.connect(self.stop_import)
        self.pause_button = _button("Pause", "pause")
        self.pause_button.clicked.connect(self.pause_import)
        self.start_button = _button("Start Import", "play", primary=True)
        self.start_button.setMinimumWidth(104)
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
        for key, box in self.option_boxes.items():
            box.setChecked(bool(getattr(settings, key)))
        self._loading = False
        self._sync_option_states()

    def settings(self) -> ImportSettings:
        values = {key: box.isChecked() for key, box in self.option_boxes.items()}
        return ImportSettings(min_followers=self.min_spin.value(), workers=self.workers_spin.value(), **values)

    def _sync_option_states(self) -> None:
        gemini = self.option_boxes["gemini"].isChecked()
        for key in ("detect_audio", "detect_niche", "detect_country"):
            self.option_boxes[key].setEnabled(gemini)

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
        for key, count in self.report.platform_counts().items():
            self.platform_counts[key].setText(str(count))
        text = self.report.summary()
        if not self.report.entries:
            state, color, icon_name = "empty", "#77776F", "info"
        elif self.report.invalid or not self.report.valid:
            state, color, icon_name = "warn", "#8A6A12", "info"
        else:
            state, color, icon_name = "ok", "#3E8E1C", "check-circle"
        self.validation_bar.setProperty("state", state)
        self.validation_bar.style().unpolish(self.validation_bar)
        self.validation_bar.style().polish(self.validation_bar)
        self.validation_icon.setPixmap(icon(icon_name, color, 18).pixmap(18, 18))
        self.validation_label.setText(text)
        self.validation_label.setStyleSheet(f"color:{color};")
        tips = [f"Line “{entry.raw[:60]}”: {entry.error}" for entry in self.report.invalid[:12]]
        tips += [f"“{entry.raw[:60]}”: {'already saved' if entry.duplicate == 'saved' else 'repeated in the list'}"
                 for entry in self.report.duplicates[:12]]
        self.validation_bar.setToolTip("\n".join(tips))
        self._refresh_controls()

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
        """Clear the link box; a queue with nothing left to resume is cleared too (failed rows included)."""
        self.links_edit.clear()
        if not self.queue.is_busy() and self.queue.rows and not any(row.status in qs.INCOMPLETE for row in self.queue.rows):
            self.queue.clear()

    # ------------------------------------------------------------------ actions
    def start_import(self) -> None:
        if self.queue.state == iq.STOPPING:
            return
        self.queue.set_settings(self.settings())
        if self.report.entries:
            added = self.queue.add_links(self.report)
            self.links_edit.blockSignals(True)
            self.links_edit.clear()
            self.links_edit.blockSignals(False)
            self._validate_links()
            if not added and not any(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows):
                self._refresh_controls()
                return
        if any(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows):
            self.queue.start()
        self._refresh_controls()

    def pause_import(self) -> None:
        self.queue.pause()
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

    # ------------------------------------------------------------------ table
    def _rebuild_table(self) -> None:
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
            more.setFixedSize(32, 28)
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
        has_links = bool(self.report.valid or self.report.duplicates or self.report.invalid)
        running = state == iq.RUNNING
        if state in (iq.PAUSED, iq.STOPPED) and has_pending and not has_links:
            self.start_button.setText("  Resume")
        else:
            self.start_button.setText("  Start Import" if not running else "  Running…")
        self.start_button.setEnabled(not running and state != iq.STOPPING and (has_links or has_pending))
        self.pause_button.setEnabled(running)
        self.stop_button.setEnabled(state in (iq.RUNNING, iq.PAUSED) and (has_pending or bool(self.queue._active)))
        self.retry_button.setEnabled(counts["failed"] > 0 and state != iq.STOPPING)
        self.save_all_button.setVisible(counts["ready"] > 0)
        self.save_all_button.setText(f"  Save All ({counts['ready']})")
        restored = self.queue.restored and (has_pending or counts["failed"] > 0)
        if restored and not has_pending:
            self.restore_banner.setText(f"{counts['failed']} creator{'s' if counts['failed'] != 1 else ''} failed last time — "
                                        "press Retry Failed to try again (hover a Failed pill for the reason).")
        elif restored:
            left = sum(row.status in (qs.QUEUED, qs.CANCELLED) for row in self.queue.rows)
            self.restore_banner.setText(f"Unfinished import restored — {left} creator{'s' if left != 1 else ''} left. "
                                        "Press Resume to continue where it stopped.")
        elif counts["ready"]:
            self.restore_banner.setText(f"{counts['ready']} verified creator{'s' if counts['ready'] != 1 else ''} waiting for "
                                        "review — use “…” › Review & edit, or Save All.")
        self.restore_banner.setVisible(restored or counts["ready"] > 0)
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
            self.saved_label.setText(short_failure_reason(failed_row.error, failed_row.platform))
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
        mode = "side" if width >= 980 else "stacked"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        self.top_grid.removeWidget(self.import_card)
        self.top_grid.removeWidget(self.settings_card)
        if mode == "side":
            self.top_grid.addWidget(self.import_card, 0, 0)
            self.top_grid.addWidget(self.settings_card, 0, 1)
            self.top_grid.setColumnStretch(0, 1)
            self.top_grid.setColumnStretch(1, 1)
        else:
            self.top_grid.addWidget(self.import_card, 0, 0)
            self.top_grid.addWidget(self.settings_card, 1, 0)
            self.top_grid.setColumnStretch(1, 0)
