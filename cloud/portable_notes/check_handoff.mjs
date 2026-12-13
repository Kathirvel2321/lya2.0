import test from 'node:test';
import assert from 'node:assert/strict';
import { deliverSample } from './handoff.mjs';

const VALID_FLAGS = { approved: true, syntheticOnly: true };

function makeQueue(deliverSeq, statusSeq) {
  let deliverCalls = 0;
  let statusCalls = 0;

  return {
    deliver() {
      const entry = Array.isArray(deliverSeq)
        ? deliverSeq[Math.min(deliverCalls, deliverSeq.length - 1)]
        : deliverSeq;
      deliverCalls += 1;
      if (entry instanceof Error) {
        return Promise.reject(entry);
      }
      return Promise.resolve(entry);
    },
    status() {
      const entry = Array.isArray(statusSeq)
        ? statusSeq[Math.min(statusCalls, statusSeq.length - 1)]
        : statusSeq;
      statusCalls += 1;
      if (entry instanceof Error) {
        throw entry;
      }
      return entry;
    },
  };
}

test('requires both approved and syntheticOnly flags to be strictly true', async () => {
  let touched = false;
  const queue = {
    deliver() {
      touched = true;
      return { state: 'confirmed', confirmed: 1, desired: 1 };
    },
    status() {
      touched = true;
      return { state: 'confirmed', confirmed: 1, desired: 1 };
    },
  };
  const send = async () => {
    touched = true;
    return 'harbor-1-confirmed';
  };

  assert.equal(await deliverSample(queue, send), 'blocked');
  assert.equal(await deliverSample(queue, send, null), 'blocked');
  assert.equal(await deliverSample(queue, send, { approved: true }), 'blocked');
  assert.equal(await deliverSample(queue, send, { syntheticOnly: true }), 'blocked');
  assert.equal(await deliverSample(queue, send, { approved: 1, syntheticOnly: true }), 'blocked');
  assert.equal(await deliverSample(queue, send, { approved: true, syntheticOnly: 'true' }), 'blocked');
  assert.equal(touched, false);
});

test('delivers revisions 1, 2, 3 when deliver and status agree and send confirms exactly', async () => {
  for (const n of [1, 2, 3]) {
    const sent = [];
    const snap = { state: 'confirmed', confirmed: n, desired: n };
    const queue = makeQueue(snap, snap);
    const result = await deliverSample(
      queue,
      async (payload) => {
        sent.push(payload);
        return `harbor-${n}-confirmed`;
      },
      VALID_FLAGS,
    );

    assert.equal(result, 'confirmed');
    assert.deepEqual(sent, [{ revision: n }]);
  }
});

test('does not send for non-confirmed or non-matching queue states', async () => {
  const cases = [
    { snap: { state: 'empty', confirmed: null, desired: null }, expected: 'empty' },
    { snap: { state: 'busy', confirmed: 1, desired: 1 }, expected: 'busy' },
    { snap: { state: 'pending', confirmed: 1, desired: 2 }, expected: 'pending' },
    { snap: { state: 'waiting', confirmed: 1, desired: 1 }, expected: 'waiting' },
    { snap: { state: 'blocked', confirmed: 1, desired: 1 }, expected: 'blocked' },
    { snap: { state: 'confirmed', confirmed: 1, desired: 2 }, expected: 'pending' },
    { snap: { state: 'confirmed', confirmed: '1', desired: '1' }, expected: 'blocked' },
    { snap: { state: 'confirmed', confirmed: 0, desired: 0 }, expected: 'blocked' },
    { snap: { state: 'confirmed', confirmed: 4, desired: 4 }, expected: 'blocked' },
  ];

  for (const { snap, expected } of cases) {
    let sendCount = 0;
    const queue = makeQueue(snap, snap);
    const result = await deliverSample(
      queue,
      async () => {
        sendCount += 1;
        return 'harbor-1-confirmed';
      },
      VALID_FLAGS,
    );

    assert.equal(result, expected);
    assert.equal(sendCount, 0);
  }
});

test('does not send when deliver and status disagree on confirmed revision', async () => {
  let sendCount = 0;
  const queue = makeQueue(
    { state: 'confirmed', confirmed: 1, desired: 1 },
    { state: 'confirmed', confirmed: 2, desired: 2 },
  );

  const result = await deliverSample(
    queue,
    async () => {
      sendCount += 1;
      return 'harbor-1-confirmed';
    },
    VALID_FLAGS,
  );

  assert.equal(result, 'superseded');
  assert.equal(sendCount, 0);
});

test('handles send exact match suffixes and rejects mismatched confirmation strings', async () => {
  const snap = { state: 'confirmed', confirmed: 1, desired: 1 };

  assert.equal(
    await deliverSample(makeQueue(snap, snap), async () => 'harbor-1-retry', VALID_FLAGS),
    'retry',
  );
  assert.equal(
    await deliverSample(makeQueue(snap, snap), async () => 'harbor-1-blocked', VALID_FLAGS),
    'blocked',
  );
  assert.equal(
    await deliverSample(makeQueue(snap, snap), async () => 'harbor-1-superseded', VALID_FLAGS),
    'superseded',
  );
  assert.equal(
    await deliverSample(makeQueue(snap, snap), async () => 'harbor-2-confirmed', VALID_FLAGS),
    'blocked',
  );
  assert.equal(
    await deliverSample(makeQueue(snap, snap), async () => 'confirmed', VALID_FLAGS),
    'blocked',
  );
  assert.equal(
    await deliverSample(makeQueue(snap, snap), async () => 'harbor-1-confirmed ', VALID_FLAGS),
    'blocked',
  );
});

test('checks queue status again after await and reflects post-send changes', async () => {
  const queueSuperseded = makeQueue(
    { state: 'confirmed', confirmed: 1, desired: 1 },
    [
      { state: 'confirmed', confirmed: 1, desired: 1 },
      { state: 'confirmed', confirmed: 2, desired: 2 },
    ],
  );
  assert.equal(
    await deliverSample(queueSuperseded, async () => 'harbor-1-confirmed', VALID_FLAGS),
    'superseded',
  );

  const queuePending = makeQueue(
    { state: 'confirmed', confirmed: 1, desired: 1 },
    [
      { state: 'confirmed', confirmed: 1, desired: 1 },
      { state: 'confirmed', confirmed: 1, desired: 2 },
    ],
  );
  assert.equal(
    await deliverSample(queuePending, async () => 'harbor-1-confirmed', VALID_FLAGS),
    'pending',
  );

  const queueEmpty = makeQueue(
    { state: 'confirmed', confirmed: 1, desired: 1 },
    [
      { state: 'confirmed', confirmed: 1, desired: 1 },
      { state: 'empty', confirmed: null, desired: null },
    ],
  );
  assert.equal(
    await deliverSample(queueEmpty, async () => 'harbor-1-confirmed', VALID_FLAGS),
    'empty',
  );
});

test('handles queue and send errors safely without throwing', async () => {
  const snap = { state: 'confirmed', confirmed: 2, desired: 2 };

  assert.equal(
    await deliverSample(makeQueue(new Error('disk fail'), snap), async () => 'harbor-2-confirmed', VALID_FLAGS),
    'retry',
  );
  assert.equal(
    await deliverSample(makeQueue(snap, new Error('status fail')), async () => 'harbor-2-confirmed', VALID_FLAGS),
    'retry',
  );
  assert.equal(
    await deliverSample(
      makeQueue(snap, [snap, new Error('post status fail')]),
      async () => 'harbor-2-confirmed',
      VALID_FLAGS,
    ),
    'retry',
  );
  assert.equal(
    await deliverSample(
      makeQueue(snap, snap),
      async () => {
        throw new Error('telegram timeout');
      },
      VALID_FLAGS,
    ),
    'retry',
  );
});

test('re-sends current confirmed revision on repeated invocation for idempotent retry', async () => {
  const snap = { state: 'confirmed', confirmed: 3, desired: 3 };
  const queue = makeQueue(snap, snap);
  const sent = [];
  let attempt = 0;

  const send = async (payload) => {
    sent.push(payload);
    attempt += 1;
    if (attempt === 1) {
      throw new Error('lost reply');
    }
    return 'harbor-3-confirmed';
  };

  assert.equal(await deliverSample(queue, send, VALID_FLAGS), 'retry');
  assert.equal(await deliverSample(queue, send, VALID_FLAGS), 'confirmed');
  assert.equal(await deliverSample(queue, send, VALID_FLAGS), 'confirmed');
  assert.deepEqual(sent, [{ revision: 3 }, { revision: 3 }, { revision: 3 }]);
});
