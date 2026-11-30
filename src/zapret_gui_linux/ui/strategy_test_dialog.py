"""Run the helper's strategy test and show live results."""
from __future__ import annotations

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from zapret_gui_linux.i18n import tr
from zapret_gui_linux.probe import fetch_dpi_suite
from zapret_gui_linux.service_client import Result, ServiceClient


class _Runner(QThread):
    event = pyqtSignal(dict)
    finished_with = pyqtSignal(object)

    def __init__(self, client: ServiceClient, names: list[str], dpi: bool, parent=None):
        super().__init__(parent)
        self.client, self.names, self.dpi = client, names, dpi

    def run(self):
        try:
            suite = fetch_dpi_suite() if self.dpi else None
            result = self.client.test_strategies(self.names, self.event.emit, dpi=self.dpi, dpi_suite=suite)
        except Exception as exc:
            result = Result(False, False, str(exc))
        self.finished_with.emit(result)


class StrategyTestDialog(QDialog):
    def __init__(self, client: ServiceClient, names: list[str], parent=None):
        super().__init__(parent)
        self.client = client
        self.best: str | None = None
        self._rows: dict[str, int] = {}
        self.setWindowTitle(tr("test_title"))
        self.resize(640, 560)

        self.hint = QLabel(tr("test_hint"), wordWrap=True)
        self.progress = QProgressBar(maximum=len(names))
        self.progress.setValue(0)  # a fresh QProgressBar holds -1
        self._completed = 0
        self.state = QLabel()
        self.dpi = QCheckBox(tr("test_dpi"), checked=True)
        self.table = QTableWidget(len(names), 5)
        self.table.setHorizontalHeaderLabels([tr("col_strategy"), tr("col_result"), tr("col_dpi"),
                                              tr("col_latency"), tr("col_note")])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for row, name in enumerate(names):
            self._rows[name] = row
            self.table.setItem(row, 0, QTableWidgetItem(name))
        self.names = names
        self.start_button = QPushButton(tr("test_start"))
        self.start_button.clicked.connect(self._start)
        self.apply_button = QPushButton(tr("apply_best"), enabled=False)
        self.close_button = QPushButton(tr("cancel"))
        self.apply_button.clicked.connect(self.accept)
        self.close_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        for widget in (self.hint, self.dpi, self.progress, self.state, self.table):
            layout.addWidget(widget)
        layout.addLayout(buttons)
        self.runner: _Runner | None = None

    def _start(self):
        self.start_button.setEnabled(False)
        self.dpi.setEnabled(False)
        if not self.dpi.isChecked():
            self.table.hideColumn(2)
        self.runner = _Runner(self.client, self.names, self.dpi.isChecked(), self)
        self.runner.event.connect(self._event)
        self.runner.finished_with.connect(self._done)
        self.runner.start()

    def _set(self, row: int, col: int, text: str):
        self.table.setItem(row, col, QTableWidgetItem(text))

    def _event(self, event: dict):
        name = event.get("strategy")
        row = self._rows.get(name) if isinstance(name, str) else None
        if event.get("event") == "start" and row is not None:
            self.state.setText(tr("testing").format(i=event.get("index", 0) + 1, n=event.get("count", 0), name=name))
            self.table.scrollToItem(self.table.item(row, 0))
        elif event.get("event") == "result" and row is not None:
            self._completed += 1
            self.progress.setValue(self._completed)
            if event.get("error"):
                self._set(row, 1, "—")
                self._set(row, 4, str(event["error"])[:200])
            else:
                self._set(row, 1, f"{event.get('ok', 0)}/{event.get('total', 0)}")
                if "dpi_total" in event:
                    self._set(row, 2, f"{event.get('dpi_ok', 0)}/{event.get('dpi_total', 0)}")
                self._set(row, 3, f"{event.get('ms', 0)} ms")
                notes = [u.removeprefix("https://") for u in (event.get("failed") or [])[:4]]
                blocked = event.get("dpi_blocked") or []
                if blocked:
                    notes.append("DPI: " + ", ".join(blocked[:4]))
                self._set(row, 4, "; ".join(notes))
        elif event.get("event") == "done":
            self.best = event.get("best")

    def _done(self, result):
        self.close_button.setText(tr("close"))
        if isinstance(result, Result) and not result.ok:
            self.state.setText(tr("cancelled") if result.cancelled else (result.message or tr("error")))
            return
        if self.best and self.best in self._rows:
            row = self._rows[self.best]
            for col in range(5):
                item = self.table.item(row, col)
                if item is not None:
                    item.setBackground(QColor("#2e7d32"))
                    item.setForeground(QColor("white"))
            self.table.scrollToItem(self.table.item(row, 0))
            self.state.setText(tr("best_is").format(name=self.best))
            self.apply_button.setEnabled(True)
        else:
            self.state.setText(tr("no_best"))

    def done(self, code):
        if self.runner is not None and self.runner.isRunning():
            self.client.cancel_test()
            self.runner.wait(15000)
        super().done(code)
