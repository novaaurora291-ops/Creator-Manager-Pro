"""v1.39.0 shared popup placement: every dropdown, menu and submenu stays anchored and inside the app window.

The geometry is pure maths on ``(left, top, width, height)`` tuples (unit tested offscreen, no Qt needed):

* ``dropdown_rect``  - a list under (or, with too little room below, above) its control, left edges aligned,
  shifted left to stay inside the bounds, its height capped to the room there (the list then scrolls).
* ``submenu_rect``   - a side menu next to its parent row, opening on the opposite side when the bounds end.
* ``point_menu_rect`` - a context menu at the pointer: down-right, flipped up / left at the bounds' edges.

``install(app)`` puts one application-wide event filter in place (idempotent) that applies these rules to

* every ``QComboBox`` popup (Qt's ``QComboBoxPrivateContainer``), and
* every ``QMenu``: a menu opened at a control's bottom-left corner (``menu.exec(w.mapToGlobal(rect.bottomLeft()))``,
  ``QPushButton.setMenu``) is a dropdown of that control, a menu whose parent is a visible ``QMenu`` is a submenu,
  anything else is a pointer menu.

so no screen needs its own positioning code. The bounds are the nearest ancestor marked with
``mark_bounds(widget)`` (e.g. the Filter Creators panel) when the popup fits there, else the control's window,
always intersected with the screen's available area. The custom Qt.Popup dropdowns (creator / niche filters,
creator picker) call ``dropdown_rect`` / ``popup_bounds`` directly.
"""
from __future__ import annotations

Rect = tuple[int, int, int, int]   # left, top, width, height (exclusive right / bottom = left + width / top + height)

EDGE_MARGIN = 4      # keep popups this far inside the bounds
GAP = 2              # between a control and its dropdown
MIN_ROWS_HEIGHT = 96 # a capped list keeps at least ~3 rows when the bounds allow it
BOUNDS_PROPERTY = "cmpPopupBounds"


# ---------------------------------------------------------------- pure geometry (unit tested)
def _right(rect: Rect) -> int:
    return rect[0] + rect[2]


def _bottom(rect: Rect) -> int:
    return rect[1] + rect[3]


def intersect(a: Rect, b: Rect) -> Rect:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(_right(a), _right(b)), min(_bottom(a), _bottom(b))
    return left, top, max(0, right - left), max(0, bottom - top)


def shrink(rect: Rect, margin: int) -> Rect:
    margin = max(0, min(margin, rect[2] // 2, rect[3] // 2))
    return rect[0] + margin, rect[1] + margin, rect[2] - 2 * margin, rect[3] - 2 * margin


def _clamp_x(x: int, width: int, bounds: Rect) -> int:
    return max(bounds[0], min(x, _right(bounds) - width))


def _clamp_y(y: int, height: int, bounds: Rect) -> int:
    return max(bounds[1], min(y, _bottom(bounds) - height))


def room_below(anchor: Rect, bounds: Rect, gap: int = GAP) -> int:
    return max(0, _bottom(bounds) - (_bottom(anchor) + gap))


def room_above(anchor: Rect, bounds: Rect, gap: int = GAP) -> int:
    return max(0, (anchor[1] - gap) - bounds[1])


def fits_dropdown(anchor: Rect, height: int, bounds: Rect, gap: int = GAP) -> bool:
    """True when the full ``height`` fits under or over the anchor inside ``bounds``."""
    return height <= room_below(anchor, bounds, gap) or height <= room_above(anchor, bounds, gap)


def dropdown_rect(anchor: Rect, size: tuple[int, int], bounds: Rect, gap: int = GAP,
                  min_width: int = 0, min_height: int = MIN_ROWS_HEIGHT) -> tuple[Rect, str]:
    """Where a dropdown of ``size`` opens for a control at ``anchor``; returns ``(rect, "below" | "above")``.

    Below the control when the whole list fits there, else above when it fits there, else on the roomier side with
    the height capped to that room (never under ``min_height`` unless the bounds themselves are smaller). The list
    is at least ``min_width`` (usually the control's width) wide, never wider than the bounds, left-aligned with the
    control and shifted left only as far as needed to stay inside.
    """
    width = min(max(size[0], min_width, 1), max(1, bounds[2]))
    wanted = max(1, size[1])
    below, above = room_below(anchor, bounds, gap), room_above(anchor, bounds, gap)
    if wanted <= below:
        side, height = "below", wanted
    elif wanted <= above:
        side, height = "above", wanted
    elif below >= above:
        side, height = "below", max(below, min(wanted, min_height))
    else:
        side, height = "above", max(above, min(wanted, min_height))
    height = min(height, max(1, bounds[3]))
    x = _clamp_x(anchor[0], width, bounds)
    y = _bottom(anchor) + gap if side == "below" else anchor[1] - gap - height
    y = _clamp_y(y, height, bounds)
    return (x, y, width, height), side


def submenu_rect(parent: Rect, row_top: int, size: tuple[int, int], bounds: Rect, overlap: int = 0,
                 row_offset: int = 0) -> tuple[Rect, str]:
    """A side menu for the parent-menu row starting at ``row_top``; returns ``(rect, "right" | "left")``.

    Opens to the right of the parent menu; when it does not fit there but fits (or has more room) on the left it
    opens on the left. Its first row lines up with the parent row (``row_offset`` = the submenu's top padding) and
    it is moved up / capped so it stays inside the bounds.
    """
    width = min(max(1, size[0]), max(1, bounds[2]))
    height = min(max(1, size[1]), max(1, bounds[3]))
    right_x = _right(parent) - overlap
    left_x = parent[0] + overlap - width
    room_right = _right(bounds) - right_x
    room_left = (parent[0] + overlap) - bounds[0]
    if width <= room_right:
        side, x = "right", right_x
    elif width <= room_left or room_left > room_right:
        side, x = "left", left_x
    else:
        side, x = "right", right_x
    x = _clamp_x(x, width, bounds)
    y = _clamp_y(row_top - row_offset, height, bounds)
    return (x, y, width, height), side


def point_menu_rect(point: tuple[int, int], size: tuple[int, int], bounds: Rect) -> Rect:
    """A context menu at ``point``: down-right of it, flipped up / left when it would cross the bounds."""
    width = min(max(1, size[0]), max(1, bounds[2]))
    height = min(max(1, size[1]), max(1, bounds[3]))
    x, y = point
    if x + width > _right(bounds) and x - width >= bounds[0]:
        x -= width
    if y + height > _bottom(bounds) and y - height >= bounds[1]:
        y -= height
    return _clamp_x(x, width, bounds), _clamp_y(y, height, bounds), width, height


def is_anchor_corner(anchor: Rect, point: tuple[int, int], tolerance: int = 2) -> bool:
    """True when ``point`` is the control's bottom-left corner (``mapToGlobal(rect().bottomLeft())`` or +1 px)."""
    return abs(point[0] - anchor[0]) <= tolerance and abs(point[1] - _bottom(anchor)) <= tolerance


# ---------------------------------------------------------------- Qt glue
def _rect(qrect) -> Rect:
    return qrect.x(), qrect.y(), qrect.width(), qrect.height()


def global_rect(widget) -> Rect:
    from PySide6.QtCore import QPoint
    top_left = widget.mapToGlobal(QPoint(0, 0))
    return top_left.x(), top_left.y(), widget.width(), widget.height()


def mark_bounds(widget, value: bool = True) -> None:
    """Popups opened from inside ``widget`` (a side panel, a dialog body) prefer to stay inside it."""
    widget.setProperty(BOUNDS_PROPERTY, bool(value))


def _screen_rect(widget) -> Rect | None:
    from PySide6.QtGui import QGuiApplication
    screen = widget.screen() if widget is not None else None
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    return _rect(screen.availableGeometry()) if screen is not None else None


def popup_bounds(widget, margin: int = EDGE_MARGIN) -> list[Rect]:
    """Candidate bounds for a popup of ``widget``, tightest first: marked ancestor, its window, the screen."""
    screen = _screen_rect(widget)
    candidates: list[Rect] = []
    node = widget
    while node is not None and not node.isWindow():
        if node.property(BOUNDS_PROPERTY) and node.isVisible():
            candidates.append(global_rect(node))
            break
        node = node.parentWidget()
    window = widget.window() if widget is not None else None
    if window is not None:
        geometry = window.frameGeometry() if window.isWindow() else None
        candidates.append(_rect(geometry) if geometry is not None else global_rect(window))
    result = []
    for rect in candidates:
        if screen is not None:
            rect = intersect(rect, screen)
        rect = shrink(rect, margin)
        if rect[2] > 0 and rect[3] > 0:
            result.append(rect)
    if screen is not None:
        result.append(shrink(screen, margin))
    return result


def window_bounds(widget, margin: int = EDGE_MARGIN) -> Rect | None:
    """The widget's window inside the screen's available area (the default bounds of every popup)."""
    candidates = popup_bounds(widget, margin)
    if not candidates:
        return None
    return candidates[-2] if len(candidates) >= 2 else candidates[-1]


def _menu_origin(menu):
    """The non-menu widget a (sub)menu chain was opened from, or None."""
    from PySide6.QtWidgets import QMenu
    node = menu.parentWidget()
    while isinstance(node, QMenu):
        node = node.parentWidget()
    return node


def place_dropdown(anchor_widget, size: tuple[int, int], gap: int = GAP, match_width: bool = True,
                   min_height: int = MIN_ROWS_HEIGHT) -> tuple[Rect, str]:
    """``dropdown_rect`` for a control: the tightest bounds the whole list fits in, else the window (capped)."""
    anchor = global_rect(anchor_widget)
    candidates = popup_bounds(anchor_widget)
    if not candidates:
        return (anchor[0], _bottom(anchor) + gap, max(size[0], anchor[2]), size[1]), "below"
    window_level = candidates[-2] if len(candidates) >= 2 else candidates[-1]
    chosen = next((b for b in candidates[:-1] if fits_dropdown(anchor, size[1], b, gap)
                   and size[0] <= b[2]), None)
    if chosen is None:
        # the window when a (capped) list still fits there; a window too small for it (a lone control, a tiny
        # dialog) lets the list use the screen instead of squeezing it to a sliver
        room = max(room_below(anchor, window_level, gap), room_above(anchor, window_level, gap))
        chosen = window_level if room >= min(size[1], min_height) else candidates[-1]
    return dropdown_rect(anchor, size, chosen, gap, anchor[2] if match_width else 0, min_height)


def _combo_wanted_height(container, combo) -> int:
    """The container height for all rows up to maxVisibleItems (Qt may already have shrunk it to the screen)."""
    view = combo.view()
    rows = min(combo.count(), max(1, combo.maxVisibleItems()))
    if rows <= 0:
        return container.height()
    rows_px = sum(max(view.sizeHintForRow(r), 1) for r in range(min(rows, 60)))
    chrome = container.height() - view.height()          # frame + margins around the list view
    if chrome < 0 or chrome > 80:
        chrome = 4
    return rows_px + 2 * view.frameWidth() + chrome


def _use_styled_delegate(combo) -> None:
    """Qt's internal QComboBoxDelegate ignores ``QAbstractItemView::item`` QSS; a styled delegate honours it."""
    from PySide6.QtWidgets import QStyledItemDelegate

    view = combo.view()
    delegate = view.itemDelegate()
    if delegate is not None and delegate.metaObject().className() == "QComboBoxDelegate":
        view.setItemDelegate(QStyledItemDelegate(view))


def _combo_content_width(combo) -> int:
    """Width the longest row needs (icon + text + paddings + a scroll bar when the list scrolls)."""
    view = combo.view()
    width = view.sizeHintForColumn(0) + 2 * view.frameWidth() + 12
    if combo.count() > combo.maxVisibleItems():
        width += view.verticalScrollBar().sizeHint().width()
    return width


def position_combo_popup(container) -> bool:
    """Re-place an open QComboBox popup: anchored under / over its combo, inside the app bounds."""
    from PySide6.QtWidgets import QComboBox
    combo = container.parentWidget()
    if not isinstance(combo, QComboBox) or not combo.isVisible():
        return False
    _use_styled_delegate(combo)
    wanted = _combo_wanted_height(container, combo)
    width = max(combo.width(), _combo_content_width(combo))
    rect, side = place_dropdown(combo, (width, wanted))
    container.setProperty("cmpPopupSide", side)
    if (container.x(), container.y(), container.width(), container.height()) != rect:
        container.setGeometry(*rect)
    return True


def _find_anchor(menu, point: tuple[int, int]):
    """The control a top-level menu drops down from, or None for a pointer / context menu."""
    from PySide6.QtWidgets import QAbstractButton, QApplication
    anchor = getattr(menu, "_cmp_popup_anchor", None) or getattr(menu, "_cmp_shown_anchor", None)
    if anchor is not None:
        return anchor
    parent = menu.parentWidget()
    if isinstance(parent, QAbstractButton) and getattr(parent, "menu", None) and parent.menu() is menu:
        return parent
    if isinstance(parent, QAbstractButton) and parent.isVisible() and not parent.isWindow():
        # a button's own menu, opened at its left edge; Qt may already have moved it up (screen edge) by any amount
        rect = global_rect(parent)
        if abs(point[0] - rect[0]) <= 2:
            return parent
    candidates = []
    if parent is not None:
        candidates.append(parent)
    under = QApplication.widgetAt(point[0], point[1] - 1)
    while under is not None and under is not menu:
        candidates.append(under)
        under = under.parentWidget()
    for widget in candidates:
        try:
            if not widget.isVisible() or widget.isWindow():
                continue
            rect = global_rect(widget)
            # opened at the control's bottom-left corner, or already flipped over the control by Qt (screen edge)
            flipped = abs(point[0] - rect[0]) <= 2 and abs(point[1] + menu.height() - rect[1]) <= 2
            if is_anchor_corner(rect, point) or flipped:
                return widget
        except RuntimeError:
            continue
    return None


def set_menu_anchor(menu, anchor) -> None:
    """Optional: name the control a menu drops down from (when it is opened somewhere else than its corner)."""
    menu._cmp_popup_anchor = anchor


def position_menu(menu) -> bool:
    """Re-place a QMenu being shown: dropdown of a control, submenu of a parent menu, or pointer menu."""
    from PySide6.QtWidgets import QMenu
    size = (menu.width(), menu.height())
    point = (menu.x(), menu.y())
    parent = menu.parentWidget()
    if isinstance(parent, QMenu) and parent.isVisible():
        action = parent.activeAction()
        row_top = point[1]
        if action is not None and action.menu() is menu:
            row_top = parent.mapToGlobal(parent.actionGeometry(action).topLeft()).y()
        origin = _menu_origin(menu)
        window = window_bounds(origin) if origin is not None else None
        if window is None:
            screen = _screen_rect(parent)
            if screen is None:
                return False
            window = shrink(screen, EDGE_MARGIN)
        rect, side = submenu_rect(global_rect(parent), row_top, size, window)
    else:
        anchor = _find_anchor(menu, point)
        if anchor is not None:
            menu._cmp_shown_anchor = anchor     # the re-place right after (and a re-polish) keeps the same control
            # a QMenu does not scroll: keep its full height (the bounds only move it), flush with the control
            rect, side = place_dropdown(anchor, size, gap=0, match_width=False, min_height=size[1])
        else:
            window = window_bounds(parent) if parent is not None else None
            if window is None:
                screen = _screen_rect(menu)
                if screen is None:
                    return False
                window = shrink(screen, EDGE_MARGIN)
            rect, side = point_menu_rect(point, size, window), "point"
    menu.setProperty("cmpPopupSide", side)
    if (menu.x(), menu.y()) != (rect[0], rect[1]) or (menu.width(), menu.height()) != (rect[2], rect[3]):
        menu.setGeometry(*rect)
    return True


def _make_positioner_class():
    from PySide6.QtCore import QEvent, QObject, QTimer
    from PySide6.QtWidgets import QMenu

    class _PopupPositioner(QObject):
        """App-wide event filter: re-places combo popups and menus as they are shown (and once more right after,
        so a later Qt / UI-scale resize of the popup is followed)."""

        def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
            if event.type() == QEvent.Type.Hide and isinstance(obj, QMenu):
                obj._cmp_shown_anchor = None    # a reused (context) menu finds its anchor again on the next show
                return False
            if event.type() != QEvent.Type.Show:
                return False
            try:
                name = obj.metaObject().className()
            except (AttributeError, RuntimeError):
                return False
            if name == "QComboBoxPrivateContainer":
                self._place(position_combo_popup, obj)
            elif isinstance(obj, QMenu):
                self._place(position_menu, obj)
            return False

        @staticmethod
        def _place(func, widget) -> None:
            try:
                func(widget)
            except RuntimeError:
                return

            def again():
                try:
                    if widget.isVisible():
                        func(widget)
                except RuntimeError:
                    pass
            QTimer.singleShot(0, again)

    return _PopupPositioner


_positioner = None


def install(app=None):
    """Install the app-wide popup positioner once (``main.py``; harmless to call again)."""
    global _positioner
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = app or QApplication.instance()
    if app is None:
        return None
    if _positioner is not None:
        return _positioner
    # the Windows roll / fade effects animate a snapshot at Qt's own position, before ours applies -> off
    for effect in (Qt.UIEffect.UI_AnimateCombo, Qt.UIEffect.UI_AnimateMenu, Qt.UIEffect.UI_FadeMenu):
        QApplication.setEffectEnabled(effect, False)
    _positioner = _make_positioner_class()(app)
    app.installEventFilter(_positioner)
    return _positioner


def uninstall() -> None:
    global _positioner
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if _positioner is not None and app is not None:
        app.removeEventFilter(_positioner)
    _positioner = None
