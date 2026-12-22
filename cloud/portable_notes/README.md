# LYA storage without Oracle

The owner selected Obsidian, Notion and Telegram on 13 December 2026. Work within a zero-subscription budget. Existing Oracle-specific clients and tools remain historical or optional paths for older setups. The new note route needs no Oracle host, account, key or SDK.

See the [current readiness assessment](../../review/2026-12-13-portable-notes/README.md) for account, device and backup checks that remain open.

## Where information belongs

| Location | What works here | Boundary |
| --- | --- | --- |
| Encrypted Windows store | [Desktop storage](../../storage/store.py) keeps person-scoped data in `lya.db.enc` in `LYA_DATA_DIR` or, by default, `%LOCALAPPDATA%\LYA`. | Keep private memory here. Do not copy the database, credentials, identity records or logs into the other systems. A standalone encrypted database file does not establish recoverability on another device. |
| Obsidian | [LYA's local reader](../../brain/obsidian.py) searches Markdown under Projects, Decisions and Known Fixes in the configured knowledge vault. | These files are [plain text](https://help.obsidian.md/Files+and+folders/How+Obsidian+stores+data). The desktop app is free and [official Sync is an optional paid service](https://obsidian.md/pricing). Use local files without a paid dependency. |
| Notion | The [adapter](notion.mjs) checks one designated paragraph, updates it and verifies the result. Only the synthetic garden note is eligible. | Tested with simulated HTTP. The chat connector grants no runtime access to LYA. The [Free plan](https://www.notion.com/pricing) has limits that depend on workspace membership and usage. |
| Telegram | The [handler](tgcloud/handlers/message.js) looks up the current sample revision for the configured owner. | Tested with simulated key-value storage. [Telegram Serverless](https://core.telegram.org/bots/serverless/) requires bot activation. Account access, no-charge operation and delivery remain unverified. Keep private memory and approvals out of bot chats. |

## How the laptop stores a note

[Desktop storage](../../storage/store.py) opens SQLite in memory, decrypts the existing database there and writes an encrypted replacement after changes. The [Windows key protection](../../security/vault.py) ties access to the local user context. Copying the database alone to a new computer does not guarantee recovery.

[Obsidian recall](../../docs/guides/LYA_OBSIDIAN_RECALL.md) reads a separate folder selected by `LYA_OBSIDIAN_VAULT`. A desktop memory entry does not automatically become a Markdown note. Neither folder is watched for upload by this pilot. The [15 December rehearsal](../../review/2026-12-13-portable-notes/rehearsal-2026-12-15.json) used a temporary vault, confirmed a correction and removal in simulated services and revoked the test identity. Private records stayed outside the trial.

## What removal means

In the [15 December rehearsal](../../review/2026-12-15-note-retention/README.md), removal deleted the temporary Markdown note, replaced the simulated Notion paragraph with a removal marker and changed future Telegram replies. Revocation stopped further lookups. Two earlier replies, a generated owner identifier, the final revision and the revoked switch remained in the simulator. The phone suggestion run also retained two proposal numbers. [Notion Free has seven days of page history](https://www.notion.com/help/duplicate-delete-and-restore-content). Keep content that requires complete deletion out of this route.

## Recovering local notes

The desktop recovery controls can save selected notes to an encrypted `.lya-notes` file. Obsidian files need a separate backup. The [Windows rehearsal](../../review/2026-12-14-local-notes/README.md) restored both kinds of generated notes using distinct keys. The experimental Markdown export is restricted to a temporary test workspace. Neither path automatically copies the laptop's contents to another device. See [Obsidian's backup guidance](https://obsidian.md/help/backup).

The [joint restore rehearsal](../../review/2026-12-15-paired-recovery/README.md) checked both encrypted selections against a single latest-version record. A mixed or outdated pair was refused before key retrieval. Both outputs were published together to a new temporary directory. Losing the laptop could also lose the version record in this exercise. Independent key and backup custody remain open.

The [16 December recovery test](../../review/2026-12-16-offline-pair/README.md) restored both corrected selections after the original test folders and version database were gone. A controller on the same computer held the latest fingerprint separately and supplied each generated key on request. When the fingerprint and archives were all rolled back, both old values returned. Keep the current fingerprint under independent protection and keep keys separate from the archives. Recovery on another device remains unverified.

## Run without connecting accounts

### Rehearse creation, correction and removal

Run `npm --prefix cloud/portable_notes run demo` from the project root. The [default command](pilot.mjs) creates a temporary vault and queue. It uses the [active Python reader](read_demo.py) to check each local change, then tests the queue, simulated Notion paragraph and Telegram task and handler with an in-memory SDK. A successful [report](../../review/2026-12-14-portable-workflow/windows.json) shows blue planters, green planters and removal, with `liveServices` false. The [rehearsal](rehearse.mjs) cleans up the temporary files on normal completion. It never uses the configured knowledge vault or sends requests to either service.

### Inspect an approved sample page without writing

The [inspection command](pilot.mjs) accepts `--inspect-synthetic`. A trusted controller must supply only `approved`, `syntheticOnly` and `notion` as defined below on a noninteractive pipe. This mode uses external reads with a real credential and requires separate authorization. It returns a matched revision, a block or a retry delay. Only revision 0 represents the initial ready marker. It does not write, inspect the vault or contact Telegram. The ordinary demo needs no credential.

Use the generated `syncDraft` with one plain title and one paragraph. The [page and child checks](../../review/2026-12-14-notion-inspection/README.md) stop on publication, mismatched metadata, extra content or an incomplete list. Review [sharing and inherited permissions](https://www.notion.com/help/sharing-and-permissions) separately. A missing public link cannot prove exclusive access.

### Controller interface for a separately approved trial

Live delivery is disabled by default. No live trial has been authorized or run. A trusted controller can invoke `pilot.mjs --deliver-synthetic` with a single UTF-8 JSON object on a noninteractive pipe, at most 16 KiB. This mode can change external state. Confirm no-charge access, an isolated test paragraph, an owner-bound test bot and permission for the precise destinations first. Keep tokens out of the shell command, user notes, logs and source files. Use only the following fields.

| Field | Meaning |
| --- | --- |
| `approved`, `syntheticOnly` | Both must be boolean true. These flags convey the caller’s decision. They cannot verify owner consent. |
| `vault`, `directory` | Separate canonical absolute local paths to a dedicated sample vault and queue. Use trusted, non-overlapping folders. The queue's parent must already exist. |
| `revision`, `create`, `resume` | Select 1, 2 or 3 explicitly. Set the boolean `create` only for the first run of 1 with a new queue. Use false on retries. Set the boolean `resume` only after reviewing a blocked Notion state. |
| `notion` | Object with `pageId`, `blockId` and `token`. The single paragraph must be prepared with the ready marker. |
| `telegram` | Object with `appId` and matching CLI `token`. See the bot initialization requirements below. |

The [source reader](vault_source.mjs) recognizes only the exact generated `Projects/harbor.md` under the test vault, with LF or CRLF. Revision 3 requires an absent file and the original parent folders. The [delivery controller](vault_delivery.mjs) binds their identities to the queue and rechecks the sample before each provider request and after delivery. A missing folder, replacement vault or an arbitrary note cannot request deletion. Use one trusted writer per paragraph. A change between inspection and a remote write can still race with delivery.

Exit 0 indicates a successful rehearsal or confirmed handoff. Exit 1 reports an unfinished handoff. Inspect `state`, `notionState`, `notionConfirmed` and `retryAt` (Unix milliseconds). On `source_changed`, an earlier write may have reached the service. Inspect the current sample and paragraph, honor the retry deadline, then submit the intended revision against the same queue. A blocked queue requires explicit review. Exit 2 indicates a stopped command. Inspect the queue and provider state before retrying any uncertain operation. There is no automatic retry worker or deployment.

### Check an interrupted transfer offline

A trusted controller can invoke [pilot.mjs](pilot.mjs) with `--status-synthetic` and pipe one UTF-8 JSON object up to 16 KiB. Use exactly `approved` and `syntheticOnly` set to true, the original `vault` and `directory` paths, and the original `pageId`, `blockId` and `appId`. Do not supply credentials. This mode opens the existing local queue read-only and checks the generated sample. It never contacts either service or submits a retry.

The result reports the requested revision in `desired`, the last Notion confirmation in `notionConfirmed`, a Notion deadline in `retryAt`, and the last Telegram attempt in `telegramRevision`, `telegramState` and `attempt`. The overall `state` takes precedence over older individual results.

| Local state | Interpretation |
| --- | --- |
| `recorded` | Both confirmations were recorded for this revision. Exit 0. Current remote access and phone readback are separate checks. |
| `empty`, `notion_pending`, `notion_waiting`, `notion_blocked` | No revision staged or first provider unfinished. Respect the deadline and review any block before retry. |
| `telegram_pending`, `telegram_uncertain`, `telegram_retry` | A current receipt is missing or the outcome is unknown. Let any running attempt finish. After review, repeat the authorized delivery with the same revision and queue, with `create` false. |
| `telegram_blocked`, `telegram_superseded` | Investigate bot access and the current revision. Do not reset remote state. |
| `source_changed` | The original sample no longer matches. Review the vault and staged revision before acting. |

An unfinished status exits 1. Invalid requests or inaccessible queues exit 2. Older paired queues without a Telegram receipt remain unconfirmed until a matching reply is recorded. See the [process exit results](../../review/2026-12-15-handoff-restart/README.md).

### Compare a recorded revision with both providers

A recorded delivery is a historical receipt. The [verification command](verify_pipe.mjs) checks whether the generated sample still matches at each location when read. This command contacts both services with real credentials when configured. It requires separate authorization for the specific destinations. It never repairs a mismatch, changes the queue, publishes code or sends chat messages.

A trusted controller can invoke `node cloud/portable_notes/verify_pipe.mjs --verify-synthetic`. Pass one compact UTF-8 JSON object of at most 16 KiB through noninteractive standard input. Keep credentials out of command arguments, files, notes and logs. Use exactly these fields.

| Field | Required value |
| --- | --- |
| `approved`, `syntheticOnly`, `noChargeConfirmed` | Each must be the boolean true after authorization and confirmation of no-charge access |
| `vault`, `directory` | Original absolute local paths for the disposable vault and the separate queue |
| `revision` | Approved integer 1, 2 or 3, matching the latest recorded handoff |
| `notion` | Object with only `pageId`, `blockId` and the dedicated `token` |
| `telegram` | Object with only `appId`, the dedicated `token` and `ownerId` as a canonical positive decimal string |

The [comparison](verify_handoff.mjs) checks the original local binding, sample and receipt. It then reads the designated Notion page and paragraph. A match permits a Telegram management request running only the [read task](operator/tasks/readRevision.js) and [inspection helper](operator/lib/inspectSample.js). This submits the generated verification code and expected owner identifier to the configured bot service. Reads check owner and active access before and after the revision lookup. Local changes detected between requests stop the check.

- Exit 0 with `matched` and the revision means the sequential observations agreed. A real phone read, inherited page permissions, concurrent changes and backup integrity remain separate checks.
- Exit 1 with `local_mismatch`, `notion_mismatch` or `telegram_mismatch` means review the local receipt and expected revision. A pending receipt must be reconciled separately. Never reset provider state to force agreement.
- Exit 1 with `blocked`, `notion_blocked` or `telegram_blocked` requires review of the approved inputs, access or target. For `notion_retry` respect `retryAfter` in seconds. For `telegram_retry` wait and recheck availability before another authorized attempt. No automatic retry runs.
- Exit 2 indicates the command or input could not be processed.

For a safe offline check, run `node --test cloud/portable_notes/check_read_task.mjs cloud/portable_notes/check_verify_handoff.mjs` from the project root. See the [Windows evidence](../../review/2026-12-16-provider-readback/README.md).

### Setup and checks

From the project root, use Node 22.23.2 and the project Python environment. This Node version reports an experimental warning for the built-in SQLite driver. The CLI transport test requires the development dependency in the [lockfile](package-lock.json). On a fresh checkout, install it once with `npm ci --prefix cloud/portable_notes --ignore-scripts --no-fund --no-audit`. Running the tests afterwards needs only loopback access and uses fake credentials.

```powershell
node cloud/portable_notes/preview.mjs
node cloud/portable_notes/preview.mjs --revision=2
node cloud/portable_notes/preview.mjs --revision=3
node --check cloud/portable_notes/tgcloud/handlers/message.js
node --check cloud/portable_notes/tgcloud/tasks/publishSample.js
npm --prefix cloud/portable_notes test
.\.venv-ui\Scripts\python.exe -I -B cloud/portable_notes/check_vault.py
```

The [preview](preview.mjs) prints JSON to the console. It has no file or network destination. The display draft in `notion` uses multiple blocks. A separate `syncDraft` contains only the ready marker for a dedicated paragraph. Creating either page requires separate authorization. The [sample module](tgcloud/lib/sample.js) limits rendered content to these revisions.

| Revision | Obsidian test vault | Notion paragraph | Telegram lookup |
| --- | --- | --- | --- |
| 0 | No file | Ready marker | No note reply |
| 1 | Blue planters | Blue planters | Blue planters |
| 2 | Green planters | Green planters | Green planters |
| 3 | Test file removed | Removal marker | Removal notice |

Removal changes the current view. It does not erase Notion history, prior Telegram messages or backups. No watcher reads or modifies the real vault.

## How the synthetic export works

1. An authorized caller supplies the approved page and block identifiers, an in-memory token and the transport to [makeNotionAdapter](notion.mjs). The adapter requires explicit approval and synthetic-only mode. It checks [page metadata](https://developers.notion.com/reference/page) and the complete [child list](https://developers.notion.com/reference/get-block-children) before and after updating the only paragraph. It uses the [Notion block API](https://developers.notion.com/reference/update-a-block) with version `2026-12-01`, rejects redirects, bounds each response to 64 KiB and sets a ten-second request timeout.
2. [openExport](export_queue.mjs) creates a new local state directory only on explicit initialization. Keep it in a trusted local directory outside any vault or synchronized folder. `status.sqlite` stores the destination hash, revision numbers, attempted writes, retry metadata and the latest paired Telegram attempt. `worker.sqlite` serializes Notion delivery. Neither file needs a copy of the note or token. The tests create and remove these files in a temporary directory.
3. `stage` requires the exact generated Markdown and explicit approval. Revision 3 takes a null value. `deliver` sends only the latest staged revision at the time the write is reserved. It checks the remote value, records the attempt before sending and verifies by reading back. A lost response can be reconciled after reopening. If a change arrives after a write starts, another delivery is needed. There is no background worker.
4. Temporary errors use increasing delays and respect [Notion retry guidance](https://developers.notion.com/reference/request-limits). Six failed attempts block further delivery pending explicit review. Resuming retains the outstanding wait. A different block, unknown text or permanent permission error also stops writes. Use a single writer because a concurrent edit between the read and update could still be overwritten.
5. [Telegram revision handling](tgcloud/lib/revisions.js) uses consistent reads and atomic compare-and-swap on `notes:harbor:revision`. An authorized setup would initialize this key to numeric zero, configure a positive numeric `owner_id` separately and explicitly set `notes:harbor:enabled` to boolean true. Both [the task](tgcloud/tasks/publishSample.js) and [the message handler](tgcloud/handlers/message.js) check the enable switch and owner. No chat command can update the revision. The [receiver](tgcloud/lib/receive.js) handles only `/start` and `/note harbor` in the owner's private chat. The [earlier chat prototype](../../review/2026-12-06-telegram-serverless/README.md) remains separate.

## Phone suggestions for the generated note

Run `npm --prefix cloud/portable_notes run demo:phone` to rehearse a correction and removal offline. It creates a temporary vault, uses simulated decisions and never loads account credentials. The default lookup handler stays read-only. The [optional staged project](stage_bot.mjs) named `suggestions` adds just three commands.

| Private test chat | Proposal for desktop review |
| --- | --- |
| `/suggest harbor green 1` | Change the blue sample at revision 1 to the green sample at revision 2. |
| `/suggest harbor remove 1` | Remove the blue sample at revision 1. |
| `/suggest harbor remove 2` | Remove the green sample at revision 2. |

Chat can propose a change only. The first suggestion for a revision remains pending until the base changes, even after a declined review. The [review controller](phone_review.mjs) uses the local status request fields as its route, a separate operator object with operation `review-1` or `review-2`, and trusted transport and approval callbacks. Use only the dedicated disposable vault with one writer. No general vault editor or live approval UI is connected.

The local preview shows exactly what would change. A decline leaves the file intact. A successful local decision leaves the earlier publication in place until a separately approved delivery. See the [phone-to-desktop rehearsal](../../review/2026-12-15-phone-suggestions/README.md) for revocation, conflict and recovery limits.

### Desktop approval in the Windows rehearsal

The [desktop controller](desktop_review.py) exposes `review_suggestion` to trusted code only. Supply a synthetic Windows [drill](../../storage/markdown_recovery.py) with an active generated owner, an independent verifier and exclusive use of the temporary profile, vault and queue. The caller supplies a trusted absolute Node executable path, the recorded destination identifiers, owner, bot credential and base revision. A provider read requires both explicit permission and confirmation of no charge. Never put the credential in a command, log or chat. The [offline test](../../test_desktop_review.py) intercepts both provider reads with generated values.

The desktop challenge covers the exact current and proposed Markdown, file, delivery attempt, revisions and a fingerprint of the route. A correction requires `memory_write` and removal requires `memory_forget`. After the second read, the decision must still match the preview and the same active owner session within 120 seconds. One approval permits at most one local change.

| Result | Operator action |
| --- | --- |
| `local_change` | Inspect the local file. Publication requires separate approval. |
| `declined` or `blocked` | Stop. Check the review, session and receipt before a new request. |
| `retry` | The provider read failed. Start a fresh review only when appropriate. |
| `uncertain` | Inspect the local note and receipt before any further action. Never replay automatically. |

The [Windows report](../../review/2026-12-16-desktop-review/README.md) describes the simulated verifier, timing limits and remaining live checks.

## Owner setup and revocation

The [operator task](operator/tasks/controlSample.js) separates preparation from activation. The offline demo exercises both steps with a generated owner and finishes with terminal revocation. A prepared or revoked bot cannot look up notes. The receiver rechecks access immediately before sending a note reply. Revocation cannot recall earlier messages or guarantee cancellation of a send already in progress.

### Operator input

Only an authorized controller for a dedicated test bot may invoke [operator_pipe.mjs](operator_pipe.mjs) with `--synthetic-operator` and exactly one of `inspect`, `prepare`, `enable` or `revoke`. Running it with real credentials contacts Telegram and can change state. No live operation has been authorized. Use [offline tests](../../review/2026-12-15-telegram-operator/README.md#checks) for development.

The controller supplies one compact UTF-8 JSON object serialized by `JSON.stringify` on a noninteractive input pipe, up to 16 KiB. Do not type or save tokens in scripts, history, logs or notes. Use exactly these fields.

| Fields | Requirement |
| --- | --- |
| `operation` | Exact match for the selected command argument. |
| `approved`, `syntheticOnly`, `noChargeConfirmed` | Boolean true after separate authorization and account checks. These declarations cannot verify consent or cost. |
| `appId`, `token` | Independently selected app ID and matching CLI token for a dedicated test app. |
| `ownerId` | Independently verified test owner number as a positive decimal string, without leading zeros, within the safe integer range. Telegram receives this number. |

Exit 0 reports an inspected state or a confirmed requested transition. Read the returned `state` even on success. Exit 1 reports a blocked, incomplete or uncertain outcome. Exit 2 indicates the controller stopped. If delivery is uncertain, inspect before retrying. Only `revoked` confirms terminal revocation. The [Windows report](../../review/2026-12-15-telegram-operator/README.md) covers disclosure boundaries and compatibility with the pinned CLI.

Use the [separate local source trees](stage_bot.mjs) for review. Only the handler and its three helper files belong in the lookup project. The operator task is private to the operator project. Neither project contains deployment state. The [operator contract and Windows checks](../../review/2026-12-14-phone-access/README.md) explain the limits. No operator invocation with real identities or live bot has been authorized.

## Handoff from desktop to Telegram

[openSampleSync](sync.mjs) combines both providers. It takes an approved synthetic configuration with a fresh directory, Notion page and paragraph IDs, a Notion token, a separately pinned Telegram app ID and its CLI token. The caller supplies a trusted fetch implementation. No application startup code invokes this library. The [transport test](check_transport.mjs) is an executable example with generated values.

- The queue binds both destinations into a single hash. Start a new state directory for this paired route. Existing single-provider state cannot be silently redirected.
- Call `stage(revision, markdown, true)` and then `await sync()`. Always close the handle after delivery. `notionStatus()` describes one provider only. The combined return value `confirmed` requires the matching Telegram receipt and an unchanged local revision. No transaction spans the two services.
- On `waiting`, observe the persisted Notion retry deadline. On `retry`, retry the same staged revision later. On `pending` or `busy`, let the latest revision finish. Investigate `blocked` and `superseded` before proceeding. When a Telegram reply was lost, reopening and calling `sync()` checks the Notion paragraph again before repeating the idempotent Telegram task. A conflicting remote edit stops the handoff.
- [Telegram's CLI documentation](https://core.telegram.org/bots/serverless/) describes how `run` executes against real bot state with local project modules. The [sender](telegram_cli.mjs) uses pinned `@tgcloud/cli` 0.3.0 directly, never an unscoped package. Only the reviewed task and revision helper are staged, with SHA-256 checks after normalizing line endings. Re-review any module or CLI update before updating these pins. The CLI receives a dedicated environment and one numeric revision as the task argument. The Notion token stays out of the child. CLI credentials stay out of task arguments and files.
- After a successful transfer a deployed handler could look up the last delivered revision without calling the laptop or holding a Notion token. Telegram can show an older value while delivery is pending, including during removal. A powered-off laptop cannot submit new changes. Deactivation prevents future lookups while leaving previously delivered messages intact.

## Results on 14 December 2026

The [Notion inspection run](../../review/2026-12-14-notion-inspection/windows.json) passed 68 Node tests and one Python test. Windows denied the file symlink fixture. The [inspection tests](check_inspection.mjs) cover a published target, publication after a write, blocked delivery after restart and explicit review without a duplicate write.

The [owner control and isolated lookup run](../../review/2026-12-14-phone-access/windows.json) passed 60 Node checks and one Python check. The [earlier Windows run](../../review/2026-12-14-portable-workflow/windows.json) passed 46 Node checks and one Python check. Each skipped one file symlink check because creation was denied. Directory junction and hard-link checks passed. [Source](check_source.mjs) and [delivery](check_delivery.mjs) cases include edits during inspection and after a write, a different empty vault, a conflicting paragraph and reviewed retry. The [transport test](check_transport.mjs) read a temporary vault for all three revisions, using the installed CLI against loopback. The cloud APIs, device access and paid-plan limits remain outside these results.

## Results on 13 December 2026

All [35 Node cases](../../review/2026-12-13-portable-notes/windows.json) passed across [renderers](check.mjs), [queue](check_queue.mjs), [revision ordering](check_versions.mjs), [handoff](check_handoff.mjs) and [transport](check_transport.mjs). Both task and handler syntax checks and one [temporary vault test](check_vault.py) passed. A loopback HTTP server captured all three requests from the installed CLI and verified the module set, task arguments and returned revision. The current handler and task ran with an in-memory SDK substitute. The tests also covered restart after a lost Telegram reply, Notion rate limits and an external edit before retry.

Next verify one authorized synthetic page and its exact paragraph by reading back from Notion. Confirm the Telegram role, owner binding and no-charge availability before enabling a bot. Live provider behavior, device tests with the laptop off, independent encrypted backup and recovery still need qualification.
