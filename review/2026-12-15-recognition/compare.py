"""Offline paired comparison. Only the generated samples below can be used."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import threading
from unittest.mock import patch
import wave

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage_meter import meter
sys.path.insert(0, str(HERE.parent / "2026-12-14-voice-timing"))
from local_turn import CASES, classify, edit_count, normalized
from questions import make_inputs

TEXT = tuple(q for q, _ in CASES) + (
    "Please do not water the roses today.",
    "Is the next delivery at ten or at twelve?",
    "Show the blue box.",
    "Which vegetables grow well in a small garden with very little sunlight?",
    "I said green, not blue.",
)
KINDS = ["clean"] * len(TEXT) + ["noisy", "noisy", "partial", "silence", "noise"]
REFS = list(TEXT) + [TEXT[3], TEXT[6], None, None, None]


def samples():
    import numpy as np

    def pack(data):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as out:
            out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            out.writeframes(data.round().clip(-32768, 32767).astype("<i2").tobytes())
        return buf.getvalue()

    def unpack(clip):
        with wave.open(io.BytesIO(clip), 'rb') as source:
            return np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(float)

    clean = [base64.b64decode(c, validate=True) for c in
             json.loads(make_inputs([(t, "") for t in TEXT]))]
    yield from clean
    rng = np.random.default_rng(15012)
    for index in (3, 6):
        data = unpack(clean[index])
        yield pack(data + rng.normal(0, np.sqrt(np.mean(data**2)) / 3.16228, len(data)))
    full = unpack(clean[3])
    yield pack(full[:len(full)//2])
    yield pack(np.zeros(32000))
    yield pack(rng.normal(0, 1350, 32000))


def attempt(model, transcribe, clip, ref, beam):
    original = model.transcribe

    def run(*args, **opts):
        if opts.get("beam_size") != 5 or opts.get("temperature") != 0:
            raise RuntimeError("Recheck recognition defaults before comparing.")
        return original(*args, **(opts | {"beam_size": beam}))

    with patch.object(model, "transcribe", new=run), meter(model) as stats:
        result = transcribe(clip, threading.Event())
    words = normalized(result)
    if ref is None:
        label = "returned" if result else "rejected"
    else:
        label = classify(words, ref)
    return words, dict(stats, beam=beam, match=label, heard=len(words),
                       edits=None if ref is None else edit_count(normalized(ref), words))


def main():
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    os.environ.pop("LYA_WHISPER_MODEL", None)
    from audio import local_whisper
    from cloud.mobile_local import transcribe

    clips = list(samples())
    model = local_whisper.load(str(local_whisper.DEFAULT_MODEL))
    with (HERE / "windows.jsonl").open("x", encoding="utf-8") as report:
        for i, clip in enumerate([clips[1]] + clips, start=-1):
            ref = REFS[i] if i >= 0 else TEXT[1]
            pairs = [attempt(model, transcribe, clip, ref, beam)
                     for beam in ((1, 5) if i % 2 else (5, 1))]
            row = dict(case=i, kind=KINDS[i] if i >= 0 else "warmup",
                       frames=(len(clip) - 44)//2, same=pairs[0][0] == pairs[1][0],
                       runs=[stats for _, stats in pairs])
            print(json.dumps(row), file=report, flush=True)
            print(i, [(a["beam"], a["match"], round(a["total_ns"]/1e9, 2))
                      for a in row["runs"]], flush=True)


if __name__ == "__main__":
    main()
