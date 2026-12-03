import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from zapret_gui_linux.engine import build_argv, check_strategies, dry_run
from zapret_gui_linux.strategy import Strategy, list_strategies, parse_strategy

CORE = Path(__file__).resolve().parents[2] / "resources" / "core"


class FakeRunner:
    def __init__(self, returncode=0, stdout="", stderr="", exc=None):
        self.returncode, self.stdout, self.stderr, self.exc = returncode, stdout, stderr, exc
        self.argv = None

    def __call__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(argv, self.returncode, self.stdout, self.stderr)


class EngineTests(unittest.TestCase):
    def test_argv_layout(self):
        s = Strategy("x", "80", "443", (("--filter-tcp=80", "--dpi-desync=fake"), ("--filter-udp=443",)))
        self.assertEqual(build_argv(Path("/n/nfqws"), s), [
            "/n/nfqws", "--qnum=200", "--dpi-desync-fwmark=0x40000000", "--user=nobody",
            "--filter-tcp=80", "--dpi-desync=fake", "--new", "--filter-udp=443",
        ])

    def test_dry_run_success(self):
        runner = FakeRunner(0, "ok\n")
        self.assertEqual(dry_run(["/n/nfqws", "--a"], runner=runner)[0], True)
        self.assertEqual(runner.argv, ["/n/nfqws", "--a", "--dry-run"])
        self.assertEqual(runner.kwargs["timeout"], 10)

    def test_dry_run_failure_marks_strategy_unavailable(self):
        ok, message = dry_run(["/n/nfqws"], runner=FakeRunner(1, "", "unrecognized option '--ip-id=zero'\n"))
        self.assertFalse(ok)
        self.assertIn("--ip-id", message)
        self.assertEqual(dry_run(["/n/nfqws"], runner=FakeRunner(exc=subprocess.TimeoutExpired("x", 10))),
                         (False, "timeout"))
        ok, message = dry_run(["/missing"], runner=FakeRunner(exc=FileNotFoundError("missing")))
        self.assertFalse(ok)

    def test_check_strategies_reports_only_failures(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv)
            code = 1 if len(calls) == 2 else 0
            return subprocess.CompletedProcess(argv, code, "", "bad option" if code else "")

        names = list_strategies(CORE)[:3]
        failures = check_strategies(Path("/n/nfqws"), CORE, names, runner=runner)
        self.assertEqual(list(failures), [names[1]])
        self.assertIn("bad option", failures[names[1]])
        self.assertFalse(any(a.startswith("--user=") for a in calls[0]))

    @unittest.skipUnless(os.environ.get("NFQWS"), "set NFQWS=/path/to/nfqws")
    def test_real_nfqws_accepts_all_strategies(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir, lists_dir = Path(tmp) / "bin", Path(tmp) / "lists"
            shutil.copytree(CORE / "bin", bin_dir, ignore=shutil.ignore_patterns("*.exe", "*.dll", "*.sys", "medvedeff-winws"))
            shutil.copytree(CORE / "lists", lists_dir)
            for name in ("list-general-user.txt", "list-exclude-user.txt", "ipset-all-user.txt", "ipset-exclude-user.txt"):
                (lists_dir / name).touch()
            failures = {}
            for name in list_strategies(CORE):
                s = parse_strategy(CORE / f"{name}.bat", bin_dir=bin_dir, lists_dir=lists_dir,
                                   game_tcp="1024-65535", game_udp="1024-65535")
                argv = [a for a in build_argv(Path(os.environ["NFQWS"]), s) if not a.startswith("--user=")]
                ok, message = dry_run(argv)
                if not ok:
                    failures[name] = message
            self.assertEqual(failures, {})


if __name__ == "__main__":
    unittest.main()
