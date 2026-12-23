# Choosing the best voice path for this laptop

The owner's laptop has an i3-1215U, 7.7 GB of memory and no suitable GPU. The owner reports that a headset with NVIDIA-hosted Parakeet is much more accurate than the built-in microphone.

## Decision

Keep the headset, hosted Parakeet TDT v2 and its Whisper Large v3 backup, Groq for answers and the Amy voice.

| Option | Finding | Decision |
| --- | --- | --- |
| Hosted Parakeet TDT v2 | One [2026 leaderboard summary](https://benchmarklist.com/benchmarks/open_asr_leaderboard/) puts it at 6.05% average word error, against 5.33% for the best open model it lists. Another source gives Whisper large-v3 8.24%. No source measured Indian English. It already matched the owner's speech | Keep |
| [PersonaPlex](https://github.com/NVIDIA/PersonaPlex) | 7B, English only. Guides suggest a 16–24 GB GPU | Not suitable here |
| Parakeet on the laptop | Fast in the cloud test, but needs about 1 GB of memory. One earlier reading showed 1.16 GB free | Optional, not recommended on this laptop |
| [Smart Turn v3.2](https://github.com/pipecat-ai/smart-turn) | 8 MB, about 51 ms on one CPU thread. See the test below | Not used |
| Training our own speech model | Needs hours of the owner's recordings and a GPU. NVIDIA's shared hosted endpoint would not serve it, so the laptop would have to run it | Not now |
| REA | It investigates closed programs. The speech models above publish their weights | Not needed |

## Smart Turn test

The aim was to replace the 2–3 second closing pause. The test used 20 generated questions in five synthetic voices, plus cuts between words followed by silence. Cutting fluent speech is harsher than a natural pause, so real results may differ.

| Rule | Finished questions found | Unfinished speech accepted |
| --- | --- | --- |
| Audio score above 0.8, 0.5 s silence | 94% | 60.6% |
| Audio score, final word and punctuation, 0.6 s silence | 93% | 16.2% |

Both would break the rule that LYA hears a whole question. The closing pause is unchanged.

## What changed

[Desktop hearing](../../audio/voice.py) starts NVIDIA recognition after 0.7 seconds of quiet, while it keeps listening. If the person continues, that early text is discarded and the complete recording is recognized. If they had finished, the text is ready sooner. This hides up to 1.3 seconds of recognition time after a short question and 2.3 seconds after a long one. It cannot end a question earlier.

- A hesitant question can use up to four extra NVIDIA requests.
- Audio can now leave the laptop during the closing pause. Turn private mode on before speaking. Turning it on during that pause discards the online text, but cannot recall audio already sent.

[Tests](../../test_hearing_pilots.py) use a fake microphone and recognizer. They cover a finished question, resumed speech, one failure report and private mode. The real NVIDIA delay, headset and Windows laptop were not tested.
