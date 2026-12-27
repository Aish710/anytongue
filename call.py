"""AnyTongue, translated call: two phones, and each person hears only their own language.

Run:  python call.py https://your-public-address
It prints one private link for you and one for her. The links change on every restart.
Only the call pages are served here, so your voice settings are never reachable through them.
"""
import difflib
import json
import os
import random
import re
import secrets
import sys
import threading
import time

import requests
from flask import Flask, abort, jsonify, request, send_from_directory

import app as core  # reuses the translation and speech code from app.py

call = Flask(__name__, static_folder=None)
call.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

KEYS = {secrets.token_urlsafe(12): "me", secrets.token_urlsafe(12): "her"}
INBOX = {"me": [], "her": []}  # what each person still has to hear
SEEN = {"me": 0.0, "her": 0.0}
NEWS = threading.Condition()
HISTORY = []  # recent lines in English, so suggestions can follow the conversation
DONE = {}     # phrases already handled, so a retry on a weak network never translates twice
BASE = {"url": "http://127.0.0.1:5002"}  # public address, set when the server starts
NAMES = {"me": "Aishani", "her": "Grandma"}  # change on the command line
CLAIMED = {}  # link -> the one device that joined with it
LANG = {"me": "en-IN", "her": "od-IN"}  # the language each person speaks and hears
SPOKEN = {"en-IN", "hi-IN", "od-IN", "bn-IN", "ta-IN", "te-IN", "mr-IN", "gu-IN", "kn-IN", "ml-IN", "pa-IN"}
CHECKS = {}   # recent sentences waiting for a meaning check, kept in memory only
NAMES_OF = {"en-IN": "English", "hi-IN": "Hindi", "od-IN": "Odia", "bn-IN": "Bengali", "ta-IN": "Tamil", "te-IN": "Telugu",
            "mr-IN": "Marathi", "gu-IN": "Gujarati", "kn-IN": "Kannada", "ml-IN": "Malayalam", "pa-IN": "Punjabi"}
IDEAS = {}    # suggested questions, only ever shown to you
ASKED = {}    # questions already sent, so a retry can't deliver one twice
BACKUP_IDEAS = [
    "What was your favourite food when you were little?",
    "Can you teach me one of your recipes?",
    "What games did you play as a child?",
    "What was your wedding day like?",
    "Which festival did you love most when you were young?",
]


USED = {}     # link -> times of recent paid requests
LIMIT = 40    # per link per minute: far more than a conversation needs, so a leaked link can't drain the credits
ARRIVED = {}  # when each phrase reached the server, to measure how long until the other phone plays it


PHRASES = {"me": [], "her": []}  # what each person heard the other say; in memory until saved
BOOK_FILE = "phrasebook.json"    # phrases a person chose to keep, as text only
BOOK_LOCK = threading.Lock()
VOICES_LOCK = threading.Lock()  # one change to the saved voices at a time
VOICES_FILE = "voices.json"  # saved voices for each side of the call: {"me": {name: id}, "her": {...}}


def load_voices():
    try:
        with open(VOICES_FILE) as f:
            return json.load(f)
    except ValueError:   # damaged file: carry on with standard voices
        print(f"{VOICES_FILE} is damaged, so saved voices are ignored.")
        return {"me": {}, "her": {}}
    except FileNotFoundError:
        first = core.my_voice_id()  # the voice you already saved in the one-screen app
        return {"me": {"Me": first} if first else {}, "her": {}}


def store_voices(voices):
    with open(VOICES_FILE + ".tmp", "w") as f:
        json.dump(voices, f)
    os.replace(VOICES_FILE + ".tmp", VOICES_FILE)   # all or nothing, so it can't be left half written


def role_for(key):
    return KEYS.get(key) or abort(404)


@call.before_request
def one_device_per_link():
    """The first device to join with a link keeps it, so a forwarded link can't be used to listen in."""
    key = (request.view_args or {}).get("key")
    if key not in KEYS:
        return None
    device = request.cookies.get("device")
    if request.endpoint in ("next_message", "phrases") and device:
        CLAIMED.setdefault(key, device)
    if request.endpoint not in ("page", "learn_page", "info", "ring") and key in CLAIMED and CLAIMED[key] != device:
        abort(403)
    if request.endpoint in ("say", "idea", "ask", "add_voice", "listen_phrase", "romanise", "practise"):
        now = time.time()
        recent = [t for t in USED.get(key, []) if now - t < 60]
        if len(recent) >= LIMIT:
            abort(429)
        USED[key] = recent + [now]


@call.after_request
def protect(response):
    """Browser rules: nothing from other sites, no framing, no leaking the private address, nothing cached."""
    response.headers.update({
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                                   "media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })
    return response


@call.get("/c/<key>")
def page(key):
    role_for(key)
    return with_device_cookie(send_from_directory("static", "call.html"))


def with_device_cookie(response):
    if not request.cookies.get("device"):
        response.set_cookie("device", secrets.token_urlsafe(16), httponly=True, samesite="Strict",
                            secure=BASE["url"].startswith("https"), max_age=30 * 24 * 3600)
    return response


@call.get("/c/<key>/learn")
def learn_page(key):
    role_for(key)
    return with_device_cookie(send_from_directory("static", "learn.html"))


@call.get("/c/<key>/info")
def info(key):
    role = role_for(key)
    link = ""
    # only your own device gets her link, so a forwarded link of yours can't reveal it
    if role == "me" and CLAIMED.get(key) in (None, request.cookies.get("device")):
        link = next(f"{BASE['url']}/c/{k}" for k, r in KEYS.items() if r == "her")
    return jsonify(role=role, latest=len(INBOX[role]), lang=LANG[role], her_link=link, other=NAMES["her" if role == "me" else "me"],
                   other_lang=LANG["her" if role == "me" else "me"])


@call.get("/c/<key>/ring")
def ring(key):
    """Is the other person on the line, waiting?"""
    other = "her" if role_for(key) == "me" else "me"
    return jsonify(calling=time.time() - SEEN[other] < 30, lang=LANG[role_for(key)])


@call.post("/c/<key>/leave")
def leave(key):
    role = role_for(key)
    with NEWS:
        SEEN[role] = 0.0
        if time.time() - SEEN["her" if role == "me" else "me"] >= 30:   # both gone: the next call starts fresh
            HISTORY.clear()
            IDEAS.clear()
            ASKED.clear()
        NEWS.notify_all()
    return jsonify(ok=True)


@call.post("/c/<key>/lang")
def set_language(key):
    role = role_for(key)
    lang = request.args.get("lang", "")
    if lang not in SPOKEN:
        abort(400)
    LANG[role] = lang
    return jsonify(lang=lang)


@call.get("/c/<key>/voices")
def list_voices(key):
    return jsonify(names=list(load_voices()[role_for(key)]))


@call.post("/c/<key>/voices")
def add_voice(key):
    role = role_for(key)
    name = request.form.get("name", "").strip()[:30]
    audio = request.files.get("audio")
    if not name or not audio:
        return jsonify(error="A name and a recording are both needed."), 400
    if "/" in name or "\\" in name or name in (".", ".."):  # these can't go in a web address
        return jsonify(error="Please use a simple name."), 400
    if name in load_voices()[role]:
        return jsonify(error="That name already has a voice. Delete it first."), 409
    try:
        voice_id = core.sarvam(
            "/voices/create",
            files={"file": (audio.filename, audio.read(), (audio.mimetype or "audio/webm").split(";")[0])},
            data={"name": f"anytongue-{name}", "language": "en-IN" if role == "me" else request.form.get("lang", "od-IN")},
        )["data"]["voice_id"]
    except (core.requests.RequestException, RuntimeError, KeyError) as e:
        return jsonify(error=str(e)), 502
    with VOICES_LOCK:
        voices = load_voices()
        voices[role][name] = voice_id
        store_voices(voices)
    return jsonify(names=list(voices[role]))


@call.delete("/c/<key>/voices/<name>")
def remove_voice(key, name):
    role = role_for(key)
    voices = load_voices()
    voice_id = voices[role].get(name)
    if voice_id:
        try:
            core.sarvam_raw(f"/voices/delete/{voice_id}", method="DELETE")
        except (core.requests.RequestException, RuntimeError) as e:
            return jsonify(error=str(e)), 502
        with VOICES_LOCK:
            voices = load_voices()
            voices[role].pop(name, None)
            store_voices(voices)
        if voice_id == core.my_voice_id():
            core.os.remove(core.VOICE_FILE)
    return jsonify(names=list(voices[role]))


@call.post("/c/<key>/say")
def say(key):
    role = role_for(key)
    if request.form.get("who") != role:
        abort(403)
    phrase = role + ":" + request.form.get("phrase", secrets.token_hex(8))
    with NEWS:
        if phrase in DONE:
            if DONE[phrase] is None:  # the first try is still being worked on
                return jsonify(error="Still working on it."), 409
            return jsonify(heard=DONE[phrase])
        DONE[phrase] = None
    delivered = False
    try:
        result = translate_and_deliver(role)
        delivered = not isinstance(result, tuple)
        if delivered:
            with NEWS:
                DONE[phrase] = result.get_json()["heard"]
                trim(DONE, 200)
        return result
    finally:
        if not delivered:
            DONE.pop(phrase, None)  # it failed, so a retry should try again


def trim(store, keep):
    """Forgets the oldest entries, so a long call can't keep using more memory."""
    while len(store) > keep:
        if isinstance(store, list):
            store.pop(0)
        else:
            store.pop(next(iter(store)), None)


def translate(text, source, target):
    if source == target:
        return text
    body = {"input": text[:1000], "source_language_code": source, "target_language_code": target, "model": "mayura:v1"}
    if source == "en-IN":
        body["mode"] = "modern-colloquial"  # everyday speech, not textbook
    result = core.sarvam("/translate", json=body)["translated_text"]
    if not (result or "").strip():
        raise RuntimeError("The translation came back empty.")
    return result


def speech_job(text, lang, voice):
    return core.remember(native=text, native_lang=lang, speak=text, speak_lang=lang, voice=voice,
                         pace=1.0 if lang == "en-IN" else 0.9)


def translate_and_deliver(role):
    """What this person said, in their language -> the other person's language."""
    arrived = time.time()
    core.log_time(f"speech-arrived-from-{role}", arrived)
    other = "her" if role == "me" else "me"
    source, target = LANG[role], LANG[other]
    audio = request.files.get("audio")
    if not audio:
        return jsonify(error="No recording received."), 400
    kind = (audio.mimetype or "audio/webm").split(";")[0]
    try:
        heard = core.sarvam(
            "/speech-to-text",
            files={"file": (audio.filename, audio.read(), kind)},
            data={"model": "saaras:v4", "mode": "transcribe", "language_code": source},
        )["transcript"]
        heard = (heard or "").strip()
        if not heard:
            return jsonify(error="I didn't catch that."), 422
        text = translate(heard, source, target)
    except (RuntimeError, requests.RequestException, KeyError) as e:
        print("Translation failed:", e)
        return jsonify(error=str(e)), 502
    voice = load_voices()[role].get(request.form.get("speaker", ""), "")  # the speaker's voice, if chosen
    HISTORY.append((NAMES[role], heard if source == "en-IN" else text))
    trim(HISTORY, 50)
    job = speech_job(text, target, voice)
    ARRIVED[job] = arrived
    while len(ARRIVED) > 20:
        ARRIVED.pop(next(iter(ARRIVED)), None)
    deliver(other, {"id": job, "text": text})
    if source != target:
        keep_phrase(other, heard, text, source)
    check_id = ""
    if source != target:  # checked afterwards, so it never delays the call
        check_id = secrets.token_hex(8)
        CHECKS[check_id] = (role, heard, text, source, target)
        while len(CHECKS) > 20:
            CHECKS.pop(next(iter(CHECKS)), None)
    return jsonify(heard=heard, check=check_id)


def same_meaning(original, back, lang):
    """Asks a language model whether a round trip kept the meaning. None means it couldn't tell."""
    prompt = (
        f"Two {NAMES_OF[lang]} sentences from a phone call are below. Do they mean the same thing? "
        "Ignore wording, politeness and grammar. A changed person, number, time, yes/no, question or object "
        "means they are DIFFERENT. Reply with one word only: SAME or DIFFERENT.\n"
        f"1: {original}\n2: {back}"
    )
    try:
        reply = core.sarvam("/v1/chat/completions", json={
            "model": "sarvam-105b-conversations", "max_tokens": 10, "temperature": 0,
            "messages": [{"role": "user", "content": prompt}]})
        verdict = reply["choices"][0]["message"]["content"].strip().upper()
    except (RuntimeError, requests.RequestException, KeyError, IndexError, AttributeError) as e:
        print("Meaning check failed:", e)
        return None
    words = re.findall(r"[A-Z]+", verdict)
    if "DIFFERENT" in words:
        return False
    return True if words == ["SAME"] else None   # anything else, like "not the same", is not a pass


@call.post("/c/<key>/check/<check_id>")
def check_meaning(key, check_id):
    """Translates what was sent back into the speaker's language and compares it with what they said."""
    role = role_for(key)
    item = CHECKS.get(check_id)
    if not item or item[0] != role:
        abort(404)
    _, heard, sent, source, target = item
    try:
        back = translate(sent, target, source)
    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502
    CHECKS.pop(check_id, None)
    return jsonify(back=back, same=same_meaning(heard, back, source))


def plain_words(text):
    return "".join(c for c in text.lower() if c.isalnum() or c.isspace() or "\u0900" <= c <= "\u0d7f").split()


def keep_phrase(learner, said, meaning, lang):
    """Offers what the other person said as something to learn, if it is short enough to repeat."""
    words = plain_words(said)
    if not 2 <= len(words) <= 14:
        return
    PHRASES[learner][:] = [p for p in PHRASES[learner] if plain_words(p["text"]) != words]
    PHRASES[learner].append({"id": secrets.token_hex(8), "text": said, "meaning": meaning, "lang": lang})
    trim(PHRASES[learner], 30)


def load_book():
    try:
        with open(BOOK_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"me": [], "her": []}
    except ValueError:
        os.replace(BOOK_FILE, BOOK_FILE + ".damaged")   # keep it for repair instead of writing over it
        return {"me": [], "her": []}


def store_book(book):
    with open(BOOK_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False)
    os.replace(BOOK_FILE + ".tmp", BOOK_FILE)


def find_phrase(role, phrase_id):
    """Only ever looks among this person's own phrases."""
    with BOOK_LOCK:
        saved = load_book()[role]
    return next((p for p in saved + PHRASES[role] if p["id"] == phrase_id), None) or abort(404)


@call.get("/c/<key>/phrases")
def phrases(key):
    role = role_for(key)
    with BOOK_LOCK:
        saved = load_book()[role]
    kept = {tuple(plain_words(p["text"])) for p in saved}
    recent = [p for p in reversed(PHRASES[role]) if tuple(plain_words(p["text"])) not in kept]
    return jsonify(saved=saved[::-1], recent=recent)


@call.post("/c/<key>/phrases/<phrase_id>/save")
def save_phrase(key, phrase_id):
    role = role_for(key)
    phrase = find_phrase(role, phrase_id)
    with BOOK_LOCK:
        book = load_book()
        if not any(plain_words(p["text"]) == plain_words(phrase["text"]) for p in book[role]):
            book[role].append(dict(phrase, saved=time.strftime("%Y-%m-%d"), learned=False))
            store_book(book)
    return jsonify(ok=True)


@call.post("/c/<key>/phrases/<phrase_id>/learned")
def mark_learned(key, phrase_id):
    role = role_for(key)
    with BOOK_LOCK:
        book = load_book()
        phrase = next((p for p in book[role] if p["id"] == phrase_id), None) or abort(404)
        phrase["learned"] = not phrase["learned"]
        store_book(book)
    return jsonify(learned=phrase["learned"])


@call.delete("/c/<key>/phrases/<phrase_id>")
def delete_phrase(key, phrase_id):
    role = role_for(key)
    phrase = find_phrase(role, phrase_id)
    with BOOK_LOCK:
        book = load_book()
        book[role] = [p for p in book[role] if p["id"] != phrase_id]
        store_book(book)
    PHRASES[role][:] = [p for p in PHRASES[role] if plain_words(p["text"]) != plain_words(phrase["text"])]
    return jsonify(ok=True)


@call.get("/c/<key>/phrases/<phrase_id>/romanised")
def romanise(key, phrase_id):
    phrase = find_phrase(role_for(key), phrase_id)
    if phrase["lang"] == "en-IN":
        return jsonify(roman="")
    try:
        roman = core.sarvam("/transliterate", json={"input": phrase["text"], "source_language_code": phrase["lang"],
                                                    "target_language_code": "en-IN"})["transliterated_text"]
    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502
    return jsonify(roman=roman)


@call.get("/c/<key>/phrases/<phrase_id>/audio")
def listen_phrase(key, phrase_id):
    """A standard computer voice: nobody's recording is kept for this."""
    phrase = find_phrase(role_for(key), phrase_id)
    return core.audio_stream(speech_job(phrase["text"], phrase["lang"], ""))


@call.post("/c/<key>/phrases/<phrase_id>/practise")
def practise(key, phrase_id):
    """Checks whether speech recognition hears the learner's attempt as the phrase. Not a pronunciation grade."""
    phrase = find_phrase(role_for(key), phrase_id)
    audio = request.files.get("audio")
    if not audio:
        return jsonify(error="No recording received."), 400
    try:
        heard = core.sarvam(
            "/speech-to-text",
            files={"file": (audio.filename, audio.read(), (audio.mimetype or "audio/webm").split(";")[0])},
            data={"model": "saaras:v4", "mode": "transcribe", "language_code": phrase["lang"]},
        )["transcript"] or ""
    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502
    match = difflib.SequenceMatcher(None, " ".join(plain_words(phrase["text"])), " ".join(plain_words(heard))).ratio()
    return jsonify(heard=heard, close=match >= 0.75)


def deliver(to, message):
    with NEWS:
        INBOX[to].append(message)
        NEWS.notify_all()


@call.post("/c/<key>/idea")
def idea(key):
    """Suggests something to ask her. Only you hear it, until you choose to send it."""
    if role_for(key) != "me":
        abort(403)
    recent = "\n".join(f"{who}: {line}" for who, line in HISTORY[-8:]) or "(nothing yet)"
    asked = [text for text in IDEAS.values()][-5:]
    prompt = (
        "Someone is on a call with a family member or friend in India and wants to bond with them. "
        f"The other person is called {NAMES['her']}. "
        "Suggest ONE short, warm, easy question to ask them next, about their life, memories, food or family. "
        "Follow on from the conversation if you can. Do not repeat earlier suggestions. "
        "Reply with the question only, in simple English.\n"
        f"Conversation:\n{recent}\nEarlier suggestions: {asked}"
    )
    try:
        reply = core.sarvam(
            "/v1/chat/completions",
            json={"model": "sarvam-105b-conversations", "max_tokens": 80, "temperature": 0.9,
                  "messages": [{"role": "user", "content": prompt}]},
        )
        question = reply["choices"][0]["message"]["content"].strip().strip('"')
        if not question or len(question.split()) > 30 or question in IDEAS.values():
            raise KeyError("unusable")
    except (RuntimeError, requests.RequestException, KeyError, IndexError, AttributeError) as e:
        print("Suggestion failed, using a saved one:", e)
        question = random.choice([q for q in BACKUP_IDEAS if q not in IDEAS.values()] or BACKUP_IDEAS)
    try:
        shown = translate(question, "en-IN", LANG["me"])  # in your language
    except (RuntimeError, requests.RequestException, KeyError):
        shown = question
    job = speech_job(shown, LANG["me"] if shown != question else "en-IN", "")
    IDEAS[job] = question
    trim(IDEAS, 20)
    return jsonify(id=job, text=shown)


@call.post("/c/<key>/ask/<job>")
def ask(key, job):
    """Sends a suggested question to her, in her language."""
    if role_for(key) != "me" or job not in IDEAS:
        abort(404)
    if job in ASKED:
        return jsonify(sent=ASKED[job])
    lang = LANG["her"]
    try:
        translated = translate(IDEAS[job], "en-IN", lang)
    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502
    new = speech_job(translated, lang, load_voices()["me"].get(request.args.get("speaker", ""), ""))
    HISTORY.append((NAMES["me"], IDEAS[job]))
    deliver("her", {"id": new, "text": translated})
    ASKED[job] = translated
    trim(ASKED, 20)
    return jsonify(sent=translated)


@call.get("/c/<key>/next")
def next_message(key):
    """Waits up to 20 seconds for something new from the other person."""
    role = role_for(key)
    other = "her" if role == "me" else "me"
    after = max(0, request.args.get("after", 0, type=int))
    known = request.args.get("here", -1, type=int)  # what this screen currently believes: -1 = nothing yet

    def here():
        return int(time.time() - SEEN[other] < 30)

    with NEWS:
        SEEN[role] = time.time()
        NEWS.notify_all()  # so the other screen learns straight away that this one is here
        # return as soon as there is a message, or the other person arrives or leaves
        NEWS.wait_for(lambda: len(INBOX[role]) > after or here() != known, timeout=20)
        messages = INBOX[role][after:]
    return jsonify(messages=messages, latest=after + len(messages), other_here=bool(here()), lang=LANG[role])


@call.get("/c/<key>/audio/<job>")
def audio(key, job):
    role = role_for(key)
    mine = role == "me" and job in IDEAS
    if not mine and not any(m["id"] == job for m in INBOX[role]):
        abort(404)
    core.log_time(f"sound-requested-by-{role}", time.time())
    if job in ARRIVED:
        core.log_time("phrase-arrived-to-playback-request", ARRIVED.pop(job))
    return core.audio_stream(job)


if __name__ == "__main__":
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:5002"
    BASE["url"] = base
    NAMES.update(zip(("me", "her"), sys.argv[2:4]))   # python call.py ADDRESS "Your name" "Their name"
    for key, role in KEYS.items():
        print(f"\n{'YOUR' if role == 'me' else 'THEIR'} link:  {base}/c/{key}")
    print("\nEach person picks their language on their own screen. Add ?setup=1 to THEIR link to record their voice.\n")
    call.run(host="127.0.0.1", port=5002, threaded=True)
