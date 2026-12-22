// Explicit, read-only synthetic verification. No default mode or credentials in argv.
import {verifyHandoff} from './verify_handoff.mjs';

async function readInput() {
  if (process.stdin.isTTY || process.argv.length !== 3 || process.argv[2] !== '--verify-synthetic') throw Error();
  let size = 0;
  const chunks = [];
  for await (const chunk of process.stdin) {
    if ((size += chunk.length) > 16384) throw Error();
    chunks.push(chunk);
  }
  const raw = new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(chunks)).trim();
  const data = JSON.parse(raw);
  if (JSON.stringify(data) !== raw) throw Error();
  return data;
}

try {
  const outcome = await verifyHandoff(await readInput(), globalThis.fetch);
  if (outcome.state !== 'matched') process.exitCode = 1;
  console.log(JSON.stringify(outcome));
} catch {
  console.error('Synthetic verification stopped.');
  process.exitCode = 2;
}
