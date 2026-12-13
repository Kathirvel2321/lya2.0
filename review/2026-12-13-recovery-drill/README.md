# Synthetic recovery after source loss

Five checks passed on Windows with Python 3.12.14. A new [optional check](../../brain/catalogue_pin.py) compares the confirmed encrypted catalogue against a fingerprint saved before the incident. This covers the synthetic shared store. It does not back up the Windows desktop database, credentials, identity material, Obsidian vault or cloud accounts.

## Reproduce

Use the existing Windows project environment with the local SQLCipher test driver. The test volume must support hard links for atomic publication. From the project root run

```powershell
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-recovery-drill/check_recovery.py -v
```

The [drill](check_recovery.py) uses generated data and temporary folders. An initial restricted run failed when Windows denied the hard-link operation in the existing publisher. A subsequent run with hard links exposed a pending reservation after a deliberately rejected owner. The drill now checks that access stays blocked, reconciles with explicit approval, and compares the still-quarantined state before the valid owner retries. The final five cases passed in 36.948 seconds. The fixture directories were removed.

| Case | Observed result |
| --- | --- |
| Correction and deletion across two source losses | Separate writer processes saved and corrected a generated record. After the source directory was removed, a new process restored a quarantine. Another process rejected an unrelated identity, reconciled and reactivated the previously registered synthetic owner. Laptop recall returned the correction. A phone deletion survived loss of the recovered directory and a second restore. No background jobs resumed. |
| Both surviving databases rolled back | An old encrypted catalogue and its matching old latest-state database passed their own mutual check. The separately held current fingerprint rejected the pair before key retrieval. |
| Wrong key and invalid approval | Neither created a destination or advanced the current receipt. |
| Source advanced during key retrieval | A concurrent publication made the staged encrypted bytes stale. The existing authority restore refused them before creating the target. |
| Existing target and unavailable provider | No overwrite, no leftover staged copy and no provider diagnostic in the returned error. |

## Operating boundary

Capture a new fingerprint with `capture_pin` after each verified publication, including reactivation. Retain only the trusted current fingerprint for deciding freshness. Preserve the encrypted catalogue, its separate latest-state database and a protected way to retrieve the unlock key. Use `restore_pinned` with an independently obtained fingerprint, key retrieval callback, trusted clock and explicit synthetic approval. It stages only the selected ciphertext and delegates to the [existing authenticated restore](../../brain/memory_authority_transfer.py). Restore ends in quarantine. No new account, startup file or owner grant is created by that helper.

The parent test process simulated independent custody in memory and passed generated inputs to new processes through an anonymous pipe. The test simulated a fresh process on one Windows computer. It did not establish physical separation, recover after operating system or account loss, exercise an external secret manager, or prove that old copies of all trust inputs can be detected. Losing the latest fingerprint or keeping it beside the two databases breaks the additional rollback protection. The optional helper has no automatic pin distribution or live caller. No private record is eligible for this route.

This follows [CISA’s backup and recovery guidance](https://www.cisa.gov/sites/default/files/2023-10/StopRansomware-Guide-508C-v3_1.pdf#page=5) on checking recovery and integrity. The drill used [SQLite's backup interface](https://sqlite.org/backup.html) to obtain the older fixture pair after the writer exited. See the [catalogue publication report](../2026-12-13-catalogue-publication/README.md) for the previous interruption and receipt tests.

## Tested source fingerprints

| File | SHA-256 |
| --- | --- |
| `brain/catalogue_pin.py` | `287AB3EB3F553AF5C604A0803AB9D22E4790E4288AC03D7766EC1AF6CE6AA918` |
| `review/2026-12-13-recovery-drill/check_recovery.py` | `02B512523466515846615207ABBC88180B0E74D14A6548FD89B0F7037A5C699C` |
