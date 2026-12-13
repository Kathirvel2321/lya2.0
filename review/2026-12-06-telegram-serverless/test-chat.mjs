import assert from 'node:assert/strict';
import { answerMessage } from './tgcloud/lib/chat.js';

const owner = 42;
const message = { chat: { id: owner, type: 'private' }, from: { id: owner }, text: 'Hello' };
let calls = 0;
const generate = async text => { calls += 1; return `Reply to ${text}`; };

assert.equal(await answerMessage(message, owner, generate), 'Reply to Hello');
assert.equal(await answerMessage({ ...message, from: { id: 43 } }, owner, generate), null);
assert.equal(await answerMessage({ ...message, chat: { id: owner, type: 'group' } }, owner, generate), null);
assert.equal(await answerMessage(message, null, generate), null);
assert.equal(await answerMessage({ ...message, text: '/start' }, owner, generate), 'Hello! Send me a message to begin.');
assert.equal(await answerMessage({ ...message, text: 'x'.repeat(4001) }, owner, generate), 'Please send a shorter message.');
assert.equal(calls, 1);
assert.match(await answerMessage(message, owner, async () => { throw Error('secret'); }), /could not reach/);
console.log('Telegram chat checks passed');
