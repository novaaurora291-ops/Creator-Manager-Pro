from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor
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
from app.widgets.platform_accounts import PLATFORMS, CookieSecurityPanel, PlatformAccountCard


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
            ("Download Settings", "download"),
            ("Upload Settings", "upload-cloud"),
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
            group.addButton(button)
            layout.addWidget(button)
            self.settings_tabs[label] = button
        layout.addStretch()
        scroll.setWidget(content)
        self.outer_layout.addWidget(scroll)

    def _build_platform_section(self) -> Card:
        section = Card()
        section.setMinimumWidth(0)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(16, 15, 16, 16)
        layout.setSpacing(13)
        header = QHBoxLayout()
        header.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(3)
        title = QLabel("Platform Accounts & Cookies")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        text.addWidget(title)
        subtitle = QLabel("Add your own Instagram cookies for embedded Reel previews. Other platform account fields remain demo-only.")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("font-size:11px;color:#77776F;")
        text.addWidget(subtitle)
        header.addLayout(text, stretch=1)
        self.test_all_button = QPushButton("  Test All Connections")
        self.test_all_button.setObjectName("SecondaryButton")
        self.test_all_button.setIcon(icon("play", size=16))
        self.test_all_button.setFixedHeight(34)
        self.test_all_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.test_all_button.setToolTip("Open a real Instagram Reel to verify its session; other platform tests are demo-only")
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
            layout.addWidget(card)
        return section

    def test_all_connections(self) -> None:
        QMessageBox.information(
            self,
            "Connection Tests",
            "Open a real Instagram Reel in Video Manager to verify its saved session and playback. Other platform connection tests remain demo-only.",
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
            self.body_layout.addWidget(self.security_panel, 0, 1, alignment=Qt.AlignmentFlag.AlignTop)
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
