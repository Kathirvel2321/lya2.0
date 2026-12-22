# Standalone recovery for the synthetic encrypted catalogue

**Result on 14 December 2026.** A second Windows x64 CPython 3.12.14 installation restored a corrected note and preserved its later deletion after the temporary source service was removed. The child interpreter had no importable LYA checkout. [Ten tests](windows.json) passed in 37.712 seconds. The tests ran on one computer. Independent physical survival, owner identity and external key custody remain unverified.

This package covers the [two-slot shared-memory experiment](../../docs/guides/LYA_SHARED_MEMORY.md). The desktop database, credentials, biometric material, the Markdown vault, Telegram and Notion are outside its scope. Keep real records out of this procedure.

## What travels separately

| Input | Required protection |
| --- | --- |
| [Code-only application](restore.pyz) and [source inventory](bundle.json) | Verify the exact package digest using a trusted copy before starting Python. The included manifest alone cannot establish trust in an untrusted download. |
| [Four pinned Windows wheels](windows-recovery.txt) and clean CPython 3.12.14 x64 | Obtain from trusted sources in advance. Native dependencies remain outside the application archive. Use the reviewed, matching interpreter and a fresh environment. |
| `encrypted/catalogue.sqlite` | Consistent offline snapshot containing the encrypted slots. Do not copy a live database without its required state. |
| `witness/latest.sqlite` | Separately protected current publication evidence. Preserve an untouched copy. Recovery may advance a working copy as it disables old writers. |
| Current catalogue fingerprint | Retain the confirmed lineage and envelope digest outside the backup pair. Do not derive the expected fingerprint from the surviving copies after a loss. |
| Synthetic unlock | The trial keeps a generated value in the parent process. A real deployment would need owner-controlled protected retrieval outside the laptop's failure domain. Never put keys in shell arguments, logs, chat or the code archive. |

The [builder](../../tools/catalogue_recovery_bundle.py) takes an explicit list of reviewed sources, normalizes line endings, sets deterministic ZIP metadata and verifies the published bytes. It refuses to overwrite an existing file. The archive contains 15 Python entries totaling 145,257 bytes including ZIP overhead. Its SHA-256 is `7f5d117627e03f7f82be6eb53f6bf13cec08019272a8d0ee6894d3d06bcfd667`.

## Handoff and failure handling

Use a trusted controller with a private, exclusively controlled local directory containing the two input subfolders. The [entry point](../../tools/catalogue_recovery_host.py) accepts only isolated archive execution. The [test controller](check_host.py) demonstrates the exact protocol with generated inputs, bounded waits and a separate working copy for each test.

1. Verify the interpreter, dependencies and code hash first. Run the archive with `python -I -B` and no application arguments. The controller sends one UTF-8 JSON line to standard input containing only integer `version` 1, boolean `synthetic_only` and `approved` both true, the independent `lineage` and `envelope_sha256`, and a trusted numeric Unix time `now`. Each input line is limited to 1,024 bytes including LF. Duplicate keys are refused.
2. Wait for the exact `unlock_required` state before sending any unlock input. [Pinned restore](../../brain/catalogue_pin.py) reaches this point only after checking the selected encrypted slot and confirmed latest head against the supplied fingerprint. A blocked first phase receives no key. A trusted controller must enforce its own deadline.
3. Only after this request send the second bounded JSON line with the sole field `unlock` containing the generated canonical Fernet key. Close the input pipe. The underlying restore authenticates the sealed envelope and compares the current head again.
4. Require the final `quarantined` state, zero active bindings, zero resumed jobs and exit code 0. Inspect the generated `quarantine/quarantine.sqlite` using the protected test path. The application never authorizes a new writer or starts the assistant. Never use a restored copy as an active database automatically.
5. A blocked result, timeout, unexpected output or nonzero exit means stop. Preserve incomplete recovery directories and current witness state for review, especially if `RECOVERY-INCOMPLETE` exists. Never overwrite an earlier result, guess the newest slot or retry from an older witness. Interrupted restore after state advancement needs explicit reconciliation outside this archive.

The test independently checked encrypted headers, SQLite integrity, empty binding and outbox tables, the corrected value at revision 2 and a revision 3 deletion marker without a value. It rejected a swapped witness, old pair under the current fingerprint, damaged ciphertext, bad approval, duplicate fields, hard links, a leftover WAL, loose execution, missing dependencies, invalid keys and existing destinations. Replacing the witness with the later deletion after the unlock request stopped recovery without overwriting that witness. These observations do not establish safety against a hostile local filesystem or simultaneous rollback of all trust inputs.

## Reproduce on Windows

Run from the project root. The fixture generator uses the existing project environment and [test-only SQLCipher driver](../2026-10-12-memory-hardening/README.md). The volume must support hard links. The first two commands prepare dependencies and require downloads on an empty cache. They leave ignored local runtime and wheel directories. No change to the default Python or Windows registry is needed.

```powershell
uv python install cpython-3.12.14-windows-x86_64-none --install-dir review/2026-12-14-catalogue-host/.trial-runtime --no-bin --no-registry --no-cache --no-config --no-progress
.\.venv-ui\Scripts\python.exe -I -B -m pip --isolated download --disable-pip-version-check --no-input --require-hashes --only-binary=:all: --index-url https://pypi.org/simple --retries 1 --timeout 20 -r review/2026-12-14-catalogue-host/windows-recovery.txt --dest review/2026-12-14-catalogue-host/wheels
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-14-catalogue-host/check_host.py -v
```

The last command uses local wheels with [pip hash verification](https://pip.pypa.io/en/stable/topics/secure-installs/), creates a new environment without pip in the recovery interpreter, and checks that only four distributions are installed. It verifies the archive against a clean rebuild before testing. The original service is removed before starting recovery. The test environment and generated records are discarded. See [Python ZIP applications](https://docs.python.org/3.12/library/zipapp.html), [isolated execution](https://docs.python.org/3.12/using/cmdline.html#cmdoption-I), [SQLite snapshots](https://sqlite.org/backup.html) and [SQLCipher runtime checks](https://www.zetetic.net/sqlcipher/sqlcipher-api/#pragma-cipher_version).

For the next qualification, prepare a genuinely separate clean machine, independent latest-state and fingerprint storage, and a separately controlled unlock source. Start with invented records only. A stale or missing trust source must still prevent recovery. No live authorization, remote storage or billing decision follows from this local exercise.
