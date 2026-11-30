"""Run a blocking call off the GUI thread."""
from __future__ import annotations

from PyQt6.QtCore import QThread, pyqtSignal


class Worker(QThread):
    done = pyqtSignal(object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            result = self._fn()
        except Exception as exc:  # surfaced to the UI, never crashes the event loop
            result = exc
        self.done.emit(result)
