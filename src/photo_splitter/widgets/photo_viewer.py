from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from photo_splitter.brightness import BrightnessSettings
from photo_splitter.rotation import RotationSettings
from photo_splitter.widgets.brightness_slider import BrightnessControl
from photo_splitter.widgets.photo_preview import PhotoPreview

BRIGHTNESS_STEP = 5


class PhotoViewer(QDialog):
    """Large view of the extracted photos with the same rotation and brightness controls as the cards."""

    def __init__(
        self,
        items: tuple[PhotoPreview, ...],
        index: int,
        settings: BrightnessSettings,
        rotation: RotationSettings,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._items = items
        self._index = index
        self._settings = settings
        self._rotation = rotation
        self._pixmap = QPixmap()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setModal(True)
        self.setMinimumSize(520, 420)
        if parent is not None:
            self.resize(parent.window().size() * 0.86)
        self.setStyleSheet(
            "QDialog { background: white; } QLabel { color: #202923; }"
            "QPushButton { color: #202923; background: white; border: 1px solid #dde2dd;"
            " border-radius: 7px; padding: 8px 12px; } QPushButton:hover { border-color: #286b58; }"
            "QPushButton:disabled { color: #a6aca7; background: #f3f4f3; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(12)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("background: #e9ede9; border-radius: 8px;")
        self.image_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.image_label, stretch=1)
        controls = QHBoxLayout()
        controls.setSpacing(16)
        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(lambda: self.show_photo(self._index - 1))
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(lambda: self.show_photo(self._index + 1))
        self.rotate_button = QPushButton("Rotate")
        self.rotate_button.setToolTip("Rotate 90° clockwise")
        self.rotate_button.clicked.connect(self._rotate)
        self.brightness = BrightnessControl(settings)
        controls.addWidget(self.previous_button)
        controls.addWidget(self.next_button)
        controls.addWidget(self.rotate_button)
        controls.addWidget(self.brightness, stretch=1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        controls.addWidget(close_button)
        layout.addLayout(controls)
        hint = QLabel("← → switch photo  ·  ↑ ↓ change brightness  ·  R rotates  ·  Esc closes")
        hint.setStyleSheet("color: #69716c; font-size: 11px;")
        layout.addWidget(hint)
        # The dialog handles the arrow keys itself, so no control may take them first.
        for widget in (
            self.previous_button, self.next_button, self.rotate_button, close_button,
            self.brightness.slider,
        ):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        settings.changed.connect(self._render)
        rotation.changed.connect(self._render)
        self.show_photo(index)

    @property
    def index(self) -> int:
        return self._index

    def show_photo(self, index: int) -> None:
        if not 0 <= index < len(self._items):
            return
        self._index = index
        self.setWindowTitle(f"Photo {index + 1:02d} of {len(self._items):02d}")
        self.previous_button.setEnabled(index > 0)
        self.next_button.setEnabled(index < len(self._items) - 1)
        self.brightness.set_item(self._items[index])
        self._render()

    def _rotate(self) -> None:
        self._rotation.rotate([self._items[self._index].boundary.boundary_id])

    def _render(self) -> None:
        item = self._items[self._index]
        boundary_id = item.boundary.boundary_id
        self._pixmap = item.render(
            self._settings.amount(boundary_id, item.tone),
            self._rotation.turns(boundary_id),
            large=True,
        )
        self._fit()

    def _fit(self) -> None:
        ratio = self.devicePixelRatioF()
        available = self.image_label.contentsRect().size() * ratio
        size = self._pixmap.size().scaled(available, Qt.AspectRatioMode.KeepAspectRatio)
        # Small photos are shown at their own size instead of being blown up.
        if size.width() > self._pixmap.width():
            size = self._pixmap.size()
        pixmap = self._pixmap.scaled(
            size.expandedTo(QSize(1, 1)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pixmap.setDevicePixelRatio(ratio)
        self.image_label.setPixmap(pixmap)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.layout().activate()
        self._fit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        slider = self.brightness.slider
        if event.key() == Qt.Key.Key_Left:
            self.show_photo(self._index - 1)
        elif event.key() == Qt.Key.Key_Right:
            self.show_photo(self._index + 1)
        elif event.key() == Qt.Key.Key_R:
            self._rotate()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and slider.isEnabled():
            step = BRIGHTNESS_STEP if event.key() == Qt.Key.Key_Up else -BRIGHTNESS_STEP
            slider.setValue(slider.value() + step)
        else:
            super().keyPressEvent(event)
