import test from 'node:test';
import assert from 'node:assert/strict';
import { runOperator } from './operator_transport.mjs';

import {operatorSource} from './stage_bot.mjs';

function makeInput(overrides = {}) {
  return {
    operation: 'inspect',
    approved: true,
    syntheticOnly: true,
    noChargeConfirmed: true,
    appId: 'app123456789',
    token: 'app123456789:synthetic_test_token-01',
    ownerId: '420001',
    ...overrides,
  };
}

function makeJsonResponse(payload, status = 200, redirected = false) {
  const bytes = new TextEncoder().encode(JSON.stringify(payload));
  return {
    status,
    redirected,
    body: new ReadableStream({
      start(controller) {
        controller.enqueue(bytes);
        controller.close();
      },
    }),
  };
}

test('sends single POST with exact URL, headers, redirect error, AbortSignal, and JSON body', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    return makeJsonResponse({ ok: true, result: { result: 'prepared' } });
  };

  const state = await runOperator(makeInput({ operation: 'prepare' }), fetchImpl);
  assert.equal(state, 'prepared');
  assert.equal(calls.length, 1);

  const { url, init } = calls[0];
  assert.equal(url, 'https://cloud.telegram.org/app123456789/manage/run');
  assert.equal(init.method, 'POST');
  assert.equal(init.redirect, 'error');
  assert.ok(init.signal instanceof AbortSignal);
  assert.equal(init.signal.aborted, false);
  assert.deepEqual(init.headers, {
    Authorization: 'Bearer app123456789:synthetic_test_token-01',
    'Content-Type': 'application/json',
  });
  assert.deepEqual(JSON.parse(init.body), {
    module: 'tasks/controlSample',
    sources: {
      'tasks/controlSample': await operatorSource(),
    },
    args: {
      operation: 'prepare',
      ownerId: 420001,
      approved: true,
      syntheticOnly: true,
    },
    ctx: {},
  });
});

test('enforces operation-specific allowed result states', async () => {
  const cases = [
    ['inspect', 'empty', 'empty'],
    ['inspect', 'partial', 'partial'],
    ['inspect', 'prepared', 'prepared'],
    ['inspect', 'enabled', 'enabled'],
    ['inspect', 'revoked', 'revoked'],
    ['inspect', 'blocked', 'blocked'],
    ['inspect', 'retry', 'retry'],
    ['prepare', 'empty', 'empty'],
    ['prepare', 'partial', 'partial'],
    ['prepare', 'prepared', 'prepared'],
    ['prepare', 'blocked', 'blocked'],
    ['prepare', 'retry', 'retry'],
    ['prepare', 'enabled', 'blocked'],
    ['prepare', 'revoked', 'blocked'],
    ['enable', 'enabled', 'enabled'],
    ['enable', 'blocked', 'blocked'],
    ['enable', 'retry', 'retry'],
    ['enable', 'empty', 'blocked'],
    ['enable', 'partial', 'blocked'],
    ['enable', 'prepared', 'blocked'],
    ['enable', 'revoked', 'blocked'],
    ['revoke', 'revoked', 'revoked'],
    ['revoke', 'blocked', 'blocked'],
    ['revoke', 'retry', 'retry'],
    ['revoke', 'empty', 'blocked'],
    ['revoke', 'partial', 'blocked'],
    ['revoke', 'prepared', 'blocked'],
    ['revoke', 'enabled', 'blocked'],
    ['inspect', 'unknown', 'blocked'],
  ];

  for (const [operation, serverState, expected] of cases) {
    const fetchImpl = async () => makeJsonResponse({ ok: true, result: { result: serverState } });
    const actual = await runOperator(makeInput({ operation }), fetchImpl);
    assert.equal(actual, expected, `${operation} -> ${serverState}`);
  }
});

test('rejects invalid input and missing fetchImpl before fetch with blocked', async () => {
  let fetchCount = 0;
  const fetchImpl = async () => {
    fetchCount += 1;
    return makeJsonResponse({ ok: true, result: { result: 'prepared' } });
  };

  const invalidInputs = [
    null,
    undefined,
    'invalid',
    [],
    new Date(),
    (() => {
      const x = makeInput();
      delete x.noChargeConfirmed;
      return x;
    })(),
    makeInput({ extra: true }),
    (() => {
      const x = makeInput();
      x[Symbol('extra')] = 1;
      return x;
    })(),
    (() => {
      const x = makeInput();
      Object.defineProperty(x, 'hidden', { value: 1, enumerable: false });
      return x;
    })(),
    (() => {
      const x = makeInput();
      Object.defineProperty(x, 'operation', {
        enumerable: true,
        get() {
          throw new Error('getter must not run');
        },
      });
      return x;
    })(),
    makeInput({ operation: 'delete' }),
    makeInput({ operation: 'toString' }),
    makeInput({ approved: false }),
    makeInput({ syntheticOnly: false }),
    makeInput({ noChargeConfirmed: false }),
    makeInput({ appId: 'app', token: 'app:abc' }),
    makeInput({ appId: 'app0', token: 'app0:abc' }),
    makeInput({ appId: 'app01', token: 'app01:abc' }),
    makeInput({ appId: 'APP1', token: 'APP1:abc' }),
    makeInput({ appId: `app${'1'.repeat(21)}`, token: `app${'1'.repeat(21)}:abc` }),
    makeInput({ appId: 'app12', token: 'app1:abc' }),
    makeInput({ appId: 'app123456789', token: 'app123456789:' }),
    makeInput({ appId: 'app123456789', token: 'app123456789:bad token' }),
    makeInput({ appId: 'app123456789', token: `app123456789:${'a'.repeat(4097)}` }),
    makeInput({ ownerId: 420001 }),
    makeInput({ ownerId: '0' }),
    makeInput({ ownerId: '01' }),
    makeInput({ ownerId: '-1' }),
    makeInput({ ownerId: '+1' }),
    makeInput({ ownerId: ' 1' }),
    makeInput({ ownerId: '1.0' }),
    makeInput({ ownerId: '9007199254740992' }),
  ];

  for (const bad of invalidInputs) {
    assert.equal(await runOperator(bad, fetchImpl), 'blocked');
  }

  assert.equal(await runOperator(makeInput(), undefined), 'blocked');
  assert.equal(await runOperator(makeInput(), null), 'blocked');
  assert.equal(fetchCount, 0);
});

test('accepts boundary appId, token, and MAX_SAFE_INTEGER ownerId', async () => {
  const maxAppId = `app9${'0'.repeat(19)}`;
  const maxToken = `${maxAppId}:${'A_z-0'.repeat(819)}x`;
  assert.equal(maxToken.length, maxAppId.length + 1 + 4096);

  let capturedBody;
  const fetchImpl = async (_url, init) => {
    capturedBody = JSON.parse(init.body);
    return makeJsonResponse({ ok: true, result: { result: 'enabled' } });
  };

  const state = await runOperator(
    makeInput({
      operation: 'enable',
      appId: maxAppId,
      token: maxToken,
      ownerId: '9007199254740991',
    }),
    fetchImpl,
  );

  assert.equal(state, 'enabled');
  assert.equal(capturedBody.args.ownerId, 9007199254740991);
});

test('maps HTTP statuses, redirects, and transport errors without retrying', async () => {
  for (const [status, redirected, expected] of [
    [200, true, 'blocked'],
    [302, false, 'blocked'],
    [400, false, 'blocked'],
    [401, false, 'blocked'],
    [403, false, 'blocked'],
    [404, false, 'blocked'],
    [429, false, 'retry'],
    [500, false, 'retry'],
    [502, false, 'retry'],
    [503, false, 'retry'],
  ]) {
    let calls = 0;
    const fetchImpl = async () => {
      calls += 1;
      return makeJsonResponse({ ok: true, result: { result: 'prepared' } }, status, redirected);
    };
    const res = await runOperator(makeInput(), fetchImpl);
    assert.equal(res, expected, `status=${status} redirected=${redirected}`);
    assert.equal(calls, 1);
  }

  let throwCalls = 0;
  assert.equal(
    await runOperator(makeInput(), async () => {
      throwCalls += 1;
      throw new TypeError('network down');
    }),
    'retry',
  );
  assert.equal(throwCalls, 1);

  assert.equal(
    await runOperator(makeInput(), () => {
      throw new Error('sync throw');
    }),
    'retry',
  );
});

test('aborts request after 10s timeout via AbortSignal and returns retry', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  try {
    let startedResolve;
    const started = new Promise((resolve) => {
      startedResolve = resolve;
    });

    const fetchImpl = (_url, init) => new Promise((_resolve, reject) => {
      init.signal.addEventListener('abort', () => reject(init.signal.reason), { once: true });
      startedResolve();
    });

    const pending = runOperator(makeInput(), fetchImpl);
    await started;
    t.mock.timers.tick(10_000);
    assert.equal(await pending, 'retry');
  } finally {
    t.mock.timers.reset();
  }
});

test('bounds stream <=16 KiB before parsing and enforces strict UTF-8 JSON receipt', async () => {
  const prefix = '{"ok":true,"result":{"result":"prepared"},"pad":"';
  const suffix = '"}';
  const exactBytes = new TextEncoder().encode(
    prefix + 'a'.repeat(16384 - prefix.length - suffix.length) + suffix,
  );
  assert.equal(exactBytes.byteLength, 16384);

  const exactFetch = async () => ({
    status: 200,
    redirected: false,
    body: new ReadableStream({
      start(controller) {
        controller.enqueue(exactBytes.subarray(0, 8192));
        controller.enqueue(exactBytes.subarray(8192));
        controller.close();
      },
    }),
  });
  assert.equal(await runOperator(makeInput({ operation: 'prepare' }), exactFetch), 'prepared');

  let cancelled = false;
  const oversizedFetch = async () => ({
    status: 200,
    redirected: false,
    body: new ReadableStream({
      start(controller) {
        controller.enqueue(new Uint8Array(8192).fill(0x7b));
        controller.enqueue(new Uint8Array(8193).fill(0x7d));
        // Leave the oversized stream open to observe cancellation.
      },
      cancel() {
        cancelled = true;
      },
    }),
  });
  assert.equal(await runOperator(makeInput(), oversizedFetch), 'blocked');
  assert.equal(cancelled, true);

  const badPayloads = [
    new Uint8Array([0x7b, 0xff, 0x7d]),
    new Uint8Array([0xef, 0xbb, 0xbf, 0x7b, 0x22, 0x6f, 0x6b, 0x22, 0x3a, 0x74, 0x72, 0x75, 0x65, 0x7d]),
    new TextEncoder().encode('{not json'),
    new TextEncoder().encode(JSON.stringify({ ok: false, result: { result: 'prepared' } })),
    new TextEncoder().encode(JSON.stringify({ ok: true, result: 'prepared' })),
    new TextEncoder().encode(JSON.stringify({ ok: true, result: { result: 123 } })),
  ];

  for (const bytes of badPayloads) {
    const fetchImpl = async () => ({
      status: 200,
      redirected: false,
      body: new ReadableStream({
        start(controller) {
          controller.enqueue(bytes);
          controller.close();
        },
      }),
    });
    assert.equal(await runOperator(makeInput(), fetchImpl), 'blocked');
  }

  const streamErrorFetch = async () => ({
    status: 200,
    redirected: false,
    body: new ReadableStream({
      pull() {
        throw new Error('stream reset');
      },
    }),
  });
  assert.equal(await runOperator(makeInput(), streamErrorFetch), 'retry');
});

test('uncertain activation and revocation reconcile through inspection without replaying writes', async () => {
  const {control, values, ask, task, sent} = await import('./offline_bot.mjs');
  values.clear();
  sent.length = 0;
  const calls = [];
  async function manage(operation, drop = false, ownerId = '41') {
    return runOperator(makeInput({operation, ownerId}), async (_url, init) => {
      const {args} = JSON.parse(init.body);
      calls.push(args.operation);
      const result = await control(args);
      if (drop) throw Error('Simulated response loss after operation');
      return Response.json({ok: true, result: {result}});
    });
  }
  assert.equal(await manage('prepare'), 'prepared');
  assert.equal(await manage('enable', true), 'retry');
  assert.equal(await manage('inspect'), 'enabled');
  assert.equal(await manage('inspect', false, '72'), 'blocked');
  assert.equal(await task({revision: 1}), 'harbor-1-confirmed');
  await ask(41);
  assert.equal(sent.length, 1);
  assert.equal(await manage('revoke', true), 'retry');
  assert.equal(await manage('inspect'), 'revoked');
  await ask(41);
  assert.equal(sent.length, 1);
  assert.equal(await task({revision: 2}), 'harbor-2-blocked');
  assert.deepEqual(calls, ['prepare', 'enable', 'inspect', 'inspect', 'revoke', 'inspect']);
});
