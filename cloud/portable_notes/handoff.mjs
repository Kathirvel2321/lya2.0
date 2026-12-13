const ALLOWED_STATES = new Set([
  'confirmed',
  'blocked',
  'retry',
  'superseded',
  'waiting',
  'busy',
  'pending',
  'empty',
]);

function isValidRevision(value) {
  return value === 1 || value === 2 || value === 3;
}

function classifySnapshot(snapshot) {
  if (!snapshot || typeof snapshot !== 'object' || typeof snapshot.then === 'function') {
    return { ready: false, state: 'blocked' };
  }

  const { state, confirmed, desired } = snapshot;

  if (state === 'confirmed') {
    if (!isValidRevision(confirmed)) {
      return { ready: false, state: 'blocked' };
    }
    if (desired !== confirmed) {
      return { ready: false, state: 'pending' };
    }
    return { ready: true, state: 'confirmed', revision: confirmed };
  }

  if (ALLOWED_STATES.has(state)) {
    return { ready: false, state };
  }

  return { ready: false, state: 'blocked' };
}

export async function deliverSample(queue, send, options = {}) {
  if (
    !options ||
    typeof options !== 'object' ||
    options.approved !== true ||
    options.syntheticOnly !== true
  ) {
    return 'blocked';
  }

  if (
    !queue ||
    typeof queue.deliver !== 'function' ||
    typeof queue.status !== 'function' ||
    typeof send !== 'function'
  ) {
    return 'blocked';
  }

  try {
    const delivered = classifySnapshot(await queue.deliver());
    if (!delivered.ready) return delivered.state;
    const revision = delivered.revision;
    const check = () => {
      const fresh = classifySnapshot(queue.status());
      if (!fresh.ready) return fresh.state;
      if (fresh.revision !== revision) return fresh.revision > revision ? 'superseded' : 'retry';
      return 'confirmed';
    };
    const before = check();
    if (before !== 'confirmed') return before;
    let reply;
    try {
      reply = await send({revision});
    } catch {
      reply = 'harbor-' + revision + '-retry';
    }
    const after = check();
    if (after !== 'confirmed') return after;
    for (const suffix of ['confirmed', 'retry', 'blocked', 'superseded']) {
      if (reply === 'harbor-' + revision + '-' + suffix) return suffix;
    }
    return 'blocked';
  } catch {
    return 'retry';
  }
}
