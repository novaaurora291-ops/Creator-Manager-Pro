from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import (
    CREATOR_COUNTRIES,
    CREATOR_NICHES,
    CREATOR_PLATFORMS,
    CREATOR_STATUSES,
    Creator,
)
from app.widgets.avatar import Avatar
from app.widgets.niche_fields import AudioTypeSelector, SubNicheSelector


class CreatorComboBox(QComboBox):
    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor("#668E39" if self.underMouse() else "#171717") if self.isEnabled() else QColor("#A3A39B")
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center = QPointF(self.width() - 17, self.height() / 2)
        painter.drawLine(center + QPointF(-4, -2), center + QPointF(0, 2))
        painter.drawLine(center + QPointF(0, 2), center + QPointF(4, -2))
        painter.end()


class CreatorDialog(QDialog):
    def __init__(self, creator: Creator | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.creator = creator
        self.editing = creator is not None
        self.setObjectName("CreatorDialog")
        self.setModal(True)
        self.setWindowTitle("Edit Creator" if self.editing else "Add Creator")
        self.setMinimumSize(520, 560)
        self.resize(600, 780)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        card = QFrame()
        card.setObjectName("DialogCard")
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(25, 23, 25, 23)
        layout.setSpacing(13)

        title = QLabel("Edit Creator" if self.editing else "Add New Creator")
        title.setStyleSheet("font-size:22px;font-weight:700;")
        layout.addWidget(title)
        subtitle = QLabel("Update this demo profile." if self.editing else "Create a demo profile for this session.")
        subtitle.setStyleSheet("font-size:12px;color:#77776F;")
        layout.addWidget(subtitle)

        self.preview = Avatar(72, creator.avatar if creator else 0)
        layout.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignCenter)

        scroll = QScrollArea()
        scroll.setObjectName("CreatorFormScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form_host = QWidget()
        form = QFormLayout(form_host)
        form.setContentsMargins(0, 2, 5, 2)
        form.setHorizontalSpacing(15)
        form.setVerticalSpacing(11)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.username_input = self._line_edit(creator.username if creator else "", "@username")
        form.addRow("Username *", self.username_input)
        self.followers_input = self._line_edit(creator.followers if creator else "", "e.g. 125K")
        form.addRow("Followers *", self.followers_input)
        self.niche_input = self._combo(CREATOR_NICHES, editable=True)
        self.niche_input.setCurrentText(creator.niche if creator else CREATOR_NICHES[0])
        form.addRow("Main Niche *", self.niche_input)

        self.sub_niches_input = SubNicheSelector(searchable=False)
        self.sub_niches_input.set_main_niche(self.niche_input.currentText())
        self.sub_niches_input.set_sub_niches(creator.sub_niches if creator else ())
        self.niche_input.currentTextChanged.connect(self.sub_niches_input.set_main_niche)
        form.addRow("Sub-Niches", self.sub_niches_input)

        self.audio_input = AudioTypeSelector()
        self.audio_input.set_audio_types(creator.audio_types if creator else ())
        form.addRow("Audio Type *", self.audio_input)

        self.platform_input = self._combo(CREATOR_PLATFORMS)
        self.platform_input.setCurrentText(creator.platform if creator else "Instagram")
        form.addRow("Platform", self.platform_input)
        self.country_input = self._combo(CREATOR_COUNTRIES, editable=True)
        self.country_input.setCurrentText(creator.country if creator else "United States")
        form.addRow("Country", self.country_input)
        self.status_input = self._combo(CREATOR_STATUSES)
        self.status_input.setCurrentText(creator.status if creator else "Active")
        form.addRow("Status", self.status_input)

        photo = QWidget()
        photo_layout = QHBoxLayout(photo)
        photo_layout.setContentsMargins(0, 0, 0, 0)
        photo_layout.setSpacing(8)
        self.photo_input = self._line_edit(creator.photo_path if creator else "", "No local photo selected")
        self.photo_input.setReadOnly(True)
        photo_layout.addWidget(self.photo_input, stretch=1)
        browse = QPushButton("Browse")
        browse.setObjectName("SecondaryButton")
        browse.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        browse.clicked.connect(self.browse_photo)
        photo_layout.addWidget(browse)
        form.addRow("Profile photo", photo)
        scroll.setWidget(form_host)
        layout.addWidget(scroll, stretch=1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.setFixedHeight(38)
        cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.submit_button = QPushButton("Save Changes" if self.editing else "Add Creator")
        self.submit_button.setObjectName("PrimaryButton")
        self.submit_button.setFixedHeight(38)
        self.submit_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.submit_button.clicked.connect(self.accept)
        buttons.addWidget(self.submit_button)
        layout.addLayout(buttons)
        if creator and creator.photo_path:
            self.preview.set_image(creator.photo_path)

    @staticmethod
    def _line_edit(value: str, placeholder: str) -> QLineEdit:
        field = QLineEdit(value)
        field.setObjectName("FormField")
        field.setPlaceholderText(placeholder)
        field.setMinimumHeight(38)
        return field

    @staticmethod
    def _combo(values: list[str], editable: bool = False) -> QComboBox:
        field = CreatorComboBox()
        field.setObjectName("FormField")
        field.addItems(values)
        field.setEditable(editable)
        field.setMinimumHeight(38)
        return field

    def browse_photo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Profile Photo",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if path:
            self.photo_input.setText(path)
            self.preview.set_image(path)

    def values(self) -> dict:
        return {
            "username": self.username_input.text().strip(),
            "niche": self.niche_input.currentText().strip(),
            "sub_niches": self.sub_niches_input.sub_niches(),
            "audio_types": self.audio_input.audio_types(),
            "platform": self.platform_input.currentText(),
            "country": self.country_input.currentText().strip(),
            "followers": self.followers_input.text().strip(),
            "status": self.status_input.currentText(),
            "photo_path": self.photo_input.text().strip(),
        }

    def accept(self) -> None:
        values = self.values()
        if not values["username"] or not values["niche"] or not values["followers"]:
            QMessageBox.warning(self, "Missing Information", "Username, main niche and followers are required.")
            return
        if not self.editing and not values["audio_types"]:
            QMessageBox.warning(self, "Audio Type Required", "Choose at least one Audio Type for the new creator.")
            return
        if not values["username"].startswith("@"):
            values["username"] = "@" + values["username"]
            self.username_input.setText(values["username"])
        super().accept()
