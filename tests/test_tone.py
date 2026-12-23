import numpy as np
import pytest

from photo_splitter.tone import MAX_AUTOMATIC, TARGET_MEDIAN, ToneProfile, analyse_tone, apply_tone


def photo(low: float, high: float, dtype=np.uint8) -> np.ndarray:
    depth = np.iinfo(dtype).max
    ramp = np.linspace(low * depth, high * depth, 400).astype(dtype)
    return np.repeat(np.tile(ramp, (300, 1))[:, :, None], 3, axis=2)


def median(image: np.ndarray) -> float:
    return float(np.median(image)) / np.iinfo(image.dtype).max


@pytest.mark.parametrize("dtype", [np.uint8, np.uint16])
def test_dark_photo_is_lifted_to_the_target(dtype):
    dark = photo(0.02, 0.4, dtype)
    tone = analyse_tone(dark)
    assert 0 < tone.automatic < MAX_AUTOMATIC
    result = apply_tone(dark, tone, tone.automatic)
    assert result.dtype == dtype
    assert median(dark) < 0.25
    assert median(result) == pytest.approx(TARGET_MEDIAN, abs=0.03)


def test_bright_photo_is_left_alone():
    bright = photo(0.05, 0.95)
    tone = analyse_tone(bright)
    assert tone.automatic == 0
    assert apply_tone(bright, tone, tone.automatic) is bright


def test_nearly_black_photo_stops_at_the_automatic_limit():
    assert analyse_tone(photo(0.0, 0.05)).automatic == MAX_AUTOMATIC


def test_8_and_16_bit_versions_get_the_same_automatic_amount():
    eight = photo(0.02, 0.4)
    assert abs(
        analyse_tone(eight).automatic - analyse_tone(eight.astype(np.uint16) * 257).automatic
    ) <= 1


@pytest.mark.parametrize("tone", [
    ToneProfile(), ToneProfile(0.12, 0.6), ToneProfile(0.0, 0.6), ToneProfile(0.12, 1.0),
])
def test_every_amount_keeps_the_order_of_tones(tone):
    ramp = np.repeat(np.arange(256, dtype=np.uint8)[None, :, None], 3, axis=2)
    for amount in range(1, 101):
        levels = apply_tone(ramp, tone, amount)[0, :, 0].astype(int)
        assert (np.diff(levels) >= 0).all()
        assert levels[0] == 0 and levels[-1] == 255


def test_higher_amounts_are_brighter():
    dark = photo(0.02, 0.4)
    tone = analyse_tone(dark)
    medians = [median(apply_tone(dark, tone, amount)) for amount in range(0, 101, 10)]
    assert medians == sorted(medians)
    assert len(set(medians)) == len(medians)


def test_white_print_border_does_not_hide_that_a_photo_is_dark():
    dark = photo(0.02, 0.4)
    framed = dark.copy()
    framed[:8] = framed[-8:] = 255
    framed[:, :8] = framed[:, -8:] = 255
    assert abs(analyse_tone(framed).automatic - analyse_tone(dark).automatic) <= 3
