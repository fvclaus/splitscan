"""Brighten dark photos with a curve that stretches the range, lifts midtones, and adds a gentle S."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

MAX_AMOUNT = 100
# The automatic amount brightens a photo until its median reaches this level.
TARGET_MEDIAN = 0.36
# Nearly black photos, such as night shots, stop here instead of turning into daylight.
MAX_AUTOMATIC = 75
# Stretch and contrast reach full strength at this fraction of the scale, the lift keeps growing.
RAMP = 0.4
STRONGEST_GAMMA = 2.6
CONTRAST = 2.0
# Print borders and leftover scanner background are ignored when measuring a photo.
MARGIN = 0.05


@dataclass(frozen=True)
class ToneProfile:
    """Measured levels of one photo, from 0 (black) to 1 (white)."""

    black: float = 0.0
    white: float = 1.0
    automatic: int = 0


def analyse_tone(image: np.ndarray) -> ToneProfile:
    height, width = image.shape[:2]
    top, left = int(height * MARGIN), int(width * MARGIN)
    gray = cv2.cvtColor(image[top : height - top, left : width - left], cv2.COLOR_BGR2GRAY)
    depth = _depth(gray.dtype)
    black, median, white = np.percentile(gray, (0.2, 50, 99.8)) / depth
    # The limits keep photos without real blacks or whites from being stretched to extremes.
    black, white = min(float(black), 0.12), max(float(white), 0.6)
    automatic = 0
    while automatic < MAX_AUTOMATIC and _curve(median, black, white, automatic) < TARGET_MEDIAN:
        automatic += 1
    return ToneProfile(black, white, automatic)


def apply_tone(image: np.ndarray, tone: ToneProfile, amount: int) -> np.ndarray:
    """Apply the same curve to all channels, so existing color casts are left alone."""
    if amount <= 0:
        return image
    depth = _depth(image.dtype)
    levels = _curve(np.arange(depth + 1) / depth, tone.black, tone.white, amount)
    table = np.round(levels * depth).astype(image.dtype)
    return cv2.LUT(image, table) if image.dtype == np.uint8 else np.take(table, image)


def _curve(levels, black: float, white: float, amount: int):
    strength = min(amount, MAX_AMOUNT) / MAX_AMOUNT
    ramp = min(1.0, strength / RAMP)
    low, high = black * ramp, 1 - (1 - white) * ramp
    stretched = np.clip((levels - low) / (high - low), 0, 1)
    lifted = stretched ** (1 / (1 + strength * (STRONGEST_GAMMA - 1)))
    steepness = CONTRAST * ramp
    if steepness == 0:
        return lifted
    start, end = _sigmoid(0, steepness), _sigmoid(1, steepness)
    return (_sigmoid(lifted, steepness) - start) / (end - start)


def _sigmoid(value, steepness: float):
    return 1 / (1 + np.exp(-steepness * (value - 0.5)))


def _depth(dtype: np.dtype) -> int:
    return int(np.iinfo(dtype).max)
