"""Explicitly reconcile a proven provider receipt without executing or retrying a job."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
from typing import Any, Callable

from cloud.job_policy import OPAQUE

_KINDS = frozenset(("action", "recorded_action", "notification"))
_ACTION_REASONS = frozenset(("send_outcome_unknown", "operator_recovery"))
_NOTIFICATION_STATES = frozenset(("completed", "partial"))


def _is_hex64(value: Any) -> bool:
    return type(value) is str and OPAQUE.fullmatch(value) is not None


def _require_hex64(value: Any, name: str) -> str:
    if not _is_hex64(value):
        raise ValueError(f"{name} must be 64 lowercase hex characters")
    return value


def _require_epoch(value: Any, name: str = "epoch") -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _validate_job(job: Any) -> tuple[str, str]:
    job.validate()
    return job.id, _require_hex64(job.digest(), "job.digest()")


def _due_payload(due: Any) -> str:
    # The outbox stores Unix seconds as SQLite REAL, including fractional reminders.
    if type(due) not in (int, float) or not math.isfinite(due) or due < 0:
        raise ValueError("invalid notification time")
    return hashlib.sha256(float(due).hex().encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class Review:
    """Immutable receipt reconciliation proposal."""

    kind: str
    contract: str
    run: str
    epoch: int
    target: str
    payload: str
    receipt: str

    def operation(self) -> str:
        """Return deterministic operation digest binding all review fields."""
        canonical = json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()
        return "reconcile_" + hashlib.sha256(canonical).hexdigest()


def _validate_review(review: Any, job_digest: str) -> Review:
    if type(review) is not Review:
        raise ValueError("review must be a Review")
    if type(review.kind) is not str or review.kind not in _KINDS:
        raise ValueError("unknown review kind")
    _require_hex64(review.contract, "review.contract")
    if review.contract != job_digest:
        raise ValueError("review.contract does not match job.digest()")
    _require_hex64(review.run, "review.run")
    _require_epoch(review.epoch, "review.epoch")
    _require_hex64(review.target, "review.target")
    _require_hex64(review.payload, "review.payload")
    _require_hex64(review.receipt, "review.receipt")
    return review


def _resolve_subject(
    conn: Any,
    job_id: str,
    job_digest: str,
    run_id: str,
    kind: str,
    receipt: str,
) -> tuple[int, str, str, Any]:
    # A later reminder can replace the outbox row. Retain the previous
    # reconciliation reference so it cannot satisfy another pending request.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='job_reconciliations'").fetchone():
        if conn.execute("SELECT 1 FROM job_reconciliations WHERE receipt=?", (receipt,)).fetchone():
            raise ValueError("receipt already reconciled")
    known = conn.execute("SELECT run FROM actions WHERE receipt = ? LIMIT 2", (receipt,)).fetchall()
    if kind == "recorded_action":
        if len(known) != 1 or known[0]["run"] != run_id:
            raise ValueError("a unique existing receipt on this run is required")
    elif known:
        raise ValueError("receipt already used")
    if conn.execute(
        "SELECT 1 FROM outbox WHERE receipt = ? LIMIT 1", (receipt,)
    ).fetchone() is not None:
        raise ValueError("receipt already used")

    run_row = conn.execute(
        "SELECT id, job, digest, epoch, state, reason, report FROM runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    if run_row is None:
        raise ValueError("run not found")
    if run_row["job"] != job_id or run_row["digest"] != job_digest:
        raise ValueError("run does not match job and digest")
    run_epoch = _require_epoch(run_row["epoch"], "runs.epoch")

    if kind in ("action", "recorded_action"):
        if run_row["state"] != "needs_review" or run_row["reason"] not in _ACTION_REASONS:
            raise ValueError("run not eligible for action reconciliation")
        job_row = conn.execute(
            "SELECT epoch, digest, enabled FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if job_row is None:
            raise ValueError("job not found")
        job_epoch = _require_epoch(job_row["epoch"], "jobs.epoch")
        if job_epoch <= run_epoch or (job_row["enabled"] and job_row["digest"] == job_digest):
            raise ValueError("original grant is not fenced")

        action_rows = conn.execute(
            "SELECT id, payload, state, receipt FROM actions WHERE run = ?",
            (run_id,),
        ).fetchall()
        if kind == "recorded_action":
            # A worker may exit after recording a receipt but before its report.
            # Never resolve a payload conflict or replace any stored evidence.
            if run_row["reason"] != "operator_recovery" or any(
                row["state"] != "sent" or not _is_hex64(row["receipt"]) for row in action_rows
            ):
                raise ValueError("all recovered actions need existing receipts")
            row = next(row for row in action_rows if row["receipt"] == receipt)
            return (run_epoch, _require_hex64(row["id"], "actions.id"),
                    _require_hex64(row["payload"], "actions.payload"), None)
        pending = [row for row in action_rows if row["state"] == "pending"]
        if len(pending) != 1:
            raise ValueError("expected exactly one pending action")
        target_action = pending[0]
        if target_action["receipt"] is not None:
            raise ValueError("pending action already has a receipt")
        for row in action_rows:
            if row is not target_action:
                if row["state"] != "sent" or not _is_hex64(row["receipt"]):
                    raise ValueError("other actions must be sent with valid receipt")

        target = _require_hex64(target_action["id"], "actions.id")
        payload = _require_hex64(target_action["payload"], "actions.payload")
        return run_epoch, target, payload, None

    if run_row["state"] not in _NOTIFICATION_STATES:
        raise ValueError("run not eligible for notification reconciliation")
    target = _require_hex64(run_row["report"], "runs.report")
    outbox_rows = conn.execute(
        "SELECT due, state, receipt FROM outbox WHERE run = ?",
        (run_id,),
    ).fetchall()
    if len(outbox_rows) != 1:
        raise ValueError("expected exactly one outbox entry")
    outbox_row = outbox_rows[0]
    if outbox_row["state"] != "requesting" or outbox_row["receipt"] is not None:
        raise ValueError("outbox entry not eligible for notification reconciliation")
    due = outbox_row["due"]
    return run_epoch, target, _due_payload(due), due


def pending_review(store: Any, job: Any, run: str, *, kind: str, receipt: str) -> Review:
    """Build an immutable Review for a pending action or notification reconciliation."""
    if store is None:
        raise ValueError("store is required")
    job_id, job_digest = _validate_job(job)
    run_id = _require_hex64(run, "run")
    if type(kind) is not str or kind not in _KINDS:
        raise ValueError("unknown review kind")
    receipt_id = _require_hex64(receipt, "receipt")

    with store.db() as conn:
        epoch, target, payload, _ = _resolve_subject(
            conn, job_id, job_digest, run_id, kind, receipt_id
        )

    return Review(
        kind=kind,
        contract=job_digest,
        run=run_id,
        epoch=epoch,
        target=target,
        payload=payload,
        receipt=receipt_id,
    )


def reconcile(
    store: Any,
    job: Any,
    review: Review,
    proof: Any,
    *,
    verify_receipt: Callable[[Review], bool],
) -> None:
    """Verify, authorize, and atomically record receipt reconciliation."""
    if store is None:
        raise ValueError("store is required")
    job_id, job_digest = _validate_job(job)
    _validate_review(review, job_digest)
    if not callable(verify_receipt):
        raise ValueError("verify_receipt must be callable")

    with store.db() as conn:
        epoch, target, payload, _ = _resolve_subject(
            conn, job_id, job_digest, review.run, review.kind, review.receipt
        )
        if (epoch, target, payload) != (review.epoch, review.target, review.payload):
            raise ValueError("review does not match database subject")

    store.authorize(review.operation(), job, proof)
    try:
        verified = verify_receipt(review)
    except Exception:
        raise ValueError("receipt verification unavailable") from None
    if verified is not True:
        raise ValueError("receipt verification failed")

    with store.db() as conn:
        epoch, target, payload, due = _resolve_subject(
            conn, job_id, job_digest, review.run, review.kind, review.receipt
        )
        if (epoch, target, payload) != (review.epoch, review.target, review.payload):
            raise ValueError("review does not match database subject")

        # Only an explicitly approved reconciliation creates this bounded audit.
        # Keep opaque references only. A full ledger stops the transaction.
        conn.execute("CREATE TABLE IF NOT EXISTS job_reconciliations("
                     "receipt TEXT PRIMARY KEY, run TEXT NOT NULL, operation TEXT NOT NULL) WITHOUT ROWID")
        if conn.execute("SELECT COUNT(*) FROM job_reconciliations").fetchone()[0] >= 1024:
            raise ValueError("receipt review history requires maintenance")
        conn.execute("INSERT INTO job_reconciliations(receipt,run,operation) VALUES(?,?,?)",
                     (review.receipt, review.run, review.operation()))
        if review.kind == "action":
            cur = conn.execute(
                "UPDATE actions SET state = 'sent', receipt = ? "
                "WHERE id = ? AND run = ? AND state = 'pending' AND receipt IS NULL",
                (review.receipt, review.target, review.run),
            )
            if cur.rowcount != 1:
                raise ValueError("failed to update action")
        if review.kind in ("action", "recorded_action"):
            cur = conn.execute(
                "UPDATE runs SET state = 'failed', reason = 'reconciled_no_replay' "
                "WHERE id = ? AND job = ? AND digest = ? AND epoch = ? AND state = 'needs_review'",
                (review.run, job_id, job_digest, review.epoch),
            )
            if cur.rowcount != 1:
                raise ValueError("failed to update run")
        else:
            cur = conn.execute(
                "UPDATE outbox SET state = 'requested', receipt = ? "
                "WHERE run = ? AND due = ? AND state = 'requesting' AND receipt IS NULL",
                (review.receipt, review.run, due),
            )
            if cur.rowcount != 1:
                raise ValueError("failed to update outbox")
