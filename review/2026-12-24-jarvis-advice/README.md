# Jarvis Core, stage 2: advice

Built on 24 December 2026. The owner was going away and asked for the plan to be built one step at a time, professionally. It is stage 2 of [the Jarvis Core plan](../../docs/plans/LYA_JARVIS_CORE.md). It works in the desktop conversation, spoken or typed, and in [Phone Chat](../2026-12-24-jarvis-phone/README.md) after Verify owner.

## What to say

| Say | What LYA does |
| --- | --- |
| "What should I do first?" | Names one thing and the reason, then the next one |
| "Why?", "And after that?", "I can't do that now" | Explains, or goes on to the next one |
| "I have 30 minutes, what should I do?" | Prefers a task marked `[20m]` that fits |
| "Prioritise my tasks" | Says the whole order with reasons |
| "Give me my morning summary" | Today's reminders, where to start, late tasks, dates within a week |
| "Make a plan for my physics exam on 14 January" | Asks what it covers, shows a plan with days, adds it to the tasks after a yes |
| "Plan my robot project" | The same with the parts of the project |
| "Make a new plan for my physics exam" | Spreads what is still open over the days that are left |
| "How far am I with my physics exam?" | Days left, tasks done, the next one |
| "Undo that" | Takes a whole plan back |

## Decisions

- **The laptop decides, not a chat model.** The order comes from saved tasks, reminders and dates. No private data is sent out, and no reason can be made up.
- **The order.** Waiting reminders and late tasks, then the nearest day, then tasks marked high, then the oldest. Something that another task waits for takes over that task's day, but only when the owner wrote it, such as "call the shop after I paint the fence".
- **An exam without any task counts as work.** LYA suggests preparing for it and offers a plan.
- **She says when she is guessing.** If no task has a date, she says that it is only a guess.
- **Nothing is saved before a yes.** The whole plan is read out first, so it has at most 10 tasks, plus one that keeps the date if it was not saved. All tasks are saved together or none.
- **Plans leave room.** The day before an exam is for revision. A project of 4 days or more keeps its last day free. A day with another saved event, such as a wedding, stays free, and she says why. From 6 PM a plan starts tomorrow.
- **Plans are normal tasks** with a date in them. They need no new kind of storage.
- **Trouble goes to the chat model.** After "my laptop is not starting", the question "what should I do first?" is about the laptop, so the task list is not used.
- **Old commands stay.** "Plan my day for 90 minutes" and "brief me on project X" work as before.

The code is in [advice.py](../../brain/advice.py). [core.py](../../brain/core.py) runs it, and [tasks.py](../../brain/tasks.py) got one new function that saves a plan as one piece.

## Results

All tests use a fake owner, temporary stores and a fake clock. The chat model was switched off.

**Reasons.** The goal of this stage was that every reason matches the saved data. A test builds 60 random days with tasks, dates, reminders and exams. A separate reader, which knows only what was saved, checks every reason, the order and the summary. All 60 days pass. When a mistake was put into the code on purpose, in 5 different ways, the test caught each one.

**Understanding.**

| Requests | First try | Now |
| --- | --- | --- |
| [50 sealed before any code](sealed-requests.txt) | 44 | 49 |
| 230 in five lists by a small language model, used to widen the rules | 10 of 56, 1 of 26, 12 of 50, 16 of 56, 17 of 42 | no longer a fair score |
| [56 more, written after most of that](unseen-requests.txt) | 24 | 28 |
| [50 sentences that only sound like advice](not-advice.txt) | 49 left to the chat model | 50 left to it |

- **The first-try numbers are the honest ones, and they are lower than in stage 1.** In the last list, plans did well with 12 of 14. The other three kinds had 4 of 14 each. Many of those sentences are odd, such as "what's the next logical step i haven't taken", but not all.
- A sentence that the rules miss gets a normal chat answer. If it names tasks, the chat model may first rewrite it as an order from the list. That step was not measured for advice.
- The one sealed request that is not "right" adds a fourth task that keeps the exam's date. This was decided after the list was sealed.
- No sealed request saved a plan without a yes. The sentences by the language model were checked only for what LYA understood, not carried out.

**Old behaviour.** Of 950 earlier sentences on the laptop and 917 on the phone, two get a new kind of answer, and both ask for advice or a plan. The other 16 and 15 changes are lists that now include a saved date that was missed before. "My college fees are due on 5 January" was not seen as a date in stage 1, and now it is.

Of [the study's 20 requests](../2026-12-24-jarvis-study/requests.txt), 15 now work. Stage 1 had 13.

Run it again from the project folder:

```bash
python review/2026-12-24-jarvis-advice/run_advice.py
```

```bash
python -m pytest test_jarvis_advice.py
```

## Limits

- Real Windows, a real iPhone, the owner's voice and the real chat model are untested.
- The advice is only as good as the saved tasks. LYA does not know how hard a chapter is or how long it takes.
- After a plan is shown, only yes or no is understood. To change the parts, ask for the plan again.
- A plan spreads parts evenly over the days. It has no hours and sets no reminders.
- A plan goes up to 200 days ahead and takes up to 40 parts.
- LYA gives a summary only when asked. Speaking first is stage 4.
- An exam called a "paper", such as "my maths paper", is not recognised as an exam.
- "Can you check if the lab report is done" is still read as an order to mark a task called "if the lab report is". In the trial no task matched and nothing was marked. This comes from stage 1 and was left unchanged.
