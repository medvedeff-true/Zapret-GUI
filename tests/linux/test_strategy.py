import tempfile
import unittest
from pathlib import Path

from zapret_gui_linux.strategy import StrategyParseError, list_strategies, parse_strategy

CORE = Path(__file__).resolve().parents[2] / "resources" / "core"


class StrategyTests(unittest.TestCase):
    def test_catalog_contains_only_new_format(self):
        names = list_strategies(CORE)
        self.assertEqual(names[0], "general")
        self.assertIn("general (ALT)", names)
        self.assertFalse(any(n.startswith("general_") for n in names))
        self.assertNotIn("service", names)
        self.assertNotIn("cloudflare_switch", names)
        self.assertEqual(len(names), 22)  # general + 21 "general (…)"

    def test_general_is_parsed(self):
        s = parse_strategy(CORE / "general.bat", bin_dir=Path("/b"), lists_dir=Path("/l"),
                           game_tcp="12", game_udp="12")
        self.assertEqual(s.name, "general")
        self.assertEqual(s.wf_tcp, "80,443,2053,2083,2087,2096,8443,12")
        self.assertEqual(s.wf_udp, "443,19294-19344,50000-50100,12")
        self.assertEqual(len(s.segments), 9)
        self.assertEqual(s.segments[0][:2], ("--filter-udp=443", "--hostlist=/l/list-general.txt"))
        self.assertIn("--dpi-desync-fake-quic=/b/quic_initial_www_google_com.bin", s.segments[0])
        self.assertEqual(s.segments[-1][0], "--filter-udp=12")

    def test_every_catalog_strategy_parses_without_windows_tokens(self):
        for name in list_strategies(CORE):
            s = parse_strategy(CORE / f"{name}.bat", bin_dir=Path("/b"), lists_dir=Path("/l"),
                               game_tcp="1024-65535", game_udp="1024-65535")
            flat = " ".join(a for seg in s.segments for a in seg)
            for bad in ("%", "\\", "winws", "--wf-", '"', "^"):
                self.assertNotIn(bad, flat, name)
            self.assertTrue(s.wf_tcp and s.wf_udp, name)
            self.assertNotIn("--new", flat, name)
            self.assertTrue(all(seg for seg in s.segments), name)

    def test_cmd_caret_escape_is_removed(self):
        s = parse_strategy(CORE / "general (FAKE TLS AUTO).bat", bin_dir=Path("/b"), lists_dir=Path("/l"),
                           game_tcp="12", game_udp="12")
        self.assertIn("--dpi-desync-fake-tls=!", s.segments[2])

    def test_file_without_winws_line_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "general (X).bat"
            path.write_text("@echo off\n", encoding="utf-8")
            with self.assertRaises(StrategyParseError):
                parse_strategy(path, bin_dir=Path("/b"), lists_dir=Path("/l"), game_tcp="12", game_udp="12")


if __name__ == "__main__":
    unittest.main()
