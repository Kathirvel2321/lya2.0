# ChatGPT Live and LYA Phone Chat voice comparison

**December 11, 2026.** The private LYA phone address is serving the updated voice page. The latest LYA replay reproduced the owner's complaint. A fan alone left the turn detector idle. A second voice over that fan, with no intended speaker present, became a complete LYA question. The current detector can reject steady sound while accepting someone else's speech.

## Owner's iPhone comparison

The owner asked both apps the same English question about India's national animal. The times below are owner-reported single trials.

| Environment | LYA Phone Chat | ChatGPT Voice |
| --- | --- | --- |
| Same crowded place | Still listening after **more than 3 minutes**. The owner stopped it manually and received no reply. | Heard the question and replied clearly in **4.4 seconds**. |
| Quiet place | Replied in **37.4 seconds**. | Untested in this report. |

The crowded LYA run ended before a reply, so three minutes is a lower bound on waiting rather than a response time. This is a failed turn in the matched crowd comparison. The quiet LYA result is a separate baseline. The owner did not provide stage timings for it.

The client's two-minute cap is per recording. When the automatic capture reaches that cap without an accepted end of speech, the phone can discard the recording and reopen the mic after 250 ms. A focused simulation of the actual laptop-hosted phone client reached 180.25 seconds across two captures, with no `/transcribe` or `/chat` requests. Manual Stop then released the mic. This reproduces a mechanism that can explain the long listening state. It does not recover the exact sequence of the owner's live run. [Automatic re-listen and capture timeout](../../cloud/mobile.html#L664)

## Voice paths side by side

| Stage | ChatGPT Live, documented behavior | LYA Phone Chat, inspected source and tests |
| --- | --- | --- |
| Microphone to understanding | Live receives a continuous audio stream and can listen while speaking. In the public WebRTC interface, media tracks carry audio and a separate channel carries events. [ChatGPT Voice](https://help.openai.com/en/articles/20001274-chatgpt-voice) · [WebRTC guide](https://developers.openai.com/api/docs/guides/voice-webrtc?voice-api=gpt-live) | The phone monitors signal level, closes a turn, prepares a WAV, and sends that clip to the laptop. Local Whisper starts after the upload arrives. [Phone client](../../cloud/mobile.html) · [Laptop voice adapter](../../cloud/mobile_local.py) |
| Handoff and first spoken reply | The Live model handles conversation and can keep talking while it delegates work. The sources do not expose the live call's measured timing or exact turn settings. [GPT-Live guide](https://developers.openai.com/api/docs/guides/live) | Phone Chat waits for the complete chat-model answer. The latest change lets Amy send available audio segments from that answer while synthesizing the remainder. [Phone server](../../cloud/mobile.py) · [Amy synthesis](../../cloud/mobile_tts.py) |
| Nearby voices | The public sources establish full-duplex behavior. They do not establish this session's speaker isolation mechanism or how it would score on this replay. [ChatGPT Voice](https://help.openai.com/en/articles/20001274-chatgpt-voice) | The gate uses acoustic levels and variation. It has no reference for whose voice should count. It accepted and transcribed the distractor in the background-only speech case. [Replay results](replay.json) |
| Tamil and interruption | The owner is using Tamil–English in this call. The Live product supports simultaneous listening and speaking. Exact recognition accuracy and interruption delay were not measured. [ChatGPT Voice](https://help.openai.com/en/articles/20001274-chatgpt-voice) | This phone recognizer explicitly requests English. The client pauses mic capture during replies and offers cancellation through its controls. [Whisper settings](../../audio/local_whisper.py) · [Phone client](../../cloud/mobile.html) |

[Validated architecture diagram](voice-paths.mmd). Earlier REA analysis found realtime audio and voice-activity worklets, WebRTC and transcript events in the inspected ChatGPT desktop package. That static evidence covers client capabilities. The exact model variant, thresholds and background filtering in the current call remain unknown. [REA evidence and package version](../2026-12-10-realtime-voice/README.md#rea-evidence)

## Fresh LYA test results

The replay synthesized two English voices locally and mixed known levels with a steady fan-like tone. It fed the same samples to the current browser gate with adaptation enabled and disabled. The disabled mode is a source-level baseline for the earlier laptop behavior. The replay samples RMS at the same 80 ms cadence as the phone and omits phone hardware and browser microphone filtering. The current gate's accepted clips went through the installed local Whisper model. [Replay runner](replay.py) · [Raw results](replay.json)

| Replay | Non-adaptive gate | Current phone gate and recognition |
| --- | --- | --- |
| Steady fan-like tone | Stayed active at the end of the 10-second fixture without submitting | Stayed idle and sent no clip |
| Intended speaker alone | Closed 1.36 s after the last accepted speech sample | Closed in 1.04 s. Whisper returned the reference phrase in 3.05 s |
| Fan plus nearby voice, intended speaker silent | Stayed active at the end of the fixture without submitting | Submitted a turn. Whisper returned the nearby speaker's full phrase in 3.08 s |
| Two overlapping voices plus fan | Stayed active at the end of the fixture without submitting | Submitted a turn. Whisper returned the louder intended phrase in this one mix, in 3.70 s |

Amy's first local audio segment was available after **0.23 s**. Three segments took **0.81 s** to synthesize. The difference measures the opportunity to begin playback before synthesis finishes. It excludes chat inference, phone transport, decoding, and playback. It also excludes any measured time from ChatGPT. [Raw results](replay.json)

All **27 Python checks** and **five client checks** passed. The local and private HTTPS sign-in requests returned HTTP 200 with the newer phone page, and the anonymous session request returned HTTP 403. That confirms delivery of the client code. Authenticated streaming through Safari remains unverified. [Python checks](../../test_mobile_timing.py) · [Client checks](../2026-12-10-phone-voice-speed/check-client.cjs)

## What the comparison establishes

The current changes shortened the silence wait and start speech playback sooner after the model has finished answering. The phone still waits for a finished capture and local decoding. In the quiet fixture, the 1.04-second trailing wait and 3.05-second decode alone consumed about **4.1 seconds**, before chat generation or playback. That explains a substantial delay without attributing it to Python overhead. The nearby-speaker result shows why an adaptive volume gate alone cannot provide the requested speaker selection.

The owner-device trial establishes the practical gap for that crowded setting. A stage-timed quiet repeat would separate capture closing, transcription, chat generation, and first audio. Repeated runs with the same iPhone, sound level, and distance would show how often the crowd failure occurs. The owner's follow-up contained no interruption trial.
