# Phone Chat Stop and immediate retry

16 December 2026 · Windows loopback · generated speech and synthetic sessions

**A quick retry can prompt the user to sign in while their session is still valid.** The server acknowledges Stop quickly and discards the late transcript. The worker continues until the local recognizer returns. A second request during that interval receives the same status as a rejected sign-in.

## Measurements

The [offline runner](measure.py) generated two English questions with the existing [Piper fixture](../2026-12-14-voice-timing/questions.py). It warmed the installed small.en CPU int8 recognizer and sent the same two questions in opposite stage order. A hook signalled entry to encoding or decoding and immediately invoked the original method. The client posted Stop, then attempted a two-second silent WAV and a typed question with fresh IDs before the observed stage ended. It checked the session and waited for the original HTTP response.

| Stage when Stop was sent | Question | Stop round trip | Remaining stage after acknowledgement | Time from acknowledgement to cancelled response |
| --- | --- | ---: | ---: | ---: |
| Encoding | 1 | 8.274 ms | 4.693 s | 5.707 s |
| Decoding | 2 | 9.245 ms | 0.955 s | 0.961 s |
| Decoding | 1 | 8.782 ms | 0.921 s | 0.927 s |
| Encoding | 2 | 7.647 ms | 4.467 s | 5.403 s |

In [all four runs](windows.json), both immediate retries returned HTTP 403. The session check returned verified. The cancelled request returned HTTP 409 with no transcript and the follow-up WAV succeeded after completion. There was no inference call or history update. These are isolated observations of cancellation during computation. They do not measure the exact earliest successful retry, uncached startup, real phone transport or the time to stop audible playback.

## Why chat disappears

1. [The local adapter](../../cloud/mobile_local.py) checks the event before entering [synchronous recognition](../../audio/local_whisper.py). It cannot release the worker immediately during that call.
2. [The HTTP service](../../cloud/mobile.py) sets the matching event, then waits for the original job to finish before clearing the active slot. An overlap raises the same permission exception as an invalid session. The independent session check still succeeds.
3. [Phone Chat](../../cloud/mobile.html) treats a 403 as a reason to lock and clear the displayed conversation. Its [Stop and typed submission handlers](handlers.mjs) ran in a Node VM with a simulated interface. The [HTTP bridge](transport.mjs) called an actual loopback server with a [controlled fake recognizer](loopback.py). The sequence was Stop 200, chat 403, then another Stop 200 during locking. The interface showed sign-in and hid the chat and composer. After release the original request returned 409. A new typed request with the same token succeeded.
4. The [replay checks](client.mjs) separately showed that returning a conflict would keep the text composer available without an automatic resend. Both 401 and 403 still locked. This was a simulated response. No production code, voice settings, pairing or client behavior changed.

## Proposed change awaiting owner direction

For a valid laptop session with an already cancelled request still finishing, distinguish a fresh overlapping request from invalid credentials, reused IDs and exhausted limits. A brief retry message with [HTTP 409](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.10) describes this temporary conflict. Keep [access failures](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.4) separate. Preserve cancellation, shared-write retry rules and the single-worker limit. Do not automatically repeat a question or action. This would address the prompt. Ending recognition work earlier is a separate problem.

## Checks and limitations

The [results](checks.json) list ten passing Python checks and three Node checks. Antigravity drafted [Stop tests](../../test_mobile_stop.py) from a synthetic fixture contract. The first draft expected a 409 for Stop before arrival. Inspection and a failing test showed that the server consumes that ID before any job starts. The revised check verifies a 403, no worker invocation and no replay. Additional checks exercised expiry mid-job, invalid tokens, wrong IDs, duplicate Stop and late output suppression. [Timing checks](../../test_mobile_timing.py) include the existing voice stream cancellation case.

To repeat with the installed environment from the repository root run

```powershell
.\.venv-ui\Scripts\python.exe -I -B -X utf8 -c "import sys,unittest;sys.path.insert(0,'.');unittest.main(module=None,argv=['run','test_mobile_stop','test_mobile_timing'],verbosity=2)"
node --test review/2026-12-16-stop/client.mjs
.\.venv-ui\Scripts\python.exe -I -B -X utf8 review/2026-12-16-stop/loopback.py
.\.venv-ui\Scripts\python.exe -I -B -X utf8 review/2026-12-16-stop/measure.py
```

The measurement command uses installed voice and recognition files, takes generated inputs only and prints timings without rewriting saved evidence. All HTTP requests stay on loopback. No microphone, account, owner data, hardware sign-in, mobile browser, audio output or live provider was used. Repeat with an approved physical phone before claiming device acceptance.
