import unittest

from test_browser import BrowserCase, call, expect, wav

ODIA = "\u0b24\u0b41\u0b2e\u0b47 \u0b15\u0b47\u0b2e\u0b3f\u0b24\u0b3f \u0b05\u0b1b"


class SayingItMyself(BrowserCase):
    MICROPHONE = wav(0.6, 0.4)

    def test_i_say_their_phrase_and_they_receive_my_recording(self):
        call.keep_phrase("me", ODIA, "How are you?", "od-IN")
        self.sarvam.heard = ODIA
        me, her = self.connect()
        me.click("#sayit")
        expect(me.locator("#tryphrase")).to_have_text(ODIA)
        expect(me.locator("#tryroman")).to_have_text("roman")
        me.click("#tryrec")
        me.wait_for_timeout(1200)
        me.click("#tryrec")
        expect(me.locator("#trynote")).to_contain_text("Sent", timeout=10000)
        expect(her.locator("#text")).to_have_text(ODIA, timeout=10000)
        self.assertEqual(next(iter(call.CLIPS.values()))[:4], b"RIFF")
        me.click("#tryclose")
        expect(me.locator("#try")).to_be_hidden()


if __name__ == "__main__":
    unittest.main()
