"""Scrape settings cards (v1.47.0 mock_3). v1.48.1 (owner): the separate "Scraping" tab is gone - these cards live in
Settings > Download (``app.widgets.download_settings_ui.DownloadTabPanel``): "Default scrape filter" (the Online mix
popover form, Settings layout, "Save changes"), "Per-asset override" (switch, saved at once) and ``ParallelControl``
(the single parallel downloads slider 1-8 used by the Downloads card). The "Cookies status" card was removed
(cookies stay in Settings > Platform Accounts); ``cookie_state`` is kept as a helper. Styles: theme.qss.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QIntValidator, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import download_settings as ds
from app.services import scrape_filter as sf
from app.widgets.common import Card
from app.widgets.scrape_filter_ui import ScrapeFilterForm

LIME = "#D4F94E"
PLATFORM_ROWS = (("youtube", "YouTube"), ("tiktok", "TikTok"), ("instagram", "Instagram"), ("facebook", "Facebook"))
# cookies state -> (pill text, kind) ; kind = theme.qss CookiePill[kind]
COOKIE_STATES = {
    "alive": ("Connected", "ok"),
    "saved": ("Not tested", "muted"),
    "expired": ("Login needed", "bad"),
    "invalid": ("Login needed", "bad"),
    "verification": ("Verification needed", "warn"),
    "not_connected": ("Not set up", "muted"),
}


class ToggleSwitch(QAbstractButton):
    """Lime switch (mockup). Checkable; ``toggled(bool)``."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ScrapeToggle")
        self.setCheckable(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedSize(46, 26)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        return QSize(46, 26)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, 1, self.width() - 2, self.height() - 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.c(LIME if self.isChecked() else "#DCDCD4")))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        knob = track.height() - 6
        x = track.right() - knob - 3 if self.isChecked() else track.x() + 3
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, track.y() + 3, knob, knob))
        painter.end()


class NumberBox(QLineEdit):
    """Plain centred number box 1..N (QSpinBox without arrows drew no text on Windows offscreen)."""

    valueChanged = Signal(int)

    def __init__(self, low: int, high: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ParallelSpin")
        self.low, self.high = low, high
        self.setValidator(QIntValidator(low, high, self))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._value = low
        self.setText(str(low))
        self.editingFinished.connect(self._commit)
        self.textEdited.connect(lambda _t: self._commit(partial=True))

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:  # noqa: N802 - QSpinBox name
        value = max(self.low, min(self.high, int(value)))
        self.setText(str(value))
        if value != self._value:
            self._value = value
            if not self.signalsBlocked():
                self.valueChanged.emit(value)

    def _commit(self, partial: bool = False) -> None:
        try:
            value = int(self.text())
        except ValueError:
            if not partial:
                self.setText(str(self._value))
            return
        if self.low <= value <= self.high:
            self.setValue(value)
        elif not partial:
            self.setText(str(self._value))


def cookie_state(platform: str) -> tuple[str, str]:
    """(pill text, kind) for one platform from the saved Platform Accounts data (no cookie values read out)."""
    from app.services import platform_sessions

    try:
        if not platform_sessions.has_cookies(platform):
            return COOKIE_STATES["not_connected"]
        status = platform_sessions.stored_result(platform).status
    except Exception:  # noqa: BLE001
        return COOKIE_STATES["not_connected"]
    if status == platform_sessions.NOT_CONNECTED:
        status = "saved"          # cookies are saved but never tested
    return COOKIE_STATES.get(status, COOKIE_STATES["saved"])


class _SectionCard(Card):
    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.setObjectName("SectionCard")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 16)   # v1.48.1: same frame / title as the Download tab cards
        self.body.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("SettingsSectionTitle")
        self.body.addWidget(label)


class ScrapeDefaultsCard(_SectionCard):
    """v1.48.1: "Default scrape filter" (was the left column of the v1.47 Scraping tab), now in Settings > Download.
    "Save changes" saves the filter (and the per-asset switch of ``override``)."""

    saved = Signal()

    def __init__(self, override: "PerAssetOverrideCard | None" = None, parent: QWidget | None = None):
        super().__init__("Default scrape filter", parent)
        self.override = override
        self.form = ScrapeFilterForm(compact=False)
        self.form.set_filter(sf.default_filter())
        self.body.addWidget(self.form)
        hint = QLabel("Top videos = the newest N in profile order (not most viewed). Counts the platform does not show "
                      "never drop a video; YouTube listings have no likes.")
        hint.setObjectName("ScrapeHint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.body.addStretch(1)
        footer = QHBoxLayout()
        self.saved_label = QLabel("")
        self.saved_label.setObjectName("ScrapeSavedText")
        footer.addWidget(self.saved_label, stretch=1,
                         alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.save_button = QPushButton("Save changes")
        self.save_button.setObjectName("ScrapeSaveButton")
        self.save_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_button.setFixedHeight(44)
        self.save_button.clicked.connect(self.save)
        footer.addWidget(self.save_button)
        self.body.addLayout(footer)
        self.form.changed.connect(lambda: self.saved_label.setText(""))

    def reload(self) -> None:
        self.form.set_filter(sf.default_filter())

    def save(self) -> None:
        sf.save_default_filter(self.form.filter())
        if self.override is not None:
            sf.set_per_asset_enabled(self.override.override_switch.isChecked())
        self.form.set_filter(sf.default_filter())
        self.saved_label.setText("Saved")
        self.saved.emit()


class PerAssetOverrideCard(_SectionCard):
    """v1.48.1: "Per-asset override" switch (saved at once), now in Settings > Download."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Per-asset override", parent)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.override_switch = ToggleSwitch()
        self.override_switch.setChecked(sf.per_asset_enabled())
        self.override_switch.toggled.connect(lambda enabled: sf.set_per_asset_enabled(bool(enabled)))
        row.addWidget(self.override_switch, alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        main = QLabel("Allow each asset to use its own filter")
        main.setObjectName("ScrapeSwitchText")
        texts.addWidget(main)
        sub = QLabel("Asset filter beats the default (Video Manager > Online mix > Scrape chip > Apply).")
        sub.setObjectName("ScrapeHint")
        sub.setWordWrap(True)
        texts.addWidget(sub)
        row.addLayout(texts, stretch=1)
        self.body.addLayout(row)

    def reload(self) -> None:
        self.override_switch.blockSignals(True)
        self.override_switch.setChecked(sf.per_asset_enabled())
        self.override_switch.blockSignals(False)


class ParallelControl(QWidget):
    """v1.48.1: the ONE parallel downloads control (slider 1-8 + number box, default 3), saved at once."""

    valueChanged = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        low = QLabel("1")
        low.setObjectName("ScrapeHint")
        row.addWidget(low)
        self.parallel_slider = QSlider(Qt.Orientation.Horizontal)
        self.parallel_slider.setObjectName("ParallelSlider")
        self.parallel_slider.setRange(1, ds.MAX_PARALLEL)
        self.parallel_slider.setPageStep(1)
        row.addWidget(self.parallel_slider, stretch=1)
        high = QLabel(str(ds.MAX_PARALLEL))
        high.setObjectName("ScrapeHint")
        row.addWidget(high)
        self.parallel_spin = NumberBox(1, ds.MAX_PARALLEL)
        self.parallel_spin.setFixedSize(84, 36)
        row.addWidget(self.parallel_spin)
        self.parallel_slider.valueChanged.connect(self._changed)
        self.parallel_spin.valueChanged.connect(self._changed)
        self.reload()

    def value(self) -> int:
        return self.parallel_spin.value()

    def reload(self) -> None:
        value = ds.parallel_downloads()
        for widget in (self.parallel_slider, self.parallel_spin):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)

    def _changed(self, value: int) -> None:
        for widget in (self.parallel_slider, self.parallel_spin):
            if widget.value() != value:
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
        ds.set_parallel_downloads(int(value))
        self.valueChanged.emit(int(value))
