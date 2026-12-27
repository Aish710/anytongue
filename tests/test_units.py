"""Small pieces on their own, plus the one-screen app."""
import io
import os
import unittest

from support import CallCase, app, call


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


class OneScreenApp(CallCase):
    def setUp(self):
        super().setUp()
        self.client = app.app.test_client()

    def say(self, **form):
        return self.client.post("/say", data={"audio": (io.BytesIO(b"a"), "c.webm"), **form})

    def test_both_directions(self):
        for form in ({"lang": "od-IN"}, {"lang": "hi-IN", "who": "her"}):
            self.assertEqual(self.say(**form).status_code, 200, form)

    def test_bad_requests(self):
        self.assertEqual(self.client.post("/say").status_code, 400)
        self.assertEqual(self.say(lang="fr-FR").status_code, 400)

    def test_service_failure_is_reported_not_crashed(self):
        self.sarvam.failing = {"/speech-to-text"}
        self.assertEqual(self.say(lang="od-IN").status_code, 502)

    def test_voice_save_and_delete(self):
        form = {"audio": (io.BytesIO(b"v"), "v.webm")}
        self.assertTrue(self.client.post("/my-voice", data=form).get_json()["saved"])
        self.assertEqual(app.my_voice_id(), "voice-123")
        self.assertFalse(self.client.delete("/my-voice").get_json()["saved"])

    def test_expired_sentence(self):
        self.assertEqual(self.client.get("/audio/none").status_code, 404)
        self.assertEqual(self.client.get("/roman/none").status_code, 404)


if __name__ == "__main__":
    unittest.main()
