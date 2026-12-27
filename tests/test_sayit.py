import io
import unittest

from support import CallCase, call

ODIA = "\u0b24\u0b41\u0b2e\u0b47 \u0b15\u0b47\u0b2e\u0b3f\u0b24\u0b3f \u0b05\u0b1b"


class SayItYourself(CallCase):
    def setUp(self):
        super().setUp()
        self.join("me"), self.join("her")
        call.keep_phrase("me", ODIA, "How are you?", "od-IN")
        self.phrase = call.PHRASES["me"][0]["id"]

    def attempt(self, heard, who="me"):
        self.sarvam.heard = heard
        return self.post(who, f"/myself/{self.phrase}", data={"audio": (io.BytesIO(b"RIFFmy-voice"), "said.wav")})

    def test_said_well_enough_they_hear_your_own_recording(self):
        self.assertTrue(self.attempt(ODIA).get_json()["ok"])
        message = call.INBOX["her"][-1]
        self.assertEqual(message["text"], ODIA)
        sound = self.get("her", f"/audio/{message['id']}")
        self.assertEqual((sound.data, sound.mimetype), (b"RIFFmy-voice", "audio/wav"))
        self.assertFalse([path for path, _ in self.sarvam.calls if "text-to-speech" in path])

    def test_something_else_is_not_sent(self):
        reply = self.attempt("completely different words").get_json()
        self.assertEqual((reply["ok"], call.INBOX["her"]), (False, []))

    def test_only_the_caller_can_use_it(self):
        self.assertEqual(self.attempt(ODIA, who="her").status_code, 403)

    def test_a_phrase_in_another_language_is_refused(self):
        call.LANG["her"] = "hi-IN"
        self.assertEqual(self.attempt(ODIA).status_code, 400)


if __name__ == "__main__":
    unittest.main()
