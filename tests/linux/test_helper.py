import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zapret_gui_linux.helper import main
from zapret_gui_linux.paths import InstallPaths

CORE = Path(__file__).resolve().parents[2] / "resources" / "core"
REQ = json.dumps({
    "strategy": "general", "game_filter": {"mode": "off"}, "autostart": True,
    "user_lists": {"list-general-user.txt": "Example.com\n"},
}).encode()


class FakeRun:
    def __init__(self, fail=None):
        self.calls, self.inputs, self.fail = [], [], fail or {}

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        self.inputs.append(kwargs.get("input"))
        code = self.fail.get(tuple(argv[:2]), 0)
        out = "line1\nline2\n" if argv[0] == "journalctl" else ""
        return subprocess.CompletedProcess(argv, code, out, "boom" if code else "")


class FakeExecv:
    argv = None

    def __call__(self, path, argv):
        self.path, self.argv = path, argv


class HelperTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.p = InstallPaths(root / "share", root / "libexec", root / "etc", root / "state",
                              "zapret-gui.service", "org.zapretgui.helper")
        shutil.copytree(CORE, self.p.core_dir, ignore=shutil.ignore_patterns("*.exe", "*.dll", "*.sys"))
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for key in ("PKEXEC_UID", "INVOCATION_ID"):
            os.environ.pop(key, None)

    def tearDown(self):
        self.env.stop()
        self._tmp.cleanup()

    def test_apply_writes_lists_config_and_restarts(self):
        run = FakeRun()
        code = main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=run)
        self.assertEqual(code, 0)
        self.assertEqual((self.p.lists_dir / "list-general-user.txt").read_text(), "example.com\n")
        self.assertEqual(json.loads(self.p.config_file.read_text())["strategy"], "general")
        self.assertIn(["systemctl", "restart", self.p.unit], run.calls)
        self.assertIn(["systemctl", "enable", self.p.unit], run.calls)
        self.assertEqual(oct(self.p.lists_dir.joinpath("list-general-user.txt").stat().st_mode & 0o777), "0o644")

    def test_apply_rejects_bad_request_without_side_effects(self):
        run = FakeRun()
        bad = json.dumps({"strategy": "nope", "game_filter": {"mode": "off"}, "autostart": False}).encode()
        self.assertEqual(main(["apply"], paths=self.p, stdin=io.BytesIO(bad), run=run), 2)
        self.assertFalse(self.p.config_file.exists())
        self.assertEqual(run.calls, [])

    def test_apply_bad_list_line_has_no_side_effects(self):
        run = FakeRun()
        bad = json.dumps({"strategy": "general", "game_filter": {"mode": "off"}, "autostart": False,
                          "user_lists": {"ipset-all-user.txt": "1.1.1.1\nnope\n"}}).encode()
        self.assertEqual(main(["apply"], paths=self.p, stdin=io.BytesIO(bad), run=run), 2)
        self.assertFalse(self.p.lists_dir.exists())
        self.assertEqual(run.calls, [])

    def test_apply_reports_systemctl_failure(self):
        run = FakeRun(fail={("systemctl", "restart"): 1})
        self.assertEqual(main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=run), 3)

    def test_stop_disables_when_autostart_off(self):
        main(["apply"], paths=self.p, stdin=io.BytesIO(REQ.replace(b'"autostart": true', b'"autostart": false')),
             run=FakeRun())
        run = FakeRun()
        self.assertEqual(main(["stop"], paths=self.p, run=run), 0)
        self.assertEqual(run.calls, [["systemctl", "stop", self.p.unit], ["systemctl", "disable", self.p.unit]])

    def test_run_deletes_stale_table_before_apply(self):
        main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=FakeRun())
        run, execv = FakeRun(), FakeExecv()
        os.environ["INVOCATION_ID"] = "abc"
        self.assertEqual(main(["run"], paths=self.p, run=run, execv=execv), 0)
        names = [c[:2] for c in run.calls]
        self.assertLess(names.index(["nft", "delete"]), names.index(["nft", "-f"]))
        self.assertIn("table inet zapretgui", run.inputs[names.index(["nft", "-f"])])
        self.assertEqual(execv.argv[0], str(self.p.nfqws))
        self.assertIn("--filter-udp=12", execv.argv)
        self.assertTrue((self.p.lists_dir / "list-general.txt").is_file())
        self.assertTrue((self.p.lists_dir / "ipset-exclude-user.txt").is_file())
        self.assertEqual((self.p.lists_dir / "list-general-user.txt").read_text(), "example.com\n")

    def test_run_without_config_fails(self):
        os.environ["INVOCATION_ID"] = "abc"
        self.assertEqual(main(["run"], paths=self.p, run=FakeRun(), execv=FakeExecv()), 2)

    def test_run_refuses_outside_systemd(self):
        self.assertEqual(main(["run"], paths=self.p, run=FakeRun(), execv=FakeExecv()), 2)

    def test_pkexec_cannot_call_run(self):
        os.environ["PKEXEC_UID"] = "1000"
        os.environ["INVOCATION_ID"] = "abc"
        self.assertEqual(main(["run"], paths=self.p, run=FakeRun(), execv=FakeExecv()), 2)
        self.assertEqual(main(["cleanup"], paths=self.p, run=FakeRun()), 2)

    def test_cleanup_always_succeeds(self):
        run = FakeRun(fail={("nft", "delete"): 1})
        self.assertEqual(main(["cleanup"], paths=self.p, run=run), 0)

    def test_status_reports_json(self):
        main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=FakeRun())
        out = io.StringIO()
        with patch("sys.stdout", out):
            self.assertEqual(main(["status"], paths=self.p, run=FakeRun()), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data, {"active": True, "strategy": "general", "log": ["line1", "line2"]})

    def test_installed_helper_refuses_install_system(self):
        code = main(["install-system", "/tmp/.mount_x"], paths=self.p, run=FakeRun(),
                    entry="/opt/zapret-gui-appimage/libexec/zapret-gui-helper")
        self.assertEqual(code, 2)

    def test_apply_resets_start_limit_before_restart(self):
        run = FakeRun()
        main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=run)
        self.assertLess(run.calls.index(["systemctl", "reset-failed", self.p.unit]),
                        run.calls.index(["systemctl", "restart", self.p.unit]))

    def test_run_refuses_strategy_that_fails_dry_run(self):
        main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=FakeRun())
        os.environ["INVOCATION_ID"] = "abc"
        run, execv = FakeRun(fail={(str(self.p.nfqws), "--qnum=200"): 1}), FakeExecv()
        with patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(main(["run"], paths=self.p, run=run, execv=execv), 2)
        self.assertNotIn(["nft", "-f"], [c[:2] for c in run.calls])
        self.assertIsNone(execv.argv)
        self.assertIn("dry-run", err.getvalue())

    def _hosts(self):
        hosts = self.p.state_dir.parent / "hosts"
        hosts.write_text("127.0.0.1 localhost\n")
        return hosts

    def test_ai_dns_apply_writes_managed_block(self):
        hosts = self._hosts()
        os.environ["PKEXEC_UID"] = "1000"
        bundle = b"31.58.216.201 chatgpt.com\n31.58.216.201 claude.ai\n"
        self.assertEqual(main(["ai-dns-apply"], paths=self.p, stdin=io.BytesIO(bundle), run=FakeRun(),
                              hosts_file=hosts), 0)
        text = hosts.read_text()
        self.assertTrue(text.startswith("127.0.0.1 localhost\n"))
        self.assertIn("31.58.216.201 chatgpt.com\n", text)
        self.assertTrue((self.p.state_dir / "hosts.before-ai-dns").is_file())
        self.assertEqual(main(["ai-dns-remove"], paths=self.p, run=FakeRun(), hosts_file=hosts), 0)
        self.assertEqual(hosts.read_text(), "127.0.0.1 localhost\n")

    def test_ai_dns_flushes_resolver_cache(self):
        hosts = self._hosts()
        run = FakeRun()
        main(["ai-dns-apply"], paths=self.p, stdin=io.BytesIO(b"31.58.216.201 chatgpt.com\n"), run=run, hosts_file=hosts)
        self.assertIn(["resolvectl", "flush-caches"], run.calls)
        run = FakeRun()
        main(["ai-dns-remove"], paths=self.p, run=run, hosts_file=hosts)
        self.assertIn(["resolvectl", "flush-caches"], run.calls)

    def test_ai_dns_apply_rejects_foreign_hosts_and_private_ips(self):
        hosts = self._hosts()
        for bundle in (b"31.58.216.201 bank.example.com\n", b"192.168.1.1 chatgpt.com\n", b"", b"\xff\xfe"):
            with patch("sys.stderr", io.StringIO()):
                code = main(["ai-dns-apply"], paths=self.p, stdin=io.BytesIO(bundle), run=FakeRun(), hosts_file=hosts)
            self.assertEqual(code, 2, bundle)
        self.assertEqual(hosts.read_text(), "127.0.0.1 localhost\n")

    def test_unknown_command(self):
        self.assertEqual(main(["bogus"], paths=self.p, run=FakeRun()), 2)
        self.assertEqual(main([], paths=self.p, run=FakeRun()), 2)


if __name__ == "__main__":
    unittest.main()


class MissingToolsTests(HelperTests):
    @staticmethod
    def missing(argv, **kwargs):
        raise FileNotFoundError(2, "No such file or directory", argv[0])

    def test_missing_systemctl_is_reported_not_raised(self):
        err = io.StringIO()
        with patch("sys.stderr", err):
            code = main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=self.missing)
        self.assertEqual(code, 3)
        self.assertIn("systemctl", err.getvalue())

    def test_missing_nft_in_run_is_reported(self):
        main(["apply"], paths=self.p, stdin=io.BytesIO(REQ), run=FakeRun())
        os.environ["INVOCATION_ID"] = "abc"
        fake = FakeRun()

        def nft_missing(argv, **kwargs):
            if argv[0] == "nft":
                raise FileNotFoundError(2, "No such file or directory", "nft")
            return fake(argv, **kwargs)

        with patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(main(["run"], paths=self.p, run=nft_missing, execv=FakeExecv()), 3)
        self.assertIn("nft", err.getvalue())

    def test_status_and_cleanup_survive_missing_tools(self):
        with patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(main(["status"], paths=self.p, run=self.missing), 0)
        self.assertFalse(json.loads(out.getvalue())["active"])
        self.assertEqual(main(["cleanup"], paths=self.p, run=self.missing), 0)
