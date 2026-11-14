from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.resources.icons import pixmap
from app.widgets.common import Card


class PlaceholderPage(QWidget):
    def __init__(self, title: str, icon_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 24, 26, 24)
        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        outer.addWidget(heading)
        subtitle = QLabel("This section is ready for its next UI milestone.")
        subtitle.setObjectName("PageSubtitle")
        outer.addWidget(subtitle)
        outer.addStretch()

        card = Card()
        card.setMaximumSize(540, 260)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(35, 35, 35, 35)
        layout.setSpacing(14)
        picture = QLabel()
        picture.setPixmap(pixmap(icon_name, "#658A22", 52))
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(picture)
        title_label = QLabel(f"{title} interface")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setStyleSheet("font-size:20px;font-weight:700;")
        layout.addWidget(title_label)
        description = QLabel("The Dashboard is the current design milestone.\nThis page will be built one step at a time.")
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        description.setObjectName("MutedText")
        layout.addWidget(description)
        centered = QHBoxLayout()
        centered.addStretch()
        centered.addWidget(card)
        centered.addStretch()
        outer.addLayout(centered)
        outer.addStretch()
