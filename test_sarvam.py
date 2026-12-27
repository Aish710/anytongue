"""Checks each translation direction with the real Sarvam service. Run: python test_sarvam.py
A computer voice plays the speaker. Uses a small amount of your Sarvam credit. Results also go to selftest.txt."""
import time

import app

app.log_time = lambda *a: None
MP3 = {"output_audio_codec": "mp3", "output_audio_bitrate": "32k"}


def voice(text, lang):
    r = app.sarvam_raw("/text-to-speech/stream", stream=True,
                       json={"text": text, "language_code": lang, "model": "bulbul:v3", **MP3})
    return b"".join(r.iter_content(4096))


def check(text, source, target):
    try:
        clip = voice(text, source)
        start = time.time()
        heard = app.sarvam("/speech-to-text", files={"file": ("c.mp3", clip, "audio/mpeg")},
                           data={"model": "saaras:v4", "mode": "transcribe", "language_code": source})["transcript"]
        out = app.sarvam("/translate", json={"input": heard, "source_language_code": source,
                                             "target_language_code": target, "model": "mayura:v1"})["translated_text"]
        size = len(voice(out, target))
        return f"OK   {source} -> {target}  heard: {heard} | got: {out} | {time.time() - start:.1f}s, {size} bytes of sound"
    except Exception as e:
        return f"FAIL {source} -> {target}  {str(e)[:300]}"


def check_saved_voice():
    saved = app.my_voice_id()
    if not saved:
        return "SKIP your saved voice (none saved)"
    try:
        r = app.sarvam_raw("/voices/clone/stream", stream=True, files={
            "voice_id": (None, saved), "text": (None, "ନମସ୍କାର"), "language_code": (None, "od-IN"),
            "output_audio_codec": (None, "mp3"), "output_audio_bitrate": (None, "32k")})
        return f"OK   your saved voice  {len(b''.join(r.iter_content(4096)))} bytes of sound"
    except Exception as e:
        return f"FAIL your saved voice  {str(e)[:300]}"


with open("selftest.txt", "w") as report:
    for line in (
        lambda: check("Have you eaten?", "en-IN", "od-IN"),
        lambda: check("ମୁଁ ଭାତ ଖାଇଛି। ତୁମେ କେମିତି ଅଛ?", "od-IN", "en-IN"),
        lambda: check("Have you eaten?", "en-IN", "hi-IN"),
        lambda: check("मैंने खाना खा लिया। तुम कैसे हो?", "hi-IN", "en-IN"),
        check_saved_voice,
    ):
        result = line()
        print(result, flush=True)
        report.write(result + "\n")
