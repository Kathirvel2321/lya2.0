# Keeping two verified generations in a synthetic test

The [maintenance helper](../../brain/generation_retention.py) is opt-in. It operates on an explicitly prepared version 2 synthetic authority in an exclusive private test directory. LYA startup, normal saves and the desktop database have no cleanup hook. The Obsidian vault, Telegram and Notion are outside this operation.

## Rules for retirement

1. After a confirmed publication, obtain the [current independent fingerprint](../../brain/catalogue_pin.py) and call `capture_generation` with the service, fingerprint and explicit synthetic approval. Keep the sealed receipt outside the version folders until the version has been retired. Lost receipts leave files in place. No scan of old directories is used to guess ownership.
2. Call `retire_generation` with the current fingerprint, the older receipt and explicit approval only after two later versions have been published by the same writer generation. The helper takes the source, latest-state and backup locks in publication order. Existing [SQLite immediate transactions](https://sqlite.org/lang_transaction.html) exclude other cooperating writers during the check and removal.
3. The current authenticated envelope, active database, latest receipt and fingerprint must agree. Both the current and prior sets of files must match their respective encrypted envelopes. The older receipt must identify the same lineage and writer epoch and precede both slots. Interrupted publication, pending recovery or a changed destination blocks the operation. The inactive slot provides a retention boundary. It has no authority to roll the service back.
4. The [file checks](../../brain/generation_files.py) inspect only the fixed layout of seven files and three directories. Extra entries, links, changed file identities, oversized files or a digest mismatch stop removal. Each remaining entry is checked again before its individual removal. Interruptions can leave a partial old version. Repeat with the same receipt and an up-to-date fingerprint to check and retire the remainder. Repeating an already completed retirement removes zero files.

Use a directory under exclusive control. These pathname checks do not provide isolation against another process intentionally swapping filesystem entries between a check and a removal. Retirement is separate from publication and may require a retry. It does not promise physical erasure of old ciphertext, bounded database size, a fixed peak disk footprint or tolerance of power loss.

## Windows results on 14 December 2026

The [benchmark](measure_retention.py) used the original 23 turns with a single save, 19 corrections, two recalls and a deletion. It verified the corrected value, checked that the forgotten value was absent, and then restored the encrypted catalogue into quarantine.

| Measure | [Earlier baseline](../2026-12-13-catalogue-resources/repeat.json) | [First maintenance run](first-run-windows.json) | [Final run](final-windows.json) |
| --- | ---: | ---: | ---: |
| Confirmed turns | 23 | 23 | 23 |
| Version directories after the last turn | 44 | 4 | 4 |
| Initial logical file bytes | 529,776 | 529,770 | 529,770 |
| Final logical file bytes | 3,267,737 | 1,304,575 | 1,304,575 |
| Median write time in ms excluding maintenance | 1,946.570 | 3,483.067 | 2,752.222 |
| Median maintenance time in ms per write | — | 791.438 | 667.041 |
| 95th percentile maintenance time in ms | — | 964.946 | 838.615 |

The final version checked the previous files as well as the two encrypted envelopes before retiring an older pair. Twenty retirements removed 1,963,156 logical bytes. The final on-disk file lengths were 60.1% lower than the earlier baseline. The initial six-byte difference was already present at setup. Each maintained run ended every turn with two source and two publication folders. Temporary files during a write, allocated disk blocks, the final quarantine and the receipts held in RAM are outside these disk totals. The database and journal can continue to grow. The two final in-memory receipts occupied 3,588 serialized bytes.

These timings describe separate runs. The first maintenance run overlapped other tests. The final run followed the test suite. Treat the measured maintenance times as additional work under locks. No conclusion about comparative throughput or device latency follows from this experiment.

The [14 December process-exit follow-up](../2026-12-14-maintenance-restart/README.md) adds an optional encrypted receipt queue. The benchmark above continues to use in-memory receipts so its original measurements remain reproducible.

## Reproduction

Use Python 3.12 with the existing local SQLCipher test driver and a volume permitting hard links. Run only the following isolated tests from the project root.

```powershell
.\.venv-ui\Scripts\python.exe -B -m unittest -v test_generation_files
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-generation-retention/check_retention.py
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-generation-retention/measure_retention.py
```

All five [maintenance cases](check_retention.py) passed. They covered active and prior versions, a stale fingerprint, damaged or missing evidence, denied approval, modified files, a damaged previous database, interruption and reopen, repeated calls, an unrelated folder, a pending publication and recovery. The restored quarantine had zero active bindings and resumed no jobs.

Ten [file checks](../../test_generation_files.py) passed, including Windows directory junctions, hard links and same-content file replacement. The actual symbolic-link case was skipped because Windows denied creation. Earlier tests rejected unchanged files when Windows reported different creation times through a path and a file descriptor. The corrected cross-API check compares device, file ID, length and modification time. Each API still checks its own timestamps before and after reading. The SHA-256 comparison remains in place.

The harness retains two receipts in RAM between writes and uses a freshly captured local fingerprint. It does not implement independent receipt custody or durable scheduling. It reopens the service after turn ten. A separate [recovery drill](../2026-12-13-recovery-drill/README.md) tests independent processes. All work used generated samples. No existing account, live device or personal data participated.
