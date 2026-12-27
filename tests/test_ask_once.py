from support import CallCase, call


class AskOnce(CallCase):
    def test_a_retried_question_is_delivered_only_once(self):
        job = self.post("me", "/idea").get_json()["id"]
        first = self.post("me", f"/ask/{job}").get_json()
        second = self.post("me", f"/ask/{job}").get_json()
        self.assertEqual(first, second)
        self.assertEqual(len(call.INBOX["her"]), 1)
