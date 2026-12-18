from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QCursor, QFontMetrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.resources.icons import icon
from app.widgets.common import Card
from app.widgets.download_settings_ui import CaptionSettingsCard, DownloadsSettingsCard
from app.widgets.gemini_bar import GeminiBar
from app.widgets.platform_accounts import PLATFORMS, CookieHelpDialog, PlatformAccountCard
from app.widgets.scrape_settings_ui import ScrapingSettingsPanel

ACTIVE_TABS = ("Platform Accounts", "Download", "Scraping")


class PlatformSection(Card):
    """"Platform Accounts & AI" container: header + 2x2 platform cards (one column when narrow)."""

    TWO_COLUMN_WIDTH = 760

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self._columns = 0
        self.cards: list[QWidget] = []
        self.gemini_card: QWidget | None = None  # the Gemini bar sits below this container since v1.9.0
        self.cards_grid = QGridLayout()
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setHorizontalSpacing(ui_scale.DESIGN_TOKENS["space"])  # v1.30.0: 1rem gaps
        self.cards_grid.setVerticalSpacing(ui_scale.DESIGN_TOKENS["space"])

    def set_cards(self, cards: list[QWidget], gemini_card: QWidget | None = None) -> None:
        self.cards = cards
        self.gemini_card = gemini_card
        self._columns = 0
        self.reflow(self.width())

    CARD_MIN_WIDTH = 374        # v1.30.0: design px; 2 columns from TWO_COLUMN_WIDTH, 4 in one row on wide windows
    MAX_COLUMNS = 4

    def columns_for(self, width: int) -> int:
        """Balanced card columns (1, 2 or 4) for a section ``width`` in real px."""
        design = ui_scale.design_width(width)
        if design < self.TWO_COLUMN_WIDTH:
            return 1
        columns = ui_scale.grid_columns(design, self.CARD_MIN_WIDTH, ui_scale.DESIGN_TOKENS["space"], self.MAX_COLUMNS)
        return 4 if columns >= 4 and len(self.cards) == 4 else 2

    def reflow(self, width: int) -> None:
        columns = self.columns_for(width)
        if columns == self._columns or not self.cards:
            return
        self._columns = columns
        widgets = [*self.cards, *([self.gemini_card] if self.gemini_card is not None else [])]
        for widget in widgets:
            self.cards_grid.removeWidget(widget)
        for index, card in enumerate(self.cards):
            row, column = divmod(index, columns)
            self.cards_grid.addWidget(card, row, column)
        if self.gemini_card is not None:
            gemini_row = (len(self.cards) + columns - 1) // columns
            self.cards_grid.addWidget(self.gemini_card, gemini_row, 0, 1, columns)
        for column in range(self.MAX_COLUMNS):
            self.cards_grid.setColumnStretch(column, 1 if column < columns else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reflow(self.width())


class SettingsTabBar(QWidget):
    """v1.34.0: the Settings tabs in one aligned row; in a narrow window the tabs wrap onto as many rows as they need
    (no clipping, no scrollbar). v1.41.0: the Interface size control is gone, ``trailing`` is optional (None)."""

    SPACING = 7  # design px

    def __init__(self, tabs: list[QPushButton], trailing: QWidget | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsTabBar")
        ui_scale.set_no_scale(self)  # rows / spacing are rebuilt here with ui_scale.px(); the buttons scale themselves
        self.tabs = tabs
        self.trailing = trailing
        self.rows_layout = QVBoxLayout(self)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        for widget in (*tabs, *([trailing] if trailing is not None else [])):
            widget.setParent(self)
        for button in tabs:  # design px (built at the design size); ui_scale scales it with the button
            button.ensurePolished()  # theme.qss font before measuring
            bold = button.font()
            bold.setBold(True)  # the checked tab is bold
            button.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(button.text()) + 52)
        self._signature = None
        self._rows: list[QHBoxLayout] = []
        self.reflow(force=True)

    def rows_for(self, width: int) -> list[list[QWidget]]:
        spacing = ui_scale.px(self.SPACING)
        widths = [max(button.minimumWidth(), button.sizeHint().width()) for button in self.tabs]
        extra = [self.trailing] if self.trailing is not None else []
        trailing = self.trailing.sizeHint().width() if self.trailing is not None else 0
        if sum(widths) + spacing * len(widths) + trailing <= width:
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
        width = self.width() if self.width() > 50 else ui_scale.px(1500)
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
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsPage")
        self._side_by_side = False
        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(20, 12, 20, 16)
        self.outer_layout.setSpacing(12)
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        self.outer_layout.addWidget(title)
        subtitle = QLabel("Configure your application preferences, platform accounts, cookies, and system options.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        self.outer_layout.addWidget(subtitle)
        self._build_tabs()

        self.platform_section = self._build_platform_section()
        self.outer_layout.addWidget(self.platform_section)
        self.gemini_bar = GeminiBar()
        self.gemini_card = self.gemini_bar  # pre-1.9.0 name
        self.outer_layout.addWidget(self.gemini_bar)
        # v1.44.0: real downloads - master folder / parallel downloads, and the caption pipeline (AI & Captions) live in
        # the "Download" tab (the Platform Accounts tab keeps its own cards, so each tab fits a maximized window)
        self.downloads_card = DownloadsSettingsCard()
        self.outer_layout.addWidget(self.downloads_card)
        self.captions_card = CaptionSettingsCard()
        self.outer_layout.addWidget(self.captions_card)
        # v1.47.0 (mock_3): "Scraping" tab in the same tab bar - default scrape filter, per-asset override, cookies
        # status (from Platform Accounts), parallel downloads 1-8
        self.scraping_panel = ScrapingSettingsPanel()
        self.scraping_panel.manageAccountsRequested.connect(lambda: self.show_settings_tab("Platform Accounts"))
        self.outer_layout.addWidget(self.scraping_panel)
        self.outer_layout.addStretch(1)
        self.show_settings_tab("Platform Accounts")

    def _build_tabs(self) -> None:
        """Settings tabs in one row (v1.34.0: no horizontal scroll - they wrap onto more rows in a narrow window, see
        ``SettingsTabBar``). v1.41.0: the Interface size control was removed (the UI scale is always automatic)."""
        group = QButtonGroup(self)
        group.setExclusive(True)
        tabs = (
            ("General", "settings"),
            ("Platform Accounts", "database"),
            ("Download", "download"),
            ("Scraping", "zap"),
            ("Upload", "upload"),
            ("Storage", "database"),
            ("Appearance", "image"),
            ("Notifications", "bell"),
            ("Advanced", "settings"),
        )
        self.settings_tabs = {}
        buttons = []
        for label, icon_name in tabs:
            button = QPushButton(f"  {label}")
            button.setObjectName("SettingsTab")
            button.setIcon(icon(icon_name, size=16))
            button.setCheckable(True)
            button.setChecked(label == "Platform Accounts")
            button.setEnabled(label in ACTIVE_TABS)
            button.setToolTip({"Platform Accounts": "Platform accounts, cookies and Gemini AI",
                               "Download": "Master folder, parallel downloads and AI captions (v1.44.0)",
                               "Scraping": "Online mix scrape filter, per-asset override, cookies status, parallel "
                                           "downloads (v1.47.0)"}.get(
                label, "Not included in this UI milestone"))
            if label in ACTIVE_TABS:
                button.clicked.connect(lambda _checked=False, name=label: self.show_settings_tab(name))
            button.setFixedHeight(36)
            group.addButton(button)
            self.settings_tabs[label] = button
            buttons.append(button)
        self.tab_bar = SettingsTabBar(buttons)
        self.outer_layout.addWidget(self.tab_bar)

    def show_settings_tab(self, label: str) -> None:
        """v1.44.0: "Platform Accounts" (cookies + Gemini) or "Download" (Downloads + AI & Captions); v1.47.0
        "Scraping" (default scrape filter, per-asset override, cookies status, parallel downloads)."""
        label = label if label in ACTIVE_TABS else "Platform Accounts"
        download = label == "Download"
        scraping = label == "Scraping"
        self.settings_tabs[label].setChecked(True)
        for widget in (getattr(self, "platform_section", None), getattr(self, "gemini_bar", None)):
            if widget is not None:
                widget.setVisible(label == "Platform Accounts")
        for widget in (getattr(self, "downloads_card", None), getattr(self, "captions_card", None)):
            if widget is not None:
                widget.setVisible(download)
        panel = getattr(self, "scraping_panel", None)
        if panel is not None:
            panel.setVisible(scraping)
            if scraping:
                panel.reload()          # cookies / parallel may have changed on the other tabs
        card = getattr(self, "downloads_card", None)
        if download and card is not None and hasattr(card, "reload"):
            card.reload()
        self.outer_layout.invalidate()
        self.updateGeometry()

    def apply_ui_scale(self, _width: int = 0) -> None:
        """v1.30.0: the shared UI factor changed - re-pick the platform card columns for the new design width."""
        self.platform_section._columns = 0
        self.platform_section.reflow(self.platform_section.width())
        self.tab_bar.reflow(force=True)

    def _build_platform_section(self) -> Card:
        section = PlatformSection()
        section.setMinimumWidth(0)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(14)
        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("Platform Accounts & AI")
        title.setObjectName("SettingsSectionTitle")
        header.addWidget(title, stretch=1)
        self.cookie_help_button = self._header_button(
            "Cookie Help", "help-circle", "Step-by-step guide: export your cookies as JSON or Netscape TXT", self.show_cookie_help
        )
        header.addWidget(self.cookie_help_button)
        self.test_all_button = self._header_button(
            "Test All Connections", "check-circle",
            "Test the saved Instagram, TikTok, YouTube and Facebook sessions and Gemini (in the background)",
            self.test_all_connections,
        )
        header.addWidget(self.test_all_button)
        layout.addLayout(header)
        self.platform_cards = {}
        for spec in PLATFORMS:
            card = PlatformAccountCard(spec)
            card.testFinished.connect(self._platform_test_finished)
            self.platform_cards[spec.key] = card
        self._pending_tests: set[str] = set()
        layout.addLayout(section.cards_grid)
        section.set_cards(list(self.platform_cards.values()))
        return section

    @staticmethod
    def _header_button(text: str, icon_name: str, tooltip: str, slot) -> QPushButton:
        button = QPushButton(f"  {text}")
        button.setObjectName("SettingsHeaderButton")
        button.setIcon(icon(icon_name, "#171717", 18))
        button.setIconSize(QSize(18, 18))
        button.setFixedHeight(38)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setToolTip(tooltip)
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
            self.test_all_button.setText("  Test All Connections")

    def minimumSizeHint(self):
        return QSize(0, self.outer_layout.sizeHint().height())

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:  # a card / the Gemini bar changed rows: re-measure the height
            self.outer_layout.invalidate()
            self.updateGeometry()
        return super().event(event)

class SettingsPageContainer(QScrollArea):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.page = SettingsPage()
        self.setWidget(self.page)
