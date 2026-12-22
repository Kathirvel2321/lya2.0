import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtemp, copyFile, mkdir, writeFile, rm} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath} from 'node:url';

const here = fileURLToPath(new URL('./', import.meta.url));
const sample = operation => ({operation, ownerId: '83746192', appId: 'app567',
  token: 'app567:GENERATED_TEST_ONLY', approved: true, noChargeConfirmed: true, syntheticOnly: true});

function check(operation, input, mode, code, state, root = here) {
  const env = {SAMPLE_FIXTURE: mode};
  if (process.platform === 'win32') env.SystemRoot = process.env.SystemRoot;
  const argv = ['--import', './offline_operator_probe.mjs', join(root, 'operator_pipe.mjs')];
  if (operation) argv.push('--synthetic-operator', operation);
  const child = spawnSync(process.execPath, argv, {
    input, cwd: here, env, shell: false, windowsHide: true, timeout: 10000, encoding: 'utf8',
  });
  assert.equal(child.status, code);
  assert.equal(child.stdout.trim(), state ? JSON.stringify({state}) : '');
  assert.equal(child.stderr.trim(), state ? '' : 'Synthetic operator stopped.');
}

test('typed pipe matches pinned CLI requests without echoing identifiers, logs or failed responses', () => {
  for (const [op, state] of Object.entries({
    inspect: 'empty', prepare: 'prepared', enable: 'enabled', revoke: 'revoked',
  })) check(op, JSON.stringify(sample(op)), 'match', 0, state);
  check('prepare', JSON.stringify(sample('prepare')), 'lost', 1, 'retry');
});

test('absent mode, duplicate fields, operation mismatch, bad encoding or oversize stop before fetch', () => {
  const valid = JSON.stringify(sample('inspect'));
  check(null, valid, 'none', 2);
  check('enable', valid, 'none', 2);
  check('inspect', '{"approved":false,' + valid.slice(1), 'none', 2);
  check('inspect', Buffer.from([0xff, 0xfe]), 'none', 2);
  check('inspect', valid + ' '.repeat(16384), 'none', 2);
  check('inspect', JSON.stringify({...sample('inspect'), noChargeConfirmed: false}), 'none', 1, 'blocked');
});

test('changed operator source stops before fetch', async t => {
  const root = await mkdtemp(join(tmpdir(), 'operator-fixture-'));
  t.after(() => rm(root, {recursive: true, force: true, maxRetries: 3}));
  for (const name of ['stage_bot.mjs', 'operator_transport.mjs', 'operator_pipe.mjs']) {
    await copyFile(join(here, name), join(root, name));
  }
  await mkdir(join(root, 'operator', 'tasks'), {recursive: true});
  await writeFile(join(root, 'operator', 'tasks', 'controlSample.js'), '// unreviewed');
  check('prepare', JSON.stringify(sample('prepare')), 'none', 1, 'blocked', root);
});
