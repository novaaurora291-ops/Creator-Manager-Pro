"""v1.59.1 (owner: "the Mark as Uploaded popup is basic, make it modern"): the CMP-styled confirm shown after a video
was dragged out of the in-app creator page (Settings > Creator Browser "Ask before marking" on).

A frameless rounded card with a soft shadow, centred on the main window: lime upload badge, title, the video's
thumbnail + file name, a "Caption copied" chip when the drag copied the caption, "Don't ask again", and
Not now / Mark as Uploaded (Enter = Mark, Esc = Not now). Styling lives in theme.qss (``MarkUp*`` object names).
"""

from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QToolButton, QVBoxLayout, QWidget)

from app import theme
from app.resources.icons import icon, pixmap

THUMB = QSize(54, 76)


def rounded_thumb(source: QPixmap | None, size: QSize = THUMB, radius: float = 9.0) -> QPixmap:
    """The drag's card shot cropped to a rounded portrait tile (a grey tile with a play mark when there is none)."""
    ratio = 2.0
    out = QPixmap(int(size.width() * ratio), int(size.height() * ratio))
    out.setDevicePixelRatio(ratio)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size.width(), size.height()), radius, radius)
    painter.setClipPath(path)
    if source is not None and not source.isNull():
        scaled = source.scaled(size * ratio, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        x = (scaled.width() / ratio - size.width()) / 2
        y = (scaled.height() / ratio - size.height()) / 2
        painter.drawPixmap(int(-x), int(-y), scaled)
    else:
        painter.fillPath(path, QColor(theme.c("#EEEDE6")))
        play = pixmap("play", "#9A9A90", 20)
        painter.drawPixmap((size.width() - 20) // 2, (size.height() - 20) // 2, play)
    painter.end()
    return out


class MarkUploadedDialog(QDialog):
    """Returns ``Accepted`` = mark Uploaded. ``dont_ask`` = the "Don't ask again" box was ticked."""

    def __init__(self, parent: QWidget | None = None, file_name: str = "", thumb: QPixmap | None = None,
                 caption_copied: bool = False, assets=None, dragged: bool = True):
        super().__init__(parent)
        self.assets = list(assets or [])           # v1.60.0 [(asset name, ticked)] - "which assets did you upload to?"
        self.asset_boxes: list = []
        self.setObjectName("MarkUpDialog")
        self.setWindowTitle("Mark as Uploaded? - Creator Manager Pro")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 30)          # room for the shadow
        self.card = QFrame()
        self.card.setObjectName("MarkUpCard")
        self.card.setFixedWidth(480)
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(42)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 60))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(14)
        badge = QLabel()
        badge.setObjectName("MarkUpBadge")
        badge.setFixedSize(46, 46)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(pixmap("upload-cloud", "#171717", 22))
        head.addWidget(badge, alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        title = QLabel("Mark as Uploaded?")
        title.setObjectName("MarkUpTitle")
        texts.addWidget(title)
        if self.assets:
            body = QLabel(("You dragged this video out. " if dragged else "") +
                          "Which assets did you upload it to?")
        else:
            body = QLabel("You dragged this video out of the creator page. Mark it as Uploaded in your library?")
        body.setObjectName("MarkUpText")
        body.setWordWrap(True)
        texts.addWidget(body)
        head.addLayout(texts, stretch=1)
        self.close_button = QToolButton()
        self.close_button.setObjectName("MarkUpClose")
        self.close_button.setIcon(icon("close", "#6B6B63", 16))
        self.close_button.setFixedSize(30, 30)
        self.close_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.close_button.setToolTip("Not now (Esc)")
        self.close_button.clicked.connect(self.reject)
        head.addWidget(self.close_button, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)

        video = QFrame()
        video.setObjectName("MarkUpVideo")
        row = QHBoxLayout(video)
        row.setContentsMargins(10, 10, 14, 10)
        row.setSpacing(12)
        self.thumb = QLabel()
        self.thumb.setFixedSize(THUMB)
        self.thumb.setPixmap(rounded_thumb(thumb))
        row.addWidget(self.thumb)
        info = QVBoxLayout()
        info.setSpacing(6)
        name = os.path.basename(file_name) or "Video"
        self.name_label = QLabel()
        self.name_label.setObjectName("MarkUpName")
        self.name_label.setToolTip(name)
        metrics = self.name_label.fontMetrics()
        self.name_label.setText(metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, 290))
        info.addStretch(1)
        info.addWidget(self.name_label)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.caption_chip = QLabel("  Caption copied")
        self.caption_chip.setObjectName("MarkUpChip")
        self.caption_chip.setVisible(bool(caption_copied))
        chip_icon = QLabel()
        chip_icon.setObjectName("MarkUpChipIcon")
        chip_icon.setPixmap(pixmap("check", "#2E7D0E", 14))
        chip_icon.setVisible(bool(caption_copied))
        chips.addWidget(chip_icon)
        chips.addWidget(self.caption_chip)
        chips.addStretch(1)
        info.addLayout(chips)
        info.addStretch(1)
        row.addLayout(info, stretch=1)
        root.addWidget(video)

        if self.assets:                               # v1.60.0 mock_h1 B: one tick per linked asset
            from PySide6.QtWidgets import QCheckBox

            pictures = asset_pictures()
            for name, ticked in self.assets:
                box = QCheckBox(name)
                box.setObjectName("MarkUpAsset")
                picture = pictures.get(name)              # owner: the asset's photo + its platform icon
                if picture is not None:
                    box.setIcon(QIcon(picture))
                    box.setIconSize(QSize(34, 34))
                box.setChecked(bool(ticked))
                box.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                box.setFixedHeight(46)
                box.toggled.connect(self._count)
                root.addWidget(box)
                self.asset_boxes.append(box)
            hint = QLabel("All ticked = this video is done; it then moves to Uploaded\\ once no upload is using it")
            hint.setObjectName("MarkUpHint")
            hint.setWordWrap(True)
            root.addWidget(hint)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        from app.widgets.caption_card_ui import SmallToggle

        self.dont_ask_box = SmallToggle()
        self.dont_ask_box.setChecked(False)
        self.dont_ask_box.setAccessibleName("Don't ask again")
        foot.addWidget(self.dont_ask_box, alignment=Qt.AlignmentFlag.AlignVCenter)
        dont_label = QLabel("Don't ask again")
        dont_label.setObjectName("MarkUpDontAsk")
        dont_label.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        dont_label.mousePressEvent = lambda _event: self.dont_ask_box.toggle()
        foot.addWidget(dont_label)
        foot.addStretch(1)
        self.no_button = QPushButton("Not now")
        self.no_button.setObjectName("MarkUpNo")
        self.yes_button = QPushButton("Mark as Uploaded")
        self.yes_button.setObjectName("MarkUpYes")
        self.yes_button.setIcon(icon("upload", "#171717", 16))
        for button in (self.no_button, self.yes_button):
            button.setFixedHeight(40)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            foot.addWidget(button)
        self.no_button.setMinimumWidth(96)
        self.yes_button.setMinimumWidth(168)
        self.yes_button.setDefault(True)
        self.yes_button.setAutoDefault(True)
        self.no_button.setAutoDefault(False)
        self.no_button.clicked.connect(self.reject)
        self.yes_button.clicked.connect(self.accept)
        root.addLayout(foot)
        if self.assets:                               # no "Don't ask again" for the per-asset question
            self.dont_ask_box.hide()
            dont_label.hide()
            self._count()

    def chosen(self) -> list[str]:
        return [box.text() for box in self.asset_boxes if box.isChecked()]

    def _count(self, *_args) -> None:
        count = len(self.chosen())
        self.yes_button.setText(f"Mark uploaded ({count})" if count else "Save")

    @property
    def dont_ask(self) -> bool:
        return self.dont_ask_box.isChecked()

    def place(self) -> None:
        """Centre on the main window (or the screen)."""
        self.adjustSize()
        host = self.parentWidget().window() if self.parentWidget() is not None else None
        area = host.frameGeometry() if host is not None and host.isVisible() else None
        if area is None:
            screen = self.screen() or (host.screen() if host is not None else None)
            if screen is None:
                return
            area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)

    def exec(self) -> int:  # noqa: A003 - Qt name
        self.place()
        self.yes_button.setFocus()
        return super().exec()


def ask_mark_uploaded(parent: QWidget | None, file_name: str = "", thumb: QPixmap | None = None,
                      caption_copied: bool = False) -> tuple[bool, bool]:
    """Show the dialog -> (mark Uploaded, don't ask again)."""
    dialog = MarkUploadedDialog(parent, file_name, thumb, caption_copied)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    return accepted, dialog.dont_ask


def ask_asset_uploads(parent: QWidget | None, file_name: str = "", thumb: QPixmap | None = None, assets=None,
                      dragged: bool = False, caption_copied: bool = False):
    """v1.60.0 "Uploaded to" ticks for a video kept in several assets -> the ticked asset names, None = Not now."""
    dialog = MarkUploadedDialog(parent, file_name, thumb, caption_copied, assets=assets, dragged=dragged)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.chosen()


def asset_pictures(size: int = 34) -> dict:
    """asset name -> its round My Assets picture (photo or initials) with the platform badge at the bottom-right."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter

    out = {}
    try:
        from app.resources.artwork import platform_badge
        from app.services.asset_folders import asset_links
        from app.widgets.assets import avatar_pixmap

        for link in asset_links():
            avatar = avatar_pixmap(link.name, link.avatar_path, size, link.palette)[0]
            ratio = 2.0
            canvas = QPixmap(int(size * ratio), int(size * ratio))
            canvas.setDevicePixelRatio(ratio)
            canvas.fill(Qt.GlobalColor.transparent)
            painter = QPainter(canvas)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(QRectF(0, 0, size, size), avatar, QRectF(avatar.rect()))
            if link.platform:
                badge = platform_badge(link.platform, 15)
                painter.drawPixmap(QRectF(size - 15, size - 15, 15, 15), badge, QRectF(badge.rect()))
            painter.end()
            out[link.name] = canvas
    except Exception:  # noqa: BLE001 - pictures are decoration; the question still works without them
        return out
    return out
