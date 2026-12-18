"""v1.47.0 Scrape filter UI (owner-approved mockups mock_1 = Online mix popover, mock_3 = Settings > Scraping).

- ``ScrapeFilterForm``: Top videos [N] | All videos, Max videos, Min views, Min likes, Max views, Sort Newest |
  Most views, Type Shorts | Videos | Both. ``compact`` = the popover layout (two label/field pairs per row), else the
  Settings layout (labels above the fields). Counts accept "10K", "1.5M"; empty / "∞" = no limit / off.
- ``ScrapeFilterChip``: the "Scrape: Top 30 ▾" chip in the Online mix strip.
- ``ScrapeFilterPopover``: Qt.Popup under the chip with the compact form + Apply / Save as default.

Semantics: ``app.services.scrape_filter``. Styles: theme.qss (v1.47.0 block, objectNames Scrape*).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import icon
from app.services import scrape_filter as sf
from app.widgets import popup_position


class Segment(QFrame):
    """Pill segment of exclusive options (lime = picked). ``changed(value)``."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str, parent: QWidget | None = None, height: int = 34):
        super().__init__(parent)
        self.setObjectName("ScrapeSegment")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            button = QPushButton(text)
            button.setObjectName("ScrapeSegmentButton")
            button.setCheckable(True)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setFixedHeight(height - 6)
            button.clicked.connect(lambda _c=False, k=key: self._pick(k))
            self.group.addButton(button)
            self.buttons[key] = button
            layout.addWidget(button, stretch=1)
        self.setFixedHeight(height)
        self.set_value(value)

    def _pick(self, key: str) -> None:
        self.set_value(key)
        self.changed.emit(key)

    def set_value(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def value(self) -> str:
        return next((key for key, button in self.buttons.items() if button.isChecked()), "")


class ModeSegment(QFrame):
    """[ Top videos (30) | All videos ] - the Top pill carries the N field (mockups)."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None, height: int = 40):
        super().__init__(parent)
        self.setObjectName("ScrapeSegment")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.top_pill = QFrame()
        self.top_pill.setObjectName("ScrapeTopPill")
        self.top_pill.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        pill = QHBoxLayout(self.top_pill)
        pill.setContentsMargins(10, 0, 10, 0)
        pill.setSpacing(8)
        pill.addStretch(1)
        self.top_label = QLabel("Top videos")
        self.top_label.setObjectName("ScrapeTopLabel")
        pill.addWidget(self.top_label)
        self.top_field = QLineEdit(str(sf.DEFAULT_TOP_N))
        self.top_field.setObjectName("ScrapeTopField")
        self.top_field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.top_field.setFixedSize(46, height - 14)
        self.top_field.setToolTip("How many of the newest videos (profile order) are read")
        self.top_field.textEdited.connect(lambda _t: self.set_mode(sf.TOP))
        pill.addWidget(self.top_field)
        pill.addStretch(1)
        layout.addWidget(self.top_pill, stretch=1)
        self.all_button = QPushButton("All videos")
        self.all_button.setObjectName("ScrapeSegmentButton")
        self.all_button.setCheckable(True)
        self.all_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.all_button.setFixedHeight(height - 6)
        self.all_button.clicked.connect(lambda: self.set_mode(sf.ALL))
        layout.addWidget(self.all_button, stretch=1)
        self.setFixedHeight(height)
        self.mode = sf.TOP
        self.set_mode(sf.TOP)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self.top_pill.geometry().contains(event.position().toPoint()):
            self.set_mode(sf.TOP)
            self.top_field.setFocus()
        super().mousePressEvent(event)

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in (sf.TOP, sf.ALL) else sf.TOP
        top = self.mode == sf.TOP
        self.top_pill.setProperty("active", top)
        self.all_button.setChecked(not top)
        for widget in (self.top_pill, self.top_label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.changed.emit()


class ScrapeFilterForm(QWidget):
    """Every filter control. ``filter()`` / ``set_filter()``."""

    changed = Signal()

    def __init__(self, compact: bool = True, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ScrapeFilterForm")
        self.compact = compact
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10 if compact else 14)
        self.mode = ModeSegment(height=40 if compact else 52)
        self.mode.changed.connect(self._mode_changed)
        layout.addWidget(self.mode)

        self.fields: dict[str, QLineEdit] = {}
        specs = (("max_videos", "Max videos", "∞"), ("min_views", "Min views", "0"),
                 ("min_likes", "Min likes", "0"), ("max_views", "Max views", "∞"))
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        if compact:
            box = QFrame()
            box.setObjectName("ScrapeFieldsBox")
            grid = QGridLayout(box)
            grid.setContentsMargins(12, 8, 12, 8)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(8)
        else:
            grid.setHorizontalSpacing(24)
            grid.setVerticalSpacing(6)
        for index, (key, caption, placeholder) in enumerate(specs):
            label = QLabel(caption)
            label.setObjectName("ScrapeFieldLabel")
            field = QLineEdit()
            field.setObjectName("ScrapeField")
            field.setPlaceholderText(placeholder)
            field.setFixedHeight(32 if compact else 40)
            field.setToolTip("Numbers like 500, 10K or 1.5M. Empty = " + ("no limit" if placeholder == "∞" else "off"))
            field.textEdited.connect(lambda _t: self.changed.emit())
            self.fields[key] = field
            row, column = divmod(index, 2)
            if compact:
                grid.addWidget(label, row, column * 2)
                grid.addWidget(field, row, column * 2 + 1)
                field.setFixedWidth(84)
            else:
                grid.addWidget(label, row * 2, column)
                grid.addWidget(field, row * 2 + 1, column)
        if compact:
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(2, 1)
            layout.addWidget(box)
        else:
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            layout.addLayout(grid)

        self.sort = Segment([(sf.SORT_NEWEST, "Newest"), (sf.SORT_VIEWS, "Most views")], sf.SORT_NEWEST,
                            height=38 if compact else 46)
        self.kind = Segment([(sf.KIND_SHORTS, "Shorts"), (sf.KIND_VIDEOS, "Videos"), (sf.KIND_BOTH, "Both")],
                            sf.KIND_BOTH, height=38 if compact else 46)
        self.kind.setToolTip("YouTube: which channel tabs are read. TikTok / Instagram / Facebook list short videos only.")
        self.sort.setToolTip("Newest = profile order. Most views sorts the kept videos (Top N sorts those N).")
        for caption, segment in (("Sort", self.sort), ("Type", self.kind)):
            segment.changed.connect(lambda _v: self.changed.emit())
            label = QLabel(caption + (":" if compact else ""))
            label.setObjectName("ScrapeRowLabel")
            if compact:
                row = QHBoxLayout()
                row.setSpacing(10)
                label.setFixedWidth(52)
                row.addWidget(label)
                row.addWidget(segment, stretch=1)
                layout.addLayout(row)
            else:
                layout.addWidget(label)
                layout.addWidget(segment)
        self.set_filter(sf.DEFAULT_FILTER)

    def _mode_changed(self) -> None:
        self.fields["max_videos"].setEnabled(self.mode.mode == sf.ALL)
        self.fields["max_videos"].setToolTip("Only with All videos: keep at most N (with a filter: the first N matching)")
        self.changed.emit()

    def set_filter(self, flt: sf.ScrapeFilter) -> None:
        flt = flt.normalized()
        self.mode.top_field.setText(str(flt.top_n))
        self.mode.set_mode(flt.mode)
        for key in self.fields:
            value = getattr(flt, key)
            self.fields[key].setText(sf.format_limit(value, "") if value else "")
        self.sort.set_value(flt.sort)
        self.kind.set_value(flt.kind)
        self._mode_changed()

    def filter(self) -> sf.ScrapeFilter:
        top = sf.parse_count(self.mode.top_field.text()) or sf.DEFAULT_TOP_N
        return sf.ScrapeFilter(mode=self.mode.mode, top_n=top,
                               max_videos=sf.parse_count(self.fields["max_videos"].text()),
                               min_views=sf.parse_count(self.fields["min_views"].text()),
                               max_views=sf.parse_count(self.fields["max_views"].text()),
                               min_likes=sf.parse_count(self.fields["min_likes"].text()),
                               sort=self.sort.value() or sf.SORT_NEWEST,
                               kind=self.kind.value() or sf.KIND_BOTH).normalized()


class ScrapeFilterChip(QPushButton):
    """"Scrape: Top 30 ▾" (lime outline, filter icon, chevron drawn on the right)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ScrapeFilterChip")
        self.setIcon(icon("filter", "#171717", 14))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(30)
        self.open = False
        self.set_filter(sf.DEFAULT_FILTER)

    def set_filter(self, flt: sf.ScrapeFilter, own: bool = False) -> None:
        self.setText(f" Scrape: {flt.summary()}")
        self.setToolTip("Scrape filter for this asset's linked creators" + (" (this asset's own filter)" if own
                                                                            else " (the default filter)"))
        self.setMinimumWidth(self.fontMetrics().horizontalAdvance(self.text()) + 58)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#171717"))
        center = QPointF(self.width() - 15, self.height() / 2)
        if self.open:
            points = [center + QPointF(-4, 2), center + QPointF(4, 2), center + QPointF(0, -3)]
        else:
            points = [center + QPointF(-4, -2), center + QPointF(4, -2), center + QPointF(0, 3)]
        painter.drawPolygon(QPolygonF(points))
        painter.end()


class ScrapeFilterPopover(QFrame):
    """The mock_1 popover: "Scrape filter", the compact form, Apply + Save as default."""

    applied = Signal(object)          # ScrapeFilter
    savedDefault = Signal(object)     # ScrapeFilter

    WIDTH = 392

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("ScrapeFilterPopover")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(self.WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(12)
        title = QLabel("Scrape filter")
        title.setObjectName("ScrapeFilterTitle")
        layout.addWidget(title)
        self.form = ScrapeFilterForm(compact=True)
        layout.addWidget(self.form)
        self.note = QLabel("")
        self.note.setObjectName("ScrapeFilterNote")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.apply_button = QPushButton("Apply")
        self.apply_button.setObjectName("ScrapeApplyButton")
        self.apply_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.apply_button.setFixedHeight(40)
        self.apply_button.clicked.connect(self._apply)
        buttons.addWidget(self.apply_button, stretch=1)
        self.default_button = QPushButton("Save as default")
        self.default_button.setObjectName("ScrapeDefaultButton")
        self.default_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.default_button.setFixedHeight(40)
        self.default_button.clicked.connect(self._save_default)
        buttons.addWidget(self.default_button, stretch=1)
        layout.addLayout(buttons)
        self.chip: ScrapeFilterChip | None = None

    def open_for(self, chip: ScrapeFilterChip, flt: sf.ScrapeFilter, note: str = "") -> None:
        self.chip = chip
        self.form.set_filter(flt)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.adjustSize()
        size = (self.width(), self.height())
        (_x, y, _w, _h), _side = popup_position.place_dropdown(chip, size, gap=6, match_width=False,
                                                                min_height=size[1])
        # right edges aligned with the chip (mockup): the popover opens under it, towards the grid
        x = chip.mapToGlobal(chip.rect().topRight()).x() - size[0]
        window = chip.window()
        if window is not None:
            x = max(window.mapToGlobal(window.rect().topLeft()).x() + 8, x)
        self.move(x, y)
        chip.open = True
        chip.update()
        self.show()
        self.raise_()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().hideEvent(event)
        if self.chip is not None:
            self.chip.open = False
            self.chip.update()

    def _apply(self) -> None:
        flt = self.form.filter()
        self.hide()
        self.applied.emit(flt)

    def _save_default(self) -> None:
        flt = self.form.filter()
        self.hide()
        self.savedDefault.emit(flt)
