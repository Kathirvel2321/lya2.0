# Windows note recovery rehearsal

On 14 December 2026, [45 checks](windows.json) passed on one Windows computer. The [combined exercise](../../test_markdown_recovery.py) recovered one desktop project note and two selected Markdown notes after removing the generated source files and replacing the local encryption key. The existing [Obsidian reader](../../brain/obsidian.py) returned the original Tamil next step. No real backup was taken.

## What is recoverable

| Source | Exercise | Boundary |
| --- | --- | --- |
| [Desktop database](../../storage/store.py) | The existing [selected-note export](../../storage/recovery.py) wrote an encrypted `.lya-notes` file. The rehearsal checked its fingerprint, previewed it and restored into a fresh synthetic profile. [Offscreen UI tests](../../test_recovery_ui.py) also exercised the existing desktop controls. | Selected notes only. No account, identity, device unlock, full database or settings restoration. |
| [Local Markdown](../../docs/guides/LYA_OBSIDIAN_RECALL.md) | The [synthetic exercise](../../storage/markdown_recovery.py) created a separate encrypted `.lya-vault` file. Restore produced a new plain-text folder in the disposable workspace. | No backup scheduler, active vault selection, attachments, hidden files, plugins, configuration, merge or phone connection. |

The two exports are independent. They use different generated keys and separate SHA-256 fingerprints. Each fingerprint must come from a trusted current record. The test process retained these in memory. It could detect an older archive supplied with a newer fingerprint, but replacing both would defeat this freshness check. Earlier archives still contain earlier content. Omitting a file from a later selection only excludes it from that snapshot.

## Reproduce with generated data

From the project root on Windows with the desktop test environment installed, run the following command on a local volume supporting hard links.

```powershell
.\.venv-ui\Scripts\python.exe -I -B -X utf8 -c "import sys,unittest;sys.path.insert(0,'.');unittest.main(module=None,argv=['run','test_markdown_archive','test_markdown_recovery','test_recovery','test_recovery_ui'],verbosity=2)"
```

The exercise creates its own temporary folder and uses a fake owner, disposable keys and an in-process approval verifier. It replaces the vault environment variable only inside the temporary readback test. No browser, account, network, Oracle, real vault, active database, microphone or enrollment is needed. The tests exercise the Windows file behavior directly. A sandbox that denies hard-link creation will fail the hard-link test. The successful run used a Windows process with that capability. The tests resolve the Windows temp directory before creating a fixture so short aliases do not weaken canonical path checks.

## Implementation review

Antigravity drafted the [archive format](../../storage/markdown_archive.py) and [initial tests](../../test_markdown_archive.py) from requirements alone. Review replaced automatic Unicode path normalization with explicit refusal, enforced limits on the selection itself, and made malformed nested data fail consistently. Re-encoding after decryption checks the schema, purpose, version, path spelling and canonical bytes. File operations and integration tests were added locally.

* Each archive holds 1–24 explicitly named UTF-8 Markdown files, up to 64 KiB each and 3 MiB total after encoding and encryption. The whole selection fits in memory. [Fernet](https://cryptography.io/en/latest/fernet/) authenticates the data and exposes token time. File size is also visible.
* The exercise checks [Windows naming constraints](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file), rejects ambiguous paths and linked inputs, and binds approval to the operation, location and selection or archive fingerprint. A changed fingerprint stops restore before key retrieval.
* A failed write, revoked owner, session switch or late cancellation cannot authorize publication. The exercise flushes and verifies staged files before [Windows rename](https://docs.python.org/3.12/library/os.html#os.rename) into a new destination. This assumes a trusted, exclusive temporary workspace. A crash can leave staged plaintext. It does not demonstrate power-loss durability or protection against a hostile local writer.
* The synthetic flag is a caller assertion. The tests provide generated inputs. No automatic sensitive-content classification or real data authorization is implied.

## Remaining work

[Obsidian recommends separate backups](https://obsidian.md/help/backup). Prove recovery on independent hardware with separately protected keys and latest fingerprints before relying on this path. A second device, durable independent storage, actual account access and live Notion or Telegram delivery remain unverified. See the [storage map](../../cloud/portable_notes/README.md) and [readiness assessment](../2026-12-13-portable-notes/README.md).
