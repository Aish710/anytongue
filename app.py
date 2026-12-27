"""Shared Sarvam code for AnyTongue: requests with retries, and streamed speech."""
import os
import time
import uuid

import requests
from dotenv import load_dotenv
from flask import Response, jsonify

load_dotenv()
VOICE_FILE = "my_voice.txt"  # remembers the ID of your saved voice
API = "https://api.sarvam.ai"
WEB = requests.Session()  # keeps the connection to Sarvam open, so each step skips reconnecting
BUSY = {429, 502, 503, 504}  # answers that usually pass if asked again shortly
JOBS = {}  # recent sentences, kept in memory only, so their audio can be streamed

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


def my_voice_id():
    try:
        with open(VOICE_FILE) as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def remember(**job):
    key = uuid.uuid4().hex
    JOBS[key] = job
    while len(JOBS) > 100:  # forget the oldest
        JOBS.pop(next(iter(JOBS)))
    return key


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
