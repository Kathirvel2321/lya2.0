# Laptop-hosted phone chat — 2026-11-29

An opt-in text chat uses the current owner's existing phone passkey and a separate Tailscale HTTPS port. The service is `cloud/mobile_local.py` and uses the existing mobile page, passkey verification and public provider adapter. Its owner-store adapter checks active owner identity on session use and atomically checks signed assertion counters. A separate `:8443` origin proxies to loopback port 8768; the existing owner gate remains on 443/8767. The existing phone public-chat code now accepts that explicit additional private origin port. No phone-chat passkey enrollment, shared private memory, credentials in the phone, voice or laptop tools are included.

Tests used fake keys, fake provider replies and fake proxy settings. Three local phone cases plus two existing mobile authorization/origin cases passed. The page was reached over the private HTTPS route from the laptop and a request without a session was rejected. Real phone sign-in, a real provider answer, voice, restart behavior and mobile network acceptance are unverified.

Installed the new module and one-line origin update in the active Downloads installation after checking the original hash; `mobile-before.py` is the original source. Started an independent process using the currently selected public provider and configured model. Tailscale Serve gained only the separate private 8443 route; the 443 mapping was checked unchanged and Funnel was checked off. The process is not configured to restart automatically. No passkey enrollment or owner data reset was performed.

Next: owner signs in on the phone with the existing passkey and tests one public text message. If the laptop restarts, the separate process must be started again; a durable launcher and live voice need separate qualification. Owner-approved public messages are sent to the configured cloud provider.

## Voice and icons follow-up

The owner confirmed text chat from the iPhone. The running phone service now offers English speech input and Amy reply playback, using existing local model files. Both Home Screen apps advertise the crystal icon. The existing owner gate needs to load the new code on a desktop restart to serve the icon. Existing iOS icons may retain their original image. Keep the current LYA Owner shortcut available for notification approvals.

Twenty Python and 40 synthetic browser checks passed. A local Amy-to-Whisper round trip verified the installed speech libraries with a generated clip. The chat page, icon, crystal, and manifest were checked over the live private HTTPS route. Owner icon delivery was checked with an isolated test ceremony. Real phone audio and iOS icon refresh still need testing. The `before-voice` folder contains copies of the active source files from before this rollout.
