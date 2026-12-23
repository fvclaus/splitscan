from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QObject, Signal


class RotationSettings(QObject):
    """Clockwise quarter turns for the current scan, shared by the previews, large view, and export."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._turns: dict[str, int] = {}

    @property
    def turned(self) -> dict[str, int]:
        """Quarter turns of all photos that are not in their original orientation."""
        return dict(self._turns)

    def turns(self, boundary_id: str) -> int:
        return self._turns.get(boundary_id, 0)

    def rotate(self, boundary_ids: Iterable[str]) -> None:
        for boundary_id in boundary_ids:
            turns = (self.turns(boundary_id) + 1) % 4
            if turns:
                self._turns[boundary_id] = turns
            else:
                del self._turns[boundary_id]
        self.changed.emit()

    def clear(self) -> None:
        if self._turns:
            self._turns.clear()
            self.changed.emit()
