"""Offline Windows comparison with serialized workers and the same generated clips."""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-15-recognition"))
from compare import KINDS, REFS, attempt, samples
from local_turn import peak_mib

# Counterbalance which setting sees each case first. Repeat a warm-up in every worker.
BLOCKS = ((4, (0, 2, 4, 6, 8, 10, 11, 12)), (6, (1, 3, 5, 7, 9)))
WARMUP = 1


def worker(threads):
    start = time.perf_counter_ns()
    data = json.load(sys.stdin)
    key = bytes.fromhex(data["key"])
    clips = {int(i): base64.b64decode(clip, validate=True) for i, clip in data["clips"].items()}
    from audio import local_whisper
    from cloud.mobile_local import transcribe
    import faster_whisper
    constructor = faster_whisper.WhisperModel

    def build(path, **kw):
        if kw != dict(device="cpu", compute_type="int8", cpu_threads=4, num_workers=1, local_files_only=True):
            raise RuntimeError("Recheck installed recognition defaults.")
        return constructor(path, **(kw | {"cpu_threads": threads}))

    before_load = time.perf_counter_ns()
    with patch.object(faster_whisper, "WhisperModel", new=build):
        model = local_whisper.load(str(local_whisper.DEFAULT_MODEL))
    loaded = time.perf_counter_ns()
    print(json.dumps(dict(threads=threads, init_ms=round((before_load-start)/1e6, 2),
                          load_ms=round((loaded-before_load)/1e6, 2))), flush=True)
    for index in [WARMUP] + data["order"]:
        cpu = time.process_time_ns()
        words, stats = attempt(model, transcribe, clips[index], REFS[index], 5)
        stats["cpu_ns"] = time.process_time_ns() - cpu
        stats["threads"] = threads
        if stats.pop("beam") != 5:
            raise RuntimeError("Unexpected beam.")
        # Only the parent compares the tokens. Neither tokens nor comparison digests enter the report.
        digest = hmac.new(key, json.dumps(words).encode(), hashlib.sha256).hexdigest()
        print(json.dumps([index, stats, digest, peak_mib()]), flush=True)


def invoke(*args, payload=None):
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), *args]
    child = subprocess.run(cmd, input=payload, capture_output=True, timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if child.returncode:
        raise RuntimeError("Offline worker failed, code " + str(child.returncode))
    return child.stdout


def main():
    out = HERE / "windows.jsonl"
    if out.exists():
        raise FileExistsError("Preserve the previous report.")
    # Keep Piper and recognition in separate processes to release native allocations.
    clips = json.loads(invoke("--generate"))
    if len(clips) != len(KINDS):
        raise RuntimeError("Incomplete inputs.")
    print("Generated all inputs in memory.", flush=True)
    with out.open("x", encoding="utf-8") as report:
        for first, order in BLOCKS:
            payload = json.dumps({"key": secrets.token_hex(32), "order": order,
                                  "clips": {i: clips[i] for i in (*order, WARMUP)}}).encode()
            raw = []
            for threads in [first, 10-first]:
                print("Starting worker", threads, "cases", len(order), flush=True)
                lines = invoke("--measure", str(threads), payload=payload).splitlines()
                meta, warm, *runs = map(json.loads, lines)
                if meta["threads"] != threads or warm[0] != WARMUP or [r[0] for r in runs] != list(order):
                    raise ValueError("Wrong measurement order.")
                meta.update(warmup=warm[1], peak_mib=max(r[3] for r in [warm] + runs))
                print(json.dumps({"worker": meta}), file=report, flush=True)
                print("Finished", threads, "warmup seconds", round(warm[1]["total_ns"]/1e9, 2), flush=True)
                raw.append(runs)
            for a, b in zip(*raw, strict=True):
                i = a[0]
                row = dict(case=i, kind=KINDS[i], first=first, same=hmac.compare_digest(a[2], b[2]),
                           runs=[a[1], b[1]])
                print(json.dumps(row), file=report, flush=True)
            print("Completed", len(order), "pairs", flush=True)


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    os.environ.pop("LYA_WHISPER_MODEL", None)
    if sys.argv[1:] == ["--generate"]:
        print(json.dumps([base64.b64encode(clip).decode("ascii") for clip in samples()]))
    elif sys.argv[1:] in (["--measure", "4"], ["--measure", "6"]):
        worker(int(sys.argv[2]))
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("Unknown experiment mode.")
