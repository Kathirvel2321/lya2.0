# Telegram sample owner control and isolated lookup

On 14 December 2026 the [Windows run](windows.json) passed 60 Node tests and one Python test. One additional Windows file symlink case could not create a link. Directory junction and hard-link cases passed outside the sandbox. All data came from generated fixtures. The live readiness assessment stays at [two of twelve](../2026-12-13-portable-notes/README.md).

## What changed

A simulated revocation between the original owner check and the note read still produced one outgoing reply. After the fix, the same request produced zero. The [receiver](../../cloud/portable_notes/tgcloud/lib/receive.js) now rechecks the owner and switch after reading the note. The [handler](../../cloud/portable_notes/tgcloud/handlers/message.js) reads the switch last. Errors or changed access suppress the reply. An accepted request can still be overtaken after the last read. Telegram has no joint transaction here across the read, revision update and message send. Already delivered messages remain.

The earlier demo started with access already enabled. The [new rehearsal](../../cloud/portable_notes/rehearse.mjs) starts empty, prepares and enables a synthetic binding, performs the three deliveries, revokes access and verifies silence. The [operator task](../../cloud/portable_notes/operator/tasks/controlSample.js) lives outside the handler tree and outside the existing publisher's module list. Antigravity drafted it and its initial tests from a requirements-only brief. Review added explicit rejection of inconsistent revisions, bounded handling of activation overtaking revocation and independent [race tests](../../cloud/portable_notes/check_control.mjs).

## Control contract

A separately authorized operator would need a dedicated test app, verified ownership of its numeric account ID and independent confirmation of no-charge access. The task accepts only plain input fields `operation`, `ownerId`, `approved` and `syntheticOnly`. The two flags must be true. They represent the controller's decision and cannot authenticate an operator. Never get the owner ID from a first message, expose the task in chat, or put real identifiers in source, command history or reports.

| Operation | Expected result | Limits |
| --- | --- | --- |
| `inspect` | Reads the state without changing it | A mismatched owner or invalid combination is blocked. |
| `prepare` | Adds the owner, zero revision and a disabled prepared state | Only absent keys are added. A matching owner can resume incomplete setup. Existing notes cannot be reset. |
| `enable` | Atomically changes prepared to enabled | Requires a matching owner and revision zero for the transition. A replay cannot undo a revocation. |
| `revoke` | Sets the terminal revoked state for that owner | Preserves the revision and works even with malformed revision data. A concurrent activation can require another conditional write. |

The implementation uses [Telegram Serverless atomic operations and consistent reads](https://core.telegram.org/bots/serverless/). Every attempted mutation is followed by readback. Reads can be rate limited. An unverified write or unavailable state is never proof of revocation. Inspect after a retry or partial result. Use one trusted operator and a dedicated app. No state expiry, account transfer or reset is supported. No-cost limits, service identity, permissions, platform behavior and availability of a secure operator input channel still need verification.

## Independent process check

[StageBotProject](../../cloud/portable_notes/stage_bot.mjs) prepares two local projects in fresh folders. It checks normalized SHA-256 digests before writing and compares staged content with the source. The handler gets only the message entry and three libraries. The operator gets the single control task. A separate publisher already stages its own task and revision helper. Updating a digest requires reviewing its module. No project has been uploaded or deployed.

[The Windows integration test](../../cloud/portable_notes/check_phone.mjs) starts a new Node process for each operator and lookup invocation. The [probe](../../cloud/portable_notes/cold_probe.mjs) gets only generated key-value state over a pipe and a minimal environment. Node restricts file reads to the staged project and denies filesystem writes and child processes. The injected lookup SDK only reads state and captures replies. The parent simulates remote persistence between invocations and runs the publication task.

| Simulated state | Intended owner | Different private chat |
| --- | --- | --- |
| Prepared or enabled without a note | No note reply | No reply |
| First delivery | Blue planters | No reply |
| Correction | Green planters | No reply |
| Removal | Removal notice | No reply |
| Revoked, including after stale enable | No reply | No reply |

Run from the project root with the [pilot dependencies](../../cloud/portable_notes/README.md#setup-and-checks).

```powershell
npm --prefix cloud/portable_notes test
.\.venv-ui\Scripts\python.exe -I -B cloud/portable_notes/check_vault.py -v
npm --prefix cloud/portable_notes run demo
```

The same machine hosted every test. Real laptop-off access requires a later, separately authorized trial with a dedicated bot and phone, a verified private Notion paragraph and no-charge eligibility. Verify the last delivered revision with the laptop off, reconnect to submit a correction and removal, and test revocation. A powered-off source cannot publish new changes. No active chat, Oracle dependency, live permissions, private note or credential was involved in these tests.
