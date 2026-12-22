// Opt-in readback of the closed synthetic sequence. No delivery, repair or chat send.
import {makeNotionAdapter} from './notion.mjs';
import {runOperator, validRevisionRequest} from './operator_transport.mjs';
import {inspectHandoff} from './vault_delivery.mjs';

function exact(obj, fields) {
  return obj && typeof obj === 'object' && Object.getPrototypeOf(obj) === Object.prototype &&
    Reflect.ownKeys(obj).length === fields.length &&
    fields.every(key => {
      const desc = Object.getOwnPropertyDescriptor(obj, key);
      return desc?.enumerable && Object.hasOwn(desc, 'value');
    });
}

export async function verifyHandoff(input, fetchImpl) {
  const blocked = {state: 'blocked'};
  try {
    if (!exact(input, ['approved', 'syntheticOnly', 'noChargeConfirmed', 'vault', 'directory',
                       'revision', 'notion', 'telegram']) ||
        !exact(input.notion, ['pageId', 'blockId', 'token']) ||
        !exact(input.telegram, ['appId', 'ownerId', 'token']) ||
        typeof fetchImpl !== 'function') return blocked;
    const {approved, syntheticOnly, noChargeConfirmed, vault, directory, revision, notion, telegram} = input;
    const {pageId, blockId} = notion;
    const {appId} = telegram;
    const operator = {...telegram, approved, syntheticOnly, noChargeConfirmed, operation: 'read-revision'};
    if (![1, 2, 3].includes(revision) || !validRevisionRequest(operator)) return blocked;
    // A copied Telegram credential must never be sent to the Notion endpoint.
    if (typeof notion.token !== 'string' || /^app[0-9]+:/.test(notion.token)) return blocked;
    const route = {approved, syntheticOnly, vault, directory, pageId, blockId, appId};
    const first = inspectHandoff(route);
    if (first.state !== 'recorded' || first.desired !== revision) return {state: 'local_mismatch'};

    function unchanged() {
      const now = inspectHandoff(route);
      return now.state === 'recorded' && now.desired === revision && now.attempt === first.attempt;
    }

    // No request may follow a detected change to the note, route or receipt.
    function checkedFetch(url, options) {
      if (!unchanged()) throw Error('Changed sample.');
      return fetchImpl(url, options);
    }

    const page = makeNotionAdapter({...notion, approved, syntheticOnly, fetchImpl: checkedFetch});
    const observed = await page.inspect();
    if (!unchanged()) return {state: 'local_mismatch'};
    if (observed.status === 'retry') return {state: 'notion_retry', retryAfter: observed.retryAfter};
    if (observed.status !== 'matched') return {state: 'notion_blocked'};
    if (observed.revision !== revision) return {state: 'notion_mismatch'};

    const result = await runOperator(operator, checkedFetch);
    if (!unchanged()) return {state: 'local_mismatch'};
    if (result === 'retry') return {state: 'telegram_retry'};
    if (result === 'blocked') return {state: 'telegram_blocked'};
    if (result !== 'revision-' + revision) return {state: 'telegram_mismatch'};
    return {state: 'matched', revision};
  } catch {
    return blocked;
  }
}
