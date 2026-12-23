import struct

import cv2
import numpy as np
import pytest
from PySide6.QtGui import QColorSpace, QImage, QImageReader

from photo_splitter.color import to_8bit, to_display
from photo_splitter.domain import PhotoBoundary
from photo_splitter.file_metadata import (
    JPEG_ICC_CHUNK,
    FileMetadata,
    read_metadata,
    write_jpeg_metadata,
    write_png_metadata,
)
from photo_splitter.imaging import ExportFormat, Scan, export_photos, read_scan

ADOBE_RGB = QColorSpace(QColorSpace.NamedColorSpace.AdobeRgb)
PROFILE = bytes(ADOBE_RGB.iccProfile())


def pixels() -> np.ndarray:
    image = np.zeros((120, 160, 3), np.uint8)
    image[:] = (60, 160, 40)
    return image


def encoded(suffix: str) -> bytes:
    return cv2.imencode(suffix, pixels())[1].tobytes()


@pytest.fixture(params=["tif", "png", "jpg"])
def tagged_scan(request, tmp_path):
    """A scan written by Qt, so reading is not tested against our own writer."""
    path = tmp_path / f"scan.{request.param}"
    rgb = pixels()[:, :, ::-1].copy()
    image = QImage(rgb.data, 160, 120, 480, QImage.Format.Format_RGB888)
    image.setColorSpace(ADOBE_RGB)
    image.setDotsPerMeterX(23_622)
    image.setDotsPerMeterY(23_622)
    assert image.save(str(path), quality=100)
    return path


def test_profile_and_resolution_are_read(tagged_scan):
    metadata = read_scan(tagged_scan).metadata
    assert metadata.icc_profile == PROFILE
    assert metadata.dpi == pytest.approx((600, 600), abs=0.5)


@pytest.mark.parametrize("export_format", list(ExportFormat))
def test_exports_carry_profile_and_resolution(tagged_scan, tmp_path, export_format):
    boundary = PhotoBoundary(corners=((10, 10), (150, 10), (150, 110), (10, 110)))
    exported = export_photos(
        read_scan(tagged_scan), (boundary,), tmp_path, "out", export_format=export_format
    )
    reader = QImageReader(str(exported[0].path))
    image = reader.read()
    assert not image.isNull(), reader.errorString()
    assert image.colorSpace() == ADOBE_RGB
    assert image.dotsPerMeterX() == pytest.approx(23_622, abs=2)
    assert cv2.imread(str(exported[0].path)).shape[:2] == (image.height(), image.width())


@pytest.mark.parametrize(
    ("suffix", "write"), [(".jpg", write_jpeg_metadata), (".png", write_png_metadata)]
)
def test_missing_metadata_leaves_the_file_unchanged(suffix, write):
    data = encoded(suffix)
    assert write(data, FileMetadata()) == data


def test_large_profile_is_split_across_jpeg_segments():
    profile = PROFILE + bytes(range(256)) * (JPEG_ICC_CHUNK * 2 // 256 + 1)
    data = write_jpeg_metadata(encoded(".jpg"), FileMetadata(icc_profile=profile))
    assert data.count(b"ICC_PROFILE\x00") == 3
    assert read_metadata(data).icc_profile == profile
    assert np.array_equal(
        cv2.imdecode(np.frombuffer(data, np.uint8), 1),
        cv2.imdecode(np.frombuffer(encoded(".jpg"), np.uint8), 1),
    )


@pytest.mark.parametrize("order", ["<", ">"])
def test_tiff_resolution_in_centimeters_and_both_byte_orders(order):
    signature = b"II*\x00" if order == "<" else b"MM\x00*"
    entries = [
        struct.pack(order + "HHII", 282, 5, 1, 50),
        struct.pack(order + "HHII", 283, 5, 1, 50),
        struct.pack(order + "HHIHH", 296, 3, 1, 3, 0),
    ]
    data = signature + struct.pack(order + "IH", 8, len(entries)) + b"".join(entries)
    data = data.ljust(50, b"\x00") + struct.pack(order + "II", 1181, 10)
    assert read_metadata(data).dpi == pytest.approx((300, 300), abs=0.1)


def test_jpeg_resolution_falls_back_to_exif():
    tiff = b"II*\x00" + struct.pack("<IH", 8, 2)
    tiff += struct.pack("<HHII", 282, 5, 1, 40) + struct.pack("<HHII", 283, 5, 1, 40)
    exif = b"Exif\x00\x00" + tiff.ljust(40, b"\x00") + struct.pack("<II", 1200, 1)
    data = encoded(".jpg")
    segment = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    assert read_metadata(data[:20] + segment + data[20:]).dpi == (1200, 1200)


def test_bmp_resolution_is_read():
    data = bytearray(encoded(".bmp"))
    struct.pack_into("<ii", data, 38, 11_811, 11_811)
    assert read_metadata(bytes(data)).dpi == pytest.approx((300, 300), abs=0.1)


def test_grayscale_profile_is_not_carried_over():
    gray = PROFILE[:16] + b"GRAY" + PROFILE[20:]
    data = write_png_metadata(encoded(".png"), FileMetadata(icc_profile=gray))
    assert read_metadata(data).icc_profile is None


@pytest.mark.parametrize("suffix", [".png", ".jpg", ".tif", ".bmp"])
def test_truncated_files_never_raise(suffix):
    data = encoded(suffix)
    if suffix == ".png":
        data = write_png_metadata(data, FileMetadata(PROFILE, (300, 300)))
    elif suffix == ".jpg":
        data = write_jpeg_metadata(data, FileMetadata(PROFILE, (300, 300)))
    for length in range(0, min(len(data), 1_200)):
        read_metadata(data[:length])


def test_display_converts_profiled_colors_to_srgb():
    converted = to_display(pixels(), PROFILE)
    assert converted[0, 0].tolist() == pytest.approx([47, 161, 0], abs=1)


def test_display_reuses_pixels_that_need_no_conversion():
    image = pixels()
    srgb = bytes(QColorSpace(QColorSpace.NamedColorSpace.SRgb).iccProfile())
    assert Scan(image).display is image
    assert to_display(image, srgb) is image
    assert to_display(image, PROFILE[:40] + b"broken" * 40) is image


def test_16_bit_conversion_keeps_black_and_white():
    image = np.array([[[0, 32_896, 65_535]]], np.uint16)
    assert to_8bit(image)[0, 0].tolist() == [0, 128, 255]
