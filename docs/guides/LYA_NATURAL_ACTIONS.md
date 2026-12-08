# Natural commands on LYA Desktop

Type a request into LYA or say it after waking LYA. You can use everyday phrasing, an optional “Lya” or “Buddy,” and sentence punctuation.

| Say or type | What LYA does |
| --- | --- |
| “Lya, could you bring up my chat window?” | Opens the chat panel. |
| “Can you make the conversation full screen?” | Shows chat in full screen. |
| “Take the chat out of full screen, please.” | Restores the chat window. |
| “Would you hide the conversation for me?” | Closes the panel using the existing close behavior. |
| “Could you bring up the calculater for me?” | Opens Calculator if the current session or recognized user has access. |
| “Please launch YouTube.” | Uses the existing, permission checked Chrome guest launch. |
| “Can you verify me on my phone?” | Requests owner approval through the previously paired iPhone. The owner session starts after signed approval. |
| “Could you open it?” | Asks you to name the app or chat panel. |

The parser works locally with a bounded vocabulary. It recognizes several ways to ask for the actions above, and Calculator tolerates one missing, extra, replaced, or transposed letter. Ordinary questions continue to use the usual conversation path. For other actions, use their documented commands.

## How the code fits together

[The local parser](../../brain/action_intent.py) separates optional conversational framing from the action and target. It returns known app names or chat controls. It matches the whole request so a sentence mentioning a command, a path, or multiple instructions cannot become one of these actions by partial matching.

[The desktop](../../desktop/experience.py) dispatches chat controls to its existing handlers. [The brain](../../brain/workflow.py) applies the existing app access and cancellation checks before calling the launcher and reports whether the launcher returned success or failed. [Phone intent recognition](../../brain/phone_intent.py) enters the existing phone approval flow. It does not issue credentials or establish an owner session.

To extend this set, connect a well-scoped phrase or target to an existing handler and test both successful requests and phrases that should stay in conversation. For actions that require access, include a denied case and check that the handler was never called. New iPhone chat actions, general model based action selection, and follow-up pronoun resolution are outside this slice.
