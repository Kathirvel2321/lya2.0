# Local recognition timing on Windows

On 15 December 2026 the current recognizer spent 80.42% of the time on audio encoding across the seven pairs that matched every reference word. Reducing beam size saved a median **124 milliseconds per pair**. The faster setting lost two of those seven races. Keep the current settings. The observed difference is small compared with run-to-run variation and this sample cannot establish equivalent recognition quality.

## What ran

The [earlier loopback comparison](../2026-12-14-voice-timing/README.md) identified hearing as the largest delay. [CTranslate2's performance guidance](https://opennmt.net/CTranslate2/performance.html) suggests trying beam size one to reduce search work. The [Whisper implementation](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py) prepares padded features for encoding before decoding. This experiment times both operations separately.

[The comparison](compare.py) generated English with Piper 1.8.0, then called [phone recognition](../../cloud/mobile_local.py) directly, using [the installed small English model](../../audio/local_whisper.py), faster-whisper 1.2.1 and CTranslate2 4.8.2 on CPU with int8, four threads and one worker. Only the temporary instance's beam size varied. Voice activity detection, confidence thresholds and the repeat check stayed active. The [meter](stage_meter.py) includes lazy segment consumption, measures elapsed time inside encode and generate_with_fallback, and assigns the remainder to other work. This is wall time including any scheduling delay.

Each pair reused identical waveform bytes and alternated which setting ran first. One warm-up pair was excluded. Eight clean questions and two versions with seeded white noise at approximately 10 dB signal-to-noise ratio gave 76 reference words. The noise variants repeat two questions. Only seven pairs matched every word under both settings. Case 4 had two edits. Cases 6 and 9 each had one. All ten pairs returned the same normalized words across settings, for four edits per setting. Word counts use [the previous normalization](../2026-12-14-voice-timing/local_turn.py) and do not assess semantic accuracy.

| Medians over seven exact pairs | Total | Encoding | Decoding | Other |
| --- | ---: | ---: | ---: | ---: |
| Current beam 5 | 7.906 s | 6.324 s | 1.429 s | 0.102 s |
| Greedy beam 1 | 7.697 s | 6.316 s | 1.103 s | 0.097 s |

Each column has its own median. The paired saving uses the median of individual differences. One greedy turn took 10.82 seconds. No inference about a user's device or sustained throughput follows from one pass.

Both settings returned an empty string on silence and on noise alone. Both returned four words on the first half of a seven-word sentence. A nonempty transcript cannot establish that the speaker finished. No recognized text went to chat or an action. These three controls are excluded from the word and timing comparison.

## Recheck

Run from the project root with the existing Windows environment.

```powershell
$testDir = 'review/2026-12-15-recognition'
.\.venv-ui\Scripts\python.exe -I -B "$testDir/check_meter.py"
.\.venv-ui\Scripts\python.exe -I -B "$testDir/check_report.py"
.\.venv-ui\Scripts\python.exe -I -B "$testDir/verify.py"
```

The seven [meter checks](check_meter.py) and five [report checks](check_report.py) passed. [Verification](verify.py) recomputes the summary from [14 paired rows](windows.jsonl). It checks record structure and consistency. No waveform or transcription was stored, so it cannot independently rescore the words. For a fresh run, copy this review folder to a new sibling without the report and run its compare.py under the same interpreter. It creates windows.jsonl exclusively. Piper can generate different waveforms on a new run.

Next test repeated paired encoder runs at different CPU thread counts with fixed model and decoding. Check interruption and endpoint behavior separately with owner approval before making changes. No startup, device, hearing or speech setting changed.
