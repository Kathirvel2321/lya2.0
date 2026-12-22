# Resuming synthetic backup maintenance after process exit

The approved two-generation exercise can now [store its sealed receipts](../../brain/retention_queue.py) in the same private SQLite file as its two encrypted catalogue slots. The [maintenance API](../../brain/generation_retention.py) uses this path only on explicit request. Normal replies, default saves, startup, desktop storage and connected accounts are unchanged.

## Procedure for a new synthetic service

Use a version 2 test service on an exclusively controlled volume. Keep an independently verified [current fingerprint](../../brain/catalogue_pin.py) outside the backup. The maintenance receipt identifies previously inspected files. It cannot establish which recovery snapshot is current.

1. After confirming the first version, call `record_generation(service, pin, initialize=True, synthetic_only=True, approved=True)`. Initialization is an explicit choice for a new trial. Never reinitialize a lost table to recover pending work.
2. After each later publication, obtain the corresponding fresh fingerprint and call `record_generation` with the same approval flags and without initialization. Repeating the same version preserves the existing receipt. Record the version before the next write. Versions that were never recorded are left alone.
3. When the count reaches three, explicitly call `retire_recorded(service, pin, synthetic_only=True, approved=True)`. The two newer versions remain protected. After interruption, reopen the service, verify a fresh fingerprint and retry retirement. A completed second call reports zero removals. If the queue is full when a new version arrives, complete the outstanding retirement before retrying the recording step.
4. Stop on a missing or corrupt queue, writer change, pending operation, damaged retained generation, file mismatch or fingerprint conflict. Preserve the evidence for review. The procedure does not scan unrecorded folders or reactivate a writer.

The table holds one encrypted value with at most three distinct receipts. Each receipt is limited to 8 KiB and SQLite bounds the encrypted value read into the process to 36 KiB. An encrypted format prefix distinguishes a receipt queue from a single generation receipt. Existing [SQLite write transactions](https://www.sqlite.org/lang_transaction.html) serialize changes. File removal happens before retiring the corresponding receipt in the database. A failed transaction leaves the earlier receipt available for a retry against the remaining files. SQLite cannot roll back filesystem deletions.

## Evidence on Windows, 14 December 2026

| Check | Observed result |
| --- | --- |
| [Receipt tests](../../test_retention_queue.py) | Six passed with in-memory SQLite and generated keys. Tests covered transaction ownership, rollback, wrong keys, input limits, missing or duplicate rows and invalid ciphertext. |
| [Restart tests](check_restart.py) | Four passed in 81.640 seconds. They covered the two controlled exits below, queue capacity and missing or damaged receipt state. |
| [Existing manual maintenance tests](../2026-12-13-generation-retention/check_retention.py) | Five passed in 57.897 seconds, including the damaged previous version and pending recovery checks. |

**Exit 71** occurred after removing the first old file. A new interpreter used the stored receipt to remove the six remaining files and only their empty folders.

**Exit 72** occurred after all seven files were gone and the updated receipt row had been read back, while its transaction was still open. The replacement worker finished the retirement with zero further file removals.

Both cases retained two receipts and four version directories, returned the corrected synthetic note, processed another write that forgot it and restored the resulting backup to quarantine with zero active bindings and zero resumed jobs. Tests used a generated fingerprint supplied through a pipe. No live credentials, device actions, enrollment or external services were involved.

```powershell
.\.venv-ui\Scripts\python.exe -B -m unittest -v test_retention_queue
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-14-maintenance-restart/check_restart.py -v
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-generation-retention/check_retention.py
```

Use the existing SQLCipher test driver and a volume that permits the publisher's hard links. The workers exit only within the newly generated fixture. These process tests leave power loss, independent custody, automatic scheduling, cross-machine restore, simultaneous rollback and production use unverified.

## Repeated writes with durable receipts

Run `.\.venv-ui\Scripts\python.exe -I -B review/2026-12-14-maintenance-restart/measure_durable.py` from the project root. The [measurement](measure_durable.py) uses the [earlier comparison's](../2026-12-13-generation-retention/README.md) workload and a separate temporary directory. The service reopens before turn 11. All 23 turns finished, including recall of the last correction and absence after forgetting. Restore finished in quarantine with no active bindings or resumed jobs. See the [Windows results](durable-windows.json).

| Synthetic run | Final version directories | Final logical bytes |
| --- | ---: | ---: |
| Original, no retirement | 44 | 3,267,737 |
| Two generations, receipts in memory | 4 | 1,304,575 |
| Two generations, sealed receipts in SQLite | 4 | 1,312,763 |

The durable run finished 59.8% below the original and 8,188 bytes above the in-memory run. The backup grew by 8,192 bytes between runs. The final sealed value occupied 4,940 bytes inside that database. Twenty retirements removed 1,963,156 logical bytes in total. The 21 writes took a median 2,647 ms and p95 2,818 ms, followed by median 651 ms and p95 746 ms of maintenance. These observations describe one generated workload on this computer. They do not establish a disk ceiling, physical space reclaimed or steady-state performance.
