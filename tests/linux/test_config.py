import json
import tempfile
import unittest
from pathlib import Path

from zapret_gui_linux.config import (
    MAX_LIST_BYTES, ApplyRequest, GameFilter, RequestError, load_config, normalize_list,
    parse_request, request_to_json, save_config,
)
from zapret_gui_linux.paths import InstallPaths

OK = {"strategy": "general", "game_filter": {"mode": "off"}, "autostart": False, "user_lists": {}}


class GameFilterTests(unittest.TestCase):
    def test_game_filter_modes(self):
        self.assertEqual((GameFilter("off").tcp_ports(), GameFilter("off").udp_ports()), ("12", "12"))
        self.assertEqual((GameFilter("tcp").tcp_ports(), GameFilter("tcp").udp_ports()), ("1024-65535", "12"))
        self.assertEqual((GameFilter("udp").tcp_ports(), GameFilter("udp").udp_ports()), ("12", "1024-65535"))
        self.assertEqual(GameFilter("all").udp_ports(), "1024-65535")
        with self.assertRaises(RequestError):
            GameFilter("bogus")
        with self.assertRaises(RequestError):
            GameFilter("all", tcp_range="2000-1000")


class RequestTests(unittest.TestCase):
    def test_valid_request_round_trips(self):
        req = parse_request(json.dumps({**OK, "user_lists": {"list-general-user.txt": "a.com\n"}}).encode(),
                            strategies=["general"])
        self.assertEqual(req.strategy, "general")
        self.assertEqual(req.user_lists, {"list-general-user.txt": "a.com\n"})
        self.assertEqual(parse_request(request_to_json(req), strategies=["general"]), req)

    def test_rejects_unknown_strategy_and_list_name(self):
        for bad in ({**OK, "strategy": "../../etc/passwd"},
                    {**OK, "user_lists": {"/etc/shadow": "x"}},
                    {**OK, "extra": 1},
                    {**OK, "autostart": "yes"},
                    {**OK, "game_filter": {"mode": "all", "tcp_range": "1-2;rm"}}):
            with self.assertRaises(RequestError):
                parse_request(json.dumps(bad).encode(), strategies=["general"])
        for raw in (b"not json", b"[]", b"\xff"):
            with self.assertRaises(RequestError):
                parse_request(raw, strategies=["general"])

    def test_oversized_list_rejected(self):
        big = "a.com\n" * (MAX_LIST_BYTES // 6 + 1)
        with self.assertRaises(RequestError):
            parse_request(json.dumps({**OK, "user_lists": {"list-general-user.txt": big}}).encode(),
                          strategies=["general"])

    def test_user_list_normalization(self):
        text = "﻿# c\r\nhttp://Example.COM/path\r\n\r\nпример.рф\n"
        self.assertEqual(normalize_list("list-general-user.txt", text), "example.com\nxn--e1afmkfd.xn--p1ai\n")
        self.assertEqual(normalize_list("ipset-all-user.txt", "1.2.3.0/24\n2001:db8::/32\n"),
                         "1.2.3.0/24\n2001:db8::/32\n")
        self.assertEqual(normalize_list("list-exclude-user.txt", ""), "")
        with self.assertRaisesRegex(RequestError, "line 2"):
            normalize_list("ipset-all-user.txt", "1.1.1.1\nnot-ip\n")
        with self.assertRaisesRegex(RequestError, "line 1"):
            normalize_list("list-general-user.txt", "bad domain!\n")

    def test_config_file_round_trip_without_lists(self):
        req = ApplyRequest("general", GameFilter("tcp"), True, {"list-general-user.txt": "a.com\n"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "etc" / "config.json"
            save_config(req, path)
            self.assertNotIn("user_lists", json.loads(path.read_text()))
            loaded = load_config(path)
        self.assertEqual((loaded.strategy, loaded.game_filter, loaded.autostart), ("general", GameFilter("tcp"), True))


class PathsTests(unittest.TestCase):
    def test_paths_for_appimage_helper(self):
        p = InstallPaths.for_helper(Path("/opt/zapret-gui-appimage/libexec/zapret-gui-helper"))
        self.assertEqual(p.unit, "zapret-gui-appimage.service")
        self.assertEqual(p.polkit_action, "org.zapretgui.appimage.helper")
        s = InstallPaths.for_helper(Path("/usr/libexec/zapret-gui/zapret-gui-helper"))
        self.assertEqual(s.unit, "zapret-gui.service")
        self.assertEqual(s.nfqws, Path("/usr/libexec/zapret-gui/nfqws"))
        self.assertEqual(s.lists_dir, Path("/var/lib/zapret-gui/lists"))
        self.assertEqual(s.bin_dir, Path("/usr/share/zapret-gui/core/bin"))
        self.assertEqual(s.config_file, Path("/etc/zapret-gui/config.json"))


if __name__ == "__main__":
    unittest.main()
