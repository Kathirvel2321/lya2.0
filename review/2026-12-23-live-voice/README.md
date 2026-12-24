# Free live voice trial

The owner wants LYA to listen and answer like ChatGPT Voice, but cannot pay for it and has no space for a large model. In this separate trial, Google's Gemini 4 Live model does the listening and speaking. The desktop, NVIDIA hearing, Amy voice and phone chat are unchanged.

## Why this model

These facts come from search summaries of Google's pages on 2026-12-23. The pages themselves were blocked in the development environment.

| Point | Finding |
| --- | --- |
| Cost | Input and output are [free of charge on the free tier](https://aistudio.google.com/docs/pricing) |
| Limits | [65,000 tokens per minute, no request limit set, five calls at once](https://aistudio.google.com/docs/rate-limits). The newer Gemini Live 1 allows 20 free requests a day, so it was not chosen |
| Call length | [Audio calls last up to 15 minutes](https://ai.google.dev/gemini-api/docs/live-api/capabilities). The page ends a call at 9.5 minutes because another Google page gives 10 |
| Languages | Tamil and Indian English are listed |
| Privacy | On the free tier Google [may use content to improve products, and people may review it](https://aistudio.google.com/docs/terms). Google says not to submit sensitive or personal information |

The key must come from a Google project without billing. The launcher cannot tell whether billing is on, and a billed project would be charged.

## How it works

[The launcher](../../cloud/live_voice.py) uses only Python's standard library and listens on this laptop only. It keeps the Gemini key and gives [the page](../../cloud/live_voice.js) a single-use token. The token fixes the model, voice and instructions. Audio then goes straight from the browser to Google. The launcher and page do not save audio or the on-screen words.

LYA is told about its ears and voice. It is also told that this call cannot reach saved notes, apps, search or the camera. No LYA records are sent.

## Start it

1. Create a key at [Google AI Studio](https://aistudio.google.com/apikey) in a project without billing.
2. Close LYA or turn its voice off, so both do not answer.
3. Double-click `talk-live-lya.cmd`, paste the key and choose **Start talking**. Use Edge or Chrome with the headset.

Try a short question, a Tamil and English question, a question with a pause in the middle, and an interruption. `talk-live-lya.cmd --forget-key` removes a saved key.

## Checks

- [Python tests](../../test_live_voice.py) cover the key staying out of the page, requests from other sites, the fixed model, plain errors and saving the key only after a yes.
- [The browser check](check.cjs) runs the real page in Chromium with a fake microphone and [fake provider](fake_call.py). It covers microphone audio, spoken audio, interruption, on-screen words, the free-limit message, a second call and ending it.
- Google's real token service accepted the request fields and rejected only the fake key.

No real key was used. Free access for this account, Tamil quality, delay, interruption quality, Windows and the headset remain unverified.

## Next

If the owner prefers this voice, connect it to LYA's own actions and approvals, then decide whether it should become a desktop choice. Saved private notes should stay out of the free tier.
