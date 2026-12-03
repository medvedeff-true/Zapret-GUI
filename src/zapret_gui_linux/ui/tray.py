"""System tray icon."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from zapret_gui_linux.i18n import tr


class Tray(QSystemTrayIcon):
    def __init__(self, flags: Path, window):
        super().__init__(QIcon(str(flags / "tray-off.ico")), window)
        self._flags = flags
        self._window = window
        menu = QMenu()
        self.toggle_action = QAction(menu)
        self.show_action = QAction(menu)
        self.quit_action = QAction(menu)
        self.toggle_action.triggered.connect(window.toggle)
        self.show_action.triggered.connect(window.show_normal)
        self.quit_action.triggered.connect(window.quit_app)
        menu.addAction(self.toggle_action)
        menu.addAction(self.show_action)
        menu.addSeparator()
        menu.addAction(self.quit_action)
        self._menu = menu
        self.setContextMenu(menu)
        self.activated.connect(self._activated)
        self.retranslate(False)

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._window.show_normal()

    def retranslate(self, active: bool):
        self.toggle_action.setText(tr("disable") if active else tr("enable"))
        self.show_action.setText(tr("show"))
        self.quit_action.setText(tr("quit"))
        self.setToolTip(f"{tr('app_title')} — {tr('status_on') if active else tr('status_off')}")

    def set_active(self, active: bool):
        self.setIcon(QIcon(str(self._flags / ("tray-on.ico" if active else "tray-off.ico"))))
        self.retranslate(active)
