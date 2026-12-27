# AnyTongue

**A phone-style call where each person speaks and hears their own language.**
I speak English, my grandma speaks Odia, and talking to each other is hard.

![Call screens, shown with sample translations](docs/screens.png)

## Four ideas
| | |
|---|---|
| **Just a link** | The other person taps one green button. No app, no account. |
| **No tapping to talk** | A short pause sends the phrase. |
| **Checked meaning** | Each phrase is translated back and compared. You're warned if it seems to have changed. |
| **Keeps you talking** | One button suggests a question about family, food or memories. |
| **Teaches you** | Phrases they really said become a phrasebook you can hear and practise. |

![Learn page, shown with sample phrases](docs/learn.png)

It can speak in your own saved voice and offers 11 languages.

## How it works
```mermaid
flowchart LR
  A[Speak and pause] --> B[Speech to text<br>saaras:v4] --> C[Translate<br>mayura:v1] --> D[Speech<br>bulbul:v3 or your voice] --> E[Other phone]
  C -. afterwards .-> F[Translate back and compare<br>sarvam-105b-conversations] -. warning .-> A
```
Python (Flask), plain JavaScript, streamed audio, long polling, Cloudflare Tunnel.

## Built to be safe and reliable
- One device per link, and a limit on requests per minute.
- Retries for up to 90 seconds on a weak network, without delivering a phrase twice.
- A stalled sound or an interrupted microphone recovers by itself.
- A brief service failure is retried automatically.
- 97 automated tests, from single functions to two browsers on a call. See [TESTING.md](TESTING.md).

## Run it (macOS)
1. Install Python 3 and `cloudflared`.
2. `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and add your Sarvam API key. Never share `.env`.
4. `./start_call.sh "Your name" "Their name"`

Measure it: `python evaluate.py` (accuracy) and `python report.py` (speed in real calls).

## Limits and privacy
- People take turns; there is a short delay.
- Translations can be wrong. The check can miss mistakes, and can't tell if you were misheard.
- Phrases you save are kept as text on the computer running the call. Ask before saving.
- Speech and saved voices go to Sarvam AI. Not end-to-end encrypted.
- The other phone rings only while the page is open. Links change at each restart.
- Save only your own voice, with consent.

Models: Sarvam AI. Much of the code was written with help from Claude, an AI assistant.
