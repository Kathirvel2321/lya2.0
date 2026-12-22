"""Recompute aggregate metrics from the paired, transcript-free report."""
import json
from statistics import median
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import KINDS, REFS, TEXT, normalized

TIMES = ("total_ns", "encode_ns", "decode_ns", "other_ns")
NUMBERS = (*TIMES, "encode_calls", "decode_calls", "heard", "beam")


def require(condition):
    if not condition:
        raise ValueError("Unexpected or incomplete paired recognition data.")


def validate(rows):
    require(len(rows) == len(KINDS)+1)
    for i, row in enumerate(rows, -1):
        require(set(row) == {"case", "kind", "frames", "same", "runs"})
        require(type(row["case"]) is int and row["case"] == i)
        require(row["kind"] == ("warmup" if i == -1 else KINDS[i]))
        require(type(row["same"]) is bool and type(row["frames"]) is int and row["frames"] > 0)
        runs = row["runs"]
        require([s["beam"] for s in runs] == ([1, 5] if i % 2 else [5, 1]))
        ref = TEXT[1] if i == -1 else REFS[i]
        for s in runs:
            require(set(s) == {*NUMBERS, "match", "edits"})
            require(all(type(s[k]) is int and s[k] >= 0 for k in NUMBERS))
            require(s["total_ns"] == sum(s[k] for k in TIMES[1:]) > 0)
            for stage in ("encode", "decode"):
                require(bool(s[stage+"_ns"]) == bool(s[stage+"_calls"]))
            if ref is None:
                require(s["edits"] is None and s["match"] in ("rejected", "returned"))
                require(not s["heard"] or s["match"] == "returned")
                continue
            n = len(normalized(ref))
            require(s["encode_calls"] and s["decode_calls"])
            require(type(s["edits"]) is int and abs(n-s["heard"]) <= s["edits"] <= max(n,s["heard"]))
            require(s["match"] in ("exact", "alternate_spelling", "uncertain", "other"))
            require((s["match"] == "exact") == (s["edits"] == 0))
            require((s["match"] == "uncertain") == (s["heard"] == 0))
            if s["match"] == "alternate_spelling":
                require("color" in ref and s["edits"] == 1 and s["heard"] == n)
        if row["same"]:
            for key in ("heard", "edits"):
                require(runs[0][key] == runs[1][key])
        if all(s["match"] == "exact" for s in runs):
            require(row["same"])


def summary(rows):
    validate(rows)
    speech = [row for row in rows if row["kind"] in ("clean", "noisy")]
    exact = [row for row in speech if all(s["match"] == "exact" for s in row["runs"])]
    out = {"speech_pairs": len(speech), "reference_words": sum(len(normalized(r)) for r in REFS if r),
           "same_words": sum(r["same"] for r in speech), "paired_exact": len(exact)}

    def sample(r, beam):
        return next(s for s in r["runs"] if s["beam"] == beam)

    for beam in (5, 1):
        scored = [sample(r, beam) for r in speech]
        matched = [sample(r, beam) for r in exact]
        out[str(beam)] = dict(
            exact=sum(s["match"] == "exact" for s in scored),
            uncertain=sum(s["match"] == "uncertain" for s in scored),
            word_edits=sum(s["edits"] for s in scored),
            controls={r["kind"]: sample(r, beam)["match"] for r in rows if r["kind"] in
                      ("noise", "silence", "partial")},
            exact_median_ms={k[:-3]: round(median(s[k] for s in matched)/1e6, 2)
                             for k in TIMES} if matched else None,
            exact_encoder_share_pct=round(100 * sum(s["encode_ns"] for s in matched) /
                                          sum(s["total_ns"] for s in matched), 2) if matched else None)
    deltas = [sample(r, 5)["total_ns"] - sample(r, 1)["total_ns"] for r in exact]
    out["greedy_faster_count"] = sum(d > 0 for d in deltas)
    out["median_paired_saving_ms"] = round(median(deltas)/1e6, 2) if deltas else None
    return out


def read():
    return [json.loads(line) for line in (HERE/"windows.jsonl").read_text(encoding="utf-8").splitlines()]


if __name__ == "__main__":
    print(json.dumps(summary(read()), indent=2))
