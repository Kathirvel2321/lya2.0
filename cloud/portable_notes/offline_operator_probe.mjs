// Preload in a disposable test process only. No request leaves this process.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {control, values, enable, key} from './offline_bot.mjs';
import {runFunction} from './node_modules/@tgcloud/cli/src/api/endpoints.js';
import {formatRunHeader} from './node_modules/@tgcloud/cli/src/core/run-output.js';

const ownerId = 83746192;
const token = 'app567:GENERATED_TEST_ONLY';
const operation = process.argv[3];
const name = 'tasks/controlSample';
const args = {operation, ownerId, approved: true, syntheticOnly: true};
const source = readFileSync(new URL('./operator/tasks/controlSample.js', import.meta.url), 'utf8')
  .replaceAll('\r\n', '\n');
const mode = process.env.SAMPLE_FIXTURE;
assert.ok(!process.argv.join(' ').includes(String(ownerId)) && !process.argv.join(' ').includes(token));
assert.ok(formatRunHeader(name, args).includes(String(ownerId)));
if (operation === 'enable' || operation === 'revoke') {
  values.set('owner_id', ownerId);
  values.set(key, 0);
  values.set(enable, operation === 'enable' ? 'prepared' : true);
}

// Obtain a reference request from the installed CLI with fetch replaced first.
let expected;
globalThis.fetch = async (url, init) => {
  expected = {url, method: init.method, headers: init.headers, body: JSON.parse(init.body)};
  return Response.json({ok: true, result: {result: 'empty'}});
};
await runFunction(token, name, {[name]: source}, args, {});
let count = 0;
globalThis.fetch = async (url, init) => {
  count++;
  assert.deepEqual({url, method: init.method, headers: init.headers, body: JSON.parse(init.body)}, expected);
  const result = await control(JSON.parse(init.body).args);
  if (mode === 'lost') throw Error(token + ownerId);
  return Response.json({ok: true, result: {result, log: [{m: token + ownerId}], time: 0.001}});
};
process.on('exit', () => {
  if (count !== (mode === 'none' ? 0 : 1)) process.exitCode = 90;
});
