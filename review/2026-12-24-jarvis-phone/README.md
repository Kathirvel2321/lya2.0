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
| "What should I do first?", "Make a plan for my exam" | [Advice and plans](../2026-12-24-jarvis-advice/README.md), as on the laptop |
| "What time is it?" | Answers without Verify owner, from the laptop's clock |
| "Open Chrome on my laptop", "Mute my laptop" | Does it on the laptop at once |
| "Open YouTube on my laptop and search for soldering tips" | Opens that search in the laptop's browser |
| "Open the calculator", "Turn the volume down" | Asks first: "Should I do this: open the calculator on your laptop?" Say yes or no |

## Decisions

- **The laptop must be named.** The first version left apps and volume to the laptop. The owner then said "Allow laptop control". From the phone, "open YouTube" or "volume up" could still mean the phone, so LYA acts only when the sentence says "on my laptop", or after a yes to a question that says it.
- **Only the same small set.** Chrome, YouTube, Calculator, Notepad and File Explorer, a web search in the browser, and volume up, down and mute. No other program, no typing, no closing, no files, no shutdown.
- **A locked laptop is left alone.** LYA says that it is locked, and does nothing from that sentence. If Phone Chat runs as administrator, the phone gets no laptop control at all.
- **Verify owner is the key.** Without it no task, reminder, note or diary entry is read or changed, and nothing on the laptop is opened or changed. A "yes" given after the five minutes asks for it again.
- **Tasks and answers stay on the laptop's side.** They never join the text sent to the chat provider. For an unusual order the chat model sees the owner's sentence and the ability list, and LYA asks before any change. Private sentences are not sent.
- "Clear your diary" must be said on the laptop.
- "Search for ..." is still web research with sources.

## Results

The tests use the real phone route with a fake owner, temporary stores, and a pretend laptop and chat model.

| Check | Result |
| --- | --- |
| [48 phone requests written before the code](sealed-phone.txt) | 44 right on the first try. No wrong action |
| The 166 laptop requests of stage 1, said to the phone | The 135 without apps or volume changed the same things as on the laptop. The other 31 opened and changed nothing on it |
| 697 everyday sentences, each with and without Verify owner, old Phone Chat against new | Only "open youtube" gets another answer |

These three were measured before laptop control was added, and the 48 requests are still tested with it switched off. After it:

| Check | Result |
| --- | --- |
| [40 requests about the laptop, written before the code](sealed-laptop.txt) | 40 right on the first try |
| 34 sentences that only talk about the laptop, or ask for something not allowed | Nothing was opened or changed on it |
| 917 earlier sentences to the phone, before against after | 45 now get the question about the laptop. The rest are the same |
| 950 earlier sentences on the laptop itself, before against after | All the same |

- Of the 48, three of the four misses are "10 AM" where the list said "10:00". The fourth is "what's on my list", which does not say which list. She does not understand that on the laptop either.
- 25 of the 697 sentences name a task or an app without being an order, such as "youtube is full of ads". They now ask the chat model one more short question, as on the laptop. That costs a moment and one more of the free daily requests.

```bash
python review/2026-12-24-jarvis-phone/run_phone.py
```

```bash
python review/2026-12-24-jarvis-phone/run_phone.py --laptop
```

```bash
python -m pytest test_jarvis_phone.py
```

## Limits

- Untested: a real iPhone, the owner's voice, Windows and the real chat model.
- LYA asks Windows to open the app. She cannot see from the phone whether the window really appeared. The volume moves one step at a time.
- The laptop must be on, with Phone Chat running. Reminders ring there, not on the phone.
- The iPhone app and the live voice trial do not have this.
