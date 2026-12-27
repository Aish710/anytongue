# Features and tests
"Tested" means automated tests with a stand-in for the AI service. **None of it is proof of translation quality or of working on your phones.**

## Communicate
- Two-person call by private link, one device per link: tested
- Each person picks a language (11): tested; only English, Odia, Hindi tried with the real service
- Speech to text, translation and speech, both directions: tested
- Pause detection, mute, replay, subtitles: partly tested
- Reconnecting and safe retries on a weak network: tested
- Meaning check, with another translation tried before speaking (from English): tested
- Contacts and call history: tested
- Saved voices with consent, and deletion: tested

## Connect
- Suggestions follow the last lines of the conversation: `CON01`
- No repeated question: `CON02`
- No very long question: `CON03`
- New call starts with no memory: `CON04`
- Ask it or dismiss it: browser test
- Suggestion never speaks to the other person unless you press Ask: tested

## Learn
- One flashcard at a time: Show answer, then Again or Got it: browser test
- Original script, meaning and language kept: `LEA01`
- Fragments and long speeches not offered: `LEA02`
- No duplicates: `LEA03`
- Nothing offered when both use one language: `LEA04`
- Save once, survives a restart: `LEA05`
- Mark as learned: `LEA06`
- Delete: `LEA07`
- Private to each person: `LEA08`, `LEA09`
- Listen (standard voice, no recording kept): `LEA10`
- Spelling in English letters: `LEA11`
- Practise: says whether you were understood, not a pronunciation grade: `LEA12`
- Damaged file set aside, not erased: `LEA13`

- Say it yourself: your recording is sent only if the phrase can be made out: tested with a stand-in only

## Not built
- Topic detection, conversation starters before a call, filtering of intrusive questions
- Search or filter in the phrasebook, spaced repetition, quizzes, streaks
- Call summaries, accounts
- A separate accessibility mode or spoken instructions
- Ringing when the page is closed
