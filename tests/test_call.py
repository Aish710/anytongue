"""The call server, route by route."""
import io
import unittest

from support import CallCase, app, call


class Messages(CallCase):
    def test_each_side_reaches_the_other(self):
        self.assertEqual(self.say("me").status_code, 200)
        self.assertEqual(self.say("her").status_code, 200)
        self.assertEqual((len(call.INBOX["me"]), len(call.INBOX["her"])), (1, 1))

    def test_every_language_pair_uses_the_right_codes(self):
        for source in sorted(call.SPOKEN):
            for target in sorted(call.SPOKEN):
                call.LANG.update(me=source, her=target)
                call.USED.clear()
                self.sarvam.calls.clear()
                self.assertEqual(self.say("me", source + target).status_code, 200)
                paths = [path for path, _ in self.sarvam.calls]
                self.assertEqual(self.sarvam.calls[0][1]["data"]["language_code"], source)
                self.assertEqual("/translate" in paths, source != target, (source, target))
                if source != target:
                    body = self.sarvam.calls[1][1]["json"]
                    self.assertEqual((body["source_language_code"], body["target_language_code"]), (source, target))

    def test_retry_is_not_delivered_twice(self):
        self.say("me", "same")
        self.say("me", "same")
        self.assertEqual(len(call.INBOX["her"]), 1)

    def test_retry_after_a_failure_is_tried_again(self):
        self.sarvam.failing = {"/translate"}
        self.assertEqual(self.say("me", "again").status_code, 502)
        self.sarvam.failing = set()
        self.assertEqual(self.say("me", "again").status_code, 200)
        self.assertEqual(len(call.INBOX["her"]), 1)

    def test_silence_is_not_delivered(self):
        self.sarvam.heard = "   "
        self.assertEqual(self.say("me").status_code, 422)
        self.assertEqual(call.INBOX["her"], [])

    def test_missing_recording(self):
        self.assertEqual(self.post("me", "/say", data={"who": "me"}).status_code, 400)

    def test_next_returns_only_new_messages(self):
        self.join("her")
        self.say("me", "1")
        self.say("me", "2")
        data = self.get("her", "/next?after=1").get_json()
        self.assertEqual((len(data["messages"]), data["latest"]), (1, 2))


class Access(CallCase):
    def test_cannot_speak_as_the_other_person(self):
        self.assertEqual(self.say("me", who="her").status_code, 403)

    def test_second_device_is_refused(self):
        self.join("me")
        stranger = call.call.test_client()
        stranger.get(self.url("me"))
        for path in ("/next?after=0", "/voices"):
            self.assertEqual(stranger.get(self.url("me", path)).status_code, 403, path)
        self.assertEqual(stranger.post(self.url("me", "/say")).status_code, 403)

    def test_unknown_link_and_language(self):
        self.assertEqual(self.phone["me"].get("/c/wrong").status_code, 404)
        self.assertEqual(self.post("me", "/lang?lang=fr-FR").status_code, 400)

    def test_she_cannot_use_your_suggestions(self):
        self.assertEqual(self.post("her", "/idea").status_code, 403)

    def test_audio_is_only_for_its_listener(self):
        self.say("me")
        job = call.INBOX["her"][0]["id"]
        self.assertEqual(self.get("me", f"/audio/{job}").status_code, 404)
        self.assertEqual(self.get("her", f"/audio/{job}").data, b"abcdef")

    def test_request_limit(self):
        codes = [self.say("me", str(n)).status_code for n in range(call.LIMIT + 1)]
        self.assertEqual(codes[-2:], [200, 429])


class MeaningCheck(CallCase):
    def check(self, verdict):
        self.sarvam.chat = verdict
        check = self.say("me", verdict).get_json()["check"]
        return self.post("me", f"/check/{check}").get_json()["same"]

    def test_verdicts(self):
        self.assertIs(self.check("SAME"), True)
        self.assertIs(self.check("DIFFERENT"), False)
        self.assertIsNone(self.check("unsure"))

    def test_only_the_speaker_can_read_it(self):
        check = self.say("me").get_json()["check"]
        self.assertEqual(self.post("her", f"/check/{check}").status_code, 404)

    def test_no_check_when_nothing_was_translated(self):
        call.LANG["her"] = "en-IN"
        self.assertEqual(self.say("me").get_json()["check"], "")


class SuggestionsAndVoices(CallCase):
    def test_suggestion_is_sent_to_her(self):
        self.sarvam.chat = "What did you cook?"
        idea = self.post("me", "/idea").get_json()
        self.assertEqual(self.post("me", f"/ask/{idea['id']}").status_code, 200)
        self.assertEqual(len(call.INBOX["her"]), 1)

    def test_saved_question_when_the_model_fails(self):
        self.sarvam.failing = {"/v1/chat", "/translate"}
        self.assertIn(self.post("me", "/idea").get_json()["text"], call.BACKUP_IDEAS)

    def test_add_use_and_delete_a_voice(self):
        form = {"name": "Me", "audio": (io.BytesIO(b"voice"), "v.webm")}
        self.assertEqual(self.post("me", "/voices", data=form).get_json()["names"], ["Me"])
        self.say("me", speaker="Me")
        self.assertEqual(app.JOBS[call.INBOX["her"][0]["id"]]["voice"], "voice-123")
        self.assertEqual(self.phone["me"].delete(self.url("me", "/voices/Me")).get_json()["names"], [])

    def test_broken_cloned_voice_falls_back_to_standard(self):
        job = app.remember(native="x", native_lang="od-IN", speak="x", speak_lang="od-IN", voice="v", pace=0.9)
        call.INBOX["her"].append({"id": job, "text": "x"})
        self.sarvam.failing = {"/voices/clone"}
        self.assertEqual(self.get("her", f"/audio/{job}").data, b"abcdef")


if __name__ == "__main__":
    unittest.main()
