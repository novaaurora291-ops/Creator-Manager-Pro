from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import Creator, demo_creator_records
from app.data.video_data import DOWNLOAD_STATUSES, UPLOAD_STATUSES, Video
from app.pages.creator_dialog import CreatorComboBox


class VideoDialog(QDialog):
    def __init__(self, video: Video | None = None, parent: QWidget | None = None, creators: list[Creator] | None = None):
        super().__init__(parent)
        self.video = video
        self.editing = video is not None
        self.creators = list(creators) if creators else demo_creator_records()
        self.setObjectName("VideoDialog")
        self.setModal(True)
        self.setWindowTitle("Edit Video" if self.editing else "Add Video")
        self.setMinimumWidth(500)
        self.resize(540, 590)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        card = QFrame()
        card.setObjectName("DialogCard")
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(25, 23, 25, 23)
        layout.setSpacing(15)
        title = QLabel("Edit Video" if self.editing else "Add New Video")
        title.setStyleSheet("font-size:22px;font-weight:700;")
        layout.addWidget(title)
        subtitle = QLabel("Update this demo video record." if self.editing else "Add a demo video for this session.")
        subtitle.setStyleSheet("font-size:12px;color:#77776F;")
        layout.addWidget(subtitle)

        form = QFormLayout()
        form.setHorizontalSpacing(15)
        form.setVerticalSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.caption_input = self._line_edit(video.caption if video else "", "Video caption")
        form.addRow("Caption *", self.caption_input)
        self.creator_input = self._combo([creator.username for creator in self.creators])
        self.creator_input.setCurrentText(video.username if video else "@braid.queen")
        form.addRow("Creator *", self.creator_input)
        self.url_input = self._line_edit(video.url if video else "", "https://www.instagram.com/reel/...")
        form.addRow("Source URL *", self.url_input)
        self.views_input = self._line_edit(video.views if video else "0", "e.g. 125K")
        form.addRow("Views", self.views_input)
        self.likes_input = self._line_edit(video.likes if video else "0", "e.g. 8.7K")
        form.addRow("Likes", self.likes_input)
        self.download_input = self._combo(DOWNLOAD_STATUSES)
        self.download_input.setCurrentText(video.download_status if video else "Pending")
        form.addRow("Download Status", self.download_input)
        self.upload_input = self._combo(UPLOAD_STATUSES)
        self.upload_input.setCurrentText(video.upload_status if video else "Pending")
        form.addRow("Upload Status", self.upload_input)
        layout.addLayout(form)
        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.setFixedHeight(38)
        cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        submit = QPushButton("Save Changes" if self.editing else "Add Video")
        submit.setObjectName("PrimaryButton")
        submit.setFixedHeight(38)
        submit.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        submit.clicked.connect(self.accept)
        buttons.addWidget(submit)
        layout.addLayout(buttons)

    @staticmethod
    def _line_edit(value: str, placeholder: str) -> QLineEdit:
        field = QLineEdit(value)
        field.setObjectName("FormField")
        field.setPlaceholderText(placeholder)
        field.setMinimumHeight(38)
        return field

    @staticmethod
    def _combo(values: list[str]) -> QComboBox:
        field = CreatorComboBox()
        field.setObjectName("FormField")
        field.addItems(values)
        field.setMinimumHeight(38)
        return field

    def values(self) -> dict:
        return {
            "caption": self.caption_input.text().strip(),
            "username": self.creator_input.currentText(),
            "url": self.url_input.text().strip(),
            "views": self.views_input.text().strip() or "0",
            "likes": self.likes_input.text().strip() or "0",
            "download_status": self.download_input.currentText(),
            "upload_status": self.upload_input.currentText(),
        }

    def accept(self) -> None:
        values = self.values()
        if not values["caption"] or not values["username"] or not values["url"]:
            QMessageBox.warning(self, "Missing Information", "Caption, creator and source URL are required.")
            return
        if not values["url"].startswith(("https://", "http://")):
            QMessageBox.warning(self, "Invalid URL", "Enter a complete source URL beginning with https:// or http://.")
            return
        super().accept()
