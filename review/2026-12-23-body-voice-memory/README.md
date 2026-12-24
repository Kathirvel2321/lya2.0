# LYA's body, fast local hearing and spoken memory

## The problem

The owner asked "can you hear me" aloud. Speech recognition worked, but the model received only text and answered that it could not hear. No part of the prompt described LYA's microphone, voice or other parts, or said that the message had been spoken.

## What changed

- [Body](../../brain/body.py) describes the parts connected on the current surface and whether the message was heard or typed. The desktop and laptop-hosted phone both give this to the model. Questions such as "can you hear me" are answered from those facts without a model.
- [Fast hearing](../../audio/local_parakeet.py) runs Parakeet TDT 0.6B v2 (NVIDIA, CC-BY-4.0) on the laptop CPU in its own process. [Setup](../../tools/setup_fast_hearing.py) downloads it once and checks four SHA-256 values. Phone Chat and the local-hearing launcher select it when installed. Without it, Phone Chat uses Whisper as before.
- [Phone listening](../../cloud/mobile.html) ends a turn when the near speaker has finished, even if a quieter person keeps talking. At 120 seconds it sends the recording. It used to discard it.
- [Spoken memory](../../brain/spoken_memory.py) handles "remember that ..." and "what do you remember about ...". The phone uses the same encrypted store after Verify owner. See the [storage map](../../docs/architecture/LYA_STORAGE_MAP.md).

## Measurements

These ran on a 4-core Linux cloud machine with generated speech. They are not timings from the owner's laptop, microphone or iPhone.

Eight questions, model decode only, four threads. Word error rate (WER) by voice:

| Voice | Parakeet | Whisper small.en, int8, greedy | Moonshine base |
| --- | --- | --- | --- |
| US English | 1.4% | 4.2% | 1.4% |
| Hindi-accented, speaker RRBI | 9.9% | 9.9% | 12.7% |
| The same speaker with others behind, about 12 dB quieter | 14.1% | 16.9% | 90.1% |
| Median time per question | 0.29 s | 1.10 s | 0.22 s |

Three more Hindi-accented voices gave Parakeet 2.8%, 7.0% and 7.0%. Whisper was not run on them. The samples are small, so treat close scores as equal. Whisper here used the sherpa-onnx runtime. LYA uses faster-whisper with beam 5, which was not measured. Through LYA's own phone function, Parakeet took a median of 0.30 s and at most 0.51 s. The name "LYA" is often written as Lia or Lie.

Parakeet reported low confidence on the worst transcripts. LYA asks for a repeat below -0.3 average log-probability. Some wrong transcripts score above that.

Turn-end simulation, 200 generated runs per case. "Never" means no end within 55 seconds:

| Case | Before | After |
| --- | --- | --- |
| Another talker starts, about 18 dB quieter | 195 never ended | 0 never, median 2.1 s |
| Another talker starts, about 13 dB quieter | 198 never ended | 3 never, median 2.0 s |
| Steady crowd, about 9 dB quieter | median 28.6 s | unchanged |
| Quiet room | 0.96 s | 0.96 s |

No simulated run cut the speaker off. In a loud crowd, use **Send voice** or **Noisy room**.

## Checks

- [Python tests](../../test_body_memory_hearing.py) use fake people, a temporary store and a fake speech worker.
- [Phone capture tests](../2026-12-13-phone-capture/check-capture.mjs) now cover the crowd case and sending at 120 seconds. The two new behaviours fail on the old page.
- The full suite was compared file by file with the original code and showed no new failures. The remaining failures need Windows, tkinter, systemd or missing models, or predate this work.

## Not verified

The owner's Windows laptop, microphone, iPhone, real crowd and real notes. The speech worker has not been started on Windows. The hosted Oracle phone bundle is unchanged and has no body description.
