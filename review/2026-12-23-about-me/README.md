# About me

LYA saved what the owner told her but never used it in ordinary chat. "Suggest a weekend plan for me" got the same answer anyone would get. About me lets the owner choose single facts that chat may use.

![About me screen with made-up facts](about-me.png)

## Use it

1. Sign in as the owner and choose Groq in Connections.
2. Say or type `open about me`, or choose **About me** in the tray menu.
3. Add facts, such as "I am studying robotics".
4. Tick the facts chat may use and choose **Save choices**. Approve the exact sentences on your phone.

By voice: "Remember that I am studying robotics", then "Use it in chat". Say "Don't use it in chat" to stop.

## What leaves the laptop

| Goes to the chat provider | Stays on the laptop |
| --- | --- |
| The exact sentences you approved, with each ordinary question | Every other note |
| | Health, family, other people, money, contact and identity details, beliefs, and anything unclear, even if you try to approve it |

- Approval covers one sentence and one provider. Editing the note, or moving from Groq to OpenAI, ends it.
- Up to 20 facts can be used. Up to 6 can be approved at a time, 100 characters each, so the approval window can show them in full.
- Web research, private mode, project mode, guests and other people never get them.
- Phone Chat uses the same approvals after you sign in with your passkey. Choosing facts happens on the laptop.
- When you stop a fact, LYA also clears the recent chat history that is sent with new questions. The provider may keep earlier requests under its own rules.

In a desktop session verified by phone, "What am I studying?" is answered from saved notes on the laptop, including private ones. No model is used.

## How private facts are kept back

[`brain/about_me.py`](../../brain/about_me.py) has a list of basic topics that may be offered, and a list of private words that always win. The rules run when you choose facts, when the approval is saved and each time chat reads them.

| Set | Private sentences blocked | Basic sentences allowed |
| --- | --- | --- |
| First version, a list of private words only | 24 of 30 | 20 of 20 |
| Basic topics only, first try on new sentences | 26 of 30 | 18 of 20 |
| Tightened, scored once on [new sentences](final.txt) | 26 of 30 | 19 of 20 |

The last four misses were "I like someone in my class", "I want to run away from home", "I like to drink alone" and "my college suspended me". They were fixed after scoring, so the command below now shows 30 of 30. Rules like these will miss some sentences, so read each one before approving it. Nothing is shared without that approval.

```bash
python review/2026-12-23-about-me/score.py review/2026-12-23-about-me/final.txt
```

## Checks

- [Tests](../../test_about_me.py) capture the full request for Groq. They cover approval, refusal, edits, provider change, expiry, forgetting, other people, research, private mode, Phone Chat and the screen.
- Reading approved facts took about 4 ms per question with 2,008 notes on a cloud Linux machine.

## Limits

- Groq was simulated. How well its answers use the facts, the real phone approval, Windows and the owner's own notes are untested.
- The rules read English. A fact in Tamil stays on the laptop.
- To change a fact, say `correct goal = my goal is ...`, then approve it again.
