"""Compares translation settings on the real service and writes compare.md and compare.json.
Run: python compare.py   (text only, so no sound is generated)"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import app as core
import call

SENTENCES = [
    "Have you eaten?", "I miss you a lot.", "Did you take your medicine this morning?",
    "I will visit you next month.", "What did you cook today?", "My exam is on Friday.",
    "Please do not go out in the heat.", "Can you teach me how to make your dal?",
    "I did not sleep well last night.", "How is your knee now?",
    "We reached home at nine o'clock.", "Happy birthday, I love you.",
]
TARGETS = ["od-IN", "hi-IN", "bn-IN"]
# Never used to choose anything before: they show whether a winner also wins on new sentences.
NEW_SENTENCES = [
    "Did you sleep well?", "My stomach hurts a little.", "When are you coming home?",
    "I got good marks in school.", "Is it raining there?", "Please send me a photo of the garden.",
    "My father is at work.", "Did your sister call you?", "I am learning to cook rice.",
    "Take care of your back.", "We will call again on Saturday.", "I made this drawing for you.",
]
SETTINGS = {
    "current": {"model": "mayura:v1", "mode": "modern-colloquial"},
    "formal": {"model": "mayura:v1", "mode": "formal"},
    "sarvam-translate": {"model": "sarvam-translate:v1", "mode": "formal"},
}


def retry(action):
    for attempt in range(6):
        try:
            return action()
        except (RuntimeError, requests.RequestException):
            if attempt == 5:
                raise
            time.sleep(3 * (attempt + 1))


def translate(text, source, target, setting):
    body = {"input": text, "source_language_code": source, "target_language_code": target, **setting}
    return retry(lambda: core.sarvam("/translate", json=body))["translated_text"]


def run(job):
    group, lang, sentence, name = job
    row = {"group": group, "lang": lang, "sentence": sentence, "setting": name}
    try:
        start = time.time()
        row["sent"] = translate(sentence, "en-IN", lang, SETTINGS[name])
        row["seconds"] = round(time.time() - start, 2)
        # The same way back for every setting, so only the outward translation differs.
        row["back"] = translate(row["sent"], lang, "en-IN", {"model": "mayura:v1"})
        row["kept"] = call.same_meaning(sentence, row["back"], "en-IN")
    except Exception as e:
        row.update(kept=None, error=str(e)[:200])
    print(".", end="", flush=True)
    return row


def main():
    jobs = [(group, lang, sentence, name)
            for group, sentences in (("first", SENTENCES), ("new", NEW_SENTENCES))
            for lang in TARGETS for sentence in sentences for name in SETTINGS]
    print(f"{len(jobs)} translations to try")
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(run, jobs))
    with open("compare.json", "w") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    lines = ["# Translation settings compared", "", time.strftime("%d %b %Y"), "",
             "| Setting | Kept, first 12 sentences | Kept, 12 new sentences | Could not be judged |", "|---|---|---|---|"]
    for name in SETTINGS:
        mine = [r for r in rows if r["setting"] == name]
        score = lambda g: "{}/{}".format(sum(r["kept"] is True for r in mine if r["group"] == g),
                                         sum(r["kept"] is not None for r in mine if r["group"] == g))
        lines.append(f"| {name} | {score('first')} | {score('new')} | {sum(r['kept'] is None for r in mine)} |")
    with open("compare.md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines) + "\nSaved compare.md")


if __name__ == "__main__":
    main()
