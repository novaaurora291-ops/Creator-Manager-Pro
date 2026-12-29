"""Video Manager asset mix (v1.45.0): "All Assets" filter, "Mixed | By creator" toggle and the mix ordering.

Filter row (owner mockups ``cmp_v145_mix_mockups/mock_5.png`` open / ``mock_6.png`` closed)::

    [layers Laugh Factory Page v] [(o)(o)(o) 3 creators · Mixed v] [All Niches v] ... [Mixed|By creator] [Shuffle] [Clear]

* ``AssetFilterButton`` = first item of the row: "All Assets" + every asset of My Assets (saved assets and the demo
  assets that were not deleted, ``asset_folders.asset_links``) with its linked creators. Picking an asset makes the
  creator filter asset-aware (only that asset's linked creators, "All linked (Mixed)" on top).
* ``MixModeSwitch`` = segmented "Mixed | By creator" (lime = active), shown only while an asset is selected.
* Ordering (pure functions, unit tested):
  ``mixed_order``   round-robin interleave by creator (creator order = the dropdown order, each creator's videos in
                    the normal order) - deterministic, so pages never reshuffle on their own;
  ``shuffled_order`` a seeded random order: the same seed always gives the same order (stable across pagination
                    and refreshes) until Shuffle picks a new seed;
  ``by_creator_order`` grouped by creator (creators A-Z, case- and @-insensitive), the normal order inside a group.

v1.45.1: every asset row shows the asset's REAL logo - the same local picture My Assets shows (``AssetLink.avatar_path``
= ``AssetRecord.avatar_path``, saved under ``<data dir>/asset_photos`` when the asset was imported; drawn with My Assets'
``widgets.assets.avatar_pixmap``, no network) as a round avatar with a small platform badge (IG / YT / FB / TikTok) on
its lower-right corner, like the creator dropdown. No saved picture -> My Assets' initials circle + the badge. The
closed button shows the picked asset's small round logo instead of the layers icon ("All Assets" keeps layers).

Styles: ``app/styles/theme.qss`` block "Asset mix filter (v1.45.0)".
"""

from __future__ import annotations

import hashlib

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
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
from app.resources.icons import icon, pixmap
from app.services.asset_folders import AssetLink
from app.services.creator_links import handle_key
from app.widgets import popup_position

ALL_ASSETS = "All Assets"
MIXED = "mixed"
BY_CREATOR = "creator"
MODE_LABELS = {MIXED: "Mixed", BY_CREATOR: "By creator"}
CHIP_SUFFIX = {MIXED: "Mixed", BY_CREATOR: ""}   # creator chip: "3 creators · Mixed" / "3 creators" (grouped)
POPUP_WIDTH = 300
ROW_HEIGHT = 42
LOGO_SIZE = 28            # v1.45.1: row avatar (real asset logo + platform badge)
BUTTON_LOGO = 20          # v1.45.1: closed button avatar of the picked asset
VISIBLE_ROWS = 8
NAME_ROLE = Qt.ItemDataRole.UserRole          # asset name ("" = the "All Assets" row)
ROW_SELECTED = "#F0FAD9"
LIME = "#D7FF59"
LIME_BORDER = "#A7D33C"


# ---------------------------------------------------------------------- ordering (pure)
def _key(video) -> str:
    return handle_key(getattr(video, "username", ""))


def mixed_order(videos, creators=None) -> list:
    """Round-robin interleave by creator: 1st video of each creator, then the 2nd of each, ... ``creators`` gives the
    creator order (handles, any case / "@"); creators not in it follow in first-seen order."""
    groups: dict[str, list] = {}
    for video in videos:
        groups.setdefault(_key(video), []).append(video)
    order = [handle_key(name) for name in (creators or [])]
    keys = [key for key in dict.fromkeys(order) if key in groups] + [key for key in groups if key not in order]
    result: list = []
    depth = max((len(items) for items in groups.values()), default=0)
    for index in range(depth):
        for key in keys:
            items = groups[key]
            if index < len(items):
                result.append(items[index])
    return result


def _shuffle_rank(seed: int, video) -> str:
    return hashlib.md5(f"{seed}:{getattr(video, 'identifier', id(video))}".encode()).hexdigest()


def shuffled_order(videos, seed: int) -> list:
    """Seeded random order: each video's place depends only on (seed, its id), so the order is the same on every
    page / refresh (and a status change of one video does not move the others) until a new seed is picked."""
    return sorted(videos, key=lambda video: _shuffle_rank(seed, video))


def by_creator_order(videos) -> list:
    """Grouped by creator (A-Z, case- and @-insensitive); inside a group the normal order (stable sort)."""
    return sorted(videos, key=_key)


# ---------------------------------------------------------------------- asset logo (v1.45.1)
_LOGO_CACHE: dict[tuple, QPixmap] = {}


def asset_has_logo(link: AssetLink | None) -> bool:
    """True when the asset has a saved picture file (the one My Assets shows)."""
    from pathlib import Path

    path = getattr(link, "avatar_path", "") or ""
    return bool(path) and Path(path).is_file()


def asset_logo_pixmap(link: AssetLink, size: int = LOGO_SIZE, badge: bool = True) -> QPixmap:
    """Round avatar of the asset's real logo (My Assets' ``avatar_pixmap``: the saved local picture, else its initials
    circle) with the platform badge on the lower-right corner. Local files only - nothing is downloaded here."""
    from pathlib import Path

    from app.widgets.creator_picker import BRAND_KEYS

    path = link.avatar_path or ""
    mtime = Path(path).stat().st_mtime if path and Path(path).is_file() else 0.0
    key = (link.name, path, mtime, link.palette, link.platform, size, badge)
    cached = _LOGO_CACHE.get(key)
    if cached is not None:
        return cached
    from app.resources.brand_logos import brand_pixmap, has_brand
    from app.widgets.assets import avatar_pixmap

    base, _is_photo = avatar_pixmap(link.name, path if mtime else "", size, link.palette)
    scale = 3
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(QRectF(0, 0, size, size), base, QRectF(base.rect()))
    brand = BRAND_KEYS.get(link.platform, "") if badge else ""
    if brand and has_brand(brand):
        side = max(10.0, round(size * 0.44))
        ring = QRectF(size - side + 1, size - side + 1, side, side)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(ring)
        inner = side - 3
        logo = brand_pixmap(brand, int(inner))
        painter.drawPixmap(QRectF(ring.x() + 1.5, ring.y() + 1.5, inner, inner), logo, QRectF(logo.rect()))
    painter.end()
    if len(_LOGO_CACHE) > 256:
        _LOGO_CACHE.clear()
    _LOGO_CACHE[key] = image
    return image


# ---------------------------------------------------------------------- asset dropdown
class AssetFilterDelegate(QStyledItemDelegate):
    """One row: layers icon ("All Assets") / the asset's round logo + platform badge, asset name, "N creators" on the
    right, tick when picked."""

    def __init__(self, button: AssetFilterButton, parent: QObject | None = None):
        super().__init__(parent)
        self.button = button

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802 - Qt name
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        name = index.data(NAME_ROLE) or ""
        link = self.button.link(name)
        picked = name == self.button.asset
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(2, 1, -2, -1)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        current = bool(option.state & QStyle.StateFlag.State_Selected)
        if picked or hovered or current:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.c(ROW_SELECTED if picked else "#F5F5F0")))
            painter.drawRoundedRect(rect, 7, 7)
        if link is not None:
            logo_rect = QRectF(rect.x() + 8, rect.center().y() - LOGO_SIZE / 2, LOGO_SIZE, LOGO_SIZE)
            logo = asset_logo_pixmap(link, LOGO_SIZE)
        else:   # "All Assets": layers icon, centred in the avatar column
            logo_rect = QRectF(rect.x() + 8 + (LOGO_SIZE - 18) / 2, rect.center().y() - 9, 18, 18)
            logo = pixmap("layers", "#3A3A35", 18)
        painter.drawPixmap(logo_rect, logo, QRectF(logo.rect()))
        logo_rect = QRectF(rect.x() + 8, logo_rect.y(), LOGO_SIZE, logo_rect.height())
        font = QFont(option.font)
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold if picked else QFont.Weight.Medium)
        painter.setFont(font)
        right = rect.right() - 10
        if picked:   # lime tick on the right
            painter.setPen(QPen(QColor(theme.c("#4E7A26")), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            tick = QPainterPath(QPointF(right - 12, rect.center().y()))
            tick.lineTo(right - 8, rect.center().y() + 4)
            tick.lineTo(right - 1, rect.center().y() - 4)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
            right -= 20
        if link is not None:
            count = len(link.handles)
            meta = f"{count} creator{'s' if count != 1 else ''}"
            small = QFont(font)
            small.setPixelSize(11)
            small.setWeight(QFont.Weight.Normal)
            painter.setFont(small)
            painter.setPen(QColor(theme.c("#8A8A80")))
            meta_width = painter.fontMetrics().horizontalAdvance(meta) + 4
            painter.drawText(QRectF(right - meta_width, rect.y(), meta_width, rect.height()),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), meta)
            right -= meta_width + 8
            painter.setFont(font)
        painter.setPen(QColor(theme.c("#1A1A17")))
        left = logo_rect.right() + 10
        text = painter.fontMetrics().elidedText(name or ALL_ASSETS, Qt.TextElideMode.ElideRight, int(right - left))
        painter.drawText(QRectF(left, rect.y(), right - left, rect.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.restore()


class AssetFilterPopup(QFrame):
    """Search box (more than ``VISIBLE_ROWS`` assets) + the asset list. A Qt.Popup: a click outside closes it."""

    def __init__(self, button: AssetFilterButton):
        super().__init__(button, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.button = button
        self.setObjectName("AssetFilterPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(POPUP_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 6, 8)
        layout.setSpacing(6)
        self.search = QLineEdit()
        self.search.setObjectName("AssetFilterSearch")
        self.search.setPlaceholderText("Search asset...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(34)
        self.search.addAction(QAction(icon("search", "#8A8A80", 16), "", self.search),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.refilter)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("AssetFilterList")
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setItemDelegate(AssetFilterDelegate(button, self.list))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self.activate_item)
        layout.addWidget(self.list)
        self.empty_label = QLabel("No assets found")
        self.empty_label.setObjectName("AssetFilterEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setFixedHeight(36)
        layout.addWidget(self.empty_label)
        self.empty_label.hide()

    def refilter(self, text: str | None = None) -> None:
        query = (self.search.text() if text is None else text).strip().lower()
        self.list.clear()
        names = [""] if not query else []
        names += [link.name for link in self.button.links if not query or query in link.name.lower()]
        for name in names:
            item = QListWidgetItem()
            item.setData(NAME_ROLE, name)
            item.setData(Qt.ItemDataRole.DisplayRole, name or ALL_ASSETS)
            item.setToolTip(name or ALL_ASSETS)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.list.addItem(item)
        self.empty_label.setVisible(not names)
        self.list.setVisible(bool(names))
        if names:
            self.list.setCurrentRow(names.index(self.button.asset) if self.button.asset in names else 0)
        rows = min(max(len(names), 1), VISIBLE_ROWS)
        self.list.setFixedHeight(rows * ROW_HEIGHT + 2)
        self.adjustSize()

    def row_texts(self) -> list[str]:
        return [self.list.item(row).data(Qt.ItemDataRole.DisplayRole) for row in range(self.list.count())]

    def activate_item(self, item: QListWidgetItem) -> None:
        self.hide()
        self.button.set_asset(item.data(NAME_ROLE) or "")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            count = self.list.count()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and count:
                row = max(0, min(count - 1, self.list.currentRow() + (1 if key == Qt.Key.Key_Down else -1)))
                self.list.setCurrentRow(row)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.list.currentItem() is not None:
                self.activate_item(self.list.currentItem())
                return True
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(watched, event)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().hideEvent(event)
        self.button.setDown(False)
        self.button.update()


class AssetFilterButton(QPushButton):
    """"All Assets" filter button (layers icon) + its dropdown. ``provider()`` returns the current ``AssetLink``s and is
    read again each time the dropdown opens, so assets / links changed on My Assets show up without a restart."""

    assetChanged = Signal(str)            # asset name ("" = All Assets)
    currentTextChanged = Signal(str)      # QComboBox-compatible

    def __init__(self, provider=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AssetFilterButton")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setIcon(icon("layers", "#171717", 16))
        self.setIconSize(QSize(16, 16))
        self.icon_kind = "layers"          # v1.45.1: "layers" (All Assets) / "logo" (the picked asset's round logo)
        self.provider = provider or (lambda: [])
        self.links: list[AssetLink] = []
        self.asset = ""
        self.popup = AssetFilterPopup(self)
        self.clicked.connect(self.showPopup)
        self.reload()
        self._refresh_text()

    # ---------------------------------------------------------------- data
    def reload(self) -> None:
        try:
            self.links = list(self.provider())
        except Exception:  # noqa: BLE001 - a broken DB must not break the page
            self.links = []

    def link(self, name: str) -> AssetLink | None:
        return next((link for link in self.links if link.name == name), None) if name else None

    def names(self) -> list[str]:
        return [link.name for link in self.links]

    def handles(self) -> tuple[str, ...]:
        link = self.link(self.asset)
        return link.handles if link is not None else ()

    # ---------------------------------------------------------------- selection
    def set_asset(self, name: str, emit: bool = True) -> None:
        name = name if name and self.link(name) is not None else ""
        if name == self.asset:
            return
        self.asset = name
        self._refresh_text()
        if emit and not self.signalsBlocked():
            self.assetChanged.emit(name)
            self.currentTextChanged.emit(self.currentText())

    def currentText(self) -> str:  # noqa: N802 - QComboBox name
        return self.asset or ALL_ASSETS

    def setCurrentText(self, text: str) -> None:  # noqa: N802 - QComboBox name
        text = (text or "").strip()
        if text and not text.startswith("All ") and self.link(text) is None:
            self.reload()
        self.set_asset("" if not text or text.startswith("All ") else text)

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - QComboBox name
        names = self.names()
        self.set_asset(names[index - 1] if 0 < index <= len(names) else "")

    def count(self) -> int:
        return len(self.links) + 1

    def itemText(self, index: int) -> str:  # noqa: N802 - QComboBox name
        names = self.names()
        return ALL_ASSETS if index == 0 else names[index - 1] if 0 < index <= len(names) else ""

    # ---------------------------------------------------------------- popup
    def showPopup(self) -> None:  # noqa: N802 - QComboBox name
        if not self.isEnabled():
            return
        self.reload()
        if self.asset and self.link(self.asset) is None:   # the asset was deleted meanwhile
            self.set_asset("")
        else:
            self._refresh_icon(self.link(self.asset))      # its picture may have changed on My Assets
        many = len(self.links) > VISIBLE_ROWS
        self.popup.search.setVisible(many)
        self.popup.search.blockSignals(True)
        self.popup.search.clear()
        self.popup.search.blockSignals(False)
        self.popup.refilter("")
        self.popup.adjustSize()
        size = (self.popup.width(), self.popup.height())
        (x, y, _w, _h), _side = popup_position.place_dropdown(self, size, gap=4, match_width=False,
                                                               min_height=size[1])
        self.popup.move(x, y)
        self.setDown(True)
        self.popup.show()
        self.popup.raise_()
        self.popup.activateWindow()
        if many:
            self.popup.search.setFocus(Qt.FocusReason.PopupFocusReason)

    def hidePopup(self) -> None:  # noqa: N802
        self.popup.hide()

    def isPopupVisible(self) -> bool:  # noqa: N802
        return self.popup.isVisible()

    # ---------------------------------------------------------------- look
    def _refresh_text(self) -> None:
        text = self.currentText()
        self.setText(text.replace("&", "&&"))
        self.setProperty("active", bool(self.asset))
        link = self.link(self.asset)
        self._refresh_icon(link)
        self.setToolTip(f"{link.name} · {len(link.handles)} linked creators" if link else
                        "Filter videos by asset (its linked creators)")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _refresh_icon(self, link: AssetLink | None) -> None:
        """v1.45.1: picked asset -> its small round logo + platform badge (like the creator chip's stacked avatars);
        "All Assets" -> the layers icon."""
        if link is not None:
            self.setIcon(QIcon(asset_logo_pixmap(link, BUTTON_LOGO)))
            self.setIconSize(QSize(BUTTON_LOGO, BUTTON_LOGO))
            self.icon_kind = "logo"
        else:
            self.setIcon(icon("layers", "#171717", 16))
            self.setIconSize(QSize(16, 16))
            self.icon_kind = "layers"
        self.setProperty("logo", self.icon_kind == "logo")

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.c("#668E39" if self.underMouse() else "#171717")) if self.isEnabled() else QColor(theme.c("#A3A39B"))
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 17, self.height() / 2)
        flip = -1 if self.isPopupVisible() else 1
        painter.drawLine(center + QPointF(-4, -2 * flip), center + QPointF(0, 2 * flip))
        painter.drawLine(center + QPointF(0, 2 * flip), center + QPointF(4, -2 * flip))
        painter.end()


# ---------------------------------------------------------------------- Mixed | By creator
class MixModeSwitch(QFrame):
    """Segmented "Mixed | By creator" toggle; the active half is lime (QSS ``MixModeButton:checked``)."""

    modeChanged = Signal(str)   # MIXED / BY_CREATOR

    def __init__(self, mode: str = MIXED, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("MixModeSwitch")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        for key, label in MODE_LABELS.items():
            button = QPushButton(label)
            button.setObjectName("MixModeButton")
            button.setCheckable(True)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setFixedHeight(28)
            button.setToolTip("One grid, the selected creators' videos interleaved" if key == MIXED
                              else "Videos grouped by creator")
            button.clicked.connect(lambda _checked=False, value=key: self.set_mode(value, emit=True))
            layout.addWidget(button)
            self.buttons[key] = button
        self.mixed_button = self.buttons[MIXED]
        self.creator_button = self.buttons[BY_CREATOR]
        self.mode = ""
        self.set_mode(mode)

    def set_mode(self, mode: str, emit: bool = False) -> None:
        mode = BY_CREATOR if mode == BY_CREATOR else MIXED
        changed = mode != self.mode
        self.mode = mode
        for key, button in self.buttons.items():
            button.setChecked(key == mode)
        if emit and changed:
            self.modeChanged.emit(mode)


# ---------------------------------------------------------------- v1.46.0 Online mix: Excel | Online | Both
SOURCE_EXCEL = "excel"
SOURCE_ONLINE = "online"
SOURCE_BOTH = "both"
SOURCE_SWITCH_LABELS = {SOURCE_EXCEL: "Excel", SOURCE_ONLINE: "Online", SOURCE_BOTH: "Both"}
SOURCE_TIPS = {SOURCE_EXCEL: "Only videos in your library (Excel import / saved)",
               SOURCE_ONLINE: "Only the linked creators' latest videos from their profile pages",
               SOURCE_BOTH: "Library videos and online profile videos together"}


class SourceSwitch(QFrame):
    """Segmented "Excel | Online | Both" toggle (shown only while an asset is picked); the active part is lime
    (QSS ``SourceSwitchButton:checked``)."""

    sourceChanged = Signal(str)   # SOURCE_EXCEL / SOURCE_ONLINE / SOURCE_BOTH

    def __init__(self, source: str = SOURCE_BOTH, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SourceSwitch")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        for key, label in SOURCE_SWITCH_LABELS.items():
            button = QPushButton(label)
            button.setObjectName("SourceSwitchButton")
            button.setCheckable(True)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setFixedHeight(28)
            button.setToolTip(SOURCE_TIPS[key])
            button.clicked.connect(lambda _checked=False, value=key: self.set_source(value, emit=True))
            layout.addWidget(button)
            self.buttons[key] = button
        self.source = ""
        self.set_source(source)

    def set_source(self, source: str, emit: bool = False) -> None:
        source = source if source in SOURCE_SWITCH_LABELS else SOURCE_BOTH
        changed = source != self.source
        self.source = source
        for key, button in self.buttons.items():
            button.setChecked(key == source)
        if emit and changed:
            self.sourceChanged.emit(source)
