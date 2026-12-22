"""Offline paired 4-vs-6 CPU thread speech experiment summary statistics."""

from collections.abc import Iterable
from statistics import median
from typing import Any

SPEECH_KINDS = frozenset({"clean", "noisy"})
CONTROL_KINDS = frozenset({"silence", "noise", "partial"})
SPEECH_MATCHES = frozenset({"exact", "other", "alternate_spelling", "uncertain"})
CONTROL_MATCHES = frozenset({"returned", "rejected"})
CASE_KEYS = frozenset({"case", "kind", "first", "same", "runs"})
RUN_KEYS = frozenset(
    {
        "threads",
        "match",
        "edits",
        "heard",
        "cpu_ns",
        "total_ns",
        "encode_ns",
        "decode_ns",
        "other_ns",
        "encode_calls",
        "decode_calls",
    }
)
NONNEG_INT_FIELDS = (
    "heard",
    "cpu_ns",
    "total_ns",
    "encode_ns",
    "decode_ns",
    "other_ns",
    "encode_calls",
    "decode_calls",
)
NS_PER_MS = 1_000_000


def _is_int(value: object) -> bool:
    """Return True only for non-bool integers."""
    return isinstance(value, int) and not isinstance(value, bool)


def validate_run(run: object, is_speech: bool) -> dict[str, Any]:
    """Validate a single run dict and its match/edit/timing invariants."""
    if not isinstance(run, dict) or set(run.keys()) != RUN_KEYS:
        raise ValueError("run must be a dict with exact required fields")

    threads = run["threads"]
    if not _is_int(threads) or threads not in (4, 6):
        raise ValueError("run threads must be 4 or 6")

    for field in NONNEG_INT_FIELDS:
        val = run[field]
        if not _is_int(val) or val < 0:
            raise ValueError(f"{field} must be a nonnegative int")

    if run["total_ns"] == 0:
        raise ValueError("total_ns must be nonzero")
    if run["encode_ns"] + run["decode_ns"] + run["other_ns"] != run["total_ns"]:
        raise ValueError("encode_ns + decode_ns + other_ns must equal total_ns")

    match = run["match"]
    edits = run["edits"]
    if not isinstance(match, str):
        raise ValueError("match must be a string")

    if is_speech:
        if match not in SPEECH_MATCHES:
            raise ValueError(f"invalid speech match: {match!r}")
        if not _is_int(edits) or edits < 0:
            raise ValueError("speech edits must be a nonnegative int")
        if (match == "uncertain") != (run["heard"] == 0):
            raise ValueError("only empty speech can be uncertain")
        if match == "exact" and edits != 0:
            raise ValueError("exact match must have 0 edits")
        if match in ("other", "alternate_spelling", "uncertain") and edits == 0:
            raise ValueError(f"{match} match cannot have 0 edits")
    else:
        if match not in CONTROL_MATCHES:
            raise ValueError(f"invalid control match: {match!r}")
        if match == "rejected" and run["heard"]:
            raise ValueError("rejected control cannot have words")
        if edits is not None:
            raise ValueError("control edits must be None")

    return run


def _median_ms(values_ns: list[int]) -> float | None:
    """Return median in milliseconds, or None when empty."""
    if not values_ns:
        return None
    return float(median(values_ns)) / NS_PER_MS


def _summarize_first_split(
    pairs: list[tuple[int, dict[str, Any], dict[str, Any]]],
) -> dict[str, int | float | None]:
    """Summarize six-faster count and median saving_ms for one execution order."""
    if not pairs:
        return {
            "matched_count": 0,
            "six_faster_count": 0,
            "median_saving_ms": None,
        }
    savings_ns = [r4["total_ns"] - r6["total_ns"] for _, r4, r6 in pairs]
    return {
        "matched_count": len(pairs),
        "six_faster_count": sum(1 for saving in savings_ns if saving > 0),
        "median_saving_ms": float(median(savings_ns)) / NS_PER_MS,
    }


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Validate paired rows and return a JSON-serializable summary dict."""
    if isinstance(rows, (str, bytes, dict)):
        raise ValueError("rows must be an iterable of case dicts")

    seen_cases: set[int] = set()
    speech_counts = {"clean": 0, "noisy": 0}
    same_word_count = 0
    speech_by_threads: dict[int, dict[str, int]] = {
        4: {"strict_exact": 0, "uncertain": 0, "total_edits": 0},
        6: {"strict_exact": 0, "uncertain": 0, "total_edits": 0},
    }
    speech_orders: set[int] = set()
    controls: list[tuple[int, str, str, str]] = []
    matched_pairs: list[tuple[int, dict[str, Any], dict[str, Any]]] = []

    for row in rows:
        if not isinstance(row, dict) or set(row.keys()) != CASE_KEYS:
            raise ValueError("case row must be a dict with exact required fields")

        case = row["case"]
        if not _is_int(case):
            raise ValueError("case must be an int")
        if case in seen_cases:
            raise ValueError(f"duplicate case: {case}")
        seen_cases.add(case)

        kind = row["kind"]
        if not isinstance(kind, str) or (
            kind not in SPEECH_KINDS and kind not in CONTROL_KINDS
        ):
            raise ValueError(f"invalid kind: {kind!r}")
        is_speech = kind in SPEECH_KINDS

        first = row["first"]
        if not _is_int(first) or first not in (4, 6):
            raise ValueError("first must be 4 or 6")

        same = row["same"]
        if not isinstance(same, bool):
            raise ValueError("same must be a bool")

        runs = row["runs"]
        if not isinstance(runs, (list, tuple)) or len(runs) != 2:
            raise ValueError("runs must be a 2-element sequence")

        run_a = validate_run(runs[0], is_speech)
        run_b = validate_run(runs[1], is_speech)
        expected_order = (4, 6) if first == 4 else (6, 4)
        if (run_a["threads"], run_b["threads"]) != expected_order:
            raise ValueError("runs do not match declared first execution order")

        r4, r6 = (run_a, run_b) if first == 4 else (run_b, run_a)

        if same:
            if r4["heard"] != r6["heard"] or r4["edits"] != r6["edits"]:
                raise ValueError("same=True requires equal heard and edit counts")
            if r4["match"] != r6["match"]:
                raise ValueError("same words must receive the same label for these samples")
        elif not (r4["heard"] or r6["heard"]):
            raise ValueError("empty normalized results must match")

        if is_speech and r4["match"] == "exact" and r6["match"] == "exact" and not same:
            raise ValueError("two exact runs require same=True")

        if is_speech:
            speech_counts[kind] += 1
            speech_orders.add(first)
            if same:
                same_word_count += 1
            for thread_count, run in ((4, r4), (6, r6)):
                bucket = speech_by_threads[thread_count]
                if run["match"] == "exact":
                    bucket["strict_exact"] += 1
                elif run["match"] == "uncertain":
                    bucket["uncertain"] += 1
                bucket["total_edits"] += run["edits"]
            if r4["match"] == "exact" and r6["match"] == "exact":
                matched_pairs.append((first, r4, r6))
        else:
            controls.append((case, kind, r4["match"], r6["match"]))

    speech_total = speech_counts["clean"] + speech_counts["noisy"]
    if speech_total == 0:
        raise ValueError("at least one speech row is required")
    if speech_orders != {4, 6}:
        raise ValueError("both orders (4 and 6) must be represented in speech")

    all_savings_ns = [r4["total_ns"] - r6["total_ns"] for _, r4, r6 in matched_pairs]

    return {
        "speech": {
            "total": speech_total,
            "clean": speech_counts["clean"],
            "noisy": speech_counts["noisy"],
            "same_word_count": same_word_count,
            "by_threads": {
                "4": speech_by_threads[4],
                "6": speech_by_threads[6],
            },
        },
        "controls_by_case": {
            str(case): {"kind": kind, "4": m4, "6": m6}
            for case, kind, m4, m6 in sorted(controls, key=lambda item: item[0])
        },
        "speed": {
            "matched_exact_count": len(matched_pairs),
            "by_threads_ms": {
                thread_key: {
                    "total_ms": _median_ms([pair[idx]["total_ns"] for pair in matched_pairs]),
                    "encode_ms": _median_ms([pair[idx]["encode_ns"] for pair in matched_pairs]),
                    "decode_ms": _median_ms([pair[idx]["decode_ns"] for pair in matched_pairs]),
                    "cpu_ms": _median_ms([pair[idx]["cpu_ns"] for pair in matched_pairs]),
                }
                for idx, thread_key in ((1, "4"), (2, "6"))
            },
            "median_saving_ms": _median_ms(all_savings_ns),
            "six_faster_count": sum(1 for saving in all_savings_ns if saving > 0),
            "by_first": {
                "4": _summarize_first_split([p for p in matched_pairs if p[0] == 4]),
                "6": _summarize_first_split([p for p in matched_pairs if p[0] == 6]),
            },
        },
    }
