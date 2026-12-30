"""v1.65.6 "Review new music" (card strip Review / card menu): listen to the new file and the kept original, then
keep the new music or put the original back. CMP's own message card (``cmp_message.CmpMessageDialog``); the Play
buttons open the file in the PC's player and keep the card open. (A timeline editor comes later - mock_m3.)"""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QWidget

from app.widgets.cmp_message import INFO, CmpMessageDialog

SB = QMessageBox.StandardButton
KEEP, RESTORE = "keep", "restore"


class MusicReviewDialog(CmpMessageDialog):
    def __init__(self, parent: QWidget | None, path: str, original: str, note: str = "", opener=None):
        lines = ["CMP put new music into this video" + (f" ({note})." if note else ".")]
        lines.append("The original is kept in the Originals folder." if original else "No original copy was kept.")
        buttons = SB.Apply | SB.Ok | (SB.Open | SB.Reset if original else SB.NoButton)
        super().__init__(parent, INFO, "Review new music", "\n".join(lines), buttons=buttons, default=SB.Ok)
        self.path, self.original = path, original
        self.opener = opener or (lambda file: QDesktopServices.openUrl(QUrl.fromLocalFile(file)))
        self.opened: list[str] = []
        labels = {SB.Apply: "Play new", SB.Open: "Play original", SB.Reset: "Restore original", SB.Ok: "Keep new music"}
        for standard, label in labels.items():
            button = self.button_widgets.get(standard)
            if button is not None:
                button.setText(label)
        for standard, file in ((SB.Apply, path), (SB.Open, original)):
            button = self.button_widgets.get(standard)
            if button is not None:
                button.clicked.disconnect()
                button.clicked.connect(lambda _checked=False, f=file: self._play(f))
        self.escape_button = SB.Cancel

    def _play(self, file: str) -> None:
        self.opened.append(file)
        self.opener(file)

    def choice(self) -> str:
        """exec() -> "keep" | "restore" | "" (closed)."""
        button = self.exec()
        return {SB.Ok: KEEP, SB.Reset: RESTORE}.get(button, "")
