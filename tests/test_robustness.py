"""Bad input, odd replies from the service, many requests at once, and browser protections."""
import io
import threading
import unittest

from support import CallCase, app, call


class OddInput(CallCase):
    def add(self, name):
        return self.post("me", "/voices", data={"name": name, "audio": (io.BytesIO(b"v"), "v.webm")})

    def test_every_accepted_voice_name_can_be_deleted(self):
        for name in ("Mum/Dad", "..", ".", "Nani?", "a#b", "100%"):
            if self.add(name).status_code == 200:
                self.phone["me"].delete(self.url("me", "/voices/" + call.requests.utils.quote(name, safe="")))
            self.assertEqual(call.load_voices()["me"], {}, name)

    def test_empty_transcript_from_the_service_is_not_a_crash(self):
        self.sarvam.heard = None
        self.assertIn(self.say("me").status_code, (422, 502))

    def test_empty_translation_is_not_delivered(self):
        for nothing in (None, "", "  "):
            self.sarvam.translated = nothing
            self.assertEqual(self.say("me", repr(nothing)).status_code, 502, repr(nothing))
        self.assertEqual(call.INBOX["her"], [])

    def test_negative_position_does_not_rewind(self):
        self.join("her")
        self.say("me", "1")
        self.say("me", "2")
        data = self.get("her", "/next?after=-1").get_json()
        self.assertEqual((len(data["messages"]), data["latest"]), (2, 2))


class Concurrency(CallCase):
    def run_together(self, jobs):
        results = []
        threads = [threading.Thread(target=lambda job=job: results.append(job())) for job in jobs]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        return results

    def speak(self, phrase):
        client = call.call.test_client()
        form = {"who": "me", "phrase": phrase, "audio": (io.BytesIO(b"s"), "c.webm")}
        return client.post(self.url("me", "/say"), data=form).status_code

    def test_thirty_phrases_at_once_all_arrive_once(self):
        codes = self.run_together([lambda n=n: self.speak(str(n)) for n in range(30)])
        self.assertEqual(codes, [200] * 30)
        self.assertEqual(len({m["id"] for m in call.INBOX["her"]}), 30)

    def test_same_phrase_sent_ten_times_at_once_arrives_once(self):
        codes = self.run_together([lambda: self.speak("same")] * 10)
        self.assertTrue(set(codes) <= {200, 409}, codes)
        self.assertEqual(len(call.INBOX["her"]), 1)

    def test_voices_saved_at_once_are_all_kept(self):
        def add(n):
            form = {"name": f"v{n}", "audio": (io.BytesIO(b"v"), "v.webm")}
            return call.call.test_client().post(self.url("me", "/voices"), data=form).status_code

        codes = self.run_together([lambda n=n: add(n) for n in range(20)])
        self.assertEqual(codes, [200] * 20)
        self.assertEqual(len(call.load_voices()["me"]), 20)


class Protections(CallCase):
    def test_page_cannot_be_framed_or_leak_its_address(self):
        headers = self.get("me").headers
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("frame-ancestors 'none'", headers.get("Content-Security-Policy", ""))

    def test_private_answers_are_not_stored_by_caches(self):
        for path in ("", "/info", "/ring"):
            self.assertIn("no-store", self.get("me", path).headers.get("Cache-Control", ""), path)


if __name__ == "__main__":
    unittest.main()
