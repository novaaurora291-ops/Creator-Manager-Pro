"""Searchable creator picker (v1.22.0) - used by Video Manager > Import Excel > "Assign unmatched".

Clicking the trigger opens a compact popup directly below it::

    [ (Q) Search name or @username...        ]
    (photo)  Braid Queen                        <- bold display name
       [ig]  @braid.queen • IG                  <- grey handle + short platform
    (AK)     Ali Khan                           <- initials circle when there is no saved photo
       [tt]  @ali.cuts • TikTok

* Typing filters by display name and by username, with or without a leading "@"
  (``video_import.filter_creators`` -> ``creator_store.normalize_username``).
* Up / Down move the highlight, Enter or a click picks the creator, Esc closes.
* The choice is kept by creator ID (``select_creator_id``), so two creators with the same name are told apart.

``CreatorPicker`` keeps the small QComboBox API the dialog and its tests already use
(``count`` / ``itemText`` / ``itemData`` / ``currentIndex`` / ``currentData`` / ``setCurrentIndex`` /
``currentIndexChanged``), so the existing assignment logic in ``VideoImportDialog.apply_bulk_creator`` is unchanged.
Styles: ``app/styles/video_import.qss`` (scoped to the dialog, inherited by the popup).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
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

from app import theme
from app.resources.icons import icon
from app.services import video_import as vi
from app.widgets import popup_position
from app.widgets.common import ElidedLabel

SEARCH_PLACEHOLDER = "Search name or @username..."
ROW_HEIGHT = 52
AVATAR_SIZE = 34
TRIGGER_AVATAR = 24
VISIBLE_ROWS = 6
POPUP_MIN_WIDTH = 300
OPTION_ROLE = Qt.ItemDataRole.UserRole          # picker item index (into CreatorPicker.items)
CREATOR_ID_ROLE = Qt.ItemDataRole.UserRole + 1  # saved creator id (the real key of the choice)
BRAND_KEYS = {"Instagram": "instagram", "TikTok": "tiktok", "YouTube": "youtube", "Facebook": "facebook"}

_AVATAR_CACHE: dict[tuple, QPixmap] = {}


def creator_avatar(option: vi.CreatorOption, size: int = AVATAR_SIZE) -> QPixmap:
    """Round photo (or initials circle) with a small platform logo on its lower-right corner."""
    path = option.photo_path or ""
    mtime = Path(path).stat().st_mtime if path and Path(path).is_file() else 0.0
    key = (option.label, path, mtime, option.palette, option.platform, size)
    cached = _AVATAR_CACHE.get(key)
    if cached is not None:
        return cached
    from app.resources.brand_logos import brand_pixmap, has_brand
    from app.widgets.assets import avatar_pixmap

    base, _is_photo = avatar_pixmap(option.label, path, size, option.palette)
    scale = 3
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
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
    if len(_AVATAR_CACHE) > 512:
        _AVATAR_CACHE.clear()
    _AVATAR_CACHE[key] = image
    return image


def handle_line(option: vi.CreatorOption) -> str:
    return f"{option.username} • {vi.short_platform(option.platform)}"


class CreatorRowDelegate(QStyledItemDelegate):
    """Paints one creator row: avatar + platform badge, bold name, grey "@handle • IG", check on the chosen one."""

    def __init__(self, picker: CreatorPicker, parent: QObject | None = None):
        super().__init__(parent)
        self.picker = picker

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802 - Qt name
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        creator = self.picker.itemData(index.data(OPTION_ROLE))
        if creator is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(4, 2, -4, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.c("#EEF7DD" if selected else "#F5F5F0")))
            painter.drawRoundedRect(rect, 8, 8)
        top = rect.y() + (rect.height() - AVATAR_SIZE) / 2
        painter.drawPixmap(QRectF(rect.x() + 8, top, AVATAR_SIZE, AVATAR_SIZE), creator_avatar(creator),
                           QRectF(0, 0, AVATAR_SIZE * 3, AVATAR_SIZE * 3))
        chosen = creator.creator_id is not None and creator.creator_id == self.picker.current_creator_id()
        text_left = rect.x() + 8 + AVATAR_SIZE + 10
        text_width = rect.right() - text_left - (30 if chosen else 10)
        name_font = QFont(option.font)
        name_font.setPixelSize(13)
        name_font.setBold(True)
        painter.setFont(name_font)
        painter.setPen(QColor(theme.c("#1A1A17")))
        metrics = painter.fontMetrics()
        name = metrics.elidedText(creator.label, Qt.TextElideMode.ElideRight, int(text_width))
        painter.drawText(QRectF(text_left, rect.y() + 7, text_width, 18),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), name)
        handle_font = QFont(option.font)
        handle_font.setPixelSize(12)
        handle_font.setBold(False)
        painter.setFont(handle_font)
        painter.setPen(QColor(theme.c("#8A8A80")))
        handle = painter.fontMetrics().elidedText(handle_line(creator), Qt.TextElideMode.ElideRight, int(text_width))
        painter.drawText(QRectF(text_left, rect.y() + 26, text_width, 16),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), handle)
        if chosen:
            painter.setPen(QPen(QColor(theme.c("#5A9A1E")), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            center = QPointF(rect.right() - 16, rect.center().y())
            painter.drawLine(center + QPointF(-5, 0), center + QPointF(-1.5, 3.5))
            painter.drawLine(center + QPointF(-1.5, 3.5), center + QPointF(5, -3.5))
        painter.restore()


class CreatorPickerPopup(QFrame):
    """The dropdown: search box + scrollable creator list. A Qt.Popup window, so a click outside closes it."""

    picked = Signal(int)   # picker item index

    def __init__(self, picker: CreatorPicker):
        super().__init__(picker, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.picker = picker
        self.setObjectName("CreatorPickerPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setObjectName("CreatorPickerSearch")
        self.search.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search_icon = QAction(icon("search", "#8A8A80", 16), "", self.search)
        self.search.addAction(self.search_icon, QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.refilter)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("CreatorPickerList")
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setItemDelegate(CreatorRowDelegate(picker, self.list))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # typing always stays in the search box
        self.list.itemClicked.connect(self._item_chosen)
        self.list.itemActivated.connect(self._item_chosen)
        layout.addWidget(self.list)
        self.empty_label = QLabel("No creators found")
        self.empty_label.setObjectName("CreatorPickerEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setFixedHeight(44)
        layout.addWidget(self.empty_label)
        self.empty_label.hide()

    # ---------------------------------------------------------------- content
    def refilter(self, text: str | None = None) -> None:
        query = self.search.text() if text is None else text
        self.list.clear()
        for index, option in self.picker.filtered(query):
            item = QListWidgetItem()
            item.setData(OPTION_ROLE, index)
            item.setData(CREATOR_ID_ROLE, option.creator_id)
            item.setData(Qt.ItemDataRole.DisplayRole, option.label)
            item.setToolTip(f"{option.label} · {option.username} · {option.platform}")
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.list.addItem(item)
        found = self.list.count() > 0
        self.list.setVisible(found)
        self.empty_label.setVisible(not found)
        if found:
            current = 0
            chosen = self.picker.current_creator_id()
            if not query.strip() and chosen is not None:
                current = next((row for row in range(self.list.count())
                                if self.list.item(row).data(CREATOR_ID_ROLE) == chosen), 0)
            self.list.setCurrentRow(current)
        self._fit()

    def visible_ids(self) -> list[int | None]:
        return [self.list.item(row).data(CREATOR_ID_ROLE) for row in range(self.list.count())]

    def highlighted_id(self) -> int | None:
        item = self.list.currentItem()
        return None if item is None else item.data(CREATOR_ID_ROLE)

    def _fit(self) -> None:
        rows = min(max(self.list.count(), 1), VISIBLE_ROWS)
        self.list.setFixedHeight(rows * ROW_HEIGHT + 4)
        width = max(self.picker.width(), POPUP_MIN_WIDTH)
        self.setFixedWidth(width)
        self.adjustSize()

    # ---------------------------------------------------------------- keyboard
    def move_highlight(self, step: int) -> None:
        count = self.list.count()
        if not count:
            return
        row = self.list.currentRow()
        row = 0 if row < 0 else max(0, min(count - 1, row + step))
        self.list.setCurrentRow(row)
        self.list.scrollToItem(self.list.currentItem())

    def choose_highlighted(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self._item_chosen(item)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Down:
                self.move_highlight(1)
                return True
            if key == Qt.Key.Key_Up:
                self.move_highlight(-1)
                return True
            if key == Qt.Key.Key_PageDown:
                self.move_highlight(VISIBLE_ROWS)
                return True
            if key == Qt.Key.Key_PageUp:
                self.move_highlight(-VISIBLE_ROWS)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.choose_highlighted()
                return True
            if key == Qt.Key.Key_Escape:
                self.close_popup()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() == Qt.Key.Key_Escape:
            self.close_popup()
            return
        super().keyPressEvent(event)

    def _item_chosen(self, item: QListWidgetItem) -> None:
        index = item.data(OPTION_ROLE)
        self.close_popup()
        self.picked.emit(int(index))

    def close_popup(self) -> None:
        self.hide()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().hideEvent(event)
        self.picker.setDown(False)
        self.picker.update()


class CreatorPicker(QPushButton):
    """Trigger button: chosen creator's avatar + name (or the placeholder) and a chevron; opens the popup."""

    currentIndexChanged = Signal(int)
    activated = Signal(int)          # every pick from the popup (also when the same creator is picked again)

    def __init__(self, options: list[vi.CreatorOption], placeholder: str = "Select creator…",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CreatorPickerTrigger")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.placeholder = placeholder
        self.items: list[tuple[str, vi.CreatorOption | None]] = []
        self._current = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 30, 0)
        layout.setSpacing(8)
        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(TRIGGER_AVATAR, TRIGGER_AVATAR)
        self.avatar_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.avatar_label)
        self.text_label = ElidedLabel()
        self.text_label.setObjectName("CreatorPickerText")
        self.text_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.text_label, stretch=1)
        self.popup = CreatorPickerPopup(self)
        self.popup.picked.connect(self._picked)
        self.clicked.connect(self.showPopup)
        self.set_options(options)

    # ---------------------------------------------------------------- QComboBox-like API
    def set_options(self, options: list[vi.CreatorOption]) -> None:
        chosen = self.current_creator_id()
        self.items = [(self.placeholder, None)]
        self.items += [(f"{option.username} · {vi.short_platform(option.platform)}", option) for option in options]
        self._current = 0
        if chosen is not None:
            self._current = next((i for i, (_t, o) in enumerate(self.items) if o and o.creator_id == chosen), 0)
        self._refresh_trigger()

    def count(self) -> int:
        return len(self.items)

    def itemText(self, index: int) -> str:  # noqa: N802 - QComboBox name
        return self.items[index][0] if 0 <= index < len(self.items) else ""

    def itemData(self, index: int) -> vi.CreatorOption | None:  # noqa: N802 - QComboBox name
        return self.items[index][1] if index is not None and 0 <= index < len(self.items) else None

    def currentIndex(self) -> int:  # noqa: N802 - QComboBox name
        return self._current

    def currentData(self) -> vi.CreatorOption | None:  # noqa: N802 - QComboBox name
        return self.items[self._current][1]

    def currentText(self) -> str:  # noqa: N802 - QComboBox name
        return self.items[self._current][0]

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - QComboBox name
        index = index if 0 <= index < len(self.items) else 0
        if index == self._current:
            return
        self._current = index
        self._refresh_trigger()
        self.currentIndexChanged.emit(index)

    def _picked(self, index: int) -> None:
        self.setCurrentIndex(index)
        self.activated.emit(self._current)
        self.setFocus(Qt.FocusReason.PopupFocusReason)

    # ---------------------------------------------------------------- by creator id
    def current_creator_id(self) -> int | None:
        option = self.currentData() if self.items else None
        return None if option is None else option.creator_id

    def index_of_creator_id(self, creator_id: int | None) -> int:
        if creator_id is None:
            return -1
        return next((i for i, (_t, o) in enumerate(self.items) if o is not None and o.creator_id == creator_id), -1)

    def select_creator_id(self, creator_id: int | None) -> bool:
        """Pick the creator with this saved id (never by name, so same-name creators stay apart)."""
        index = self.index_of_creator_id(creator_id)
        if index < 0:
            return False
        self.setCurrentIndex(index)
        return True

    def filtered(self, query: str) -> list[tuple[int, vi.CreatorOption]]:
        options = [option for _text, option in self.items[1:] if option is not None]
        matches = vi.filter_creators(options, query)
        positions = {id(option): i for i, (_t, option) in enumerate(self.items)}
        return [(positions[id(option)], option) for option in matches]

    # ---------------------------------------------------------------- popup
    def showPopup(self) -> None:  # noqa: N802 - QComboBox name
        if not self.isEnabled() or len(self.items) <= 1:
            return
        self.popup.search.blockSignals(True)
        self.popup.search.clear()
        self.popup.search.blockSignals(False)
        self.popup.refilter("")
        # v1.39.0: shared placement - under the button (left edges aligned), above it when there is too little room
        # below, shifted to stay inside the app window
        self.popup.adjustSize()
        size = (self.popup.width(), self.popup.height())
        (x, y, _w, _h), _side = popup_position.place_dropdown(self, size, gap=4, match_width=False,
                                                               min_height=size[1])
        self.popup.move(x, y)
        self.setDown(True)
        self.popup.show()
        self.popup.raise_()
        self.popup.activateWindow()
        self.popup.search.setFocus(Qt.FocusReason.PopupFocusReason)

    def hidePopup(self) -> None:  # noqa: N802 - QComboBox name
        self.popup.close_popup()

    def isPopupVisible(self) -> bool:  # noqa: N802
        return self.popup.isVisible()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_F4):
            self.showPopup()
            return
        super().keyPressEvent(event)

    # ---------------------------------------------------------------- trigger look
    def _refresh_trigger(self) -> None:
        option = self.currentData() if self.items else None
        if option is None:
            self.avatar_label.hide()
            self.text_label.setText(self.placeholder)
            self.text_label.setProperty("placeholder", True)
        else:
            self.avatar_label.setPixmap(creator_avatar(option, TRIGGER_AVATAR))
            self.avatar_label.show()
            self.text_label.setText(f"{option.label}  {option.username}")
            self.text_label.setProperty("placeholder", False)
        self.text_label.style().unpolish(self.text_label)
        self.text_label.style().polish(self.text_label)
        self.update()

    def display_text(self) -> str:
        """Full (not elided) text shown on the trigger."""
        option = self.currentData() if self.items else None
        return self.placeholder if option is None else f"{option.label}  {option.username}"

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.c("#668E39" if self.underMouse() else "#171717")) if self.isEnabled() else QColor(theme.c("#A3A39B"))
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 17, self.height() / 2)
        if self.isPopupVisible():
            painter.drawLine(center + QPointF(-4, 2), center + QPointF(0, -2))
            painter.drawLine(center + QPointF(0, -2), center + QPointF(4, 2))
        else:
            painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
            painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()
