import assert from 'node:assert/strict';
import { once } from 'node:events';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';
import { createVoiceServer } from './server.mjs';

test('the localhost page exchanges only permitted offers with a fake provider', async t => {
  let requests = 0;
  const server = createVoiceServer('fake-key', (url, options) => {
    requests++;
    assert.equal(url, 'https://api.openai.com/v1/live/sessions');
    assert.equal(options.headers.Authorization, 'Bearer fake-key');
    const { session, transport } = JSON.parse(options.body);
    assert.equal(session.model, 'gpt-live-1.1');
    assert.match(session.instructions, /natural spoken Tamil/);
    assert.equal(session.store, false);
    assert.equal(session.delegation, undefined);
    assert.deepEqual(transport, { type: 'webrtc', sdp: 'v=0\r\nfake-offer' });
    return requests === 1
      ? Response.json({ session: { id: 'fake-session' }, transport: { type: 'webrtc', sdp: 'fake-answer' } })
      : new Response('fake provider error with internal details', { status: 401 });
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const origin = `http://127.0.0.1:${server.address().port}`;
  const post = (pageOrigin, sdp) => fetch(`${origin}/session`, {
    method: 'POST', headers: { Origin: pageOrigin, 'Content-Type': 'application/json' },
    body: JSON.stringify({ sdp }),
  });

  assert.match(await (await fetch(origin)).text(), /Start voice trial/);
  assert.equal((await fetch(`${origin}/voice.js`)).status, 200);
  assert.equal((await post('https://outside.invalid', 'v=0\r\nfake-offer')).status, 403);
  assert.equal((await post(origin, 'invalid')).status, 400);
  assert.equal(requests, 0);
  const answered = await post(origin, 'v=0\r\nfake-offer');
  assert.equal(answered.status, 201);
  assert.deepEqual(await answered.json(), { sdp: 'fake-answer' });
  const refused = await post(origin, 'v=0\r\nfake-offer');
  assert.equal(refused.status, 502);
  assert.deepEqual(await refused.json(), { error: 'Voice provider refused the call (HTTP 401).' });
});

test('the phone trial requires its HTTPS origin and private link', async t => {
  const phoneOrigin = 'https://laptop.example.ts.net:9443';
  let requests = 0;
  const server = createVoiceServer('fake-key', () => {
    requests++;
    return Response.json({ transport: { type: 'webrtc', sdp: 'fake-answer' } });
  }, phoneOrigin);
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const address = `http://127.0.0.1:${server.address().port}`;
  const link = new URL(server.phoneLink);
  const ticket = link.hash.slice(1);
  const post = (origin, authorization) => fetch(`${address}/session`, {
    method: 'POST', headers: {
      Origin: origin, 'Content-Type': 'application/json', 'X-Lya-Trial': authorization,
    },
    body: JSON.stringify({ sdp: 'v=0\r\nfake-offer' }),
  });

  assert.equal(link.origin, phoneOrigin);
  assert.match(ticket, /^[A-Za-z0-9_-]{32}$/);
  assert.equal((await post(phoneOrigin, '')).status, 403);
  assert.equal((await post(phoneOrigin, 'A'.repeat(32))).status, 403);
  assert.equal((await post(address, ticket)).status, 403);
  assert.equal(requests, 0);
  assert.equal((await post(phoneOrigin, ticket)).status, 201);
  assert.equal(requests, 1);
  assert.throws(() => createVoiceServer('fake-key', fetch, 'https://laptop.example.ts.net:8443'));
});

const client = readFileSync(new URL('voice.js', import.meta.url), 'utf8');

function browser(getUserMedia, href = 'http://127.0.0.1:1234/') {
  function target() {
    const listeners = new Map();
    return {
      addEventListener(name, callback) { listeners.set(name, callback); },
      emit(name, data) { return listeners.get(name)?.(data); },
    };
  }
  const nodes = {
    start: target(), stop: target(), status: {},
    reply: { async play() { this.played = true; } },
  };
  const channel = { ...target(), readyState: 'open', send(message) { this.sent = JSON.parse(message); } };
  const peerEvents = target();
  const location = new URL(href);
  let requestHeaders;
  let requests = 0;
  class Peer {
    addEventListener(name, listener) { peerEvents.addEventListener(name, listener); }
    addTrack() {}
    createDataChannel(name) { assert.equal(name, 'oai-events'); return channel; }
    async createOffer() { return { sdp: 'fake-offer' }; }
    async setLocalDescription(offer) { this.localDescription = offer; this.iceGatheringState = 'complete'; }
    async setRemoteDescription(answer) { assert.equal(answer.sdp, 'fake-answer'); }
    close() { channel.peerClosed = true; }
  }
  runInNewContext(client, {
    document: { querySelector: selector => nodes[selector.slice(1)] },
    window: {
      ...target(), location,
      history: { replaceState(_state, _title, path) { location.href = new URL(path, location).href; } },
    },
    navigator: { mediaDevices: { getUserMedia } },
    RTCPeerConnection: Peer, AbortController,
    MediaStream: class { constructor([track]) { this.track = track; } },
    setTimeout() {}, clearTimeout() {},
    async fetch(_url, options) {
      requests++;
      requestHeaders = options.headers;
      return Response.json({ sdp: 'fake-answer' });
    },
  });
  return { ...nodes, channel, peerEvents, location, requests: () => requests, headers: () => requestHeaders };
}

test('a started call waits for provider readiness and releases the mic on End call', async () => {
  let stopped = false;
  const track = { addEventListener() {}, stop() { stopped = true; } };
  const ui = browser(async ({ audio }) => {
    assert.equal(audio.echoCancellation, true);
    return { getTracks: () => [track], getAudioTracks: () => [track] };
  });
  assert.equal(ui.requests(), 0);
  await ui.start.emit('click');
  assert.equal(ui.requests(), 1);
  assert.equal(ui.status.textContent, 'Connecting…');
  ui.channel.emit('message', { data: '{"type":"session.started"}' });
  assert.match(ui.status.textContent, /Connected/);
  const incoming = {};
  ui.peerEvents.emit('track', { track: incoming });
  assert.equal(ui.reply.srcObject.track, incoming);
  assert.equal(ui.reply.played, true);
  ui.stop.emit('click');
  assert.equal(stopped, true);
  assert.equal(ui.reply.srcObject, null);
  assert.equal(ui.channel.sent.type, 'session.close');
  ui.channel.emit('message', { data: '{"type":"session.closed"}' });
  assert.equal(ui.channel.peerClosed, true);
  assert.equal(ui.start.disabled, false);
});

test('ending before microphone permission stops a delayed stream without starting a call', async () => {
  let grant;
  let stopped = false;
  const ui = browser(() => new Promise(resolve => { grant = resolve; }));
  const starting = ui.start.emit('click');
  ui.stop.emit('click');
  grant({ getTracks: () => [{ stop() { stopped = true; } }] });
  await starting;
  assert.equal(stopped, true);
  assert.equal(ui.requests(), 0);
  assert.equal(ui.start.disabled, false);
});

test('the phone page removes the fragment from the address and requires a link before opening the mic', async () => {
  const origin = 'https://laptop.example.ts.net:9443';
  let micRequests = 0;
  const mic = async () => {
    micRequests++;
    return { getAudioTracks: () => [] };
  };
  const bare = browser(mic, `${origin}/`);
  await bare.start.emit('click');
  assert.equal(micRequests, 0);
  assert.equal(bare.requests(), 0);
  const linked = browser(mic, `${origin}/#fake-link-ticket`);
  assert.equal(linked.location.hash, '');
  await linked.start.emit('click');
  assert.equal(micRequests, 1);
  assert.equal(linked.headers()['X-Lya-Trial'], 'fake-link-ticket');
});
