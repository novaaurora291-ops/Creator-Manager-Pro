"""Reports page: insights computed from the real saved data (creators, videos, assets, sync history).

Data comes from app.storage (creator_store + library_store) through app.services.report_export.build_report.
No demo values are shown: an empty database shows zeros and empty states.
"""

from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QSize, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.services.report_export import (
    DEFAULT_PRESET,
    ReportData,
    ReportFilters,
    build_report,
    export_pdf,
    export_xlsx,
    format_count,
    format_money,
    format_timestamp,
    preset_label,
)
from app.storage.library_store import LibraryStore
from app.resources.icons import install_value_icons
from app.widgets.common import Card, ElidedLabel
from app.widgets.report_controls import (
    DateRangePopover,
    DateTriggerButton,
    ReportVideoThumb,
    asset_icon,
    creator_icon,
    preset_range,
)
from app.widgets.reports import (
    STATUS_STYLE,
    ActionTile,
    ArrowButton,
    ChevronCombo,
    DataTable,
    EarningCard,
    EmptyState,
    OpenLinkButton,
    ReflowGrid,
    SearchableCombo,
    StatusPill,
    StatusTile,
    SummaryCard,
    colored_text,
    platform_cell,
    rpixmap,
    section_title,
)

SUMMARY_CARDS = (
    ("creators", "Total Creators", "users", "#ECF8D6", "#3D6E12"),
    ("videos", "Total Videos", "play", "#EEF8DA", "#2F4F10"),
    ("downloaded", "Downloaded", "download", "#E6F0FC", "#24518F"),
    ("uploaded", "Uploaded", "upload-cloud", "#EFE8FC", "#5B3AA6"),
    ("pending", "Pending", "clock", "#FDF0D3", "#9A5B00"),
    ("assets", "Total Assets", "layers", "#E9F7D4", "#3D6E12"),
    ("earnings", "Monthly Avg. Earnings", "money-bag", "#FDEFD2", "#9A5B00"),
)


class SyncHistoryDialog(QDialog):
    def __init__(self, records, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RptDialog")
        self.setWindowTitle("Sync History")
        self.resize(720, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(section_title("Sync History", "Every sync saved by Creator Manager Pro, newest first."))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 6, 0, 0)
        if records:
            table = DataTable([("Date & Time", 3, "l", 150), ("Source", 2, "l", 90), ("Details", 4, "l", 120),
                               ("Status", 2, "c", 90)], 36)
            table.set_rows([[format_timestamp(r.timestamp), r.source, r.details, StatusPill(r.status)] for r in records])
            host_layout.addWidget(table)
        else:
            host_layout.addWidget(EmptyState("No sync history yet", "Syncs from Excel, videos and assets will be listed here.",
                                             "refresh"))
        host_layout.addStretch()
        scroll.setWidget(host)
        layout.addWidget(scroll, stretch=1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ReportsPage(QWidget):
    navigateRequested = Signal(str)
    openVideoRequested = Signal(int)   # v1.41.0: Top 5 Videos > Link -> MainWindow shows it in Video Manager (saved id)

    def __init__(self, store: LibraryStore | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReportsPage")
        self._store = store
        self.filters = ReportFilters()
        self.report: ReportData | None = None
        self._mode = ""
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 9, 20, 5)  # v1.34.0: fits a maximized window (owner's mockup)
        outer.setSpacing(9)
        outer.addWidget(self._build_header())
        self.summary_grid = ReflowGrid(190, 7, 10, allowed=(1, 2, 3, 4, 7))
        self.summary_cards = {key: SummaryCard(key, label, icon_name, bg, fg) for key, label, icon_name, bg, fg in SUMMARY_CARDS}
        self.summary_grid.set_widgets(list(self.summary_cards.values()))
        outer.addWidget(self.summary_grid)
        outer.addWidget(self._build_filters())

        self.assets_card = self._build_assets_overview()
        self.platform_card = self._build_platform_summary()
        self.videos_card = self._build_top_videos()
        self.earnings_card = self._build_earnings()
        self.actions_card = self._build_actions()
        self.sync_card = self._build_sync()

        self.body = QGridLayout()
        self.body.setHorizontalSpacing(12)
        self.body.setVerticalSpacing(9)
        self.left_column = QVBoxLayout()
        self.left_column.setSpacing(9)
        self.right_column = QVBoxLayout()
        self.right_column.setSpacing(9)
        outer.addLayout(self.body)
        outer.addStretch(1)  # v1.34.0: spare height goes below the last row
        self._apply_layout(1400)
        self.refresh()

    # ------------------------------------------------------------------ data
    @property
    def store(self) -> LibraryStore:
        if self._store is None:
            from app.storage.library_store import library_store

            self._store = library_store()
        return self._store

    def refresh(self) -> None:
        self._built_factor = ui_scale.current_factor()  # v1.34.0: tables are built in real px for this factor
        self.report = build_report(self.filters, self.store)
        self._populate_filter_choices()
        self._update_summary()
        self._update_assets()
        self._update_platforms()
        self._update_videos()
        self._update_earnings()
        self._update_actions()
        self._update_sync()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()  # pick up rows other pages saved meanwhile

    # ------------------------------------------------------------------ header + filters
    def _build_header(self) -> QWidget:
        header = QWidget()
        self.header_layout = QGridLayout(header)
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setHorizontalSpacing(12)
        self.header_layout.setVerticalSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("Reports")
        title.setObjectName("RptPageTitle")
        titles.addWidget(title)
        subtitle = QLabel("Insights and summary of your creators, assets and video performance.")
        subtitle.setObjectName("RptPageSubtitle")
        subtitle.setWordWrap(True)
        titles.addWidget(subtitle)
        self.header_layout.addLayout(titles, 0, 0)

        actions = QHBoxLayout()
        actions.setSpacing(12)
        # v1.39.0: a button that opens the shared date popover (was a preset combo + a floating dialog)
        self.preset_button = DateTriggerButton("RptPresetButton")
        self.preset_button.setText(preset_label(DEFAULT_PRESET))
        self.preset_button.setFixedSize(240, 42)
        self.preset_button.clicked.connect(lambda: self.open_date_popover(self.preset_button))
        actions.addWidget(self.preset_button)
        self.date_popover = DateRangePopover(self)
        self.date_popover.applied.connect(self._date_applied)
        self.export_button = QPushButton("Export Report")
        self.export_button.setObjectName("RptExportButton")
        self.export_button.setIcon(QPixmap(rpixmap("file-export", "#171717", 22, 1.9)))
        self.export_button.setIconSize(QSize(22, 22))
        self.export_button.setFixedHeight(42)
        self.export_button.setMinimumWidth(200)
        self.export_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        menu = QMenu(self.export_button)
        menu.setObjectName("RptExportMenu")
        menu.addAction("Excel (.xlsx)", lambda: self.export_report("xlsx"))
        menu.addAction("PDF", lambda: self.export_report("pdf"))
        self.export_button.setMenu(menu)
        actions.addWidget(self.export_button)
        self.header_actions = QWidget()
        self.header_actions.setLayout(actions)
        self.header_layout.addWidget(self.header_actions, 0, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.header_layout.setColumnStretch(0, 1)
        return header

    def _build_filters(self) -> QWidget:
        box = QWidget()
        self.filter_layout = QGridLayout(box)
        self.filter_layout.setContentsMargins(0, 0, 0, 0)
        self.filter_layout.setHorizontalSpacing(12)
        self.filter_layout.setVerticalSpacing(10)
        self.platform_combo = ChevronCombo()
        install_value_icons(self.platform_combo, "platform", 20)   # v1.39.0: layers + brand logos (refilled later)
        # v1.41.0: All Creators / All Assets dropdowns have a search box on top that filters the list as you type
        self.creator_combo = SearchableCombo("Search creators")
        self.asset_combo = SearchableCombo("Search assets")
        for combo in (self.platform_combo, self.creator_combo, self.asset_combo):
            combo.setIconSize(QSize(20, 20))   # v1.39.0: the picked option's logo / avatar shows in the closed field
            combo.setFixedHeight(40)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            combo.activated.connect(lambda _index: self._filters_changed())
        self.range_button = QPushButton()
        self.range_button.setObjectName("RptRangeField")
        self.range_button.setIcon(QPixmap(rpixmap("calendar", "#3C3C37", 20)))
        self.range_button.setIconSize(QSize(20, 20))
        self.range_button.setFixedHeight(40)
        self.range_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.range_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.range_button.setToolTip("Pick a custom date range")
        self.range_button.clicked.connect(lambda: self.open_date_popover(self.range_button))
        self.clear_button = QPushButton("Clear Filters")
        self.clear_button.setObjectName("RptClearButton")
        self.clear_button.setIcon(QPixmap(rpixmap("refresh", "#171717", 20, 2.0)))
        self.clear_button.setIconSize(QSize(20, 20))
        self.clear_button.setFixedHeight(40)
        self.clear_button.setMinimumWidth(160)
        self.clear_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.clear_button.clicked.connect(self.clear_filters)
        return box

    def _populate_filter_choices(self) -> None:
        report = self.report
        self._updating = True
        try:
            def fill(combo, all_label: str, items: list[tuple[str, object]], current) -> None:
                combo.clear()
                combo.addItem(all_label, None)
                for text, data in items:
                    combo.addItem(text, data)
                index = combo.findData(current) if current is not None else 0
                combo.setCurrentIndex(index if index >= 0 else 0)

            platforms = list(report.platform_choices)
            if self.filters.platform and self.filters.platform not in platforms:
                platforms.append(self.filters.platform)
            fill(self.platform_combo, "All Platforms", [(p, p) for p in platforms], self.filters.platform)
            fill(self.creator_combo, "All Creators", [(c, c) for c in report.creator_names], self.filters.creator)
            fill(self.asset_combo, "All Assets", [(name, asset_id) for asset_id, name in report.asset_choices],
                 self.filters.asset_id)
            # v1.39.0: saved profile avatars / channel pictures (initials circle when missing), outline for "All"
            for index in range(self.creator_combo.count()):
                self.creator_combo.setItemIcon(index, creator_icon(self.creator_combo.itemData(index),
                                                                   report.creator_photos))
            for index in range(self.asset_combo.count()):
                self.asset_combo.setItemIcon(index, asset_icon(self.asset_combo.itemData(index), report.asset_photos))
            self.preset_button.setText(preset_label(self.filters.preset))
            self.range_button.setText(report.period.range_text)
        finally:
            self._updating = False

    def _filters_changed(self) -> None:
        if self._updating:
            return
        self.set_filters(platform=self.platform_combo.currentData(), creator=self.creator_combo.currentData(),
                         asset_id=self.asset_combo.currentData())

    def set_filters(self, **changes) -> None:
        values = {
            "platform": self.filters.platform, "creator": self.filters.creator, "asset_id": self.filters.asset_id,
            "preset": self.filters.preset, "custom_start": self.filters.custom_start, "custom_end": self.filters.custom_end,
        }
        values.update(changes)
        self.filters = ReportFilters(**values)
        self.refresh()

    def applied_range(self) -> tuple[date, date]:
        """Inclusive first / last day of the applied range (today for "All Time")."""
        period = self.report.period if self.report else self.filters.period()
        if not period.bounded:
            return preset_range(self.filters.preset)
        return period.start.date(), (period.end - timedelta(days=1)).date()

    def open_date_popover(self, anchor: QWidget) -> None:
        """v1.39.0: the ONE date popover, anchored under the header button or the filter-row range field."""
        first, last = self.applied_range()
        self.date_popover.open_for(anchor, self.filters.preset, first, last)

    def _date_applied(self, preset: str, first: date, last: date) -> None:
        if preset == "Custom":
            self.set_filters(preset="Custom", custom_start=first, custom_end=last)
        else:
            self.set_filters(preset=preset, custom_start=None, custom_end=None)

    def clear_filters(self) -> None:
        self.filters = ReportFilters()
        self.refresh()

    # ------------------------------------------------------------------ sections
    @staticmethod
    def _card(title: str, subtitle: str, button: QPushButton | None = None) -> tuple[Card, QVBoxLayout]:
        card = Card()
        card.setObjectName("RptCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 9, 16, 9)  # v1.34.0 (was 18, 16, 18, 18 / 14)
        layout.setSpacing(7)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(section_title(title, subtitle), stretch=1)
        if button is not None:
            head.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(head)
        return card, layout

    @staticmethod
    def _swap(holder: QVBoxLayout, widget: QWidget | None) -> None:
        while holder.count():
            old = holder.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.setParent(None)
                old.deleteLater()
        if widget is not None:
            holder.addWidget(widget)

    def _build_assets_overview(self) -> Card:
        card, layout = self._card("Assets Overview", "Monetization status across your managed accounts.")
        self.status_tiles = {status: StatusTile(status) for status in STATUS_STYLE}
        self.status_grid = ReflowGrid(190, 3, 10)
        self.status_grid.set_widgets(list(self.status_tiles.values()))
        layout.addWidget(self.status_grid)
        self.assets_hint = QLabel("No assets saved yet. Add your managed accounts in My Assets to see their status here.")
        self.assets_hint.setObjectName("RptEmptyDetail")
        self.assets_hint.setWordWrap(True)
        layout.addWidget(self.assets_hint)
        layout.addStretch()
        return card

    def _build_platform_summary(self) -> Card:
        card, layout = self._card("Platform Summary", "Comparison of your managed assets across platforms.")
        self.platform_holder = QVBoxLayout()
        self.platform_holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.platform_holder)
        layout.addStretch()
        return card

    def _build_top_videos(self) -> Card:
        button = ArrowButton("View All Videos")
        button.clicked.connect(lambda: self.navigateRequested.emit("videos"))
        self.view_all_videos = button
        card, layout = self._card("Top 5 Videos (from imported creator lists)", "Best performing videos based on your saved data.",
                                  button)
        self.videos_holder = QVBoxLayout()
        self.videos_holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.videos_holder)
        layout.addStretch()
        return card

    def _build_earnings(self) -> Card:
        card, layout = self._card("Earnings Breakdown",
                                  "Estimated monthly average earnings by platform (based on your saved data).")
        self.earnings_holder = QVBoxLayout()
        self.earnings_holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.earnings_holder)
        layout.addStretch()
        return card

    def _build_actions(self) -> Card:
        button = ArrowButton("View All")
        button.clicked.connect(lambda: self.navigateRequested.emit("assets"))
        card, layout = self._card("Action Required", "Items that need your attention.", button)
        specs = (
            ("suspended", "alert-triangle", "#E5383B", "#FFFFFF", "Suspended Assets", "Review and fix", "assets"),
            ("not_monetized", "exclamation", "#F2A516", "#FFFFFF", "Assets Not Monetized", "Check monetization status", "assets"),
            ("incomplete", "file-text", "#DCE9FB", "#2F6BD8", "Assets with Incomplete Info", "Add missing details", "assets"),
            ("pending_upload", "upload-cloud", "#EEE6FB", "#7445C9", "Videos Pending Upload", "Review and upload", "videos"),
        )
        self.action_tiles: dict[str, ActionTile] = {}
        for key, icon_name, fill, color, title, hint, target in specs:
            tile = ActionTile(icon_name, fill, color, title, hint)
            tile.clicked.connect(lambda page=target: self.navigateRequested.emit(page))
            self.action_tiles[key] = tile
        self.action_grid = ReflowGrid(210, 4, 10, allowed=(1, 2, 4))  # v1.34.0: 2 x 2 (4 in a row when wide)
        self.action_grid.set_widgets(list(self.action_tiles.values()))
        layout.addWidget(self.action_grid)
        return card

    def _build_sync(self) -> Card:
        button = ArrowButton("View All")
        button.clicked.connect(self.show_sync_history)
        card, layout = self._card("Recent Sync History", "Latest imports and updates saved in the app.", button)
        self.sync_holder = QVBoxLayout()
        self.sync_holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.sync_holder)
        layout.addStretch()
        return card

    # ------------------------------------------------------------------ section updates
    def _update_summary(self) -> None:
        for metric in self.report.metrics:
            self.summary_cards[metric.key].set_metric(metric)

    def _update_assets(self) -> None:
        for status, tile in self.status_tiles.items():
            tile.set_values(self.report.status_counts.get(status, 0), self.report.status_percent(status))
        self.assets_hint.setVisible(self.report.total_assets == 0)

    def _update_platforms(self) -> None:
        rows = self.report.platforms
        if not rows:
            self._swap(self.platform_holder, EmptyState("No assets saved yet",
                                                        "Platform totals appear once you save managed accounts.", "layers"))
            return
        table = DataTable([("Platform", 3, "l", 112), ("Total Assets", 2, "c", 96), ("Followers / Subscribers", 3, "c", 168),
                           ("Monetized", 2, "c", 88), ("Not Monetized", 2, "c", 118), ("Suspended", 2, "c", 92)], 28)
        table.set_rows([
            [platform_cell(r.platform), f"{r.total_assets:,}", format_count(r.followers),
             colored_text(str(r.monetized), "#2E9A3E"), colored_text(str(r.not_monetized), "#E5383B"),
             colored_text(str(r.suspended), "#171717")]
            for r in rows
        ])
        self._swap(self.platform_holder, table)

    def _update_videos(self) -> None:
        videos = self.report.top_videos
        if not videos:
            self._swap(self.videos_holder, EmptyState("No videos saved yet",
                                                      "Videos saved from your creator lists will be ranked here by views.",
                                                      "video"))
            return
        table = DataTable([("#", 0, "c", 34), ("Thumbnail", 0, "c", 84), ("Video Title", 5, "l", 120), ("Creator", 3, "l", 90),
                           ("Platform", 0, "c", 70), ("Views", 0, "c", 62), ("Likes", 0, "c", 62), ("Link", 0, "c", 96)], 27)
        rows = []
        for index, video in enumerate(videos, 1):
            title = ElidedLabel(video.title or "(untitled)")
            title.setObjectName("RptTableText")
            creator = ElidedLabel(video.creator_username or "-")
            creator.setObjectName("RptTableText")
            rows.append([str(index), ReportVideoThumb(video), title, creator,   # v1.39.0: real cached thumbnail
                         platform_cell(video.platform, show_name=False), format_count(video.views),
                         format_count(video.likes), self._video_link(video)])
        table.set_rows(rows)
        self._swap(self.videos_holder, table)

    def _video_link(self, video) -> OpenLinkButton:
        """v1.41.0: the Link column opens the video inside the app (Video Manager), never the system browser."""
        button = OpenLinkButton(video.url, video_id=getattr(video, "id", None))
        button.openRequested.connect(self.openVideoRequested)
        return button

    def _update_earnings(self) -> None:
        earnings = self.report.earnings
        if not earnings:
            self._swap(self.earnings_holder, EmptyState("No earnings saved yet",
                                                        "Add monthly earnings to your assets to see the breakdown.", "money"))
            return
        grid = ReflowGrid(150, 4, 12, allowed=(1, 2, 3, 4))
        grid.set_widgets([EarningCard(e.platform, format_money(e.amount), e.percent) for e in earnings])
        self._swap(self.earnings_holder, grid)

    def _update_actions(self) -> None:
        for key, tile in self.action_tiles.items():
            tile.set_count(self.report.actions.get(key, 0))

    def _update_sync(self) -> None:
        records = self.report.sync[:5]
        if not records:
            self._swap(self.sync_holder, EmptyState("No sync history yet",
                                                    "Imports and updates will be logged here.", "refresh"))
            return
        table = DataTable([("Date & Time", 3, "l", 150), ("Source", 2, "l", 80), ("Details", 4, "l", 110),
                           ("Status", 2, "c", 90)], 23)
        table.set_rows([[format_timestamp(r.timestamp), r.source, r.details, StatusPill(r.status)] for r in records])
        self._swap(self.sync_holder, table)

    def show_sync_history(self) -> None:
        SyncHistoryDialog(self.store.list_sync(), self).exec()

    # ------------------------------------------------------------------ export
    def export_to(self, kind: str, path: str | Path) -> Path:
        """Write the current report (current filters) without any dialogs."""
        report = build_report(self.filters, self.store)
        return export_xlsx(report, path) if kind == "xlsx" else export_pdf(report, path)

    def export_report(self, kind: str) -> None:
        suffix, label = (".xlsx", "Excel workbook (*.xlsx)") if kind == "xlsx" else (".pdf", "PDF document (*.pdf)")
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
        default = str(Path(folder) / f"Creator_Manager_Report_{datetime.now():%Y-%m-%d}{suffix}")
        path, _ = QFileDialog.getSaveFileName(self, "Export Report", default, label)
        if not path:
            return
        if not path.lower().endswith(suffix):
            path += suffix
        try:
            written = self.export_to(kind, path)
        except Exception as error:  # show any failure (missing openpyxl, file locked, ...)
            QMessageBox.warning(self, "Export failed", f"The report could not be saved.\n\n{error}")
            return
        QMessageBox.information(self, "Report exported", f"Your report was saved to:\n{written}")

    # ------------------------------------------------------------------ responsive layout
    def _apply_layout(self, width: int) -> None:
        if getattr(self, "_built_factor", None) not in (None, ui_scale.current_factor()) and self.isVisible():
            self._built_factor = ui_scale.current_factor()
            QTimer.singleShot(0, self.refresh)  # rebuild the tables / tiles at the new factor
        width = ui_scale.design_width(width)  # v1.34.0: breakpoints in design px (the UI may be scaled)
        mode = "wide" if width >= 1180 else "stacked"
        header_stacked = width < 760
        self.header_layout.removeWidget(self.header_actions)
        if header_stacked:
            self.header_layout.addWidget(self.header_actions, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            self.header_layout.addWidget(self.header_actions, 0, 1,
                                         alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self._layout_filters(width)
        columns = self.summary_grid.columns_for(width - 40)
        compact_cards = (width - 40 - 10 * (columns - 1)) / columns < 240
        for card in self.summary_cards.values():
            card.set_compact(compact_cards)
        # v1.34.0: status tiles - smaller ring + no indent when a tile is narrow (ring painted in real px)
        tile_width = (width - 40) * (11 / 20 if mode == "wide" else 1) - 32
        tile_columns = max(1, self.status_grid.columns_for(int(tile_width)))
        tile_compact = (tile_width - 10 * (tile_columns - 1)) / tile_columns < 230
        for tile in self.status_tiles.values():
            tile.set_compact(tile_compact)
        if mode == self._mode:
            return
        self._mode = mode
        for widget in (self.assets_card, self.platform_card, self.videos_card, self.earnings_card,
                       self.actions_card, self.sync_card):
            self.body.removeWidget(widget)
            self.left_column.removeWidget(widget)
            self.right_column.removeWidget(widget)
        self.body.removeItem(self.left_column)
        self.body.removeItem(self.right_column)
        if mode == "wide":
            self.body.addWidget(self.assets_card, 0, 0)
            self.body.addWidget(self.platform_card, 0, 1)
            self.left_column.addWidget(self.videos_card)
            self.left_column.addWidget(self.actions_card)
            self.right_column.addWidget(self.earnings_card)
            self.right_column.addWidget(self.sync_card)
            self.body.addLayout(self.left_column, 1, 0)
            self.body.addLayout(self.right_column, 1, 1)
            self.body.setColumnStretch(0, 11)
            self.body.setColumnStretch(1, 9)
        else:
            for row, widget in enumerate((self.assets_card, self.platform_card, self.videos_card, self.earnings_card,
                                          self.actions_card, self.sync_card)):
                self.body.addWidget(widget, row, 0)
            self.body.setColumnStretch(0, 1)
            self.body.setColumnStretch(1, 0)

    def _layout_filters(self, width: int) -> None:
        widgets = (self.platform_combo, self.creator_combo, self.asset_combo, self.range_button, self.clear_button)
        for widget in widgets:
            self.filter_layout.removeWidget(widget)
        for column in range(6):
            self.filter_layout.setColumnStretch(column, 0)
        if width >= 980:
            for column, (widget, stretch) in enumerate(zip(widgets, (5, 5, 5, 11, 3))):
                self.filter_layout.addWidget(widget, 0, column)
                self.filter_layout.setColumnStretch(column, stretch)
        elif width >= 620:
            for column, widget in enumerate(widgets[:3]):
                self.filter_layout.addWidget(widget, 0, column)
                self.filter_layout.setColumnStretch(column, 1)
            self.filter_layout.addWidget(self.range_button, 1, 0, 1, 2)
            self.filter_layout.addWidget(self.clear_button, 1, 2)
        else:
            for row, widget in enumerate(widgets):
                self.filter_layout.addWidget(widget, row, 0)
            self.filter_layout.setColumnStretch(0, 1)

    def minimumSizeHint(self) -> QSize:
        size = self.layout().sizeHint()
        size.setWidth(0)
        return size

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(event.size().width())


class ReportsScrollArea(QScrollArea):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReportsScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page = ReportsPage()
        self.setWidget(self.page)
