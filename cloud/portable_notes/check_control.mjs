import assert from 'node:assert/strict';
import test from 'node:test';
import {ask, control, enable, key, kv, sent, setup, task, values} from './offline_bot.mjs';

const request = (operation, ownerId = 41) => ({operation, ownerId, approved: true, syntheticOnly: true});

test('owner revocation or replacement during lookup prevents a reply', async t => {
  const original = kv.get;
  for (const [name, newValue] of [[enable, 'revoked'], ['owner_id', 62]]) {
    setup();
    values.set(key, 2);
    const mock = t.mock.method(kv, 'get', async (k, options) => {
      const value = await original(k, options);
      if (k === key) values.set(name, newValue);
      return value;
    });
    await ask();
    assert.equal(sent.length, 0);
    mock.mock.restore();
  }
});

test('owner revocation remains terminal after an earlier enable loses the race', async t => {
  values.clear();
  assert.equal(await control(request('prepare')), 'prepared');
  const swap = kv.compareAndSwap;
  t.mock.method(kv, 'compareAndSwap', async (...args) => {
    if (args[2] === true) assert.equal(await control(request('revoke')), 'revoked');
    return swap(...args);
  });
  await control(request('enable'));
  assert.equal(await control(request('inspect')), 'revoked');
  assert.equal(await task({revision: 1}), 'harbor-1-blocked');
  await ask();
  assert.equal(sent.length, 0);
});

test('only the first operator can bind an empty store, even with concurrent setup', async () => {
  values.clear();
  await Promise.all([41, 57].map(id => control(request('prepare', id))));
  const owner = values.get('owner_id');
  assert.ok([41, 57].includes(owner));
  const other = owner === 41 ? 57 : 41;
  assert.equal(await control(request('inspect', owner)), 'prepared');
  for (const operation of ['inspect', 'enable', 'prepare', 'revoke']) {
    assert.equal(await control(request(operation, other)), 'blocked');
    assert.equal(values.get(enable), 'prepared');
  }
});

test('failed readback never claims success, safe retry preserves the committed revision', async t => {
  setup();
  values.set(key, 2);
  const swap = kv.compareAndSwap;
  t.mock.method(kv, 'compareAndSwap', async (...args) => {
    await swap(...args);
    t.mock.method(kv, 'get', async () => {throw Error('offline');});
    throw Error('uncertain');
  });
  assert.equal(await control(request('revoke')), 'retry');
  t.mock.restoreAll();
  assert.equal(await control(request('revoke')), 'revoked');
  assert.equal(values.get(key), 2);
});

test('lost setup responses reconcile by consistent reads without repeating an insert', async t => {
  values.clear();
  const add = kv.add;
  const writes = [];
  t.mock.method(kv, 'add', async (...args) => {
    writes.push(args[0]);
    await add(...args);
    throw Error('lost');
  });
  assert.equal(await control(request('prepare')), 'prepared');
  assert.deepEqual(writes, ['owner_id', key, enable]);
});

test('rejects malformed, extra, non-safe-int, and accessor inputs', async () => {
  values.clear();
  const badAcc = { operation: 'inspect', approved: true, syntheticOnly: true };
  Object.defineProperty(badAcc, 'ownerId', { enumerable: true, get: () => 41 });
  const bad = [
    null, [], { ...request('inspect'), extra: 1 },
    { operation: 'inspect', ownerId: 41, approved: true },
    { ...request('inspect'), approved: false },
    { ...request('inspect'), syntheticOnly: false },
    { ...request('inspect'), ownerId: 0 }, { ...request('inspect'), ownerId: -1 },
    { ...request('inspect'), ownerId: 1.5 },
    { ...request('inspect'), ownerId: Number.MAX_SAFE_INTEGER + 1 },
    { ...request('unknown') }, badAcc,
  ];
  for (const input of bad) assert.equal(await control(input), 'blocked');
  assert.equal(values.size, 0);
});

test('inspect never writes and reports state accurately', async () => {
  values.clear();
  assert.equal(await control(request('inspect')), 'empty');
  assert.equal(values.size, 0);
  values.set('owner_id', 41);
  assert.equal(await control(request('inspect')), 'partial');
  assert.equal(await control(request('inspect', 99)), 'blocked');
  values.set('notes:harbor:revision', 0);
  assert.equal(await control(request('inspect')), 'partial');
  values.set('notes:harbor:enabled', 'prepared');
  assert.equal(await control(request('inspect')), 'prepared');
  values.set('notes:harbor:enabled', true);
  assert.equal(await control(request('inspect')), 'enabled');
  values.set('notes:harbor:revision', 'bad');
  assert.equal(await control(request('inspect')), 'blocked');
  values.set('notes:harbor:enabled', 'revoked');
  assert.equal(await control(request('inspect')), 'revoked');
});

test('prepare initializes empty, resumes partial, preserves revision', async () => {
  values.clear();
  assert.equal(await control(request('prepare')), 'prepared');
  assert.equal(values.get('owner_id'), 41);
  assert.equal(values.get('notes:harbor:revision'), 0);
  assert.equal(values.get('notes:harbor:enabled'), 'prepared');
  assert.equal(await control(request('prepare')), 'prepared');
  assert.equal(await control(request('prepare', 7)), 'blocked');

  values.clear();
  values.set('owner_id', 41);
  assert.equal(await control(request('prepare')), 'prepared');

  values.clear();
  values.set('owner_id', 41);
  values.set('notes:harbor:revision', 2);
  assert.equal(await control(request('prepare')), 'blocked');
  assert.equal(values.get('notes:harbor:revision'), 2);
  assert.equal(values.has('notes:harbor:enabled'), false);
});

test('enable updates only prepared rev 0 and replays idempotently', async () => {
  values.clear();
  assert.equal(await control(request('enable')), 'blocked');
  await control(request('prepare'));
  assert.equal(await control(request('enable', 7)), 'blocked');
  assert.equal(await control(request('enable')), 'enabled');
  assert.equal(values.get('notes:harbor:enabled'), true);
  assert.equal(await control(request('enable')), 'enabled');

  values.set('notes:harbor:enabled', 'prepared');
  values.set('notes:harbor:revision', 1);
  assert.equal(await control(request('enable')), 'blocked');
  assert.equal(values.get('notes:harbor:enabled'), 'prepared');
});

test('revoke is terminal even with damaged revision and blocks reactivation', async () => {
  values.clear();
  assert.equal(await control(request('revoke')), 'blocked');
  values.set('owner_id', 41);
  values.set('notes:harbor:revision', 99);
  assert.equal(await control(request('revoke')), 'revoked');
  assert.equal(values.get('notes:harbor:enabled'), 'revoked');
  assert.equal(await control(request('revoke')), 'revoked');
  assert.equal(await control(request('prepare')), 'blocked');
  assert.equal(await control(request('enable')), 'blocked');
  assert.equal(values.get('notes:harbor:enabled'), 'revoked');
});

test('revoke wins even if a simultaneous activation commits first', async t => {
  values.clear();
  await control(request('prepare'));
  const swap = kv.compareAndSwap;
  t.mock.method(kv, 'compareAndSwap', async (...args) => {
    if (args[1] === 'prepared' && args[2] === 'revoked') await swap(enable, 'prepared', true);
    return swap(...args);
  });
  assert.equal(await control(request('revoke')), 'revoked');
  assert.equal(await control(request('inspect')), 'revoked');
});

test('prepared and partial states never authorize lookup or publication', async () => {
  values.clear();
  sent.length = 0;
  await control(request('prepare'));
  await ask();
  assert.equal(sent.length, 0);
  assert.equal(await task({revision: 1}), 'harbor-1-blocked');
  for (const invalid of [1, 2, 3, -0, 4, '0']) {
    values.set(key, invalid);
    assert.equal(await control(request('inspect')), 'blocked');
    assert.equal(await control(request('enable')), 'blocked');
    assert.equal(values.get(enable), 'prepared');
  }
});
