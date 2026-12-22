// Private subprocess protocol for desktop_review.py. Only a trusted parent may launch this.
// No provider data, opaque credentials or paths are returned to the parent.
import {randomBytes} from 'node:crypto';
import {reviewPhoneChange} from './phone_review.mjs';

const stream = process.stdin[Symbol.asyncIterator]();

async function receive(limit) {
  const parts = [];
  let size = 0;
  for (;;) {
    const {done, value} = await stream.next();
    if (done || (size += value.length) > limit) throw Error();
    const lf = value.indexOf(10);
    parts.push(value);
    if (lf < 0) continue;
    if (lf !== value.length - 1) throw Error();
    const raw = new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(parts).subarray(0, -1));
    const data = JSON.parse(raw);
    if (JSON.stringify(data) !== raw) throw Error();
    return data;
  }
}

function emit(message) {
  process.stdout.write(JSON.stringify(message) + '\n');
}

async function confirm(phase, preview) {
  const nonce = randomBytes(16).toString('hex');
  emit({phase, nonce, preview});
  const reply = await receive(256);
  return reply?.nonce === nonce && reply.allow === true && Object.keys(reply).length === 2;
}

async function review() {
  if (process.stdin.isTTY || process.stdout.isTTY || process.argv.length !== 2) return 'blocked';
  const input = await receive(16384);
  if (Object.keys(input).sort().join(',') !== 'operator,route') return 'blocked';
  return reviewPhoneChange(input.route, input.operator, {
    fetchImpl: globalThis.fetch,
    approve: preview => confirm('approve', preview),
    beforeCommit: preview => confirm('commit', preview),
  });
}

try {
  emit({state: await review()});
} catch {
  emit({state: 'blocked'});
} finally {
  process.stdin.destroy();
}
