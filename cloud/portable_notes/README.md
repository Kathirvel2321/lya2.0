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

## Run without connecting accounts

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

1. An authorized caller supplies the approved page and block identifiers, an in-memory token and the transport to [makeNotionAdapter](notion.mjs). The adapter requires explicit approval and synthetic-only mode. It accepts only a plain, childless paragraph under that page. It uses the [Notion block API](https://developers.notion.com/reference/update-a-block) with version `2026-12-01`, rejects redirects, bounds each response to 64 KiB and sets a ten-second request timeout.
2. [openExport](export_queue.mjs) creates a new local state directory only on explicit initialization. Keep it in a trusted local directory outside any vault or synchronized folder. `status.sqlite` stores the destination hash, revision numbers, attempted writes and retry metadata. `worker.sqlite` serializes delivery. Neither file needs a copy of the note or token. The tests create and remove these files in a temporary directory.
3. `stage` requires the exact generated Markdown and explicit approval. Revision 3 takes a null value. `deliver` sends only the latest staged revision at the time the write is reserved. It checks the remote value, records the attempt before sending and verifies by reading back. A lost response can be reconciled after reopening. If a change arrives after a write starts, another delivery is needed. There is no background worker.
4. Temporary errors use increasing delays and respect [Notion retry guidance](https://developers.notion.com/reference/request-limits). Six failed attempts block further delivery pending explicit review. Resuming retains the outstanding wait. A different block, unknown text or permanent permission error also stops writes. Use a single writer because a concurrent edit between the read and update could still be overwritten.
5. [Telegram revision handling](tgcloud/lib/revisions.js) uses consistent reads and atomic compare-and-swap on `notes:harbor:revision`. An authorized setup would initialize this key to numeric zero, configure a positive numeric `owner_id` separately and explicitly set `notes:harbor:enabled` to boolean true. Both [the task](tgcloud/tasks/publishSample.js) and [the message handler](tgcloud/handlers/message.js) check the enable switch and owner. No chat command can update the revision. The [receiver](tgcloud/lib/receive.js) handles only `/start` and `/note harbor` in the owner's private chat. The [earlier chat prototype](../../review/2026-12-06-telegram-serverless/README.md) remains separate.

## Handoff from desktop to Telegram

[openSampleSync](sync.mjs) combines both providers. It takes an approved synthetic configuration with a fresh directory, Notion page and paragraph IDs, a Notion token, a separately pinned Telegram app ID and its CLI token. The caller supplies a trusted fetch implementation. No application startup code invokes this library. The [transport test](check_transport.mjs) is an executable example with generated values.

- The queue binds both destinations into a single hash. Start a new state directory for this paired route. Existing single-provider state cannot be silently redirected.
- Call `stage(revision, markdown, true)` and then `await sync()`. Always close the handle after delivery. `notionStatus()` describes one provider only. The combined return value `confirmed` requires the matching Telegram receipt and an unchanged local revision. No transaction spans the two services.
- On `waiting`, observe the persisted Notion retry deadline. On `retry`, retry the same staged revision later. On `pending` or `busy`, let the latest revision finish. Investigate `blocked` and `superseded` before proceeding. When a Telegram reply was lost, reopening and calling `sync()` checks the Notion paragraph again before repeating the idempotent Telegram task. A conflicting remote edit stops the handoff.
- [Telegram's CLI documentation](https://core.telegram.org/bots/serverless/) describes how `run` executes against real bot state with local project modules. The [sender](telegram_cli.mjs) uses pinned `@tgcloud/cli` 0.3.0 directly, never an unscoped package. Only the reviewed task and revision helper are staged, with SHA-256 checks after normalizing line endings. Re-review any module or CLI update before updating these pins. The CLI receives a dedicated environment and one numeric revision as the task argument. The Notion token stays out of the child. CLI credentials stay out of task arguments and files.
- After a successful transfer a deployed handler could look up the last delivered revision without calling the laptop or holding a Notion token. Telegram can show an older value while delivery is pending, including during removal. A powered-off laptop cannot submit new changes. Deactivation prevents future lookups while leaving previously delivered messages intact.

## Results on 13 December 2026

All [35 Node cases](../../review/2026-12-13-portable-notes/windows.json) passed across [renderers](check.mjs), [queue](check_queue.mjs), [revision ordering](check_versions.mjs), [handoff](check_handoff.mjs) and [transport](check_transport.mjs). Both task and handler syntax checks and one [temporary vault test](check_vault.py) passed. A loopback HTTP server captured all three requests from the installed CLI and verified the module set, task arguments and returned revision. The current handler and task ran with an in-memory SDK substitute. The tests also covered restart after a lost Telegram reply, Notion rate limits and an external edit before retry.

Next verify one authorized synthetic page and its exact paragraph by reading back from Notion. Confirm the Telegram role, owner binding and no-charge availability before enabling a bot. Live provider behavior, device tests with the laptop off, independent encrypted backup and recovery still need qualification.
