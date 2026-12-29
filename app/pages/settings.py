"""Settings page. v1.58.0 "Settings redesign" (owner-approved mockups): five working tabs in a segmented pill bar
(General, Platform Accounts, Download, Creator Browser, Local AI - the dark charcoal pill with a lime icon is the
active tab), rounded white cards with soft shadows, iOS-style lime toggles and a sticky bottom bar (Reset to
defaults | Save changes) under the scrolling content. The old placeholder tabs (Upload, Storage, Appearance,
Notifications, Advanced) are gone.

Staged values (saved by "Save changes", restored by "Reset to defaults"): Creator Browser, Local AI > Caption quality
and the Download video selection. Everything else saves at once, as before (folders, cookies, keys, Gemini, pipeline
switches, resolution, parallel downloads).
"""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QFontMetrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import theme, ui_scale
from app.resources.brand_logos import BrandLogo
from app.resources.icons import icon
from app.widgets.common import Card
from app.widgets.download_settings_ui import DownloadTabPanel
from app.widgets.gemini_bar import GeminiBar
from app.widgets.platform_accounts import PLATFORMS, CookieHelpDialog, PlatformAccountCard
from app.widgets.music_swap_settings import MusicSwapPanel
from app.widgets.settings_tabs import CreatorBrowserPanel, GeneralPanel, LocalAIPanel
from app.widgets.settings_ui import CHARCOAL, StatusChip, ghost_button, primary_button, shadow

TABS = (("General", "settings"), ("Platform Accounts", "database"), ("Download", "download"),
        ("Creator Browser", "globe"), ("Local AI", "cpu"), ("Music Swap", "music"))
ACTIVE_TABS = tuple(name for name, _icon in TABS)      # v1.58.0: every tab works (no placeholders)
TAB_TIPS = {
    "General": "Data folder, storage and cleanup, version",
    "Platform Accounts": "Platform accounts, cookies and Gemini AI",
    "Download": "Video selection, quality, downloads (folder, structure, parallel) and the caption pipeline",
    "Creator Browser": "Status marks, hover download and drag & upload on the in-app creator page",
    "Local AI": "Offline caption model on your GPU: model, engine and caption quality",
    "Music Swap": "Check downloaded videos for copyrighted music and replace it with new AI music",
}


class PlatformTile(QFrame):
    """v1.58.0 compact platform card (logo, name, status chip). A click opens that platform's full cookie panel."""

    def __init__(self, card: PlatformAccountCard, on_click, parent: QWidget | None = None):
        super().__init__(parent)
        self.card = card
        self.key = card.spec.key
        self.setObjectName("SetPlatformTile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip(f"{card.spec.name}: cookies, test and account")
        self.setMinimumHeight(176)
        self._on_click = on_click
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(BrandLogo(card.spec.key, 52), alignment=Qt.AlignmentFlag.AlignLeft)
        name = QLabel(card.spec.name)
        name.setObjectName("SetPlatformName")
        layout.addWidget(name)
        self.chip = StatusChip()
        layout.addWidget(self.chip, alignment=Qt.AlignmentFlag.AlignLeft)
        self.line = QLabel()
        self.line.setObjectName("SetRowHint")
        self.line.setWordWrap(True)
        layout.addWidget(self.line)
        layout.addStretch(1)
        card.pillChanged.connect(self.set_status)
        self.set_status(*getattr(card, "pill_style", ("Not Set Up", "#F0EFE8", "#6E6E66")))
        self.set_selected(False)

    def set_status(self, text: str, _background: str = "", _foreground: str = "") -> None:
        kind = {"Connected": "ok", "Expired": "bad", "Invalid": "bad", "Verification Required": "warn",
                "Testing…": "busy"}.get(text, "muted")
        self.chip.set("●  " + text, kind)
        self.line.setText(getattr(self.card, "status_line", "") or "")

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click(self.key)
        super().mousePressEvent(event)


class PlatformSection(Card):
    """"Platforms" card: header (Cookie Help, Test all), the compact platform tiles (2 x 2, one column when narrow)
    and the full cookie panel (``PlatformAccountCard``) of the tile that was clicked."""

    TWO_COLUMN_WIDTH = 420

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.setObjectName("SetCard")
        shadow(self)
        self._columns = 0
        self.cards: list[QWidget] = []
        self.tiles: list[PlatformTile] = []
        self.gemini_card: QWidget | None = None
        self.cards_grid = QGridLayout()
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setHorizontalSpacing(16)
        self.cards_grid.setVerticalSpacing(16)

    def set_cards(self, cards: list[QWidget], gemini_card: QWidget | None = None) -> None:
        self.cards = cards
        self.gemini_card = gemini_card
        self._columns = 0
        self.reflow(self.width())

    MAX_COLUMNS = 2

    def columns_for(self, width: int) -> int:
        return 2 if ui_scale.design_width(width) >= self.TWO_COLUMN_WIDTH else 1

    def reflow(self, width: int) -> None:
        columns = self.columns_for(width)
        if columns == self._columns or not self.tiles:
            return
        self._columns = columns
        for tile in self.tiles:
            self.cards_grid.removeWidget(tile)
        for index, tile in enumerate(self.tiles):
            row, column = divmod(index, columns)
            self.cards_grid.addWidget(tile, row, column)
        for column in range(self.MAX_COLUMNS):
            self.cards_grid.setColumnStretch(column, 1 if column < columns else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reflow(self.width())


class SettingsTabBar(QWidget):
    """v1.34.0: the Settings tabs in one aligned row; in a narrow window the tabs wrap onto as many rows as they need
    (no clipping, no scrollbar). v1.41.0: the Interface size control is gone, ``trailing`` is optional (None).
    v1.58.0: drawn as one white pill (QSS ``SettingsTabBar``); the checked tab is a charcoal pill with a lime icon."""

    SPACING = 4  # design px

    def __init__(self, tabs: list[QPushButton], trailing: QWidget | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsTabBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ui_scale.set_no_scale(self)  # rows / spacing are rebuilt here with ui_scale.px(); the buttons scale themselves
        self.tabs = tabs
        self.trailing = trailing
        self.rows_layout = QVBoxLayout(self)
        self.rows_layout.setContentsMargins(5, 5, 5, 5)
        for widget in (*tabs, *([trailing] if trailing is not None else [])):
            widget.setParent(self)
        for button in tabs:  # design px (built at the design size); ui_scale scales it with the button
            button.ensurePolished()  # theme.qss font before measuring
            bold = button.font()
            bold.setBold(True)  # the checked tab is bold
            button.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(button.text()) + 56)
        self._signature = None
        self._rows: list[QHBoxLayout] = []
        self.reflow(force=True)

    def _inner(self, width: int) -> int:
        margins = self.rows_layout.contentsMargins()
        return width - margins.left() - margins.right()

    def one_row_width(self) -> int:
        spacing = ui_scale.px(self.SPACING)
        widths = [max(button.minimumWidth(), button.sizeHint().width()) for button in self.tabs]
        margins = self.rows_layout.contentsMargins()
        return sum(widths) + spacing * (len(widths) - 1) + margins.left() + margins.right()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name: one row when it fits; the page shrinks it to wrap
        return QSize(self.one_row_width(), self.rows_layout.sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(min(self.one_row_width(), ui_scale.px(200)), self.rows_layout.sizeHint().height())

    def rows_for(self, width: int) -> list[list[QWidget]]:
        spacing = ui_scale.px(self.SPACING)
        widths = [max(button.minimumWidth(), button.sizeHint().width()) for button in self.tabs]
        extra = [self.trailing] if self.trailing is not None else []
        trailing = self.trailing.sizeHint().width() if self.trailing is not None else 0
        if sum(widths) + spacing * (len(widths) - 1) + trailing <= width:
            return [[*self.tabs, *extra]]
        rows, row, used = [], [], 0
        for button, w in zip(self.tabs, widths):
            if row and used + spacing + w > width:
                rows.append(row)
                row, used = [], 0
            row.append(button)
            used += (spacing if used else 0) + w
        rows.append(row)
        if extra:
            rows.append(extra)
        return rows

    def reflow(self, force: bool = False) -> None:
        width = self._inner(self.width()) if self.width() > 50 else ui_scale.px(1500)
        rows = self.rows_for(width)
        signature = (tuple(tuple(id(w) for w in row) for row in rows), ui_scale.current_factor())
        if signature == self._signature and not force:
            return
        self._signature = signature
        for line in self._rows:
            while line.count():
                line.takeAt(0)
            self.rows_layout.removeItem(line)
            line.deleteLater()
        self._rows = []
        spacing = ui_scale.px(self.SPACING)
        self.rows_layout.setSpacing(spacing)
        for row in rows:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(spacing)
            for widget in row:
                if widget is self.trailing:
                    line.addStretch(1)
                line.addWidget(widget, alignment=Qt.AlignmentFlag.AlignVCenter)
            if self.trailing is None or self.trailing not in row:
                line.addStretch(1)
            self.rows_layout.addLayout(line)
            self._rows.append(line)
        self.rows_layout.invalidate()
        self.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reflow()


class SettingsPage(QWidget):
    """The scrolling content of Settings (title, tab bar, the five tab panels). The sticky bottom bar lives in
    ``SettingsPageContainer`` (outside the scroll area); ``changed`` tells it a staged value changed."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsPage")
        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(24, 16, 24, 24)
        self.outer_layout.setSpacing(18)
        title = QLabel("Settings")
        title.setObjectName("SetPageTitle")
        self.outer_layout.addWidget(title)
        self._build_tabs()
        # Platform Accounts: Platforms card (tiles + the opened platform's cookie panel) | Gemini AI card
        self.platform_section = self._build_platform_section()
        self.gemini_bar = GeminiBar(card=True)
        self.gemini_card = self.gemini_bar  # pre-1.9.0 name
        shadow(self.gemini_bar)
        self.platform_panel = QWidget()
        self.platform_panel.setObjectName("SettingsPlatformPanel")
        self.platform_grid = QGridLayout(self.platform_panel)
        self.platform_grid.setContentsMargins(0, 0, 0, 0)
        self.platform_grid.setHorizontalSpacing(18)
        self.platform_grid.setVerticalSpacing(18)
        self._platform_columns = 0
        self.outer_layout.addWidget(self.platform_panel)
        # Download (v1.49.0 cards, v1.58.0 restyle)
        self.download_panel = DownloadTabPanel()
        self.downloads_card = self.download_panel.downloads_card
        self.captions_card = self.download_panel.captions_card
        self.scrape_filter_card = self.download_panel.filter_card
        self.outer_layout.addWidget(self.download_panel)
        # v1.58.0 new tabs
        self.general_panel = GeneralPanel()
        self.browser_panel = CreatorBrowserPanel()
        self.local_ai_panel = LocalAIPanel()
        self.music_swap_panel = MusicSwapPanel()          # v1.65.0
        for panel in (self.general_panel, self.browser_panel, self.local_ai_panel, self.music_swap_panel):
            self.outer_layout.addWidget(panel)
        self.panels = {"General": self.general_panel, "Platform Accounts": self.platform_panel,
                       "Download": self.download_panel, "Creator Browser": self.browser_panel,
                       "Local AI": self.local_ai_panel, "Music Swap": self.music_swap_panel}
        self.outer_layout.addStretch(1)
        self.current_tab = ""
        self._place_platform(2)
        self.show_settings_tab("General")

    def _build_tabs(self) -> None:
        """The five tabs in one pill (they wrap onto more rows in a narrow window, see ``SettingsTabBar``)."""
        group = QButtonGroup(self)
        group.setExclusive(True)
        self.settings_tabs = {}
        self._tab_icons = {}
        buttons = []
        for label, icon_name in TABS:
            button = QPushButton(f"  {label}")
            button.setObjectName("SettingsTab")
            button.setIconSize(QSize(18, 18))
            button.setCheckable(True)
            button.setToolTip(TAB_TIPS[label])
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda _checked=False, name=label: self.show_settings_tab(name))
            button.toggled.connect(lambda checked, b=button, n=icon_name: b.setIcon(
                icon(n, theme.PILL_ACTIVE if checked else CHARCOAL, 18)))   # v1.65.4: dark icon on the dark-mode lime pill
            button.setIcon(icon(icon_name, CHARCOAL, 18))
            button.setFixedHeight(42)
            group.addButton(button)
            self.settings_tabs[label] = button
            buttons.append(button)
        self.tab_bar = SettingsTabBar(buttons)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.tab_bar, stretch=0)
        row.addStretch(1)
        self.outer_layout.addLayout(row)

    def show_settings_tab(self, label: str) -> None:
        """Show one tab. The old "Scraping" name opens Download; an unknown name opens General."""
        if label == "Scraping":
            label = "Download"
        label = label if label in ACTIVE_TABS else "General"
        self.current_tab = label
        self.settings_tabs[label].setChecked(True)
        for name, panel in getattr(self, "panels", {}).items():
            panel.setVisible(name == label)
        for widget in (getattr(self, "platform_section", None), getattr(self, "gemini_bar", None)):
            if widget is not None:                  # pre-1.58 callers check these directly
                widget.setVisible(label == "Platform Accounts")
        if label == "Download":
            self.download_panel.reload()
        if label == "Music Swap":
            self.music_swap_panel.refresh()
        self.outer_layout.invalidate()
        self.updateGeometry()

    # ------------------------------------------------------------ Platform Accounts
    def _place_platform(self, columns: int) -> None:
        if columns == self._platform_columns:
            return
        self._platform_columns = columns
        for widget in (self.platform_section, self.gemini_bar):
            self.platform_grid.removeWidget(widget)
        top = Qt.AlignmentFlag.AlignTop
        if columns == 2:
            self.platform_grid.addWidget(self.platform_section, 0, 0, alignment=top)
            self.platform_grid.addWidget(self.gemini_bar, 0, 1, alignment=top)
            self.platform_grid.setColumnStretch(0, 9)
            self.platform_grid.setColumnStretch(1, 7)
        else:
            self.platform_grid.addWidget(self.platform_section, 0, 0)
            self.platform_grid.addWidget(self.gemini_bar, 1, 0)
            self.platform_grid.setColumnStretch(0, 1)
            self.platform_grid.setColumnStretch(1, 0)

    def apply_ui_scale(self, _width: int = 0) -> None:
        """v1.30.0: the shared UI factor changed - re-pick the platform tile columns for the new design width."""
        self.platform_section._columns = 0
        self.platform_section.reflow(self.platform_section.width())
        self.tab_bar.reflow(force=True)

    def _build_platform_section(self) -> Card:
        section = PlatformSection()
        section.setMinimumWidth(0)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(24, 20, 24, 22)
        layout.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("Platforms")
        title.setObjectName("SetCardTitle")
        header.addWidget(title, stretch=1)
        self.cookie_help_button = self._header_button(
            "Cookie help", "help-circle", "Step-by-step guide: export your cookies as JSON or Netscape TXT",
            self.show_cookie_help
        )
        header.addWidget(self.cookie_help_button)
        self.test_all_button = self._header_button(
            "Test all", "check-circle",
            "Test the saved Instagram, TikTok, YouTube and Facebook sessions and Gemini (in the background)",
            self.test_all_connections,
        )
        header.addWidget(self.test_all_button)
        layout.addLayout(header)
        self.platform_cards = {}
        for spec in PLATFORMS:
            card = PlatformAccountCard(spec)
            card.testFinished.connect(self._platform_test_finished)
            card.resize(620, card.sizeHint().height())
            card._reflow(620)                          # hidden until its tile is clicked: lay its buttons out now
            self.platform_cards[spec.key] = card
        self._pending_tests: set[str] = set()
        section.tiles = [PlatformTile(card, self.open_platform) for card in self.platform_cards.values()]
        layout.addLayout(section.cards_grid)
        self.platform_hint = QLabel("Click a platform to add, test or clear its cookies.")
        self.platform_hint.setObjectName("SetRowHint")
        layout.addWidget(self.platform_hint)
        self.platform_detail = QFrame()
        self.platform_detail.setObjectName("SetPlatformDetail")
        detail = QVBoxLayout(self.platform_detail)
        detail.setContentsMargins(0, 0, 0, 0)
        detail.setSpacing(0)
        for card in self.platform_cards.values():
            detail.addWidget(card)
            card.hide()
        self.platform_detail.hide()
        layout.addWidget(self.platform_detail)
        section.set_cards(list(self.platform_cards.values()))
        self.open_platform_key = ""
        return section

    def open_platform(self, key: str) -> None:
        """A platform tile was clicked: show its full cookie panel under the tiles (a second click closes it)."""
        key = "" if key == self.open_platform_key else key
        self.open_platform_key = key
        for tile in self.platform_section.tiles:
            tile.set_selected(tile.key == key)
        for card_key, card in self.platform_cards.items():
            card.setVisible(card_key == key)
        self.platform_detail.setVisible(bool(key))
        self.platform_hint.setVisible(not key)

    @staticmethod
    def _header_button(text: str, icon_name: str, tooltip: str, slot) -> QPushButton:
        button = ghost_button(text, icon_name, tooltip, 38)
        button.setObjectName("SettingsHeaderButton")
        button.clicked.connect(slot)
        return button

    def show_cookie_help(self) -> None:
        CookieHelpDialog.show_help(self)

    def test_all_connections(self) -> None:
        """Real checks for every platform with saved cookies (background threads) + the Gemini test. Non-blocking."""
        self.gemini_bar.verify_saved_key()
        self._pending_tests = set()
        for key, card in self.platform_cards.items():
            if card.is_testing or card.test_connection():
                self._pending_tests.add(key)
        if self._pending_tests:
            self.test_all_button.setEnabled(False)
            self.test_all_button.setText("  Testing…")

    def _platform_test_finished(self, key: str, _result) -> None:
        self._pending_tests.discard(key)
        if not self._pending_tests:
            self.test_all_button.setEnabled(True)
            self.test_all_button.setText("  Test all")

    # ------------------------------------------------------------ staged values (bottom bar)
    def staged_panels(self) -> list:
        return [self.browser_panel, self.local_ai_panel, self.download_panel, self.music_swap_panel]

    def has_changes(self) -> bool:
        return any(panel.has_changes() for panel in self.staged_panels())

    def save_changes(self) -> None:
        for panel in self.staged_panels():
            if panel.has_changes():
                panel.save()

    def reset_defaults(self) -> None:
        for panel in self.staged_panels():
            panel.reset_defaults()

    def minimumSizeHint(self):
        return QSize(0, self.outer_layout.sizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._place_platform(2 if ui_scale.design_width(self.width()) >= 1100 else 1)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:  # a card changed rows: re-measure the height
            self.outer_layout.invalidate()
            self.updateGeometry()
        return super().event(event)


class SettingsBottomBar(QFrame):
    """v1.58.0 sticky bar under the Settings content: state text | Reset to defaults (ghost) | Save changes (lime)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsBottomBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 12, 24, 14)
        row.setSpacing(14)
        self.state = QLabel("")
        self.state.setObjectName("SetBarState")
        row.addWidget(self.state, stretch=1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.reset_button = ghost_button("Reset to defaults", "", "Creator Browser, Local AI caption quality and the "
                                         "Download video selection go back to their defaults (Save writes them). "
                                         "Folders, accounts, cookies and keys are not changed.", 46)
        self.save_button = primary_button("Save changes", "", "Save the changed settings", 46)
        for button in (self.reset_button, self.save_button):
            button.setMinimumWidth(150)
            row.addWidget(button)


class SettingsPageContainer(QWidget):
    """Settings in the main window: the scrolling ``page`` + the sticky bottom bar (v1.58.0)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsContainer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("SettingsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.page = SettingsPage()
        self.scroll.setWidget(self.page)
        layout.addWidget(self.scroll, stretch=1)
        self.bar = SettingsBottomBar()
        layout.addWidget(self.bar)
        self.bar.save_button.clicked.connect(self.save)
        self.bar.reset_button.clicked.connect(self.reset)
        for panel in self.page.staged_panels():
            panel.changed.connect(self.refresh_state)
        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.timeout.connect(self.refresh_state)
        self.refresh_state()

    # QScrollArea API kept for callers of the pre-1.58 container
    def widget(self) -> QWidget:
        return self.page

    def verticalScrollBar(self):  # noqa: N802 - Qt name
        return self.scroll.verticalScrollBar()

    def refresh_state(self) -> None:
        dirty = self.page.has_changes()
        self.bar.state.setText("Unsaved changes" if dirty else "")
        self.bar.state.setProperty("dirty", dirty)
        self.bar.save_button.setProperty("dirty", dirty)
        for widget in (self.bar.state, self.bar.save_button):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def save(self) -> None:
        dirty = self.page.has_changes()
        self.page.save_changes()
        self.refresh_state()
        self.bar.state.setText("✓  Changes saved" if dirty else "✓  Everything is saved")
        self._saved_timer.start(2600)

    def reset(self) -> bool:
        answer = QMessageBox.question(
            self, "Reset to defaults",
            "Reset Creator Browser, Local AI caption quality and the Download video selection to their defaults?\n"
            "Press Save changes to keep them. Folders, accounts, cookies and keys are not changed.")
        if answer != QMessageBox.StandardButton.Yes:
            return False
        self.page.reset_defaults()
        self.refresh_state()
        return True
