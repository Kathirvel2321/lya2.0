# LYA product direction

Recorded from the owner's discussion on 2026-09-10. This is a requirements record, not a claim that the features already work. Architecture suggestions below remain proposals.

## Purpose

Owner direction (2026-12-13) supersedes the earlier Oracle placement choice. The active storage and phone plan must work without Oracle. Use free capabilities of Obsidian, Notion and Telegram. Keep private records on the laptop, qualify shared behavior using synthetic data first, and avoid paid subscriptions or billable provisioning. See the [current storage map](cloud/portable_notes/README.md). Prior Oracle entries below are historical.

Owner budget clarification (2026-10-11): proceed using Oracle free-tier resources only. No paid upgrade, billable resource provisioning or resizing is authorized. Existing SSH-key access is verified; SSH access and machine capacity do not verify tenancy billing eligibility. Use fake-data/local development while any live resource-cost question remains unresolved. Owner follow-up (2026-10-13): confirmed in the Oracle console that the existing instance is covered by Always Free; this is owner-supplied confirmation, not independent tenancy/billing API verification. No paid provisioning or resize is authorized.

LYA is an ambitious personal assistant inspired by Jarvis: conversational, context-aware, able to research, plan and carry out useful tasks across the owner's connected devices. Face recognition is one supporting subsystem, not the project purpose. Build within the owner's existing hardware and zero-subscription budget using suitable open-source components.

## Required experience

- Recovery custody (updated 2026-10-14): an owner-controlled password manager is the intended location for the separate random recovery-envelope unlock key, but manager selection/setup remains pending. Owner clarified that the earlier "existing manager" choice was not confirmation of an available manager. Explain password-manager/cloud setup one step at a time; no actual entry or real key is configured by fake-data development. Real setup and clean-host recovery remain separate owner-controlled steps; secrets must not be requested in chat.

- Development-access intent clarification (2026-10-11): owner wants to build LYA from the personal phone and during permitted free time on a work-managed laptop, not merely use the deployed assistant. Recommended an isolated browser development workspace on existing Oracle resources, with no production secrets/deployment authority, fake test providers and GitHub development branches. code-server is a candidate, not installed; iPhone usability/private access/resource isolation need testing. github.dev is an immediate editing-only option without terminal/compute. Current native signed fixtures/Windows UI/voice/hardware acceptance are not promised to run unchanged on Linux. See review/2026-10-11-portable-access/DEVELOPMENT-ACCESS.md. No push, remote development setup, secret transfer, resource or runtime change authorized/performed by this clarification.

- Portable access clarification (2026-10-11): owner wants manual verification and LYA usable from a GitHub clone/another laptop without recreating provider credentials; clarified that the second laptop is work-managed. Added a disposable signed-fake-passkey manual memory/recovery walkthrough and access-boundary proposal in review/2026-10-11-portable-access/README.md, manual_demo.py and access-boundaries.mmd. Demo auto assertions and structural Mermaid check pass; real work-laptop compatibility untested. Recommended protected server provider credentials, separate client authentication and employer-permitted public-chat-only browser access with personal-phone passkey where supported; no work-device SSH/master/recovery key or private vault transfer. Existing DPAPI/local config explains clone limitations. Native HTTPS portability/device grant registry, encrypted shared storage and independent recovery remain planned. No secret upload, real enrollment, private migration, model/provider call, network policy or accepted runtime change authorized/performed by this discussion.

- Implementation checkpoint (2026-10-11): owner asked to test the work so far before proceeding. Fresh selected combined regressions pass: 82 Python checks (recent timing/contract/memory/recovery plus existing mobile and two native privacy checks), 18 simulated phone-client scenarios, 48 expected loopback HTTP outcomes, 12 rendered layout states/viewports and private TLS/page/header/unsigned-rejection/timing checks. Fourteen selected source hashes unchanged; no product code/deployment/private data/provider call or paid resource change. Artifacts and reproducible runner: review/2026-10-11-implementation-checkpoint/README.md and validation.json. Ready for the next isolated encrypted-storage/recovery development step, not live valuable shared writes. Real iPhone/voice/laptop-asleep acceptance, live database encryption, independent recovery/key custody and existing cost/placement gates remain pending; this was not a full-repository suite.

- Encrypted recovery prototype (2026-10-11): isolated brain/memory_recovery.py captures consistent SQLite snapshots including WAL, encrypts/authenticates bounded logical backups and value-free state checkpoints with installed Fernet, and restores only against a latest independently trusted anchor. Later-deleted/expired and unavailable newer values are suppressed; restored owners retain UUIDs with zero bindings/jobs. Seventeen new checks and 46 combined memory/contract/recovery checks pass with fake data. Schema version 2 adds transactional lineage/sequence; old fake schemas are refused without migration, earlier timing remains dated version 1 evidence. See review/2026-10-11-memory-recovery/README.md and validation.json. Backup encryption only: live/staged DB plaintext, actual independent storage/key custody/checkpoint acknowledgement/writer fencing and clean-host recovery are pending. No production import/deploy, private migration, paid resource or accepted behavior change. Next: qualify encrypted live storage and actual independent free recovery before valuable shared records.

- Selective memory baseline (2026-10-11): implemented isolated brain/memory_prototype.py with stable UUID owner/binding rotation fixtures, explicit approved typed records, project isolation, retention, revision conflicts, durable retry receipts, immediate keyword projection, outbox and deletion markers. Nineteen new memory checks plus ten prior contract checks pass (29 total), including process death before/after commit, SQLite page-limit exhaustion, revocation/cancellation rollback and concurrent corrections. A disposable 1,000-record run checks integrity/restart and reports storage-only timing in review/2026-10-11-memory-prototype/qualification.json. Plaintext fake-data baseline only; no real memories, production imports, deployment, encryption claim or qualified PostgreSQL/SQLCipher comparison. See that directory's README.md/validation.json. Next: encrypted engine/recovery qualification and later-deletion suppression before live records; existing runtime and free-only constraint preserved.

- Shared conversation contract (2026-10-11): next authorized slice is implemented and isolated-tested in brain/conversation.py, with trusted native/phone adapters, one style definition, matching existing pairing binding, separate sessions and pre/post-response expiry/revocation/cancellation checks. Ten new checks plus 34 existing mobile and two native owner/privacy checks pass; 18 synthetic client scenarios pass. This code is not connected to production chat paths or deployed; existing prompts, voice, interface, pairing and protected stores remain unchanged. See review/2026-10-11-conversation-contract/README.md. Next is fake-record selective memory with stable owner/credential-rotation mapping, explicit retention and tested recovery; valuable live records remain gated by placement, free-budget and recovery decisions.

- Implementation started (2026-10-11): owner requested the full roadmap one step at a time. First slice adds content-free per-request server timings for transcription, inference and voice, with fake-data baseline and guarded backend-only deployment; see review/2026-10-11-foundation/README.md. This measures the existing pipeline without changing accepted voice, pauses, clients or pairing. Shared memory, new databases/models/connectors and end-to-end speed remain future work; resource billing and recovery gates are unresolved.

- Architecture expansion (2026-10-11): owner requested deep primary-source research and the whole systematic brain/storage/platform architecture before implementation, including formats, capacities, speed, security and years of recovery. Detailed target and seven rendered diagrams plus an offline capacity explorer are in review/2026-10-11-system-architecture/README.md. Read-only resource counters support evaluating a separate PostgreSQL/pgvector shared-memory service; earlier SQLCipher proposal remains the compact comparison baseline. This is a recommendation for a new store, not an installed database or migration. Shared personal placement, actual Oracle cost eligibility, prototype performance and independent recovery remain gates. Current phone/laptop behavior and private local stores are unchanged.

- Owner correction (2026-10-11): the full neural-schema experience is unfinished on the laptop as well as the phone. Implemented storage commands are components, not acceptance of the full design. Both devices must be interfaces to one logical LYA with the same authenticated person, retained-memory policy/records and owner personality. Owner explicitly chose the laptop visual interface adapted to the phone screen. Mobile glass-panel/circle presentation is now implemented/deployed without changing its conversation script, service session or pairing; 18 simulated client and 12 synthetic rendered scenarios plus private TLS/source/security checks pass. Real phone visual acceptance and shared memory remain pending. For laptop-off memory, the proposed first scope is new explicitly saved facts/preferences in a separate encrypted Oracle store with server-side decryption; owner asked for a recommendation but has not approved this private-data placement. Existing private laptop notes/vault/photos/biometrics/credentials remain local. See review/2026-10-11-one-lya/README.md; no full neural-schema or shared-memory integration is claimed.

- Mobile conversation update (2026-10-10): owner accepted prior manual phone speech, then requested fewer taps, natural pause handling and familiar LYA voice. Explicit foreground Start conversation now auto-detects acoustic turn pauses, sends ordinary recognized questions, plays server-side Amy and re-listens after playback; manual controls remain. Same public model asset as desktop, no desktop feature changes or phone model storage. Existing phone authority/expiry and service memory cap preserved.217 isolated/18 client/24 Linux synthetic checks and deployed network/voice/source checks pass; final bounded long fixture about215.4MiB under256MiB. Acoustic pause detection is not semantic completion; no background wake, streaming output or spoken interruption during playback. Owner chose to test new mode later; live Safari pause/Amy/Stop and laptop-asleep acceptance remain pending/deferred. See review/2026-10-10-mobile-conversation/README.md; earlier mobile entries remain dated history.

- Owner clarification (2026-10-04): the current speaking voice is clean and replies sound good; preserve that output. Stabilize hearing and natural turn taking in a structured order: chosen microphone and incoming speech quality, accurate complete-question recognition, then pause/continuation/interruption behavior. A loudness meter does not establish understanding, and a headset does not prove clean microphone input. Do not blame pronunciation, declare defective hardware, promote a model or buy equipment without the relevant evidence. Pauses within a question should permit continuation; completed turns should get prompt replies; interruption should cancel stale work and speech. Nearby speakers and genuinely whispered speech require separate acceptance checks.
- Owner clarification (2026-10-03): finish capturing a spoken question before answering; never treat an uncertain or truncated transcript as a reliable request. Show actual listening/hearing, thinking and speaking states through microdot shapes in the existing circle, without a separate thinking status box. Spoken stop must interrupt a reply and cancel pending work. Use a more natural female voice within measured local latency limits. These are requirements; noisy-room recognition, acoustic echo rejection and owner voice acceptance still need live verification.
- Owner clarification (2026-09-27): hands-free speech is the main interface; typing is a public-place fallback. First acceptance gate: say "wake up LYA", hear a prompt for input, speak a question, hear the answer, then continue without touching the device. Test and confirm this step before expanding higher capabilities.
- Additional wake trigger requested (2026-09-27): two claps should wake LYA into that same conversation flow. Sound detection is a wake gesture only, never identity verification.
- Hands-free startup clarification (2026-09-27): start listening automatically after Windows sign-in; detect LYA/Laya/Leya/Elya-like names anywhere in a sentence without requiring a fixed prefix. Sleep and pre-sign-in listening are not implemented. Broader acoustic name matching can false-wake on similar ordinary words; it cannot grant authority.

- A native desktop presence, not a separate website or browser dashboard as the primary interface.
- "Hey LYA" / "wake up LYA" reveals a small circular assistant similar in interaction to Siri.
- Requested files, answers and task results appear in focused floating panels.
- Clicking/touching or saying "LYA zoom" / "open full screen" expands the workspace; shrinking returns to the orb.
- Mature, precise, clean futuristic styling. Avoid childish decoration, crowded HUDs and invented telemetry.
- Fast response, smooth motion, low idle resource consumption and graceful recovery are core requirements. Actual CPU, RAM, latency and stability must be measured; perfection is an aspiration, not a guarantee.
- Laptop and phone access, useful offline operation, and remote access to paired devices when connectivity permits.
- Owner clarification (2026-10-10): one logical LYA with laptop and iPhone as primary interfaces; the phone must keep answering when the laptop is asleep/off. Avoid model weights, LYA databases, retained chats/photos/recordings on the iPhone; small app/browser/network/passkey/session data is unavoidable. Researched direction: always-on shared service plus lightweight Home Screen client and preserved native desktop, private HTTPS/passkey pairing, explicit shared-state permissions and allowlisted device execution. iOS integration is limited to supported actions; no universal control or locked-screen custom wake guarantee. This extends the earlier laptop-hosted visitor-review proposal, not its current narrow permissions. Existing confidential local data/photos remain local until separately approved secure vault/relay work. See review/2026-10-10-two-device-lya/README.md and architecture.mmd. Proposal only, no deployment or data migration authorized by this feasibility discussion.

## Identity and permission requirements

- Mobile follow-up (2026-10-10): foreground phone Talk/Finish/transcript-review/Send, iPhone system speech/Read reply/Stop, unexpired-session restoration and fresh signed Verify owner are implemented/deployed. Existing expiry and private-authority boundaries remain. Owner explicitly approved the server-side speech key transfer; nothing secret is delivered to the phone. Ordinary owner-mode phrase requests verification only; iPhone controls its verification method and confidential tools/vault are not connected. Existing paired key and laptop voice remain unchanged. Generated public speech path and synthetic/network checks pass; live iPhone voice/Stop/owner proof pending, sleep test still owner-deferred. See review/2026-10-10-mobile-voice/README.md. Supersedes earlier text-only implementation status for these named mobile features only.
- Implementation stage (2026-10-10): the owner authorized starting the connection. A separate restricted Oracle public-text service and thin iPhone web page are implemented, isolated-tested and activated behind private Tailscale Serve HTTPS; public Funnel is off. Owner-approved exact-RP phone pairing/revocation commands preserve the native owner registration and laptop behavior. Certificate/page/rejection checks pass from the laptop; real iPhone passkey and laptop-asleep conversation acceptance remain pending. No private vault, biometric/photo migration, phone voice, notifications or Windows/iOS device tools are enabled by this stage. See review/2026-10-10-mobile-connection/README.md for the current walkthrough and boundaries; earlier proposal entries remain dated history.

- Owner clarification (2026-10-10): address the owner by the registered name after phone verification, with familiar capable conversation rather than repeated permission recitals. Familiar tone and approximate face greetings never grant confidential access. Provide an owner-approved local saved-data summary without exporting biometric features or credentials.
- Owner clarification (2026-10-10): unknown visitor photos should remain encrypted until the owner chooses register, keep, delete or block; the owner wants photo review and decisions on the iPhone as well as a mobile alert. Plan secure pairing first. This supersedes the earlier counts-only retention requirement, but is not implemented or enabled by this requirements entry. A new visible retention consent is needed because existing startup consent promised no saved photos. Keep the one brief visible startup check, camera closure and no continuous monitoring. Pairing/photo retention/mobile decisions/push remain planned in review/2026-10-10-owner-data-phone-plan/README.md; facial blocking cannot reliably prevent app launch or replace owner passkey proof.
- Owner clarification (2026-10-09): detailed face/voice enrollment is one-time setup; subsequent owner authority comes from signed iPhone proof. After explicit setup consent, attempt one brief visible local face observation when LYA opens, then close the camera. No periodic/hidden monitoring or detailed scan on ordinary questions. Approximate known-person recognition may enable only fixed everyday tools; it never unlocks confidential memory or registers an owner.
- Owner clarification (2026-10-09): owner alone chooses who is registered. Family/friends receive limited ordinary capabilities; unknown people receive general conversation without device or private access. Do not expose private memory to ordinary public question routing. Keep permission mechanics unobtrusive while making actual camera use/retention understandable. Current limited implementation covers Calculator and Chrome guest YouTube, plus ordinary text generation; arbitrary app/file control is not delegated.
- Owner clarification (2026-10-09): when the owner returns, offer a single save/discard choice after phone proof, without opening the camera. Current implementation keeps only bounded RAM activity counts and a short-lived unknown embedding for a separate explicit owner registration decision, not conversations or photos. Camera-off operation cannot detect a return or seat change; the owner signals “I'm back.” Confidential data remains in the existing protected encrypted local store; independent private cloud recovery is separate work.
- Everyday low-risk interactions use lightweight approximate laptop recognition for personalization. Uncertainty must not grant private access.
- With the present laptop camera/microphone, secure or confidential laptop actions require stronger verification through the paired phone, followed by execution on the laptop. A better desktop camera may change this later.
- Basic: general queries for unknown people.
- Intermediate: explicitly permitted tasks for recognized friends/family.
- Confidential delegated access: secret phrase plus explicit owner approval for the particular action.
- Highest sensitivity: primary admin only with strict fresh verification; cannot be delegated by merely knowing a phrase.
- Returning visitors can be recognized by name. Owner is asked about unfamiliar visitors and separately asked whether to add them. Person-specific conversations and learned facts must remain separated.
- Make camera use and biometric retention understandable and consensual.
- Structured admin enrollment is deferred. Do not enroll faces/voices or choose real credentials as part of development without a later enrollment request.

## Research candidates provided by the owner

- MiniMind: https://github.com/jingyaogong/minimind
- Recordly: https://github.com/webadderallorg/recordly
- DeerFlow: https://github.com/bytedance/deer-flow
- FreeLLMAPI: https://github.com/tashfeenahmed/freellmapi
- OmniRoute: https://github.com/diegosouzapw/OmniRoute
- OpenClaude: owner confirmed the name; exact repository remains unconfirmed.
- Oracle Cloud free-tier account: owner reports opening one; VM provisioning, shape, resources and applicable allowance remain unverified.

Evaluate each component for a specific capability, licensing, supported platforms, maintenance, real resource use, provider limits and integration cost. These projects are not all language models, and none has been approved for installation merely by appearing here.

## Proposed engineering direction

- Keep the desktop UI responsive independently of inference and long tasks. Stop decorative rendering when hidden and activate costly perception only when needed.
- Maintain one shared authorization path for every interface and tool. Phone approval should identify the exact pending operation and expire after use.
- Use cloud resources for optional heavier work while keeping essential local functions available during outages.
- Research evidence should inform important decisions. A council may review evidence and disagreements; agreement among models is not proof and cannot authorize actions.
- Use a fast single-model path for ordinary conversation and a bounded council for selected difficult decisions. Avoid installing multiple overlapping model gateways without demonstrated need.
- Establish measured performance budgets after confirming laptop and server specifications.

## Open details

- Phone is confirmed as iPhone; supported background behavior and approval UX need device testing.
- Laptop CPU/RAM/GPU (system information query was denied in this session).
- Whether an Oracle VM exists; its architecture, region, CPU/RAM and account limits.
- Exact OpenClaude repository.

## Further owner clarification

- Accessibility is a central motivation: people unable to use their hands should be able to operate supported device functions through LYA. Navigation, selection, scrolling, approvals and cancellation need hands-free paths.
- Available capabilities do not imply permission to act. LYA acts only following the owner's request or an explicitly authorized scheduled task; merely seeing something must not trigger changes.
- The owner wants goal-level instructions with conditional steps. LYA should inspect relevant state, choose steps within the authorized scope, execute and verify outcomes, and stop when uncertain or outside that scope.
- The requested example is opening Clash of Clans, checking free builders and resources, then choosing an affordable upgrade. This is a capability illustration, not authorization to operate the game now. Current LYA does not implement it. Automated gameplay also conflicts with Supercell's published rules; do not treat it as a suitable first integration.
- Folder browsing should appear as a smooth floating view connected to the orb, with navigation into folders, voice selection, scrolling and back navigation. Show permitted locations progressively rather than recursively loading the entire disk.
- User-directed visual customization should offer pattern/style previews, apply the owner's choice and support undo. Theme changes should use settings rather than rewriting executable code.
- Learning should retain useful preferences and validated workflows, with correction and forgetting. Do not promise human-level thought, universal device access, perfect reliability or automatic safe self-rewriting.
- For important decisions, provide evidence, alternatives, tradeoffs and disagreement when warranted instead of automatically agreeing with the owner.

## Learning and security clarification

The owner authorized implementing the plan in stages. LYA should distinguish temporary conversation from deliberately saved knowledge, organize retained information, and support admin-directed appearance changes from references. New behavior must not execute merely because a model generated it. The owner wants strong defensive protection, including for sensitive investigative use; no claim of being unhackable or suitable for police production use is justified by the current prototype or its tests.

## Conversational upgrades and visual references — 2026-09-10

The owner wants LYA to create and retain reusable capabilities from natural-language requests and adapt its file interface from a video reference. Examples: on request, inspect an authorized room camera for visible people; from a shared phone video, reproduce the useful folder-layout style, persist the choice and support undo. These are capability examples, not a request to activate cameras or monitor the phone now.

Desired learning flow: understand the request -> reuse existing tools/settings where possible -> draft a workflow or code change -> test with limited access -> preview/verify -> activate within applicable authorization -> retain a version with rollback. Generated skills must not modify core permissions or credentials. Camera observations must state coverage/uncertainty; saving a skill does not imply saving recordings. Video input needs an explicit sharing/capture integration. Neither end-to-end example is implemented today.

## Admin setup request — 2026-09-25

The owner has now requested admin setup. A device-only Windows verification
path was implemented and fake-tested; biometric enrollment remains separate.
The locally built Windows verifier is blocked by Application Control on this
machine, so no real admin has yet been created. Startup face recognition and
unknown-visitor photo retention remain requirements, not working features.
The camera cannot recognize anyone without actually activating; any future
capture needs a visible state and an explicit retention rule.

## Face personalization slice — 2026-10-14

The first native slice now connects the existing consented YuNet/SFace one-shot
worker to startup and wake checks. Owner/friend/family matches can select a
name, nickname, greeting and style for ordinary conversation, while face
familiarity still cannot create an owner session or unlock private actions.
Unknown-photo retention is a separate owner-approved setting; when enabled,
the local encrypted thumbnail is bounded, expires after seven days and is
reviewed only after phone proof. Friend/family promotion, delete, and
presentation preferences are implemented with synthetic temporary-store/Qt
checks. Real enrollment, target-laptop camera accuracy, liveness and phone
notification acceptance remain pending. See
`lya-external-work/lya-face-recognition/LYA_PERSONALIZATION_PLAN.md`.
