# LYA qualification review · 13 December 2026

The owner chose synthetic cross-device work first. Private records stay local. Antigravity received selected code excerpts and requirements for the fixes below. Its code was reviewed and integrated locally. No credentials, local settings, recordings or private records were included in those briefs.

## Roadmap review

This is a coverage review of the [delivery order](../2026-10-11-system-architecture/FINAL-ROADMAP.md#the-order-to-implement), [vision](../../LYA_VISION.md) and selected current paths. Earlier studies and feature reports are dated evidence. Only the runs described below were checked here.

| Order | Current evidence | What remains |
| --- | --- | --- |
| 1. Placement | The owner selected the [Obsidian, Notion and Telegram plan](../../cloud/portable_notes/README.md). [Notion page inspection](../2026-12-14-notion-inspection/README.md) is qualified offline. The [current assessment](../2026-12-13-portable-notes/README.md) verifies two of twelve requirements. | Confirm no-charge service limits, synthetic handoff, separate backup and independent custody. Oracle recovery is no longer a prerequisite. |
| 2. Timing | [Generated speech over loopback](../2026-12-14-voice-timing/README.md) measured recognition, model load, first and final audio, CPU and working set. | Measure real endpointing, transport, queueing, retrieval, provider inference and audible playback with cold and warm workers. |
| 3. Identity | Signed synthetic phone sessions and injected desktop approval. | Confirm the two real identity paths and expiry behavior with the owner. |
| 4. Storage | Temporary encrypted authority, bounded journal, HTTP tests and [two-generation retention](../2026-12-13-generation-retention/README.md). | Qualify the target host, production engine, total storage growth and resource limits. |
| 5. Recovery | [Automatic catalogue publication](../2026-12-13-catalogue-publication/README.md), [fresh-process recovery](../2026-12-13-recovery-drill/README.md) and [recovery from a separate Python installation](../2026-12-14-catalogue-host/README.md) cover a retained fingerprint and simulated source losses. [Paired local recovery](../2026-12-15-paired-recovery/README.md) rejected older or mixed desktop and Markdown archives against a separate current record. [Portable recovery](../2026-12-16-offline-pair/README.md) recovered a corrected pair after local version database loss and reproduced stale recovery after simultaneous fingerprint rollback. | Verify independent latest-state survival, actual key custody and restoration on a separate clean machine before valuable writes. |
| 6. Devices | Desktop workflow and phone HTTP service share a generated store on one computer. [Isolated Telegram processes](../2026-12-14-phone-access/README.md) checked setup, correction, removal and terminal revocation with simulated storage. [Phone suggestions](../2026-12-15-phone-suggestions/README.md) reached a local review and separate publication in simulation. The [operator pipe](../2026-12-15-telegram-operator/README.md) matched the installed CLI request format offline. [Desktop approval tests](../2026-12-16-desktop-review/README.md) checked a generated owner session through a real subprocess. | Check remote pairing, laptop-off recall, correction and deletion on actual devices. Laptop-hosted Phone Chat has a different session path. |
| 7. Answers | Synthetic context boundaries and [84 questions on local notes](../2026-12-14-multilingual-recall/README.md). On 42 held-out phrasings the frozen experiment scored 32. The desktop exposed the required excerpt on 10 of 27 factual questions. | Qualify new subjects, natural notes, relative dates, private retrieval and actual answers with independent human review. |
| 8. Latency | [Streamed and buffered responses](../2026-12-14-voice-timing/README.md) used the same local voice, generated questions and fixed answers. [Paired recognition](../2026-12-15-recognition/README.md) attributed 80% of the current recognizer's measured time to encoding on seven exact pairs. [Six CPU threads](../2026-12-15-cpu-threads/README.md) reduced median paired time by 392 ms on nine exact pairs with varying gains. | Compare actual audible output and complete answers on devices with recognition, quality and memory limits held constant. |
| 9. Export and files | [Offline synthetic note tests](../../cloud/portable_notes/README.md) exercise the active Obsidian reader, durable queue, simulated Notion updates and the actual Telegram CLI against loopback through correction and removal. [Process exit tests](../2026-12-15-handoff-restart/README.md) resumed interrupted Telegram handoffs after checking the local queue. [Local recovery](../2026-12-14-local-notes/README.md) restored generated desktop and Markdown notes under a fresh local key. [Read-only verification](../2026-12-16-provider-readback/README.md) compared the local receipt with simulated Notion and Telegram state. | Verify independent backup custody, approved live readback, provider handoff and device access. History erasure and private data export are outside the sample. |
| 10. Tasks | [Routine drafts](../../docs/guides/LYA_ROUTINE_SETUP.md) and [synthetic job recovery](../2026-12-14-job-recovery/README.md) exercise explicit approval and process loss before or after a receipt commits. | Verify actual owner delegation, protected provider evidence, supervision and authorized delivery. Unconfirmed outcomes remain blocked. |
| 11. Voice | Automatic capture has a bounded exit in sustained noise. [Stop and immediate retry](../2026-12-16-stop/README.md) reproduced the sign-in prompt during a valid but busy session on loopback. | Check wake, continuation, interruption, Stop, quiet speech and nearby speakers on devices. Continuous voice and native iPhone actions remain optional. |
| 12. Maintenance | [Restart after two controlled worker exits and a 23-turn run with durable receipts](../2026-12-14-maintenance-restart/README.md) in temporary stores. | Repeat load, restore, upgrade and rollback drills against the chosen environment. |

Desktop startup, visual acceptance, screen interaction, provider access, the [Telegram prototype](../2026-12-06-telegram-serverless/README.md) and deployment remain outside these results. Enrollment remains deferred. Preserve existing interaction, voice, model and startup choices.

## Shared memory

A failed publication followed by an early retry reproduced HTTP 400. The browser releases its request ID on that status. [The service](../../brain/shared_memory.py) now reports uncertainty while it cannot confirm the journal and latest-state record. An HTTP 503 keeps the ID in the open client. Reconciliation still needs explicit approval. Reloading can lose a pending ID. See the [operator guide](../../docs/guides/LYA_SHARED_MEMORY.md).

The [three loopback cases](../../test_shared_memory_http.py) passed. A repeated write returned 503 until explicit reconciliation, then succeeded with one receipt and one revision. Reusing the ID for changed content was refused. An expired proof prevented correction until a fresh synthetic signature arrived. The desktop observed the update and later removal. Reopening the service retained the corrected value. A reserved latest-state record prevented dispatch. No model invocation or public conversation history was needed for these commands.

The [14 existing checks](../2026-10-22-shared-memory/windows-20261213-http-retry.json) and [seven client checks](../2026-12-13-shared-memory-readiness/client-retry-final.json) passed separately. This is local evidence with synthetic keys, temporary files and Windows hard links. Use the project's SQLCipher test driver and a temporary directory on a volume supporting hard links.

## Phone capture

The [owner's comparison](../2026-12-11-voice-comparison/README.md) recorded prolonged listening in a crowd. The [laptop-hosted phone client](../../cloud/mobile.html) offers the existing Send voice button after eight seconds of detected activity. The automatic end detector continues running. If activity remains unresolved at the existing 120-second recording limit, the client releases the microphone, discards the unfinished recording and pauses with Noisy room guidance. Silent rotation still rearms. The eight-second threshold is a provisional usability choice.

[Six simulated checks](../2026-12-13-phone-capture/check-capture.mjs) and five earlier client tests passed. They cover button timing, explicit send, natural completion, silence, timeout, stale clicks and mode boundaries. They do not measure real recognition, identify a speaker or exclude background voices. Repeat the owner's quiet and crowd trials before accepting this change.

## Desktop context

The direct sleep handler previously ran before the session-clear branch. An older test invoked the Windows sleep command during initial verification. Suspension was not confirmed. Both affected tests now mock the device, and [the workflow](../../brain/workflow.py) clears temporary state before dispatch even when sleep fails. Power intent and execution remain unchanged. A separate stale test assumed every general project question was private. It now compares against ordinary chat, checks a saved canary stays out of public calls and verifies explicit private routing. Product routing was unchanged.

The selected 46 context, answer, project-memory and power checks passed with subprocess creation blocked. Another 45 checks covered phone timing, startup, conversation, voice, OCI retry and readiness. These selections overlap other historical reports and should not be summed into a unique project-wide test count.

## Voice stream baseline

The [local benchmark](stream_baseline.py) uses temporary pairing, real loopback HTTP and a synthetic model delivering a fixed answer with two generated silent WAV clips. Timings start before POST and include the new connection, server work and client packet validation. The [parser checks](check_stream.py) reject incomplete, reordered, oversized and malformed results. Python's [performance counter](https://docs.python.org/3/library/time.html#time.perf_counter_ns) measures elapsed time. A separate [allocation trace](https://docs.python.org/3/library/tracemalloc.html#tracemalloc.get_traced_memory) avoids adding its overhead to the latency statistics.

Both runs completed all 84 requests each. In the initial run warm first audio had a 6.868 ms median and 30.689 ms p95. The [saved repeat](stream-results.json) includes three first requests on separate sessions, 60 warm requests and 21 allocation-probe requests. Each request used a new connection. Percentiles use the median and nearest-rank p95 for successful warm responses, with failed attempts counted separately.

| Warm response milestone | Repeat p50 (ms) | Repeat p95 (ms) |
| --- | ---: | ---: |
| Text packet | 6.717 | 28.294 |
| First audio packet | 8.104 | 29.489 |
| Last audio packet | 9.564 | 30.492 |
| End of response | 11.221 | 32.378 |

Peak traced Python allocations were 159,610 bytes during the separate probe. This excludes native memory and prior allocations. Client and server share one process. The first request per session excludes interpreter startup and model loading. No real speech, ASR, generation, network path to a phone or playback was measured. These results cannot establish the cause of the owner's delay or support a model change.

## Reproduction

Use the existing project Python environment at the repository root. Use only the listed selections. Other historical tests may operate real devices or stores.

```powershell
$python = '.\.venv-ui\Scripts\python.exe'
& $python -I -B review/2026-12-13-project-review/check_context.py
& $python -B review/2026-12-13-project-review/check_stream.py
& $python -I -B review/2026-12-13-project-review/stream_baseline.py
& $python -B -m unittest test_mobile_timing test_mobile_startup test_mobile_conversation test_mobile_voice test_oci_boot_retry test_shared_memory_readiness
node --test review/2026-12-13-phone-capture/check-capture.mjs review/2026-12-10-phone-voice-speed/check-client.cjs
node review/2026-10-22-shared-memory/check_client.cjs "review/2026-12-13-project-review/client-$([guid]::NewGuid()).json"
```

## Source-loss rehearsal

A fourth [HTTP case](../../test_shared_memory_http.py) now exercises the desktop writer, phone correction and full catalogue restore in one sequence. It seals a synthetic snapshot explicitly after each acknowledged change. It preserves a consistent copy of the pre-loss latest-state database separately from the snapshots and keeps the generated unlock in memory. Only the disposable service directory is removed. The simulated identity fixtures survive.

The older snapshot presented with its own valid digest was refused before creation of the destination. The current snapshot opened in quarantine with zero active bindings and zero resumed jobs. The old writer and an expired phone proof were refused. A fresh signed fixture reactivated one existing binding. The desktop read the corrected value, then observed removal through the phone HTTP API. Neither client needed public conversation history or inference. The first draft misplaced a receipt assertion after fixture cleanup. Moving it back to the retry case allowed all four cases to pass together.

The same-machine copy and unlock remain vulnerable to joint loss or rollback. No independent service or real key was involved. The explicit snapshots do not establish automatic catalogue publication on every write. Confirm those properties before enabling personal memory. The [current placement assessment](../2026-12-13-portable-notes/README.md) supersedes the [older Oracle plan](../2026-10-21-oracle-recovery/placement-plan.md).

Nine [latest-state tests](../../test_memory_recovery_latest.py) and five [cold-recovery tests](../../test_memory_recovery_host.py) also passed. These include partial publication, competing writers, verification failure, crash boundaries and an isolated Python process restoring from a newly built code-only ZIP. Run with the same local test environment as above.

```powershell
@'
import sys, tempfile, unittest
from pathlib import Path
root = Path.cwd()
sys.path[:0] = [str(root),str(root / 'review/2026-10-13-memory-linux'),str(root / 'review/2026-10-12-memory-hardening/.drivers')]
with tempfile.TemporaryDirectory(prefix='.recovery-',dir=root) as folder:
    tempfile.tempdir = folder
    suite = unittest.defaultTestLoader.loadTestsFromNames(['test_memory_recovery_latest.LatestRecoveryChecks', 'test_memory_recovery_host.RecoveryHostChecks'])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
'@ | .\.venv-ui\Scripts\python.exe -I -B -
```

A syntax-only pass over 262 Python files directly under the repository root, brain, cloud, desktop, security, storage, tools and skills passed with SyntaxWarning treated as an error after correcting an escaped Windows path in the [backup test docstring](../../test_schedule_b2_backup.py). It did not execute the backup task or discover tests in historical folders.

For all four encrypted HTTP cases, use this isolated temporary root with the local driver. The [14-case workflow recheck](../2026-10-22-shared-memory/windows-20261213-workflow-recheck.json) also passed after the context repair. Repeat that selection with `review/2026-10-22-shared-memory/check.py --name UNIQUE-RUN-NAME` and preserve earlier reports.

```powershell
@'
import sys, tempfile, unittest
from pathlib import Path
root = Path.cwd()
sys.path[:0] = [str(root),str(root / 'review/2026-10-12-memory-hardening/.drivers')]
with tempfile.TemporaryDirectory(prefix='.http-memory-',dir=root) as folder:
    tempfile.tempdir = folder
    suite = unittest.defaultTestLoader.loadTestsFromName('test_shared_memory_http')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
'@ | .\.venv-ui\Scripts\python.exe -I -B -
```
