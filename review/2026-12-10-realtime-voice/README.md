# Lya realtime voice trial

This trial lets Lya hear and speak over the same WebRTC call. It runs on the Windows laptop and can also be opened from the iPhone over private HTTPS. It uses the public GPT-Live 1.1 API and its built-in voice. The conversation prompt asks for everyday spoken Tamil, natural Tamil–English switching, brief replies and clarification when speech is unclear. OpenAI controls how the voice model handles pauses and interruptions. The trial is a separate application with no connection to LYA's desktop or phone runtime, history, tools, credentials, or protected stores. [GPT-Live guide](https://developers.openai.com/api/docs/guides/live) · [WebRTC guide](https://developers.openai.com/api/docs/guides/voice-webrtc?voice-api=gpt-live)

## Why try this

The current desktop NVIDIA path waits for about two seconds of silence before submitting a short question and can wait three seconds after a long or resumed turn. It then submits the completed recording for recognition. The configured NVIDIA language codes are `en-US` and `en`; the local Whisper command recognizer also forces English. While Lya is busy, a local recognizer looks for `stop`, `cancel`, or `stop speaking`. These are source observations. They explain possible timing and language limitations without identifying the cause of any individual missed turn. [Desktop listener](../../audio/voice.py) · [NVIDIA adapter](../../audio/nvidia_asr.py) · [Local Whisper](../../audio/local_whisper.py)

## REA evidence

Read-only static analysis of the locally installed ChatGPT desktop package, version `26.1201.5006.0`. `webview.asar` SHA-256 is `8b134f495f406732c14870888991317c06739df93534d17987a3dc7b5521901f`. REA parsed the two selected JavaScript audio worklets without executing them. Parent evidence ID `ev_a73897876f285a4deeaf9f4ab4bb6bb748b3ef6391ad81dc8c128cb0849cce45` has partial package coverage.

- Both selected audio worklets register an `AudioWorkletProcessor` and contain frame-handling markers including `Float32Array` and `postMessage`.
- REA parsed three additional selected chunks without executing them. Parent evidence ID `ev_d801399d0d90ac70d27411e4b4c178752c58fc68161fd7bbdd491473a79749de`. A focused read found `RTCPeerConnection`, `createDataChannel`, `setRemoteDescription`, microphone access and the realtime audio worklet name in `376668.f9d1421b7b.js`. `422391.7624261c46.js` contains microphone access, the worklet name and `echoCancellation`. `988096.f6af55724c.js` contains input and output transcript events and a closed-session event.
- REA's registration-name trace returned no match in the selected graph. Evidence ID `ev_335c131d7850e887a9abec9e98637af458f8cc44a3b7c5914d58fbac518ca1fc`. The assets establish client capabilities. The active session's client route, server-side model, prompt, exact voice and turn policy remain unverified.

## Try the iPhone first

Connect the laptop and iPhone to your private Tailscale network. On the laptop, set `OPENAI_API_KEY` in the terminal to a GPT-Live-enabled project key. Use the laptop's existing Tailscale hostname with the test port `9443`. The existing LYA phone chat uses port `8443`.

1. From the project root, start the trial. Replace the example hostname with your laptop's Tailscale hostname.

   ```powershell
   node review/2026-12-10-realtime-voice/server.mjs --allow-cloud-audio --phone-origin=https://laptop.example.ts.net:9443
   ```

2. In an Administrator terminal, check `tailscale serve status`. With port `9443` free, run the foreground `tailscale serve --https=9443 ...` command printed by the launcher. Use only private Tailscale Serve. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)
3. Open the full **Private iPhone link** printed by the launcher in Safari. Keep the link private. The part after `#` authorizes this trial for the lifetime of the laptop process and is cleared from the address bar by the page. To reload the trial later, open the original full link again.
4. Tap **Start voice trial** and allow the microphone when you are ready. Audio streams to OpenAI and API charges may apply. Try one natural Tamil question, one Tamil–English question with a brief pause, and one interruption while Lya replies. Check whether she catches the whole question, waits through the pause, and responds to the interruption.
5. Tap **End call** when finished. Press `Ctrl+C` in the Serve terminal and trial terminal to close the temporary route and stop the server.

## Run on the laptop

From the project root, with Node.js 22 or later and a GPT-Live-enabled OpenAI project key already set as `OPENAI_API_KEY` in this terminal, run:

```powershell
node review/2026-12-10-realtime-voice/server.mjs --allow-cloud-audio
```

Open the printed `127.0.0.1` address in Edge or Chrome. Choose **Start voice trial** when ready to send microphone audio to OpenAI. A live call may incur API charges. The server sends the key to the provider in the authorization header. The browser receives only the connection answer. Session recording is disabled with `store: false`. The trial writes no audio or transcripts locally. Provider data handling follows the API project's settings and applicable data controls. [Create Session reference](https://developers.openai.com/api/reference/resources/live/methods/create/)

1. Speak a casual Tamil question, then switch to a Tamil–English question. Check that the reply answers the whole question in your usual speaking style.
2. Pause mid-sentence for about a second before adding an important detail. Check whether Lya waits and uses the detail. On a complete short question, time how long the first spoken reply takes.
3. While Lya speaks, interrupt naturally with “இரு, ஒரு விஷயம் மறந்துட்டேன்” and continue. Check that the earlier speech stops and Lya responds to your update. Repeat once on laptop speakers to see if speaker echo causes a false interruption.
4. Choose **End call** and confirm the browser stops using the microphone. The page also ends a ready call after two minutes. Press `Ctrl+C` in the terminal to stop the launcher.

## Verification

`node --test review/2026-12-10-realtime-voice/check.mjs` covers loopback HTTP with a fake provider, phone-link authorization and simulated browser events for startup, remote audio playback, closing and cancelled microphone permission. All five tests pass. The CLI guard and JavaScript syntax were checked. The iPhone HTTPS route, real provider session, browser audio, Tamil recognition, response latency and spoken interruptions need an owner-device trial.
