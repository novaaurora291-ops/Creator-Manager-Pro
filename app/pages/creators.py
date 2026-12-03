from dataclasses import replace

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import (
    AUDIO_VOICE_OVER,
    CREATOR_CATEGORIES,
    CREATOR_RECORDS,
    CREATOR_VIDEO_LIBRARY,
    Creator,
)
from app.pages.creator_dialog import CreatorDialog
from app.storage.creator_store import (
    DuplicateCreatorError,
    creator_store,
    display_username,
    normalize_username,
    store_local_photo,
)
from app.resources.icons import icon
from app.widgets.advanced_filter import AdvancedFilterPanel, AdvancedFilterState
from app.widgets.common import IconLabel
from app.widgets.creator_cards import CreatorCard
from app.widgets.creator_details import CreatorDetailsPanel


class GalleryContainer(QWidget):
    def minimumSizeHint(self):
        return QSize(0, self.layout().sizeHint().height())


class CreatorsPage(QWidget):
    navigateRequested = Signal(str)
    filterRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CreatorsPage")
        self.store = creator_store()
        self.video_library = {
            username: [dict(video) for video in videos]
            for username, videos in CREATOR_VIDEO_LIBRARY.items()
        }
        self.using_demo = False
        self._load_creators()
        self.selected_username: str | None = self.creators[0].username if self.creators else None
        self.search_text = ""
        self.category = "All"
        self.favorites_only = False
        self.advanced_filters = AdvancedFilterState()
        self.view_mode = "grid"
        self.cards: list[CreatorCard] = []
        self._gallery_columns = 4
        self._body_mode = ""
        self._top_columns = 0
        self._controls_compact: bool | None = None

        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(20, 16, 20, 22)
        self.outer_layout.setSpacing(12)
        self._build_header()
        self._build_chips()
        self._build_body()
        self.refresh_all()
        self._apply_layout(1400)

    def _build_header(self) -> None:
        self.top_layout = QGridLayout()
        self.top_layout.setContentsMargins(0, 0, 0, 0)
        self.top_layout.setHorizontalSpacing(16)
        self.heading = QWidget()
        heading_layout = QVBoxLayout(self.heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(2)
        title = QLabel("Creators")
        title.setObjectName("PageTitle")
        heading_layout.addWidget(title)
        subtitle = QLabel("Manage your Instagram creators, track performance and organize your content workflow.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        heading_layout.addWidget(subtitle)

        self.controls = QWidget()
        self.controls_layout = QGridLayout(self.controls)
        self.controls_layout.setContentsMargins(0, 0, 0, 0)
        self.controls_layout.setHorizontalSpacing(9)
        self.controls_layout.setVerticalSpacing(9)
        self.add_button = QPushButton("  Add Creator")
        self.add_button.setObjectName("AddCreatorButton")
        self.add_button.setIcon(icon("user-plus", size=19))
        self.add_button.setFixedHeight(40)
        self.add_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.add_button.clicked.connect(self.open_add_dialog)

        self.view_switch = QFrame()
        self.view_switch.setObjectName("ViewSwitch")
        switch_layout = QHBoxLayout(self.view_switch)
        switch_layout.setContentsMargins(3, 3, 3, 3)
        switch_layout.setSpacing(2)
        view_group = QButtonGroup(self)
        view_group.setExclusive(True)
        self.grid_button = self._view_button("grid", "Grid view", True)
        self.list_button = self._view_button("list", "List view", False)
        view_group.addButton(self.grid_button)
        view_group.addButton(self.list_button)
        switch_layout.addWidget(self.grid_button)
        switch_layout.addWidget(self.list_button)
        self.grid_button.clicked.connect(lambda: self.set_view_mode("grid"))
        self.list_button.clicked.connect(lambda: self.set_view_mode("list"))

        self.search = QLineEdit()
        self.search.setObjectName("CreatorSearch")
        self.search.setPlaceholderText("Search creators...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(38)
        self.search.setMinimumWidth(190)
        self.search.setMaximumWidth(260)
        search_icon = IconLabel("search", 18, "#77776F", self.search)
        search_icon.move(12, 10)
        self.search.textChanged.connect(self.set_search)

        self.filter_button = QToolButton()
        self.filter_button.setObjectName("FilterButton")
        self.filter_button.setText("  Filter")
        self.filter_button.setIcon(icon("filter", size=18))
        self.filter_button.setFixedHeight(38)
        self.filter_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.filter_button.clicked.connect(lambda: self.filterRequested.emit())
        self.outer_layout.addLayout(self.top_layout)

    def _view_button(self, name: str, tooltip: str, checked: bool) -> QToolButton:
        button = QToolButton()
        button.setObjectName("ViewToggle")
        button.setIcon(icon(name, size=19))
        button.setToolTip(tooltip)
        button.setCheckable(True)
        button.setChecked(checked)
        button.setFixedSize(34, 32)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def _build_chips(self) -> None:
        self.chip_scroll = QScrollArea()
        self.chip_scroll.setObjectName("CategoryScroll")
        self.chip_scroll.setWidgetResizable(True)
        self.chip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.chip_scroll.setFixedHeight(44)
        chips = QWidget()
        self.chips_layout = QHBoxLayout(chips)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(8)
        self.category_group = QButtonGroup(self)
        self.category_group.setExclusive(True)
        self.category_buttons = {}
        for category in ("All", *CREATOR_CATEGORIES):
            button = QPushButton(category.replace("&", "&&"))
            button.setObjectName("CategoryChip")
            button.setCheckable(True)
            button.setChecked(category == "All")
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda checked=False, value=category: self.set_category(value))
            self.category_group.addButton(button)
            self.category_buttons[category] = button
            self.chips_layout.addWidget(button)
        self.favorites_button = QPushButton("  Favorites")
        self.favorites_button.setObjectName("FavoriteChip")
        self.favorites_button.setIcon(icon("bookmark-star", "#668E39", 16))
        self.favorites_button.setCheckable(True)
        self.favorites_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.favorites_button.toggled.connect(self.set_favorites_only)
        self.chips_layout.addWidget(self.favorites_button)
        self.chips_layout.addStretch()
        self.chip_scroll.setWidget(chips)
        self.outer_layout.addWidget(self.chip_scroll)

        self.advanced_chip_scroll = QScrollArea()
        self.advanced_chip_scroll.setObjectName("ActiveFilterScroll")
        self.advanced_chip_scroll.setWidgetResizable(True)
        self.advanced_chip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.advanced_chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.advanced_chip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.advanced_chip_scroll.setFixedHeight(38)
        active_chips = QWidget()
        self.advanced_chips_layout = QHBoxLayout(active_chips)
        self.advanced_chips_layout.setContentsMargins(0, 0, 0, 0)
        self.advanced_chips_layout.setSpacing(8)
        self.advanced_chip_scroll.setWidget(active_chips)
        self.advanced_chip_scroll.setVisible(False)
        self.outer_layout.addWidget(self.advanced_chip_scroll)

        self.result_count = QLabel()
        self.result_count.setObjectName("CreatorResultCount")
        self.result_count.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.outer_layout.addWidget(self.result_count)

    def _build_body(self) -> None:
        self.body_layout = QGridLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setHorizontalSpacing(14)
        self.body_layout.setVerticalSpacing(14)

        self.gallery_scroll = QScrollArea()
        self.gallery_scroll.setObjectName("CreatorGalleryScroll")
        self.gallery_scroll.setWidgetResizable(True)
        self.gallery_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.gallery_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gallery_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.gallery_scroll.setMinimumSize(0, 0)
        self.gallery_container = GalleryContainer()
        self.gallery_container.setMinimumWidth(0)
        self.gallery_layout = QGridLayout(self.gallery_container)
        self.gallery_layout.setContentsMargins(0, 0, 0, 0)
        self.gallery_layout.setHorizontalSpacing(12)
        self.gallery_layout.setVerticalSpacing(12)
        self.gallery_scroll.setWidget(self.gallery_container)

        self.empty_widget = QWidget()
        self.empty_widget.setMinimumHeight(250)
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.addStretch()
        empty_title = QLabel("No creators found")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_title.setStyleSheet("font-size:18px;font-weight:700;")
        empty_layout.addWidget(empty_title)
        empty_text = QLabel("Try another search or clear the current filters.")
        empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_text.setStyleSheet("font-size:12px;color:#77776F;")
        empty_layout.addWidget(empty_text)
        clear = QPushButton("Clear Filters")
        clear.setObjectName("SecondaryButton")
        clear.clicked.connect(self.clear_filters)
        empty_layout.addWidget(clear, alignment=Qt.AlignmentFlag.AlignCenter)
        empty_layout.addStretch()

        self.details_scroll = QScrollArea()
        self.details_scroll.setObjectName("CreatorDetailsScroll")
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.details_scroll.setMinimumSize(0, 0)
        self.details = CreatorDetailsPanel()
        self.details.setMinimumWidth(0)
        self.details_scroll.setWidget(self.details)
        self.details.editRequested.connect(self.open_edit_dialog)
        self.details.pauseRequested.connect(self.pause_creator)
        self.details.deleteRequested.connect(self.delete_creator)
        self.details.openRequested.connect(self.open_creator_page)
        self.details.backRequested.connect(self.clear_selection)
        self.details.viewVideosRequested.connect(lambda username: self.navigateRequested.emit("videos"))
        self.outer_layout.addLayout(self.body_layout, stretch=1)

    def _load_creators(self) -> None:
        """Real creators come from SQLite. Demo records are shown only until the first real creator is saved."""
        real = self.store.list_creators()
        self.using_demo = not real
        if real:
            self.creators = real
            for creator in real:
                self.video_library.setdefault(creator.username, [])
        else:
            self.creators = [replace(creator) for creator in CREATOR_RECORDS]

    def reload_creators(self, select: str | None = None) -> None:
        self._load_creators()
        usernames = [creator.username for creator in self.creators]
        if select in usernames:
            self.selected_username = select
        elif self.selected_username not in usernames:
            self.selected_username = usernames[0] if usernames else None
        self.refresh_all()

    def duplicate_message(self, platform: str, username: str, exclude_id: int | None = None, exclude_username: str | None = None) -> str | None:
        key = normalize_username(username)
        if not key:
            return None
        existing = self.store.find_duplicate(platform, username, exclude_id)
        if existing is None:
            existing = next(
                (
                    creator
                    for creator in self.creators
                    if creator.id is None
                    and creator.platform == platform
                    and normalize_username(creator.username) == key
                    and creator.username != exclude_username
                ),
                None,
            )
        if existing is None:
            return None
        return f"{display_username(username)} already exists on {platform} ({existing.followers or '—'} followers). Open it from the list instead of adding it again."

    def _creator(self, username: str) -> Creator | None:
        return next((creator for creator in self.creators if creator.username == username), None)

    def _filtered_creators(self, ignore_category: bool = False) -> list[Creator]:
        query = self.search_text.lower()
        filters = self.advanced_filters
        return [
            creator
            for creator in self.creators
            if (ignore_category or self.category == "All" or creator.niche == self.category)
            and (not self.favorites_only or creator.favorite)
            and (not filters.statuses or creator.status in filters.statuses)
            and (filters.main_niche == "All" or creator.niche == filters.main_niche)
            and (not filters.sub_niches or any(value in creator.sub_niches for value in filters.sub_niches))
            and (not filters.audio_types or any(value in creator.audio_types for value in filters.audio_types))
            and (filters.country == "All" or creator.country == filters.country)
            and (filters.platform == "All" or creator.platform == filters.platform)
            and (not filters.favorites_only or creator.favorite)
            and (
                not query
                or query in creator.username.lower()
                or query in creator.niche.lower()
                or query in creator.country.lower()
                or any(query in value.lower() for value in creator.sub_niches)
            )
        ]

    def refresh_counts(self) -> None:
        visible = self._filtered_creators()
        category_pool = self._filtered_creators(ignore_category=True)
        self.category_buttons["All"].setText(f"All ({len(visible)})")
        for category in CREATOR_CATEGORIES:
            count = sum(creator.niche == category for creator in category_pool)
            label = category.replace("&", "&&")
            self.category_buttons[category].setText(f"{label} ({count})")
        count = sum(creator.favorite for creator in visible)
        self.favorites_button.setText(f"  Favorites ({count})")
        self.result_count.setText(f"Showing {len(visible)} of {len(self.creators)} creators")

    def refresh_gallery(self) -> None:
        visible = self._filtered_creators()
        visible_usernames = {creator.username for creator in visible}
        if self.selected_username not in visible_usernames:
            self.selected_username = visible[0].username if visible and not self.details_scroll.isHidden() else None
        for card in self.cards:
            self.gallery_layout.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for creator in visible:
            card = CreatorCard(creator, self.view_mode == "list")
            card.selected.connect(self.select_creator)
            card.favoriteClicked.connect(self.toggle_favorite)
            card.set_selected(creator.username == self.selected_username)
            self.cards.append(card)
        self._arrange_gallery()
        self.gallery_scroll.verticalScrollBar().setValue(0)
        self.refresh_details()

    def _arrange_gallery(self) -> None:
        for card in self.cards:
            self.gallery_layout.removeWidget(card)
        self.gallery_layout.removeWidget(self.empty_widget)
        columns = 1 if self.view_mode == "list" else self._gallery_columns
        if self.cards:
            self.empty_widget.setVisible(False)
            for index, card in enumerate(self.cards):
                self.gallery_layout.addWidget(card, *divmod(index, columns))
        else:
            self.gallery_layout.addWidget(self.empty_widget, 0, 0, 1, columns)
            self.empty_widget.setVisible(True)
        for column in range(6):
            self.gallery_layout.setColumnStretch(column, 1 if column < columns else 0)
        for row in range(self.gallery_layout.rowCount() + 1):
            self.gallery_layout.setRowStretch(row, 0)
        occupied_rows = (len(self.cards) + columns - 1) // columns if self.cards else 1
        self.gallery_layout.setRowStretch(occupied_rows, 1)
        self.gallery_layout.invalidate()
        self.gallery_container.updateGeometry()

    def refresh_details(self) -> None:
        creator = self._creator(self.selected_username) if self.selected_username else None
        videos = self.video_library.get(creator.username, []) if creator else None
        self.details.set_creator(creator, videos)

    def refresh_all(self) -> None:
        self.refresh_counts()
        self.refresh_gallery()

    def select_creator(self, username: str) -> None:
        self.selected_username = username
        self.details_scroll.setVisible(True)
        for card in self.cards:
            card.set_selected(card.creator.username == username)
        self.refresh_details()
        self.details_scroll.verticalScrollBar().setValue(0)
        self._apply_layout(self.width())

    def clear_selection(self) -> None:
        self.selected_username = None
        self.details_scroll.hide()
        for card in self.cards:
            card.set_selected(False)
        self.refresh_details()
        self._apply_layout(self.width())

    def set_search(self, text: str) -> None:
        self.search_text = text.strip()
        self.refresh_all()

    def set_category(self, category: str) -> None:
        self.category = category
        self.category_buttons[category].setChecked(True)
        self.refresh_all()

    def set_favorites_only(self, enabled: bool) -> None:
        self.favorites_only = enabled
        self.favorites_button.setChecked(enabled)
        self.refresh_all()

    def set_status_filter(self, status: str) -> None:
        filters = replace(
            self.advanced_filters,
            statuses=() if status == "All" else (status,),
        )
        self.apply_advanced_filters(filters)

    def apply_advanced_filters(self, state: AdvancedFilterState) -> None:
        self.advanced_filters = state
        self.filter_button.setProperty("active", state.is_active())
        self.filter_button.style().unpolish(self.filter_button)
        self.filter_button.style().polish(self.filter_button)
        self._refresh_active_chips()
        self.refresh_all()

    def _refresh_active_chips(self) -> None:
        while self.advanced_chips_layout.count():
            item = self.advanced_chips_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        filters = self.advanced_filters
        entries: list[tuple[str, str, str]] = []
        entries.extend(("statuses", value, value) for value in filters.statuses)
        if filters.main_niche != "All":
            entries.append(("main_niche", filters.main_niche, filters.main_niche))
        entries.extend(("sub_niches", value, value) for value in filters.sub_niches)
        entries.extend(
            ("audio_types", value, "Voice-over" if value == AUDIO_VOICE_OVER else value)
            for value in filters.audio_types
        )
        if filters.country != "All":
            entries.append(("country", filters.country, filters.country))
        if filters.platform != "All":
            entries.append(("platform", filters.platform, filters.platform))
        if filters.favorites_only:
            entries.append(("favorites_only", "true", "Favorites Only"))
        for group, value, label in entries:
            chip = QPushButton(f"{label.replace('&', '&&')}   ×")
            chip.setObjectName("ActiveFilterChip")
            chip.setToolTip(f"Remove filter: {label}")
            chip.setFixedHeight(28)
            chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chip.clicked.connect(lambda checked=False, key=group, item=value: self.remove_advanced_filter(key, item))
            self.advanced_chips_layout.addWidget(chip)
        if entries:
            clear = QPushButton("Clear All")
            clear.setObjectName("ClearAdvancedFilters")
            clear.setFixedHeight(28)
            clear.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            clear.clicked.connect(self.clear_advanced_filters)
            self.advanced_chips_layout.addWidget(clear)
        self.advanced_chips_layout.addStretch()
        self.advanced_chip_scroll.setVisible(bool(entries))

    def remove_advanced_filter(self, group: str, value: str) -> None:
        filters = self.advanced_filters
        if group in ("statuses", "sub_niches", "audio_types"):
            updated = replace(filters, **{group: tuple(item for item in getattr(filters, group) if item != value)})
        elif group == "favorites_only":
            updated = replace(filters, favorites_only=False)
        elif group in ("main_niche", "country", "platform"):
            updated = replace(filters, **{group: "All"})
        else:
            return
        self.apply_advanced_filters(updated)

    def clear_advanced_filters(self) -> None:
        self.apply_advanced_filters(AdvancedFilterState())

    def clear_filters(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.search_text = ""
        self.category = "All"
        self.category_buttons["All"].setChecked(True)
        self.favorites_only = False
        self.favorites_button.blockSignals(True)
        self.favorites_button.setChecked(False)
        self.favorites_button.blockSignals(False)
        self.advanced_filters = AdvancedFilterState()
        self.filter_button.setProperty("active", False)
        self.filter_button.style().unpolish(self.filter_button)
        self.filter_button.style().polish(self.filter_button)
        self._refresh_active_chips()
        self.refresh_all()

    def set_view_mode(self, mode: str) -> None:
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self.grid_button.setChecked(mode == "grid")
        self.list_button.setChecked(mode == "list")
        self.refresh_gallery()
        self._apply_layout(self.width())

    def _save_change(self, updated: Creator) -> None:
        if updated.id is not None:
            self.store.update(updated)
        self._replace_creator(updated)
        self.refresh_all()

    def toggle_favorite(self, username: str) -> None:
        creator = self._creator(username)
        if creator:
            self._save_change(replace(creator, favorite=not creator.favorite))

    def pause_creator(self, username: str) -> None:
        creator = self._creator(username)
        if creator:
            status = "Paused" if creator.status == "Active" else "Active"
            self._save_change(replace(creator, status=status))

    def delete_creator(self, username: str) -> None:
        creator = self._creator(username)
        if not creator:
            return
        text = (
            f"Permanently delete {username}? Its saved profile photo is removed too."
            if creator.id is not None
            else f"Remove {username} from this demo session?\n\nThis only removes the in-memory sample profile."
        )
        answer = QMessageBox.question(
            self,
            "Delete Creator",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if creator.id is not None:
            self.store.delete(creator.id)
            self.video_library.pop(username, None)
            self.reload_creators()
            return
        self.creators = [item for item in self.creators if item.username != username]
        self.video_library.pop(username, None)
        if self.selected_username == username:
            remaining = self._filtered_creators()
            self.selected_username = remaining[0].username if remaining else self.creators[0].username if self.creators else None
        self.refresh_all()

    def open_add_dialog(self) -> None:
        dialog = CreatorDialog(parent=self, duplicate_check=lambda platform, name: self.duplicate_message(platform, name))
        if dialog.bulk is not None:
            queue = dialog.bulk.queue
            if not getattr(self, "_bulk_connected", False):  # rows that finish after Close still refresh the list
                queue.creatorSaved.connect(self._bulk_creator_saved)
                self._bulk_connected = True
        result = dialog.exec()
        if result != QDialog.DialogCode.Accepted or dialog.mode == "auto":
            if dialog.bulk is not None:
                self.details_scroll.setVisible(True)
                self.reload_creators(select=self.selected_username)
                self._apply_layout(self.width())
            return
        values = dialog.values()
        if values["photo_path"]:
            values["photo_path"] = store_local_photo(values["photo_path"], values["platform"], values["username"])
        creator = Creator(**values, views="0", videos=0, pending=0, avatar=self.store.count() % 6, joined="")
        try:
            saved = self.store.add(creator, dialog.ai_analysis or None)
        except DuplicateCreatorError as error:
            QMessageBox.warning(self, "Creator Already Exists", str(error))
            return
        self.video_library[saved.username] = []
        self.details_scroll.setVisible(True)
        self.clear_filters()
        self.reload_creators(select=saved.username)
        self._apply_layout(self.width())

    def _bulk_creator_saved(self, _creator_id) -> None:
        if self.isVisible() and not any(isinstance(w, CreatorDialog) and w.isVisible() for w in QApplication.topLevelWidgets()):
            self.reload_creators(select=self.selected_username)

    def open_edit_dialog(self, username: str) -> None:
        creator = self._creator(username)
        if not creator:
            return
        dialog = CreatorDialog(
            creator,
            self,
            duplicate_check=lambda platform, name: self.duplicate_message(platform, name, creator.id, creator.username),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        if creator.id is None:  # demo record: in-memory only (as before)
            values = {key: value for key, value in values.items() if key in ("username", "niche", "sub_niches", "audio_types", "platform", "country", "followers", "status", "photo_path")}
            updated = replace(creator, **values)
            self._replace_creator(updated, username)
            if username != updated.username:
                self.video_library[updated.username] = self.video_library.pop(username, [])
                if self.selected_username == username:
                    self.selected_username = updated.username
            self.refresh_all()
            return
        if values["photo_path"] and values["photo_path"] != creator.photo_path:
            values["photo_path"] = store_local_photo(values["photo_path"], values["platform"], values["username"])
        updated = replace(creator, **values)
        try:
            saved = self.store.update(updated, dialog.ai_analysis or None)
        except DuplicateCreatorError as error:
            QMessageBox.warning(self, "Creator Already Exists", str(error))
            return
        if username != saved.username:
            self.video_library[saved.username] = self.video_library.pop(username, [])
        self.reload_creators(select=saved.username)

    def _replace_creator(self, updated: Creator, previous_username: str | None = None) -> None:
        previous = previous_username or updated.username
        self.creators = [updated if creator.username == previous else creator for creator in self.creators]

    def open_creator_page(self, username: str) -> None:
        creator = self._creator(username)
        if creator and creator.profile_url:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(creator.profile_url))
            return
        QMessageBox.information(
            self,
            "Demo Action",
            f"Opening {username} externally is not connected in the GUI-only demo.",
        )

    def _set_top_columns(self, columns: int) -> None:
        if columns == self._top_columns:
            return
        self._top_columns = columns
        self.top_layout.removeWidget(self.heading)
        self.top_layout.removeWidget(self.controls)
        if columns == 2:
            self.top_layout.addWidget(self.heading, 0, 0)
            self.top_layout.addWidget(self.controls, 0, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        else:
            self.top_layout.addWidget(self.heading, 0, 0)
            self.top_layout.addWidget(self.controls, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        self.top_layout.setColumnStretch(0, 1)
        self.top_layout.setColumnStretch(1, 0)

    def _set_controls_compact(self, compact: bool) -> None:
        if compact == self._controls_compact:
            return
        self._controls_compact = compact
        widgets = (self.add_button, self.view_switch, self.search, self.filter_button)
        for widget in widgets:
            self.controls_layout.removeWidget(widget)
        if compact:
            self.controls_layout.addWidget(self.add_button, 0, 0)
            self.controls_layout.addWidget(self.view_switch, 0, 1)
            self.controls_layout.addWidget(self.filter_button, 0, 2)
            self.controls_layout.addWidget(self.search, 1, 0, 1, 3)
            self.search.setMaximumWidth(16777215)
        else:
            self.controls_layout.addWidget(self.add_button, 0, 0)
            self.controls_layout.addWidget(self.view_switch, 0, 1)
            self.controls_layout.addWidget(self.search, 0, 2)
            self.controls_layout.addWidget(self.filter_button, 0, 3)
            self.search.setMaximumWidth(260)

    def _set_body_mode(self, side_by_side: bool) -> None:
        mode = "side" if side_by_side else "stacked"
        if mode == self._body_mode:
            return
        self._body_mode = mode
        self.body_layout.removeWidget(self.gallery_scroll)
        self.body_layout.removeWidget(self.details_scroll)
        if side_by_side:
            self.body_layout.addWidget(self.gallery_scroll, 0, 0)
            self.body_layout.addWidget(self.details_scroll, 0, 1)
            self.body_layout.setColumnStretch(0, 1)
            self.body_layout.setColumnStretch(1, 0)
        else:
            self.body_layout.addWidget(self.gallery_scroll, 0, 0)
            self.body_layout.addWidget(self.details_scroll, 1, 0)
            self.body_layout.setColumnStretch(0, 1)
            self.body_layout.setColumnStretch(1, 0)

    def _apply_layout(self, width: int) -> None:
        side_by_side = width >= 1000
        details_open = not self.details_scroll.isHidden()
        details_width = 390 if width >= 1250 else 360
        self._set_top_columns(2 if width >= 1180 else 1)
        self._set_controls_compact(width < 650)
        self._set_body_mode(side_by_side)
        self.body_layout.setHorizontalSpacing(14 if side_by_side and details_open else 0)
        self.body_layout.setVerticalSpacing(14 if not side_by_side and details_open else 0)
        self.body_layout.setRowStretch(0, 1)
        self.body_layout.setRowStretch(1, 1 if not side_by_side and details_open else 0)
        if side_by_side:
            self.details_scroll.setFixedWidth(details_width)
        else:
            self.details_scroll.setMinimumWidth(0)
            self.details_scroll.setMaximumWidth(16777215)

        available_width = width - 40
        if side_by_side and details_open:
            available_width -= details_width + 14
        if self.view_mode == "list":
            columns = 1
        elif not details_open and available_width >= 1380:
            columns = 6
        elif not details_open and available_width >= 1140:
            columns = 5
        else:
            columns = 4 if available_width >= 900 else 3 if available_width >= 620 else 2 if available_width >= 420 else 1
        self._gallery_columns = columns
        self._arrange_gallery()
        self.outer_layout.invalidate()
        self.outer_layout.activate()
        self.updateGeometry()

    def minimumSizeHint(self):
        return QSize(0, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width())


class CreatorsPageContainer(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CreatorsScroll")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page = CreatorsPage()
        layout.addWidget(self.page)
        self.filter_panel = AdvancedFilterPanel(self)
        self.filter_panel.applied.connect(self.page.apply_advanced_filters)
        self.page.filterRequested.connect(self.open_filter_panel)
        self.installEventFilter(self)

    def open_filter_panel(self) -> None:
        self.filter_panel.open_panel(self.page.advanced_filters, self.page.creators)

    def eventFilter(self, watched, event) -> bool:
        if watched is self and event.type() == QEvent.Type.Resize:
            self.filter_panel.sync_geometry()
        return super().eventFilter(watched, event)

    def hideEvent(self, event) -> None:
        self.filter_panel.animation.stop()
        self.filter_panel.hide()
        super().hideEvent(event)
