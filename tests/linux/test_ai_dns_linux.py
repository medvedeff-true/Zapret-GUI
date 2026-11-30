import unittest

from zapret_gui_linux.ai_dns import gather_profiles


class GatherProfilesTests(unittest.TestCase):
    def test_order_and_failures(self):
        def boom(*args, **kwargs):
            raise OSError("offline")

        profiles = gather_profiles(
            "1.2.3.4 chatgpt.com\n", "5.6.7.8 claude.ai\n",
            upstream=lambda: "9.9.9.9 grok.com\n",
            hosts=lambda groups: [("geohide-ru", "8.8.4.4 grok.com\n")],
            doh=boom,
        )
        self.assertEqual([label for label, _ in profiles],
                         ["current-managed", "upstream", "geohide-ru", "bundled-seed"])

    def test_empty_sources_are_skipped(self):
        profiles = gather_profiles("", "5.6.7.8 claude.ai\n", upstream=lambda: "",
                                   hosts=lambda g: [], doh=lambda g: [("dns-ai", "1.1.1.1 claude.ai\n")])
        self.assertEqual([label for label, _ in profiles], ["dns-ai", "bundled-seed"])


if __name__ == "__main__":
    unittest.main()
