# LYA files things by herself and checks them before answering

You talk normally. LYA decides whether something is worth keeping, what kind it is and where it belongs. Before she answers a question, she looks in your own notes. Nobody has to say "store this in Obsidian".

This works in the desktop after you verify with your phone, and in [Phone Chat](#in-phone-chat) after Verify owner. It is on by default.

## Where each thing goes

| You say | Kind | Place |
| --- | --- | --- |
| "My exam is on Friday", "I live in Salem" | About you | Locked notes on the laptop |
| "My mother has asthma", "my salary is ..." | Private | Locked notes only. The sentence is not sent to chat |
| "We decided to use servo motors for my robot arm project" | Decision, fix, next step, status, blocker, deadline or other project fact | Obsidian, in the project's own note |
| "I learned that wet batteries drain fast" | Lesson | Obsidian, `Learned` |
| "I have an idea, the robot could water plants", "I need to buy solder" | Idea, plan, list | Notion once connected. Until then Obsidian, `Ideas` |
| "My wifi password is ..." | Secret | Nowhere. LYA points to Bitwarden and does not send it to chat |
| "I am tired", "what is gravity?", "I saw a dog in the park" | Ordinary talk | Not saved. [How she tells](../2026-12-24-casual-notes/README.md) |
| Encrypted daily copy of notes, tasks, reminders, routines and Obsidian notes | Copy | Backblaze once connected |

One thousand locked notes and one thousand Obsidian lines took 2.5 MB on the laptop, including the automatic copies.

## Before she answers

1. She decides what kind of question it is: about your own life or work, or general.
2. She checks the locked notes and Obsidian. Notion is read for ideas, plans and lists, or when the first two have nothing.
3. If your notes answer it, she quotes them with the place and date. No chat model is asked.
4. If it is a general question and a note matches every important word, you get the note and the normal answer. The note itself is not sent to chat.
5. If only a note could answer it and there is none, she says so and does not guess.

## What to say

| Say | What happens |
| --- | --- |
| "Undo that" | Takes back the last thing she saved by herself |
| "Where did you save that?" / "What did you save?" | Tells you |
| "Where do you keep my data?" | Lists the places and what is connected |
| "Stop saving automatically" / "Start saving automatically" | Turns it off or on. "Remember that" always works |
| "Connect Notion" / "Connect Backblaze" | Asks your phone once, then uses it. "Disconnect ..." stops |

## In Phone Chat

Choose **Verify owner** in Connection first. It lasts five minutes. Then everything above works by voice or typing, in the same places as the desktop.

- After the five minutes, LYA saves nothing and opens no note. A question that only your notes can answer gets "Choose Verify owner". Other questions go to chat as before, and so do private sentences.
- Passwords and keys are held back even without Verify owner.
- "Undo that" works for things saved in the same phone session, which ends after 15 minutes or when you sign out.
- "Connect Notion" and "Connect Backblaze" must be said on the laptop. Disconnecting works from the phone.
- "Stop saving automatically" applies to the phone and the desktop together.

## Connect Notion and Backblaze

Double-click `connect-lya-storage.cmd` in the LYA folder and choose a number. It explains each step, hides the keys while you paste them, checks them and keeps them in Windows Credential Manager. Then say "connect Notion" or "connect Backblaze" to LYA.

Backblaze also needs the daily backup, because its passphrase protects the copy. Say "daily backup" first. Keep the passphrase somewhere other than this laptop. Without it nobody can open the copies, including you. Option 4 in the same tool brings the newest copies back, also on a new laptop.

## What to know

- **Obsidian notes are plain text on this laptop.** Anyone who opens your unlocked Windows account can read them. Private topics go to the locked notes instead, but the check uses word patterns and can miss one.
- **Notion can read what is in Notion.** Only ideas, plans and lists go there. LYA reads at most 1,000 lines of that page.
- **Ordinary conversation still goes to your chat provider**, including the sentence she files. Only private sentences and secrets are held back.
- **Backblaze copies stay until you delete them there.** Something you asked LYA to forget can remain in an older copy.
- Obsidian lines are only added at the end of a note. Your own text is never changed. "Undo that" removes only the line LYA added.
- The iPhone app and the live voice trial do not do this yet. Older notes are not moved.
- English only. Other languages are treated as ordinary talk.

## How well she sorts

[Fixed phrases](../../brain/filing.py) and a 42 KB table of word weights run on the laptop. The table was trained on [invented sentences](../../tools/filing_examples.txt) and does not learn from your notes.

| List | Useful messages kept | Ordinary messages saved by mistake |
| --- | --- | --- |
| [Used while building](tune.txt) | 52 of 53 | 0 of 40 |
| [Written before tuning, scored at the end](sealed.txt) | 44 of 49 | 0 of 48 |
| [Everyday moments](sealed-moments.txt) | 14 of 15 | 2 of 30 |
| [Spoken style without punctuation](sealed-spoken.txt) | 13 of 13 | 2 of 10 |
| [Family, health and money](sealed-private.txt) | 6 of 12 | 0 of 10 |
| [The same topics after a fix](sealed-private-2.txt) | 11 of 12 | 1 of 10 |

These are first scores on each list. None of them had stories about the day, and she saved 43 of 99 such sentences. [After a later fix](../2026-12-24-casual-notes/README.md) it was 8 of 99. The later lists exist because the first two missed problems: 17 of 40 passing moments such as "I am bored today" were saved as facts, "I have an idea the robot could water the plants" was missed without its comma, and private news such as "my sister is pregnant" went to chat as ordinary talk. Several of these mistakes were then fixed, so the command below can show better numbers. A private sentence she does not recognize still goes to the chat provider. The developer wrote every list, so real speech will find more mistakes. Say "undo that" for a wrong one and "remember that ..." for a missed one.

```bash
python review/2026-12-24-automatic-memory/check.py sealed-spoken
```

## Checks

- [Tests](../../test_automatic_memory.py) use a fake owner, temporary folders, and pretend Notion and Backblaze services. They cover each place, undo, updates, secrets, guests, private mode, failures, restarts, unsafe file names, public buckets, a wrong passphrase, and bringing everything back with another Windows key.
- Phone Chat has its own tests for speech, sessions, the five-minute limit, a model that is down, and what reaches the chat provider.
- With 1,000 locked notes and 1,000 Obsidian lines on a cloud Linux machine, looking up an answer took about 0.06 seconds. A phone turn needed at most 0.12 seconds before the chat model.
- **Not tested:** the real Notion and Backblaze services, Windows, a real iPhone, the setup tool on Windows, the Obsidian app, real speech and the owner's own notes.
