from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from photo_splitter.brightness import BrightnessSettings
from photo_splitter.rotation import RotationSettings
from photo_splitter.widgets.brightness_slider import BrightnessControl
from photo_splitter.widgets.photo_preview import PhotoPreview

ASSETS = Path(__file__).parents[1] / "assets"


class PreviewImage(QLabel):
    """Preview picture that opens the large view by click, Enter, or Space."""

    activated = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(
            "QLabel { border: 2px solid transparent; border-radius: 4px; }"
            "QLabel:focus { border-color: #286b58; }"
        )
        self.setToolTip("Click to enlarge")
        self.setMinimumWidth(140)
        self.setFixedHeight(154)
        self._picture = QPixmap()

    def set_picture(self, picture: QPixmap) -> None:
        self._picture = picture
        self._fit()

    def _fit(self) -> None:
        ratio = self.devicePixelRatioF()
        picture = self._picture.scaled(
            self.contentsRect().size() * ratio,
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        )
        picture.setDevicePixelRatio(ratio)
        self.setPixmap(picture)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        inside = self.rect().contains(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and inside:
            self.activated.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit()
        else:
            super().keyPressEvent(event)


class PhotoGrid(QScrollArea):
    selection_changed = Signal()
    photo_activated = Signal(int)

    def __init__(
        self,
        brightness: BrightnessSettings,
        rotation: RotationSettings,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._brightness = brightness
        self._rotation = rotation
        self._images: list[PreviewImage] = []
        self._dimensions: list[QLabel] = []
        self._rendered: list[tuple[int, int]] = []
        brightness.changed.connect(self._render_changed)
        rotation.changed.connect(self._render_changed)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self._content = QWidget()
        self._layout = QGridLayout(self._content)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setHorizontalSpacing(12)
        self._layout.setVerticalSpacing(12)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setWidget(self._content)
        self._items: list[PhotoPreview] = []
        self._checks: list[QCheckBox] = []
        self._list_mode = False
        self._empty = QLabel("Extract photos to preview them here")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setStyleSheet("color: #69716c; padding: 48px;")
        self._layout.addWidget(self._empty, 0, 0)

    @property
    def items(self) -> tuple[PhotoPreview, ...]:
        return tuple(self._items)

    def set_previews(self, items: tuple[PhotoPreview, ...]) -> None:
        self._items = list(items)
        self._checks = []
        self._images = []
        self._dimensions = []
        self._rendered = []
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        if not items:
            self._empty = QLabel("Extract photos to preview them here")
            self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._empty.setStyleSheet("color: #69716c; padding: 48px;")
            self._layout.addWidget(self._empty, 0, 0)
            return
        for index, item in enumerate(items):
            self._add_card(index, item)

    def set_list_mode(self, enabled: bool) -> None:
        if self._list_mode != enabled:
            selected = self.selected_indices()
            self._list_mode = enabled
            self.set_previews(tuple(self._items))
            for index, checkbox in enumerate(self._checks):
                checkbox.setChecked(index in selected)

    def selected_indices(self) -> tuple[int, ...]:
        return tuple(index for index, checkbox in enumerate(self._checks) if checkbox.isChecked())

    def set_all_selected(self, selected: bool) -> None:
        for checkbox in self._checks:
            checkbox.setChecked(selected)

    def rotate_all(self) -> None:
        self._rotation.rotate(item.boundary.boundary_id for item in self._items)

    def _appearance(self, item: PhotoPreview) -> tuple[int, int]:
        boundary_id = item.boundary.boundary_id
        return self._brightness.amount(boundary_id, item.tone), self._rotation.turns(boundary_id)

    def _render_changed(self) -> None:
        for index, item in enumerate(self._items):
            if self._appearance(item) != self._rendered[index]:
                self._render(index)

    def _render(self, index: int) -> None:
        item = self._items[index]
        amount, turns = self._rendered[index] = self._appearance(item)
        self._images[index].set_picture(item.render(amount, turns))
        width, height = item.size(turns)
        self._dimensions[index].setText(f"{width:,} × {height:,} px")

    def _add_card(self, index: int, item: PhotoPreview) -> None:
        card = QWidget()
        card.setObjectName("photoCard")
        card.setFixedHeight(245)
        card.setStyleSheet(
            "QWidget#photoCard { background: white; border: 1px solid #dde2dd; border-radius: 8px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        image_label = PreviewImage()
        image_label.setAccessibleName(f"Enlarge photo {index + 1}")
        image_label.activated.connect(lambda: self.photo_activated.emit(index))
        self._images.append(image_label)
        dimensions = QLabel()
        dimensions.setStyleSheet("color: #69716c; font-size: 11px; border: 0;")
        self._dimensions.append(dimensions)
        self._rendered.append((0, 0))
        self._render(index)
        checkbox = QCheckBox(f"Photo {index + 1:02d}")
        checkbox.setChecked(item.boundary.selected)
        checkbox.toggled.connect(lambda checked: self.selection_changed.emit())
        rotate = QToolButton()
        rotate.setIcon(QIcon(str(ASSETS / "rotate.svg")))
        rotate.setToolTip("Rotate 90° clockwise")
        rotate.setAccessibleName(f"Rotate photo {index + 1}")
        rotate.clicked.connect(lambda: self._rotation.rotate([item.boundary.boundary_id]))
        more = QToolButton()
        more.setIcon(QIcon(str(ASSETS / "ellipsis.svg")))
        more.setToolTip("Photo selection actions")
        menu = QMenu(more)
        menu.addAction("Include photo", lambda: checkbox.setChecked(True))
        menu.addAction("Exclude photo", lambda: checkbox.setChecked(False))
        more.setMenu(menu)
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        selection_row = QHBoxLayout()
        selection_row.addWidget(checkbox)
        selection_row.addStretch()
        selection_row.addWidget(rotate)
        selection_row.addWidget(more)
        layout.addWidget(image_label)
        layout.addLayout(selection_row)
        layout.addWidget(dimensions)
        brightness = BrightnessControl(self._brightness)
        brightness.set_item(item)
        layout.addWidget(brightness)
        self._checks.append(checkbox)
        columns = 1 if self._list_mode else 2
        self._layout.addWidget(card, index // columns, index % columns)
