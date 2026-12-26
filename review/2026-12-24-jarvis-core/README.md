# Jarvis Core, stage 1: plan, act, check

Built on 24 December 2026 after the owner said "Build stage 1". It is stage 1 of [the Jarvis Core plan](../../docs/plans/LYA_JARVIS_CORE.md). It works in the desktop conversation, spoken or typed, and in [Phone Chat](../2026-12-24-jarvis-phone/README.md). There, apps and volume need the words "on my laptop" or a yes.

## What to say

| Say | What LYA does |
| --- | --- |
| "Turn the volume down and open the calculator" | Both jobs, in order |
| "What is left today?", "Is there anything urgent?" | Reads tasks, reminders and saved dates on the laptop |
| "Pick the most urgent task and remind me about it at 7 pm" | Chooses, says why, sets the reminder |
| "Add buy glue to my tasks", "Mark the glue task as done" | Changes the task list |
| "Open Chrome and search for servo motor prices" | Opens Chrome with the results |
| "Undo that" | Takes back the last job. Repeat it to go further back |
| "Why did you do that?", "Did it really save?" | Gives the real reason, or looks again |
| "What did you do yesterday?", "Do the same thing you did yesterday" | Reads the diary. Repeating asks for a yes first |
| "Clear your diary" | Empties the diary. Tasks, reminders and notes stay |

LYA can open the calculator, Notepad, Chrome, File Explorer and YouTube. One sentence can hold up to 5 jobs.

## How it works

1. [Rules](../../brain/core.py) split the sentence. Every part must match the [ability list](../../brain/abilities.py), otherwise nothing is planned.
2. If one part is not possible, LYA says which one and asks whether to do the rest.
3. If the wording is unusual, the chat model may rewrite it as orders from the list. It sees only the owner's sentence and the list. The rules check each line again, and LYA asks before any change.
4. All permissions are checked before the first step. "Stop" ends every later step.
5. After each change LYA looks at the result: the store for tasks, reminders and notes, and the Windows program list for apps.
6. The [diary](../../brain/diary.py) keeps the request and its steps, encrypted, on the laptop, for 30 days. It never copies what a note says.

Private words, private mode and guests never reach the model step.

## Results

All tests use a fake owner, temporary stores and fake hands. The chat model was switched off, so these are the rules alone.

| Requests | First try | After fixes |
| --- | --- | --- |
| [The 20 from the study](../2026-12-24-jarvis-study/requests.txt) | 1 before stage 1 | 13 work, which was the goal |
| [40 sealed before any code](sealed-requests.txt) | 38 | 38 |
| [40 in another voice](other-voice-requests.txt) | 26 | 39 |
| [43 more](other-voice-requests-2.txt) | 31 | 41 |
| [43 last](other-voice-requests-3.txt) | 33 | 40 |

**The first-try numbers are the honest ones.** I wrote the sealed list myself, so its wording suits the rules. A small language model wrote the other three. Expect about 3 of 4 new wordings to work by the rules alone.

- The goal for the sealed list was 9 of 10 right and no wrong action. 38 of 40 is above that. One of the two misses was saved as a note by automatic memory; nothing was opened or changed.
- After the fixes, no list opens, changes, adds or removes a wrong thing. On the first try, one web search carried extra words from the sentence.
- Earlier, 46 practice sentences by the same small model showed worse mistakes. "Set a reminder for 6 PM, open calculator" became one reminder called "open calculator". That was fixed before the last three lists were made.
- [54 sentences](talk.txt) that only talk about tasks and apps caused no action.
- When stage 1 was finished, automatic memory saved 7 of those 54 sentences as notes, and 2 sentences on the lists above. [A later fix](../2026-12-24-casual-notes/README.md) brought that to 1 and 1.
- The model step was tried on 22 unusual sentences with a small model, Qwen3 4B. It suggested useful orders for some of them, and nothing changed without a yes. Some suggestions were poor, such as "volume up" five times for "volume to 30". Repeated orders, a lost day and an unexplained "it" are now refused. LYA's real chat model has not been measured.

Run them again from the project folder:

```bash
python review/2026-12-24-jarvis-core/run_requests.py
```

```bash
python -m pytest test_jarvis_core.py
```

## Limits

- Real Windows, the real apps, the owner's voice and the real chat model are untested.
- Volume moves one step. "Volume to 50" is not possible, and LYA cannot read the level back.
- Undo does not close an app, because there may be work in it.
- "What should I do first and why?" came with [stage 2](../2026-12-24-jarvis-advice/README.md). "When I say work mode" came with [stage 5](../2026-12-26-jarvis-routines/README.md).
- "Add milk to my to-do list" now makes a task. Before, automatic memory wrote it to a list in Obsidian.
