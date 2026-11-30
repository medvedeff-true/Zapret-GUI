import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zapret_gui_linux import i18n
from zapret_gui_linux.config import ApplyRequest, GameFilter, request_to_json
from zapret_gui_linux.paths import InstallPaths
from zapret_gui_linux.service_client import Result, ServiceClient, read_user_lists, user_lists_dir, write_user_list

REQ = ApplyRequest("general", GameFilter(), False, {})


class Runner:
    def __init__(self, code=0, stderr="", stdout=""):
        self.code, self.stderr, self.stdout, self.calls = code, stderr, stdout, []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, self.code, self.stdout, self.stderr)


class ServiceClientTests(unittest.TestCase):
    def test_apply_sends_json_on_stdin(self):
        run = Runner()
        result = ServiceClient(InstallPaths.system(), run=run).apply(REQ)
        self.assertEqual(result, Result(True, False, ""))
        argv, kwargs = run.calls[0]
        self.assertEqual(argv, ["pkexec", "/usr/libexec/zapret-gui/zapret-gui-helper", "apply"])
        self.assertEqual(kwargs["input"], request_to_json(REQ))
        self.assertEqual(kwargs["timeout"], 60)

    def test_pkexec_cancel_is_reported_not_raised(self):
        for code in (126, 127):
            result = ServiceClient(InstallPaths.system(), run=Runner(code)).apply(REQ)
            self.assertFalse(result.ok)
            self.assertTrue(result.cancelled)

    def test_helper_error_message_is_surfaced(self):
        result = ServiceClient(InstallPaths.system(), run=Runner(2, "ipset-all-user.txt: line 3: invalid")).apply(REQ)
        self.assertEqual((result.ok, result.cancelled), (False, False))
        self.assertIn("line 3", result.message)

    def test_missing_pkexec_is_reported(self):
        def run(argv, **kwargs):
            raise FileNotFoundError("pkexec")
        result = ServiceClient(InstallPaths.system(), run=run).stop()
        self.assertFalse(result.ok)
        self.assertIn("pkexec", result.message)

    def test_is_active_uses_systemctl_without_root(self):
        run = Runner(0)
        self.assertTrue(ServiceClient(InstallPaths.appimage(), run=run).is_active())
        self.assertEqual(run.calls[0][0], ["systemctl", "is-active", "--quiet", "zapret-gui-appimage.service"])
        self.assertFalse(ServiceClient(InstallPaths.system(), run=Runner(3)).is_active())

    def test_user_lists_live_in_xdg_config(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            self.assertEqual(user_lists_dir(), Path(tmp) / "zapret-gui" / "lists")
            write_user_list("list-general-user.txt", "a.com\n")
            lists = read_user_lists()
            self.assertEqual(lists["list-general-user.txt"], "a.com\n")
            self.assertEqual(lists["ipset-all-user.txt"], "")
            with self.assertRaises(ValueError):
                write_user_list("../x", "")


class I18nTests(unittest.TestCase):
    def test_every_ru_key_has_en(self):
        self.assertEqual(set(i18n.STRINGS["ru"]), set(i18n.STRINGS["en"]))

    def test_switch_language(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("enable"), "Enable")
        i18n.set_language("ru")
        self.assertEqual(i18n.tr("enable"), "Включить")
        self.assertEqual(i18n.tr("no-such-key"), "no-such-key")


if __name__ == "__main__":
    unittest.main()


class RuntimeSelectionTests(unittest.TestCase):
    def test_for_runtime_prefers_package_helper(self):
        with patch.object(Path, "is_file", lambda self: str(self) == "/usr/libexec/zapret-gui/zapret-gui-helper"), \
                patch.dict(os.environ, {"ZAPRET_GUI_APPDIR": "/tmp/.mount_x"}):
            self.assertEqual(ServiceClient.for_runtime().paths, InstallPaths.system())

    def test_for_runtime_appimage_without_package(self):
        with patch.object(Path, "is_file", lambda self: False), \
                patch.dict(os.environ, {"ZAPRET_GUI_APPDIR": "/tmp/.mount_x"}):
            client = ServiceClient.for_runtime()
        self.assertEqual(client.paths, InstallPaths.appimage())
        self.assertEqual(client.appdir, Path("/tmp/.mount_x"))

    def test_install_system_runs_bundled_python_through_pkexec(self):
        run = Runner()
        client = ServiceClient(InstallPaths.appimage(), run=run, appdir=Path("/tmp/.mount_x"))
        self.assertTrue(client.install_system().ok)
        argv = run.calls[0][0]
        self.assertEqual(argv[:3], ["pkexec", "/tmp/.mount_x/usr/python/bin/python3", "-IB"])
        self.assertEqual(argv[3], "-c")
        self.assertIn("/tmp/.mount_x/usr/share/zapret-gui", argv[4])
        self.assertEqual(argv[-2:], ["install-system", "/tmp/.mount_x"])

    def test_uninstall_system_uses_installed_helper(self):
        run = Runner()
        ServiceClient(InstallPaths.appimage(), run=run, appdir=Path("/tmp/.mount_x")).uninstall_system()
        self.assertEqual(run.calls[0][0], ["pkexec", "/opt/zapret-gui-appimage/libexec/zapret-gui-helper",
                                            "uninstall-system"])
