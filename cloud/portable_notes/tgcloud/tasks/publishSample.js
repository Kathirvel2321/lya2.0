import { kv } from 'sdk';
import { advanceRevision } from '../lib/revisions.js';

const HARBOR_ENABLED_KEY = 'notes:harbor:enabled';
const OWNER_ID_KEY = 'owner_id';
// This is an operator task. No message handler schedules it.
export default async function publishSample(input) {
  if (!input || typeof input !== 'object' || Array.isArray(input) ||
      Reflect.ownKeys(input).length !== 1) return 'blocked';
  const revision = Object.getOwnPropertyDescriptor(input, 'revision')?.value;
  if (![1, 2, 3].includes(revision)) return 'blocked';
  const receipt = status => 'harbor-' + revision + '-' + status;
  try {
    if (await kv.get(HARBOR_ENABLED_KEY, {consistent: true}) !== true) return receipt('blocked');
    const ownerId = await kv.get(OWNER_ID_KEY, {consistent: true});
    if (!Number.isSafeInteger(ownerId) || ownerId <= 0) return receipt('blocked');
    return receipt(await advanceRevision(kv, revision, {
      approved: true,
      syntheticOnly: true,
    }));
  } catch {
    return receipt('retry');
  }
}
