import unittest

from zapret_gui_linux.hosts import BEGIN, END, current_block, strip_block, with_block

BASE = "127.0.0.1 localhost\n::1 localhost\n"


class HostsBlockTests(unittest.TestCase):
    def test_adds_block_after_existing_lines(self):
        text = with_block(BASE, "1.2.3.4 chatgpt.com\n")
        self.assertTrue(text.startswith(BASE))
        self.assertIn(f"{BEGIN}\n1.2.3.4 chatgpt.com\n{END}\n", text)
        self.assertEqual(current_block(text), "1.2.3.4 chatgpt.com\n")

    def test_replaces_existing_block_once(self):
        text = with_block(with_block(BASE, "1.2.3.4 a.claude.ai\n"), "5.6.7.8 claude.ai\n")
        self.assertEqual(text.count(BEGIN), 1)
        self.assertNotIn("1.2.3.4", text)
        self.assertEqual(current_block(text), "5.6.7.8 claude.ai\n")

    def test_strip_restores_original(self):
        self.assertEqual(strip_block(with_block(BASE, "1.2.3.4 grok.com\n")), BASE)
        self.assertEqual(strip_block(BASE), BASE)

    def test_file_without_trailing_newline(self):
        text = with_block("127.0.0.1 localhost", "1.2.3.4 grok.com\n")
        self.assertTrue(text.startswith("127.0.0.1 localhost\n"))
        self.assertEqual(strip_block(text), "127.0.0.1 localhost\n")

    def test_unterminated_block_is_removed_to_end(self):
        broken = BASE + BEGIN + "\n1.2.3.4 grok.com\n"
        self.assertEqual(strip_block(broken), BASE)
        self.assertEqual(current_block(BASE), "")


if __name__ == "__main__":
    unittest.main()
