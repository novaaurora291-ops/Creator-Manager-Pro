"""Shared pagination bar (v1.23.0) - used by the Creators card grid and (v1.35.0, ``compact=True``, left-aligned
footer) the Video Manager Grid / List views.

Layout (centred under the cards grid)::

    Showing 1–30 of 34 creators   [ < ]  [ 1 ]  2   [ > ]   [ 30 / page  v ]

* ``page_numbers`` lists the page buttons with "…" gaps (moved here from the Video Manager, which still uses it).
* ``page_bounds`` clamps the page and returns the slice for one page; ``showing_text`` builds the live counter.
* ``PaginationBar.set_state(total, page, size)`` redraws it; ``pageRequested`` / ``pageSizeChanged`` tell the page.
Styles: ``app/styles/theme.qss`` (``QFrame#PaginationBar`` block).
"""

from __future__ import annotations

from math import ceil

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from app import theme
from app.resources.icons import icon

PAGE_SIZES = (12, 24, 30, 60, 100)
DEFAULT_PAGE_SIZE = 30


def page_numbers(current: int, total: int) -> list[int | None]:
    """1 … 4 5 6 … 69 (None = gap). Up to 7 pages are all listed."""
    if total <= 7:
        return list(range(1, total + 1))
    shown = sorted({1, total, *range(max(current - 1, 1), min(current + 1, total) + 1)})
    if current <= 3:
        shown = sorted({*range(1, 5), total})
    elif current >= total - 2:
        shown = sorted({1, *range(total - 3, total + 1)})
    result: list[int | None] = []
    for page in shown:
        if result and page - result[-1] > 1:
            result.append(None)
        result.append(page)
    return result


def total_pages(total: int, size: int) -> int:
    return max(1, ceil(max(total, 0) / max(size, 1)))


def page_bounds(total: int, page: int, size: int) -> tuple[int, int, int, int]:
    """(clamped page, start index, end index (exclusive), page count) for ``total`` items."""
    pages = total_pages(total, size)
    page = max(1, min(page, pages))
    start = (page - 1) * size
    return page, start, min(start + size, total), pages


def showing_text(total: int, start: int, end: int, noun: str = "creators") -> str:
    """"Showing 1–30 of 34 creators" (``start`` = 0-based index of the first item on the page)."""
    if total <= 0:
        return f"Showing 0 of 0 {noun}"
    return f"Showing {start + 1}–{end} of {total} {noun}"


class PageSizeCombo(QComboBox):
    """"30 / page" combo with the app's hand-drawn chevron."""

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.c("#668E39" if self.underMouse() else "#171717")) if self.isEnabled() else QColor(theme.c("#A3A39B"))
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 16, self.height() / 2)
        painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
        painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()


class PaginationBar(QFrame):
    """Live counter, Previous / page numbers / Next, and the page-size selector."""

    pageRequested = Signal(int)
    pageSizeChanged = Signal(int)

    def __init__(self, noun: str = "creators", sizes: tuple[int, ...] = PAGE_SIZES, size: int = DEFAULT_PAGE_SIZE,
                 parent: QWidget | None = None, compact: bool = False):
        super().__init__(parent)
        self.setObjectName("PaginationBar")
        self.noun = noun
        self.page = 1
        self.pages = 1
        self.total = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 2)
        layout.setSpacing(8 if compact else 10)
        self.compact = compact   # v1.35.0 Video Manager: tighter gaps, left-aligned footer group
        self.counter = QLabel(showing_text(0, 0, 0, noun))
        self.counter.setObjectName("PaginationCounter")
        layout.addWidget(self.counter)
        layout.addSpacing(6 if compact else 8)
        self.prev_button = self._nav_button("chevron-left", "Previous page")
        self.prev_button.clicked.connect(lambda: self.pageRequested.emit(self.page - 1))
        layout.addWidget(self.prev_button)
        self.numbers_layout = QHBoxLayout()
        self.numbers_layout.setContentsMargins(0, 0, 0, 0)
        self.numbers_layout.setSpacing(8)
        layout.addLayout(self.numbers_layout)
        self.next_button = self._nav_button("chevron-right", "Next page")
        self.next_button.clicked.connect(lambda: self.pageRequested.emit(self.page + 1))
        layout.addWidget(self.next_button)
        layout.addSpacing(4 if compact else 8)
        self.size_combo = PageSizeCombo()
        self.size_combo.setObjectName("PageSizeCombo")
        self.size_combo.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        for value in sizes:
            self.size_combo.addItem(f"{value} / page", value)
        self.size_combo.setFixedSize(124, 34)
        self.size_combo.setToolTip(f"{noun.capitalize()} per page")
        self.set_page_size(size, emit=False)
        self.size_combo.currentIndexChanged.connect(self._size_chosen)
        layout.addWidget(self.size_combo)
        self.page_buttons: list[QPushButton] = []

    @staticmethod
    def _nav_button(name: str, tooltip: str) -> QPushButton:
        button = QPushButton()
        button.setObjectName("PageNavButton")
        button.setIcon(icon(name, "#171717", 16))
        button.setToolTip(tooltip)
        button.setFixedSize(34, 34)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def page_size(self) -> int:
        return int(self.size_combo.currentData() or DEFAULT_PAGE_SIZE)

    def set_page_size(self, size: int, emit: bool = True) -> None:
        index = self.size_combo.findData(size)
        if index < 0:
            self.size_combo.addItem(f"{size} / page", size)
            index = self.size_combo.count() - 1
        if not emit:
            self.size_combo.blockSignals(True)
        self.size_combo.setCurrentIndex(index)
        if not emit:
            self.size_combo.blockSignals(False)

    def _size_chosen(self, _index: int) -> None:
        self.pageSizeChanged.emit(self.page_size())

    def set_state(self, total: int, page: int, size: int) -> None:
        page, start, end, pages = page_bounds(total, page, size)
        self.total, self.page, self.pages = total, page, pages
        self.counter.setText(showing_text(total, start, end, self.noun))
        self.prev_button.setEnabled(page > 1)
        self.next_button.setEnabled(page < pages)
        if self.page_size() != size:
            self.set_page_size(size, emit=False)
        while self.numbers_layout.count():
            item = self.numbers_layout.takeAt(0)
            if item.widget():
                item.widget().hide()  # no ghost buttons while deleteLater is pending
                item.widget().deleteLater()
        self.page_buttons = []
        for number in page_numbers(page, pages):
            if number is None:
                gap = QLabel("…")
                gap.setObjectName("PageGap")
                gap.setFixedSize(18, 34)
                gap.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.numbers_layout.addWidget(gap)
                continue
            button = QPushButton(str(number))
            button.setObjectName("PageNumberButton")
            button.setCheckable(True)
            button.setChecked(number == page)
            button.setFixedSize(34, 34)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda checked=False, value=number: self._number_clicked(value))
            self.numbers_layout.addWidget(button)
            self.page_buttons.append(button)

    def _number_clicked(self, number: int) -> None:
        for button in self.page_buttons:  # a click on the active page keeps it lime
            button.setChecked(button.text() == str(self.page))
        self.pageRequested.emit(number)

    def page_labels(self) -> list[str]:
        return [button.text() for button in self.page_buttons]

    def active_page_button(self) -> QPushButton | None:
        return next((button for button in self.page_buttons if button.isChecked()), None)
