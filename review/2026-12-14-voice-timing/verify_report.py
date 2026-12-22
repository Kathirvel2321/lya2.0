"""Check the saved synthetic Windows run independently of the benchmark's summarizer."""
import json
import math
from pathlib import Path
import statistics


HERE = Path(__file__).resolve().parent
MODES = ("stream", "buffered")


def require(condition):
    if not condition:
        raise ValueError("Inconsistent speech benchmark evidence.")


def summary(rows, stats, *, hearing=False):
    require(len(rows) == stats["attempts"])
    usable = rows if hearing else [row for row in rows if "failed" not in row]
    if not hearing:
        require(stats["recognized"] == len(usable))
    fields = {"input_ms", "asr_ms", "transcript_ms"}
    if not hearing and usable:
        fields |= set(usable[0]) - {"case", "mode", "match"}
    if usable:
        for field in fields:
            values = sorted(r[field] for r in usable)
            require(all(math.isfinite(v) and v >= 0 for v in values))
            require(stats[field] == {
                "median": round(statistics.median(values), 3),
                "p95": values[math.ceil(.95 * len(values)) - 1],
            })


def turn(row):
    require(row["transcript_ms"] >= row["asr_ms"] > 0)
    require(row["reference_words"] == (6, 7, 7)[row["case"]])
    require(row["match"] in {"exact", "alternate_spelling", "other", "uncertain"})
    require((row["match"] == "exact") == (row["word_errors"] == 0))
    require(("failed" in row) == (row["word_errors"] > 0))
    if "failed" in row:
        require(row["failed"] in {"uncertain", "unrecognized"})
        require("first_audio_ms" not in row and "turn_to_audio_ms" not in row)
        return
    require(row["text_ms"] <= row["first_audio_ms"] <= row["last_audio_ms"] <= row["total_ms"])
    require(row["turn_to_eof_ms"] >= row["turn_to_audio_ms"])
    require(row["turn_to_audio_ms"] + .002 >= row["first_audio_ms"] + row["transcript_ms"])
    require(abs(row["audio_ms"] - row["pcm_bytes"] / 44.1) < .001)
    end = row["first_audio_ms"] + row["audio_ms"] + row["stall_ms"]
    require(abs(row["simulated_end_ms"] - end) < .001)
    require(row["clips"] == (1 if row["mode"] == "buffered" else row["case"] + 1))


def verify(data):
    require(data["mode"] == "generated_loopback_fixed_answers")
    require(data["physical_device"] is False and data["chat_provider"] is False)
    require(len(data["runs"]) == 2)
    warm = []
    for order, run in enumerate(data["runs"]):
        require(len(run["warm"]) == 12)
        require(run["first"]["case"] == 1 and run["first"]["mode"] == MODES[order])
        turn(run["first"])
        for i, row in enumerate(run["warm"]):
            require(row["case"] == (i // 2) % 3)
            require(row["mode"] == MODES[(order + i // 6 + row["case"] + i % 2) % 2])
            turn(row)
            warm.append(row)
    hearing = data["all_warm_hearing"]
    summary(warm, hearing, hearing=True)
    require(hearing["matched"] == sum("failed" not in r for r in warm))
    for key in ("reference_words", "word_errors"):
        require(hearing[key] == sum(r[key] for r in warm))
    for mode in MODES:
        rows = [r for r in warm if r["mode"] == mode]
        summary(rows, data["warm"][mode])
        for case in range(3):
            subset = [r for r in rows if r["case"] == case]
            summary(subset, data["by_case"][str(case)][mode])


if __name__ == "__main__":
    report = json.loads((HERE / "windows-2026-12-15.json").read_text(encoding="utf-8-sig"))
    verify(report)
    print("Verified ordering, word counts, audio lengths and timing summaries for 26 turns.")
