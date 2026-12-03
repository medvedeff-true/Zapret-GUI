"""AI DNS controls: find working relays unprivileged, then let the helper write /etc/hosts."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from zapret_gui.ai_dns import GROUPS
from zapret_gui_linux.ai_dns import resolve
from zapret_gui_linux.hosts import HOSTS_FILE, current_block
from zapret_gui_linux.i18n import tr
from zapret_gui_linux.service_client import Result, ServiceClient
from zapret_gui_linux.ui.worker import Worker


class AiDnsPanel(QGroupBox):
    def __init__(self, client: ServiceClient, seed_file: Path, parent=None):
        super().__init__(parent)
        self.client = client
        self.seed_file = seed_file
        self.settings = QSettings("zapret-gui", "zapret-gui")
        self._worker: Worker | None = None
        self.enabled = QCheckBox()
        self.refresh_button = QPushButton()
        self.status = QLabel(wordWrap=True)
        row = QHBoxLayout()
        row.addWidget(self.enabled)
        row.addStretch(1)
        row.addWidget(self.refresh_button)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.status)
        self.enabled.blockSignals(True)
        self.enabled.setChecked(client.ai_dns_active())
        self.enabled.blockSignals(False)
        self.enabled.toggled.connect(self._toggled)
        self.refresh_button.clicked.connect(self._enable)
        self.retranslate()

    # --- display ------------------------------------------------------------
    def _statuses(self) -> dict:
        try:
            return json.loads(self.settings.value("ai_dns/status", "{}", str))
        except ValueError:
            return {}

    def retranslate(self):
        self.setTitle(tr("ai_dns"))
        self.enabled.setText(tr("enable"))
        self.refresh_button.setText(tr("ai_dns_refresh"))
        self._show()

    def _show(self, text: str | None = None):
        busy = self._worker is not None and self._worker.isRunning()
        self.refresh_button.setEnabled(self.enabled.isChecked() and not busy)
        self.enabled.setEnabled(not busy)
        if text is not None:
            self.status.setText(text)
            return
        if busy:
            self.status.setText(tr("ai_dns_searching"))
            return
        if not self.enabled.isChecked():
            self.status.setText(tr("ai_dns_off"))
            self.status.setToolTip("")
            return
        statuses = self._statuses()
        ok = [g.label for key, g in GROUPS.items() if statuses.get(key, {}).get("status") == "ok"]
        bad = [g.label for key, g in GROUPS.items() if statuses.get(key, {}).get("status") != "ok"]
        self.status.setText(tr("ai_dns_summary").format(ok=len(ok), total=len(GROUPS)))
        self.status.setToolTip("\n".join([*("✓ " + name for name in ok), *("✗ " + name for name in bad)]))

    # --- actions --------------------------------------------------------------
    def _toggled(self, checked: bool):
        if checked:
            self._enable()
        else:
            self._start(self.client.ai_dns_remove)

    def _enable(self):
        client, seed_file = self.client, self.seed_file

        def work():
            try:
                current = current_block(HOSTS_FILE.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                current = ""
            seed = seed_file.read_text(encoding="utf-8") if seed_file.is_file() else ""
            bundle, statuses = resolve(current, seed)
            if not bundle.strip():
                return Result(False, False, tr("ai_dns_none")), statuses
            return client.ai_dns_apply(bundle), statuses

        self._start(work)

    def _start(self, fn):
        self._worker = Worker(fn, self)
        self._worker.done.connect(self._finished)
        self._worker.start()
        self._show()

    def _finished(self, result):
        statuses = None
        if isinstance(result, tuple):
            result, statuses = result
        message = None
        if isinstance(result, Exception):
            message = str(result)
        elif isinstance(result, Result) and not result.ok:
            message = tr("cancelled") if result.cancelled else (result.message or tr("error"))
        elif statuses is not None:
            self.settings.setValue("ai_dns/status", json.dumps(
                {k: {"status": v.get("status")} for k, v in statuses.items()}))
        self._worker = None
        self.enabled.blockSignals(True)
        self.enabled.setChecked(self.client.ai_dns_active())
        self.enabled.blockSignals(False)
        self._show(message)
