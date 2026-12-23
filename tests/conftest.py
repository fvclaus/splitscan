import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from photo_splitter import telemetry
from photo_splitter.imaging import ExportFormat
from photo_splitter.main_window import MainWindow
from photo_splitter.preferences import Preferences
from photo_splitter.widgets.photo_viewer import PhotoViewer


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    settings_path = tmp_path_factory.mktemp("qt-settings")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(settings_path))
    application = QApplication.instance() or QApplication([])
    yield application
    application.processEvents()


def wait_for_job(app, window):
    deadline = time.monotonic() + 10
    while window._working and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert not window._working


def open_viewer(app, window, index):
    QTest.mouseClick(window.photo_grid._images[index], Qt.MouseButton.LeftButton)
    app.processEvents()
    viewer = window.findChild(PhotoViewer)
    assert viewer is not None and viewer.isVisible()
    return viewer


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
