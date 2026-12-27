"""Shared stand-in for Sarvam, so tests run offline with no key, credit or personal files."""
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import call  # noqa: E402

requests = call.requests


class Sarvam:
    """Records every request. Change the attributes to decide what "Sarvam" answers or which paths fail."""
    ok = True

    def __init__(self):
        self.heard, self.translated, self.chat = "Have you eaten?", "translated", "SAME"
        self.sound = [b"abc", b"def"]
        self.failing = set()
        self.calls = []

    def __call__(self, path, method="POST", **kwargs):
        self.calls.append((path, kwargs))
        if any(path.startswith(bad) for bad in self.failing):
            raise RuntimeError(f"Sarvam error 500 on {path}")
        reply = Sarvam.__new__(Sarvam)
        reply.__dict__ = dict(self.__dict__, path=path)
        return reply

    def json(self):
        if "chat" in self.path:
            return {"choices": [{"message": {"content": self.chat}}]}
        if "voices/create" in self.path:
            return {"data": {"voice_id": "voice-123"}}
        return {"transcript": self.heard, "translated_text": self.translated, "transliterated_text": "roman"}

    def iter_content(self, chunk_size=1):
        return iter(self.sound)


class CallCase(unittest.TestCase):
    def setUp(self):
        self.real = app.sarvam_raw, app.log_time, app.VOICE_FILE, call.VOICES_FILE
        self.real_book = call.BOOK_FILE
        self.real_names = call.NAMES_FILE
        self.real_calls = call.CALLS_FILE
        self.sarvam = app.sarvam_raw = Sarvam()
        app.log_time = lambda *a: None
        self.folder = tempfile.TemporaryDirectory()
        app.VOICE_FILE = os.path.join(self.folder.name, "my_voice.txt")
        call.VOICES_FILE = os.path.join(self.folder.name, "voices.json")
        call.BOOK_FILE = os.path.join(self.folder.name, "phrasebook.json")
        call.NAMES_FILE = os.path.join(self.folder.name, "names.json")
        call.CALLS_FILE = os.path.join(self.folder.name, "calls.json")
        call.NAMES.update(me="Aishani", her="Grandma")
        for key, cid in list(call.CONTACT_OF.items()):
            if cid != call.FIRST:
                del call.CONTACT_OF[key], call.KEYS[key]
        call.CONTACTS.clear()
        call.CONTACTS[call.FIRST] = {"name": "Grandma", "lang": "od-IN"}
        call.ACTIVE["id"] = call.FIRST
        call.CURRENT.clear()
        call.CHOSEN.clear()
        call.PLAYING.update(me=0.0, her=0.0)
        for box in call.PHRASES.values():
            box.clear()
        for store in (app.JOBS, call.CLAIMED, call.USED, call.DONE, call.CHECKS, call.ARRIVED, call.IDEAS, call.ASKED, call.HISTORY, call.RECENT, call.DECLINED, call.CLIPS, call.VERDICTS):
            store.clear()
        for box in call.INBOX.values():
            box.clear()
        call.SEEN.update(me=0.0, her=0.0)
        call.LANG.update(me="en-IN", her="od-IN")
        self.key = {role: key for key, role in call.KEYS.items()}
        self.phone = {role: call.call.test_client() for role in ("me", "her")}

    def tearDown(self):
        call.BOOK_FILE = self.real_book
        call.NAMES_FILE = self.real_names
        call.CALLS_FILE = self.real_calls
        app.sarvam_raw, app.log_time, app.VOICE_FILE, call.VOICES_FILE = self.real
        self.folder.cleanup()

    def url(self, role, path=""):
        return f"/c/{self.key[role]}{path}"

    def get(self, role, path=""):
        return self.phone[role].get(self.url(role, path))

    def post(self, role, path, **kwargs):
        return self.phone[role].post(self.url(role, path), **kwargs)

    def say(self, role, phrase="one", who=None, **extra):
        form = {"who": who or role, "phrase": phrase, "audio": (io.BytesIO(b"sound"), "clip.webm"), **extra}
        return self.post(role, "/say", data=form)

    def join(self, role):
        """Open the page and poll once, which is how a real phone claims its link."""
        self.get(role)
        return self.get(role, "/next?after=0")
