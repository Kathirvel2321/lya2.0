# Desktop review of a phone suggestion

On 16 December 2026, a Windows test sent a generated suggestion through LYA’s existing [approval gate](../../security/approval.py) and a real Node subprocess. An exact challenge allowed a local correction or removal. A boolean, an earlier challenge and a cancelled challenge all failed. The queue stayed byte-for-byte unchanged. No account, human verification, deployed service or physical phone participated.

## What changed

Antigravity drafted the [single-use decision](../../cloud/portable_notes/review_decision.py) and [unit tests](../../test_review_decision.py) from synthetic requirements. The first fixture for a nonstandard dictionary key retained a normal Python key. The first integration run also refused valid previews because the brief added a trailing newline to the Markdown. Review corrected both fixtures, retained the existing [writer](../../cloud/portable_notes/tgcloud/lib/sample.js) and checked the clock on both sides of each session check.

The [controller](../../cloud/portable_notes/desktop_review.py) uses a trusted absolute executable path and a minimal environment. The [worker](../../cloud/portable_notes/review_worker.mjs) receives input over pipes. A nonce binds each reply to its prompt. The controller independently checks both previews against the fixed sample and rechecks session, cancellation and deadline after the second provider read. The [local editor](../../cloud/portable_notes/phone_review.mjs) still checks the local note and delivery attempt just before writing.

The design follows [OWASP transaction authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html) on binding a decision to the exact change and checking it before execution. Process launch and completion handling follow the [Python subprocess guidance](https://docs.python.org/3.12/library/subprocess.html) and [Node process I/O notes](https://nodejs.org/api/process.html#a-note-on-process-io).

## Reproduce offline

Run from the project root in Windows PowerShell with the test environment installed. The [integration suite](../../test_desktop_review.py) uses a temporary encrypted profile with a fresh test key. The [seed](seed.mjs) creates a disposable note and receipt. The [bot fixture](bot.mjs) intercepts requests before the worker loads.

```powershell
.\.venv-ui\Scripts\python.exe -I -B -X utf8 -c "import sys,unittest;sys.path.insert(0,'.');unittest.main(module=None,argv=['run','test_review_decision','test_desktop_review'],verbosity=2)"
node --test --test-reporter=tap cloud/portable_notes/check_phone_review.mjs cloud/portable_notes/check_verify_handoff.mjs cloud/portable_notes/check_read_task.mjs
```

[Windows results](windows.json) list 13 Python and 22 Node passes. The [JavaScript review checks](../../cloud/portable_notes/check_phone_review.mjs) include an edit during final confirmation. Session expiry, cancellation during the last check, owner session replacement, changed proposals, revocation and failed reads prevented edits. Simulated loss of the final acknowledgement returned `uncertain` even though the file had changed.

## Limits

The controller needs exclusive access to its disposable directory. The two reads and the local write cannot form an atomic operation across services. Cancellation after final permission cannot recall a write. A 155-second watchdog limits the child lifetime but cannot interrupt a blocked Python verifier. A production verifier must authenticate independently, display the exact change and enforce its own deadline. No startup or interface behavior changed.

Next verify the [account and device prerequisites](../2026-12-13-portable-notes/README.md) before any separately authorized live test. Keep private records local and publication separate.
