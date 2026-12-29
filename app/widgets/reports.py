"""Widgets for the Reports page (styles live in app/styles/reports.qss)."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QAbstractItemView,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app import ui_scale
from app.resources.icons import _PATHS
from app.widgets.common import Card, ElidedLabel

# Extra stroke icons used only on this page (same 24x24 / stroke style as app.resources.icons).
_EXTRA_PATHS = {
    "alert-triangle": '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/>'
                      '<path d="M12 9v4M12 17h.01"/>',
    "exclamation": '<path d="M12 6v8M12 18h.01"/>',
    "x": '<path d="m7 7 10 10M17 7 7 17"/>',
    "minus": '<path d="M6 12h12"/>',
    "arrow-right": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "file-text": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h8M8 9h2"/>',
    "money-bag": '<path d="M9 3h6l-1.5 3h-3Z"/><path d="M10.5 6C6 8 4 12.5 4 15.5 4 19 7 21 12 21s8-2 8-5.5C20 12.5 18 8 13.5 6"/>'
                 '<path d="M14 11.5h-2.5a1.25 1.25 0 0 0 0 2.5h1a1.25 1.25 0 0 1 0 2.5H10M12 10v1.5M12 16.5V18"/>',
    "file-export": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/>'
                   '<path d="M9 15h6M9 11h3M9 18h4"/>',
}

PLATFORM_COLORS = {
    "YouTube": ("#E53935", "#FCE4E4"),
    "Instagram": ("#A64BEA", "#F1E4FB"),
    "TikTok": ("#3A3A3F", "#E7E7EA"),
    "Facebook": ("#1877F2", "#E2EEFD"),
}
DEFAULT_PLATFORM_COLOR = ("#8CC63F", "#EEF6DF")

STATUS_STYLE = {
    "Monetized": {"icon": "check", "accent": "#36A84A", "bg": "#EEF8E8", "border": "#DDEFD3"},
    "Not Monetized": {"icon": "x", "accent": "#E5484D", "bg": "#FDEDEE", "border": "#F7D9DA"},
    "Suspended": {"icon": "minus", "accent": "#707069", "bg": "#F3F3F0", "border": "#E7E7E2"},
}


@lru_cache(maxsize=256)
def rpixmap(name: str, color: str = "#171717", size: int = 20, stroke: float = 1.8) -> QPixmap:
    body = _EXTRA_PATHS.get(name) or _PATHS.get(name) or _PATHS["image"]
    markup = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" color="{color}">'
        f"{body}</svg>"
    )
    scale = 2
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(markup.encode("utf-8"))).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def platform_pixmap(platform: str, size: int = 22) -> QPixmap:
    from app.resources.icons import platform_pixmap as shared_platform_pixmap
    from app.services.platforms import normalize_platform

    if normalize_platform(platform) or not platform:   # v1.39.0: shared mapping (brand logo / neutral "?")
        return shared_platform_pixmap(platform, size)
    # unknown platform: neutral initial badge
    image = QPixmap(size * 2, size * 2)
    image.setDevicePixelRatio(2)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.c("#D9E8B8")))
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), size * .26, size * .26)
    p.setPen(QColor(theme.c("#2E3B16")))
    font = p.font()
    font.setPixelSize(int(size * .55))
    font.setBold(True)
    p.setFont(font)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (platform or "?")[:1].upper())
    p.end()
    return image


class RIcon(QLabel):
    def __init__(self, name: str, size: int = 18, color: str = "#171717", parent: QWidget | None = None):
        super().__init__(parent)
        self.setPixmap(rpixmap(name, color, size))
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class PlatformLogo(QLabel):
    def __init__(self, platform: str, size: int = 22, parent: QWidget | None = None):
        super().__init__(parent)
        self.setPixmap(platform_pixmap(platform, size))
        self.setFixedSize(size, size)
        self.setToolTip(platform)


class TintTile(QFrame):
    """Rounded tinted square with a centred icon (summary cards)."""

    def __init__(self, icon_name: str, background: str, color: str, size: int = 54, icon_size: int = 28,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptTintTile")
        self.setFixedSize(size, size)
        self.setStyleSheet(f"QFrame#RptTintTile {{ background: {background}; border-radius: {size // 4}px; border: none; }}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(RIcon(icon_name, icon_size, color), alignment=Qt.AlignmentFlag.AlignCenter)


class CircleBadge(QWidget):
    """Filled (or soft) circle with an icon inside (status tiles, action tiles)."""

    def __init__(self, icon_name: str, fill: str, icon_color: str = "#FFFFFF", size: int = 34, icon_size: int = 18,
                 stroke: float = 2.6, parent: QWidget | None = None):
        super().__init__(parent)
        self.fill = QColor(fill)
        self._size = size  # design px; v1.34.0: follows the shared UI factor (painted, so sized here)
        self._icon = rpixmap(icon_name, icon_color, icon_size, stroke)
        self._icon_size = icon_size
        self._fit()
        scaler = ui_scale.scaler()
        if scaler is not None:
            scaler.changed.connect(self._fit)

    def _fit(self, *_args) -> None:
        try:
            side = ui_scale.px(self._size)
            self.setFixedSize(side, side)
            self.update()
        except RuntimeError:  # deleted
            pass

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.fill)
        p.drawEllipse(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1))
        icon = self._icon_size * self.width() / max(1, self._size)
        offset = (self.width() - icon) / 2
        p.drawPixmap(QRectF(offset, offset, icon, icon), self._icon, QRectF(self._icon.rect()))
        p.end()


class ChevronCombo(QComboBox):
    """Combo box with a drawn chevron (and optional leading icon)."""

    def __init__(self, leading_icon: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptCombo")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._leading = rpixmap(leading_icon, "#3C3C37", 20) if leading_icon else None
        self.setProperty("leading", bool(leading_icon))
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        px = ui_scale.px  # v1.34.0: chevron / leading icon follow the shared UI factor (matches the QSS padding)
        chevron = px(16)
        arrow = rpixmap("chevron-down", "#2B2B27", 16, 2.2)
        p.drawPixmap(QRectF(self.width() - px(30), (self.height() - chevron) / 2, chevron, chevron), arrow,
                     QRectF(arrow.rect()))
        if self._leading is not None:
            lead = px(20)
            p.drawPixmap(QRectF(px(14), (self.height() - lead) / 2, lead, lead), self._leading,
                         QRectF(self._leading.rect()))
        p.end()


class ComboFilterModel(QSortFilterProxyModel):
    """v1.41.0: the searchable dropdown's rows - case-insensitive "contains" match ("@" optional); row 0 ("All
    Creators" / "All Assets") always stays on top so the filter can be reset from the same list."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.query = ""

    def set_query(self, text: str) -> None:
        if hasattr(self, "beginFilterChange"):   # Qt 6.10+ (invalidateFilter is deprecated there)
            self.beginFilterChange()
            self.query = str(text or "").strip().lower().lstrip("@")
            self.endFilterChange()
            return
        self.query = str(text or "").strip().lower().lstrip("@")
        self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent) -> bool:  # noqa: N802 - Qt name
        if not self.query or row == 0:
            return True
        text = str(self.sourceModel().index(row, 0, parent).data() or "").lower()
        return self.query in text or self.query in text.lstrip("@")

    def match_count(self) -> int:
        """Rows that match the query (without the "All" row)."""
        return max(0, self.rowCount() - 1)


class ComboSearchPopup(QFrame):
    """v1.41.0: dropdown of a ``SearchableCombo`` - a search box on top that filters the list as you type, the list
    (with the items' avatars / logos) below. Up / Down move, Enter picks, Esc closes; a click picks."""

    MAX_ROWS = 9

    def __init__(self, combo: QComboBox, placeholder: str = "Search"):
        super().__init__(combo, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setObjectName("RptComboPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ui_scale.set_no_scale(self, "size")   # sized in real px here (_wanted_size / _place); children scale themselves
        self.combo = combo
        self.side = "below"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setObjectName("RptComboSearch")
        self.search.setPlaceholderText(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search.addAction(QIcon(rpixmap("search", "#55554E", 16)), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.apply_filter)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.proxy = ComboFilterModel(self)
        self.proxy.setSourceModel(combo.model())
        self.list = QListView()
        self.list.setObjectName("RptComboList")
        self.list.setModel(self.proxy)
        self.list.setIconSize(QSize(20, 20))
        self.list.setUniformItemSizes(True)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)    # typing always goes to the search box
        self.list.setMouseTracking(True)
        self.list.clicked.connect(self.choose)
        layout.addWidget(self.list, stretch=1)
        self.empty = QLabel("No matches")
        self.empty.setObjectName("RptComboEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setVisible(False)
        layout.addWidget(self.empty)

    # ----- filter / pick
    def apply_filter(self, text: str = "") -> None:
        self.proxy.set_query(text)
        none = bool(self.proxy.query) and self.proxy.match_count() == 0
        self.empty.setVisible(none)
        row = 1 if self.proxy.query and not none else self._current_row()
        if self.proxy.rowCount():
            self.list.setCurrentIndex(self.proxy.index(min(row, self.proxy.rowCount() - 1), 0))
        if self.isVisible():   # the list shrinks / grows with the matches (no empty block under a short result)
            self.setFixedSize(*self._wanted_size())
            self._place()

    def _current_row(self) -> int:
        index = self.proxy.mapFromSource(self.combo.model().index(max(0, self.combo.currentIndex()), 0))
        return index.row() if index.isValid() else 0

    def visible_texts(self) -> list[str]:
        return [str(self.proxy.index(row, 0).data() or "") for row in range(self.proxy.rowCount())]

    def choose(self, index=None) -> None:
        index = index if index is not None and index.isValid() else self.list.currentIndex()
        if not index.isValid():
            return
        row = self.proxy.mapToSource(index).row()
        self.hide()
        self.combo.setCurrentIndex(row)
        self.combo.activated.emit(row)

    def _move(self, step: int) -> None:
        count = self.proxy.rowCount()
        if not count:
            return
        current = self.list.currentIndex().row()
        self.list.setCurrentIndex(self.proxy.index(max(0, min(count - 1, current + step)), 0))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.search and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._move(1 if key == Qt.Key.Key_Down else -1)
                return True
            if key in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                self._move(self.MAX_ROWS if key == Qt.Key.Key_PageDown else -self.MAX_ROWS)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if not self.empty.isVisible():
                    self.choose()
                return True
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    # ----- open / place
    def open(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.apply_filter("")
        self.setFixedSize(*self._wanted_size())
        self._place()
        self.show()
        self._place()
        QTimer.singleShot(0, self._place)
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.list.scrollTo(self.list.currentIndex())

    def _wanted_size(self) -> tuple[int, int]:
        px = ui_scale.px
        rows = max(1, min(self.proxy.rowCount(), self.MAX_ROWS))
        row_height = max(self.list.sizeHintForRow(0) if self.proxy.rowCount() else 0, px(30))
        margins = self.layout().contentsMargins()
        height = (margins.top() + margins.bottom() + self.search.height() + self.layout().spacing()
                  + rows * row_height + 2 * self.list.frameWidth() + px(8))
        if self.empty.isVisibleTo(self):
            height += self.empty.sizeHint().height() + self.layout().spacing()
        return max(self.combo.width(), px(280)), height

    def _place(self) -> None:
        from app.widgets import popup_position

        size = (self.width(), self.height())
        (x, y, width, height), self.side = popup_position.place_dropdown(self.combo, size, gap=4, match_width=True,
                                                                          min_height=min(size[1], ui_scale.px(160)))
        self.setProperty("cmpPopupSide", self.side)
        if (self.x(), self.y(), self.width(), self.height()) != (x, y, width, height):
            self.setFixedSize(width, height)
            self.move(x, y)


class SearchableCombo(ChevronCombo):
    """v1.41.0 Reports "All Creators" / "All Assets": a ChevronCombo whose dropdown has a search box at the top that
    filters the list as you type (``ComboSearchPopup``); picking emits ``activated`` like a normal combo."""

    def __init__(self, placeholder: str = "Search", leading_icon: str | None = None, parent: QWidget | None = None):
        super().__init__(leading_icon, parent)
        self.placeholder = placeholder
        self.search_popup: ComboSearchPopup | None = None

    def showPopup(self) -> None:  # noqa: N802 - Qt name
        if self.search_popup is None:
            self.search_popup = ComboSearchPopup(self, self.placeholder)
        self.search_popup.open()

    def hidePopup(self) -> None:  # noqa: N802 - Qt name
        if self.search_popup is not None and self.search_popup.isVisible():
            self.search_popup.hide()
        super().hidePopup()


class ReflowGrid(QWidget):
    """Lays its widgets out in as many columns as fit (min item width), re-flowing on resize."""

    def __init__(self, min_item_width: int, max_columns: int, spacing: int = 12,
                 allowed: tuple[int, ...] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.min_item_width = min_item_width
        self.max_columns = max_columns
        self.allowed = allowed
        self.spacing = spacing  # v1.34.0: design px (the layout spacing itself is scaled by ui_scale)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.items: list[QWidget] = []
        self.columns = 0

    def set_widgets(self, widgets: list[QWidget]) -> None:
        for widget in self.items:
            self.grid.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
        self.items = list(widgets)
        for widget in self.items:
            widget.setParent(self)
        self.columns = 0
        self._relayout(self.width() if self.width() > 50 else ui_scale.px(1600))

    def columns_for(self, width: int) -> int:
        """Columns for a DESIGN width (v1.34.0: callers pass ``ui_scale.design_width(real)``)."""
        spacing = self.spacing
        fit = max(1, min(self.max_columns, (width + spacing) // (self.min_item_width + spacing)))
        if self.allowed:
            fit = max([c for c in self.allowed if c <= fit] or [1])
        return min(fit, max(1, len(self.items)))

    def _relayout(self, width: int) -> None:
        columns = self.columns_for(ui_scale.design_width(width))
        if columns == self.columns:
            return
        self.columns = columns
        for widget in self.items:
            self.grid.removeWidget(widget)
        for index, widget in enumerate(self.items):
            self.grid.addWidget(widget, index // columns, index % columns)
        for column in range(max(self.max_columns, columns) + 1):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
        self.grid.invalidate()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.grid.minimumSize().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout(event.size().width())


# --------------------------------------------------------------------------- cards / tiles

def section_title(title: str, subtitle: str) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    heading = QLabel(title)
    heading.setObjectName("RptSectionTitle")
    layout.addWidget(heading)
    sub = QLabel(subtitle)
    sub.setObjectName("RptSectionSubtitle")
    sub.setWordWrap(True)
    layout.addWidget(sub)
    return box


class ArrowButton(QPushButton):
    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("RptOutlineButton")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setIcon(QPixmap(rpixmap("arrow-right", "#171717", 16, 2.2)))
        self.setIconSize(QSize(16, 16))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)


class SummaryCard(Card):
    """Reports summary card. v1.34.0: compact (all 7 in one row of a maximized window, owner's mockup)."""

    def __init__(self, key: str, label: str, icon_name: str, background: str, color: str, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.key = key
        self.setObjectName("RptSummaryCard")
        self.setMinimumHeight(78)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 10, 9)
        layout.setSpacing(12)
        self.tile = TintTile(icon_name, background, color, 46, 26)
        layout.addWidget(self.tile, alignment=Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(0)
        self.label = QLabel(label)
        self.label.setObjectName("RptSummaryLabel")
        self.label.setWordWrap(True)
        text.addWidget(self.label)
        value_row = QHBoxLayout()
        value_row.setSpacing(8)
        self.value = QLabel("0")
        self.value.setObjectName("RptSummaryValue")
        value_row.addWidget(self.value)
        self.trend = QLabel("")
        self.trend.setObjectName("RptTrend")
        value_row.addWidget(self.trend, alignment=Qt.AlignmentFlag.AlignVCenter)
        value_row.addStretch()
        text.addLayout(value_row)
        self.caption = QLabel("")
        self.caption.setObjectName("RptSummaryCaption")
        self.caption.setWordWrap(True)
        text.addWidget(self.caption)
        text.addStretch()
        layout.addLayout(text, stretch=1)

    def set_metric(self, metric) -> None:
        self.value.setText(metric.display)
        self.caption.setText(metric.caption)
        if metric.trend is None:
            self.trend.hide()
            self.trend.setToolTip("")
        else:
            up = metric.trend >= 0
            self.trend.setText(f"{'↑' if up else '↓'} {abs(metric.trend):.0f}%")
            self.trend.setProperty("down", not up)
            self.trend.style().unpolish(self.trend)
            self.trend.style().polish(self.trend)
            self.trend.setToolTip("Compared with the previous period of the same length")
            self.trend.show()

    def set_compact(self, compact: bool) -> None:
        if self.property("compact") == compact:
            return
        self.setProperty("compact", compact)
        size = 38 if compact else 46  # design px: ui_scale scales the tile and the layout (stamped design values)
        self.tile.setFixedSize(size, size)
        self.layout().setSpacing(9 if compact else 12)
        self.layout().setContentsMargins(11 if compact else 14, 10, 8 if compact else 10, 9)
        for label in (self.label, self.value, self.caption, self.trend):
            label.setProperty("compact", compact)
            label.style().unpolish(label)
            label.style().polish(label)


class RingProgress(QWidget):
    def __init__(self, color: str, size: int = 74, parent: QWidget | None = None):
        super().__init__(parent)
        self.color = QColor(color)
        self.value = 0
        self.setFixedSize(size, size)

    def set_value(self, value: int) -> None:
        self.value = max(0, min(100, int(value)))
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = max(5, self.width() // 11)
        rect = QRectF(self.rect()).adjusted(width / 2 + 1, width / 2 + 1, -width / 2 - 1, -width / 2 - 1)
        p.setPen(QPen(QColor(theme.c("#E3E3DD")), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawEllipse(rect)
        if self.value:
            p.setPen(QPen(self.color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, -int(360 * 16 * self.value / 100))
        p.setPen(QColor(theme.c("#1E1E1B")))
        font = self.font()
        font.setPixelSize(max(11, self.width() // 5))
        font.setBold(True)
        p.setFont(font)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.value}%")
        p.end()


class StatusTile(QFrame):
    def __init__(self, status: str, parent: QWidget | None = None):
        super().__init__(parent)
        style = STATUS_STYLE[status]
        self.setObjectName("RptStatusTile")
        self.setStyleSheet(
            f"QFrame#RptStatusTile {{ background: {style['bg']}; border: 1px solid {style['border']}; border-radius: 10px; }}"
        )
        self.setMinimumHeight(92)  # v1.34.0 (was 132)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 10, 10)
        layout.setSpacing(6)
        text = QVBoxLayout()
        text.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(CircleBadge(style["icon"], style["accent"], "#FFFFFF", 28, 16, 3.0))
        title = ElidedLabel(status)  # v1.34.0: never clipped by the ring (elides + tooltip in a narrow tile)
        title.setObjectName("RptStatusTitle")
        title.setMinimumWidth(40)
        self.title = title
        top.addWidget(title, stretch=1)
        top.addStretch()
        text.addLayout(top)
        self.count = QLabel("0")
        self.count.setObjectName("RptStatusCount")
        self.count.setContentsMargins(36, 0, 0, 0)
        text.addWidget(self.count)
        self.share = QLabel("0% of total")
        self.share.setObjectName("RptStatusShare")
        self.share.setContentsMargins(36, 0, 0, 0)
        text.addWidget(self.share)
        text.addStretch()
        layout.addLayout(text, stretch=1)
        self.ring = RingProgress(style["accent"], 62)
        layout.addWidget(self.ring, alignment=Qt.AlignmentFlag.AlignVCenter)

    def set_values(self, count: int, percent: int) -> None:
        self.count.setText(f"{count:,}")
        self.share.setText(f"{percent}% of total")
        self.ring.set_value(percent)

    def set_compact(self, compact: bool) -> None:
        """Ring size (real px - the ring is painted, ui_scale does not size it) and the count indent."""
        self.ring.setFixedSize(ui_scale.px(52 if compact else 62), ui_scale.px(52 if compact else 62))
        margin = 0 if compact else ui_scale.px(36)
        self.count.setContentsMargins(margin, 0, 0, 0)
        self.share.setContentsMargins(margin, 0, 0, 0)


class EmptyState(QFrame):
    def __init__(self, title: str, detail: str = "", icon_name: str = "info", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptEmptyState")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)
        layout.addWidget(RIcon(icon_name, 24, "#9A9A90"), alignment=Qt.AlignmentFlag.AlignHCenter)
        heading = QLabel(title)
        heading.setObjectName("RptEmptyTitle")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(heading)
        if detail:
            text = QLabel(detail)
            text.setObjectName("RptEmptyDetail")
            text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text.setWordWrap(True)
            layout.addWidget(text)


class DataTable(QFrame):
    """Light bordered table built from a grid (rows of widgets; header shaded)."""

    def __init__(self, columns: list[tuple[str, int, str, int]], row_height: int = 37, parent: QWidget | None = None):
        """columns: (title, stretch, align 'l'|'c'|'r', min_width)."""
        super().__init__(parent)
        self.setObjectName("RptTable")
        self.columns = columns
        self.row_height = row_height
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(1, 1, 1, 1)
        self.grid.setSpacing(0)
        for index, (title, stretch, align, min_width) in enumerate(columns):
            cell = self._cell(QLabel(title), index, header=True, align=align)
            cell.findChild(QLabel).setObjectName("RptTableHeading")
            cell.findChild(QLabel).setWordWrap(True)
            self.grid.addWidget(cell, 0, index)
            self.grid.setColumnStretch(index, stretch)
            self.grid.setColumnMinimumWidth(index, ui_scale.px(min_width))  # v1.34.0: design px -> real
        self._row_widgets: list[QWidget] = []

    def _cell(self, content: QWidget, column: int, header: bool = False, align: str = "l", last_row: bool = False) -> QFrame:
        cell = QFrame()
        cell.setObjectName("RptHeadCell" if header else "RptCell")
        cell.setProperty("lastColumn", column == len(self.columns) - 1)
        cell.setProperty("lastRow", last_row)
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(10, 4 if header else 0, 10, 4 if header else 0)
        layout.setSpacing(8)
        alignment = {"l": Qt.AlignmentFlag.AlignLeft, "c": Qt.AlignmentFlag.AlignHCenter,
                     "r": Qt.AlignmentFlag.AlignRight}[align] | Qt.AlignmentFlag.AlignVCenter
        if isinstance(content, QLabel) and not isinstance(content, ElidedLabel):
            content.setAlignment(alignment)
        if isinstance(content, ElidedLabel):
            layout.addWidget(content, stretch=1)
        else:
            if align in ("c", "r"):
                layout.addStretch()
            layout.addWidget(content)
            if align in ("c", "l"):
                layout.addStretch()
        cell.setMinimumHeight(30 if header else self.row_height)  # v1.34.0: one-line headings (was 44)
        return cell

    def set_rows(self, rows: list[list]) -> None:
        for widget in self._row_widgets:
            self.grid.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
        self._row_widgets = []
        for r, row in enumerate(rows, start=1):
            for c, value in enumerate(row):
                content = value if isinstance(value, QWidget) else QLabel(str(value))
                if isinstance(content, QLabel) and not content.objectName():
                    content.setObjectName("RptTableText")
                cell = self._cell(content, c, align=self.columns[c][2], last_row=r == len(rows))
                self.grid.addWidget(cell, r, c)
                self._row_widgets.append(cell)


def colored_text(text: str, color: str, bold: bool = True) -> QLabel:
    label = QLabel(text)
    label.setObjectName("RptTableText")
    label.setStyleSheet(f"color:{color};" + ("font-weight:700;" if bold else ""))
    return label


def platform_cell(platform: str, show_name: bool = True) -> QWidget:
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(9)
    layout.addWidget(PlatformLogo(platform, 26 if show_name else 22))
    if show_name:
        name = QLabel(platform)
        name.setObjectName("RptTableText")
        layout.addWidget(name)
    return box


class StatusPill(QLabel):
    def __init__(self, status: str, parent: QWidget | None = None):
        super().__init__(status, parent)
        self.setObjectName("RptStatusPill")
        self.setProperty("ok", status == "Success")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumWidth(78)


class OpenLinkButton(QPushButton):
    """Top 5 Videos > Link column. v1.41.0: never the system browser - a click asks the app to show the video in the
    Video Manager (selected, details open, playing in its in-app player): ``openRequested(video_id)``."""

    openRequested = Signal(int)

    def __init__(self, url: str, parent: QWidget | None = None, video_id: int | None = None):
        super().__init__("Open ", parent)
        self.setObjectName("RptOpenButton")
        self.url = url
        self.video_id = video_id
        self.setIcon(QPixmap(rpixmap("play", "#2563EB", 14, 2.1)))
        self.setIconSize(QSize(14, 14))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setEnabled(video_id is not None)
        self.setToolTip("Show and play this video in Video Manager" if video_id is not None
                        else "This video is not saved in Video Manager")
        self.clicked.connect(self.open)

    def open(self) -> None:
        if self.video_id is not None:
            self.openRequested.emit(int(self.video_id))


class EarningCard(QFrame):
    def __init__(self, platform: str, amount: str, percent: float, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptEarningCard")
        self.setMinimumHeight(96)  # v1.34.0 (was 150)
        accent, soft = PLATFORM_COLORS.get(platform, DEFAULT_PLATFORM_COLOR)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(1)
        head = QHBoxLayout()
        head.setSpacing(9)
        head.addWidget(PlatformLogo(platform, 26))
        name = QLabel(platform)
        name.setObjectName("RptEarningPlatform")
        head.addWidget(name)
        head.addStretch()
        layout.addLayout(head)
        layout.addSpacing(2)
        value = QLabel(amount)
        value.setObjectName("RptEarningAmount")
        layout.addWidget(value)
        share = QLabel(f"{percent:.0f}% of total")
        share.setObjectName("RptEarningShare")
        layout.addWidget(share)
        layout.addSpacing(4)
        layout.addWidget(ShareBar(percent, accent, soft))
        layout.addStretch()


class ShareBar(QWidget):
    def __init__(self, percent: float, color: str, track: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.percent = max(0.0, min(100.0, float(percent)))
        self.color = QColor(color)
        self.track = QColor(track)
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        radius = rect.height() / 2
        p.setBrush(self.track)
        p.drawRoundedRect(rect, radius, radius)
        if self.percent > 0:
            filled = QRectF(rect.left(), rect.top(), max(rect.height(), rect.width() * self.percent / 100), rect.height())
            p.setBrush(self.color)
            p.drawRoundedRect(filled, radius, radius)
        p.end()


class ActionTile(QFrame):
    clicked = Signal()

    def __init__(self, icon_name: str, fill: str, icon_color: str, title: str, hint: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptActionTile")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumHeight(56)  # v1.34.0 (was 92): count + title on one line, hint below
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 6, 9, 6)
        layout.setSpacing(9)
        layout.addWidget(CircleBadge(icon_name, fill, icon_color, 34, 18, 2.2), alignment=Qt.AlignmentFlag.AlignVCenter)
        text = QVBoxLayout()
        text.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(7)
        self.count = QLabel("0")
        self.count.setObjectName("RptActionCount")
        top.addWidget(self.count, alignment=Qt.AlignmentFlag.AlignVCenter)
        heading = QLabel(title)
        heading.setObjectName("RptActionTitle")
        heading.setWordWrap(True)
        top.addWidget(heading, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        text.addLayout(top)
        bottom = QHBoxLayout()
        bottom.setSpacing(4)
        sub = QLabel(hint)
        sub.setObjectName("RptActionHint")
        sub.setWordWrap(True)
        bottom.addWidget(sub, stretch=1)
        bottom.addWidget(RIcon("arrow-right", 14, "#3C3C37"), alignment=Qt.AlignmentFlag.AlignBottom)
        text.addLayout(bottom)
        layout.addLayout(text, stretch=1)

    def set_count(self, value: int) -> None:
        self.count.setText(f"{value:,}")

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)
