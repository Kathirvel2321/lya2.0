'use strict';

const start = document.querySelector('#start');
const stop = document.querySelector('#stop');
const status = document.querySelector('#status');
const words = document.querySelector('#words');
const MAX_CALL_MS = 9.5 * 60_000; // Finish before the provider closes the connection.
let active;

function finish(call, message) {
  if (active !== call) return;
  active = undefined;
  clearTimeout(call.timer);
  call.abort.abort();
  call.microphone?.getTracks().forEach(track => track.stop());
  call.input?.close();
  call.output?.close();
  call.socket?.close();
  start.disabled = false;
  stop.disabled = true;
  status.textContent = message;
}

function hush(call) {
  for (const source of call.playing) source.stop();
  call.playing.clear();
  call.playAt = 0;
}

function play(call, data) {
  const bytes = Uint8Array.from(atob(data), char => char.charCodeAt(0));
  const samples = new Int16Array(bytes.buffer, 0, bytes.length >> 1);
  if (!samples.length) return;
  const buffer = call.output.createBuffer(1, samples.length, 24_000);
  buffer.getChannelData(0).set(Float32Array.from(samples, sample => sample / 32768));
  const source = call.output.createBufferSource();
  source.buffer = buffer;
  source.connect(call.output.destination);
  call.playAt = Math.max(call.playAt, call.output.currentTime + 0.05);
  source.start(call.playAt);
  call.playAt += buffer.duration;
  call.playing.add(source);
  source.addEventListener('ended', () => {
    call.playing.delete(source);
    if (active === call && !call.playing.size) status.textContent = 'Listening…';
  });
  status.textContent = 'LYA is speaking. You can interrupt.';
}

// Transcripts arrive in pieces. Keep adding to the same speaker's line until the turn ends.
function show(call, who, text) {
  if (!text) return;
  if (!call.lines[who]) {
    const line = document.createElement('p');
    const name = document.createElement('strong');
    name.textContent = who + ': ';
    call.lines[who] = document.createElement('span');
    line.append(name, call.lines[who]);
    words.append(line);
  }
  call.lines[who].textContent += text;
  words.scrollTop = words.scrollHeight;
}

function receive(call, message) {
  if (message.setupComplete) {
    call.ready = true;
    clearTimeout(call.timer);
    call.timer = setTimeout(() => finish(call, 'This call reached its time limit. Start again to continue.'), MAX_CALL_MS);
    status.textContent = 'Listening…';
  }
  const content = message.serverContent;
  if (content) {
    if (content.interrupted) {
      hush(call);
      status.textContent = 'Listening…';
    }
    show(call, 'You', content.inputTranscription?.text);
    show(call, 'LYA', content.outputTranscription?.text);
    for (const part of content.modelTurn?.parts ?? []) {
      if (part.inlineData?.mimeType?.startsWith('audio/pcm')) play(call, part.inlineData.data);
    }
    if (content.turnComplete) call.lines = {};
  }
  if (message.goAway) call.ending = true;
}

function closed(call, event) {
  if (/quota|exhausted/i.test(event.reason)) {
    finish(call, 'The free limit is used up for now. Wait a minute and try again.');
  } else if (call.ending) {
    finish(call, 'Google ended this call. Start again to continue.');
  } else {
    finish(call, `The voice connection closed (${event.code}). ${event.reason}`.trim());
  }
}

start.addEventListener('click', async () => {
  if (active) return;
  const call = { abort: new AbortController(), playing: new Set(), playAt: 0, lines: {} };
  active = call;
  start.disabled = true;
  stop.disabled = false;
  words.replaceChildren();
  status.textContent = 'Waiting for microphone permission…';
  try {
    const microphone = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    if (active !== call) {
      microphone.getTracks().forEach(track => track.stop());
      return;
    }
    call.microphone = microphone;
    microphone.getAudioTracks()[0].addEventListener('ended', () => finish(call, 'Microphone disconnected.'));
    status.textContent = 'Connecting…';
    call.timer = setTimeout(() => finish(call, 'Connection timed out.'), 25_000);
    call.input = new AudioContext({ sampleRate: 16_000 });
    call.output = new AudioContext({ sampleRate: 24_000 });
    await call.input.audioWorklet.addModule('/live_voice_mic.js');
    const response = await fetch('/call', { method: 'POST', signal: call.abort.signal });
    const session = await response.json();
    if (!response.ok) throw new Error(session.error);
    if (active !== call) return;

    const socket = call.socket = new WebSocket(session.url);
    socket.binaryType = 'arraybuffer'; // Google sends its JSON in binary frames.
    socket.addEventListener('open', () => socket.send(JSON.stringify({ setup: session.setup })));
    socket.addEventListener('message', event => {
      if (active !== call) return;
      const text = typeof event.data === 'string' ? event.data : new TextDecoder().decode(event.data);
      receive(call, JSON.parse(text));
    });
    socket.addEventListener('close', event => closed(call, event));

    const worklet = new AudioWorkletNode(call.input, 'lya-mic', { numberOfOutputs: 0 });
    worklet.port.addEventListener('message', ({ data }) => {
      if (active !== call || !call.ready || socket.readyState !== WebSocket.OPEN) return;
      socket.send(JSON.stringify({ realtimeInput: { audio: {
        data: btoa(String.fromCharCode(...new Uint8Array(data))), mimeType: 'audio/pcm;rate=16000' } } }));
    });
    worklet.port.start();
    call.input.createMediaStreamSource(microphone).connect(worklet);
  } catch (error) {
    finish(call, error.name === 'NotAllowedError' ? 'Allow the microphone to talk with LYA.'
      : error.message || 'Could not start the call.');
  }
});

stop.addEventListener('click', () => { if (active) finish(active, 'Call ended.'); });
window.addEventListener('pagehide', () => { if (active) finish(active, 'Call ended.'); });
