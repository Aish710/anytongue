"""Learn (phrasebook and practice) and the conversation suggestions. IDs match FEATURES.md."""
import io
import unittest

from support import CallCase, app, call


class Learn(CallCase):
    def hear(self, said="ତୁମେ ଖାଇଲ କି?", meaning="Have you eaten?"):
        """Grandma says something; returns the newest phrase offered to you."""
        self.sarvam.heard, self.sarvam.translated = said, meaning
        self.say("her", said)
        offered = self.get("me", "/phrases").get_json()["recent"]
        return offered[0] if offered else None

    def book(self):
        return self.get("me", "/phrases").get_json()["saved"]

    def test_LEA01_original_script_meaning_and_language_are_kept(self):
        phrase = self.hear()
        self.assertEqual((phrase["text"], phrase["meaning"], phrase["lang"]), ("ତୁମେ ଖାଇଲ କି?", "Have you eaten?", "od-IN"))

    def test_LEA02_fragments_and_speeches_are_not_offered(self):
        self.assertIsNone(self.hear("ହଁ"))
        self.assertIsNone(self.hear("word " * 30))

    def test_LEA03_a_repeated_phrase_is_offered_once(self):
        self.hear()
        self.hear("ତୁମେ ଖାଇଲ କି")
        self.assertEqual(len(call.PHRASES["me"]), 1)

    def test_LEA04_nothing_to_learn_in_the_same_language(self):
        call.LANG["her"] = "en-IN"
        self.assertIsNone(self.hear("have you eaten", "x"))

    def test_LEA05_saving_twice_keeps_one_and_it_persists(self):
        phrase = self.hear()
        for _ in range(2):
            self.assertEqual(self.post("me", f"/phrases/{phrase['id']}/save").status_code, 200)
        call.PHRASES["me"].clear()   # as after a restart
        self.assertEqual([p["text"] for p in self.book()], [phrase["text"]])

    def test_LEA06_mark_learned_and_back(self):
        phrase = self.hear()
        self.post("me", f"/phrases/{phrase['id']}/save")
        for expected in (True, False):
            self.assertIs(self.post("me", f"/phrases/{phrase['id']}/learned").get_json()["learned"], expected)

    def test_LEA07_delete_removes_it_everywhere(self):
        phrase = self.hear()
        self.post("me", f"/phrases/{phrase['id']}/save")
        self.phone["me"].delete(self.url("me", f"/phrases/{phrase['id']}"))
        self.assertEqual(self.get("me", "/phrases").get_json(), {"saved": [], "recent": []})

    def test_LEA08_the_other_person_cannot_reach_your_phrases(self):
        phrase = self.hear()
        self.post("me", f"/phrases/{phrase['id']}/save")
        self.assertEqual(self.get("her", f"/phrases/{phrase['id']}/audio").status_code, 404)
        self.assertEqual(self.phone["her"].delete(self.url("her", f"/phrases/{phrase['id']}")).status_code, 404)
        self.assertEqual(len(self.book()), 1)

    def test_LEA09_second_device_is_refused(self):
        self.join("me")
        self.assertEqual(call.call.test_client().get(self.url("me", "/phrases")).status_code, 403)

    def test_LEA10_listen_uses_a_standard_voice(self):
        phrase = self.hear()
        self.assertEqual(self.get("me", f"/phrases/{phrase['id']}/audio").data, b"abcdef")
        self.assertEqual(self.sarvam.calls[-1][0], "/text-to-speech/stream")

    def test_LEA11_romanised_spelling(self):
        phrase = self.hear()
        self.assertEqual(self.get("me", f"/phrases/{phrase['id']}/romanised").get_json()["roman"], "roman")

    def test_LEA12_practice_says_whether_it_was_understood(self):
        phrase = self.hear()
        for heard, close in ((phrase["text"], True), ("something else entirely", False), (None, False)):
            self.sarvam.heard = heard
            form = {"audio": (io.BytesIO(b"v"), "t.webm")}
            self.assertIs(self.post("me", f"/phrases/{phrase['id']}/practise", data=form).get_json()["close"], close)

    def test_LEA13_damaged_phrasebook_is_set_aside_not_erased(self):
        with open(call.BOOK_FILE, "w") as f:
            f.write("{broken")
        self.assertEqual(self.book(), [])
        with open(call.BOOK_FILE + ".damaged") as f:
            self.assertEqual(f.read(), "{broken")


class Connect(CallCase):
    def idea(self, reply):
        self.sarvam.chat = reply
        self.sarvam.failing = {"/translate"}
        return self.post("me", "/idea").get_json()["text"]

    def test_CON01_the_model_is_given_the_conversation(self):
        self.say("her")
        self.post("me", "/idea")
        prompt = next(" ".join(m["content"] for m in k["json"]["messages"]) for p, k in self.sarvam.calls if "chat" in p)
        self.assertIn("Grandma:", prompt)

    def test_CON02_a_repeated_question_is_replaced(self):
        first = self.idea("What did you cook?")
        self.assertNotEqual(self.idea("What did you cook?"), first)

    def test_CON03_a_very_long_question_is_replaced(self):
        self.assertIn(self.idea("why " * 50), call.BACKUP_IDEAS)

    def test_CON04_a_new_call_starts_with_no_memory(self):
        self.say("me")
        self.post("me", "/leave")
        self.assertEqual(call.HISTORY, [])


if __name__ == "__main__":
    unittest.main()
