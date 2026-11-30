import io
import json
import os
import unittest
from unittest.mock import patch

from tests.linux import test_helper as th
from tests.linux.test_helper import FakeRun
from zapret_gui_linux.helper import main


class FakeProc:
    instances = []

    def __init__(self, argv, **kwargs):
        self.argv, self.killed, self.alive = argv, False, True
        FakeProc.instances.append(self)

    def poll(self):
        return None if self.alive else 1

    def terminate(self):
        self.killed, self.alive = True, False

    kill = terminate

    def wait(self, timeout=None):
        return 0


class BrokenAfter(io.StringIO):
    def __init__(self, lines):
        super().__init__()
        self.left = lines

    def write(self, text):
        if self.left <= 0:
            raise BrokenPipeError
        self.left -= text.count("\n")
        return super().write(text)


class StrategyTestCommandTests(unittest.TestCase):
    def setUp(self):
        th.HelperTests.setUp(self)
        FakeProc.instances = []
        os.environ["PKEXEC_UID"] = "1000"

    def tearDown(self):
        th.HelperTests.tearDown(self)

    def prober(self, urls):
        name = FakeProc.instances[-1].argv
        good = "--dpi-desync-repeats=6" in name  # general.bat uses repeats=6
        return {"ok": 24 if good else 10, "total": 24, "ms": 300, "failed": []}

    def run_test(self, names, *, active=True, out=None):
        run = FakeRun(fail={} if active else {("systemctl", "is-active"): 3})
        out = out if out is not None else io.StringIO()
        req = json.dumps({"strategies": names}).encode()
        code = main(["test-strategies"], paths=self.p, stdin=io.BytesIO(req), run=run,
                    popen=FakeProc, prober=self.prober, sleep=lambda s: None, out=out)
        events = [json.loads(line) for line in out.getvalue().splitlines()] if isinstance(out, io.StringIO) else []
        return code, run, events

    def test_tests_each_strategy_and_reports_best(self):
        code, run, events = self.run_test(["general", "general (ALT)"])
        self.assertEqual(code, 0)
        results = [e for e in events if e["event"] == "result"]
        self.assertEqual([r["strategy"] for r in results], ["general", "general (ALT)"])
        self.assertEqual(events[-1], {"event": "done", "best": "general"})
        self.assertTrue(all(p.killed for p in FakeProc.instances))
        self.assertEqual(len(FakeProc.instances), 2)

    def test_service_is_stopped_and_restored(self):
        code, run, _ = self.run_test(["general"], active=True)
        self.assertLess(run.calls.index(["systemctl", "stop", self.p.unit]),
                        run.calls.index(["systemctl", "start", self.p.unit]))
        self.assertEqual(run.calls[-1][:3] if run.calls[-1][0] == "systemctl" else None,
                         ["systemctl", "start", self.p.unit])
        self.assertIn(["nft", "delete", "table", "inet", "zapretgui"], run.calls)

    def test_inactive_service_stays_stopped(self):
        _, run, _ = self.run_test(["general"], active=False)
        self.assertNotIn(["systemctl", "start", self.p.unit], run.calls)

    def test_cancel_by_closed_pipe_cleans_up(self):
        out = BrokenAfter(2)
        code, run, _ = self.run_test(["general", "general (ALT)", "general (ALT2)"], out=out)
        self.assertEqual(code, 0)
        self.assertTrue(all(p.killed for p in FakeProc.instances))
        self.assertLessEqual(len(FakeProc.instances), 2)
        self.assertIn(["systemctl", "start", self.p.unit], run.calls)
        self.assertEqual(run.calls[-1], ["systemctl", "start", self.p.unit])

    def test_unknown_strategy_rejected_without_side_effects(self):
        with patch("sys.stderr", io.StringIO()):
            code, run, _ = self.run_test(["../evil"])
        self.assertEqual(code, 2)
        self.assertEqual(run.calls, [])
        self.assertEqual(FakeProc.instances, [])


class DpiRequestTests(StrategyTestCommandTests):
    def dpi_prober(self, suite):
        self.dpi_hosts = [e["host"] for e in suite]
        return {"dpi_ok": 30, "dpi_total": 36, "dpi_blocked": ["Hetzner"]}

    def run_dpi(self, request):
        out = io.StringIO()
        code = main(["test-strategies"], paths=self.p, stdin=io.BytesIO(json.dumps(request).encode()),
                    run=FakeRun(), popen=FakeProc, prober=self.prober, dpi_prober=self.dpi_prober,
                    sleep=lambda s: None, out=out)
        return code, [json.loads(l) for l in out.getvalue().splitlines()]

    def test_dpi_results_are_included(self):
        code, events = self.run_dpi({"strategies": ["general"], "dpi": True,
                                     "dpi_suite": [{"id": "X", "provider": "Hetzner", "host": "x.example.com"}]})
        self.assertEqual(code, 0)
        result = next(e for e in events if e["event"] == "result")
        self.assertEqual((result["dpi_ok"], result["dpi_total"]), (30, 36))
        self.assertEqual(self.dpi_hosts, ["x.example.com"])

    def test_bundled_suite_used_without_fresh_one(self):
        self.run_dpi({"strategies": ["general"], "dpi": True})
        self.assertGreater(len(self.dpi_hosts), 20)

    def test_dpi_off_by_request(self):
        self.dpi_hosts = None
        _, events = self.run_dpi({"strategies": ["general"]})
        self.assertIsNone(self.dpi_hosts)
        self.assertNotIn("dpi_ok", next(e for e in events if e["event"] == "result"))

    def test_bad_suite_entries_are_dropped(self):
        self.run_dpi({"strategies": ["general"], "dpi": True,
                      "dpi_suite": [{"host": "bad host!"}, {"host": "ok.example.com"}]})
        self.assertEqual(self.dpi_hosts, ["ok.example.com"])
