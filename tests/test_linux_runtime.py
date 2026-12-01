import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import EzUnBlock as app
from zapret_gui import linux_runtime


@unittest.skipUnless(sys.platform == "linux", "requires the Linux backend")
class LinuxRuntimeTests(unittest.TestCase):
    def test_profiles_pass_nfqws_validation(self):
        core = Path(__file__).resolve().parents[1] / "resources" / "core"
        with tempfile.TemporaryDirectory() as directory:
            settings = app.QSettings(str(Path(directory) / "settings.ini"), app.QSettings.Format.IniFormat)
            for profile in sorted(core.glob("general*.bat")):
                with self.subTest(profile=profile.name):
                    command = app._build_game_mode_winws_command(str(profile), str(core), settings)
                    tcp, udp, arguments = linux_runtime.nfqws_arguments(command)
                    self.assertTrue(tcp)
                    self.assertTrue(udp)
                    checked = subprocess.run(
                        [core / "linux" / "nfqws", "--dry-run", "--qnum=200", *arguments],
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_profile_arguments_preserve_spaces_and_reject_process_options(self):
        path = "/tmp/Zapret GUI/lists/list.txt"
        _, _, arguments = linux_runtime.nfqws_arguments(
            f'winws --wf-tcp=443 --filter-tcp=443 --hostlist="{path}"'
        )
        self.assertEqual(arguments, ["--filter-tcp=443", f"--hostlist={path}"])
        with self.assertRaisesRegex(ValueError, "--daemon"):
            linux_runtime.nfqws_arguments("winws --wf-tcp=443 --daemon --filter-tcp=443")

    def test_linux_process_closes_its_lease_when_stopped(self):
        core = Path(__file__).resolve().parents[1] / "resources" / "core"
        launcher = ["/bin/bash", "-c", "printf 'READY\\n'; read -r || true"]
        command = shlex.join(["winws", "--wf-tcp=443", "--filter-tcp=443", "--dpi-desync=fake"])
        backend = linux_runtime.LinuxBypass()
        self.addCleanup(lambda: backend._log.close() if backend._log else None)
        self.addCleanup(backend.stop)
        with patch.object(linux_runtime, "pkexec_command", return_value=launcher):
            process = backend.start(command, core / "bin", None)
            self.assertTrue(backend.running())
            backend.stop()
            self.assertEqual(process.poll(), 0)
            self.assertFalse(backend.running())

    def test_root_profile_validation_uses_runtime_owner(self):
        core = Path(__file__).resolve().parents[1] / "resources" / "core"
        owner = core.stat()
        expected = f"--uid={owner.st_uid}:{owner.st_gid}"
        command = "winws --wf-tcp=443 --filter-tcp=443"
        rejected = subprocess.CompletedProcess([], 1, stdout="", stderr="dry-run rejected")
        with (
            patch.object(linux_runtime.os, "geteuid", return_value=0),
            patch.object(linux_runtime, "external_environment", return_value={}),
            patch.object(linux_runtime.subprocess, "run", return_value=rejected) as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "dry-run rejected"):
                linux_runtime.LinuxBypass().start(command, core / "bin", None)
        self.assertIn(expected, run.call_args.args[0])

    def test_xdg_autostart_writes_and_removes_desktop_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": directory}):
                linux_runtime.desktop_autostart(True, "/tmp/Zapret GUI")
                entry = Path(directory) / "autostart" / "ZapretGUI.desktop"
                self.assertIn('"--app-dir=/tmp/Zapret GUI" "--autostart"', entry.read_text())
                linux_runtime.desktop_autostart(False, "/tmp/Zapret GUI")
                self.assertFalse(entry.exists())
