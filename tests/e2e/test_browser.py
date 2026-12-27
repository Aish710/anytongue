"""End to end: two real browsers on one real server, with a fake microphone and a stand-in for Sarvam.
Needs: pip install playwright && playwright install chromium
Run:   python -m unittest discover tests/e2e"""
import io
import math
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from support import CallCase, call  # noqa: E402
from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    raise unittest.SkipTest("playwright is not installed")


def wav(seconds_of_tone, seconds_of_quiet):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        tone = [int(12000 * math.sin(i / 6)) for i in range(int(16000 * seconds_of_tone))]
        samples = tone + [0] * int(16000 * seconds_of_quiet)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return out.getvalue()


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


class BrowserCase(CallCase):
    MICROPHONE = wav(1.5, 2.5)   # talks for a moment, then pauses, again and again

    def setUp(self):
        super().setUp()
        self.sarvam.sound = [wav(0, 0.3)]
        self.server = make_server("127.0.0.1", 0, call.call, threaded=True, request_handler=Quiet)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        microphone = os.path.join(self.folder.name, "mic.wav")
        with open(microphone, "wb") as f:
            f.write(self.MICROPHONE)
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={microphone}", "--autoplay-policy=no-user-gesture-required"])
        self.errors = []

    def tearDown(self):
        self.browser.close()
        self.playwright.stop()
        self.server.shutdown()
        super().tearDown()
        self.assertEqual(self.errors, [], "JavaScript errors on a call screen")

    def open(self, role):
        context = self.browser.new_context(viewport={"width": 360, "height": 640}, permissions=["microphone"])
        page = context.new_page()
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on("console", lambda m: "Content Security Policy" in m.text and self.errors.append(m.text))
        page.goto(f"http://127.0.0.1:{self.server.port}{self.url(role)}")
        expect(page.locator("#join span")).not_to_be_empty()
        return page

    def connect(self):
        me, her = self.open("me"), self.open("her")
        me.click("#join")
        her.click("#join")
        expect(me.locator("#status")).to_have_text("Connected", timeout=10000)
        return me, her

    def wait_until(self, condition, seconds=15):
        end = time.time() + seconds
        while not condition():
            self.assertLess(time.time(), end, "timed out")
            self.browser.contexts[0].pages[0].wait_for_timeout(100)


class TalkingCall(BrowserCase):
    def test_ring_then_answer(self):
        me, her = self.open("me"), self.open("her")
        me.click("#join")
        expect(her.locator("#join span")).to_have_text(call_word(her, "answer"), timeout=10000)
        her.click("#join")
        expect(me.locator("#status")).to_have_text("Connected", timeout=10000)

    def test_speech_travels_both_ways_and_is_checked(self):
        me, her = self.connect()
        expect(her.locator("#text")).to_have_text("translated", timeout=20000)
        expect(me.locator("#text")).to_have_text("translated", timeout=20000)
        expect(me.locator("#check")).to_contain_text("Meaning checked", timeout=20000)

    def test_call_buttons_stay_on_a_small_screen(self):
        me, her = self.connect()
        expect(me.locator("#check")).to_contain_text("Meaning checked", timeout=20000)
        for page in (me, her):
            box = page.locator("#join").bounding_box()
            self.assertLessEqual(box["y"] + box["height"], 640)


class QuietCall(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_reconnects_after_losing_the_network(self):
        me, her = self.connect()
        me.context.set_offline(True)
        expect(me.locator("#status")).to_have_text("Reconnecting...", timeout=40000)
        me.context.set_offline(False)
        expect(me.locator("#status")).to_have_text("Connected", timeout=40000)

    def test_second_device_is_told_the_link_is_in_use(self):
        self.connect()
        stranger = self.open("me")
        stranger.click("#join")
        expect(stranger.locator("#status")).to_contain_text("already in use", timeout=10000)

    def test_language_choice_survives_a_dropped_request(self):
        me, her = self.connect()
        dropped = []

        def drop_first(route):
            if dropped:
                return route.continue_()
            dropped.append(1)
            route.abort()

        her.route("**/lang?*", drop_first)
        her.click("[data-lang=hi-IN]")
        me.evaluate("fetch(base + '/say', {method: 'POST', body: (() => { const f = new FormData();"
                    "f.append('who', 'me'); f.append('audio', new Blob(['x']), 'c.webm'); return f; })()})")
        self.wait_until(lambda: call.LANG["her"] == "hi-IN")
        expect(her.locator("[data-lang=hi-IN]")).to_have_class("pill chosen")

    def test_refused_upload_is_not_retried(self):
        me, _ = self.connect()
        tries = []
        me.route("**/say", lambda route: (tries.append(1), route.fulfill(status=404, body="gone")))
        me.evaluate("send(new Blob(['x']))")
        me.wait_for_timeout(5000)
        self.assertEqual(len(tries), 1)

    def test_words_spoken_as_a_reply_arrives_are_still_sent(self):
        me, _ = self.connect()
        sent = []
        me.on("request", lambda r: r.url.endswith("/say") and sent.append(1))
        me.evaluate("heard = true; lastVoice = Date.now() + 60000; play({id: 'none'})")
        me.wait_for_timeout(9000)
        self.assertEqual(len(sent), 1)


class Interruptions(BrowserCase):
    MICROPHONE = wav(0, 2)

    def test_hanging_up_while_recording_a_voice_does_not_mute_the_next_call(self):
        me, _ = self.connect()
        me.on("dialog", lambda d: d.accept("Me" if d.type == "prompt" else ""))
        me.click("#more")
        me.click("#add")
        me.wait_for_timeout(1000)
        me.click("#join")
        me.wait_for_timeout(14000)
        me.click("#join")
        expect(me.locator("#status")).to_have_text("Connected", timeout=10000)
        self.assertFalse(me.evaluate("recording"))

    def test_late_suggestion_does_not_appear_after_hanging_up(self):
        me, _ = self.connect()
        held = []
        me.route("**/idea", lambda route: held.append(route))
        me.click("#idea")
        self.wait_until(lambda: held)
        me.click("#join")
        held[0].fulfill(json={"id": "x", "text": "What did you cook?"})
        me.wait_for_timeout(1000)
        expect(me.locator("#suggestion")).to_have_text("")
        expect(me.locator("#ask")).to_be_hidden()

    def test_failed_start_leaves_a_working_call_button(self):
        me = self.open("me")
        me.route("**/voices", lambda route: route.abort())
        me.click("#join")
        me.wait_for_timeout(2000)
        self.assertFalse(me.evaluate("live"))
        expect(me.locator("#status")).not_to_contain_text("microphone")
        me.unroute("**/voices")
        me.click("#join")
        expect(me.locator("#join span")).to_have_text("End")

    def test_blocked_microphone_says_so(self):
        me = self.open("me")
        me.evaluate("() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('no', 'NotAllowedError')); }")
        me.click("#join")
        expect(me.locator("#status")).to_contain_text("allow the microphone")

    def test_deleting_a_voice_offline_does_not_break_the_screen(self):
        me, _ = self.connect()
        me.on("dialog", lambda d: d.accept())
        me.evaluate("showVoices(['Me'])")
        me.click("#more")
        me.route("**/voices/Me", lambda route: route.abort())
        me.click("#remove")
        me.wait_for_timeout(1000)


class LearnPage(BrowserCase):
    def test_phrase_from_a_call_can_be_saved_practised_and_deleted(self):
        self.sarvam.heard = "two words"
        me, her = self.connect()
        expect(me.locator("#check")).to_contain_text("Meaning checked", timeout=20000)
        expect(me.locator("#learn")).to_be_hidden()
        me.click("#join")
        her.click("#join")
        me.click("#learn")
        card = me.locator("#recent article").first
        expect(card.locator(".said")).to_have_text("two words")
        card.get_by_text("Save").click()
        saved = me.locator("#saved article").first
        saved.get_by_text("Say it like").click()
        expect(saved).to_contain_text("roman")
        saved.get_by_text("Practise").click()
        expect(saved).to_contain_text("I understood you", timeout=10000)
        me.reload()
        expect(me.locator("#saved article")).to_have_count(1)
        me.locator("#saved").get_by_text("Delete").click()
        expect(me.locator("#saved article")).to_have_count(0)
        self.assertLessEqual(me.evaluate("document.documentElement.scrollWidth"), 360)

    def test_suggestion_can_be_dismissed(self):
        self.sarvam.chat = "What did you cook?"
        me, _ = self.connect()
        me.click("#idea")
        expect(me.locator("#dismiss")).to_be_visible()
        me.click("#dismiss")
        expect(me.locator("#suggestion")).to_have_text("")
        expect(me.locator("#ask")).to_be_hidden()


def call_word(page, key):
    return page.evaluate(f"word('{key}')")


if __name__ == "__main__":
    unittest.main()
