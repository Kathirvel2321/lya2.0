import {createHash} from 'node:crypto';
import {openExport, readPairedStatus} from './export_queue.mjs';
import {makeNotionAdapter, notionDestination} from './notion.mjs';
import {makeTelegramSender} from './telegram_cli.mjs';
import {deliverSample} from './handoff.mjs';

function pairedDestination(notionId, appId, sourceId) {
  if (typeof appId !== 'string' || !/^app[1-9]\d{0,19}$/.test(appId)) throw Error('Invalid app.');
  const hash = createHash('sha256').update(notionId + '/' + appId);
  if (sourceId !== undefined) {
    if (typeof sourceId !== 'string' || !/^[0-9a-f]{64}$/.test(sourceId)) throw Error('Invalid source.');
    hash.update('/vault/' + sourceId);
  }
  return hash.digest('hex');
}

export function recordedStatus(directory, pageId, blockId, appId, sourceId) {
  const destination = pairedDestination(notionDestination(pageId, blockId), appId, sourceId);
  return readPairedStatus(directory, destination);
}

// Opt-in library entry point. No automatic queue, credentials, vault or network.
export function openSampleSync({
  directory, create = false, notion, telegram, approved, syntheticOnly, sourceId,
}, {fetchImpl, run, clock} = {}) {
  const flags = Object.freeze({approved, syntheticOnly});
  const {pageId, blockId, token} = notion;
  const {appId, token: cliToken} = telegram;
  const remote = makeNotionAdapter({pageId, blockId, token, fetchImpl, ...flags});
  const send = makeTelegramSender({appId, token: cliToken, ...flags}, run);
  // Never replay an approved export against another bot or another page.
  const destination = pairedDestination(remote.destination, appId, sourceId);
  const adapter = {...remote, destination, recheckConfirmed: true, paired: true};
  const queue = openExport({directory, create, clock, adapter, ...flags});
  async function trackedSend({revision}) {
    const attempt = queue.beginReceipt(revision);
    const prefix = 'harbor-' + revision + '-';
    if (!attempt) return prefix + 'retry';
    let reply;
    try {
      reply = await send({revision});
    } catch {
      reply = prefix + 'retry';
    }
    const state = ['confirmed', 'retry', 'blocked', 'superseded'].find(s => reply === prefix + s);
    if (!queue.finishReceipt(revision, attempt, state ?? 'blocked')) return prefix + 'retry';
    return reply;
  }
  return Object.freeze({
    stage: queue.stage,
    notionStatus: queue.status,
    resume: queue.resume,
    close: queue.close,
    sync: () => deliverSample(queue, trackedSend, flags),
  });
}
