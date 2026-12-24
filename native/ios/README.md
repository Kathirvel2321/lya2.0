# LYA for iPhone

The app has two pages. **Laptop** shows and controls the laptop screen. **Reminders** rings on the iPhone without the laptop. LYA opens on the page used last.

## Reminders

Type or dictate "remind me tomorrow at 6 PM to call the bank" and choose **Add**. iPhone rings the reminder even when LYA is closed. [How to use it, limits and results](../../review/2026-12-24-iphone-reminders/README.md).

| File | Job |
| --- | --- |
| [`Phrase.swift`](Sources/LYA/Phrase.swift) | Reads the time in a sentence with the laptop's rules |
| [`Reminders.swift`](Sources/LYA/Reminders.swift) | Keeps the list and gives the alerts to iPhone |
| [`RemindersView.swift`](Sources/LYA/RemindersView.swift) | The page and the editor |

## Laptop screen

The SwiftUI client connects to the existing private Windows Phone Chat service. It pairs the current app session with the enrolled LYA owner passkey. Windows requires a visible approval for each native screen-sharing request.

## Build in the cloud (no Mac or Xcode needed)

[GitHub's Mac](../../.github/workflows/iphone-app.yml) builds the app when anything in this folder changes. It checks the file, opens the app on a virtual iPhone 11, sets reminders there and waits for them to ring. It keeps an unsigned `LYA.ipa` for 90 days. No Apple account, password or certificate is stored on GitHub.

1. Sign in to GitHub and open [LYA iPhone app builds](https://github.com/Kathirvel2321/lya2.0/actions/workflows/iphone-app.yml). Choose the newest run with a green tick.
2. Under **Artifacts**, download **LYA-iPhone-app** and unzip it on the laptop.
3. Install iTunes from Apple's website, not the Microsoft Store, then the newest AltServer from [altstore.io](https://altstore.io). Follow [AltStore's Windows guide](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows). Use a separate free Apple Account, because AltStore asks for its password and is not made by Apple.
4. Connect the iPhone by cable. Choose the AltServer icon near the clock, **Install AltStore**, then the iPhone.
5. On the iPhone, trust the Apple Account in **Settings → General → VPN & Device Management**. Turn on **Settings → Privacy & Security → Developer Mode**, which appears after step 4, and restart.
6. Copy `LYA.ipa` to the iPhone, for example through iCloud Drive. In AltStore, open **My Apps**, choose **+** and select the file.

With a free Apple Account the app stops opening after 7 days. AltStore can renew it while AltServer runs on the laptop and both use the same Wi-Fi. If AltStore fails on a new iOS version, [Sideloadly](https://sideloadly.io) installs the same file by cable.

## Build on Windows with xtool

This needs Apple's Xcode archive and is not required when the cloud build is used.

Use Ubuntu under WSL and Swift 6.4. The pinned xtool 1.25.1 AppImage in this checkout's ignored build files was matched against the GitHub asset digest and ran in Ubuntu. Follow Apple's account sign-in and license steps to download the Xcode archive specified by xtool, and complete xtool setup in an interactive WSL terminal. Type Apple credentials and verification codes directly into Apple's site or the local tool. [xtool WSL setup](https://xtool.sh/documentation/xtool/installation-linux/) · [Apple Developer Account](https://developer.apple.com/help/account/basics/about-your-developer-account/)

Run these commands in WSL from `native/ios` after Swift is on the path. Set up the SDK before building. The AppImage invocation works without mounting it through FUSE.

```bash
APPIMAGE_EXTRACT_AND_RUN=1 ./.xtool-download.AppImage setup
APPIMAGE_EXTRACT_AND_RUN=1 ./.xtool-download.AppImage dev build
```

For installation, connect the iPhone by USB and use the WSL USB connection described in the xtool guide. Confirm Trust and Developer Mode on the phone when prompted. With only the intended device attached, use the following command.

```bash
APPIMAGE_EXTRACT_AND_RUN=1 ./.xtool-download.AppImage dev
```

## First device test

1. Load the updated laptop service from this checkout. Confirm the existing web viewer still connects through your private Tailscale Phone Chat address. Open a screen-sharing request only after signing in at the laptop.
2. On the app's **Laptop** page, enter your existing Phone Chat HTTPS address ending in port `:8443`. The app saves the address. It keeps the screen session credential in memory.
3. Complete the two system passkey prompts, first to sign in and then to authorize the screen request. Approve **Share screen and allow control** at Windows.
4. Use Notepad with a test sentence. Check the live picture in portrait and landscape, single-click and double-click, typing, and the Enter and Backspace buttons. Use Stop on the phone and check that Windows ends sharing. Try again and end it from Windows, then repeat by backgrounding the iPhone app or locking Windows.
5. Reopen the web viewer and verify it still signs in and shares with the existing controls. The app also links to the web backup.

The initial screen transport streams updated JPEGs by polling the existing frame endpoint. When the underlying display changes before a click lands, the server rejects the old revision. The first version controls the primary Windows screen. The laptop needs to be awake, signed in, and reachable on Tailscale.

## Verification

Python loopback tests exercised sign-in with generated WebAuthn proofs, handoff expiry and replay, the session cookie, revocation, frame metadata, input and stop. The existing offscreen Windows controller test covers the visible approval, frames, stale clicks and stopping. The system passkey sheet was exercised with mocked browser responses. Swift 6.4 parsed both app files and loaded the Swift package manifest in WSL. Windows and Ubuntu detected the physically connected iPhone during a temporary USB passthrough check. On 24 December 2026 the cloud build compiled the app with Xcode 26.6 and showed its connect page on a virtual iPhone 11 with iOS 26.5. There, reminders [rang and were answered](Tests/Phone/ReminderCheck.swift). Signing, installing on a real iPhone, iOS 27, the passkey prompts and laptop control remain pending.

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv-ui\Scripts\python.exe -B -m unittest test_native_phone test_mobile_local test_mobile
```
