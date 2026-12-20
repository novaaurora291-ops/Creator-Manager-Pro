"""Small UI pieces for real downloads (v1.44.0): asset chooser, action toast (Undo), file drag-out.

All styling lives in ``app/styles/theme.qss`` (block "Downloads, captions, drag-out (v1.44.0)").
"""

from __future__ import annotations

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
    """"Which asset?" for a creator linked to several assets. The choice is remembered per creator."""

    def __init__(self, handle: str, names: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AssetChooserDialog")
        self.setWindowTitle("Choose asset folder")
        self.setModal(True)
        self.names = list(names)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        title = QLabel("Save downloads under which asset?")
        title.setObjectName("AssetChooserTitle")
        layout.addWidget(title)
        hint = QLabel(f"{handle} is linked to {len(names)} assets. CMP remembers your choice for this creator.")
        hint.setObjectName("AssetChooserHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.group = QButtonGroup(self)
        self.options: list[QRadioButton] = []
        for index, name in enumerate(self.names):
            option = QRadioButton(name)
            option.setObjectName("AssetChooserOption")
            option.setChecked(index == 0)
            self.group.addButton(option, index)
            self.options.append(option)
            layout.addWidget(option)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.clicked.connect(self.reject)
        self.ok_button = QPushButton("Save here")
        self.ok_button.setObjectName("PrimaryButton")
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok_button)
        layout.addSpacing(4)
        layout.addLayout(buttons)
        self.setMinimumWidth(380)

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
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(path) for path in paths])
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
