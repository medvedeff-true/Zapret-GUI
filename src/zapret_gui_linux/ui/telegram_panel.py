"""Telegram MTProto proxy controls (runs in the GUI process, no root)."""
from __future__ import annotations

import os
from pathlib import Path
import secrets

from PyQt6.QtCore import QSettings, QUrl
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QCheckBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout,
)

from zapret_gui.telegram_proxy import TelegramProxyController, TelegramProxyOptions
from zapret_gui_linux.i18n import tr
from zapret_gui_linux.ui.worker import Worker


def _log_path() -> str:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    path = Path(base) / "zapret-gui" / "telegram.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


class TelegramPanel(QGroupBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("zapret-gui", "zapret-gui")
        secret = self.settings.value("telegram/secret", "", str)
        if not secret:
            secret = secrets.token_hex(16)
            self.settings.setValue("telegram/secret", secret)
        self._secret = secret
        self.controller = TelegramProxyController(log_path=_log_path())
        self._worker: Worker | None = None

        self.enabled = QCheckBox()
        self.port = QSpinBox(minimum=1024, maximum=65535)
        self.port.setValue(self.settings.value("telegram/port", 1443, int))
        self.port_label = QLabel()
        self.link = QLineEdit(readOnly=True)
        self.copy_button = QPushButton()
        self.open_button = QPushButton()
        self.message = QLabel(wordWrap=True)

        row = QHBoxLayout()
        row.addWidget(self.enabled)
        row.addStretch(1)
        row.addWidget(self.port_label)
        row.addWidget(self.port)
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.open_button)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.link)
        layout.addLayout(buttons)
        layout.addWidget(self.message)

        self.enabled.toggled.connect(self._toggled)
        self.copy_button.clicked.connect(self._copy)
        self.open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.link.text())))
        self.retranslate()
        self._update_link()
        if self.settings.value("telegram/enabled", False, bool):
            self.enabled.setChecked(True)

    def options(self) -> TelegramProxyOptions:
        return TelegramProxyOptions(port=self.port.value(), secret=self._secret)

    def retranslate(self):
        self.setTitle(tr("telegram"))
        self.enabled.setText(tr("enable"))
        self.port_label.setText(tr("telegram_port"))
        self.copy_button.setText(tr("telegram_copy"))
        self.open_button.setText(tr("telegram_open"))

    def _update_link(self):
        running = self.controller.is_running()
        self.link.setText(self.options().link())
        self.link.setCursorPosition(0)
        self.port.setEnabled(not running and (self._worker is None or not self._worker.isRunning()))
        self.copy_button.setEnabled(running)
        self.open_button.setEnabled(running)

    def _toggled(self, checked: bool):
        self.settings.setValue("telegram/enabled", checked)
        self.settings.setValue("telegram/port", self.port.value())
        self.message.clear()
        self.enabled.setEnabled(False)
        options = self.options()
        fn = (lambda: self.controller.start(options=options)) if checked else self.controller.stop
        self._worker = Worker(fn, self)
        self._worker.done.connect(self._finished)
        self._worker.start()
        self._update_link()

    def _finished(self, result):
        self.enabled.setEnabled(True)
        if isinstance(result, Exception):
            self.message.setText(str(result))
            self.enabled.blockSignals(True)
            self.enabled.setChecked(self.controller.is_running())
            self.enabled.blockSignals(False)
        self._update_link()

    def _copy(self):
        QGuiApplication.clipboard().setText(self.link.text())
        self.message.setText(tr("telegram_copied"))

    def shutdown(self):
        if self.controller.is_running():
            self.controller.stop()
