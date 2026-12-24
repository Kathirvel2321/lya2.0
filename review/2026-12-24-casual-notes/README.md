# LYA no longer saves small talk

You talk about your day, and LYA should keep only what you may need later. Before this change she also saved sentences such as "I saw a squirrel in the garden" as facts about you.

## The rule

| You say | What she does |
| --- | --- |
| "I sold my old bike to Karthik", "I paid the electricity bill", "I kept the spare key under the blue pot" | Saves it. It is still true tomorrow, or you may ask about it |
| "My teacher said the project is due on 4 January" | Saves it. It has a date to remember |
| "I finished my homework and opened YouTube", "the volume on my phone is broken" | Does not save it, and answers normally |
| "My friend laughed at my haircut" | Does not save it. It is about another person, so it does not go to chat either |
| "My salary came late", "my father shouted at my mother and she cried" | Same as before: locked notes on the laptop, not sent to chat |

"Remember that ..." still saves anything. Decisions, ideas, plans, lists, fixes and lessons are sorted as before. It works the same way on the desktop and in Phone Chat.

## Results

The first two lists were saved in the project before the sorter was changed. The third was written meanwhile and read only when the sorter was finished. These are first scores.

| List | Small talk saved: before | After | Useful kept: before | After |
| --- | --- | --- | --- | --- |
| [Written by a small language model](unseen-machine.txt) | 12 of 35 | 3 of 35 | 14 of 17 | 14 of 17 |
| [Written by the developer](unseen-own.txt) | 15 of 25 | 0 of 25 | 23 of 25 | 23 of 25 |
| [Last list, same small model](unseen-last.txt) | 16 of 39 | 5 of 39 | 13 of 18 | 13 of 18 |
| **Together** | **43 of 99** | **8 of 99** | **50 of 60** | **50 of 60** |

One more mistake was fixed after that, a phone battery that "died", so the last list now shows 4 of 39. The [practice list](practice.txt) was read while working, so its score proves little. The [older lists](../2026-12-24-automatic-memory/README.md#how-well-she-sorts) score as before.

```bash
python review/2026-12-24-automatic-memory/check.py ../2026-12-24-casual-notes/unseen-last
```

## What to know

- About 1 in 12 casual sentences can still be saved. Say "undo that".
- While a project is the topic, "I finished ..." still counts as its progress, even about homework.
- About 1 in 6 useful sentences is missed, as before. Say "remember that ...".
- Small talk about other people gets a short answer that it was not sent to chat, not a conversation. LYA was already that careful; she used to save the sentence too.
- A sentence with a word such as "cancer", "money" or "crying" is still saved in the locked notes, even when it is small talk.
- Notes that were already saved stay. Nothing is deleted by this change.
- The labels are the developer's own judgment. Real speech and the owner's own words have not been measured.
