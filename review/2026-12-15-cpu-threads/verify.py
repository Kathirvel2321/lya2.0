"""Rebuild the comparison only from a complete experiment in its original order."""
import json
import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paired_stats import summarize, validate_run
from benchmark import BLOCKS, KINDS, REFS, WARMUP
from compare import normalized


def check_counts(run, index):
    if REFS[index] is None:
        return
    length = len(normalized(REFS[index]))
    heard = run["heard"]
    if not abs(length - heard) <= run["edits"] <= max(length, heard):
        raise ValueError("Impossible edit distance")
    if run["match"] == "alternate_spelling" and (
            "color" not in REFS[index] or run["edits"] != 1 or length != heard):
        raise ValueError("Unexpected spelling variant")


def verify(records):
    plan = [i for _, indices in BLOCKS for i in indices]
    if sorted(plan) != list(range(len(KINDS))) or len(records) != len(plan) + 2 * len(BLOCKS):
        raise ValueError("Incomplete experiment")
    rows = []
    stream = iter(records)
    for first, indices in BLOCKS:
        for threads in (first, 10 - first):
            entry = next(stream)
            if not isinstance(entry, dict) or set(entry) != {"worker"}:
                raise ValueError("Missing worker")
            worker = entry["worker"]
            if not isinstance(worker, dict) or set(worker) != {
                    "threads", "init_ms", "load_ms", "peak_mib", "warmup"}:
                raise ValueError("Invalid worker record")
            if type(worker["threads"]) is not int or worker["threads"] != threads:
                raise ValueError("Worker out of order")
            for name in ("init_ms", "load_ms", "peak_mib"):
                n = worker[name]
                if type(n) not in (int, float) or not math.isfinite(n) or n <= 0:
                    raise ValueError("Invalid worker measurement")
            warm = validate_run(worker["warmup"], True)
            if warm["threads"] != threads:
                raise ValueError("Wrong warmup")
            check_counts(warm, WARMUP)
        for index in indices:
            row = next(stream)
            if not isinstance(row, dict) or (row.get("case"), row.get("kind"), row.get("first")) != (
                    index, KINDS[index], first):
                raise ValueError("Changed case order or type")
            rows.append(row)
    result = summarize(rows)
    for row in rows:
        for run in row["runs"]:
            check_counts(run, row["case"])
    return result


def read():
    return [json.loads(line) for line in (HERE / "windows.jsonl").read_text("utf-8").splitlines()]


class CaptureTests(unittest.TestCase):
    def test_metadata(self):
        for key, value in (("threads", 6), ("peak_mib", False), ("extra", 1)):
            records = read()
            records[0]["worker"][key] = value
            with self.assertRaises(ValueError):
                verify(records)

    def test_order(self):
        rows = read()
        with self.assertRaises(ValueError):
            verify(rows[:-1])
        rows[2], rows[3] = rows[3], rows[2]
        with self.assertRaises(ValueError):
            verify(rows)

    def test_reference_length(self):
        rows = read()
        for run in rows[2]["runs"]:
            run["heard"] = 1000
        with self.assertRaises(ValueError):
            verify(rows)

    def test_saved_summary(self):
        self.assertEqual(verify(read()), json.loads((HERE / "summary.json").read_text("utf-8")))


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        unittest.main(argv=sys.argv[:1])
    else:
        print(json.dumps(verify(read()), indent=2, allow_nan=False))
