from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import (
    CREATOR_PLATFORMS,
    CREATOR_STATUSES,
    HAIR_NICHES,
    Creator,
)
from app.resources.icons import icon
from app.widgets.niche_fields import AccentCheckBox, AudioTypeSelector, SubNicheSelector


@dataclass(frozen=True)
class AdvancedFilterState:
    statuses: tuple[str, ...] = ()
    main_niche: str = "All"
    sub_niches: tuple[str, ...] = ()
    audio_types: tuple[str, ...] = ()
    country: str = "All"
    platform: str = "All"
    favorites_only: bool = False

    def is_active(self) -> bool:
        return self != AdvancedFilterState()


class AdvancedFilterPanel(QFrame):
    applied = Signal(object)
    closed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("AdvancedFilterPanel")
        self._closing = False
        self._target_geometry = QRect()
        self.setMinimumWidth(280)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(-4, 5)
        shadow.setColor(QColor(37, 45, 25, 52))
        self.setGraphicsEffect(shadow)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())

        self.scroll = QScrollArea()
        self.scroll.setObjectName("FilterPanelScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("FilterPanelContent")
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(18, 15, 18, 18)
        self.content_layout.setSpacing(14)

        self.status_checkboxes: dict[str, QCheckBox] = {}
        status_widget = QWidget()
        status_layout = QGridLayout(status_widget)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setHorizontalSpacing(7)
        for index, status in enumerate(CREATOR_STATUSES):
            checkbox = self._checkbox(status)
            self.status_checkboxes[status] = checkbox
            status_layout.addWidget(checkbox, 0, index)
        self._add_section("Creator Status", status_widget)

        self.main_niche = QComboBox()
        self.main_niche.setObjectName("FilterComboBox")
        self.main_niche.addItems(["All Niches", *HAIR_NICHES])
        self.main_niche.setMinimumHeight(37)
        self._add_section("Main Niche", self.main_niche)

        self.sub_niches = SubNicheSelector(searchable=True)
        self._add_section("Sub-Niches", self.sub_niches)
        self.main_niche.currentTextChanged.connect(self._main_niche_changed)

        self.audio = AudioTypeSelector()
        self._add_section("Audio Type", self.audio)

        self.country = QComboBox()
        self.country.setObjectName("FilterComboBox")
        self.country.setMinimumHeight(37)
        self._add_section("Country", self.country)

        self.platform = QComboBox()
        self.platform.setObjectName("FilterComboBox")
        self.platform.setMinimumHeight(37)
        self._add_section("Platform", self.platform)

        self.favorites = self._checkbox("Favorite Creators Only")
        self._add_section("Favorites", self.favorites)
        self.content_layout.addStretch()
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, stretch=1)
        outer.addWidget(self._build_footer())

        self.animation = QPropertyAnimation(self, b"geometry", self)
        self.animation.setDuration(260)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.finished.connect(self._animation_finished)
        QApplication.instance().installEventFilter(self)
        self.hide()

    def eventFilter(self, watched, event) -> bool:
        if (
            self.isVisible()
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
            and QApplication.activeModalWidget() is None
            and QApplication.activePopupWidget() is None
        ):
            self.close_panel()
            return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _checkbox(text: str) -> QCheckBox:
        checkbox = AccentCheckBox(text)
        checkbox.setObjectName("FilterCheckBox")
        checkbox.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return checkbox

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("FilterPanelHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(18, 14, 12, 13)
        title = QLabel("Filter Creators")
        title.setObjectName("FilterPanelTitle")
        layout.addWidget(title)
        layout.addStretch()
        close = QToolButton()
        close.setObjectName("FilterPanelClose")
        close.setIcon(icon("close", size=18))
        close.setToolTip("Close filters (Escape)")
        close.setFixedSize(32, 32)
        close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close.clicked.connect(self.close_panel)
        layout.addWidget(close)
        return header

    def _build_footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("FilterPanelFooter")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(18, 12, 18, 14)
        layout.setSpacing(10)
        reset = QPushButton("Reset Filters")
        reset.setObjectName("SecondaryButton")
        reset.setFixedHeight(38)
        reset.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset.clicked.connect(self.reset_draft)
        layout.addWidget(reset, stretch=1)
        apply = QPushButton("Apply Filters")
        apply.setObjectName("PrimaryButton")
        apply.setFixedHeight(38)
        apply.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        apply.clicked.connect(self._apply)
        layout.addWidget(apply, stretch=1)
        return footer

    def _add_section(self, title: str, widget: QWidget) -> None:
        label = QLabel(title)
        label.setObjectName("FilterSectionTitle")
        self.content_layout.addWidget(label)
        self.content_layout.addWidget(widget)

    def _main_niche_changed(self, niche: str) -> None:
        value = "All" if niche == "All Niches" else niche
        self.sub_niches.set_main_niche(value)

    def update_creators(self, creators: list[Creator]) -> None:
        for status, checkbox in self.status_checkboxes.items():
            count = sum(creator.status == status for creator in creators)
            checkbox.setText(f"{status} ({count})")
        sub_niche_counts = {
            name: sum(name in creator.sub_niches for creator in creators)
            for names in HAIR_NICHES.values()
            for name in names
        }
        self.sub_niches.set_counts(sub_niche_counts)
        self._set_available_values(
            self.country,
            "All Countries",
            sorted({creator.country for creator in creators}),
        )
        platforms = [value for value in CREATOR_PLATFORMS if any(creator.platform == value for creator in creators)]
        self._set_available_values(self.platform, "All Platforms", platforms)

    @staticmethod
    def _set_available_values(combo: QComboBox, all_label: str, values: list[str]) -> None:
        selected = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        combo.addItems([all_label, *values])
        index = combo.findText(selected)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def set_state(self, state: AdvancedFilterState) -> None:
        for status, checkbox in self.status_checkboxes.items():
            checkbox.setChecked(status in state.statuses)
        self.main_niche.setCurrentText("All Niches" if state.main_niche == "All" else state.main_niche)
        self._main_niche_changed(self.main_niche.currentText())
        self.sub_niches.set_sub_niches(state.sub_niches)
        self.audio.set_audio_types(state.audio_types)
        self.country.setCurrentText(state.country if state.country != "All" else "All Countries")
        self.platform.setCurrentText(state.platform if state.platform != "All" else "All Platforms")
        self.favorites.setChecked(state.favorites_only)

    def state(self) -> AdvancedFilterState:
        return AdvancedFilterState(
            statuses=tuple(status for status, checkbox in self.status_checkboxes.items() if checkbox.isChecked()),
            main_niche="All" if self.main_niche.currentText() == "All Niches" else self.main_niche.currentText(),
            sub_niches=self.sub_niches.sub_niches(),
            audio_types=self.audio.audio_types(),
            country="All" if self.country.currentText() in ("", "All Countries") else self.country.currentText(),
            platform="All" if self.platform.currentText() in ("", "All Platforms") else self.platform.currentText(),
            favorites_only=self.favorites.isChecked(),
        )

    def reset_draft(self) -> None:
        self.set_state(AdvancedFilterState())
        self.scroll.verticalScrollBar().setValue(0)

    def _apply(self) -> None:
        self.applied.emit(self.state())
        self.close_panel()

    def open_panel(self, state: AdvancedFilterState, creators: list[Creator]) -> None:
        self.animation.stop()
        self._closing = False
        self.update_creators(creators)
        self.set_state(state)
        self.scroll.verticalScrollBar().setValue(0)
        target = self._geometry_for_host()
        self._target_geometry = target
        self.setGeometry(target.x() + target.width() + 18, target.y(), target.width(), target.height())
        self.show()
        self.raise_()
        self.animation.setStartValue(self.geometry())
        self.animation.setEndValue(target)
        self.animation.start()
        self.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def close_panel(self) -> None:
        if not self.isVisible():
            return
        self.animation.stop()
        self._closing = True
        current = self.geometry()
        self.animation.setStartValue(current)
        self.animation.setEndValue(QRect(current.x() + current.width() + 18, current.y(), current.width(), current.height()))
        self.animation.start()

    def _animation_finished(self) -> None:
        if self._closing:
            self.hide()
            self.closed.emit()

    def sync_geometry(self) -> None:
        if not self.isVisible():
            return
        self.animation.stop()
        self._closing = False
        self.setGeometry(self._geometry_for_host())
        self.raise_()

    def _geometry_for_host(self) -> QRect:
        available_width = self.parentWidget().width()
        width = min(390, max(350, int(available_width * 0.32)))
        width = min(width, max(280, available_width - 24))
        height = max(220, self.parentWidget().height() - 24)
        return QRect(available_width - width - 12, 12, width, height)
