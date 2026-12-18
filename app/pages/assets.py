"""My Assets page: pages, profiles and channels the team owns.

Saved assets come from `library_store` (the same `assets` table Reports and Excel Sync use) and are listed first;
the fictional demo assets stay in memory below them. Add Asset = Auto Import (links -> fetch -> Gemini) or
Manual Add (the original form); both save to library_store.

v1.11.0 multi-select: rubber-band drag on empty grid space / Ctrl+click select cards (lime border + checkbox);
right-click menu Select All / Unselect All / Delete Assets (N). Single and bulk delete share `_delete_assets`:
saved assets are deleted from library_store, demo assets are remembered by their stable id in library_store's
`deleted_demo_assets` table and filtered out of ASSET_RECORDS on every load (so they stay deleted after restart).

v1.26.0: the cards' 3-dot buttons are gone; the right-click menu is Select All, Unselect All, ─, Open Asset,
Edit Asset, Link / Unlink Creator, ─, Delete Assets (N) (see `selection_menu`).
"""

import threading
from dataclasses import replace
from functools import partial

from PySide6.QtCore import Property, QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.data.asset_data import (
    ASSET_PLATFORMS,
    demo_asset_records,
    ASSET_STATUSES,
    ASSET_TYPES,
    MONETIZATION_STATES,
    Asset,
    format_count,
    format_money,
    platform_distribution,
)
from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import CREATOR_COUNTRIES, CREATOR_NICHES
from app.data.video_data import VIDEO_CREATORS
from app.pages.creator_dialog import CreatorComboBox
from app.resources.icons import icon, install_value_icons
from app.widgets.assets import AssetCard, AssetDetailsPanel, AssetGridHost, asset_target
from app.widgets.profile_browser import ProfileBrowserPanel
from app.widgets.common import ElidedLabel, IconLabel, IconTile, ProgressRing


# --------------------------------------------------------------------------- form + dialogs

def saved_creator_list() -> list:
    """Every saved creator (creator_store); [] when the database can't be read."""
    try:
        from app.storage.creator_store import creator_store

        return creator_store().list_creators()
    except Exception:
        return []


class AssetForm(QScrollArea):
    """The Manual Add / Edit Asset form (fields unchanged since v1.0). Used by AssetDialog and AddAssetDialog."""

    # v1.42.2: a line icon in front of every caption (same fields / order as before)
    CAPTION_ICONS = {
        "Asset name": "pencil", "Handle": "user", "Platform": "globe", "Asset type": "layers",
        "Monetization": "money", "Status": "check-circle", "Niche": "tag", "Country": "map-pin",
        "Followers": "users", "Avg. monthly earnings": "chart", "Contact email": "mail",
        "YouTube Channel ID": "video", "About / Notes": "clipboard",
    }

    def __init__(self, parent: QWidget | None = None, creators: list | None = None, linked_panel: bool = False):
        """`linked_panel=True` (v1.42.2 Edit Asset): `self.creators` is built as a side panel and NOT put in the form;
        the dialog places it. Default (Add Asset > Manual Add): the picker stays inside the form as before."""
        super().__init__(parent)
        from app.widgets.link_creators import LinkedCreatorsPicker

        self.setObjectName("CreatorFormScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.name = self._line("e.g. Braid Queen Official")
        self.handle = self._line("@handle or page name")
        self.platform = self._combo(ASSET_PLATFORMS)
        self.asset_type = self._combo(ASSET_TYPES)
        self.monetization = self._combo(MONETIZATION_STATES)
        self.status = self._combo(ASSET_STATUSES)
        self.niche = self._combo(list(CREATOR_NICHES))
        self.country = self._combo(list(CREATOR_COUNTRIES))
        install_value_icons(self.platform, "platform")   # v1.39.0: shared logo / flag mapping
        install_value_icons(self.country, "country")
        self.followers = self._spin(100_000_000, 1000)
        self.earnings = self._spin(10_000_000, 50, "$ ")
        self.email = self._line("contact@example.com")
        self.youtube_channel = self._line("UC… channel ID, channel link or @handle")
        self.youtube_channel.setObjectName("FormField")
        self.notes = QPlainTextEdit()
        self.notes.setObjectName("CreatorNotes")
        self.notes.setPlaceholderText("About this asset, posting plan, monetization notes...")
        self.notes.setFixedHeight(76)
        # v1.14.0: mockup picker (saved creators, search, live count, lime checkboxes) replaces the demo list
        self.creators = LinkedCreatorsPicker(saved_creator_list() if creators is None else creators, fill=linked_panel)
        for label, widget in (
            ("Asset name", self.name), ("Handle", self.handle), ("Platform", self.platform),
            ("Asset type", self.asset_type), ("Monetization", self.monetization), ("Status", self.status),
            ("Niche", self.niche), ("Country", self.country), ("Followers", self.followers),
            ("Avg. monthly earnings", self.earnings), ("Contact email", self.email),
            ("YouTube Channel ID", self.youtube_channel),
            (None, self.creators), ("About / Notes", self.notes),
        ):
            if label is None:
                if not linked_panel:
                    form.addRow(widget)  # full-width section
                continue
            form.addRow(self._caption(label), widget)
        holder = QWidget()
        holder.setLayout(form)
        self.setWidget(holder)

    @classmethod
    def _caption(cls, label: str) -> QWidget:
        caption = QWidget()
        caption.setObjectName("AssetFormCaptionBox")
        row = QHBoxLayout(caption)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        if label in cls.CAPTION_ICONS:
            row.addWidget(IconLabel(cls.CAPTION_ICONS[label], 15, "#7A7A70"))
        text = QLabel(label)
        text.setObjectName("AssetFormCaption")
        row.addWidget(text)
        row.addStretch()
        return caption

    @staticmethod
    def _line(placeholder: str) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName("FormField")
        field.setPlaceholderText(placeholder)
        field.setFixedHeight(36)
        return field

    @staticmethod
    def _combo(values: list[str]) -> CreatorComboBox:
        combo = CreatorComboBox()
        combo.setObjectName("FormField")
        combo.addItems(values)
        combo.setFixedHeight(36)
        return combo

    @staticmethod
    def _spin(maximum: int, step: int, prefix: str = "") -> QSpinBox:
        spin = QSpinBox()
        spin.setObjectName("AssetSpin")
        spin.setRange(0, maximum)
        spin.setSingleStep(step)
        spin.setGroupSeparatorShown(True)
        spin.setPrefix(prefix)
        spin.setFixedHeight(36)
        return spin

    def load(self, asset: Asset) -> None:
        self.name.setText(asset.name)
        self.handle.setText(asset.handle)
        for combo, value in ((self.platform, asset.platform), (self.asset_type, asset.asset_type),
                             (self.monetization, asset.monetization), (self.status, asset.status),
                             (self.niche, asset.niche), (self.country, asset.country)):
            if combo.findText(value) < 0:
                combo.addItem(value)
            combo.setCurrentText(value)
        self.followers.setValue(asset.followers)
        self.earnings.setValue(asset.avg_earnings)
        self.email.setText(asset.email)
        self.youtube_channel.setText(getattr(asset, "youtube_channel_id", ""))
        self.notes.setPlainText(asset.notes)
        self.creators.load(asset.creators)

    def validate(self, parent: QWidget) -> bool:
        if not self.name.text().strip() or not self.handle.text().strip():
            QMessageBox.warning(parent, "Missing details", "Asset name and handle are required.")
            return False
        import re

        from app.services.youtube_sync import extract_channel_id

        channel = self.youtube_channel.text().strip()
        handle = channel.rstrip("/").rsplit("/", 1)[-1].lstrip("@") if channel else ""
        if channel and not extract_channel_id(channel) and not re.fullmatch(r"[0-9A-Za-z._-]{3,100}", handle):
            QMessageBox.warning(parent, "YouTube Channel ID",
                                "Enter a channel ID (UC…), a youtube.com/channel/ link or an @handle.")
            return False
        return True

    def _channel_value(self) -> str:
        """The UC id when the text has one, else the @handle as typed (Sync Now resolves and saves the id)."""
        from app.services.youtube_sync import extract_channel_id

        text = self.youtube_channel.text().strip()
        return extract_channel_id(text) or text

    def values(self) -> dict:
        creators = self.creators.handles()
        monetization = self.monetization.currentText()
        earnings = self.earnings.value() if monetization == "Monetized" else 0
        return {
            "name": self.name.text().strip(),
            "handle": self.handle.text().strip(),
            "platform": self.platform.currentText(),
            "asset_type": self.asset_type.currentText(),
            "monetization": monetization,
            "status": self.status.currentText(),
            "niche": self.niche.currentText(),
            "country": self.country.currentText(),
            "followers": self.followers.value(),
            "avg_earnings": earnings,
            "email": self.email.text().strip(),
            "youtube_channel_id": self._channel_value(),
            "notes": self.notes.toPlainText().strip(),
            "creators": creators,
        }


def edit_card_size(available: QSize, reference_width: int) -> QSize:
    """v1.42.2 Edit Asset card size: width ~72 % of the window between 960 and 1200, height up to 860; never larger
    than the screen's available area minus the shadow margin."""
    margin = AssetDialog.CARD_MARGIN * 2
    width = min(AssetDialog.MAX_CARD_WIDTH, max(AssetDialog.MIN_CARD_WIDTH, int(reference_width * .72)))
    width = max(200, min(width, available.width() - margin))
    height = max(200, min(AssetDialog.MAX_CARD_HEIGHT, available.height() - margin))
    return QSize(width, height)


class AssetDialog(QDialog):
    """Edit Asset (v1.42.2): frameless rounded card on a dimmed backdrop, own × / Esc closes, drag by the header.

    Header = asset picture, "Edit Asset", asset name (elided + tooltip), platform chip, status chip. Body = the
    AssetForm (all fields, line icons) on the left (~60 %) and the Linked Creators panel (`form.creators`, link / unlink
    only applied on Save) on the right (~40 %); both scroll on their own. Footer = Cancel + lime Save Asset.
    Validation and the values returned (`values()`) are unchanged. The dialog window covers the main window (the dim
    backdrop); the card is a child widget sized by `edit_card_size`. Colours: theme.qss (qproperty-*).
    """

    MIN_CARD_WIDTH = 960
    MAX_CARD_WIDTH = 1200
    MAX_CARD_HEIGHT = 860
    CARD_MARGIN = 24

    def __init__(self, asset: Asset | None = None, parent: QWidget | None = None, creators: list | None = None):
        super().__init__(parent)
        from app.widgets.assets import platform_logo, status_text
        from app.widgets.link_creators import asset_logo, lime_initials

        self._platform_logo = platform_logo
        self._status_text = status_text
        self.asset = asset
        self._backdrop = QColor(17, 17, 14, 92)
        self._shadow = QColor(20, 24, 10, 70)
        self._drag_from: QPoint | None = None
        self._card_offset = QPoint(0, 0)
        self.setObjectName("EditAssetDialog")
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(("Edit Asset" if asset else "Add Asset") + " - Creator Manager Pro")

        self.card = QFrame(self)
        self.card.setObjectName("EditAssetCard")
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # ----- header (drag handle)
        self.header = QFrame()
        self.header.setObjectName("EditAssetHeader")
        self.header.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
        self.header.installEventFilter(self)
        head = QHBoxLayout(self.header)
        head.setContentsMargins(24, 18, 16, 16)
        head.setSpacing(14)
        self.avatar = QLabel()
        self.avatar.setObjectName("EditAssetAvatar")
        self.avatar.setFixedSize(52, 52)
        self.avatar.setPixmap(asset_logo(asset, 52)[0] if asset else lime_initials("+", 52))
        head.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignVCenter)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        self.title = QLabel("Edit Asset" if asset else "Add Asset")
        self.title.setObjectName("EditAssetTitle")
        titles.addWidget(self.title)
        info = QHBoxLayout()
        info.setSpacing(8)
        self.name_label = ElidedLabel("")
        self.name_label.setObjectName("EditAssetName")
        info.addWidget(self.name_label, stretch=1)
        self.platform_chip = QFrame()
        self.platform_chip.setObjectName("EditAssetChip")
        chip = QHBoxLayout(self.platform_chip)
        chip.setContentsMargins(8, 2, 10, 2)
        chip.setSpacing(6)
        self.platform_logo = QLabel()
        self.platform_logo.setFixedSize(16, 16)
        chip.addWidget(self.platform_logo)
        self.platform_text = QLabel()
        self.platform_text.setObjectName("EditAssetChipText")
        chip.addWidget(self.platform_text)
        self.platform_chip.setFixedHeight(24)
        info.addWidget(self.platform_chip)
        self.status_chip = QLabel()
        self.status_chip.setObjectName("EditAssetStatusChip")
        self.status_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_chip.setFixedHeight(24)
        info.addWidget(self.status_chip)
        info.addStretch(0)
        titles.addLayout(info)
        head.addLayout(titles, stretch=1)
        self.close_button = QToolButton()
        self.close_button.setObjectName("EditAssetClose")
        self.close_button.setIcon(icon("close", "#1A1A17", 18))
        self.close_button.setIconSize(QSize(18, 18))
        self.close_button.setFixedSize(34, 34)
        self.close_button.setToolTip("Close (Esc)")
        self.close_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.close_button.clicked.connect(self.reject)
        head.addWidget(self.close_button, alignment=Qt.AlignmentFlag.AlignTop)
        card_layout.addWidget(self.header)

        # ----- body: form (left ~60 %) | Linked Creators (right ~40 %)
        body = QWidget()
        body.setObjectName("EditAssetBody")
        panels = QHBoxLayout(body)
        panels.setContentsMargins(22, 16, 22, 14)
        panels.setSpacing(16)
        self.form_panel = QFrame()
        self.form_panel.setObjectName("EditAssetFormPanel")
        left = QVBoxLayout(self.form_panel)
        left.setContentsMargins(18, 14, 6, 10)
        left.setSpacing(10)
        section = QLabel("Asset details")
        section.setObjectName("EditAssetSection")
        left.addWidget(section)
        self.form = AssetForm(creators=creators, linked_panel=True)
        left.addWidget(self.form, stretch=1)
        panels.addWidget(self.form_panel, stretch=3)
        self.linked_panel = QFrame()
        self.linked_panel.setObjectName("EditAssetLinkedPanel")
        right = QVBoxLayout(self.linked_panel)
        right.setContentsMargins(16, 14, 16, 12)
        right.setSpacing(8)
        right.addWidget(self.form.creators, stretch=1)
        hint = QLabel("Link / unlink is applied when you click Save Asset.")
        hint.setObjectName("EditAssetHint")
        hint.setWordWrap(True)
        right.addWidget(hint)
        panels.addWidget(self.linked_panel, stretch=2)
        card_layout.addWidget(body, stretch=1)

        # ----- footer
        footer = QFrame()
        footer.setObjectName("EditAssetFooter")
        buttons = QHBoxLayout(footer)
        buttons.setContentsMargins(24, 12, 22, 16)
        buttons.setSpacing(12)
        saved = asset is None or asset.store_id is not None
        self.subtitle = QLabel("Saved to your asset library." if saved else "Demo only: changes stay in this session.")
        self.subtitle.setObjectName("AssetFooterNote")
        buttons.addWidget(self.subtitle, stretch=1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("AssetFooterSecondary")
        self.cancel_button.setFixedSize(110, 42)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_button)
        self.save_button = QPushButton("Save Asset")
        self.save_button.setObjectName("AssetFooterPrimary")
        self.save_button.setFixedHeight(42)
        self.save_button.setMinimumWidth(150)
        self.save_button.setAutoDefault(False)
        self.save_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_button.clicked.connect(self._accept)
        buttons.addWidget(self.save_button)
        card_layout.addWidget(footer)

        if asset:
            self.form.load(asset)
            self.form.name.setCursorPosition(0)  # a long name shows its start
        self.form.name.textChanged.connect(self._update_header)
        self.form.platform.currentTextChanged.connect(self._update_header)
        self.form.status.currentTextChanged.connect(self._update_header)
        self._update_header()
        self._fit()

    # ----- colours from theme.qss (qproperty-backdropColor / qproperty-shadowColor)
    def _get_backdrop(self) -> QColor:
        return QColor(self._backdrop)

    def _set_backdrop(self, color: QColor) -> None:
        self._backdrop = QColor(color)
        self.update()

    def _get_shadow(self) -> QColor:
        return QColor(self._shadow)

    def _set_shadow(self, color: QColor) -> None:
        self._shadow = QColor(color)
        self.update()

    backdropColor = Property(QColor, _get_backdrop, _set_backdrop)
    shadowColor = Property(QColor, _get_shadow, _set_shadow)

    # ----- header text
    def _update_header(self, *_args) -> None:
        name = self.form.name.text().strip() or (self.asset.name if self.asset else "") or "New asset"
        self.name_label.setText(name)
        self.name_label.ensurePolished()
        self.name_label.setMaximumWidth(self.name_label.fontMetrics().horizontalAdvance(name) + 6)
        platform = self.form.platform.currentText()
        self.platform_logo.setPixmap(self._platform_logo(platform, 16))
        self.platform_text.setText(platform)
        self.platform_chip.setToolTip(f"Platform: {platform}")
        status = self.form.status.currentText()
        self.status_chip.setText(self._status_text(status))
        self.status_chip.setToolTip(f"Status: {status}")
        key = {"Active": "active", "Paused": "paused", "Under Review": "review"}.get(status, "other")
        if self.status_chip.property("status") != key:
            self.status_chip.setProperty("status", key)
            self.status_chip.style().unpolish(self.status_chip)
            self.status_chip.style().polish(self.status_chip)

    # ----- geometry: backdrop window over the main window, card centred (+ drag offset)
    def _host(self) -> QWidget | None:
        parent = self.parentWidget()
        return parent.window() if parent is not None else None

    def _available(self) -> QRect:
        host = self._host()
        screen = (host.screen() if host is not None else None) or self.screen() or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 800)

    def _fit(self) -> None:
        available = self._available()
        host = self._host()
        visible_host = host is not None and host.isVisible() and host.width() >= 200
        reference = host.width() if visible_host else available.width()
        size = edit_card_size(available.size(), reference)
        self.card.resize(size)
        margin = self.CARD_MARGIN
        if visible_host:
            area = host.frameGeometry().intersected(available)
            if area.width() < size.width() + 2 * margin or area.height() < size.height() + 2 * margin:
                area = available
        else:
            area = QRect(0, 0, size.width() + 2 * margin, size.height() + 2 * margin)
            area.moveCenter(available.center())
        self.setGeometry(area)
        self._place_card()

    def _place_card(self) -> None:
        size = self.card.size()
        centred = QPoint((self.width() - size.width()) // 2, (self.height() - size.height()) // 2)
        self.card.move(self._clamp(centred + self._card_offset))

    def _clamp(self, point: QPoint) -> QPoint:
        max_x = max(0, self.width() - self.card.width())
        max_y = max(0, self.height() - self.card.height())
        return QPoint(min(max(0, point.x()), max_x), min(max(0, point.y()), max_y))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_card()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.header:
            kind = event.type()
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._drag_from = event.globalPosition().toPoint() - self.card.pos()
                return True
            if kind == QEvent.Type.MouseMove and self._drag_from is not None:
                self.drag_card_to(event.globalPosition().toPoint() - self._drag_from)
                return True
            if kind == QEvent.Type.MouseButtonRelease and self._drag_from is not None:
                self._drag_from = None
                return True
        return super().eventFilter(watched, event)

    def drag_card_to(self, point: QPoint) -> None:
        """Move the card (header drag); it always stays inside the backdrop."""
        target = self._clamp(point)
        self.card.move(target)
        size = self.card.size()
        self._card_offset = target - QPoint((self.width() - size.width()) // 2, (self.height() - size.height()) // 2)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self._backdrop)
        painter.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(self.card.geometry())
        steps = 14
        for step in range(steps, 0, -1):  # soft shadow: stacked rounded rects, fading outwards
            color = QColor(self._shadow)
            color.setAlphaF(self._shadow.alphaF() * (1 - step / (steps + 1)) / 5)
            painter.setBrush(color)
            painter.drawRoundedRect(rect.adjusted(-step, -step + 6, step, step + 6), 16 + step, 16 + step)
        painter.end()

    def _accept(self) -> None:
        if self.form.validate(self):
            self.accept()

    def values(self) -> dict:
        return self.form.values()


class AddAssetDialog(QDialog):
    """Add Asset: "Auto Import" (links -> fetch -> Gemini -> Detected Assets table) and "Manual Add" (AssetForm).

    Auto Import saves only Ready rows straight to library_store (`saved_records`); Manual Add returns its values
    (`manual_values()`) and the page saves them. `mode` tells the page which one closed the dialog.
    """

    def __init__(self, parent: QWidget | None = None, exists=None, runner=None, store=None):
        super().__init__(parent)
        from app.services.asset_import import AssetImportRunner
        from app.widgets.asset_import import AutoImportPanel

        self.exists = exists
        self.store = store
        self.saved_records: list = []
        self.mode = "auto"
        self.setObjectName("AddAssetDialog")
        self.setModal(True)
        self.setWindowTitle("Add Asset - Creator Manager Pro")
        self.setMinimumSize(640, 620)
        self.resize(760, 880)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        head = QWidget()
        head.setObjectName("AddAssetHost")
        head_layout = QVBoxLayout(head)
        head_layout.setContentsMargins(28, 20, 28, 14)
        head_layout.setSpacing(16)
        title = QLabel("Add Asset")
        title.setObjectName("AddAssetTitle")
        head_layout.addWidget(title)
        tabs = QHBoxLayout()
        tabs.setSpacing(10)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.auto_tab = QPushButton("  Auto Import")
        self.auto_tab.setIcon(icon("download", size=20))
        self.manual_tab = QPushButton("  Manual Add")
        self.manual_tab.setIcon(icon("pencil", size=20))
        for button, mode in ((self.auto_tab, "auto"), (self.manual_tab, "manual")):
            button.setObjectName("AssetModeTab")
            button.setCheckable(True)
            button.setFixedHeight(46)
            button.setIconSize(QSize(20, 20))
            button.setAutoDefault(False)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda _checked=False, value=mode: self.set_mode(value))
            self.tab_group.addButton(button)
            tabs.addWidget(button, stretch=1)
        head_layout.addLayout(tabs)
        outer.addWidget(head)

        self.runner = runner or AssetImportRunner(parent=self)
        self.panel = AutoImportPanel(self.runner, exists, self)
        self.panel.readyCountChanged.connect(self._on_ready_count)
        auto_host = QWidget()
        auto_host.setObjectName("AddAssetHost")
        auto_layout = QVBoxLayout(auto_host)
        auto_layout.setContentsMargins(28, 2, 28, 8)
        auto_layout.addWidget(self.panel)
        self.auto_scroll = QScrollArea()
        self.auto_scroll.setObjectName("AddAssetScroll")
        self.auto_scroll.setWidgetResizable(True)
        self.auto_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.auto_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.auto_scroll.setWidget(auto_host)
        auto_host.setMinimumHeight(560)

        manual_host = QWidget()
        manual_host.setObjectName("AddAssetHost")
        manual_layout = QVBoxLayout(manual_host)
        manual_layout.setContentsMargins(28, 2, 28, 8)
        self.form = AssetForm()
        manual_layout.addWidget(self.form)

        self.pages = QStackedWidget()
        self.pages.addWidget(self.auto_scroll)
        self.pages.addWidget(manual_host)
        outer.addWidget(self.pages, stretch=1)

        footer = QFrame()
        footer.setObjectName("AddAssetFooter")
        buttons = QHBoxLayout(footer)
        buttons.setContentsMargins(28, 12, 28, 20)
        buttons.setSpacing(12)
        self.footer_note = QLabel()
        self.footer_note.setObjectName("AssetFooterNote")
        buttons.addWidget(self.footer_note, stretch=1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("AssetFooterSecondary")
        self.cancel_button.setFixedSize(100, 44)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_button)
        self.save_button = QPushButton("Save Assets (0)")
        self.save_button.setObjectName("AssetFooterPrimary")
        self.save_button.setFixedHeight(44)
        self.save_button.setMinimumWidth(150)
        self.save_button.setAutoDefault(False)
        self.save_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_button.clicked.connect(self.save)
        buttons.addWidget(self.save_button)
        outer.addWidget(footer)
        self.set_mode("auto")

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.auto_tab.setChecked(mode == "auto")
        self.manual_tab.setChecked(mode == "manual")
        self.pages.setCurrentIndex(0 if mode == "auto" else 1)
        self._on_ready_count(len(self.runner.ready_rows()))

    def _on_ready_count(self, count: int) -> None:
        if self.mode == "manual":
            self.save_button.setText("Save Asset")
            self.save_button.setEnabled(True)
            self.footer_note.setText("")
            return
        self.save_button.setText(f"Save Assets ({count})")
        self.save_button.setEnabled(count > 0)
        busy = sum(1 for row in self.runner.rows if row.status in ("fetching", "analyzing"))
        self.footer_note.setText(f"{busy} still fetching…" if busy else "")

    def manual_values(self) -> dict:
        return self.form.values()

    def save(self) -> None:
        if self.mode == "manual":
            if self.form.validate(self):
                self.accept()
            return
        from app.services.asset_import import save_ready_rows

        self.panel.flush()
        ready = self.runner.ready_rows()
        if not ready:
            return
        try:
            saved, _skipped = save_ready_rows(ready, self.store, self.exists)
        except Exception as error:  # sqlite / disk errors: keep the dialog open, nothing half-done is hidden
            QMessageBox.warning(self, "Assets Not Saved", f"Could not save the assets: {error}")
            return
        for record in saved:
            self.runner.keep_photo(record.avatar_path)
        self.saved_records = saved
        self.accept()

    def done(self, result: int) -> None:
        self.runner.shutdown()
        super().done(result)


# --------------------------------------------------------------------------- summary card

class AssetStatCard(QFrame):
    """Compact summary card (label / icon + value [+ ring] / detail) that fits six in a row."""

    def __init__(self, spec: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.setFixedHeight(90)  # v1.34.0 (was 112): the page fits a maximized window
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 7, 11, 7)
        layout.setSpacing(2)
        label = ElidedLabel(spec["label"])
        label.setObjectName("StatLabel")
        layout.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(IconTile(spec["icon"], 32, 18), alignment=Qt.AlignmentFlag.AlignVCenter)
        value = QLabel(spec["value"])
        value.setObjectName("AssetStatValue")
        row.addWidget(value, alignment=Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        if "progress" in spec:
            row.addWidget(ProgressRing(spec["progress"], 40), alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        detail = ElidedLabel(spec["detail"])
        detail.setObjectName("TrendLabel" if spec.get("trend") else "AssetStatDetail")
        layout.addWidget(detail)


# --------------------------------------------------------------------------- page

class _SyncEmitter(QObject):
    finished = Signal(int, object)  # store asset id, SyncResult | Exception


class _PhotoEmitter(QObject):
    refreshed = Signal(object, str)  # creator id, new photo path ("" = nothing better found)


class AssetsPage(QWidget):
    linkedCreatorsChanged = Signal(int)  # v1.20.0: page identifier of an asset whose linked creators changed
    openCreatorRequested = Signal(str)   # v1.31.0: Linked Creators avatar / @handle -> MainWindow opens it in Creators
    creatorAdded = Signal(str)           # v1.47.0 Quick Link saved a new creator ("@handle") -> Creators reloads

    FILTER_TABS = ("All Assets", "Monetized", "Non-Monetized", "Pending")
    DETAILS_WIDTH = 380
    CARD_SPACING = 13           # v1.30.0: 1rem gap (design px, scaled with the UI)
    DETAILS_MAX_WIDTH = 460     # v1.30.0: Details panel grows with wide windows (min DETAILS_WIDTH)
    MAX_CARD_COLUMNS = 6

    def __init__(self, parent: QWidget | None = None, store=None):
        super().__init__(parent)
        self.setObjectName("AssetsPage")
        self._store = store
        self.import_services = None  # AssetServices for Add Asset > Auto Import (None = real fetchers + Gemini)
        self.youtube_fetch = None    # v1.12.0 Sync Now fetcher (None = youtube_sync.http_get); tests inject a fake
        self.sync_in_background = True
        self.syncing: set[int] = set()  # store ids with a sync running
        self.performance_page = None  # v1.50.0 open Performance page (Recent Performance > Details); was a window
        self._sync_emitter = _SyncEmitter(self)
        self._sync_emitter.finished.connect(self._on_sync_finished)
        # v1.15.0 linked-creator photos: refresher(creator) -> new path; None = real profile sync, except offscreen
        self.photo_refresher = None
        self.photo_refresh_attempted: set = set()  # creator ids tried this session (one try each)
        self.photo_threads: list[threading.Thread] = []
        self._photo_emitter = _PhotoEmitter(self)
        self._photo_emitter.refreshed.connect(self._on_photo_refreshed)
        self.assets: list[Asset] = self._saved_assets() + self._demo_assets()
        self.checked_ids: set[int] = set()  # multi-selected cards (v1.11.0); separate from the details selection
        self.active_tab = "All Assets"
        self.platform_filter = "All"
        self.type_filter = "All"
        self.search_text = ""
        self.selected_id: int | None = self.assets[0].identifier if self.assets else None
        self.cards: list[AssetCard] = []
        self._card_columns = 0
        self._stat_columns = 0
        self._filter_wrapped: bool | None = None

        # v1.50.0: Performance (Recent Performance > Details) is a page of its own: view_stack holds the browse view
        # (grid / asset browser + Details panel) and, while open, the PerformancePage, which hides both.
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        self.view_stack = QStackedWidget()
        self.view_stack.setObjectName("AssetsViewStack")
        self.browse_view = QWidget()
        self.browse_view.setObjectName("AssetsBrowseView")
        self.view_stack.addWidget(self.browse_view)
        page_layout.addWidget(self.view_stack)
        root = QHBoxLayout(self.browse_view)
        root.setContentsMargins(20, 12, 16, 12)  # v1.34.0 (was 16 top / bottom)
        root.setSpacing(16)
        self.main = QWidget()
        self.main.setObjectName("AssetsMain")
        self.main.setMinimumWidth(0)
        self.outer = QVBoxLayout(self.main)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(10)
        # v1.41.0: Open Asset shows the asset's page in the app's own browser (the panel Creators uses for "Open
        # Creator Page"), in place of the grid; the Details panel stays on the right. Back to Assets restores the grid.
        self.center_stack = QStackedWidget()
        self.center_stack.setObjectName("AssetsCenterStack")
        self.center_stack.addWidget(self.main)
        self.asset_browser = ProfileBrowserPanel(back_text="Back to Assets", loading_text="Loading page…")
        self.asset_browser.backRequested.connect(self.close_asset_page)
        self.center_stack.addWidget(self.asset_browser)
        self.browser_asset_id: int | None = None
        root.addWidget(self.center_stack, stretch=1)
        self._build_header()
        self._build_stats()
        self._build_filters()
        self._build_cards()
        self._build_details(root)
        self.refresh_all()
        # v1.20.0: links made on another page (Creators > Link to Asset) refresh this page at once
        from app.services.creator_links import link_events

        link_events().changed.connect(self._on_links_changed_elsewhere)

    # ----- header
    def _build_header(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        title = QLabel("My Assets")
        title.setObjectName("PageTitle")
        heading.addWidget(title)
        subtitle = ElidedLabel("Manage your monetized and non-monetized channels, pages, and accounts in one place.")
        subtitle.setObjectName("PageSubtitle")
        heading.addWidget(subtitle)
        row.addLayout(heading, stretch=1)
        self.import_button = QPushButton("  Import Assets")
        self.import_button.setObjectName("AssetImportButton")
        self.import_button.setIcon(icon("upload", size=18))
        self.import_button.setFixedHeight(40)
        self.import_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.import_button.clicked.connect(self.import_assets)
        row.addWidget(self.import_button, alignment=Qt.AlignmentFlag.AlignTop)
        self.add_button = QPushButton("  Add Asset")
        self.add_button.setObjectName("AddCreatorButton")
        self.add_button.setIcon(icon("plus", size=18))
        self.add_button.setFixedHeight(40)
        self.add_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.add_button.clicked.connect(self.add_asset)
        row.addWidget(self.add_button, alignment=Qt.AlignmentFlag.AlignTop)
        self.outer.addLayout(row)

    def _set_header_compact(self, compact: bool) -> None:
        """v1.30.0: very narrow main area (Details open on a small window): icon-only header buttons, no clipping."""
        for button, text in ((self.import_button, "  Import Assets"), (self.add_button, "  Add Asset")):
            button.setText("" if compact else text)
            button.setToolTip(text.strip() if compact else "")

    # ----- six summary cards
    def _build_stats(self) -> None:
        # v1.30.0: the summary cards live in their own box so a narrow list column (2 stat columns) can scroll
        # them with the asset cards instead of squeezing everything at the 900 x 640 minimum window
        self.stats_box = QWidget()
        self.stats_box.setObjectName("AssetStatsBox")
        self.stats_grid = QGridLayout(self.stats_box)
        self.stats_grid.setContentsMargins(0, 0, 0, 0)
        self.stats_grid.setHorizontalSpacing(12)
        self.stats_grid.setVerticalSpacing(12)
        self.stat_cards: list[AssetStatCard] = []
        self._stats_scrolling = False
        self.outer.addWidget(self.stats_box)

    def _stat_specs(self) -> list[dict]:
        total = len(self.assets)
        monetized = [a for a in self.assets if a.monetization == "Monetized"]
        non = sum(a.monetization == "Non-Monetized" for a in self.assets)
        pending = sum(a.monetization == "Pending" for a in self.assets)
        followers = sum(a.followers for a in self.assets)
        avg = round(sum(a.avg_earnings for a in monetized) / len(monetized)) if monetized else 0
        monthly = sum(a.avg_earnings for a in monetized)
        distribution = platform_distribution(self.assets)
        used = [name for name, data in distribution.items() if data["count"]]
        m_share = round(len(monetized) * 100 / total) if total else 0
        n_share = round(non * 100 / total) if total else 0
        return [
            {"icon": "layers", "label": "Total Assets", "value": str(total), "detail": f"{pending} pending review"},
            {"icon": "check-circle", "label": "Monetized", "value": str(len(monetized)), "detail": f"{m_share}% of total", "progress": m_share},
            {"icon": "tag", "label": "Non-Monetized", "value": str(non), "detail": f"{n_share}% of total", "progress": n_share},
            # v1.46.2 real data only: the made-up "+8.4% this month" trend is demo-mode only
            {"icon": "users", "label": "Total Followers", "value": format_count(followers), "detail": "↗ +8.4% this month", "trend": True}
            if demo_data_enabled() else
            {"icon": "users", "label": "Total Followers", "value": format_count(followers), "detail": "Across your assets"},
            {"icon": "money", "label": "Avg Monthly Earnings", "value": format_money(avg), "detail": f"{format_money(monthly)} total / mo"},
            {"icon": "grid", "label": "Platforms", "value": str(len(used)), "detail": ", ".join(used)},
        ]

    def refresh_stats(self) -> None:
        for card in self.stat_cards:
            self.stats_grid.removeWidget(card)
            card.hide()  # never left painted until the deferred delete runs
            card.deleteLater()
        self.stat_cards = [AssetStatCard(spec) for spec in self._stat_specs()]
        self._stat_columns = 0
        self._apply_layout()

    def _place_stats(self, columns: int) -> None:
        if columns == self._stat_columns:
            return
        self._stat_columns = columns
        for card in self.stat_cards:
            self.stats_grid.removeWidget(card)
        for index, card in enumerate(self.stat_cards):
            self.stats_grid.addWidget(card, index // columns, index % columns)
        for column in range(6):
            self.stats_grid.setColumnStretch(column, 1 if column < columns else 0)

    def _set_stats_scrolling(self, scrolling: bool) -> None:
        """v1.30.0: narrow list column -> the summary cards scroll with the asset cards (top of the grid host)."""
        if scrolling == self._stats_scrolling or not hasattr(self, "cards_host"):
            return
        self._stats_scrolling = scrolling
        host_layout = self.cards_host.layout()
        if scrolling:
            self.outer.removeWidget(self.stats_box)
            host_layout.insertWidget(0, self.stats_box)
        else:
            host_layout.removeWidget(self.stats_box)
            self.outer.insertWidget(1, self.stats_box)  # header row, stats, filters, cards
        self.stats_box.show()

    # ----- filters
    def _build_filters(self) -> None:
        self.filter_bar = QFrame()
        self.filter_bar.setObjectName("AssetFilterBar")
        self.filter_grid = QGridLayout(self.filter_bar)
        self.filter_grid.setContentsMargins(0, 0, 0, 0)
        self.filter_grid.setHorizontalSpacing(8)
        self.filter_grid.setVerticalSpacing(8)

        self.chips = QWidget()
        self.chips_grid = QGridLayout(self.chips)  # v1.30.0: 4 in a row, 2 x 2 when the list column is narrow
        self.chips_grid.setContentsMargins(0, 0, 0, 0)
        self.chips_grid.setSpacing(8)
        self._chip_columns = 0
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_buttons: dict[str, QPushButton] = {}
        for label in self.FILTER_TABS:
            button = QPushButton(label)
            button.setObjectName("CategoryChip")
            button.setCheckable(True)
            button.setChecked(label == self.active_tab)
            button.setFixedHeight(36)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda checked=False, value=label: self.set_tab(value))
            self.tab_group.addButton(button)
            self.tab_buttons[label] = button
        self._place_chips(len(self.FILTER_TABS))

        self.tools = QWidget()
        self.tools_grid = QGridLayout(self.tools)  # v1.30.0: search drops below the two combos when narrow
        self.tools_grid.setContentsMargins(0, 0, 0, 0)
        self.tools_grid.setSpacing(8)
        self._tools_stacked: bool | None = None
        self.platform_combo = CreatorComboBox()
        self.platform_combo.setObjectName("FilterComboBox")
        self.platform_combo.addItems(["All Platforms", *ASSET_PLATFORMS])
        install_value_icons(self.platform_combo, "platform")   # v1.39.0: layers + brand logos
        self.platform_combo.setFixedSize(160, 36)               # room for the 16 px icon ("All Platforms" never clips)
        self.platform_combo.currentTextChanged.connect(self.set_platform)
        self.type_combo = CreatorComboBox()
        self.type_combo.setObjectName("FilterComboBox")
        self.type_combo.addItems(["All Asset Types", *ASSET_TYPES])
        self.type_combo.setFixedSize(150, 36)
        self.type_combo.currentTextChanged.connect(self.set_type)
        self.search = QLineEdit()
        self.search.setObjectName("CreatorSearch")
        self.search.setPlaceholderText("Search assets...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search.setMinimumWidth(150)
        search_icon = IconLabel("search", 18, "#77776F", self.search)
        search_icon.move(12, 9)
        self.search.textChanged.connect(self.set_search)
        self._place_tools(False)
        self.outer.addWidget(self.filter_bar)

    def _place_chips(self, columns: int) -> None:
        """v1.30.0: lay the filter chips out in ``columns`` columns (4 = one row, 2 = 2 x 2)."""
        if columns == self._chip_columns:
            return
        self._chip_columns = columns
        buttons = [self.tab_buttons[label] for label in self.FILTER_TABS]
        for button in buttons:
            self.chips_grid.removeWidget(button)
        for index, button in enumerate(buttons):
            self.chips_grid.addWidget(button, index // columns, index % columns)
        for column in range(len(buttons)):
            self.chips_grid.setColumnStretch(column, 1 if column < columns and columns < len(buttons) else 0)

    def _chips_row_width(self) -> int:
        """Design px the chips need in a single row."""
        real = sum(button.minimumWidth() for button in self.tab_buttons.values())  # font metrics: real px
        return ui_scale.design_width(real) + 8 * (len(self.tab_buttons) - 1)

    def _place_tools(self, stacked: bool) -> None:
        """v1.30.0: [platform][type][search] in one row, or the search on its own row below the combos."""
        if stacked == self._tools_stacked:
            return
        self._tools_stacked = stacked
        for widget in (self.platform_combo, self.type_combo, self.search):
            self.tools_grid.removeWidget(widget)
        self.tools_grid.addWidget(self.platform_combo, 0, 0)
        self.tools_grid.addWidget(self.type_combo, 0, 1)
        if stacked:
            self.tools_grid.addWidget(self.search, 1, 0, 1, 3)
            self.tools_grid.setColumnStretch(2, 1)
        else:
            self.tools_grid.addWidget(self.search, 0, 2)
            self.tools_grid.setColumnStretch(2, 1)

    def _place_filters(self, wrapped: bool) -> None:
        if wrapped == self._filter_wrapped:
            return
        self._filter_wrapped = wrapped
        self.filter_grid.removeWidget(self.chips)
        self.filter_grid.removeWidget(self.tools)
        self.filter_grid.addWidget(self.chips, 0, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        if wrapped:
            self.filter_grid.addWidget(self.tools, 1, 0)
            self.filter_grid.setColumnStretch(0, 1)
            self.filter_grid.setColumnStretch(1, 0)
        else:
            self.filter_grid.addWidget(self.tools, 0, 1)
            self.filter_grid.setColumnStretch(0, 0)
            self.filter_grid.setColumnStretch(1, 1)

    # ----- asset cards
    def _build_cards(self) -> None:
        self.cards_scroll = QScrollArea()
        self.cards_scroll.setObjectName("AssetCardsScroll")
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.cards_host = AssetGridHost()
        self.cards_host.bandChanged.connect(self._on_band)
        self.cards_host.emptyClicked.connect(self.clear_selection)
        self.cards_host.contextRequested.connect(lambda pos: self.open_selection_menu(None, pos))
        host_layout = QVBoxLayout(self.cards_host)
        host_layout.setContentsMargins(0, 0, 4, 0)
        host_layout.setSpacing(8)
        self.cards_grid = QGridLayout()
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setHorizontalSpacing(self.CARD_SPACING)
        self.cards_grid.setVerticalSpacing(self.CARD_SPACING)
        host_layout.addLayout(self.cards_grid)
        self.empty_label = QLabel("No assets match these filters.")
        self.empty_label.setObjectName("MutedText")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setMinimumHeight(120)
        host_layout.addWidget(self.empty_label)
        host_layout.addStretch()
        self.result_label = QLabel()
        self.result_label.setObjectName("AssetResultCount")
        self.cards_scroll.setWidget(self.cards_host)
        self.outer.addWidget(self.cards_scroll, stretch=1)
        # v1.34.0: the count sits under the grid (not inside it), so the grid's viewport holds only complete rows
        self.outer.addWidget(self.result_label)
        self._band_base: set[int] = set()
        self.cards_host.bandFinished.connect(lambda: setattr(self, "_band_base", set(self.checked_ids)))
        # v1.34.0: the visible card rows always fill the grid exactly (no half-cut last row) and the wheel scrolls
        # one whole row per notch, so the rows stay complete while scrolling; extra records stay reachable below.
        self._card_pitch = 0
        self._fit_rows_signature = None
        self.cards_scroll.viewport().installEventFilter(self)
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.cards_scroll)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self.clear_selection)

    def _place_cards(self, columns: int, force: bool = False) -> None:
        if columns == self._card_columns and not force:
            return
        self._card_columns = columns
        for card in self.cards:
            self.cards_grid.removeWidget(card)
        for index, card in enumerate(self.cards):
            self.cards_grid.addWidget(card, index // columns, index % columns)
        for column in range(6):
            self.cards_grid.setColumnStretch(column, 1 if column < columns else 0)
            self.cards_grid.setColumnMinimumWidth(column, 0)

    def _fit_card_rows(self, force: bool = False) -> None:
        """v1.34.0: card height so N complete rows fill the grid's viewport (inside the card's min / max height)."""
        if not self.cards:
            return
        viewport = self.cards_scroll.viewport().height()
        spacing = self.cards_grid.verticalSpacing()
        low, high = ui_scale.px(AssetCard.MIN_HEIGHT), ui_scale.px(AssetCard.MAX_HEIGHT)
        if viewport <= low:
            height, rows = low, 1
        else:
            rows = max(1, (viewport + spacing) // (low + spacing))
            height = (viewport + spacing) // rows - spacing
            if height > high:  # a tall grid: one more, still complete row instead of oversized cards
                more = (viewport + spacing) // (rows + 1) - spacing
                if more >= low:
                    rows, height = rows + 1, more
                else:  # a short grid: taller cards (up to MAX_HEIGHT + 60), the next row stays out of sight
                    height = min(height, ui_scale.px(AssetCard.MAX_HEIGHT + 60))
            height = max(low, height)
        signature = (height, ui_scale.current_factor(), len(self.cards), viewport)
        if signature == self._fit_rows_signature and not force:
            return
        self._fit_rows_signature = signature
        minimum = ui_scale.px(AssetCard.MIN_WIDTH)
        for card in self.cards:
            if card.minimumWidth() != minimum:
                card.setMinimumWidth(minimum)
            if card.height() != height or card.minimumHeight() != height:
                card.setFixedHeight(height)
        self._card_pitch = height + spacing
        bar = self.cards_scroll.verticalScrollBar()
        bar.setSingleStep(self._card_pitch)
        bar.setPageStep(max(self._card_pitch, rows * self._card_pitch))

    def visible_card_rows(self) -> tuple[int, int]:
        """(complete rows, partly visible rows) of the asset grid at the current scroll position (tests)."""
        top = self.cards_scroll.verticalScrollBar().value()
        bottom = top + self.cards_scroll.viewport().height()
        complete = partial = 0
        seen = set()
        for card in self.cards:
            y = card.geometry().top()
            if y in seen:
                continue
            seen.add(y)
            card_bottom = card.geometry().bottom() + 1
            if y >= top and card_bottom <= bottom:
                complete += 1
            elif card_bottom > top and y < bottom:
                partial += 1
        return complete, partial

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if getattr(self, "cards_scroll", None) is not None and obj is self.cards_scroll.viewport():
            if event.type() == QEvent.Type.Resize:
                QTimer.singleShot(0, self._fit_card_rows)
            elif event.type() == QEvent.Type.Wheel and self._card_pitch > 0 and not event.modifiers():
                steps = event.angleDelta().y() / 120.0
                if steps:
                    bar = self.cards_scroll.verticalScrollBar()
                    row = round(bar.value() / self._card_pitch) - (1 if steps > 0 else -1) * max(1, round(abs(steps)))
                    bar.setValue(max(0, min(bar.maximum(), row * self._card_pitch)))
                    return True
        return super().eventFilter(obj, event)

    # ----- details panel
    def _build_details(self, root: QHBoxLayout) -> None:
        self.details_scroll = QScrollArea()
        self.details_scroll.setObjectName("VideoDetailsScroll")
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.details_scroll.setFixedWidth(self.DETAILS_WIDTH)
        ui_scale.set_no_scale(self.details_scroll)  # v1.30.0: width set in _apply_layout (min/max, ui_scale.px)
        self.details = AssetDetailsPanel()
        self.details_scroll.setWidget(self.details)
        self.details.backRequested.connect(self.hide_details)
        self.details.openRequested.connect(self.open_asset)
        self.details.editRequested.connect(self.edit_asset)
        self.details.deleteRequested.connect(self.delete_asset)
        self.details.monetizationRequested.connect(self.toggle_monetization)
        self.details.linkCreatorRequested.connect(self.link_creator)
        self.details.syncRequested.connect(self.sync_now)
        self.details.performanceRequested.connect(self.open_performance)
        self.details.unlinkCreatorRequested.connect(self.confirm_unlink_creator)
        self.details.openCreatorRequested.connect(self.openCreatorRequested)
        self.details.quickLinkRequested.connect(lambda identifier: self.quick_link(identifier))
        root.addWidget(self.details_scroll)
        from app.widgets.assets import QuickLinkToast

        self.quick_toast = QuickLinkToast(self)

    def hide_details(self) -> None:
        self.details_scroll.hide()
        for card in self.cards:
            card.set_selected(False)
        self._apply_layout()

    def show_details(self) -> None:
        if self.details_scroll.isHidden():
            self.details_scroll.show()
            self._apply_layout()

    # ----- data
    def _asset(self, identifier: int | None) -> Asset | None:
        return next((a for a in self.assets if a.identifier == identifier), None)

    def _filtered(self, ignore_tab: bool = False) -> list[Asset]:
        query = self.search_text.lower()
        result = []
        for asset in self.assets:
            if self.platform_filter != "All" and asset.platform != self.platform_filter:
                continue
            if self.type_filter != "All" and asset.asset_type != self.type_filter:
                continue
            if not ignore_tab and self.active_tab != "All Assets" and asset.monetization != self.active_tab:
                continue
            if query and not any(query in value.lower() for value in (asset.name, asset.handle, asset.niche, asset.platform, *asset.creators)):
                continue
            result.append(asset)
        return result

    def refresh_all(self) -> None:
        self.refresh_stats()
        self.refresh_table()

    def refresh_table(self) -> None:
        """Rebuild the asset cards for the current filters (name kept for existing callers)."""
        self.update_creator_photos()
        base = self._filtered(ignore_tab=True)
        counts = {"All Assets": len(base)}
        for state in MONETIZATION_STATES:
            counts[state] = sum(a.monetization == state for a in base)
        bold = QFont(self.font())
        bold.setBold(True)
        metrics = QFontMetrics(bold)
        for label, button in self.tab_buttons.items():
            button.setText(f"{label} ({counts[label]})")
            button.setMinimumWidth(metrics.horizontalAdvance(button.text()) + 30)
        if hasattr(self, "details_scroll"):  # counts changed the chip widths: re-pick one row vs 2 x 2
            self._place_chips(len(self.FILTER_TABS) if self._main_width() >= self._chips_row_width() else 2)

        records = self._filtered()
        visible = {a.identifier for a in records}
        self.checked_ids &= visible  # never keep (or delete) cards the filters hide
        self._band_base = set(self.checked_ids)
        if self.selected_id not in {a.identifier for a in records}:
            self.selected_id = records[0].identifier if records else None
        details_open = not self.details_scroll.isHidden()
        for card in self.cards:
            self.cards_grid.removeWidget(card)
            card.hide()
            card.setParent(None)
            card.deleteLater()
        self.cards = []
        for asset in records:
            card = AssetCard(asset, selected=details_open and asset.identifier == self.selected_id)
            card.clicked.connect(self.select_asset)
            card.toggleRequested.connect(self.toggle_checked)
            card.contextRequested.connect(self.open_selection_menu)
            self.cards.append(card)
        self.empty_label.setText("No assets yet. Add your first one with + Add Asset or Excel Sync."
                                 if not self.assets else "No assets match these filters.")   # v1.46.2
        self.empty_label.setVisible(not records)
        self.result_label.setText(f"Showing {len(records)} of {len(self.assets)} assets")
        self._sync_checks()
        self._card_columns = 0
        self._apply_layout()
        self._show_asset_details(self._asset(self.selected_id))

    def set_tab(self, value: str) -> None:
        self.active_tab = value
        self.refresh_table()

    def set_platform(self, text: str) -> None:
        self.platform_filter = "All" if text.startswith("All") else text
        self.refresh_table()

    def set_type(self, text: str) -> None:
        self.type_filter = "All" if text.startswith("All") else text
        self.refresh_table()

    def set_search(self, text: str) -> None:
        self.search_text = text.strip()
        self.refresh_table()

    def select_asset(self, identifier: int) -> None:
        """Plain click on a card: open it in the details panel (unchanged) and drop any multi-selection."""
        self.clear_selection()
        self.selected_id = identifier
        self._show_asset_details(self._asset(identifier))
        self.details_scroll.verticalScrollBar().setValue(0)
        self.show_details()
        for card in self.cards:
            card.set_selected(card.asset.identifier == identifier)

    # ----- YouTube sync (v1.12.0)
    def youtube_state(self, asset: Asset | None) -> dict | None:
        """Recent Performance data for a saved YouTube asset (None for demo / other platforms)."""
        if asset is None or asset.store_id is None or asset.platform != "YouTube":
            return None
        from app.services.asset_performance import performance_videos
        from app.services.youtube_sync import recent_performance

        try:
            record = self.store().get_asset(asset.store_id)
            videos = recent_performance(self.store(), asset.store_id)
            perf_videos = performance_videos(self.store().video_snapshots(asset.store_id))  # v1.42.0 every synced video
            metrics = self.store().asset_metrics(asset.store_id)
        except Exception:  # an unreadable database must not break the page
            return {"videos": [], "perf_videos": [], "metrics": {}, "syncing": asset.store_id in self.syncing}
        if record is None:
            return None
        return {
            "channel_id": record.youtube_channel_id, "last_sync_at": record.last_sync_at,
            "sync_status": record.sync_status, "sync_error": record.sync_error,
            "sync_attempt_at": record.sync_attempt_at, "videos": videos, "perf_videos": perf_videos,
            "metrics": metrics, "syncing": asset.store_id in self.syncing,
        }

    def open_performance(self, identifier: int):
        """Recent Performance "Details ›" / chart click: the Performance page inside My Assets (v1.50.0; was a modal
        window in v1.42.0), real synced data only. It hides the grid and the Details panel; Back / Esc return to
        exactly that view. Returns the page (None when the asset has nothing synced)."""
        from app.widgets.asset_performance import PerformancePage

        asset = self._asset(identifier)
        state = self.youtube_state(asset)
        if asset is None or not state or not state.get("perf_videos"):
            return None
        self._drop_performance_page()
        page = PerformancePage(asset, state)
        page.asset_identifier = identifier
        page.openVideoRequested.connect(lambda url, ident=identifier: self.open_performance_video(ident, url))
        page.syncRequested.connect(lambda ident=identifier: self.sync_now(ident))
        page.backRequested.connect(self.close_performance)
        self.performance_page = page
        self.view_stack.addWidget(page)
        self.view_stack.setCurrentWidget(page)
        page.setFocus(Qt.FocusReason.OtherFocusReason)
        return page

    @property
    def performance_dialog(self):
        """Old name (v1.42.0 window) of ``performance_page``, kept for existing callers."""
        return self.performance_page

    @performance_dialog.setter
    def performance_dialog(self, value) -> None:
        self.performance_page = value

    @property
    def performance_open(self) -> bool:
        return self.performance_page is not None and self.view_stack.currentWidget() is self.performance_page

    def close_performance(self) -> None:
        """Back / Esc: show the browse view again as it was (grid or asset page, selection, Details, scroll)."""
        self.view_stack.setCurrentWidget(self.browse_view)
        self._drop_performance_page()

    def _drop_performance_page(self) -> None:
        page = getattr(self, "performance_page", None)
        self.performance_page = None
        if page is None:
            return
        try:
            if self.view_stack.currentWidget() is page:
                self.view_stack.setCurrentWidget(self.browse_view)
            self.view_stack.removeWidget(page)
            page.hide()
            page.deleteLater()
        except RuntimeError:
            pass

    def open_performance_video(self, identifier: int, url: str) -> None:
        """Performance page > Open: the video page inside the app (same in-app browser as Open Asset), never the
        system browser. The Performance page closes; "Back to Assets" returns to the grid."""
        from app.services.profile_urls import ProfileTarget

        asset = self._asset(identifier)
        if asset is None or not url:
            return
        self.close_performance()
        platform = asset_target(asset).platform or asset.platform.lower()
        self.browser_asset_id = identifier
        self.center_stack.setCurrentWidget(self.asset_browser)
        self.asset_browser.open(ProfileTarget(True, url, platform, "saved"), asset.handle)

    def _show_asset_details(self, asset: Asset | None) -> None:
        self.details.set_asset(asset, self.youtube_state(asset))

    def sync_now(self, identifier: int) -> None:
        """Sync Now: read the channel's public RSS feed off the UI thread, then refresh the details panel."""
        asset = self._asset(identifier)
        if asset is None or asset.store_id is None or asset.store_id in self.syncing:
            return
        from app.services.youtube_sync import http_get, sync_asset

        store, store_id = self.store(), asset.store_id
        fetch = self.youtube_fetch or http_get
        self.syncing.add(store_id)
        if self.selected_id == identifier:
            self._show_asset_details(asset)
        self._refresh_performance_dialog()

        def work() -> None:
            try:
                result = sync_asset(store, store_id, fetch)
            except Exception as error:  # e.g. asset deleted meanwhile
                result = error
            self._sync_emitter.finished.emit(store_id, result)

        if self.sync_in_background:
            threading.Thread(target=work, name=f"youtube-sync-{store_id}", daemon=True).start()
        else:
            work()

    def _on_sync_finished(self, store_id: int, _result) -> None:
        self.syncing.discard(store_id)
        selected = self.selected_id
        self.reload_saved()
        self.selected_id = selected
        self._show_asset_details(self._asset(selected))
        self._refresh_performance_dialog()

    def _refresh_performance_dialog(self) -> None:
        dialog = getattr(self, "performance_dialog", None)
        if dialog is None:
            return
        try:
            state = self.youtube_state(self._asset(dialog.asset_identifier))
            if state is not None:
                dialog.set_state(state)
        except RuntimeError:
            self.performance_dialog = None

    # ----- multi-select (v1.11.0)
    def _sync_checks(self) -> None:
        for card in self.cards:
            card.set_checked(card.asset.identifier in self.checked_ids)

    def selected_assets(self) -> list[Asset]:
        """Multi-selected assets in grid order."""
        return [a for a in self._filtered() if a.identifier in self.checked_ids]

    def set_checked_ids(self, identifiers) -> None:
        visible = {a.identifier for a in self._filtered()}
        self.checked_ids = set(identifiers) & visible
        self._band_base = set(self.checked_ids)
        self._sync_checks()

    def toggle_checked(self, identifier: int) -> None:
        """Ctrl+click on a card or a click on its checkbox."""
        self.set_checked_ids(self.checked_ids ^ {identifier})

    def select_all(self) -> None:
        """Select every card the current tab / platform / type / search filters show."""
        self.set_checked_ids(a.identifier for a in self._filtered())

    def clear_selection(self) -> None:
        if self.checked_ids:
            self.set_checked_ids(())

    def _on_band(self, rect: QRect, additive: bool) -> None:
        hit = {card.asset.identifier for card in self.cards if card.isVisible() and card.geometry().intersects(rect)}
        base = self._band_base if additive else set()
        self.checked_ids = base | hit
        self._sync_checks()

    MENU_ICON_COLOR = "#171717"
    MENU_ICON_SIZE = 18
    MENU_DISABLED_OPACITY = 0.4  # v1.26.0: Open / Edit at 2+ selected are shown at 40 % (text via theme.qss rgba)

    @classmethod
    def menu_icon(cls, name: str) -> QIcon:
        """Black line icon for the right-click menu; its Disabled mode is the same icon at 40 % opacity (instead of
        Qt's grey-embossed default) so a disabled item's icon and text both read as 40 %."""
        normal = icon(name, cls.MENU_ICON_COLOR, cls.MENU_ICON_SIZE)
        source = normal.pixmap(QSize(cls.MENU_ICON_SIZE, cls.MENU_ICON_SIZE), 2.0)
        faded = QPixmap(source.size())
        faded.setDevicePixelRatio(source.devicePixelRatio())
        faded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(faded)
        painter.setOpacity(cls.MENU_DISABLED_OPACITY)
        painter.drawPixmap(0, 0, source)
        painter.end()
        result = QIcon(source)
        result.addPixmap(faded, QIcon.Mode.Disabled)
        return result

    def _menu_open(self, identifier: int | None, *_args) -> None:
        if identifier is not None:
            self.open_asset(identifier)

    def _menu_edit(self, identifier: int | None, *_args) -> None:
        if identifier is not None:
            self.edit_asset(identifier)

    def menu_targets(self) -> list[Asset]:
        """Assets the right-click actions act on: the multi-selection in grid order."""
        return self.selected_assets()

    def selection_menu(self, identifier: int | None = None) -> QMenu:
        """Right-click menu (v1.26.0, owner mockup), in this order:
        Select All, Unselect All, ─, Open Asset, Edit Asset, Link / Unlink Creator, ─, Delete Assets (N).

        Selection rule (file-manager style, unchanged since v1.11.0): right-click on a card that is already selected
        keeps the whole multi-selection; right-click on a card that is not selected replaces the selection with that
        card (also when nothing was selected); right-click on empty grid space keeps the selection as it is.
        Open / Edit act on the single selected asset and are disabled (shown at 40 %) when 0 or 2+ are selected;
        Link / Unlink acts on every selected asset (2+ = one group dialog, see `link_creators_group`); N = live count.
        """
        if identifier is not None and identifier not in self.checked_ids and self._asset(identifier) is not None:
            self.set_checked_ids({identifier})
        targets = self.menu_targets()
        count = len(targets)
        target_ids = [a.identifier for a in targets]
        single = target_ids[0] if count == 1 else None
        menu = QMenu(self)
        menu.setObjectName("AssetSelectionMenu")
        menu.link_targets = list(target_ids)
        menu.link_target = single if single is not None else (identifier if identifier in target_ids else None)
        select_all = menu.addAction(self.menu_icon("check-square"), "Select All", self.select_all)
        select_all.setEnabled(bool(self._filtered()))
        unselect = menu.addAction(self.menu_icon("square"), "Unselect All", self.clear_selection)
        unselect.setEnabled(count > 0)
        menu.addSeparator()
        open_action = menu.addAction(self.menu_icon("external-link"), "Open Asset",
                                     partial(self._menu_open, single))
        open_action.setEnabled(count == 1)
        edit_action = menu.addAction(self.menu_icon("pencil"), "Edit Asset",
                                     partial(self._menu_edit, single))
        edit_action.setEnabled(count == 1)
        link_action = menu.addAction(self.menu_icon("user-plus"), "Link / Unlink Creator",
                                     partial(self.link_creators_for, tuple(target_ids)))
        link_action.setEnabled(count > 0)
        menu.addSeparator()
        delete = menu.addAction(self.menu_icon("trash"), f"Delete Assets ({count})", self.delete_selected)
        delete.setEnabled(count > 0)
        return menu

    def open_selection_menu(self, identifier: int | None, global_pos: QPoint) -> None:
        menu = self.selection_menu(identifier)
        menu.exec(global_pos)
        menu.deleteLater()

    def delete_selected(self) -> None:
        assets = self.selected_assets()
        if not assets:
            return
        count = len(assets)
        noun = "asset" if count == 1 else "assets"
        saved = sum(a.store_id is not None for a in assets)
        detail = f"{saved} saved {'asset' if saved == 1 else 'assets'} will be removed from your library" if saved else ""
        demo = count - saved
        if demo:
            demo_text = f"{demo} demo {'asset' if demo == 1 else 'assets'} will stay hidden after restart"
            detail = f"{detail}; {demo_text}" if detail else demo_text
        question = f"Delete {count} selected {noun}?\n\n{detail[0].upper() + detail[1:]}."
        answer = QMessageBox.question(
            self, f"Delete Assets ({count})", question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._delete_assets(assets)

    # ----- delete persistence (single + bulk share this)
    def _delete_assets(self, assets: list[Asset]) -> int:
        """Delete assets for good: saved rows from library_store (+ their cached avatar), demo rows by stable demo id
        in library_store's deleted_demo_assets table. Then refresh grid, stats, tab counts, details; clear selection."""
        if not assets:
            return 0
        demo_ids = [a.identifier for a in assets if a.store_id is None]
        if demo_ids:
            self.store().add_deleted_demo_assets(demo_ids)
        for asset in assets:
            if asset.store_id is None:
                continue
            self.store().delete_asset(asset.store_id)
            if asset.avatar_path:
                try:
                    from pathlib import Path

                    Path(asset.avatar_path).unlink(missing_ok=True)
                except OSError:
                    pass
        removed = {a.identifier for a in assets}
        if self.browser_asset_id in removed:
            self.close_asset_page()   # v1.41.0: the deleted asset's page must not stay open
        self.assets = [a for a in self.assets if a.identifier not in removed]
        if self.selected_id in removed:
            self.selected_id = None
        self.checked_ids = set()
        self._band_base = set()
        self.refresh_all()
        return len(removed)

    def _demo_assets(self) -> list[Asset]:
        """ASSET_RECORDS minus the demo assets the user deleted (stable ids kept in library_store).
        v1.46.2: none at all unless CMP_DEMO_DATA=1 (app/data/demo_mode.py) - deleted_demo_assets is left as it is."""
        records = demo_asset_records()
        if not records:
            return []
        try:
            hidden = self.store().deleted_demo_assets()
        except Exception:  # an unreadable database must not break the page
            hidden = set()
        return [replace(asset) for asset in records if asset.identifier not in hidden]

    # ----- saved assets (library_store)
    def store(self):
        if self._store is None:
            from app.storage.library_store import library_store

            self._store = library_store()
        return self._store

    def _saved_assets(self) -> list[Asset]:
        from app.services.asset_import import asset_from_record

        try:
            records = self.store().list_assets()
        except Exception:  # an unreadable database must not break the page
            return []
        return [asset_from_record(record) for record in reversed(records)]  # newest first

    def reload_saved(self) -> None:
        """Re-read saved assets (after Add Asset / Excel Sync); demo rows stay as they are."""
        demo = [a for a in self.assets if a.store_id is None]
        self.assets = self._saved_assets() + demo
        self.refresh_all()

    def asset_exists(self, link) -> bool:
        """Duplicate check for Auto Import: same platform + handle (or URL) as an asset on this page."""
        from app.services.asset_import import link_matches
        from app.widgets.assets import asset_url

        for asset in self.assets:
            try:
                url = asset_url(asset)
            except KeyError:
                url = ""
            if link_matches(link, asset.platform, asset.handle, url):
                return True
        return False

    # ----- actions
    def _next_id(self) -> int:
        return max((a.identifier for a in self.assets if a.store_id is None), default=0) + 1

    def add_asset(self) -> None:
        from app.services.asset_import import AssetImportRunner

        runner = AssetImportRunner(self.import_services) if self.import_services is not None else None
        dialog = AddAssetDialog(parent=self, exists=self.asset_exists, runner=runner, store=self.store())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        from app.services.asset_import import STORE_ID_OFFSET, record_from_values

        if dialog.mode == "manual":
            saved_ids = [self.store().add_asset(record_from_values(dialog.manual_values())).id]
        else:
            saved_ids = [record.id for record in dialog.saved_records]
        if saved_ids:
            self.selected_id = STORE_ID_OFFSET + max(saved_ids)  # newest saved asset (first card)
        self.reload_saved()

    def edit_asset(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is None:
            return
        dialog = AssetDialog(asset, parent=self, creators=self.saved_creators())
        self.last_edit_dialog = dialog
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if asset.store_id is not None:
            from app.services.asset_import import record_from_values

            existing = self.store().get_asset(asset.store_id)
            if existing is not None:
                updated = record_from_values(dialog.values(), existing)
                self.store().update_asset(asset.store_id, **{
                    key: getattr(updated, key) for key in (
                        "name", "platform", "followers", "monetization_status", "monthly_earnings", "asset_type",
                        "linked_creators", "notes", "handle", "niche", "country", "email", "status", "page_type",
                        "page_monetization", "youtube_channel_id")})
            self.selected_id = identifier
            self.reload_saved()
            return
        updated = replace(asset, **dialog.values())
        self.assets = [updated if a.identifier == identifier else a for a in self.assets]
        self.selected_id = identifier
        self.refresh_all()

    def delete_asset(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is None:
            return
        if asset.store_id is not None:
            question = f"Delete this asset from your library?\n\n{asset.name} ({asset.platform})"
        else:
            question = f"Delete this demo asset? It stays hidden after restart.\n\n{asset.name} ({asset.platform})"
        answer = QMessageBox.question(
            self, "Delete Asset", question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._delete_assets([asset])

    def open_asset(self, identifier: int) -> None:
        """v1.41.0: Open Asset (Details button / right-click) -> the asset's page inside the app (never the system
        browser): same in-app ProfileBrowserPanel + WebView2 + saved platform session as Creators > Open Creator Page."""
        asset = self._asset(identifier)
        if asset is None:
            return
        self.browser_asset_id = identifier
        self.center_stack.setCurrentWidget(self.asset_browser)
        self.asset_browser.open(asset_target(asset), asset.handle)

    @property
    def asset_browser_open(self) -> bool:
        return self.center_stack.currentWidget() is self.asset_browser

    def close_asset_page(self) -> None:
        """Back to Assets: stop the page (audio / video), park the native surface, show the grid again."""
        self.browser_asset_id = None
        if not self.asset_browser_open:
            return
        self.asset_browser.stop()
        self.center_stack.setCurrentWidget(self.main)
        self._apply_layout()

    def _persist_monetization(self, asset: Asset) -> None:
        if asset.store_id is None:
            return
        from app.services.asset_import import PAGE_TO_STORE_MONETIZATION

        self.store().update_asset(
            asset.store_id, monetization_status=PAGE_TO_STORE_MONETIZATION.get(asset.monetization, "Not Monetized"),
            page_monetization=asset.monetization, monthly_earnings=float(asset.avg_earnings))

    def toggle_monetization(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is None:
            return
        if asset.monetization == "Monetized":
            updated = replace(asset, monetization="Non-Monetized", avg_earnings=0)
        else:
            amount, ok = QInputDialog.getInt(self, "Mark as Monetized", "Average monthly earnings (USD):", 500, 0, 10_000_000, 50)
            if not ok:
                return
            updated = replace(asset, monetization="Monetized", avg_earnings=amount)
        self._persist_monetization(updated)
        self.assets = [updated if a.identifier == identifier else a for a in self.assets]
        self.refresh_all()

    # ----- Link Creators (v1.13.0)
    def update_creator_photos(self) -> None:
        """Point card + details avatars at the current saved creators; refresh generic photos of linked creators."""
        from app.services.creator_photos import CreatorPhotoIndex, is_generic_photo
        from app.widgets.assets import set_creator_photo_index

        index = CreatorPhotoIndex(self.saved_creators())
        set_creator_photo_index(index)
        refresher = self.photo_refresher
        if refresher is None:
            from PySide6.QtGui import QGuiApplication

            if QGuiApplication.platformName() in ("offscreen", "minimal"):
                return  # tests / headless renders never hit the network
            from app.services.creator_photos import refresh_creator_photo as refresher
        linked = {handle for asset in self.assets for handle in asset.creators}
        for handle in linked:
            creator = index.creator(handle)
            if creator is None or creator.id is None or creator.id in self.photo_refresh_attempted:
                continue
            if not is_generic_photo(getattr(creator, "photo_path", "")):
                continue
            self.photo_refresh_attempted.add(creator.id)
            thread = threading.Thread(target=self._refresh_photo, args=(refresher, creator), daemon=True)
            self.photo_threads.append(thread)
            thread.start()

    def _refresh_photo(self, refresher, creator) -> None:
        try:
            path = refresher(creator) or ""
        except Exception:  # private / rate-limited / offline: keep the initials
            path = ""
        try:
            self._photo_emitter.refreshed.emit(creator.id, path)
        except RuntimeError:  # page already closed
            pass

    def _on_photo_refreshed(self, creator_id, path: str) -> None:
        if path:
            self.refresh_all()
            if self.selected_id is not None:
                self._show_asset_details(self._asset(self.selected_id))

    def saved_creators(self) -> list:
        """Every saved creator (creator_store), newest last; tests can set `self.creators_override`."""
        if getattr(self, "creators_override", None) is not None:
            return list(self.creators_override)
        return saved_creator_list()

    def link_creator(self, identifier: int) -> None:
        """Open Manage Linked Creators for this asset (details Manage / Link Creator, right-click Link Creator).
        Every link / unlink inside the dialog is saved at once; Close just closes it."""
        from app.widgets.link_creators import LinkCreatorsDialog

        asset = self._asset(identifier)
        if asset is None:
            return
        dialog = LinkCreatorsDialog(
            asset, self.saved_creators(), self,
            link=lambda handles: self._change_links(identifier, handles, True)[0],
            unlink=lambda handles: self._change_links(identifier, handles, False)[0])
        self.last_link_dialog = dialog
        dialog.exec()

    def quick_link(self, identifier: int, text: str | None = None):
        """v1.47.0 Quick Link (mock_5): the creator profile URL on the clipboard is added to Creators when it is new and
        linked to this asset through the normal link path; a toast says what happened. Returns the QuickLinkResult."""
        from app.services.quick_link import quick_link

        asset = self._asset(identifier)
        if asset is None:
            return None
        if text is None:
            text = QApplication.clipboard().text() if QApplication.instance() else ""
        result = quick_link(text, asset.creators)
        if result.ok:
            if result.added:
                self.creatorAdded.emit(result.handle)
            self.link_creators(identifier, [result.handle])
        self.last_quick_link = result
        self.quick_toast.show_message(result.message, result.ok, self.details_scroll)
        return result

    def link_creators_for(self, identifiers, *_args) -> None:
        """Right-click Link / Unlink Creator: one asset -> the normal Manage Linked Creators dialog; 2+ assets -> the
        same dialog for the whole group (`link_creators_group`)."""
        identifiers = [i for i in identifiers if self._asset(i) is not None]
        if len(identifiers) == 1:
            self.link_creator(identifiers[0])
        elif identifiers:
            self.link_creators_group(identifiers)

    def group_link_asset(self, identifiers) -> Asset | None:
        """Stand-in Asset for the group dialog: name "N selected assets", creators = the handles linked to EVERY
        asset in the group (so "Linked" means linked to all; Link adds to the ones missing it, Unlink removes from all)."""
        from app.services.creator_links import handle_key

        assets = [a for a in (self._asset(i) for i in identifiers) if a is not None]
        if not assets:
            return None
        common = None
        for asset in assets:
            keys = {handle_key(h) for h in asset.creators}
            common = keys if common is None else common & keys
        creators = tuple(h for h in assets[0].creators if handle_key(h) in (common or set()))
        return replace(assets[0], identifier=-1, name=f"{len(assets)} selected assets", handle="", platform="",
                       asset_type="", avatar_path="", creators=creators, store_id=None)

    def _change_group_links(self, identifiers, handles, linking: bool) -> Asset | None:
        for identifier in identifiers:
            self._change_links(identifier, handles, linking)
        return self.group_link_asset(identifiers)

    def link_creators_group(self, identifiers) -> None:
        """Manage Linked Creators for 2+ selected assets (v1.26.0). Link adds the creators to every selected asset
        (duplicates skipped per asset); Unlink removes them from every selected asset. Saved at once, like the
        single-asset dialog."""
        from app.widgets.link_creators import LinkCreatorsDialog, lime_initials

        identifiers = list(identifiers)
        group = self.group_link_asset(identifiers)
        if group is None:
            return
        dialog = LinkCreatorsDialog(
            group, self.saved_creators(), self,
            link=lambda handles: self._change_group_links(identifiers, handles, True),
            unlink=lambda handles: self._change_group_links(identifiers, handles, False))
        dialog.group_ids = list(identifiers)
        dialog.logo.setPixmap(lime_initials(str(len(identifiers)), 56))
        dialog.target_label.setText(f'<span style="font-weight:400;color:#2A2A25;">Link to </span>'
                                    f'<span style="font-weight:600;color:#111111;">{len(identifiers)} selected assets</span>')
        names = [a.name for a in (self._asset(i) for i in identifiers) if a is not None]
        shown = ", ".join(names[:3]) + (f" +{len(names) - 3} more" if len(names) > 3 else "")
        dialog.kind_label.setText(shown)
        dialog.kind_label.setToolTip("\n".join(names))
        dialog.kind_logo.hide()
        self.last_link_dialog = dialog
        dialog.exec()

    def confirm_unlink_creator(self, identifier: int, handle: str) -> bool:
        """v1.31.0 Asset Details avatar "×": confirm "Unlink @creator from this asset?" (Cancel / Unlink). Unlink removes
        only the link (saved at once through `_change_links`, so the section, Basic Information, cards and the app-wide
        link event refresh); Cancel changes nothing. The creator itself is never deleted. Returns True when unlinked."""
        from app.widgets.assets import UnlinkCreatorDialog

        asset = self._asset(identifier)
        if asset is None or not handle:
            return False
        dialog = UnlinkCreatorDialog(handle, asset.name, self)
        self.last_unlink_dialog = dialog
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted:
            return False
        return bool(self.unlink_creators(identifier, [handle]))

    def link_creators(self, identifier: int, handles) -> int:
        """Add every handle not already linked (case / @ insensitive) and save once. Returns how many were added."""
        return len(self._change_links(identifier, handles, True)[1])

    def unlink_creators(self, identifier: int, handles) -> int:
        """Remove handles from the asset (only the relation: creators and the asset stay). Returns how many."""
        return len(self._change_links(identifier, handles, False)[1])

    def _change_links(self, identifier: int, handles, linking: bool) -> tuple[Asset | None, list[str]]:
        """Shared link / unlink path: saved assets go through library_store (re-read, merge, save), demo assets
        change in memory. Then cards + Asset Details (avatar grid, Linked Creators (N), Basic Information) refresh
        and `linkedCreatorsChanged` + the app-wide link event fire. Returns (updated asset, changed handles)."""
        from app.services.asset_import import asset_from_record
        from app.services.creator_links import merge_links, notify_changed, remove_links

        asset = self._asset(identifier)
        if asset is None:
            return None, []
        handles = list(handles)
        if asset.store_id is not None:
            store = self.store()
            changed = store.link_creators(asset.store_id, handles) if linking else store.unlink_creators(asset.store_id, handles)
            record = store.get_asset(asset.store_id)
            creators = asset_from_record(record).creators if record is not None else asset.creators
        else:
            creators, changed = merge_links(asset.creators, handles) if linking else remove_links(asset.creators, handles)
        if not changed:
            return asset, []
        updated = replace(asset, creators=tuple(creators))
        self.assets = [updated if a.identifier == identifier else a for a in self.assets]
        self.refresh_table()
        self.linkedCreatorsChanged.emit(identifier)
        if asset.store_id is not None:
            notify_changed(asset.store_id, self)
        return updated, changed

    def _on_links_changed_elsewhere(self, _store_id: int, source) -> None:
        if source is self:
            return
        try:
            self.reload_saved()
        except RuntimeError:  # page already deleted
            pass

    def import_assets(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Assets", "", "Spreadsheets (*.xlsx *.csv);;All files (*)")
        if path:
            QMessageBox.information(
                self, "Demo Asset Import",
                "Asset import is a demo placeholder. The selected file was not read or imported.",
            )

    # ----- responsive layout
    def _details_width(self) -> int:
        """v1.30.0: Details panel width in design px (between DETAILS_WIDTH and DETAILS_MAX_WIDTH)."""
        page = ui_scale.design_width(self.width() or 1400) - (20 + 16)
        return ui_scale.details_width(page, minimum=self.DETAILS_WIDTH, maximum=self.DETAILS_MAX_WIDTH)

    def _main_width(self) -> int:
        # v1.30.0: design px (the UI may be scaled by the shared ui_scale factor)
        margins = 20 + 16
        details = 0 if self.details_scroll.isHidden() else self._details_width() + 16
        return max(0, ui_scale.design_width(self.width() or 1400) - margins - details)

    def _apply_layout(self) -> None:
        width = self._main_width()
        self.details_scroll.setFixedWidth(ui_scale.px(self._details_width()))
        self._set_header_compact(width < 600)
        self._place_stats(6 if width >= 860 else 3 if width >= 520 else 2)
        self._set_stats_scrolling(width < 520)
        self._place_filters(width < 900)
        self._place_chips(len(self.FILTER_TABS) if width >= self._chips_row_width() else 2)
        self._place_tools(width < 138 + 150 + 150 + 16)  # combos + min search + gaps
        available = max(0, width - 8)  # room for the vertical scrollbar
        columns = ui_scale.grid_columns(available, AssetCard.MIN_WIDTH, self.CARD_SPACING, self.MAX_CARD_COLUMNS)
        self._place_cards(columns)
        self._fit_card_rows()

    def minimumSizeHint(self):
        return QSize(0, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout()


class AssetsPageContainer(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AssetsContainer")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page = AssetsPage()
        layout.addWidget(self.page)
