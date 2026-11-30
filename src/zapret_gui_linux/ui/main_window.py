"""Main window of the Linux edition."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSettings, Qt, QTimer
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget,
)

from zapret_gui_linux import i18n
from zapret_gui_linux.config import GAME_FILTER_MODES, ApplyRequest, GameFilter
from zapret_gui_linux.engine import check_strategies
from zapret_gui_linux.i18n import tr
from zapret_gui_linux.service_client import Result, ServiceClient, read_user_lists
from zapret_gui_linux.strategy import list_strategies
from zapret_gui_linux.ui.lists_dialog import ListsDialog
from zapret_gui_linux.ui.telegram_panel import TelegramPanel
from zapret_gui_linux.ui.ai_dns_panel import AiDnsPanel
from zapret_gui_linux.ui.strategy_test_dialog import StrategyTestDialog
from zapret_gui_linux.ui.tray import Tray
from zapret_gui_linux.ui.worker import Worker

POLL_MS = 3000


class MainWindow(QWidget):
    def __init__(self, client: ServiceClient, resources: Path):
        super().__init__()
        self.client = client
        self.flags = resources / "flags"
        self.settings = QSettings("zapret-gui", "zapret-gui")
        i18n.set_language(self.settings.value("language", i18n.language(), str))
        self._active = False
        self._busy = False
        self._worker: Worker | None = None
        self._quitting = False
        self.before_apply = None  # hook: callable() -> bool, used by the AppImage installer

        self.setWindowIcon(QIcon(str(self.flags / "Z.ico")))
        self.setFixedSize(440, 760)

        self.logo = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.status = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.message = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        self.message.setStyleSheet("color: #c0392b;")

        self.strategy = QComboBox()
        self.strategy.addItems(list_strategies(resources / "core"))
        saved = self.settings.value("strategy", "general", str)
        if self.strategy.findText(saved) >= 0:
            self.strategy.setCurrentText(saved)

        self.game_filter = QComboBox()
        self.game_filter.addItems([""] * len(GAME_FILTER_MODES))
        mode = self.settings.value("game_filter", "off", str)
        self.game_filter.setCurrentIndex(GAME_FILTER_MODES.index(mode) if mode in GAME_FILTER_MODES else 0)

        self.autostart = QCheckBox()
        self.autostart.setChecked(self.settings.value("autostart", False, bool))

        self.toggle_button = QPushButton()
        self.toggle_button.setMinimumHeight(56)
        self.toggle_button.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.toggle_button.clicked.connect(self.toggle)

        self.lists_button = QPushButton()
        self.lists_button.clicked.connect(self._edit_lists)
        self.test_button = QPushButton()
        self.test_button.clicked.connect(self._test_strategies)

        self.lang_button = QToolButton()
        self.lang_button.clicked.connect(self._switch_language)

        self.strategy_label = QLabel()
        self.game_filter_label = QLabel()
        self.form = QFormLayout()
        self.form.addRow(self.strategy_label, self.strategy)
        self.form.addRow(self.game_filter_label, self.game_filter)
        self.form.addRow(self.autostart)

        self.extra = QVBoxLayout()  # Telegram panel and AppImage controls are added here
        self.telegram = TelegramPanel(self)
        self.extra.addWidget(self.telegram)
        self.ai_dns = AiDnsPanel(client, resources / "core" / "lists" / "dns_malw_hosts_seed.txt", self)
        self.extra.addWidget(self.ai_dns)
        self.uninstall_button = None
        if client.is_appimage:
            self.before_apply = self._ensure_components
            self.uninstall_button = QPushButton()
            self.uninstall_button.clicked.connect(self._uninstall_components)
            self.extra.addWidget(self.uninstall_button)

        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.lang_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.logo)
        layout.addWidget(self.status)
        layout.addWidget(self.toggle_button)
        layout.addLayout(self.form)
        buttons = QHBoxLayout()
        buttons.addWidget(self.lists_button)
        buttons.addWidget(self.test_button)
        layout.addLayout(buttons)
        layout.addLayout(self.extra)
        layout.addStretch(1)
        layout.addWidget(self.message)

        self.strategy.currentTextChanged.connect(self._settings_changed)
        self.game_filter.currentIndexChanged.connect(self._settings_changed)
        self.autostart.toggled.connect(self._settings_changed)

        self.tray = Tray(self.flags, self) if QSystemTrayIcon.isSystemTrayAvailable() else None
        if self.tray:
            self.tray.show()

        self._resources = resources
        self._expect_active = False
        self._checker: Worker | None = None
        self._check_strategies()

        self.timer = QTimer(self, interval=POLL_MS)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.retranslate()
        self.refresh()

    # --- state -----------------------------------------------------------
    def request(self) -> ApplyRequest:
        return ApplyRequest(
            strategy=self.strategy.currentText(),
            game_filter=GameFilter(GAME_FILTER_MODES[self.game_filter.currentIndex()]),
            autostart=self.autostart.isChecked(),
            user_lists=read_user_lists(),
        )

    def refresh(self):
        if not self._busy:
            self._set_active(self.client.is_active())

    def _set_active(self, active: bool):
        self._active = active
        self.logo.setPixmap(QPixmap(str(self.flags / ("z-green.png" if active else "z-red.png"))).scaled(
            96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.retranslate()
        if self.tray:
            self.tray.set_active(active)

    def retranslate(self):
        self.setWindowTitle(tr("app_title"))
        self.status.setText(tr("status_busy") if self._busy else tr("status_on") if self._active else tr("status_off"))
        self.toggle_button.setText(tr("disable") if self._active else tr("enable"))
        self.toggle_button.setEnabled(not self._busy)
        self.strategy_label.setText(tr("strategy"))
        self.game_filter_label.setText(tr("game_filter"))
        for index, mode in enumerate(GAME_FILTER_MODES):
            self.game_filter.setItemText(index, tr(f"gf_{mode}"))
        self.autostart.setText(tr("autostart"))
        self.lists_button.setText(tr("lists"))
        self.test_button.setText(tr("test_strategies"))
        self.test_button.setEnabled(not self._busy)
        if self.uninstall_button is not None:
            self.uninstall_button.setText(tr("uninstall_components"))
            self.uninstall_button.setVisible(self.client.helper_installed())
        self.lang_button.setIcon(QIcon(str(self.flags / ("en.png" if i18n.language() == "ru" else "ru.png"))))
        self.lang_button.setToolTip(tr("language"))
        if self.tray:
            self.tray.retranslate(self._active)
        for child in self.findChildren(QWidget):
            if hasattr(child, "retranslate") and child is not self:
                child.retranslate()

    # --- strategy availability --------------------------------------------
    def _nfqws_for_check(self) -> Path | None:
        candidates = [self.client.paths.nfqws]
        if self.client.appdir is not None:
            candidates.insert(0, self.client.appdir / "usr/libexec/zapret-gui/nfqws")
        return next((c for c in candidates if c.is_file()), None)

    def _check_strategies(self):
        nfqws = self._nfqws_for_check()
        if nfqws is None:
            return
        names = [self.strategy.itemText(i) for i in range(self.strategy.count())]
        core = self._resources / "core"
        self._checker = Worker(lambda: check_strategies(nfqws, core, names), self)
        self._checker.done.connect(self._strategies_checked)
        self._checker.start()

    def _strategies_checked(self, failures):
        if not isinstance(failures, dict):
            return
        model = self.strategy.model()
        for index in range(self.strategy.count()):
            reason = failures.get(self.strategy.itemText(index))
            if reason:
                model.item(index).setEnabled(False)
                self.strategy.setItemData(index, reason.splitlines()[-1] if reason else "",
                                          Qt.ItemDataRole.ToolTipRole)
        if failures.get(self.strategy.currentText()):
            for index in range(self.strategy.count()):
                if model.item(index).isEnabled():
                    self.strategy.setCurrentIndex(index)
                    break

    def _verify_running(self):
        if self._busy or not self._expect_active:
            return
        self._expect_active = False
        if not self.client.is_active():
            log = self.client.status().get("log") or []
            self.message.setText("\n".join(log[-3:]) or tr("error"))
            self._set_active(False)

    # --- actions ---------------------------------------------------------
    def _run(self, fn):
        if self._busy:
            return
        self._busy = True
        self.message.clear()
        self.retranslate()
        self._worker = Worker(fn, self)
        self._worker.done.connect(self._finished)
        self._worker.start()

    def _finished(self, result):
        self._busy = False
        if isinstance(result, Exception):
            self.message.setText(str(result))
        elif isinstance(result, Result) and not result.ok:
            self.message.setText(tr("cancelled") if result.cancelled else (result.message or tr("error")))
        elif self._expect_active:
            # systemctl restart returns before nfqws can fail; check it is still up.
            QTimer.singleShot(2500, self._verify_running)
        self._set_active(self.client.is_active())

    def apply(self):
        if self.before_apply is not None and not self.before_apply():
            return
        req = self.request()
        self._expect_active = True
        self._run(lambda: self.client.apply(req))

    # --- AppImage system components --------------------------------------
    def _ensure_components(self) -> bool:
        if self.client.helper_installed():
            return True
        answer = QMessageBox.question(self, tr("app_title"), tr("install_components_q"))
        if answer == QMessageBox.StandardButton.Yes:
            self._run(self.client.install_system)
            self._worker.done.connect(self._after_install)
        return False

    def _after_install(self, result):
        if isinstance(result, Result) and result.ok:
            QTimer.singleShot(0, self.apply)

    def _uninstall_components(self):
        answer = QMessageBox.question(self, tr("app_title"), tr("uninstall_components_q"))
        if answer == QMessageBox.StandardButton.Yes:
            self._run(self.client.uninstall_system)

    def toggle(self):
        if self._active:
            self._expect_active = False
            self._run(self.client.stop)
        else:
            self.apply()

    def _settings_changed(self, *_):
        self.settings.setValue("strategy", self.strategy.currentText())
        self.settings.setValue("game_filter", GAME_FILTER_MODES[self.game_filter.currentIndex()])
        self.settings.setValue("autostart", self.autostart.isChecked())
        if self._active:
            self.apply()

    def _edit_lists(self):
        if ListsDialog(self).exec() and self._active:
            self.apply()

    def _test_strategies(self):
        if self.before_apply is not None and not self.before_apply():
            return
        model = self.strategy.model()
        names = [self.strategy.itemText(i) for i in range(self.strategy.count()) if model.item(i).isEnabled()]
        dialog = StrategyTestDialog(self.client, names, self)
        self.timer.stop()
        try:
            accepted = dialog.exec() and dialog.best
        finally:
            self.timer.start()
        if accepted:
            self.strategy.blockSignals(True)
            self.strategy.setCurrentText(dialog.best)
            self.strategy.blockSignals(False)
            self.settings.setValue("strategy", dialog.best)
            self.apply()
        else:
            self.refresh()

    def _switch_language(self):
        i18n.set_language("en" if i18n.language() == "ru" else "ru")
        self.settings.setValue("language", i18n.language())
        self.retranslate()

    # --- window/tray -----------------------------------------------------
    def show_normal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self._quitting = True
        self.telegram.shutdown()
        QApplication.instance().quit()

    def closeEvent(self, event):
        if self.tray and not self._quitting:
            event.ignore()
            self.hide()
            return
        self._quitting = True
        self.telegram.shutdown()
        QApplication.instance().quit()
        event.accept()

    def show_error(self, text: str):
        QMessageBox.critical(self, tr("error"), text)
