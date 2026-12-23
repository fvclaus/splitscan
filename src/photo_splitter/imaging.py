from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Callable, Mapping
from enum import Enum
from functools import cached_property
from pathlib import Path
import os
import tempfile

import cv2
import numpy as np

from photo_splitter.color import to_8bit, to_display
from photo_splitter.domain import OperationCancelled, PhotoBoundary
from photo_splitter.detection.geometry import validate_corners
from photo_splitter.file_metadata import (
    FileMetadata,
    read_metadata,
    write_jpeg_metadata,
    write_png_metadata,
)
from photo_splitter.tone import analyse_tone, apply_tone


SUPPORTED_INPUT_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
JPEG_QUALITY = 100


class ImageReadError(ValueError):
    pass


class ExportError(OSError):
    pass


class ExportFormat(Enum):
    JPEG = "jpeg"
    PNG = "png"

    @property
    def suffix(self) -> str:
        return ".jpg" if self is ExportFormat.JPEG else ".png"


@dataclass(frozen=True)
class Scan:
    """Decoded pixels in BGR order with their original 8 or 16 bits per channel."""

    image: np.ndarray
    metadata: FileMetadata = field(default_factory=FileMetadata)

    @property
    def shape(self) -> tuple[int, ...]:
        return self.image.shape

    @property
    def bit_depth(self) -> int:
        return self.image.dtype.itemsize * 8

    @cached_property
    def display(self) -> np.ndarray:
        return to_display(self.image, self.metadata.icc_profile)


@dataclass(frozen=True)
class ExportedPhoto:
    path: Path
    width: int
    height: int


def read_scan(path: Path) -> Scan:
    if path.suffix.lower() not in SUPPORTED_INPUT_SUFFIXES:
        raise ImageReadError("Supported scan formats are JPEG, PNG, TIFF, and BMP.")
    try:
        encoded = np.fromfile(path, dtype=np.uint8)
    except OSError as exc:
        raise ImageReadError(f"Could not read {path.name}: {exc}") from exc
    if encoded.size == 0:
        raise ImageReadError(f"{path.name} is empty or unreadable.")
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR | cv2.IMREAD_ANYDEPTH)
    if image is not None and image.dtype not in (np.uint8, np.uint16):
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        raise ImageReadError(
            f"Could not decode {path.name}. Supported scan formats are JPEG, PNG, TIFF, and BMP."
        )
    return Scan(image, read_metadata(encoded.tobytes()))


def extract_photo(
    image: np.ndarray, boundary: PhotoBoundary, *, auto_straighten: bool = True, trim_borders: bool = True
) -> np.ndarray:
    if not validate_corners(boundary.corners, image.shape):
        raise ValueError("Photo boundary must have four valid corners inside the scan.")
    source = np.asarray(boundary.corners, dtype=np.float32)
    top_left, top_right, bottom_right, bottom_left = source
    width = max(
        1,
        int(round(max(np.linalg.norm(top_right - top_left), np.linalg.norm(bottom_right - bottom_left)))),
    )
    height = max(
        1,
        int(round(max(np.linalg.norm(bottom_left - top_left), np.linalg.norm(bottom_right - top_right)))),
    )
    destination = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
        dtype=np.float32,
    )
    if auto_straighten:
        transform = cv2.getPerspectiveTransform(source, destination)
        crop = cv2.warpPerspective(image, transform, (width, height), flags=cv2.INTER_CUBIC)
    else:
        x, y, box_width, box_height = cv2.boundingRect(source.astype(np.int32))
        crop = image[y : y + box_height, x : x + box_width].copy()
    if trim_borders:
        crop = trim_uniform_border(crop)
    return crop


def rotate_photo(image: np.ndarray, turns: int) -> np.ndarray:
    """Rotate clockwise by quarter turns, which only moves pixels and never resamples them."""
    rotations = {
        1: cv2.ROTATE_90_CLOCKWISE, 2: cv2.ROTATE_180, 3: cv2.ROTATE_90_COUNTERCLOCKWISE
    }
    return cv2.rotate(image, rotations[turns]) if turns else image


def trim_uniform_border(image: np.ndarray) -> np.ndarray:
    if image.size == 0 or min(image.shape[:2]) < 8:
        return image
    height, width = image.shape[:2]
    pixels = to_8bit(image)
    band = max(1, min(height, width) // 100)
    border = np.concatenate(
        (
            pixels[:band].reshape(-1, pixels.shape[2]),
            pixels[-band:].reshape(-1, pixels.shape[2]),
            pixels[:, :band].reshape(-1, pixels.shape[2]),
            pixels[:, -band:].reshape(-1, pixels.shape[2]),
        ),
        axis=0,
    )
    color = np.median(border, axis=0)
    difference = np.max(np.abs(pixels.astype(np.int16) - color.astype(np.int16)), axis=2)
    foreground = np.uint8(difference > 12) * 255
    points = cv2.findNonZero(foreground)
    if points is None:
        return image
    x, y, crop_width, crop_height = cv2.boundingRect(points)
    margin = max(1, min(height, width) // 200)
    left, top = max(0, x - margin), max(0, y - margin)
    right, bottom = min(width, x + crop_width + margin), min(height, y + crop_height + margin)
    if (right - left) * (bottom - top) < width * height * 0.55:
        return image
    return image[top:bottom, left:right].copy()


def encode_photo(image: np.ndarray, metadata: FileMetadata, export_format: ExportFormat) -> bytes:
    if export_format is ExportFormat.JPEG:
        image, parameters = to_8bit(image), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
    else:
        parameters = []
    success, encoded = cv2.imencode(export_format.suffix, image, parameters)
    if not success:
        raise ExportError(f"Could not encode a photo as {export_format.name}.")
    write = write_jpeg_metadata if export_format is ExportFormat.JPEG else write_png_metadata
    return write(encoded.tobytes(), metadata)


def export_photos(
    scan: Scan,
    boundaries: list[PhotoBoundary] | tuple[PhotoBoundary, ...],
    output_directory: Path,
    scan_stem: str,
    *,
    auto_straighten: bool = True,
    trim_borders: bool = True,
    brighten: bool = False,
    brightness: Mapping[str, int] | None = None,
    rotation: Mapping[str, int] | None = None,
    export_format: ExportFormat = ExportFormat.JPEG,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[ExportedPhoto, ...]:
    """Export the selected photos.

    With `brighten`, `brightness` maps boundary ids to amounts chosen by hand. All other photos
    get their automatic amount. `rotation` maps boundary ids to clockwise quarter turns.
    """
    if not output_directory.exists() or not output_directory.is_dir():
        raise ExportError(f"Output folder does not exist: {output_directory}")
    selected = [boundary for boundary in boundaries if boundary.selected]
    if not selected:
        raise ExportError("Select at least one photo to export.")
    staged: list[tuple[Path, Path, int, int]] = []
    created: list[Path] = []
    try:
        for index, boundary in enumerate(selected, start=1):
            if cancelled is not None and cancelled():
                raise OperationCancelled("Export cancelled.")
            if boundary.needs_review and not boundary.user_confirmed:
                raise ExportError(f"Photo {index} has an unconfirmed boundary.")
            crop = extract_photo(
                scan.image,
                boundary,
                auto_straighten=auto_straighten,
                trim_borders=trim_borders,
            )
            if brighten:
                tone = analyse_tone(crop)
                crop = apply_tone(
                    crop, tone, (brightness or {}).get(boundary.boundary_id, tone.automatic)
                )
            turns = (rotation or {}).get(boundary.boundary_id, 0)
            crop = rotate_photo(crop, turns)
            metadata = scan.metadata.sideways() if turns % 2 else scan.metadata
            encoded = encode_photo(crop, metadata, export_format)
            suffix = export_format.suffix
            with tempfile.NamedTemporaryFile(
                prefix=".photo-splitter-", suffix=suffix, dir=output_directory, delete=False
            ) as stream:
                temporary_path = Path(stream.name)
                target_path = _target_path(output_directory, scan_stem, index, suffix)
                staged.append((temporary_path, target_path, crop.shape[1], crop.shape[0]))
                stream.write(encoded)

        exported: list[ExportedPhoto] = []
        for temporary_path, target_path, width, height in staged:
            if cancelled is not None and cancelled():
                raise OperationCancelled("Export cancelled.")
            target_path = _link_unique(temporary_path, target_path)
            created.append(target_path)
            temporary_path.unlink()
            exported.append(ExportedPhoto(target_path, width, height))
        return tuple(exported)
    except (OSError, ValueError, cv2.error, OperationCancelled) as exc:
        for created_path in created:
            created_path.unlink(missing_ok=True)
        if isinstance(exc, (ExportError, OperationCancelled)):
            raise
        raise ExportError(f"Export failed: {exc}") from exc
    finally:
        for temporary_path, _, _, _ in staged:
            temporary_path.unlink(missing_ok=True)


def _target_path(directory: Path, scan_stem: str, index: int, suffix: str) -> Path:
    safe_stem = "".join(char if char.isalnum() or char in "-_ " else "_" for char in scan_stem).strip()
    return directory / f"{safe_stem or 'scan'}_photo_{index:03d}{suffix}"


def _link_unique(source: Path, path: Path) -> Path:
    candidate = path
    suffix = 1
    while True:
        try:
            os.link(source, candidate)
            return candidate
        except FileExistsError:
            candidate = path.with_name(f"{path.stem}_{suffix}{path.suffix}")
            suffix += 1
