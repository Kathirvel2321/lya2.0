# LYA crystal desktop milestone

Docked crystal update (2026-11-26): the same curved blue crystal now shrinks
into the compact dock after the introduction. The glow comes from inside the
glass. Cyan responds to listening, violet moves while LYA thinks, blue marks
file activity, and jade shifts while LYA speaks. Amber and rose mark approval
and error states. Reduced motion keeps the light still. Click the docked
crystal to open the existing glass panel.

Approved body replacement (2026-10-14): the normal launcher now uses
`assets/lya-reference-body.png`, the front render of the owner-approved curved
blue glass model. Its source export is `assets/lya-reference-body.glb`.
The desktop displays the baked render; it does not render live 3D refraction.
Existing voice, controls, tint effects and circle docking remain in place.
The earlier experimental bake remains available through the artwork menu;
`--model-art` explicitly selects it when invoking `desktop/app.py` directly.
Quit/reopen LYA through the usual launcher to load the new default.
Run `.venv-asr/Scripts/python.exe desktop/check_approved_body.py` for isolated
widget checks and five previews, without starting the assistant or sensors.
See [installation evidence](../review/2026-10-14-approved-body-install/README.md).

Visitor personalization slice (2026-10-14): after the owner explicitly enables
startup recognition, one visible local YuNet/SFace check runs at startup and on
an LYA wake, then the camera closes. A match can choose the owner/friend/family
conversation style and limited everyday tools; it never creates an owner
session or unlocks private actions. `enable visitor photos` is a separate
owner-approved setting. When enabled, an unrecognized face is stored as a
bounded encrypted local thumbnail, surfaced through a neutral tray alert, and
shown only in the phone-verified `visitor review` dialog. The owner can delete
it or save it as a friend/family profile with a name, nickname and presentation
preferences. Real camera accuracy, liveness and device notification delivery
still require owner-run acceptance; synthetic storage/UI checks cover the
state boundaries.

Old owner registration (2026-10-08): the owner explicitly requested removal for
an entirely new signup. The tested offline maintenance retired the old login
records after a verified protected encrypted backup. Old memories/vault data stay
bound to inactive identities; new signup does not inherit them. API keys and the
encryption key were preserved. Fully quit/reopen LYA and say `register admin`;
fresh signed phone enrollment is still required. This is not a voice-reset feature.
See [retirement checks and limits](../archive/history/reviews/2026-10-08-legacy-owner-retirement/README.md).

Owner walkthrough presentation (2026-10-08): registration now uses a plain,
voice-led screen with coloured native particles: rounded listening rings,
speaking waves and crossing thinking paths. No diamond, bitmap artwork or routine
text is rendered. Repeat/continue/cancel symbols retain keyboard and screen-reader
names. Phone verification still uses the browser's secure prompt; exact protected
action details remain reviewable there before signing. This presentation replaces
the earlier registration artwork; the ordinary LYA interface is unchanged.
See [current previews and isolated checks](../archive/history/reviews/2026-10-08-voice-particle-registration/README.md).

Owner access (2026-10-08): `register admin` / `sign in` now opens LYA's
voice-guided phone-passkey screen, without a Windows identity prompt. New owners
on an empty store create and verify a passkey before any profile is saved;
returning owners get a five-minute session. Private operations still need a
fresh phone proof for the exact action. Legacy or ambiguous profiles remain
locked for separate trusted migration; no identity data or key was replaced.
Camera/voice/hearing/startup defaults are preserved. Synthetic integration is
checked; actual iPhone/browser enrollment and migration remain unverified.
Install the pinned UI requirements and reopen the existing launcher to load it.
See [implementation, research, limits and screen previews](../archive/history/reviews/2026-10-08-owner-passkeys/README.md).

Camera focus/security (2026-10-06): camera start and camera questions now require
an existing verified LYA administrator session, checked against the protected
active owner record and expiry. Guest or color-only sessions cannot open it.
Owner sign-in is not live-verified; enrollment remains deferred, so this gate
may deliberately keep the camera locked until existing verification succeeds.
The normal launcher, accepted hearing and speaking voice were preserved.

`find my bottle` / `what am I pointing at?` marks the same detected target used
in the answer. `what all can you see?` shows up to 12 distinct numbered objects
and describes them one by one with matching highlights. `stop` cancels narration;
`Live view` resumes the preview; `close camera` clears it. Marking uses explicitly
labeled checked pixels rather than presenting stale boxes as live tracking.
Unclear targets request clarification and unsupported categories are not guessed.

The existing local models, 15-FPS preview, two analyses/second and bounded session
remain. Camera frames are transient/local, no image cloud calls or recording;
camera observations stay out of chat history. Access loss, expiry, close/hide,
minimize and sleep stop the view. Isolated/public-fixture tests and a short fake-
camera resource check passed; owner-room accuracy and sustained device load are
pending. See [implementation, limits and native synthetic previews](../archive/history/reviews/2026-10-06-camera-focus-research/implementation.md).

Camera references (2026-10-05): local common-object analysis now accepts
`what object is this?`, `what am I holding?`, and `what am I pointing at?`.
Bare `what is this?` / `what's this?` uses an already-active camera only.
Reopen LYA to load changes, say `open camera`, hold a bottle/cup in the center,
then ask the bare question. For pointing, keep the extended index finger and
target visible in the same image. Multiple/unclear targets request clarification.
Say `close camera` or close the preview to release it; sessions remain bounded.
Camera analysis stays local with no saved image/video or cloud image call.
The detector supports common categories, not every object (pens unsupported).
Pointing selects along a 2D image direction, not physical distance or a 3D target.
Implemented and isolated/public-fixture tested; owner live accuracy pending.
Voice/hearing, interface appearance, credential and startup behavior were preserved.
See [camera review](../archive/history/reviews/2026-10-05-camera-objects/README.md).

Camera routing follow-up (2026-10-05): natural direct commands such as
`please open the camera` and `open the camera and see me` now reach the local
camera handler instead of the general brain action route. `Can you see me?`
uses current person/face-presence detections, without claiming identity.
`Please close the camera` uses the same local close control. Negations,
how/why mentions and camera-settings requests do not activate it.
Reopen LYA to load this follow-up. Live owner retry remains pending.

The normal Windows launcher reuses the NVIDIA key saved in Windows Credential
Manager. If a key is needed, LYA opens Connections before starting the desktop
and listener. Once LYA is running, open Connections from its Windows tray menu.
See the [Connections setup guide](../docs/guides/LYA_CONNECTIONS.md).

Use `launch-lya.cmd --bitwarden` to unlock the vault and enable
[phone approved NVIDIA key saving](../docs/guides/LYA_BITWARDEN_SECRETS.md).

Current conversation and design status (2026-10-05): the normal launcher now uses
NVIDIA Parakeet questions with a bounded NVIDIA-hosted Whisper backup and hidden
session-only key entry. The owner reports a successful integrated conversation;
Whisper has qualified accuracy acceptance. Offline owner hearing remains failed.
Online questions follow the owner's ongoing online-mode choice. Private mode
blocks online hearing and asks for text; enable it before confidential speech.

During the existing 45-second conversation window, saying Lya inside a question
preserves the complete sentence. A standalone address while awake no longer
replays the greeting. A turn that starts awake remains a conversation turn even
if capture/decoding exceeds that idle window. Explicit stop/sleep still ends it.

The native panel now has faceted graphite surfaces, visible reply titles,
paragraph and speaker styling, and readable placement beside the crystal when
space above is limited. Listening uses diamond microdots, thinking uses crossing
paths, and speaking uses a wave. State labels follow actual voice events. The
existing crystal artwork, speaking voice and reduced-motion controls are retained.
Restart LYA through `launch-lya.cmd` to load these changes. The new routing and
design have isolated validation and synthetic previews; live owner acceptance
is still pending. See [conversation/design review](../review/2026-10-05-conversation-design/README.md).
The older dated milestones below describe their status at that time.

Current voice implementation (2026-10-04): microphone wake is enabled at launch;
command audio stays local unless `--cloud-voice` is explicitly passed. An installed
Whisper English model can be selected experimentally; the owner recording did
not pass its accuracy check, so it is not the default. Vosk still handles wake
and spoken interruption. This is implementation status, not owner
acceptance of recognition, noise handling or latency. Older milestones below are
historical.

Uncertain speech now gets one clarification, then returns to waiting for Lya
after a second uncertain turn. The answer card shows the uncertain candidate
without dispatching it or adding it to chat history; quiet mode keeps retries
silent. A possible volume request receives a short-command suggestion.
Recognized requests such as `lower the volume`, `volume up` and
`can you make my volume low in this device` now use the local volume handler
after the existing verified-session gate. Guest/color-only sessions cannot
change volume. The handler sends one relative volume key step; mute uses the
existing hardware toggle. It does not set an absolute percentage or read back
the actual device level. No hearing accuracy or real volume outcome has been
accepted from these isolated checks. Restart LYA to load source changes.
See [retry/volume repair](../archive/history/reviews/2026-10-04-volume-retry/README.md).

The orb/tray menu has **Microphone** and **Command recognition (local)** choices.
Selections last for this process only. Switching microphones waits for the old
reader to close; selecting an unavailable input fails instead of using another
microphone. Questions permit 2.5-second internal quiet gaps and up to 120 seconds;
reaching the limit rejects the unfinished question.

Free local model setup, from the project root:

```powershell
.\.venv-ui\Scripts\python.exe -m pip install -r audio\requirements-local-asr.txt
.\.venv-ui\Scripts\python.exe tools\setup_local_asr.py --engine whisper
.\.venv-ui\Scripts\python.exe desktop\app.py --command-asr whisper --skip-setup
```

For faster local hearing, install Parakeet once (about 460 MB to download, 630 MB on disk
and 1 GB of memory while running):

```powershell
.\.venv-ui\Scripts\python.exe -m pip install sherpa-onnx==2.0.4
.\.venv-ui\Scripts\python.exe tools\setup_fast_hearing.py
```

Skip this on a laptop with little free memory. An 8 GB laptop may slow down.
Restart LYA Phone Chat to use it there. On the desktop, choose **Command recognition (local)**,
then **Fast hearing (Parakeet)**, or start with `--command-asr parakeet`. The normal launcher
still sends questions to NVIDIA. See the [measurements and limits](../review/2026-12-23-body-voice-memory/README.md).

The setup downloads public model files and verifies publisher LFS checksums.
Recognition requires all model/tokenizer files and never downloads them at runtime.
`--skip-setup` bypasses the first-run setup screen; it grants no authentication.
Use `--no-voice` to start without microphone collection, `--microphone "Exact input name"`
to select an input for this session, or `--command-asr vosk` for the legacy command
recognizer. `--system-dictation --skip-setup` prepares the chat composer with
LYA's microphone off. Enable Windows **Voice Access**, choose **English–India**
and its input microphone, dictate into the composer, then say **press Enter**.
This is an independent dictation fallback, not an embedded Voice Access API;
its owner recognition and spoken-key-command accuracy remain untested. Windows
Voice Access needs a one-time language download and works offline afterward.
[Microsoft setup](https://support.microsoft.com/en-us/accessibility/windows/voice-access/set-up-voice-access).
Local speech input does not alter the configured text-brain route or
authorize private actions. See the latest dated project-brain voice entry for the
actual acceptance status before enabling a candidate recognizer.

Latest (2026-09-17): fixed circle clipping; ordinary answer-only cards; explicit
chat open/close/full-screen/restore; independent project-file windows; one baked
360-degree greeting rotation and persistent-crystal command. See
[controls and limits](qa/2026-09-17-window-controls/README.md).
Chat history is rendered once; each new question appears immediately and only
the newest LYA reply receives the typewriter animation.
After a compact answer finishes, simply start typing: the answer card changes to
the one-line input and preserves the first typed character. Enter also opens it.
Descriptions below preserve earlier milestones.

## Current launch experience (2026-09-17)

Run `launch-lya.cmd`: the owner's baked crystal appears at the bottom center with a guest
greeting, then gently crossfades into a glowing circle over 1.1 seconds. Click it for a one-line glass input.
Answers open in a small card; type `open chat` for the expanded conversation view,
or `show files` for approved project documents. Escape/stop closes the result.
The transcript is temporary display history and clears when the panel closes.
Cards grow above the circle with a 450 ms transition. Ordinary answers have no
branding header or title and reveal short answers gently, while longer replies finish within about 1.2 seconds. Reduced motion
shows the whole answer immediately. Idle rendering and completed text timers stop.

The launch defaults to the approved reference body; `--original-art`
also selects this default. `--reduced-motion` skips movement and text reveal.
`--show-panel` remains accepted for launcher compatibility; launch now starts with
the greeting rather than a large chat panel. No recognition or voice is activated.
See [interaction and performance evidence](../archive/history/desktop-qa/2026-09-16-compact/README.md).
Older milestone descriptions below describe the base panel before this change.

The user's custom black-chrome crystal is now a small native Windows widget, with
an attached translucent result panel. This is the first implementation of the new
desktop presentation layer. It does not import the legacy runtime.

## Start it

Double-click `launch-lya.cmd`, or run this from the project root in PowerShell.
It opens the panel and works without changing PowerShell's execution policy:

```powershell
.\launch-lya.cmd
```

The existing PowerShell launcher is also available if scripts are permitted:

```powershell
.\launch-lya.ps1
```

Or run directly to see any startup errors:

```powershell
.\.venv-ui\Scripts\python.exe desktop\app.py
```

Optional: `--show-panel` opens the card at launch; `--reduced-motion` disables the
crystal's gentle movement and color-transition animations. The PowerShell launcher
accepts `-ShowPanel` and `-ReduceMotion` and uses `pythonw.exe` to avoid a console.

The `.cmd` launcher always opens the panel; use `--reduced-motion` with it to
disable animations. It starts the installed Python executable directly, never
changes execution policy, and does not enable microphone/camera collection.

The isolated environment is already installed on this workspace with Python
3.12.14 and PySide6 Essentials 6.11.2. To create a new environment on another
machine with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv-ui
.\.venv-ui\Scripts\python.exe -m pip install -r desktop\requirements.txt
```

## Use it

- Click the crystal or press Enter/Space while it has focus to open the panel.
- Drag the crystal. The result panel follows and stays inside the current monitor's
  available work area, avoiding the taskbar. It opens to the left or right when
  possible and shifts upward in tight spaces.
- Type `show files`, or click Project files. These are actual saved LYA project
  documents, not a connected private vault. Double-click a row or press Enter to
  read it. Nothing is executed, edited or uploaded.
- `time` shows the local time. `help` lists the implemented commands.
- Right-click the crystal or use the tray menu to preview colors and change motion
  or opacity. Cosmetic person choices do not identify anyone or grant permissions.
- Escape/`stop` closes the card and rejects stale read results. Ctrl+M toggles
  reduced motion. Ctrl+Q quits. The tray menu can also wake, sleep, recenter or quit.

Person palettes: guest ice, admin amber, family violet, friend jade. Task accents
take priority: listening cyan, thinking violet, files blue, success green,
approval amber, error rose. `task idle` returns to the selected person palette.
The crystal keeps its original cyan/amber fissures with a restrained color wash
and changing aura, rather than replacing the user's artwork with a generic circle.

## Design and implementation

- Two compact native Qt windows; no browser, web server, full-screen overlay or
  background desktop screenshot sampling.
- Original artwork copied unchanged to `assets/crystal-original.png`. A native
  painter clip follows its silhouette; the original gray background is not shown.
  This is a 2D artwork animation, not a reconstructed rotatable 3D model.
- Cached tinted pixmaps, 420ms color interpolation and a low-amplitude timed drift.
  Decorative drift runs at 30Hz for at most three seconds per interaction; Qt
  drives color transitions separately. Idle, hidden and reduced-motion orbs stop
  the drift timer; hidden/reduced-motion color changes are immediate.
- Card opens with a 260ms movement from the crystal's direction and a 210ms fade.
  Only geometry/opacity animate; document contents do not reflow during the reveal.
- Dark translucent glass, opaque text, subtle shadow, inner highlight and outline
  provide contrast against light or dark wallpapers. An opaque option is available.
  This is a tinted glass treatment, not OS-level acrylic/background blur.
- Document reading runs in a single worker. A generation id prevents completion
  callbacks from reopening a dismissed result. Reads are allowlisted to four
  project documents and limited to 64,000 characters; links never open externally.

Qt references used: [translucent QWidget windows](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QWidget.html)
and [property animations](https://doc.qt.io/qt-6/qpropertyanimation.html).

## Check it

```powershell
.\.venv-ui\Scripts\python.exe -B desktop\check_ui.py
```

The checks exercise alpha/native-window setup, monitor bounds (including negative
coordinates), keyboard use, cosmetic-role isolation, read allowlisting, stale-result
cancellation and animation lifecycle. They render actual widgets over synthetic
light and dark backgrounds in `qa/` and save a short timing sample in
`qa/measurement.json`. Screenshots are UI test fixtures, not captures of the user's
desktop. Short paint timings are not guarantees of frame rate, battery use or
long-duration stability under model/camera workloads.

## Brain workflow milestone (2026-09-13)

Type `brain demo` for a labelled synthetic demonstration, `brain status` for
readiness, `brain help` for memory commands, or `who am i` for session identity.
Requests run on a background worker; closing the panel suppresses late results.
See [the brain guide](../docs/architecture/LYA_BRAIN_WORKFLOW.md) for lifetimes, graph and council.

The desktop starts as a guest. `register admin` / `sign in` opens a local
Windows verification flow that can create or reopen a device-only admin
profile in the encrypted runtime store. This machine's Application Control
policy currently blocks the locally built verifier, so no live admin has been
registered here. Phone approval is still not connected; personal memory and
other owner-tier operations remain locked even after device-only sign-in.
General model responses require a selected, reachable local model; none was
reachable during this check. Cosmetic role selection never grants access.

Voice has an optional bridge with readiness/error indicators. The desktop requires
a local Vosk model before recording, with no transcription cloud fallback. That
model is missing in the checked environment; live wake/recognition is unverified.
The separate legacy voice module also contains online speech services, which are
not evidence that offline voice works. No sensor or online speech test was run
in the isolated brain acceptance pack.

## Artwork attempt provenance

The original is the owner's `ChatGPT Image Sep 12, 2026, 06_46_46 PM.png`. A built-in
ImageGen background-extraction attempt produced a baked checkerboard rather than
alpha, so that generated output is not used by the app. No replacement raster or
CLI image API was installed. The original source is displayed through the native
silhouette clip instead.

Prompt used: “Use case: background-extraction. Edit target: the attached user's
custom LYA crystal. Create a production desktop sprite by removing ONLY the flat
gray background. Preserve the original single floating jagged black chrome crystal,
exact tall diamond silhouette, facets, glass reflections, and cyan and amber
illuminated fissures. Do not redesign it, do not add rings or text. Genuine
transparent alpha background (not a checkerboard painted into image), clean finely
antialiased edges, no backdrop, no cast shadow beyond the crystal, no floor. Center
the full uncut crystal with a little transparent padding. Return PNG with
transparency. This image will be a small floating native desktop assistant.”


## Owner's 3D crystal (2026-09-15)

The earlier orb remains the default: short measurements showed higher process CPU
with the new artwork. To try it, right-click the orb and select **Use 3D model
artwork (baked, experimental)**, or launch:

```powershell
.\launch-lya.cmd --model-art
```

Close the existing LYA instance before restarting. Uncheck the menu item to return
to the earlier artwork. Menu selection lasts for this session. For the earlier
artwork with decorative motion disabled:

```powershell
.\launch-lya.cmd --original-art --reduced-motion
```

The supplied model is preserved unchanged at `assets/obsidian-crystal.glb`.
`bake_crystal.py` rendered its actual geometry once into `assets/obsidian-baked.png`
(288 x 408 with alpha). This is a static view with approximate materials, not live
3D rotation or physically accurate glass refraction. Runtime uses the existing
cached QPainter color transitions and never parses the GLB or loads the baking
renderer. Role colors remain cosmetic; they do not authenticate anyone.

Missing, invalid or oversized baked images fall back to the original. While the
model artwork is selected, an average paint duration above 8ms over the last 30
paint calls switches to the original and enables reduced motion. This measures
paint work, not battery consumption or all sources of lag. Idle redraw checks
passed, but zero battery impact and physical display FPS are not established.

See [measurements and synthetic previews](../archive/history/desktop-qa/2026-09-15-orb/README.md).

## Memory recovery interface (2026-09-20)

Restart the compact LYA desktop, then type `open recovery` or `backup notes`.
`restore notes` opens its Restore tab. These commands open a native window; they
do not send recovery keys to the model, enroll anyone or unlock a guest session.

With a trusted verified owner session and approval adapter connected:

1. Load available notes and tick the notes to include.
2. Generate a separate recovery key. Reveal it only when needed, store it in a
   separate password manager/offline location, then re-enter it and acknowledge custody.
3. Choose a new `.lya-notes` file and confirm the destination. Existing files are
   never replaced; only encrypted content is written. No key file is created.
4. To restore, choose the archive, enter its key and click **Check archive**.
   Review the unexpired/expired counts and destination status, then explicitly
   confirm restore. The destination owner profile must have no existing notes.

Enrollment/session binding is still deferred, so the real desktop currently
shows the locked screen. Do not set a fake admin session to unlock it. The full
file-to-fresh-key restore journey passes with synthetic profiles in
`test_recovery_ui.py`; run `check-storage-recovery.cmd` from the project root.

File/encryption work runs on a worker thread. Cancel is cooperative; a commit
already completed cannot be undone by cancellation. Closing requests cancellation
and clears displayed secrets. Keys/labels/previews are also cleared on detected
session change/expiry. Nothing syncs to cloud. See
`archive/history/reviews/2026-09-20-recovery-interface/README.md` for limits and synthetic screenshots.

## Conversational registration guide (2026-09-21)

Restart LYA, then type `register admin` or `admin setup`. The ordinary command
panel closes. An intact centered crystal accompanies one prompt at a time.
The short intro stops afterward; reduced-motion mode skips it.

Windows' installed SAPI voice speaks fixed prompts locally. Use Voice on/off to
mute and Replay to repeat a prompt. Changing stages or closing setup stops speech.
This is spoken guidance, not microphone listening or wake-word activation.

On Device, use PIN settings, Check device, and Verify with Windows. Hello Face
hardware is not required to try PIN. The Windows prompt handles the PIN; never
type it into LYA's name field.

Face/voice preferences remain drafts and are discarded on close. No real
enrollment or owner session is created. See the synthetic previews, checks, and
playback limitations in `archive/history/reviews/2026-09-21-conversational-registration/README.md`.
Earlier registration previews are retained as historical evidence.

## Local female speech (updated 2026-09-23)

Spoken replies use `external-work/alya_voice` with separate native English and
Tamil Piper voices. English no longer goes through the Tamil acoustic model;
the speaker changes when the language changes. Commands: `voice on`, `voice off`, `stop speaking`,
`voice natural`, `voice economy`, `voice language auto|en|ta`, and styles
`everyday`, `joyful`, `storyteller`, `hacker`, `hype`, `whisper`, or `night`.

The worker stays warm for 45 seconds during conversation, then exits. Completed
answers start rendering immediately and finish their text reveal in roughly
1.2 seconds, independently of speech startup. The voice can follow after the
answer appears; phrase-timed captions remain available in the speech transport
but do not hold the desktop answer back. Remote speech and desktop speech audit
logging are off. Microphone
listening, naturalness acceptance, barge-in and production battery validation
remain pending. See `archive/history/reviews/2026-09-23-english-voice/README.md`.



## Local camera eyes (2026-09-23)

Type `open vision`, `look around`, or `scan room` to open the camera-off lens window. Click **Scan once** for one local object-and-face-presence scan. The camera closes after the scan; closing the window or an eight-second timeout stops the worker. Frames stay in memory and are cleared on close. This does not identify a person, create an owner session, save a visitor photo or authorize any action. One owner-authorized live scan completed in about 2 seconds; visual accuracy and battery performance remain unreviewed. See `archive/history/reviews/2026-09-23-vision/README.md`.


## Live local camera (2026-09-23)

Type `open camera`, `look around`, or `scan room` to start a bounded live view. `open vision` opens the same window with camera off. Use Stop live view or close the window to end capture. The worker also ends after 90 seconds. Preview targets up to six frames/s and local object/face analysis at most two/s; actual startup depends on the webcam. Ask about a person or one of the detector's supported objects. LYA gives approximate on-screen position, never identity or permission. Small items such as pens are not in this model and will be reported as unsupported. No camera frame is saved or sent online. See `archive/history/reviews/2026-09-23-vision/README.md` for measured checks and remaining limits.

Visual questions typed in LYA's main command line, such as `can you see my pen?`, route to the Vision window and wait for a current analyzed frame. The lightweight model currently cannot detect pens and will say so. Microphone transcription is still pending.

## Optional Rust microphone telemetry

The desktop can use a small Rust library to calculate peak and RMS for the microphone meter and self-test. The regular launcher loads a matching release build from this checkout. Python uses the existing NumPy calculation when the library is missing or incompatible.

Build and check the release library from the project root with Rust and the Windows C++ build tools available.

```powershell
cargo build --release --locked --offline --manifest-path audio/native_pcm/Cargo.toml
python -m unittest test_pcm_metrics
```

Restart LYA after building so it loads the library. Use the same architecture for Rust and Python. The build uses the Rust standard library and the existing Python `ctypes` interface.

## Optional NVIDIA hearing (2026-10-05)

Current update: owner selected online-only hearing after fresh local comparison
failed. The desktop launcher now uses the NVIDIA key saved through Connections.
Default Parakeet TDT has one Whisper
backup on selected model/service errors; CTC 1.1B is a selectable spare. Private
mode blocks speech recognition and requests text instead of a local guess. Full
backup accuracy and integrated reply acceptance are pending. See
`archive/history/reviews/2026-10-05-hearing-plan/online-backups.md`; the earlier optional status below
is historical.

An ordinary speech-to-text check with hosted Parakeet passed by owner confirmation.
The optional desktop connection uses `--cloud-voice --cloud-asr nvidia`; selecting
the recognizer alone does not enable remote audio. The session launcher is:

```powershell
.\.venv-asr\Scripts\python.exe tools/start_nvidia_lya.py --allow-nvidia-questions
```

The console launcher also accepts a hidden session key when no saved key is
available. Close existing LYA first. Wake
and stop remain local; complete questions go to NVIDIA while private mode is off.
Enable private mode through text **before** confidential speech. Local private
recognition remains unaccepted. Current speaking voice and security gates remain
unchanged. Ongoing cloud use needs explicit permission; the first permission only
covered a diagnostic question. See `archive/history/reviews/2026-10-05-hearing-plan/nvidia-connection.md`
for validation and the untested integrated reply/noise/interruption gates.

## Camera-only preview (2026-09-24)

The Vision window now contains the live picture and a small Start/Stop strip. Type visual questions into LYA's normal input, including `what do you see?`; answers appear in her normal panel and use her configured speech when enabled. `open camera` starts the preview, while `open vision` opens it with the camera off. `close camera` stops and clears the preview. The camera worker still ends automatically after 90 seconds.

LYA requests 1280×720 capture and up to 15 preview frames/s, while recognition runs on a smaller copy at most twice per second. A real laptop camera and Qt check each measured about 15 preview frames/s after startup. Camera resolution and speed depend on the device and lighting. No image is saved or uploaded. Pen recognition, identity matching, anti-spoofing, and battery-life validation remain open; Windows Hello PIN remains the authority for protected actions. Measurements and a synthetic window preview are in `archive/history/reviews/2026-09-23-vision/README.md`.

## LYA initialization and admin registration (2026-09-25)

Launch LYA with `launch-lya.cmd`, then type `register admin`. When no admin
exists, that command opens the six-act owner walkthrough. It greets you as
**boss**, explains each step aloud when local speech is available, shows a live
camera preview only after `Start camera`, and opens the microphone only after
`Record sample`. Both sensors stop when you leave their act. Voice clips are
reduced to measurements in memory; no face or voice template is stored.

The camera step checks face presence, and the microphone step checks recording
quality. Neither verifies identity. Admin creation requires a fresh Windows
checkpoint for the same display name plus the explicit profile checkbox; the
result is a **device-only** admin in the encrypted local store. Existing admins
still use the prior sign-in screen. `activate-lya.cmd` opens the walkthrough on
its own; use `register admin` inside LYA for an immediate desktop session.

Connection labels mean a component was found, not that its live hardware or
Windows proof passed. Follow-up testing outside the restricted tool session
confirmed LYA's camera worker can receive frames, its microphone worker can
capture audio, and the local speech worker completes. The locally built Hello
helper remains blocked by Windows Application Control, so admin creation cannot
complete yet. Do not disable Application Control to force the helper through.
See the dated report and synthetic previews in
`archive/history/reviews/2026-09-25-admin-activation-refresh/README.md`; the earlier prototype
is recorded in `archive/history/reviews/2026-09-25-jarvis-activation/README.md`.
