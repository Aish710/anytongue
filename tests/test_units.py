"""Small pieces on their own, ."""
import os
import unittest

from support import CallCase, call


class Pieces(CallCase):
    def test_same_language_is_not_sent_for_translation(self):
        self.assertEqual(call.translate("hello", "en-IN", "en-IN"), "hello")
        self.assertEqual(self.sarvam.calls, [])

    def test_everyday_style_only_when_translating_from_english(self):
        call.translate("hello", "en-IN", "od-IN")
        call.translate("hello", "od-IN", "en-IN")
        first, second = (kwargs["json"] for _, kwargs in self.sarvam.calls)
        self.assertEqual(first.get("mode"), "modern-colloquial")
        self.assertNotIn("mode", second)

    def test_very_long_text_is_cut_to_the_limit(self):
        call.translate("a" * 5000, "en-IN", "od-IN")
        self.assertEqual(len(self.sarvam.calls[0][1]["json"]["input"]), 1000)

    def test_trim_keeps_the_newest(self):
        lines, table = [1, 2, 3, 4], dict.fromkeys("abcd")
        call.trim(lines, 2)
        call.trim(table, 2)
        self.assertEqual((lines, list(table)), ([3, 4], ["c", "d"]))

    def test_voices_are_saved_and_read_back(self):
        call.store_voices({"me": {"A": "1"}, "her": {}})
        self.assertEqual(call.load_voices()["me"], {"A": "1"})
        self.assertFalse(os.path.exists(call.VOICES_FILE + ".tmp"))


if __name__ == "__main__":
    unittest.main()
