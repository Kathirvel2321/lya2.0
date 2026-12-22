import test from 'node:test';
import assert from 'node:assert/strict';
import { propose, readProposal } from './proposals/lib/proposal.js';

const OWNER_ID = 424242;

function createFakeKv(initial = {}, hooks = {}) {
  const store = new Map(Object.entries(initial));
  const gets = [];
  const adds = [];
  return {
    store,
    gets,
    adds,
    async get(key, opts) {
      gets.push({ key, opts });
      if (hooks.onGet) return hooks.onGet(key, opts, store);
      return store.has(key) ? store.get(key) : null;
    },
    async add(key, value) {
      adds.push({ key, value });
      if (hooks.onAdd) return hooks.onAdd(key, value, store);
      if (store.has(key)) return false;
      store.set(key, value);
      return true;
    },
  };
}

function makeMessage(overrides = {}) {
  return {
    text: '/suggest harbor green 1',
    chat: { id: OWNER_ID, type: 'private' },
    from: { id: OWNER_ID, is_bot: false },
    ...overrides,
  };
}

function baseState(overrides = {}) {
  return {
    owner_id: OWNER_ID,
    'notes:harbor:revision': 1,
    'notes:harbor:enabled': true,
    ...overrides,
  };
}

test('queues all three exact commands and reads them back consistently', async () => {
  const cases = [
    { text: '/suggest harbor green 1', base: 1, target: 2 },
    { text: '/suggest harbor remove 1', base: 1, target: 3 },
    { text: '/suggest harbor remove 2', base: 2, target: 3 },
  ];

  for (const { text, base, target } of cases) {
    const kv = createFakeKv(baseState({ 'notes:harbor:revision': base }));
    const res = await propose(makeMessage({ text }), kv);
    assert.equal(res, 'queued');
    assert.equal(kv.adds.length, 1);
    assert.deepEqual(kv.adds[0], { key: `notes:harbor:proposal:${base}`, value: target });
    assert.equal(kv.store.get('owner_id'), OWNER_ID);
    assert.equal(kv.store.get('notes:harbor:revision'), base);
    assert.equal(kv.store.get('notes:harbor:enabled'), true);
    assert.ok(kv.gets.every((g) => g.opts?.consistent === true));
    assert.equal(await readProposal(kv, OWNER_ID, base), target);
  }
});

test('ignores non-exact commands without touching kv.add', async () => {
  const badTexts = [
    ' /suggest harbor green 1',
    '/suggest harbor green 1 ',
    '/suggest harbor green 2',
    '/suggest harbor remove 3',
    '/SUGGEST harbor green 1',
    '/suggest harbor green 1 extra',
    '',
    null,
    123,
  ];

  for (const text of badTexts) {
    const kv = createFakeKv(baseState());
    assert.equal(await propose(makeMessage({ text }), kv), null);
    assert.equal(kv.adds.length, 0);
  }
});

test('ignores non-private, bot, invalid-id, forwarded, sender_chat, via_bot, and business messages', async () => {
  const rejectedMessages = [
    null,
    [],
    makeMessage({ chat: { id: OWNER_ID, type: 'group' } }),
    makeMessage({ chat: { id: OWNER_ID, type: 'supergroup' } }),
    makeMessage({ from: { id: OWNER_ID, is_bot: true } }),
    makeMessage({ from: { id: OWNER_ID } }),
    makeMessage({ from: { id: OWNER_ID + 1, is_bot: false } }),
    makeMessage({ chat: { id: 0, type: 'private' }, from: { id: 0, is_bot: false } }),
    makeMessage({ chat: { id: -5, type: 'private' }, from: { id: -5, is_bot: false } }),
    makeMessage({ chat: { id: 1.5, type: 'private' }, from: { id: 1.5, is_bot: false } }),
    makeMessage({ chat: { id: '424242', type: 'private' }, from: { id: '424242', is_bot: false } }),
    makeMessage({
      chat: { id: Number.MAX_SAFE_INTEGER + 1, type: 'private' },
      from: { id: Number.MAX_SAFE_INTEGER + 1, is_bot: false },
    }),
    makeMessage({ forward_origin: { type: 'user' } }),
    makeMessage({ forward_from: { id: 99, is_bot: false } }),
    makeMessage({ forward_date: 1700000000 }),
    makeMessage({ is_automatic_forward: true }),
    makeMessage({ sender_chat: { id: -1001, type: 'channel' } }),
    makeMessage({ via_bot: { id: 777, is_bot: true } }),
    makeMessage({ business_connection_id: 'bc_123' }),
    makeMessage({ sender_business_bot: { id: 888, is_bot: true } }),
  ];

  for (const msg of rejectedMessages) {
    const kv = createFakeKv(baseState());
    assert.equal(await propose(msg, kv), null);
    assert.equal(kv.adds.length, 0);
  }
});

test('fails closed on unauthorized owner, disabled access, wrong revision, or malformed state', async () => {
  const states = [
    baseState({ owner_id: OWNER_ID + 1 }),
    baseState({ owner_id: String(OWNER_ID) }),
    baseState({ owner_id: null }),
    baseState({ 'notes:harbor:enabled': false }),
    baseState({ 'notes:harbor:enabled': 'true' }),
    baseState({ 'notes:harbor:enabled': 1 }),
    baseState({ 'notes:harbor:revision': 2 }),
    baseState({ 'notes:harbor:revision': '1' }),
    baseState({ 'notes:harbor:revision': null }),
  ];

  for (const state of states) {
    const kv = createFakeKv(state);
    assert.equal(await propose(makeMessage(), kv), null);
    assert.equal(kv.adds.length, 0);
  }
});

test('handles idempotency and competing choice conflict', async () => {
  const kv = createFakeKv(baseState());
  assert.equal(await propose(makeMessage({ text: '/suggest harbor green 1' }), kv), 'queued');
  assert.equal(await propose(makeMessage({ text: '/suggest harbor green 1' }), kv), 'queued');
  assert.equal(await propose(makeMessage({ text: '/suggest harbor remove 1' }), kv), 'conflict');
  assert.equal(kv.store.get('notes:harbor:proposal:1'), 2);
  assert.equal(await readProposal(kv, OWNER_ID, 1), 2);
});

test('recovers via consistent read-back on lost reply', async () => {
  const persistedThenLost = createFakeKv(baseState(), {
    onAdd(key, value, store) {
      store.set(key, value);
      throw new Error('lost reply');
    },
  });
  assert.equal(await propose(makeMessage(), persistedThenLost), 'queued');
  assert.equal(await readProposal(persistedThenLost, OWNER_ID, 1), 2);

  const droppedThenLost = createFakeKv(baseState(), {
    onAdd() {
      throw new Error('lost reply');
    },
  });
  assert.equal(await propose(makeMessage(), droppedThenLost), 'retry');

  const droppedSilently = createFakeKv(baseState(), {
    onAdd() {
      return false;
    },
  });
  assert.equal(await propose(makeMessage(), droppedSilently), 'retry');
});

test('fails closed if state changes during write, proposal is malformed, or kv is unavailable', async () => {
  const revisionMoved = createFakeKv(baseState(), {
    onAdd(key, value, store) {
      store.set(key, value);
      store.set('notes:harbor:revision', 2);
      return true;
    },
  });
  assert.equal(await propose(makeMessage(), revisionMoved), null);
  assert.equal(await readProposal(revisionMoved, OWNER_ID, 1), null);

  const disabledMidFlight = createFakeKv(baseState(), {
    onAdd(key, value, store) {
      store.set(key, value);
      store.set('notes:harbor:enabled', false);
      return true;
    },
  });
  assert.equal(await propose(makeMessage(), disabledMidFlight), null);

  const malformedProposal = createFakeKv(baseState({ 'notes:harbor:proposal:1': 99 }));
  assert.equal(await propose(makeMessage(), malformedProposal), null);
  assert.equal(await readProposal(malformedProposal, OWNER_ID, 1), null);

  const unavailableKv = createFakeKv(baseState(), {
    onGet() {
      throw new Error('kv down');
    },
  });
  assert.equal(await propose(makeMessage(), unavailableKv), null);
  assert.equal(await readProposal(unavailableKv, OWNER_ID, 1), null);
});

test('readProposal enforces binding, access, current base, and consistent reads', async () => {
  const kv = createFakeKv(baseState({ 'notes:harbor:proposal:1': 2 }));
  assert.equal(await readProposal(kv, OWNER_ID, 1), 2);
  assert.equal(await readProposal(kv, OWNER_ID + 1, 1), null);
  assert.equal(await readProposal(kv, String(OWNER_ID), 1), null);
  assert.equal(await readProposal(kv, OWNER_ID, 2), null);

  kv.store.set('notes:harbor:enabled', false);
  assert.equal(await readProposal(kv, OWNER_ID, 1), null);
  assert.ok(kv.gets.every((g) => g.opts?.consistent === true));
});

test('revocation during proposal readback suppresses acknowledgment and desktop review', async () => {
  for (const desktop of [true, false]) {
    const kv = createFakeKv(baseState({'notes:harbor:proposal:1': 2}), {
      onGet(key, opts, store) {
        if (key === 'notes:harbor:proposal:1') store.set('notes:harbor:enabled', 'revoked');
        return store.get(key) ?? null;
      },
    });
    const result = desktop ? await readProposal(kv, OWNER_ID, 1) : await propose(makeMessage(), kv);
    assert.equal(result, null);
  }
});
