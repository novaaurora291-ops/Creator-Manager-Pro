"""Video Manager "All Niches" cascading menu (v1.27.0, owner's mockup).

Clicking the "All Niches" filter button opens a white menu directly below it, left edges aligned::

    [grid]     All Niches
    [scissors] Hair & Beauty      >   <- hovered: pale lime row; rows with sub-niches carry a chevron
    [smile]    Comedy & Skits           +--------------------------+
    [coffee]   Lifestyle                | All Hair Sub-Niches      |  <- flyout, opens right next to the hovered
    [gamepad]  Tech & Gaming            | Dreadlocks               |     row (left of the menu when it would leave
    [dumbbell] Fitness                  | ...                      |     the app window), slim scrollbar
                                        | Edge Control             |  <- selected sub-niche: lime row
                                        +--------------------------+

* Both panels live in ONE ``Qt.Popup`` window whose geometry is the union of the two panels; a window mask keeps
  the gap between them see-through and a click on it (or anywhere outside) closes the menu. One popup = no nested
  popup grabs, so moving the mouse between the menu and the flyout just works.
* Heights are clamped to the space left inside the app window (menu: below the button; flyout: whole window
  height, shifted up when needed); longer lists scroll.
* Picking a sub-niche = niche (its group) + that sub-niche; "All Hair Sub-Niches" = the group with no sub-niche;
  "All Niches" = both reset. Rows without sub-niches select their niche at once.
* Keyboard: Up / Down, Right (open flyout), Left (back), Enter / Space (pick), Escape (close).

``NicheFilterButton`` keeps the small QComboBox API the Video Manager uses (``currentText`` / ``setCurrentText`` /
``setCurrentIndex(0)`` / ``count`` / ``itemText``). Rows, sub-niches and icons all come from
``app.data.niche_taxonomy.get_taxonomy()`` (the one central taxonomy accessor; since v1.29 read from the database:
10 main niches, each with its sub-niches and a chevron, Lucide icons drawn at the screen's device pixel ratio).
Styles: ``app/styles/theme.qss`` (``NicheFilter`` block).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPainterPath, QPen, QPolygon, QRegion
from PySide6.QtWidgets import (
    QFrame,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.data import niche_taxonomy
from app.data.niche_taxonomy import ALL_NICHES, group_by_label, group_for_niche, group_for_sub_niche, is_group
from app.resources import lucide_icons
from app.widgets import popup_position

MENU_WIDTH = 232
FLYOUT_WIDTH = 248            # v1.29: room for "All Fashion & Beauty Sub-Niches"
ROW_HEIGHT = 34
SUB_ROW_HEIGHT = 28
PANEL_PAD = 6                 # inner padding of each white panel
GAP = 2                       # space between the menu and the flyout
EDGE_MARGIN = 8               # keep this far from the app window's edges
BUTTON_GAP = 4                # menu top = button bottom + this
MENU_MAX_ROWS = 12
FLYOUT_MAX_ROWS = 8           # mockup: All Hair Sub-Niches + 7 rows visible, the rest scroll
HOVER_DELAY_MS = 140          # open / switch the flyout after the pointer rests on a row
PALE_LIME = "#EEF8D3"         # hovered / open row
SELECTED_SOFT = "#F6FAEA"     # selected niche row while another row is hovered
LIME = "#D7FF59"              # selected sub-niche (theme lime)
HOVER_GREY = "#F3F3EE"
TEXT = "#1A1A17"
MUTED = "#8A8A80"
LABEL_ROLE = Qt.ItemDataRole.UserRole          # group label / extra niche / sub-niche ("" = the "All ..." row)
ICON_ROLE = Qt.ItemDataRole.UserRole + 1
HAS_SUB_ROLE = Qt.ItemDataRole.UserRole + 2


def menu_rows(extra: list[str] | None = None) -> list[tuple[str, str, bool]]:
    """(label, icon, has_sub_niches) in menu order; "" label = the "All Niches" row."""
    rows = [("", "grid", False)]
    rows += [(group.label, group.icon, bool(group.sub_niches)) for group in niche_taxonomy.get_taxonomy()]
    rows += [(name, "tag", False) for name in (extra or [])]
    return rows


class _MenuDelegate(QStyledItemDelegate):
    def __init__(self, popup: NicheCascadePopup, flyout: bool, parent: QObject | None = None):
        super().__init__(parent)
        self.popup = popup
        self.flyout = flyout

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802 - Qt name
        return QSize(option.rect.width(), SUB_ROW_HEIGHT if self.flyout else ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        button = self.popup.button
        label = index.data(LABEL_ROLE) or ""
        row = index.row()
        rect = QRectF(option.rect).adjusted(0, 1, -1, -1)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(option.font)
        font.setPixelSize(13)
        if self.flyout:
            group = self.popup.flyout_group
            selected = button.niche == group and (button.sub_niche == (label or "All"))
            hovered = row == self.popup.flyout_hover
            fill = LIME if selected else HOVER_GREY if hovered else ""
            weight = QFont.Weight.DemiBold if selected else QFont.Weight.Normal
            text_left = rect.x() + 12
        else:
            target = label or "All"
            selected = button.niche == target
            active = row == self.popup.active_row()
            fill = PALE_LIME if active else SELECTED_SOFT if selected and self.popup.active_row() < 0 else ""
            weight = QFont.Weight.DemiBold if selected or active else QFont.Weight.Normal
            icon_name = index.data(ICON_ROLE) or "tag"
            icon_size = 19
            art = lucide_icons.pixmap(icon_name, "#171717", icon_size, painter.device().devicePixelRatioF())
            text_left = rect.x() + 44
        if fill:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(rect, 7, 7)
        if not self.flyout:
            top = rect.center().y() - icon_size / 2
            painter.drawPixmap(QRectF(rect.x() + 13, top, icon_size, icon_size), art, QRectF(art.rect()))
        font.setWeight(weight)
        painter.setFont(font)
        painter.setPen(QColor(theme.c(TEXT)))
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        right_pad = 30 if (not self.flyout and index.data(HAS_SUB_ROLE)) else 10
        width = rect.right() - text_left - right_pad
        text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(QRectF(text_left, rect.y(), width, rect.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        if not self.flyout and index.data(HAS_SUB_ROLE):
            dark = row == self.popup.active_row()
            painter.setPen(QPen(QColor(theme.c("#171717" if dark else "#9A9A90")), 1.8, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            c = QPointF(rect.right() - 15, rect.center().y())
            painter.drawLine(c + QPointF(-2.5, -4.5), c + QPointF(2, 0))
            painter.drawLine(c + QPointF(2, 0), c + QPointF(-2.5, 4.5))
        painter.restore()


class _Panel(QFrame):
    """One white rounded panel holding a list (menu or flyout)."""

    def __init__(self, name: str, list_name: str, parent: QWidget):
        super().__init__(parent)
        self.setObjectName(name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(PANEL_PAD, PANEL_PAD, 3, PANEL_PAD)
        layout.setSpacing(0)
        self.list = QListWidget()
        self.list.setObjectName(list_name)
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        layout.addWidget(self.list)

    def content_height(self, row_height: int, max_rows: int) -> int:
        rows = min(max(self.list.count(), 1), max_rows)
        return rows * row_height + 2 * PANEL_PAD + 2


class NicheCascadePopup(QWidget):
    """The menu + flyout popup. Positions are kept in global coordinates and laid out into one popup window."""

    def __init__(self, button: NicheFilterButton):
        super().__init__(button, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.button = button
        self.setObjectName("NicheCascadePopup")
        self.menu = _Panel("NicheMenuPanel", "NicheMenuList", self)
        self.menu.list.setItemDelegate(_MenuDelegate(self, False, self.menu.list))
        self.flyout = _Panel("NicheFlyoutPanel", "NicheFlyoutList", self)
        self.flyout.list.setItemDelegate(_MenuDelegate(self, True, self.flyout.list))
        self.flyout.hide()
        self.hover_row = -1            # menu row under the pointer / keyboard cursor
        self.open_row = -1             # menu row whose flyout is open
        self.flyout_hover = -1
        self.flyout_group = ""
        self.flyout_side = "right"
        self.menu_side = "below"       # v1.39.0: "above" when the button sits too low in the window
        self.keyboard_in_flyout = False
        self.menu_rect = QRect()       # global
        self.flyout_rect = QRect()     # global
        self.bounds = QRect()          # global rect the panels must stay inside (app window ∩ screen)
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(HOVER_DELAY_MS)
        self._hover_timer.timeout.connect(self._settle_hover)
        for view in (self.menu.list, self.flyout.list):
            view.viewport().installEventFilter(self)
            view.viewport().setMouseTracking(True)
        self.menu.list.itemClicked.connect(self._menu_clicked)
        self.flyout.list.itemClicked.connect(self._flyout_clicked)

    # ---------------------------------------------------------------- content
    def populate(self) -> None:
        self.menu.list.clear()
        for label, icon_name, has_sub in menu_rows(self.button.extra):
            item = QListWidgetItem(label or ALL_NICHES)
            item.setData(LABEL_ROLE, label)
            item.setData(ICON_ROLE, icon_name)
            item.setData(HAS_SUB_ROLE, has_sub)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.menu.list.addItem(item)

    def row_label(self, row: int) -> str:
        item = self.menu.list.item(row)
        return (item.data(LABEL_ROLE) or "") if item is not None else ""

    def row_has_sub(self, row: int) -> bool:
        item = self.menu.list.item(row)
        return bool(item is not None and item.data(HAS_SUB_ROLE))

    def row_for_label(self, label: str) -> int:
        return next((row for row in range(self.menu.list.count()) if self.row_label(row) == label), -1)

    def active_row(self) -> int:
        """Row painted pale lime: the hovered one, else the one whose flyout is open."""
        return self.hover_row if self.hover_row >= 0 else self.open_row

    def menu_texts(self) -> list[str]:
        return [self.menu.list.item(row).text() for row in range(self.menu.list.count())]

    def flyout_texts(self) -> list[str]:
        return [self.flyout.list.item(row).text() for row in range(self.flyout.list.count())]

    # ---------------------------------------------------------------- geometry
    def _window_bounds(self) -> QRect:
        window = self.button.window()
        rect = QRect(window.mapToGlobal(QPoint(0, 0)), window.size())
        screen = self.button.screen()
        if screen is not None:
            rect = rect.intersected(screen.availableGeometry())
        return rect.adjusted(EDGE_MARGIN, EDGE_MARGIN, -EDGE_MARGIN, -EDGE_MARGIN)

    def open_below(self) -> None:
        self.populate()
        self.bounds = self._window_bounds()
        # v1.39.0: shared placement - under the button, above it when there is too little room below, height capped
        wanted = self.menu.content_height(ROW_HEIGHT, MENU_MAX_ROWS)
        bounds = (self.bounds.x(), self.bounds.y(), self.bounds.width(), self.bounds.height())
        (x, y, _w, height), self.menu_side = popup_position.dropdown_rect(
            popup_position.global_rect(self.button), (MENU_WIDTH, wanted), bounds, gap=BUTTON_GAP,
            min_height=min(wanted, 3 * ROW_HEIGHT + 2 * PANEL_PAD + 2))
        self.menu_rect = QRect(x, y, MENU_WIDTH, height)
        self.hover_row = -1
        self.open_row = -1
        self.flyout_hover = -1
        self.keyboard_in_flyout = False
        self.flyout_rect = QRect()
        self.flyout.hide()
        self._apply_layout()
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        # opening on a niche that has sub-niches selected shows its flyout straight away (selection in context)
        row = self.row_for_label(self.button.niche)
        if row >= 0 and self.row_has_sub(row) and self.button.sub_niche != "All":
            self.open_flyout(row)

    def open_flyout(self, row: int) -> None:
        label = self.row_label(row)
        group = group_by_label(label)
        if group is None or not group.sub_niches:
            self.close_flyout()
            return
        self.open_row = row
        self.flyout_group = label
        self.flyout_hover = -1
        flyout_list = self.flyout.list
        flyout_list.clear()
        for name in ("", *group.sub_niches):
            item = QListWidgetItem(name or group.all_sub_label or f"All {label}")
            item.setData(LABEL_ROLE, name)
            item.setSizeHint(QSize(0, SUB_ROW_HEIGHT))
            flyout_list.addItem(item)
        item_rect = self.menu.list.visualItemRect(self.menu.list.item(row))
        row_top = self.menu.list.viewport().mapToGlobal(item_rect.topLeft()).y()
        height = min(self.flyout.content_height(SUB_ROW_HEIGHT, FLYOUT_MAX_ROWS), self.bounds.height())
        top = row_top - PANEL_PAD - 1                       # first flyout row lines up with the hovered row
        if top + height - 1 > self.bounds.bottom():
            top = self.bounds.bottom() - height + 1
        top = max(top, self.bounds.top())
        x = self.menu_rect.right() + 1 + GAP
        self.flyout_side = "right"
        if x + FLYOUT_WIDTH - 1 > self.bounds.right():     # no room on the right inside the app -> open left
            left_x = self.menu_rect.left() - GAP - FLYOUT_WIDTH
            room_right = self.bounds.right() - self.menu_rect.right()
            room_left = self.menu_rect.left() - self.bounds.left()
            if left_x >= self.bounds.left() or room_left > room_right:
                x = max(left_x, self.bounds.left())
                self.flyout_side = "left"
            else:                                           # neither side fits: stay right, kept inside the app
                x = self.bounds.right() - FLYOUT_WIDTH + 1
        self.flyout_rect = QRect(x, top, FLYOUT_WIDTH, height)
        self.flyout.show()
        self._apply_layout()
        selected = self.button.sub_niche if self.button.niche == label else "All"
        sel_row = next((r for r in range(flyout_list.count())
                        if (flyout_list.item(r).data(LABEL_ROLE) or "All") == selected), 0)
        flyout_list.scrollToItem(flyout_list.item(sel_row), QListWidget.ScrollHint.EnsureVisible)
        self.menu.list.viewport().update()

    def close_flyout(self) -> None:
        self.open_row = -1
        self.flyout_group = ""
        self.flyout_hover = -1
        self.keyboard_in_flyout = False
        self.flyout_rect = QRect()
        if self.flyout.isVisible():
            self.flyout.hide()
            self._apply_layout()
        self.menu.list.viewport().update()

    def _apply_layout(self) -> None:
        union = QRect(self.menu_rect)
        if self.flyout.isVisible() and self.flyout_rect.isValid():
            union = union.united(self.flyout_rect)
        self.setGeometry(union)
        origin = union.topLeft()
        self.menu.setGeometry(self.menu_rect.translated(-origin))
        region = self._rounded(self.menu.geometry())
        if self.flyout.isVisible():
            self.flyout.setGeometry(self.flyout_rect.translated(-origin))
            region = region.united(self._rounded(self.flyout.geometry()))
        self.setMask(region)

    @staticmethod
    def _rounded(rect: QRect, radius: float = 10.0) -> QRegion:
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), radius, radius)
        return QRegion(QPolygon([point.toPoint() for point in path.toFillPolygon()]))

    def menu_global_rect(self) -> QRect:
        return QRect(self.menu_rect)

    def flyout_global_rect(self) -> QRect:
        return QRect(self.flyout_rect) if self.flyout.isVisible() else QRect()

    # ---------------------------------------------------------------- pointer
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        kind = event.type()
        if watched is self.menu.list.viewport():
            if kind == QEvent.Type.MouseMove:
                index = self.menu.list.indexAt(event.position().toPoint())
                self.set_hover(index.row() if index.isValid() else -1)
            elif kind == QEvent.Type.Leave:
                self.hover_row = -1                 # the open row (if any) stays lit via active_row()
                self.menu.list.viewport().update()
        elif watched is self.flyout.list.viewport():
            if kind == QEvent.Type.MouseMove:
                self._hover_timer.stop()            # reached the flyout: keep it, keep its row lit
                self.hover_row = -1
                index = self.flyout.list.indexAt(event.position().toPoint())
                row = index.row() if index.isValid() else -1
                if row != self.flyout_hover:
                    self.flyout_hover = row
                    self.flyout.list.viewport().update()
                self.menu.list.viewport().update()
            elif kind == QEvent.Type.Leave:
                self.flyout_hover = -1
                self.flyout.list.viewport().update()
        return super().eventFilter(watched, event)

    def set_hover(self, row: int) -> None:
        if row == self.hover_row:
            return
        self.hover_row = row
        self.menu.list.viewport().update()
        if row >= 0:
            self._hover_timer.start()

    def _settle_hover(self) -> None:
        row = self.hover_row
        if row < 0 or row == self.open_row:
            return
        if self.row_has_sub(row):
            self.open_flyout(row)
        else:
            self.close_flyout()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        point = event.position().toPoint()
        inside = self.menu.geometry().contains(point) or (
            self.flyout.isVisible() and self.flyout.geometry().contains(point))
        if not inside:                              # gap between the panels or outside them = outside click
            self.close()
            return
        super().mousePressEvent(event)

    # ---------------------------------------------------------------- picking
    def _menu_clicked(self, item: QListWidgetItem) -> None:
        row = self.menu.list.row(item)
        if self.row_has_sub(row):
            self._hover_timer.stop()
            self.open_flyout(row)
            return
        self.button.pick(self.row_label(row) or "All", "All")
        self.close()

    def _flyout_clicked(self, item: QListWidgetItem) -> None:
        self.button.pick(self.flyout_group, item.data(LABEL_ROLE) or "All")
        self.close()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        key = event.key()
        if self.keyboard_in_flyout and self.flyout.isVisible():
            count = self.flyout.list.count()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and count:
                step = 1 if key == Qt.Key.Key_Down else -1
                self.flyout_hover = max(0, min(count - 1, self.flyout_hover + step))
                self.flyout.list.scrollToItem(self.flyout.list.item(self.flyout_hover))
                self.flyout.list.viewport().update()
                return
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Escape):
                self.keyboard_in_flyout = False
                self.hover_row = self.open_row
                self.close_flyout()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.flyout_hover >= 0:
                self._flyout_clicked(self.flyout.list.item(self.flyout_hover))
                return
            return
        count = self.menu.list.count()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and count:
            step = 1 if key == Qt.Key.Key_Down else -1
            start = self.active_row()
            row = max(0, min(count - 1, (start if start >= 0 else -1 if step > 0 else count) + step))
            self.hover_row = row
            self.menu.list.scrollToItem(self.menu.list.item(row))
            self.menu.list.viewport().update()
            if self.open_row >= 0 and self.open_row != row:
                self.close_flyout()
            return
        row = self.active_row()
        if key == Qt.Key.Key_Right and row >= 0 and self.row_has_sub(row):
            self.open_flyout(row)
            self.keyboard_in_flyout = True
            self.flyout_hover = 0
            self.flyout.list.viewport().update()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and row >= 0:
            self._menu_clicked(self.menu.list.item(row))
            if self.row_has_sub(row):
                self.keyboard_in_flyout = True
                self.flyout_hover = 0
            return
        if key == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().hideEvent(event)
        self._hover_timer.stop()
        self.button.setDown(False)
        self.button.update()


class NicheFilterButton(QPushButton):
    """The "All Niches" filter button + its cascading menu."""

    selectionChanged = Signal(str, str)    # niche ("All" / group label / extra niche), sub-niche ("All" / name)
    currentTextChanged = Signal(str)       # QComboBox-compatible: "All Niches" / niche label

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("NicheFilterButton")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.niche = "All"
        self.sub_niche = "All"
        self.extra: list[str] = []
        self.popup = NicheCascadePopup(self)
        self.clicked.connect(self.showPopup)
        self._refresh_text()

    # ---------------------------------------------------------------- options
    def set_extra_niches(self, niches: list[str]) -> None:
        """Stored niches no group covers get their own rows; a selected one that disappeared resets the filter."""
        self.extra = list(niches)
        if self.niche != "All" and not is_group(self.niche) and self.niche not in self.extra:
            self.set_selection("All", "All")

    def labels(self) -> list[str]:
        return [label or ALL_NICHES for label, _icon, _sub in menu_rows(self.extra)]

    # ---------------------------------------------------------------- selection
    def pick(self, niche: str, sub_niche: str) -> None:
        """A menu choice: "All" niche resets both; a niche without the sub-niche clears the sub-niche."""
        if niche == "All":
            sub_niche = "All"
        self.set_selection(niche, sub_niche)

    def set_selection(self, niche: str, sub_niche: str = "All", emit: bool = True) -> None:
        niche = niche or "All"
        sub_niche = sub_niche or "All"
        if niche != "All" and not is_group(niche) and niche not in self.extra:
            niche = group_for_niche(niche) or niche
        if sub_niche != "All":
            owner = group_for_sub_niche(sub_niche)   # a sub-niche always brings its own niche along
            if owner is not None:
                niche = owner
        if niche == "All":
            sub_niche = "All"
        changed = (niche, sub_niche) != (self.niche, self.sub_niche)
        self.niche, self.sub_niche = niche, sub_niche
        self._refresh_text()
        self.popup.menu.list.viewport().update()
        self.popup.flyout.list.viewport().update()
        if changed and emit and not self.signalsBlocked():
            self.selectionChanged.emit(self.niche, self.sub_niche)
            self.currentTextChanged.emit(self.currentText())

    # ---------------------------------------------------------------- QComboBox-like API
    def currentText(self) -> str:  # noqa: N802 - QComboBox name
        return ALL_NICHES if self.niche == "All" else self.niche

    def setCurrentText(self, text: str) -> None:  # noqa: N802 - QComboBox name
        text = (text or "").strip()
        if not text or text.startswith("All "):
            self.set_selection("All", "All")
            return
        self.set_selection(text, "All")

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - QComboBox name
        labels = self.labels()
        if index <= 0 or index >= len(labels):
            self.set_selection("All", "All")
        else:
            self.set_selection(labels[index], "All")

    def count(self) -> int:
        return len(self.labels())

    def itemText(self, index: int) -> str:  # noqa: N802 - QComboBox name
        labels = self.labels()
        return labels[index] if 0 <= index < len(labels) else ""

    # ---------------------------------------------------------------- popup
    def showPopup(self) -> None:  # noqa: N802 - QComboBox name
        if not self.isEnabled():
            return
        self.setDown(True)
        self.popup.open_below()

    def hidePopup(self) -> None:  # noqa: N802 - QComboBox name
        self.popup.hide()

    def isPopupVisible(self) -> bool:  # noqa: N802
        return self.popup.isVisible()

    # ---------------------------------------------------------------- look
    def _refresh_text(self) -> None:
        self.setText(self.currentText().replace("&", "&&"))   # "Hair & Beauty": no mnemonic underline
        self.setProperty("active", self.niche != "All")
        tip = "Filter videos by niche and sub-niche"
        if self.niche != "All":
            tip = self.niche + ("" if self.sub_niche == "All" else f" › {self.sub_niche}")
        self.setToolTip(tip)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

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
