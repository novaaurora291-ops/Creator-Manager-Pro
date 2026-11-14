from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QLineEdit, QStyle, QStyleOptionButton, QVBoxLayout, QWidget

from app.data.sample_data import AUDIO_NON_VOICE_OVER, AUDIO_TYPES, AUDIO_VOICE_OVER, HAIR_NICHES


class AccentCheckBox(QCheckBox):
    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        indicator = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#263314"), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        left = QPointF(indicator.left() + indicator.width() * 0.23, indicator.top() + indicator.height() * 0.53)
        middle = QPointF(indicator.left() + indicator.width() * 0.43, indicator.top() + indicator.height() * 0.72)
        right = QPointF(indicator.left() + indicator.width() * 0.78, indicator.top() + indicator.height() * 0.28)
        painter.drawLine(left, middle)
        painter.drawLine(middle, right)
        painter.end()


class SubNicheSelector(QWidget):
    changed = Signal()

    def __init__(self, searchable: bool = True, columns: int = 2, parent: QWidget | None = None):
        super().__init__(parent)
        self.columns = columns
        self._main_niche = ""
        self._selected: set[str] = set()
        self._counts: dict[str, int] = {}
        self.checkboxes: dict[str, QCheckBox] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        self.search = QLineEdit()
        self.search.setObjectName("SubNicheSearch")
        self.search.setPlaceholderText("Search sub-niches...")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(34)
        self.search.setVisible(searchable)
        self.search.textChanged.connect(self._reflow)
        layout.addWidget(self.search)

        self.options = QWidget()
        self.grid = QGridLayout(self.options)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(7)
        layout.addWidget(self.options)
        self.empty_label = QLabel()
        self.empty_label.setObjectName("MutedText")
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)

    def _names(self) -> list[str]:
        if self._main_niche == "All":
            return [name for names in HAIR_NICHES.values() for name in names]
        return list(HAIR_NICHES.get(self._main_niche, ()))

    def set_main_niche(self, niche: str) -> None:
        if niche == self._main_niche and self.checkboxes:
            return
        self._main_niche = niche
        self._selected.clear()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._rebuild()
        self.changed.emit()

    def set_counts(self, counts: dict[str, int]) -> None:
        self._counts = dict(counts)
        for name, checkbox in self.checkboxes.items():
            checkbox.setText(self._label(name))

    def _label(self, name: str) -> str:
        label = f"{name} ({self._counts[name]})" if name in self._counts else name
        return label.replace("&", "&&")

    def _rebuild(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.checkboxes = {}
        names = self._names()
        for name in names:
            checkbox = AccentCheckBox(self._label(name))
            checkbox.setObjectName("FilterCheckBox")
            checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
            checkbox.setChecked(name in self._selected)
            checkbox.toggled.connect(lambda checked, value=name: self._toggle(value, checked))
            self.checkboxes[name] = checkbox
        self.search.setEnabled(bool(names))
        self._reflow()

    def _reflow(self) -> None:
        while self.grid.count():
            self.grid.takeAt(0)
        query = self.search.text().strip().lower()
        visible = [name for name in self._names() if not query or query in name.lower()]
        for name, checkbox in self.checkboxes.items():
            checkbox.setVisible(name in visible)
        for index, name in enumerate(visible):
            self.grid.addWidget(self.checkboxes[name], *divmod(index, self.columns))
        for column in range(self.columns):
            self.grid.setColumnStretch(column, 1)
        names = self._names()
        self.empty_label.setVisible(not visible)
        if not names:
            self.empty_label.setText("No sub-niches for this category.")
        elif not visible:
            self.empty_label.setText("No sub-niches match your search.")
        self.options.updateGeometry()

    def _toggle(self, name: str, checked: bool) -> None:
        if checked:
            self._selected.add(name)
        else:
            self._selected.discard(name)
        self.changed.emit()

    def set_sub_niches(self, values: tuple[str, ...] | list[str]) -> None:
        allowed = set(self._names())
        self._selected = {value for value in values if value in allowed}
        for name, checkbox in self.checkboxes.items():
            checkbox.blockSignals(True)
            checkbox.setChecked(name in self._selected)
            checkbox.blockSignals(False)

    def sub_niches(self) -> tuple[str, ...]:
        return tuple(name for name in self._names() if name in self._selected)


class AudioTypeSelector(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        self.voice_over = AccentCheckBox("Voice-over Creator")
        self.non_voice_over = AccentCheckBox("Non Voice-over / Aesthetic")
        for checkbox in (self.voice_over, self.non_voice_over):
            checkbox.setObjectName("FilterCheckBox")
            checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(checkbox)

    def audio_types(self) -> tuple[str, ...]:
        selected = []
        if self.voice_over.isChecked():
            selected.append(AUDIO_VOICE_OVER)
        if self.non_voice_over.isChecked():
            selected.append(AUDIO_NON_VOICE_OVER)
        return tuple(value for value in AUDIO_TYPES if value in selected)

    def set_audio_types(self, values: tuple[str, ...] | list[str]) -> None:
        self.voice_over.setChecked(AUDIO_VOICE_OVER in values)
        self.non_voice_over.setChecked(AUDIO_NON_VOICE_OVER in values)
