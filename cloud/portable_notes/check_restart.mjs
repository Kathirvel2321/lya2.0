import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {DatabaseSync} from 'node:sqlite';
import test from 'node:test';
import {existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {renderObsidianNote, sampleRevision} from './tgcloud/lib/sample.js';
import {inspectHandoff} from './vault_delivery.mjs';

function example(t) {
  const root = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-pair-test-'));
  t.after(() => rmSync(root, {recursive: true, maxRetries: 3}));
  const vault = join(root, 'vault');
  const directory = join(root, 'state');
  const db = join(directory, 'status.sqlite');
  const file = join(vault, 'Projects', 'harbor.md');
  mkdirSync(join(vault, 'Projects'), {recursive: true});
  const request = {approved: true, syntheticOnly: true, directory, vault,
    pageId: '11111111-1111-4111-8111-111111111111', blockId: '22222222-2222-4222-8222-222222222222',
    appId: 'app123'};
  const select = n => n === 3 ? unlinkSync(file)
    : writeFileSync(file, renderObsidianNote(sampleRevision(n)).content);
  select(1);
  const env = {TMP: root, TEMP: root, TMPDIR: root};
  if (process.platform === 'win32') env.SystemRoot = process.env.SystemRoot;
  function child(name, args, expected, input) {
    const script = fileURLToPath(new URL(name, import.meta.url));
    const run = spawnSync(process.execPath, ['--no-warnings', script, ...args], {
      input, encoding: 'utf8', cwd: root, env, timeout: 15000, windowsHide: true,
    });
    assert.equal(run.status, expected, run.stderr);
    assert.equal(run.stderr, '');
    return run.stdout.trim();
  }
  const deliver = (n, mode, status = 0) => child('./restart_probe.mjs', [String(n), mode], status);
  const inspect = () => inspectHandoff(request);
  const load = name => existsSync(join(root, name)) ? Number(readFileSync(join(root, name))) : 0;
  const cli = status => JSON.parse(child('./pilot.mjs', ['--status-synthetic'], status, JSON.stringify(request)));
  return {db, select, request, deliver, inspect, load, cli};
}

test('process exit on either side of a bot commit leaves an uncertain receipt until recovery', t => {
  const {deliver, inspect, load, cli, select} = example(t);
  const observations = [];
  for (const revision of [1, 2, 3]) {
    if (revision !== 1) select(revision);
    const before = revision === 1;
    assert.equal(deliver(revision, before ? 'before' : 'after', before ? 73 : 74), '');
    const status = inspect();
    assert.deepEqual(status, {state: 'telegram_uncertain', desired: revision, notionConfirmed: revision,
      retryAt: 0, telegramRevision: revision, telegramState: 'uncertain', attempt: revision*2-1});
    assert.deepEqual(cli(1), {mode: 'local-handoff-status', ...status});
    assert.equal(load('notion'), revision);
    assert.equal(load('bot'), before ? 0 : revision);
    const prior = load('bot');
    assert.equal(deliver(revision, 'recover'), 'confirmed');
    assert.equal(inspect().state, 'recorded');
    assert.equal(inspect().attempt, revision*2);
    assert.equal(load('bot'), revision);
    assert.equal(load('writes'), revision);
    assert.equal(load('changes'), revision);
    observations.push({revision, beforeRecovery: prior, afterRecovery: load('bot'),
      notionWrites: load('writes'), botChanges: load('changes')});
  }
  assert.deepEqual(cli(0), {mode: 'local-handoff-status', ...inspect()});
  t.diagnostic('recovery=' + JSON.stringify(observations));
});

test('lost reply is distinct from success, and read-only inspection rejects other routes and credentials', t => {
  const {deliver, request, db, inspect, select} = example(t);
  assert.throws(inspect);
  assert.equal(existsSync(db), false);
  assert.equal(deliver(1, 'lost'), 'retry');
  const prior = readFileSync(db);
  assert.equal(inspect().state, 'telegram_retry');
  for (const patch of [{approved: false}, {syntheticOnly: false}, {appId: 'app999'}, {token: 'FAKE'},
                      {pageId: request.blockId, blockId: request.pageId}]) {
    assert.throws(() => inspectHandoff({...request, ...patch}));
  }
  assert.deepEqual(readFileSync(db), prior);
  assert.equal(deliver(1, 'recover'), 'confirmed');
  assert.equal(inspect().state, 'recorded');
  select(2);
  assert.equal(inspect().state, 'source_changed');
});

test('old Notion-only confirmation cannot imply a Telegram receipt or cause a read-time migration', t => {
  const {db, inspect, deliver} = example(t);
  assert.equal(deliver(1, 'recover'), 'confirmed');
  const fixture = new DatabaseSync(db);
  try { fixture.exec('DROP TABLE receipt'); } finally { fixture.close(); }
  const old = readFileSync(db);
  assert.equal(inspect().state, 'telegram_pending');
  assert.equal(inspect().telegramState, 'unknown');
  assert.deepEqual(readFileSync(db), old);
  assert.equal(deliver(1, 'recover'), 'confirmed');
  assert.equal(inspect().state, 'recorded');
});
