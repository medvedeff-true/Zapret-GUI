"""Editor for the four user lists."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QMessageBox, QPlainTextEdit, QTabWidget, QVBoxLayout,
)

from zapret_gui_linux.config import USER_LISTS, RequestError, normalize_list
from zapret_gui_linux.i18n import tr
from zapret_gui_linux.service_client import read_user_lists, write_user_list


class ListsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("lists_title"))
        self.resize(560, 460)
        self._editors: dict[str, QPlainTextEdit] = {}
        tabs = QTabWidget(self)
        current = read_user_lists()
        for name in USER_LISTS:
            editor = QPlainTextEdit(self)
            editor.setPlainText(current[name])
            editor.setPlaceholderText("example.com" if name.startswith("list-") else "1.2.3.4/24")
            tabs.addTab(editor, tr(name))
            self._editors[name] = editor
        buttons = QDialogButtonBox(self)
        buttons.addButton(tr("save"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(tr("close"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)
        self._tabs = tabs

    def _save(self):
        normalized = {}
        for index, name in enumerate(USER_LISTS):
            try:
                normalized[name] = normalize_list(name, self._editors[name].toPlainText())
            except RequestError as exc:
                self._tabs.setCurrentIndex(index)
                QMessageBox.warning(self, tr("error"), str(exc))
                return
        for name, text in normalized.items():
            write_user_list(name, text)
        self.accept()
