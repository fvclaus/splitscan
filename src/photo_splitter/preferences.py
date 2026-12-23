from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

from photo_splitter.imaging import ExportFormat


class Preferences:
    def __init__(self) -> None:
        self._settings = QSettings(
            QSettings.defaultFormat(), QSettings.Scope.UserScope, "Keepsake", "PhotoSplitter"
        )

    def output_directory(self) -> Path | None:
        value = self._settings.value("output_directory", "", type=str)
        if not value:
            return None
        path = Path(value).expanduser()
        return path if path.is_dir() else None

    def set_output_directory(self, path: Path) -> None:
        if not path.is_dir():
            raise NotADirectoryError(f"Output folder does not exist: {path}")
        self._settings.setValue("output_directory", str(path.resolve()))
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            raise OSError("Could not persist the output folder in application settings.")

    def detection_threshold(self) -> int:
        value = self._settings.value("detection_threshold", 18, type=int)
        return min(80, max(1, value))

    def set_detection_threshold(self, value: int) -> None:
        if not 1 <= value <= 80:
            raise ValueError("Detection threshold must be between 1 and 80.")
        self._settings.setValue("detection_threshold", value)

    def brighten_photos(self) -> bool:
        return self._settings.value("brighten_photos", False, type=bool)

    def set_brighten_photos(self, enabled: bool) -> None:
        self._settings.setValue("brighten_photos", enabled)

    def export_format(self) -> ExportFormat:
        try:
            return ExportFormat(self._settings.value("export_format", "", type=str))
        except ValueError:
            return ExportFormat.JPEG

    def set_export_format(self, export_format: ExportFormat) -> None:
        self._settings.setValue("export_format", export_format.value)

    def crash_reporting(self) -> bool:
        return self._settings.value("crash_reporting", False, type=bool)

    def usage_statistics(self) -> bool:
        return self._settings.value("usage_statistics", False, type=bool)

    def privacy_choices_saved(self) -> bool:
        return self._settings.value("privacy_choices_saved", False, type=bool)

    def set_privacy_choices(self, usage: bool, crashes: bool) -> None:
        values = {
            "usage_statistics": usage,
            "crash_reporting": crashes,
            "privacy_choices_saved": True,
        }
        previous = {key: self._settings.value(key, False, type=bool) for key in values}
        for key, value in values.items():
            self._settings.setValue(key, value)
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            for key, value in previous.items():
                self._settings.setValue(key, value)
            self._settings.sync()
            if self._settings.status() != QSettings.Status.NoError:
                raise OSError("Could not save privacy choices or restore the previous saved choices.")
            raise OSError("Could not save privacy choices.")

    def set_crash_reporting(self, enabled: bool) -> None:
        previous = self.crash_reporting()
        self._settings.setValue("crash_reporting", enabled)
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            self._settings.setValue("crash_reporting", previous)
            raise OSError("Could not save crash-reporting preference.")
