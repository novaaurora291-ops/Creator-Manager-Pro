"""Small UI pieces for real downloads (v1.44.0): asset chooser, action toast (Undo), file drag-out.

All styling lives in ``app/styles/theme.qss`` (block "Downloads, captions, drag-out (v1.44.0)").
"""

from __future__ import annotations

import os

from PySide6.QtCore import QMimeData, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDrag, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

TOAST_ACTION_MS = 7000


class AssetChooserDialog(QDialog):
    """"Which asset?" for a creator linked to several assets. The choice is remembered per creator.
    v1.59.2 (owner: no basic popups): the CMP card style of ``cmp_message`` - frameless rounded card, lime folder
    badge, each asset a selectable tile, Cancel / Save here."""

    def __init__(self, handle: str, names: list[str], parent: QWidget | None = None):
        from PySide6.QtGui import QColor, QCursor
        from PySide6.QtWidgets import QGraphicsDropShadowEffect, QToolButton

        from app.resources.icons import icon, pixmap

        super().__init__(parent)
        self.setObjectName("AssetChooserDialog")
        self.setWindowTitle("Choose asset folder - Creator Manager Pro")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.names = list(names)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 30)
        card = QFrame()
        card.setObjectName("CmpMsgCard")
        card.setFixedWidth(440)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(42)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 60))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(14)
        badge = QLabel()
        badge.setObjectName("CmpMsgBadge")
        badge.setProperty("tone", "lime")
        badge.setFixedSize(46, 46)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(pixmap("folder", "#171717", 22))
        head.addWidget(badge, alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(5)
        title = QLabel("Save downloads under which asset?")
        title.setObjectName("AssetChooserTitle")
        title.setWordWrap(True)
        texts.addWidget(title)
        hint = QLabel(f"{handle} is linked to {len(names)} assets. CMP remembers your choice for this creator.")
        hint.setObjectName("AssetChooserHint")
        hint.setWordWrap(True)
        texts.addWidget(hint)
        head.addLayout(texts, stretch=1)
        close = QToolButton()
        close.setObjectName("CmpMsgClose")
        close.setIcon(icon("close", "#6B6B63", 16))
        close.setFixedSize(30, 30)
        close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close.clicked.connect(self.reject)
        head.addWidget(close, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(head)
        self.group = QButtonGroup(self)
        self.options: list[QRadioButton] = []
        for index, name in enumerate(self.names):
            option = QRadioButton(name)
            option.setObjectName("AssetChooserOption")
            option.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            option.setChecked(index == 0)
            self.group.addButton(option, index)
            self.options.append(option)
            layout.addWidget(option)
        # v1.59.3 (owner): show where the download goes - <Master>\<Asset>\<Creator>\ for the picked asset
        self.handle = handle
        self.path_label = QLabel("")
        self.path_label.setObjectName("AssetChooserPath")
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.path_label)
        self.group.idToggled.connect(lambda _id, on: self._show_path() if on else None)
        self._show_path()
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("CmpMsgSecondary")
        cancel.clicked.connect(self.reject)
        self.ok_button = QPushButton("Save here")
        self.ok_button.setObjectName("CmpMsgPrimary")
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        for button in (cancel, self.ok_button):
            button.setFixedHeight(40)
            button.setMinimumWidth(96)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            buttons.addWidget(button)
        layout.addSpacing(2)
        layout.addLayout(buttons)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        self.adjustSize()
        host = self.parentWidget().window() if self.parentWidget() is not None else None
        if host is not None and host.isVisible():
            area = host.frameGeometry()
            self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)

    def target_folder(self) -> str:
        from app.services import download_paths, download_settings

        try:
            return str(download_paths.creator_folder(download_settings.master_folder(), self.choice(), self.handle,
                                                     download_settings.folder_structure()))
        except Exception:  # noqa: BLE001
            return ""

    def _show_path(self) -> None:
        folder = self.target_folder()
        self.path_label.setText(f"Saves to:  {folder}\\" if folder else "")

    def choice(self) -> str:
        index = self.group.checkedId()
        return self.names[index] if 0 <= index < len(self.names) else ""

    @classmethod
    def ask(cls, parent: QWidget | None, handle: str, names: list[str]) -> str | None:
        dialog = cls(handle, names, parent)
        return dialog.choice() if dialog.exec() == QDialog.DialogCode.Accepted else None


class ActionToast(QFrame):
    """A floating message with one action button ("Undo"); hides itself after ~7 s."""

    actionClicked = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("ActionToast")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 8, 8)
        layout.setSpacing(10)
        self.label = QLabel()
        self.label.setObjectName("ActionToastText")
        layout.addWidget(self.label, stretch=1)
        self.button = QPushButton("Undo")
        self.button.setObjectName("ActionToastButton")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._clicked)
        layout.addWidget(self.button)
        self._callback = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, action: str = "", callback=None, ms: int = TOAST_ACTION_MS) -> None:
        self.label.setText(text)
        self.button.setText(action or "")
        self.button.setVisible(bool(action and callback))
        self._callback = callback
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            width = min(max(self.sizeHint().width(), 280), max(280, parent.width() - 40))
            self.resize(width, self.sizeHint().height())
            self.move(QPoint((parent.width() - width) // 2, max(10, parent.height() - self.height() - 24)))
        self.show()
        self.raise_()
        self._timer.start(ms)

    def _clicked(self) -> None:
        callback, self._callback = self._callback, None
        self.hide()
        self.actionClicked.emit()
        if callback is not None:
            callback()


_LIVE_DRAGS: list = []          # v1.59.1 finished drags kept alive a while (see start_file_drag)
DRAG_KEEP_MS = 60_000


def start_file_drag(source: QWidget, paths: list[str], pixmap: QPixmap | None = None) -> Qt.DropAction:
    """Drag local files out of CMP (browser upload box, Explorer ...). COPY only - the file stays where it is.

    v1.59.1 (owner: a drop on Facebook's upload box showed nothing): the drag carries ONLY the files, exactly like an
    Explorer drag (no extra plain-text copy of the paths, which a web page could take instead of the files), and the
    drag data stays alive for a minute after the drop - a browser may read the dropped data after the drop call
    returned."""
    from app.services import download_paths

    download_paths.note_drag(paths)       # v1.60.0: a dropped file is not moved to Uploaded\\ while still uploading
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(os.path.normpath(path)) for path in paths])   # Clipro build_mime
    drag = QDrag(source)
    drag.setMimeData(mime)
    if pixmap is not None and not pixmap.isNull():
        drag.setPixmap(pixmap)
        size = pixmap.deviceIndependentSize()
        drag.setHotSpot(QPoint(int(size.width()) // 2, int(size.height()) // 2))
    action = drag.exec(Qt.DropAction.CopyAction, Qt.DropAction.CopyAction)
    _LIVE_DRAGS.append((drag, mime))
    QTimer.singleShot(DRAG_KEEP_MS, lambda item=(drag, mime): item in _LIVE_DRAGS and _LIVE_DRAGS.remove(item))
    return action
