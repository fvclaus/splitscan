"""Color profile and resolution of image files, which OpenCV neither reads nor writes."""

from __future__ import annotations

from dataclasses import dataclass, replace
import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8"
TIFF_SIGNATURES = {b"II*\x00": "<", b"MM\x00*": ">"}
ICC_MARKER = b"ICC_PROFILE\x00"
EXIF_MARKER = b"Exif\x00\x00"
JPEG_ICC_CHUNK = 65_519
METERS_PER_INCH = 0.0254
CENTIMETERS_PER_INCH = 2.54

TIFF_X_RESOLUTION, TIFF_Y_RESOLUTION, TIFF_RESOLUTION_UNIT = 282, 283, 296
TIFF_ICC_PROFILE = 34675
TIFF_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}


@dataclass(frozen=True)
class FileMetadata:
    icc_profile: bytes | None = None
    dpi: tuple[float, float] | None = None

    def sideways(self) -> FileMetadata:
        """Metadata for the same picture after a quarter turn."""
        return replace(self, dpi=self.dpi[::-1] if self.dpi else None)


def read_metadata(data: bytes) -> FileMetadata:
    """Read what is present; damaged or unknown metadata never prevents opening a scan."""
    try:
        if data.startswith(PNG_SIGNATURE):
            profile, dpi = _read_png(data)
        elif data.startswith(JPEG_SIGNATURE):
            profile, dpi = _read_jpeg(data)
        elif data[:4] in TIFF_SIGNATURES:
            profile, dpi = _read_tiff(data)
        elif data.startswith(b"BM"):
            profile, dpi = None, _per_meter(*struct.unpack_from("<ii", data, 38))
        else:
            return FileMetadata()
    except (struct.error, zlib.error, IndexError, ValueError, ZeroDivisionError):
        return FileMetadata()
    return FileMetadata(profile if _is_rgb_profile(profile) else None, dpi)


def write_png_metadata(encoded: bytes, metadata: FileMetadata) -> bytes:
    chunks = b""
    if metadata.icc_profile is not None:
        chunks += _png_chunk(b"iCCP", b"ICC profile\x00\x00" + zlib.compress(metadata.icc_profile))
    if metadata.dpi is not None:
        x, y = (round(value / METERS_PER_INCH) for value in metadata.dpi)
        chunks += _png_chunk(b"pHYs", struct.pack(">IIB", x, y, 1))
    # Both chunks must precede the pixel data; the header chunk is always first and 25 bytes long.
    header_end = len(PNG_SIGNATURE) + 25
    return encoded[:header_end] + chunks + encoded[header_end:]


def write_jpeg_metadata(encoded: bytes, metadata: FileMetadata) -> bytes:
    """Fill in the JFIF header written by OpenCV and add the profile right after it."""
    if encoded[2:4] != b"\xff\xe0" or encoded[6:11] != b"JFIF\x00":
        raise ValueError("Expected a JPEG with a JFIF header.")
    header_end = 4 + struct.unpack_from(">H", encoded, 4)[0]
    header = bytearray(encoded[:header_end])
    if metadata.dpi is not None:
        x, y = (min(65_535, max(1, round(value))) for value in metadata.dpi)
        header[13:18] = struct.pack(">BHH", 1, x, y)
    segments = b""
    if metadata.icc_profile is not None:
        profile = metadata.icc_profile
        parts = [
            profile[start : start + JPEG_ICC_CHUNK]
            for start in range(0, len(profile), JPEG_ICC_CHUNK)
        ]
        if len(parts) <= 255:
            for number, part in enumerate(parts, start=1):
                payload = ICC_MARKER + bytes((number, len(parts))) + part
                segments += b"\xff\xe2" + struct.pack(">H", len(payload) + 2) + payload
    return bytes(header) + segments + encoded[header_end:]


def _is_rgb_profile(profile: bytes | None) -> bool:
    return (
        profile is not None
        and len(profile) >= 128
        and profile[16:20] == b"RGB "
        and profile[36:40] == b"acsp"
    )


def _resolution(x: float, y: float) -> tuple[float, float] | None:
    return (x, y) if x > 0 and y > 0 else None


def _per_meter(x: int, y: int) -> tuple[float, float] | None:
    return _resolution(x * METERS_PER_INCH, y * METERS_PER_INCH)


def _png_chunk(name: bytes, payload: bytes) -> bytes:
    checksum = zlib.crc32(name + payload)
    return struct.pack(">I", len(payload)) + name + payload + struct.pack(">I", checksum)


def _read_png(data: bytes):
    profile = dpi = None
    offset = len(PNG_SIGNATURE)
    while offset < len(data):
        length, name = struct.unpack_from(">I4s", data, offset)
        payload = data[offset + 8 : offset + 8 + length]
        if name == b"IDAT":
            break
        if name == b"iCCP":
            profile = zlib.decompress(payload[payload.index(b"\x00") + 2 :])
        elif name == b"pHYs":
            x, y, unit = struct.unpack(">IIB", payload)
            dpi = _per_meter(x, y) if unit == 1 else None
        offset += length + 12
    return profile, dpi


def _read_jpeg(data: bytes):
    parts: dict[int, bytes] = {}
    jfif_dpi = exif_dpi = None
    offset = 2
    while data[offset] == 0xFF and data[offset + 1] != 0xDA:
        if data[offset + 1] == 0xFF:
            offset += 1
            continue
        marker = data[offset + 1]
        length = struct.unpack_from(">H", data, offset + 2)[0]
        payload = data[offset + 4 : offset + 2 + length]
        if marker == 0xE0 and payload.startswith(b"JFIF\x00"):
            unit, x, y = struct.unpack_from(">BHH", payload, 7)
            scale = {1: 1.0, 2: CENTIMETERS_PER_INCH}.get(unit)
            jfif_dpi = _resolution(x * scale, y * scale) if scale else None
        elif marker == 0xE1 and payload.startswith(EXIF_MARKER):
            exif_dpi = _read_tiff(payload[len(EXIF_MARKER) :])[1]
        elif marker == 0xE2 and payload.startswith(ICC_MARKER):
            number = payload[len(ICC_MARKER)]
            parts[number] = payload[len(ICC_MARKER) + 2 :]
        offset += length + 2
    profile = b"".join(parts[number] for number in sorted(parts)) or None
    return profile, jfif_dpi or exif_dpi


def _read_tiff(data: bytes):
    order = TIFF_SIGNATURES[data[:4]]
    directory = struct.unpack_from(order + "I", data, 4)[0]
    count = struct.unpack_from(order + "H", data, directory)[0]
    fields = {}
    for index in range(count):
        entry = directory + 2 + index * 12
        tag, kind, length = struct.unpack_from(order + "HHI", data, entry)
        size = TIFF_TYPE_SIZES.get(kind, 0) * length
        start = entry + 8 if size <= 4 else struct.unpack_from(order + "I", data, entry + 8)[0]
        fields[tag] = start, size
    profile = dpi = None
    if TIFF_ICC_PROFILE in fields:
        start, size = fields[TIFF_ICC_PROFILE]
        profile = data[start : start + size]
    if TIFF_X_RESOLUTION in fields and TIFF_Y_RESOLUTION in fields:
        unit = 2
        if TIFF_RESOLUTION_UNIT in fields:
            unit = struct.unpack_from(order + "H", data, fields[TIFF_RESOLUTION_UNIT][0])[0]
        scale = {2: 1.0, 3: CENTIMETERS_PER_INCH}.get(unit)
        if scale:
            x, y = (
                numerator / denominator * scale
                for numerator, denominator in (
                    struct.unpack_from(order + "II", data, fields[tag][0])
                    for tag in (TIFF_X_RESOLUTION, TIFF_Y_RESOLUTION)
                )
            )
            dpi = _resolution(x, y)
    return profile, dpi
