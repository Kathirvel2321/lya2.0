# Restoring desktop and Markdown selections together

On 15 December 2026 a Windows test replaced both generated source records with corrected versions, deleted the source database and note, replaced the local key, then reopened a separately stored version record. A new synthetic owner recovered the corrected desktop value and the [Obsidian reader](../../brain/obsidian.py) returned the corrected next step. Substituting an old desktop archive, an old Markdown archive, or both older archives stopped recovery before the first key request.

This builds on the [individual archive tests](../2026-12-14-local-notes/README.md). The two formats still have separate keys. No real profile was backed up, no active vault was opened and no existing desktop action changed.

## How the test works

1. The trusted controller uses the existing [selected desktop export](../../storage/recovery.py) and [Markdown exercise](../../storage/markdown_recovery.py) in a temporary directory. It provides the exact SHA-256 fingerprint of each approved export or an explicit empty selection. A missing archive never by itself authorizes an empty selection.
2. The [version record](../../storage/latest_pair.py) stores one row per backup history in a separate SQLite database. It contains a lineage identifier, generation and two fingerprints or explicit absences. The first generation is one. Each new publication must match the entire previous row and advance one generation. Replaying a completed publication can recover a lost acknowledgement. A stale branch cannot replace a competing publication.
3. [Joint recovery](../../storage/paired_restore.py) takes a trusted lineage, a fresh test profile initializer, verified test session, approval gate and separate key callbacks. It checks both encrypted files before requesting either key. It rejects an unexpected archive for a deliberately empty selection. The existing note importer handles expiry, relationship remapping and approval. Only the newly initialized test profile and the selected Markdown go into the new folder.
4. Recovery stages both outputs in one directory and checks the files again. [SQLite's immediate transaction](https://sqlite.org/lang_transaction.html) holds the version record against concurrent writers during the final check and rename. The read transaction takes no persistent action and is rolled back to release the lock. [Windows rename behavior](https://docs.python.org/3.12/library/os.html#os.rename) prevents replacement of an existing output directory. A successful run leaves `restored-pair/profile.enc` and `restored-pair/vault` in the temporary workspace. Neither becomes active automatically.

The controller opens SQLite with `isolation_level=None` for [explicit transaction control](https://docs.python.org/3.12/library/sqlite3.html#transaction-control). An initial probe showed that an INTEGER column converted the string "1" to an integer. [STRICT tables with ANY columns](https://sqlite.org/stricttables.html) preserve the supplied storage class for validation during readback.

## Checks and findings

The [Windows log](windows.json) lists 68 passes in 31.572 seconds with no skipped tests. There are nine new [version checks](../../test_latest_pair.py), fourteen new [joint recovery checks](../../test_paired_restore.py) and 45 existing archive, recovery and offscreen UI checks.

| Failure or transition | Observed result |
| --- | --- |
| Mixed versions or rollback of both archives with a current record | No unlock request, no output folder |
| Both selections empty | No keys requested, no notes restored |
| One selection empty | Only the selected archive's key was requested |
| A second writer advanced the version during staging | Publication stopped |
| Disk failure while writing Markdown after importing the desktop selection | Neither half published |
| Destination appeared at rename time | Existing sentinel preserved |
| Cancellation or expiry at the final lock | Both tests initially failed. Both passed after checking authorization again inside the lock. A cancelled checkpoint also left the earlier generation intact. |

To reproduce on Windows using the project environment, run from the repository root on a volume supporting hard links.

```powershell
.\.venv-ui\Scripts\python.exe -I -B -X utf8 -c "import sys,unittest;sys.path.insert(0,'.');unittest.main(module=None,argv=['run','test_latest_pair','test_paired_restore','test_markdown_archive','test_markdown_recovery','test_recovery','test_recovery_ui'],verbosity=2)"
```

## Remaining risks

The two exports are taken separately. The controller must choose a consistent pair during a quiet period. The record binds those selected bytes and cannot detect an unrecorded change or establish whether the originating selection was correct. An explicit empty selection is authoritative for this recovery set only. It does not erase old archives. This test used disposable, single-writer Windows folders. An abrupt interruption could leave staged plaintext. No power-loss durability or cleanup of abandoned working directories was demonstrated.

The version database was in a different temporary directory on the same machine. Replacement of both that database and the archives with mutually consistent older copies remains undetectable here. A key loss, failure of this computer or loss of the latest independent record remains an open recovery risk. The next qualification needs independent custody of the current record, separately protected keys and recovery on another clean computer. The [live readiness grade](../2026-12-13-portable-notes/README.md) is unchanged. Telegram and Notion are outside this backup test.
