# LYA desktop planning and dated answers

18 December 2026 · Local source and synthetic verification

## Try the commands

The new commands use the desktop brain after owner verification. They run locally without model calls. The running desktop needs a fresh launch to load changed source. No service was restarted.

| Request | Result |
| --- | --- |
| Plan my day for 90 minutes assuming 20 minutes each | Fits open tasks into the available minutes. The assumption applies only to plain untimed tasks in this request. |
| Brief me on project Cedar | Shows the open next step, up to three decisions and two fixes with saved note numbers. |
| Plan a session for project Cedar for 60 minutes | Checks both permissions, builds the briefing, then schedules only open tasks explicitly tagged for Cedar. |
| Obsidian answer Cedar status on 2026-12-05 | Returns the latest eligible dated line and vault-relative source. |
| Obsidian timeline Cedar status | Returns up to five dated entries, newest first. |

Briefings and project sessions require [automatic project memory](../../docs/guides/LYA_PROJECT_MEMORY.md). They leave the selected project unchanged. A briefing reads current encrypted observations. A recorded next step counts toward the time budget only if it also exists as a task.

Use the existing task commands to save estimates when desired. For example, `task add [project cedar] [35m] [high] Measure audio delay` and `task add [project cedar] [15m] Review the recording` would use 50 of 60 minutes. Use hyphens for multiword project tags such as `[project cedar-lab]`. Omitting the project tag keeps a task eligible for general day plans only.

Day plans default to 60 minutes and accept 1–1440 minutes. The planner maximizes high-priority task count, then total task count, then spare time. It shows the first ten selected tasks and flags overflow. Work items are independent. Calendar conflicts, dependency order and interruptions are outside this calculation. A plan creates no appointment, runs no task and marks nothing done. Request it again after completing tasks.

## Dated evidence

In a [configured local vault](../../docs/guides/LYA_OBSIDIAN_RECALL.md), an example file named `Projects/Cedar.md` can contain the following synthetic entries.

```text
# Cedar
Aliases: Pine / சோலை
2026-12-01 | Status | Prototype
2026-12-10 | Status | Testing
2026-12-15 | Decision | Use wired audio
```

The dated question above returns the December 1 line. The timeline shows both status lines. The reader uses the laptop's local date when no cutoff is supplied. It recognizes explicit titles, filenames, slash-separated aliases and selected English, Tamil and Tanglish terms for colour, location, count, lead, status, decision, deadline, blocker, fix and next step. Ask for one subject and one field. Use ISO dates. Ambiguous matching sources prompt clarification. Same-day conflicting values are withheld.

This is a constrained vocabulary. Unrecognized qualifiers or similar names can still cause a wrong match. Check the returned source. For free-form prose use the existing `Ask Obsidian` search. Markdown remains plaintext. No personal notes were created.

## Research and implementation choices

* [Building effective agents](https://www.anthropic.com/research/building-effective-agents) distinguishes predictable workflows from model-directed tool use. The [desktop workflow](../../brain/workflow.py) controls permissions and steps. A retrieved instruction never selects another action.
* [LongMemEval](https://arxiv.org/abs/2410.10813) separates updates, timing and abstention. The [dated reader](../../brain/dated_recall.py) adapts the [local experiment](../2026-12-14-multilingual-recall/candidate.py) to a bounded vault and preserves combining marks using [Unicode normalization](https://www.unicode.org/reports/tr15/). The evaluation below uses local questions.
* The [knapsack model](https://developers.google.com/optimization/pack/knapsack) fits indivisible items into a fixed budget. The [planner](../../brain/day_plan.py) uses Python dynamic programming for the existing 100-task limit. No solver installation or new provider is needed.

## Evidence and limits

The [comparison](compare.py) replayed the two December 14 sets using a fixed local date, temporary files, fake identities, blocked network calls and the same strict scoring function for both commands. [Results](results.json) include per-language and per-category breakdowns.

| Known set | Ordinary search, required lines | Dated answer, required lines | Dated answer, all cases |
| --- | --- | --- | --- |
| Development | 12/27 | 27/27 | 42/42 |
| Validation | 10/27 | 27/27 | 42/42 |

The wording and fixtures were available during development. These are regression results. They do not establish general accuracy. The other cases test clarification and absent answers. Search was designed for navigation. The [focused tests](../../test_advanced_assistant.py) also exercise expiry, owner changes, revocation, conflict handling and 100 scheduling examples checked against exhaustive enumeration. All 41 selected tests passed across the following command.

```powershell
.\.venv-ui\Scripts\python.exe -B -m unittest test_advanced_assistant test_obsidian_recall test_brain_workflow.BrainChecks.test_task_commands_are_encrypted_scoped_and_model_free test_brain_workflow.BrainChecks.test_tasks_fail_closed_without_owner_approval_or_identity test_brain_workflow.BrainChecks.test_time_and_capability_help_do_not_call_model test_brain_workflow.BrainChecks.test_help_hides_protected_commands_if_person_was_revoked
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-18-advanced-assistant/compare.py
```

## Delivery plan

1. Check new projects, unseen multilingual wording, near matches and ordinary notes with independent answer keys. Measure incorrect answers separately from requests for clarification. Exercise the desktop UI, owner approval and voice on a real machine.
2. Prototype a native client separately. [xtool on WSL](https://xtool.sh/documentation/xtool/installation-linux/) is a Windows build option. First verify signing and renewal on a test app, then pairing, read-only status and a visible Stop control. Reuse the [attended Windows session](../../docs/guides/LYA_PHONE_LAPTOP_SCREEN.md). Check expiry, locking and revocation before adding input. [Apple's sandbox](https://support.apple.com/guide/security/security-of-runtime-process-sec15bfe098e/web) restricts device control. Evaluate [App Intents](https://developer.apple.com/documentation/appintents) for specific supported actions. No native client or unattended access was installed.
3. For goal execution, use the [existing automation contract](../../docs/guides/LYA_AUTOMATION_STRATEGY.md) to preview one supported operation, obtain explicit approval, check the observable result and record a receipt. Test cancellation and uncertain outcomes before any new external action. Keep independent backup and laptop-off continuity as separate acceptance tests.
