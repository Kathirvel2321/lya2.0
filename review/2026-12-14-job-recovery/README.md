# Reviewing interrupted jobs on Windows

The [review module](../../cloud/job_review.py) lets a trusted controller record a confirmed provider outcome after a worker stops. The module cannot send a message, notify a phone, resume a job, publish a report or grant access. It has no automatic entry point. The [existing runner](../../cloud/job_runner.py), [control store](../../cloud/job_store.py) and desktop drafts keep their current behavior.

## What to do after an interruption

Use this interface only with an existing trusted job store, the original reviewed job and independently protected receipt evidence. The trial uses temporary files and synthetic desktop contracts. No real connector, key or approval verifier has been qualified.

1. Stop and confirm the old worker has exited. Inspect the original run and its provider record. A missing acknowledgement alone cannot distinguish failure from an accepted request. Preserve the original identifiers and avoid retrying.
2. For an interrupted running job use the existing owner-authorized `store.recover` to disable its delegation and mark it for review. For a timed-out reply already in `needs_review`, revoke the original grant. The action review checks for an advanced grant generation. A notification receipt can be acknowledged after a completed or partial run even when the grant has expired. This grants no new sending rights.
3. Obtain an opaque receipt reference independently. Call `pending_review(store, job, run, kind=..., receipt=...)`. Show the exact job, account, event, reviewed outcome and destination to the verified owner through a trusted controller. Verify fresh approval for the specific `review.operation()` and job digest. Any verifier that accepts generic job approval is unsuitable.
4. Call `reconcile(store, job, review, proof, verify_receipt=...)`. A trusted local callback must check the full subject against protected provider evidence and return literal true. It must not issue another send. Failed evidence, a changed subject, duplicate receipt or missing approval prevents the update.
5. Inspect `store.view(run)` after any uncertain commit. Never repeat the external operation to test whether it succeeded. If evidence is unavailable or conflicting, keep the review open. A new schedule needs its own approval.

| Review kind | Required local evidence | Committed result |
| --- | --- | --- |
| `action` | Exactly one pending action in the original fenced run. Other actions have receipts. | Save the confirmed receipt and close the run as failed with reason `reconciled_no_replay`. |
| `recorded_action` | Operator recovery after the receipt committed. All actions already have receipts and the supplied reference is unique to this run. | Preserve the action records and close the unfinished run as failed. |
| `notification` | Original completed or partial report with a matching outbox entry still requesting delivery. | Mark the notification requested. The report does not change. A receipt cannot establish display or human reading. |

The operation fingerprint binds kind, contract digest, run, original grant generation, target, payload and receipt. Target and payload identify the action and its reviewed destination/link digest, or the report reference and a hash of the due time for notifications. An explicit reminder can replace an outbox row, so a separate bounded table retains reviewed receipt references, run IDs and operation fingerprints. Only a successful reconciliation commits that table. At 1,024 reviews, or an earlier database limit, stop for retention review. No automatic eviction occurs. Normal provider acknowledgements still require independent provider history, particularly after reminders change the outbox.

Both callbacks run outside SQLite transactions. The final [immediate write transaction](https://www.sqlite.org/lang_transaction.html) rechecks the pending subject and atomically records the audit row and status. The provider is outside this transaction. The design follows the [AWS discussion of retries and intent](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) by keeping the original action identity. There is no exactly-once delivery guarantee across services.

## Windows evidence on 14 December 2026

[Saved test results](windows.json) show 72 passes, one skip and zero failures. The active project environment initially lacked IANA data. Installed [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) and declared it for Windows in [requirements.txt](../../requirements.txt), consistent with [Python zoneinfo guidance](https://docs.python.org/3/library/zoneinfo.html). Seven Windows cleanup failures exposed SQLite test handles left open by transaction context managers. Explicit closure fixed those tests. Windows denied native file symlink creation with error 1314. Invalid draft references were checked separately.

| Suite | Result |
| --- | --- |
| [Existing policy and engine](../../test_job_engine.py) | 41 passed including daylight-saving boundaries, 18:00 collection, 19:00 notification, revocation, limits and duplicate suppression. |
| [Draft review](../../test_routine_drafts.py) | 15 passed including offscreen Qt. One file symlink check skipped. |
| [Receipt review](../../test_job_review.py) | 12 passed including wrong approval, reused receipts, stale evidence, rollback and audit capacity. |
| [Forced exits](check_restart.py) | Four passed with fresh child processes. The simulated provider writes its receipt to a separate disposable file. |

Exit 71 followed simulated acceptance of a link reply. The next authorized revision suppressed the duplicate. Exit 72 followed simulated notification acceptance. Three concurrent reviewers produced one commit. The previous receipt could not confirm a new reminder, and a concurrent dismissal prevented stale confirmation. Exit 73 followed a locally committed receipt before report storage. Recovery preserved the receipt and did not invent a completed report.

```powershell
$env:QT_QPA_PLATFORM='offscreen'
.\.venv-ui\Scripts\python.exe -X utf8 -I -B -c "import sys,unittest; sys.path.insert(0,'.'); unittest.main(module=None,argv=['local','test_job_engine','test_routine_drafts','test_job_review'],verbosity=2)"
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-14-job-recovery/check_restart.py -v
```

These tests used simulated approvals, generated items and fake connectors. No Oracle service, notification, account, timer or deployment was needed. Independent receipt custody, real proof freshness, recovery without a confirmed receipt, a supervised worker and live device behavior remain open. The unmodified draft and runner interfaces do not enforce this optional review workflow. In particular, a separate inbox decision can replace an unresolved notification. Preserve evidence before such a decision.
