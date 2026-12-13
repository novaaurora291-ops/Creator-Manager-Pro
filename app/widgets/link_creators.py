"""Link Creators windows (My Assets + Creators).

v1.20.0 "Manage Linked Creators" dialog (`LinkCreatorsDialog`, owner's mockup), opened from My Assets > Asset Details >
Linked Creators > Manage, the details Link Creator button and the card right-click "Link Creator":
- window title "Link Creators - Creator Manager Pro" (window x only), heading "Manage Linked Creators", the asset's
  photo (lime initials circle when it has none), "Link to <asset>" and the platform + asset type line;
- search (name or @handle) + platform filter, tabs All Creators / Linked (N) / Available;
- table: header checkbox (all visible rows), Creator, Platform, Followers, Status pill (Linked / Available) and a row
  action (outlined Unlink / lime Link). Both kinds of rows can be checked;
- footer "N selected", Close, "Unlink Selected (n)" (checked linked rows) and "Link Selected (n)" (checked available
  rows); a mixed selection applies each action only to its own subset; a button with n = 0 is disabled.
Every change is saved at once through the `link` / `unlink` callbacks the page passes (library_store); unlink removes
only the creator-asset relation. Linked rows also list handles linked earlier that are not saved creators.

`AssetPickerDialog` (v1.20.0): Creators page right-click "Link to Asset" -> choose one saved asset.
`LinkedCreatorsPicker` (v1.14.0): the Edit Asset form's linked-creator list.
"""

from dataclasses import replace
from types import SimpleNamespace

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.asset_data import ASSET_PLATFORMS, Asset, format_count
from app.resources.icons import icon, install_value_icons
from app.services.creator_links import clean_handle, handle_key, merge_links, remove_links
from app.widgets.assets import SelectCheck, asset_picture, avatar_pixmap, platform_label, platform_logo, round_photo
from app.widgets.common import ElidedLabel, IconLabel

ALL_PLATFORMS = "All platforms"
TABS = ("All Creators", "Linked", "Available")


def creator_handle(creator) -> str:
    return clean_handle(creator.username)


def creator_name(creator) -> str:
    return (getattr(creator, "display_name", "") or "").strip() or creator_handle(creator).lstrip("@") or "Unnamed"


def followers_text(value) -> str:
    text = str(value or "").strip()
    if not text:
        return "—"
    digits = text.replace(",", "")
    return format_count(int(digits)) if digits.isdigit() else text


def initials(name: str) -> str:
    words = [w for w in "".join(c if c.isalnum() else " " for c in (name or "")).split() if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def lime_initials(name: str, size: int) -> QPixmap:
    """Lime circle with black initials (asset logo fallback in the Manage dialog, e.g. "DS")."""
    scale = 2
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#C6F012"))
    p.drawEllipse(QRectF(0, 0, size, size))
    font = QFont("Segoe UI", 1)
    font.setPixelSize(max(8, int(size * .36)))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#111111"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, initials(name))
    p.end()
    return image


def asset_logo(asset: Asset, size: int) -> tuple[QPixmap, bool]:
    """(pixmap, is_photo): the asset's saved picture, else lime initials."""
    from pathlib import Path

    path = getattr(asset, "avatar_path", "") or ""
    if path and Path(path).is_file():
        photo = round_photo(path, size, Path(path).stat().st_mtime)
        if not photo.isNull():
            return photo, True
    return lime_initials(asset.name, size), False


# column widths shared by the header and the rows
COL_PLATFORM, COL_FOLLOWERS, COL_STATUS, COL_ACTION = 150, 96, 110, 116


class ManageCreatorRow(QFrame):
    """One creator row: checkbox, avatar + name + @handle, platform, followers, status pill, Link / Unlink button."""

    toggled = Signal(str)
    actionRequested = Signal(str)

    HEIGHT = 64

    def __init__(self, key: str, creator, linked: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self.creator = creator
        self.linked = None
        self.setObjectName("LinkCreatorRow")
        self.setProperty("checked", "false")
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 18, 0)
        layout.setSpacing(14)
        self.check = SelectCheck()
        self.check.setToolTip("Select creator")
        self.check.clicked.connect(lambda _c=False: self.toggled.emit(self.key))
        layout.addWidget(self.check)
        photo = QLabel()
        photo.setObjectName("LinkCreatorPhoto")
        photo.setFixedSize(40, 40)
        pixmap, self.has_photo = avatar_pixmap(creator_name(creator), getattr(creator, "photo_path", "") or "", 40,
                                               int(getattr(creator, "avatar", 0) or 0))
        photo.setPixmap(pixmap)
        layout.addWidget(photo)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addStretch()
        self.name_label = ElidedLabel(creator_name(creator))
        self.name_label.setObjectName("LinkCreatorName")
        names.addWidget(self.name_label)
        self.handle_label = ElidedLabel(creator_handle(creator))
        self.handle_label.setObjectName("LinkCreatorHandle")
        names.addWidget(self.handle_label)
        names.addStretch()
        name_box = QWidget()
        name_box.setLayout(names)
        name_box.setMinimumWidth(120)
        layout.addWidget(name_box, stretch=1)
        platform = QWidget()
        pl = QHBoxLayout(platform)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        name = getattr(creator, "platform", "") or ""
        if name in ASSET_PLATFORMS:
            logo = QLabel()
            logo.setFixedSize(20, 20)
            logo.setPixmap(platform_logo(name, 20))
            pl.addWidget(logo)
        self.platform_label = QLabel(name or "—")
        self.platform_label.setObjectName("LinkCreatorPlatform")
        pl.addWidget(self.platform_label)
        pl.addStretch()
        platform.setFixedWidth(COL_PLATFORM)
        layout.addWidget(platform)
        self.followers_label = QLabel(followers_text(getattr(creator, "followers", "")))
        self.followers_label.setObjectName("LinkCreatorFollowers")
        self.followers_label.setFixedWidth(COL_FOLLOWERS)
        layout.addWidget(self.followers_label)
        status_box = QWidget()
        status_box.setFixedWidth(COL_STATUS)
        sl = QHBoxLayout(status_box)
        sl.setContentsMargins(0, 0, 0, 0)
        self.status_pill = QLabel()
        self.status_pill.setObjectName("ManageStatusPill")
        self.status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_pill.setFixedSize(86, 26)
        sl.addWidget(self.status_pill)
        sl.addStretch()
        layout.addWidget(status_box)
        self.action_button = QPushButton()
        self.action_button.setFixedSize(COL_ACTION - 8, 36)
        self.action_button.setIconSize(QSize(16, 16))
        self.action_button.setAutoDefault(False)
        self.action_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.action_button.clicked.connect(lambda _c=False: self.actionRequested.emit(self.key))
        action_box = QWidget()
        action_box.setFixedWidth(COL_ACTION)
        al = QHBoxLayout(action_box)
        al.setContentsMargins(0, 0, 0, 0)
        al.addStretch()
        al.addWidget(self.action_button)
        layout.addWidget(action_box)
        self.set_linked(linked)

    def set_linked(self, linked: bool) -> None:
        linked = bool(linked)
        if linked == self.linked:
            return
        self.linked = linked
        self.setProperty("linked", "true" if linked else "false")
        self.status_pill.setText("Linked" if linked else "Available")
        self.status_pill.setProperty("status", "linked" if linked else "available")
        self.action_button.setObjectName("ManageUnlinkButton" if linked else "ManageLinkButton")
        self.action_button.setText("  Unlink" if linked else "  Link")
        self.action_button.setIcon(icon("unlink" if linked else "link", "#1A1A17", 16))
        self.action_button.setToolTip("Remove this creator from the asset" if linked else "Link this creator")
        for widget in (self, self.status_pill, self.action_button):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def set_checked(self, checked: bool) -> None:
        self.check.setChecked(checked)
        value = "true" if checked else "false"
        if self.property("checked") != value:
            self.setProperty("checked", value)
            self.style().unpolish(self)
            self.style().polish(self)

    def is_checked(self) -> bool:
        return self.check.isChecked()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.toggled.emit(self.key)
            event.accept()
            return
        super().mouseReleaseEvent(event)


# kept for code that imported the v1.13 row name
CreatorLinkRow = ManageCreatorRow


class LinkCreatorsDialog(QDialog):
    """Manage Linked Creators (v1.20.0). `link(handles)` / `unlink(handles)` save at once and return the updated
    Asset (None = keep a local copy only, e.g. in tests)."""

    linksChanged = Signal(object)  # updated Asset

    def __init__(self, asset: Asset, creators: list, parent: QWidget | None = None, link=None, unlink=None):
        super().__init__(parent)
        from app.pages.creator_dialog import CreatorComboBox

        self.asset = asset
        self.creators = list(creators)
        self._link = link
        self._unlink = unlink
        self.entries: list[tuple[str, object]] = []
        for index, creator in enumerate(self.creators):
            key = f"c{creator.id}" if getattr(creator, "id", None) is not None else f"i{index}"
            self.entries.append((key, creator))
        self._add_unknown_linked()
        self.selected: set[str] = set()
        self.rows: dict[str, ManageCreatorRow] = {}
        self.tab = TABS[0]
        self.setObjectName("LinkCreatorsDialog")
        self.setModal(True)
        self.setWindowTitle("Link Creators - Creator Manager Pro")
        self.setMinimumSize(820, 560)
        self.resize(1040, 780)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 24, 32, 22)
        outer.setSpacing(14)
        title = QLabel("Manage Linked Creators")
        title.setObjectName("LinkCreatorsTitle")
        outer.addWidget(title)

        target = QHBoxLayout()
        target.setSpacing(14)
        self.logo = QLabel()
        self.logo.setObjectName("LinkTargetLogo")
        self.logo.setFixedSize(56, 56)
        pixmap, self.logo_is_photo = asset_logo(asset, 56)
        self.logo.setPixmap(pixmap)
        target.addWidget(self.logo)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        texts.addStretch()
        self.target_label = QLabel()
        self.target_label.setObjectName("LinkTargetText")
        self.target_label.setTextFormat(Qt.TextFormat.RichText)
        name = (asset.name or "").replace("&", "&amp;").replace("<", "&lt;")
        self.target_label.setText(f'<span style="font-weight:400;color:#2A2A25;">Link to </span>'
                                  f'<span style="font-weight:600;color:#111111;">{name}</span>')
        texts.addWidget(self.target_label)
        kind = QHBoxLayout()
        kind.setSpacing(7)
        self.kind_logo = QLabel()
        self.kind_logo.setFixedSize(18, 18)
        if asset.platform in ASSET_PLATFORMS:
            self.kind_logo.setPixmap(platform_logo(asset.platform, 18))
        kind.addWidget(self.kind_logo)
        self.kind_label = QLabel(platform_label(asset))
        self.kind_label.setObjectName("LinkTargetKind")
        kind.addWidget(self.kind_label)
        kind.addStretch()
        texts.addLayout(kind)
        texts.addStretch()
        target.addLayout(texts, stretch=1)
        outer.addLayout(target)

        tools = QHBoxLayout()
        tools.setSpacing(14)
        self.search = QLineEdit()
        self.search.setObjectName("LinkCreatorSearch")
        self.search.setPlaceholderText("Search name or @handle")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(44)
        search_icon = IconLabel("search", 18, "#55554E", self.search)
        search_icon.move(16, 13)
        self.search.textChanged.connect(self.apply_filters)
        tools.addWidget(self.search, stretch=2)
        self.platform = CreatorComboBox()
        self.platform.setObjectName("LinkPlatformFilter")
        self.platform.addItems([ALL_PLATFORMS, *ASSET_PLATFORMS])
        install_value_icons(self.platform, "platform")   # v1.39.0: layers + brand logos
        self.platform.setFixedHeight(44)
        self.platform.setMinimumWidth(200)
        self.platform.currentTextChanged.connect(self.apply_filters)
        tools.addWidget(self.platform, stretch=1)
        outer.addLayout(tools)

        tabs = QHBoxLayout()
        tabs.setSpacing(8)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_buttons: dict[str, QPushButton] = {}
        for name in TABS:
            button = QPushButton(name)
            button.setObjectName("ManageTab")
            button.setCheckable(True)
            button.setChecked(name == self.tab)
            button.setFixedHeight(36)
            button.setAutoDefault(False)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda _c=False, value=name: self.set_tab(value))
            self.tab_group.addButton(button)
            self.tab_buttons[name] = button
            tabs.addWidget(button)
        tabs.addStretch()
        outer.addLayout(tabs)

        table = QFrame()
        table.setObjectName("LinkCreatorsTable")
        table_layout = QVBoxLayout(table)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        head = QFrame()
        head.setObjectName("LinkCreatorsHeader")
        head.setFixedHeight(48)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(18, 0, 18, 0)
        hl.setSpacing(14)
        self.header_check = SelectCheck()
        self.header_check.setObjectName("LinkHeaderCheck")
        self.header_check.setToolTip("Select / unselect all visible creators")
        self.header_check.clicked.connect(self.toggle_visible)
        hl.addWidget(self.header_check)
        for text, width, stretch in (("Creator", 0, 1), ("Platform", COL_PLATFORM, 0), ("Followers", COL_FOLLOWERS, 0),
                                     ("Status", COL_STATUS, 0), ("Action", COL_ACTION, 0)):
            label = QLabel(text)
            label.setObjectName("LinkCreatorsHead")
            label.setAlignment((Qt.AlignmentFlag.AlignRight if text == "Action" else Qt.AlignmentFlag.AlignLeft)
                               | Qt.AlignmentFlag.AlignVCenter)
            if width:
                label.setFixedWidth(width)
            hl.addWidget(label, stretch=stretch)
        table_layout.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("LinkCreatorsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        host.setObjectName("LinkCreatorsHost")
        self.list_layout = QVBoxLayout(host)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        linked = self._linked_keys()
        for key, creator in self.entries:
            row = ManageCreatorRow(key, creator, key in linked)
            row.toggled.connect(self.toggle)
            row.actionRequested.connect(self._row_action)
            self.rows[key] = row
            self.list_layout.addWidget(row)
        self.empty = QLabel()
        self.empty.setObjectName("LinkCreatorsEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(120)
        self.list_layout.addWidget(self.empty)
        self.list_layout.addStretch()
        self.scroll.setWidget(host)
        table_layout.addWidget(self.scroll, stretch=1)
        outer.addWidget(table, stretch=1)

        footer = QHBoxLayout()
        footer.setSpacing(14)
        self.count_label = QLabel()
        self.count_label.setObjectName("LinkSelectedCount")
        footer.addWidget(self.count_label, stretch=1)
        self.close_button = QPushButton("Close")
        self.close_button.setObjectName("LinkCancelButton")
        self.close_button.setFixedSize(124, 48)
        self.close_button.setAutoDefault(False)
        self.close_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.close_button)
        self.unlink_button = QPushButton()
        self.unlink_button.setObjectName("UnlinkSelectedButton")
        self.unlink_button.setIcon(icon("unlink", "#1A1A17", 18))
        self.unlink_button.setFixedHeight(48)
        self.unlink_button.setMinimumWidth(210)
        self.unlink_button.setAutoDefault(False)
        self.unlink_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.unlink_button.clicked.connect(self.unlink_selected)
        footer.addWidget(self.unlink_button)
        self.link_button = QPushButton()
        self.link_button.setObjectName("LinkSelectedButton")
        self.link_button.setIcon(icon("link", "#111111", 18))
        self.link_button.setFixedHeight(48)
        self.link_button.setMinimumWidth(210)
        self.link_button.setAutoDefault(False)
        self.link_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.link_button.clicked.connect(self.link_selected)
        footer.addWidget(self.link_button)
        outer.addLayout(footer)
        self.apply_filters()

    # ----- data
    def _add_unknown_linked(self) -> None:
        """Handles linked earlier that are not saved creators still get a (linked) row so they can be unlinked."""
        known = {handle_key(c.username) for _k, c in self.entries}
        for handle in self.asset.creators:
            key = handle_key(handle)
            if key and key not in known:
                known.add(key)
                self.entries.append((f"h{key}", SimpleNamespace(
                    id=None, username=clean_handle(handle), display_name="", platform="", followers="",
                    photo_path="", avatar=0)))

    def _linked_keys(self) -> set[str]:
        linked = {handle_key(h) for h in self.asset.creators}
        return {key for key, creator in self.entries if handle_key(creator.username) in linked}

    def is_linked(self, key: str) -> bool:
        row = self.rows.get(key)
        return bool(row and row.linked)

    def linked_count(self) -> int:
        return sum(row.linked for row in self.rows.values())

    # ----- filtering
    def _matches(self, key: str, creator) -> bool:
        if self.tab == "Linked" and not self.is_linked(key):
            return False
        if self.tab == "Available" and self.is_linked(key):
            return False
        platform = self.platform.currentText()
        if platform != ALL_PLATFORMS and (getattr(creator, "platform", "") or "") != platform:
            return False
        query = self.search.text().strip().lower()
        if not query:
            return True
        bare = query.lstrip("@")
        name = creator_name(creator).lower()
        handle = creator_handle(creator).lower().lstrip("@")
        return bare in name or bare in handle or query in name

    def visible_keys(self) -> list[str]:
        return [key for key, creator in self.entries if self._matches(key, creator)]

    def set_tab(self, tab: str) -> None:
        self.tab = tab
        self.tab_buttons[tab].setChecked(True)
        self.apply_filters()

    def apply_filters(self, *_args) -> None:
        visible = set(self.visible_keys())
        for key, row in self.rows.items():
            row.setVisible(key in visible)
        if not self.entries:
            self.empty.setText("No saved creators yet. Add creators on the Creators page first.")
        elif self.tab == "Linked" and not self.linked_count():
            self.empty.setText("No creators linked to this asset yet.")
        else:
            self.empty.setText("No creators match this search.")
        self.empty.setVisible(not visible)
        self._refresh()

    # ----- selection
    def toggle(self, key: str) -> None:
        if key in self.rows:
            self.selected ^= {key}
            self._refresh()

    def set_selected(self, keys) -> None:
        self.selected = {k for k in keys if k in self.rows}
        self._refresh()

    def toggle_visible(self) -> None:
        visible = self.visible_keys()
        if visible and all(k in self.selected for k in visible):
            self.selected -= set(visible)
        else:
            self.selected |= set(visible)
        self._refresh()

    def selected_linked(self) -> list[str]:
        return [key for key, _c in self.entries if key in self.selected and self.is_linked(key)]

    def selected_available(self) -> list[str]:
        return [key for key, _c in self.entries if key in self.selected and not self.is_linked(key)]

    def _refresh(self) -> None:
        for key, row in self.rows.items():
            row.set_checked(key in self.selected)
        visible = self.visible_keys()
        self.header_check.setChecked(bool(visible) and all(k in self.selected for k in visible))
        self.header_check.setEnabled(bool(visible))
        self.tab_buttons["Linked"].setText(f"Linked ({self.linked_count()})")
        self.count_label.setText(f"{len(self.selected)} selected")
        unlink, link = len(self.selected_linked()), len(self.selected_available())
        self.unlink_button.setText(f"  Unlink Selected ({unlink})")
        self.unlink_button.setEnabled(unlink > 0)
        self.link_button.setText(f"  Link Selected ({link})")
        self.link_button.setEnabled(link > 0)

    # ----- actions (saved at once)
    def _handles(self, keys) -> list[str]:
        by_key = dict(self.entries)
        return [creator_handle(by_key[k]) for k in keys if k in by_key]

    def _apply(self, keys: list[str], linking: bool) -> int:
        keys = [k for k in keys if k in self.rows and self.is_linked(k) != linking]
        if not keys:
            return 0
        handles = self._handles(keys)
        callback = self._link if linking else self._unlink
        updated = callback(handles) if callback is not None else None
        if updated is None:
            existing = self.asset.creators
            creators = merge_links(existing, handles)[0] if linking else remove_links(existing, handles)[0]
            updated = replace(self.asset, creators=creators)
        self.asset = updated
        linked = self._linked_keys()
        for key, row in self.rows.items():
            row.set_linked(key in linked)
        self.selected -= set(keys)
        self.apply_filters()
        self.linksChanged.emit(self.asset)
        return len(keys)

    def link_keys(self, keys) -> int:
        return self._apply(list(keys), True)

    def unlink_keys(self, keys) -> int:
        return self._apply(list(keys), False)

    def link_selected(self) -> int:
        return self.link_keys(self.selected_available())

    def unlink_selected(self) -> int:
        return self.unlink_keys(self.selected_linked())

    def _row_action(self, key: str) -> None:
        if self.is_linked(key):
            self.unlink_keys([key])
        else:
            self.link_keys([key])

    def selected_creators(self) -> list:
        return [creator for key, creator in self.entries if key in self.selected]

    def selected_handles(self) -> list[str]:
        return [creator_handle(c) for c in self.selected_creators()]


ManageLinkedCreatorsDialog = LinkCreatorsDialog


# --------------------------------------------------------------------------- Creators > Link to Asset (v1.20.0)

class AssetPickRow(QFrame):
    """One saved asset in the Link to Asset picker; click = choose (lime highlight), double-click = choose + link."""

    chosen = Signal(int)
    activated = Signal(int)

    HEIGHT = 62

    def __init__(self, asset: Asset, parent: QWidget | None = None):
        super().__init__(parent)
        self.asset = asset
        self.store_id = asset.store_id
        self.setObjectName("AssetPickRow")
        self.setProperty("checked", "false")
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 18, 0)
        layout.setSpacing(12)
        logo = QLabel()
        logo.setFixedSize(40, 40)
        logo.setPixmap(asset_picture(asset, 40))
        layout.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addStretch()
        self.name_label = ElidedLabel(asset.name)
        self.name_label.setObjectName("LinkCreatorName")
        names.addWidget(self.name_label)
        self.handle_label = ElidedLabel(asset.handle)
        self.handle_label.setObjectName("LinkCreatorHandle")
        names.addWidget(self.handle_label)
        names.addStretch()
        layout.addLayout(names, stretch=1)
        kind = QHBoxLayout()
        kind.setSpacing(6)
        if asset.platform in ASSET_PLATFORMS:
            platform = QLabel()
            platform.setFixedSize(18, 18)
            platform.setPixmap(platform_logo(asset.platform, 18))
            kind.addWidget(platform)
        self.kind_label = QLabel(platform_label(asset))
        self.kind_label.setObjectName("LinkCreatorPlatform")
        self.kind_label.setFixedWidth(150)
        kind.addWidget(self.kind_label)
        layout.addLayout(kind)
        count = len(asset.creators)
        self.count_label = QLabel(f"{count} linked")
        self.count_label.setObjectName("AssetPickCount")
        self.count_label.setFixedWidth(104)   # v1.41.0: room for "Already linked" (same width on every row)
        self.count_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.count_label)

        self.linked = False

    def set_linked(self, linked: bool) -> None:
        """v1.41.0: the target creator(s) are already linked to this asset -> greyed out, "Already linked", can't be
        chosen (click / double-click do nothing)."""
        self.linked = bool(linked)
        self.setEnabled(not self.linked)
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor if self.linked else Qt.CursorShape.PointingHandCursor))
        self.count_label.setText("Already linked" if self.linked else f"{len(self.asset.creators)} linked")
        self.setToolTip("This creator is already linked to this asset" if self.linked else "")
        for widget in (self, self.count_label):
            widget.setProperty("linked", "true" if self.linked else "false")
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        effect = None
        if self.linked:
            from PySide6.QtWidgets import QGraphicsOpacityEffect

            effect = QGraphicsOpacityEffect(self)
            effect.setOpacity(0.5)
        self.setGraphicsEffect(effect)

    def set_checked(self, checked: bool) -> None:
        value = "true" if checked and not self.linked else "false"
        if self.property("checked") != value:
            self.setProperty("checked", value)
            self.style().unpolish(self)
            self.style().polish(self)

    def mouseReleaseEvent(self, event) -> None:
        if self.linked:
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.chosen.emit(self.store_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self.linked:
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.store_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


def _handle_key(handle) -> str:
    return str(handle or "").strip().lstrip("@").strip().lower()


def already_linked(asset: Asset, handles) -> bool:
    """v1.41.0: every one of ``handles`` (the creators being linked) is already linked to ``asset`` (any case / @)."""
    keys = {_handle_key(h) for h in handles or () if _handle_key(h)}
    return bool(keys) and keys <= {_handle_key(h) for h in asset.creators}


class AssetPickerDialog(QDialog):
    """Choose one saved asset (My Assets) to link `count` creators to. `records` = library_store AssetRecords.
    v1.41.0: ``handles`` = the creators being linked; an asset they are all already linked to is greyed out with
    "Already linked" and can't be chosen."""

    def __init__(self, records, count: int, parent: QWidget | None = None, handles=()):
        super().__init__(parent)
        from app.services.asset_import import asset_from_record

        self.assets = [asset_from_record(record) for record in reversed(list(records))]  # newest first
        self.count = count
        self.handles = tuple(handles or ())
        self._chosen: int | None = None
        self.rows: dict[int, AssetPickRow] = {}
        self.setObjectName("LinkCreatorsDialog")
        self.setModal(True)
        self.setWindowTitle("Link to Asset - Creator Manager Pro")
        self.setMinimumSize(620, 480)
        self.resize(760, 640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 20)
        outer.setSpacing(12)
        title = QLabel("Link to Asset")
        title.setObjectName("LinkCreatorsTitle")
        outer.addWidget(title)
        noun = "creator" if count == 1 else "creators"
        self.subtitle = QLabel(f"Choose the saved asset to link {count} {noun} to. Creators already linked are skipped.")
        self.subtitle.setObjectName("AssetPickSubtitle")
        self.subtitle.setWordWrap(True)
        outer.addWidget(self.subtitle)
        self.search = QLineEdit()
        self.search.setObjectName("LinkCreatorSearch")
        self.search.setPlaceholderText("Search assets")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(44)
        search_icon = IconLabel("search", 18, "#55554E", self.search)
        search_icon.move(16, 13)
        self.search.textChanged.connect(self.apply_search)
        outer.addWidget(self.search)
        table = QFrame()
        table.setObjectName("LinkCreatorsTable")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("LinkCreatorsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        host.setObjectName("LinkCreatorsHost")
        self.list_layout = QVBoxLayout(host)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        for asset in self.assets:
            row = AssetPickRow(asset)
            row.set_linked(already_linked(asset, self.handles))
            row.chosen.connect(self.choose)
            row.activated.connect(self._activate)
            self.rows[asset.store_id] = row
            self.list_layout.addWidget(row)
        self.empty = QLabel("No saved assets yet. Add one on My Assets first."
                            if not self.assets else "No assets match this search.")
        self.empty.setObjectName("LinkCreatorsEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(110)
        self.list_layout.addWidget(self.empty)
        self.list_layout.addStretch()
        self.scroll.setWidget(host)
        tl.addWidget(self.scroll)
        outer.addWidget(table, stretch=1)
        footer = QHBoxLayout()
        footer.setSpacing(14)
        footer.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("LinkCancelButton")
        self.cancel_button.setFixedSize(124, 46)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        self.link_button = QPushButton("  Link to Asset")
        self.link_button.setObjectName("LinkSelectedButton")
        self.link_button.setIcon(icon("link", "#111111", 18))
        self.link_button.setFixedHeight(46)
        self.link_button.setMinimumWidth(190)
        self.link_button.setAutoDefault(False)
        self.link_button.clicked.connect(self.accept)
        footer.addWidget(self.link_button)
        outer.addLayout(footer)
        self.apply_search()

    def visible_ids(self) -> list[int]:
        return [sid for sid, row in self.rows.items() if not row.isHidden()]

    def apply_search(self, *_args) -> None:
        query = self.search.text().strip().lower().lstrip("@")
        shown = 0
        for row in self.rows.values():
            a = row.asset
            show = not query or any(query in v.lower().lstrip("@") for v in (a.name, a.handle, a.platform))
            row.setVisible(show)
            shown += show
        self.empty.setVisible(shown == 0)
        self._refresh()

    def linked_ids(self) -> list[int]:
        return [sid for sid, row in self.rows.items() if row.linked]

    def choose(self, store_id: int) -> None:
        row = self.rows.get(store_id)
        self._chosen = store_id if row is not None and not row.linked else None
        self._refresh()

    def _activate(self, store_id: int) -> None:
        self.choose(store_id)
        self.accept()

    def chosen_id(self) -> int | None:
        return self._chosen

    def _refresh(self) -> None:
        for sid, row in self.rows.items():
            row.set_checked(sid == self._chosen)
        self.link_button.setEnabled(self._chosen is not None)

    def accept(self) -> None:
        if self._chosen is not None and not self.rows[self._chosen].linked:
            super().accept()


# --------------------------------------------------------------------------- Edit Asset picker (v1.14.0)

def picker_followers(value) -> str:
    text = followers_text(value)
    return "—" if text == "—" else f"{text} followers"


class PickerRow(QFrame):
    """Edit Asset > Linked Creators row: avatar, name + @handle, 'N followers', lime checkbox on the right."""

    toggled = Signal(str)

    HEIGHT = 56

    def __init__(self, key: str, name: str, handle: str, followers, photo: str = "", palette: int = 0,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("PickerRow")
        self.setProperty("checked", "false")
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(12)
        avatar = QLabel()
        avatar.setObjectName("PickerAvatar")
        avatar.setFixedSize(38, 38)
        pixmap, self.has_photo = avatar_pixmap(name, photo, 38, palette)
        avatar.setPixmap(pixmap)
        layout.addWidget(avatar)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addStretch()
        self.name_label = ElidedLabel(name)
        self.name_label.setObjectName("PickerName")
        names.addWidget(self.name_label)
        self.handle_label = ElidedLabel(handle)
        self.handle_label.setObjectName("PickerHandle")
        names.addWidget(self.handle_label)
        names.addStretch()
        layout.addLayout(names, stretch=1)
        self.followers_label = QLabel(picker_followers(followers))
        self.followers_label.setObjectName("PickerFollowers")
        self.followers_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.followers_label)
        self.check = SelectCheck()
        self.check.setToolTip("Link / unlink this creator")
        self.check.clicked.connect(lambda _c=False: self.toggled.emit(self.key))
        layout.addWidget(self.check)

    def set_checked(self, checked: bool) -> None:
        self.check.setChecked(checked)
        value = "true" if checked else "false"
        if self.property("checked") != value:
            self.setProperty("checked", value)
            self.style().unpolish(self)
            self.style().polish(self)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.toggled.emit(self.key)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class LinkedCreatorsPicker(QWidget):
    """Edit Asset > Linked Creators: "Search creators..." (name or @handle), live "N selected", scrollable rows.

    Rows = saved creators (creator_store) plus any handle already linked to the asset that is not a saved creator
    (initials, followers "—"). `load(handles)` checks the linked ones; selections survive search changes.
    `handles()` = checked handles: the asset's existing order first, then newly checked rows in list order.
    """

    changed = Signal(int)

    def __init__(self, creators: list | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("LinkedCreatorsPicker")
        self.creators = list(creators or [])
        self.entries: list[dict] = []
        self.rows: dict[str, PickerRow] = {}
        self.selected: set[str] = set()
        self.initial: list[str] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("Linked Creators")
        title.setObjectName("PickerTitle")
        head.addWidget(title)
        head.addStretch()
        self.count_label = QLabel("0 selected")
        self.count_label.setObjectName("PickerCount")
        head.addWidget(self.count_label)
        layout.addLayout(head)
        self.search = QLineEdit()
        self.search.setObjectName("PickerSearch")
        self.search.setPlaceholderText("Search creators...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        search_icon = IconLabel("search", 16, "#55554E", self.search)
        search_icon.move(12, 10)
        self.search.textChanged.connect(self.apply_search)
        layout.addWidget(self.search)
        frame = QFrame()
        frame.setObjectName("PickerList")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(1, 1, 1, 1)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("PickerScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(PickerRow.HEIGHT * 3 + 2)
        host = QWidget()
        host.setObjectName("PickerHost")
        self.list_layout = QVBoxLayout(host)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        self.empty = QLabel("No saved creators yet.")
        self.empty.setObjectName("PickerEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(PickerRow.HEIGHT)
        self.list_layout.addWidget(self.empty)
        self.list_layout.addStretch()
        self.scroll.setWidget(host)
        fl.addWidget(self.scroll)
        layout.addWidget(frame)
        for creator in self.creators:
            self._add_entry(creator_name(creator), creator_handle(creator), creator.followers,
                            getattr(creator, "photo_path", ""), int(getattr(creator, "avatar", 0) or 0))
        self._refresh()

    def _add_entry(self, name: str, handle: str, followers, photo: str = "", palette: int = 0) -> str:
        key = handle_key(handle) or f"row{len(self.entries)}"
        if key in self.rows:
            return key
        self.entries.append({"key": key, "name": name, "handle": handle})
        row = PickerRow(key, name, handle, followers, photo, palette)
        row.toggled.connect(self.toggle)
        self.rows[key] = row
        self.list_layout.insertWidget(self.list_layout.count() - 2, row)
        return key

    def load(self, handles) -> None:
        self.initial = []
        for handle in handles:
            text = "@" + str(handle).strip().lstrip("@").strip()
            key = handle_key(text)
            if not key:
                continue
            if key not in self.rows:  # linked earlier but not a saved creator: keep it visible (and unlinkable)
                self._add_entry(text.lstrip("@"), text, "")
            if key not in self.initial:
                self.initial.append(key)
        self.selected = set(self.initial)
        self.apply_search()

    def apply_search(self, *_args) -> None:
        query = self.search.text().strip().lower()
        bare = query.lstrip("@")
        visible = 0
        for entry in self.entries:
            show = not query or bare in entry["name"].lower() or bare in entry["handle"].lower().lstrip("@")
            self.rows[entry["key"]].setVisible(show)
            visible += show
        self.empty.setText("No saved creators yet." if not self.entries else "No creators match this search.")
        self.empty.setVisible(visible == 0)
        self._refresh()

    def visible_keys(self) -> list[str]:
        return [e["key"] for e in self.entries if not self.rows[e["key"]].isHidden()]

    def toggle(self, key: str) -> None:
        if key in self.rows:
            self.selected ^= {key}
            self._refresh()

    def _refresh(self) -> None:
        for key, row in self.rows.items():
            row.set_checked(key in self.selected)
        self.count_label.setText(f"{len(self.selected)} selected")
        self.changed.emit(len(self.selected))

    def handles(self) -> tuple[str, ...]:
        by_key = {e["key"]: e["handle"] for e in self.entries}
        order = [k for k in self.initial if k in self.selected]
        order += [e["key"] for e in self.entries if e["key"] in self.selected and e["key"] not in order]
        return tuple(by_key[k] for k in order)
