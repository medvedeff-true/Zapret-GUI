"""Entry point: ``python -m zapret_gui_linux``."""
from __future__ import annotations

import os
from pathlib import Path
import sys

from zapret_gui_linux.paths import InstallPaths
from zapret_gui_linux.service_client import ServiceClient

REPO_RESOURCES = Path(__file__).resolve().parents[2] / "resources"


def resource_root() -> Path:
    """Directory holding ``flags/`` and ``core/`` for the running copy."""
    if os.environ.get("ZAPRET_GUI_DEV"):
        return REPO_RESOURCES
    appdir = os.environ.get("ZAPRET_GUI_APPDIR")
    if appdir:
        return Path(appdir) / "usr" / "share" / "zapret-gui"
    return InstallPaths.system().share_dir


def main() -> int:
    if os.geteuid() == 0:
        print("Do not run Zapret GUI as root; it asks for privileges when needed.", file=sys.stderr)
        return 1
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from zapret_gui_linux.i18n import tr
    from zapret_gui_linux.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("zapret-gui")
    app.setDesktopFileName("zapret-gui")
    app.setQuitOnLastWindowClosed(False)
    client = ServiceClient.for_runtime()
    if not client.helper_installed() and not client.is_appimage and not os.environ.get("ZAPRET_GUI_DEV"):
        QMessageBox.critical(None, tr("app_title"), tr("no_components"))
        return 1
    window = MainWindow(client, resource_root())
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
