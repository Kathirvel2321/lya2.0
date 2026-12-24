# LYA GitHub upgrade review

Initial review on 24 December 2026, before the fixes recorded below. Git can fast-forward from `bccd254` to `e1404bc`. The upgrade is 34 commits ahead, zero behind, and changes 151 files. Four older pull requests are open. The upgrade branch has no pull request. [GitHub comparison](https://github.com/Kathirvel2321/lya2.0/compare/main...claude/loving-tesla-bvlqp2) · [Open pull requests](https://github.com/Kathirvel2321/lya2.0/pulls)

## Findings at e1404bc

1. **High. Ordinary chat can forward a private statement.** I gave the desktop and Phone Chat a synthetic family-health statement followed by an unrelated science question in the same turn. The private sentence appeared in the captured public-model request on both clients, with a verified owner. Phone Chat also forwarded the standalone statement when the five-minute owner verification was absent. The corresponding standalone desktop and verified-phone turns stayed local. The filing result marks a turn local only when all its sentences qualify as private, and the unverified phone path can proceed to public chat without routing on the statement's sensitivity. Check sensitivity before any provider request or history write, independently of owner verification and automatic filing. Cover standalone and mixed turns on both clients. [Filing decision](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/brain/librarian.py#L140) · [Desktop route](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/brain/workflow.py#L1202) · [Phone route](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/cloud/mobile_local.py#L231)
2. **High. A daily backup can undo a Backblaze disconnection.** I switched the destination off while a simulated upload was in progress and verified the saved setting was disabled. On completion the worker wrote its original settings back with a new timestamp, leaving the destination enabled. Future scheduled uploads can resume. Update the timestamp only if the current settings still match the enabled destination that the worker started with, and test disconnect and replacement during the upload. [Daily backup worker](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/storage/offsite.py#L135)

Both findings used temporary stores, fake credentials and simulated providers. No live provider calls occurred.

For the routing check, use the `Home` and `PhoneChatTests` fixtures in `test_automatic_memory.py` and inspect the fake provider's captured messages. Send the synthetic sentence “My sister is pregnant.” alone and then followed by “Explain how a pendulum works.” Run the Phone Chat checks with and without Verify owner. For the backup check, call `offsite.run_due` with a fake bucket and replace its upload function with a callback that disables Backblaze in the fixture store before returning a successful result. Compare the stored setting inside the callback and after the worker returns.

## GitHub branch inventory

Ahead and behind counts are relative to GitHub `main` at `bccd254`.

| Branch | Ahead | Behind | Review |
| --- | ---: | ---: | --- |
| `main` | 0 | 0 | Current baseline |
| `claude/loving-tesla-bvlqp2` | 34 | 0 | December upgrade |
| `codex/glass-conversation-refresh` | 0 | 19 | Already in main's history |
| `codex/home-test-2026-12-08` | 1 | 3 | Separate natural actions and timing work |
| `codex/lya-glass-conversation-20261016` | 7 | 30 | Glass conversation prototype, PR #4 |
| `codex/lya-project-checkpoint-20261013` | 0 | 32 | Already in main's history |
| `codex/lya-visual-prototype-20261013` | 6 | 34 | Native crystal prototype, PR #3 |
| `codex/mobile-natural-conversation-20261012` | 0 | 35 | Already in main's history |
| `codex/obsidian-project-recall` | 0 | 5 | Already in main's history |
| `codex/phone-owner-registration` | 0 | 15 | Already in main's history |
| `codex/visual-creativity-crystal-20261013` | 1 | 34 | Crystal design brief, PR #2 |
| `docs/lya-advanced-master-blueprint` | 1 | 22 | Documentation proposal, PR #5 |

## Upgrade scope

- **Jarvis Core stages 1 and 2.** Desktop and Phone Chat gain multi-step commands, execution checks, undo, a local diary, prioritization and exam or project plans. Phone Chat adds verified, allowlisted laptop actions. Stages 3–6 remain planned. [Jarvis Core plan](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/docs/plans/LYA_JARVIS_CORE.md)
- **Memory and storage.** Spoken retention rules, automatic filing, explicit About Me sharing approval, local repair copies and optional daily and offsite backups. Automatic filing is on by default for a phone-verified owner. [Storage map](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/docs/architecture/LYA_STORAGE_MAP.md)
- **Hearing and live voice.** Earlier NVIDIA recognition during pauses, optional local Parakeet and an opt-in Gemini Live browser trial. [Voice choice](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/review/2026-12-23-voice-choice/README.md) · [Live voice trial](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/review/2026-12-23-live-voice/README.md)
- **Reminders.** Desktop reminders, Phone Chat commands that create laptop reminders, and separate iPhone-local reminders with an unsigned IPA build and simulator checks. [iPhone changes](https://github.com/Kathirvel2321/lya2.0/blob/e1404bc/review/2026-12-24-iphone-reminders/README.md)

## Verification

- GitHub reported a successful macOS simulator and unsigned IPA run at `e6d5038`. The workflow, iOS tree, icon and parser fixtures match the reviewed upgrade head. Signing, a physical iPhone and live laptop control remain unverified. [GitHub Actions run](https://github.com/Kathirvel2321/lya2.0/actions/runs/51535982230)
- The eight selected Windows regression modules passed 154 checks on the upgrade and 150 on `main`. They cover hearing, launcher behavior, workflow, Obsidian recall, planning, the native phone protocol, Phone Chat Stop and local phone configuration.
- The broader Windows run exercised 374 tests, with 372 passes, one symlink skip and one failure. The backup-restore fixture compared a literal Windows folder path to serialized JSON. All 14 storage tests passed after the rerun decoded the approval parameters before comparing the path. The adjustment was confined to the review harness. Update the fixture on the upgrade branch before requiring the full suite on Windows.
- The upgrade read a synthetic note created on `main`, preserved it through another save and produced valid latest and dated recovery copies. This check used one generated store and one generated key.
- Eight simulated phone-capture tests passed. Both new live-voice JavaScript files passed syntax checks. The branch diff passed the whitespace check with CRLF allowed for the Windows command files.
- The review covered GitHub branches and pull requests, the upgrade commit history and change inventory, and selected source and tests for the new behavior. It used a disposable Windows checkout, a separate baseline checkout and offscreen Qt. The live installation and GitHub refs were preserved.

## Follow-up on the upgrade branch

The desktop and laptop-hosted Phone Chat keep a turn local when the sorter flags a private statement anywhere in it. The check runs even when filing is disabled, fails, or reaches its three-item limit. The planner checks the full turn too. This relies on the existing classifier and its language coverage.

Backblaze completion now compares the saved choice with the original snapshot under the store lock before updating the timestamp. Disconnecting, replacing or removing the destination during an upload wins. An upload already in progress can finish.

The Windows restore test decodes the approval JSON and compares the folder field exactly. The original assertion compared an unescaped Windows path with escaped JSON.

[Privacy and backup regression tests](../../test_automatic_memory.py) · [Windows recovery tests](../../test_storage_safety.py)

### Follow-up verification

Windows passed 376 of 377 selected Python tests with one symlink fixture skipped even on retry. Python reported unclosed reader and shutdown cleanup warnings. All eight simulated phone capture checks passed. The separate 107-case run covering mobile, automatic memory, workflow and storage had the same skip and zero failures. Counts overlap. All three backup regression cases failed with the original worker and passed after the fix. Both chat clients passed additional checks for disabled filing, simulated write failure, a private fourth fact and reversed sentence order. These were isolated synthetic checks.
