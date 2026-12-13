const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');
const vm = require('node:vm');

const page = fs.readFileSync('cloud/mobile.html', 'utf8');
const source = page.match(/<script nonce="__NONCE__">([\s\S]*?)<\/script>/)[1];
new vm.Script(source);
const between = (start, end) => source.slice(source.indexOf(start), source.indexOf(end));
const turnEnd = between('class TurnEnd', 'async function beginConversation');
const streaming = between('async function playReply', 'function queueListen');
const flush = () => new Promise(setImmediate);

test('steady background and a fan starting never become a laptop voice turn', () => {
  const TurnEnd = vm.runInNewContext(`${turnEnd};TurnEnd`, { laptop: true });
  for (const start of [.002, .012]) {
    const detector = new TurnEnd(0, true);
    for (let now = 80; now <= 800; now += 80) assert.equal(detector.feed(start, now), null);
    for (let now = 880; now <= 120000; now += 80) assert.equal(detector.feed(.025, now), null);
    assert.equal(detector.active, false);
    for (let now = 120080; now <= 122000; now += 80) assert.equal(detector.feed(.002, now), null);
  }
});

test('a short voice-like envelope over steady background closes after 1040 ms', () => {
  const TurnEnd = vm.runInNewContext(`${turnEnd};TurnEnd`, { laptop: true });
  const detector = new TurnEnd(0, true);
  let now = 0;
  const feed = level => detector.feed(level, now += 80);
  for (let i = 0; i < 30; i++) feed(.010);
  for (const level of [.032, .046, .038, .055, .035, .062]) assert.equal(feed(level), null);
  assert.equal(detector.first, 2400);
  const lastVoice = now;
  while (feed(.010) !== 'end' && now - lastVoice < 2000) {}
  assert.equal(now - lastVoice, 1040);
});

test('a resumed phrase keeps its internal pause and gets a longer closing allowance', () => {
  const TurnEnd = vm.runInNewContext(`${turnEnd};TurnEnd`, { laptop: true });
  const detector = new TurnEnd(0, true);
  let now = 0;
  const feed = level => detector.feed(level, now += 80);
  feed(.010);
  for (const level of [.032, .046, .038, .055]) feed(level);
  for (let i = 0; i < 9; i++) assert.equal(feed(.010), null);
  for (const level of [.032, .054, .037, .065]) assert.equal(feed(level), null);
  const lastVoice = now;
  while (feed(.010) !== 'end' && now - lastVoice < 2500) {}
  assert.equal(now - lastVoice, 1680);
});

function phone() {
  const request = new AbortController();
  const clips = [], replies = [];
  let stream;
  const body = new ReadableStream({ start(controller) { stream = controller; } });
  request.signal.addEventListener('abort', () => { try { stream.error(request.signal.reason); } catch {} });
  const context = vm.createContext({
    generation: 1, request, lastAudio: null, playerSource: null,
    TextDecoder, dec: value => Uint8Array.of(Number(value)),
    ensurePlayer: async () => {}, state() {},
    silence() { const clip = clips.at(-1); if (clip) clip.onended = null; },
    playerContext: {
      async decodeAudioData(buffer) { return new Uint8Array(buffer)[0]; },
      createBufferSource() {
        const clip = { disconnect() {}, connect() {}, start() { clips.push(this); } };
        return clip;
      },
    },
    async fetch(path, options) {
      assert.equal(path, '/chat');
      assert.equal(options.headers.Accept, 'application/x-ndjson');
      return new Response(body, { headers: { 'Content-Type': 'application/x-ndjson' } });
    },
    show: text => replies.push(text),
  });
  vm.runInContext(streaming, context);
  return {
    start: () => vm.runInContext('phoneReply({spoken:true},request.signal,1,show)', context),
    send: packet => stream.enqueue(new TextEncoder().encode(packet)),
    cancel: () => { context.generation++; request.abort(); },
    clips, replies,
  };
}

test('browser plays the first clip while the rest of the response is pending', async () => {
  const client = phone();
  const playing = client.start();
  client.send('{"text":"Hello"}\n{"au');
  client.send('dio":"1"}\n');
  await flush();
  assert.deepEqual(client.replies, ['Hello']);
  assert.deepEqual(client.clips.map(clip => clip.buffer), [1]);
  client.send('{"audio":"2"}\n{"done":true}\n');
  await flush();
  assert.equal(client.clips.length, 1);
  client.clips[0].onended();
  await flush();
  assert.deepEqual(client.clips.map(clip => clip.buffer), [1, 2]);
  client.clips[1].onended();
  await playing;
});

test('cancelled playback discards queued second clip', async () => {
  const client = phone();
  const playing = client.start();
  client.send('{"text":"Hello"}\n{"audio":"1"}\n{"audio":"2"}\n');
  await flush();
  client.cancel();
  await assert.rejects(playing, { name: 'AbortError' });
  await flush();
  assert.deepEqual(client.clips.map(clip => clip.buffer), [1]);
});
