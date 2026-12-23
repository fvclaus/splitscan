import time

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from photo_splitter import telemetry
from photo_splitter.imaging import ExportFormat
from photo_splitter.main_window import MainWindow
from photo_splitter.preferences import Preferences
from photo_splitter.widgets.brightness_slider import BrightnessControl
from photo_splitter.widgets.photo_viewer import PhotoViewer


def wait_for_job(app, window):
    deadline = time.monotonic() + 10
    while window._working and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert not window._working


def median(image: np.ndarray) -> float:
    return float(np.median(image)) / np.iinfo(image.dtype).max


@pytest.fixture
def scan_path(tmp_path):
    """A 16-bit scan with a dark photo on the left and a well exposed one on the right."""
    image = np.full((350, 500, 3), 61_000, np.uint16)
    dark = np.linspace(1_000, 20_000, 160)[None, :, None]
    bright = np.linspace(4_000, 56_000, 190)[None, :, None]
    image[40:280, 40:200] = dark
    image[65:255, 270:460] = bright
    path = tmp_path / "scan.tif"
    cv2.imwrite(str(path), image)
    return path


@pytest.fixture
def window(app, tmp_path, scan_path, monkeypatch):
    monkeypatch.setattr(telemetry, "capture_usage", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(
        QMessageBox, "warning", lambda *args: (_ for _ in ()).throw(AssertionError(args[-1]))
    )
    preferences = Preferences()
    preferences.set_brighten_photos(False)
    preferences.set_export_format(ExportFormat.JPEG)
    window = MainWindow()
    window.show()
    window._output_directory = tmp_path
    window._load_scan(scan_path)
    wait_for_job(app, window)
    window._confirm_all_boundaries()
    wait_for_job(app, window)
    assert len(window.photo_grid.items) == 2
    yield window
    window.close()


def sliders(window):
    return [
        control.slider for control in window.photo_grid._content.findChildren(BrightnessControl)
    ][-2:]


def shown_level(window, index):
    image = window.photo_grid._images[index].pixmap().toImage()
    return image.pixelColor(image.width() // 2, image.height() // 2).lightness()


def test_checkbox_starts_off_and_is_remembered(window):
    assert not window.brighten_photos.isChecked()
    assert not any(slider.isEnabled() for slider in sliders(window))
    window.brighten_photos.click()
    assert Preferences().brighten_photos()
    second = MainWindow()
    assert second.brighten_photos.isChecked()
    second.close()


def test_checkbox_brightens_only_the_dark_photo_without_losing_selection(window):
    before = [shown_level(window, index) for index in (0, 1)]
    window.photo_grid._checks[1].setChecked(False)
    window.brighten_photos.click()
    dark, bright = sliders(window)
    assert dark.isEnabled() and dark.value() == dark.mark > 0
    assert bright.value() == bright.mark == 0
    assert shown_level(window, 0) > before[0] + 30
    assert shown_level(window, 1) == before[1]
    assert window.photo_grid.selected_indices() == (0,)


def test_hand_set_value_survives_checkbox_and_corner_changes(app, window):
    window.brighten_photos.click()
    sliders(window)[0].setValue(90)
    level = shown_level(window, 0)
    window.brighten_photos.click()
    assert shown_level(window, 0) < level
    assert sliders(window)[0].value() == 90
    window.brighten_photos.click()
    assert shown_level(window, 0) == level

    view = window.scan_view
    view.activate_boundary(window._boundaries[0].boundary_id)
    corner = view._image_to_widget(*window._boundaries[0].corners[0]).toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=corner)
    QTest.mouseMove(view, corner + QPoint(12, 12))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=corner + QPoint(12, 12))
    wait_for_job(app, window)
    app.sendPostedEvents(None, 52)
    assert sliders(window)[0].value() == 90


def test_double_click_returns_to_automatic(window):
    window.brighten_photos.click()
    slider = sliders(window)[0]
    slider.setValue(95)
    assert window._brightness.manual
    QTest.mouseDClick(slider, Qt.MouseButton.LeftButton)
    assert slider.value() == slider.mark
    assert not window._brightness.manual


def test_redetect_asks_before_discarding_brightness_and_resets_it(app, window, monkeypatch):
    window._boundaries_modified = False
    window.brighten_photos.click()
    sliders(window)[0].setValue(90)
    answers = [QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes]
    questions = []
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args: (questions.append(args[2]), answers.pop(0))[1]
    )
    window._redetect()
    assert not window._working and window._brightness.manual
    window._redetect()
    wait_for_job(app, window)
    assert len(questions) == 2 and "brightness" in questions[0]
    assert not window._brightness.manual


def test_export_matches_the_preview_in_16_bit_png(app, window, tmp_path):
    window.brighten_photos.click()
    window.format_combo.setCurrentIndex(1)
    assert "16-bit" in window.export_description.text()
    assert Preferences().export_format() is ExportFormat.PNG
    sliders(window)[1].setValue(60)
    window._export_selected()
    wait_for_job(app, window)
    dark, bright = (cv2.imread(str(path), -1) for path in sorted(tmp_path.glob("*.png")))
    assert dark.dtype == bright.dtype == np.uint16
    assert median(dark) == pytest.approx(0.36, abs=0.04)
    assert median(bright) > 0.6
    for index, exported in enumerate((dark, bright)):
        assert shown_level(window, index) / 255 == pytest.approx(median(exported), abs=0.03)


def open_viewer(app, window, index):
    QTest.mouseClick(window.photo_grid._images[index], Qt.MouseButton.LeftButton)
    app.processEvents()
    viewer = window.findChild(PhotoViewer)
    assert viewer is not None and viewer.isVisible()
    return viewer


def test_large_view_navigates_adjusts_and_closes_by_keyboard(app, window):
    window.brighten_photos.click()
    viewer = open_viewer(app, window, 0)
    assert viewer.windowTitle() == "Photo 01 of 02"
    assert not viewer.previous_button.isEnabled()
    QTest.keyClick(viewer, Qt.Key.Key_Right)
    assert viewer.index == 1
    QTest.keyClick(viewer, Qt.Key.Key_Right)
    assert viewer.index == 1
    QTest.keyClick(viewer, Qt.Key.Key_Up)
    assert viewer.brightness.slider.value() == 5
    assert sliders(window)[1].value() == 5
    QTest.keyClick(viewer, Qt.Key.Key_Left)
    assert viewer.index == 0
    assert not viewer.image_label.pixmap().isNull()
    QTest.keyClick(viewer, Qt.Key.Key_Escape)
    assert not viewer.isVisible()


def test_large_view_opens_by_keyboard_and_does_not_adjust_while_off(app, window):
    QTest.keyClick(window.photo_grid._images[0], Qt.Key.Key_Return)
    app.processEvents()
    viewer = window.findChild(PhotoViewer)
    QTest.keyClick(viewer, Qt.Key.Key_Up)
    assert not window._brightness.manual
    viewer.close()


@pytest.mark.parametrize("width", [800, 1199, 1200, 1440])
def test_panels_fit_the_window_at_every_width(app, window, width):
    window.resize(width, 800)
    for _ in range(3):
        app.processEvents()
    assert window.panes.width() <= window.panes_scroll.viewport().width()
    for panel in (window.source_panel, window.center_panel, window.results_panel):
        assert panel.height() >= panel.minimumSizeHint().height()
        assert panel.width() >= panel.minimumSizeHint().width()
    for image in window.photo_grid._images:
        assert image.pixmap().width() <= image.width() * image.devicePixelRatioF()
