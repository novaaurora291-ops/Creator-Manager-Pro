"""Video Manager "All Creators" multi-select filter (v1.23.0).

Clicking the filter button opens a dropdown directly below it (320 px wide)::

    [ (Q) Search creator...                 ]
    [ ]      (people)  All Creators
    [ ]  1.  (photo)   @braid.queen         <- avatar with the platform badge on its corner
    [x]  5.  (photo)   @waves.world         <- checked: pale lime row, lime box with a dark tick
                                          |  <- slim scrollbar

* A click on a creator row (or Space / Enter on the highlighted row) ticks / unticks it; the popup stays open so
  several creators can be picked. Their videos are shown together (OR).
* Search filters by @username (with or without "@") and display name (``video_import.filter_creators`` ->
  ``creator_store.normalize_username``). The ticks are kept while the search text changes.
* "All Creators" clears every tick (= no creator filter).

``CreatorFilterButton`` also keeps the tiny QComboBox API the Video Manager and its tests use
(``currentText`` / ``setCurrentText`` / ``setCurrentIndex(0)``), so ``setCurrentText("@name")`` still means
"only this creator" and "All Creators" resets. Avatar + badge drawing is shared with the v1.22.0 creator picker
(``creator_picker.creator_avatar``). Styles: ``app/styles/theme.qss`` (``CreatorFilter`` block).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import icon, pixmap
from app.services import video_import as vi
from app.storage.creator_store import normalize_username
from app.widgets.creator_picker import BRAND_KEYS, creator_avatar

ALL_LABEL = "All Creators"
SEARCH_PLACEHOLDER = "Search creator..."
POPUP_WIDTH = 320          # owner: 310-340 px
ROW_HEIGHT = 40
AVATAR_SIZE = 28
VISIBLE_ROWS = 7
USERNAME_ROLE = Qt.ItemDataRole.UserRole       # "@name" (None = the "All Creators" row)
SERIAL_ROLE = Qt.ItemDataRole.UserRole + 1     # 1., 2., ... (display order)
LIME = "#C5EE4F"
LIME_BORDER = "#A7D33C"
ROW_SELECTED = "#F0FAD9"


_ART_CACHE: dict[tuple, QPixmap] = {}


def filter_avatar(option: vi.CreatorOption, size: int = AVATAR_SIZE) -> QPixmap:
    """Saved photo -> the shared picker avatar (photo + platform badge). No photo -> the same drawn portrait the
    video table and the creator cards use (``artwork.avatar``), with the platform badge on its corner."""
    from pathlib import Path

    if option.photo_path and Path(option.photo_path).is_file():
        return creator_avatar(option, size)
    key = (option.palette, option.platform, size)
    cached = _ART_CACHE.get(key)
    if cached is not None:
        return cached
    from app.resources.artwork import avatar
    from app.resources.brand_logos import brand_pixmap, has_brand

    scale = 3
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    base = avatar(int(option.palette or 0), size * scale)
    painter.drawPixmap(QRectF(0, 0, size, size), base, QRectF(base.rect()))
    brand = BRAND_KEYS.get(option.platform, "")
    if brand and has_brand(brand):
        badge = max(11.0, round(size * 0.42))
        ring = QRectF(size - badge, size - badge, badge, badge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(ring)
        inner = badge - 3
        logo = brand_pixmap(brand, int(inner))
        painter.drawPixmap(QRectF(ring.x() + 1.5, ring.y() + 1.5, inner, inner), logo, QRectF(logo.rect()))
    painter.end()
    _ART_CACHE[key] = image
    return image


class CreatorFilterDelegate(QStyledItemDelegate):
    """Paints one row: checkbox, serial number, avatar + platform badge, full @username."""

    def __init__(self, button: CreatorFilterButton, parent: QObject | None = None):
        super().__init__(parent)
        self.button = button

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802 - Qt name
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        username = index.data(USERNAME_ROLE)
        is_all = username is None
        checked = (not self.button.selected) if is_all else username in self.button.selected
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(2, 1, -2, -1)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        current = bool(option.state & QStyle.StateFlag.State_Selected)
        if (checked and not is_all) or hovered or current:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ROW_SELECTED if checked and not is_all else "#F5F5F0"))
            painter.drawRoundedRect(rect, 7, 7)
        # checkbox
        box = QRectF(rect.x() + 8, rect.center().y() - 8, 16, 16)
        if checked and not is_all:
            painter.setPen(QPen(QColor(LIME_BORDER), 1))
            painter.setBrush(QColor(LIME))
        else:
            painter.setPen(QPen(QColor("#C9CAC0"), 1))
            painter.setBrush(QColor("#FFFFFF"))
        painter.drawRoundedRect(box, 4, 4)
        if checked and not is_all:
            painter.setPen(QPen(QColor("#1A1A17"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            tick = QPainterPath(QPointF(box.x() + 4, box.y() + 8.3))
            tick.lineTo(box.x() + 7, box.y() + 11.2)
            tick.lineTo(box.x() + 12.2, box.y() + 5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
        text_font = QFont(option.font)
        text_font.setPixelSize(13)
        # serial number
        serial_left = box.right() + 10
        if not is_all:
            painter.setFont(text_font)
            painter.setPen(QColor("#1A1A17"))
            painter.drawText(QRectF(serial_left, rect.y(), 24, rect.height()),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             f"{index.data(SERIAL_ROLE)}.")
        avatar_left = serial_left + 26
        top = rect.center().y() - AVATAR_SIZE / 2
        if is_all:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#F0F0EA"))
            painter.drawEllipse(QRectF(avatar_left, top, AVATAR_SIZE, AVATAR_SIZE))
            people = pixmap("users", "#55554F", 16)
            painter.drawPixmap(QRectF(avatar_left + 6, top + 6, 16, 16), people, QRectF(people.rect()))
        else:
            option_ = self.button.option(username)
            if option_ is not None:
                painter.drawPixmap(QRectF(avatar_left, top, AVATAR_SIZE, AVATAR_SIZE),
                                   filter_avatar(option_, AVATAR_SIZE),
                                   QRectF(0, 0, AVATAR_SIZE * 3, AVATAR_SIZE * 3))
        name_left = avatar_left + AVATAR_SIZE + 10
        name_font = QFont(text_font)
        name_font.setBold(is_all)
        name_font.setWeight(QFont.Weight.DemiBold if is_all else QFont.Weight.Medium)
        painter.setFont(name_font)
        painter.setPen(QColor("#1A1A17"))
        width = rect.right() - name_left - 6
        text = ALL_LABEL if is_all else str(username)
        text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(QRectF(name_left, rect.y(), width, rect.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.restore()


class CreatorFilterPopup(QFrame):
    """Search box + checkable creator list. A Qt.Popup window, so a click outside closes it."""

    def __init__(self, button: CreatorFilterButton):
        super().__init__(button, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.button = button
        self.setObjectName("CreatorFilterPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(POPUP_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 6, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setObjectName("CreatorFilterSearch")
        self.search.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search_icon = QAction(icon("search", "#8A8A80", 16), "", self.search)
        self.search.addAction(self.search_icon, QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.refilter)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("CreatorFilterList")
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setItemDelegate(CreatorFilterDelegate(button, self.list))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # typing always stays in the search box
        self.list.itemClicked.connect(self.activate_item)
        layout.addWidget(self.list)
        self.empty_label = QLabel("No creators found")
        self.empty_label.setObjectName("CreatorFilterEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setFixedHeight(40)
        layout.addWidget(self.empty_label)
        self.empty_label.hide()

    # ---------------------------------------------------------------- content
    def refilter(self, text: str | None = None) -> None:
        query = self.search.text() if text is None else text
        current = self.highlighted_username()
        self.list.clear()
        rows: list[str | None] = []
        if not query.strip():
            rows.append(None)                      # "All Creators" heads the unfiltered list
        rows.extend(option.username for option in self.button.filtered(query))
        serial = 0
        for username in rows:
            item = QListWidgetItem()
            item.setData(USERNAME_ROLE, username)
            if username is not None:
                serial += 1
                item.setData(SERIAL_ROLE, serial)
                item.setToolTip(username)
            item.setData(Qt.ItemDataRole.DisplayRole, ALL_LABEL if username is None else username)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.list.addItem(item)
        found = any(username is not None for username in rows)
        self.empty_label.setVisible(not found)
        self.list.setVisible(bool(rows))
        if rows:
            row = next((i for i, name in enumerate(rows) if name == current and name is not None), 0)
            self.list.setCurrentRow(row)
        self._fit()

    def visible_usernames(self) -> list[str]:
        """Creator rows currently listed (the "All Creators" row excluded), in display order."""
        return [name for row in range(self.list.count())
                if (name := self.list.item(row).data(USERNAME_ROLE)) is not None]

    def row_texts(self) -> list[str]:
        """Rows as the user reads them: "All Creators", "1. @name", ..."""
        texts = []
        for row in range(self.list.count()):
            item = self.list.item(row)
            name = item.data(USERNAME_ROLE)
            texts.append(ALL_LABEL if name is None else f"{item.data(SERIAL_ROLE)}. {name}")
        return texts

    def item_for(self, username: str | None) -> QListWidgetItem | None:
        return next((self.list.item(row) for row in range(self.list.count())
                     if self.list.item(row).data(USERNAME_ROLE) == username), None)

    def highlighted_username(self) -> str | None:
        item = self.list.currentItem()
        return None if item is None else item.data(USERNAME_ROLE)

    def _fit(self) -> None:
        rows = min(max(self.list.count(), 1), VISIBLE_ROWS)
        self.list.setFixedHeight(rows * ROW_HEIGHT + 2)
        self.adjustSize()

    # ---------------------------------------------------------------- picking
    def activate_item(self, item: QListWidgetItem) -> None:
        username = item.data(USERNAME_ROLE)
        if username is None:
            self.button.clear_selection()
        else:
            self.button.toggle(username)
        self.list.viewport().update()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            count = self.list.count()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and count:
                step = 1 if key == Qt.Key.Key_Down else -1
                row = max(0, min(count - 1, self.list.currentRow() + step))
                self.list.setCurrentRow(row)
                self.list.scrollToItem(self.list.currentItem())
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.list.currentItem() is not None:
                self.activate_item(self.list.currentItem())
                return True
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().hideEvent(event)
        self.button.setDown(False)
        self.button.update()


class CreatorFilterButton(QPushButton):
    """The "All Creators" filter button + its multi-select dropdown."""

    selectionChanged = Signal(list)        # sorted "@name" list ([] = All Creators)
    currentTextChanged = Signal(str)       # QComboBox-compatible: "All Creators" / "@name" / "3 creators"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CreatorFilterButton")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip("Filter videos by one or more creators")
        self.options: list[vi.CreatorOption] = []
        self._by_username: dict[str, vi.CreatorOption] = {}
        self.selected: set[str] = set()
        self.popup = CreatorFilterPopup(self)
        self.clicked.connect(self.showPopup)
        self._refresh_text()

    # ---------------------------------------------------------------- options
    def set_creators(self, options: list[vi.CreatorOption]) -> None:
        """Replace the listed creators; ticks of creators that are still listed are kept."""
        self.options = list(options)
        self._by_username = {option.username: option for option in self.options}
        kept = {name for name in self.selected if name in self._by_username}
        changed = kept != self.selected
        self.selected = kept
        self._refresh_text()
        if self.popup.isVisible():
            self.popup.refilter()
        if changed:
            self._emit()

    def option(self, username: str) -> vi.CreatorOption | None:
        return self._by_username.get(username)

    def usernames(self) -> list[str]:
        return [option.username for option in self.options]

    def filtered(self, query: str) -> list[vi.CreatorOption]:
        return vi.filter_creators(self.options, query)

    # ---------------------------------------------------------------- selection
    def selected_usernames(self) -> list[str]:
        """Ticked creators in list order ([] = All Creators)."""
        return [name for name in self.usernames() if name in self.selected]

    def set_selected(self, usernames, emit: bool = True) -> None:
        wanted = {name for name in usernames if name in self._by_username}
        if wanted == self.selected:
            return
        self.selected = wanted
        self._refresh_text()
        self.popup.list.viewport().update()
        if emit:
            self._emit()

    def toggle(self, username: str) -> None:
        self.set_selected(self.selected ^ {username})

    def clear_selection(self) -> None:
        self.set_selected(set())

    def _emit(self) -> None:
        if self.signalsBlocked():
            return
        self.selectionChanged.emit(self.selected_usernames())
        self.currentTextChanged.emit(self.currentText())

    # ---------------------------------------------------------------- QComboBox-like API
    def currentText(self) -> str:  # noqa: N802 - QComboBox name
        names = self.selected_usernames()
        if not names:
            return ALL_LABEL
        return names[0] if len(names) == 1 else f"{len(names)} creators"

    def setCurrentText(self, text: str) -> None:  # noqa: N802 - QComboBox name
        """"All Creators" (or "All ...") resets; "@name" / "name" ticks only that creator."""
        text = (text or "").strip()
        if not text or text.startswith("All "):
            self.clear_selection()
            return
        key = normalize_username(text)
        match = next((name for name in self.usernames() if normalize_username(name) == key), None)
        if match is not None:
            self.set_selected({match})

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - QComboBox name
        names = self.usernames()
        if index <= 0 or index > len(names):
            self.clear_selection()
        else:
            self.set_selected({names[index - 1]})

    def count(self) -> int:
        return len(self.options) + 1

    def itemText(self, index: int) -> str:  # noqa: N802 - QComboBox name
        names = self.usernames()
        return ALL_LABEL if index == 0 else names[index - 1] if 0 < index <= len(names) else ""

    # ---------------------------------------------------------------- popup
    def showPopup(self) -> None:  # noqa: N802 - QComboBox name
        if not self.isEnabled():
            return
        self.popup.search.blockSignals(True)
        self.popup.search.clear()
        self.popup.search.blockSignals(False)
        self.popup.refilter("")
        below = self.mapToGlobal(QPoint(0, self.height() + 4))   # directly below the button, left edges aligned
        x, y = below.x(), below.y()
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen is not None:
            x = max(screen.left(), min(x, screen.right() - self.popup.width()))
            if y + self.popup.height() > screen.bottom():
                y = self.mapToGlobal(QPoint(0, 0)).y() - self.popup.height() - 4
        self.popup.move(x, y)
        self.setDown(True)
        self.popup.show()
        self.popup.raise_()
        self.popup.activateWindow()
        self.popup.search.setFocus(Qt.FocusReason.PopupFocusReason)

    def hidePopup(self) -> None:  # noqa: N802 - QComboBox name
        self.popup.hide()

    def isPopupVisible(self) -> bool:  # noqa: N802
        return self.popup.isVisible()

    # ---------------------------------------------------------------- look
    def _refresh_text(self) -> None:
        names = self.selected_usernames()
        self.setText(self.currentText())
        self.setProperty("active", bool(names))
        self.setToolTip(", ".join(names) if names else "Filter videos by one or more creators")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor("#668E39" if self.underMouse() else "#171717") if self.isEnabled() else QColor("#A3A39B")
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 17, self.height() / 2)
        if self.isPopupVisible():
            painter.drawLine(center + QPointF(-4, 2), center + QPointF(0, -2))
            painter.drawLine(center + QPointF(0, -2), center + QPointF(4, 2))
        else:
            painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
            painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()
