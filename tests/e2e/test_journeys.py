"""Smoothness: the screen fits small phones, and double taps and redialling don't break anything."""
import unittest

from test_browser import BrowserCase, call, expect, wav

# small to large phones, phones turned sideways, tablets and desktops
SCREENS = [(320, 568), (360, 640), (390, 844), (430, 932), (667, 375), (844, 390), (768, 1024), (1024, 768), (1440, 900)]

# Visible controls that are covered by the bottom bar, or too small to tap comfortably
HIDDEN = """() => {
  const top = document.getElementById('bar').getBoundingClientRect().top;
  return [...document.querySelectorAll('button, a, select')].filter(e => e.offsetParent && !e.closest('#bar') && !e.closest('#panel'))
    .filter(e => { const r = e.getBoundingClientRect(); return r.bottom > top + 1 || r.top < 0 || r.height < 44; })
    .map(e => e.id || e.dataset.lang);
}"""


class FitsThePhone(BrowserCase):
    MICROPHONE = wav(0, 2)

    def check_all_screens(self, *pages):
        for width, height in SCREENS:
            for page in pages:
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(150)
                self.assertEqual(page.evaluate(HIDDEN), [], f"{width}x{height}")
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_before_the_call_on_every_screen(self):
        self.check_all_screens(self.open("me"), self.open("her"))

    def test_during_the_call_on_every_screen(self):
        self.sarvam.chat = "What was your favourite food when you were little, and who used to cook it for you?"
        self.sarvam.translated = self.sarvam.chat
        me, her = self.connect()
        me.click("#idea")
        expect(me.locator("#ask")).to_be_visible()
        for width, height in SCREENS:
            for page in (me, her):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(150)
                if page is me:   # on short screens the answer buttons must be one short scroll away, never covered
                    page.locator("#ask").evaluate("e => e.scrollIntoView({block: 'center'})")
                    self.assertTrue(page.evaluate("""() => ['ask', 'dismiss'].every(id => {
                        const r = document.getElementById(id).getBoundingClientRect();
                        return r.top >= 0 && r.bottom <= document.getElementById('bar').getBoundingClientRect().top + 1; })"""), f"{width}x{height}")
                else:
                    self.assertEqual(page.evaluate(HIDDEN), [], f"{width}x{height}")
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_her_call_screen_stays_simple(self):
        me, her = self.connect()
        shown = her.evaluate("() => [...document.querySelectorAll('button, a, select')].filter(e => e.offsetParent).map(e => e.id)")
        self.assertEqual([b for b in shown if b != "replay"], ["langbtn", "mute", "route", "join"])

    def test_flashcard_front_and_back_on_every_screen(self):
        call.PHRASES["me"].append({"id": "p1", "text": "ଆପଣ ଆଜି କ'ଣ ରାନ୍ଧିଲେ ଏବଂ କାହା ସହିତ ଖାଇଲେ", "meaning": "What did you cook today, and who did you eat it with?", "lang": "od-IN"})
        me = self.open("me")
        me.click("#learn")
        for width, height in SCREENS:
            me.set_viewport_size({"width": width, "height": height})
            box = me.locator("#show").bounding_box()
            self.assertLessEqual(box["y"] + box["height"], height, f"{width}x{height}")
        me.click("#show")
        for width, height in SCREENS:
            me.set_viewport_size({"width": width, "height": height})
            for button in ("#again", "#good"):
                box = me.locator(button).bounding_box()
                self.assertLessEqual(box["y"] + box["height"], height, f"{button} {width}x{height}")
            self.assertLessEqual(me.evaluate("document.documentElement.scrollWidth"), width)

    def test_empty_learn_page_shows_one_message_and_no_buttons(self):
        me = self.open("me")
        me.click("#learn")
        expect(me.locator("#status")).to_have_text("Nothing yet. Make a call first.")
        for hidden in ("#show", "#answer", "#restart", "#card"):
            expect(me.locator(hidden)).to_be_hidden()


class RoughHandling(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_redialling_five_times_keeps_working(self):
        me, her = self.connect()
        for _ in range(5):
            me.click("#join")
            me.click("#join")
            expect(me.locator("#status")).to_have_text("Connected", timeout=10000)
        self.assertEqual(me.evaluate("stream.getTracks().filter(t => t.readyState === 'live').length"), 1)

    def test_double_tapping_call_starts_one_call(self):
        me = self.open("me")
        me.evaluate("() => { const b = document.getElementById('join'); b.click(); b.click(); }")
        expect(me.locator("#join span")).to_have_text("End")
        me.wait_for_timeout(1500)
        self.assertEqual(me.evaluate("session"), 1)

    def test_tapping_ask_twice_sends_one_question(self):
        self.sarvam.chat = "What did you cook?"
        me, _ = self.connect()
        me.click("#idea")
        expect(me.locator("#ask")).to_be_visible()
        me.evaluate("() => { const b = document.getElementById('ask'); b.click(); b.click(); }")
        me.wait_for_timeout(2000)
        self.assertEqual(len(call.INBOX["her"]), 1)

    def test_tapping_got_it_twice_grades_one_card(self):
        for n in (1, 2):
            call.PHRASES["me"].append({"id": f"p{n}", "text": f"two words {'x' * n}", "meaning": "m", "lang": "od-IN"})
        me = self.open("me")
        me.click("#learn")
        me.click("#show")
        me.evaluate("() => { const b = document.getElementById('good'); b.click(); b.click(); }")
        expect(me.locator("#done")).to_have_text("1")
        expect(me.locator("#new")).to_have_text("1")


if __name__ == "__main__":
    unittest.main()
