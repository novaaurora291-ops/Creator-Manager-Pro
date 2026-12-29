"""Add / Edit Creator dialog (2026-12-03 redesign; v1.6.0 bulk Auto Import).

v1.6.0: in Add mode the "Auto Import" tab is the bulk importer (`app/widgets/bulk_import.py`): many links,
any platform, persisted queue, background workers. The text below describes the single-creator form that is
still used by Manual Add, Edit (incl. the Instagram refetch panel) and Review before saving.

Auto Import: Instagram profile URL/username -> real fetch (app/services/instagram_profile.py) -> profile photo
saved locally -> Gemini analysis of bio + 5 recent reel captions (app/services/creator_analysis.py).
Manual Add: every field typed by the user, photo picked from the PC.
All auto-filled fields stay editable; "Keep manually edited fields" protects user edits on Reanalyze.
Nothing here is simulated: every failure is shown and the user can finish the form manually.
"""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app import gemini_config
from app.data.sample_data import (
    AUDIO_NON_VOICE_OVER,
    AUDIO_VOICE_OVER,
    COUNTRY_UNKNOWN,
    CREATOR_COUNTRIES,
    CREATOR_LANGUAGES,
    CREATOR_NICHES,
    CREATOR_PLATFORMS,
    CREATOR_STATUSES,
    HAIR_NICHES,
    Creator,
)
from app.resources.icons import icon, install_value_icons, platform_pixmap
from app.services.platforms import PLATFORM_LABELS, platform_from_url, platform_key, platform_label
from app.services.creator_analysis import AnalysisError, CreatorAnalysis, analyze_creator
from app.services.instagram_profile import (
    InstagramFetchError,
    InstagramProfile,
    download_image,
    fetch_instagram_profile,
    format_count,
    parse_instagram_username,
)
from app.storage.creator_store import display_username, normalize_username, photos_dir
from app.widgets.avatar import Avatar
from app.widgets.common import IconLabel

AUDIO_BOTH = "Both"
AUDIO_CHOICES = (AUDIO_VOICE_OVER, AUDIO_NON_VOICE_OVER, AUDIO_BOTH)


class CreatorComboBox(QComboBox):
    """Combo with the app's hand-drawn chevron (kept from the previous dialog)."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.c("#668E39" if self.underMouse() else "#171717")) if self.isEnabled() else QColor(theme.c("#A3A39B"))
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 17, self.height() / 2)
        painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
        painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()


# ---------------------------------------------------------------------- workers
class ImportWorker(QThread):
    """Fetch profile -> download photo -> (optional) Gemini analysis. Each step reports separately."""

    profileFetched = Signal(object)
    fetchFailed = Signal(str, str)
    photoSaved = Signal(str)
    photoFailed = Signal(str)
    analysisDone = Signal(object)
    analysisFailed = Signal(str)
    analysisSkipped = Signal(str)

    def __init__(self, username: str, analyze: bool, parent=None):
        super().__init__(parent)
        self.username = username
        self.analyze = analyze

    def run(self) -> None:
        try:
            profile = fetch_instagram_profile(self.username)
        except InstagramFetchError as error:
            self.fetchFailed.emit(str(error), error.kind)
            return
        self.profileFetched.emit(profile)
        if profile.picture_bytes or profile.profile_pic_url:
            target = photos_dir() / f"instagram_{profile.username}_{datetime.now():%Y%m%d%H%M%S}.jpg"
            try:
                if profile.picture_bytes:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(profile.picture_bytes)
                else:
                    download_image(profile.profile_pic_url, target)
                self.photoSaved.emit(str(target))
            except (InstagramFetchError, OSError) as error:
                self.photoFailed.emit(str(error))
        else:
            self.photoFailed.emit("This profile has no picture.")
        if not self.analyze:
            self.analysisSkipped.emit(gemini_config.not_ready_message() + " Fill niche & audio manually meanwhile.")
            return
        reels = profile.recent_reels(5)
        captions = [post.caption for post in reels]
        audio_hints = [_audio_hint(post) for post in reels]
        if profile.is_private and not captions:
            self.analysisSkipped.emit("Private account — no reels visible. Analyzed nothing; fill the fields manually.")
            return
        try:
            self.analysisDone.emit(analyze_creator(profile.biography, captions, profile.username, audio_hints=audio_hints))
        except AnalysisError as error:
            self.analysisFailed.emit(str(error))


def _audio_hint(post) -> str:
    """Instagram's own audio label for a reel: the creator's original sound or a licensed music track."""
    if post.audio_kind == "music":
        return f"licensed music track{(': ' + post.audio_title) if post.audio_title else ''}"
    if post.audio_kind == "original":
        return f"creator's original sound{(' (' + post.audio_title + ')') if post.audio_title else ''}"
    return ""


class AnalyzeWorker(QThread):
    analysisDone = Signal(object)
    analysisFailed = Signal(str)

    def __init__(self, bio: str, captions: list[str], username: str, parent=None, audio_hints: list[str] | None = None):
        super().__init__(parent)
        self.bio, self.captions, self.username = bio, captions, username
        self.audio_hints = audio_hints or []

    def run(self) -> None:
        try:
            self.analysisDone.emit(analyze_creator(self.bio, self.captions, self.username, audio_hints=self.audio_hints))
        except AnalysisError as error:
            self.analysisFailed.emit(str(error))


# ---------------------------------------------------------------------- small widgets
class StepIndicator(QWidget):
    COLORS = {"idle": "#A3A39B", "working": "#2F5E9E", "done": "#3E8E1C", "failed": "#B44A3E", "skipped": "#8A6A12"}

    def __init__(self, text: str, icon_name: str = "check-circle", parent: QWidget | None = None):
        super().__init__(parent)
        self._icon_name = icon_name
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        self.icon = QLabel()
        self.icon.setFixedSize(20, 20)
        layout.addWidget(self.icon)
        self.label = QLabel(text)
        self.label.setObjectName("StepLabel")
        layout.addWidget(self.label)
        self.state = ""
        self.set_state("idle", text)

    def set_state(self, state: str, text: str | None = None) -> None:
        self.state = state
        color = self.COLORS[state]
        name = {"failed": "close", "skipped": "info", "working": "refresh"}.get(state, self._icon_name)
        self.icon.setPixmap(icon(name, color, 20).pixmap(20, 20))
        if text is not None:
            self.label.setText(text)
        weight = 600 if state in ("done", "working") else 500
        tint = "#5B4FD6" if self._icon_name == "sparkle" and state == "done" else "#171717" if state != "idle" else "#77776F"
        self.label.setStyleSheet(f"font-size:12px;font-weight:{weight};color:{tint};")


class AiBadge(QLabel):
    def __init__(self, parent: QWidget | None = None):
        super().__init__("✦ AI suggested", parent)
        self.setObjectName("AiBadge")
        self.setFixedHeight(24)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setVisible(False)


class SubNicheChips(QFrame):
    """Chip-style multi-select for sub-niches of the current main niche."""

    changed = Signal()
    userChanged = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ChipsField")
        self.setMinimumHeight(36)
        self._main = ""
        self._selected: list[str] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 4, 3)
        layout.setSpacing(6)
        self.chips_host = QWidget()
        self.chips_layout = QHBoxLayout(self.chips_host)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(6)
        layout.addWidget(self.chips_host, stretch=1)
        self.placeholder = QLabel("Select sub-niches")
        self.placeholder.setObjectName("ChipsPlaceholder")
        layout.addWidget(self.placeholder, stretch=1)
        self.menu_button = QToolButton()
        self.menu_button.setObjectName("ChipsMenuButton")
        self.menu_button.setIcon(icon("chevron-down", size=16))
        self.menu_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.menu_button.clicked.connect(self._open_menu)
        layout.addWidget(self.menu_button)

    def _options(self) -> list[str]:
        return list(HAIR_NICHES.get(self._main, ()))

    def set_main_niche(self, niche: str) -> None:
        if niche == self._main:
            return
        self._main = niche
        self._selected = [value for value in self._selected if value in self._options()]
        self._render()
        self.changed.emit()

    def set_sub_niches(self, values) -> None:
        allowed = self._options()
        self._selected = [value for value in allowed if value in set(values)]
        self._render()

    def sub_niches(self) -> tuple[str, ...]:
        return tuple(self._selected)

    def _toggle(self, value: str, checked: bool) -> None:
        if checked and value not in self._selected:
            self._selected.append(value)
        elif not checked and value in self._selected:
            self._selected.remove(value)
        self._selected = [item for item in self._options() if item in self._selected]
        self._render()
        self.changed.emit()
        self.userChanged.emit()

    def _open_menu(self) -> None:
        options = self._options()
        menu = QMenu(self)
        if not options:
            action = menu.addAction("No sub-niches for this niche")
            action.setEnabled(False)
        for value in options:
            action = menu.addAction(value)
            action.setCheckable(True)
            action.setChecked(value in self._selected)
            action.toggled.connect(lambda checked, item=value: self._toggle(item, checked))
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _render(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for value in self._selected:
            chip = QFrame()
            chip.setObjectName("Chip")
            row = QHBoxLayout(chip)
            row.setContentsMargins(8, 2, 3, 2)
            row.setSpacing(3)
            text = QLabel(value.replace("&", "&&"))
            text.setObjectName("ChipText")
            row.addWidget(text)
            remove = QToolButton()
            remove.setObjectName("ChipRemove")
            remove.setText("×")
            remove.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            remove.clicked.connect(lambda checked=False, item=value: self._toggle(item, False))
            row.addWidget(remove)
            self.chips_layout.addWidget(chip)
        self.chips_layout.addStretch()
        has = bool(self._selected)
        self.chips_host.setVisible(has)
        self.placeholder.setVisible(not has)
        self.placeholder.setText("Select sub-niches" if self._options() else "No sub-niches for this niche")
        self.menu_button.setEnabled(bool(self._options()))


# ---------------------------------------------------------------------- dialog
class CreatorDialog(QDialog):
    """Add mode: "Auto Import" = bulk import (BulkImportPanel + persisted queue), "Manual Add" = the form.
    Edit / review mode: the single-creator form with the Instagram refetch panel (unchanged behaviour)."""

    def __init__(self, creator: Creator | None = None, parent: QWidget | None = None, duplicate_check=None,
                 queue=None, review: bool = False):
        super().__init__(parent)
        self.creator = creator
        self.editing = creator is not None
        self.review = review and creator is not None
        self.bulk_mode = not self.editing
        self.duplicate_check = duplicate_check  # callable(platform, username) -> str | None
        self.ai_analysis: dict = {}
        self._profile: InstagramProfile | None = None
        self._downloaded_photos: list[str] = []
        self._photo_path = creator.photo_path if creator else ""
        self._profile_url = creator.profile_url if creator else ""
        self._source = creator.source if creator and creator.source != "demo" else "manual"
        self._manual_fields: set[str] = set()
        self._applying = False
        self._worker: QThread | None = None
        self._body_mode = ""
        self.mode = ""

        self.setObjectName("CreatorDialog")
        self.setModal(True)
        if self.review:
            self.setWindowTitle("Review Creator - Creator Manager Pro")
        else:
            self.setWindowTitle(("Edit Creator" if self.editing else "Bulk Import") + " - Creator Manager Pro")
        self.setMinimumSize(640, 600)
        if self.bulk_mode:  # v1.10.0: URL Queue | Import Results side by side needs ~1280 px (stacked below 1100)
            screen = QGuiApplication.primaryScreen()
            area = screen.availableGeometry() if screen is not None else None
            self.resize(min(1280, area.width() - 40) if area else 1280, min(880, area.height() - 40) if area else 880)
        else:
            self.resize(880, 860)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QWidget()
        header.setObjectName("CreatorDialogHost")
        head = QVBoxLayout(header)
        head.setContentsMargins(26, 18, 26, 10)
        head.setSpacing(4)
        if self.review:
            heading = "Review Creator"
            sub = "Check the imported details, edit anything, then save."
        elif self.editing:
            heading, sub = "Edit Creator", "Update details, refetch the profile or reanalyze with Gemini."
        else:
            heading, sub = "Add New Creator", "Import multiple creators and automatically analyze their profiles."
        title = QLabel(heading)
        title.setObjectName("DialogTitle")
        head.addWidget(title)
        subtitle = QLabel(sub)
        subtitle.setObjectName("DialogSubtitle")
        head.addWidget(subtitle)
        head.addSpacing(10)
        self.mode_tabs = self._build_mode_tabs()
        head.addWidget(self.mode_tabs)
        self.mode_tabs.setVisible(not self.review)
        outer.addWidget(header)

        # ---- manual / edit form (scrolls)
        scroll = QScrollArea()
        scroll.setObjectName("CreatorDialogScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.manual_scroll = scroll
        host = QWidget()
        host.setObjectName("CreatorDialogHost")
        scroll.setWidget(host)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(26, 6, 26, 12)
        layout.setSpacing(14)
        self.import_panel = self._build_import_panel()
        layout.addWidget(self.import_panel)
        self.duplicate_banner = QLabel()
        self.duplicate_banner.setObjectName("DuplicateBanner")
        self.duplicate_banner.setWordWrap(True)
        self.duplicate_banner.setVisible(False)
        layout.addWidget(self.duplicate_banner)

        self.body = QWidget()
        self.body_grid = QGridLayout(self.body)
        self.body_grid.setContentsMargins(0, 0, 0, 0)
        self.body_grid.setHorizontalSpacing(12)
        self.body_grid.setVerticalSpacing(12)
        self.profile_card = self._build_profile_card()
        self.form_card = self._build_form_card()
        layout.addWidget(self.body)
        layout.addWidget(self._build_ai_bar())
        layout.addStretch()

        footer = QFrame()
        footer.setObjectName("DialogFooter")
        buttons = QHBoxLayout(footer)
        buttons.setContentsMargins(26, 10, 26, 16)
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.setFixedSize(92, 40)
        cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        submit_text = "Save Creator" if self.review else "Save Changes" if self.editing else "Add Creator"
        self.submit_button = QPushButton(submit_text)
        self.submit_button.setObjectName("PrimaryButton")
        self.submit_button.setFixedHeight(40)
        self.submit_button.setMinimumWidth(130)
        self.submit_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.submit_button.clicked.connect(self.accept)
        buttons.addWidget(self.submit_button)
        self.manual_footer = footer

        self.bulk = None
        if self.bulk_mode:
            from app.services.import_queue import import_queue
            from app.widgets.bulk_import import BulkImportPanel

            self.queue = queue if queue is not None else import_queue()
            exists = (lambda platform, name: bool(duplicate_check(platform, name))) if duplicate_check else None
            self.bulk = BulkImportPanel(self.queue, exists, self)
            self.bulk.closeRequested.connect(self.reject)
            for button in self.bulk.footer.findChildren(QPushButton) + self.bulk.findChildren(QPushButton):
                button.setAutoDefault(False)
            bulk_scroll = QScrollArea()
            bulk_scroll.setObjectName("CreatorDialogScroll")
            bulk_scroll.setWidgetResizable(True)
            bulk_scroll.setFrameShape(QFrame.Shape.NoFrame)
            bulk_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            bulk_host = QWidget()
            bulk_host.setObjectName("CreatorDialogHost")
            bulk_layout = QVBoxLayout(bulk_host)
            bulk_layout.setContentsMargins(26, 6, 26, 6)
            bulk_layout.addWidget(self.bulk)
            bulk_scroll.setWidget(bulk_host)
            self.bulk_scroll = bulk_scroll
            self.pages = QStackedWidget()
            self.pages.addWidget(bulk_scroll)
            self.pages.addWidget(scroll)
            outer.addWidget(self.pages, stretch=1)
            self.footers = QStackedWidget()
            self.footers.setProperty("cmpNoScale", "size")  # v1.30.0: height measured from its scaled content
            self.footers.addWidget(self.bulk.footer)
            self.footers.addWidget(footer)
            self.footers.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            outer.addWidget(self.footers)
        else:
            outer.addWidget(scroll, stretch=1)
            outer.addWidget(footer)

        self._load_creator(creator)
        self.set_mode("manual" if self.editing else "auto")
        self._refresh_ai_bar()
        self._reflow(self.width())

    # ------------------------------------------------------------------ build
    def _build_mode_tabs(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("ModeTabs")
        row = QHBoxLayout(frame)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(3)
        group = QButtonGroup(self)
        group.setExclusive(True)
        self.auto_tab = QPushButton("  Auto Import")
        self.auto_tab.setIcon(icon("sparkle", size=18))
        self.manual_tab = QPushButton("  Manual Add")
        self.manual_tab.setIcon(icon("pencil", size=18))
        for button, mode in ((self.auto_tab, "auto"), (self.manual_tab, "manual")):
            button.setObjectName("ModeTab")
            button.setCheckable(True)
            button.setFixedHeight(40)
            button.setIconSize(QSize(18, 18))
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda checked=False, value=mode: self.set_mode(value))
            group.addButton(button)
            row.addWidget(button, stretch=1)
        return frame

    def _build_import_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("ImportPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(10)
        self.import_grid = QGridLayout()
        self.import_grid.setHorizontalSpacing(12)
        self.import_grid.setVerticalSpacing(4)
        self.import_platform = CreatorComboBox()
        self.import_platform.setObjectName("FormField")
        self.import_platform.addItems(CREATOR_PLATFORMS)
        install_value_icons(self.import_platform, "platform")   # v1.39.0: every option's brand logo, not just item 0
        self.import_platform.setMinimumHeight(40)
        self.import_platform.setMinimumWidth(170)
        url_label = QLabel("Profile URL or username")
        url_label.setObjectName("FieldCaption")
        self.url_input = QLineEdit()
        self.url_input.setObjectName("FormField")
        self.url_input.setPlaceholderText("https://www.instagram.com/username/  or  @username")
        self.url_input.setMinimumHeight(40)
        self.url_input.returnPressed.connect(self.fetch_profile)
        self.fetch_button = QPushButton("Fetch Profile")
        self.fetch_button.setObjectName("PrimaryButton")
        self.fetch_button.setFixedHeight(40)
        self.fetch_button.setMinimumWidth(124)
        self.fetch_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.fetch_button.clicked.connect(self.fetch_profile)
        self.import_grid.addWidget(url_label, 0, 1)
        self.import_grid.addWidget(self.import_platform, 1, 0)
        self.import_grid.addWidget(self.url_input, 1, 1)
        self.import_grid.addWidget(self.fetch_button, 1, 2)
        self.import_grid.setColumnStretch(1, 1)
        layout.addLayout(self.import_grid)

        self.steps = QFrame()
        self.steps.setObjectName("StepsRow")
        steps = QHBoxLayout(self.steps)
        steps.setContentsMargins(12, 7, 12, 7)
        steps.setSpacing(18)
        steps.addStretch()
        self.step_profile = StepIndicator("Profile not fetched")
        self.step_photo = StepIndicator("Photo not saved")
        self.step_ai = StepIndicator("AI analysis pending", "sparkle")
        steps.addWidget(self.step_profile)
        steps.addWidget(self.step_photo)
        divider = QFrame()
        divider.setObjectName("VDivider")
        divider.setFixedSize(1, 20)
        steps.addWidget(divider)
        steps.addWidget(self.step_ai)
        steps.addStretch()
        layout.addWidget(self.steps)
        self.import_error = QLabel()
        self.import_error.setObjectName("ImportError")
        self.import_error.setWordWrap(True)
        self.import_error.setVisible(False)
        layout.addWidget(self.import_error)
        return panel

    def _build_profile_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("ProfilePreviewCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        self.preview = Avatar(150, self.creator.avatar if self.creator else 0)
        layout.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.preview_name = QLabel("New creator")
        self.preview_name.setObjectName("PreviewName")
        self.preview_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_name.setWordWrap(True)
        layout.addWidget(self.preview_name)
        handle_row = QHBoxLayout()
        handle_row.setSpacing(6)
        handle_row.addStretch()
        self.preview_handle = QLabel("@username")
        self.preview_handle.setObjectName("PreviewHandle")
        handle_row.addWidget(self.preview_handle)
        self.preview_badge = IconLabel("globe", 20, "#8A8A80")   # v1.37.0: set to the form's platform below
        self.preview_badge.setObjectName("CreatorPreviewPlatformBadge")
        handle_row.addWidget(self.preview_badge)
        handle_row.addStretch()
        layout.addLayout(handle_row)
        stats = QHBoxLayout()
        stats.setSpacing(0)
        self.preview_followers = self._stat_block("—", "Followers")
        self.preview_posts = self._stat_block("—", "Posts")
        stats.addStretch()
        stats.addWidget(self.preview_followers[0])
        sep = QFrame()
        sep.setObjectName("VDivider")
        sep.setFixedSize(1, 34)
        stats.addSpacing(18)
        stats.addWidget(sep)
        stats.addSpacing(18)
        stats.addWidget(self.preview_posts[0])
        stats.addStretch()
        layout.addLayout(stats)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch()
        self.change_photo_button = QPushButton("  Change photo")
        self.change_photo_button.setObjectName("CardButton")
        self.change_photo_button.setIcon(icon("image", size=15))
        self.change_photo_button.setFixedHeight(32)
        self.change_photo_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.change_photo_button.clicked.connect(self.browse_photo)
        actions.addWidget(self.change_photo_button)
        self.open_profile_button = QPushButton("Open profile")
        self.open_profile_button.setObjectName("GeminiLink")
        self.open_profile_button.setIcon(icon("external-link", "#2F6FD6", 13))
        self.open_profile_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.open_profile_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.open_profile_button.clicked.connect(self.open_profile)
        actions.addWidget(self.open_profile_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.bio_label = QLabel("")
        self.bio_label.setObjectName("PreviewBio")
        self.bio_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bio_label.setWordWrap(True)
        layout.addWidget(self.bio_label)
        self.bio_edit = QPlainTextEdit()
        self.bio_edit.setObjectName("CookieEditor")
        self.bio_edit.setPlaceholderText("Bio (optional) — used for Gemini analysis")
        self.bio_edit.setFixedHeight(62)
        self.bio_edit.textChanged.connect(self._bio_changed)
        layout.addWidget(self.bio_edit)
        layout.addStretch()
        return card

    @staticmethod
    def _stat_block(value: str, caption: str) -> tuple[QWidget, QLabel]:
        widget = QWidget()
        column = QVBoxLayout(widget)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(1)
        number = QLabel(value)
        number.setObjectName("PreviewStat")
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(number)
        label = QLabel(caption)
        label.setObjectName("PreviewStatCaption")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(label)
        return widget, number

    def _build_form_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("CreatorFormCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(18, 14, 18, 14)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(9)
        self.form_grid = grid
        self.username_input = self._line_edit("username", "username")
        self.followers_input = self._line_edit("followers", "e.g. 48.2K")
        self.niche_input = self._combo(CREATOR_NICHES, "niche", editable=False)
        self.niche_badge = AiBadge()
        self.sub_niches_input = SubNicheChips()
        self.sub_niches_input.userChanged.connect(lambda: self._mark_manual("sub_niches"))
        self.sub_badge = AiBadge()
        self.niche_input.currentTextChanged.connect(self.sub_niches_input.set_main_niche)
        self.audio_input = self._combo(list(AUDIO_CHOICES), "audio")
        self.audio_input.setPlaceholderText("Select audio type")
        self.audio_badge = AiBadge()
        self.platform_input = self._combo(CREATOR_PLATFORMS, "platform")
        install_value_icons(self.platform_input, "platform")      # v1.39.0: shared logo mapping (options + value)
        self.platform_input.currentTextChanged.connect(self._update_handle_preview)
        self.import_platform.currentTextChanged.connect(self._update_handle_preview)   # v1.37.0 preview badge
        self.country_input = self._combo([COUNTRY_UNKNOWN, *CREATOR_COUNTRIES], "country", editable=True)
        install_value_icons(self.country_input, "country")        # v1.39.0: flags (Unknown / Other: neutral flag)
        self.country_badge = AiBadge()
        self.country_note = QLabel()
        self.country_note.setObjectName("FieldNote")
        self.country_note.setWordWrap(True)
        self.country_note.setVisible(False)
        self.language_input = self._combo(CREATOR_LANGUAGES, "language", editable=True)
        self.language_input.setCurrentIndex(-1)
        self.language_input.setPlaceholderText("Select language")
        self.language_badge = AiBadge()
        self.status_input = self._combo(CREATOR_STATUSES, "status")
        self.username_input.textChanged.connect(self._update_handle_preview)
        self.followers_input.textChanged.connect(lambda text: self.preview_followers[1].setText(text.strip() or "—"))

        rows = (
            ("Username *", self.username_input, None),
            ("Followers *", self.followers_input, None),
            ("Platform *", self.platform_input, None),
            ("Main Niche *", self.niche_input, self.niche_badge),
            ("Sub-Niches", self.sub_niches_input, self.sub_badge),
            ("Audio Type *", self.audio_input, self.audio_badge),
            ("Country", self.country_input, self.country_badge),
            ("", self.country_note, None),
            ("Content Language", self.language_input, self.language_badge),
            ("Status *", self.status_input, None),
        )
        self.platform_row_widgets = []
        for index, (label_text, field, badge) in enumerate(rows):
            label = QLabel(label_text)
            label.setObjectName("FormLabel")
            grid.addWidget(label, index, 0)
            if badge is not None:
                grid.addWidget(field, index, 1)
                grid.addWidget(badge, index, 2, alignment=Qt.AlignmentFlag.AlignVCenter)
            else:
                grid.addWidget(field, index, 1, 1, 2)
            if field is self.platform_input:
                self.platform_row_widgets = [label, field]
        grid.setColumnStretch(1, 1)
        return card

    def _build_ai_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("GeminiAnalysisBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 9, 16, 9)
        row.setSpacing(12)
        row.addWidget(IconLabel("sparkle", 20, "#6A5AE0"))
        title = QLabel("Gemini AI Analysis")
        title.setObjectName("AiBarTitle")
        row.addWidget(title)
        divider = QFrame()
        divider.setObjectName("VDivider")
        divider.setFixedSize(1, 20)
        row.addWidget(divider)
        self.ai_status = QLabel()
        self.ai_status.setObjectName("AiBarStatus")
        self.ai_status.setWordWrap(True)
        self.ai_status.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(self.ai_status, stretch=1)
        self.reanalyze_button = QPushButton("  Reanalyze")
        self.reanalyze_button.setObjectName("CardButton")
        self.reanalyze_button.setIcon(icon("refresh", size=15))
        self.reanalyze_button.setFixedHeight(32)
        self.reanalyze_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.reanalyze_button.clicked.connect(self.reanalyze)
        row.addWidget(self.reanalyze_button)
        self.keep_manual = QCheckBox("Keep manually edited fields")
        self.keep_manual.setObjectName("FilterCheckBox")
        self.keep_manual.setChecked(True)
        self.keep_manual.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        row.addWidget(self.keep_manual)
        return bar

    def _line_edit(self, name: str, placeholder: str) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName("FormField")
        field.setPlaceholderText(placeholder)
        field.setMinimumHeight(36)
        field.textEdited.connect(lambda _text, key=name: self._mark_manual(key))
        return field

    def _combo(self, values: list[str], name: str, editable: bool = False) -> QComboBox:
        field = CreatorComboBox()
        field.setObjectName("FormField")
        field.addItems(values)
        field.setEditable(editable)
        field.setMinimumHeight(36)
        field.activated.connect(lambda _index, key=name: self._mark_manual(key))
        if editable and field.lineEdit():
            field.lineEdit().textEdited.connect(lambda _text, key=name: self._mark_manual(key))
        return field

    # ------------------------------------------------------------------ state helpers
    def _mark_manual(self, key: str) -> None:
        if not self._applying:
            self._manual_fields.add(key)
            badge = {"niche": self.niche_badge, "sub_niches": self.sub_badge, "audio": self.audio_badge,
                     "country": self.country_badge, "language": self.language_badge}.get(key)
            if badge:
                badge.setVisible(False)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.auto_tab.setChecked(mode == "auto")
        self.manual_tab.setChecked(mode == "manual")
        if self.bulk_mode:
            self.pages.setCurrentIndex(0 if mode == "auto" else 1)
            self.footers.setCurrentIndex(0 if mode == "auto" else 1)
            self.footers.setFixedHeight(self.footers.currentWidget().sizeHint().height())
            self.import_panel.setVisible(False)
            for widget in self.platform_row_widgets:
                widget.setVisible(True)
            self.bio_label.setVisible(False)
            self.bio_edit.setVisible(True)
            self.setWindowTitle(("Bulk Import" if mode == "auto" else "Add Creator") + " - Creator Manager Pro")
            self._update_handle_preview()
            return
        self.import_panel.setVisible(mode == "auto")
        for widget in self.platform_row_widgets:
            widget.setVisible(mode == "manual")
        has_fetched_bio = mode == "auto" and self._profile is not None
        self.bio_label.setVisible(has_fetched_bio)
        self.bio_edit.setVisible(not has_fetched_bio)
        if mode == "auto":
            self.import_platform.setCurrentText(self.platform_input.currentText())

    def _form_platform(self) -> str:
        """Platform of the creator in the form: the Platform field, or the refetch combo in edit > Auto Import."""
        if self.bulk_mode or getattr(self, "mode", "manual") != "auto":
            return self.platform_input.currentText()
        return self.import_platform.currentText()

    def _load_creator(self, creator: Creator | None) -> None:
        self._applying = True
        if creator:
            self.username_input.setText(creator.username.lstrip("@"))
            self.followers_input.setText(creator.followers)
            if self.niche_input.findText(creator.niche) < 0:
                self.niche_input.addItem(creator.niche)
            self.niche_input.setCurrentText(creator.niche)
            self.sub_niches_input.set_main_niche(creator.niche)
            self.sub_niches_input.set_sub_niches(creator.sub_niches)
            self._set_audio(creator.audio_types)
            key = platform_key(creator.platform, creator.profile_url)
            if key:
                self.platform_input.setCurrentText(PLATFORM_LABELS[key])
            else:   # v1.37.0: unconfirmed platform stays blank (no silent Instagram); Save asks for one
                self.platform_input.setPlaceholderText("Select platform")
                self.platform_input.setCurrentIndex(-1)
            self.country_input.setCurrentText(creator.country or COUNTRY_UNKNOWN)
            if creator.language:
                self.language_input.setCurrentText(creator.language)
            self.status_input.setCurrentText(creator.status)
            self.bio_edit.setPlainText(creator.bio)
            self.preview_name.setText(creator.display_name or display_username(creator.username))
            self.preview_posts[1].setText(creator.posts or "—")
            if creator.photo_path:
                self.preview.set_image(creator.photo_path)
            if creator.profile_url:
                self.url_input.setText(creator.profile_url)
        else:
            self.sub_niches_input.set_main_niche(self.niche_input.currentText())
            self.status_input.setCurrentText("Active")
            self.country_input.setCurrentText(COUNTRY_UNKNOWN)
            self.audio_input.setCurrentIndex(-1)
        self._applying = False
        self._update_handle_preview()
        self.open_profile_button.setEnabled(bool(self._profile_url))

    def _set_audio(self, values) -> None:
        values = set(values)
        if {AUDIO_VOICE_OVER, AUDIO_NON_VOICE_OVER} <= values:
            self.audio_input.setCurrentText(AUDIO_BOTH)
        elif AUDIO_VOICE_OVER in values:
            self.audio_input.setCurrentText(AUDIO_VOICE_OVER)
        elif AUDIO_NON_VOICE_OVER in values:
            self.audio_input.setCurrentText(AUDIO_NON_VOICE_OVER)
        else:
            self.audio_input.setCurrentIndex(-1)

    def _audio_types(self) -> tuple[str, ...]:
        value = self.audio_input.currentText() if self.audio_input.currentIndex() >= 0 else ""
        if value == AUDIO_BOTH:
            return (AUDIO_VOICE_OVER, AUDIO_NON_VOICE_OVER)
        return (value,) if value else ()

    def _current_platform(self) -> str:
        return self._form_platform()

    def _update_handle_preview(self, *_args) -> None:
        name = self.username_input.text().strip().lstrip("@")
        self.preview_handle.setText(f"@{name}" if name else "@username")
        if not self._profile and not (self.creator and self.creator.display_name):
            self.preview_name.setText(f"@{name}" if name else "New creator")
        platform = self._form_platform()
        self.preview_badge.setPixmap(platform_pixmap(platform, 20))
        self.preview_badge.setToolTip(platform_label(platform))
        self._check_duplicate()

    def _bio_changed(self) -> None:
        if not self._profile:
            self.bio_label.setText(self.bio_edit.toPlainText().strip())

    def _check_duplicate(self) -> str | None:
        username = self.username_input.text().strip()
        message = None
        if username and self.duplicate_check:
            message = self.duplicate_check(self._form_platform(), username)
        self.duplicate_banner.setText(message or "")
        self.duplicate_banner.setVisible(bool(message))
        return message

    def _refresh_ai_bar(self, text: str | None = None) -> None:
        ready = gemini_config.backend_ready()
        if text is not None:
            self.ai_status.setText(text)
        elif self.ai_analysis.get("reels_analyzed") is not None and self.ai_analysis:
            self.ai_status.setText(f"Analyzed {self.ai_analysis.get('reels_analyzed', 0)} recent reels · {self.ai_analysis.get('model', '')}")
        elif not ready:
            self.ai_status.setText(gemini_config.not_ready_message())
        else:
            self.ai_status.setText("Fetch a profile or add a bio, then Reanalyze.")
        busy = self._worker is not None and self._worker.isRunning()
        self.reanalyze_button.setEnabled(ready and not busy)

    def _set_busy(self, busy: bool) -> None:
        self.fetch_button.setEnabled(not busy)
        self.fetch_button.setText("Fetching…" if busy else "Fetch Profile")
        self.url_input.setEnabled(not busy)
        self.import_platform.setEnabled(not busy)
        self.submit_button.setEnabled(not busy)
        self._refresh_ai_bar(self.ai_status.text())

    # ------------------------------------------------------------------ auto import
    def fetch_profile(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        platform = self.import_platform.currentText()
        self.import_error.setVisible(False)
        if platform != "Instagram":
            self._show_import_error(f"Auto Import currently supports Instagram only. Switch to Manual Add to add this {platform} creator.")
            return
        try:
            username = parse_instagram_username(self.url_input.text())
        except InstagramFetchError as error:
            self._show_import_error(str(error))
            return
        if self.duplicate_check:
            message = self.duplicate_check("Instagram", username)
            if message and not (self.editing and normalize_username(self.creator.username) == username):
                self._show_import_error(message)
                self.duplicate_banner.setText(message)
                self.duplicate_banner.setVisible(True)
                return
        self.step_profile.set_state("working", "Fetching profile…")
        self.step_photo.set_state("idle", "Photo not saved")
        analyze = gemini_config.backend_ready()
        self.step_ai.set_state("idle" if analyze else "skipped", "AI analysis pending" if analyze else "Gemini not connected")
        worker = ImportWorker(username, analyze, self)
        worker.profileFetched.connect(self._on_profile)
        worker.fetchFailed.connect(self._on_fetch_failed)
        worker.photoSaved.connect(self._on_photo_saved)
        worker.photoFailed.connect(lambda message: self.step_photo.set_state("failed", "Photo not saved"))
        worker.photoFailed.connect(lambda message: self._show_import_error(message + " You can choose a photo with Change photo."))
        worker.analysisDone.connect(self._on_analysis)
        worker.analysisFailed.connect(self._on_analysis_failed)
        worker.analysisSkipped.connect(lambda message: (self.step_ai.set_state("skipped", "AI analysis skipped"), self._refresh_ai_bar(message)))
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        self._set_busy(True)
        worker.start()

    def _show_import_error(self, message: str) -> None:
        self.import_error.setText(message)
        self.import_error.setVisible(True)

    def _on_fetch_failed(self, message: str, kind: str) -> None:
        self.step_profile.set_state("failed", "Profile not fetched")
        self.step_ai.set_state("idle", "AI analysis pending")
        hint = "" if kind == "invalid" else " You can switch to Manual Add and enter the details yourself."
        self._show_import_error(message + hint)

    def _on_profile(self, profile: InstagramProfile) -> None:
        self._profile = profile
        self._profile_url = profile.profile_url
        self._source = "auto_import"
        self.step_profile.set_state("done", "Profile fetched")
        self.step_photo.set_state("working", "Saving photo…")
        if gemini_config.backend_ready():
            self.step_ai.set_state("working", "Analyzing with Gemini…")
        self._applying = True
        if "username" not in self._manual_fields or not self.keep_manual.isChecked():
            self.username_input.setText(profile.username)
        if "followers" not in self._manual_fields or not self.keep_manual.isChecked():
            self.followers_input.setText(format_count(profile.followers))
        # v1.37.0: platform from the fetched profile's own URL (this fetcher is the Instagram one)
        fetched = platform_from_url(profile.profile_url) or "instagram"
        self.platform_input.setCurrentText(PLATFORM_LABELS[fetched])
        self._applying = False
        self.preview_name.setText(profile.full_name or f"@{profile.username}")
        self.preview_posts[1].setText(format_count(profile.posts_count))
        self.bio_label.setText(profile.biography + ("\n🔒 Private account" if profile.is_private else ""))
        self.bio_edit.blockSignals(True)
        self.bio_edit.setPlainText(profile.biography)
        self.bio_edit.blockSignals(False)
        self.set_mode("auto")
        self.open_profile_button.setEnabled(True)
        self._check_duplicate()

    def _on_photo_saved(self, path: str) -> None:
        self._downloaded_photos.append(path)
        self._photo_path = path
        self.preview.set_image(path)
        self.step_photo.set_state("done", "Photo saved")

    def _on_analysis(self, analysis: CreatorAnalysis) -> None:
        self.step_ai.set_state("done", "AI analysis complete")
        self.apply_analysis(analysis)

    def _on_analysis_failed(self, message: str) -> None:
        self.step_ai.set_state("failed", "AI analysis failed")
        self._refresh_ai_bar(message + " Fields stay editable.")

    def _on_worker_finished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        self._set_busy(False)
        if self.step_photo.state == "working":
            self.step_photo.set_state("idle", "Photo not saved")
        if self.step_ai.state == "working":
            self.step_ai.set_state("idle", "AI analysis pending")

    def apply_analysis(self, analysis: CreatorAnalysis) -> None:
        keep = self.keep_manual.isChecked()
        self._applying = True

        def allowed(key: str) -> bool:
            return not (keep and key in self._manual_fields)

        if analysis.main_niche and allowed("niche"):
            self.niche_input.setCurrentText(analysis.main_niche)
            self.niche_badge.setVisible(True)
        if allowed("sub_niches"):
            self.sub_niches_input.set_main_niche(self.niche_input.currentText())
            self.sub_niches_input.set_sub_niches(analysis.sub_niches)
            self.sub_badge.setVisible(bool(analysis.sub_niches))
        if analysis.audio_types and allowed("audio"):
            self._set_audio(analysis.audio_types)
            self.audio_badge.setVisible(True)
        if allowed("country"):
            self.country_input.setCurrentText(analysis.country or COUNTRY_UNKNOWN)
            self.country_badge.setVisible(analysis.country != COUNTRY_UNKNOWN)
            if analysis.country != COUNTRY_UNKNOWN:
                self.country_note.setText(f"ⓘ Country based on public bio (“{analysis.country_evidence}”) • review before saving")
            else:
                self.country_note.setText("ⓘ No reliable country evidence in bio or captions — kept Unknown")
            self.country_note.setVisible(True)
        if analysis.language and allowed("language"):
            self.language_input.setCurrentText(analysis.language)
            self.language_badge.setVisible(True)
        self._applying = False
        self.ai_analysis = analysis.to_dict()
        self._refresh_ai_bar()

    def reanalyze(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if not gemini_config.backend_ready():
            QMessageBox.information(self, "Gemini Not Connected", gemini_config.not_ready_message())
            return
        bio = self._profile.biography if self._profile else self.bio_edit.toPlainText()
        reels = self._profile.recent_reels(5) if self._profile else []
        captions = [post.caption for post in reels]
        audio_hints = [_audio_hint(post) for post in reels]
        if not bio.strip() and not any(caption.strip() for caption in captions):
            QMessageBox.information(self, "Nothing to Analyze", "Fetch the profile (Auto Import) or type a bio first.")
            return
        self.step_ai.set_state("working", "Analyzing with Gemini…")
        self._refresh_ai_bar("Analyzing with Gemini…")
        worker = AnalyzeWorker(bio, captions, self.username_input.text().strip().lstrip("@"), self, audio_hints=audio_hints)
        worker.analysisDone.connect(self._on_analysis)
        worker.analysisFailed.connect(self._on_analysis_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        self._set_busy(True)
        worker.start()

    # ------------------------------------------------------------------ photo / links
    def browse_photo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose Profile Photo", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self._photo_path = path
            self.preview.set_image(path)
            if self.mode == "auto":
                self.step_photo.set_state("done", "Photo selected")

    def open_profile(self) -> None:
        if self._profile_url:
            QDesktopServices.openUrl(QUrl(self._profile_url))

    # ------------------------------------------------------------------ results
    def values(self) -> dict:
        username = self.username_input.text().strip().lstrip("@")
        return {
            "username": f"@{username}" if username else "",
            "niche": self.niche_input.currentText().strip(),
            "sub_niches": self.sub_niches_input.sub_niches(),
            "audio_types": self._audio_types(),
            "platform": self._current_platform(),
            "country": self.country_input.currentText().strip() or COUNTRY_UNKNOWN,
            "followers": self.followers_input.text().strip(),
            "status": self.status_input.currentText(),
            "photo_path": self._photo_path,
            "display_name": self._profile.full_name if self._profile else (self.creator.display_name if self.creator else ""),
            "bio": self._profile.biography if self._profile else self.bio_edit.toPlainText().strip(),
            "posts": format_count(self._profile.posts_count) if self._profile else (self.creator.posts if self.creator else ""),
            "language": self.language_input.currentText().strip() if self.language_input.currentIndex() >= 0 or self.language_input.currentText() else "",
            "profile_url": self._profile_url,
            "source": self._source,
        }

    def accept(self) -> None:
        if self.bulk_mode and self.mode == "auto":
            return  # bulk import saves row by row; Enter must not close the dialog
        values = self.values()
        missing = [name for name, key in (("Username", "username"), ("Followers", "followers"), ("Main niche", "niche"),
                                          ("Platform", "platform")) if not values[key]]
        if missing:
            QMessageBox.warning(self, "Missing Information", f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} required.")
            return
        if not values["audio_types"]:
            QMessageBox.warning(self, "Audio Type Required", "Choose the creator's Audio Type.")
            return
        if self._check_duplicate():
            QMessageBox.warning(self, "Creator Already Exists", self.duplicate_banner.text())
            return
        self._cleanup_unused_photos(keep=values["photo_path"])
        super().accept()

    def reject(self) -> None:
        if self.bulk is not None:
            self.bulk.queue.shutdown()  # Close = pause: in-flight rows finish and save, the rest waits for Resume
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.wait(3000)
        self._cleanup_unused_photos(keep="")
        super().reject()

    def _cleanup_unused_photos(self, keep: str) -> None:
        for path in self._downloaded_photos:
            if path != keep:
                try:
                    Path(path).unlink(missing_ok=True)
                except OSError:
                    pass

    # ------------------------------------------------------------------ layout
    def _reflow(self, width: int) -> None:
        if getattr(self, "bulk", None) is not None:
            self.bulk.reflow(width)
        mode = "side" if width >= 820 else "stacked"
        if mode == self._body_mode:
            return
        self._body_mode = mode
        self.body_grid.removeWidget(self.profile_card)
        self.body_grid.removeWidget(self.form_card)
        if mode == "side":
            self.profile_card.setFixedWidth(300)
            self.body_grid.addWidget(self.profile_card, 0, 0)
            self.body_grid.addWidget(self.form_card, 0, 1)
            self.body_grid.setColumnStretch(1, 1)
        else:
            self.profile_card.setMinimumWidth(0)
            self.profile_card.setMaximumWidth(16777215)
            self.body_grid.addWidget(self.profile_card, 0, 0)
            self.body_grid.addWidget(self.form_card, 1, 0)
            self.body_grid.setColumnStretch(1, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())
