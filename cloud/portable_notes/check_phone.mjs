import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {stageBotProject} from './stage_bot.mjs';
import {task, values, key} from './offline_bot.mjs';
import {renderTelegramReply, sampleRevision} from './tgcloud/lib/sample.js';

const probe = readFileSync(new URL('./cold_probe.mjs', import.meta.url), 'utf8');

function run(cwd, operation) {
  const child = spawnSync(process.execPath, ['--permission', '--allow-fs-read=' + cwd,
    '--input-type=module', '--eval', probe], {
    env: process.platform === 'win32' ? {SystemRoot: process.env.SystemRoot} : {},
    cwd, windowsHide: true, encoding: 'utf8', timeout: 10000, maxBuffer: 16384,
    input: JSON.stringify({operation, state: [...values]}),
  });
  assert.equal(child.status, 0, child.stderr);
  const {state, sent, result} = JSON.parse(child.stdout);
  if (operation === 'ask') {
    assert.deepEqual(state, [...values]);
    return sent;
  }
  assert.deepEqual(sent, []);
  values.clear();
  for (const [k, v] of state) values.set(k, v);
  return result;
}

function fixture(t) {
  const root = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-cold-bot-'));
  t.after(() => rmSync(root, {recursive: true, maxRetries: 3}));
  return root;
}

test('staged projects are separate, pinned and never overlaid', async t => {
  const root = fixture(t);
  await assert.rejects(stageBotProject(root, 'unknown'));
  const phone = await stageBotProject(root, 'handler');
  const operator = await stageBotProject(root, 'operator');
  const inventory = folder => readdirSync(folder, {recursive: true, withFileTypes: true})
    .filter(d => d.isFile()).map(d => d.name).sort();
  assert.deepEqual(inventory(phone), ['message.js', 'receive.js', 'revisions.js', 'sample.js']);
  assert.deepEqual(inventory(operator), ['controlSample.js']);
  await assert.rejects(stageBotProject(root, 'handler'), {code: 'EEXIST'});
});

test('cold owner lookup follows delivered changes with no desktop files, operator code or credentials', async t => {
  values.clear();
  const root = fixture(t);
  const operator = await stageBotProject(root, 'operator');
  const phone = await stageBotProject(root, 'handler');
  assert.equal(run(operator, 'inspect'), 'empty');
  assert.equal(run(operator, 'prepare'), 'prepared');
  assert.deepEqual(run(phone, 'ask'), []);
  assert.equal(run(operator, 'enable'), 'enabled');
  assert.deepEqual(run(phone, 'ask'), []);
  for (const revision of [1, 2, 3]) {
    assert.equal(await task({revision}), 'harbor-' + revision + '-confirmed');
    const text = revision === 3 ? 'This sample note was removed.' : renderTelegramReply(sampleRevision(revision));
    assert.deepEqual(run(phone, 'ask'), [{chat_id: 41, text, protect_content: true}]);
  }
  assert.equal(await task({revision: 1}), 'harbor-1-superseded');
  assert.equal(run(operator, 'revoke'), 'revoked');
  assert.equal(run(operator, 'enable'), 'blocked');
  assert.equal(await task({revision: 3}), 'harbor-3-blocked');
  assert.equal(values.get(key), 3);
  assert.deepEqual(run(phone, 'ask'), []);
});
