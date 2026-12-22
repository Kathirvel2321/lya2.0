# A phone suggestion reaches a desktop sample

The previous Telegram test retrieved the latest sample from the phone side. On 15 December the [new rehearsal](../../cloud/portable_notes/offline_suggestions.mjs) also sent a proposed change back to the laptop. It used a fresh restricted Node process for each simulated message, a temporary local vault, two simulated providers and generated approvals. No real account, phone, private note or service was involved.

## What happened

| Action | Local Markdown | Simulated publication |
| --- | --- | --- |
| Publish the initial sample | Blue planters | Revision 1 |
| Suggest green and decline on desktop | Blue planters | Revision 1 |
| Approve the correction locally | Green planters | Revision 1 |
| Submit the correction separately | Green planters | Revision 2 |
| Suggest removal and decline on desktop | Green planters | Revision 2 |
| Approve the removal locally | File absent | Revision 2 |
| Submit the removal separately | File absent | Revision 3, removal notice |

The [Windows result](windows.json) records both reviews, local readback, simulated responses and terminal revocation. The [desktop Markdown reader](../../brain/obsidian.py) checked the current sample after each accepted local change. Unrelated or non-owner messages had no effect. The tests also cover an approved direct removal from revision 1.

## Boundaries and implementation

* The [optional handler](../../cloud/portable_notes/proposals/handlers/message.js) and [proposal rules](../../cloud/portable_notes/proposals/lib/proposal.js) accept only the exact commands in the [guide](../../cloud/portable_notes/README.md#phone-suggestions-for-the-generated-note). The [stager](../../cloud/portable_notes/stage_bot.mjs) assembles the optional project with the existing handler copied to `lib/lookup.js`. Run it only from that staged package. The old read-only project stays separate. The optional project contains no operator task.
* Only a numeric target is added to one fixed key per base revision. [Telegram Serverless](https://core.telegram.org/bots/serverless/) documents atomic add-if-absent and consistent readback. Consistent reads are rate limited. The first suggestion wins. Repeating it is idempotent. A competing suggestion reports conflict. Declining a review leaves the original suggestion available. A different choice then requires a separately approved local update. Earlier keys can remain, but only the currently published base is eligible.
* The [Bot API message fields](https://core.telegram.org/bots/api#message) inform checks for a private, direct, non-bot sender. A dedicated bot with one immutable verified owner is assumed. A generated race showed the original parallel reads returning revision 2 after access changed during the proposal read. Reading the enable switch last suppressed that result. A revocation can still race with an already started operation. There is no cross-service lock.
* The [operator transport](../../cloud/portable_notes/operator_transport.mjs) supplies only the pinned [review task](../../cloud/portable_notes/proposals/tasks/reviewProposal.js) and its helper for proposal reads. It uses the existing no-charge declaration, app binding, numeric owner and explicit synthetic approvals. It never accepts a filename from chat. The dedicated operator command for prepare, enable and revoke has no new actions.
* The [local controller](../../cloud/portable_notes/phone_review.mjs) requires a recorded paired delivery for the current source. A trusted desktop callback decides on a preview with the relative path, base, target, attempt and exact generated content or removal. The controller checks the local receipt again, repeats the operator read, then checks the local source and attempt immediately before changing the file. It returns `local_change` only for local success. Remote publication is a separate decision. Existing [restart handling](../2026-12-15-handoff-restart/README.md) applies after submission.

Use only an exclusively controlled disposable sample vault. The correction writes and flushes a new sibling before rename. Removal unlinks the exact verified sample. Another writer could still race the final filesystem check. Process loss can leave a temporary sibling or a local change awaiting delivery. After any interruption inspect the local sample and queue before acting. There is no automatic synchronization, live desktop consent dialog, or guarantee that old messages have disappeared.

## Reproduce offline

With [pilot dependencies](../../cloud/portable_notes/README.md#setup-and-checks) installed, run from the project root.

```powershell
npm --prefix cloud/portable_notes run demo:phone
node --test cloud/portable_notes/check_proposal.mjs cloud/portable_notes/check_phone_review.mjs
npm --prefix cloud/portable_notes test
.\.venv-ui\Scripts\python.exe -I -B cloud/portable_notes/check_vault.py -v
```

All 14 [proposal](../../cloud/portable_notes/check_proposal.mjs) and [desktop review](../../cloud/portable_notes/check_phone_review.mjs) cases passed. Of 105 Node checks in the full run, 104 passed. Windows denied one file symlink fixture and it was skipped. The Python vault check passed. The [readiness assessment](../2026-12-13-portable-notes/README.md) still requires real service and device evidence. Next verify eligibility and obtain separate live authorization before any deployment or owner test.
