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
