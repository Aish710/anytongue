"""The incoming call screen, the speaker button, and what happens in silence or after a half-heard sound."""
import unittest

from test_browser import BrowserCase, call, expect, wav
from test_journeys import SCREENS


class Incoming(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_incoming_screen_has_accept_and_decline_only(self):
        me, her = self.open("me"), self.open("her")
        me.click("#join")
        expect(her.locator("#decline")).to_be_visible(timeout=10000)
        shown = her.evaluate("() => [...document.querySelectorAll('button, a')].filter(e => e.offsetParent).map(e => e.id)")
        self.assertEqual(shown, ["langbtn", "decline", "join"])

    def test_decline_tells_the_caller_and_stops_ringing(self):
        me, her = self.open("me"), self.open("her")
        me.click("#join")
        her.click("#decline")
        expect(me.locator("#status")).to_have_text("They can't talk right now.", timeout=10000)
        expect(her.locator("#decline")).to_be_hidden()
        self.assertFalse(me.evaluate("live"))
        me.click("#join")
        expect(her.locator("#decline")).to_be_visible(timeout=10000)


class Speaker(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_button_says_whether_the_speaker_is_on(self):
        me, _ = self.connect()
        me.evaluate("() => { window.used = []; route = async on => used.push(on); document.getElementById('route').hidden = false; draw(); }")
        expect(me.locator("#route")).to_contain_text("Speaker ON")
        me.click("#route")
        expect(me.locator("#route")).to_contain_text("Speaker OFF")
        me.click("#route")
        expect(me.locator("#route")).to_contain_text("Speaker ON")
        self.assertEqual(me.evaluate("used"), [False, True])


    def test_every_call_button_fits_every_screen(self):
        me, _ = self.connect()
        me.evaluate("() => { route = async () => {}; document.getElementById('route').hidden = false; draw(); }")
        for width, height in SCREENS:
            me.set_viewport_size({"width": width, "height": height})
            me.wait_for_timeout(150)
            for button in ("#mute", "#route", "#replay", "#idea", "#more", "#join"):
                box = me.locator(button).bounding_box()
                self.assertTrue(box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height + 1,
                                f"{button} {width}x{height} {box}")


class Silence(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_a_question_is_suggested_once_and_never_sent_by_itself(self):
        self.sarvam.chat = "What did you cook?"
        me, _ = self.connect()
        me.evaluate("() => { quietAfter = 1000; }")
        expect(me.locator("#ask")).to_be_visible(timeout=10000)
        me.click("#dismiss")
        me.wait_for_timeout(3000)
        expect(me.locator("#ask")).to_be_hidden()
        self.assertEqual(sum(path == "/v1/chat/completions" for path, _ in self.sarvam.calls), 1)
        self.assertEqual(call.INBOX["her"], [])

    def test_silence_sends_nothing(self):
        self.connect()
        self.browser.contexts[0].pages[0].wait_for_timeout(12000)
        self.assertEqual(call.INBOX, {"me": [], "her": []})


class SameRoom(BrowserCase):
    def test_the_other_microphone_pauses_while_one_phone_is_playing(self):
        me, her = self.connect()
        me.evaluate("() => { window.sent = 0; }")
        her.evaluate("tellPlaying(true)")
        self.wait_until(lambda: me.evaluate("peerBusy"))
        me.wait_for_timeout(1000)
        sent = []
        me.on("request", lambda r: r.url.endswith("/say") and sent.append(1))
        me.wait_for_timeout(9000)
        self.assertEqual(sent, [])
        her.evaluate("tellPlaying(false)")
        self.wait_until(lambda: not me.evaluate("peerBusy"))
        self.wait_until(lambda: sent)


class HomeScreen(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_ringer_sounds_on_both_phones(self):
        me, her = self.open("me"), self.open("her")
        her.click("h1")
        me.click("#join")
        self.wait_until(lambda: her.evaluate("rings") > 0)
        self.wait_until(lambda: me.evaluate("rings") > 0)

    def test_adding_and_choosing_a_person(self):
        me = self.open("me")
        me.on("dialog", lambda d: d.accept("Nana"))
        me.click("#tab-contacts")
        me.click("#addperson")
        expect(me.locator("#contacts li")).to_have_count(2)
        me.locator("#contacts li").nth(1).get_by_text("Choose").click()
        expect(me.locator("#who")).to_have_text("Nana")

    def test_a_finished_call_shows_in_recents(self):
        me, her = self.connect()
        her.click("#join")
        me.click("#join")
        expect(me.locator("#recents li")).to_contain_text("Grandma", timeout=10000)

    def test_language_is_asked_once_and_kept(self):
        me = self.open("me")
        me.click("[data-lang=hi-IN]")
        self.wait_until(lambda: call.LANG["me"] == "hi-IN")
        me.reload()
        expect(me.locator("#langbtn")).to_contain_text("हिन्दी")
        expect(me.locator("#langs")).to_be_hidden()

    def test_every_screen_size_with_contacts_and_recents(self):
        me = self.open("me")
        for tab in ("#tab-contacts", "#tab-recents"):
            me.click(tab)
            for width, height in SCREENS:
                me.set_viewport_size({"width": width, "height": height})
                box = me.locator("#join").bounding_box()
                self.assertLessEqual(box["y"] + box["height"], height, f"{width}x{height}")
                self.assertLessEqual(me.evaluate("document.documentElement.scrollWidth"), width)


class HalfHeard(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_a_sound_that_breaks_off_is_not_started_again(self):
        me, _ = self.connect()
        plays = me.evaluate("""async () => {
          let n = 0;
          player.play = () => { n++; Object.defineProperty(player, 'currentTime', {value: 1, configurable: true});
                                setTimeout(() => player.onerror(), 50); return Promise.resolve(); };
          await play({id: 'x'});
          return n;
        }""")
        self.assertEqual(plays, 1)


if __name__ == "__main__":
    unittest.main()
