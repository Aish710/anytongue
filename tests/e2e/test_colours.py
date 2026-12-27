"""Every screen uses the same background colour."""
import unittest

from test_browser import BrowserCase, expect, wav


class OneBackground(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_call_and_flashcard_screens_share_one_background(self):
        colour = "() => getComputedStyle(document.body).backgroundColor"
        me, her = self.open("me"), self.open("her")
        seen = [me.evaluate(colour), her.evaluate(colour)]
        me.click("#learn")
        expect(me.locator("#status")).to_be_visible()
        seen.append(me.evaluate(colour))
        self.assertEqual(set(seen), {"rgb(11, 20, 26)"})


if __name__ == "__main__":
    unittest.main()
