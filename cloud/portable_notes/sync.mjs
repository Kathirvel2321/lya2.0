import {createHash} from 'node:crypto';
import {openExport} from './export_queue.mjs';
import {makeNotionAdapter} from './notion.mjs';
import {makeTelegramSender} from './telegram_cli.mjs';
import {deliverSample} from './handoff.mjs';

// Opt-in library entry point. No automatic queue, credentials, vault or network.
export function openSampleSync({
  directory, create = false, notion, telegram, approved, syntheticOnly,
}, {fetchImpl, run, clock} = {}) {
  const flags = Object.freeze({approved, syntheticOnly});
  const {pageId, blockId, token} = notion;
  const {appId, token: cliToken} = telegram;
  const remote = makeNotionAdapter({pageId, blockId, token, fetchImpl, ...flags});
  const send = makeTelegramSender({appId, token: cliToken, ...flags}, run);
  // Never replay an approved export against another bot or another page.
  const destination = createHash('sha256').update(remote.destination + '/' + appId).digest('hex');
  const adapter = {...remote, destination, recheckConfirmed: true};
  const queue = openExport({directory, create, clock, adapter, ...flags});
  return Object.freeze({
    stage: queue.stage,
    notionStatus: queue.status,
    resume: queue.resume,
    close: queue.close,
    sync: () => deliverSample(queue, send, flags),
  });
}
