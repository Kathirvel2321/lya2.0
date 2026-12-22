# What remains after a note is removed

15 December 2026 · Offline Windows rehearsal · generated records only

The new route runs without Oracle. The ordinary desktop database and the selected Markdown folder remain separate local stores. See the [storage map](../../cloud/portable_notes/README.md) for paths, encryption and backup boundaries.

## Checks

The [phone workflow](phone.json) exercised a generated note, a correction, removal and revocation. Each phone suggestion was declined first, then accepted locally. The published revision stayed unchanged until a separate delivery. A temporary Markdown vault used the active reader. Notion and Telegram were simulated. The test used no live account or device.

The [retention check](check.mjs) then repeated both desktop-only changes and phone suggestions. In both [runs](windows.json) the removed note disappeared from local lookup and the simulated Notion paragraph became a removal marker. The fake bot replied that the note had been removed. After revocation it sent no further replies. The generated owner and another simulated user both failed to re-enable access, submit a proposal or retrieve one.

| Observed after revocation | Desktop changes | With phone suggestions |
| --- | ---: | ---: |
| Simulated Telegram keys | 3 | 5 |
| Proposal entries | 0 | 2 |
| Prior note replies still in the test outbox | 2 | 2 |
| Further replies | 0 | 0 |

The [control task](../../cloud/portable_notes/operator/tasks/controlSample.js) retains an owner identifier and a revoked switch. The [revision helper](../../cloud/portable_notes/tgcloud/lib/revisions.js) retains the final number. [Suggestion entries](../../cloud/portable_notes/proposals/lib/proposal.js) store target numbers. The [sample text](../../cloud/portable_notes/tgcloud/lib/sample.js) lives in the bot code and previous messages. This test measures the in-memory substitute. It cannot establish service retention, message deletion, a clean backup or access while the laptop is off.

The first test draft confused an operation result with the stored state. The corrected assertion checks that re-enabling returns blocked, then inspects the persisted revoked state separately. No runtime behavior changed.

## Service limits and next decision

[Obsidian](https://obsidian.md/pricing) offers local use at no charge and sells Sync separately. [Notion Free](https://www.notion.com/pricing) lists a zero subscription price for individual use and [seven days of recoverable page history](https://www.notion.com/help/duplicate-delete-and-restore-content). Replacing a paragraph cannot promise historical erasure. The [Telegram Bot API](https://core.telegram.org/bots/api#sendmessage) describes forwarding and saving restrictions. The pilot issues no command to delete past replies. [Telegram Serverless](https://core.telegram.org/bots/serverless/) documents hosted code and key-value storage. Account eligibility and zero-cost operation still need confirmation.

The [15 December reassessment](assessment.json) regrades the [13 December evidence](../2026-12-13-portable-notes/evidence.json) without upgrading simulations to live observations. Two checks are verified, eight partial and two blocked. The [full checklist](../2026-12-13-portable-notes/README.md) also covers independent recovery. Next confirm the target account limits and a separately approved private page for generated content. Keep real records local.

## Reproduce from the project root

```powershell
node cloud/portable_notes/demo_phone.mjs
node review/2026-12-15-note-retention/check.mjs
.\.venv-ui\Scripts\python.exe -I -B tools/shared_memory_readiness.py review/2026-12-13-portable-notes/evidence.json --as-of 2026-12-15 --profile portable-notes
```

Both Node commands passed. The installed Node version warned about experimental SQLite support. The last command exits 1 because the evidence is incomplete.
