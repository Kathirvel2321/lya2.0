// Run only the maintained phone handlers. Media, layout and timers stay simulated.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const read = name => fs.readFileSync(new URL(name, import.meta.url), 'utf8');
const html = read('../../cloud/mobile.html');

function between(start, end) {
  const left = html.indexOf(start), right = html.indexOf(end, left + start.length);
  assert.ok(left >= 0 && right > left, 'Phone handler changed. Inspect the current code.');
  return html.slice(left, right);
}

const code = [
  between('async function api(', 'let screenShare='),
  between('function cancelTurn(', 'function connected('),
  between('function clearConversation(', 'function archiveExchange('),
  between('function ownerPhrase(', 'async function playReply('),
  between('async function submitQuestion(', 'function wav('),
].join('\n');

export async function retry(httpStatus, send) {
  const states = [], posts = [], requests = [];
  const nodes = new Map();
  const $ = name => {
    if (!nodes.has(name)) nodes.set(name, {hidden: true, textContent: '', replaceChildren() {}});
    return nodes.get(name);
  };
  $('chat').hidden = $('composer').hidden = false;
  const previous = new AbortController();
  const ctx = vm.createContext({
    $, status: {}, AbortController, clearTimeout,
    crypto: {randomUUID: () => '2'.repeat(32)},
    request: previous, requestId: '1'.repeat(32), lastAudio: null, generation: 1,
    sharedRetry: null, screenShare: null, invite: false, authenticating: false,
    conversation: true, noisyRoom: false, laptop: true, playerContext: null,
    playerSource: null, ownerTimer: null, sessionTimer: null, available: true,
    state(name) { states.push(name); },
    silence() {}, stopCapture() {}, archiveExchange() {}, controls() {}, queueListen() {},
    async fetch(url, options) {
      const body = JSON.parse(options.body);
      posts.push([url, body.id]);
      assert.ok(url === '/stop' || url === '/chat');
      if (send) {
        const pending = send(url, options);
        requests.push(pending);
        return pending;
      }
      const status = url === '/stop' ? 200 : httpStatus;
      const result = url === '/stop' ? {stopped: true}
        : status === 200 ? {text: 'Synthetic reply'} : {error: 'Synthetic rejection'};
      return {status, ok: status === 200, json: async () => result};
    },
  });
  vm.runInContext(code, ctx);
  ctx.pause();
  assert.equal(previous.signal.aborted, true);
  // Exercise the case where the user retries *after* Stop was acknowledged.
  await Promise.all(requests);
  await ctx.submitQuestion('Synthetic question', false);
  await Promise.all(requests);
  assert.deepEqual(posts.slice(0, 2), [['/stop', '1'.repeat(32)], ['/chat', '2'.repeat(32)]]);
  assert.equal(posts.filter(([path]) => path === '/chat').length, 1);
  return {state: states.at(-1), authShown: !$('auth').hidden,
    chatHidden: $('chat').hidden, composerHidden: $('composer').hidden,
    signIn: ctx.status.textContent === 'Sign in again to continue.'};
}
