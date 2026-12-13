import test from 'node:test';
import assert from 'node:assert/strict';
import { readRevision, advanceRevision } from './tgcloud/lib/revisions.js';

const KEY = 'notes:harbor:revision';
const FLAGS = { approved: true, syntheticOnly: true };

function makeFakeKv(initial, hooks = {}) {
  const store = new Map();
  if (initial !== undefined) {
    store.set(KEY, initial);
  }
  const calls = [];
  return {
    calls,
    async get(key, opts) {
      calls.push(['get', key, opts]);
      assert.equal(key, KEY);
      assert.deepEqual(opts, { consistent: true });
      if (hooks.onGet) return hooks.onGet(store);
      return store.get(key);
    },
    async compareAndSwap(key, expected, value) {
      calls.push(['cas', key, expected, value]);
      assert.equal(key, KEY);
      if (hooks.onCas) return hooks.onCas(store, expected, value);
      const current = store.get(key);
      if (current !== expected) return { ok: false, value: current };
      store.set(key, value);
      return { ok: true, value };
    }
  };
}

test('readRevision validates values and fails closed', async () => {
  for (const rev of [0, 1, 2, 3]) {
    assert.equal(await readRevision(makeFakeKv(rev)), rev);
  }
  for (const bad of [undefined, null, '1', 4, -1, 1.5, NaN, -0, {}]) {
    assert.equal(await readRevision(makeFakeKv(bad)), null);
  }
  const errKv = makeFakeKv(0, {
    onGet() {
      throw new Error('kv down');
    }
  });
  assert.equal(await readRevision(errKv), null);
});

test('advanceRevision blocks invalid flags, targets, and corrupt/missing state', async () => {
  assert.equal(await advanceRevision(makeFakeKv(0), 1), 'blocked');
  assert.equal(await advanceRevision(makeFakeKv(0), 1, { approved: false, syntheticOnly: true }), 'blocked');
  assert.equal(await advanceRevision(makeFakeKv(0), 1, { approved: true, syntheticOnly: false }), 'blocked');
  assert.equal(await advanceRevision(makeFakeKv(0), 1, { approved: 1, syntheticOnly: 'true' }), 'blocked');

  for (const target of [0, 4, '1', 1.5, NaN, null]) {
    assert.equal(await advanceRevision(makeFakeKv(0), target, FLAGS), 'blocked');
  }

  assert.equal(await advanceRevision(makeFakeKv(undefined), 1, FLAGS), 'blocked');
  assert.equal(await advanceRevision(makeFakeKv('corrupt'), 1, FLAGS), 'blocked');
  assert.equal(
    await advanceRevision(makeFakeKv(0, { onGet() { throw new Error('boom'); } }), 1, FLAGS),
    'blocked'
  );
});

test('advanceRevision enforces monotone skips, replays, and terminal 3', async () => {
  const kv = makeFakeKv(0);
  assert.equal(await advanceRevision(kv, 2, FLAGS), 'confirmed');
  assert.equal(await readRevision(kv), 2);
  assert.equal(await advanceRevision(kv, 2, FLAGS), 'confirmed');
  assert.equal(await advanceRevision(kv, 1, FLAGS), 'superseded');
  assert.equal(await advanceRevision(kv, 3, FLAGS), 'confirmed');
  assert.equal(await advanceRevision(kv, 2, FLAGS), 'superseded');
  assert.equal(await advanceRevision(kv, 3, FLAGS), 'confirmed');

  const skipToEnd = makeFakeKv(0);
  assert.equal(await advanceRevision(skipToEnd, 3, FLAGS), 'confirmed');
  assert.equal(await readRevision(skipToEnd), 3);
});

test('advanceRevision resolves CAS races and uncertain writes by readback without loops', async () => {
  const raceBehind = makeFakeKv(0, {
    onCas(store) {
      store.set(KEY, 1);
      return { ok: false, value: 1 };
    }
  });
  assert.equal(await advanceRevision(raceBehind, 2, FLAGS), 'retry');
  assert.equal(raceBehind.calls.filter(([op]) => op === 'cas').length, 1);

  const raceSame = makeFakeKv(0, {
    onCas(store) {
      store.set(KEY, 2);
      return { ok: false, value: 2 };
    }
  });
  assert.equal(await advanceRevision(raceSame, 2, FLAGS), 'confirmed');

  const raceAhead = makeFakeKv(0, {
    onCas(store) {
      store.set(KEY, 3);
      return { ok: false, value: 3 };
    }
  });
  assert.equal(await advanceRevision(raceAhead, 2, FLAGS), 'superseded');

  const uncertainCommitted = makeFakeKv(0, {
    onCas(store, _expected, value) {
      store.set(KEY, value);
      throw new Error('timeout');
    }
  });
  assert.equal(await advanceRevision(uncertainCommitted, 2, FLAGS), 'confirmed');

  const uncertainAborted = makeFakeKv(0, {
    onCas() {
      throw new Error('timeout');
    }
  });
  assert.equal(await advanceRevision(uncertainAborted, 2, FLAGS), 'retry');

  let gets = 0;
  const uncertainReadbackFail = makeFakeKv(0, {
    onGet(store) {
      if (++gets > 1) throw new Error('readback error');
      return store.get(KEY);
    },
    onCas() {
      throw new Error('timeout');
    }
  });
  assert.equal(await advanceRevision(uncertainReadbackFail, 2, FLAGS), 'blocked');
});

test('a successful update overtaken by a removal is never reported current', async () => {
  const kv = makeFakeKv(1, {
    onCas(store) {
      store.set(KEY, 3);
      return { ok: true, value: 2 };
    }
  });
  assert.equal(await advanceRevision(kv, 2, FLAGS), 'superseded');
  assert.equal(await advanceRevision(kv, 1, FLAGS), 'superseded');
  assert.equal(kv.calls.filter(([op]) => op === 'cas').length, 1);
});
