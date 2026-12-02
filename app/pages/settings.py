from PySide6.QtCore import QSize, Qt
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

from app.resources.icons import icon
from app.widgets.common import Card
from app.widgets.gemini_card import GeminiCard
from app.widgets.platform_accounts import PLATFORMS, CookieSecurityPanel, PlatformAccountCard


class PlatformSection(Card):
    """Left container: header, 2x2 platform cards, Gemini AI card. Cards drop to one column when narrow."""

    TWO_COLUMN_WIDTH = 760

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self._columns = 0
        self.cards: list[QWidget] = []
        self.gemini_card: QWidget | None = None
        self.cards_grid = QGridLayout()
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setHorizontalSpacing(12)
        self.cards_grid.setVerticalSpacing(12)

    def set_cards(self, cards: list[QWidget], gemini_card: QWidget) -> None:
        self.cards = cards
        self.gemini_card = gemini_card
        self._columns = 0
        self.reflow(self.width())

    def reflow(self, width: int) -> None:
        columns = 2 if width >= self.TWO_COLUMN_WIDTH else 1
        if columns == self._columns or not self.cards:
            return
        self._columns = columns
        for widget in [*self.cards, self.gemini_card]:
            self.cards_grid.removeWidget(widget)
        for index, card in enumerate(self.cards):
            row, column = divmod(index, columns)
            self.cards_grid.addWidget(card, row, column, alignment=Qt.AlignmentFlag.AlignTop)
        gemini_row = (len(self.cards) + columns - 1) // columns
        self.cards_grid.addWidget(self.gemini_card, gemini_row, 0, 1, columns)
        for column in range(2):
            self.cards_grid.setColumnStretch(column, 1 if column < columns else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reflow(self.width())


class SettingsPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SettingsPage")
        self._side_by_side = False
        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(20, 16, 20, 22)
        self.outer_layout.setSpacing(13)
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        self.outer_layout.addWidget(title)
        subtitle = QLabel("Configure your application preferences, platform accounts, cookies, and system options.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        self.outer_layout.addWidget(subtitle)
        self._build_tabs()

        self.body_layout = QGridLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setHorizontalSpacing(14)
        self.body_layout.setVerticalSpacing(14)
        self.platform_section = self._build_platform_section()
        self.security_panel = CookieSecurityPanel()
        self.outer_layout.addLayout(self.body_layout)
        self.outer_layout.addStretch(1)  # body keeps its natural height; help panel matches the left container
        self._apply_layout(self.width())

    def _build_tabs(self) -> None:
        scroll = QScrollArea()
        scroll.setObjectName("SettingsTabScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFixedHeight(48)
        content = QWidget()
        layout = QHBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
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
        for label, icon_name in tabs:
            button = QPushButton(f"  {label}")
            button.setObjectName("SettingsTab")
            button.setIcon(icon(icon_name, size=16))
            button.setCheckable(True)
            button.setChecked(label == "Platform Accounts")
            button.setEnabled(label == "Platform Accounts")
            button.setToolTip("Platform Accounts is available in this UI demo" if label == "Platform Accounts" else "Not included in this UI milestone")
            button.setFixedHeight(36)
            button.ensurePolished()  # pick up the theme.qss font before measuring
            bold = button.font()
            bold.setBold(True)
            button.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(button.text()) + 52)  # checked tab is bold
            group.addButton(button)
            layout.addWidget(button)
            self.settings_tabs[label] = button
        layout.addStretch()
        scroll.setWidget(content)
        self.outer_layout.addWidget(scroll)

    def _build_platform_section(self) -> Card:
        section = PlatformSection()
        section.setMinimumWidth(0)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(16, 15, 16, 16)
        layout.setSpacing(14)
        header = QHBoxLayout()
        header.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(3)
        title = QLabel("Platform Accounts & AI")
        title.setObjectName("SettingsSectionTitle")
        text.addWidget(title)
        subtitle = QLabel("Connect your platform accounts and Gemini AI for previews, downloads, uploads, and AI analysis.")
        subtitle.setObjectName("SettingsSectionSubtitle")
        subtitle.setWordWrap(True)
        text.addWidget(subtitle)
        header.addLayout(text, stretch=1)
        self.test_all_button = QPushButton("  Test All Connections")
        self.test_all_button.setObjectName("SecondaryButton")
        self.test_all_button.setIcon(icon("play", size=16))
        self.test_all_button.setFixedHeight(34)
        self.test_all_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.test_all_button.setToolTip("Verify the Gemini key and explain how to verify the Instagram session; other platform tests are demo-only")
        self.test_all_button.clicked.connect(self.test_all_connections)
        header.addWidget(self.test_all_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)
        self.platform_cards = {}
        for spec in PLATFORMS:
            card = PlatformAccountCard(spec)
            card.previewRequested.connect(lambda key: self.show_capability_demo("Preview", key))
            card.downloadRequested.connect(lambda key: self.show_capability_demo("Download", key))
            card.uploadRequested.connect(lambda key: self.show_capability_demo("Upload", key))
            self.platform_cards[spec.key] = card
        self.gemini_card = GeminiCard()
        layout.addLayout(section.cards_grid)
        section.set_cards(list(self.platform_cards.values()), self.gemini_card)
        layout.addStretch()
        return section

    def test_all_connections(self) -> None:
        self.gemini_card.verify_saved_key()
        QMessageBox.information(
            self,
            "Connection Tests",
            "Gemini: the saved API key is being verified (see the Gemini AI card).\n\n"
            "Instagram: open a real Instagram Reel in Video Manager to verify its saved session and playback.\n\n"
            "TikTok, YouTube and Facebook connection tests remain demo-only.",
        )

    def show_capability_demo(self, action: str, platform_key: str) -> None:
        name = next(spec.name for spec in PLATFORMS if spec.key == platform_key)
        if action == "Preview" and platform_key == "instagram":
            QMessageBox.information(
                self,
                "Instagram Reel Preview",
                "Select a video with a real Instagram Reel URL in Video Manager. The preview uses the cookies saved here.",
            )
            return
        QMessageBox.information(
            self,
            f"Demo {action}",
            f"No {action.lower()} was started for {name}. This platform-only action is reserved for a future authorized integration.",
        )

    def _apply_layout(self, width: int) -> None:
        side_by_side = width >= 1200
        self.body_layout.removeWidget(self.platform_section)
        self.body_layout.removeWidget(self.security_panel)
        if side_by_side:
            self.security_panel.setFixedWidth(310)
            self.body_layout.addWidget(self.platform_section, 0, 0)
            # no AlignTop: the help panel stretches to the full height of the left container
            self.body_layout.addWidget(self.security_panel, 0, 1)
        else:
            self.security_panel.setMinimumWidth(0)
            self.security_panel.setMaximumWidth(16777215)
            self.body_layout.addWidget(self.platform_section, 0, 0)
            self.body_layout.addWidget(self.security_panel, 1, 0)
        self.body_layout.setColumnStretch(0, 1)
        self.body_layout.setColumnStretch(1, 0)
        self._side_by_side = side_by_side
        self.outer_layout.invalidate()
        self.updateGeometry()

    def minimumSizeHint(self):
        return QSize(0, self.outer_layout.sizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width())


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
