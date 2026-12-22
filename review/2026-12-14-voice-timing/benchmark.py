"""Run two fresh loopback services with the same RAM-only question waveforms."""
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from questions import CASES, make_inputs


def summarize(rows):
    valid = [r for r in rows if "failed" not in r]
    result = {"attempts": len(rows), "recognized": len(valid)}
    if valid:
        for metric in valid[0]:
            if metric in {"case", "mode", "match"}:
                continue
            values = sorted(r[metric] for r in valid)
            result[metric] = {"median": round(statistics.median(values), 3),
                              "p95": values[math.ceil(.95 * len(values)) - 1]}
    return result


def main(repeats):
    from importlib.metadata import version
    audio = make_inputs()
    runs = []
    for order in (0, 1):
        start = time.perf_counter_ns()
        worker = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(HERE / "local_turn.py"), str(order), str(repeats)],
            input=audio, stdout=subprocess.PIPE, check=True, timeout=600,
        )
        run = json.loads(worker.stdout)
        run["child_wall_ms"] = round((time.perf_counter_ns() - start) / 1e6, 3)
        runs.append(run)
        print("Finished local worker", order + 1, file=sys.stderr, flush=True)
    warm = [row for run in runs for row in run["warm"]]
    # Count every hearing attempt, including turns stopped before chat.
    hearing = summarize([{k: row[k] for k in ("asr_ms", "transcript_ms", "input_ms")} for row in warm])
    hearing.pop("recognized")
    hearing["matched"] = sum(r["word_errors"] == 0 for r in warm)
    hearing["word_errors"] = sum(r["word_errors"] for r in warm)
    hearing["reference_words"] = sum(r["reference_words"] for r in warm)
    by_mode = {mode: summarize([r for r in warm if r["mode"] == mode]) for mode in ("stream", "buffered")}
    grouped = {}
    for case in range(len(CASES)):
        grouped[case] = {mode: summarize([r for r in warm if r["case"] == case and r["mode"] == mode])
                         for mode in by_mode}
    rows = warm + [run["first"] for run in runs]
    dependencies = {name: version(name) for name in ("piper-tts", "onnxruntime", "faster-whisper", "scipy")}
    print(json.dumps({"mode": "generated_loopback_fixed_answers", "physical_device": False,
                      "chat_provider": False, "python": sys.version.split()[0], "dependencies": dependencies,
                      "runs": runs, "warm": by_mode, "all_warm_hearing": hearing, "by_case": grouped}, indent=2))
    return int(len(rows) != 2 * (1 + len(CASES) * 2 * repeats) or
               any("failed" in r or r["clipped_samples"] != 0 for r in rows))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--quick"]):
        raise SystemExit("Unknown benchmark option.")
    sys.exit(main(1 if sys.argv[1:] else 2))
