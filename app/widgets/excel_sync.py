"""Widgets for the Excel Sync page (styles live in app/styles/excel_sync.qss, object names start with "Xs")."""

from datetime import date, datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.resources.icons import icon, pixmap
from app.services import excel_sync as xs
from app.widgets.common import ElidedLabel, IconLabel
from app.widgets.gemini_card import ToggleSwitch

INK = "#171717"
MUTED = "#5F5F58"
GREEN_ICON = "#2F5D16"

# pill colours: background, text
PILLS = {
    "Mapped": ("#E9F9CF", "#4C7A1C"),
    "Missing columns": ("#FFE9E6", "#B8432F"),
    "Not found": ("#FFE9E6", "#B8432F"),
    "Not linked": ("#F1F1EC", "#66665E"),
    "Healthy": ("#E9F9CF", "#4C7A1C"),
    "Locked": ("#FFE9E6", "#B8432F"),
    "Invalid": ("#FFE9E6", "#B8432F"),
    "Missing": ("#FFE9E6", "#B8432F"),
    "Needs attention": ("#FFF1D6", "#9A6412"),
    xs.UPDATE: ("#E4F1FD", "#2E6DA4"),
    xs.ADD_TOOL: ("#E9F9CF", "#4C7A1C"),
    xs.ADD_EXCEL: ("#E9F9CF", "#4C7A1C"),
    xs.LINK: ("#EFE7FB", "#6C46B3"),
    xs.CONFLICT: ("#FFE9E6", "#B8432F"),
    xs.MISSING_EXCEL: ("#FFF1D6", "#9A6412"),
    xs.MISSING_TOOL: ("#FFF1D6", "#9A6412"),
    xs.DUPLICATE: ("#EFE7FB", "#6C46B3"),
    xs.INVALID: ("#F1F1EC", "#66665E"),
    "Pending": ("#FFF1D6", "#9A6412"),
    "Ready": ("#E4F1FD", "#2E6DA4"),
    "Skipped": ("#F1F1EC", "#66665E"),
    "Needs decision": ("#FFE9E6", "#B8432F"),
}

SHEET_ICONS = {"Videos": "play", "Creators": "user", "My Assets": "layers", "Sync History": "clock"}
ACTIVITY_ICONS = {"Videos": "play", "Creators": "user", "My Assets": "layers", "history": "clock",
                  "backup": "database", "sync": "refresh", "error": "close", "workbook": "file",
                  "validate": "check-circle", "auto": "refresh"}


def friendly_time(value: str, now: datetime | None = None) -> str:
    """ISO timestamp -> 'Today, 6:42 PM' / 'Yesterday, 9:10 AM' / '3 Dec, 6:42 PM'. Empty -> 'Never'."""
    if not value:
        return "Never"
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    now = now or datetime.now()
    clock = moment.strftime("%I:%M %p").lstrip("0")
    if moment.date() == now.date():
        return f"Today, {clock}"
    if moment.date() == now.date() - timedelta(days=1):
        return f"Yesterday, {clock}"
    day = moment.strftime("%d %b").lstrip("0")
    if moment.year != now.year:
        day += moment.strftime(" %Y")
    return f"{day}, {clock}"


def short_time(value: str, now: datetime | None = None) -> str:
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    now = now or datetime.now()
    clock = moment.strftime("%I:%M %p").lstrip("0")
    return clock if moment.date() == now.date() else moment.strftime("%d %b").lstrip("0")


class TickBox(QAbstractButton):
    """Lime check box drawn in code (rounded square + white tick when checked)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(18, 18)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def sizeHint(self) -> QSize:
        return QSize(18, 18)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = self.isChecked()
        enabled = self.isEnabled()
        painter.setPen(QPen(QColor(theme.c("#79B33A" if on else ("#CFCFC6" if enabled else "#E3E3DC"))), 1))
        painter.setBrush(QColor(theme.c("#8BC34A" if on else ("#FFFFFF" if enabled else "#F4F4EF"))))
        painter.drawRoundedRect(box, 4, 4)
        if on:
            painter.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            w = self.width()
            painter.drawPolyline([QPointF(w * 0.26, w * 0.52), QPointF(w * 0.43, w * 0.69), QPointF(w * 0.75, w * 0.33)])


def cell(widget: QWidget, width: int) -> QWidget:
    """Fixed-width table cell (so header and rows line up); width 0 = the stretching column."""
    if not width:
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, widget.sizePolicy().verticalPolicy())
        widget.setMinimumWidth(0)
        return widget
    holder = QWidget()
    holder.setFixedWidth(width)
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    layout.addStretch(1)
    return holder


def table_row_layout(frame: QFrame, widgets, columns, margins=(8, 6, 8, 6)) -> QHBoxLayout:
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(8)
    for widget, (_, width) in zip(widgets, columns):
        layout.addWidget(cell(widget, width), 0 if width else 1)
    return layout


class XsPill(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsPill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_text(text)

    def set_text(self, text: str, kind: str | None = None) -> None:
        self.setText(text)
        background, color = PILLS.get(kind or text, ("#F1F1EC", "#55554E"))
        self.setStyleSheet(f"background:{background};color:{color};border-radius:6px;padding:3px 10px;"
                           "font-size:12px;font-weight:600;")


class ExcelBadge(QWidget):
    """Green spreadsheet tile with a white X (drawn in code, no binary asset)."""

    def __init__(self, size: int = 52, connected: bool = True, parent: QWidget | None = None):
        super().__init__(parent)
        self.connected = connected
        self.setFixedSize(size, size)

    def set_connected(self, connected: bool) -> None:
        self.connected = connected
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.c("#F0FFCC")))
        painter.drawRoundedRect(QRectF(0, 0, w, w), 11, 11)
        sheet = QRectF(w * 0.36, w * 0.22, w * 0.42, w * 0.56)
        painter.setBrush(QColor(theme.c("#FFFFFF")))
        painter.setPen(QPen(QColor(theme.c("#1D6F42" if self.connected else "#9A9A90")), 1.4))
        painter.drawRoundedRect(sheet, 3, 3)
        for i in range(1, 4):
            y = sheet.top() + sheet.height() * i / 4
            painter.drawLine(int(sheet.left() + 4), int(y), int(sheet.right() - 4), int(y))
        front = QRectF(w * 0.2, w * 0.3, w * 0.36, w * 0.4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#1D6F42" if self.connected else "#9A9A90"))
        painter.drawRoundedRect(front, 3, 3)
        painter.setPen(QPen(QColor("#FFFFFF"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        inset = front.width() * 0.3
        painter.drawLine(int(front.left() + inset), int(front.top() + inset * 0.85),
                         int(front.right() - inset), int(front.bottom() - inset * 0.85))
        painter.drawLine(int(front.right() - inset), int(front.top() + inset * 0.85),
                         int(front.left() + inset), int(front.bottom() - inset * 0.85))


class XsIconTile(QFrame):
    def __init__(self, name: str, size: int = 52, icon_size: int = 26, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsIconTile")
        self.setFixedSize(size, size)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(IconLabel(name, icon_size, GREEN_ICON), alignment=Qt.AlignmentFlag.AlignCenter)


class XsCard(QFrame):
    def __init__(self, title: str = "", subtitle: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsCard")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 14, 18, 16)
        self.body.setSpacing(10)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        if title:
            self.title = QLabel(title)
            self.title.setObjectName("XsCardTitle")
            titles.addWidget(self.title)
        if subtitle:
            self.subtitle = QLabel(subtitle)
            self.subtitle.setObjectName("XsCardSubtitle")
            self.subtitle.setWordWrap(True)
            titles.addWidget(self.subtitle)
        self.header.addLayout(titles, 1)
        if title or subtitle:
            self.body.addLayout(self.header)


class StatTile(QFrame):
    """Summary card: icon tile + caption + big value + small detail line."""

    def __init__(self, caption: str, icon_name: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsStatCard")
        self.setMinimumHeight(98)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(14)
        self.badge = ExcelBadge(52) if not icon_name else XsIconTile(icon_name)
        layout.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        self.caption = QLabel(caption)
        self.caption.setObjectName("XsStatCaption")
        self.value = QLabel("—")
        self.value.setObjectName("XsStatValue")
        self.detail = ElidedLabel("")
        self.detail.setObjectName("XsStatDetail")
        texts.addWidget(self.caption)
        texts.addWidget(self.value)
        texts.addWidget(self.detail)
        layout.addLayout(texts, 1)

    def set_values(self, value: str, detail: str = "") -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))


class SmallIconButton(QToolButton):
    def __init__(self, name: str, tooltip: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsRowAction")
        self.setIcon(icon(name, INK, 16))
        self.setIconSize(QSize(16, 16))
        self.setFixedSize(30, 30)
        self.setToolTip(tooltip)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))


SHEET_COLUMNS = (("", 24), ("#", 20), ("Sheet", 0), ("Mapping Status", 112), ("Rows", 78), ("Last Synced", 118),
                 ("Auto Update", 90), ("Actions", 102))


class SheetStatusRow(QFrame):
    runRequested = Signal(str)
    editRequested = Signal(str)
    menuRequested = Signal(str, object)
    autoToggled = Signal(str, bool)
    checkedChanged = Signal()

    def __init__(self, index: int, sheet: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsTableRow")
        self.sheet = sheet
        self.check = TickBox()
        self.check.toggled.connect(lambda _=False: self.checkedChanged.emit())
        number = QLabel(str(index))
        number.setObjectName("XsCellMuted")
        name_box = QHBoxLayout()
        name_box.setSpacing(10)
        name_box.addWidget(XsIconTile(SHEET_ICONS[sheet], 32, 17))
        self.name = ElidedLabel(sheet)
        self.name.setObjectName("XsCellStrong")
        self.name.setMinimumWidth(40)
        name_box.addWidget(self.name, 1)
        name_widget = QWidget()
        name_widget.setLayout(name_box)
        name_box.setContentsMargins(0, 0, 0, 0)
        self.mapping = XsPill("Not linked")
        self.rows = QLabel("—")
        self.rows.setObjectName("XsCell")
        self.last = QLabel("Never")
        self.last.setObjectName("XsCell")
        auto_box = QHBoxLayout()
        auto_box.setContentsMargins(0, 0, 0, 0)
        auto_box.setSpacing(8)
        self.toggle = ToggleSwitch()
        self.toggle.setToolTip("Auto Update: sync this sheet automatically when the workbook or the tool changes")
        self.toggle_label = QLabel("Off")
        self.toggle_label.setObjectName("XsCell")
        self.toggle.toggled.connect(self._toggled)
        auto_box.addWidget(self.toggle)
        auto_box.addWidget(self.toggle_label)
        auto_box.addStretch()
        auto_widget = QWidget()
        auto_widget.setLayout(auto_box)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(5)
        self.run_button = SmallIconButton("play", f"Sync {sheet} now (preview first)")
        self.edit_button = SmallIconButton("pencil", f"Open {sheet} in Excel")
        self.more_button = SmallIconButton("more", "More")
        self.run_button.clicked.connect(lambda: self.runRequested.emit(self.sheet))
        self.edit_button.clicked.connect(lambda: self.editRequested.emit(self.sheet))
        self.more_button.clicked.connect(lambda: self.menuRequested.emit(self.sheet, self.more_button))
        for button in (self.run_button, self.edit_button, self.more_button):
            actions.addWidget(button)
        actions.addStretch()
        action_widget = QWidget()
        action_widget.setLayout(actions)
        widgets = (self.check, number, name_widget, self.mapping, self.rows, self.last, auto_widget, action_widget)
        table_row_layout(self, widgets, SHEET_COLUMNS)

    def _toggled(self, on: bool) -> None:
        self.toggle_label.setText("On" if on else "Off")
        self.autoToggled.emit(self.sheet, on)

    def set_auto(self, on: bool) -> None:
        self.toggle.blockSignals(True)
        self.toggle.setChecked(on)
        self.toggle.blockSignals(False)
        self.toggle_label.setText("On" if on else "Off")

    def set_status(self, mapping: str, rows: int | None, last: str, enabled: bool) -> None:
        self.mapping.set_text(mapping)
        self.rows.setText("—" if rows is None else f"{rows:,} row{'s' if rows != 1 else ''}")
        self.last.setText(friendly_time(last))
        for widget in (self.run_button, self.check):
            widget.setEnabled(enabled and self.sheet != "Sync History")
        self.edit_button.setEnabled(enabled)


def header_row(columns, object_name: str = "XsTableHeader", first: QWidget | None = None) -> QFrame:
    frame = QFrame()
    frame.setObjectName(object_name)
    widgets = []
    for index, (text, _width) in enumerate(columns):
        if index == 0 and first is not None:
            widgets.append(first)
            continue
        label = QLabel(text)
        label.setObjectName("XsHeadCell")
        widgets.append(label)
    table_row_layout(frame, widgets, columns, (8, 7, 8, 7))
    frame.cells = widgets
    return frame


PREVIEW_COLUMNS = (("#", 20), ("Sheet", 84), ("Record ID", 86), ("Action", 122), ("Updated Fields", 0), ("Result", 150))


class PreviewRow(QFrame):
    decisionChanged = Signal(str, str)  # item key, decision

    def __init__(self, index: int, item: xs.ChangeItem, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsTableRow")
        self.item = item
        number = QLabel(str(index))
        number.setObjectName("XsCellMuted")
        sheet = QLabel(item.sheet)
        sheet.setObjectName("XsCellStrong")
        record = QLabel(item.record_id)
        record.setObjectName("XsCell")
        action = XsPill(item.action)
        fields = ElidedLabel(self._fields_text(item))
        fields.setObjectName("XsCell")
        fields.setToolTip(self._tooltip(item))
        result = self._result_widget(item)
        table_row_layout(self, (number, sheet, record, action, fields, result), PREVIEW_COLUMNS, (8, 5, 8, 5))

    @staticmethod
    def _fields_text(item: xs.ChangeItem) -> str:
        text = item.field_names
        direction = item.direction_text
        return f"{text}  ·  {direction}" if direction and text else (text or direction or item.note)

    @staticmethod
    def _tooltip(item: xs.ChangeItem) -> str:
        lines = [f"{item.sheet} {item.record_id} — {item.action}"]
        if item.note:
            lines.append(item.note)
        for change in item.fields[:12]:
            lines.append(f"{change.label}: Excel '{change.excel or '—'}' | Tool '{change.tool or '—'}'")
        return "\n".join(lines)

    def _result_widget(self, item: xs.ChangeItem) -> QWidget:
        if len(item.choices) <= 1 and item.decision:
            return XsPill("Skipped" if item.decision == xs.SKIP else "Ready")
        if item.action in (xs.UPDATE, xs.ADD_TOOL, xs.ADD_EXCEL, xs.LINK) and item.decision and item.decision != xs.SKIP:
            combo = DecisionCombo(item)
            combo.decisionChanged.connect(self.decisionChanged)
            return combo
        combo = DecisionCombo(item)
        combo.decisionChanged.connect(self.decisionChanged)
        return combo


class DecisionCombo(QComboBox):
    decisionChanged = Signal(str, str)
    PLACEHOLDER = "Needs decision"

    def __init__(self, item: xs.ChangeItem, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsDecision")
        self.item = item
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        if not item.decision:
            self.addItem(self.PLACEHOLDER, "")
        labels = {xs.APPLY: "Pending" if item.action == xs.UPDATE else "Apply", xs.ADD: "Pending"}
        for choice in item.choices:
            self.addItem(labels.get(choice, choice), choice)
        index = self.findData(item.decision)
        self.setCurrentIndex(max(0, index))
        self.setProperty("undecided", not item.decision)
        self.setMinimumWidth(140)
        self.currentIndexChanged.connect(self._changed)

    def _changed(self, _index: int) -> None:
        value = self.currentData() or ""
        self.setProperty("undecided", not value)
        self.style().unpolish(self)
        self.style().polish(self)
        self.decisionChanged.emit(self.item.item_key, value)


class RuleTile(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, key: str, text: str, tooltip: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("XsRuleTile")
        self.key = key
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)
        self.check = TickBox()
        self.check.toggled.connect(lambda on: self.toggled.emit(self.key, on))
        label = QLabel(text)
        label.setObjectName("XsRuleText")
        label.setWordWrap(True)
        info = IconLabel("info", 16, "#77776F")
        info.setToolTip(tooltip)
        self.setToolTip(tooltip)
        layout.addWidget(self.check)
        layout.addWidget(label, 1)
        layout.addWidget(info, alignment=Qt.AlignmentFlag.AlignVCenter)

    def set_checked(self, on: bool) -> None:
        self.check.blockSignals(True)
        self.check.setChecked(on)
        self.check.blockSignals(False)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.check.toggle()
        super().mouseReleaseEvent(event)


class DetailRow(QWidget):
    def __init__(self, icon_name: str, label: str, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(IconLabel(icon_name, 17, "#3B3B36"))
        name = QLabel(label)
        name.setObjectName("XsDetailLabel")
        name.setFixedWidth(118)
        layout.addWidget(name)
        self.value = ElidedLabel("—")
        self.value.setObjectName("XsDetailValue")
        self.pill = XsPill("")
        self.pill.hide()
        layout.addWidget(self.value, 1)
        layout.addWidget(self.pill)
        layout.addStretch(0)

    def set_value(self, text: str) -> None:
        self.pill.hide()
        self.value.show()
        self.value.setText(text)

    def set_pill(self, text: str) -> None:
        self.value.hide()
        self.pill.set_text(text)
        self.pill.show()


class HealthRow(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(20, 20)
        self.text = QLabel("")
        self.text.setObjectName("XsHealthText")
        self.text.setWordWrap(True)
        layout.addWidget(self.icon, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.text, 1)

    def set_state(self, ok: bool | None, text: str) -> None:
        if ok is None:
            self.icon.setPixmap(pixmap("info", "#9A9A90", 19))
        else:
            self.icon.setPixmap(pixmap("check-circle" if ok else "close", "#4C9A2A" if ok else "#D0453A", 19))
        self.text.setText(text)


class ActivityRow(QWidget):
    def __init__(self, entry: dict, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(12)
        kind = entry.get("kind", "sync")
        layout.addWidget(IconLabel(ACTIVITY_ICONS.get(kind, "refresh"), 17,
                                   "#C64D4D" if kind == "error" else "#3B3B36"))
        text = ElidedLabel(entry.get("text", ""))
        text.setObjectName("XsActivityText")
        layout.addWidget(text, 1)
        when = QLabel(short_time(entry.get("time", "")))
        when.setObjectName("XsActivityTime")
        layout.addWidget(when)


class ReflowButtons(QWidget):
    """Buttons in one row when they fit, else the first one on its own row and the rest below."""

    def __init__(self, buttons, parent: QWidget | None = None):
        super().__init__(parent)
        self.buttons = list(buttons)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self.single_row = None
        self._place(True)

    def _place(self, single: bool) -> None:
        if single == self.single_row:
            return
        self.single_row = single
        for button in self.buttons:
            self.grid.removeWidget(button)
        if single:
            for column, button in enumerate(self.buttons):
                self.grid.addWidget(button, 0, column)
        else:
            self.grid.addWidget(self.buttons[0], 0, 0, 1, len(self.buttons) - 1)
            for column, button in enumerate(self.buttons[1:]):
                self.grid.addWidget(button, 1, column)

    def needed_width(self) -> int:
        return sum(b.sizeHint().width() for b in self.buttons) + self.grid.spacing() * (len(self.buttons) - 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place(event.size().width() >= self.needed_width())


class QuickButton(QPushButton):
    def __init__(self, text: str, icon_name: str, primary: bool = False, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("XsPrimaryButton" if primary else "XsButton")
        self.setIcon(icon(icon_name, INK, 18))
        self.setIconSize(QSize(18, 18))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumHeight(40)


def bold(widget: QLabel, size: int) -> None:
    font = QFont(widget.font())
    font.setPointSize(size)
    font.setBold(True)
    widget.setFont(font)


def today() -> date:
    return date.today()
