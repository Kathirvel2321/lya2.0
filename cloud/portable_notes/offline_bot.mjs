// Local synthetic SDK for a dedicated offline process. It never contacts a bot.
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';

const key = 'notes:harbor:revision';
const enable = 'notes:harbor:enabled';
const values = new Map();
const sent = [];
const sdk = {
  kv: {
    async get(name, options) {
      assert.deepEqual(options, {consistent: true});
      return values.has(name) ? values.get(name) : null;
    },
    async add(name, value) {
      if (values.has(name)) return false;
      values.set(name, value);
      return true;
    },
    async compareAndSwap(name, expected, next) {
      const ok = values.get(name) === expected;
      if (ok) values.set(name, next);
      return {ok, value: values.get(name)};
    },
  },
  api: {async sendMessage(payload) {sent.push(payload);}},
};

globalThis.testSDK = sdk;
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (specifier !== 'sdk') return next(specifier, context);
    return {shortCircuit: true, url: 'data:text/javascript,export const {kv,api}=globalThis.testSDK;'};
  },
});
let task, handler, control, review, readRevision;
try {
  ({default: readRevision} = await import('./operator/tasks/readRevision.js'));
  ({default: review} = await import('./proposals/tasks/reviewProposal.js'));
  ({default: control} = await import('./operator/tasks/controlSample.js'));
  ({default: task} = await import('./tgcloud/tasks/publishSample.js'));
  ({default: handler} = await import('./tgcloud/handlers/message.js'));
} finally {
  hooks.deregister();
  delete globalThis.testSDK;
}

function setup() {
  sent.length = 0;
  values.clear();
  values.set('owner_id', 41);
  values.set(key, 0);
  values.set(enable, true);
}

function ask(id = 41) {
  return handler({from: {id}, chat: {type: 'private', id}, text: '/note harbor'});
}

const {kv} = sdk;
export {key, enable, sent, values, task, setup, ask, control, kv, review, readRevision};
