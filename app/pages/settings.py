from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QCursor, QFontMetrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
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
from app.widgets.gemini_bar import GeminiBar
from app.widgets.platform_accounts import PLATFORMS, CookieHelpDialog, PlatformAccountCard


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
    """v1.34.0: the Settings tabs and the Interface size control in one aligned row; in a narrow window the
    control moves to its own row and the tabs wrap onto as many rows as they need (no clipping, no scrollbar)."""

    SPACING = 7  # design px

    def __init__(self, tabs: list[QPushButton], trailing: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsTabBar")
        ui_scale.set_no_scale(self)  # rows / spacing are rebuilt here with ui_scale.px(); the buttons scale themselves
        self.tabs = tabs
        self.trailing = trailing
        self.rows_layout = QVBoxLayout(self)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        for widget in (*tabs, trailing):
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
        trailing = self.trailing.sizeHint().width()
        if sum(widths) + spacing * len(widths) + trailing <= width:
            return [[*self.tabs, self.trailing]]
        rows, row, used = [], [], 0
        for button, w in zip(self.tabs, widths):
            if row and used + spacing + w > width:
                rows.append(row)
                row, used = [], 0
            row.append(button)
            used += (spacing if used else 0) + w
        rows.append(row)
        rows.append([self.trailing])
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
            if self.trailing not in row:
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
        self.outer_layout.addStretch(1)

    def _build_tabs(self) -> None:
        """Settings tabs + Interface size in one row (v1.34.0: no horizontal scroll - they wrap onto more rows in a
        narrow window, see ``SettingsTabBar``)."""
        group = QButtonGroup(self)
        group.setExclusive(True)
        tabs = (
            ("General", "settings"),
            ("Platform Accounts", "database"),
            ("Download", "download"),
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
            button.setEnabled(label == "Platform Accounts")
            button.setToolTip("Platform accounts, cookies and Gemini AI" if label == "Platform Accounts" else "Not included in this UI milestone")
            button.setFixedHeight(36)
            group.addButton(button)
            self.settings_tabs[label] = button
            buttons.append(button)
        self.tab_bar = SettingsTabBar(buttons, self._build_ui_scale_control())
        self.outer_layout.addWidget(self.tab_bar)

    def _build_ui_scale_control(self) -> QWidget:
        """v1.30.0: Settings > Interface size (zoom on top of the automatic, window-width based scale)."""
        box = QWidget()
        box.setObjectName("UiScaleControl")
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 0, 0, 0)
        row.setSpacing(8)
        label = QLabel("Interface size")
        label.setObjectName("MutedText")
        row.addWidget(label)
        self.ui_scale_combo = QComboBox()
        self.ui_scale_combo.setObjectName("FilterComboBox")
        self.ui_scale_combo.setToolTip(
            "Auto: text and controls follow the window size (width and height, so a maximized window fits"
            " without scrolling) and Windows display scaling;"
            " pick a size to make everything smaller or larger on top of that."
        )
        current = ui_scale.load_zoom()
        for text, zoom in ui_scale.ZOOM_CHOICES:
            self.ui_scale_combo.addItem(text, zoom)
            if abs(zoom - current) < 1e-6:
                self.ui_scale_combo.setCurrentIndex(self.ui_scale_combo.count() - 1)
        self.ui_scale_combo.setFixedHeight(34)
        # v1.34.0: wide enough for the longest choice + the chevron (was clipped next to the arrow)
        self.ui_scale_combo.ensurePolished()
        metrics = self.ui_scale_combo.fontMetrics()
        longest = max(metrics.horizontalAdvance(text) for text, _zoom in ui_scale.ZOOM_CHOICES)
        self.ui_scale_combo.setMinimumWidth(int(longest / max(ui_scale.current_factor(), 0.1)) + 52)
        self.ui_scale_combo.currentIndexChanged.connect(
            lambda index: ui_scale.set_user_zoom(float(self.ui_scale_combo.itemData(index)))
        )
        row.addWidget(self.ui_scale_combo)
        return box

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
