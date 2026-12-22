// Operator task for a dedicated synthetic bot. Never import it in a handler.
// No reset or rebind. Revocation is final for this sample.
import { kv } from 'sdk';

const OWNER_KEY = 'owner_id';
const REV_KEY = 'notes:harbor:revision';
const ENABLED_KEY = 'notes:harbor:enabled';
const OPS = new Set(['inspect', 'prepare', 'enable', 'revoke']);
const REQ_KEYS = ['operation', 'ownerId', 'approved', 'syntheticOnly'];

function parseInput(input) {
  if (!input || typeof input !== 'object') return null;
  const proto = Object.getPrototypeOf(input);
  if (proto !== Object.prototype && proto !== null) return null;
  if (Reflect.ownKeys(input).length !== 4) return null;
  const out = {};
  for (const k of REQ_KEYS) {
    const d = Object.getOwnPropertyDescriptor(input, k);
    if (!d || !d.enumerable || !('value' in d)) return null;
    out[k] = d.value;
  }
  if (out.approved !== true || out.syntheticOnly !== true) return null;
  if (!Number.isSafeInteger(out.ownerId) || out.ownerId <= 0) return null;
  if (typeof out.operation !== 'string' || !OPS.has(out.operation)) return null;
  return out;
}

const isOwner = (v) => Number.isSafeInteger(v) && v > 0;
const isRev = (v) => Number.isInteger(v) && !Object.is(v, -0) && v >= 0 && v <= 3;
const isSwitch = (v) => v === null || v === 'prepared' || v === true || v === 'revoked';

function classify(s, ownerId) {
  const { owner, rev, enabled } = s;
  if (owner === null && rev === null && enabled === null) return 'empty';
  if (!isOwner(owner) || owner !== ownerId || !isSwitch(enabled)) return 'blocked';
  if (enabled === 'revoked') return 'revoked';
  if (rev !== null && !isRev(rev)) return 'blocked';
  if (enabled !== true && rev !== null && rev !== 0) return 'blocked';
  if (enabled === null) return 'partial';
  if (rev === null) return 'blocked';
  return enabled === 'prepared' ? 'prepared' : 'enabled';
}

async function readState() {
  try {
    return {
      ok: true,
      owner: await kv.get(OWNER_KEY, { consistent: true }),
      rev: await kv.get(REV_KEY, { consistent: true }),
      enabled: await kv.get(ENABLED_KEY, { consistent: true }),
    };
  } catch {
    return { ok: false };
  }
}

async function safeWrite(fn) {
  // A write may commit even when its response is lost.
  try { await fn(); } catch { /* use consistent readback */ }
  return readState();
}

export default async function controlSample(input) {
  const req = parseInput(input);
  if (!req) return 'blocked';
  const { operation: op, ownerId } = req;
  let s = await readState();
  if (!s.ok) return 'retry';
  let state = classify(s, ownerId);
  if (op === 'inspect') return state;

  if (op === 'revoke') {
    // Only two concurrent transitions can overtake us (absent -> prepared -> true).
    // Retry a forward race only, never repeatedly write to an unchanged switch.
    for (let attempt = 0; attempt < 3; attempt++) {
      if (s.owner !== ownerId || !isSwitch(s.enabled)) return 'blocked';
      if (s.enabled === 'revoked') return 'revoked';
      const before = s.enabled;
      s = before === null
        ? await safeWrite(() => kv.add(ENABLED_KEY, 'revoked'))
        : await safeWrite(() => kv.compareAndSwap(ENABLED_KEY, before, 'revoked'));
      if (!s.ok || before === s.enabled) return 'retry';
      if (s.owner !== ownerId) return 'blocked';
      if (s.enabled === 'revoked') return 'revoked';
      if (before === true || (before === 'prepared' && s.enabled !== true)) return 'blocked';
    }
    return 'retry';
  }

  if (op === 'enable') {
    if (state === 'enabled') return 'enabled';
    if (state !== 'prepared' || s.rev !== 0) return 'blocked';
    s = await safeWrite(() => kv.compareAndSwap(ENABLED_KEY, 'prepared', true));
    if (!s.ok) return 'retry';
    state = classify(s, ownerId);
    return state === 'prepared' ? 'retry' : state === 'enabled' ? state : 'blocked';
  }

  if (state === 'empty') {
    s = await safeWrite(() => kv.add(OWNER_KEY, ownerId));
    if (!s.ok) return 'retry';
    state = classify(s, ownerId);
  }
  if (state === 'partial' && s.rev === null) {
    s = await safeWrite(() => kv.add(REV_KEY, 0));
    if (!s.ok) return 'retry';
    state = classify(s, ownerId);
  }
  if (state === 'partial' && s.rev === 0) {
    s = await safeWrite(() => kv.add(ENABLED_KEY, 'prepared'));
    if (!s.ok) return 'retry';
    state = classify(s, ownerId);
  }
  if (state === 'prepared' && s.rev === 0) return 'prepared';
  if (state === 'partial' && (s.rev === null || s.rev === 0)) return 'partial';
  return state === 'empty' ? 'empty' : 'blocked';
}
