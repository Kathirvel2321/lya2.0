# Automatic catalogue backup for synthetic shared memory

The [earlier drill](../2026-12-13-project-review/README.md#source-loss-rehearsal) manually sealed each snapshot. A new, explicitly prepared version 2 demo now checks a complete, encrypted recovery envelope before confirming each changed shared-memory version. The existing version 1 demo retains its original record backup. Private storage, account access, desktop startup, and live phone configuration are unchanged.

## How a write completes

1. The server reserves publication in the latest-state database and commits the proposed source operation with its journal. An unfinished reservation blocks recovery.
2. The [publication authority](../../brain/memory_publication_authority.py) verifies the staged record pack and trust record. Inside the source transaction it clears the resolved operation marker for the snapshot. The [existing envelope format](../../brain/memory_authority_transfer.py) includes the catalogue, encrypted live database, backup, checkpoint, sealed keys and trust record. This preserves owner mapping and request resolution as well as records.
3. The [catalogue publisher](../../brain/memory_catalogue_backup.py) checks the previously selected slot. For a changed version it writes the other slot, commits, reopens, and verifies the bounded ciphertext against its SHA-256 digest. An unchanged retry verifies the selected slot without replacing the envelope.
4. The digest, slot number and exact version go into the same database transaction as the confirmed latest state. Only that receipt can select a backup. The source journal then finishes. A lost response can still leave a committed write. Keep the request ID and follow the [reconciliation procedure](../../docs/guides/LYA_SHARED_MEMORY.md#interrupted-writes-and-retries).

The design uses the existing SQLite [serialization interface](https://sqlite.org/c3ref/serialize.html) and [immediate transactions](https://sqlite.org/lang_transaction.html) to keep catalogue capture under a writer lock. The slot, latest-state and source commits are distinct. The recovery protocol accounts for interrupted commits. [SQLite synchronization settings](https://sqlite.org/pragma.html#pragma_synchronous) and process interruption checks alone cannot establish real power-loss durability on the target storage.

## Recovery and limits

- The backup database holds two slots of at most 32 MiB each. The envelope's raw files must fit 16 MiB in total and its catalogue has a 4 MiB limit. These are logical bounds. SQLite journals, free pages, temporary copies, staging directories and other retained recovery artifacts use additional space.
- The latest-state database must already exist. Recovery rejects a pending operation, absent receipt, stale version or corrupt selected slot. The other slot may contain older or unconfirmed data. It cannot authorize its own restoration.
- A successful restore produces a quarantined copy with the old writer revoked and zero jobs resumed. The writer epoch changes during quarantine. No new active catalogue is available until explicit reactivation with current proof from the existing owner publishes a fresh backup. Do not discard the quarantine or the surviving recovery inputs during this interval.
- The automated exercise uses synthetic credentials, temporary files, the same computer and an in-memory test unlock. It tests source-directory loss only. Joint rollback, loss of the entire machine, off-host placement, separate key custody and cross-device performance remain unverified. Never copy the demo settings into public storage or use personal content in this path.
- Version 2 is an opt-in preparation path for new synthetic instances. It does not upgrade a previously running demo, install a remote service, restart a device or rotate credentials. An initialized destination must be preserved for inspection if setup fails.

## Windows results

The [saved run](results-windows.json) passed all 20 tests in 192.066 seconds. The 13 recorded source hashes matched before and after the run. The separate publication and transfer selection passed all 18 tests in 137.496 seconds. There were no skips in either selection.

The automatic path survived the loss of the temporary source after desktop save and phone correction. It refused the original writer, opened the restored database in quarantine, reactivated with fresh synthetic owner proof and backed up a subsequent phone deletion. Other tests covered cancellation, missing files and receipts, damaged slots, wrong lineage, size limits, path validation, denied approval and lost acknowledgement. An initial interrupted-write test exposed an ambiguous diagnostic for a pending reservation. The recovery reader now checks pending status before decoding the confirmed version.

Both [abrupt writer exits](check_restart.py) passed in 23.318 seconds. Exit 71 stopped an isolated writer after the slot committed but before the latest-state transaction committed. Recovery was blocked and the previous receipt survived. Exit 72 stopped it just after the receipt commit but before source journal completion. The new backup was selected while the source still required reconciliation. Both tests reopened the service and verified a single request receipt and revision one after explicit reconciliation and exact replay. These are process exits on one computer, with no simulated disk failure or power outage.

## Reproduce locally

Use the existing Python environment and SQLCipher test driver on a filesystem supporting hard links. The [focused runner](check.py) exercises [catalogue setup and recovery](../../test_memory_catalogue_backup.py), [loopback HTTP](../../test_shared_memory_http.py) and [the two client adapters](../../test_shared_memory.py) with disposable state. It emits a content-free JSON report on stdout. Use a new filename for any saved report.

```powershell
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-catalogue-publication/check.py
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-catalogue-publication/check_restart.py
```

The separate earlier publication and transfer suites include process exits at the reservation, source, latest-state and journal boundaries. They exercise the existing authority protocol. The new catalogue-specific test injects a failure after slot verification and before the receipt transaction commits. It confirms the previous receipt still selects the previous bytes, recovery stays blocked, approved reconciliation succeeds, and retry preserves the same backup.

```powershell
@'
import sys, tempfile, unittest
from pathlib import Path
root = Path.cwd()
sys.path[:0] = [str(root),str(root / 'review/2026-10-13-memory-linux'),str(root / 'review/2026-10-12-memory-hardening/.drivers')]
with tempfile.TemporaryDirectory(prefix='.recovery-',dir=root) as folder:
    tempfile.tempdir = folder
    from test_memory_authority_transfer import AuthorityTransferChecks
    from test_memory_publication_authority import PublicationAuthorityChecks
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PublicationAuthorityChecks)
    suite.addTests(AuthorityTransferChecks(name) for name in unittest.defaultTestLoader.getTestCaseNames(AuthorityTransferChecks) if name.startswith('test_transfer_'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
'@ | .\.venv-ui\Scripts\python.exe -I -B -
```
