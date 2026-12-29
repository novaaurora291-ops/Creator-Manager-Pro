"""v1.58.0 Settings redesign: the General, Creator Browser and Local AI tabs (owner-approved mockups
``cmp_settings_general.png``, ``cmp_settings_creator_browser.png``, ``cmp_settings_local_ai.png``).

Every panel has the same small contract for the page's sticky bottom bar (Reset to defaults / Save changes):

* ``changed``        a staged value changed (the bar shows "Unsaved changes")
* ``has_changes()``  staged values differ from the saved ones
* ``save()``         write the staged values
* ``reset_defaults()`` stage the defaults (Save writes them)
* ``reload()``       show the saved values again

General        Appearance (v1.63.0; v1.65.3: Light / Dark tiles only, ``app.theme``, applied at once, saved - not staged) ·
               Data folder (path, Open folder, Copy path) · Storage (database / thumbnails / temp & cache / other,
               "Clean temp & cache" = ``data_storage.clean_cache``: browser caches + CMP temp only) · About (version,
               Open GitHub). Nothing here is staged.
Creator Browser  Status marks (Show status marks, Hide done videos by default, static badge preview) · Hover download
               (Show hover download button, Show control on opened video, Download again quality) · Drag & upload
               (Mark as Uploaded when dragged out, Ask before marking). Values: ``app.services.browser_settings``;
               the open creator page picks them up at its next poll (``VideoMarksController``).
Local AI       Your GPU (name, VRAM, free-VRAM ring, Ready / Busy chip) · Model (download with pause / resume /
               cancel via the v1.54 ``LocalAIJobs``, Remove, Choose model folder…, expected path + Open folder / Copy
               path) · Engine (CUDA / Vulkan, build + installed state, download) · Caption quality (Repair missing
               emoji with DeepSeek, Warn when GPU memory is busy - ``download_settings`` caption values).
               "Import from Clipro" is gone from the UI (owner v1.58.0).
"""

from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app import ui_scale
from app.resources.icons import icon, pixmap
from app.services import browser_settings
from app.services import download_settings as ds
from app.widgets.settings_ui import (
    GaugeRing,
    Segmented,
    SetCard,
    StatusChip,
    ToggleRow,
    divider,
    ghost_button,
    primary_button,
    rows_with_dividers,
)

GITHUB_URL = "https://github.com/novaaurora291-ops/Creator-Manager-Pro"


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


class _Columns(QWidget):
    """Cards in 1, 2 or 3 columns by the design width (``layouts`` = {columns: [[card, ...] per column]})."""

    def __init__(self, layouts: dict, breakpoints: dict, weights: dict | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.layouts = layouts
        self.weights = weights or {}
        self.breakpoints = sorted(breakpoints.items())   # (min design width, columns)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(18)
        self.columns = 0
        self.place(1)

    def columns_for(self, width: int) -> int:
        design = ui_scale.design_width(width)
        columns = 1
        for minimum, count in self.breakpoints:
            if design >= minimum:
                columns = count
        return columns

    def place(self, columns: int) -> None:
        if columns == self.columns:
            return
        self.columns = columns
        cards = [card for column in self.layouts[max(self.layouts)] for card in column]
        for card in cards:
            self.grid.removeWidget(card)
        for index in range(4):
            self.grid.setColumnStretch(index, 0)
            self.grid.setRowStretch(index, 0)
        plan = self.layouts.get(columns) or [cards]
        weights = self.weights.get(columns)
        last_row = 0
        for column, items in enumerate(plan):
            for row, card in enumerate(items):
                self.grid.addWidget(card, row, column, alignment=Qt.AlignmentFlag.AlignTop)
                last_row = max(last_row, row)
            self.grid.setColumnStretch(column, (weights[column] if weights else 1))
        self.grid.setRowStretch(last_row + 1, 1)
        self.grid.invalidate()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self.place(self.columns_for(self.width()))


# ====================================================================== General
class LegendDot(QWidget):
    """v1.58.0: a clear 12 px colour dot for the Storage legend (the old rich-text bullet rendered tiny)."""

    def __init__(self, color: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.color = QColor(color)
        self.setFixedSize(ui_scale.px(14), ui_scale.px(14))

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.color)
        side = min(self.width(), self.height()) - 1
        painter.drawEllipse(QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side))
        painter.end()


class StorageBar(QWidget):
    """Horizontal stacked bar of the storage groups (rounded ends)."""

    COLORS = ("#2C4A8A", "#6F84A8", "#6B6E73", "#C9CCC2")

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SetStorageBar")
        self.setFixedHeight(46)
        self.setMinimumWidth(120)
        self.values: list[int] = []

    def set_values(self, values: list[int]) -> None:
        self.values = list(values)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        radius = 12
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.c("#EFEFEA")))
        painter.drawRoundedRect(rect, radius, radius)
        total = sum(self.values)
        if total > 0:
            from PySide6.QtGui import QPainterPath

            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.setClipPath(clip)
            x = 0.0
            for index, value in enumerate(self.values):
                if value <= 0:
                    continue
                w = max(3.0, rect.width() * value / total)
                painter.setBrush(QColor(self.COLORS[index % len(self.COLORS)]))   # same colours as the legend dots
                painter.drawRect(QRectF(x, 0, w, rect.height()))
                x += w
                painter.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
                painter.drawLine(int(x), 0, int(x), int(rect.height()))
                painter.setPen(Qt.PenStyle.NoPen)
        painter.end()


def theme_preview(kind: str, width: int = 112, height: int = 70):
    """v1.63.0: the tiny app-window picture on an Appearance tile (light or dark)."""
    from PySide6.QtGui import QPainterPath, QPixmap

    ratio = 2.0
    pixmap = QPixmap(int(width * ratio), int(height * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)

    def window(p: QPainter, dark: bool) -> None:
        page, card, line, side = (("#121212", "#242424", "#3A3A3A", "#1C1C1C") if dark else
                                  ("#F4F5EE", "#FFFFFF", "#E3E3DC", "#FFFFFF"))
        frame = QPainterPath()
        frame.addRoundedRect(QRectF(0.5, 0.5, width - 1, height - 1), 7, 7)
        p.fillPath(frame, QColor(page))
        p.fillRect(QRectF(1, 1, width - 2, 11), QColor(side))
        p.fillRect(QRectF(1, 12, 24, height - 13), QColor(side))
        p.fillRect(QRectF(5, 3.5, 6, 5), QColor("#D4F94E"))
        p.fillRect(QRectF(5, 17, 15, 4), QColor("#D4F94E"))
        for row in range(3):
            p.fillRect(QRectF(5, 26 + row * 8, 13, 3), QColor(line))
        for index, top in enumerate((17, 36)):
            p.setPen(QPen(QColor(line), 1))
            p.setBrush(QColor(card))
            p.drawRoundedRect(QRectF(31, top, width - 37, 15 if index == 0 else height - top - 6), 3, 3)
        p.setPen(QPen(QColor(line), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(frame)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    window(painter, kind == "dark")
    painter.end()
    return pixmap


class AppearanceCard(SetCard):
    """v1.63.0 Settings > General > Appearance: Light / Dark tiles (v1.65.3: System removed, owner 2026-12-29).
    A click asks "CMP restarts to switch" and, on Yes, saves the mode and restarts CMP; No keeps the current mode."""

    MODES = (("light", "Light"), ("dark", "Dark"))

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Appearance", "Choose how CMP looks.", parent)
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QButtonGroup, QToolButton

        from app import theme

        row = QHBoxLayout()
        row.setSpacing(10)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.tiles: dict = {}
        current = theme.mode()
        for key, text in self.MODES:
            tile = QToolButton()
            tile.setObjectName("SetThemeTile")
            tile.setCheckable(True)
            tile.setText(text)
            tile.setIcon(QIcon(theme_preview(key)))
            tile.setIconSize(QSize(112, 70))
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile.setChecked(key == current)
            tile.clicked.connect(lambda _checked=False, value=key: self.choose(value))
            self.group.addButton(tile)
            row.addWidget(tile, stretch=1)
            self.tiles[key] = tile
        self.body.addLayout(row)
        restart_row = QHBoxLayout()
        restart_row.setSpacing(10)
        self.restart_hint = _label("Restart CMP to switch every icon and picture too.", "SetRowHint", True)
        restart_row.addWidget(self.restart_hint, stretch=1)
        self.restart_button = ghost_button("Restart CMP", "refresh-cw", "Close and open CMP again")
        self.restart_button.clicked.connect(self.restart)
        restart_row.addWidget(self.restart_button)
        self.restart_box = QWidget()
        self.restart_box.setLayout(restart_row)
        self.restart_box.setVisible(False)
        self.body.addWidget(self.restart_box)
        from PySide6.QtGui import QGuiApplication

        self.ask_restart = QGuiApplication.platformName() != "offscreen"   # tests never see the modal question

    def restart(self) -> None:
        import sys

        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication

        if QProcess.startDetached(sys.executable, sys.argv):
            QApplication.quit()

    def choose(self, value: str) -> None:
        """v1.65.3: switching restarts CMP (after a Yes), so every icon, painted chart and inline colour is built
        in the new mode - a live re-style left icons and some pills in the old mode (owner 2026-12-29)."""
        from PySide6.QtWidgets import QApplication

        from app import theme

        current = theme.mode()
        if value == current:
            self.tiles[value].setChecked(True)
            return
        if self.ask_restart:
            from PySide6.QtWidgets import QMessageBox

            name = "Dark" if value == "dark" else "Light"
            answer = QMessageBox.question(
                self.window(), f"Switch to {name} mode",
                f"CMP restarts to switch to {name} mode.\n"
                "Unsaved changes on this page and running downloads stop.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if answer != QMessageBox.StandardButton.Yes:
                self.tiles[current].setChecked(True)          # nothing changes
                return
            theme.set_mode(value)
            self.tiles[value].setChecked(True)
            self.restart()
            return
        theme.set_mode(value)                                 # tests (offscreen): switch in place
        self.tiles[value].setChecked(True)
        self.restart_box.setVisible(True)
        app = QApplication.instance()
        if app is not None:
            theme.apply(app, value)


class GeneralPanel(QWidget):
    changed = Signal()
    _usage = Signal(object)
    _cleaned = Signal(object)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsGeneralPanel")
        from app.storage.creator_store import data_dir

        self.folder = str(data_dir())
        self._busy = False
        # Data folder
        self.data_card = SetCard("Data folder", "Where CMP keeps its database, thumbnails, browser profiles and "
                                                "settings. Your downloaded videos are in the Download folder.")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.path_field = _label(self.folder, "SetPathField")
        self.path_field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_field.setToolTip(self.folder)
        self.path_field.setMinimumWidth(80)
        self.path_field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.addWidget(self.path_field, stretch=1)
        buttons = QVBoxLayout()
        buttons.setSpacing(10)
        self.open_button = ghost_button("Open folder", "folder", "Open the data folder in Explorer")
        self.open_button.clicked.connect(self.open_folder)
        self.copy_button = ghost_button("Copy path", "copy", "Copy the data folder path")
        self.copy_button.clicked.connect(self.copy_path)
        for button in (self.open_button, self.copy_button):
            button.setMinimumWidth(150)
            buttons.addWidget(button)
        row.addLayout(buttons)
        self.data_card.body.addLayout(row)
        # Storage
        self.storage_card = SetCard("Storage")
        bar_row = QHBoxLayout()
        bar_row.setSpacing(16)
        self.bar = StorageBar()
        bar_row.addWidget(self.bar, stretch=1)
        self.total_label = _label("…", "SetStorageTotal")
        bar_row.addWidget(self.total_label)
        self.storage_card.body.addLayout(bar_row)
        legend = QGridLayout()
        legend.setHorizontalSpacing(28)
        legend.setVerticalSpacing(2)
        self.legend: dict[str, QLabel] = {}
        self.legend_dots: dict[str, LegendDot] = {}
        names = (("database", "Database"), ("thumbnails", "Thumbnails"), ("cache", "Temp & cache"),
                 ("other", "Logins, models & tools"))
        for index, (key, text) in enumerate(names):          # v1.58.0: one row like the mockup, real dots
            head = QWidget()
            head_row = QHBoxLayout(head)
            head_row.setContentsMargins(0, 0, 0, 0)
            head_row.setSpacing(8)
            dot = LegendDot(StorageBar.COLORS[index])
            head_row.addWidget(dot, alignment=Qt.AlignmentFlag.AlignVCenter)
            name = _label(text, "SetLegendName")
            head_row.addWidget(name)
            head_row.addStretch(1)
            value = _label("…", "SetLegendValue")
            legend.addWidget(head, 0, index)
            legend.addWidget(value, 1, index)
            self.legend[key] = value
            self.legend_dots[key] = dot
        legend.setColumnStretch(4, 1)
        self.storage_card.body.addLayout(legend)
        clean_row = QHBoxLayout()
        clean_row.setSpacing(12)
        self.clean_button = primary_button("Clean temp && cache", "", "Deletes only the browser caches of CMP's own "
                                           "browsers and CMP's leftover temp folders")
        self.clean_button.clicked.connect(self.clean)
        clean_row.addWidget(self.clean_button)
        self.clean_result = _label("", "SetRowHint", True)
        clean_row.addWidget(self.clean_result, stretch=1)
        self.storage_card.body.addLayout(clean_row)
        self.storage_card.body.addWidget(_label("Never touches your downloads, database or cookies", "SetRowHint"))
        # About
        from app import APP_VERSION

        self.about_card = SetCard("About")
        self.version_label = _label(f"Version {APP_VERSION}", "SetRowLabel")
        self.about_card.body.addWidget(self.version_label)
        self.about_card.body.addWidget(divider())
        self.github_button = ghost_button("Open GitHub", "external-link", GITHUB_URL)
        self.github_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_URL)))
        self.about_card.body.addWidget(self.github_button)
        # v1.63.0 Appearance (mockup a1 / a2): Light / Dark (v1.65.3 no System), applied at once and saved (not staged)
        self.appearance_card = AppearanceCard()
        self.columns = _Columns({1: [[self.data_card, self.storage_card, self.about_card, self.appearance_card]],
                                 2: [[self.data_card, self.storage_card], [self.about_card, self.appearance_card]]},
                                {980: 2}, {2: (5, 3)})
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.columns)
        self._usage.connect(self._show_usage)
        self._cleaned.connect(self._show_cleaned)

    # bottom-bar contract (nothing staged here)
    def has_changes(self) -> bool:
        return False

    def save(self) -> None:
        return None

    def reset_defaults(self) -> None:
        return None

    def reload(self) -> None:
        self.refresh_usage()

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder))

    def copy_path(self) -> None:
        QGuiApplication.clipboard().setText(self.folder)
        self.copy_button.setText("  Copied")
        QTimer.singleShot(1500, lambda: self.copy_button.setText("  Copy path"))

    def refresh_usage(self) -> None:
        if self._busy:
            return
        self._busy = True
        import threading

        from app.services import data_storage

        def work():
            try:
                self._usage.emit(data_storage.usage(self.folder))
            except Exception as error:  # noqa: BLE001
                self._usage.emit(error)

        threading.Thread(target=work, name="cmp-settings-usage", daemon=True).start()

    def _show_usage(self, data) -> None:
        from app.services.data_storage import fmt_size

        self._busy = False
        if isinstance(data, Exception):
            self.total_label.setText("—")
            return
        self.usage = data
        self.bar.set_values([data["database"], data["thumbnails"], data["cache"], data["other"]])
        self.total_label.setText(fmt_size(data["total"]))
        for key, label in self.legend.items():
            label.setText(fmt_size(data[key]))
        self.clean_button.setEnabled(not self._cleaning if hasattr(self, "_cleaning") else True)

    def clean(self) -> None:
        import threading

        from app.services import data_storage

        self._cleaning = True
        self.clean_button.setEnabled(False)
        self.clean_result.setText("Cleaning…")

        def work():
            try:
                self._cleaned.emit(data_storage.clean_cache(self.folder))
            except Exception as error:  # noqa: BLE001
                self._cleaned.emit(error)

        threading.Thread(target=work, name="cmp-settings-clean", daemon=True).start()

    def _show_cleaned(self, result) -> None:
        from app.services.data_storage import fmt_size

        self._cleaning = False
        self.clean_button.setEnabled(True)
        if isinstance(result, Exception):
            self.clean_result.setText(f"Could not clean: {str(result)[:80]}")
        else:
            text = f"Freed {fmt_size(result['freed'])}"
            if result["skipped"]:
                text += f" · {result['skipped']} files in use were left (close the creator browser and try again)"
            self.clean_result.setText(text)
        self.refresh_usage()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        self.refresh_usage()


# ====================================================================== Creator Browser
class MarksPreview(QWidget):
    """Small static preview of the badges (NEW / Downloaded / Uploaded) on a 3 x 2 grid of video tiles."""

    TILES = (("#5D6B7A", "#2B3138", "new"), ("#3B3530", "#14110F", "new"), ("#8A7A6E", "#3A322C", "up"),
             ("#9B6A50", "#3E2A20", ""), ("#6D7680", "#22272C", "dl"), ("#2F5A63", "#0E1E22", ""))

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SetMarksPreview")
        self.setFixedSize(272, 236)
        self.setToolTip("How the marks look on a creator's page")

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        from PySide6.QtGui import QFont

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.c("#F1F0EA")))
        painter.drawRoundedRect(QRectF(0, 0, w, h), 16, 16)
        pad, gap = 10.0, 6.0
        tw = (w - 2 * pad - 2 * gap) / 3
        th = (h - 2 * pad - gap) / 2
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        for index, (top, bottom, mark) in enumerate(self.TILES):
            x = pad + (index % 3) * (tw + gap)
            y = pad + (index // 3) * (th + gap)
            rect = QRectF(x, y, tw, th)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0, QColor(top))
            gradient.setColorAt(1, QColor(bottom))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, 9, 9)
            if mark == "dl":
                painter.setPen(QPen(QColor("#22C55E"), 2.2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 9, 9)
            elif mark == "up":
                painter.setPen(QPen(QColor("#3B82F6"), 2.2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 9, 9)
            if mark:
                text, bg, fg = {"new": ("NEW", "#F97316", "#FFFFFF"), "dl": ("Downloaded", "#DCFCE7", "#15803D"),
                                "up": ("Uploaded", "#DBEAFE", "#1D4ED8")}[mark]
                tw_text = painter.fontMetrics().horizontalAdvance(text) + 14
                if mark == "new":
                    pill = QRectF(rect.right() - tw_text - 6, rect.top() + 6, tw_text, 19)
                else:
                    pill = QRectF(rect.center().x() - tw_text / 2, rect.bottom() - 25, tw_text, 19)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(bg))
                painter.drawRoundedRect(pill, 9.5, 9.5)
                painter.setPen(QColor(fg))
                painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 215))
                c = rect.center()
                from PySide6.QtCore import QPointF
                from PySide6.QtGui import QPolygonF

                painter.drawPolygon(QPolygonF([QPointF(c.x() - 6, c.y() - 9), QPointF(c.x() - 6, c.y() + 9),
                                               QPointF(c.x() + 9, c.y())]))
        painter.end()


class DragTile(QLabel):
    """Hatched square with the drag icon (Drag & upload card)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SetDragTile")
        self.setFixedSize(92, 92)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        painter.setPen(QPen(QColor(theme.c("#DCDCD4")), 1))
        painter.setBrush(QColor(theme.c("#FAFAF7")))
        painter.drawRoundedRect(rect, 14, 14)
        painter.setClipRect(rect.adjusted(2, 2, -2, -2))
        painter.setPen(QPen(QColor(theme.c("#ECECE6")), 1))
        step = 8
        for offset in range(-self.height(), self.width(), step):
            painter.drawLine(offset, self.height(), offset + self.height(), 0)
        painter.setClipping(False)
        glyph = pixmap("upload", "#171717", 34)
        size = glyph.deviceIndependentSize()
        painter.drawPixmap(int((self.width() - size.width()) / 2), int((self.height() - size.height()) / 2), glyph)
        painter.end()


class CreatorBrowserPanel(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsCreatorBrowserPanel")
        browser_settings.reload()
        saved = browser_settings.values()
        # Status marks
        self.marks_card = SetCard("Status marks", "Overlay status marks for downloaded, new, and uploaded creator "
                                                  "videos.")
        inner = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        inner.setSpacing(20)
        self.marks_inner = inner
        left = QVBoxLayout()
        left.setSpacing(0)
        self.show_marks = ToggleRow("Show status marks", saved["show_marks"])
        self.hide_done = ToggleRow("Hide done videos by default", saved["hide_done"],
                                   "Downloaded and uploaded videos start hidden; the page's Hide done button still "
                                   "shows them")
        rows_with_dividers(left, [self.show_marks, self.hide_done])
        left.addStretch(1)
        inner.addLayout(left, stretch=1)
        self.preview = MarksPreview()
        inner.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.marks_card.body.addLayout(inner)
        self.marks_card.installEventFilter(self)       # v1.58.0: preview goes under the toggles when the card is narrow
        # Hover download
        self.hover_card = SetCard("Hover download", "Show a download button on a video when the mouse is over it "
                                                    "and download creator videos from the page.")
        self.hover_download = ToggleRow("Show hover download button", saved["hover_download"])
        self.open_control = ToggleRow("Show control on opened video", saved["open_control"],
                                      "Status + download at the top-right of a video you opened")
        rows_with_dividers(self.hover_card.body, [self.hover_download, self.open_control])
        self.quality_combo = QComboBox()
        self.quality_combo.setObjectName("SetCombo")
        self.quality_combo.setFixedHeight(44)
        self.quality_combo.setIconSize(QSize(18, 18))
        for key, text in browser_settings.QUALITIES:
            self.quality_combo.addItem(icon("download", "#171717", 18), f"Download again quality: {text}", key)
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(saved["again_quality"])))
        self.quality_combo.setToolTip("The quality chip's starting value on \"Download again\"")
        chevron_row = QHBoxLayout(self.quality_combo)
        chevron_row.setContentsMargins(0, 0, 14, 0)
        chevron_row.addStretch(1)
        chevron = QLabel()
        chevron.setPixmap(pixmap("chevron-down", "#171717", 18))
        chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        chevron_row.addWidget(chevron)
        self.hover_card.body.addSpacing(4)
        self.hover_card.body.addWidget(self.quality_combo)
        # Drag & upload
        self.drag_card = SetCard("Drag & upload", "Drag a downloaded video from this browser to other apps (Chrome, "
                                                  "Explorer, WhatsApp, Telegram) and it is marked as uploaded.")
        drag_row = QHBoxLayout()
        drag_row.setSpacing(20)
        drag_row.addWidget(DragTile(), alignment=Qt.AlignmentFlag.AlignTop)
        drag_rows = QVBoxLayout()
        drag_rows.setSpacing(0)
        self.drag_uploaded = ToggleRow("Mark as Uploaded when dragged out", saved["drag_uploaded"], badge="NEW")
        self.drag_ask = ToggleRow("Ask before marking", saved["drag_ask"], "Shows a small confirm after the drop")
        rows_with_dividers(drag_rows, [self.drag_uploaded, self.drag_ask])
        drag_row.addLayout(drag_rows, stretch=1)
        self.drag_card.body.addLayout(drag_row)
        # v1.59.0 Channel insights
        self.insights_card = SetCard("Channel insights", "CMP's own analytics on YouTube channel pages: an insights "
                                                         "card under the channel header, an outlier score on every "
                                                         "video and a Details report.")
        self.show_insights = ToggleRow("Show channel insights", saved["show_insights"],
                                       "YouTube channels opened in Creators or My Assets", badge="NEW")
        rows_with_dividers(self.insights_card.body, [self.show_insights])
        self.toggles = {"show_marks": self.show_marks, "hide_done": self.hide_done,
                        "hover_download": self.hover_download, "open_control": self.open_control,
                        "drag_uploaded": self.drag_uploaded, "drag_ask": self.drag_ask,
                        "show_insights": self.show_insights}
        for row in self.toggles.values():
            row.toggle.toggled.connect(lambda _on: self.changed.emit())
        self.quality_combo.currentIndexChanged.connect(lambda _i: self.changed.emit())
        self.columns = _Columns({1: [[self.marks_card, self.hover_card, self.insights_card, self.drag_card]],
                                 2: [[self.marks_card, self.drag_card], [self.hover_card, self.insights_card]]}, {1080: 2}, {2: (8, 5)})
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.columns)

    PREVIEW_SIDE_WIDTH = 760       # design px of the Status marks card below which the preview sits under the toggles

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.marks_card and event.type() == QEvent.Type.Resize:
            self._place_preview(self.marks_card.width())
        return super().eventFilter(obj, event)

    def _place_preview(self, width: int) -> None:
        side = ui_scale.design_width(width) >= self.PREVIEW_SIDE_WIDTH
        direction = QBoxLayout.Direction.LeftToRight if side else QBoxLayout.Direction.TopToBottom
        if self.marks_inner.direction() != direction:
            self.marks_inner.setDirection(direction)

    def values(self) -> dict:
        data = {name: row.toggle.isChecked() for name, row in self.toggles.items()}
        data["again_quality"] = self.quality_combo.currentData() or browser_settings.DEFAULTS["again_quality"]
        return data

    def show_values(self, data: dict) -> None:
        for name, row in self.toggles.items():
            row.toggle.setChecked(bool(data[name]))
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(data["again_quality"])))

    def has_changes(self) -> bool:
        return self.values() != browser_settings.values()

    def save(self) -> None:
        browser_settings.save(self.values())

    def reset_defaults(self) -> None:
        self.show_values(browser_settings.DEFAULTS)

    def reload(self) -> None:
        browser_settings.reload()
        self.show_values(browser_settings.values())


# ====================================================================== Local AI
class LocalAIPanel(QWidget):
    """Settings > Local AI (see module docstring). The GPU / model check runs on a thread (``refresh``)."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsLocalAIPanel")
        from app.widgets.caption_card_ui import _run, _Signals, local_ai_jobs

        self._run = _run
        self.signals = _Signals()
        self.signals.result.connect(self._show)
        self.status = None
        self.free_vram: int | None = None
        self.engine_kind = ""
        self._checking = False
        # GPU
        self.gpu_card = SetCard("Your GPU")
        self.gpu_chip = StatusChip("Checking…", "busy")
        self.gpu_card.header.addWidget(self.gpu_chip, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.gpu_name = _label("Checking your GPU…", "SetBigName", True)
        self.gpu_vram = _label("", "SetCardSub")
        self.gauge = GaugeRing(size=150)
        self.gpu_note = _label("", "SetRowHint", True)
        for widget in (self.gpu_name, self.gpu_vram):
            self.gpu_card.body.addWidget(widget)
        self.gpu_card.body.addSpacing(6)
        self.gpu_card.body.addWidget(self.gauge, alignment=Qt.AlignmentFlag.AlignLeft)
        self.gpu_card.body.addWidget(self.gpu_note)
        # Model
        self.model_card = SetCard("Model")
        self.model_name = _label("", "SetBigName", True)
        self.model_size = _label("", "SetCardSub")
        self.model_state = _label("", "SetStateText")
        self.model_state.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.bar = QProgressBar()
        self.bar.setObjectName("SetProgress")
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        self.progress_label = _label("", "SetRowHint", True)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.download_button = primary_button("Download", "download", "Download the model for this GPU (resumable, "
                                              "checked with SHA-256)", 38)
        self.download_button.clicked.connect(self.start_download)
        self.pause_button = ghost_button("Pause", "pause", "Pause the download (Resume continues where it stopped)", 38)
        self.pause_button.clicked.connect(lambda: self.jobs.pause())
        self.cancel_button = ghost_button("Cancel", "close", "Stop and delete the partial download", 38)
        self.cancel_button.clicked.connect(self.cancel_job)
        self.remove_button = ghost_button("Remove", "trash", "", 38)
        self.remove_button.clicked.connect(self.remove_model)
        for button in (self.download_button, self.pause_button, self.cancel_button, self.remove_button):
            buttons.addWidget(button)
        for widget in (self.model_name, self.model_size, self.model_state, self.bar, self.progress_label):
            self.model_card.body.addWidget(widget)
        self.model_card.body.addLayout(buttons)
        self.model_card.body.addWidget(divider())
        self.model_card.body.addWidget(_label("Model files go here (copy them by hand, or download):", "SetRowHint",
                                              True))
        self.path_label = _label("", "SetPathField")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.path_label.setWordWrap(False)
        self.model_card.body.addWidget(self.path_label)
        path_buttons = QHBoxLayout()
        path_buttons.setSpacing(10)
        self.choose_button = ghost_button("Choose model folder…", "folder",
                                          "Pick a folder that already has the model files", 38)
        self.choose_button.clicked.connect(self.choose_folder)
        self.open_button = ghost_button("Open folder", "external-link", "", 38)
        self.open_button.clicked.connect(self.open_folder)
        self.copy_button = ghost_button("Copy path", "copy", "", 38)
        self.copy_button.clicked.connect(self.copy_path)
        self.path_buttons = QGridLayout()
        self.path_buttons.setHorizontalSpacing(10)
        self.path_buttons.setVerticalSpacing(8)
        self.path_buttons.addWidget(self.choose_button, 0, 0, 1, 2)
        self.path_buttons.addWidget(self.open_button, 1, 0)
        self.path_buttons.addWidget(self.copy_button, 1, 1)
        self.model_card.body.addLayout(self.path_buttons)
        self.folder_message = _label("", "SetRowHint", True)
        self.folder_message.setVisible(False)
        self.model_card.body.addWidget(self.folder_message)
        # Engine
        self.engine_card = SetCard("Engine")
        self.engine_holder = QVBoxLayout()
        self.engine_holder.setSpacing(0)
        self.engine_card.body.addLayout(self.engine_holder)
        self.engine_segment: Segmented | None = None
        self.engine_state = _label("", "SetRowLabel", True)
        self.engine_hint = _label("", "SetRowHint", True)
        self.engine_button = primary_button("Download engine", "download", "", 38)
        self.engine_button.clicked.connect(lambda: self.start_engine(self.engine_kind))
        self.engine_card.body.addWidget(self.engine_state)
        self.engine_card.body.addWidget(self.engine_hint)
        self.engine_card.body.addWidget(self.engine_button, alignment=Qt.AlignmentFlag.AlignLeft)
        # Caption quality
        self.quality_card = SetCard("Caption quality")
        self.repair_row = ToggleRow("Repair missing emoji with DeepSeek", ds.caption_value("local_ai_repair"),
                                    "A Local AI caption without the emoji / format is fixed by DeepSeek (or the "
                                    "External API key)")
        self.warn_row = ToggleRow("Warn when GPU memory is busy", ds.caption_value("vram_warn"),
                                  "NVIDIA: a note in the caption log when another app holds the GPU memory")
        rows_with_dividers(self.quality_card.body, [self.repair_row, self.warn_row])
        for row in (self.repair_row, self.warn_row):
            row.toggle.toggled.connect(lambda _on: self.changed.emit())
        self.check_button = ghost_button("Check again", "refresh", "Check the GPU, model and engine again", 38)
        self.check_button.clicked.connect(lambda: self.refresh(fresh=True))
        self.gpu_card.body.addWidget(self.check_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.columns = _Columns({1: [[self.gpu_card, self.model_card, self.engine_card, self.quality_card]],
                                 2: [[self.gpu_card, self.engine_card], [self.model_card, self.quality_card]],
                                 3: [[self.gpu_card], [self.model_card, self.engine_card], [self.quality_card]]},
                                {900: 2, 1400: 3})
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.columns)
        self.jobs = local_ai_jobs()
        self.jobs.changed.connect(self._update)
        self.jobs.progressed.connect(self._update_progress)
        self.jobs.finished.connect(self._job_finished)
        self._update()

    # ------------------------------------------------------------ bottom-bar contract (Caption quality is staged)
    def values(self) -> dict:
        return {"local_ai_repair": self.repair_row.toggle.isChecked(), "vram_warn": self.warn_row.toggle.isChecked()}

    def has_changes(self) -> bool:
        return self.values() != {name: ds.caption_value(name) for name in ("local_ai_repair", "vram_warn")}

    def save(self) -> None:
        for name, value in self.values().items():
            ds.set_caption_value(name, value)

    def reset_defaults(self) -> None:
        self.repair_row.toggle.setChecked(True)
        self.warn_row.toggle.setChecked(True)

    def reload(self) -> None:
        self.repair_row.toggle.setChecked(ds.caption_value("local_ai_repair"))
        self.warn_row.toggle.setChecked(ds.caption_value("vram_warn"))
        self.refresh()

    # ------------------------------------------------------------ status
    def folder(self) -> str:
        from app.services import local_ai

        return local_ai.models_dir(ds.caption_value("local_ai_dir"))

    def tier(self):
        from app.services import local_ai

        tier = local_ai.tier_by_key(getattr(self.status, "tier_key", "") or "")
        return tier or local_ai.CATALOG[0]

    def refresh(self, fresh: bool = False) -> None:
        if self._checking:
            return
        self._checking = True
        self.gpu_chip.set("Checking…", "busy")
        saved = ds.caption_value("local_ai_dir")

        def work():
            from app.services import local_ai

            current = local_ai.status(saved, local_ai.check_hardware(fresh=fresh))
            free = local_ai.nvidia_free_bytes() if current.vendor == "nvidia" else None
            return current, free

        self._run(self.signals, "status", work)

    def _show(self, _what: str, payload) -> None:
        self._checking = False
        if isinstance(payload, Exception):
            self.gpu_chip.set("Check failed", "bad")
            self.gpu_note.setText(str(payload)[:160])
            return
        self.status, self.free_vram = payload
        self._update()

    # ------------------------------------------------------------ state -> widgets
    def _gpu(self):
        from app.services import local_ai

        try:
            return local_ai.check_hardware().gpu
        except Exception:  # noqa: BLE001
            return None

    def _update(self) -> None:
        from app.services import local_ai

        status, jobs = self.status, self.jobs
        folder = getattr(status, "folder", "") or self.folder()
        tier = self.tier()
        vendor = getattr(status, "vendor", "")
        gpu = self._gpu() if status is not None else None
        supported = status is not None and status.state != "unsupported"
        installed = status is not None and status.state in ("ready", "runtime_missing")
        running = jobs.busy
        # GPU card
        if status is None:
            self.gpu_name.setText("Checking your GPU…")
            self.gpu_vram.setText("")
            self.gauge.set_value(0, "…", "checking")
            self.gpu_note.setText("")
        else:
            total = gpu.vram_bytes if gpu is not None else 0
            self.gpu_name.setText(gpu.name if gpu is not None else "No GPU found")
            self.gpu_vram.setText(f"{round(total / 1024 ** 3)} GB VRAM" if total else "")
            need = local_ai.vram_needed(tier)
            if self.free_vram is not None and total:
                self.gauge.set_value(self.free_vram / total, f"{self.free_vram / 1024 ** 3:.1f} GB", "free")
                self.gpu_note.setText(f"The model needs about {need / 1024 ** 3:.1f} GB while it runs.")
            elif total:
                self.gauge.set_value(1.0, f"{round(total / 1024 ** 3)} GB", "total VRAM")
                self.gpu_note.setText("Free GPU memory can be read on NVIDIA GPUs only (nvidia-smi). "
                                      + ("This GPU runs the model with the Vulkan engine." if supported else ""))
            else:
                self.gauge.set_value(0, "—", "no GPU")
                self.gpu_note.setText("")
            if not supported:
                self.gpu_chip.set("Not supported", "bad")
                self.gpu_note.setText("Local AI needs a GPU with 8 GB+ VRAM. Captions use DeepSeek / Gemini instead.")
            elif running:
                self.gpu_chip.set("Busy", "warn")
            elif vendor == "nvidia" and self.free_vram is not None and self.free_vram < need:
                self.gpu_chip.set("Busy", "warn")
                self.gpu_note.setText(f"GPU memory is busy: {self.free_vram / 1024 ** 3:.1f} GB free, the model needs "
                                      f"about {need / 1024 ** 3:.1f} GB. Close games or other AI apps.")
            elif status.state == "ready":
                self.gpu_chip.set("Ready", "ok")
            else:
                self.gpu_chip.set("Setup needed", "muted")
        # Model card
        self.model_name.setText(tier.title.replace(" (", " · ").rstrip(")"))
        self.model_size.setText(f"{local_ai.fmt_gb(tier.size)} · {tier.note}")
        resumable = jobs.state in ("paused", "error") and jobs.paused_kind == "model" and jobs.done > 0
        if status is None:
            state = "Checking…"
        elif not supported:
            state = "Not available on this GPU"
        elif running and jobs.kind == "model":
            state = "Downloading…"
        elif jobs.state == "paused" and jobs.paused_kind == "model":
            state = "Paused"
        elif installed:
            state = "Installed"
        else:
            state = "Not installed"
        self.model_state.setText(state)
        self.download_button.setText(f"  Resume · {local_ai.fmt_gb(tier.size)}" if resumable else
                                     f"  Download · {local_ai.fmt_gb(tier.size)}")
        self.download_button.setVisible(supported and not installed and not running)
        self.pause_button.setVisible(running and jobs.kind == "model")
        self.cancel_button.setVisible((running and jobs.kind == "model") or
                                      (jobs.state == "paused" and jobs.paused_kind == "model"))
        custom = self._custom_folder()
        self.remove_button.setText("  Use default folder" if custom else "  Remove")
        self.remove_button.setToolTip("Stop using this model folder (its files stay where they are)" if custom else
                                      "Delete the downloaded model from CMP's models folder")
        self.remove_button.setVisible(not running and (custom or installed or resumable))
        self.bar.setVisible(installed or running or jobs.state in ("paused", "error") and jobs.paused_kind == "model")
        if installed and not running:
            self.bar.setValue(1000)
        expected = local_ai.expected_model_dir(folder, tier)
        self.path_label.setText(expected)
        self.path_label.setToolTip(expected + "\n" + "\n".join(f.name for f in tier.files))
        for button in (self.choose_button, self.open_button, self.copy_button):
            button.setEnabled(True)
        self.choose_button.setVisible(not running)
        # Engine card
        kinds = ("cuda", "vulkan") if vendor == "nvidia" else ("vulkan",)
        if self.engine_segment is None or tuple(self.engine_segment.buttons) != kinds:
            if self.engine_segment is not None:
                self.engine_holder.removeWidget(self.engine_segment)
                self.engine_segment.deleteLater()
            labels = {"cuda": "CUDA", "vulkan": "Vulkan"}
            preferred = "cuda" if vendor == "nvidia" else "vulkan"
            self.engine_kind = self.engine_kind if self.engine_kind in kinds else preferred
            self.engine_segment = Segmented([(k, labels[k]) for k in kinds], self.engine_kind, height=44)
            self.engine_segment.changed.connect(self._engine_picked)
            self.engine_holder.addWidget(self.engine_segment)
        kind = self.engine_kind or kinds[0]
        pack = local_ai.ENGINES[kind]
        own = local_ai.engine_installed(folder, kind)
        engine_path = getattr(status, "engine", "") or ""
        found_elsewhere = (not own and engine_path and (os.sep + kind + os.sep) in engine_path.lower()
                           and os.path.isfile(engine_path))
        if own:
            text = f"Build {local_ai.LLAMA_BUILD} · Installed"
        elif found_elsewhere:
            text = f"Installed · using {engine_path}"
        else:
            text = f"Build {local_ai.LLAMA_BUILD} · Not installed"
        self.engine_state.setText(text)
        self.engine_hint.setText(pack.note + ("" if vendor == "nvidia" else " · CUDA needs an NVIDIA GPU"))
        engine_running = running and jobs.kind == kind
        self.engine_button.setText(f"  {'Downloading…' if engine_running else 'Download engine'} · "
                                   f"{_size(pack.size)}")
        self.engine_button.setVisible(supported and not own and not found_elsewhere and (not running or engine_running))
        self.engine_button.setEnabled(not running)
        self._update_progress()

    def _custom_folder(self) -> bool:
        from app.services import local_ai

        saved = ds.caption_value("local_ai_dir")
        return bool(saved) and os.path.normcase(os.path.normpath(saved)) != os.path.normcase(
            os.path.normpath(local_ai.default_models_dir()))

    def _engine_picked(self, kind: str) -> None:
        self.engine_kind = kind
        self._update()

    def _update_progress(self) -> None:
        from app.services import local_ai

        jobs = self.jobs
        if jobs.total and (jobs.busy or jobs.state in ("paused", "error")):
            self.bar.setValue(int(1000 * min(jobs.done, jobs.total) / jobs.total))
        verb = {"cuda": "CUDA engine", "vulkan": "Vulkan engine", "import": "Copying"}.get(jobs.kind, "Downloading")
        if jobs.busy:
            text = local_ai.progress_text(jobs.done, jobs.total, jobs.speed, verb) if jobs.done else f"{verb}: starting…"
        elif jobs.state == "paused":
            text = f"Paused · {local_ai.fmt_gb(jobs.done)} / {local_ai.fmt_gb(jobs.total)}"
        elif jobs.state == "error":
            text = jobs.message
        else:
            text = ""
        self.progress_label.setText(text)
        self.progress_label.setVisible(bool(text))

    def _job_finished(self, _kind: str, status: str, _message: str) -> None:
        if status in ("ok", "cancelled"):
            self.refresh(fresh=False)

    # ------------------------------------------------------------ actions
    def start_download(self) -> None:
        if self.status is not None and self.status.state != "unsupported":
            self.jobs.start("model", self.folder(), tier=self.tier())

    def start_engine(self, kind: str) -> None:
        if kind:
            self.jobs.start(kind, self.folder())

    def cancel_job(self) -> None:
        self.jobs.cancel(self.folder(), self.tier())

    def remove_model(self) -> None:
        from app.services import local_ai

        if self.jobs.busy:
            return
        if self._custom_folder():
            ds.set_caption_value("local_ai_dir", "")
            self._folder_note("Using CMP's own models folder again. The other folder was not changed.")
            self.refresh()
            return
        tier = self.tier()
        answer = QMessageBox.question(self, "Remove AI model",
                                      f"Delete {tier.title} ({local_ai.fmt_gb(tier.size)}) from\n{self.folder()}?\n"
                                      "You can download it again later.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.jobs.state == "paused":
            self.jobs.cancel(self.folder(), tier)
        local_ai.delete_tier(self.folder(), tier)
        local_ai.delete_partial(self.folder(), tier)
        self.refresh()

    def choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose the folder with the model files", self.folder())
        if path:
            self.use_folder(path)

    def use_folder(self, path: str) -> bool:
        from app.services import local_ai

        folder, why = local_ai.choose_model_folder(path)
        if not folder:
            self._folder_note(why, error=True)
            return False
        ds.set_caption_value("local_ai_dir", folder)
        self._folder_note(f"Using the model in {folder}")
        self.refresh()
        return True

    def _folder_note(self, text: str, error: bool = False) -> None:
        self.folder_message.setText(text)
        self.folder_message.setProperty("error", error)
        self.folder_message.style().unpolish(self.folder_message)
        self.folder_message.style().polish(self.folder_message)
        self.folder_message.setVisible(bool(text))

    def open_folder(self) -> None:
        path = self.path_label.text()
        target = path if os.path.isdir(path) else self.folder()
        os.makedirs(target, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def copy_path(self) -> None:
        QGuiApplication.clipboard().setText(self.path_label.text())
        self.copy_button.setText("  Copied")
        QTimer.singleShot(1500, lambda: self.copy_button.setText("  Copy path"))

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        if self.status is None:
            self.refresh()


def _size(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"

