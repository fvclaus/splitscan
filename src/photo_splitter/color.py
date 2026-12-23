from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np
from PySide6.QtGui import QColorSpace, QImage


def to_8bit(image: np.ndarray) -> np.ndarray:
    if image.dtype == np.uint8:
        return image
    return cv2.convertScaleAbs(image, alpha=1 / 257)


def to_display(image: np.ndarray, icc_profile: bytes | None) -> np.ndarray:
    """Return 8-bit sRGB pixels; the input itself is returned when nothing has to change."""
    pixels = to_8bit(image)
    source = _color_space(icc_profile) if icc_profile is not None else None
    if source is None:
        return pixels
    qimage = bgr_qimage(pixels)
    qimage.setColorSpace(source)
    converted = qimage.convertedToColorSpace(_srgb(), QImage.Format.Format_BGR888)
    if converted.isNull():
        return pixels
    height, width = pixels.shape[:2]
    rows = np.frombuffer(converted.constBits(), np.uint8).reshape(height, converted.bytesPerLine())
    return rows[:, : width * 3].reshape(height, width, 3).copy()


def bgr_qimage(image: np.ndarray) -> QImage:
    """Wrap 8-bit pixels without copying; the array must outlive the returned image."""
    height, width = image.shape[:2]
    return QImage(image.data, width, height, image.strides[0], QImage.Format.Format_BGR888)


def _srgb() -> QColorSpace:
    return QColorSpace(QColorSpace.NamedColorSpace.SRgb)


@lru_cache(maxsize=4)
def _color_space(icc_profile: bytes) -> QColorSpace | None:
    """Return the profile's color space, or None when it is sRGB or Qt cannot use it."""
    space = QColorSpace.fromIccProfile(icc_profile)
    return space if space.isValid() and space != _srgb() else None
