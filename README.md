# AnyTongue

> **I can call my grandma anytime. I just can't *really* talk to her.**
> She speaks Odia. I speak English.

AnyTongue is a phone-style web call where each person speaks and hears their own language, and which helps you need the translator less.

![Call screens, shown with sample translations](docs/screens.png)

## Understand → connect → learn
| | |
|---|---|
| **📞 Communicate** | Live translated calls. She gets one link and one green button: no app, no account. |
| **✅ Double-check** | Before she hears you, your words are translated back and compared. A changed meaning triggers another translation; if none passes, you're warned. |
| **💬 Connect** | Suggests what to ask when you run out of words. |
| **📚 Learn** | What she really said becomes flashcards. |
| **🗣️ Say it yourself** | Say one of her phrases in her language. If it can be made out, she hears your real voice. |

![Say it yourself, shown with a sample phrase](docs/sayit.png)

![Flashcard front and back, shown with a sample phrase](docs/learn.png)

## How it works
```mermaid
flowchart LR
  A[Speak and pause] --> B[Speech to text<br>saaras:v4] --> C[Translate<br>mayura:v1] --> D{Meaning kept?<br>sarvam-105b}
  D -- yes --> E[Speech<br>bulbul:v3 or saved voice] --> F[Other phone]
  D -- no --> G[Try other settings<br>mayura formal, sarvam-translate] --> E
```
The check-before-speaking step applies from English. In the other direction, it runs after speaking. `CAREFUL=0` turns it off for speed.

Built with Python (Flask), plain JavaScript, streamed audio, long polling and Cloudflare Tunnel.

## Evidence
12 everyday family sentences per language, computer-generated speech, meaning judged by the app's own check (not by people).

| Language | Before careful translation | After |
|---|---|---|
| Odia | 9/12 | 10/12 |
| Hindi | 8/12 | 11/12 |
| Bengali | 8/12 | 7/12 |
| **Total** | **25/36** | **28/36** |

The cost is about 1 second more per translation. Details: [evaluation.md](evaluation.md), [evaluation-before.md](evaluation-before.md), [compare.md](compare.md).

**152 automated tests**, from single functions to two browsers on a call, run offline with a stand-in for the AI service. See [TESTING.md](TESTING.md).

## Run it (macOS)
1. Install Python 3 and `cloudflared`.
2. `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and add your Sarvam API key. Never share `.env`.
4. `./start_call.sh`, then open your link. Add people under **Contacts**.

Measure it: `python evaluate.py` (accuracy) and `python report.py` (speed in real calls).

## Responsible AI, privacy and limits
- Translations can be wrong. Don't rely on it for medical, money or emergency matters.
- Older or regional speech may be understood less well. Not yet measured.
- Speech, text and saved voices go to Sarvam AI; calls pass through Cloudflare. **Not end-to-end encrypted.**
- Saved voices need a consent prompt, but the app cannot verify who is speaking.
- Call history keeps who, when and how long, never what was said. Saved phrases are kept as text on the computer running the call.
- **Not yet tried by my grandma.** "Say it yourself" has only been tested with the stand-in.
- One call at a time. The other phone rings only while the page is open. Links change at each restart.

Models: Sarvam AI. Claude, an AI assistant, wrote most of the code.
