const REVISION_KEY = 'notes:harbor:revision';
const VALID_REVISIONS = new Set([0, 1, 2, 3]);
const VALID_TARGETS = new Set([1, 2, 3]);

function isValidRevision(value) {
  return typeof value === 'number' && !Object.is(value, -0) && VALID_REVISIONS.has(value);
}

function resolveState(revision, target) {
  if (revision === null) {
    return 'blocked';
  }
  if (revision === target) {
    return 'confirmed';
  }
  if (revision > target) {
    return 'superseded';
  }
  return 'retry';
}

export async function readRevision(kv) {
  if (!kv || typeof kv.get !== 'function') {
    return null;
  }
  try {
    const value = await kv.get(REVISION_KEY, { consistent: true });
    return isValidRevision(value) ? value : null;
  } catch {
    return null;
  }
}

export async function advanceRevision(kv, target, options) {
  if (
    !kv ||
    typeof kv.get !== 'function' ||
    typeof kv.compareAndSwap !== 'function' ||
    !options ||
    typeof options !== 'object' ||
    options.approved !== true ||
    options.syntheticOnly !== true ||
    typeof target !== 'number' ||
    !VALID_TARGETS.has(target)
  ) {
    return 'blocked';
  }

  const current = await readRevision(kv);
  if (current === null) {
    return 'blocked';
  }
  if (current === target) {
    return 'confirmed';
  }
  if (current > target) {
    return 'superseded';
  }

  // A reply can be lost after commit. Also verify successful replies in case
  // a newer correction or removal landed before the first writer returned.
  try {
    await kv.compareAndSwap(REVISION_KEY, current, target);
  } catch {
    // Only a consistent read can decide the result.
  }
  const readback = await readRevision(kv);
  return resolveState(readback, target);
}
