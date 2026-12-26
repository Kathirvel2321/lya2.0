# The Jarvis Core: LYA's biggest task

Studied and planned on 24 December 2026. **Stage 1 is built** and passes its isolated tests; it is untested on the real laptop. See [what it does and how it scored](../../review/2026-12-24-jarvis-core/README.md). It also works [in Phone Chat](../../review/2026-12-24-jarvis-phone/README.md). There, apps and volume need the words "on my laptop" or a yes. **Stage 2 is built** and passes its isolated tests: see [what it does and how it scored](../../review/2026-12-24-jarvis-advice/README.md). **Stage 3 changes are local and awaiting device qualification.** [Study conversation checks](../../test_study_conversation.py) cover follow-ups, corrections and reminders in English, Tamil and Tanglish. Desktop accepts “pause speaking” during a reply, and Phone Chat offers “Interrupt and talk”. [Phone browser checks](../../review/2026-12-24-study/check-progress.mjs) cover cancellation and late replies. The installed hearing models are English-only. [Local multilingual hearing](../guides/LYA_CONNECTIONS.md#local-tamil-and-tanglish-hearing) requires an installed multilingual model. **Stage 5 is built** and passes its isolated tests. See [the routines review](../../review/2026-12-26-jarvis-routines/README.md). Stages 4 and 6 await approval.

## The task in one sentence

Give LYA one central loop that **understands, plans, asks, acts, checks and then speaks**, and let every part she already has be used by it.

Before stage 1 her parts worked one at a time. Each sentence was compared with fixed phrases. If none fitted, the chat model answered, and that model cannot see her tasks or use her hands. So she could talk about work without doing it.

## Proof from the code before stage 1

I wrote [20 Jarvis-style requests](../../review/2026-12-24-jarvis-study/requests.txt) and gave them to the real brain with a [test](../../review/2026-12-24-jarvis-study/try_requests.py) that uses a fake owner and fake notes.

| Result | Requests |
| --- | --- |
| Finished | 1 ("remind me at 6 pm to call the bank") |
| Turned away, or asked for something else | 3 |
| Only the chat model talked; nothing was read or done | 16 |

"What should I do first and why" is one of the 16, although two tasks and an exam date were saved. "Remind me about the lab report at 7 pm and show my tasks" set nothing, because it holds two jobs. The desktop window adds no planning of its own; it passes such sentences to the same brain.

## What the real projects do

The film versions of Jarvis and Ultron do not exist. These are the strongest public projects I could read. I read selected source files and documents, not every line, and ran none of them.

| Project | The idea worth learning | What LYA should do with it |
| --- | --- | --- |
| [isair/jarvis](https://github.com/isair/jarvis) (`reply/planner.py`) | Writes a short plan before acting, at most 5 steps, each naming a real tool. After each step the plan says what comes next. Made for small models that otherwise stop after one step or invent an answer | The planner |
| [GLaDOS](https://github.com/dnhkng/GLaDOS) (`autonomy/loop.py`) | Separate watchers leave short reports. One reviewer decides whether to speak. Staying silent is a normal decision, and one event is announced once | Speaking first without being annoying |
| [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), Stanford (`approval_store.py`, `loop_guard.py`) | Four levels of risk, remembered permissions and requests that expire. Stops a loop that repeats the same action | Permission steps and the runner's limits |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) (`background_review.py`, `verification_evidence.py`) | After a conversation, looks for corrections and repeated work and turns them into skills. Keeps a record of what was really checked | Learning routines, and never saying "done" without a check |
| [OpenClaw](https://github.com/openclaw/openclaw) (`standing-orders.md`, `standing-intents.md`) | Three kinds of future work: at a time, when something happens, and long-term. Standing orders state scope, trigger, approval and when to stop | "If it rains", "when I say work mode" |
| [Ultron](https://github.com/modelscope/ultron), ModelScope (`SkillHub.md`) | A skill is made only after 5 similar experiences. A new version replaces the old one only if it scores higher | LYA's skills may not get worse by themselves |
| [Zuckerberg's Jarvis](https://techcrunch.com/2016/12/19/zuckerbergs-jarvis-home-ai-is-like-an-alexa-that-learns-your-musical-tastes), 2016 | Press reports of about 100 hours of work. Most trouble came from joining systems that did not speak the same language, and from missing context | Join the parts first; add new parts later |

### What not to copy

- **Installing one of them as LYA.** She would lose her own body, phone approval and storage. OpenClaw's skill market has also been attacked: [341 of 2,857 skills](https://dev.to/onlymakeai_c48c7734b1a892/clawhavoc-how-341-malicious-skills-targeted-openclaw-users-220m) were reported as malicious in one audit.
- **GLaDOS's always-open camera and isair's rolling record of nearby talk.** The owner's rule is no hidden or periodic watching.
- **Their large local models.** The laptop has an i3-1215U, 7.7 GB of memory and no suitable graphics card.
- **Skills that rewrite themselves without asking.**
- **Code from isair/jarvis.** Its licence is non-commercial. GLaDOS, Hermes and OpenClaw are MIT; OpenJarvis and Ultron are Apache 2.0. LYA takes ideas, and her code stays her own.

## How LYA's version works

```mermaid
flowchart LR
    say[You speak or type] --> plan[Plan: up to 5 steps]
    wake[Reminder, date, finished job] --> judge{Worth saying now?}
    judge -->|No| quiet[Stay silent]
    judge -->|Yes| voice
    plan --> ask{Needs your yes?}
    ask -->|Phone or spoken yes| act[Do one step]
    ask -->|No| act
    act --> check[Look at the real result]
    check -->|More steps| act
    check --> voice[Short spoken answer]
    check --> diary[Action diary]
```

**The safety idea that fits LYA.** The planner sees the owner's words and the list of abilities. It does not see notes, tasks or web pages. It writes steps such as "read tasks, choose the most urgent, remind at 7 PM". The laptop then fills in the private details itself. A web page or note can never add a step. Google DeepMind's [CaMeL](https://arxiv.org/abs/2503.18813) separates the plan from outside text in a similar way: it solved 77% of test tasks with that protection and 84% without.

## Every small part

### 1. Deciding

- One list of abilities. Each has a name, what it needs, its risk level, how to check it and how to undo it. Anything not on the list cannot be planned.
- Joined commands ("volume down and open calculator") are split by rules, with no model call.
- Open requests use one model call for the plan and at most one more for the wording. Two sites report that Groq's free plan fell to about 100 requests a day this month. This is unconfirmed, so the design stays small.
- At most 5 steps, and the same step never runs more than twice.
- A missing detail gets one short question. Two possible friends means asking, not guessing.
- "What should I do first?" is worked out from deadline, reminder time, how long it waited and what blocks other work. The laptop computes this, so the reason is real.
- She gives one recommendation and one reason, and says when she is unsure.

### 2. Doing

| Risk | Examples | What happens |
| --- | --- | --- |
| Only looking | Read tasks, notes, reminders, weather | Does it. Private reading still needs the verified owner |
| Easy to undo | Volume, open an app, add or move a reminder, save a note | Does it, says so, and accepts "undo that" |
| Reaches other people or the web in your name | Send a message or fill in a form | Shows the exact text and waits for a yes on the phone. Always |
| Never by herself | Pay, delete files, use a password, change security | Refuses and says who must do it |

- The existing [permissions](../../security/policy.py) and phone approval stay in charge. The planner can only ask.
- A yes covers that one action, exactly as shown, and expires.
- "Stop" cancels the current step and everything after it.
- If step 3 fails, she keeps the first two, says what failed and offers the next move.

### 3. Checking

- Each ability reads its result back: the reminder is in the list, the app is running, the note is in the file.
- "Done" is said only after that. Otherwise she says "I tried, but I could not confirm it".
- A diary in the encrypted store keeps what was asked, the steps, the result and the reason. It answers "why did you do that?", "what did you do yesterday?" and "undo that". Entries leave after 30 days.

### 4. Talking and behaving

- If work takes more than about a second, a short sign first: "Checking your tasks." No sign for instant answers.
- Long work gives one update, then the result. Never a list of internal steps.
- She stops speaking the moment she is interrupted, and remembers where she was.
- Spoken answers are one or two sentences. Details go on the panel.
- One character on laptop and phone: warm, calm, a little dry humour, an honest opinion, no flattery. No jokes about health, money, errors or anything sad.
- She disagrees once, with a reason, and then follows the owner's choice.
- She corrects herself plainly: "I was wrong about Friday. It is Saturday."
- The accepted voice, microphone and screen stay as they are.

### 5. Speaking first

- She may speak first about a due reminder, a deadline that is close with work still open, a finished long job, a failed backup and a morning summary.
- Before speaking she checks: is it useful now, is it new, is the owner free, and is it safe to say aloud? If one answer is no, she waits or stays silent.
- Quiet while the owner is talking and for a few seconds after. Quiet hours at night, except for reminders. The same event is said once.
- Private things are shown as "I have something for you" until the owner is verified.
- "Not now" and "don't tell me this again" are remembered.
- It uses clocks and saved data only. No camera, no listening for topics, and no model call to decide on silence.

### 6. Learning

- "When I say work mode, open Chrome and mute the volume" becomes a routine. She repeats it back and saves it after a yes.
- After the same steps on 3 different days she may offer a routine once.
- A corrected routine keeps its older version, so it can go back.
- She learns how to do things. She does not change her own program, permissions or model.

### 7. New hands, one at a time

Calendar, then message drafts, then sending after approval, then allowed file work, then the browser. Each is one new entry in the ability list with its own check and undo.

## Building order

Each stage ends with a full test run and a trial at home. The measure is the [20 requests](../../review/2026-12-24-jarvis-study/requests.txt), plus 40 new ones written and sealed before each stage is tuned.

| Stage | What the owner will notice | Finished when |
| --- | --- | --- |
| 1. Plan, act, check | Several jobs in one sentence; real answers about tasks and reminders; "undo that"; "why did you do that?" | 13 of the 20 requests work. On sealed requests 9 of 10 are right and no wrong action happens |
| 2. Advice | "What should I do first?", exam and project plans, morning summary on request | Every reason matches the saved data |
| 3. Conversation | Short signs, clean interruption, one character everywhere | The owner accepts it by ear on the real laptop |
| 4. Speaking first | She brings up what matters | In a one-week trial, at most one unwanted message a day |
| 5. Routines | "Work mode", "I am going to the lab" | A routine survives a restart, can be undone and cannot gain new powers |
| 6. New hands | Calendar, messages, files, browser | Each one passes its own check, refusal and undo tests |

Stage 1 comes first because all the others stand on it. It continues [roadmap task 12](LYA_TASK_ROADMAP.md) and needs no new account or paid service.

## Honest limits

- She will not be the film Jarvis. She can only do what is on her ability list, and she can still misunderstand.
- The quality of open plans depends on the free chat model. That is unmeasured, because no model key is available in the cloud workspace. It must be measured on the laptop.
- With no internet, joined commands and task answers still work. Open plans do not.
- A larger list of abilities makes planning harder, so new hands come last.
