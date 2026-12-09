"""Link Creators dialog for My Assets (v1.13.0, owner's mockup).

Header: asset logo + "Link to <asset name>". Search ("Search name or @handle") + "All platforms" filter. Scrollable list
of every saved creator (creator_store): checkbox, round photo (initials when missing), name + @handle, platform logo +
name, right-aligned followers. Checked rows get a light lime highlight; the header checkbox selects / unselects every
visible eligible row. Creators already linked to the asset show "Linked" and can't be checked (no duplicate links).
Selection survives search / filter changes. Footer: "N selected", Cancel, "Link Selected (N)" (disabled at 0).
`selected_handles()` returns the checked creators' @handles in list order; the page saves them in one go.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCursor, QFont
from PySide6.QtWidgets import (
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
from app.resources.icons import icon
from app.widgets.assets import SelectCheck, asset_picture, avatar_pixmap, platform_logo
from app.widgets.common import ElidedLabel, IconLabel

ALL_PLATFORMS = "All platforms"


def handle_key(handle: str) -> str:
    return (handle or "").strip().lstrip("@").strip().lower()


def creator_handle(creator) -> str:
    name = (creator.username or "").strip().lstrip("@").strip()
    return f"@{name}" if name else ""


def creator_name(creator) -> str:
    return (getattr(creator, "display_name", "") or "").strip() or creator_handle(creator).lstrip("@") or "Unnamed"


def followers_text(value) -> str:
    text = str(value or "").strip()
    if not text:
        return "—"
    digits = text.replace(",", "")
    return format_count(int(digits)) if digits.isdigit() else text


class CreatorLinkRow(QFrame):
    """One creator row. Click anywhere (or the checkbox) to toggle; linked rows are read-only."""

    toggled = Signal(str)  # creator key

    HEIGHT = 66

    def __init__(self, key: str, creator, linked: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self.creator = creator
        self.linked = linked
        self.setObjectName("LinkCreatorRow")
        self.setProperty("checked", "false")
        self.setProperty("linked", "true" if linked else "false")
        self.setFixedHeight(self.HEIGHT)
        if not linked:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 18, 0)
        layout.setSpacing(14)
        self.check = SelectCheck()
        self.check.setToolTip("Select creator")
        self.check.clicked.connect(lambda _c=False: self.toggled.emit(self.key))
        holder = QWidget()
        holder.setFixedWidth(SelectCheck.SIZE)
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.check)
        self.check.setVisible(not linked)
        layout.addWidget(holder)
        photo = QLabel()
        photo.setObjectName("LinkCreatorPhoto")
        photo.setFixedSize(44, 44)
        pixmap, self.has_photo = avatar_pixmap(creator_name(creator), getattr(creator, "photo_path", ""), 44,
                                               int(getattr(creator, "avatar", 0) or 0))
        photo.setPixmap(pixmap)
        layout.addWidget(photo)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addStretch()
        self.name_label = ElidedLabel(creator_name(creator))
        self.name_label.setObjectName("LinkCreatorName")
        name_line = QHBoxLayout()
        name_line.setContentsMargins(0, 0, 0, 0)
        name_line.setSpacing(8)
        name_line.addWidget(self.name_label, stretch=0)
        if linked:  # already linked to this asset: read-only, no duplicate link
            self.linked_badge = QLabel("Linked")
            self.linked_badge.setObjectName("LinkedBadge")
            self.linked_badge.setFixedHeight(20)
            self.linked_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name_line.addWidget(self.linked_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        name_line.addStretch(1)
        names.addLayout(name_line)
        self.handle_label = ElidedLabel(creator_handle(creator))
        self.handle_label.setObjectName("LinkCreatorHandle")
        names.addWidget(self.handle_label)
        names.addStretch()
        name_box = QWidget()
        name_box.setLayout(names)
        name_box.setMinimumWidth(120)
        layout.addWidget(name_box, stretch=5)
        platform = QWidget()
        pl = QHBoxLayout(platform)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        logo = QLabel()
        logo.setFixedSize(22, 22)
        logo.setPixmap(platform_logo(creator.platform if creator.platform in ASSET_PLATFORMS else "TikTok", 22))
        pl.addWidget(logo)
        self.platform_label = QLabel(creator.platform or "—")
        self.platform_label.setObjectName("LinkCreatorPlatform")
        pl.addWidget(self.platform_label)
        pl.addStretch()
        platform.setFixedWidth(150)
        layout.addWidget(platform)
        self.followers_label = QLabel(followers_text(creator.followers))
        self.followers_label.setObjectName("LinkCreatorFollowers")
        self.followers_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.followers_label.setFixedWidth(84)
        layout.addWidget(self.followers_label)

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
        if event.button() == Qt.MouseButton.LeftButton and not self.linked and self.rect().contains(event.position().toPoint()):
            self.toggled.emit(self.key)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class LinkCreatorsDialog(QDialog):
    def __init__(self, asset: Asset, creators: list, parent: QWidget | None = None):
        super().__init__(parent)
        from app.pages.creator_dialog import CreatorComboBox

        self.asset = asset
        self.creators = list(creators)
        linked = {handle_key(h) for h in asset.creators}
        self.entries: list[tuple[str, object, bool]] = []
        for index, creator in enumerate(self.creators):
            key = f"{creator.id}" if getattr(creator, "id", None) is not None else f"i{index}"
            self.entries.append((key, creator, handle_key(creator.username) in linked))
        self.selected: set[str] = set()
        self.rows: dict[str, CreatorLinkRow] = {}
        self.setObjectName("LinkCreatorsDialog")
        self.setModal(True)
        self.setWindowTitle("Link Creators - Creator Manager Pro")
        self.setMinimumSize(700, 560)
        self.resize(900, 760)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 26, 32, 24)
        outer.setSpacing(16)
        top = QHBoxLayout()
        title = QLabel("Link Creators")
        title.setObjectName("LinkCreatorsTitle")
        top.addWidget(title)
        top.addStretch()
        close = QToolButton()
        close.setObjectName("LinkCreatorsClose")
        close.setIcon(icon("close", "#171717", 22))
        close.setIconSize(QSize(22, 22))
        close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close.clicked.connect(self.reject)
        top.addWidget(close, alignment=Qt.AlignmentFlag.AlignTop)
        outer.addLayout(top)

        target = QHBoxLayout()
        target.setSpacing(14)
        logo = QLabel()
        logo.setObjectName("LinkTargetLogo")
        logo.setFixedSize(52, 52)
        logo.setPixmap(asset_picture(asset, 52))
        target.addWidget(logo)
        self.target_label = QLabel()
        self.target_label.setObjectName("LinkTargetText")
        self.target_label.setTextFormat(Qt.TextFormat.RichText)
        name = (asset.name or "").replace("&", "&amp;").replace("<", "&lt;")
        self.target_label.setText(f"Link to <b>{name}</b>")
        target.addWidget(self.target_label, stretch=1)
        outer.addLayout(target)

        tools = QHBoxLayout()
        tools.setSpacing(16)
        self.search = QLineEdit()
        self.search.setObjectName("LinkCreatorSearch")
        self.search.setPlaceholderText("Search name or @handle")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(48)
        search_icon = IconLabel("search", 20, "#55554E", self.search)
        search_icon.move(16, 14)
        self.search.textChanged.connect(self.apply_filters)
        tools.addWidget(self.search, stretch=2)
        self.platform = CreatorComboBox()
        self.platform.setObjectName("LinkPlatformFilter")
        self.platform.addItems([ALL_PLATFORMS, *ASSET_PLATFORMS])
        self.platform.setFixedHeight(48)
        self.platform.setMinimumWidth(200)
        self.platform.currentTextChanged.connect(self.apply_filters)
        tools.addWidget(self.platform, stretch=1)
        outer.addLayout(tools)

        table = QFrame()
        table.setObjectName("LinkCreatorsTable")
        table_layout = QVBoxLayout(table)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        head = QFrame()
        head.setObjectName("LinkCreatorsHeader")
        head.setFixedHeight(52)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 0, 26, 0)
        hl.setSpacing(14)
        self.header_check = SelectCheck()
        self.header_check.setObjectName("LinkHeaderCheck")
        self.header_check.setToolTip("Select / unselect all visible creators")
        self.header_check.clicked.connect(self.toggle_visible)
        hl.addWidget(self.header_check)
        spacer = QWidget()
        spacer.setFixedWidth(44)
        hl.addWidget(spacer)
        for text, width, stretch, align in (("Creator", 0, 5, Qt.AlignmentFlag.AlignLeft),
                                            ("Platform", 150, 0, Qt.AlignmentFlag.AlignLeft),
                                            ("Followers", 84, 0, Qt.AlignmentFlag.AlignRight)):
            label = QLabel(text)
            label.setObjectName("LinkCreatorsHead")
            label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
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
        for key, creator, is_linked in self.entries:
            row = CreatorLinkRow(key, creator, is_linked)
            row.toggled.connect(self.toggle)
            self.rows[key] = row
            self.list_layout.addWidget(row)
        self.empty = QLabel("No saved creators yet. Add creators on the Creators page first."
                            if not self.entries else "No creators match this search.")
        self.empty.setObjectName("LinkCreatorsEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(120)
        self.list_layout.addWidget(self.empty)
        self.list_layout.addStretch()
        self.scroll.setWidget(host)
        table_layout.addWidget(self.scroll, stretch=1)
        outer.addWidget(table, stretch=1)

        footer = QHBoxLayout()
        footer.setSpacing(16)
        self.count_label = QLabel()
        self.count_label.setObjectName("LinkSelectedCount")
        footer.addWidget(self.count_label, stretch=1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("LinkCancelButton")
        self.cancel_button.setFixedSize(144, 52)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        self.link_button = QPushButton()
        self.link_button.setObjectName("LinkSelectedButton")
        self.link_button.setFixedHeight(52)
        self.link_button.setMinimumWidth(250)
        self.link_button.setAutoDefault(False)
        self.link_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.link_button.clicked.connect(self.accept)
        footer.addWidget(self.link_button)
        outer.addLayout(footer)
        self.apply_filters()

    # ----- filtering
    def _matches(self, creator) -> bool:
        platform = self.platform.currentText()
        if platform != ALL_PLATFORMS and creator.platform != platform:
            return False
        query = self.search.text().strip().lower()
        if not query:
            return True
        name = creator_name(creator).lower()
        handle = creator_handle(creator).lower()
        return query in name or query.lstrip("@") in handle.lstrip("@") or query in handle

    def visible_keys(self) -> list[str]:
        return [key for key, creator, _l in self.entries if self._matches(creator)]

    def eligible_visible(self) -> list[str]:
        return [key for key in self.visible_keys() if not self.rows[key].linked]

    def apply_filters(self, *_args) -> None:
        visible = set(self.visible_keys())
        for key, row in self.rows.items():
            row.setVisible(key in visible)
        self.empty.setVisible(not visible)
        self._refresh()

    # ----- selection
    def toggle(self, key: str) -> None:
        row = self.rows.get(key)
        if row is None or row.linked:
            return
        self.selected ^= {key}
        self._refresh()

    def set_selected(self, keys) -> None:
        self.selected = {k for k in keys if k in self.rows and not self.rows[k].linked}
        self._refresh()

    def toggle_visible(self) -> None:
        eligible = self.eligible_visible()
        if eligible and all(k in self.selected for k in eligible):
            self.selected -= set(eligible)
        else:
            self.selected |= set(eligible)
        self._refresh()

    def _refresh(self) -> None:
        for key, row in self.rows.items():
            row.set_checked(key in self.selected)
        eligible = self.eligible_visible()
        self.header_check.setChecked(bool(eligible) and all(k in self.selected for k in eligible))
        self.header_check.setEnabled(bool(eligible))
        count = len(self.selected)
        self.count_label.setText(f"{count} selected")
        self.link_button.setText(f"Link Selected ({count})")
        self.link_button.setEnabled(count > 0)

    def selected_creators(self) -> list:
        return [creator for key, creator, _l in self.entries if key in self.selected]

    def selected_handles(self) -> list[str]:
        return [creator_handle(c) for c in self.selected_creators()]

    def accept(self) -> None:
        if self.selected:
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
