# Local phone speech comparison

The [earlier silent packet test](../2026-12-13-project-review/README.md#voice-stream-baseline) measured transport overhead. This benchmark also includes real local speech recognition and synthesis. It uses three generated questions and fixed answers, with the [laptop phone HTTP handler](../../cloud/mobile.py) on loopback. No microphone, real user, remote provider, or physical phone participates. The existing service, voice and startup settings are unchanged.

## Saved Windows run on 15 December

The [26-turn run](windows-2026-12-15.json) showed local recognition taking a median 6.96 seconds for 24 warm attempts. The median generated input lasted 2.08 seconds. The largest measured delay was recognition, even though the benchmark excluded endpoint detection and chat generation. It does not establish how much time the owner's phone spends at each stage.

Both first turns and 16 of 24 warm turns matched the reference. The benchmark exited 1 because the recognizer used “colour” for “color” on all eight repetitions of one waveform. Those repetitions contributed eight edits in 160 warm reference words. All other words matched. The spelling difference did not change the meaning. The strict timing comparison still excludes those eight turns. It covers only the two longer answers.

| Successful warm medians across eight turns per mode | Streamed | Buffered |
| --- | ---: | ---: |
| Chat request to first complete audio packet | 0.73 s | 1.90 s |
| Chat request to complete reply | 1.73 s | 1.90 s |
| Transcription request to first complete audio packet | 7.95 s | 9.22 s |
| Transcription request to complete reply | 9.03 s | 9.22 s |

The corresponding p95 from transcription request to first packet was 12.03 seconds streamed and 12.36 seconds buffered. First turns after preload took 10.82 and 10.51 seconds respectively. The highest recorded worker peak was 701.93 MiB. No completed clip reached full scale. The idealized playback calculation predicted no underflow. A physical device may add decoding and scheduling delay.

An interrupted run left an empty output file. Only the complete rerun was saved there. The [independent check](verify_report.py) recomputed the order, counts, packet timing relationships, audio lengths and aggregate statistics. An inconsistent matched count was rejected. Eight packet and scoring tests and six existing mobile timing tests passed. These checks assess measurement correctness, separately from the word-match criterion.

The next comparison should measure recognition on a broader range of controlled inputs, including uncertain or incomplete speech. Preserve both exact word scores and known spelling variants. Real endpointing, network conditions, model generation, interruption, intelligibility and audible playback still need separate checks. No change to the accepted voice or hearing configuration follows from these timings.

## Initial measurements on 14 December

The first run matched 18 of 26 inputs, including both first turns. The shorter repeat matched 10 of 14. Both exited with status 1. In each run, every repetition of the first garden question failed the word check and stopped before chat. The other two questions passed. Repeated uses of the same waveform are correlated. These numbers cannot estimate general recognition accuracy.

The figures below were transcribed from the two completed benchmark outputs. The original per-turn data were lost when the execution session restarted. The subsequent Windows run has a separate raw report.

| Measurement | Full run | Short repeat |
| --- | ---: | ---: |
| Matched warm turns | 16 of 24 | 8 of 12 |
| Recognition median across all warm attempts | 6,101 ms | 6,107 ms |
| Peak working set observed per worker, maximum | 701.85 MiB | 701.93 MiB |
| Streamed first packet after chat request, successful warm median | 638 ms | 622 ms |
| Buffered first packet after chat request, successful warm median | 1,346 ms | 1,428 ms |

The full run had eight successful warm observations per mode. All times below are milliseconds. The small sample makes nearest-rank p95 equal to the largest observed value.

| Elapsed time | Stream median | Stream p95 | Buffered median | Buffered p95 |
| --- | ---: | ---: | ---: | ---: |
| Transcription request to returned text | 6,164 | 6,411 | 6,094 | 6,430 |
| Chat request to first complete audio packet | 638 | 828 | 1,346 | 1,745 |
| Chat request to complete response | 1,406 | 1,902 | 1,346 | 1,745 |
| Transcription request to first audio packet | 6,756 | 7,096 | 7,533 | 7,883 |
| Transcription request to complete reply | 7,599 | 8,170 | 7,533 | 7,883 |

Streaming brought the first packet of the two-sentence reply from a median 993 ms to 526 ms and the three-sentence reply from 1,681 ms to 742 ms after the chat request. Receiving the complete response took slightly longer with streaming. There were no full-scale samples or estimated stalls in completed replies. These tests cannot establish perceived voice quality.

In the first run the two workers loaded the recognition model in 4.10–4.37 seconds and the speech model in 5.70–6.86 seconds. First turns after preload took 7.47 seconds to the first streamed packet and 7.65 seconds to the buffered response. Median process CPU time per successful warm turn was 26.5 CPU-seconds for streaming and 26.2 for buffering. This can exceed elapsed time with parallel threads.

The short repeat added word edit counts. Each of the four failed attempts had one substitution in a six-word input. Warm attempts had four errors in 80 reference words. A separate direct check with newly generated audio recognized all three questions, so that check alone could not identify why the first question failed.

## Same-waveform comparison on 15 December

The [paired recognition probe](paired_recognition.py) sent each generated waveform to the same local recognizer twice, once directly and once through authenticated loopback HTTP. It alternated which path ran first. For the [initial three pairs](paired-windows.json) the words agreed in all three. Two matched the reference and one differed at word two. The probe did not retain the words, so the reason for that first difference is unknown.

The [follow-up with six additional waveforms](spelling-windows.json) separately counted the exact reference and its British spelling variant. The routes agreed on every waveform. Three were exact, one used “colour” and two had another substitution, at word three or word six. The strict benchmark still counts the spelling variant as one edit. Across the nine pairs we observed no change in words attributable to HTTP. The sample is too small to generalize beyond this generated question.

## How timing works

1. The [fixture generator](questions.py) synthesizes three English questions with the installed LJSpeech voice. [Polyphase resampling](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html) converts 22,050 Hz mono into 16,000 Hz PCM16. Both worker processes receive the same inputs through pipes. Each new run generates fresh waveforms. Audio stays in memory.
2. The [benchmark](benchmark.py) starts two Python processes. Each [worker](local_turn.py) preloads Whisper small English and Amy medium in [service order](../../cloud/mobile_local.py). After loading, the first request in each worker uses the same two-sentence case with different delivery modes. Each worker then makes twelve warm turns by default, or six in quick mode. The order alternates by case, repetition and worker.
3. Each turn uses a new connection for transcription and another for chat. [Synthetic sign-in](../../test_mobile.py) uses temporary metadata. The [recognizer](../../audio/local_whisper.py) processes the generated audio. Scoring compares complete lowercased word sequences, ignoring punctuation. A mismatch or uncertain result stops the benchmark turn before chat. This exact comparison is possible only because the benchmark knows the reference words.
4. The [speech renderer](../../cloud/mobile_tts.py) synthesizes the fixed answers. One route sends each clip in a newline-delimited stream. The other returns one WAV in JSON. The [packet reader](voice_packets.py) checks request identity, exact reply, ordering, base64, WAV format and lengths, nonzero signal, full-scale samples, completion and EOF.
5. [Monotonic timing](https://docs.python.org/3/library/time.html#time.perf_counter_ns) begins before each POST. Combined time starts before uploading an already generated WAV. First audio is a complete audio line or complete buffered body before decoding that packet. End of stream includes intervening packet validation. Estimated playback assumes instant decoding and scheduling. [Actual browser playback](../../cloud/mobile.html) incurs additional delays.
6. CPU time includes client and server. The [Windows peak working set](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters) is the cumulative high-water mark for each worker, including native allocations and excluding the separate question generator. Process restarts do not empty the OS file cache. Model import timing excludes interpreter startup.

## Reproduction

From the project root with the existing desktop test environment and local model files, run the following commands. The CPU benchmarks can take several minutes. The comparison exits with status 1 on a mismatched transcript or full-scale audio sample. The paired check exits with status 1 when the paths disagree. Both paths can agree on an incorrect answer.

```powershell
$python = '.\.venv-ui\Scripts\python.exe'
$dir = 'review/2026-12-14-voice-timing'
& $python -I -B -X utf8 "$dir/check_packets.py" -v
& $python -I -B -X utf8 -c "import sys,unittest;sys.path.insert(0,'.');unittest.main(module=None,argv=['run','test_mobile_timing'],verbosity=2)"
& $python -I -B -X utf8 "$dir/benchmark.py"
& $python -I -B -X utf8 "$dir/benchmark.py" --quick
& $python -I -B -X utf8 "$dir/paired_recognition.py"
& $python -I -B -X utf8 "$dir/paired_recognition.py" --six
& $python -I -B -X utf8 "$dir/verify_report.py"
```

Antigravity drafted the stream parser and initial tests using the synthetic protocol description alone. Local review corrected a test clock that counted reads, checked timestamp order before decoding, handled malformed nested data and added the buffered reader. The [packet and scoring tests](check_packets.py) complement the [existing timing tests](../../test_mobile_timing.py). Neither suite measures device playback, human intelligibility or speaker isolation.
