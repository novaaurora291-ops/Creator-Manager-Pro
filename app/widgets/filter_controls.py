"""Filter Creators panel building blocks (owner's mockup): icon checkboxes and the searchable sub-niche list.

``IconCheck``     [ ] (icon) Text      - a lime theme checkbox + monochrome Lucide icon + label; a click anywhere on
                                         the row toggles it. Long labels wrap (``wrap=True``) or elide with a tooltip.
``SubNicheList``  search box + two-column scrollable list of ``IconCheck`` rows "Name (N)" for the DB taxonomy's
                  sub-niches (``app.data.niche_taxonomy``). ``set_main_niche`` limits the list to one niche's sub-niches
                  and unticks sub-niches of other niches; the search filters the visible rows live and keeps ticks.

Icons are drawn at the widget's device pixel ratio (``app.resources.lucide_icons``) and refreshed when the window
moves to a screen with another scale. Styles: ``app/styles/theme.qss`` (``FilterCheckBox`` / ``FilterCheckText`` /
``SubNicheScroll``).
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.resources import lucide_icons
from app.widgets.niche_fields import AccentCheckBox

ICON_COLOR = "#171717"


class IconCheck(QWidget):
    toggled = Signal(bool)

    def __init__(self, text: str, icon_name: str, icon_size: int = 18, wrap: bool = False,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("FilterIconCheck")
        self.icon_name = icon_name
        self.icon_size = icon_size
        self.wrap = wrap
        self._text = text
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)
        self.checkbox = AccentCheckBox()
        self.checkbox.setObjectName("FilterCheckBox")
        self.checkbox.setProperty("boxOnly", True)
        self.checkbox.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.checkbox.toggled.connect(self.toggled.emit)
        layout.addWidget(self.checkbox, 0, Qt.AlignmentFlag.AlignVCenter)
        self.icon_label = QLabel()
        self.icon_label.setObjectName("FilterCheckIcon")
        self.icon_label.setFixedSize(icon_size, icon_size)
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.label = QLabel()
        self.label.setObjectName("FilterCheckText")
        self.label.setWordWrap(wrap)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored if not wrap else QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Preferred)
        self.label.setMinimumWidth(20)
        layout.addWidget(self.label, 1)
        self._refresh_icon()
        self._refresh_text()

    # ------------------------------------------------------------- QCheckBox-like API
    def isChecked(self) -> bool:  # noqa: N802 - Qt name
        return self.checkbox.isChecked()

    def setChecked(self, checked: bool) -> None:  # noqa: N802 - Qt name
        self.checkbox.setChecked(checked)

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:  # noqa: N802 - Qt name
        self._text = text
        self._refresh_text()

    def click(self) -> None:
        self.checkbox.toggle()

    # ------------------------------------------------------------- look
    def _refresh_icon(self) -> None:
        self.icon_label.setPixmap(lucide_icons.pixmap(self.icon_name, ICON_COLOR, self.icon_size,
                                                      self.devicePixelRatioF()))

    def _refresh_text(self) -> None:
        if self.wrap:
            self.label.setText(self._text)
            self.setToolTip("")
            return
        width = max(10, self.label.width())
        shown = self.label.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, width)
        self.label.setText(shown)
        self.setToolTip(self._text if shown != self._text else "")

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        hint = super().sizeHint()
        if not self.wrap:
            text = self.label.fontMetrics().horizontalAdvance(self._text)
            hint.setWidth(min(hint.width(), 16 + 8 + self.icon_size + 8 + text))
        return hint

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt name
        return QSize(16 + 8 + self.icon_size + 8 + 24, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._refresh_text()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        self._refresh_icon()
        self._refresh_text()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().changeEvent(event)
        if event.type() in (QEvent.Type.ScreenChangeInternal, QEvent.Type.DevicePixelRatioChange):
            self._refresh_icon()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.checkbox.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)


@dataclass(frozen=True)
class SubNicheEntry:
    key: str        # sub-niche slug, or "raw:<text>" for a stored sub-niche no taxonomy entry covers
    name: str
    icon: str
    parent: str     # main niche slug ("" for raw entries)


class SubNicheList(QWidget):
    changed = Signal()

    ROW_SPACING = 2

    def __init__(self, columns: int = 2, parent: QWidget | None = None):
        super().__init__(parent)
        self.columns = columns
        self.entries: list[SubNicheEntry] = []
        self.items: dict[str, IconCheck] = {}
        self._counts: dict[str, int] = {}
        self._selected: set[str] = set()
        self._main = "All"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        self.search = QLineEdit()
        self.search.setObjectName("SubNicheSearch")
        self.search.setPlaceholderText("Search sub-niches...")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(34)
        self.search.textChanged.connect(self._reflow)
        layout.addWidget(self.search)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("SubNicheScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(150)
        self.options = QWidget()
        self.options.setObjectName("SubNicheOptions")
        self.grid = QGridLayout(self.options)
        self.grid.setContentsMargins(0, 0, 6, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(self.ROW_SPACING)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.options)
        layout.addWidget(self.scroll, 1)
        self.empty_label = QLabel()
        self.empty_label.setObjectName("MutedText")
        self.empty_label.setWordWrap(True)
        self.empty_label.hide()
        layout.addWidget(self.empty_label)

    # ------------------------------------------------------------- data
    def set_entries(self, entries: list[SubNicheEntry]) -> None:
        if [entry.key for entry in entries] == [entry.key for entry in self.entries]:
            self.entries = list(entries)
            return
        for item in self.items.values():
            item.setParent(None)
            item.deleteLater()
        self.entries = list(entries)
        self.items = {}
        for entry in self.entries:
            item = IconCheck(self._label(entry), entry.icon, 18)
            # v1.42.4: parent it now - _reflow() shows items before the grid adopts them, and a parentless
            # setVisible(True) flashed a tiny top-level window per sub-niche on launch
            item.setParent(self.options)
            item.setObjectName("SubNicheItem")
            item.setChecked(entry.key in self._selected)
            item.toggled.connect(lambda checked, key=entry.key: self._toggle(key, checked))
            self.items[entry.key] = item
        self._selected &= set(self.items)
        self._reflow()

    def set_counts(self, counts: dict[str, int]) -> None:
        self._counts = dict(counts)
        for entry in self.entries:
            self.items[entry.key].setText(self._label(entry))

    def count_for(self, key: str) -> int:
        return self._counts.get(key, 0)

    def _label(self, entry: SubNicheEntry) -> str:
        return f"{entry.name} ({self._counts.get(entry.key, 0)})"

    def allowed_keys(self) -> list[str]:
        """Sub-niches of the selected main niche (every sub-niche for "All")."""
        if self._main == "All":
            return [entry.key for entry in self.entries]
        return [entry.key for entry in self.entries if entry.parent == self._main]

    def visible_keys(self) -> list[str]:
        query = self.search.text().strip().casefold()
        names = {entry.key: entry.name for entry in self.entries}
        return [key for key in self.allowed_keys() if not query or query in names[key].casefold()]

    def main_niche(self) -> str:
        return self._main

    def set_main_niche(self, niche: str) -> None:
        """Show only this niche's sub-niches ("All" = every one) and untick sub-niches that do not belong to it."""
        self._main = niche or "All"
        allowed = set(self.allowed_keys())
        dropped = self._selected - allowed
        if dropped:
            self._selected &= allowed
            for key in dropped:
                item = self.items[key]
                item.checkbox.blockSignals(True)
                item.setChecked(False)
                item.checkbox.blockSignals(False)
        self._reflow()
        if dropped:
            self.changed.emit()

    def checked(self) -> tuple[str, ...]:
        return tuple(entry.key for entry in self.entries if entry.key in self._selected)

    def set_checked(self, keys) -> None:
        allowed = set(self.allowed_keys())
        self._selected = {key for key in keys if key in allowed}
        for key, item in self.items.items():
            item.checkbox.blockSignals(True)
            item.setChecked(key in self._selected)
            item.checkbox.blockSignals(False)

    def _toggle(self, key: str, checked: bool) -> None:
        if checked:
            self._selected.add(key)
        else:
            self._selected.discard(key)
        self.changed.emit()

    # ------------------------------------------------------------- layout
    def _reflow(self) -> None:
        while self.grid.count():
            self.grid.takeAt(0)
        visible = self.visible_keys()
        shown = set(visible)
        for key, item in self.items.items():
            item.setVisible(key in shown)
        for index, key in enumerate(visible):
            self.grid.addWidget(self.items[key], *divmod(index, self.columns))
        for column in range(self.columns):
            self.grid.setColumnStretch(column, 1)
        self.empty_label.setVisible(not visible)
        if not self.allowed_keys():
            self.empty_label.setText("No sub-niches for this niche.")
        elif not visible:
            self.empty_label.setText("No sub-niches match your search.")
        self.search.setEnabled(bool(self.allowed_keys()))
        self.options.adjustSize()
        self.scroll.verticalScrollBar().setValue(0)
