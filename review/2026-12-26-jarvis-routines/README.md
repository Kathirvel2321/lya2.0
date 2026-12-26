# Jarvis Core, stage 5: routines

Built on 26 December 2026, after the owner said "Build stage 5". It is stage 5 of [the Jarvis Core plan](../../docs/plans/LYA_JARVIS_CORE.md). A routine is a name for several jobs. It works in the desktop conversation, spoken or typed, and in [Phone Chat](../2026-12-24-jarvis-phone/README.md) after Verify owner.

It is not the older [Routine drafts](../../docs/guides/LYA_ROUTINE_SETUP.md) window, which plans daily news and inbox jobs. That window and its commands are unchanged.

## What to say

| Say | What LYA does |
| --- | --- |
| "When I say work mode, open Chrome and mute the volume" | Repeats it as she understood it, and saves it after a yes |
| "Work mode", "start work mode" | Does the jobs |
| "I am going to the lab, get everything ready" | Runs the routine for the lab, or asks once what it should contain |
| "Call that work mode" | Makes a routine of the jobs she has just done |
| "Add open Notepad to work mode", "remove Chrome from work mode", "Notepad instead of Chrome in work mode" | Shows old and new, and changes it after a yes |
| "Go back to the old work mode" | Brings back the version before the last change, up to five |
| "Rename work mode to focus time", "delete work mode" | Does it at once. "Undo that" takes it back |
| "What are my routines?", "what does work mode do?" | Tells them |
| "Undo that", "why did you do that?" | As for any other job. She names the routine |

After the same 2 to 5 jobs on three different days, she offers once to make a routine of them. Only opening an app, a search, the volume and a new reminder count for this.

## Decisions

- **A routine has no power of its own.** Only the owner's words are kept, with what LYA understood by them. At every run today's rules read the words again. If they now mean something else, or the ability is gone, nothing is done and she says so. Each job still needs its own permission and is still checked. From the phone, laptop jobs still need the question and an unlocked laptop.
- **The chat model never sees a routine** and cannot make, change or start one. Notes, tasks and web pages cannot either.
- **Only the owner has routines,** and only after signing in with the phone. For anyone else "work mode" is ordinary talk.
- **The name must be the whole sentence,** or follow a word like "start". "I like my work mode" starts nothing.
- **A name that already means something is refused,** such as "stop", "mute" or "what time is it". A test compares this with every fixed command of the desktop.
- **Notes stay out of routines,** so that "forget that" always removes a note. Passwords are refused, and she points to Bitwarden.
- **A routine inside another one is copied into it.** Changing the first one later does not change the second.
- **No off switch and no clock.** Work mode is a list of jobs, so there is nothing to switch off. She cannot start a routine at 7 AM by herself; she offers a reminder.
- **Limits:** 50 routines, 5 jobs in each, 5 older versions and 5 names.

The code is in [routines.py](../../brain/routines.py). [core.py](../../brain/core.py) runs it. Routines are in a new encrypted table of LYA's store.

## Results

All tests use a fake owner, temporary stores, a fake laptop and a fake clock. The chat model was switched off.

**Finished when.** The plan asks that a routine survives a restart, can be undone and cannot gain new powers.

- It is there after a restart, in a second window, and after the store file was destroyed and brought back from the automatic copy.
- Every kind of change goes back to exactly the same routine with "undo that".
- Changed words, an ability that was removed, a refused permission, another person, an expired sign-in and a locked laptop all end with nothing done.
- 18 safety rules were broken on purpose, one at a time. At first 14 were noticed by a test. Three tests were added or made stricter, and now all 18 are noticed.

**Understanding.**

| Requests | First try | Now |
| --- | --- | --- |
| [60 for the laptop, sealed before any code](sealed-requests.txt) | 23, then 56 after one bug | 57 |
| [14 for the phone, sealed before any code](sealed-phone.txt) | 10, then 14 after the same bug | 14 |
| [109 by a small language model](unseen-requests.txt) (3 came twice and are listed once), in three groups with fixes in between | 24 of 42, 32 of 42, 22 of 25 | all but 2 |
| 28 more by the same model that only talk about routines | 28 left alone | 28 left alone |
| [47 sentences that only sound like a routine](not-routines.txt) | not counted; used to tighten the rules | 47 left alone |

- The bug was in the list of ways to speak about a routine. It made LYA forget every saved name.
- The first-try numbers of the language model's sentences are the honest ones. Most misses were ways to start it, such as "fire up work mode".
- After that bug was fixed, no request did a wrong action.
- Three sealed requests are not "right". Two are talk that starts with "when I say", and the older note search answers them with "I don't have that saved". In the third, the list expected a changed routine, but after a change and "go back" it is the same as before.

**Old behaviour.** All sentences of the earlier stages were said again to the version before and after: 1,093 on the laptop and 1,060 on the phone. Only "when I say hello mute my laptop" gets another answer, and it asks for a routine. With five saved routines, only "I am tired" changed, which was the exact name of one of them. The full suite has no new failure.

**Speed.** With 50 routines of 5 names each, a sentence costs about 1 millisecond more, and the first one after a change about 8. An early version took 6 seconds there. A test now guards this.

Of [the study's 20 requests](../2026-12-24-jarvis-study/requests.txt), 17 now work. Stage 2 had 15. The other three need research saved into a project, the weather, and messages.

Run it again from the project folder:

```bash
python review/2026-12-26-jarvis-routines/run_routines.py
```

```bash
python -m pytest test_jarvis_routines.py
```

## Limits

- Real Windows, a real iPhone, the owner's voice and the real chat model are untested. Speech recognition may write a name differently each time, so short, clear names are best. A second name helps: "when I say start working, start work mode".
- Routines are in LYA's automatic copies on the laptop. Routines and reminders are also in the [daily backup](../2026-12-23-storage-safety/README.md) and its Backblaze copy, once the owner turns those on.
- A routine holds only jobs LYA can already do. "Play background music" and "mute the system" are not understood, inside or outside a routine.
- The order is fixed and there are no conditions, such as "only on weekdays".
- She cannot see what the owner does by hand. The three-day offer counts only jobs that were given to LYA.
- Undo does not close an app, because there may be work in it.
