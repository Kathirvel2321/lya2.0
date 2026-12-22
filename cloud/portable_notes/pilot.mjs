// Default invocation is an offline rehearsal. Only the explicit operator mode
// uses credentialed providers. Never take settings, notes or tokens in argv.
import {deliverFromVault, inspectHandoff} from './vault_delivery.mjs';
import {makeNotionAdapter} from './notion.mjs';

async function readRequest() {
  if (process.stdin.isTTY) throw Error();
  const parts = [];
  let size = 0;
  for await (const part of process.stdin) {
    size += part.length;
    if (size > 16384) throw Error();
    parts.push(part);
  }
  return JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(parts)));
}

async function main(args) {
  if (!args.length) {
    const {rehearse} = await import('./rehearse.mjs');
    return rehearse();
  }
  if (args.length !== 1 || !['--inspect-synthetic', '--deliver-synthetic', '--status-synthetic'].includes(args[0])) throw Error();
  const input = await readRequest();
  if (args[0] === '--status-synthetic') {
    const result = inspectHandoff(input);
    if (result.state !== 'recorded') process.exitCode = 1;
    return {mode: 'local-handoff-status', ...result};
  }
  if (args[0] === '--inspect-synthetic') {
    if (Object.keys(input).sort().join(',') !== 'approved,notion,syntheticOnly' ||
        Object.keys(input.notion).sort().join(',') !== 'blockId,pageId,token') throw Error();
    const {pageId, blockId, token} = input.notion;
    const adapter = makeNotionAdapter({pageId, blockId, token, approved: input.approved,
      syntheticOnly: input.syntheticOnly, fetchImpl: globalThis.fetch});
    const outcome = await adapter.inspect();
    if (outcome.status !== 'matched') process.exitCode = 1;
    return {mode: 'synthetic-inspection', ...outcome};
  }
  const result = await deliverFromVault(input, {fetchImpl: globalThis.fetch});
  if (result.state !== 'confirmed') process.exitCode = 1;
  return {mode: 'synthetic-delivery', ...result};
}

try {
  console.log(JSON.stringify(await main(process.argv.slice(2)), null, 2));
} catch {
  // Error details can include raw credentials, vault paths and provider responses.
  console.error('Pilot stopped. Check the mode, sample, destination and approvals.');
  process.exitCode = 2;
}
