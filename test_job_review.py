from __future__ import annotations

import contextlib
from dataclasses import FrozenInstanceError, dataclass, replace
import hashlib
import hmac
import json
import sqlite3
from typing import Any
import unittest

from cloud.job_review import Review, pending_review, reconcile


def _hex(ch: str) -> str:
    return ch * 64


@dataclass
class FakeJob:
    id: str
    _digest: str
    valid: bool = True

    def digest(self) -> str:
        return self._digest

    def validate(self) -> None:
        if not self.valid:
            raise ValueError("invalid job")


class FakeStore:
    def __init__(self, secret: bytes = b"ledger-secret") -> None:
        self.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.secret = secret
        self.in_db = False
        self.auth_calls: list[tuple[str, str, str, Any]] = []
        self.conn.executescript(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                digest TEXT NOT NULL,
                epoch INTEGER NOT NULL,
                enabled INTEGER NOT NULL
            );
            CREATE TABLE runs (
                id TEXT PRIMARY KEY,
                job TEXT NOT NULL,
                digest TEXT NOT NULL,
                epoch INTEGER NOT NULL,
                state TEXT NOT NULL,
                reason TEXT,
                report TEXT
            );
            CREATE TABLE actions (
                id TEXT PRIMARY KEY,
                run TEXT NOT NULL,
                payload TEXT NOT NULL,
                state TEXT NOT NULL,
                receipt TEXT
            );
            CREATE TABLE outbox (
                run TEXT NOT NULL,
                due REAL NOT NULL,
                state TEXT NOT NULL,
                receipt TEXT
            );
            """
        )

    @contextlib.contextmanager
    def db(self):
        if self.in_db:
            raise AssertionError("re-entrant db() call")
        self.in_db = True
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")
        finally:
            self.in_db = False

    def sign(self, operation: str, job: FakeJob) -> str:
        msg = f"{operation}:{job.id}:{job.digest()}".encode("utf-8")
        return hmac.new(self.secret, msg, hashlib.sha256).hexdigest()

    def authorize(self, operation: str, job: FakeJob, proof: Any) -> None:
        self.auth_calls.append((operation, job.id, job.digest(), proof))
        if not isinstance(proof, str) or not hmac.compare_digest(proof, self.sign(operation, job)):
            raise PermissionError("invalid proof")


class JobReviewTests(unittest.TestCase):
    def make_store(self):
        store = FakeStore()
        self.addCleanup(store.conn.close)
        return store

    def setUp(self) -> None:
        self.store = self.make_store()
        self.job_digest = _hex("a")
        self.job = FakeJob(id="daily-job", _digest=self.job_digest)
        self.run_id = _hex("b")
        self.act_sent = _hex("1")
        self.act_pending = _hex("2")
        self.payload_1 = _hex("3")
        self.payload_2 = _hex("4")
        self.old_receipt = _hex("5")
        self.new_receipt = _hex("6")
        self.report_id = _hex("7")

    def _seed_action_case(
        self,
        *,
        job_epoch: int = 2,
        job_enabled: int = 0,
        job_db_digest: str | None = None,
        run_epoch: int = 1,
        run_state: str = "needs_review",
        run_reason: str = "send_outcome_unknown",
    ) -> None:
        self.store.conn.execute(
            "INSERT INTO jobs(id, digest, epoch, enabled) VALUES (?, ?, ?, ?)",
            (self.job.id, job_db_digest or self.job_digest, job_epoch, job_enabled),
        )
        self.store.conn.execute(
            "INSERT INTO runs(id, job, digest, epoch, state, reason, report) VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (self.run_id, self.job.id, self.job_digest, run_epoch, run_state, run_reason),
        )
        self.store.conn.execute(
            "INSERT INTO actions(id, run, payload, state, receipt) VALUES (?, ?, ?, 'sent', ?)",
            (self.act_sent, self.run_id, self.payload_1, self.old_receipt),
        )
        self.store.conn.execute(
            "INSERT INTO actions(id, run, payload, state, receipt) VALUES (?, ?, ?, 'pending', NULL)",
            (self.act_pending, self.run_id, self.payload_2),
        )

    def _seed_notification_case(
        self,
        *,
        run_state: str = "completed",
        due: float = 1797206400.0,
        outbox_state: str = "requesting",
        outbox_receipt: str | None = None,
        report: str | None = None,
    ) -> None:
        self.store.conn.execute(
            "INSERT INTO jobs(id, digest, epoch, enabled) VALUES (?, ?, 1, 1)",
            (self.job.id, self.job_digest),
        )
        self.store.conn.execute(
            "INSERT INTO runs(id, job, digest, epoch, state, reason, report) VALUES (?, ?, ?, 1, ?, NULL, ?)",
            (self.run_id, self.job.id, self.job_digest, run_state, self.report_id if report is None else report),
        )
        self.store.conn.execute(
            "INSERT INTO outbox(run, due, state, receipt) VALUES (?, ?, ?, ?)",
            (self.run_id, due, outbox_state, outbox_receipt),
        )

    def test_pending_review_action_disabled_and_operation_digest(self) -> None:
        self._seed_action_case(job_epoch=2, job_enabled=0, run_epoch=1)
        review = pending_review(
            self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt
        )
        self.assertEqual(review.kind, "action")
        self.assertEqual(review.contract, self.job_digest)
        self.assertEqual(review.run, self.run_id)
        self.assertEqual(review.epoch, 1)
        self.assertEqual(review.target, self.act_pending)
        self.assertEqual(review.payload, self.payload_2)
        self.assertEqual(review.receipt, self.new_receipt)

        expected_json = json.dumps(
            {
                "kind": "action",
                "contract": self.job_digest,
                "run": self.run_id,
                "epoch": 1,
                "target": self.act_pending,
                "payload": self.payload_2,
                "receipt": self.new_receipt,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        self.assertEqual(
            review.operation(),
            "reconcile_" + hashlib.sha256(expected_json).hexdigest(),
        )
        with self.assertRaises(FrozenInstanceError):
            review.kind = "notification"  # type: ignore[misc]

    def test_reconcile_action_operator_recovery_replacement_no_db_across_callbacks(self) -> None:
        self._seed_action_case(
            job_epoch=3,
            job_enabled=1,
            job_db_digest=_hex("c"),
            run_epoch=1,
            run_reason="operator_recovery",
        )
        review = pending_review(
            self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt
        )
        proof = self.store.sign(review.operation(), self.job)
        seen_in_db: list[bool] = []

        orig_auth = self.store.authorize

        def wrapped_auth(op: str, job: FakeJob, prf: Any) -> None:
            seen_in_db.append(self.store.in_db)
            orig_auth(op, job, prf)

        self.store.authorize = wrapped_auth  # type: ignore[method-assign]

        def verify_cb(rev: Review) -> bool:
            seen_in_db.append(self.store.in_db)
            self.assertEqual(rev, review)
            return True

        reconcile(self.store, self.job, review, proof, verify_receipt=verify_cb)
        self.assertEqual(seen_in_db, [False, False])

        act = self.store.conn.execute(
            "SELECT state, receipt FROM actions WHERE id = ?", (self.act_pending,)
        ).fetchone()
        self.assertEqual(act["state"], "sent")
        self.assertEqual(act["receipt"], self.new_receipt)

        run_row = self.store.conn.execute(
            "SELECT state, reason FROM runs WHERE id = ?", (self.run_id,)
        ).fetchone()
        self.assertEqual(run_row["state"], "failed")
        self.assertEqual(run_row["reason"], "reconciled_no_replay")

        job_row = self.store.conn.execute(
            "SELECT epoch, enabled FROM jobs WHERE id = ?", (self.job.id,)
        ).fetchone()
        self.assertEqual((job_row["epoch"], job_row["enabled"]), (3, 1))

    def test_reconcile_notification_completed_and_partial(self) -> None:
        for idx, state in enumerate(("completed", "partial")):
            store = self.make_store()
            self.store = store
            self.run_id = _hex(str(idx + 8))
            due = 1797206400.25 + idx * 86400
            self._seed_notification_case(run_state=state, due=due)

            receipt = _hex("d" if idx == 0 else "e")
            review = pending_review(
                store, self.job, self.run_id, kind="notification", receipt=receipt
            )
            self.assertEqual(review.target, self.report_id)
            self.assertEqual(review.payload, hashlib.sha256(due.hex().encode("ascii")).hexdigest())

            proof = store.sign(review.operation(), self.job)
            reconcile(store, self.job, review, proof, verify_receipt=lambda _: True)

            outbox = store.conn.execute(
                "SELECT state, receipt FROM outbox WHERE run = ?", (self.run_id,)
            ).fetchone()
            self.assertEqual(outbox["state"], "requested")
            self.assertEqual(outbox["receipt"], receipt)

            run_row = store.conn.execute(
                "SELECT state, reason, report FROM runs WHERE id = ?", (self.run_id,)
            ).fetchone()
            self.assertEqual(run_row["state"], state)
            self.assertIsNone(run_row["reason"])
            self.assertEqual(run_row["report"], self.report_id)

    def test_rejects_reused_receipt(self) -> None:
        self._seed_action_case()
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.old_receipt)

        # Receipt already used in outbox cannot be reused for action.
        other_run = _hex("9")
        outbox_receipt = _hex("f")
        self.store.conn.execute(
            "INSERT INTO runs(id, job, digest, epoch, state, reason, report) VALUES (?, ?, ?, 1, 'completed', NULL, ?)",
            (other_run, self.job.id, self.job_digest, self.report_id),
        )
        self.store.conn.execute(
            "INSERT INTO outbox(run, due, state, receipt) VALUES (?, 1797206400.0, 'requested', ?)",
            (other_run, outbox_receipt),
        )
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=outbox_receipt)

        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)
        reused = replace(review, receipt=outbox_receipt)
        with self.assertRaises(ValueError):
            reconcile(
                self.store,
                self.job,
                reused,
                self.store.sign(reused.operation(), self.job),
                verify_receipt=lambda _: True,
            )

    def test_rejects_unfenced_or_invalid_action_preconditions(self) -> None:
        # Equal epoch even when disabled is not fenced.
        self._seed_action_case(job_epoch=1, job_enabled=0, run_epoch=1)
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)

        # Wrong reason.
        self.store = self.make_store()
        self._seed_action_case(run_reason="other_reason")
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)

        # Wrong run state.
        self.store = self.make_store()
        self._seed_action_case(run_state="failed")
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)

        # Two pending actions.
        self.store = self.make_store()
        self._seed_action_case()
        self.store.conn.execute("UPDATE actions SET state = 'pending' WHERE id = ?", (self.act_sent,))
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)

        # Other action sent without receipt.
        self.store = self.make_store()
        self._seed_action_case()
        self.store.conn.execute("UPDATE actions SET receipt = NULL WHERE id = ?", (self.act_sent,))
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)

    def test_rejects_invalid_notification_preconditions(self) -> None:
        self._seed_notification_case(run_state="needs_review")
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="notification", receipt=self.new_receipt)

        self.store = self.make_store()
        self._seed_notification_case(outbox_state="requested", outbox_receipt=self.old_receipt)
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="notification", receipt=self.new_receipt)

        self.store = self.make_store()
        self._seed_notification_case(report="")
        with self.assertRaises(ValueError):
            pending_review(self.store, self.job, self.run_id, kind="notification", receipt=self.new_receipt)

    def test_strict_inputs_and_job_matching(self) -> None:
        self._seed_action_case()
        with self.assertRaises(ValueError):
            pending_review(
                self.store,
                FakeJob(id="daily-job", _digest=self.job_digest, valid=False),
                self.run_id,
                kind="action",
                receipt=self.new_receipt,
            )
        with self.assertRaises(ValueError):
            pending_review(
                self.store,
                FakeJob(id="other-job", _digest=self.job_digest),
                self.run_id,
                kind="action",
                receipt=self.new_receipt,
            )
        with self.assertRaises(ValueError):
            pending_review(
                self.store,
                FakeJob(id="daily-job", _digest=_hex("f")),
                self.run_id,
                kind="action",
                receipt=self.new_receipt,
            )
        with self.assertRaises(ValueError):
            pending_review(
                self.store, self.job, self.run_id.upper(), kind="action", receipt=self.new_receipt
            )
        with self.assertRaises(ValueError):
            pending_review(
                self.store, self.job, self.run_id, kind="other", receipt=self.new_receipt
            )
        with self.assertRaises(ValueError):
            pending_review(
                self.store, self.job, self.run_id, kind="action", receipt="bad"
            )

        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)
        bad_epoch_review = replace(review, epoch=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            reconcile(
                self.store,
                self.job,
                bad_epoch_review,
                self.store.sign(bad_epoch_review.operation(), self.job),
                verify_receipt=lambda _: True,
            )

    def test_rejects_invalid_proof_and_non_literal_true_verify(self) -> None:
        self._seed_action_case()
        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)
        verify_called = False

        def verify_cb(_: Review) -> bool:
            nonlocal verify_called
            verify_called = True
            return True

        with self.assertRaises(PermissionError):
            reconcile(self.store, self.job, review, "wrong-proof", verify_receipt=verify_cb)
        self.assertFalse(verify_called)

        proof = self.store.sign(review.operation(), self.job)
        for bad_return in (False, None, 1, "True"):
            with self.assertRaises(ValueError):
                reconcile(self.store, self.job, review, proof, verify_receipt=lambda _: bad_return)  # type: ignore[arg-type,return-value]

        act = self.store.conn.execute(
            "SELECT state, receipt FROM actions WHERE id = ?", (self.act_pending,)
        ).fetchone()
        self.assertEqual(act["state"], "pending")
        self.assertIsNone(act["receipt"])

    def test_rejects_stale_subject_changed_during_callback(self) -> None:
        self._seed_action_case()
        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)
        proof = self.store.sign(review.operation(), self.job)

        def concurrent_mutation(_: Review) -> bool:
            self.store.conn.execute(
                "UPDATE actions SET state = 'sent', receipt = ? WHERE id = ?",
                (_hex("f"), self.act_pending),
            )
            return True

        with self.assertRaises(ValueError):
            reconcile(self.store, self.job, review, proof, verify_receipt=concurrent_mutation)

        run_row = self.store.conn.execute(
            "SELECT state, reason FROM runs WHERE id = ?", (self.run_id,)
        ).fetchone()
        self.assertEqual(run_row["state"], "needs_review")
        self.assertEqual(run_row["reason"], "send_outcome_unknown")

    def test_verifier_failure_does_not_expose_provider_details(self):
        self._seed_action_case()
        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)

        def unavailable(_):
            raise OSError("SYNTHETIC_PROVIDER_TEXT")

        with self.assertRaisesRegex(ValueError, "^receipt verification unavailable$"):
            reconcile(self.store, self.job, review, self.store.sign(review.operation(), self.job),
                      verify_receipt=unavailable)
        self.assertEqual(pending_review(self.store, self.job, self.run_id, kind="action",
                                        receipt=self.new_receipt), review)

    def test_audit_capacity_does_not_lose_pending_action(self):
        self._seed_action_case()
        db = self.store.conn
        db.execute("CREATE TABLE job_reconciliations(receipt TEXT PRIMARY KEY, run TEXT, operation TEXT)")
        db.executemany("INSERT INTO job_reconciliations VALUES(?,?,?)",
                       ((f"{i:064x}", self.run_id, "synthetic") for i in range(1024)))
        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)
        with self.assertRaisesRegex(ValueError, "maintenance"):
            reconcile(self.store, self.job, review, self.store.sign(review.operation(), self.job),
                      verify_receipt=lambda _: True)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM job_reconciliations").fetchone()[0], 1024)
        self.assertEqual(pending_review(self.store, self.job, self.run_id, kind="action",
                                        receipt=self.new_receipt), review)

    def test_rollback_if_run_update_fails(self) -> None:
        self._seed_action_case()
        self.store.conn.execute(
            """
            CREATE TRIGGER abort_run_update BEFORE UPDATE ON runs
            BEGIN
                SELECT RAISE(ABORT, 'simulated failure');
            END;
            """
        )
        review = pending_review(self.store, self.job, self.run_id, kind="action", receipt=self.new_receipt)
        proof = self.store.sign(review.operation(), self.job)
        with self.assertRaises(sqlite3.IntegrityError):
            reconcile(self.store, self.job, review, proof, verify_receipt=lambda _: True)

        self.assertEqual(pending_review(self.store, self.job, self.run_id, kind="action",
                                        receipt=self.new_receipt), review)

        act = self.store.conn.execute(
            "SELECT state, receipt FROM actions WHERE id = ?", (self.act_pending,)
        ).fetchone()
        self.assertEqual(act["state"], "pending")
        self.assertIsNone(act["receipt"])


if __name__ == "__main__":
    unittest.main()
