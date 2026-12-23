from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PySide6.QtGui import QPixmap

from photo_splitter.color import bgr_qimage, to_display
from photo_splitter.domain import PhotoBoundary
from photo_splitter.imaging import rotate_photo
from photo_splitter.tone import ToneProfile, analyse_tone, apply_tone

THUMBNAIL_SIZE = 420
LARGE_SIZE = 1600


@dataclass(frozen=True)
class PhotoPreview:
    """Unbrightened, reduced copies of one extracted photo plus what is needed to render them."""

    boundary: PhotoBoundary
    thumbnail: np.ndarray
    width: int
    height: int
    large: np.ndarray
    tone: ToneProfile = field(default_factory=ToneProfile)
    icc_profile: bytes | None = None

    @classmethod
    def from_photo(
        cls, boundary: PhotoBoundary, photo: np.ndarray, icc_profile: bytes | None = None
    ) -> PhotoPreview:
        height, width = photo.shape[:2]
        large = _shrink(photo, LARGE_SIZE)
        return cls(
            boundary, _shrink(large, THUMBNAIL_SIZE), width, height, large,
            analyse_tone(photo), icc_profile,
        )

    def size(self, turns: int) -> tuple[int, int]:
        """Width and height of the full-size photo after clockwise quarter turns."""
        return (self.height, self.width) if turns % 2 else (self.width, self.height)

    def render(self, amount: int, turns: int, *, large: bool = False) -> QPixmap:
        image = apply_tone(self.large if large else self.thumbnail, self.tone, amount)
        image = to_display(rotate_photo(image, turns), self.icc_profile)
        return QPixmap.fromImage(bgr_qimage(image))


def _shrink(image: np.ndarray, size: int) -> np.ndarray:
    factor = size / max(image.shape[:2])
    if factor >= 1:
        return image
    height, width = image.shape[:2]
    reduced = max(1, round(width * factor)), max(1, round(height * factor))
    return cv2.resize(image, reduced, interpolation=cv2.INTER_AREA)
