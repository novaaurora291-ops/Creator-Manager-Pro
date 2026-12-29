"""Reports page controls (v1.39.0, owner's mockup ``image-93af6c65a143``).

``DateRangePopover``  ONE reusable date popover for the header "Last 30 Days" button and the filter-row range field:
                      presets (Today, Last 7 Days, Last 30 Days, This Month, Custom Range) on the left, From / To
                      fields + a mini month calendar on the right, Cancel / Apply at the bottom. It opens anchored under
                      the control that was clicked (above it when there is no room), inside the app window
                      (``popup_position``). Apply emits ``applied(preset, start, end)``; Cancel, Escape and an outside
                      click keep the range that was applied before.
``MiniCalendar``      the painted month grid (Mon-Sun, range in soft lime, ends in the lime accent, month arrows).
``ReportVideoThumb``  a Top 5 Videos thumbnail: the video's real frame from the shared, cached thumbnail loader
                      (``app.widgets.video_thumbs.thumbnail_provider``, keyed by video URL / local file), lightly
                      blurred, with a crisp white play mark; a neutral tile when no image exists.
``creator_icon`` / ``asset_icon``  saved profile / channel pictures (initials circle fallback) for the filter menus.
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app import ui_scale
from app.resources.icons import NEUTRAL_ICON_COLOR, icon, pixmap
from app.services.report_export import CUSTOM_LABEL, POPOVER_PRESETS, make_period
from app.widgets import popup_position

ACCENT = "#D7FF59"          # lime accent (Apply, the picked day)
ACCENT_BORDER = "#9CCB1F"
RANGE_SOFT = "#EEF8D6"      # days inside the range, selected preset
TEXT = "#171717"
MUTED = "#9A9A92"


def preset_range(preset: str, today: date | None = None) -> tuple[date, date]:
    """Inclusive (first, last) day of a preset, computed from ``today`` (the current date by default)."""
    period = make_period(preset, today=today or date.today())
    if not period.bounded:
        today = today or date.today()
        return today, today
    return period.start.date(), (period.end - timedelta(days=1)).date()


# ---------------------------------------------------------------------------------------------- filter icons
def _avatar_icon(name: str, path: str, palette: int, size: int) -> QIcon:
    from app.widgets.assets import avatar_pixmap

    image, _is_photo = avatar_pixmap(name or "?", path or "", size, palette)
    return QIcon(image)


def creator_icon(username: str, photos: dict, size: int = 20) -> QIcon:
    """The creator's saved profile picture (initials circle when there is none); "All Creators" -> users outline."""
    if not username:
        return icon("users", NEUTRAL_ICON_COLOR, size)
    name, path, palette = photos.get(username, (username.lstrip("@"), "", 0))
    return _avatar_icon(name, path, palette, size)


def asset_icon(asset_id: int | None, photos: dict, size: int = 20) -> QIcon:
    """The asset's saved channel / page picture (initials circle when there is none); "All Assets" -> outline."""
    if asset_id is None:
        return icon("grid", NEUTRAL_ICON_COLOR, size)
    name, path, palette = photos.get(asset_id, ("?", "", 0))
    return _avatar_icon(name, path, palette, size)


# ---------------------------------------------------------------------------------------------- calendar
class MiniCalendar(QWidget):
    """Painted month grid. v1.41.0: a click sets the ACTIVE field's day - ``target`` "from" (start) or "to" (end), the
    field the user tapped in the popover. Picking From moves on to To; From never ends after To (picking From after
    To moves To to that day too, picking To before From moves From) - the picked field always gets exactly the day."""

    rangeChanged = Signal(object, object)   # date, date (sorted)
    BASE = (42, 27, 34, 26)    # cell width / height, header, weekday row - design px (x the UI factor)

    @property
    def CELL_W(self) -> int:  # noqa: N802 - kept as the old constant names
        return ui_scale.px(self.BASE[0])

    @property
    def CELL_H(self) -> int:  # noqa: N802
        return ui_scale.px(self.BASE[1])

    @property
    def HEADER_H(self) -> int:  # noqa: N802
        return ui_scale.px(self.BASE[2])

    @property
    def WEEK_H(self) -> int:  # noqa: N802
        return ui_scale.px(self.BASE[3])

    def fit(self) -> None:
        self.setFixedSize(self.CELL_W * 7, self.HEADER_H + self.WEEK_H + self.CELL_H * 6)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        self.fit()          # follows the UI factor of the moment (window size / display scaling)
        super().showEvent(event)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptMiniCalendar")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        today = date.today()
        self.month = date(today.year, today.month, 1)
        self.start = self.end = today
        self.target = "from"                # v1.41.0: which field a click sets ("from" / "to")
        self.hover: date | None = None
        ui_scale.set_no_scale(self, "size")   # its size follows ui_scale.px() itself
        self.fit()

    # --------------------------------------------------------------- model
    def set_range(self, start: date, end: date, show: bool = True) -> None:
        self.start, self.end = sorted((start, end))
        if show:
            self.month = date(self.end.year, self.end.month, 1)
        self.update()

    def shift_month(self, step: int) -> None:
        year, month = self.month.year, self.month.month + step
        year += (month - 1) // 12
        month = (month - 1) % 12 + 1
        self.month = date(year, month, 1)
        self.update()

    def title(self) -> str:
        return self.month.strftime("%B %Y")

    def days(self) -> list[date]:
        """The 42 days shown (Monday first), from the leading days of the previous month."""
        first = self.month - timedelta(days=self.month.weekday())
        return [first + timedelta(days=index) for index in range(42)]

    def set_target(self, target: str, show: bool = True) -> None:
        """v1.41.0: the field the next click sets; shows that field's month."""
        self.target = "to" if target == "to" else "from"
        if show:
            day = self.end if self.target == "to" else self.start
            self.month = date(day.year, day.month, 1)
        self.update()

    def pick(self, day: date) -> None:
        if self.target == "to":
            self.end = day
            if day < self.start:
                self.start = day
        else:
            self.start = day
            if day > self.end:
                self.end = day
        if day.month != self.month.month or day.year != self.month.year:
            self.month = date(day.year, day.month, 1)
        self.update()
        self.rangeChanged.emit(self.start, self.end)

    # --------------------------------------------------------------- geometry
    def _arrow_rects(self) -> tuple[QRectF, QRectF]:
        side, height = ui_scale.px(28), self.HEADER_H - ui_scale.px(8)
        return QRectF(0, 4, side, height), QRectF(self.width() - side, 4, side, height)

    def _cell_rect(self, index: int) -> QRectF:
        row, column = divmod(index, 7)
        return QRectF(column * self.CELL_W, self.HEADER_H + self.WEEK_H + row * self.CELL_H, self.CELL_W, self.CELL_H)

    def day_at(self, point) -> date | None:
        for index, day in enumerate(self.days()):
            if self._cell_rect(index).contains(QPointF(point)):
                return day
        return None

    # --------------------------------------------------------------- events
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        position = event.position()
        previous, following = self._arrow_rects()
        if previous.contains(position):
            self.shift_month(-1)
        elif following.contains(position):
            self.shift_month(1)
        else:
            day = self.day_at(position.toPoint())
            if day is not None:
                self.pick(day)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt name
        day = self.day_at(event.position().toPoint())
        if day != self.hover:
            self.hover = day
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt name
        self.hover = None
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        steps = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -7, Qt.Key.Key_Down: 7}
        if event.key() in steps:   # arrows move the range end, Shift keeps the start (keyboard range picking)
            day = self.end + timedelta(days=steps[event.key()])
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.start, self.end = sorted((self.start, day))
            else:
                self.start = self.end = day
            self.month = date(day.year, day.month, 1)
            self.update()
            self.rangeChanged.emit(self.start, self.end)
            return
        if event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self.shift_month(-1 if event.key() == Qt.Key.Key_PageUp else 1)
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        bold = QFont(font)
        bold.setBold(True)
        # header: < Month Year >
        previous, following = self._arrow_rects()
        painter.setPen(QPen(QColor(theme.c(TEXT)), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for rect, sign in ((previous, -1), (following, 1)):
            c = rect.center()
            painter.drawLine(c + QPointF(2 * sign * -1, -5), c + QPointF(2 * sign, 0))
            painter.drawLine(c + QPointF(2 * sign, 0), c + QPointF(2 * sign * -1, 5))
        painter.setFont(bold)
        previous_rect = self._arrow_rects()[0]
        painter.drawText(QRectF(previous_rect.width(), 4, self.width() - 2 * previous_rect.width(), previous_rect.height()),
                         Qt.AlignmentFlag.AlignCenter, self.title())
        painter.setFont(font)
        for column, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            painter.setPen(QColor(theme.c("#55554E")))
            painter.drawText(QRectF(column * self.CELL_W, self.HEADER_H, self.CELL_W, self.WEEK_H),
                             Qt.AlignmentFlag.AlignCenter, name)
        today = date.today()
        for index, day in enumerate(self.days()):
            rect = self._cell_rect(index)
            in_month = day.month == self.month.month
            if not in_month and index >= 35 and self.days()[35].month != self.month.month:
                continue   # no empty sixth row of next-month days
            inside = self.start <= day <= self.end
            if inside and in_month:
                band = QRectF(rect.x(), rect.y() + 2, rect.width(), rect.height() - 4)
                painter.fillRect(band, QColor(theme.c(RANGE_SOFT)))
            if in_month and day in (self.start, self.end):
                pill = QRectF(rect.x() + 3, rect.y() + 1, rect.width() - 6, rect.height() - 2)
                painter.setPen(QPen(QColor(ACCENT_BORDER), 1))
                painter.setBrush(QColor(ACCENT))
                painter.drawRoundedRect(pill, 6, 6)
            elif in_month and day == self.hover:
                pill = QRectF(rect.x() + 3, rect.y() + 1, rect.width() - 6, rect.height() - 2)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.c("#F4F4EE")))
                painter.drawRoundedRect(pill, 6, 6)
            painter.setFont(bold if day == today and in_month else font)
            painter.setPen(QColor(theme.c(TEXT if in_month else "#C8C8C0")))
            if in_month:
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(day.day))
        painter.end()


class DateField(QLineEdit):
    """From / To field: "13 Nov 2026" + a calendar mark. Typing a valid date (Enter / leaving the field) emits
    ``dateChanged`` and switches the popover to Custom Range; an invalid entry snaps back to the last valid date."""

    dateChanged = Signal(QDate)
    activated = Signal()     # v1.41.0: the user tapped / focused this field -> the calendar sets this field
    FORMAT = "d MMM yyyy"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptDateEdit")
        self.setMinimumWidth(130)
        self._date = QDate.currentDate()
        self.setText(self._date.toString(self.FORMAT))
        self.editingFinished.connect(self._parse)
        self.setProperty("active", "false")

    def set_active(self, active: bool) -> None:
        value = "true" if active else "false"
        if self.property("active") != value:
            self.setProperty("active", value)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().mousePressEvent(event)
        self.activated.emit()

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self.activated.emit()

    def date(self) -> QDate:
        return QDate(self._date)

    def setDate(self, value: QDate) -> None:  # noqa: N802 - QDateEdit-like API
        changed = value != self._date
        self._date = QDate(value)
        self.setText(value.toString(self.FORMAT))
        if changed:
            self.dateChanged.emit(QDate(value))

    def _parse(self) -> None:
        text = self.text().strip()
        for fmt in (self.FORMAT, "d MMMM yyyy", "yyyy-MM-dd", "d/M/yyyy", "d.M.yyyy"):
            value = QDate.fromString(text, fmt)
            if value.isValid():
                self.setDate(value)
                return
        self.setText(self._date.toString(self.FORMAT))

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        size = 16
        painter.drawPixmap(self.width() - size - 10, (self.height() - size) // 2, pixmap("calendar", "#3C3C37", size))
        painter.end()


# ---------------------------------------------------------------------------------------------- popover
class DateRangePopover(QFrame):
    """The one Reports date popover (see module docstring)."""

    applied = Signal(str, object, object)   # preset ("Custom" for Custom Range), first day, last day

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setObjectName("RptDatePopover")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.anchor: QWidget | None = None
        self.preset = "Last 30 Days"
        self.side = "below"
        self._syncing = False
        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 12, 14, 12)
        outer.setSpacing(12)

        presets = QVBoxLayout()
        presets.setSpacing(4)
        self.preset_group = QButtonGroup(self)
        self.preset_group.setExclusive(True)
        self.preset_buttons: dict[str, QPushButton] = {}
        for preset in POPOVER_PRESETS:
            button = QPushButton(CUSTOM_LABEL if preset == "Custom" else preset)
            button.setObjectName("RptDatePreset")
            button.setCheckable(True)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setMinimumSize(118, 34)
            button.clicked.connect(lambda _checked=False, p=preset: self.choose_preset(p))
            self.preset_group.addButton(button)
            self.preset_buttons[preset] = button
            presets.addWidget(button)
        presets.addStretch(1)
        outer.addLayout(presets)
        divider = QFrame()
        divider.setObjectName("RptDateDivider")
        divider.setFixedWidth(1)
        outer.addWidget(divider)

        right = QVBoxLayout()
        right.setSpacing(8)
        fields = QHBoxLayout()
        fields.setSpacing(12)
        self._field_boxes: list[QWidget] = []
        self.from_edit = self._date_field()
        self.to_edit = self._date_field()
        for caption, edit in (("From", self.from_edit), ("To", self.to_edit)):
            column = QVBoxLayout()
            column.setSpacing(4)
            label = QLabel(caption)
            label.setObjectName("RptDateCaption")
            column.addWidget(label)
            column.addWidget(edit)
            fields.addLayout(column)
        right.addLayout(fields)
        self.calendar = MiniCalendar()
        self.calendar.rangeChanged.connect(self._calendar_changed)
        right.addWidget(self.calendar, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addStretch(1)   # v1.41.0: spare height under the calendar, captions stay right on their fields
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("RptDateCancel")
        self.apply_button = QPushButton("Apply")
        self.apply_button.setObjectName("RptDateApply")
        for button in (self.cancel_button, self.apply_button):
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setMinimumSize(76, 32)
            buttons.addWidget(button)
        self.cancel_button.clicked.connect(self.cancel)
        self.apply_button.clicked.connect(self.apply)
        right.addLayout(buttons)
        outer.addLayout(right)
        self.from_edit.dateChanged.connect(lambda _d: self._fields_changed("from"))
        self.to_edit.dateChanged.connect(lambda _d: self._fields_changed("to"))
        # v1.41.0: tap From -> calendar clicks set From; tap To -> they set To (the active field is highlighted)
        self.from_edit.activated.connect(lambda: self.set_target("from"))
        self.to_edit.activated.connect(lambda: self.set_target("to"))
        self.set_target("from", show=False)

    def _date_field(self) -> QLineEdit:
        edit = DateField(self)
        self._field_boxes.append(edit)
        return edit

    # --------------------------------------------------------------- state
    @property
    def target(self) -> str:
        return self.calendar.target

    def set_target(self, target: str, show: bool = True) -> None:
        """v1.41.0: which field the next calendar click sets ("from" / "to"); that field is highlighted."""
        self.calendar.set_target(target, show)
        self.from_edit.set_active(self.calendar.target == "from")
        self.to_edit.set_active(self.calendar.target == "to")

    def range(self) -> tuple[date, date]:
        return self.calendar.start, self.calendar.end

    def set_state(self, preset: str, start: date, end: date) -> None:
        self.preset = preset if preset in POPOVER_PRESETS else "Custom"
        self.preset_buttons[self.preset].setChecked(True)
        self._show_range(start, end)

    def _show_range(self, start: date, end: date) -> None:
        self._syncing = True
        try:
            self.calendar.set_range(start, end)
            first, last = self.calendar.start, self.calendar.end
            self.from_edit.setDate(QDate(first.year, first.month, first.day))
            self.to_edit.setDate(QDate(last.year, last.month, last.day))
        finally:
            self._syncing = False

    def choose_preset(self, preset: str) -> None:
        self.preset = preset
        self.preset_buttons[preset].setChecked(True)
        if preset != "Custom":
            self._show_range(*preset_range(preset))
        else:
            self.calendar.setFocus()

    def _to_custom(self) -> None:
        self.preset = "Custom"
        self.preset_buttons["Custom"].setChecked(True)

    def _calendar_changed(self, start: date, end: date) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self.from_edit.setDate(QDate(start.year, start.month, start.day))
            self.to_edit.setDate(QDate(end.year, end.month, end.day))
        finally:
            self._syncing = False
        self._to_custom()
        if self.calendar.target == "from":
            self.set_target("to", show=False)   # v1.41.0: From picked -> the next click sets To

    def _fields_changed(self, changed: str = "") -> None:
        """A typed From / To: the typed field keeps its day; the other follows only when From would end after To."""
        if self._syncing:
            return
        first, last = self.from_edit.date().toPython(), self.to_edit.date().toPython()
        if first > last:
            first, last = (first, first) if changed != "to" else (last, last)
        self._syncing = True
        try:
            self.calendar.set_range(first, last)
            self.from_edit.setDate(QDate(first.year, first.month, first.day))
            self.to_edit.setDate(QDate(last.year, last.month, last.day))
        finally:
            self._syncing = False
        self._to_custom()

    # --------------------------------------------------------------- open / close
    def open_for(self, anchor: QWidget, preset: str, start: date, end: date) -> None:
        """Show anchored under ``anchor`` (above it without room below), inside the app window."""
        self.anchor = anchor
        self.set_state(preset, start, end)
        self.set_target("from", show=False)   # v1.41.0: a fresh open starts with From
        self.adjustSize()
        self._place()
        self.show()
        self._place()          # the UI scaler may resize the popover on show: re-place with its real size
        QTimer.singleShot(0, self._place)
        self.raise_()
        self.activateWindow()
        self.preset_buttons[self.preset].setFocus()

    def _place(self) -> None:
        if self.anchor is None:
            return
        hint, minimum = self.sizeHint(), self.minimumSizeHint()
        size = (max(hint.width(), minimum.width(), self.width() if self.isVisible() else 0),
                max(hint.height(), minimum.height(), self.height() if self.isVisible() else 0))
        (x, y, width, height), self.side = popup_position.place_dropdown(self.anchor, size, gap=6, match_width=False,
                                                                          min_height=size[1])
        self.setProperty("cmpPopupSide", self.side)
        if (self.x(), self.y(), self.width(), self.height()) != (x, y, width, height):
            self.setGeometry(x, y, width, height)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        if self.isVisible() and event.oldSize().isValid() and event.oldSize() != event.size():
            QTimer.singleShot(0, self._place)

    def apply(self) -> None:
        first, last = self.range()
        if first > last:
            first, last = last, first
        self.hide()
        self.applied.emit(self.preset, first, last)

    def cancel(self) -> None:
        self.hide()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() == Qt.Key.Key_Escape:
            self.cancel()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.apply()
            return
        super().keyPressEvent(event)


# ---------------------------------------------------------------------------------------------- thumbnails
def soft_blur(image: QImage, width: int, height: int, factor: int = 4) -> QImage:
    """A light blur: cover-crop to the target, shrink by ``factor`` and scale back up smoothly."""
    scaled = image.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                          Qt.TransformationMode.SmoothTransformation)
    x, y = max(0, (scaled.width() - width) // 2), max(0, (scaled.height() - height) // 2)
    cropped = scaled.copy(x, y, width, height)
    small = cropped.scaled(max(1, width // factor), max(1, height // factor), Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    return small.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


class ReportVideoThumb(QLabel):
    """Top 5 Videos thumbnail: the real (cached) frame, lightly blurred, with a white play mark; neutral fallback."""

    SIZE = QSize(46, 24)

    def __init__(self, video, parent: QWidget | None = None, provider=None):
        super().__init__(parent)
        self.setObjectName("RptVideoThumb")
        self.setFixedSize(self.SIZE)
        self.has_photo = False
        self.key = ""
        self._render(None)
        if provider is None:
            from app.widgets.video_thumbs import thumbnail_provider

            provider = thumbnail_provider()
        self.provider = provider
        provider.ready.connect(self._ready)
        self.key = provider.request(getattr(video, "url", "") or "", getattr(video, "local_path", "") or "",
                                    getattr(video, "thumbnail_url", "") or "", getattr(video, "thumbnail_path", "") or "")
        cached = provider.image(self.key) if self.key else None
        if cached is not None and not cached.isNull():
            self._render(cached)

    def _ready(self, key: str, image: QImage) -> None:
        if key and key == self.key and not image.isNull():
            self._render(image)

    def _render(self, image: QImage | None) -> None:
        width, height, scale = self.SIZE.width(), self.SIZE.height(), 3
        canvas = QPixmap(width * scale, height * scale)
        canvas.setDevicePixelRatio(scale)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, width, height), 5, 5)
        painter.setClipPath(clip)
        self.has_photo = image is not None and not image.isNull()
        if self.has_photo:
            blurred = soft_blur(image, width * scale, height * scale)
            blurred.setDevicePixelRatio(scale)
            painter.drawImage(QPointF(0, 0), blurred)
            painter.fillRect(QRectF(0, 0, width, height), QColor(0, 0, 0, 46))   # keeps the white mark readable
        else:
            painter.fillRect(QRectF(0, 0, width, height), QColor(theme.c("#D9D9D2")))
        painter.setClipping(False)
        center = QPointF(width / 2 + 1, height / 2)
        triangle = QPolygonF([center + QPointF(-4, -6), center + QPointF(-4, 6), center + QPointF(6, 0)])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawPolygon(triangle.translated(0, 0.8))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawPolygon(triangle)
        painter.end()
        self.setPixmap(canvas)


class DateTriggerButton(QPushButton):
    """Header "Last 30 Days" button: calendar icon, label, a painted chevron (up while the popover is open)."""

    def __init__(self, object_name: str = "RptPresetButton", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setIcon(icon("calendar", "#3C3C37", 20))
        self.setIconSize(QSize(20, 20))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme.c(TEXT)), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        c = QPointF(self.width() - 22, self.height() / 2)
        painter.drawLine(c + QPointF(-4, -2), c + QPointF(0, 2))
        painter.drawLine(c + QPointF(0, 2), c + QPointF(4, -2))
        painter.end()
