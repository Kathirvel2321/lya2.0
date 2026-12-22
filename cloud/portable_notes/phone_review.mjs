// Optional controller for the dedicated synthetic route. No watcher or automatic export.
import {randomUUID} from 'node:crypto';
import {renameSync, unlinkSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {runOperator} from './operator_transport.mjs';
import {inspectHandoff} from './vault_delivery.mjs';
import {renderObsidianNote, sampleRevision} from './tgcloud/lib/sample.js';

function current(route, base, attempt) {
  const row = inspectHandoff(route);
  return row.state === 'recorded' && row.desired === base && row.attempt === attempt;
}

function publishLocal(route, base, attempt, target) {
  const folder = join(route.vault, 'Projects');
  const file = join(folder, 'harbor.md');
  // The trusted controller must have exclusive use of this disposable vault.
  if (target === 3) {
    if (!current(route, base, attempt)) return false;
    unlinkSync(file);
    return true;
  }
  const staged = join(folder, '.harbor-' + randomUUID() + '.tmp');
  const content = renderObsidianNote(sampleRevision(2)).content;
  writeFileSync(staged, content, {flag: 'wx', mode: 0o600, flush: true});
  let moved = false;
  try {
    if (!current(route, base, attempt)) return false;
    renameSync(staged, file);
    moved = true;
    return true;
  } finally {
    if (!moved) unlinkSync(staged);
  }
}

// The review callback must obtain a distinct, explicit desktop decision.
// Only a later separately authorized delivery can update Notion or the published bot revision.
export async function reviewPhoneChange(route, operator, {fetchImpl, approve, beforeCommit} = {}) {
  try {
    route = Object.freeze({...route});
    operator = Object.freeze({...operator});
    if (typeof approve !== 'function' || typeof fetchImpl !== 'function' ||
        (beforeCommit !== undefined && typeof beforeCommit !== 'function') ||
        route.appId !== operator.appId) return 'blocked';
    const {state, desired: base, attempt} = inspectHandoff(route);
    if (state !== 'recorded' || ![1, 2].includes(base) || operator.operation !== 'review-' + base) {
      return 'blocked';
    }
    const choice = await runOperator(operator, fetchImpl);
    const target = choice === 'green-1' && base === 1 ? 2 : choice === 'remove-' + base ? 3 : 0;
    if (!target) return choice === 'retry' ? 'retry' : 'blocked';
    if (!current(route, base, attempt)) return 'blocked';
    const preview = Object.freeze({
      path: 'Projects/harbor.md', base, target, attempt,
      current: renderObsidianNote(sampleRevision(base)).content,
      replacement: target === 3 ? null : renderObsidianNote(sampleRevision(target)).content,
    });
    if (await approve(preview) !== true) return 'declined';
    if (!current(route, base, attempt)) return 'blocked';
    const recheck = await runOperator(operator, fetchImpl);
    if (recheck !== choice) return recheck === 'retry' ? 'retry' : 'blocked';
    // The desktop may have locked or cancelled while waiting on the provider.
    if (beforeCommit && (!current(route, base, attempt) || await beforeCommit(preview) !== true)) return 'blocked';
    return publishLocal(route, base, attempt, target) ? 'local_change' : 'blocked';
  } catch {
    return 'blocked';
  }
}
