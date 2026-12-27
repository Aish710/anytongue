# AnyTongue

**A phone-style call where each person speaks and hears their own language.**
I speak English, my grandma speaks Odia, and talking to each other is hard.

![Call screens, shown with sample translations](docs/screens.png)

## Four ideas
| | |
|---|---|
| **Just a link** | The other person taps one green button. No app, no account. |
| **No tapping to talk** | A short pause sends the phrase. |
| **Checked meaning** | Each phrase is translated back and compared. From English, a changed meaning triggers another translation setting before anything is spoken; if none passes, you're warned. `CAREFUL=0` turns this off for speed. |
| **Keeps you talking** | One button suggests a question about family, food or memories. |
| **Teaches you** | Phrases they really said become flashcards you can hear and practise. |

![Flashcard front and back, shown with a sample phrase](docs/learn.png)

It works like a phone: recent calls, contacts, a ringtone, and a language remembered for each person. It can speak in your own saved voice (tap **My voice** during a call) and offers 11 languages.

## How it works
```mermaid
flowchart LR
  A[Speak and pause] --> B[Speech to text<br>saaras:v4] --> C[Translate<br>mayura:v1] --> D[Speech<br>bulbul:v3 or your voice] --> E[Other phone]
  C -. afterwards .-> F[Translate back and compare<br>sarvam-105b-conversations] -. warning .-> A
```
Python (Flask), plain JavaScript, streamed audio, long polling, Cloudflare Tunnel.

## Built to be safe and reliable
- While one phone is playing, the other microphone pauses, and echoes and repeated lines are dropped.
- After a quiet spell, the caller is offered a question. Nothing is said to the other person unless the caller asks.
- One device per link, and a limit on requests per minute.
- Retries for up to 90 seconds on a weak network, without delivering a phrase twice.
- A stalled sound or an interrupted microphone recovers by itself.
- A brief service failure is retried automatically.
- 145 automated tests, from single functions to two browsers on a call. See [TESTING.md](TESTING.md).

## Run it (macOS)
1. Install Python 3 and `cloudflared`.
2. `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and add your Sarvam API key. Never share `.env`.
4. `./start_call.sh`, then open your link. Add people under **Contacts**

Measure it: `python evaluate.py` (accuracy) and `python report.py` (speed in real calls).

## Limits and privacy
- People take turns; there is a short delay.
- Translations can be wrong. The check can miss mistakes, and can't tell if you were misheard.
- Call history (who, when, how long, never what was said), contacts and languages are kept on that computer too.
- One call at a time, even with several contacts.
- Phrases you save are kept as text on the computer running the call. Ask before saving.
- Speech and saved voices go to Sarvam AI. Not end-to-end encrypted.
- The other phone rings only while the page is open. Links change at each restart.
- Save only your own voice, with consent.

Models: Sarvam AI. Much of the code was written with help from Claude, an AI assistant.
