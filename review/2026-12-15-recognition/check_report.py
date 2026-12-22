"""Reject incomplete timings and avoid counting changed or missing words as faster."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import read, summary


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.rows = read()

    def test_missing_controls_and_warmup(self):
        for rows in (self.rows[:-1], self.rows[1:]):
            with self.assertRaises(ValueError):
                summary(rows)

    def test_rejects_impossible_accounting(self):
        self.rows[1]["runs"][0]["total_ns"] += 1
        with self.assertRaises(ValueError):
            summary(self.rows)

    def test_rejects_duplicate_beam(self):
        self.rows[1]["runs"][0]["beam"] = 1
        with self.assertRaises(ValueError):
            summary(self.rows)

    def test_uncertain_does_not_contribute_to_matched_timing(self):
        before = summary(self.rows)
        row = next(r for r in self.rows if r["kind"] == "clean" and
                   all(s["match"] == "exact" for s in r["runs"]))
        row["same"] = False
        s = row["runs"][0]
        s.update(match="uncertain", edits=s["heard"], heard=0)
        after = summary(self.rows)
        self.assertEqual(after["paired_exact"], before["paired_exact"] - 1)
        self.assertEqual(after["speech_pairs"], before["speech_pairs"])

    def test_rejects_unexpected_text_fields(self):
        self.rows[-1]["runs"][1]["text"] = "fixture"
        with self.assertRaises(ValueError):
            summary(self.rows)


if __name__ == "__main__":
    unittest.main()
