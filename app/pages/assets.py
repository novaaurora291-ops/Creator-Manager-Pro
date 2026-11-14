"""My Assets page: pages, profiles and channels the team owns (GUI-only demo)."""

from dataclasses import replace

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor, QFont, QFontMetrics
from PySide6.QtWidgets import (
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
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.data.asset_data import (
    ASSET_PLATFORMS,
    ASSET_RECORDS,
    ASSET_STATUSES,
    ASSET_TYPES,
    MONETIZATION_STATES,
    Asset,
    format_count,
    format_money,
    platform_distribution,
)
from app.data.sample_data import CREATOR_COUNTRIES, CREATOR_NICHES
from app.data.video_data import VIDEO_CREATORS
from app.pages.creator_dialog import CreatorComboBox
from app.resources.icons import icon
from app.widgets.assets import AssetCard, AssetDetailsPanel, open_asset_url
from app.widgets.common import ElidedLabel, IconLabel, IconTile, ProgressRing


# --------------------------------------------------------------------------- dialog

class AssetDialog(QDialog):
    def __init__(self, asset: Asset | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.asset = asset
        self.setObjectName("VideoDialog")
        self.setModal(True)
        self.setWindowTitle("Edit Asset" if asset else "Add Asset")
        self.setMinimumWidth(520)
        self.resize(560, 720)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        card = QFrame()
        card.setObjectName("DialogCard")
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        title = QLabel("Edit Asset" if asset else "Add Asset")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        layout.addWidget(title)
        subtitle = QLabel("Demo only: changes stay in this session.")
        subtitle.setObjectName("MutedText")
        layout.addWidget(subtitle)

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
        self.followers = self._spin(100_000_000, 1000)
        self.earnings = self._spin(10_000_000, 50, "$ ")
        self.email = self._line("contact@example.com")
        self.notes = QPlainTextEdit()
        self.notes.setObjectName("CreatorNotes")
        self.notes.setPlaceholderText("About this asset, posting plan, monetization notes...")
        self.notes.setFixedHeight(76)
        self.creators = QListWidget()
        self.creators.setObjectName("AssetCreatorPicker")
        self.creators.setFixedHeight(110)
        for username in VIDEO_CREATORS:
            item = QListWidgetItem(username)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.creators.addItem(item)
        for label, widget in (
            ("Asset name", self.name), ("Handle", self.handle), ("Platform", self.platform),
            ("Asset type", self.asset_type), ("Monetization", self.monetization), ("Status", self.status),
            ("Niche", self.niche), ("Country", self.country), ("Followers", self.followers),
            ("Avg. monthly earnings", self.earnings), ("Contact email", self.email),
            ("Linked creators", self.creators), ("About / Notes", self.notes),
        ):
            caption = QLabel(label)
            caption.setStyleSheet("font-size:12px;color:#55554E;")
            form.addRow(caption, widget)
        scroll = QScrollArea()
        scroll.setObjectName("CreatorFormScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        holder.setLayout(form)
        scroll.setWidget(holder)
        layout.addWidget(scroll, stretch=1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.setFixedHeight(36)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton("Save Asset")
        save.setObjectName("AddCreatorButton")
        save.setFixedHeight(36)
        save.clicked.connect(self._accept)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        if asset:
            self._load(asset)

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

    def _load(self, asset: Asset) -> None:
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
        self.notes.setPlainText(asset.notes)
        for row in range(self.creators.count()):
            item = self.creators.item(row)
            item.setCheckState(Qt.CheckState.Checked if item.text() in asset.creators else Qt.CheckState.Unchecked)

    def _accept(self) -> None:
        if not self.name.text().strip() or not self.handle.text().strip():
            QMessageBox.warning(self, "Missing details", "Asset name and handle are required.")
            return
        self.accept()

    def values(self) -> dict:
        creators = tuple(
            self.creators.item(row).text()
            for row in range(self.creators.count())
            if self.creators.item(row).checkState() == Qt.CheckState.Checked
        )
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
            "notes": self.notes.toPlainText().strip(),
            "creators": creators,
        }


# --------------------------------------------------------------------------- summary card

class AssetStatCard(QFrame):
    """Compact summary card (label / icon + value [+ ring] / detail) that fits six in a row."""

    def __init__(self, spec: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.setFixedHeight(112)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 11, 11, 11)
        layout.setSpacing(4)
        label = ElidedLabel(spec["label"])
        label.setObjectName("StatLabel")
        layout.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(IconTile(spec["icon"], 34, 19), alignment=Qt.AlignmentFlag.AlignVCenter)
        value = QLabel(spec["value"])
        value.setObjectName("AssetStatValue")
        row.addWidget(value, alignment=Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        if "progress" in spec:
            row.addWidget(ProgressRing(spec["progress"], 46), alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        detail = ElidedLabel(spec["detail"])
        detail.setObjectName("TrendLabel" if spec.get("trend") else "AssetStatDetail")
        layout.addWidget(detail)


# --------------------------------------------------------------------------- page

class AssetsPage(QWidget):
    FILTER_TABS = ("All Assets", "Monetized", "Non-Monetized", "Pending")
    DETAILS_WIDTH = 380
    CARD_SPACING = 12

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AssetsPage")
        self.assets: list[Asset] = [replace(asset) for asset in ASSET_RECORDS]
        self.active_tab = "All Assets"
        self.platform_filter = "All"
        self.type_filter = "All"
        self.search_text = ""
        self.selected_id: int | None = self.assets[0].identifier if self.assets else None
        self.cards: list[AssetCard] = []
        self._card_columns = 0
        self._stat_columns = 0
        self._filter_wrapped: bool | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 16, 16)
        root.setSpacing(16)
        self.main = QWidget()
        self.main.setObjectName("AssetsMain")
        self.main.setMinimumWidth(0)
        self.outer = QVBoxLayout(self.main)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(12)
        root.addWidget(self.main, stretch=1)
        self._build_header()
        self._build_stats()
        self._build_filters()
        self._build_cards()
        self._build_details(root)
        self.refresh_all()

    # ----- header
    def _build_header(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        heading = QVBoxLayout()
        heading.setSpacing(2)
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

    # ----- six summary cards
    def _build_stats(self) -> None:
        self.stats_grid = QGridLayout()
        self.stats_grid.setHorizontalSpacing(12)
        self.stats_grid.setVerticalSpacing(12)
        self.stat_cards: list[AssetStatCard] = []
        self.outer.addLayout(self.stats_grid)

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
            {"icon": "users", "label": "Total Followers", "value": format_count(followers), "detail": "↗ +8.4% this month", "trend": True},
            {"icon": "money", "label": "Avg Monthly Earnings", "value": format_money(avg), "detail": f"{format_money(monthly)} total / mo"},
            {"icon": "grid", "label": "Platforms", "value": str(len(used)), "detail": ", ".join(used)},
        ]

    def refresh_stats(self) -> None:
        for card in self.stat_cards:
            self.stats_grid.removeWidget(card)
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

    # ----- filters
    def _build_filters(self) -> None:
        self.filter_bar = QFrame()
        self.filter_bar.setObjectName("AssetFilterBar")
        self.filter_grid = QGridLayout(self.filter_bar)
        self.filter_grid.setContentsMargins(0, 0, 0, 0)
        self.filter_grid.setHorizontalSpacing(8)
        self.filter_grid.setVerticalSpacing(8)

        self.chips = QWidget()
        chips_layout = QHBoxLayout(self.chips)
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(8)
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
            chips_layout.addWidget(button)

        self.tools = QWidget()
        tools_layout = QHBoxLayout(self.tools)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        tools_layout.setSpacing(8)
        self.platform_combo = CreatorComboBox()
        self.platform_combo.setObjectName("FilterComboBox")
        self.platform_combo.addItems(["All Platforms", *ASSET_PLATFORMS])
        self.platform_combo.setFixedSize(138, 36)
        self.platform_combo.currentTextChanged.connect(self.set_platform)
        tools_layout.addWidget(self.platform_combo)
        self.type_combo = CreatorComboBox()
        self.type_combo.setObjectName("FilterComboBox")
        self.type_combo.addItems(["All Asset Types", *ASSET_TYPES])
        self.type_combo.setFixedSize(150, 36)
        self.type_combo.currentTextChanged.connect(self.set_type)
        tools_layout.addWidget(self.type_combo)
        self.search = QLineEdit()
        self.search.setObjectName("CreatorSearch")
        self.search.setPlaceholderText("Search assets...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search.setMinimumWidth(150)
        search_icon = IconLabel("search", 18, "#77776F", self.search)
        search_icon.move(12, 9)
        self.search.textChanged.connect(self.set_search)
        tools_layout.addWidget(self.search, stretch=1)
        self.outer.addWidget(self.filter_bar)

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
        self.cards_host = QWidget()
        self.cards_host.setObjectName("AssetCardsHost")
        host_layout = QVBoxLayout(self.cards_host)
        host_layout.setContentsMargins(0, 0, 4, 4)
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
        host_layout.addWidget(self.result_label)
        self.cards_scroll.setWidget(self.cards_host)
        self.outer.addWidget(self.cards_scroll, stretch=1)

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

    # ----- details panel
    def _build_details(self, root: QHBoxLayout) -> None:
        self.details_scroll = QScrollArea()
        self.details_scroll.setObjectName("VideoDetailsScroll")
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.details_scroll.setFixedWidth(self.DETAILS_WIDTH)
        self.details = AssetDetailsPanel()
        self.details_scroll.setWidget(self.details)
        self.details.backRequested.connect(self.hide_details)
        self.details.openRequested.connect(self.open_asset)
        self.details.editRequested.connect(self.edit_asset)
        self.details.deleteRequested.connect(self.delete_asset)
        self.details.monetizationRequested.connect(self.toggle_monetization)
        self.details.linkCreatorRequested.connect(self.link_creator)
        root.addWidget(self.details_scroll)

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

        records = self._filtered()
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
            card.openRequested.connect(self.open_asset)
            card.editRequested.connect(self.edit_asset)
            card.monetizationRequested.connect(self.toggle_monetization)
            card.deleteRequested.connect(self.delete_asset)
            self.cards.append(card)
        self.empty_label.setVisible(not records)
        self.result_label.setText(f"Showing {len(records)} of {len(self.assets)} assets")
        self._card_columns = 0
        self._apply_layout()
        self.details.set_asset(self._asset(self.selected_id))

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
        self.selected_id = identifier
        self.details.set_asset(self._asset(identifier))
        self.details_scroll.verticalScrollBar().setValue(0)
        self.show_details()
        for card in self.cards:
            card.set_selected(card.asset.identifier == identifier)

    # ----- actions
    def _next_id(self) -> int:
        return max((a.identifier for a in self.assets), default=0) + 1

    def add_asset(self) -> None:
        dialog = AssetDialog(parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        identifier = self._next_id()
        self.assets.insert(0, Asset(
            identifier=identifier, created="30 Oct 2026", performance=(0, 0, 0, 0, 0, 0),
            color=identifier % 6, **values,
        ))
        self.selected_id = identifier
        self.refresh_all()

    def edit_asset(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is None:
            return
        dialog = AssetDialog(asset, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated = replace(asset, **dialog.values())
        self.assets = [updated if a.identifier == identifier else a for a in self.assets]
        self.selected_id = identifier
        self.refresh_all()

    def delete_asset(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is None:
            return
        answer = QMessageBox.question(
            self, "Delete Asset", f"Remove this demo asset from the current session?\n\n{asset.name} ({asset.platform})",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.assets = [a for a in self.assets if a.identifier != identifier]
        if self.selected_id == identifier:
            self.selected_id = None
        self.refresh_all()

    def open_asset(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is not None:
            open_asset_url(asset)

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
        self.assets = [updated if a.identifier == identifier else a for a in self.assets]
        self.refresh_all()

    def link_creator(self, identifier: int) -> None:
        asset = self._asset(identifier)
        if asset is None:
            return
        choices = [name for name in VIDEO_CREATORS if name not in asset.creators]
        if not choices:
            QMessageBox.information(self, "Link Creator", "All creators are already linked to this asset.")
            return
        username, ok = QInputDialog.getItem(self, "Link Creator", f"Link a creator to {asset.name}:", choices, 0, False)
        if not ok or not username:
            return
        updated = replace(asset, creators=(*asset.creators, username))
        self.assets = [updated if a.identifier == identifier else a for a in self.assets]
        self.refresh_table()

    def import_assets(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Assets", "", "Spreadsheets (*.xlsx *.csv);;All files (*)")
        if path:
            QMessageBox.information(
                self, "Demo Asset Import",
                "Asset import is a demo placeholder. The selected file was not read or imported.",
            )

    # ----- responsive layout
    def _main_width(self) -> int:
        margins = 20 + 16
        details = 0 if self.details_scroll.isHidden() else self.DETAILS_WIDTH + 16
        return max(0, (self.width() or 1400) - margins - details)

    def _apply_layout(self) -> None:
        width = self._main_width()
        self._place_stats(6 if width >= 860 else 3)
        self._place_filters(width < 900)
        available = max(0, width - 8)  # room for the vertical scrollbar
        columns = max(1, min(4, (available + self.CARD_SPACING) // (AssetCard.MIN_WIDTH + self.CARD_SPACING)))
        self._place_cards(columns)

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
