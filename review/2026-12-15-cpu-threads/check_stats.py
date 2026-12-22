"""Unit tests for paired_stats.summarize."""

import json
import unittest
from typing import Any

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paired_stats import summarize


def _make_run(
    threads: int,
    *,
    match: str = "exact",
    edits: int | None = 0,
    heard: int = 1,
    encode_ns: int = 2_000_000,
    decode_ns: int = 5_000_000,
    other_ns: int = 3_000_000,
    total_ns: int | None = None,
    cpu_ns: int = 20_000_000,
    encode_calls: int = 1,
    decode_calls: int = 1,
) -> dict[str, Any]:
    computed_total = encode_ns + decode_ns + other_ns if total_ns is None else total_ns
    return {
        "threads": threads,
        "match": match,
        "edits": edits,
        "heard": heard,
        "cpu_ns": cpu_ns,
        "total_ns": computed_total,
        "encode_ns": encode_ns,
        "decode_ns": decode_ns,
        "other_ns": other_ns,
        "encode_calls": encode_calls,
        "decode_calls": decode_calls,
    }


def _make_case(
    case: int,
    *,
    kind: str = "clean",
    first: int = 4,
    same: bool = True,
    r4: dict[str, Any] | None = None,
    r6: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run4 = r4 or _make_run(4)
    run6 = r6 or _make_run(6)
    runs = [run4, run6] if first == 4 else [run6, run4]
    return {
        "case": case,
        "kind": kind,
        "first": first,
        "same": same,
        "runs": runs,
    }


def _valid_pair_rows() -> list[dict[str, Any]]:
    return [
        _make_case(1, kind="clean", first=4, same=True),
        _make_case(2, kind="noisy", first=6, same=True),
    ]


class TestPairedStats(unittest.TestCase):
    def test_summary_metrics_and_exclusions(self) -> None:
        rows = [
            _make_case(
                1,
                kind="clean",
                first=4,
                same=True,
                r4=_make_run(4, encode_ns=2_000_000, decode_ns=6_000_000, other_ns=2_000_000, cpu_ns=30_000_000),
                r6=_make_run(6, encode_ns=1_500_000, decode_ns=4_500_000, other_ns=2_000_000, cpu_ns=36_000_000),
            ),
            _make_case(
                2,
                kind="noisy",
                first=6,
                same=True,
                r4=_make_run(4, encode_ns=2_500_000, decode_ns=6_500_000, other_ns=3_000_000, cpu_ns=34_000_000),
                r6=_make_run(6, encode_ns=2_000_000, decode_ns=5_000_000, other_ns=3_000_000, cpu_ns=40_000_000),
            ),
            _make_case(
                3,
                kind="noisy",
                first=4,
                same=True,
                r4=_make_run(4, encode_ns=1_000_000, decode_ns=3_000_000, other_ns=2_000_000, cpu_ns=20_000_000),
                r6=_make_run(6, encode_ns=1_500_000, decode_ns=4_500_000, other_ns=1_000_000, cpu_ns=24_000_000),
            ),
            # Unmatched speech pair (alternate_spelling vs exact) excluded from speed
            _make_case(
                4,
                kind="clean",
                first=6,
                same=False,
                r4=_make_run(4, match="exact", edits=0, total_ns=999_000_000, encode_ns=990_000_000, decode_ns=5_000_000, other_ns=4_000_000),
                r6=_make_run(6, match="alternate_spelling", edits=1, total_ns=999_000_000, encode_ns=990_000_000, decode_ns=5_000_000, other_ns=4_000_000),
            ),
            # Unmatched speech pair (uncertain vs other) excluded from speed
            _make_case(
                5,
                kind="noisy",
                first=4,
                same=False,
                r4=_make_run(4, match="uncertain", edits=2, heard=0, total_ns=500_000_000, encode_ns=490_000_000, decode_ns=5_000_000, other_ns=5_000_000),
                r6=_make_run(6, match="other", edits=3, heard=2, total_ns=500_000_000, encode_ns=490_000_000, decode_ns=5_000_000, other_ns=5_000_000),
            ),
            # Controls excluded from speech counts and speed summaries
            _make_case(
                12,
                kind="noise",
                first=4,
                same=True,
                r4=_make_run(4, match="returned", edits=None, heard=1, encode_ns=600_000_000, decode_ns=60_000_000, other_ns=6_000_000),
                r6=_make_run(6, match="returned", edits=None, heard=1, encode_ns=600_000_000, decode_ns=60_000_000, other_ns=6_000_000),
            ),
            _make_case(
                10,
                kind="silence",
                first=4,
                same=True,
                r4=_make_run(4, match="rejected", edits=None, heard=0, encode_ns=800_000_000, decode_ns=80_000_000, other_ns=8_000_000),
                r6=_make_run(6, match="rejected", edits=None, heard=0, encode_ns=800_000_000, decode_ns=80_000_000, other_ns=8_000_000),
            ),
            _make_case(
                11,
                kind="partial",
                first=6,
                same=False,
                r4=_make_run(4, match="rejected", edits=None, heard=0, encode_ns=700_000_000, decode_ns=70_000_000, other_ns=7_000_000),
                r6=_make_run(6, match="returned", edits=None, heard=1, encode_ns=700_000_000, decode_ns=70_000_000, other_ns=7_000_000),
            ),
        ]

        summary = summarize(rows)
        self.assertEqual(json.loads(json.dumps(summary)), summary)

        self.assertEqual(
            summary["speech"],
            {
                "total": 5,
                "clean": 2,
                "noisy": 3,
                "same_word_count": 3,
                "by_threads": {
                    "4": {"strict_exact": 4, "uncertain": 1, "total_edits": 2},
                    "6": {"strict_exact": 3, "uncertain": 0, "total_edits": 4},
                },
            },
        )
        self.assertEqual(
            summary["controls_by_case"],
            {
                "10": {"kind": "silence", "4": "rejected", "6": "rejected"},
                "11": {"kind": "partial", "4": "rejected", "6": "returned"},
                "12": {"kind": "noise", "4": "returned", "6": "returned"},
            },
        )
        self.assertEqual(
            summary["speed"],
            {
                "matched_exact_count": 3,
                "by_threads_ms": {
                    "4": {"total_ms": 10.0, "encode_ms": 2.0, "decode_ms": 6.0, "cpu_ms": 30.0},
                    "6": {"total_ms": 8.0, "encode_ms": 1.5, "decode_ms": 4.5, "cpu_ms": 36.0},
                },
                "median_saving_ms": 2.0,
                "six_faster_count": 2,
                "by_first": {
                    "4": {"matched_count": 2, "six_faster_count": 1, "median_saving_ms": 0.5},
                    "6": {"matched_count": 1, "six_faster_count": 1, "median_saving_ms": 2.0},
                },
            },
        )

    def test_empty_exact_pairs_and_absent_order(self) -> None:
        no_exact = [
            _make_case(
                1,
                kind="clean",
                first=4,
                same=False,
                r4=_make_run(4, match="exact", edits=0),
                r6=_make_run(6, match="other", edits=1),
            ),
            _make_case(
                2,
                kind="noisy",
                first=6,
                same=True,
                r4=_make_run(4, match="other", edits=2),
                r6=_make_run(6, match="other", edits=2),
            ),
        ]
        res_empty = summarize(no_exact)
        self.assertEqual(res_empty["speed"]["matched_exact_count"], 0)
        self.assertEqual(res_empty["speed"]["six_faster_count"], 0)
        self.assertIsNone(res_empty["speed"]["median_saving_ms"])
        for t_key in ("4", "6"):
            self.assertEqual(
                res_empty["speed"]["by_threads_ms"][t_key],
                {"total_ms": None, "encode_ms": None, "decode_ms": None, "cpu_ms": None},
            )
            self.assertEqual(
                res_empty["speed"]["by_first"][t_key],
                {"matched_count": 0, "six_faster_count": 0, "median_saving_ms": None},
            )

        only_first_4_exact = [
            _make_case(
                1,
                kind="clean",
                first=4,
                same=True,
                r4=_make_run(4, encode_ns=2_000_000, decode_ns=5_000_000, other_ns=3_000_000),
                r6=_make_run(6, encode_ns=2_000_000, decode_ns=5_000_000, other_ns=3_000_000),
            ),
            _make_case(
                2,
                kind="clean",
                first=6,
                same=False,
                r4=_make_run(4, match="exact", edits=0),
                r6=_make_run(6, match="other", edits=1),
            ),
        ]
        res_partial_order = summarize(only_first_4_exact)
        self.assertEqual(res_partial_order["speed"]["six_faster_count"], 0)
        self.assertEqual(
            res_partial_order["speed"]["by_first"]["4"],
            {"matched_count": 1, "six_faster_count": 0, "median_saving_ms": 0.0},
        )
        self.assertEqual(
            res_partial_order["speed"]["by_first"]["6"],
            {"matched_count": 0, "six_faster_count": 0, "median_saving_ms": None},
        )

    def test_rejections(self) -> None:
        # Empty / missing speech / missing speech order
        with self.assertRaises(ValueError):
            summarize([])
        with self.assertRaises(ValueError):
            summarize(
                [
                    _make_case(1, kind="silence", first=4, same=True, r4=_make_run(4, match="rejected", edits=None, heard=0), r6=_make_run(6, match="rejected", edits=None, heard=0)),
                    _make_case(2, kind="noise", first=6, same=True, r4=_make_run(4, match="rejected", edits=None, heard=0), r6=_make_run(6, match="rejected", edits=None, heard=0)),
                ]
            )
        with self.assertRaises(ValueError):
            summarize(
                [
                    _make_case(1, kind="clean", first=4, same=True),
                    _make_case(2, kind="silence", first=6, same=True, r4=_make_run(4, match="rejected", edits=None, heard=0), r6=_make_run(6, match="rejected", edits=None, heard=0)),
                ]
            )

        # Duplicate case
        with self.assertRaises(ValueError):
            summarize([_make_case(1, first=4), _make_case(1, first=6)])

        # Invalid execution order or duplicate threads
        bad_order = _valid_pair_rows()
        bad_order[0]["runs"] = [_make_run(6), _make_run(4)]
        with self.assertRaises(ValueError):
            summarize(bad_order)

        same_threads = _valid_pair_rows()
        same_threads[0]["runs"] = [_make_run(4), _make_run(4)]
        with self.assertRaises(ValueError):
            summarize(same_threads)

        # Bool as int
        bool_case = _valid_pair_rows()
        bool_case[0]["case"] = True
        with self.assertRaises(ValueError):
            summarize(bool_case)

        bool_edits = _valid_pair_rows()
        bool_edits[0]["runs"][0]["edits"] = False
        with self.assertRaises(ValueError):
            summarize(bool_edits)

        # Unknown / missing fields
        extra_case_field = _valid_pair_rows()
        extra_case_field[0]["warmup"] = False
        with self.assertRaises(ValueError):
            summarize(extra_case_field)

        extra_run_field = _valid_pair_rows()
        extra_run_field[0]["runs"][0]["extra"] = 1
        with self.assertRaises(ValueError):
            summarize(extra_run_field)

        # Invalid match/edit combinations
        bad_combos = [
            ("clean", "uncertain", 1),
            ("clean", "exact", 1),
            ("clean", "other", 0),
            ("clean", "alternate_spelling", 0),
            ("clean", "exact", None),
            ("clean", "rejected", None),
            ("silence", "rejected", 0),
            ("silence", "exact", None),
        ]
        for kind, match, edits in bad_combos:
            with self.subTest(kind=kind, match=match, edits=edits):
                rows = _valid_pair_rows()
                rows.append(
                    _make_case(
                        99,
                        kind=kind,
                        first=4,
                        same=False,
                        r4=_make_run(4, match=match, edits=edits),
                        r6=_make_run(6, match="other" if kind == "clean" else "rejected", edits=1 if kind == "clean" else None),
                    )
                )
                with self.assertRaises(ValueError):
                    summarize(rows)

        # Timings do not sum or total_ns == 0
        bad_sum = _valid_pair_rows()
        bad_sum[0]["runs"][0] = _make_run(4, encode_ns=1, decode_ns=1, other_ns=1, total_ns=4)
        with self.assertRaises(ValueError):
            summarize(bad_sum)

        zero_total = _valid_pair_rows()
        zero_total[0]["runs"][0] = _make_run(4, encode_ns=0, decode_ns=0, other_ns=0, total_ns=0)
        with self.assertRaises(ValueError):
            summarize(zero_total)

        # Impossible same vs heard/edit counts and two exact with same=False
        bad_same_heard = _valid_pair_rows()
        bad_same_heard[0]["runs"] = [
            _make_run(4, match="other", edits=1, heard=1),
            _make_run(6, match="other", edits=1, heard=2),
        ]
        with self.assertRaises(ValueError):
            summarize(bad_same_heard)

        bad_same_edits = _valid_pair_rows()
        bad_same_edits[0]["runs"] = [
            _make_run(4, match="other", edits=1, heard=1),
            _make_run(6, match="other", edits=2, heard=1),
        ]
        with self.assertRaises(ValueError):
            summarize(bad_same_edits)

        two_exact_false = _valid_pair_rows()
        two_exact_false[0]["same"] = False
        with self.assertRaises(ValueError):
            summarize(two_exact_false)


if __name__ == "__main__":
    unittest.main()
