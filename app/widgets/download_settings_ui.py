"""Settings sections for real downloads (v1.44.0): "Downloads" (master folder, parallel) and "AI & Captions".

v1.48.1: Settings > Download is ONE tab (``DownloadTabPanel``): Downloads (master folder + the single parallel
downloads slider), "yt-dlp engine" (version of the standalone yt-dlp.exe + Update now), Per-asset override, Default
scrape filter (both moved here from the removed "Scraping" tab) and AI & Captions.

Values are saved at once (``app.services.download_settings``); the API key only with "Save key" (DPAPI encrypted,
masked field, never shown again - the field just says a key is saved). Styling: theme.qss (v1.44.0 block).
"""

from __future__ import annotations

import os

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QCursor, QIntValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.services import download_settings as ds
from app.widgets.common import Card


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("DownloadSettingsLabel")
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("DownloadSettingsHint")
    label.setWordWrap(True)
    return label


def _field(placeholder: str = "") -> QLineEdit:
    field = QLineEdit()
    field.setObjectName("SettingsField")
    field.setPlaceholderText(placeholder)
    field.setFixedHeight(34)
    return field


class DownloadsSettingsCard(Card):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.setObjectName("SectionCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        title = QLabel("Downloads")
        title.setObjectName("SettingsSectionTitle")
        layout.addWidget(title)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.addWidget(_label("Master folder"), 0, 0)
        self.folder_field = _field(ds.default_master_folder())
        self.folder_field.setText(ds.master_folder())
        self.folder_field.editingFinished.connect(self._save_folder)
        grid.addWidget(self.folder_field, 0, 1)
        self.browse_button = QPushButton("Browse…")
        self.browse_button.setObjectName("SecondaryButton")
        self.browse_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_button.clicked.connect(self.browse)
        grid.addWidget(self.browse_button, 0, 2)
        grid.addWidget(_label("Parallel downloads"), 1, 0)
        from app.widgets.scrape_settings_ui import ParallelControl

        self.parallel = ParallelControl()      # v1.48.1: the one parallel setting (was a combo + the Scraping tab)
        self.parallel_slider = self.parallel.parallel_slider
        self.parallel_spin = self.parallel.parallel_spin
        grid.addWidget(self.parallel, 1, 1, 1, 2)
        grid.addWidget(_hint(f"Default {ds.DEFAULT_PARALLEL} · max {ds.MAX_PARALLEL} videos at the same time"), 2, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addWidget(_hint("Videos go to  <Master>\\<Asset>\\<@creator>\\  and, once uploaded, to  …\\Uploaded\\.  "
                               "Creators without an asset use  <Master>\\_Unassigned\\.  Files are moved, never "
                               "deleted. Platform Accounts cookies are used for downloads."))

    def browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose the master folder", self.folder_field.text())
        if path:
            self.folder_field.setText(os.path.normpath(path))
            self._save_folder()

    def _save_folder(self) -> None:
        text = self.folder_field.text().strip()
        ds.set_master_folder(text)
        if not text:
            self.folder_field.setText(ds.master_folder())

    def reload(self) -> None:
        """Re-read the saved values when the tab is shown again."""
        self.parallel.reload()


class CaptionSettingsCard(Card):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.setObjectName("SectionCard")
        self._loading = True
        settings = ds.caption_settings()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("AI & Captions")
        title.setObjectName("SettingsSectionTitle")
        header.addWidget(title, stretch=1)
        self.enabled_check = QCheckBox("Rewrite captions with AI")
        self.enabled_check.setObjectName("SettingsCheck")
        self.enabled_check.setChecked(settings.enabled)
        self.enabled_check.toggled.connect(self._save)
        header.addWidget(self.enabled_check)
        layout.addLayout(header)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.addWidget(_label("Provider"), 0, 0)
        self.provider_combo = QComboBox()
        self.provider_combo.setObjectName("SettingsCombo")
        self.provider_combo.addItems(list(ds.PROVIDERS))
        self.provider_combo.setCurrentText(settings.provider)
        self.provider_combo.currentTextChanged.connect(self._provider_changed)
        grid.addWidget(self.provider_combo, 0, 1)
        grid.addWidget(_label("Model"), 0, 2)
        self.model_field = _field()
        self.model_field.setText(settings.model)
        self.model_field.editingFinished.connect(self._save)
        grid.addWidget(self.model_field, 0, 3)
        grid.addWidget(_label("Base URL"), 1, 0)
        self.base_field = _field()
        self.base_field.setText(settings.base_url)
        self.base_field.editingFinished.connect(self._save)
        grid.addWidget(self.base_field, 1, 1, 1, 3)
        grid.addWidget(_label("API key"), 2, 0)
        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self.key_field = _field()
        self.key_field.setEchoMode(QLineEdit.EchoMode.Password)
        key_row.addWidget(self.key_field, stretch=1)
        self.save_key_button = QPushButton("Save key")
        self.save_key_button.setObjectName("SecondaryButton")
        self.save_key_button.clicked.connect(self.save_key)
        key_row.addWidget(self.save_key_button)
        self.clear_key_button = QPushButton("Clear")
        self.clear_key_button.setObjectName("SecondaryButton")
        self.clear_key_button.clicked.connect(self.clear_key)
        key_row.addWidget(self.clear_key_button)
        grid.addLayout(key_row, 2, 1, 1, 3)
        grid.addWidget(_label("Max length"), 3, 0)
        self.limit_field = _field("100")
        self.limit_field.setValidator(QIntValidator(1, 2200, self.limit_field))
        self.limit_field.setText(str(settings.limit))
        self.limit_field.setFixedWidth(90)
        self.limit_field.setToolTip("Maximum caption length in characters (40-2200; Clipro default 100)")
        self.limit_field.editingFinished.connect(self._save)
        grid.addWidget(self.limit_field, 3, 1, alignment=Qt.AlignmentFlag.AlignLeft)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)
        layout.addWidget(_label("Prompt (extra instructions for the AI)"))
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setObjectName("SettingsPrompt")
        self.prompt_edit.setPlaceholderText("e.g. Keep it friendly, no slang. The format rules (Title emoji | #tags) "
                                            "always apply.")
        self.prompt_edit.setPlainText(settings.prompt)
        self.prompt_edit.setFixedHeight(64)
        self.prompt_edit.textChanged.connect(self._save)
        layout.addWidget(self.prompt_edit)
        self.status_label = _hint("")
        layout.addWidget(self.status_label)
        self._loading = False
        self._refresh_placeholders()

    def _provider_changed(self, _text: str) -> None:
        self._save()
        self._refresh_placeholders()

    def _refresh_placeholders(self) -> None:
        provider = self.provider_combo.currentText()
        base, model = ds.PROVIDER_DEFAULTS.get(provider, ds.PROVIDER_DEFAULTS["OpenAI-compatible"])
        self.base_field.setPlaceholderText(base)
        self.model_field.setPlaceholderText(model)
        saved = ds.has_saved_api_key()
        self.key_field.setPlaceholderText("A key is saved (hidden) - type a new one to replace it" if saved
                                          else "Paste your API key")
        self.clear_key_button.setEnabled(saved)
        settings = ds.caption_settings()
        if not settings.enabled:
            text = "AI is off: each video keeps its original caption (cleaned)."
        elif settings.api_key:
            own = "saved key" if saved else "Gemini key from the Gemini AI section"
            text = f"Ready: {provider} · {settings.effective_model} ({own}). Clean captions are finished by the " \
                   "rules without an API call."
        else:
            text = "No API key yet: each video keeps its original caption (cleaned) until you add one."
        self.status_label.setText(text + "  Saved as <video>.txt next to the file.")

    def _save(self, *_args) -> None:
        if self._loading:
            return
        ds.save_caption_settings(self.enabled_check.isChecked(), self.provider_combo.currentText(),
                                 self.base_field.text(), self.model_field.text(), self.prompt_edit.toPlainText(),
                                 self._limit())
        self._refresh_placeholders()

    def _limit(self) -> int:
        try:
            value = int(self.limit_field.text() or ds.DEFAULT_CAPTION_LIMIT)
        except ValueError:
            value = ds.DEFAULT_CAPTION_LIMIT
        value = max(40, min(2200, value))
        if self.limit_field.text() != str(value):
            self.limit_field.setText(str(value))
        return value

    def save_key(self) -> None:
        key = self.key_field.text().strip()
        if not key:
            return
        ds.save_api_key(key)
        self.key_field.clear()
        self._refresh_placeholders()

    def clear_key(self) -> None:
        ds.save_api_key("")
        self.key_field.clear()
        self._refresh_placeholders()


class _EngineSignals(QObject):
    info = Signal(dict)


class YtDlpEngineCard(Card):
    """v1.48.1: version of the standalone yt-dlp.exe (``<data dir>\\tools``) + "Update now". The version is read and
    the update runs on a background thread (never the UI thread)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.setObjectName("SectionCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel("yt-dlp engine")
        title.setObjectName("SettingsSectionTitle")
        header.addWidget(title, stretch=1)
        self.update_button = QPushButton("Update now")
        self.update_button.setObjectName("YtDlpUpdateButton")
        self.update_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.update_button.setFixedHeight(34)
        self.update_button.clicked.connect(self.update_now)
        header.addWidget(self.update_button)
        layout.addLayout(header)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(_label("Version"))
        self.version_label = QLabel("Checking…")
        self.version_label.setObjectName("YtDlpVersion")
        row.addWidget(self.version_label)
        self.state_label = QLabel("")
        self.state_label.setObjectName("YtDlpState")
        row.addWidget(self.state_label)
        row.addStretch(1)
        layout.addLayout(row)
        from app.services import ytdlp_exe

        self.path_hint = _hint(f"Standalone yt-dlp.exe in  {ytdlp_exe.exe_path().parent}  - downloads and profile "
                               "listings run through it and it updates itself at startup. Without it the built-in "
                               "library is used.")
        layout.addWidget(self.path_hint)
        self.signals = _EngineSignals()
        self.signals.info.connect(self._show)
        self.info: dict = {}

    def reload(self) -> None:
        def work():
            from app.services import ytdlp_exe

            version = ytdlp_exe.installed_version()
            state = ytdlp_exe.update_state()
            self.signals.info.emit({"version": version, "running": state.get("running"),
                                    "last": state.get("last"), "error": state.get("error")})

        threading.Thread(target=work, name="cmp-ytdlp-version", daemon=True).start()

    def update_now(self) -> None:
        from app.services import ytdlp_exe

        self.update_button.setEnabled(False)
        self.state_label.setText("Updating…")
        self.state_label.setProperty("kind", "busy")
        self._repolish()
        started = ytdlp_exe.start_background_update(done=lambda result: self.signals.info.emit(dict(result, done=True)),
                                                     force=True)
        if started is None:      # a check is already running (startup): show its result when it ends
            self.reload()

    def _show(self, info: dict) -> None:
        self.info = dict(info)
        version = info.get("version") or ""
        self.version_label.setText(version or "Not installed (using the built-in library)")
        action = info.get("action") or ""
        if info.get("running") and not info.get("done"):
            text, kind = "Checking for updates…", "busy"
        elif action in ("updated", "installed"):
            text, kind = f"{'Updated' if action == 'updated' else 'Installed'} · latest", "ok"
        elif action == "current":
            text, kind = "Up to date", "ok"
        elif action == "failed" or info.get("error"):
            text, kind = "Update failed (logs\\ytdlp.log)", "bad"
        else:
            text, kind = "", ""
        self.state_label.setText(text)
        self.state_label.setProperty("kind", kind)
        self._repolish()
        self.update_button.setEnabled(not (info.get("running") and not info.get("done")))

    def _repolish(self) -> None:
        self.state_label.style().unpolish(self.state_label)
        self.state_label.style().polish(self.state_label)


class DownloadTabPanel(QWidget):
    """v1.48.1 Settings > Download: two columns on a wide window (left: Downloads, yt-dlp engine, Per-asset override;
    right: Default scrape filter), AI & Captions full width below; one column when narrow."""

    TWO_COLUMN_WIDTH = 1100

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DownloadTabPanel")
        from app.widgets.scrape_settings_ui import PerAssetOverrideCard, ScrapeDefaultsCard

        self.downloads_card = DownloadsSettingsCard()
        self.engine_card = YtDlpEngineCard()
        self.override_card = PerAssetOverrideCard()
        self.filter_card = ScrapeDefaultsCard(self.override_card)
        self.captions_card = CaptionSettingsCard()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(12)
        self._columns = 0
        self._place(2)

    def cards(self) -> list[QWidget]:
        return [self.downloads_card, self.engine_card, self.override_card, self.filter_card, self.captions_card]

    def _place(self, columns: int) -> None:
        if columns == self._columns:
            return
        self._columns = columns
        for card in self.cards():
            self.grid.removeWidget(card)
        if columns == 2:
            self.grid.addWidget(self.downloads_card, 0, 0)
            self.grid.addWidget(self.engine_card, 1, 0)
            self.grid.addWidget(self.override_card, 2, 0)
            self.grid.addWidget(self.filter_card, 0, 1, 4, 1)
            self.grid.setRowStretch(3, 1)
            self.grid.addWidget(self.captions_card, 4, 0, 1, 2)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            self.grid.setRowStretch(3, 0)
            for row, card in enumerate(self.cards()):
                self.grid.addWidget(card, row, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        from app import ui_scale

        self._place(2 if ui_scale.design_width(self.width()) >= self.TWO_COLUMN_WIDTH else 1)

    def reload(self) -> None:
        self.downloads_card.reload()
        self.override_card.reload()
        self.filter_card.reload()
        self.engine_card.reload()
