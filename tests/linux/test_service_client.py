import json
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
        result = ServiceClient(InstallPaths.system(), run=Runner(126)).apply(REQ)
        self.assertFalse(result.ok)
        self.assertTrue(result.cancelled)

    def test_pkexec_127_is_an_error_not_a_cancel(self):
        result = ServiceClient(InstallPaths.system(), run=Runner(127, "Error executing command as another user")).apply(REQ)
        self.assertEqual((result.ok, result.cancelled), (False, False))
        self.assertIn("another user", result.message)
        self.assertTrue(ServiceClient(InstallPaths.system(), run=Runner(127)).apply(REQ).message)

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

    def test_ai_dns_apply_and_state(self):
        run = Runner()
        client = ServiceClient(InstallPaths.system(), run=run)
        self.assertTrue(client.ai_dns_apply("1.2.3.4 chatgpt.com\n").ok)
        argv, kwargs = run.calls[0]
        self.assertEqual(argv, ["pkexec", "/usr/libexec/zapret-gui/zapret-gui-helper", "ai-dns-apply"])
        self.assertEqual(kwargs["input"], b"1.2.3.4 chatgpt.com\n")
        client.ai_dns_remove()
        self.assertEqual(run.calls[1][0][-1], "ai-dns-remove")
        with tempfile.TemporaryDirectory() as tmp:
            hosts = Path(tmp) / "hosts"
            hosts.write_text("127.0.0.1 localhost\n")
            self.assertFalse(client.ai_dns_active(hosts))
            hosts.write_text("# BEGIN zapret-gui ai-dns\n1.2.3.4 grok.com\n# END zapret-gui ai-dns\n")
            self.assertTrue(client.ai_dns_active(hosts))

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

    def test_install_system_stages_out_of_the_fuse_mount(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdir = Path(tmp) / ".mount_x"
            for rel in ("usr/python/bin/python3", "usr/share/zapret-gui/zapret_gui_linux/__init__.py",
                        "usr/share/zapret-gui/vendor/PyQt6/big.so", "usr/libexec/zapret-gui/nfqws"):
                (appdir / rel).parent.mkdir(parents=True, exist_ok=True)
                (appdir / rel).write_text("x")
            seen = {}

            def run(argv, **kwargs):
                stage = Path(argv[-1])
                seen["argv"], seen["stage"] = argv, stage
                seen["has_python"] = (stage / "usr/python/bin/python3").is_file()
                seen["has_qt"] = (stage / "usr/share/zapret-gui/vendor/PyQt6").exists()
                seen["mode"] = stage.stat().st_mode & 0o777
                return subprocess.CompletedProcess(argv, 0, b"", b"")

            client = ServiceClient(InstallPaths.appimage(), run=run, appdir=appdir)
            self.assertTrue(client.install_system(stage_root=Path(tmp)).ok)
            argv, stage = seen["argv"], seen["stage"]
            self.assertTrue(stage.name.startswith("zapret-gui-stage-"))
            self.assertEqual(argv[:4], ["pkexec", str(stage / "usr/python/bin/python3"), "-IB", "-c"])
            self.assertIn(str(stage / "usr/share/zapret-gui"), argv[4])
            self.assertEqual(argv[-2], "install-system")
            self.assertTrue(seen["has_python"])
            self.assertFalse(seen["has_qt"])
            self.assertEqual(seen["mode"], 0o700)
            self.assertFalse(stage.exists())

    def test_uninstall_system_uses_installed_helper(self):
        run = Runner()
        ServiceClient(InstallPaths.appimage(), run=run, appdir=Path("/tmp/.mount_x")).uninstall_system()
        self.assertEqual(run.calls[0][0], ["pkexec", "/opt/zapret-gui-appimage/libexec/zapret-gui-helper",
                                            "uninstall-system"])


class StrategyTestClientTests(unittest.TestCase):
    class Proc:
        def __init__(self, lines, code=0):
            import io as _io
            class _In(_io.StringIO):
                sent = None

                def close(self):
                    type(self).sent = self.getvalue()
                    super().close()
            self.stdin = _In()
            self.stdout = _io.StringIO("".join(json.dumps(l) + "\n" for l in lines))
            self.stderr = _io.StringIO("")
            self.code = code
            self.argv = None

        def wait(self, timeout=None):
            return self.code

    def test_streams_events_and_returns_best(self):
        lines = [{"event": "start", "strategy": "general"},
                 {"event": "result", "strategy": "general", "ok": 24, "total": 24, "ms": 10},
                 {"event": "done", "best": "general"}]
        proc = self.Proc(lines)
        seen = []

        def popen(argv, **kwargs):
            proc.argv = argv
            return proc

        client = ServiceClient(InstallPaths.system(), popen=popen)
        result = client.test_strategies(["general"], seen.append)
        self.assertEqual(proc.argv, ["pkexec", "/usr/libexec/zapret-gui/zapret-gui-helper", "test-strategies"])
        self.assertEqual([e["event"] for e in seen], ["start", "result", "done"])
        self.assertEqual((result.ok, result.message), (True, "general"))

    def test_dpi_options_are_sent(self):
        proc = self.Proc([{"event": "done", "best": None}])
        suite = [{"id": "X", "provider": "Hetzner", "host": "x.example.com"}]
        ServiceClient(InstallPaths.system(), popen=lambda argv, **kw: proc).test_strategies(
            ["general"], lambda e: None, dpi=True, dpi_suite=suite)
        self.assertEqual(json.loads(type(proc.stdin).sent),
                         {"strategies": ["general"], "dpi": True, "dpi_suite": suite})

    def test_dismissed_password_is_cancel(self):
        client = ServiceClient(InstallPaths.system(), popen=lambda argv, **kw: self.Proc([], code=126))
        result = client.test_strategies([], lambda e: None)
        self.assertTrue(result.cancelled)

    def test_garbage_lines_are_ignored(self):
        proc = self.Proc([])
        proc.stdout = __import__("io").StringIO("not json\n" + json.dumps({"event": "done", "best": None}) + "\n")
        seen = []
        result = ServiceClient(InstallPaths.system(), popen=lambda argv, **kw: proc).test_strategies([], seen.append)
        self.assertEqual(seen, [{"event": "done", "best": None}])
        self.assertTrue(result.ok)
        self.assertEqual(result.message, "")
