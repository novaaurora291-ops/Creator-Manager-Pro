"""Settings sections for real downloads (v1.44.0): "Downloads" (master folder, parallel) and "AI & Captions".

Values are saved at once (``app.services.download_settings``); the API key only with "Save key" (DPAPI encrypted,
masked field, never shown again - the field just says a key is saved). Styling: theme.qss (v1.44.0 block).
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator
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
        self.parallel_combo = QComboBox()
        self.parallel_combo.setObjectName("SettingsCombo")
        for value in range(1, ds.MAX_PARALLEL + 1):
            self.parallel_combo.addItem(str(value), value)
        self.parallel_combo.setCurrentIndex(ds.parallel_downloads() - 1)
        self.parallel_combo.setFixedWidth(90)
        self.parallel_combo.currentIndexChanged.connect(self._save_parallel)
        grid.addWidget(self.parallel_combo, 1, 1, alignment=Qt.AlignmentFlag.AlignLeft)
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
        """v1.47.0: re-read the parallel count (Settings > Scraping changes the same setting)."""
        self.parallel_combo.blockSignals(True)
        self.parallel_combo.setCurrentIndex(ds.parallel_downloads() - 1)
        self.parallel_combo.blockSignals(False)

    def _save_parallel(self) -> None:
        ds.set_parallel_downloads(int(self.parallel_combo.currentData() or ds.DEFAULT_PARALLEL))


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
