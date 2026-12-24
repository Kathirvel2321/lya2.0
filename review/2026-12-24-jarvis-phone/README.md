# Jarvis Core stage 1 in Phone Chat

Added on 24 December 2026 after the owner said "Add stage 1 to phone". Phone Chat now uses the same [planner and ability list](../2026-12-24-jarvis-core/README.md) as the laptop, by voice or typing.

## What to say

Choose **Verify owner** in Connection first. It lasts five minutes.

| Say | What LYA does |
| --- | --- |
| "What do I have left today?" | Reads tasks, reminders and saved dates |
| "Add buy tape to my tasks and remind me about it at 5 pm" | Both jobs. The reminder rings on the laptop |
| "Mark the solder task as done and tell me what is left" | Both jobs |
| "Pick the most urgent task and remind me about it at 8 pm" | Chooses, says why, sets the reminder |
| "Undo that", "Why did you do that?", "Did it really save?" | As on the laptop |
| "What did you do today?" | Reads the one diary that phone and laptop share |
| "What time is it?" | Answers without Verify owner, from the laptop's clock |
| "Open the calculator", "Turn the volume down" | Says that she does this only when asked on the laptop |

If a sentence also holds jobs for the phone, she keeps those: "Open Notepad and add call the plumber to my tasks" becomes a question about the task alone.

## Decisions

- **Apps and volume stay with the laptop.** From the phone, "open YouTube" or "volume up" could mean the phone, and nobody may be near the laptop. Opening a public website on the laptop works as before.
- **Verify owner is the key.** Without it no task, reminder, note or diary entry is read or changed. A "yes" given after the five minutes asks for it again.
- **Tasks and answers stay on the laptop's side.** They never join the text sent to the chat provider. For an unusual order the chat model sees the owner's sentence and the ability list, and LYA asks before any change. Private sentences are not sent.
- "Clear your diary" must be said on the laptop.
- "Search for ..." is still web research with sources.

## Results

The tests use the real phone route with a fake owner, temporary stores, and a pretend laptop and chat model.

| Check | Result |
| --- | --- |
| [48 phone requests written before the code](sealed-phone.txt) | 44 right on the first try. No wrong action |
| The 166 laptop requests of stage 1, said to the phone | The 135 without apps or volume changed the same things as on the laptop. The other 31 opened and changed nothing on it |
| 697 everyday sentences, each with and without Verify owner, old Phone Chat against new | Only "open youtube" gets another answer, the one above |

- Three of the four misses are "10 AM" where the list said "10:00". The fourth is "what's on my list", which does not say which list. She does not understand that on the laptop either.
- 25 of the 697 sentences name a task or an app without being an order, such as "youtube is full of ads". They now ask the chat model one more short question, as on the laptop. That costs a moment and one more of the free daily requests.

```bash
python review/2026-12-24-jarvis-phone/run_phone.py
```

```bash
python -m pytest test_jarvis_phone.py
```

## Limits

- Untested: a real iPhone, the owner's voice, Windows and the real chat model.
- The laptop must be on, with Phone Chat running. Reminders ring there, not on the phone.
- The iPhone app and the live voice trial do not have this.
