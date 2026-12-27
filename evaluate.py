"""Measures AnyTongue with the real Sarvam service and writes evaluation.md. Run: python evaluate.py
Speech is computer generated, so real voices on real phones will do worse than these numbers."""
import difflib
import statistics
import time

import app as core
import call

core.log_time = lambda *a: None
MP3 = {"output_audio_codec": "mp3", "output_audio_bitrate": "32k"}
SENTENCES = [
    "Have you eaten?", "I miss you a lot.", "Did you take your medicine this morning?",
    "I will visit you next month.", "What did you cook today?", "My exam is on Friday.",
    "Please do not go out in the heat.", "Can you teach me how to make your dal?",
    "I did not sleep well last night.", "How is your knee now?",
    "We reached home at nine o'clock.", "Happy birthday, I love you.",
]
TARGETS = ["od-IN", "hi-IN", "bn-IN"]
# Pairs that test the meaning check itself: (first, second, do they mean the same?)
CHECK_CASES = [
    ("Did you take your medicine?", "Have you had your medicine?", True),
    ("I will come next month.", "Next month I am coming.", True),
    ("What did you cook today?", "What food did you make today?", True),
    ("I did not sleep well.", "I slept badly.", True),
    ("Did you take your medicine?", "Did you buy your medicine?", False),
    ("I will come next month.", "I will come next week.", False),
    ("I have not eaten.", "I have eaten.", False),
    ("Call me at nine.", "Call me at five.", False),
    ("She is coming to visit.", "He is coming to visit.", False),
    ("How is your knee?", "How is your neck?", False),
]


def retry(action):
    for attempt in range(4):
        try:
            return action()
        except RuntimeError as e:
            if "429" not in str(e) or attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def voice(text, lang):
    """Returns the sound and how long its first piece took to arrive."""
    start = time.time()
    r = retry(lambda: core.sarvam_raw("/text-to-speech/stream", stream=True,
                                      json={"text": text, "language_code": lang, "model": "bulbul:v3", **MP3}))
    first, got = None, []
    for piece in r.iter_content(4096):
        first = first or time.time() - start
        got.append(piece)
    return b"".join(got), first or 0.0


def plain(text):
    return "".join(c for c in text if c.isalnum() or c == " " or "\u0900" <= c <= "\u0d7f").strip().lower()


def run(sentence, lang):
    start = time.time()
    sent = retry(lambda: call.careful_translate(sentence, "en-IN", lang))[0]
    translate_time = time.time() - start
    clip, first_sound = voice(sent, lang)
    start = time.time()
    heard = retry(lambda: core.sarvam("/speech-to-text", files={"file": ("c.mp3", clip, "audio/mpeg")},
                                      data={"model": "saaras:v4", "mode": "transcribe", "language_code": lang}))["transcript"]
    listen_time = time.time() - start
    back = retry(lambda: call.translate(heard, lang, "en-IN"))
    return {"heard_match": difflib.SequenceMatcher(None, plain(sent), plain(heard)).ratio(),
            "kept": call.same_meaning(sentence, back, "en-IN"),
            "listen": listen_time, "translate": translate_time, "sound": first_sound, "back": back}


lines = ["# AnyTongue evaluation", "", f"Run on {time.strftime('%d %b %Y')}. {len(SENTENCES)} everyday family sentences, "
         "computer-generated speech, one run each.", "",
         "| Language | Meaning kept after round trip | Speech recognition text match | Median translate | Median recognise | Median first sound |",
         "|---|---|---|---|---|---|"]
problems = []
for lang in TARGETS:
    rows = []
    for sentence in SENTENCES:
        try:
            row = run(sentence, lang)
        except Exception as e:
            print("FAIL", lang, sentence, str(e)[:200])
            problems.append(f"- {call.NAMES_OF[lang]}: \"{sentence}\" could not be run")
            continue
        rows.append(row)
        print(call.NAMES_OF[lang], sentence, "->", row["back"], "| kept:", row["kept"], flush=True)
        if row["kept"] is not True:
            problems.append(f"- {call.NAMES_OF[lang]}: \"{sentence}\" came back as \"{row['back']}\"")
    if rows:
        judged = [r for r in rows if r["kept"] is not None]
        med = lambda k: f"{statistics.median(r[k] for r in rows):.2f}s"
        lines.append(f"| {call.NAMES_OF[lang]} | {sum(r['kept'] for r in judged)}/{len(judged)} | "
                     f"{100 * statistics.mean(r['heard_match'] for r in rows):.0f}% | {med('translate')} | {med('listen')} | {med('sound')} |")

results = [(same, call.same_meaning(a, b, "en-IN")) for a, b, same in CHECK_CASES]
caught = sum(1 for same, got in results if not same and got is False)
false_alarm = sum(1 for same, got in results if same and got is False)
wrong = sum(1 for same, _ in results if not same)
lines += ["", "## The meaning check on its own", "",
          f"Caught {caught} of {wrong} planted mistakes. False alarms: {false_alarm} of {len(results) - wrong} correct pairs.",
          "", "## Sentences to look at", ""] + (problems or ["None flagged."])
with open("evaluation.md", "w") as f:
    f.write("\n".join(lines) + "\n")
print("\nSaved evaluation.md")
