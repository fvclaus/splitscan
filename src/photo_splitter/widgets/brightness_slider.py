from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QStyle, QStyleOptionSlider, QWidget

from photo_splitter.brightness import BrightnessSettings
from photo_splitter.tone import MAX_AMOUNT
from photo_splitter.widgets.photo_preview import PhotoPreview

HANDLE = 14


class MarkedSlider(QSlider):
    """Horizontal slider with a mark at the automatic position; double-click returns to it."""

    reset_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, MAX_AMOUNT)
        self.setPageStep(10)
        self.setMinimumWidth(40)
        self.setFixedHeight(24)
        self._mark = 0
        self.setStyleSheet(
            "QSlider { background: transparent; border: 0; }"
            "QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: #dde2dd; }"
            "QSlider::sub-page:horizontal { height: 4px; border-radius: 2px; background: #286b58; }"
            f"QSlider::handle:horizontal {{ width: {HANDLE - 2}px; height: {HANDLE - 2}px;"
            " margin: -5px 0; border: 1px solid #286b58; border-radius: 7px; background: white; }"
            "QSlider::handle:horizontal:focus { background: #286b58; }"
            "QSlider::sub-page:horizontal:disabled { background: #c5ccc7; }"
            "QSlider::handle:horizontal:disabled { border-color: #c5ccc7; background: #f3f4f3; }"
        )

    @property
    def mark(self) -> int:
        return self._mark

    def set_mark(self, value: int) -> None:
        self._mark = value
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.reset_requested.emit()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self
        )
        travel = self.width() - handle.width()
        x = handle.width() / 2 + travel * self._mark / MAX_AMOUNT
        painter = QPainter(self)
        painter.setPen(QPen(QColor("#69716c" if self.isEnabled() else "#c5ccc7"), 2))
        painter.drawLine(QPointF(x, self.height() / 2 - 10), QPointF(x, self.height() / 2 + 10))
        painter.end()
        super().paintEvent(event)


class BrightnessControl(QWidget):
    """Labelled slider that shows and changes the brightness of one photo."""

    def __init__(self, settings: BrightnessSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._item: PhotoPreview | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.title = QLabel("Brightness")
        self.slider = MarkedSlider()
        self.slider.setAccessibleName("Brightness")
        self.value_label = QLabel()
        self.value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        for label in (self.title, self.value_label):
            label.setStyleSheet("color: #69716c; font-size: 11px; border: 0;")
        self.value_label.ensurePolished()
        self.value_label.setMinimumWidth(
            self.value_label.fontMetrics().horizontalAdvance("100 auto") + 2
        )
        layout.addWidget(self.title)
        layout.addWidget(self.slider, stretch=1)
        layout.addWidget(self.value_label)
        self.slider.valueChanged.connect(self._value_changed)
        self.slider.reset_requested.connect(self._reset)
        settings.changed.connect(self._refresh)

    def set_item(self, item: PhotoPreview) -> None:
        self._item = item
        self._refresh()

    def _value_changed(self, value: int) -> None:
        if self._item is not None:
            self._settings.set_manual(self._item.boundary.boundary_id, value)

    def _reset(self) -> None:
        if self._item is not None:
            self._settings.reset(self._item.boundary.boundary_id)

    def _refresh(self) -> None:
        if self._item is None:
            return
        boundary_id, tone = self._item.boundary.boundary_id, self._item.tone
        position = self._settings.position(boundary_id, tone)
        self.slider.blockSignals(True)
        self.slider.setValue(position)
        self.slider.blockSignals(False)
        self.slider.set_mark(tone.automatic)
        manual = self._settings.is_manual(boundary_id)
        self.value_label.setText(str(position) if manual else f"{position} auto")
        self.setEnabled(self._settings.enabled)
        self.setToolTip(
            "0 is the original. The mark shows the automatic value; double-click to return to it."
            if self._settings.enabled else "Switch on “Brighten dark photos” to adjust."
        )
