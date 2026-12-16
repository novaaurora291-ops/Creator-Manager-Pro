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

v1.45.0 asset scope (``set_asset_scope``): while an asset is picked in the Asset filter the dropdown lists only that
asset's linked creators, each with its video count on the right, under "All linked (Mixed)". Nothing ticked = every
linked creator (all rows show ticked); a click unticks / ticks one (the last one stays ticked); "All linked" ticks
all again. Closed label: "3 creators · Mixed" / "@name" / "2 creators · Mixed" with up to 3 stacked avatars.
``clear_asset_scope`` goes back to the plain "All Creators" list.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, Signal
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
from app.widgets import popup_position
from app.widgets.creator_picker import BRAND_KEYS, creator_avatar

ALL_LABEL = "All Creators"
ALL_LINKED_LABEL = "All linked (Mixed)"    # v1.45.0 asset scope: top row
STACK_AVATAR = 20                          # closed button: stacked avatars of the picked creators (asset scope)
STACK_STEP = 12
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
POPUP_WIDTH_SOURCES = 380  # v1.46.0: wider while the rows carry "Excel N · Online N" tags
SOURCE_TAG_COLORS = {"excel": ("#EFEFEA", "#55554E"), "ok": ("#D7FF59", "#171717"),
                     "loading": ("#F0FAD9", "#405B1D"), "error": ("#FDECEC", "#B42318")}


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
        scoped = self.button.scoped
        if scoped:
            checked = (not self.button.selected) if is_all else username in self.button.effective_selection()
        else:
            checked = (not self.button.selected) if is_all else username in self.button.selected
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(2, 1, -2, -1)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        current = bool(option.state & QStyle.StateFlag.State_Selected)
        lit = checked and (scoped or not is_all)    # asset scope: "All linked" lights up too (mockup)
        if lit or hovered or current:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ROW_SELECTED if lit else "#F5F5F0"))
            painter.drawRoundedRect(rect, 7, 7)
        # checkbox
        box = QRectF(rect.x() + 8, rect.center().y() - 8, 16, 16)
        if lit:
            painter.setPen(QPen(QColor(LIME_BORDER), 1))
            painter.setBrush(QColor(LIME))
        else:
            painter.setPen(QPen(QColor("#C9CAC0"), 1))
            painter.setBrush(QColor("#FFFFFF"))
        painter.drawRoundedRect(box, 4, 4)
        if lit:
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
        if scoped and is_all:
            name_font = QFont(text_font)
            name_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(name_font)
            painter.setPen(QColor("#1A1A17"))
            painter.drawText(QRectF(serial_left, rect.y(), rect.right() - serial_left - 6, rect.height()),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), ALL_LINKED_LABEL)
            painter.restore()
            return
        if scoped:
            serial_left -= 26      # no serial numbers in the asset scope (mockup)
        elif not is_all:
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
        right = rect.right() - 6
        sources = self.button.source_counts.get(username) if scoped and not is_all else None
        if sources is not None:     # v1.46.0 Online mix: "Excel N" + lime "Online N" tags on the right
            right = self._paint_source_tags(painter, rect, right, text_font, sources)
        elif scoped and not is_all:   # video count on the right
            count_font = QFont(text_font)
            count_font.setPixelSize(12)
            painter.setFont(count_font)
            painter.setPen(QColor("#77776F"))
            count = str(self.button.counts.get(username, 0))
            count_width = painter.fontMetrics().horizontalAdvance(count) + 6
            painter.drawText(QRectF(right - count_width - 4, rect.y(), count_width, rect.height()),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), count)
            right -= count_width + 12
        name_font = QFont(text_font)
        name_font.setBold(is_all)
        name_font.setWeight(QFont.Weight.DemiBold if is_all or (scoped and checked) else QFont.Weight.Medium)
        painter.setFont(name_font)
        painter.setPen(QColor("#1A1A17"))
        width = right - name_left
        text = ALL_LABEL if is_all else str(username)
        text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(QRectF(name_left, rect.y(), width, rect.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.restore()


    @staticmethod
    def _paint_source_tags(painter: QPainter, rect: QRectF, right: float, base_font: QFont,
                           sources: tuple[int, int | None, str]) -> float:
        """Draw [Excel N] [(globe) Online N] right-aligned; returns the new right edge for the name."""
        excel, online, state = sources
        font = QFont(base_font)
        font.setPixelSize(10)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        height = 18.0
        top = rect.center().y() - height / 2
        online_text = "Online …" if state == "loading" else "Online !" if state == "error" else f"Online {online or 0}"
        tags = [(online_text, state), (f"Excel {excel}", "excel")]
        for text, kind in tags:
            globe = kind != "excel"
            width = metrics.horizontalAdvance(text) + 12 + (13 if globe else 0)
            box = QRectF(right - width, top, width, height)
            fill, ink = SOURCE_TAG_COLORS.get(kind, SOURCE_TAG_COLORS["ok"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(box, 5, 5)
            x = box.x() + 6
            if globe:
                mark = pixmap("globe", ink, 11)
                painter.drawPixmap(QRectF(x, box.center().y() - 5.5, 11, 11), mark, QRectF(mark.rect()))
                x += 13
            painter.setPen(QColor(ink))
            painter.drawText(QRectF(x, box.y(), box.right() - x - 4, height),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
            right = box.x() - 5
        return right - 5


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
            all_label = ALL_LINKED_LABEL if self.button.scoped else ALL_LABEL
            item.setData(Qt.ItemDataRole.DisplayRole, all_label if username is None else username)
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
        scoped = self.button.scoped
        for row in range(self.list.count()):
            item = self.list.item(row)
            name = item.data(USERNAME_ROLE)
            if scoped:
                texts.append(ALL_LINKED_LABEL if name is None else f"{name} ({self.button.counts.get(name, 0)})")
            else:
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
        self.scoped = False                    # v1.45.0: True while an asset is picked (its linked creators only)
        self.counts: dict[str, int] = {}       # asset scope: "@name" -> video count shown on the right
        self.mix_label = "Mixed"               # asset scope: closed label suffix ("Mixed"; "" = By creator)
        # v1.46.0 Online mix: "@name" -> (Excel count, Online count | None, online state "ok"/"loading"/"error"/"")
        self.source_counts: dict[str, tuple[int, int | None, str]] = {}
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

    # ---------------------------------------------------------------- v1.45.0 asset scope
    def set_asset_scope(self, options: list[vi.CreatorOption], counts: dict[str, int] | None = None,
                        keep: bool = False) -> None:
        """List only an asset's linked creators ("All linked (Mixed)" on top). ``keep`` keeps ticks that are still
        listed (a reload of the same asset); otherwise every linked creator is picked."""
        was = self.scoped
        self.scoped = True
        self.counts = dict(counts or {})
        if not (keep and was):
            self.selected = set()
        self.set_creators(options)
        self._normalize_scope()
        self._refresh_text()
        if self.popup.isVisible():
            self.popup.refilter()

    def clear_asset_scope(self, options: list[vi.CreatorOption]) -> None:
        """Back to the plain "All Creators" list (no ticks)."""
        self.scoped = False
        self.counts = {}
        self.set_source_counts({})
        self.selected = set()
        self.set_creators(options)
        self._refresh_text()

    def set_counts(self, counts: dict[str, int]) -> None:
        counts = dict(counts)
        if counts != self.counts:
            self.counts = counts
            self.popup.list.viewport().update()

    def set_source_counts(self, counts: dict[str, tuple[int, int | None, str]]) -> None:
        """v1.46.0: per-creator Excel / Online counts ({} = plain counts, e.g. no asset or source "Excel")."""
        counts = dict(counts or {})
        if counts != self.source_counts:
            self.source_counts = counts
            self.popup.setFixedWidth(POPUP_WIDTH_SOURCES if counts else POPUP_WIDTH)
            self.popup.list.viewport().update()

    def source_text(self, username: str) -> str:
        """Tests: the row's tags as text ("Excel 3 · Online 12", "Online …" while loading)."""
        sources = self.source_counts.get(username)
        if sources is None:
            return ""
        excel, online, state = sources
        online_text = "…" if state == "loading" else "!" if state == "error" else str(online or 0)
        return f"Excel {excel} · Online {online_text}"

    def set_mix_label(self, label: str) -> None:
        if label != self.mix_label:
            self.mix_label = label
            self._refresh_text()

    def effective_selection(self) -> list[str]:
        """Creators whose videos are shown: the ticked ones, or every listed one when nothing is ticked."""
        return self.selected_usernames() or self.usernames()

    def _normalize_scope(self) -> None:
        if self.scoped and self.selected and self.selected >= set(self.usernames()):
            self.selected = set()          # every linked creator ticked = "All linked"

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
        if self.scoped and wanted >= set(self.usernames()):
            wanted = set()
        if wanted == self.selected:
            return
        self.selected = wanted
        self._refresh_text()
        self.popup.list.viewport().update()
        if emit:
            self._emit()

    def toggle(self, username: str) -> None:
        if self.scoped:
            wanted = set(self.effective_selection()) ^ {username}
            if not wanted:
                return                     # the last picked creator stays picked
            if wanted >= set(self.usernames()):
                wanted = set()
            self.set_selected(wanted)
            return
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
        if self.scoped:
            names = names or self.usernames()
            if not names:
                return "No linked creators"
            if len(names) == 1:
                return names[0]
            return f"{len(names)} creators · {self.mix_label}" if self.mix_label else f"{len(names)} creators"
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
        # v1.45.0: an asset's few linked creators need no search box (mockup); long lists keep it
        self.popup.search.setVisible(not self.scoped or len(self.options) > VISIBLE_ROWS)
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
        self.popup.hide()

    def isPopupVisible(self) -> bool:  # noqa: N802
        return self.popup.isVisible()

    # ---------------------------------------------------------------- look
    def stack_options(self) -> list[vi.CreatorOption]:
        """Asset scope: the picked creators whose avatars stack on the closed button (max 3)."""
        if not self.scoped:
            return []
        return [option for name in self.effective_selection()[:3] if (option := self.option(name)) is not None]

    def _refresh_text(self) -> None:
        names = self.selected_usernames()
        self.setText(self.currentText())
        self.setProperty("active", bool(names) or self.scoped)
        self.setProperty("stack", str(len(self.stack_options())))   # QSS: room for the stacked avatars
        if self.scoped:
            shown = self.effective_selection()
            self.setToolTip(", ".join(shown) if shown else "This asset has no linked creators")
        else:
            self.setToolTip(", ".join(names) if names else "Filter videos by one or more creators")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor("#668E39" if self.underMouse() else "#171717") if self.isEnabled() else QColor("#A3A39B")
        stack = self.stack_options()
        if stack:   # v1.45.0: stacked avatars (white ring) left of "3 creators · Mixed"
            top = (self.height() - STACK_AVATAR) / 2
            for position, option in reversed(list(enumerate(stack))):
                left = 9 + position * STACK_STEP
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawEllipse(QRectF(left - 1.5, top - 1.5, STACK_AVATAR + 3, STACK_AVATAR + 3))
                painter.drawPixmap(QRectF(left, top, STACK_AVATAR, STACK_AVATAR), filter_avatar(option, AVATAR_SIZE),
                                   QRectF(0, 0, AVATAR_SIZE * 3, AVATAR_SIZE * 3))
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 17, self.height() / 2)
        if self.isPopupVisible():
            painter.drawLine(center + QPointF(-4, 2), center + QPointF(0, -2))
            painter.drawLine(center + QPointF(0, -2), center + QPointF(4, 2))
        else:
            painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
            painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()
