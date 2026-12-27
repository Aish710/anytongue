# Testing

97 automated tests. They run offline: a stand-in replaces Sarvam, so no key or credit is needed.

| Layer | File | Tests | What it covers |
|---|---|---|---|
| Unit | `tests/test_units.py` | 10 | Translation rules, memory limits, voice storage, one-screen app |
| Server | `tests/test_call.py` | 20 | Delivery, retries, all language pairs, access control, meaning check |
| Robustness | `tests/test_robustness.py` | 9 | Odd input and replies, many requests at once, browser protections |
| Resilience | `tests/test_resilience.py` | 5 | Retrying a busy service, without ever saving a voice twice |
| Regression | `tests/test_regressions.py` | 6 | Server bugs that were fixed |
| Learn and Connect | `tests/test_learn.py` | 17 | Phrasebook, practice, privacy, suggestion rules |
| End to end | `tests/e2e/test_browser.py` | 15 | Two real browsers with a fake microphone, including interruptions |
| Network and buttons | `tests/e2e/test_network.py` | 14 | A simulated 2G-like connection, outages, stalled sound, and every call button |
| Retried question | `tests/test_ask_once.py` | 1 | A suggestion sent twice arrives once |

```
python -m unittest discover tests            # everything except the browsers
pip install -r requirements-dev.txt && playwright install chromium
python -m unittest discover tests/e2e        # about a minute
```
Line coverage without the browser tests: `call.py` 91%, `app.py` 84%.

## Bugs the tests found
Each of these had a test that failed before the fix.
1. A forwarded copy of the caller's link could reveal the other person's link.
2. A meaning check reply of "not the same" counted as a pass.
3. An empty sound reply was saved, so replay stayed silent.
4. In a busy call, sound not yet played could be thrown away.
5. Memory grew for as long as the server ran.
6. A damaged voice file stopped every phrase.
7. A link already in use showed a "please allow the microphone" message.
8. A refused upload was sent again and again.
9. Words spoken as a reply arrived were lost.
10. A dropped request could undo the language the user picked.
11. Voices saved at the same moment overwrote each other or failed.
12. An empty transcript from the service crashed the request.
13. An empty translation was delivered as a message.
14. A voice name containing "/" could be saved but not deleted.
15. A negative message position skipped messages.
16. Hanging up while recording a voice left the next call unable to send.
17. A suggestion arriving after hang-up still appeared.
18. A call that failed to start left the button stuck and blamed the microphone.
19. Deleting a voice with no network raised an unhandled error.
20. A sound that stalled on a weak network left the microphone off.
21. A sentence was dropped after about 22 seconds without network.
22. A hanging request left the suggestion button disabled.
23. An interrupted microphone broke the call until it was restarted.
24. After the other person left, the screen said "Ringing".
25. A retried suggestion could be delivered twice.

## Hardening
Automatic retry for a busy service or dropped connection, a lock around saved voices, and security headers on every call page (content policy, no framing, no referrer, no caching).

## Not covered by these tests
Real speech recognition and translation quality (`test_sarvam.py`, `evaluate.py`), real phones and mobile browsers, and real weak networks (`CALL_TEST.md`).
