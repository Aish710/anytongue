"""One test for each bug that was found and fixed, so it cannot quietly come back."""
import unittest

from support import CallCase, app, call


class Regressions(CallCase):
    def test_second_device_cannot_read_her_link(self):
        self.join("me")
        stranger = call.call.test_client()
        stranger.get(self.url("me"))
        self.assertEqual(stranger.get(self.url("me", "/info")).get_json()["her_link"], "")
        self.assertIn("/c/", self.get("me", "/info").get_json()["her_link"])

    def test_not_the_same_is_not_read_as_same(self):
        for verdict in ("Not the same", "NOT SAME.", "They are not the same"):
            self.sarvam.chat = verdict
            self.assertIsNot(call.same_meaning("a", "b", "en-IN"), True, verdict)

    def test_empty_sound_is_not_cached_for_replay(self):
        job = app.remember(native="x", native_lang="od-IN", speak="x", speak_lang="od-IN", voice="", pace=0.9)
        call.INBOX["her"].append({"id": job, "text": "x"})
        self.sarvam.sound = []
        self.get("her", f"/audio/{job}").get_data()
        self.sarvam.sound = [b"abc"]
        self.assertEqual(self.get("her", f"/audio/{job}").data, b"abc")

    def test_unplayed_sound_survives_a_busy_call(self):
        self.say("me", "first")
        first = call.INBOX["her"][0]["id"]
        for n in range(30):
            self.say("me", str(n))
        self.assertEqual(self.get("her", f"/audio/{first}").status_code, 200)

    def test_memory_does_not_grow_without_limit(self):
        for n in range(600):
            call.USED.clear()
            self.say("me", str(n))
        self.assertLessEqual(len(call.DONE), 200)
        self.assertLessEqual(len(call.HISTORY), 50)

    def test_damaged_voice_file_does_not_stop_the_call(self):
        with open(call.VOICES_FILE, "w") as f:
            f.write('{"me": {')
        self.assertEqual(self.say("me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
