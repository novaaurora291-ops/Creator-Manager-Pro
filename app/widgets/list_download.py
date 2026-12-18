"""v1.48.1 List View download status cell (owner-approved mockup mock_7, the List View twin of the v1.48 grid cards).

States (same as ``ReelCard.download_state``): ``downloading`` = thin lime bar + "Downloading 42%" (a retry / offline
note replaces the %), ``queued`` = dark-outlined "Queued" chip with a clock, ``downloaded`` = lime "✓ Downloaded" pill,
``failed`` = red "Failed · Retry" (Retry button), anything else = the plain status pill. Clicking the bar / text of a
downloading row or the Queued chip opens the same small "Cancel download" menu as the card ring. Styles: theme.qss
(v1.48.1 block) via objectNames only.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QProgressBar, QPushButton, QVBoxLayout, QWidget

from app.resources.icons import icon
from app.widgets.common import Pill

STATES = ("downloading", "queued", "downloaded", "failed")
ACTIVE = ("downloading", "queued")


def row_state(status: str, running: bool, queued: bool) -> str:
    """'' | downloading | queued | downloaded | failed for one row (queue first, then the saved status)."""
    if running:
        return "downloading"
    if queued:
        return "queued"
    return {"Downloaded": "downloaded", "Failed": "failed"}.get(status or "", "")


class ListDownloadCell(QWidget):
    cancelRequested = Signal()
    retryRequested = Signal()

    def __init__(self, status: str = "Pending", colors: tuple[str, str] = ("#F1F1EC", "#55554E"),
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("VideoCell")
        self.status = status
        self.colors = colors
        self.state = ""
        self.percent = 0
        self.note = ""
        self.menu: QMenu | None = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(5, 0, 5, 0)
        outer.setSpacing(0)

        self.pill = Pill(status, *colors)
        outer.addWidget(self.pill, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.progress_box = QWidget()
        self.progress_box.setObjectName("VideoCell")
        box = QVBoxLayout(self.progress_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        self.bar = QProgressBar()
        self.bar.setObjectName("ListDownloadBar")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        box.addWidget(self.bar)
        self.progress_text = QPushButton("")
        self.progress_text.setObjectName("ListDownloadText")
        self.progress_text.setFlat(True)
        self.progress_text.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.progress_text.clicked.connect(self.show_cancel_menu)
        box.addWidget(self.progress_text, alignment=Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(self.progress_box, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.bar.installEventFilter(self)

        self.queued_chip = QPushButton("  Queued")
        self.queued_chip.setObjectName("ListQueuedChip")
        self.queued_chip.setIcon(icon("clock", "#2B2B27", 14))
        self.queued_chip.setIconSize(QSize(14, 14))
        self.queued_chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.queued_chip.setToolTip("Queued - click to cancel")
        self.queued_chip.clicked.connect(self.show_cancel_menu)
        outer.addWidget(self.queued_chip, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.done_pill = QLabel("\u2713 Downloaded")
        self.done_pill.setObjectName("ListDownloadedPill")
        self.done_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.done_pill, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.failed_box = QWidget()
        self.failed_box.setObjectName("VideoCell")
        failed = QHBoxLayout(self.failed_box)
        failed.setContentsMargins(0, 0, 0, 0)
        failed.setSpacing(6)
        self.failed_label = QLabel("Failed")
        self.failed_label.setObjectName("ListFailedText")
        failed.addWidget(self.failed_label)
        dot = QLabel("\u00b7")
        dot.setObjectName("ListFailedText")
        failed.addWidget(dot)
        self.retry_button = QPushButton("Retry")
        self.retry_button.setObjectName("ListRetryButton")
        self.retry_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.retry_button.setToolTip("Download this video again")
        self.retry_button.clicked.connect(self.retryRequested)
        failed.addWidget(self.retry_button)
        failed.addStretch(1)
        outer.addWidget(self.failed_box, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addStretch(0)
        self.set_state("")

    # ------------------------------------------------------------------ state
    def set_status(self, status: str, colors: tuple[str, str]) -> None:
        """The plain pill (no download state): the saved status, e.g. back to "Pending" after a cancel."""
        if status and (status, colors) != (self.status, self.colors):
            self.status, self.colors = status, colors
            self.pill.setText(status)
            self.pill.setStyleSheet(f"background: {colors[0]}; color: {colors[1]}; border-radius: 7px; "
                                    "padding: 3px 9px; font-size: 11px; font-weight: 500;")

    def set_state(self, state: str, percent: int = 0, note: str = "", error: str = "") -> None:
        state = state if state in STATES else ""
        self.state, self.percent, self.note = state, max(0, min(100, int(percent or 0))), str(note or "")
        self.pill.setVisible(state == "")
        self.progress_box.setVisible(state == "downloading")
        self.queued_chip.setVisible(state == "queued")
        self.done_pill.setVisible(state == "downloaded")
        self.failed_box.setVisible(state == "failed")
        if state == "downloading":
            self.bar.setValue(self.percent)
            self.progress_text.setText(self.note or f"Downloading {self.percent}%")
            self.progress_text.setToolTip("Click to cancel this download")
        if state == "failed":
            self.failed_label.setToolTip(f"Download failed{': ' + error if error else ''}")

    def text(self) -> str:
        """What the cell says (tests / accessibility)."""
        return {"downloading": self.progress_text.text(), "queued": "Queued", "downloaded": "Downloaded",
                "failed": "Failed · Retry"}.get(self.state, self.pill.text())

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.bar and event.type() == event.Type.MouseButtonRelease:
            self.show_cancel_menu()
            return True
        return False

    def show_cancel_menu(self, *_args) -> QMenu | None:
        """Same small menu as the card ring: "Downloading 42%" / "Queued" header + "Cancel download"."""
        if self.state not in ACTIVE:
            return None
        if self.menu is not None:
            self.menu.close()
            self.menu.deleteLater()
        menu = QMenu(self)
        menu.setObjectName("ReelCancelMenu")
        header = menu.addAction("Queued" if self.state == "queued" else f"Downloading {self.percent}%")
        header.setEnabled(False)
        menu.addSeparator()
        cancel = menu.addAction(icon("close", "#B5544E", 15), "Cancel download")
        cancel.triggered.connect(self.cancelRequested)
        self.menu = menu
        anchor = self.queued_chip if self.state == "queued" else self.progress_text
        menu.popup(anchor.mapToGlobal(QPoint(0, anchor.height() + 2)))
        return menu
