"""v1.59.2 (owner: "every basic popup should look good, like the new Mark as Uploaded one"): CMP-styled message
boxes for the whole app.

``install()`` (main.py, right after the QApplication) replaces the four static ``QMessageBox`` helpers -
``question`` / ``information`` / ``warning`` / ``critical`` - with ``CmpMessageDialog``, so every existing call keeps
its code, its return value (a ``QMessageBox.StandardButton``) and its tests (which patch ``QMessageBox.question``),
and shows the same frameless rounded card as ``drag_confirm.MarkUploadedDialog``:

* a coloured badge per kind (question = lime, information = lime, warning = amber, critical / delete = red);
* the title, the message (long text scrolls), and the buttons right-aligned: the confirm button names the action from
  the title ("Delete", "Reset", "Download" ...) instead of a bare "Yes", destructive actions are red;
* Enter = the default button, Esc = No / Cancel / Close.

Styling: theme.qss ``CmpMsg*`` object names.
"""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from app.resources.icons import icon, pixmap

SB = QMessageBox.StandardButton

QUESTION, INFO, WARNING, CRITICAL = "question", "information", "warning", "critical"
_BADGE = {QUESTION: ("circle-help", "#171717"), INFO: ("info", "#171717"), WARNING: ("alert-triangle", "#8A5A00"),
          CRITICAL: ("x-circle", "#C64D4D")}
_DESTRUCTIVE = re.compile(r"\b(delete|remove|unlink|discard|clear|reset|overwrite)\b", re.I)
_VERBS = ("Delete", "Remove", "Reset", "Download", "Discard", "Clear", "Overwrite", "Replace", "Unlink", "Import",
          "Continue", "Save", "Send", "Stop", "Restart", "Mark")
_NEGATIVE = (SB.No, SB.Cancel, SB.Close, SB.Abort, SB.NoToAll, SB.Ignore, SB.Discard)
_TEXT = {SB.Ok: "OK", SB.Cancel: "Cancel", SB.Yes: "Yes", SB.No: "No", SB.Close: "Close", SB.Save: "Save",
         SB.Discard: "Discard", SB.Apply: "Apply", SB.Retry: "Retry", SB.Ignore: "Ignore", SB.Abort: "Abort",
         SB.YesToAll: "Yes to all", SB.NoToAll: "No to all", SB.Open: "Open", SB.Reset: "Reset",
         SB.RestoreDefaults: "Restore defaults", SB.Help: "Help", SB.SaveAll: "Save all"}
_ORDER = (SB.Help, SB.Reset, SB.RestoreDefaults, SB.Ignore, SB.Abort, SB.Discard, SB.NoToAll, SB.No, SB.Cancel,
          SB.Close, SB.Retry, SB.Apply, SB.Open, SB.SaveAll, SB.Save, SB.YesToAll, SB.Yes, SB.Ok)


def _buttons(flags) -> list:
    value = int(flags.value) if hasattr(flags, "value") else int(flags)
    return [button for button in _ORDER if value & int(button.value)]


def action_word(title: str) -> str:
    """The verb a confirm button shows ("Delete Assets (3)" -> "Delete"); "" when the title names none."""
    first = (title or "").strip().split(" ")[0].rstrip("?:").capitalize()
    return first if first in _VERBS else ""


def is_destructive(title: str, text: str = "") -> bool:
    return bool(_DESTRUCTIVE.search(title or "")) or bool(_DESTRUCTIVE.match((text or "").strip()))


class CmpMessageDialog(QDialog):
    """``exec()`` -> the clicked ``QMessageBox.StandardButton`` (Esc = the negative / only button)."""

    def __init__(self, parent: QWidget | None, kind: str, title: str, text: str, buttons=SB.Ok, default=SB.NoButton):
        super().__init__(parent)
        self.kind = kind if kind in _BADGE else INFO
        self.result_button = SB.NoButton
        self.setObjectName("CmpMsgDialog")
        self.setWindowTitle(f"{title} - Creator Manager Pro" if title else "Creator Manager Pro")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        destructive = self.kind == QUESTION and is_destructive(title, text)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 30)
        self.card = QFrame()
        self.card.setObjectName("CmpMsgCard")
        self.card.setMinimumWidth(400)
        self.card.setMaximumWidth(520)
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(42)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 60))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(18)

        head = QHBoxLayout()
        head.setSpacing(14)
        self.badge = QLabel()
        self.badge.setObjectName("CmpMsgBadge")
        tone = "danger" if (destructive or self.kind == CRITICAL) else ("warn" if self.kind == WARNING else "lime")
        self.badge.setProperty("tone", tone)
        self.badge.setFixedSize(46, 46)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name, color = ("trash", "#C64D4D") if destructive else _BADGE[self.kind]
        self.badge.setPixmap(pixmap(name, color, 22))
        head.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(6)
        self.title_label = QLabel(title or "Creator Manager Pro")
        self.title_label.setObjectName("CmpMsgTitle")
        self.title_label.setWordWrap(True)
        texts.addWidget(self.title_label)
        self.text_label = QLabel(text or "")
        self.text_label.setObjectName("CmpMsgText")
        self.text_label.setWordWrap(True)
        self.text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text_label.setTextFormat(Qt.TextFormat.PlainText)
        if (text or "").count("\n") > 12 or len(text or "") > 900:
            scroll = QScrollArea()
            scroll.setObjectName("CmpMsgScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setMaximumHeight(260)
            scroll.setWidget(self.text_label)
            texts.addWidget(scroll)
        else:
            texts.addWidget(self.text_label)
        head.addLayout(texts, stretch=1)
        close = QToolButton()
        close.setObjectName("CmpMsgClose")
        close.setIcon(icon("close", "#6B6B63", 16))
        close.setFixedSize(30, 30)
        close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close.clicked.connect(self.reject)
        head.addWidget(close, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        listed = _buttons(buttons) or [SB.Ok]
        self.escape_button = next((b for b in listed if b in _NEGATIVE), listed[0] if len(listed) == 1 else SB.NoButton)
        if default == SB.NoButton or default not in listed:
            default = next((b for b in reversed(listed) if b not in _NEGATIVE), listed[-1])
        verb = action_word(title)
        self.button_widgets: dict = {}
        for standard in listed:
            label = _TEXT.get(standard, "OK")
            if standard == SB.Yes and verb:
                label = verb
            elif standard == SB.No and verb and SB.Yes in listed:
                label = "Cancel"
            button = QPushButton(label)
            negative = standard in _NEGATIVE
            button.setObjectName("CmpMsgSecondary" if negative or (len(listed) > 1 and standard != default and
                                                                    standard not in (SB.Yes, SB.Ok, SB.Save))
                                 else ("CmpMsgDanger" if destructive else "CmpMsgPrimary"))
            button.setFixedHeight(40)
            button.setMinimumWidth(96)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setAutoDefault(standard == default)
            button.setDefault(standard == default)
            button.clicked.connect(lambda _checked=False, value=standard: self._choose(value))
            row.addWidget(button)
            self.button_widgets[standard] = button
        root.addLayout(row)
        self.default_button = default

    def _choose(self, value) -> None:
        self.result_button = value
        self.accept()

    def reject(self) -> None:
        if self.result_button == SB.NoButton:
            self.result_button = self.escape_button
        super().reject()

    def place(self) -> None:
        self.adjustSize()
        host = self.parentWidget().window() if self.parentWidget() is not None else None
        area = host.frameGeometry() if host is not None and host.isVisible() else None
        if area is None:
            screen = self.screen() or (host.screen() if host is not None else None)
            if screen is None:
                return
            area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)

    def exec(self):  # noqa: A003 - Qt name
        self.place()
        button = self.button_widgets.get(self.default_button)
        if button is not None:
            button.setFocus()
        super().exec()
        return self.result_button


def _show(kind: str, parent, title, text, buttons, default):
    return CmpMessageDialog(parent, kind, str(title or ""), str(text or ""), buttons, default).exec()


def question(parent, title, text, buttons=SB.Yes | SB.No, defaultButton=SB.NoButton):  # noqa: N803 - Qt names
    return _show(QUESTION, parent, title, text, buttons, defaultButton)


def information(parent, title, text, buttons=SB.Ok, defaultButton=SB.NoButton):  # noqa: N803
    return _show(INFO, parent, title, text, buttons, defaultButton)


def warning(parent, title, text, buttons=SB.Ok, defaultButton=SB.NoButton):  # noqa: N803
    return _show(WARNING, parent, title, text, buttons, defaultButton)


def critical(parent, title, text, buttons=SB.Ok, defaultButton=SB.NoButton):  # noqa: N803
    return _show(CRITICAL, parent, title, text, buttons, defaultButton)


_ORIGINALS: dict = {}


def install() -> None:
    """Every ``QMessageBox.question / information / warning / critical`` call in CMP shows the styled dialog."""
    for name, function in (("question", question), ("information", information), ("warning", warning),
                           ("critical", critical)):
        _ORIGINALS.setdefault(name, getattr(QMessageBox, name))
        setattr(QMessageBox, name, staticmethod(function))


def uninstall() -> None:
    for name, original in _ORIGINALS.items():
        setattr(QMessageBox, name, original)
    _ORIGINALS.clear()
