import time
import unittest
from unittest import mock

from support import call

ODIA, ODIA_2 = "\u0b16\u0b3e\u0b07\u0b32\u0b47", "\u0b06\u0b23\u0b4d\u0b20\u0b41"


class Careful(unittest.TestCase):
    """Outward translations by setting: current, formal, then sarvam-translate."""

    def run_with(self, current, formal="", other="", good=(), source="en-IN", slow=0):
        asked = []

        def translate(text, src, target, setting=None):
            if src != "en-IN" and source == "en-IN":
                return "back:" + text
            asked.append(setting)
            if not setting:
                return current
            time.sleep(slow)
            return other if "model" in setting else formal

        with mock.patch.object(call, "translate", translate), \
             mock.patch.object(call, "same_meaning", lambda a, b, lang: b[5:] in good), \
             mock.patch.object(call, "CAREFUL_SECONDS", 0.3):
            sent, verdict = call.careful_translate("How is your knee?", source, "od-IN")
        return sent, verdict, len(asked)

    def test_a_good_translation_is_kept_without_trying_others(self):
        self.assertEqual(self.run_with(ODIA, good=[ODIA]), (ODIA, ("back:" + ODIA, True), 1))

    def test_a_changed_meaning_is_replaced_by_one_that_passes(self):
        sent, verdict, asked = self.run_with(ODIA, formal=ODIA_2, other=ODIA_2, good=[ODIA_2])
        self.assertEqual((sent, verdict[1], asked), (ODIA_2, True, 3))

    def test_if_nothing_passes_the_first_is_sent_with_its_warning(self):
        sent, verdict, _ = self.run_with(ODIA, formal=ODIA_2, other=ODIA_2)
        self.assertEqual((sent, verdict[1]), (ODIA, False))

    def test_english_left_untranslated_is_replaced_even_if_it_would_pass(self):
        english = "Happy birthday, I love you."
        sent, _, _ = self.run_with(english, formal=ODIA, good=[english])
        self.assertEqual(sent, ODIA)

    def test_slow_second_opinions_never_hold_up_the_call(self):
        started = time.time()
        sent, verdict, _ = self.run_with(ODIA, formal=ODIA_2, other=ODIA_2, good=[ODIA_2], slow=1)
        self.assertEqual((sent, verdict[1]), (ODIA, False))
        self.assertLess(time.time() - started, 0.9)

    def test_the_other_direction_is_left_alone(self):
        self.assertEqual(self.run_with("Hello", source="od-IN"), ("Hello", None, 1))


if __name__ == "__main__":
    unittest.main()
