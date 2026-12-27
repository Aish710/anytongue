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
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, Response, abort, jsonify, request, send_from_directory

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
NAMES = {"me": "Caller", "her": "Friend"}  # change on the call screen or the command line
NAMES_FILE = "names.json"              # names, contacts and languages, kept for next time
CALLS_FILE = "calls.json"              # call history: who, when and how long, never what was said
CLAIMED = {}  # link -> the one device that joined with it
LANG = {"me": "en-IN", "her": "od-IN"}  # the language each person speaks and hears
SPOKEN = {"en-IN", "hi-IN", "od-IN", "bn-IN", "ta-IN", "te-IN", "mr-IN", "gu-IN", "kn-IN", "ml-IN", "pa-IN"}
FIRST = "c1"  # the contact that exists from the start
CONTACTS = {FIRST: {"name": "Friend", "lang": "od-IN"}}  # the people the caller can call
ACTIVE = {"id": FIRST}  # one call at a time: the contact the line belongs to right now
CONTACT_OF = {k: FIRST for k, r in KEYS.items() if r == "her"}  # which contact each of their links belongs to
CHOSEN = set()  # who has already picked a language, so they are only asked once
CURRENT = {}  # the call going on now, until it goes into the history
LOG_LOCK = threading.Lock()
CHECKS = {}   # recent sentences waiting for a meaning check, kept in memory only
CLIPS = {}     # "Say it yourself": your own voice saying their words, in memory only
SAID_WELL = 0.6   # how close what was recognised must be to the phrase
VERDICTS = {}  # checks already done while translating, so they aren't paid for twice

# Careful translation: check the meaning before speaking, and try other settings if it changed.
CAREFUL = os.environ.get("CAREFUL", "1") != "0"   # CAREFUL=0 turns it off, for speed
CAREFUL_SECONDS = 4.0   # never hold a sentence longer than this for a better translation
SCRIPTS = {"hi-IN": ("\u0900", "\u097f"), "bn-IN": ("\u0980", "\u09ff"), "od-IN": ("\u0b00", "\u0b7f")}
OTHER_SETTINGS = ({"mode": "formal"}, {"model": "sarvam-translate:v1", "mode": "formal"})
WORKERS = ThreadPoolExecutor(8)
NAMES_OF = {"en-IN": "English", "hi-IN": "Hindi", "od-IN": "Odia", "bn-IN": "Bengali", "ta-IN": "Tamil", "te-IN": "Telugu",
            "mr-IN": "Marathi", "gu-IN": "Gujarati", "kn-IN": "Kannada", "ml-IN": "Malayalam", "pa-IN": "Punjabi"}
IDEAS = {}    # suggested questions, only ever shown to you
RECENT = []   # (time, words) of what was just said or played, to stop echoes and repeats
REPEAT_WINDOW = 30  # seconds
PLAYING = {"me": 0.0, "her": 0.0}  # when each phone started playing something, so the other mic can pause
DECLINED = set()    # callers whose call was just turned down
CALLS = {"me": 0, "her": 0}  # goes up at each hang up, so a new call can be told from the last one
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


def clean_name(name):
    return " ".join(str(name or "").split())[:30]


def load_names():
    try:
        with open(NAMES_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        NAMES.update({role: clean_name(saved.get(role)) or NAMES[role] for role in ("me", "her")})
        if saved.get("me_lang") in SPOKEN:
            LANG["me"] = saved["me_lang"]
        CHOSEN.update(str(who) for who in saved.get("chosen") or [])
        people = {str(cid): {"name": clean_name(c.get("name")) or "Friend",
                             "lang": c.get("lang") if c.get("lang") in SPOKEN else "od-IN"}
                  for cid, c in (saved.get("contacts") or {}).items()}
        if people:
            CONTACTS.clear()
            CONTACTS.update(people)
            ACTIVE["id"] = saved.get("active") if saved.get("active") in people else next(iter(people))
            NAMES["her"], LANG["her"] = people[ACTIVE["id"]]["name"], people[ACTIVE["id"]]["lang"]
        else:
            CONTACTS[ACTIVE["id"]]["name"] = NAMES["her"]
    except (OSError, ValueError, AttributeError):
        pass   # nothing saved yet, or a damaged file: keep the usual ones


def store_names():
    CONTACTS[ACTIVE["id"]].update(name=NAMES["her"], lang=LANG["her"])
    with open(NAMES_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(dict(NAMES, me_lang=LANG["me"], contacts=CONTACTS, active=ACTIVE["id"], chosen=sorted(CHOSEN)), f, ensure_ascii=False)
    os.replace(NAMES_FILE + ".tmp", NAMES_FILE)


def link_for(cid):
    key = next((k for k, c in CONTACT_OF.items() if c == cid), None)
    if not key:
        key = secrets.token_urlsafe(12)
        KEYS[key], CONTACT_OF[key] = "her", cid
    return key


def line_idle():
    return all(time.time() - seen >= 30 for seen in SEEN.values())


def activate(cid):
    """Gives the line to another contact. Nothing from the previous one is carried over."""
    if cid == ACTIVE["id"]:
        return
    CONTACTS[ACTIVE["id"]].update(name=NAMES["her"], lang=LANG["her"])
    finish_call()
    ACTIVE["id"] = cid
    NAMES["her"], LANG["her"] = CONTACTS[cid]["name"], CONTACTS[cid]["lang"]
    for box in (INBOX["me"], INBOX["her"], PHRASES["her"], HISTORY, RECENT):
        box.clear()
    for store in (IDEAS, ASKED, CHECKS, CLIPS, VERDICTS, DECLINED):
        store.clear()
    SEEN.update(me=0.0, her=0.0)
    PLAYING.update(me=0.0, her=0.0)


def book_key(role):
    """Each contact has their own saved words and voices."""
    return role if role == "me" or ACTIVE["id"] == FIRST else f"her:{ACTIVE['id']}"


def finish_call(status=None):
    """Writes the call that just ended into the history."""
    if not CURRENT:
        return
    answered = CURRENT.get("answered")
    entry = {"contact": CURRENT["contact"], "name": CURRENT["name"], "caller": CURRENT["caller"], "at": CURRENT["at"],
             "status": "answered" if answered else status or "missed",
             "seconds": int(CURRENT["last"] - answered) if answered else 0}
    CURRENT.clear()
    with LOG_LOCK:
        store_calls(load_calls()[-49:] + [entry])


def load_calls():
    try:
        with open(CALLS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def store_calls(calls):
    with open(CALLS_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(calls, f, ensure_ascii=False)
    os.replace(CALLS_FILE + ".tmp", CALLS_FILE)


def role_for(key):
    return KEYS.get(key) or abort(404)


@call.before_request
def one_device_per_link():
    """The first device to join with a link keeps it, so a forwarded link can't be used to listen in."""
    key = (request.view_args or {}).get("key")
    if key not in KEYS:
        return None
    cid = CONTACT_OF.get(key)
    if cid and cid != ACTIVE["id"]:
        if cid not in CONTACTS:
            abort(404)
        if request.endpoint not in ("page", "learn_page", "info", "ring", "set_language", "leave", "decline", "history"):
            if not line_idle():
                abort(409)
            activate(cid)
    device = request.cookies.get("device")
    if request.endpoint in ("next_message", "phrases") and device:
        CLAIMED.setdefault(key, device)
    if request.endpoint not in ("page", "learn_page", "info", "ring") and key in CLAIMED and CLAIMED[key] != device:
        abort(403)
    if request.endpoint in ("say", "idea", "ask", "add_voice", "listen_phrase", "romanise", "practise", "say_myself"):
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
        link = f"{BASE['url']}/c/{link_for(ACTIVE['id'])}"
    mine = CONTACT_OF.get(key)
    waiting = bool(mine) and mine != ACTIVE["id"]  # another contact has the line just now
    if not waiting:
        with NEWS:
            PLAYING[role] = 0.0   # a page that has just been (re)loaded isn't playing anything
            NEWS.notify_all()
    who = role if role == "me" else mine or ACTIVE["id"]
    return jsonify(role=role, chosen=who in CHOSEN, latest=0 if waiting else len(INBOX[role]), lang=CONTACTS[mine]["lang"] if waiting else LANG[role],
                   her_link=link, other=NAMES["her" if role == "me" else "me"], me=CONTACTS[mine]["name"] if waiting else NAMES[role],
                   other_lang=LANG["her" if role == "me" else "me"])


@call.post("/c/<key>/names")
def set_names(key):
    """Only the person who started the app can say who is calling whom."""
    if role_for(key) != "me":
        abort(403)
    given = request.get_json(silent=True)
    given = given if isinstance(given, dict) else {}
    NAMES.update({role: clean_name(given.get(role)) or NAMES[role] for role in ("me", "her")})
    store_names()
    return jsonify(NAMES)


def only_me(key):
    if role_for(key) != "me" or CLAIMED.get(key) not in (None, request.cookies.get("device")):
        abort(403)


def contact_list():
    CONTACTS[ACTIVE["id"]].update(name=NAMES["her"], lang=LANG["her"])
    return jsonify(contacts=[{"id": cid, "name": c["name"], "active": cid == ACTIVE["id"],
                              "link": f"{BASE['url']}/c/{link_for(cid)}"} for cid, c in CONTACTS.items()])


@call.get("/c/<key>/contacts")
def contacts(key):
    only_me(key)
    return contact_list()


@call.post("/c/<key>/contacts")
def add_contact(key):
    only_me(key)
    given = request.get_json(silent=True)
    name = clean_name(given.get("name") if isinstance(given, dict) else "")
    if not name:
        return jsonify(error="A name is needed."), 400
    if len(CONTACTS) >= 20:
        return jsonify(error="That is the most contacts this holds."), 400
    CONTACTS["c" + secrets.token_hex(4)] = {"name": name, "lang": "od-IN"}
    store_names()
    return contact_list()


@call.post("/c/<key>/contacts/<cid>")
def rename_contact(key, cid):
    only_me(key)
    if cid not in CONTACTS:
        abort(404)
    given = request.get_json(silent=True)
    name = clean_name(given.get("name") if isinstance(given, dict) else "")
    if not name:
        return jsonify(error="A name is needed."), 400
    CONTACTS[cid]["name"] = name
    if cid == ACTIVE["id"]:
        NAMES["her"] = name
    store_names()
    return contact_list()


@call.post("/c/<key>/contacts/<cid>/select")
def select_contact(key, cid):
    only_me(key)
    if cid not in CONTACTS:
        abort(404)
    with NEWS:
        activate(cid)
        NEWS.notify_all()
    store_names()
    return contact_list()


@call.delete("/c/<key>/contacts/<cid>")
def delete_contact(key, cid):
    only_me(key)
    if cid not in CONTACTS:
        abort(404)
    if cid == FIRST:
        return jsonify(error="The first contact can be renamed, not removed."), 400
    if cid == ACTIVE["id"]:
        with NEWS:
            activate(FIRST)
    CONTACTS.pop(cid)   # their link stops working straight away
    store_names()
    return contact_list()


@call.get("/c/<key>/log")
def history(key):
    """Recent calls. A contact sees only their own."""
    role = role_for(key)
    if role == "me":
        only_me(key)
    with NEWS:
        if line_idle():
            finish_call()
    calls = [dict(c, outgoing=c["caller"] == role) for c in reversed(load_calls())
             if role == "me" or c["contact"] == CONTACT_OF.get(key)]
    if role == "her":
        calls = [dict(c, name=NAMES["me"]) for c in calls]
    return jsonify(calls=calls)


@call.delete("/c/<key>/log")
def clear_history(key):
    only_me(key)
    with LOG_LOCK:
        store_calls([])
    return jsonify(calls=[])


@call.post("/c/<key>/playing")
def playing(key):
    """A phone says it is playing something, so the other microphone doesn't pick it up and send it back."""
    role = role_for(key)
    with NEWS:
        PLAYING[role] = time.time() if request.args.get("on") == "1" else 0.0
        NEWS.notify_all()
    return jsonify(ok=True)


@call.get("/c/<key>/ring")
def ring(key):
    """Is the other person on the line, waiting?"""
    role = role_for(key)
    other = "her" if role == "me" else "me"
    mine = CONTACT_OF.get(key)
    if mine and mine != ACTIVE["id"]:
        return jsonify(calling=False, lang=CONTACTS[mine]["lang"], other=NAMES["me"], call=0)
    return jsonify(calling=time.time() - SEEN[other] < 30, lang=LANG[role], other=NAMES[other], call=CALLS[other])


@call.post("/c/<key>/decline")
def decline(key):
    caller = "her" if role_for(key) == "me" else "me"
    if CONTACT_OF.get(key, ACTIVE["id"]) != ACTIVE["id"]:
        return jsonify(ok=True)
    with NEWS:
        if time.time() - SEEN[caller] < 30:
            DECLINED.add(caller)
            finish_call("declined")
            NEWS.notify_all()
    return jsonify(ok=True)


@call.post("/c/<key>/leave")
def leave(key):
    role = role_for(key)
    if CONTACT_OF.get(key, ACTIVE["id"]) != ACTIVE["id"]:
        return jsonify(ok=True)
    with NEWS:
        if SEEN[role] and CURRENT:
            CURRENT["last"] = time.time()
            finish_call()
        SEEN[role] = PLAYING[role] = 0.0
        DECLINED.discard(role)
        CALLS[role] += 1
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
    mine = CONTACT_OF.get(key)
    if mine and mine != ACTIVE["id"]:
        CONTACTS[mine]["lang"] = lang
    else:
        LANG[role] = lang
    CHOSEN.add(role if role == "me" else mine or ACTIVE["id"])
    store_names()
    return jsonify(lang=lang)


@call.get("/c/<key>/voices")
def list_voices(key):
    return jsonify(names=list(load_voices().get(book_key(role_for(key)), {})))


@call.post("/c/<key>/voices")
def add_voice(key):
    role = role_for(key)
    name = request.form.get("name", "").strip()[:30]
    audio = request.files.get("audio")
    if not name or not audio:
        return jsonify(error="A name and a recording are both needed."), 400
    if "/" in name or "\\" in name or name in (".", ".."):  # these can't go in a web address
        return jsonify(error="Please use a simple name."), 400
    who = book_key(role)
    if name in load_voices().get(who, {}):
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
        voices.setdefault(who, {})[name] = voice_id
        store_voices(voices)
    return jsonify(names=list(voices[who]))


@call.delete("/c/<key>/voices/<name>")
def remove_voice(key, name):
    who = book_key(role_for(key))
    voices = load_voices()
    voice_id = voices.setdefault(who, {}).get(name)
    if voice_id:
        try:
            core.sarvam_raw(f"/voices/delete/{voice_id}", method="DELETE")
        except (core.requests.RequestException, RuntimeError) as e:
            return jsonify(error=str(e)), 502
        with VOICES_LOCK:
            voices = load_voices()
            voices.setdefault(who, {}).pop(name, None)
            store_voices(voices)
        if voice_id == core.my_voice_id():
            core.os.remove(core.VOICE_FILE)
    return jsonify(names=list(voices.get(who, {})))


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


def translate(text, source, target, setting=None):
    if source == target:
        return text
    body = {"input": text[:1000], "source_language_code": source, "target_language_code": target, "model": "mayura:v1"}
    if source == "en-IN":
        body["mode"] = "modern-colloquial"  # everyday speech, not textbook
    body.update(setting or {})
    result = core.sarvam("/translate", json=body)["translated_text"]
    if not (result or "").strip():
        raise RuntimeError("The translation came back empty.")
    return result


def in_script(text, lang):
    """A sentence that comes back still wholly in English hasn't been translated."""
    low, high = SCRIPTS[lang]
    return any(low <= c <= high for c in text)


def careful_translate(heard, source, target):
    """Returns the translation and, when it was checked, (what it means back, whether that matches).
    Only used from English: that is the direction the settings were compared in."""
    first = translate(heard, source, target)
    if not CAREFUL or source != "en-IN" or target not in SCRIPTS:
        return first, None
    started = time.time()
    deadline = started + CAREFUL_SECONDS

    def judge(sent):
        back = translate(sent, target, source)
        return back, same_meaning(heard, back, source)

    def attempt(setting):
        sent = translate(heard, source, target, setting)
        return sent, judge(sent) if in_script(sent, target) else None

    def wait(future):
        try:
            return future.result(timeout=max(0, deadline - time.time()))
        except Exception as e:   # too slow or failed: the first translation still goes through
            print("Careful translation skipped a step:", type(e).__name__, e)
            return None

    verdict = wait(WORKERS.submit(judge, first)) if in_script(first, target) else None
    best = first, verdict
    # An untranslated sentence, or one whose meaning changed, gets a second opinion.
    if not in_script(first, target) or (verdict and verdict[1] is False):
        for found in [wait(f) for f in [WORKERS.submit(attempt, s) for s in OTHER_SETTINGS]]:
            if not found or not found[1]:
                continue
            if found[1][1] is True:
                best = found
                break
            if not in_script(best[0], target):
                best = found
    core.log_time("careful-check", started)
    return best


def speech_job(text, lang, voice):
    return core.remember(native=text, native_lang=lang, speak=text, speak_lang=lang, voice=voice,
                         pace=1.0 if lang == "en-IN" else 0.9)


def alike(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def is_repeat(text):
    """A microphone that picks up the other phone, or a line sent twice, must not go round again."""
    words = plain_words(text)
    line, now = " ".join(words), time.time()
    RECENT[:] = [(t, w) for t, w in RECENT if now - t < REPEAT_WINDOW]
    for _, old in RECENT:
        if len(words) >= 4:
            shared = len(set(words) & set(old.split())) / len(set(words) | set(old.split()))
            if alike(line, old) >= 0.8 or shared >= 0.6:
                return True
    return False


def remember_line(*texts):
    RECENT.extend((time.time(), " ".join(plain_words(t))) for t in texts)
    del RECENT[:-20]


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
        if not plain_words(heard):
            return jsonify(error="I didn't catch that."), 422
        if is_repeat(heard):
            return jsonify(error="Already said."), 422
        text, verdict = careful_translate(heard, source, target)
        if source != target and is_repeat(text):   # an echo can come back worded differently
            return jsonify(error="Already said."), 422
    except (RuntimeError, requests.RequestException, KeyError) as e:
        print("Translation failed:", e)
        return jsonify(error=str(e)), 502
    voice = load_voices().get(book_key(role), {}).get(request.form.get("speaker", ""), "")  # the speaker's voice, if chosen
    HISTORY.append((NAMES[role], heard if source == "en-IN" else text))
    trim(HISTORY, 50)
    job = speech_job(text, target, voice)
    ARRIVED[job] = arrived
    while len(ARRIVED) > 20:
        ARRIVED.pop(next(iter(ARRIVED)), None)
    remember_line(heard, text)
    deliver(other, {"id": job, "text": text})
    if source != target:
        keep_phrase(other, heard, text, source)
    check_id = ""
    if source != target:  # checked afterwards, so it never delays the call
        check_id = secrets.token_hex(8)
        CHECKS[check_id] = (role, heard, text, source, target)
        if verdict and verdict[1] is not None:
            VERDICTS[check_id] = verdict
        while len(CHECKS) > 20:
            old = next(iter(CHECKS))
            CHECKS.pop(old, None)
            VERDICTS.pop(old, None)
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
    if check_id in VERDICTS:
        back, same = VERDICTS.pop(check_id)
        CHECKS.pop(check_id, None)
        return jsonify(back=back, same=same)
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
        saved = load_book().get(book_key(role), [])
    return next((p for p in saved + PHRASES[role] if p["id"] == phrase_id), None) or abort(404)


@call.get("/c/<key>/phrases")
def phrases(key):
    role = role_for(key)
    with BOOK_LOCK:
        saved = load_book().get(book_key(role), [])
    kept = {tuple(plain_words(p["text"])) for p in saved}
    recent = [p for p in reversed(PHRASES[role]) if tuple(plain_words(p["text"])) not in kept]
    return jsonify(saved=saved[::-1], recent=recent)


@call.post("/c/<key>/phrases/<phrase_id>/save")
def save_phrase(key, phrase_id):
    role = role_for(key)
    phrase = find_phrase(role, phrase_id)
    with BOOK_LOCK:
        book = load_book()
        kept = book.setdefault(book_key(role), [])
        if not any(plain_words(p["text"]) == plain_words(phrase["text"]) for p in kept):
            kept.append(dict(phrase, saved=time.strftime("%Y-%m-%d"), learned=False))
            store_book(book)
    return jsonify(ok=True)


@call.post("/c/<key>/phrases/<phrase_id>/learned")
def mark_learned(key, phrase_id):
    role = role_for(key)
    with BOOK_LOCK:
        book = load_book()
        phrase = next((p for p in book.get(book_key(role), []) if p["id"] == phrase_id), None) or abort(404)
        phrase["learned"] = not phrase["learned"]
        store_book(book)
    return jsonify(learned=phrase["learned"])


@call.delete("/c/<key>/phrases/<phrase_id>")
def delete_phrase(key, phrase_id):
    role = role_for(key)
    phrase = find_phrase(role, phrase_id)
    with BOOK_LOCK:
        book = load_book()
        book[book_key(role)] = [p for p in book.get(book_key(role), []) if p["id"] != phrase_id]
        store_book(book)
    PHRASES[role][:] = [p for p in PHRASES[role] if plain_words(p["text"]) != plain_words(phrase["text"])]
    return jsonify(ok=True)


@call.post("/c/<key>/myself/<phrase_id>")
def say_myself(key, phrase_id):
    """You say one of their phrases in their language. If it can be made out, they hear your real voice."""
    only_me(key)
    phrase = find_phrase("me", phrase_id)
    audio = request.files.get("audio")
    if phrase["lang"] != LANG["her"] or not audio:
        return jsonify(error="That phrase can't be used on this call."), 400
    sound = audio.read()
    try:
        heard = core.sarvam("/speech-to-text", files={"file": ("said.wav", sound, "audio/wav")},
                            data={"model": "saaras:v4", "mode": "transcribe", "language_code": phrase["lang"]})["transcript"]
    except (RuntimeError, requests.RequestException, KeyError) as e:
        print("Practice failed:", e)
        return jsonify(error="Couldn't check it. Try again."), 502
    heard = (heard or "").strip()
    close = alike(" ".join(plain_words(phrase["text"])), " ".join(plain_words(heard)))
    if close < SAID_WELL:
        return jsonify(ok=False, heard=heard)
    job = secrets.token_hex(16)
    CLIPS[job] = sound
    while len(CLIPS) > 10:
        CLIPS.pop(next(iter(CLIPS)), None)
    HISTORY.append((NAMES["me"], phrase["meaning"]))
    trim(HISTORY, 50)
    remember_line(phrase["text"])   # so their microphone picking it up doesn't send it back
    deliver("her", {"id": job, "text": phrase["text"]})
    return jsonify(ok=True, heard=heard)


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


def already_asked(question):
    """The same question in slightly different words still counts."""
    new = " ".join(plain_words(question))
    return any(alike(new, " ".join(plain_words(old))) >= 0.75 for old in list(IDEAS.values()) + [line for _, line in HISTORY])


def conversation():
    """The call so far, without lines that only repeat an earlier one."""
    lines = []
    for who, line in HISTORY[-24:]:
        new = " ".join(plain_words(line))
        if not any(alike(new, " ".join(plain_words(old))) >= 0.8 for _, old in lines):
            lines.append((who, line))
    return "\n".join(f"{who}: {line}" for who, line in lines)


@call.post("/c/<key>/idea")
def idea(key):
    """Suggests something to ask her. Only you hear it, until you choose to send it."""
    if role_for(key) != "me":
        abort(403)
    talk = conversation()
    asked = list(IDEAS.values())[-8:]
    system = (
        f"You help {NAMES['me']} keep a warm phone call going with {NAMES['her']}. "
        "Read the WHOLE conversation and work out what it is about: plans, people, places, feelings. "
        f"Then write the ONE question {NAMES['me']} should ask next. It must move the conversation forward: "
        f"pick up a specific detail {NAMES['her']} mentioned, or a natural next step of the topic. "
        "Never repeat, rephrase or translate a line that was already said. Never invent facts. "
        "If nothing has been said yet, ask an easy opening question about their day, food, family or memories. "
        "Reply with the question only, in simple English, under 20 words."
    )
    user = (f"Conversation so far:\n{talk or '(the call has just started)'}\n\n"
            f"Already suggested, do not reuse: {asked or 'none'}")
    question = ""
    try:
        for attempt in range(2):
            reply = core.sarvam(
                "/v1/chat/completions",
                json={"model": "sarvam-105b-conversations", "max_tokens": 80, "temperature": 0.6 + 0.3 * attempt,
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            )
            text = reply["choices"][0]["message"]["content"].strip().split("\n")[0].strip().strip('"')
            if text and len(text.split()) <= 30 and not already_asked(text):
                question = text
                break
            user += f"\nNot this one, it repeats the conversation: {text}"
    except (RuntimeError, requests.RequestException, KeyError, IndexError, AttributeError) as e:
        print("Suggestion failed, using a saved one:", e)
    if not question:
        question = random.choice([q for q in BACKUP_IDEAS if not already_asked(q)] or BACKUP_IDEAS)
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
    with NEWS:   # reserve it first, so two taps arriving together can't both send
        if job in ASKED:
            if ASKED[job] is None:
                return jsonify(error="Still sending it."), 409
            return jsonify(sent=ASKED[job])
        ASKED[job] = None
    lang = LANG["her"]
    try:
        translated = translate(IDEAS[job], "en-IN", lang)
    except (RuntimeError, requests.RequestException, KeyError) as e:
        ASKED.pop(job, None)   # it failed, so trying again is allowed
        return jsonify(error=str(e)), 502
    new = speech_job(translated, lang, load_voices().get("me", {}).get(request.args.get("speaker", ""), ""))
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
    held = request.args.get("busy", -1, type=int)   # whether it believes the other phone is playing

    def here():
        return int(time.time() - SEEN[other] < 30)

    def busy():
        return int(time.time() - PLAYING[other] < 20)

    with NEWS:
        if line_idle():
            finish_call()
        joining = time.time() - SEEN[role] >= 30
        if joining:
            DECLINED.discard(role)
        SEEN[role] = time.time()
        if joining and not CURRENT:
            CURRENT.update(contact=ACTIVE["id"], name=NAMES["her"], caller=role, at=int(time.time()))
        if CURRENT:
            CURRENT["last"] = time.time()
            if here():
                CURRENT.setdefault("answered", time.time())
        NEWS.notify_all()  # so the other screen learns straight away that this one is here
        # return as soon as there is a message, the other person arrives or leaves, or starts or stops listening
        NEWS.wait_for(lambda: len(INBOX[role]) > after or here() != known or role in DECLINED
                      or (held >= 0 and busy() != held), timeout=3 if held == 1 else 20)   # a lost "finished" is noticed soon
        messages = INBOX[role][after:]
        declined = role in DECLINED   # cleared when they hang up, so an old waiting request can't swallow it
    return jsonify(messages=messages, latest=after + len(messages), other_here=bool(here()), other_busy=bool(busy()),
                   lang=LANG[role], declined=declined)


@call.get("/c/<key>/audio/<job>")
def audio(key, job):
    role = role_for(key)
    mine = role == "me" and job in IDEAS
    if not mine and not any(m["id"] == job for m in INBOX[role]):
        abort(404)
    core.log_time(f"sound-requested-by-{role}", time.time())
    if job in CLIPS:   # a real recording, not a computer voice
        sound = CLIPS[job]
        return Response(sound, mimetype="audio/wav").make_conditional(request, accept_ranges=True, complete_length=len(sound))
    if job in ARRIVED:
        core.log_time("phrase-arrived-to-playback-request", ARRIVED.pop(job))
    return core.audio_stream(job)


@call.route("/")
def home():
    return ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>AnyTongue</title>'
            "<h1>AnyTongue</h1><p>Translated calls in each person's own language. Open your private call link to start.</p>")


if __name__ == "__main__":
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:5002"
    BASE["url"] = base
    load_names()
    CONTACT_OF.update({k: ACTIVE["id"] for k, r in KEYS.items() if r == "her"})
    NAMES.update({role: clean_name(n) for role, n in zip(("me", "her"), sys.argv[2:4]) if clean_name(n)})   # python call.py ADDRESS "Your name" "Their name"
    store_names()
    for key, role in KEYS.items():
        print(f"\n{'YOUR' if role == 'me' else 'THEIR'} link:  {base}/c/{key}")
    print("\nEach person picks their language on their own screen. Add ?setup=1 to THEIR link to record their voice.\n")
    call.run(host="127.0.0.1", port=5002, threaded=True)
