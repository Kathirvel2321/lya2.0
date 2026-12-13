"""Grade submitted shared-memory placement evidence without a live probe."""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from typing import Any, NoReturn, Sequence

READINESS_CHECKS = (
    "oci_free_budget",
    "oci_host_placement",
    "approved_data_scope",
    "backup_cost_and_destination",
    "independent_latest_state",
    "separate_key_custody",
)

PORTABLE_NOTE_CHECKS = (
    "synthetic_scope",
    "obsidian_local_readback",
    "notion_free_workspace",
    "notion_private_block_readback",
    "telegram_no_charge_access",
    "telegram_owner_binding",
    "provider_handoff",
    "laptop_off_recall",
    "backup_cost_and_destination",
    "independent_latest_state",
    "separate_key_custody",
    "clean_host_restore",
)

MAX_EVIDENCE_BYTES = 16384
DEFAULT_MAX_AGE_DAYS = 30
_MAX_AGE_DAYS = (datetime.date.max - datetime.date.min).days

_SUPPORTED_STATES = frozenset({"verified", "reported", "partial", "blocked"})
_TOP_LEVEL_KEYS = frozenset({"version", "checks"})
_ENTRY_KEYS = frozenset({"state", "observed_on"})
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NONNEG_INT_PATTERN = re.compile(r"[0-9]+")
_INVALID_INPUT_ERROR = "error: invalid evidence input"


class _SafeArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that prints usage and a fixed generic error."""

    def error(self, _message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: invalid arguments\n")


def _parse_canonical_date(raw: str) -> datetime.date:
    if not _DATE_PATTERN.fullmatch(raw):
        raise ValueError("invalid date format")
    return datetime.date.fromisoformat(raw)


def _argparse_date(raw: str) -> datetime.date:
    try:
        return _parse_canonical_date(raw)
    except ValueError:
        raise argparse.ArgumentTypeError("expected canonical YYYY-MM-DD date") from None


def _argparse_nonneg_int(raw: str) -> int:
    if _NONNEG_INT_PATTERN.fullmatch(raw):
        age = int(raw)
        if age <= _MAX_AGE_DAYS:
            return age
    raise argparse.ArgumentTypeError("expected an age within the supported calendar")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = value
    return obj


def _reject_constant(_value: str) -> NoReturn:
    raise ValueError("nonstandard JSON constant")


def _load_evidence(path: str) -> dict[str, Any]:
    with open(path, "rb") as handle:
        raw = handle.read(MAX_EVIDENCE_BYTES + 1)
    if len(raw) > MAX_EVIDENCE_BYTES:
        raise ValueError("input exceeds size limit")
    text = raw.decode("utf-8")
    payload = json.loads(
        text,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_constant,
    )
    if not isinstance(payload, dict):
        raise ValueError("top-level value must be an object")
    return payload


def _grade_evidence(
    payload: dict[str, Any],
    check_ids: tuple[str, ...],
    as_of: datetime.date,
    max_age_days: int,
) -> dict[str, Any]:
    if set(payload.keys()) != _TOP_LEVEL_KEYS:
        raise ValueError("unexpected top-level fields")

    version = payload["version"]
    if type(version) is not int or version != 1:
        raise ValueError("invalid version")

    checks = payload["checks"]
    if not isinstance(checks, dict):
        raise ValueError("checks must be an object")

    known_ids = set(check_ids)
    validated: dict[str, tuple[str, str, datetime.date]] = {}
    for check_id, entry in checks.items():
        if check_id not in known_ids:
            raise ValueError("unknown check id")
        if not isinstance(entry, dict) or set(entry.keys()) != _ENTRY_KEYS:
            raise ValueError("invalid check entry")

        state = entry["state"]
        observed_on_raw = entry["observed_on"]
        if not isinstance(state, str) or state not in _SUPPORTED_STATES:
            raise ValueError("invalid check state")
        if not isinstance(observed_on_raw, str):
            raise ValueError("observed_on must be a string")

        observed_date = _parse_canonical_date(observed_on_raw)
        if observed_date > as_of:
            raise ValueError("future observation")

        validated[check_id] = (state, observed_on_raw, observed_date)

    report_checks: list[dict[str, Any]] = []
    for check_id in check_ids:
        if check_id not in validated:
            report_checks.append(
                {
                    "id": check_id,
                    "status": "missing",
                    "observed_on": None,
                }
            )
            continue

        state, observed_on_raw, observed_date = validated[check_id]
        status = state
        if state == "verified" and (as_of - observed_date).days > max_age_days:
            status = "stale"
            all_verified_current = False

        report_checks.append(
            {
                "id": check_id,
                "status": status,
                "observed_on": observed_on_raw,
            }
        )

    complete = all(check["status"] == "verified" for check in report_checks)
    return {
        "version": 1,
        "as_of": as_of.isoformat(),
        "max_age_days": max_age_days,
        "status": "evidence_complete" if complete else "blocked",
        "checks": report_checks,
    }


def main(
    argv: Sequence[str] | None = None,
    *,
    check_ids: tuple[str, ...] = READINESS_CHECKS,
) -> int:
    """Validate and grade submitted checklist evidence from CLI arguments."""
    parser = _SafeArgumentParser(
        prog="shared_memory_readiness",
        description="Grade submitted shared-memory placement evidence offline.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--profile", choices=("portable-notes",),
        help="Assess the Oracle-free synthetic route. Omit to replay the legacy placement assessment.",
    )
    parser.add_argument(
        "evidence",
        metavar="EVIDENCE.json",
        help="Path to the submitted evidence JSON file.",
    )
    parser.add_argument(
        "--as-of",
        required=True,
        type=_argparse_date,
        metavar="YYYY-MM-DD",
        help="Reference date for evaluating evidence freshness.",
    )
    parser.add_argument(
        "--max-age-days",
        default=DEFAULT_MAX_AGE_DAYS,
        type=_argparse_nonneg_int,
        metavar="N",
        help="Maximum inclusive age in days for verified evidence (default: %(default)s).",
    )

    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 2

    try:
        payload = _load_evidence(args.evidence)
        if args.profile == "portable-notes":
            if check_ids != READINESS_CHECKS:
                raise ValueError("Cannot override the portable profile.")
            check_ids = PORTABLE_NOTE_CHECKS
        report = _grade_evidence(payload, check_ids, args.as_of, args.max_age_days)
        if args.profile:
            report["profile"] = args.profile
    except (OSError, ValueError, RecursionError):
        print(_INVALID_INPUT_ERROR, file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "evidence_complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
