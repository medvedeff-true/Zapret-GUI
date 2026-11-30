import json
import socket
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

from zapret_gui_linux.probe import load_targets, probe_targets, probe_url, rank

CORE = Path(__file__).resolve().parents[2] / "resources" / "core"


class TargetsTests(unittest.TestCase):
    def test_load_targets_skips_ping_and_comments(self):
        urls = load_targets(CORE / "utils" / "targets.txt")
        self.assertIn("https://discord.com", urls)
        self.assertIn("https://www.youtube.com", urls)
        self.assertFalse(any(u.startswith("PING") or "1.1.1.1" in u for u in urls))
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(len(urls), 12)

    def test_load_targets_rejects_non_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.txt"
            path.write_text('A = "http://x.com"\nB = "https://ok.example"\nC = "file:///etc/passwd"\n')
            self.assertEqual(load_targets(path), ["https://ok.example"])


class ProbeTests(unittest.TestCase):
    def test_unreachable_host_is_failure(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        ok, ms = probe_url(f"https://127.0.0.1:{port}", "TLSv1_3", timeout=1)
        self.assertFalse(ok)

    def test_probe_targets_counts_each_tls_version(self):
        calls = []

        def fake(url, version, timeout):
            calls.append((url, version))
            return (url.endswith("good"), 100.0 if url.endswith("good") else 0.0)

        result = probe_targets(["https://a.good", "https://b.bad"], probe=fake)
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["ok"], 2)
        self.assertEqual(result["ms"], 100)
        self.assertEqual(sorted({v for _, v in calls}), ["TLSv1_2", "TLSv1_3"])
        self.assertEqual(result["failed"], ["https://b.bad"])


class RankTests(unittest.TestCase):
    def test_more_successes_win_then_lower_latency(self):
        results = [
            {"strategy": "a", "ok": 20, "total": 24, "ms": 100},
            {"strategy": "b", "ok": 24, "total": 24, "ms": 500},
            {"strategy": "c", "ok": 24, "total": 24, "ms": 200},
            {"strategy": "d", "error": "dry-run failed"},
        ]
        self.assertEqual([r["strategy"] for r in rank(results)], ["c", "b", "a"])

    def test_all_failed_gives_no_winner(self):
        self.assertEqual(rank([{"strategy": "a", "ok": 0, "total": 24, "ms": 0}]), [])


if __name__ == "__main__":
    unittest.main()


class DpiTests(unittest.TestCase):
    def test_load_dpi_suite_validates_hosts(self):
        from zapret_gui_linux.probe import load_dpi_suite
        text = json.dumps([
            {"id": "US.GH", "provider": "Self check", "host": "hyperion-cs.github.io"},
            {"id": "BAD", "provider": "x", "host": "evil host; rm -rf"},
            {"id": "IP", "provider": "x", "host": "1.2.3.4"},
            {"provider": "no id", "host": "ok.example.com"},
        ])
        self.assertEqual(load_dpi_suite(text), [
            {"id": "US.GH", "provider": "Self check", "host": "hyperion-cs.github.io"},
            {"id": "ok.example.com", "provider": "no id", "host": "ok.example.com"},
        ])
        self.assertEqual(load_dpi_suite("not json"), [])
        self.assertEqual(len(load_dpi_suite(json.dumps([{"host": f"h{i}.example.com"} for i in range(200)]))), 64)

    def test_bundled_suite_loads(self):
        from zapret_gui_linux.probe import load_dpi_suite
        suite = load_dpi_suite((CORE / "utils" / "dpi-suite.json").read_text())
        self.assertGreater(len(suite), 20)

    def test_classify_freeze(self):
        from zapret_gui_linux.probe import classify_dpi
        self.assertEqual(classify_dpi(connected=False, sent=0, response=False), "fail")
        self.assertEqual(classify_dpi(connected=True, sent=20000, response=False), "blocked")
        self.assertEqual(classify_dpi(connected=True, sent=0, response=False), "fail")
        self.assertEqual(classify_dpi(connected=True, sent=65536, response=True), "ok")

    def test_probe_dpi_aggregates(self):
        from zapret_gui_linux.probe import probe_dpi
        suite = [{"id": "A", "provider": "Akamai", "host": "a.example"},
                 {"id": "B", "provider": "Hetzner", "host": "b.example"},
                 {"id": "C", "provider": "OVH", "host": "c.example"}]
        verdicts = {"a.example": "ok", "b.example": "blocked", "c.example": "fail"}
        result = probe_dpi(suite, probe=lambda host, timeout: verdicts[host])
        self.assertEqual(result, {"dpi_ok": 1, "dpi_total": 3, "dpi_blocked": ["Hetzner"]})

    def test_rank_counts_dpi(self):
        results = [{"strategy": "a", "ok": 24, "total": 24, "ms": 100, "dpi_ok": 10, "dpi_total": 36},
                   {"strategy": "b", "ok": 24, "total": 24, "ms": 900, "dpi_ok": 36, "dpi_total": 36}]
        self.assertEqual(rank(results)[0]["strategy"], "b")


class FetchSuiteTests(unittest.TestCase):
    def test_unreachable_source_gives_empty_suite(self):
        from zapret_gui_linux.probe import fetch_dpi_suite
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.assertEqual(fetch_dpi_suite(f"https://127.0.0.1:{port}/suite.json", timeout=1), [])
