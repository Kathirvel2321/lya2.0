// Opt-in controller for a dedicated synthetic bot. Never echo input or provider errors.
import {runOperator} from './operator_transport.mjs';

async function readInput() {
  if (process.stdin.isTTY) throw Error();
  let size = 0;
  const chunks = [];
  for await (const chunk of process.stdin) {
    size += chunk.length;
    if (size > 16384) throw Error();
    chunks.push(chunk);
  }
  const raw = new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(chunks)).trim();
  const input = JSON.parse(raw);
  // Require compact JSON. Duplicate fields cannot silently change an approval.
  if (JSON.stringify(input) !== raw) throw Error();
  return input;
}

async function main(args) {
  const successful = new Map([
    ['inspect', ['empty', 'partial', 'prepared', 'enabled', 'revoked']],
    ['prepare', ['prepared']], ['enable', ['enabled']], ['revoke', ['revoked']],
  ]);
  if (args.length !== 2 || args[0] !== '--synthetic-operator' || !successful.has(args[1])) throw Error();
  const input = await readInput();
  if (input.operation !== args[1]) throw Error();
  const state = await runOperator(input, globalThis.fetch);
  if (!successful.get(args[1]).includes(state)) process.exitCode = 1;
  console.log(JSON.stringify({state}));
}

try {
  await main(process.argv.slice(2));
} catch {
  console.error('Synthetic operator stopped.');
  process.exitCode = 2;
}
