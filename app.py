"""AnyTongue one-screen app: a two-way talk between English and Hindi or Odia."""
import os
import time
import uuid

import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request

load_dotenv()
VOICE_FILE = "my_voice.txt"  # remembers the ID of your saved voice
API = "https://api.sarvam.ai"
LANGUAGES = {"hi-IN", "od-IN"}  # Hindi, Odia
WEB = requests.Session()  # keeps the connection to Sarvam open, so each step skips reconnecting
BUSY = {429, 502, 503, 504}  # answers that usually pass if asked again shortly
JOBS = {}  # recent sentences, kept in memory only, so their audio can be streamed

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # refuse huge uploads


def log_time(step, started):
    """Step names and durations only, never what was said."""
    line = f"{time.strftime('%H:%M:%S')} {step} {time.time() - started:.2f}s"
    print("  " + line)
    with open("timings.log", "a") as f:
        f.write(line + "\n")


def sarvam_raw(path, method="POST", **kwargs):
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("Add SARVAM_API_KEY to your .env file, then restart.")
    started = time.time()
    # Saving or deleting a voice is tried once: repeating it could leave a second copy behind.
    tries = 1 if path.startswith(("/voices/create", "/voices/delete")) else 3
    for attempt in range(1, tries + 1):
        try:
            r = WEB.request(method, API + path, headers={"api-subscription-key": key}, timeout=60, **kwargs)
        except requests.ConnectionError:
            if attempt == tries:
                raise
        else:
            if r.status_code not in BUSY or attempt == tries:
                break
        time.sleep(0.4 * attempt * attempt)
    log_time(path.split("/svc-")[0], started)
    if not r.ok:
        raise RuntimeError(f"Sarvam error {r.status_code} on {path}: {r.text[:300]}")
    return r


def sarvam(path, method="POST", **kwargs):
    return sarvam_raw(path, method, **kwargs).json()


@app.get("/")
def home():
    return app.send_static_file("index.html")


def my_voice_id():
    try:
        with open(VOICE_FILE) as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


@app.get("/my-voice")
def has_voice():
    return jsonify(saved=bool(my_voice_id()))


@app.post("/my-voice")
def save_voice():
    audio = request.files.get("audio")
    if not audio:
        return jsonify(error="No recording received."), 400
    kind = (audio.mimetype or "audio/webm").split(";")[0]
    try:
        voice_id = sarvam(
            "/voices/create",
            files={"file": (audio.filename, audio.read(), kind)},
            data={"name": "ask-grandma-me", "language": "en-IN"},
        )["data"]["voice_id"]
    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502
    with open(VOICE_FILE, "w") as f:
        f.write(voice_id)
    return jsonify(saved=True)


@app.delete("/my-voice")
def delete_voice():
    voice_id = my_voice_id()
    if voice_id:
        try:
            sarvam(f"/voices/delete/{voice_id}", method="DELETE")
        except (RuntimeError, requests.RequestException) as e:
            return jsonify(error=str(e)), 502
        os.remove(VOICE_FILE)
    return jsonify(saved=False)


@app.post("/say")
def say():
    audio = request.files.get("audio")
    if not audio:
        return jsonify(error="No recording received."), 400
    lang = request.form.get("lang", "hi-IN")
    if lang not in LANGUAGES:
        return jsonify(error="That language is not supported."), 400
    kind = (audio.mimetype or "audio/webm").split(";")[0]
    if request.form.get("who") == "her":
        return hear_her(audio, kind, lang)
    try:
        # 1. English speech -> English text
        english = (sarvam(
            "/speech-to-text",
            files={"file": (audio.filename, audio.read(), kind)},
            data={"model": "saaras:v4", "mode": "transcribe", "language_code": "en-IN"},
        )["transcript"] or "").strip()
        if not english:
            return jsonify(error="I didn't catch that. Please try again."), 422

        # 2. English -> everyday (not textbook) Hindi or Odia
        translated = sarvam(
            "/translate",
            json={
                "input": english[:1000],
                "source_language_code": "en-IN",
                "target_language_code": lang,
                "model": "mayura:v1",
                "mode": "modern-colloquial",
            },
        )["translated_text"]

    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502

    voice_id = my_voice_id() if request.form.get("mine") == "yes" else ""
    job = remember(native=translated, native_lang=lang, speak=translated, speak_lang=lang, voice=voice_id, pace=0.9)
    return jsonify(id=job, english=english, native=translated)


def hear_her(audio, kind, lang):
    """The other direction: her Hindi or Odia speech -> English."""
    try:
        # 1. Her speech -> text in her language
        original = (sarvam(
            "/speech-to-text",
            files={"file": (audio.filename, audio.read(), kind)},
            data={"model": "saaras:v4", "mode": "transcribe", "language_code": lang},
        )["transcript"] or "").strip()
        if not original:
            return jsonify(error="I didn't catch that. Please try again."), 422

        # 2. Her language -> English
        english = sarvam(
            "/translate",
            json={
                "input": original[:1000],
                "source_language_code": lang,
                "target_language_code": "en-IN",
                "model": "mayura:v1",
            },
        )["translated_text"]

    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502

    # Never in your cloned voice: these are her words
    job = remember(native=original, native_lang=lang, speak=english, speak_lang="en-IN", voice="", pace=1.0)
    return jsonify(id=job, english=english, native=original)


def remember(**job):
    key = uuid.uuid4().hex
    JOBS[key] = job
    while len(JOBS) > 100:  # forget the oldest
        JOBS.pop(next(iter(JOBS)))
    return key


@app.get("/roman/<key>")
def roman(key):
    """Her-language words written in English letters. Loaded after the text is on screen."""
    job = JOBS.get(key)
    if not job:
        return jsonify(error="That sentence has expired."), 404
    try:
        text = sarvam(
            "/transliterate",
            json={"input": job["native"], "source_language_code": job["native_lang"], "target_language_code": "en-IN"},
        )["transliterated_text"]
    except (RuntimeError, requests.RequestException, KeyError) as e:
        return jsonify(error=str(e)), 502
    return jsonify(roman=text)


@app.get("/audio/<key>")
def audio_stream(key):
    """Pass the speech to the browser piece by piece, so it can start playing early."""
    job = JOBS.get(key)
    if not job:
        return jsonify(error="That sentence has expired."), 404
    if "mp3" in job:  # "Play it again" costs nothing extra
        return Response(job["mp3"], mimetype="audio/mpeg")
    try:
        if job["voice"]:
            r = sarvam_raw(
                "/voices/clone/stream",
                stream=True,
                files={  # sent as ordinary form fields
                    "voice_id": (None, job["voice"]),
                    "text": (None, job["speak"][:1000]),
                    "language_code": (None, job["speak_lang"]),
                    "output_audio_codec": (None, "mp3"),
                    "output_audio_bitrate": (None, "32k"),
                },
            )
        else:
            r = sarvam_raw(
                "/text-to-speech/stream",
                stream=True,
                json={
                    "text": job["speak"][:2500],
                    "language_code": job["speak_lang"],
                    "model": "bulbul:v3",
                    "pace": job["pace"],
                    "output_audio_codec": "mp3",
                    "output_audio_bitrate": "32k",
                },
            )
    except (RuntimeError, requests.RequestException) as e:
        log_time("sound-failed", time.time())
        print("Sound failed:", e)
        if job["voice"]:
            job["voice"] = ""
            return audio_stream(key)
        return jsonify(error=str(e)), 502

    def pieces():
        got = []
        started = time.time()
        for piece in r.iter_content(chunk_size=4096):
            if not got:
                log_time("first-audio", started)
            got.append(piece)
            yield piece
        if got:  # an empty reply is not kept, so "play again" asks for the sound again
            job["mp3"] = b"".join(got)

    return Response(pieces(), mimetype="audio/mpeg")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001)