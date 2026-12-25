"""v1.65.0 Settings > Music Swap tab (owner-approved mockup ``cmp_v165_mockups/mock_m1.png``).

Cards: Auto check after download (on/off, When music is found: Replace / Mute / Only mark, keep the original) ·
Detection (separator, GPU line, sensitivity, Gemini double-check, engine folder) · New music (provider, Fal.ai key
with Save & test - written straight into the engine's key store, songs-with-lyrics model, price) · Mix (music level,
duck under voice, crossfade, match original loudness). Values: ``app.services.music_swap``; staged for the page's
Save changes / Reset to defaults bar (the Fal.ai key is saved by its own button, never staged).
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.services import music_swap as ms
from app.widgets.settings_tabs import _Columns, _label
from app.widgets.settings_ui import (
    Segmented,
    SetCard,
    StatusChip,
    ToggleRow,
    divider,
    ghost_button,
    primary_button,
)

SLIDERS = {   # name: (minimum, maximum, scale, unit)
    "threshold": (-45, -20, 1, "dB"), "music_gain": (-12, 6, 1, "dB"), "duck": (-20, 0, 1, "dB"),
    "crossfade": (0, 40, 20, "s"),
}


class _Signals(QObject):
    status = Signal(dict)
    key = Signal(bool)
    step = Signal(int, int, str)
    line = Signal(str)
    installed = Signal(bool, str)
    gemini = Signal(dict)


def _combo(items) -> QComboBox:
    combo = QComboBox()
    combo.setObjectName("SetCombo")
    for key, text in items:
        combo.addItem(text, key)
    return combo


class SliderRow(QWidget):
    changed = Signal()

    def __init__(self, text: str, name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.name = name
        low, high, self.scale, self.unit = SLIDERS[name]
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)
        label = _label(text, "SetRowLabel")
        label.setMinimumWidth(140)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("ParallelSlider")
        self.slider.setRange(low, high)
        self.value_label = _label("", "SetRowLabel")
        self.value_label.setMinimumWidth(56)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(label)
        row.addWidget(self.slider, stretch=1)
        row.addWidget(self.value_label)
        self.slider.valueChanged.connect(self._moved)

    def value(self) -> float:
        return round(self.slider.value() / self.scale, 2)

    def set_value(self, number: float) -> None:
        self.slider.setValue(int(round(float(number) * self.scale)))
        self._show()

    def _show(self) -> None:
        number = self.value()
        text = f"{number:g}" if self.scale == 1 else f"{number:.2f}"
        self.value_label.setText(f"{text} {self.unit}")

    def _moved(self, _value: int) -> None:
        self._show()
        self.changed.emit()


class MusicSwapPanel(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None, status_fn=None, key_fn=None, install_fn=None, gemini_fn=None):
        super().__init__(parent)
        self.setObjectName("SettingsMusicSwapPanel")
        self._status_fn = status_fn or ms.status
        self._key_fn = key_fn or ms.set_fal_key
        self._install_fn = install_fn or ms.install_engine
        self._gemini_fn = gemini_fn or ms.gemini_login
        self.installing = False
        self.signals = _Signals()
        self.signals.status.connect(self._show_status)
        self.signals.key.connect(self._key_saved)
        self.signals.step.connect(self._install_step)
        self.signals.line.connect(lambda text: self.install_line.setText(text))
        self.signals.installed.connect(self._install_done)
        self.signals.gemini.connect(self._gemini_done)
        self._checking = False
        # Auto check after download
        self.auto_card = SetCard("Auto check after download")
        self.auto_row = ToggleRow("Check every downloaded video for copyrighted music", True,
                                  "Runs one video at a time on your GPU, right after its download finishes")
        self.mode_label = _label("When music is found:", "SetRowLabel")
        self.mode = Segmented(ms.MODES, "replace")
        self.keep_row = ToggleRow("Keep the original file in an Originals folder", True,
                                  "The downloaded file gets the new audio; the untouched copy goes to Originals\\")
        self.auto_card.body.addWidget(self.auto_row)
        self.auto_card.body.addWidget(divider())
        self.auto_card.body.addWidget(self.mode_label)
        self.auto_card.body.addWidget(self.mode)
        self.auto_card.body.addWidget(divider())
        self.auto_card.body.addWidget(self.keep_row)
        # Detection
        self.detect_card = SetCard("Detection")
        self.separator = _combo(ms.SEPARATORS)
        self.gpu_line = _label("Checking the MusicSwap engine…", "SetRowHint", True)
        self.threshold = SliderRow("Sensitivity", "threshold")
        self.gemini_row = ToggleRow("Double-check with Gemini", True,
                                    "Uses the Gemini login of the MusicSwap engine; without it, local detection only")
        self.gemini_button = ghost_button("Gemini login", "globe", "Opens the engine's Gemini window: sign in with a "
                                          "Google account, then close the window", 36)
        self.gemini_button.clicked.connect(self.gemini_login)
        self.gemini_chip = StatusChip("", "muted")
        gemini_line = QHBoxLayout()
        gemini_line.setSpacing(10)
        gemini_line.addWidget(self.gemini_button)
        gemini_line.addWidget(self.gemini_chip)
        gemini_line.addStretch(1)
        for widget in (self.separator, self.gpu_line, self.threshold, divider(), self.gemini_row):
            self.detect_card.body.addWidget(widget)
        self.detect_card.body.addLayout(gemini_line)
        # Engine (v1.65.1: bundled in CMP; its libraries install into CMP's data folder)
        self.engine_card = SetCard("Engine", "Separation, detection and new music run in their own environment "
                                   "inside CMP's data folder (PyTorch CUDA, Demucs, ffmpeg; about 3 GB).")
        self.engine_chip = StatusChip("Checking…", "busy")
        self.engine_card.header.addWidget(self.engine_chip, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.engine_path = _label("", "SetPathField")
        self.engine_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.install_label = _label("", "SetRowLabel", True)
        self.install_line = _label("", "SetRowHint", True)
        engine_row = QHBoxLayout()
        engine_row.setSpacing(10)
        self.install_button = primary_button("Install engine", "download", "Install or repair the engine (safe to "
                                             "run again)", 36)
        self.install_button.clicked.connect(self.install)
        self.choose_button = ghost_button("Use another folder…", "folder", "An outside MusicSwap AI folder (with its "
                                          ".venv) instead of the engine built into CMP", 36)
        self.choose_button.clicked.connect(self.choose_engine)
        self.builtin_button = ghost_button("Use built-in", "refresh", "Back to the engine built into CMP", 36)
        self.builtin_button.clicked.connect(self.use_builtin)
        self.check_button = ghost_button("Check again", "refresh", "Check the engine, GPU and key again", 36)
        self.check_button.clicked.connect(self.refresh)
        for button in (self.install_button, self.check_button, self.choose_button, self.builtin_button):
            engine_row.addWidget(button)
        engine_row.addStretch(1)
        for widget in (self.engine_path, self.install_label, self.install_line):
            self.engine_card.body.addWidget(widget)
        self.engine_card.body.addLayout(engine_row)
        # New music
        self.music_card = SetCard("New music")
        self.provider = _combo(ms.PROVIDERS)
        self.key_edit = QLineEdit()
        self.key_edit.setObjectName("DlField")
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("Paste a new Fal.ai API key to change it")
        self.key_button = ghost_button("Save & test", "check", "Save the key in the engine's key store", 36)
        self.key_button.clicked.connect(self.save_key)
        self.key_chip = StatusChip("", "muted")
        key_row = QHBoxLayout()
        key_row.setSpacing(10)
        key_row.addWidget(self.key_edit, stretch=1)
        key_row.addWidget(self.key_button)
        key_row.addWidget(self.key_chip)
        self.vocal = _combo(ms.VOCAL_PROVIDERS)
        self.price = _label("", "SetRowHint")
        self.music_card.body.addWidget(self.provider)
        self.music_card.body.addWidget(_label("Fal.ai API key", "SetRowLabel"))
        self.music_card.body.addLayout(key_row)
        self.music_card.body.addWidget(_label("Songs with lyrics", "SetRowLabel"))
        self.music_card.body.addWidget(self.vocal)
        self.music_card.body.addWidget(self.price)
        # Mix
        self.mix_card = SetCard("Mix")
        self.gain = SliderRow("Music level", "music_gain")
        self.duck = SliderRow("Duck under voice", "duck")
        self.crossfade = SliderRow("Crossfade", "crossfade")
        self.loud_row = ToggleRow("Match original loudness", True)
        for widget in (self.gain, self.duck, self.crossfade, self.loud_row):
            self.mix_card.body.addWidget(widget)
        self.columns = _Columns({1: [[self.engine_card, self.auto_card, self.detect_card, self.music_card,
                                      self.mix_card]],
                                 2: [[self.engine_card, self.auto_card, self.detect_card],
                                     [self.music_card, self.mix_card]]},
                                {900: 2})
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.columns)
        self._engine_dir = ms.value("engine_dir")
        self.reload(check=False)
        for row in (self.auto_row, self.keep_row, self.gemini_row, self.loud_row):
            row.toggle.toggled.connect(lambda _on: self._changed())
        for combo in (self.separator, self.provider, self.vocal):
            combo.currentIndexChanged.connect(lambda _i: self._changed())
        for slider in (self.threshold, self.gain, self.duck, self.crossfade):
            slider.changed.connect(self._changed)
        self.mode.changed.connect(lambda _key: self._changed())

    # ------------------------------------------------------------ bottom-bar contract
    def values(self) -> dict:
        return {"auto": self.auto_row.toggle.isChecked(), "mode": self.mode.current(),
                "keep_original": self.keep_row.toggle.isChecked(), "engine_dir": self._engine_dir,
                "separator": self.separator.currentData(), "threshold": self.threshold.value(),
                "use_gemini": self.gemini_row.toggle.isChecked(), "provider": self.provider.currentData(),
                "vocal_provider": self.vocal.currentData(), "music_gain": self.gain.value(),
                "duck": self.duck.value(), "crossfade": self.crossfade.value(),
                "match_loudness": self.loud_row.toggle.isChecked()}

    def has_changes(self) -> bool:
        return self.values() != ms.values()

    def save(self) -> None:
        for name, new in self.values().items():
            ms.set_value(name, new)

    def reset_defaults(self) -> None:
        self._apply(dict(ms.DEFAULTS))
        self._changed()

    def reload(self, check: bool = True) -> None:
        self._engine_dir = ms.value("engine_dir")
        self._apply(ms.values())
        if check:
            self.refresh()

    def _apply(self, v: dict) -> None:
        self.auto_row.toggle.setChecked(bool(v["auto"]))
        self.mode.set_current(v["mode"])
        self.keep_row.toggle.setChecked(bool(v["keep_original"]))
        self._engine_dir = v["engine_dir"]
        self._show_engine_path()
        for combo, key in ((self.separator, v["separator"]), (self.provider, v["provider"]),
                           (self.vocal, v["vocal_provider"])):
            index = combo.findData(key)
            combo.setCurrentIndex(max(0, index))
        self.threshold.set_value(v["threshold"])
        self.gemini_row.toggle.setChecked(bool(v["use_gemini"]))
        self.gain.set_value(v["music_gain"])
        self.duck.set_value(v["duck"])
        self.crossfade.set_value(v["crossfade"])
        self.loud_row.toggle.setChecked(bool(v["match_loudness"]))
        self._update_price()

    def _changed(self) -> None:
        self._update_price()
        self.changed.emit()

    def _update_price(self) -> None:
        self.price.setText(ms.PRICE.get(self.provider.currentData(), "") + ("; songs with lyrics about $0.03"
                           if str(self.provider.currentData()).startswith("fal_") else ""))

    # ------------------------------------------------------------ engine
    def _show_engine_path(self) -> None:
        builtin = not self._engine_dir
        self.engine_path.setText("Built into CMP · " + str(ms.venv_dir()) if builtin else self._engine_dir)
        self.install_button.setVisible(builtin)
        self.builtin_button.setVisible(not builtin)

    def choose_engine(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "MusicSwap AI folder", self._engine_dir)
        if folder:
            self._engine_dir = folder.replace("/", "\\")
            self._show_engine_path()
            self._changed()
            self.refresh()

    def use_builtin(self) -> None:
        self._engine_dir = ""
        self._show_engine_path()
        self._changed()
        self.refresh()

    def install(self) -> None:
        if self.installing:
            return
        self.installing = True
        self.install_button.setEnabled(False)
        self.engine_chip.set("Installing…", "busy")
        self.install_label.setText("Starting…")
        signals = self.signals

        def work():
            ok, message = self._install_fn(on_step=lambda i, n, label: signals.step.emit(i, n, label),
                                           on_line=lambda text: signals.line.emit(text))
            signals.installed.emit(ok, message)

        threading.Thread(target=work, daemon=True).start()

    def _install_step(self, index: int, total: int, label: str) -> None:
        self.install_label.setText(f"Step {index + 1} of {total}: {label}")

    def _install_done(self, ok: bool, message: str) -> None:
        self.installing = False
        self.install_button.setEnabled(True)
        self.install_button.setText("  Repair engine" if ok else "  Install engine")
        self.install_label.setText("Engine installed." if ok else f"Install stopped: {message}")
        self.install_line.setText("")
        self.refresh()

    def gemini_login(self) -> None:
        if not ms.engine_ready(self._engine_dir):
            self.gemini_chip.set("Install the engine first", "warn")
            return
        self.gemini_button.setEnabled(False)
        self.gemini_chip.set("Sign in, then close the window", "busy")
        folder = self._engine_dir
        threading.Thread(target=lambda: self.signals.gemini.emit(self._gemini_fn(folder)), daemon=True).start()

    def _gemini_done(self, info: dict) -> None:
        self.gemini_button.setEnabled(True)
        if info.get("signed_in"):
            self.gemini_chip.set("Gemini signed in", "ok")
        else:
            self.gemini_chip.set("Not signed in" if info.get("ok") else "Gemini error", "warn")

    def refresh(self) -> None:
        if self._checking:
            return
        if self.installing:
            return
        if not ms.engine_ready(self._engine_dir):
            self._show_status({"ok": False, "error": "not installed" if not self._engine_dir else "not found"})
            return
        self._checking = True
        self.engine_chip.set("Checking…", "busy")
        folder = self._engine_dir
        threading.Thread(target=lambda: self.signals.status.emit(self._status_fn(folder)), daemon=True).start()

    def _show_status(self, info: dict) -> None:
        self._checking = False
        if not info.get("ok"):
            error = info.get("error", "")
            self.engine_chip.set({"not found": "Not found", "not installed": "Not installed"}.get(error, "Engine error"),
                                 "warn" if error == "not installed" else "bad")
            self.gpu_line.setText({"not installed": "Install the engine (Engine card) to use Music Swap.",
                                   "not found": "No MusicSwap AI engine in that folder (it needs its .venv)."}
                                  .get(error, f"Engine check failed: {error}"))
            self.key_chip.set("", "muted")
            return
        version = info.get("version")
        self.install_button.setText("  Repair engine")
        self.engine_chip.set(f"Ready{(' · v' + version) if version else ''}", "ok")
        gpu = info.get("gpu") or "GPU not detected"
        self.gpu_line.setText(f"{gpu} - {'CUDA ready' if info.get('cuda') else 'CPU only (slow)'}"
                              + ("" if info.get("ffprobe", True) else " · ffmpeg/ffprobe not found (needed)"))
        if info.get("ffprobe") is False:
            self.engine_chip.set("ffmpeg missing", "warn")
        self.key_chip.set("Key saved" if info.get("fal_key") else "No key", "ok" if info.get("fal_key") else "warn")

    def save_key(self) -> None:
        key = self.key_edit.text().strip()
        if not key or not ms.engine_ready(self._engine_dir):
            self.key_chip.set("Engine not found" if key else "Paste a key first", "warn")
            return
        self.key_button.setEnabled(False)
        self.key_chip.set("Saving…", "busy")
        folder = self._engine_dir
        threading.Thread(target=lambda: self.signals.key.emit(self._key_fn(key, folder)), daemon=True).start()

    def _key_saved(self, ok: bool) -> None:
        self.key_button.setEnabled(True)
        if ok:
            self.key_edit.clear()
        self.key_chip.set("Connected" if ok else "Could not save", "ok" if ok else "bad")
