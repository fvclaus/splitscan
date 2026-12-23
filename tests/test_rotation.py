import cv2
import numpy as np
import pytest
from conftest import open_viewer, wait_for_job
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QToolButton

from photo_splitter.domain import PhotoBoundary
from photo_splitter.file_metadata import FileMetadata, read_metadata
from photo_splitter.imaging import ExportFormat, Scan, export_photos, extract_photo, rotate_photo
from photo_splitter.rotation import RotationSettings


def rotate_button(window, index):
    card = window.photo_grid._images[index].parentWidget()
    return next(
        button for button in card.findChildren(QToolButton) if "Rotate" in button.toolTip()
    )


def dimensions(window):
    return [label.text() for label in window.photo_grid._dimensions]


@pytest.mark.parametrize("turns", [0, 1, 2, 3])
def test_quarter_turns_go_clockwise_and_keep_every_pixel(turns):
    image = np.random.default_rng(0).integers(0, 65_535, (20, 30, 3), dtype=np.uint16)
    assert np.array_equal(rotate_photo(image, turns), np.rot90(image, -turns))


def test_four_turns_leave_no_edit_behind():
    settings = RotationSettings()
    for expected in (1, 2, 3, 0):
        settings.rotate(["a"])
        assert settings.turns("a") == expected
    assert not settings.turned


@pytest.mark.parametrize("export_format", list(ExportFormat))
def test_export_rotates_only_the_chosen_photo_and_its_resolution(tmp_path, export_format):
    image = np.random.default_rng(0).integers(0, 255, (180, 240, 3), dtype=np.uint8)
    corners = ((30, 25), (210, 25), (210, 155), (30, 155))
    turned, upright = PhotoBoundary(corners=corners), PhotoBoundary(corners=corners)
    exported = export_photos(
        Scan(image, FileMetadata(dpi=(600, 300))), (turned, upright), tmp_path, "scan",
        trim_borders=False, rotation={turned.boundary_id: 1}, export_format=export_format,
    )
    assert [(item.width, item.height) for item in exported] == [(130, 180), (180, 130)]
    resolutions = [read_metadata(item.path.read_bytes()).dpi for item in exported]
    assert resolutions[0] == pytest.approx((300, 600), abs=0.5)
    assert resolutions[1] == pytest.approx((600, 300), abs=0.5)
    if export_format is ExportFormat.PNG:
        expected = np.rot90(extract_photo(image, turned, trim_borders=False), -1)
        assert np.array_equal(cv2.imread(str(exported[0].path)), expected)


def test_card_button_rotates_one_photo_and_export_matches(app, window, tmp_path):
    before = dimensions(window)
    window.photo_grid._checks[1].setChecked(False)
    rotate_button(window, 0).click()
    width, height = before[0].removesuffix(" px").split(" × ")
    assert dimensions(window) == [f"{height} × {width} px", before[1]]
    picture = window.photo_grid._images[0].pixmap()
    assert picture.width() > picture.height()
    assert window.photo_grid.selected_indices() == (0,)
    assert window.export_button.text() == "Export 1 photo"
    window._export_selected()
    wait_for_job(app, window)
    (exported,) = tmp_path.glob("*.jpg")
    # The dark photo gets lighter from left to right, so a clockwise turn points that downwards.
    result = cv2.imread(str(exported), cv2.IMREAD_GRAYSCALE)
    assert result.shape == (int(width), int(height))
    assert result[-10].mean() > result[10].mean() + 30


def test_rotate_all_turns_every_photo(window):
    rotate_button(window, 0).click()
    window.rotate_all_button.click()
    assert [
        window._rotation.turns(item.boundary.boundary_id) for item in window.photo_grid.items
    ] == [2, 1]


def test_rotation_survives_corner_changes_and_resets_on_redetect(app, window, monkeypatch):
    window._boundaries_modified = False
    rotate_button(window, 0).click()
    answers = [QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *args: answers.pop(0))
    window._redetect()
    assert not window._working and window._rotation.turned

    view = window.scan_view
    view.activate_boundary(window._boundaries[0].boundary_id)
    corner = view._image_to_widget(*window._boundaries[0].corners[0]).toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=corner)
    QTest.mouseMove(view, corner + QPoint(12, 12))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=corner + QPoint(12, 12))
    wait_for_job(app, window)
    picture = window.photo_grid._images[0].pixmap()
    assert picture.width() > picture.height()

    window._redetect()
    wait_for_job(app, window)
    assert not answers and not window._rotation.turned


def test_large_view_rotates_by_button_and_key(app, window):
    viewer = open_viewer(app, window, 0)
    assert viewer._pixmap.width() < viewer._pixmap.height()
    QTest.keyClick(viewer, Qt.Key.Key_R)
    assert viewer._pixmap.width() > viewer._pixmap.height()
    viewer.rotate_button.click()
    assert window._rotation.turns(window.photo_grid.items[0].boundary.boundary_id) == 2
    viewer.close()
