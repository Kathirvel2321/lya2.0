# LYA Telegram Serverless investigation

Telegram Serverless runs JavaScript handlers and has an outbound HTTP SDK and a database. It cannot run the existing Python mobile runtime or the laptop's local model. See [Telegram Serverless](https://core.telegram.org/bots/serverless/). The existing local mobile runtime uses LYA's local and public model routes in `cloud/mobile_local.py`; the Oracle mobile runtime invokes Python inference on the server. Neither can supply answers while its host is unavailable.

## Proposed implementation

1. Verify owner access to Telegram Serverless and the platform's current quotas, pricing, data handling, and documented secret storage. Confirm a zero-cost online model, its rate limits, terms and availability before choosing it.
2. Connect a private bot to a serverless message handler. Restrict use to the owner's verified Telegram user ID and private chat. Do not infer identity from a username or the first person to contact the bot.
3. Connect the selected model using a supported secret mechanism. Send only chat text for the explicitly selected cloud route. Keep local/private LYA data, device actions and owner approvals outside this prototype until their trust and consent design is approved.
4. Test owner and unauthorized messages, model failures, timeouts, rate limits, delivery, and phone use with the laptop off. Review the data path and actual costs before using real content.

## Started locally

`tgcloud/lib/chat.js` implements a small message-processing core with sender checks, bounded input, an injected model call and a safe failure response. `node test-chat.mjs` tests it with fake identities and model responses. It is a prototype library, not a connected Telegram bot. It has no Telegram handler, chosen provider, secret storage or live deployment. Its checks do not establish Telegram's identity guarantees or platform behavior.

The documentation reviewed on 2026-12-06 does not establish a supported secret-injection mechanism for outbound provider keys or definitive account-specific quotas. Do not embed provider keys in source or deploy this project until those are resolved. The user must provide or privately configure the correct account connection when the platform is ready. The original Oracle boot volume and backup remain recovery resources.
