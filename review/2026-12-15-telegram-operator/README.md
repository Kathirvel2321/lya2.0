# Telegram sample operator on Windows

On 15 December the installed CLI's invocation header included the generated owner number. Passing that number as an argument would also put it in the command line. The [input controller](../../cloud/portable_notes/operator_pipe.mjs) now reads a single request from a pipe and prints only a fixed status. It is separate from desktop startup, private notes, phone handlers and publication. This work does not establish live access or the cost of operating an account.

## Transport and data boundary

[Telegram's documentation](https://core.telegram.org/bots/serverless/) says a run executes local code on the platform without a deployment. A run can still mutate real state. The [transport](../../cloud/portable_notes/operator_transport.mjs) follows the installed `@tgcloud/cli` 0.3.0 request format directly to avoid its argument handling and logging. The management route is an implementation detail of that version. Recheck the wire format when upgrading.

Only the [reviewed operator task](../../cloud/portable_notes/operator/tasks/controlSample.js) goes into the request. The [loader](../../cloud/portable_notes/stage_bot.mjs) checks its SHA-256 after line ending normalization. No folder scan, bot handler, user files or other code are included. The app ID is in the HTTPS path. The token is in the authorization header. The numeric test owner, operation, approval and synthetic scope go in the request body. An authorized real request would disclose these values to Telegram. The local cost flag stays on this machine.

The controller accepts no command-line credentials, prints no provider logs, follows no redirects, sets a 10-second request timeout and limits response parsing to 16 KiB. Unknown states cannot indicate success. If the request might have committed, inspect the state before deciding whether to retry. There is no background worker. This component cannot authenticate the person running it, establish no-charge eligibility, protect a compromised machine or control what a remote server retains.

## Checks

The [Windows result](windows.json) records 79 passing Node checks, one Windows file symlink skip and one passing Python check. The sandbox initially denied two junction fixtures. Both passed on Windows outside that sandbox. An initial oversized response test closed the stream before cancellation could be observed. The corrected fixture keeps the stream open and verifies cancellation.

- [Transport tests](../../cloud/portable_notes/check_operator_transport.mjs) cover input limits, credential binding, allowed replies, explicit timeout, redirects, invalid UTF-8 and oversized responses. Simulated activation and revocation each lost their reply after commit. Inspection returned enabled then revoked. Revocation suppressed the next lookup and blocked another publication.
- [Process tests](../../cloud/portable_notes/check_operator_pipe.mjs) start with an isolated environment and generated input. [The offline preload](../../cloud/portable_notes/offline_operator_probe.mjs) replaces fetch before invoking the installed CLI request builder. It compares the URL, method, headers and parsed body for each action. The tests enforce exact output even when the simulated service includes the generated token and ID in error messages or logs. Changed task code, malformed input, duplicate fields, missing cost confirmation and mismatched operations made zero operator requests.
- The [earlier owner study](../2026-12-14-phone-access/README.md) covers the task's state transitions, private chats and the limits of revocation. The controller cannot recall old messages or stop a request already accepted.

From the project root with [installed dependencies](../../cloud/portable_notes/README.md#setup-and-checks), run the offline checks with

```powershell
node --test cloud/portable_notes/check_operator_transport.mjs cloud/portable_notes/check_operator_pipe.mjs
npm --prefix cloud/portable_notes test
.\.venv-ui\Scripts\python.exe -I -B cloud/portable_notes/check_vault.py -v
```

The [operator contract](../../cloud/portable_notes/README.md#operator-input) describes the gated interface. No live account or private identifier was used. Next verify account access, no-charge limits and a dedicated test identity before any separately authorized call. Handler deployment and a physical phone check are separate steps.

The [15 December assessment](readiness.json) regraded the [13 December evidence](../2026-12-13-portable-notes/evidence.json) with the [portable profile](../../tools/shared_memory_readiness.py) and exited 1 as expected. Two requirements are verified, eight partial and two blocked. This run checked evidence age and recorded states only. See the [reasons for each grade](../2026-12-13-portable-notes/README.md).
