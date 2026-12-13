"""v1.30.0 shared UI scale: design tokens, fluid base font, HiDPI setup, grid / side-panel maths (automatic, no user zoom).

How it works
------------
* Every size in ``theme.qss`` and in widget code is a *design pixel* at the 13 px base font ("1rem").
* The base font follows the window like CSS ``clamp(13px, 0.85vw, 18px)``: ``fluid_font_px(window_width)``.
  ``scale_factor()`` turns it into one factor, quantised to 0.05 steps so resizing only re-styles when the step
  really changes. (v1.41.0: the Settings > "Interface size" zoom is gone - the factor is always automatic; a zoom
  value saved by an older version is ignored and removed, see ``load_zoom``.)
* v1.34.0 "Auto (fits window)" also follows the window HEIGHT: the factor is capped at
  ``window_height / FIT_HEIGHT`` (floored to a step), so the design canvas is never shorter than ~1000 design px
  and the pages (laid out to fit that canvas) fit a maximized window instead of being blown up by the width alone
  (1920x1040 used to get 1.25 -> a 832 px tall design canvas -> every page scrolled). The cap never shrinks the
  text under the 13 px design font in *physical* pixels: its floor is ``1 / devicePixelRatio`` (100 % screens:
  1.0, 125 %: 0.8, 150 %: 0.7) and never under ``MIN_FIT_FACTOR``.
* ``UiScaler`` (installed by ``main.py``) applies that factor, debounced after the main window resizes:
  the app stylesheet is regenerated from the design QSS (``scale_qss``), inline widget stylesheets are scaled,
  and fixed / minimum / maximum sizes, icon sizes and layout margins / spacing of text controls and layout
  containers are scaled from their design values (each widget remembers its design values, so the factor can go
  up and down without drift, and later code changes to a size are picked up as new design values).
* Windows display scaling (100/125/150/200 %) is handled by Qt itself (``configure_high_dpi``: high-DPI on,
  PassThrough rounding), so all of the above is in logical pixels; pixmaps are rendered at ``render_scale()``.
* Pages use ``design_width()`` for their breakpoints, ``grid_columns()`` for card grids and
  ``side_panel_width()`` for the Details panels, all in design pixels, and ``px()`` to turn a design size into
  the real one.

Opt-outs: ``set_no_scale(widget)`` for widgets whose size the page code sets itself with ``px()``
(Sidebar, Details scroll areas, ...).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass

DESIGN_FONT_PX = 13          # 1rem in design pixels (theme.qss QWidget font-size)
MIN_FONT_PX = 13             # clamp(13px, 0.85vw, 18px)
MAX_FONT_PX = 18
FLUID_VW = 0.85
SCALE_STEP = 0.05
MIN_FACTOR = 0.85
MAX_FACTOR = 1.75
FIT_HEIGHT = 1000            # v1.34.0: design window height every page is laid out to fit (maximized)
MIN_FIT_FACTOR = 0.7         # lowest factor the height cap may pick (only on 125 %+ screens, see fit_floor)
ZOOM_SETTING_KEY = "ui/zoom"  # v1.41.0: legacy (Interface size removed); a stored value is ignored and deleted
QWIDGETSIZE_MAX = 16777215
NO_SCALE_PROPERTY = "cmpNoScale"
SCOPE_PROPERTY = "cmpScaleScope"
SCOPE_OWN_PROPERTY = "cmpScaleScopeOwnSheet"
SCOPE_FACTOR_PROPERTY = "cmpScaleScopeFactor"
STAMP_PROPERTY = "cmpScaleStamp"


# ---------------------------------------------------------------- pure maths (unit tested)
def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def fluid_font_px(window_width: int | float) -> float:
    """CSS ``clamp(13px, 0.85vw, 18px)`` with the window width as the viewport."""
    return clamp(FLUID_VW * float(window_width) / 100.0, MIN_FONT_PX, MAX_FONT_PX)


def quantize(value: float, step: float = SCALE_STEP) -> float:
    return round(round(value / step) * step, 2)


def floor_step(value: float, step: float = SCALE_STEP) -> float:
    return round(math.floor(value / step + 1e-6) * step, 2)


def ceil_step(value: float, step: float = SCALE_STEP) -> float:
    return round(math.ceil(value / step - 1e-6) * step, 2)


def fit_floor(device_pixel_ratio: float = 1.0) -> float:
    """Lowest factor the window-height cap may use: never below the 13 px design font in physical pixels."""
    ratio = float(device_pixel_ratio or 1.0)
    return max(MIN_FIT_FACTOR, min(1.0, ceil_step(1.0 / ratio))) if ratio > 0 else 1.0


def fit_height_factor(window_height: int | float, device_pixel_ratio: float = 1.0) -> float:
    """v1.34.0: the largest factor at which the window is still ``FIT_HEIGHT`` design px tall (floored to a step)."""
    return max(fit_floor(device_pixel_ratio), floor_step(float(window_height) / FIT_HEIGHT))


def scale_factor(window_width: int | float, zoom: float = 1.0, window_height: int | float | None = None,
                 device_pixel_ratio: float = 1.0) -> float:
    """One UI factor: fluid base font / 13 px, capped by the window height (v1.34.0, when given) x the user's zoom,
    quantised and clamped."""
    base = fluid_font_px(window_width) / DESIGN_FONT_PX
    low = MIN_FACTOR
    if window_height:
        base = min(base, fit_height_factor(window_height, device_pixel_ratio))
        low = min(MIN_FACTOR, fit_floor(device_pixel_ratio))
    return quantize(clamp(base * float(zoom or 1.0), low, MAX_FACTOR))


def scaled(value: float, factor: float) -> int:
    """Design pixels -> real pixels. Non-zero values never collapse to 0."""
    if value == 0:
        return 0
    result = int(math.floor(abs(value) * factor + 0.5))
    return int(math.copysign(max(1, result), value))


_PX = re.compile(r"(?<![\w#.])(-?)(\d+(?:\.\d+)?)(px|pt)\b")


def scale_qss(qss: str, factor: float, keep_upto: float = 2.0) -> str:
    """Scale every ``Npx`` / ``Npt`` in a stylesheet. Hairlines (<= 2 px: borders, 1 px gaps) stay crisp."""
    if not qss or abs(factor - 1.0) < 1e-6:
        return qss

    def repl(match: re.Match) -> str:
        sign, number, unit = match.group(1), float(match.group(2)), match.group(3)
        if number <= keep_upto:
            return match.group(0)
        return f"{sign}{scaled(number, factor)}{unit}"

    return _PX.sub(repl, qss)


def grid_columns(available: int, min_item: int, gap: int, max_columns: int = 12, min_columns: int = 1) -> int:
    """How many cards of at least ``min_item`` wide fit in ``available`` with ``gap`` between them."""
    if available <= 0 or min_item <= 0:
        return max(1, min_columns)
    columns = (available + gap) // (min_item + gap)
    return int(clamp(columns, max(1, min_columns), max(1, max_columns)))


def side_panel_width(content_width: int, minimum: int, maximum: int, fraction: float = 0.27,
                     min_main: int = 0) -> int:
    """Width of a right Details panel: a share of the content width, kept inside [minimum, maximum] and
    never squeezing the main area under ``min_main``."""
    width = int(clamp(round(content_width * fraction), minimum, maximum))
    if min_main and content_width - width < min_main:
        width = max(minimum, content_width - min_main)
    return width


# v1.41.0: the app's default design window size is also its minimum (the layouts are designed for it and lose their
# alignment below it); it may grow freely. Capped to the screen's available area so it always fits on screen
# (e.g. 1920x1080 at 125 % = 1536x~824 logical px, at 150 % = 1280x~688).
DESIGN_WINDOW_SIZE = (1680, 960)


def minimum_window_size(available: tuple[int, int] | None = None,
                        design: tuple[int, int] = DESIGN_WINDOW_SIZE) -> tuple[int, int]:
    """The main window's minimum size: the design size, capped to the screen's ``available`` (w, h) when given."""
    width, height = design
    if available and available[0] > 0 and available[1] > 0:
        width, height = min(width, int(available[0])), min(height, int(available[1]))
    return int(width), int(height)


@dataclass(frozen=True)
class Tokens:
    """Theme tokens in real pixels for one factor (design values in ``DESIGN_TOKENS``)."""

    factor: float
    font_base: int
    font_small: int
    font_title: int
    rem: int
    space: int
    radius_sm: int
    radius_md: int
    radius_lg: int
    icon_sm: int
    icon_md: int
    icon_lg: int
    button_h: int
    badge_h: int
    card_pad: int
    table_row_h: int
    nav_compact: int
    nav_narrow: int
    nav_wide: int
    nav_max: int
    details_min: int
    details_max: int


DESIGN_TOKENS = {
    "font_base": 13, "font_small": 11, "font_title": 27, "rem": 13, "space": 13,
    "radius_sm": 6, "radius_md": 8, "radius_lg": 12,
    "icon_sm": 16, "icon_md": 20, "icon_lg": 24,
    "button_h": 36, "badge_h": 22, "card_pad": 16, "table_row_h": 56,
    "nav_compact": 74, "nav_narrow": 218, "nav_wide": 252, "nav_max": 288,
    "details_min": 340, "details_max": 460,
}


def tokens(factor: float | None = None) -> Tokens:
    f = current_factor() if factor is None else factor
    return Tokens(factor=f, **{name: scaled(value, f) for name, value in DESIGN_TOKENS.items()})


def nav_width(design_window_width: int) -> int:
    """Left navigation width in design px: compact rail < 1180, 218 up to 1500, then ~14% of the window up to 288."""
    if design_window_width < 1180:
        return DESIGN_TOKENS["nav_compact"]
    if design_window_width < 1500:
        return DESIGN_TOKENS["nav_narrow"]
    return int(clamp(round(design_window_width * 0.14), DESIGN_TOKENS["nav_wide"], DESIGN_TOKENS["nav_max"]))


def details_width(design_page_width: int, minimum: int | None = None, maximum: int | None = None,
                  min_main: int = 520) -> int:
    """Right Details panel width (design px) for a page of ``design_page_width``."""
    return side_panel_width(
        design_page_width,
        DESIGN_TOKENS["details_min"] if minimum is None else minimum,
        DESIGN_TOKENS["details_max"] if maximum is None else maximum,
        0.27,
        min_main,
    )


# ---------------------------------------------------------------- current factor
_factor = 1.0


def current_factor() -> float:
    return _factor


def _set_factor(value: float) -> None:
    global _factor
    _factor = value


def px(value: float) -> int:
    """Design pixels -> real (logical) pixels at the current factor."""
    return scaled(value, _factor)


def design_width(real_width: int | float) -> int:
    """Real (logical) pixels -> design pixels, for breakpoints."""
    return int(round(real_width / _factor)) if _factor else int(real_width)


def render_scale() -> float:
    """Device-pixel ratio to render code-drawn pixmaps at: the sharpest screen x the current UI factor."""
    ratio = 1.0
    try:
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is not None:
            ratio = max([screen.devicePixelRatio() for screen in QGuiApplication.screens()] or [1.0])
    except Exception:  # pragma: no cover - no GUI
        pass
    return float(max(2, math.ceil(ratio * _factor)))


def cover_source_rect(source_width: float, source_height: float, target_width: float, target_height: float):
    """Centre crop of the source with the target's aspect ratio (CSS ``object-fit: cover``) -> (x, y, w, h)."""
    if source_width <= 0 or source_height <= 0 or target_width <= 0 or target_height <= 0:
        return 0.0, 0.0, float(max(0, source_width)), float(max(0, source_height))
    target_ratio = target_width / target_height
    if source_width / source_height > target_ratio:
        width = source_height * target_ratio
        return (source_width - width) / 2, 0.0, width, float(source_height)
    height = source_width / target_ratio
    return 0.0, (source_height - height) / 2, float(source_width), height


# ---------------------------------------------------------------- Qt side
def configure_high_dpi() -> None:
    """Call before QApplication exists: Qt high-DPI on (always in Qt 6) with PassThrough rounding, so 125 % / 150 %
    Windows display scaling is honoured exactly instead of being floored to 100 %."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def set_no_scale(widget, value: bool | str = True) -> None:
    """Opt a widget (or layout) out of the automatic scaling.

    ``True``: the page code sizes it itself with ``px()`` (sizes and its layout are left alone);
    ``"size"``: its size is *measured* from already scaled content (``sizeHint()``), so only its size is left alone;
    ``"all"``: nothing about it is touched."""
    widget.setProperty(NO_SCALE_PROPERTY, value)


def _settings():
    from app.gemini_config import _settings as settings  # honours CMP_DATA_DIR (tests never touch the registry)

    return settings()


def load_zoom() -> float:
    """v1.41.0: always 1.0 (automatic). Settings > Interface size was removed; a value an older version saved
    under ``ZOOM_SETTING_KEY`` is ignored and removed (any type, even a broken one), so old settings never crash."""
    try:
        settings = _settings()
        if settings.contains(ZOOM_SETTING_KEY):
            settings.remove(ZOOM_SETTING_KEY)
            settings.sync()
    except Exception:  # noqa: BLE001 - a broken settings store must never block startup
        pass
    return 1.0


def _read_stamp(obj) -> dict:
    raw = obj.property(STAMP_PROPERTY)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return {}


def _write_stamp(obj, base: dict, applied: dict) -> None:
    obj.setProperty(STAMP_PROPERTY, json.dumps({"b": base, "a": applied}))


_scaler = None


def scaler():
    return _scaler


def notify_window_width(width: int) -> None:
    """Main window resized: re-evaluate the fluid factor (debounced). No-op when no scaler is installed (tests)."""
    if _scaler is not None:
        _scaler.notify_width(width)


def notify_window_size(width: int, height: int, device_pixel_ratio: float | None = None) -> None:
    """v1.34.0: main window resized - re-evaluate the factor from its width AND height (debounced)."""
    if _scaler is not None:
        _scaler.notify_size(width, height, device_pixel_ratio)


def register_scope(widget) -> None:
    """Give ``widget`` (header, left nav, a page) its own copy of the scaled QSS (no-op without a scaler)."""
    if _scaler is not None:
        _scaler.register_scope(widget)


def install(app, base_qss: str, window_width: int = 1680, zoom: float | None = None, debounce_ms: int = 180,
            window_height: int | None = None):
    """Create the app-wide scaler, apply the stylesheet at the starting factor and return the scaler."""
    global _scaler
    _scaler = UiScaler(app, base_qss, window_width, load_zoom() if zoom is None else zoom, debounce_ms)
    _scaler.window_height = window_height
    return _scaler


def uninstall() -> None:
    global _scaler
    if _scaler is not None:
        _scaler.remove()
    _scaler = None
    _set_factor(1.0)


def _make_scaler_class():
    from PySide6.QtCore import QEvent, QObject, QSize, QTimer, Signal
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractScrollArea,
        QAbstractSpinBox,
        QApplication,
        QBoxLayout,
        QComboBox,
        QGridLayout,
        QHeaderView,
        QLabel,
        QLineEdit,
        QMainWindow,
        QProgressBar,
        QSlider,
        QTableView,
        QWidget,
    )

    controls = (QAbstractButton, QLineEdit, QComboBox, QAbstractSpinBox, QProgressBar, QSlider)

    def _is_icon_label(label) -> bool:
        """A QLabel showing only a pixmap at a fixed size equal to the pixmap's own size (an icon / logo / badge)."""
        if _read_stamp(label).get("b", {}).get("icon"):
            return True
        pixmap = label.pixmap()
        if pixmap is None or pixmap.isNull():
            return False
        minimum, maximum = label.minimumSize(), label.maximumSize()
        if minimum != maximum or minimum.width() <= 0:
            return False
        size = pixmap.deviceIndependentSize()
        return abs(size.width() - minimum.width()) <= 1 and abs(size.height() - minimum.height()) <= 1
    watched = {QEvent.Type.Show, QEvent.Type.StyleChange, QEvent.Type.Resize}

    class _UiScaler(QObject):
        changed = Signal(float)

        def __init__(self, app, base_qss: str, window_width: int, zoom: float, debounce_ms: int):
            super().__init__(app)
            self.app = app
            self.base_qss = base_qss
            self.zoom = zoom
            self.window_width = window_width
            self.window_height = None   # v1.34.0: set by notify_size (None = width only, the v1.30 behaviour)
            self.device_pixel_ratio = 1.0
            self.factor = 1.0
            self._busy = False
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.setInterval(debounce_ms)
            self._timer.timeout.connect(self._evaluate)
            self._roots: list = []
            self._sheets: dict[float, str] = {}
            if app.styleSheet() != base_qss:
                app.setStyleSheet(base_qss)  # the app-wide sheet always stays the design QSS (set once)
            app.installEventFilter(self)
            # Widgets are built (and measure their text) at the design size; the window's real factor follows on
            # its first resize (``notify_width``) or an explicit ``flush()``.
            self.apply(1.0, force=True)

        # ----- scoped stylesheets
        # Re-setting the app-wide stylesheet repolishes every widget in the app (~5 s here). Instead the scaled QSS
        # is set on a few "scope roots" (header, left nav, each page, top-level dialogs): the visible ones at once,
        # hidden pages / dialogs when they are next shown. Same visual result, a fraction of the cost.
        def register_scope(self, widget) -> None:
            widget.setProperty(SCOPE_PROPERTY, True)
            widget.setProperty(SCOPE_OWN_PROPERTY, widget.styleSheet())
            widget.setProperty(SCOPE_FACTOR_PROPERTY, 1.0)
            self._roots.append(widget)
            if self.factor != 1.0 and widget.isVisible():
                self._style_root(widget)

        def scaled_sheet(self, factor: float) -> str:
            if factor not in self._sheets:
                self._sheets[factor] = scale_qss(self.base_qss, factor)
            return self._sheets[factor]

        def _style_root(self, widget) -> None:
            own = widget.property(SCOPE_OWN_PROPERTY) or ""
            if self.factor == 1.0:
                sheet = own
            else:
                sheet = self.scaled_sheet(self.factor) + ("\n" + scale_qss(own, self.factor) if own else "")
            was_busy, self._busy = self._busy, True
            try:
                if widget.styleSheet() != sheet:
                    widget.setStyleSheet(sheet)
                widget.setProperty(SCOPE_FACTOR_PROPERTY, self.factor)
            finally:
                self._busy = was_busy

        def _ensure_scope(self, widget) -> None:
            if widget.property(SCOPE_PROPERTY):
                if widget.property(SCOPE_FACTOR_PROPERTY) != self.factor:
                    self._style_root(widget)
                return
            if (self.factor != 1.0 and widget.isWindow() and widget.parentWidget() is None
                    and not isinstance(widget, QMainWindow) and type(widget).__name__ not in ("QTipLabel",)
                    and widget.property(NO_SCALE_PROPERTY) != "all"):
                self.register_scope(widget)  # a parentless dialog / popup: style it like a page
                self._style_root(widget)

        # ----- public
        def notify_width(self, width: int) -> None:
            self.window_width = width
            self._timer.start()

        def notify_size(self, width: int, height: int, device_pixel_ratio: float | None = None) -> None:
            self.window_width = width
            self.window_height = height
            if device_pixel_ratio:
                self.device_pixel_ratio = float(device_pixel_ratio)
            self._timer.start()

        def set_zoom(self, zoom: float) -> None:
            self.zoom = zoom
            self._evaluate()

        def flush(self) -> None:
            """Apply a pending width change now (tests / demos)."""
            if self._timer.isActive():
                self._timer.stop()
            self._evaluate()

        def remove(self) -> None:
            self.apply(1.0)
            self.app.removeEventFilter(self)

        def _evaluate(self) -> None:
            self.apply(scale_factor(self.window_width, self.zoom, self.window_height, self.device_pixel_ratio))

        def apply(self, factor: float, force: bool = False) -> None:
            if not force and abs(factor - self.factor) < 1e-6:
                return
            self.factor = factor
            _set_factor(factor)
            alive = []
            for root in self._roots:
                try:
                    if root.isVisible():
                        self._style_root(root)
                    alive.append(root)
                except RuntimeError:  # deleted
                    pass
            self._roots = alive
            for widget in QApplication.allWidgets():
                self.scale_widget(widget)
            self.changed.emit(factor)

        # ----- per widget
        def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
            if not self._busy and event.type() in watched and isinstance(obj, QWidget):
                if event.type() == QEvent.Type.Show:
                    try:
                        self._ensure_scope(obj)
                    except RuntimeError:
                        pass
                self.scale_widget(obj)
            return False

        def scale_widget(self, widget) -> None:
            if self._busy:
                return
            try:
                kind = self._kind(widget)
                if kind is None:
                    return
                self._busy = True
                stamp = _read_stamp(widget)
                if not stamp and self.factor == 1.0:
                    return  # never touched, nothing to undo
                f = self.factor
                base, applied = dict(stamp.get("b", {})), dict(stamp.get("a", {}))

                def take(name, current):
                    if name in applied and applied[name] == current:
                        return base[name]
                    base[name] = current
                    return current

                sheet = "" if widget.property(SCOPE_PROPERTY) else widget.styleSheet()
                if sheet or "ss" in base:
                    design = take("ss", sheet)
                    if "px" in design or "pt" in design:
                        new = scale_qss(design, f)
                        if new != sheet:
                            widget.setStyleSheet(new)
                        applied["ss"] = new
                    else:
                        applied["ss"] = sheet
                opt_out = widget.property(NO_SCALE_PROPERTY)
                if kind == "icon":
                    base["icon"] = 1  # stays an icon label when its size changes with the factor
                if not opt_out and kind != "table":
                    self._scale_size(widget, take, applied, f)
                if kind == "control" and isinstance(widget, QAbstractButton):
                    size = widget.iconSize()
                    if size.isValid() and size.width() > 0:
                        dw = take("iw", size.width())
                        dh = take("ih", size.height())
                        new_size = QSize(scaled(dw, f), scaled(dh, f))
                        if new_size != size:
                            widget.setIconSize(new_size)
                        applied["iw"], applied["ih"] = new_size.width(), new_size.height()
                if kind == "table" and not opt_out:
                    self._scale_table(widget, take, applied, f)
                if kind == "icon" and not opt_out and not widget.hasScaledContents():
                    widget.setScaledContents(True)  # the (2x+) pixmap is drawn smoothly at the scaled size
                layout = widget.layout()
                if layout is not None and opt_out not in (True, "all"):
                    self._scale_layout(layout, f)
                _write_stamp(widget, base, applied)
            except RuntimeError:  # the C++ widget is already gone
                pass
            finally:
                self._busy = False

        @staticmethod
        def _scale_table(table, take, applied, f) -> None:
            """Default row height, explicit row heights and Fixed-mode column widths of an item view."""
            vertical, horizontal = table.verticalHeader(), table.horizontalHeader()
            sizable = (QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Interactive)
            fixed_only = (QHeaderView.ResizeMode.Fixed,)
            # v1.34.0: read the explicit sizes BEFORE the default row height changes - setDefaultSectionSize() also
            # resizes the rows still at the old default, which were then taken as new design sizes (26 -> 36 -> 50)
            sections = {}
            for name, header, modes in (("cols", horizontal, fixed_only), ("rows", vertical, sizable)):
                current = [header.sectionSize(i) if header.sectionResizeMode(i) in modes else -1
                           for i in range(header.count())]
                design = take(name, current)
                if len(design) != len(current):
                    design = current
                sections[name] = (header, current, design)
            row = take("row", vertical.defaultSectionSize())
            new_row = scaled(row, f)
            if new_row != vertical.defaultSectionSize():
                vertical.setDefaultSectionSize(new_row)
            applied["row"] = new_row
            for name, (header, current, design) in sections.items():
                new = [scaled(d, f) if c >= 0 and d > 0 else c for c, d in zip(current, design)]
                for index, value in enumerate(new):
                    if current[index] >= 0 and header.sectionSize(index) != value:
                        header.resizeSection(index, value)
                applied[name] = new

        @staticmethod
        def _kind(widget):
            if isinstance(widget, QMainWindow) or widget.property(NO_SCALE_PROPERTY) == "all":
                return None
            if isinstance(widget, QTableView):
                return "table"
            if isinstance(widget, controls) or (isinstance(widget, QLabel) and widget.text()):
                return "control"
            if isinstance(widget, QLabel) and _is_icon_label(widget):
                return "icon"  # v1.34.0: fixed-size pixmap label (icons, logos, badges) - scaled with the UI
            if widget.layout() is not None or isinstance(widget, QAbstractScrollArea):
                return "container"
            if widget.styleSheet():
                return "styled"  # only its inline stylesheet is scaled
            return None

        @staticmethod
        def _scale_size(widget, take, applied, f) -> None:
            if not (isinstance(widget, (*controls, QLabel, QAbstractScrollArea)) or widget.layout() is not None):
                return
            minimum, maximum = widget.minimumSize(), widget.maximumSize()
            values = {}
            for name, current in (("minw", minimum.width()), ("minh", minimum.height()),
                                  ("maxw", maximum.width()), ("maxh", maximum.height())):
                design = take(name, current)
                if name.startswith("max"):
                    values[name] = design if design >= QWIDGETSIZE_MAX else min(QWIDGETSIZE_MAX, scaled(design, f))
                else:
                    values[name] = scaled(design, f) if design > 0 else 0
            new_min = QSize(values["minw"], values["minh"])
            new_max = QSize(values["maxw"], values["maxh"])
            if new_min != minimum or new_max != maximum:
                widget.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
                widget.setMinimumSize(new_min)
                widget.setMaximumSize(new_max)
            for name in values:
                applied[name] = values[name]

        def _scale_layout(self, layout, f, depth: int = 0) -> None:
            if depth > 12 or layout.property(NO_SCALE_PROPERTY):
                return
            stamp = _read_stamp(layout)
            base, applied = dict(stamp.get("b", {})), dict(stamp.get("a", {}))

            def take(name, current):
                if name in applied and applied[name] == current:
                    return base[name]
                base[name] = current
                return current

            margins = layout.contentsMargins()
            current = [margins.left(), margins.top(), margins.right(), margins.bottom()]
            design = take("m", current)
            new = [scaled(v, f) for v in design]
            if new != current:
                layout.setContentsMargins(*new)
            applied["m"] = new
            if isinstance(layout, QGridLayout):
                for name, getter, setter in (("hs", layout.horizontalSpacing, layout.setHorizontalSpacing),
                                             ("vs", layout.verticalSpacing, layout.setVerticalSpacing)):
                    value = getter()
                    if value >= 0:
                        d = take(name, value)
                        n = scaled(d, f)
                        if n != value:
                            setter(n)
                        applied[name] = n
            elif isinstance(layout, QBoxLayout):
                value = layout.spacing()
                if value >= 0:
                    d = take("s", value)
                    n = scaled(d, f)
                    if n != value:
                        layout.setSpacing(n)
                    applied["s"] = n
            _write_stamp(layout, base, applied)
            for index in range(layout.count()):
                child = layout.itemAt(index)
                if child is None:
                    continue
                sub = child.layout()
                if sub is not None:
                    self._scale_layout(sub, f, depth + 1)

    return _UiScaler


_UiScalerClass = None


def UiScaler(app, base_qss: str, window_width: int = 1680, zoom: float = 1.0, debounce_ms: int = 180):  # noqa: N802
    global _UiScalerClass
    if _UiScalerClass is None:
        _UiScalerClass = _make_scaler_class()
    return _UiScalerClass(app, base_qss, window_width, zoom, debounce_ms)
