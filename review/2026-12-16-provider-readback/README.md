# Rechecking the generated note across providers

16 December 2026 · offline Windows validation

A successful delivery receipt can outlive the state it described. The [new readback](../../cloud/portable_notes/verify_handoff.mjs) checks a recorded revision against the selected local Markdown, Notion paragraph and enabled bot's stored revision. A mismatch stops the check without requesting a repair. The generated sample is the only eligible content. The [operator guide](../../cloud/portable_notes/README.md#compare-a-recorded-revision-with-both-providers) documents the explicit command, credentials and results.

## Scope and design

- The [local inspector](../../cloud/portable_notes/vault_delivery.mjs) reopens the queue read-only. The checker requires a matching revision and confirmed receipt, then checks the local state and attempt number between remote calls and after the response.
- The [Notion adapter](../../cloud/portable_notes/notion.mjs) reads the known page and its sole paragraph. It rejects published pages, ambiguous content and incomplete [child lists](https://developers.notion.com/reference/get-block-children). A [rate-limited request](https://developers.notion.com/reference/request-limits) can return a delay to the caller. The checker does not advance to Telegram after a failed Notion check.
- The [Telegram transport](../../cloud/portable_notes/operator_transport.mjs) submits two [hash-checked files](../../cloud/portable_notes/stage_bot.mjs) with a management request. The [task](../../cloud/portable_notes/operator/tasks/readRevision.js) calls the [inspection helper](../../cloud/portable_notes/operator/lib/inspectSample.js) with the SDK. Telegram documents [running local code on the service and rate limits on consistent reads](https://core.telegram.org/bots/serverless/). This action requires explicit permission even though the code only reads. No deployment, bot activation or message send is required by the checker.
- Antigravity drafted the read helper and [eight tests](../../cloud/portable_notes/check_read_task.mjs) from the operation contract. Local review tightened descriptor validation, added prepared and revoked states, separated the SDK entry point and limited the response to revision labels, blocked or retry. The [pipe](../../cloud/portable_notes/verify_pipe.mjs) accepts compact input on standard input. A Telegram-shaped credential in the Notion field is rejected before a request.

## Evidence

The [Windows results](windows.json) record 27 selected Node passes and one Python pass. The [integration checks](../../cloud/portable_notes/check_verify_handoff.mjs) used generated data and an actual temporary SQLite queue. The [offline probe](../../cloud/portable_notes/offline_read_probe.mjs) compared the request with the installed CLI transport using intercepted fetch calls. The [SDK substitute](../../cloud/portable_notes/offline_bot.mjs) executed the task in memory. The existing [phone demo](../../cloud/portable_notes/demo_phone.mjs) also completed a separate correction, removal and revocation run.

| Condition | Observed result |
| --- | --- |
| Original, corrected and removed sample | All three matched. Queue bytes, simulated paragraph, bot keys and message outbox were unchanged by inspection |
| Wrong target, invalid approval, incomplete receipt or changed source | No provider calls |
| Notion published, unknown, stale or throttled | No Telegram call. The simulated 42-second delay was returned |
| Wrong owner, revocation, stale revision or unexpected result | No match |
| Vault changed during any one of three requests, or a new receipt replaced the first | The check stopped without declaring a match |
| Duplicate approval, missing mode, oversized input or bad UTF-8 | Pipe stopped before provider access |

Run these checks from the repository root with the pinned pilot development dependency installed.

```powershell
node --test cloud/portable_notes/check_read_task.mjs cloud/portable_notes/check_verify_handoff.mjs cloud/portable_notes/check_operator_transport.mjs cloud/portable_notes/check_operator_pipe.mjs
.\.venv-ui\Scripts\python.exe -I -B -X utf8 cloud/portable_notes/check_vault.py
node --no-warnings cloud/portable_notes/demo_phone.mjs
```

This was a selected run. Device behavior and actual provider execution are unverified. A consistent Telegram read applies to an individual key. These sequential observations cannot guarantee an atomic snapshot or detect every concurrent change. A bot revision alone does not identify the deployed handler or establish a message was visible on a phone. Next confirm free access and independently review the approved destinations, then check the synthetic revisions against both services and the actual phone. The [live assessment](../2026-12-13-portable-notes/README.md) remains unchanged.
