# LYA Laptop for iPhone

The SwiftUI client connects to the existing private Windows Phone Chat service. It pairs the current app session with the enrolled LYA owner passkey. Windows requires a visible approval for each native screen-sharing request.

## Build on Windows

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
2. In LYA Laptop on the iPhone, enter your existing Phone Chat HTTPS address ending in port `:8443`. The app saves the address. It keeps the screen session credential in memory.
3. Complete the two system passkey prompts, first to sign in and then to authorize the screen request. Approve **Share screen and allow control** at Windows.
4. Use Notepad with a test sentence. Check the live picture in portrait and landscape, single-click and double-click, typing, and the Enter and Backspace buttons. Use Stop on the phone and check that Windows ends sharing. Try again and end it from Windows, then repeat by backgrounding the iPhone app or locking Windows.
5. Reopen the web viewer and verify it still signs in and shares with the existing controls. The app also links to the web backup.

The initial screen transport streams updated JPEGs by polling the existing frame endpoint. When the underlying display changes before a click lands, the server rejects the old revision. The first version controls the primary Windows screen. The laptop needs to be awake, signed in, and reachable on Tailscale.

## Verification

Python loopback tests exercised sign-in with generated WebAuthn proofs, handoff expiry and replay, the session cookie, revocation, frame metadata, input and stop. The existing offscreen Windows controller test covers the visible approval, frames, stale clicks and stopping. The system passkey sheet was exercised with mocked browser responses. Swift 6.4 parsed both app files and loaded the Swift package manifest in WSL. Windows and Ubuntu detected the physically connected iPhone during a temporary USB passthrough check. The signed iOS build, Apple credential prompts, real phone display and on-device control remain pending.

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv-ui\Scripts\python.exe -B -m unittest test_native_phone test_mobile_local test_mobile
```
