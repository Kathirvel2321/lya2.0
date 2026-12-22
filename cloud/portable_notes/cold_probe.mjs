// Run by check_phone.mjs inside a new process per invocation. No live SDK.
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';

assert.equal(process.permission.has('fs.read', resolve('..')), false);
assert.equal(process.permission.has('fs.write', process.cwd()), false);
assert.equal(process.permission.has('child'), false);
const {state, operation, text} = JSON.parse(readFileSync(0, 'utf8'));
const values = new Map(state);
const sent = [];
const kv = {
  async get(k, options) {
    assert.deepEqual(options, {consistent: true});
    return values.get(k) ?? null;
  },
};
const api = {async sendMessage(payload) {sent.push(payload);}};
if (operation !== 'ask') {
  kv.add = async (k, v) => {
    if (operation === 'suggest') {
      assert.match(k, /^notes:harbor:proposal:[12]$/);
      assert.ok(v === 2 || v === 3);
    }
    if (values.has(k)) return false;
    values.set(k, v);
    return true;
  };
  kv.compareAndSwap = async (k, before, after) => {
    assert.notEqual(operation, 'suggest');
    const ok = values.get(k) === before;
    if (ok) values.set(k, after);
    return {ok, value: values.get(k)};
  };
}
globalThis.testSDK = {kv, api};
registerHooks({
  resolve(name, context, next) {
    if (name === 'sdk') return {shortCircuit: true, url: 'data:text/javascript,export const {kv,api}=globalThis.testSDK;'};
    if (!name.startsWith('./') && !name.startsWith('../')) throw Error('Unexpected dependency.');
    return next(name, context);
  },
});
let result;
if (operation === 'ask' || operation === 'suggest') {
  const {default: message} = await import('./tgcloud/handlers/message.js');
  for (const id of [94, 41]) {
    await message({chat: {type: 'private', id}, from: {id, is_bot: false},
      text: operation === 'ask' ? '/note harbor' : text});
  }
} else {
  const {default: control} = await import('./tgcloud/tasks/controlSample.js');
  result = await control({operation, ownerId: 41, approved: true, syntheticOnly: true});
}
process.stdout.write(JSON.stringify({state: [...values], sent, result}));
