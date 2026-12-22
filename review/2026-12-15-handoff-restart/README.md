# Interrupted note delivery on Windows

On 15 December a lost Telegram response and a matching confirmation left identical SQLite progress rows after closing two disposable queues. The in-process results differed. After restart only Notion's confirmation was available. [Recorded observations](windows.json) include both earlier rows and the new test results.

## Recovery behavior

The [queue](../../cloud/portable_notes/export_queue.mjs) now adds one [receipt row](../../cloud/portable_notes/paired_receipt.mjs) when an authorized paired route opens for delivery. Reopening an older queue preserves its first-provider history. Without a matching Telegram result the second provider remains unconfirmed. Standalone Notion queues need no receipt.

The [sender wrapper](../../cloud/portable_notes/sync.mjs) commits an uncertain attempt before dispatch. A conditional SQLite update accepts the result only while the same revision is requested and confirmed by Notion, the queue has no block or deadline, and that attempt remains current. The second update cannot finish the same attempt twice. This uses [SQLite transaction boundaries](https://sqlite.org/lang_transaction.html) without keeping the progress database locked during a network call. The earlier worker lock serializes Notion work. Telegram tasks can overlap. The bot's existing revision comparison prevents a delayed update from lowering a newer revision.

The [inspection command](../../cloud/portable_notes/README.md#check-an-interrupted-transfer-offline) checks the paired destination and vault identity against the same [read-only SQLite](https://nodejs.org/docs/latest-v22.x/api/sqlite.html) snapshot. Only fixed labels and numbers leave the command. A changed source prevents the summary from reporting a completed transfer. A subsequent change after the local check can still race with the result.

## Process exit test

The [test parent](../../cloud/portable_notes/check_restart.mjs) creates a temporary vault, queue and two simulated provider records. A [separate delivery process](../../cloud/portable_notes/restart_probe.mjs) exits during the Telegram call. The parent inspects the database through a fresh CLI invocation before issuing a new explicit delivery. Each retry rechecks the simulated Notion paragraph and invokes the synthetic bot task again.

| Interruption | Bot revision before recovery | After recovery | Cumulative Notion writes | Cumulative bot changes |
| --- | ---: | ---: | ---: | ---: |
| Creation before bot commit | 0 | 1 | 1 | 1 |
| Correction after bot commit | 2 | 2 | 2 | 2 |
| Removal after bot commit | 3 | 3 | 3 | 3 |

Each interruption produced `telegram_uncertain` and each explicit recovery produced `recorded`. An ordinary lost response produced `telegram_retry`. Both differ from a confirmed reply. A previous-format database with no receipt table remained byte-identical during inspection and required fresh confirmation. The [database tests](../../cloud/portable_notes/check_paired_receipt.mjs) cover stale attempts, revision changes, blocked and delayed work, repeated finishes and invalid inputs.

From the project root with the [pilot dependencies](../../cloud/portable_notes/README.md#setup-and-checks), run

```powershell
node --test cloud/portable_notes/check_paired_receipt.mjs cloud/portable_notes/check_restart.mjs
npm --prefix cloud/portable_notes test
.\.venv-ui\Scripts\python.exe -I -B cloud/portable_notes/check_vault.py -v
```

The full run passed 90 Node cases and one Python case. Windows denied creation of one file symlink fixture, which was skipped. Node 22.23.2 marks its built-in SQLite API experimental.

## Limits

This demonstrates controlled process exit and reopening on one computer with test providers. It does not demonstrate a power failure, independent storage, simultaneous atomic changes across providers, an always-running retry worker or remote device access. Telegram can retain an older revision during an outage. There is no automatic delivery. Existing cloud messages may remain even after removal. No real credentials, vault entries, device sessions or accounts were used.

Live qualification still needs no-charge account checks, approved synthetic destinations, operator setup, provider readback and observation on a separate phone with the laptop off. The [readiness assessment](../2026-12-13-portable-notes/README.md) remains unchanged.
