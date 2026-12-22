# Recovering a pair after loss of the local version database

16 December 2026 · Windows · disposable profiles and synthetic notes only

A [fresh Python process](fresh.py) recovered the corrected desktop note and the corresponding Markdown next step after the source profile, vault, archives and original SQLite version database were removed from the test directories. A controller kept copies of two encrypted archives and their portable record in memory. It supplied the expected fingerprint and separately released generated keys through a pipe. The process opened the restored profile and used the active Obsidian reader to check both values.

**The current fingerprint needs independent protection.** With the trusted fingerprint held at generation two, the older backup failed before either key was requested. When the test controller also supplied the older fingerprint, the older values returned in both stores. A matching record beside a backup alone cannot establish which version is current.

## How the exercise works

1. The [existing exporter](../../storage/paired_restore.py) confirms the chosen archive pair. The [capture step](../../storage/portable_pair.py) asks for approval tied to the record fingerprint. It verifies the encrypted files and checks the current generation under a writer lock after approval.
2. The [portable record](../../storage/pair_record.py) holds a format identifier, backup history identifier, generation and one SHA-256 digest per encrypted file. A dash represents an explicitly empty selection. The parser accepts at most 200 bytes, one canonical ASCII line with a final LF. It checks the independently supplied digest and history identifier. The record contains no note text or unlock keys. Its identifiers and fingerprints should still be treated as private metadata.
3. Recovery builds a disposable [in-memory SQLite database](https://sqlite.org/inmemorydb.html) from the verified record. This keeps the original publication database and its generation rules unchanged. The existing recovery code verifies both files before key retrieval, checks the synthetic owner and approvals, stages both results, then publishes one fresh folder. The wrapper rechecks the record and the controller's fingerprint during recovery. The exercise requires a stopped writer. Only the controller can exclude concurrent external changes through the final rename.
4. The test worker runs in an empty directory with a new profile key, an isolated environment and generated approvals. It receives no archive keys at startup. A separate request is required for each selected archive. The controller rejects any unexpected key request. No keys, records or generated archive contents are saved in the results.

The design follows [CISA guidance on offline encrypted backups and recovery tests](https://www.cisa.gov/sites/default/files/2023-10/StopRansomware-Guide-508C-v3_1.pdf#page=5). It uses [Python SHA-256](https://docs.python.org/3/library/hashlib.html) and [digest comparison](https://docs.python.org/3/library/hmac.html#hmac.compare_digest). The independent source provides the trust in the digest. The digest itself cannot authenticate whoever supplied it.

## Results and reproduction

The [Windows results](windows.json) show 43 passes in 12.413 seconds. Eight [format tests](../../test_pair_record.py) and twelve [portable recovery tests](../../test_portable_pair.py) ran with nine [version checks](../../test_latest_pair.py) and fourteen [joint recovery checks](../../test_paired_restore.py).

| Condition | Observed result |
| --- | --- |
| Both current archives, current fingerprint and correct keys | The child returned the two corrected values under a new profile |
| Entire older set or old desktop archive mixed with the current pair | The child refused recovery before requesting keys |
| Newer explicitly empty selection | The child rejected the previous pair, then produced an empty profile and empty vault without unlock requests |
| Missing Markdown key | No output was published. Supplying the key on retry restored generation two |
| Record changed during unlock or fingerprint changed after staging | No output was published |
| Older encrypted files, matching older record and rolled-back trust source | The old desktop and Markdown values returned. This is an observed limitation |
| Record too large or hard-linked | Rejected before the controller lookup |

Antigravity received a generic record specification and drafted the codec and tests. Review reused the validated stamp type, narrowed exception handling and corrected a test that uppercased an all-digit value. The first Windows sandbox run could not create a hard link. The final run on a Windows volume permitting the test link passed without skips.

From the repository root on Windows run

```powershell
.\.venv-ui\Scripts\python.exe -I -B -X utf8 -c "import sys,unittest;sys.path.insert(0,'.');unittest.main(module=None,argv=['run','test_pair_record','test_portable_pair','test_latest_pair','test_paired_restore'],verbosity=2)"
```

## Before any live use

The controller simulated custody on the same machine. All five child processes used the same installed Python environment. The test used tiny generated inputs and the controller's in-memory copies. It cannot show that separate hardware, independent credentials or a current backup will survive loss of this laptop. The test also leaves publication of a new fingerprint to a trusted controller. No automatic backup, account connection or activation of restored data was added.

Next test an independent copy of the current fingerprint and separate key retrieval after the source device becomes unavailable. Verify corrections and empty selections on another clean machine with the writer stopped. Repeat stale and mixed versions before changing the [readiness assessment](../2026-12-13-portable-notes/README.md). Keep real records local.
