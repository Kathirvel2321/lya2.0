'use strict';

const start = document.querySelector('#start');
const stop = document.querySelector('#stop');
const status = document.querySelector('#status');
const reply = document.querySelector('#reply');
const ticket = window.location.hash.slice(1);
if (ticket) window.history.replaceState(null, '', window.location.pathname);
let active;

function release(call, message) {
  if (active !== call) return;
  active = undefined;
  clearTimeout(call.timer);
  call.abort.abort();
  call.microphone?.getTracks().forEach(track => track.stop());
  call.peer?.close();
  reply.srcObject = null;
  reply.controls = false;
  start.disabled = false;
  stop.disabled = true;
  status.textContent = message;
}

function hangUp(call, message) {
  if (!call || call.ending) return;
  call.ending = true;
  call.endMessage = message;
  clearTimeout(call.timer);
  call.microphone?.getTracks().forEach(track => track.stop());
  reply.srcObject = null;
  stop.disabled = true;
  if (call.events?.readyState === 'open') {
    status.textContent = 'Ending call…';
    try {
      call.events.send(JSON.stringify({ type: 'session.close' }));
      call.timer = setTimeout(() => release(call, message), 3000);
      return;
    } catch {
      // Closing the peer also releases the connection if the channel disappeared.
    }
  }
  release(call, message);
}

start.addEventListener('click', async () => {
  if (active) return;
  if (window.location.protocol === 'https:' && !ticket) {
    status.textContent = 'Open the current private trial link.';
    return;
  }
  const call = { abort: new AbortController() };
  active = call;
  start.disabled = true;
  stop.disabled = false;
  status.textContent = 'Waiting for microphone permission…';

  try {
    const microphone = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    });
    if (active !== call) {
      microphone.getTracks().forEach(track => track.stop());
      return;
    }
    call.microphone = microphone;
    status.textContent = 'Connecting…';
    call.timer = setTimeout(() => hangUp(call, 'Connection timed out.'), 25_000);
    const peer = call.peer = new RTCPeerConnection();
    peer.addEventListener('track', event => {
      if (active !== call || call.ending) return;
      reply.srcObject = new MediaStream([event.track]);
      reply.play().catch(() => {
        if (active === call && !call.ending) {
          reply.controls = true;
          status.textContent = 'Select Play to hear Lya.';
        }
      });
    });
    peer.addEventListener('connectionstatechange', () => {
      if (peer.connectionState === 'failed' || peer.connectionState === 'closed') {
        release(call, call.endMessage ?? 'Voice connection dropped.');
      }
    });
    for (const track of microphone.getAudioTracks()) {
      peer.addTrack(track, microphone);
      track.addEventListener('ended', () => hangUp(call, 'Microphone disconnected.'));
    }
    const events = call.events = peer.createDataChannel('oai-events');
    events.addEventListener('close', () => release(call, call.endMessage ?? 'Voice connection dropped.'));
    events.addEventListener('message', event => {
      if (active !== call) return;
      let message;
      try { message = JSON.parse(event.data); } catch { return; }
      if (message.type === 'session.closed') release(call, call.endMessage ?? 'Call ended.');
      if (message.type === 'session.started' && !call.ending && !call.started) {
        call.started = true;
        clearTimeout(call.timer);
        if (!reply.controls) status.textContent = 'Connected. Speak whenever you’re ready.';
        call.timer = setTimeout(() => hangUp(call, 'Two-minute trial ended.'), 120_000);
      }
    });
    await peer.setLocalDescription(await peer.createOffer());
    if (peer.iceGatheringState !== 'complete') {
      await new Promise(resolve => {
        function gathered() {
          peer.removeEventListener('icegatheringstatechange', check);
          resolve();
        }
        function check() {
          if (peer.iceGatheringState === 'complete') gathered();
        }
        call.abort.signal.addEventListener('abort', gathered, { once: true });
        peer.addEventListener('icegatheringstatechange', check);
        if (call.abort.signal.aborted) gathered();
        else check();
      });
    }
    if (active !== call || call.ending) return;
    const headers = { 'Content-Type': 'application/json' };
    if (ticket) headers['X-Lya-Trial'] = ticket;
    const response = await fetch('/session', {
      method: 'POST', headers,
      body: JSON.stringify({ sdp: peer.localDescription.sdp }), signal: call.abort.signal,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (active === call && !call.ending) {
      await peer.setRemoteDescription({ type: 'answer', sdp: result.sdp });
    }
  } catch (error) {
    if (!call.ending) release(call, error.message || 'Could not start the microphone.');
  }
});

stop.addEventListener('click', () => hangUp(active, 'Call ended.'));
window.addEventListener('pagehide', () => { if (active) release(active, 'Call ended.'); });
