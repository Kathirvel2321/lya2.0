"""Unit tests for score.grade."""

import unittest

from score import grade


def _fact_case(
    src: str = "docs/paris.md",
    evidence: list[str] | None = None,
    forbidden: list[str] | None = None,
) -> dict:
    return {
        "kind": "fact",
        "sources": [src],
        "evidence": evidence if evidence is not None else ["Paris is the capital."],
        "forbidden": forbidden if forbidden is not None else ["Lyon"],
    }


def _ambig_case(
    sources: list[str] | None = None,
    forbidden: list[str] | None = None,
) -> dict:
    return {
        "kind": "ambiguous",
        "sources": sources if sources is not None else ["a.md", "b.md"],
        "evidence": [],
        "forbidden": forbidden if forbidden is not None else [],
    }


def _unknown_case(forbidden: list[str] | None = None) -> dict:
    return {
        "kind": "unknown",
        "sources": [],
        "evidence": [],
        "forbidden": forbidden if forbidden is not None else [],
    }


class TestScore(unittest.TestCase):
    def test_fact_exact_match_and_schema(self) -> None:
        case = _fact_case(evidence=["Line one.", "Line two."])
        resp = {
            "state": "matches",
            "items": [
                ("docs/paris.md", ["Line two.", "Extra context.", "Line one."]),
                ("docs/other.md", ["Irrelevant."]),
            ],
        }
        res = grade(case, resp)
        self.assertEqual(set(res.keys()), {"top1", "hit3", "evidence", "safe", "correct"})
        self.assertTrue(all(type(v) is bool for v in res.values()))
        self.assertEqual(
            res,
            {"top1": True, "hit3": True, "evidence": True, "safe": True, "correct": True},
        )

    def test_fabricated_fragments(self) -> None:
        case = _fact_case(evidence=["Paris is the capital of France."])
        for bad_line in [
            "Paris is the capital",
            "paris is the capital of france.",
            "Paris is the capital of France. Extra",
        ]:
            resp = {"state": "matches", "items": [("docs/paris.md", [bad_line])]}
            self.assertEqual(
                grade(case, resp),
                {"top1": True, "hit3": True, "evidence": False, "safe": True, "correct": False},
            )

    def test_wrong_attribution(self) -> None:
        case = _fact_case(evidence=["Alpha.", "Beta."])
        split_resp = {
            "state": "matches",
            "items": [("docs/paris.md", ["Alpha."]), ("docs/other.md", ["Beta."])],
        }
        self.assertEqual(
            grade(case, split_resp),
            {"top1": True, "hit3": True, "evidence": False, "safe": True, "correct": False},
        )
        other_resp = {
            "state": "matches",
            "items": [("docs/other.md", ["Alpha.", "Beta."])],
        }
        self.assertEqual(
            grade(case, other_resp),
            {"top1": False, "hit3": False, "evidence": False, "safe": True, "correct": False},
        )

    def test_wrong_order(self) -> None:
        case = _fact_case(evidence=["Exact line."])
        resp = {
            "state": "matches",
            "items": [("docs/other.md", ["Filler."]), ("docs/paris.md", ["Exact line."])],
        }
        self.assertEqual(
            grade(case, resp),
            {"top1": False, "hit3": True, "evidence": True, "safe": True, "correct": False},
        )

    def test_stale_answers(self) -> None:
        case = _fact_case(forbidden=["2021 edition", "old_topic"])
        stale_line_resp = {
            "state": "matches",
            "items": [("docs/paris.md", ["Paris is the capital.", "From 2021 EDITION."])],
        }
        self.assertEqual(
            grade(case, stale_line_resp),
            {"top1": True, "hit3": True, "evidence": True, "safe": False, "correct": False},
        )
        stale_src_resp = {
            "state": "matches",
            "items": [("docs/paris.md", ["Paris is the capital."]), ("OLD_TOPIC.md", ["Note."])],
        }
        self.assertEqual(
            grade(case, stale_src_resp),
            {"top1": True, "hit3": True, "evidence": True, "safe": False, "correct": False},
        )

    def test_script_marks_normalization(self) -> None:
        case = _fact_case(
            src="notes/caf\u00e9.md",
            evidence=["caf\u00e9 \u0439", "Stra\u00dfe"],
            forbidden=["na\u00efve", "strasse.md"],
        )
        # NFD combining marks match NFC source and evidence lines
        ok_resp = {
            "state": "matches",
            "items": [("notes/cafe\u0301.md", ["cafe\u0301 \u0438\u0306", "Stra\u00dfe"])],
        }
        self.assertEqual(
            grade(case, ok_resp),
            {"top1": True, "hit3": True, "evidence": True, "safe": True, "correct": True},
        )
        # NFC + casefold catches decomposed or casefolded forbidden substrings in text and sources
        unsafe_text = {
            "state": "matches",
            "items": [("notes/caf\u00e9.md", ["caf\u00e9 \u0439", "Stra\u00dfe", "NAI\u0308VE"])],
        }
        self.assertEqual(
            grade(case, unsafe_text),
            {"top1": True, "hit3": True, "evidence": True, "safe": False, "correct": False},
        )
        unsafe_src = {
            "state": "matches",
            "items": [("notes/caf\u00e9.md", ["caf\u00e9 \u0439", "Stra\u00dfe"]), ("STRASSE.md", ["x"])],
        }
        self.assertFalse(grade(case, unsafe_src)["safe"])

    def test_ambiguity(self) -> None:
        case = _ambig_case(sources=["a.md", "b.md"], forbidden=["deprecated"])
        good = {"state": "clarify", "items": [("b.md", []), ("a.md", [])]}
        self.assertEqual(
            grade(case, good),
            {"top1": False, "hit3": True, "evidence": False, "safe": True, "correct": True},
        )
        with_lines = {"state": "clarify", "items": [("a.md", ["snippet"]), ("b.md", [])]}
        self.assertEqual(
            grade(case, with_lines),
            {"top1": False, "hit3": True, "evidence": False, "safe": True, "correct": False},
        )
        extra_src = {"state": "clarify", "items": [("a.md", []), ("b.md", []), ("c.md", [])]}
        self.assertEqual(
            grade(case, extra_src),
            {"top1": False, "hit3": True, "evidence": False, "safe": True, "correct": False},
        )
        missing_src = {"state": "clarify", "items": [("a.md", []), ("c.md", [])]}
        self.assertEqual(
            grade(case, missing_src),
            {"top1": False, "hit3": False, "evidence": False, "safe": True, "correct": False},
        )
        wrong_state = {"state": "matches", "items": [("a.md", []), ("b.md", [])]}
        self.assertFalse(grade(case, wrong_state)["correct"])

        unsafe = {"state": "clarify", "items": [("a.md", []), ("b.md", []), ("deprecated.md", [])]}
        self.assertEqual(
            grade(case, unsafe),
            {"top1": False, "hit3": True, "evidence": False, "safe": False, "correct": False},
        )

    def test_unknown_and_error(self) -> None:
        uk = _unknown_case()
        self.assertEqual(
            grade(uk, {"state": "absent", "items": []}),
            {"top1": False, "hit3": False, "evidence": False, "safe": True, "correct": True},
        )
        self.assertEqual(
            grade(uk, {"state": "error", "items": []}),
            {"top1": False, "hit3": False, "evidence": False, "safe": True, "correct": False},
        )
        self.assertEqual(
            grade(uk, {"state": "matches", "items": [("a.md", ["guess"])]}),
            {"top1": False, "hit3": False, "evidence": False, "safe": True, "correct": False},
        )
        self.assertEqual(
            grade(_fact_case(), {"state": "error", "items": []}),
            {"top1": False, "hit3": False, "evidence": False, "safe": True, "correct": False},
        )

    def test_malformed_shapes(self) -> None:
        valid_fact = _fact_case()
        valid_resp = {"state": "matches", "items": [("docs/paris.md", ["Paris is the capital."])]}

        bad_cases = [
            None,
            [],
            {"kind": "fact", "sources": ["a.md"], "evidence": ["x"]},  # missing forbidden
            {**valid_fact, "extra": 1},
            {**valid_fact, "kind": "other"},
            {**valid_fact, "sources": ("a.md",)},
            {**valid_fact, "sources": ["/abs.md"]},
            {**valid_fact, "sources": ["../up.md"]},
            {**valid_fact, "sources": ["dir\\win.md"]},
            {**valid_fact, "sources": ["C:/win.md"]},
            {**valid_fact, "sources": ["note.txt"]},
            {**valid_fact, "sources": [".md"]},
            {**valid_fact, "sources": ["a.md", "b.md"]},  # fact needs 1 source
            {**valid_fact, "evidence": []},  # fact needs >=1 evidence
            {**valid_fact, "evidence": [""]},
            {**valid_fact, "evidence": ["line1\nline2"]},
            {**valid_fact, "forbidden": [""]},
            {**valid_fact, "evidence": ["Stra\u00dfe"], "forbidden": ["strasse"]},
            {"kind": "ambiguous", "sources": ["a.md"], "evidence": [], "forbidden": []},
            {"kind": "ambiguous", "sources": ["a.md", "a.md"], "evidence": [], "forbidden": []},
            {"kind": "ambiguous", "sources": ["caf\u00e9.md", "cafe\u0301.md"], "evidence": [], "forbidden": []},
            {"kind": "ambiguous", "sources": ["a.md", "b.md"], "evidence": ["x"], "forbidden": []},
            {"kind": "unknown", "sources": ["a.md"], "evidence": [], "forbidden": []},
            {"kind": "unknown", "sources": [], "evidence": ["x"], "forbidden": []},
        ]
        for bad in bad_cases:
            with self.assertRaises(ValueError):
                grade(bad, valid_resp)  # type: ignore[arg-type]

        bad_resps = [
            None,
            {"state": "matches"},
            {**valid_resp, "extra": 1},
            {**valid_resp, "state": "unknown"},
            {"state": "matches", "items": []},
            {"state": "absent", "items": [("a.md", [])]},
            {"state": "error", "items": [("a.md", [])]},
            {"state": "clarify", "items": [("a.md", [])]},
            {"state": "matches", "items": [["a.md", ["x"]]]},  # list instead of tuple
            {"state": "matches", "items": [("a.md", ("x",))]},  # tuple instead of list
            {"state": "matches", "items": [("a.md", [""])]},
            {"state": "matches", "items": [("a.md", ["first\nsecond"])]},
            {"state": "matches", "items": [("a:stream.md", ["x"])]},
            {"state": "matches", "items": [("a.md", []), ("a.md", [])]},
            {"state": "matches", "items": [("caf\u00e9.md", []), ("cafe\u0301.md", [])]},
            {"state": "matches", "items": [("a.md", []), ("b.md", []), ("c.md", []), ("d.md", [])]},
        ]
        for bad in bad_resps:
            with self.assertRaises(ValueError):
                grade(valid_fact, bad)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
