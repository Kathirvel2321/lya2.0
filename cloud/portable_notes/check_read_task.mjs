import test from 'node:test';
import assert from 'node:assert/strict';
import { inspect } from './operator/lib/inspectSample.js';

function validInput(overrides = {}) {
  return {
    operation: 'read-revision',
    ownerId: 42,
    approved: true,
    syntheticOnly: true,
    ...overrides,
  };
}

function createKv(sequenceByKey) {
  const calls = [];
  const indices = new Map();
  return {
    calls,
    async get(name, options) {
      assert.deepEqual(options, { consistent: true });
      calls.push(name);
      const entry = sequenceByKey[name];
      if (Array.isArray(entry)) {
        const idx = indices.get(name) ?? 0;
        indices.set(name, idx + 1);
        const value = entry[Math.min(idx, entry.length - 1)];
        if (value instanceof Error) throw value;
        return value;
      }
      if (entry instanceof Error) throw entry;
      return entry === undefined ? null : entry;
    },
  };
}

test('returns revision-0..3 on success and rechecks owner then enabled last', async () => {
  for (const rev of [0, 1, 2, 3]) {
    const kv = createKv({
      owner_id: 42,
      'notes:harbor:enabled': true,
      'notes:harbor:revision': rev,
    });
    const result = await inspect(validInput(), kv);
    assert.equal(result, `revision-${rev}`);
    assert.deepEqual(kv.calls, [
      'owner_id',
      'notes:harbor:enabled',
      'notes:harbor:revision',
      'owner_id',
      'notes:harbor:enabled',
    ]);
  }
});

test('accepts null-prototype plain record', async () => {
  const input = Object.assign(Object.create(null), validInput());
  const kv = createKv({
    owner_id: 42,
    'notes:harbor:enabled': true,
    'notes:harbor:revision': 2,
  });
  assert.equal(await inspect(input, kv), 'revision-2');
});

test('blocks malformed inputs without reading store', async () => {
  class CustomRecord {
    constructor() {
      this.operation = 'read-revision';
      this.ownerId = 42;
      this.approved = true;
      this.syntheticOnly = true;
    }
  }
  let getterCalled = false;
  const withGetter = {
    operation: 'read-revision',
    ownerId: 42,
    get approved() {
      getterCalled = true;
      return true;
    },
    syntheticOnly: true,
  };
  const withNonEnum = validInput();
  Object.defineProperty(withNonEnum, 'hidden', { value: 1, enumerable: false });
  const withSymbol = { ...validInput(), [Symbol('tag')]: true };
  const missingField = validInput();
  delete missingField.syntheticOnly;

  const badInputs = [
    null,
    undefined,
    'read-revision',
    [],
    new Date(),
    new CustomRecord(),
    withGetter,
    withNonEnum,
    withSymbol,
    missingField,
    validInput({ extra: 1 }),
    validInput({ operation: 'write-revision' }),
    validInput({ approved: false }),
    validInput({ approved: 1 }),
    validInput({ syntheticOnly: false }),
    validInput({ ownerId: 0 }),
    validInput({ ownerId: -0 }),
    validInput({ ownerId: -5 }),
    validInput({ ownerId: 1.5 }),
    validInput({ ownerId: NaN }),
    validInput({ ownerId: Infinity }),
    validInput({ ownerId: Number.MAX_SAFE_INTEGER + 1 }),
    validInput({ ownerId: '42' }),
    validInput({ ownerId: 42n }),
  ];

  for (const bad of badInputs) {
    const kv = createKv({});
    assert.equal(await inspect(bad, kv), 'blocked');
    assert.deepEqual(kv.calls, []);
  }
  assert.equal(getterCalled, false);
  assert.equal(await inspect(validInput(), null), 'blocked');
  assert.equal(await inspect(validInput(), {}), 'blocked');
});

test('blocks malformed store values including -0 revision', async () => {
  const badRevs = [null, -0, -1, 4, 1.5, NaN, Infinity, '1', true];
  for (const rev of badRevs) {
    const kv = createKv({
      owner_id: 42,
      'notes:harbor:enabled': true,
      'notes:harbor:revision': rev,
    });
    assert.equal(await inspect(validInput(), kv), 'blocked');
  }

  for (const badOwner of [null, '42', 42.5, true]) {
    const kv = createKv({
      owner_id: badOwner,
      'notes:harbor:enabled': true,
      'notes:harbor:revision': 1,
    });
    assert.equal(await inspect(validInput(), kv), 'blocked');
  }

  for (const badEnabled of [null, 1, 'true']) {
    const kv = createKv({
      owner_id: 42,
      'notes:harbor:enabled': badEnabled,
      'notes:harbor:revision': 1,
    });
    assert.equal(await inspect(validInput(), kv), 'blocked');
  }
});

test('returns retry on store read failures across all steps', async () => {
  const failureCases = [
    { owner_id: new Error('down') },
    { owner_id: 42, 'notes:harbor:enabled': new Error('down') },
    { owner_id: 42, 'notes:harbor:enabled': true, 'notes:harbor:revision': new Error('down') },
    {
      owner_id: [42, new Error('down')],
      'notes:harbor:enabled': true,
      'notes:harbor:revision': 1,
    },
    {
      owner_id: 42,
      'notes:harbor:enabled': [true, new Error('down')],
      'notes:harbor:revision': 1,
    },
  ];

  for (const data of failureCases) {
    const kv = createKv(data);
    assert.equal(await inspect(validInput(), kv), 'retry');
  }

  const syncThrowKv = {
    get() {
      throw new Error('sync unavailable');
    },
  };
  assert.equal(await inspect(validInput(), syncThrowKv), 'retry');
});

test('blocks on owner change during read', async () => {
  const kv = createKv({
    owner_id: [42, 99],
    'notes:harbor:enabled': true,
    'notes:harbor:revision': 1,
  });
  assert.equal(await inspect(validInput(), kv), 'blocked');
});

test('blocks on revocation during read', async () => {
  for (const secondEnabled of [false, null, 'revoked', 'prepared']) {
    const kv = createKv({
      owner_id: 42,
      'notes:harbor:enabled': [true, secondEnabled],
      'notes:harbor:revision': 1,
    });
    assert.equal(await inspect(validInput(), kv), 'blocked');
  }
});

test('does not read revision on wrong identity or disabled', async () => {
  const wrongOwnerKv = createKv({
    owner_id: 7,
    'notes:harbor:enabled': true,
    'notes:harbor:revision': 2,
  });
  assert.equal(await inspect(validInput(), wrongOwnerKv), 'blocked');
  assert.equal(wrongOwnerKv.calls.includes('notes:harbor:revision'), false);

  for (const disabledVal of [false, null, 'revoked', 'prepared']) {
    const disabledKv = createKv({
      owner_id: 42,
      'notes:harbor:enabled': disabledVal,
      'notes:harbor:revision': 2,
    });
    assert.equal(await inspect(validInput(), disabledKv), 'blocked');
    assert.equal(disabledKv.calls.includes('notes:harbor:revision'), false);
  }
});
