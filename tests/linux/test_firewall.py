import shutil
import subprocess
import unittest

from zapret_gui_linux.firewall import build_ruleset, delete_command, parse_ports

EXPECTED = """table inet zapretgui {
\tchain post {
\t\ttype filter hook postrouting priority mangle + 1; policy accept;
\t\tmeta mark & 0x40000000 == 0x40000000 return
\t\toifname "lo" return
\t\ttcp dport { 80, 443 } ct original packets 1-6 queue num 200 bypass
\t\tudp dport { 443, 50000-50100 } ct original packets 1-6 queue num 200 bypass
\t}
\tchain pre {
\t\ttype filter hook prerouting priority filter; policy accept;
\t\tiifname "lo" return
\t\ttcp sport { 80, 443 } ct reply packets 1-3 queue num 200 bypass
\t}
}
"""


class FirewallTests(unittest.TestCase):
    def test_overlapping_ports_are_merged(self):
        self.assertEqual(parse_ports("443,80,1024-65535,8443,12,443"),
                         [(12, 12), (80, 80), (443, 443), (1024, 65535)])
        self.assertEqual(parse_ports("10-20,21,15-30"), [(10, 30)])
        self.assertEqual(parse_ports(""), [])

    def test_invalid_ports_rejected(self):
        for bad in ("0", "70000", "5-3", "a", "1;2"):
            with self.assertRaises(ValueError):
                parse_ports(bad)

    def test_ruleset_snapshot(self):
        self.assertEqual(build_ruleset("80,443", "443,50000-50100"), EXPECTED)

    def test_empty_side_has_no_rules(self):
        text = build_ruleset("80", "")
        self.assertNotIn("udp dport", text)
        self.assertIn("tcp dport { 80 }", text)

    @unittest.skipUnless(shutil.which("nft") and shutil.which("unshare"), "needs nft and unshare")
    def test_nft_accepts_ruleset(self):
        text = build_ruleset("80,443,2053,12,1024-65535", "443,19294-19344,50000-50100,12")
        result = subprocess.run(["unshare", "-rn", "nft", "-c", "-f", "-"], input=text,
                                capture_output=True, text=True)
        if "Operation not permitted" in result.stderr:
            self.skipTest("user namespaces unavailable")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_delete_command(self):
        self.assertEqual(delete_command(), ["nft", "delete", "table", "inet", "zapretgui"])


if __name__ == "__main__":
    unittest.main()
