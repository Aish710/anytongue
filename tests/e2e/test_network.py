"""Every button on the call, and what happens on a slow, stalled or interrupted connection."""
import unittest

from test_browser import BrowserCase, call, expect, wav

SLOW = {"offline": False, "latency": 1200, "downloadThroughput": 6000, "uploadThroughput": 4000}  # about 2G


def slow_down(page):
    session = page.context.new_cdp_session(page)
    session.send("Network.enable")
    session.send("Network.emulateNetworkConditions", SLOW)


class SlowNetwork(BrowserCase):
    def test_both_sides_are_translated_on_a_2g_like_connection(self):
        me, her = self.connect()
        slow_down(me)
        slow_down(her)
        expect(her.locator("#text")).to_have_text("translated", timeout=60000)
        expect(me.locator("#text")).to_have_text("translated", timeout=60000)


class BadNetwork(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_stalled_sound_does_not_leave_the_microphone_deaf(self):
        me, _ = self.connect()
        held = []
        me.route("**/audio/stall", lambda route: held.append(route))   # never answers
        me.evaluate("void play({id: 'stall'})")
        try:
            self.wait_until(lambda: me.evaluate("playing === false"), 50)
        finally:
            for route in held:
                route.abort()

    def test_phrase_spoken_during_a_long_outage_arrives_afterwards(self):
        me, _ = self.connect()
        down = [True]
        me.route("**/say", lambda route: route.abort() if down else route.continue_())
        me.evaluate("send(new Blob(['x']))")
        me.wait_for_timeout(27000)
        down.clear()
        self.wait_until(lambda: call.INBOX["her"], 30)

    def test_suggestion_button_recovers_if_the_request_hangs(self):
        me, _ = self.connect()
        held = []
        me.route("**/idea", lambda route: held.append(route))
        me.click("#idea")
        try:
            expect(me.locator("#idea")).to_be_enabled(timeout=40000)
        finally:
            for route in held:
                try:
                    route.abort()
                except Exception:
                    pass   # the page already gave up on it

    def test_microphone_comes_back_after_an_interruption(self):
        me, _ = self.connect()
        me.evaluate("stream.getTracks().forEach(t => t.stop()); document.dispatchEvent(new Event('visibilitychange'))")
        self.wait_until(lambda: me.evaluate("stream.getTracks()[0].readyState") == "live", 10)


class Rejoining(BrowserCase):
    def test_reloading_the_page_and_rejoining_carries_on_the_call(self):
        me, her = self.connect()
        expect(her.locator("#text")).to_have_text("translated", timeout=20000)
        her.reload()
        expect(her.locator("#join span")).not_to_be_empty()
        her.click("#join")
        expect(her.locator("#status")).to_have_text("ସଂଯୋଗ ହୋଇଛି", timeout=10000)   # her screen is in Odia
        expect(her.locator("#text")).to_have_text("translated", timeout=20000)


class Buttons(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_screen_shows_waiting_after_the_other_person_leaves(self):
        me, her = self.connect()
        her.click("#join")
        expect(me.locator("#status")).to_have_text("Waiting for Grandma...", timeout=10000)

    def test_mute_stops_sending_and_unmute_resumes(self):
        me, _ = self.connect()
        me.click("#mute")
        self.assertTrue(me.evaluate("muted"))
        me.click("#mute")
        self.assertFalse(me.evaluate("muted"))

    def test_suggestion_reaches_the_other_phone_and_can_be_replayed(self):
        self.sarvam.chat = "What did you cook?"
        me, her = self.connect()
        me.click("#idea")
        me.click("#ask")
        expect(me.locator("#suggestion")).to_have_text("Sent.")
        expect(her.locator("#text")).to_have_text("translated", timeout=10000)
        expect(her.locator("#replay")).to_be_visible(timeout=10000)
        her.click("#replay")
        self.wait_until(lambda: her.evaluate("playing === false"), 10)

    def test_every_language_can_be_chosen(self):
        me = self.open("me")
        for code in ("hi-IN", "od-IN", "en-IN"):
            if not me.locator("#langs").is_visible():
                me.click("#langbtn")
            me.click(f"[data-lang={code}]")
            self.wait_until(lambda: call.LANG["me"] == code)
        for code in ("bn-IN", "ta-IN", "te-IN", "mr-IN", "gu-IN", "kn-IN", "ml-IN", "pa-IN"):
            if not me.locator("#langs").is_visible():
                me.click("#langbtn")
            me.select_option("#other", code)
            self.wait_until(lambda: call.LANG["me"] == code)

    def test_voice_can_be_saved_used_and_deleted(self):
        me, _ = self.connect()
        me.on("dialog", lambda d: d.accept("Asha" if d.type == "prompt" else ""))
        me.click("#more")
        me.click("#add")
        expect(me.locator("#status")).to_have_text("Voice saved.", timeout=25000)
        expect(me.locator("#speaker")).to_have_value("Asha")
        me.click("#remove")
        expect(me.locator("#speaker option")).to_have_count(1)

    def test_tap_to_talk_mode(self):
        me, _ = self.connect()
        me.click("#more")
        me.uncheck("#auto")
        self.assertTrue(me.evaluate("muted"))
        me.click("#mute")
        self.assertFalse(me.evaluate("muted"))

    def test_invite_link_is_offered_to_the_caller_only(self):
        me = self.open("me")
        expect(me.locator("#invite")).to_be_visible()
        self.assertIn(self.key["her"], me.locator("#invite").get_attribute("href"))
        expect(self.open("her").locator("#invite")).to_be_hidden()

    def test_a_card_can_be_heard_and_brought_back_with_again(self):
        call.PHRASES["me"].append({"id": "p1", "text": "two words", "meaning": "meaning", "lang": "od-IN"})
        me = self.open("me")
        me.click("#learn")
        me.click("#show")
        with me.expect_response("**/phrases/p1/audio"):
            me.click("#listen")
        me.click("#again")
        expect(me.locator("#learning")).to_have_text("1")
        expect(me.locator("#said")).to_have_text("two words")
        expect(me.locator("#meaning")).to_be_hidden()


if __name__ == "__main__":
    unittest.main()
