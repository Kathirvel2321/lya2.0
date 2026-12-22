const EXPECTED_KEYS = ['operation', 'ownerId', 'approved', 'syntheticOnly'];

function readOwnerId(input) {
  if (typeof input !== 'object' || input === null) return null;
  const proto = Object.getPrototypeOf(input);
  if (proto !== Object.prototype && proto !== null) return null;
  if (Reflect.ownKeys(input).length !== EXPECTED_KEYS.length) return null;

  const record = {};
  for (const key of EXPECTED_KEYS) {
    const desc = Object.getOwnPropertyDescriptor(input, key);
    if (!desc || !desc.enumerable || !Object.hasOwn(desc, 'value')) return null;
    record[key] = desc.value;
  }

  if (record.operation !== 'read-revision') return null;
  if (!Number.isSafeInteger(record.ownerId) || record.ownerId <= 0) return null;
  if (record.approved !== true || record.syntheticOnly !== true) return null;
  return record.ownerId;
}

export async function inspect(input, kv) {
  const ownerId = readOwnerId(input);
  if (ownerId === null || typeof kv?.get !== 'function') return 'blocked';

  try {
    const read = (name) => kv.get(name, { consistent: true });
    if ((await read('owner_id')) !== ownerId) return 'blocked';
    if ((await read('notes:harbor:enabled')) !== true) return 'blocked';

    const revision = await read('notes:harbor:revision');
    if (!Number.isInteger(revision) || Object.is(revision, -0)) return 'blocked';
    if (revision < 0 || revision > 3) return 'blocked';

    if ((await read('owner_id')) !== ownerId) return 'blocked';
    if ((await read('notes:harbor:enabled')) !== true) return 'blocked';
    return `revision-${revision}`;
  } catch {
    return 'retry';
  }
}
