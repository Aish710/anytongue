from support import CallCase, call


class NoRepeating(CallCase):
    LINE = "Maybe I will go to Singapore, what should I buy?"

    def test_the_same_line_is_not_delivered_again_and_again(self):
        self.sarvam.heard = self.LINE
        self.assertEqual(self.say("her", "a").status_code, 200)
        for phrase in ("b", "c", "d"):
            self.assertEqual(self.say("her", phrase).status_code, 422)
        self.assertEqual(len(call.INBOX["me"]), 1)

    def test_an_echo_picked_up_by_the_other_phone_is_dropped(self):
        self.sarvam.heard, self.sarvam.translated = "ମୁଁ ସିଙ୍ଗାପୁର ଯାଇପାରେ କିଣିବି କଣ", self.LINE
        self.say("her", "a")
        self.sarvam.heard = self.LINE
        self.assertEqual(self.say("me", "b").status_code, 422)
        self.assertEqual(call.INBOX["her"], [])

    def test_short_answers_and_later_repeats_still_go_through(self):
        self.sarvam.heard = "yes yes"
        self.assertEqual([self.say("her", p).status_code for p in "ab"], [200, 200])
        self.sarvam.heard = self.LINE
        self.say("her", "c")
        call.RECENT[:] = [(t - 60, w) for t, w in call.RECENT]
        self.assertEqual(self.say("her", "d").status_code, 200)

    def test_noise_without_words_is_ignored(self):
        self.sarvam.heard = " ... "
        self.assertEqual(self.say("her").status_code, 422)
        self.assertEqual(call.INBOX["me"], [])

    def test_a_reworded_suggestion_is_not_offered_twice(self):
        self.sarvam.chat = "What did you cook today?"
        first = self.post("me", "/idea").get_json()
        self.sarvam.chat = "What did you cook today, Grandma?"
        self.post("me", "/idea")
        questions = list(call.IDEAS.values())
        self.assertEqual(len(questions), len(set(questions)))
        self.assertNotIn("What did you cook today, Grandma?", questions)
