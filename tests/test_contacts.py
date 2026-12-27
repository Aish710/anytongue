"""Contacts, call history, the remembered language and pausing the other microphone."""
import time
import unittest

from support import CallCase, call


class Contacts(CallCase):
    def add(self, name="Nana"):
        people = self.post("me", "/contacts", json={"name": name}).get_json()["contacts"]
        new = people[-1]
        return new["id"], new["link"].rsplit("/", 1)[1]

    def test_each_contact_gets_their_own_link_and_name(self):
        cid, key = self.add()
        self.assertEqual(call.CONTACT_OF[key], cid)
        self.assertEqual(self.phone["her"].get(f"/c/{key}/info").get_json()["me"], "Nana")

    def test_any_contact_can_be_renamed(self):
        cid, _ = self.add()
        for who, name in ((cid, "Nani"), (call.FIRST, "Aai")):
            self.assertEqual(self.post("me", f"/contacts/{who}", json={"name": name}).status_code, 200)
        self.assertEqual((call.CONTACTS[cid]["name"], call.NAMES["her"]), ("Nani", "Aai"))
        self.assertEqual(self.post("me", f"/contacts/{cid}", json={"name": " "}).status_code, 400)
        self.assertEqual(self.post("her", f"/contacts/{cid}", json={"name": "x"}).status_code, 403)

    def test_switching_contact_carries_nothing_over(self):
        self.say("me")
        self.say("her", "two")
        cid, _ = self.add()
        self.post("me", f"/contacts/{cid}/select")
        self.assertEqual((call.INBOX, call.HISTORY, call.NAMES["her"]), ({"me": [], "her": []}, [], "Nana"))
        self.assertEqual(self.get("her", "/next?after=0").status_code, 200)   # an idle line is free for them
        self.assertEqual(call.ACTIVE["id"], call.FIRST)

    def test_a_contact_cannot_break_into_another_call(self):
        _, key = self.add()
        self.join("me")
        phone = call.call.test_client()
        self.assertEqual(phone.get(f"/c/{key}/next?after=0").status_code, 409)
        self.assertFalse(phone.get(f"/c/{key}/ring").get_json()["calling"])

    def test_words_are_kept_separately_for_each_contact(self):
        cid, _ = self.add()
        self.assertEqual(call.book_key("her"), "her")
        self.post("me", f"/contacts/{cid}/select")
        self.assertEqual(call.book_key("her"), f"her:{cid}")

    def test_removing_a_contact_ends_their_link(self):
        cid, key = self.add()
        self.assertEqual(self.phone["me"].delete(self.url("me", f"/contacts/{cid}")).status_code, 200)
        self.assertEqual(self.phone["her"].get(f"/c/{key}/next?after=0").status_code, 404)
        self.assertEqual(self.phone["me"].delete(self.url("me", f"/contacts/{call.FIRST}")).status_code, 400)

    def test_only_the_caller_manages_contacts(self):
        self.assertEqual(self.get("her", "/contacts").status_code, 403)
        self.assertEqual(self.post("her", "/contacts", json={"name": "x"}).status_code, 403)
        self.assertEqual(self.post("me", "/contacts", json={"name": "  "}).status_code, 400)

    def test_contacts_and_languages_are_remembered_after_a_restart(self):
        cid, _ = self.add("ନାନା")
        self.post("me", "/lang?lang=hi-IN")
        call.CONTACTS.clear()
        call.CONTACTS[call.FIRST] = {"name": "x", "lang": "od-IN"}
        call.LANG["me"] = "en-IN"
        call.load_names()
        self.assertEqual((call.CONTACTS[cid]["name"], call.LANG["me"]), ("ନାନା", "hi-IN"))


class History(CallCase):
    def log(self, role="me"):
        return self.get(role, "/log").get_json()["calls"]

    def test_an_answered_call_is_listed_for_both(self):
        self.join("me")
        self.join("her")
        self.post("me", "/leave")
        self.post("her", "/leave")
        mine, hers = self.log()[0], self.log("her")[0]
        self.assertEqual((mine["name"], mine["status"], mine["outgoing"]), ("Grandma", "answered", True))
        self.assertEqual((hers["name"], hers["outgoing"], len(self.log())), ("Aishani", False, 1))

    def test_missed_and_declined_calls(self):
        self.join("her")
        self.post("her", "/leave")
        self.assertEqual((self.log()[0]["status"], self.log()[0]["outgoing"]), ("missed", False))
        self.join("me")
        self.post("her", "/decline")
        self.post("me", "/leave")
        self.assertEqual([c["status"] for c in self.log()], ["declined", "missed"])

    def test_closed_tabs_still_end_the_call(self):
        self.join("me")
        self.join("her")
        call.SEEN.update(me=time.time() - 60, her=time.time() - 60)
        self.assertEqual(self.log()[0]["status"], "answered")

    def test_history_holds_no_words_and_can_be_cleared(self):
        self.join("me")
        self.say("me")
        self.post("me", "/leave")
        with open(call.CALLS_FILE, encoding="utf-8") as f:
            self.assertNotIn("Have you eaten", f.read())
        self.assertEqual(self.phone["me"].delete(self.url("me", "/log")).get_json()["calls"], [])


class ListeningPause(CallCase):
    def test_the_other_phone_learns_when_this_one_is_playing(self):
        self.join("me")
        self.join("her")
        self.post("her", "/playing?on=1")
        self.assertTrue(self.get("me", "/next?after=0&here=1&busy=0").get_json()["other_busy"])
        self.post("her", "/playing?on=0")
        self.assertFalse(self.get("me", "/next?after=0&here=1&busy=1").get_json()["other_busy"])

    def test_a_reworded_echo_is_dropped(self):
        self.sarvam.heard, self.sarvam.translated = "ମୁଁ ସିଙ୍ଗାପୁର ଯାଇପାରେ କିଣିବି କଣ", "Maybe I will go to Singapore, what should I buy?"
        self.say("her", "a")
        self.sarvam.heard, self.sarvam.translated = "maybe I go Singapore what should I buy", "x"
        self.assertEqual(self.say("me", "b").status_code, 422)


if __name__ == "__main__":
    unittest.main()
