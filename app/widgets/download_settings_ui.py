"""Settings > Download (v1.49.0 redesign, owner-approved mockup ``C:\\Users\\Public\\cmp_v149_mockups\\mock_1.png``).

Clipro-style cards with black line icons in rounded icon tiles (styling only in theme.qss, block "v1.49.0"):

    (1) "Video Selection & Filters"  Top videos [N] | All videos, Max videos (after filtering), Min views, Min likes,
                                     Resolution (Best / 1080p / 720p), Sort Newest | Most views
    (2) "Downloads"                  Master folder + Browse, Folder structure, Parallel downloads 1-8 (default 3)
    (3) "Caption"                    Clipro's Caption card (``app.widgets.caption_card_ui.CaptionCard``)

Two columns on a wide window (left: 1 + 2, right: 3 + "Save changes"), one column when narrow.

Removed in v1.49.0 (owner): the "Max views" field and the "Type Shorts / Videos / Both" option (also in the Video
Manager scrape popover), the yt-dlp version / "Update now" card (the background self-update at startup stays, logged
in ``logs\\ytdlp.log``) and the Per-asset override card (the behaviour stays ON: ``scrape_filter.per_asset_enabled``).

v1.52.0 (owner): Top videos, Max videos, Min views and Min likes are spin boxes (``CountSpinBox``: arrows + typing,
Max videos 0 = "∞"), same as the Video Manager scrape popover.

Saving: the filter (card 1) with "Save changes"; Resolution, master folder, folder structure, parallel downloads and
every caption setting at once.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.resources.icons import pixmap
from app.services import download_settings as ds
from app.services import scrape_filter as sf
from app.widgets.caption_card_ui import CaptionCard, icon_tile  # noqa: F401 - icon_tile re-exported (v1.49 API)
from app.widgets.scrape_filter_ui import CountSpinBox, Segment, spin_arrow_style


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("DlRowLabel")
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("DlHint")
    label.setWordWrap(True)
    return label


def _field(placeholder: str = "") -> QLineEdit:
    field = QLineEdit()
    field.setObjectName("DlField")
    field.setPlaceholderText(placeholder)
    field.setFixedHeight(38)
    return field


def _icon_label(icon_name: str, text: str, size: int = 18) -> QWidget:
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(10)
    glyph = QLabel()
    glyph.setPixmap(pixmap(icon_name, "#171717", size))
    glyph.setFixedSize(size + 4, size + 4)
    row.addWidget(glyph)
    row.addWidget(_label(text))
    row.addStretch(1)
    return box


class DlCard(QFrame):
    """White card: title + subtitle header, ``body`` layout. v1.58.0 Settings redesign: big title, no icon tile /
    divider, soft shadow (``icon_name`` kept for callers)."""

    def __init__(self, icon_name: str, title: str, subtitle: str, parent: QWidget | None = None):
        super().__init__(parent)
        from app.widgets.settings_ui import shadow

        self.setObjectName("DlCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        shadow(self)
        self.icon_name = icon_name
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 22)
        outer.setSpacing(14)
        header = QHBoxLayout()
        header.setSpacing(14)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("DlCardTitle")
        texts.addWidget(self.title_label)
        sub = QLabel(subtitle)
        sub.setObjectName("DlCardSub")
        sub.setWordWrap(True)
        texts.addWidget(sub)
        header.addLayout(texts, stretch=1)
        self.header = header
        outer.addLayout(header)
        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        outer.addLayout(self.body)


class _Radio(QWidget):
    """Painted radio dot (mockup)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.checked = False
        self.setFixedSize(22, 22)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme.c("#171717")), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(2, 2, 18, 18))
        if self.checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.c("#171717")))
            painter.drawEllipse(QPointF(11, 11), 5, 5)
        painter.end()


class ModeOption(QFrame):
    """One big option of the mode choice: (●) Top videos [30]  |  (○) All videos."""

    clicked = Signal()

    def __init__(self, text: str, with_field: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DlModeOption")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(56)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 0, 14, 0)
        row.setSpacing(12)
        self.radio = _Radio()
        row.addWidget(self.radio)
        self.label = QLabel(text)
        self.label.setObjectName("DlModeText")
        row.addWidget(self.label, stretch=1)
        self.field: CountSpinBox | None = None
        if with_field:
            self.field = CountSpinBox(1, sf.ALL_SCAN_CAP, 5, sf.DEFAULT_TOP_N)     # v1.52.0: arrows + typing
            self.field.setObjectName("DlModeField")
            self.field.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.field.setFixedSize(84, 36)
            self.field.setToolTip("How many of the newest videos (profile order) are read. Arrows step by 5, or type a number")
            row.addWidget(self.field)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        self.radio.checked = active
        self.radio.update()
        self.setProperty("active", active)
        for widget in (self, self.label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        self.clicked.emit()
        super().mousePressEvent(event)


class VideoSelectionCard(DlCard):
    """(1) Video Selection & Filters. ``filter()`` / ``set_filter()``; the filter is saved with "Save changes"
    (``save()``), Resolution at once. ``form`` = self (the v1.48 ``ScrapeDefaultsCard.form`` name)."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__("filter", "Video selection", "Which videos to fetch, and how they are sorted", parent)
        self.form = self
        modes = QHBoxLayout()
        modes.setSpacing(14)
        self.top_option = ModeOption("Top videos", with_field=True)
        self.all_option = ModeOption("All videos")
        self.top_field = self.top_option.field
        self.top_option.clicked.connect(lambda: self.set_mode(sf.TOP))
        self.all_option.clicked.connect(lambda: self.set_mode(sf.ALL))
        self.top_field.valueChanged.connect(lambda _v: (self.set_mode(sf.TOP), self.changed.emit()))
        modes.addWidget(self.top_option, stretch=1)
        modes.addWidget(self.all_option, stretch=1)
        self.body.addLayout(modes)
        self.mode = sf.TOP
        counts = QGridLayout()
        counts.setHorizontalSpacing(18)
        counts.setVerticalSpacing(6)
        self.fields: dict[str, CountSpinBox] = {}
        # v1.52.0: spin boxes (key, icon, caption, special text, maximum, step, note)
        specs = (("max_videos", "layers", "Max videos", "∞", sf.ALL_SCAN_CAP, 5, "after filtering"),
                 ("min_views", "eye", "Min views", "", sf.MAX_COUNT, 1000, ""),
                 ("min_likes", "thumbs-up", "Min likes", "", sf.MAX_COUNT, 100, ""))
        for column, (key, icon_name, caption, special, maximum, step, note) in enumerate(specs):
            counts.addWidget(_icon_label(icon_name, caption), 0, column)
            field = CountSpinBox(0, maximum, step, 0)
            field.setObjectName("DlSpin")
            field.setFixedHeight(38)
            field.setMinimumWidth(96)     # a 2,000,000,000 maximum must not widen the card (two-column reflow)
            if special:
                field.setSpecialValueText(special)     # 0 = ∞ = no limit
            field.setToolTip(f"Arrows step by {step:,}, or type a number like 500, 10K or 1.5M. Empty / 0 = "
                             + ("no limit (∞)" if special else "off"))
            field.valueChanged.connect(lambda _v: self.changed.emit())
            self.fields[key] = field
            counts.addWidget(field, 1, column)
            if note:
                counts.addWidget(_hint(note), 2, column)
            counts.setColumnStretch(column, 1)
        self.body.addLayout(counts)
        rows = QGridLayout()
        rows.setHorizontalSpacing(14)
        rows.setVerticalSpacing(12)
        # v1.58.0: Resolution moved to the "Quality" card (segmented 720p | 1080p | Best); this combo stays as the
        # hidden model of the value (v1.49 API) and follows that card.
        self.resolution_combo = QComboBox(self)
        self.resolution_combo.hide()
        self.resolution_combo.setObjectName("DlCombo")
        self.resolution_combo.setFixedHeight(38)
        for key, text in ds.RESOLUTIONS:
            self.resolution_combo.addItem(text, key)
        self.resolution_combo.setCurrentIndex(max(0, self.resolution_combo.findData(ds.resolution())))
        self.resolution_combo.currentIndexChanged.connect(
            lambda _i: ds.set_resolution(self.resolution_combo.currentData()))
        self.resolution_combo.setToolTip("Best quality up to this height (a smaller one only when nothing fits)")
        rows.addWidget(_icon_label("sort", "Sort"), 1, 0)
        self.sort = Segment([(sf.SORT_NEWEST, "Newest"), (sf.SORT_VIEWS, "Most views")], sf.SORT_NEWEST, height=44)
        self.sort.setToolTip("Newest = profile order. Most views sorts the kept videos (Top N sorts those N).")
        self.sort.changed.connect(lambda _v: self.changed.emit())
        rows.addWidget(self.sort, 1, 1, 1, 2)
        rows.setColumnMinimumWidth(0, 130)
        rows.setColumnStretch(1, 1)
        self.body.addLayout(rows)
        arrows = spin_arrow_style("DlSpin", "DlModeField")
        if arrows:
            self.setStyleSheet(arrows)
        self.set_filter(sf.default_filter())

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in (sf.TOP, sf.ALL) else sf.TOP
        self.top_option.set_active(self.mode == sf.TOP)
        self.all_option.set_active(self.mode == sf.ALL)
        field = self.fields.get("max_videos")
        if field is not None:
            field.setEnabled(self.mode == sf.ALL)
            field.setToolTip("Keep at most N videos after filtering (All videos; with a filter: the first N matching)")
        self.changed.emit()

    def set_filter(self, flt: sf.ScrapeFilter) -> None:
        flt = flt.normalized()
        for spin, value in [(self.top_field, flt.top_n)] + [(self.fields[k], getattr(flt, k)) for k in self.fields]:
            spin.blockSignals(True)               # programmatic: no "changed" / mode switch (as setText did)
            spin.setValue(value)
            spin.blockSignals(False)
        self.sort.set_value(flt.sort)
        self.set_mode(flt.mode)

    def filter(self) -> sf.ScrapeFilter:
        for spin in [self.top_field, *self.fields.values()]:
            spin.interpretText()                  # a number still being typed counts
        top = self.top_field.value() or sf.DEFAULT_TOP_N
        return sf.ScrapeFilter(mode=self.mode, top_n=top,
                               max_videos=self.fields["max_videos"].value(),
                               min_views=self.fields["min_views"].value(),
                               min_likes=self.fields["min_likes"].value(),
                               sort=self.sort.value() or sf.SORT_NEWEST).normalized()

    def reload(self) -> None:
        self.set_filter(sf.default_filter())
        self.resolution_combo.blockSignals(True)
        self.resolution_combo.setCurrentIndex(max(0, self.resolution_combo.findData(ds.resolution())))
        self.resolution_combo.blockSignals(False)


class QualityCard(DlCard):
    """v1.58.0 (2) Quality: the download resolution as a segmented control (saved at once, like before)."""

    ORDER = (("720", "720p"), ("1080", "1080p"), ("best", "Best"))

    def __init__(self, combo: QComboBox | None = None, parent: QWidget | None = None):
        super().__init__("hd", "Quality", "Best quality up to this height (a smaller one only when nothing fits)",
                         parent)
        from app.widgets.settings_ui import Segmented

        self.combo = combo
        self.segment = Segmented(self.ORDER, ds.resolution(), height=44)
        self.segment.setToolTip("1080p is recommended")
        self.segment.changed.connect(self._picked)
        self.body.addWidget(self.segment)

    def _picked(self, key: str) -> None:
        ds.set_resolution(key)
        if self.combo is not None:
            self.combo.blockSignals(True)
            self.combo.setCurrentIndex(max(0, self.combo.findData(key)))
            self.combo.blockSignals(False)

    def reload(self) -> None:
        self.segment.set_current(ds.resolution())


class DownloadsSettingsCard(DlCard):
    """(2) Downloads: master folder + Browse, folder structure, the ONE parallel downloads control (1-8, default 3).
    Saved at once."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("download", "Downloads", "Where and how videos are saved", parent)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.addWidget(_icon_label("folder", "Master folder"), 0, 0)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        self.folder_field = _field(ds.default_master_folder())
        self.folder_field.setText(ds.master_folder())
        self.folder_field.editingFinished.connect(self._save_folder)
        folder_row.addWidget(self.folder_field, stretch=1)
        self.browse_button = QPushButton("Browse…")
        self.browse_button.setObjectName("DlButton")
        self.browse_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_button.setFixedHeight(38)
        self.browse_button.clicked.connect(self.browse)
        folder_row.addWidget(self.browse_button)
        grid.addLayout(folder_row, 0, 1)
        grid.addWidget(_icon_label("sitemap", "Folder structure"), 1, 0)
        self.structure_combo = QComboBox()
        self.structure_combo.setObjectName("DlCombo")
        self.structure_combo.setFixedHeight(38)
        for key, text, _hint_text in ds.STRUCTURES:
            self.structure_combo.addItem(text, key)
        self.structure_combo.setCurrentIndex(max(0, self.structure_combo.findData(ds.folder_structure())))
        self.structure_combo.currentIndexChanged.connect(self._save_structure)
        grid.addWidget(self.structure_combo, 1, 1)
        self.structure_hint = _hint("")
        grid.addWidget(self.structure_hint, 2, 1)
        grid.addWidget(_icon_label("download", "Parallel downloads"), 3, 0)
        from app.widgets.scrape_settings_ui import ParallelControl

        self.parallel = ParallelControl()
        self.parallel_slider = self.parallel.parallel_slider
        self.parallel_spin = self.parallel.parallel_spin
        grid.addWidget(self.parallel, 3, 1)
        grid.addWidget(_hint(f"Default {ds.DEFAULT_PARALLEL} · max {ds.MAX_PARALLEL}"), 4, 1)
        grid.setColumnMinimumWidth(0, 170)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)
        self._structure_hint()

    def _structure_hint(self) -> None:
        key = self.structure_combo.currentData()
        text = next((hint for k, _t, hint in ds.STRUCTURES if k == key), "")
        self.structure_hint.setText(text + "   ·  uploaded videos move to  …\\Uploaded\\  (never deleted)")

    def _save_structure(self, _index: int) -> None:
        ds.set_folder_structure(self.structure_combo.currentData())
        self._structure_hint()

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
        self.parallel.reload()
        self.structure_combo.blockSignals(True)
        self.structure_combo.setCurrentIndex(max(0, self.structure_combo.findData(ds.folder_structure())))
        self.structure_combo.blockSignals(False)
        self._structure_hint()


class FileCaptionCard(DlCard):
    """v1.59.3 (owner: Clipro's "General Download Settings"): File Format, Caption Length, Limit Hashtags, Remove
    @mention - ``app.services.caption_format`` (logic copied from Clipro). Saved at once."""

    def __init__(self, parent: QWidget | None = None):
        from app.services import caption_format as cf
        from app.widgets.settings_ui import Toggle

        super().__init__("file", "File & caption", "How the video file and its caption are saved", parent)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.addWidget(_icon_label("file", "File format"), 0, 0)
        self.format_combo = QComboBox()
        self.format_combo.setObjectName("DlCombo")
        self.format_combo.setFixedHeight(38)
        for value, text in cf.FILE_FORMATS:
            self.format_combo.addItem(text, value)
        self.format_combo.setToolTip("Where the caption goes: a .txt next to the video, the video's file name, or "
                                     "nowhere (Video ID Only skips the caption pipeline)")
        self.format_combo.currentIndexChanged.connect(
            lambda _i: cf.set_caption_mode(int(self.format_combo.currentData())))
        grid.addWidget(self.format_combo, 0, 1, 1, 3)
        grid.addWidget(_icon_label("expand", "Caption length"), 1, 0)
        self.length_combo = QComboBox()
        self.length_combo.setObjectName("DlCombo")
        self.length_combo.setFixedHeight(38)
        self.length_combo.setToolTip("Used by AI captions and the original caption (.txt / file name); a word or "
                                     "hashtag is never cut in half")
        self.length_combo.currentIndexChanged.connect(self._save_length)
        grid.addWidget(self.length_combo, 1, 1)
        grid.addWidget(_icon_label("hash", "Limit hashtags"), 1, 2)
        self.hashtag_spin = CountSpinBox(0, cf.MAX_HASHTAGS, 1, 0)
        self.hashtag_spin.setObjectName("DlSpin")
        self.hashtag_spin.setFixedHeight(38)
        self.hashtag_spin.setFixedWidth(96)
        self.hashtag_spin.setSpecialValueText("All")
        self.hashtag_spin.setToolTip("0 = keep all hashtags. AI captions use 1-3 (3 when 0 or more than 3)")
        self.hashtag_spin.valueChanged.connect(lambda value: cf.set_hashtag_limit(int(value)))
        grid.addWidget(self.hashtag_spin, 1, 3)
        grid.addWidget(_icon_label("at-sign", "Remove @mention"), 2, 0)
        self.mention_toggle = Toggle(False)
        self.mention_toggle.setToolTip("Removes @names from the caption")
        self.mention_toggle.toggled.connect(cf.set_remove_mention)
        grid.addWidget(self.mention_toggle, 2, 1, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnMinimumWidth(0, 170)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)
        arrows = spin_arrow_style("DlSpin")
        if arrows:
            self.setStyleSheet(arrows)
        self.reload()

    def _save_length(self, _index: int) -> None:
        value = self.length_combo.currentData()
        if value:
            ds.set_caption_value("limit", int(value))

    def reload(self) -> None:
        from app.services import caption_format as cf

        widgets = (self.format_combo, self.length_combo, self.hashtag_spin, self.mention_toggle)
        for widget in widgets:
            widget.blockSignals(True)
        self.format_combo.setCurrentIndex(max(0, self.format_combo.findData(cf.get_caption_mode())))
        current = cf.get_caption_length()
        self.length_combo.clear()
        for value in sorted(set(cf.LENGTHS) | {current}):
            self.length_combo.addItem(f"{value} characters", value)
        self.length_combo.setCurrentIndex(max(0, self.length_combo.findData(current)))
        self.hashtag_spin.setValue(cf.get_hashtag_limit())
        self.mention_toggle.setChecked(cf.is_remove_mention_enabled())
        for widget in widgets:
            widget.blockSignals(False)


class DownloadTabPanel(QWidget):
    """Settings > Download. v1.58.0 redesign: two columns when wide (Video selection + Quality | Downloads + Caption
    pipeline), one column when narrow. The filter is saved by the page's sticky "Save changes" bar (``save()``); the
    old footer button stays as a hidden alias (v1.48 tests / callers)."""

    changed = Signal()

    TWO_COLUMN_WIDTH = 860          # v1.58.0: two columns from ~1280 px windows (was 1100)
    saved = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DownloadTabPanel")
        self.filter_card = VideoSelectionCard()
        self.quality_card = QualityCard(self.filter_card.resolution_combo)
        self.downloads_card = DownloadsSettingsCard()
        self.file_card = FileCaptionCard()                # v1.59.3 Clipro File Format / length / hashtags / @
        self.captions_card = CaptionCard()
        self.footer = QWidget()
        footer = QHBoxLayout(self.footer)
        footer.setContentsMargins(0, 0, 0, 0)
        self.saved_label = QLabel("")
        self.saved_label.setObjectName("ScrapeSavedText")
        footer.addWidget(self.saved_label, stretch=1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.save_button = QPushButton("Save changes")
        self.save_button.setObjectName("ScrapeSaveButton")
        self.save_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_button.setFixedHeight(46)
        self.save_button.setToolTip("Saves the video selection filter (the other settings are saved at once)")
        self.save_button.clicked.connect(self.save)
        footer.addWidget(self.save_button)
        self.filter_card.save_button = self.save_button          # v1.48 names (tests / callers)
        self.filter_card.saved_label = self.saved_label
        self.filter_card.save = self.save
        self.filter_card.changed.connect(lambda: self.saved_label.setText(""))
        self.filter_card.changed.connect(self.changed)
        self.footer.hide()                                         # v1.58.0: the page's bottom bar saves
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(14)
        # v1.58.0: the layout must not force the two-column width as the panel minimum, or the settings scroll area
        # never hands it a narrow width and it never drops to one column (horizontal scroll instead).
        self.grid.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._columns = 0
        self._place(2)

    def cards(self) -> list[QWidget]:
        return [self.filter_card, self.quality_card, self.downloads_card, self.file_card, self.captions_card]

    def _min(self, widget: QWidget) -> int:
        return max(widget.minimumSizeHint().width(), widget.minimumWidth())

    def two_column_minimum(self) -> int:
        left = max(self._min(self.filter_card), self._min(self.quality_card), self._min(self.file_card))
        right = max(self._min(self.downloads_card), self._min(self.captions_card))
        return left + right + self.grid.horizontalSpacing()

    def one_column_minimum(self) -> int:
        return max(self._min(card) for card in self.cards())

    def minimumSizeHint(self):  # noqa: N802 - Qt name; v1.58.0: the scroll area may narrow us to one column
        hint = super().minimumSizeHint()
        hint.setWidth(self.one_column_minimum())
        return hint

    def _place(self, columns: int) -> None:
        if columns == self._columns:
            return
        self._columns = columns
        for widget in (*self.cards(), self.footer):
            self.grid.removeWidget(widget)
        for row in range(7):
            self.grid.setRowStretch(row, 0)
        top = Qt.AlignmentFlag.AlignTop
        if columns == 2:
            self.grid.addWidget(self.filter_card, 0, 0, alignment=top)
            self.grid.addWidget(self.quality_card, 1, 0, alignment=top)
            self.grid.addWidget(self.file_card, 2, 0, alignment=top)
            self.grid.addWidget(self.downloads_card, 0, 1, alignment=top)
            self.grid.addWidget(self.captions_card, 1, 1, 3, 1, alignment=top)
            self.grid.addWidget(self.footer, 4, 1)
            self.grid.setRowStretch(3, 1)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            for row, widget in enumerate((*self.cards(), self.footer)):
                self.grid.addWidget(widget, row, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        from app import ui_scale

        wide = ui_scale.design_width(self.width()) >= self.TWO_COLUMN_WIDTH and self.width() >= self.two_column_minimum()
        self._place(2 if wide else 1)

    # ---------------------------------------------------------------- v1.58.0 page bottom-bar contract
    def has_changes(self) -> bool:
        return self.filter_card.filter() != sf.default_filter()

    def reset_defaults(self) -> None:
        self.filter_card.set_filter(sf.ScrapeFilter())
        self.changed.emit()

    def save(self) -> None:
        sf.save_default_filter(self.filter_card.filter())
        self.filter_card.set_filter(sf.default_filter())
        self.saved_label.setText("Saved")
        self.saved.emit()

    def reload(self) -> None:
        self.filter_card.reload()
        self.quality_card.reload()
        self.downloads_card.reload()
        self.file_card.reload()
        self.captions_card.reload()
