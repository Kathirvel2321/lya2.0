# Reminders, LYA's first skill

LYA used to answer "Reminders are not connected". Now "remind me at 6 to call the bank" works by voice or typing. It is the first entry in a small skill list, where each skill does one job and has one permission.

![Reminder card with made-up reminders](reminder-card.png)

## Use it

| Say | What happens |
| --- | --- |
| "Remind me at 6 to call the bank" | LYA repeats the exact day and time |
| "Remind me to call the bank" | She asks when. Answer "at 6" |
| "Remind me every day at 8 AM to drink water" | Repeats. Weekdays, every Monday, monthly and yearly work too |
| "Set a 5 minute timer" / "Set an alarm for 7 AM" | Works the same way |
| "Make it 7" / "Cancel it" | Changes the reminder you just set |
| "What are my reminders?" | Reads them, soonest first |
| "Change my bank reminder to 7 PM" / "Cancel my bank reminder" | Changes or removes that one |
| "Remind me privately at 9 to call the clinic" | The words stay hidden until you are signed in |
| "What skills do you have?" | Lists the skills with examples |

At the time, a card opens and LYA says the reminder. Choose **Done**, **In 10 minutes** or **In 1 hour**, or say "done" or "snooze for 20 minutes". She waits if you are talking to her or approving something, and repeats an unanswered reminder once after 5 minutes. The card stays until you answer.

## What to know

- **LYA must be open and the laptop awake.** Missed reminders appear when LYA opens or the laptop wakes. This is not a loud alarm clock, so don't rely on it to wake you or for medicine.
- **The phone does not ring.** You can set and read reminders in Phone Chat after Verify owner, but they ring on the laptop. The iPhone app has its own [reminders that ring on the phone](../2026-12-24-iphone-reminders/README.md).
- **Setting, reading and changing reminders needs the owner.** When one rings, anyone at the laptop can see it and press Done. Use "privately" to hide the words. On a locked laptop LYA only says that there is a reminder.
- **The words never go to a chat model.** They are encrypted in `lya.db.enc`. NVIDIA hearing still receives your voice, as for any spoken command.
- Passwords, PINs, keys and card numbers are refused. The check uses patterns, so it can miss an unusual one.
- Reminders are in the automatic copies of the store and, since 2026-12-26, in the [daily backup](../2026-12-23-storage-safety/README.md). A finished reminder can stay in a dated copy for up to seven days.
- LYA cannot repeat every few hours or every other day, and cannot react to events such as "when I get home". She says so and asks for a time.
- Times are read in English only.

## How times are read

[`skills/when.py`](../../skills/when.py) uses fixed rules and accepts a time only when it understands every word. Otherwise LYA asks. A bare "6" means the next 6 o'clock when you would be awake. For another day she says which half of the day she chose, and "make it 6 AM" corrects it.

| Set, scored once each | Right |
| --- | --- |
| [First 40 new sentences](final.txt) | 39 |
| [30 more after the fixes](final-2.txt) | 29 |

The first miss dropped a "to" from the reminder's words. In the second, "next Monday" landed a week late; the expected answer had the same mistake, and both were corrected. The command below now shows every sentence right. These sentences were written by the developer, so real speech will find other gaps.

A later comparison with the iPhone app found another gap. After "tonight" or "every evening", a number at the end of the words became the time: "remind me tonight to read chapter 5" was set for 5 PM without the 5. Now it is 9 PM and keeps the 5. Of 32,268 generated answers, 156 changed, and each one got back its lost number.

```bash
python review/2026-12-24-reminders/score.py review/2026-12-24-reminders/final-2.txt
```

## Checks

- [Tests](../../test_skill_reminders.py) use a fake owner, a fixed clock and temporary stores. They cover times, follow-up questions, changes, cancelling, guests, friends, secrets, Phone Chat, the card, waiting during a conversation and a locked laptop.
- One [desktop check](../../desktop/check_experience.py) rings a reminder in the real LYA window class and closes it with "Done".
- With 2,000 saved notes on a cloud Linux machine, the check every 5 seconds took 0.02 ms and reading the store after a change took 8 ms in the background.
- Windows, the lock screen check, the headset, real speech and the owner's own store are untested.

## Adding another skill

Write one module with `find()` and `run()`, describe it in a `Skill`, and list it in [`skills/registry.py`](../../skills/registry.py). `find()` reads fixed phrases, so a model cannot start a skill. The desktop and Phone Chat ask the registry, check the skill's one permission and then run it. The tests check every listed skill's permission and examples.
