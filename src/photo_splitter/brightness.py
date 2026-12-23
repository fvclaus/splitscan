from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from photo_splitter.tone import ToneProfile


class BrightnessSettings(QObject):
    """Brightening choices for the current scan, shared by the previews, the large view, and export."""

    changed = Signal()

    def __init__(self, enabled: bool, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = enabled
        self._manual: dict[str, int] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def manual(self) -> dict[str, int]:
        return dict(self._manual)

    def set_enabled(self, enabled: bool) -> None:
        if enabled != self._enabled:
            self._enabled = enabled
            self.changed.emit()

    def set_manual(self, boundary_id: str, amount: int) -> None:
        if self._manual.get(boundary_id) != amount:
            self._manual[boundary_id] = amount
            self.changed.emit()

    def reset(self, boundary_id: str) -> None:
        if self._manual.pop(boundary_id, None) is not None:
            self.changed.emit()

    def clear(self) -> None:
        if self._manual:
            self._manual.clear()
            self.changed.emit()

    def is_manual(self, boundary_id: str) -> bool:
        return boundary_id in self._manual

    def position(self, boundary_id: str, tone: ToneProfile) -> int:
        """Slider position, which is kept while brightening is switched off."""
        return self._manual.get(boundary_id, tone.automatic)

    def amount(self, boundary_id: str, tone: ToneProfile) -> int:
        return self.position(boundary_id, tone) if self._enabled else 0
