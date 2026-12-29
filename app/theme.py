"""v1.63.0 Appearance (owner 2026-12-22, mockups a1 / a2 approved): Light or Dark.
v1.65.3 (owner 2026-12-29): System removed (an old saved "system" reads as Windows' current mode once); colours
painted in Python go through ``c()`` at paint time, so they switch with the mode too.
v1.65.4 (owner 2026-12-29: "no restart, switch like a professional tool"): ``apply()`` switches the running app
completely - app sheet + palette, every widget's own ``setStyleSheet`` (the light original is kept on the widget),
every icon / pixmap made by ``icons`` / ``lucide_icons`` (rebuilt from its recipe), the dark icons on lime, then a
repaint. Nothing needs a restart.

CMP's look lives in QSS (``app/styles/*.qss``, the light design). Dark mode is made FROM that design at run time by
``to_dark``: every colour in the sheet is mapped (white cards -> charcoal, off-white page -> near black, dark text ->
light text, light borders -> dark borders, pale lime tints -> dark lime tints); the lime accent stays lime, text on
lime stays black, and black pills / buttons become lime with black text (mockup a2). So every new QSS rule gets a dark
version for free - keep writing the light design only.

* ``mode()`` / ``set_mode()``   saved choice (QSettings key ``appearance/mode``: light | dark)
* ``is_dark(mode)``             True for dark
* ``prepare(light_qss)``        main.py: remembers the light sheet, returns the sheet for the saved mode
* ``apply(app, mode)``          switches the running app at once (stylesheet via the ui_scale scaler + palette)

Icons (``icons`` / ``lucide_icons``, cached per mode) register a recipe (``remember``); the patched
``QAbstractButton.setIcon`` / ``QAction.setIcon`` / ``QLabel.setPixmap`` keep it on the widget so ``apply`` can rebuild
it in the new mode.
"""

from __future__ import annotations

import colorsys
import re

MODES = ("light", "dark")
LEGACY_SYSTEM = "system"      # v1.63.0 - v1.65.2 value, read once as Windows' mode
SETTING_KEY = "appearance/mode"
LIME = "#D4F94E"
PILL_ACTIVE = "pill-active"     # icon colour token: the icon on a checked charcoal (light) / lime (dark) pill
_light_qss = ""

_COLOR = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*(?:,\s*[\d.]+%?\s*)?\)"
                    r"|\b(?:white|black)\b")
_BLOCK = re.compile(r"([^{}]*)\{([^{}]*)\}")
_DECL = re.compile(r"([\w-]+)\s*:\s*([^;]*)(;?)")


def _settings():
    from app.gemini_config import _settings as settings  # honours CMP_DATA_DIR (tests never touch the registry)

    return settings()


def mode() -> str:
    try:
        value = str(_settings().value(SETTING_KEY, "light") or "light").lower()
    except Exception:  # noqa: BLE001 - a broken settings store never blocks startup
        value = "light"
    if value == LEGACY_SYSTEM:
        value = "dark" if windows_dark() else "light"
    return value if value in MODES else "light"


def set_mode(value: str) -> None:
    settings = _settings()
    settings.setValue(SETTING_KEY, value if value in MODES else "light")
    settings.sync()


def windows_dark() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return int(winreg.QueryValueEx(key, "AppsUseLightTheme")[0]) == 0
    except Exception:  # noqa: BLE001 - not Windows / no value: light
        return False


def is_dark(value: str | None = None) -> bool:
    value = value or mode()
    return value == "dark" or (value == LEGACY_SYSTEM and windows_dark())


# ----- colour mapping
def _parse(text: str):
    text = text.strip().lower()
    if text == "white":
        return 255, 255, 255, None
    if text == "black":
        return 0, 0, 0, None
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16), None
    parts = [p.strip() for p in text[text.index("(") + 1:-1].split(",")]
    alpha = parts[3] if len(parts) > 3 else None
    return int(parts[0]), int(parts[1]), int(parts[2]), alpha


def _hls(r: int, g: int, b: int):
    return colorsys.rgb_to_hls(r / 255, g / 255, b / 255)


def _fmt(h: float, l: float, s: float, alpha) -> str:
    r, g, b = (round(max(0.0, min(1.0, v)) * 255) for v in colorsys.hls_to_rgb(h, l, s))
    if alpha is not None:
        return f"rgba({r}, {g}, {b}, {alpha})"
    return f"#{r:02X}{g:02X}{b:02X}"


def is_accent(text: str) -> bool:
    """A strong colour (lime, red, blue ...): kept as it is in dark mode."""
    try:
        r, g, b, _alpha = _parse(text)
    except (ValueError, IndexError):
        return False
    h, l, s = _hls(r, g, b)
    return s >= 0.45 and 0.38 <= l <= 0.82


def dark_color(text: str, role: str = "") -> str:
    """One light-design colour -> its dark-design colour. ``role`` = "bg" for backgrounds."""
    try:
        r, g, b, alpha = _parse(text)
    except (ValueError, IndexError):
        return text
    h, l, s = _hls(r, g, b)
    if alpha is not None and (r, g, b) == (0, 0, 0):
        return text                                   # shadows / dim overlays stay black
    if s >= 0.45 and 0.38 <= l <= 0.82:
        return text if alpha is None else text        # accents (lime, red, blue) stay
    if s < 0.18 or (l > 0.9 and s < 0.6):
        # neutrals (the theme's warm greys)
        if role == "bg" and l < 0.16:
            return LIME if alpha is None else _fmt(*_hls(0xD4, 0xF9, 0x4E), alpha)   # black pill -> lime
        if l >= 0.985:
            new_l = 0.115                             # white cards
        elif l >= 0.9:
            new_l = 0.065 + (0.985 - l) * 0.55        # off-white page / soft fills
        elif l >= 0.75:
            new_l = 0.17 + (0.9 - l) * 0.6            # light borders / dividers -> dark borders
        else:
            new_l = 1.0 - l * 0.85                    # borders, greys and text
        return _fmt(h, new_l, min(s, 0.06), alpha)
    if l > 0.8:
        return _fmt(h, 0.17, s * 0.45, alpha)         # pale tints (lime / red / blue backgrounds)
    if l < 0.38:
        return _fmt(h, 0.72, min(s, 0.7), alpha)      # dark coloured text -> light
    return text


def _is_white(value: str) -> bool:
    colors = _COLOR.findall(value)
    if not colors:
        return False
    try:
        r, g, b, _alpha = _parse(colors[0])
    except (ValueError, IndexError):
        return False
    return min(r, g, b) >= 245


def _map_value(value: str, role: str) -> str:
    return _COLOR.sub(lambda m: dark_color(m.group(0), role), value)


def _map_block(body: str) -> str:
    decls = _DECL.findall(body)
    background = ""
    for name, value, _end in decls:
        if name.lower() in ("background", "background-color"):
            background = value
    colors = _COLOR.findall(background)
    keep_text = bool(colors) and is_accent(colors[0])
    to_lime = bool(colors) and dark_color(colors[0], "bg") == LIME

    def one(match) -> str:
        name, value, end = match.group(1), match.group(2), match.group(3)
        low = name.lower()
        if low == "color" and keep_text:
            return match.group(0)
        if low == "color" and to_lime:
            return f"{name}: #111111{end}"
        if low == "color" and _is_white(value):
            return match.group(0)                    # white text sits on pictures / dark chips: stays white
        role = "bg" if low.startswith("background") or low.startswith("selection-background") else ""
        return f"{name}: {_map_value(value, role)}{end}"

    mapped = _DECL.sub(one, body)
    has_color = any(name.lower() == "color" for name, _value, _end in decls)
    if (keep_text and _is_lime(colors[0]) or to_lime) and not has_color:
        mapped = mapped.rstrip() + ("" if mapped.rstrip().endswith(";") or not mapped.strip() else ";") + \
            " color: #111111; "                       # a lime state (:checked) whose text colour came from the base
    return mapped


def _is_lime(text: str) -> bool:
    try:
        r, g, b, _alpha = _parse(text)
    except (ValueError, IndexError):
        return False
    hue, light, sat = _hls(r, g, b)
    return 0.18 <= hue <= 0.25 and light >= 0.55 and sat >= 0.45


MARK = "/*cmp-dark*/"


def to_dark(qss: str) -> str:
    """The dark version of a light-design stylesheet (comments kept, only colours change). Idempotent: a sheet that
    is already dark (starts with ``MARK``) is returned as it is."""
    if not qss or qss.startswith(MARK):
        return qss
    if "{" not in qss:                                   # an inline widget sheet: "color: #171717; font-size: 12px"
        return MARK + _map_block(qss)
    return MARK + _BLOCK.sub(lambda m: m.group(1) + "{" + _map_block(m.group(2)) + "}", qss)


def icon_color(color: str) -> str:
    """Icons are drawn in Python: in dark mode their dark neutral strokes become light (lime / brand colours stay).
    ``PILL_ACTIVE`` = the icon on a checked pill: lime on the light design's charcoal pill, dark olive on the dark
    design's lime pill (v1.65.4)."""
    if color == PILL_ACTIVE:
        return "#1A2306" if _dark_now else LIME
    if not _dark_now or not isinstance(color, str):
        return color
    try:
        r, g, b, _alpha = _parse(color)
    except (ValueError, IndexError):
        return color
    h, l, s = _hls(r, g, b)
    return dark_color(color) if s < 0.18 and l < 0.6 else color


_dark_now = False
_patched = False
_RECIPES: dict[int, tuple] = {}                         # QIcon / QPixmap cacheKey -> (kind, name, color, size)
LIGHT_SHEET = "cmpLightSheet"                         # widget property: its own sheet as written (light design)
ICON_RECIPE = "cmpIconRecipe"                         # widget / action property: how to rebuild its icon / pixmap
_orig: dict[str, object] = {}


def dark_now() -> bool:
    return _dark_now


def remember(obj, kind: str, name: str, color: str, size) -> None:
    """icons / lucide_icons: how to build this QIcon / QPixmap again in the other mode."""
    try:
        _RECIPES[int(obj.cacheKey())] = (kind, name, color, size)
    except Exception:  # noqa: BLE001 - never block drawing an icon
        pass


def _recipe(obj):
    try:
        return _RECIPES.get(int(obj.cacheKey())) if obj is not None and not obj.isNull() else None
    except Exception:  # noqa: BLE001
        return None


def build(recipe):
    """The icon / pixmap a recipe names, for the current mode."""
    kind, name, color, size = tuple(recipe)
    if kind == "icons.icon":
        from app.resources import icons
        return icons.icon(name, color, int(size))
    if kind == "icons.pixmap":
        from app.resources import icons
        return icons.pixmap(name, color, int(size))
    if kind == "lucide.icon":
        from app.resources import lucide_icons
        return lucide_icons.icon(name, color, int(size))
    if kind == "lucide.pixmap":
        from app.resources import lucide_icons
        return lucide_icons.pixmap(name, color, int(size))
    return None


def _patch_inline_sheets() -> None:
    """Installed once at start (both modes): widgets that set their own colours in Python (``setStyleSheet``) keep
    the light original and get the dark version while dark; icons / pixmaps keep their recipe."""
    global _patched
    if _patched:
        return
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

    _orig["sheet"] = original = QWidget.setStyleSheet
    _orig["icon"] = original_icon = QAbstractButton.setIcon
    _orig["action_icon"] = original_action_icon = QAction.setIcon
    _orig["pixmap"] = original_pixmap = QLabel.setPixmap

    def themed(self, sheet):
        if isinstance(sheet, str) and not sheet.startswith(MARK):
            try:
                self.setProperty(LIGHT_SHEET, sheet or None)
            except RuntimeError:
                pass
            if _dark_now and sheet:
                sheet = to_dark(sheet)
        return original(self, sheet)

    def themed_icon(self, icon):
        try:
            self.setProperty(ICON_RECIPE, _recipe(icon))
            self.setProperty("cmpDarkIcon", False)
        except (RuntimeError, TypeError):
            pass
        return original_icon(self, icon)

    def themed_action_icon(self, icon):
        try:
            self.setProperty(ICON_RECIPE, _recipe(icon))
        except (RuntimeError, TypeError):
            pass
        return original_action_icon(self, icon)

    def themed_pixmap(self, pixmap):
        try:
            self.setProperty(ICON_RECIPE, _recipe(pixmap))
            self.setProperty("cmpDarkIcon", False)
        except (RuntimeError, TypeError):
            pass
        return original_pixmap(self, pixmap)

    QWidget.setStyleSheet = themed
    QAbstractButton.setIcon = themed_icon
    QAction.setIcon = themed_action_icon
    QLabel.setPixmap = themed_pixmap
    _patched = True


def _raw(kind: str):
    return _orig.get(kind)


def sheet_for(light_qss: str, value: str | None = None) -> str:
    return to_dark(light_qss) if is_dark(value) else light_qss


def c(color: str, role: str = "") -> str:
    """A colour painted in Python, for the current mode (``role`` "bg" for fills)."""
    return dark_color(color, role) if _dark_now else color


_lime_names: set[str] = set()


def lime_object_names(qss: str) -> set[str]:
    """Object names whose own (stateless) rule paints a lime background: their icons stay dark in dark mode."""
    names: set[str] = set()
    for selectors, body in _BLOCK.findall(qss):
        background = ""
        for name, value, _end in _DECL.findall(body):
            if name.lower() in ("background", "background-color"):
                background = value
        colors = _COLOR.findall(background)
        if not colors or not is_accent(colors[0]):
            continue
        r, g, b, _alpha = _parse(colors[0])
        hue, light, _sat = _hls(r, g, b)
        if not (0.18 <= hue <= 0.25 and light >= 0.55):       # lime / yellow-green only
            continue
        for selector in selectors.split(","):
            selector = selector.strip()
            if ":" in selector.split("#")[-1]:
                continue
            match = re.search(r"#([A-Za-z_][\w-]*)\s*$", selector)
            if match:
                names.add(match.group(1))
    return names


def prepare(light_qss: str) -> str:
    """main.py: remember the light design, return the sheet for the saved mode."""
    global _light_qss, _dark_now, _lime_names
    _light_qss = light_qss
    _lime_names = lime_object_names(light_qss)
    _dark_now = is_dark()
    _patch_inline_sheets()
    return sheet_for(light_qss)


def palette(dark: bool):
    from PySide6.QtGui import QColor, QPalette

    if not dark:
        from PySide6.QtWidgets import QApplication

        return QApplication.style().standardPalette()
    pal = QPalette()
    roles = {QPalette.ColorRole.Window: "#121212", QPalette.ColorRole.WindowText: "#EDEDED",
             QPalette.ColorRole.Base: "#1C1C1C", QPalette.ColorRole.AlternateBase: "#232323",
             QPalette.ColorRole.Text: "#EDEDED", QPalette.ColorRole.Button: "#1C1C1C",
             QPalette.ColorRole.ButtonText: "#EDEDED", QPalette.ColorRole.ToolTipBase: "#232323",
             QPalette.ColorRole.ToolTipText: "#EDEDED", QPalette.ColorRole.Highlight: LIME,
             QPalette.ColorRole.HighlightedText: "#111111", QPalette.ColorRole.PlaceholderText: "#8A8A8A",
             QPalette.ColorRole.Link: LIME}
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    return pal


def apply(app, value: str | None = None) -> None:
    """Switch the running app to ``value`` (or the saved mode) at once - no restart (v1.65.4)."""
    from app import ui_scale

    global _dark_now
    dark = is_dark(value)
    _dark_now = dark
    _patch_inline_sheets()
    install_icon_fix(app)
    app.setPalette(palette(dark))
    if _light_qss:
        sheet = sheet_for(_light_qss, value)
        scaler = ui_scale._scaler
        if scaler is not None:
            scaler.base_qss = sheet
            scaler._sheets.clear()
            app.setStyleSheet(sheet)
            scaler.apply(scaler.factor, force=True)
        else:
            app.setStyleSheet(sheet)
    restyle_widgets(app)


def restyle_widgets(app) -> None:
    """Every live widget in the current mode: its own sheet, its icon / pixmap, the dark icon on lime, a repaint."""
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

    set_sheet = _raw("sheet")
    set_icon = _raw("icon")
    set_action_icon = _raw("action_icon")
    set_pixmap = _raw("pixmap")
    for widget in app.allWidgets():
        try:
            light = widget.property(LIGHT_SHEET)
            if isinstance(light, str) and light and set_sheet is not None:
                set_sheet(widget, to_dark(light) if _dark_now else light)
            recipe = widget.property(ICON_RECIPE)
            original = widget.property("cmpOrigIcon")
            if isinstance(widget, QAbstractButton):
                fresh = build(recipe) if recipe else None
                if fresh is not None and set_icon is not None:
                    set_icon(widget, fresh)
                elif widget.property("cmpDarkIcon") and original is not None and set_icon is not None:
                    set_icon(widget, original)
                widget.setProperty("cmpDarkIcon", False)
            elif isinstance(widget, QLabel):
                fresh = build(recipe) if recipe else None
                if fresh is not None and set_pixmap is not None:
                    set_pixmap(widget, fresh)
                elif widget.property("cmpDarkIcon") and original is not None and set_pixmap is not None:
                    set_pixmap(widget, original)
                widget.setProperty("cmpDarkIcon", False)
            for action in QWidget.actions(widget):     # some widgets name an attribute "actions"
                action_recipe = action.property(ICON_RECIPE)
                fresh = build(action_recipe) if action_recipe else None
                if fresh is not None and set_action_icon is not None:
                    set_action_icon(action, fresh)
            if _dark_now and isinstance(widget, (QAbstractButton, QLabel)) and widget.isVisible():
                fix_lime_icons(widget)
            widget.update()
        except (RuntimeError, TypeError):              # a widget deleted while we walk the list
            continue


# ----- icons that sit on lime (primary buttons, the checked sidebar item, the logo tile) stay dark in dark mode
_ON_LIME = re.compile(r"Primary|Lime|Accent", re.I)
_filter = None


def dark_pixmap(pixmap, color: str = "#111111"):
    """The same picture filled with one dark colour (monochrome icons only)."""
    from PySide6.QtGui import QColor, QPainter, QPixmap

    out = QPixmap(pixmap.size())
    out.setDevicePixelRatio(pixmap.devicePixelRatio())
    out.fill(QColor(0, 0, 0, 0))
    painter = QPainter(out)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(out.rect(), QColor(color))
    painter.end()
    return out


def fix_lime_icons(widget) -> None:
    """Dark mode: give one button / label a dark icon where it sits on lime. Safe to call twice."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QAbstractButton, QLabel

    if not _dark_now or widget.property("cmpDarkIcon"):
        return
    if isinstance(widget, QAbstractButton):
        icon = widget.icon()
        if icon.isNull():
            return
        size = widget.iconSize() if widget.iconSize().isValid() else QSize(20, 20)
        base = icon.pixmap(size)
        if base.isNull():
            return
        dark = dark_pixmap(base)
        set_icon = _raw("icon") or QAbstractButton.setIcon
        if _ON_LIME.search(widget.objectName() or "") or (widget.objectName() or "") in _lime_names:
            widget.setProperty("cmpOrigIcon", icon)
            set_icon(widget, QIcon(dark))
        elif widget.isCheckable() and widget.objectName() == "SidebarButton":
            both = QIcon()
            both.addPixmap(base, QIcon.Mode.Normal, QIcon.State.Off)
            both.addPixmap(dark, QIcon.Mode.Normal, QIcon.State.On)
            both.addPixmap(dark, QIcon.Mode.Active, QIcon.State.On)
            widget.setProperty("cmpOrigIcon", icon)
            set_icon(widget, both)
        else:
            return
        widget.setProperty("cmpDarkIcon", True)
    elif isinstance(widget, QLabel):
        parent = widget.parentWidget()
        if parent is not None and parent.objectName() in ("IconTile", "BrandTile", "LogoTile") \
                and parent.property("onLime"):
            pixmap = widget.pixmap()
            if pixmap is not None and not pixmap.isNull():
                widget.setProperty("cmpOrigIcon", pixmap)
                (_raw("pixmap") or QLabel.setPixmap)(widget, dark_pixmap(pixmap))
                widget.setProperty("cmpDarkIcon", True)


def install_icon_fix(app) -> None:
    """Dark mode: fix icons on lime as widgets are shown (an app-wide Show filter, installed once)."""
    global _filter
    if _filter is not None:
        return
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QAbstractButton, QLabel

    class _Fix(QObject):
        def eventFilter(self, obj, event):  # noqa: N802 - Qt name
            if event.type() == QEvent.Type.Show and isinstance(obj, (QAbstractButton, QLabel)):
                try:
                    fix_lime_icons(obj)
                except RuntimeError:
                    pass
            return False

    _filter = _Fix(app)
    app.installEventFilter(_filter)
