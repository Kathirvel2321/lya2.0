import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const html = fs.readFileSync(new URL('../../cloud/mobile.html', import.meta.url), 'utf8');

function sliceBetween(src, start, end) {
  const i = src.indexOf(start);
  const j = src.indexOf(end, i);
  assert.ok(i !== -1, `Missing marker: ${start}`);
  assert.ok(j !== -1, `Missing marker: ${end}`);
  return src.slice(i, j);
}

const turnEndSrc = sliceBetween(html, 'class TurnEnd', 'async function beginConversation');
const captureSrc = sliceBetween(html, 'async function startCapture', "$('presence').onclick=");
const samplesSrc = sliceBetween(html, 'async function recordedSamples', '// Acoustic pauses');

function createHarness({ laptop = true, share = false, noisyRoom = false, decodedSeconds = 1, direct = false } = {}) {
  let now = 1000;
  let nextTimerId = 1;
  const timers = new Map();
  let rmsSource = () => 0;

  const states = [];
  const queuedTurns = [];
  const fetchCalls = [];
  const renderFrames = [];
  const directSamples = new Float32Array(decodedSeconds * 16000).fill(.125);
  const recorders = [];
  let stoppedTracks = 0;

  const elements = new Map();
  const $ = id => {
    if (!elements.has(id)) elements.set(id, {hidden: true, onclick: null, setAttribute() {}});
    return elements.get(id);
  };
  const sendVoice = $('send-voice');

  class StubMediaRecorder {
    static isTypeSupported() { return true; }
    constructor(stream, opts) {
      this.stream = stream;
      this.opts = opts;
      this.state = 'inactive';
      this.ondataavailable = null;
      this.onstop = null;
      this.onerror = null;
      this.stopCalls = 0;
    }
    start() {
      this.state = 'recording';
      recorders.push(this);
      ctx.recorder = this;
    }
    stop() {
      this.stopCalls += 1;
      if (this.state !== 'recording') return;
      this.state = 'inactive';
      queueMicrotask(() => {
        this.ondataavailable?.({ data: new Blob(['audio']) });
        this.onstop?.();
      });
    }
  }

  class StubAudioContext {
    constructor() { this.state = 'running'; }
    async resume() {}
    async decodeAudioData() { return {duration: decodedSeconds}; }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createAnalyser() {
      return {
        fftSize: 64, disconnect() {},
        smoothingTimeConstant: 0,
        getFloatTimeDomainData(buf) { buf.fill(rmsSource(now)); },
      };
    }
  }

  const ctx = vm.createContext({
    vadTimer: null, recordTimer: null,
    Blob, AbortController,
    crypto: { randomUUID: () => 'a'.repeat(32) },
    playerContext: new StubAudioContext(),
    OfflineAudioContext: class {
      constructor(_channels, frames) { this.frames = frames; }
      async decodeAudioData() {
        if (!direct) throw Error('Offline decoder unavailable');
        return {duration: decodedSeconds, sampleRate:16000, numberOfChannels:1,
          getChannelData:()=>directSamples};
      }
      createBufferSource() { return {connect() {}, start() {}}; }
      async startRendering() {
        renderFrames.push(this.frames);
        return {getChannelData: () => new Float32Array(this.frames)};
      }
    },
    wav: data => data,
    document: {hidden: false}, request: null, opening: false, playerSource: null,
    typing: false, conversation: true, noisyRoomButton: $('noisy-room'),
    stopPhrase: () => false, submitQuestion(text) { assert.equal(text, 'Test question'); },
    screenControls() {}, inputNote() {},
    MediaRecorder: StubMediaRecorder,
    AudioContext: StubAudioContext,
    webkitAudioContext: StubAudioContext,
    performance: { now: () => now },
    navigator: {
      mediaDevices: {
        getUserMedia: async () => ({
          getTracks: () => [{ stop() { stoppedTracks += 1; } }],
        }),
      },
    },
    fetch: async (...args) => {
      fetchCalls.push(args);
      return { ok: true, status: 200, json: async () => ({text: 'Test question'}), text: async () => '' };
    },
    setTimeout: (fn, ms = 0) => {
      const id = nextTimerId++;
      timers.set(id, { id, fn, at: now + Math.max(0, ms), interval: null });
      return id;
    },
    clearTimeout: (id) => { timers.delete(id); },
    setInterval: (fn, ms = 0) => {
      const id = nextTimerId++;
      const step = Math.max(1, ms);
      timers.set(id, { id, fn, at: now + step, interval: step });
      return id;
    },
    clearInterval: (id) => { timers.delete(id); },
    $,
    sendVoice,
    laptop,
    share,
    noisyRoom,
    live: false,
    authenticating: false,
    available: true,
    generation: 0,
    recorder: null,
    stream: null,
    audioCtx: null,

    state(mode, message = '') {
      states.push({ mode, message, at: now });
      ctx.controls();
    },
    queueListen(turn) { queuedTurns.push(turn); },
  });
  const controls = sliceBetween(html, 'function controls()', '// Invalidate callbacks');
  vm.runInContext(`${controls}\n${samplesSrc}\n${turnEndSrc}\n${captureSrc}`, ctx);
  async function flush() { await new Promise(setImmediate); }

  async function advanceBy(ms) {
    const target = now + ms;
    while (true) {
      let next = null;
      for (const t of timers.values()) {
        if (t.at <= target && (!next || t.at < next.at)) next = t;
      }
      if (!next) break;
      now = next.at;
      if (next.interval != null) next.at += next.interval;
      else timers.delete(next.id);
      next.fn();
      await flush();
    }
    now = target;
    await flush();
  }

  const changingSound = () => {
    if (now <= 1160) return .001;
    return Math.floor(now / 80) % 2 === 0 ? .05 : .09;
  };

  return {
    ctx,
    sendVoice,
    states,
    queuedTurns,
    fetchCalls,
    renderFrames,
    recorders,
    get stoppedTracks() { return stoppedTracks; },
    setRms(fnOrNum) { rmsSource = typeof fnOrNum === 'function' ? fnOrNum : () => fnOrNum; },
    changingSound,
    flush,
    advanceBy,
    async start() {
      ctx.conversation = true;
      const p = ctx.startCapture(share ? {} : null);
      await flush();
      await p;
      await flush();
    },
  };
}

test('active timeout sends the captured question once', async () => {
  const h = createHarness({ laptop: true });
  h.setRms(h.changingSound);
  await h.start();
  await h.advanceBy(119900);
  assert.equal(h.fetchCalls.length, 0);
  await h.advanceBy(200);
  await h.flush();
  assert.equal(h.recorders[0].stopCalls, 1);
  assert.deepEqual(h.fetchCalls.map(call => call[0]), ['/transcribe']);
  assert.equal(h.queuedTurns.length, 0);
  assert.equal(h.sendVoice.hidden, true);
});

// Repeatable speech-like loudness: loud syllables with short dips after a quiet lead-in.
const speechLevel = (now, scale = 1) => scale * (now % 320 < 240 ? .1 + .05 * Math.sin(now / 37) : .03);

test('adaptive capture keeps the question and trims redundant closing silence', async () => {
  const h = createHarness({decodedSeconds: 3});
  h.setRms(now => now >= 1240 && now < 2440 ? speechLevel(now) : .001);
  await h.start();
  await h.advanceBy(3000);
  assert.equal(h.fetchCalls.length, 1);
  assert.equal(h.renderFrames.length, 1);
  assert.ok(h.renderFrames[0] >= 24000, 'keeps speech and a short tail');
  assert.ok(h.renderFrames[0] < 32000, 'skips the rest of the endpoint silence');
});

test('16 kHz mono capture uploads the same trimmed window without a render', async () => {
  const fallback = createHarness({decodedSeconds: 3});
  const fast = createHarness({decodedSeconds: 3, direct: true});
  for (const harness of [fallback, fast]) {
    harness.setRms(now => now >= 1240 && now < 2440 ? speechLevel(now) : .001);
    await harness.start();
    await harness.advanceBy(3000);
    assert.equal(harness.fetchCalls.length, 1);
  }
  const samples = fast.fetchCalls[0][1].body;
  assert.equal(samples.length, fallback.renderFrames[0]);
  assert.equal(samples[0], .125);
  assert.deepEqual(fast.renderFrames, []);
});

test('a finished question is sent while someone else keeps talking', async () => {
  const h = createHarness({ laptop: true });
  const other = now => now < 1900 ? .001 : speechLevel(now + 400, .15);
  h.setRms(now => now > 1900 && now < 7000 ? Math.max(speechLevel(now), other(now)) : other(now));
  await h.start();
  await h.advanceBy(5900);
  assert.equal(h.fetchCalls.length, 0);
  await h.advanceBy(3000);
  await h.flush();
  assert.equal(h.fetchCalls.length, 1);
});

test('a softer second inside a sentence does not end the turn', async () => {
  const h = createHarness({ laptop: true });
  h.setRms(now => now < 1900 ? .001 : speechLevel(now, now % 5000 > 4000 ? .3 : 1));
  await h.start();
  await h.advanceBy(30000);
  assert.equal(h.fetchCalls.length, 0);
});

test('manual finish via exposed Send voice button submits early', async () => {
  const h = createHarness({ laptop: true });
  h.setRms(h.changingSound);
  await h.start();

  await h.advanceBy(700);
  assert.equal(h.sendVoice.hidden, false);

  h.sendVoice.onclick();
  assert.equal(h.states.at(-1).mode, 'thinking');
  assert.equal(h.sendVoice.hidden, true);
  assert.equal(h.sendVoice.onclick, null);

  await h.flush();
  assert.equal(h.recorders[0].state, 'inactive');
  assert.equal(h.recorders[0].stopCalls, 1);
  assert.equal(h.queuedTurns.length, 0);
  assert.deepEqual(h.fetchCalls.map(call => call[0]), ['/transcribe']);

  await h.advanceBy(120000);
  assert.equal(h.recorders[0].stopCalls, 1);
  assert.equal(h.queuedTurns.length, 0);
});

test('natural finish on pause after sustained speech submits normally', async () => {
  const h = createHarness({ laptop: true });
  h.setRms(h.changingSound);
  await h.start();

  await h.advanceBy(9000);
  assert.equal(h.sendVoice.hidden, false);

  h.setRms(0);
  await h.advanceBy(5000);

  assert.equal(h.recorders[0].state, 'inactive');
  assert.equal(h.sendVoice.hidden, true);
  assert.equal(h.sendVoice.onclick, null);
  assert.equal(h.queuedTurns.length, 0);
  assert.deepEqual(h.fetchCalls.map(call => call[0]), ['/transcribe']);
});

test('silent rotation keeps hidden button and re-arms at 120s', async () => {
  const h = createHarness({ laptop: true });
  h.setRms(0);
  await h.start();

  await h.advanceBy(60000);
  assert.equal(h.sendVoice.hidden, true);
  assert.equal(h.sendVoice.onclick, null);

  await h.advanceBy(60000);
  assert.equal(h.recorders[0].state, 'inactive');
  assert.equal(h.fetchCalls.length, 0);
  assert.equal(h.queuedTurns.length, 1);
  assert.equal(h.states.at(-1).mode, 'ready');
  assert.equal(h.states.at(-1).message, 'Listening. Take your time.');
});

test('late-click cancellation ignores stale Send voice callbacks', async () => {
  const h = createHarness({ laptop: true });
  h.setRms(h.changingSound);
  await h.start();

  await h.advanceBy(8500);
  const staleClick = h.sendVoice.onclick;
  assert.equal(typeof staleClick, 'function');

  await h.advanceBy(111500);
  const stateCountAfterTimeout = h.states.length;
  const fetchCountAfterTimeout = h.fetchCalls.length;
  staleClick();
  await h.flush();
  assert.equal(h.states.length, stateCountAfterTimeout);
  assert.equal(h.fetchCalls.length, fetchCountAfterTimeout);

  await h.start();
  assert.equal(h.recorders.length, 2);
  assert.equal(h.recorders[1].state, 'recording');
  const stateCountTurn2 = h.states.length;
  staleClick();
  await h.flush();
  assert.equal(h.recorders[1].state, 'recording');
  assert.equal(h.states.length, stateCountTurn2);
  assert.equal(h.fetchCalls.length, fetchCountAfterTimeout);
});
test('manual recording, remote chat and screen commands keep their own controls', async () => {
  const manual = createHarness({noisyRoom: true});
  await manual.start();
  assert.equal(manual.sendVoice.hidden, false);
  manual.sendVoice.onclick();
  await manual.flush();
  assert.equal(manual.fetchCalls.length, 1);
  for (const options of [{laptop: false}, {share: true}]) {
    const h = createHarness(options);
    h.setRms(h.changingSound);
    await h.start();
    await h.advanceBy(10000);
    assert.equal(h.sendVoice.hidden, true);
    assert.equal(h.sendVoice.onclick, null);
    assert.equal(h.fetchCalls.length, 0);
  }
});
