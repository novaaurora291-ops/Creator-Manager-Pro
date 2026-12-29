"""Creators "Filter Creators" side panel (v1.29 layout = owner's mockup ``image-642123c8fb15``).

    Creator Status   [ ] Active (N)  [ ] Paused (N)  [ ] Pending (N)
    Audio Type       [ ] (mic) Voice-over Creator  | [ ] (music) Non Voice-over / Aesthetic
    Country | Platform        (globe) All Countries v | (layers) All Platforms v
    Favorites | Main Niche    [ ] (star) Favorite Creators Only | (tag) All Niches v   <- 10 DB niches with icons
    Sub-Niches       [Search sub-niches...]  + two-column scrollable list: [ ] (icon) Name (N)
                                  Reset Filters | Apply Filters

Main niches / sub-niches / icons come from the DB taxonomy (``app.data.niche_taxonomy``), creators are matched with
its mapping (``matches_main_niche`` / ``record_sub_slugs``), counts are live creator counts. ``AdvancedFilterState``
keeps ``main_niche`` = "All" / niche slug / unmatched stored niche text and ``sub_niches`` = sub-niche slugs
(``raw:<text>`` for stored sub-niches no taxonomy entry covers).
"""

from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QPropertyAnimation, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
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

from app import theme
from app import ui_scale
from app.data import niche_taxonomy
from app.data.sample_data import (
    AUDIO_NON_VOICE_OVER,
    AUDIO_TYPES,
    AUDIO_VOICE_OVER,
    CREATOR_PLATFORMS,
    CREATOR_STATUSES,
    Creator,
)
from app.resources import lucide_icons
from app.resources.icons import icon, value_icon
from app.widgets import popup_position
from app.widgets.filter_controls import IconCheck, SubNicheEntry, SubNicheList
from app.widgets.niche_fields import AccentCheckBox

RAW_PREFIX = "raw:"   # sub-niche filter key of a stored sub-niche text no taxonomy entry covers


def sub_niche_counts(creators) -> dict[str, int]:
    """Live creator count per sub-niche key (DB slug; "raw:<text>" for unmatched stored sub-niches)."""
    counts: dict[str, int] = {}
    for creator in creators:
        keys = set(niche_taxonomy.record_sub_slugs(creator))
        keys |= {RAW_PREFIX + text for text in creator.sub_niches
                 if text and niche_taxonomy.resolve_sub_slug(text) is None}
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
    return counts


def creator_has_sub_niche(creator, keys) -> bool:
    """OR over the ticked sub-niches (slugs / raw texts)."""
    if not keys:
        return True
    slugs = set(niche_taxonomy.record_sub_slugs(creator))
    for key in keys:
        if key.startswith(RAW_PREFIX):
            if key[len(RAW_PREFIX):] in creator.sub_niches:
                return True
        elif key in slugs:
            return True
    return False


def filter_label(group: str, value: str) -> str:
    """Chip text for a main niche slug / sub-niche key."""
    if group == "main_niche":
        found = niche_taxonomy.group_by_slug(value)
        return found.label if found else value
    if group == "sub_niches":
        if value.startswith(RAW_PREFIX):
            return value[len(RAW_PREFIX):]
        sub = niche_taxonomy.sub_niche_by_slug(value)
        return sub.name if sub else value
    return value


class _AudioPair:
    """Audio Type row: the two icon checkboxes, with the old AudioTypeSelector API."""

    def __init__(self, voice_over: IconCheck, non_voice_over: IconCheck):
        self.voice_over, self.non_voice_over = voice_over, non_voice_over

    def audio_types(self) -> tuple[str, ...]:
        selected = {AUDIO_VOICE_OVER: self.voice_over.isChecked(), AUDIO_NON_VOICE_OVER: self.non_voice_over.isChecked()}
        return tuple(value for value in AUDIO_TYPES if selected[value])

    def set_audio_types(self, values) -> None:
        self.voice_over.setChecked(AUDIO_VOICE_OVER in values)
        self.non_voice_over.setChecked(AUDIO_NON_VOICE_OVER in values)


class FilterComboBox(QComboBox):
    """Filter panel dropdown: QSS look + a painted chevron (the stylesheet hides Qt's own arrow), as in the mockup."""

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.c("#171717")) if self.isEnabled() else QColor(theme.c("#A3A39B"))
        painter.setPen(QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - ui_scale.px(16), self.height() / 2)  # v1.30.0: inside the scaled padding
        if self.view().isVisible():
            painter.drawLine(center + QPointF(-4, 2), center + QPointF(0, -2))
            painter.drawLine(center + QPointF(0, -2), center + QPointF(4, 2))
        else:
            painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
            painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()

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
        popup_position.mark_bounds(self)   # v1.39.0: its dropdowns open inside the panel when they fit there
        self._closing = False
        self._target_geometry = QRect()
        self.setMinimumWidth(280)
        scaler = ui_scale.scaler()
        if scaler is not None:
            scaler.changed.connect(self._on_ui_scale_changed)  # v1.30.0: re-fit the open panel to the new factor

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

        # v1.29 (owner's mockup): three compact two-column rows under Creator Status
        pairs = QWidget()
        pairs.setObjectName("FilterPairs")
        grid = QGridLayout(pairs)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.voice_over = IconCheck("Voice-over Creator", "mic")
        self.non_voice_over = IconCheck("Non Voice-over / Aesthetic", "music", wrap=True)
        self.audio = _AudioPair(self.voice_over, self.non_voice_over)
        grid.addWidget(self._title("Audio Type"), 0, 0, 1, 2)
        grid.addWidget(self.voice_over, 1, 0)
        grid.addWidget(self.non_voice_over, 1, 1)
        self.country = self._combo("globe")
        self.platform = self._combo("layers")
        self.country.setProperty("valueKind", "country")     # v1.39.0: globe / flags (app.resources.icons)
        self.platform.setProperty("valueKind", "platform")   # v1.39.0: layers / brand logos
        grid.addWidget(self._title("Country"), 2, 0)
        grid.addWidget(self._title("Platform"), 2, 1)
        grid.addWidget(self.country, 3, 0)
        grid.addWidget(self.platform, 3, 1)
        self.favorites = IconCheck("Favorite Creators Only", "star", wrap=True)
        self.main_niche = self._combo("tag")
        self.main_niche.setObjectName("FilterComboBox")
        self._fill_main_niches([])
        grid.addWidget(self._title("Favorites"), 4, 0)
        grid.addWidget(self._title("Main Niche"), 4, 1)
        grid.addWidget(self.favorites, 5, 0)
        grid.addWidget(self.main_niche, 5, 1)
        for row in (2, 4):
            grid.setRowMinimumHeight(row, 22)
        self.content_layout.addWidget(pairs)

        self.sub_niches = SubNicheList()
        self.sub_niches.set_entries(self._sub_entries([]))
        self.content_layout.addWidget(self._title("Sub-Niches"))
        self.content_layout.addWidget(self.sub_niches, stretch=1)
        self.main_niche.currentIndexChanged.connect(self._main_niche_changed)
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
        reset.clicked.connect(self.reset_filters)
        layout.addWidget(reset, stretch=1)
        apply = QPushButton("Apply Filters")
        apply.setObjectName("PrimaryButton")
        apply.setFixedHeight(38)
        apply.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        apply.clicked.connect(self._apply)
        self.reset_button, self.apply_button = reset, apply
        layout.addWidget(apply, stretch=1)
        return footer

    def _add_section(self, title: str, widget: QWidget) -> None:
        self.content_layout.addWidget(self._title(title))
        self.content_layout.addWidget(widget)

    @staticmethod
    def _title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FilterSectionTitle")
        return label

    @staticmethod
    def _combo(icon_name: str) -> QComboBox:
        combo = FilterComboBox()
        combo.setObjectName("FilterComboBox")
        combo.setMinimumHeight(37)
        combo.setMinimumWidth(60)
        combo.setIconSize(QSize(16, 16))
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(6)
        combo.setProperty("filterIcon", icon_name)
        # v1.39.0: no fixed 210 px list width - popup_position sizes the list to the control / its longest row
        combo.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return combo

    # ------------------------------------------------------------------ taxonomy (DB, app.data.niche_taxonomy)
    @staticmethod
    def _sub_entries(creators: list[Creator]) -> list[SubNicheEntry]:
        entries = [SubNicheEntry(sub.slug, sub.name, sub.icon, group.key)
                   for group in niche_taxonomy.get_taxonomy() for sub in (group.subs or ())]
        known = {entry.key for entry in entries}
        raw: dict[str, None] = {}
        for creator in creators:   # stored sub-niches no taxonomy entry covers stay visible (listed under All Niches)
            for text in creator.sub_niches:
                if text and niche_taxonomy.resolve_sub_slug(text) is None:
                    raw.setdefault(text, None)
        entries += [SubNicheEntry(RAW_PREFIX + text, text, "tag", "") for text in raw if RAW_PREFIX + text not in known]
        return entries

    def _fill_main_niches(self, creators: list[Creator]) -> None:
        selected = self.main_niche.currentData() or "All"
        self.main_niche.blockSignals(True)
        self.main_niche.clear()
        self.main_niche.addItem(lucide_icons.icon("tag", size=16), "All Niches", "All")
        for group in niche_taxonomy.get_taxonomy():
            self.main_niche.addItem(lucide_icons.icon(group.icon, size=16), group.label, group.key)
        for text in niche_taxonomy.extra_records_niches(creators):   # unmatched stored niches stay reachable
            self.main_niche.addItem(lucide_icons.icon("tag", size=16), text, text)
        index = self.main_niche.findData(selected)
        self.main_niche.setCurrentIndex(index if index >= 0 else 0)
        self.main_niche.blockSignals(False)

    def _main_niche_changed(self, _index: int = 0) -> None:
        self.sub_niches.set_main_niche(self.main_niche.currentData() or "All")

    def update_creators(self, creators: list[Creator]) -> None:
        for status, checkbox in self.status_checkboxes.items():
            count = sum(creator.status == status for creator in creators)
            checkbox.setText(f"{status} ({count})")
        self._fill_main_niches(creators)
        self.sub_niches.set_entries(self._sub_entries(creators))
        self.sub_niches.set_main_niche(self.main_niche.currentData() or "All")
        self.sub_niches.set_counts(sub_niche_counts(creators))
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
        kind = combo.property("valueKind")
        art = lucide_icons.icon(combo.property("filterIcon") or "tag", size=16)
        combo.blockSignals(True)
        combo.clear()
        for value in [all_label, *values]:
            # v1.39.0: the shared mapping - "All Platforms" layers / "All Countries" globe, brand logo / flag per value
            combo.addItem(value_icon(kind, value, 16) if kind else art, value)
        index = combo.findText(selected)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def set_state(self, state: AdvancedFilterState) -> None:
        for status, checkbox in self.status_checkboxes.items():
            checkbox.setChecked(status in state.statuses)
        index = self.main_niche.findData(state.main_niche or "All")
        if index < 0 and state.main_niche not in ("", "All"):   # a niche name instead of its slug
            group = niche_taxonomy.group_by_label(state.main_niche)
            index = self.main_niche.findData(group.key) if group else -1
        self.main_niche.blockSignals(True)
        self.main_niche.setCurrentIndex(max(0, index))
        self.main_niche.blockSignals(False)
        self._main_niche_changed()
        self.sub_niches.set_checked(state.sub_niches)
        self.audio.set_audio_types(state.audio_types)
        self.country.setCurrentText(state.country if state.country != "All" else "All Countries")
        self.platform.setCurrentText(state.platform if state.platform != "All" else "All Platforms")
        self.favorites.setChecked(state.favorites_only)

    def state(self) -> AdvancedFilterState:
        return AdvancedFilterState(
            statuses=tuple(status for status, checkbox in self.status_checkboxes.items() if checkbox.isChecked()),
            main_niche=self.main_niche.currentData() or "All",
            sub_niches=self.sub_niches.checked(),
            audio_types=self.audio.audio_types(),
            country="All" if self.country.currentText() in ("", "All Countries") else self.country.currentText(),
            platform="All" if self.platform.currentText() in ("", "All Platforms") else self.platform.currentText(),
            favorites_only=self.favorites.isChecked(),
        )

    def reset_draft(self) -> None:
        self.sub_niches.search.clear()
        self.set_state(AdvancedFilterState())
        self.scroll.verticalScrollBar().setValue(0)

    def reset_filters(self) -> None:
        """Reset Filters: every control back to its default AND the creators grid unfiltered (panel stays open)."""
        self.reset_draft()
        self.applied.emit(self.state())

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

    def _on_ui_scale_changed(self, _factor: float) -> None:
        self.sync_geometry()

    def _geometry_for_host(self) -> QRect:
        # v1.30.0: widths in design px (the shared UI factor scales the panel's fonts / paddings), real px via ui_scale.px
        px = ui_scale.px
        available_width = self.parentWidget().width()
        design_available = ui_scale.design_width(available_width)
        design = min(390, max(350, int(design_available * 0.32)))
        width = min(px(design), max(px(280), available_width - px(24)))
        margin = px(12)
        height = max(px(220), self.parentWidget().height() - 2 * margin)
        return QRect(available_width - width - margin, margin, width, height)
