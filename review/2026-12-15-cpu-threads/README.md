# Local recognition with four and six CPU threads

15 December 2026 · Windows · generated English audio only

Keep the current four-thread setting. Six threads saved a median 392 ms per exact pair, but the result varied by block and two clips took longer. The trial cannot establish a benefit during normal desktop use or a reduction in time to audible reply.

| Measure | Four threads | Six threads |
| --- | ---: | ---: |
| Strict normalized matches on ten questions | 9 | 9 |
| Word edits across all ten | 2 | 2 |
| Median recognition on nine exact pairs | 6.699 s | 6.394 s |
| Median encoding | 5.223 s | 4.763 s |
| Median decoding | 1.162 s | 1.179 s |
| Median process CPU time per exact attempt | 20.344 s | 20.438 s |

The same normalized words came back on all ten questions. Both missed case 4. Both rejected silence and noise alone, and both returned five words from a sentence cut in half. Incomplete speech remains a risk. The [previous decoding study](../2026-12-15-recognition/README.md) used a different generation run. Compare settings within each experiment only.

## Method and review

The [benchmark](benchmark.py) generated eight clean clips once, two variants with added noise and three controls using the [earlier generator](../2026-12-15-recognition/compare.py). It reused the same in-memory bytes across settings. Fresh workers ran serially in order 4, 6, 6, 4. Each warmed up on case 1, which also occurs in the second block. The first block used even questions and all controls. The second used odd questions. The model stayed small.en CPU int8 with beam 5, temperature zero and one worker. Only the constructor in each test process changed. No microphone, actual conversation, model download or desktop startup was involved.

The [installed wrapper version](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py) forwards CPU threads to CTranslate2 intra-op parallelism. The [CPU performance guidance](https://opennmt.net/CTranslate2/performance.html) informed the physical-core ceiling. Process CPU time includes work across threads and scoring. Wall time covers the transcriber call. Each median is independent. Worker peak working sets ranged from 702.40 to 703.05 MiB.

Only pairs where both matched the reference count for speed. Paired saving is four-thread time minus six-thread time on each question before taking the median. Six threads won four of four when four ran first (median saving 700 ms) and three of five when six ran first (230 ms). Individual savings ranged from −486 to 1,673 ms. Each order used different questions, so the design cannot distinguish order effects from clip difficulty or background load.

Antigravity drafted [analysis](paired_stats.py) and [tests](check_stats.py) from a data schema and requirements. Local review tightened result validation and added [capture checks](verify.py). The [raw measurements](windows.jsonl) contain timing, counters and labels. Token comparisons used ephemeral keyed digests in memory. The [summary](summary.json) excludes initialization, warmups, unmatched questions and controls from speed metrics. An independent sort of the nine paired differences confirmed the median.

## Recheck without loading models

From the project root run

```powershell
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-15-cpu-threads/check_stats.py
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-15-cpu-threads/verify.py --test
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-15-cpu-threads/verify.py
```

The benchmark opens its evidence file exclusively. To repeat, use a fresh sibling experiment directory with a copy of benchmark.py and the same local models. Next repeat identical questions in both orders under representative load and check interruption and audible delay on approved devices before considering a settings change.
