// Synthetic bot operator only. The CLI command would echo the owner's number.
import {operatorSource, reviewSources, revisionSources} from './stage_bot.mjs';

const ALLOWED_STATES = {
  'read-revision': new Set(['revision-0', 'revision-1', 'revision-2', 'revision-3', 'blocked', 'retry']),
  inspect: new Set(['empty', 'partial', 'prepared', 'enabled', 'revoked', 'blocked', 'retry']),
  prepare: new Set(['empty', 'partial', 'prepared', 'blocked', 'retry']),
  enable: new Set(['enabled', 'blocked', 'retry']),
  revoke: new Set(['revoked', 'blocked', 'retry']),
  'review-1': new Set(['green-1', 'remove-1', 'blocked', 'retry']),
  'review-2': new Set(['remove-2', 'blocked', 'retry']),
};

const EXPECTED_KEYS = [
  'operation',
  'approved',
  'syntheticOnly',
  'noChargeConfirmed',
  'appId',
  'token',
  'ownerId',
];

const APP_ID_RE = /^app[1-9][0-9]{0,19}$/;
const TOKEN_SECRET_RE = /^[A-Za-z0-9_-]{1,4096}$/;
const OWNER_ID_RE = /^[1-9][0-9]{0,15}$/;
const MAX_RESPONSE_BYTES = 16 * 1024;
const REQUEST_TIMEOUT_MS = 10_000;
const MODULE_NAME = 'tasks/controlSample';

function validateInput(input) {
  if (input === null || typeof input !== 'object' || Array.isArray(input)) {
    return null;
  }
  const proto = Object.getPrototypeOf(input);
  if (proto !== Object.prototype && proto !== null) {
    return null;
  }
  if (Reflect.ownKeys(input).length !== EXPECTED_KEYS.length) {
    return null;
  }
  for (const key of EXPECTED_KEYS) {
    const desc = Object.getOwnPropertyDescriptor(input, key);
    if (!desc || !desc.enumerable || !('value' in desc)) {
      return null;
    }
  }

  const { operation, approved, syntheticOnly, noChargeConfirmed, appId, token, ownerId } = input;
  if (typeof operation !== 'string' || !Object.hasOwn(ALLOWED_STATES, operation)) {
    return null;
  }
  if (approved !== true || syntheticOnly !== true || noChargeConfirmed !== true) {
    return null;
  }
  if (typeof appId !== 'string' || !APP_ID_RE.test(appId)) {
    return null;
  }
  if (typeof token !== 'string' || !token.startsWith(`${appId}:`)) {
    return null;
  }
  if (!TOKEN_SECRET_RE.test(token.slice(appId.length + 1))) {
    return null;
  }
  if (typeof ownerId !== 'string' || !OWNER_ID_RE.test(ownerId)) {
    return null;
  }
  const ownerNum = Number(ownerId);
  if (!Number.isSafeInteger(ownerNum) || ownerNum <= 0 || String(ownerNum) !== ownerId) {
    return null;
  }
  return { operation, appId, token, ownerNum };
}

async function receipt(response, operation, signal) {
  if (response.redirected || response.status !== 200 ||
      Number(response.headers?.get('content-length')) > MAX_RESPONSE_BYTES) {
    await response.body?.cancel().catch(() => {});
    if (!response.redirected && (response.status === 429 || response.status >= 500)) return 'retry';
    return 'blocked';
  }
  if (!response.body) return 'blocked';
  const chunks = [];
  let total = 0;
  for await (const chunk of response.body) {
    if (!(chunk instanceof Uint8Array) || (total += chunk.byteLength) > MAX_RESPONSE_BYTES) {
      return 'blocked';  // Leaving the async iterator cancels an unfinished stream.
    }
    chunks.push(chunk);
  }
  if (signal.aborted) return 'retry';
  try {
    const text = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(Buffer.concat(chunks));
    const data = JSON.parse(text);
    const state = data?.result?.result;
    if (data?.ok === true && ALLOWED_STATES[operation].has(state)) return state;
  } catch {
    // A malformed receipt must never be treated as a successful change.
  }
  return 'blocked';
}

export function validRevisionRequest(input) {
  return validateInput(input)?.operation === 'read-revision';
}

export async function runOperator(input, fetchImpl) {
  let parsed, moduleName, sources;
  try {
    parsed = validateInput(input);
    if (!parsed || typeof fetchImpl !== 'function') return 'blocked';
    const review = parsed.operation === 'review-1' || parsed.operation === 'review-2';
    if (parsed.operation === 'read-revision') {
      moduleName = 'tasks/readRevision';
      sources = await revisionSources();
    } else {
      moduleName = review ? 'tasks/reviewProposal' : MODULE_NAME;
      sources = review ? await reviewSources() : {[MODULE_NAME]: await operatorSource()};
    }
  } catch {
    return 'blocked';
  }

  const controller = new AbortController();
  const timer = setTimeout(() => {
    controller.abort(new DOMException('Request timeout', 'TimeoutError'));
  }, REQUEST_TIMEOUT_MS);

  try {
    const response = await fetchImpl(
      `https://cloud.telegram.org/${parsed.appId}/manage/run`,
      {
        method: 'POST',
        redirect: 'error',
        signal: controller.signal,
        headers: {
          Authorization: `Bearer ${parsed.token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          module: moduleName,
          sources,
          args: {
            operation: parsed.operation,
            ownerId: parsed.ownerNum,
            approved: true,
            syntheticOnly: true,
          },
          ctx: {},
        }),
      },
    );

    return await receipt(response, parsed.operation, controller.signal);
  } catch {
    // Errors and provider logs can contain identifiers. Never forward them.
    return 'retry';
  } finally {
    clearTimeout(timer);
  }
}
