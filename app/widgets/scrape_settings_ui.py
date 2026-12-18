"""v1.47.0 Settings > "Scraping" tab content (owner-approved mockup mock_3), inside the existing Settings tab bar.

Left: "Default scrape filter" (the same form as the Online mix popover, Settings layout). Right: "Per-asset override"
(switch: an asset's own filter beats the default), "Cookies status" (read from Settings > Platform Accounts, never a
cookie value; Manage opens that tab) and "Downloads" (parallel downloads 1-8, default 3 - the same setting as the
Download tab). "Save changes" saves the filter; the switch and the parallel count are saved at once (like the
Download tab). Styles: theme.qss (v1.47.0 block).
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QIntValidator, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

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
        painter.setBrush(QColor(LIME if self.isChecked() else "#DCDCD4"))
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
        self.body.setContentsMargins(20, 16, 20, 18)
        self.body.setSpacing(12)
        label = QLabel(title)
        label.setObjectName("ScrapeCardTitle")
        self.body.addWidget(label)


class ScrapingSettingsPanel(QWidget):
    """The Scraping tab: two columns on a wide window, one column when narrow."""

    manageAccountsRequested = Signal()
    saved = Signal()

    TWO_COLUMN_WIDTH = 900

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ScrapingSettingsPanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(14)
        outer.addLayout(self.grid)

        # Default scrape filter
        self.filter_card = _SectionCard("Default scrape filter")
        self.form = ScrapeFilterForm(compact=False)
        self.form.set_filter(sf.default_filter())
        self.filter_card.body.addWidget(self.form)
        hint = QLabel("Top videos = the newest N in profile order (not most viewed). Counts the platform does not show "
                      "never drop a video; YouTube listings have no likes.")
        hint.setObjectName("ScrapeHint")
        hint.setWordWrap(True)
        self.filter_card.body.addWidget(hint)
        self.filter_card.body.addStretch(1)

        # Per-asset override
        self.override_card = _SectionCard("Per-asset override")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.override_switch = ToggleSwitch()
        self.override_switch.setChecked(sf.per_asset_enabled())
        self.override_switch.toggled.connect(self._save_override)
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
        self.override_card.body.addLayout(row)

        # Cookies status
        self.cookies_card = _SectionCard("Cookies status")
        self.cookie_rows: dict[str, tuple[QLabel, QPushButton]] = {}
        table = QGridLayout()
        table.setHorizontalSpacing(12)
        table.setVerticalSpacing(0)
        from app.resources.brand_logos import brand_pixmap, has_brand

        for index, (key, name) in enumerate(PLATFORM_ROWS):
            line = QFrame()
            line.setObjectName("CookieRow")
            line_layout = QHBoxLayout(line)
            line_layout.setContentsMargins(4, 8, 4, 8)
            line_layout.setSpacing(12)
            logo = QLabel()
            logo.setFixedSize(22, 22)
            if has_brand(key):
                logo.setPixmap(brand_pixmap(key, 22))
            line_layout.addWidget(logo)
            label = QLabel(name)
            label.setObjectName("CookieName")
            line_layout.addWidget(label, stretch=1)
            pill = QLabel("")
            pill.setObjectName("CookiePill")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill.setFixedWidth(150)
            line_layout.addWidget(pill)
            manage = QPushButton("Manage")
            manage.setObjectName("CookieManageLink")
            manage.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            manage.clicked.connect(self.manageAccountsRequested)
            line_layout.addWidget(manage)
            table.addWidget(line, index, 0)
            self.cookie_rows[key] = (pill, manage)
        self.cookies_card.body.addLayout(table)

        # Downloads
        self.downloads_card = _SectionCard("Downloads")
        caption = QLabel("Parallel downloads")
        caption.setObjectName("ScrapeSwitchText")
        self.downloads_card.body.addWidget(caption)
        slider_row = QHBoxLayout()
        slider_row.setSpacing(12)
        low = QLabel("1")
        low.setObjectName("ScrapeHint")
        slider_row.addWidget(low)
        self.parallel_slider = QSlider(Qt.Orientation.Horizontal)
        self.parallel_slider.setObjectName("ParallelSlider")
        self.parallel_slider.setRange(1, ds.MAX_PARALLEL)
        self.parallel_slider.setPageStep(1)
        slider_row.addWidget(self.parallel_slider, stretch=1)
        high = QLabel(str(ds.MAX_PARALLEL))
        high.setObjectName("ScrapeHint")
        slider_row.addWidget(high)
        self.parallel_spin = NumberBox(1, ds.MAX_PARALLEL)
        self.parallel_spin.setFixedSize(84, 36)
        slider_row.addWidget(self.parallel_spin)
        self.downloads_card.body.addLayout(slider_row)
        note = QLabel(f"Default {ds.DEFAULT_PARALLEL} · max {ds.MAX_PARALLEL}  (same setting as the Download tab)")
        note.setObjectName("ScrapeHint")
        self.downloads_card.body.addWidget(note)
        self.parallel_slider.valueChanged.connect(self._parallel_changed)
        self.parallel_spin.valueChanged.connect(self._parallel_changed)

        # Save changes
        footer = QHBoxLayout()
        self.saved_label = QLabel("")
        self.saved_label.setObjectName("ScrapeSavedText")
        footer.addWidget(self.saved_label, stretch=1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.save_button = QPushButton("Save changes")
        self.save_button.setObjectName("ScrapeSaveButton")
        self.save_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_button.setFixedHeight(44)
        self.save_button.clicked.connect(self.save)
        footer.addWidget(self.save_button)
        outer.addLayout(footer)
        self.form.changed.connect(lambda: self.saved_label.setText(""))

        self._columns = 0
        self.reload()
        self._place(2)

    # ---------------------------------------------------------------- layout
    def _place(self, columns: int) -> None:
        if columns == self._columns:
            return
        self._columns = columns
        for card in (self.filter_card, self.override_card, self.cookies_card, self.downloads_card):
            self.grid.removeWidget(card)
        if columns == 2:
            self.grid.addWidget(self.filter_card, 0, 0, 3, 1)
            self.grid.addWidget(self.override_card, 0, 1)
            self.grid.addWidget(self.cookies_card, 1, 1)
            self.grid.addWidget(self.downloads_card, 2, 1)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            for row, card in enumerate((self.filter_card, self.override_card, self.cookies_card, self.downloads_card)):
                self.grid.addWidget(card, row, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        from app import ui_scale

        self._place(2 if ui_scale.design_width(self.width()) >= self.TWO_COLUMN_WIDTH else 1)

    # ---------------------------------------------------------------- data
    def reload(self) -> None:
        """Re-read every value (the tab is shown again, or another tab changed the parallel count / cookies)."""
        self.form.set_filter(sf.default_filter())
        self.override_switch.blockSignals(True)
        self.override_switch.setChecked(sf.per_asset_enabled())
        self.override_switch.blockSignals(False)
        value = ds.parallel_downloads()
        for widget in (self.parallel_slider, self.parallel_spin):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        self.refresh_cookies()

    def refresh_cookies(self) -> None:
        for key, (pill, _manage) in self.cookie_rows.items():
            text, kind = cookie_state(key)
            pill.setText(text)
            pill.setProperty("kind", kind)
            pill.style().unpolish(pill)
            pill.style().polish(pill)

    def cookie_text(self, platform: str) -> str:
        return self.cookie_rows[platform][0].text()

    def _save_override(self, enabled: bool) -> None:
        sf.set_per_asset_enabled(bool(enabled))

    def _parallel_changed(self, value: int) -> None:
        for widget in (self.parallel_slider, self.parallel_spin):
            if widget.value() != value:
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
        ds.set_parallel_downloads(int(value))

    def save(self) -> None:
        sf.save_default_filter(self.form.filter())
        sf.set_per_asset_enabled(self.override_switch.isChecked())
        ds.set_parallel_downloads(self.parallel_spin.value())
        self.form.set_filter(sf.default_filter())
        self.saved_label.setText("Saved")
        self.saved.emit()
