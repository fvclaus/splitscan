# SplitScan

## Goal

Split one flatbed scan containing several photos into individually deskewed, cropped JPEG or PNG files while preserving the original scan.

## Agreed scope

- Python desktop app with PySide6 UI, guided by the original Keepsake workspace in Figma file `hdIkkiu6AL9aADv5U48HlG`, node `4:1077`, now branded SplitScan.
- OpenCV contour detection first, with OpenCV watershed automatically attempted for likely touching-photo regions. Review watershed proposals before export. Keep a detector seam for future backends; SAM is deferred.
- Editable quadrilateral boundaries, add/select/deselect actions, corner-drag loupe at 3×, photo previews, auto-straighten and border-trim options.
- One open scan at a time, with batches worked through in order. Remember one output folder, the export format, and the brightening option between scans and app launches.
- Optional brightening of dark photos: one automatic curve per photo, adjustable with a slider. No color cast correction.
- Manual rotation in quarter turns, per photo or for all photos of a scan. No automatic orientation detection.
- Export selected photos at full pixel dimensions as JPEG (quality 100) or lossless PNG in the scan's bit depth, with its color profile and dpi. Never overwrite existing files.
- Process images locally. Supported inputs: JPEG, PNG, TIFF, BMP.

## Implementation status

The initial application is implemented: OpenCV detection/watershed, crop/export, remembered settings, and the Qt workspace with an editable-boundary loupe. Automated image-processing and offscreen Qt workflow tests pass; desktop startup has also been smoke-tested. See [README.md](./README.md) for setup, usage, and limitations.

## Known tuning need

Synthetic fixtures provide repeatable tests, but detection thresholds and the automatic brightening strength (`TARGET_MEDIAN` in `tone.py`) still need validation against representative real flatbed scans.
