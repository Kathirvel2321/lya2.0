"""Offline shared-memory readiness checks with synthetic evidence."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from tools.shared_memory_readiness import PORTABLE_NOTE_CHECKS, main

CHECK_IDS = ("labels", "shelves", "signs")


class ChecklistValidatorTests(unittest.TestCase):
    def _run_with_bytes(
        self,
        raw: bytes,
        as_of: str = "2026-11-30",
        extra_args: list[str] | None = None,
        filename: str = "evidence_secret_token.json",
    ) -> tuple[int, str, str, str]:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, filename)
            with open(path, "wb") as handle:
                handle.write(raw)
            argv = [path, "--as-of", as_of]
            if extra_args:
                argv.extend(extra_args)
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
                code = main(argv, check_ids=CHECK_IDS)
            return code, stdout_buf.getvalue(), stderr_buf.getvalue(), path

    def _run_with_json(
        self,
        payload: object,
        as_of: str = "2026-11-30",
        extra_args: list[str] | None = None,
    ) -> tuple[int, str, str, str]:
        return self._run_with_bytes(
            json.dumps(payload).encode("utf-8"),
            as_of=as_of,
            extra_args=extra_args,
        )

    def test_complete_evidence_and_deterministic_ordering(self) -> None:
        payload = {
            "version": 1,
            "checks": {
                "signs": {"state": "verified", "observed_on": "2026-11-29"},
                "shelves": {"state": "verified", "observed_on": "2026-11-20"},
                "labels": {"state": "verified", "observed_on": "2026-11-30"},
            },
        }
        code, stdout, stderr, _ = self._run_with_json(payload)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        report = json.loads(stdout)
        expected = {
            "version": 1,
            "as_of": "2026-11-30",
            "max_age_days": 30,
            "status": "evidence_complete",
            "checks": [
                {"id": "labels", "status": "verified", "observed_on": "2026-11-30"},
                {"id": "shelves", "status": "verified", "observed_on": "2026-11-20"},
                {"id": "signs", "status": "verified", "observed_on": "2026-11-29"},
            ],
        }
        self.assertEqual(report, expected)
        self.assertEqual(stdout, json.dumps(expected, indent=2) + "\n")

    def test_exact_freshness_boundary(self) -> None:
        boundary_ok = {
            "version": 1,
            "checks": {
                "labels": {"state": "verified", "observed_on": "2026-10-31"},
                "shelves": {"state": "verified", "observed_on": "2026-11-30"},
                "signs": {"state": "verified", "observed_on": "2026-11-01"},
            },
        }
        code, stdout, stderr, _ = self._run_with_json(boundary_ok)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout)["status"], "evidence_complete")

        boundary_stale = {
            "version": 1,
            "checks": {
                "labels": {"state": "verified", "observed_on": "2026-10-30"},
                "shelves": {"state": "verified", "observed_on": "2026-11-30"},
                "signs": {"state": "verified", "observed_on": "2026-11-30"},
            },
        }
        code, stdout, stderr, _ = self._run_with_json(boundary_stale)
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        report = json.loads(stdout)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["checks"][0]["status"], "stale")

        zero_age_ok = {
            "version": 1,
            "checks": {
                "labels": {"state": "verified", "observed_on": "2026-11-30"},
                "shelves": {"state": "verified", "observed_on": "2026-11-30"},
                "signs": {"state": "verified", "observed_on": "2026-11-30"},
            },
        }
        code, stdout, _, _ = self._run_with_json(zero_age_ok, extra_args=["--max-age-days", "0"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["max_age_days"], 0)

        zero_age_stale = {
            "version": 1,
            "checks": {
                "labels": {"state": "verified", "observed_on": "2026-11-29"},
                "shelves": {"state": "verified", "observed_on": "2026-11-30"},
                "signs": {"state": "verified", "observed_on": "2026-11-30"},
            },
        }
        code, stdout, _, _ = self._run_with_json(zero_age_stale, extra_args=["--max-age-days", "0"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout)["checks"][0]["status"], "stale")

    def test_missing_entries(self) -> None:
        payload = {
            "version": 1,
            "checks": {
                "labels": {"state": "verified", "observed_on": "2026-11-30"},
            },
        }
        code, stdout, stderr, _ = self._run_with_json(payload)
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        report = json.loads(stdout)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(
            report["checks"],
            [
                {"id": "labels", "status": "verified", "observed_on": "2026-11-30"},
                {"id": "shelves", "status": "missing", "observed_on": None},
                {"id": "signs", "status": "missing", "observed_on": None},
            ],
        )

    def test_nonverified_states_do_not_become_stale(self) -> None:
        payload = {
            "version": 1,
            "checks": {
                "labels": {"state": "reported", "observed_on": "2026-01-01"},
                "shelves": {"state": "partial", "observed_on": "2026-01-01"},
                "signs": {"state": "blocked", "observed_on": "2026-01-01"},
            },
        }
        code, stdout, stderr, _ = self._run_with_json(payload)
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        report = json.loads(stdout)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(
            [item["status"] for item in report["checks"]],
            ["reported", "partial", "blocked"],
        )

    def test_bad_cli_ages_and_dates_without_raw_input(self) -> None:
        valid_payload = {"version": 1, "checks": {}}
        for bad_age in ("-1", "-42", "abc", "+5", "1.5", ""):
            code, stdout, stderr, path = self._run_with_json(
                valid_payload,
                extra_args=["--max-age-days", bad_age],
            )
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            if bad_age:
                self.assertNotIn(bad_age, stderr)

        for bad_as_of in ("2026-13-01", "2026-11-3", "20261130", "bad-date-token"):
            code, stdout, stderr, path = self._run_with_json(
                valid_payload,
                as_of=bad_as_of,
            )
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            self.assertNotIn(bad_as_of, stderr)

    def test_duplicate_json_keys_at_any_level(self) -> None:
        samples = [
            b'{"version": 1, "version": 1, "checks": {}}',
            (
                b'{"version": 1, "checks": {'
                b'"labels": {"state": "verified", "observed_on": "2026-11-30"},'
                b'"labels": {"state": "blocked", "observed_on": "2026-11-30"}'
                b"}}"
            ),
            (
                b'{"version": 1, "checks": {'
                b'"labels": {"state": "verified", "state": "blocked", "observed_on": "2026-11-30"}'
                b"}}"
            ),
        ]
        for raw in samples:
            code, stdout, stderr, path = self._run_with_bytes(raw)
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            self.assertNotIn("evidence_secret_token", stderr)
            self.assertNotIn("labels", stderr)

    def test_unknown_fields_and_unknown_ids(self) -> None:
        samples = [
            {"version": 1, "checks": {}, "unexpected_top_token": True},
            {"version": 1},
            {"checks": {}},
            {
                "version": 1,
                "checks": {
                    "unknown_catalog_id": {"state": "verified", "observed_on": "2026-11-30"},
                },
            },
            {
                "version": 1,
                "checks": {
                    "labels": {
                        "state": "verified",
                        "observed_on": "2026-11-30",
                        "unexpected_entry_note": "secret_note",
                    },
                },
            },
            {
                "version": 1,
                "checks": {
                    "labels": {"state": "verified"},
                },
            },
        ]
        for payload in samples:
            code, stdout, stderr, path = self._run_with_json(payload)
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            self.assertNotIn("unexpected_top_token", stderr)
            self.assertNotIn("unknown_catalog_id", stderr)
            self.assertNotIn("unexpected_entry_note", stderr)
            self.assertNotIn("secret_note", stderr)

    def test_size_limit_boundary(self) -> None:
        base = json.dumps(
            {
                "version": 1,
                "checks": {
                    "labels": {"state": "verified", "observed_on": "2026-11-30"},
                    "shelves": {"state": "verified", "observed_on": "2026-11-30"},
                    "signs": {"state": "verified", "observed_on": "2026-11-30"},
                },
            }
        ).encode("utf-8")
        exact_limit = base + b" " * (16384 - len(base))
        self.assertEqual(len(exact_limit), 16384)
        code, stdout, stderr, _ = self._run_with_bytes(exact_limit)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout)["status"], "evidence_complete")

        oversized = base + b" " * (16385 - len(base))
        self.assertEqual(len(oversized), 16385)
        code, stdout, stderr, path = self._run_with_bytes(oversized)
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr)
        self.assertNotIn(path, stderr)
        self.assertNotIn("16385", stderr)

    def test_malformed_utf8_malformed_json_nonstandard_constants_and_deep_nesting(self) -> None:
        samples = [
            b"",
            b"\xff\xfe\xfd",
            b"\xef\xbb\xbf" + b'{"version": 1, "checks": {}}',
            b"{bad_json_token",
            b'{"version": NaN, "checks": {}}',
            b'{"version": Infinity, "checks": {}}',
            b'{"version": -Infinity, "checks": {}}',
            b"[" * 8000 + b"]" * 8000,
        ]
        for raw in samples:
            code, stdout, stderr, path = self._run_with_bytes(raw)
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            self.assertNotIn("bad_json_token", stderr)
            self.assertNotIn("NaN", stderr)
            self.assertNotIn("Infinity", stderr)
            self.assertNotIn("RecursionError", stderr)

    def test_unexpected_types(self) -> None:
        samples: list[object] = [
            [],
            "not_an_object",
            {"version": True, "checks": {}},
            {"version": 1.0, "checks": {}},
            {"version": "1", "checks": {}},
            {"version": 2, "checks": {}},
            {"version": 1, "checks": []},
            {"version": 1, "checks": None},
            {"version": 1, "checks": {"labels": None}},
            {"version": 1, "checks": {"labels": ["verified", "2026-11-30"]}},
            {"version": 1, "checks": {"labels": {"state": 123, "observed_on": "2026-11-30"}}},
            {"version": 1, "checks": {"labels": {"state": "missing", "observed_on": "2026-11-30"}}},
            {"version": 1, "checks": {"labels": {"state": "stale", "observed_on": "2026-11-30"}}},
            {"version": 1, "checks": {"labels": {"state": "weird_state_token", "observed_on": "2026-11-30"}}},
            {"version": 1, "checks": {"labels": {"state": "verified", "observed_on": None}}},
            {"version": 1, "checks": {"labels": {"state": "verified", "observed_on": 20261130}}},
        ]
        for payload in samples:
            code, stdout, stderr, path = self._run_with_json(payload)
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            self.assertNotIn("weird_state_token", stderr)
            self.assertNotIn("not_an_object", stderr)

    def test_noncanonical_and_future_dates(self) -> None:
        bad_dates = [
            "2026-1-5",
            "20261130",
            "2026-11-30T00:00:00",
            " 2026-11-30",
            "2026-02-29",
            "2026-12-01",
        ]
        for bad_date in bad_dates:
            payload = {
                "version": 1,
                "checks": {
                    "labels": {"state": "verified", "observed_on": bad_date},
                },
            }
            code, stdout, stderr, path = self._run_with_json(payload, as_of="2026-11-30")
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertNotIn(path, stderr)
            self.assertNotIn(bad_date, stderr)

    def test_missing_file_diagnostics_do_not_reflect_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = os.path.join(tmpdir, "missing_secret_evidence.json")
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
                code = main([missing_path, "--as-of", "2026-11-30"], check_ids=CHECK_IDS)
        self.assertEqual(code, 2)
        self.assertEqual(stdout_buf.getvalue(), "")
        stderr = stderr_buf.getvalue()
        self.assertTrue(stderr)
        self.assertNotIn(missing_path, stderr)
        self.assertNotIn("missing_secret_evidence", stderr)

    def test_invalid_cli_options_and_oversized_age_without_file_access(self) -> None:
        dummy_path = "secret_evidence_path.json"
        oversized_age = "9" * 5000
        cases = (
            (
                [dummy_path, "--as-of", "2026-11-30", "--max-age-days", oversized_age],
                (oversized_age, "Exceeds the limit"),
            ),
            ([dummy_path, "--as-of", "2026-11-30", "--unknown-secret-flag"], ("unknown-secret-flag",)),
            ([dummy_path, "--as-of", "2026-11-30", "--max-age", "10"], ()),
            ([dummy_path, "--as-o", "2026-11-30"], ()),
        )
        for argv, forbidden_tokens in cases:
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with patch("tools.shared_memory_readiness._load_evidence") as mock_load:
                with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
                    code = main(argv, check_ids=CHECK_IDS)
            mock_load.assert_not_called()
            self.assertEqual(code, 2)
            self.assertEqual(stdout_buf.getvalue(), "")
            stderr = stderr_buf.getvalue()
            self.assertIn("usage:", stderr)
            self.assertTrue(stderr.endswith("shared_memory_readiness: error: invalid arguments\n"))
            self.assertNotIn(dummy_path, stderr)
            for token in forbidden_tokens:
                self.assertNotIn(token, stderr)


class PortableEvidenceTests(unittest.TestCase):
    def grade(self, ids, profile=True):
        checks = {name: {"state": "verified", "observed_on": "2026-12-13"} for name in ids}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "generated.json")
            with open(path, "w", encoding="utf-8") as out:
                json.dump({"version": 1, "checks": checks}, out)
            stdout, stderr = io.StringIO(), io.StringIO()
            args = [path, "--as-of", "2026-12-13"]
            if profile:
                args.extend(["--profile", "portable-notes"])
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(args)
            return code, json.loads(stdout.getvalue()) if stdout.getvalue() else None

    def test_synthetic_profile_covers_providers_and_recovery_without_oci(self):
        code, report = self.grade(PORTABLE_NOTE_CHECKS)
        self.assertEqual(code, 0)
        self.assertEqual(report["profile"], "portable-notes")
        self.assertFalse(any(name.startswith("oci_") for name in PORTABLE_NOTE_CHECKS))
        for name in ("telegram_no_charge_access", "notion_private_block_readback",
                     "laptop_off_recall", "independent_latest_state", "clean_host_restore"):
            code, report = self.grade(set(PORTABLE_NOTE_CHECKS) - {name})
            self.assertEqual(code, 1)
            self.assertEqual([c["id"] for c in report["checks"] if c["status"] == "missing"], [name])

    def test_profiles_reject_unrelated_placement_evidence(self):
        self.assertEqual(self.grade(["oci_host_placement"]), (2, None))
        self.assertEqual(self.grade(PORTABLE_NOTE_CHECKS, profile=False), (2, None))


if __name__ == "__main__":
    unittest.main()
