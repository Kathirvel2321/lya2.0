import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, mkdtempSync, realpathSync, rmSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {deliverFromVault} from './vault_delivery.mjs';
import {blockResponse, samplePage} from './offline_notion.mjs';
import {notionParagraph, renderObsidianNote, sampleRevision} from './tgcloud/lib/sample.js';

function fixture(t) {
  const root = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-handoff-'));
  t.after(() => rmSync(root, {recursive: true, maxRetries: 3}));
  const vault = join(root, 'vault');
  const directory = join(root, 'state');
  mkdirSync(join(vault, 'Projects'), {recursive: true});
  const file = join(vault, 'Projects', 'harbor.md');
  const set = n => writeFileSync(file, renderObsidianNote(sampleRevision(n)).content, 'utf8');
  set(1);
  const notion = {token: 'SAMPLE_NOTION_ONLY', blockId: '22222222-2222-4222-8222-222222222222',
    pageId: '11111111-1111-4111-8111-111111111111'};
  const input = {vault, directory, revision: 1, create: true, resume: false, notion,
    telegram: {appId: 'app123', token: 'app123:FAKE'}, approved: true, syntheticOnly: true};
  const state = {text: notionParagraph(0), calls: [], onFetch: null, sent: [], now: 1000};
  const transport = {
    clock: () => state.now,
    async fetchImpl(url, request) {
      if (url === 'https://api.notion.com/v1/pages/' + notion.pageId) {
        return Response.json(samplePage(notion.pageId));
      }
      state.calls.push(request.method);
      if (request.method === 'PATCH') state.text = JSON.parse(request.body).paragraph.rich_text[0].text.content;
      state.onFetch?.(request.method);
      return blockResponse(request.method, {object: 'block', id: notion.blockId, parent: {type: 'page_id', page_id: notion.pageId},
        type: 'paragraph', has_children: false, in_trash: false,
        paragraph: {rich_text: [{type: 'text', text: {content: state.text}}]}});
    },
    async run(file, args) {
      const n = JSON.parse(args.at(-1)).revision;
      state.sent.push(n);
      return {stdout: '< harbor-' + n + '-confirmed  4ms'};
    },
  };
  const deliver = changes => deliverFromVault({...input, ...changes}, transport);
  return {root, file, directory, state, set, deliver, input};
}

test('approval, exact content, separate paths and explicit deletion precede all writes', async t => {
  const {input, file, state, directory, deliver} = fixture(t);
  for (const changes of [{approved: 1}, {syntheticOnly: false}, {revision: 3}, {extra: 'private'},
                         {directory: join(input.vault, 'state')}, {resume: true}, {revision: 2}]) {
    await assert.rejects(deliver(changes));
  }
  writeFileSync(file, 'unapproved input');
  await assert.rejects(deliver({}));
  unlinkSync(file);
  await assert.rejects(deliver({}));
  assert.equal(existsSync(directory), false);
  assert.deepEqual(state.calls, []);
  assert.deepEqual(state.sent, []);
});

test('a different empty vault cannot remove a note from an existing queue', async t => {
  const {root, file, state, deliver} = fixture(t);
  assert.equal((await deliver({})).state, 'confirmed');
  const vault = join(root, 'different');
  mkdirSync(join(vault, 'Projects'), {recursive: true});
  await assert.rejects(deliver({vault, create: false, revision: 3}));
  await assert.rejects(deliver({create: false, revision: 3}));
  assert.equal(state.calls.length, 3);
  assert.deepEqual(state.sent, [1]);
  unlinkSync(file);
  assert.equal((await deliver({create: false, revision: 3})).state, 'confirmed');
  assert.equal(state.text, notionParagraph(3));
  assert.deepEqual(state.sent, [1, 3]);
});

test('file changes during inspection or provider write prevent subsequent requests', async t => {
  for (const phase of ['GET', 'PATCH']) {
    const {state, set, deliver} = fixture(t);
    state.onFetch = method => { if (method === phase) set(2); };
    const result = await deliver({});
    assert.equal(result.state, 'source_changed');
    assert.deepEqual(state.calls, phase === 'GET' ? ['GET'] : ['GET', 'PATCH']);
    assert.equal(state.text, notionParagraph(phase === 'GET' ? 0 : 1));
    assert.deepEqual(state.sent, []);
    assert.equal(result.notionConfirmed, 0);
    state.onFetch = null;
    state.now = Math.max(state.now, result.retryAt);
    const next = await deliver({create: false, revision: 2, resume: result.notionState === 'blocked'});
    assert.equal(next.state, 'confirmed');
    assert.equal(next.notionConfirmed, 2);
    assert.equal(state.text, notionParagraph(2));
    assert.deepEqual(state.sent, [2]);
  }
});

test('a changed paragraph needs review and explicit resume, which cannot override a conflict', async t => {
  const {state, deliver} = fixture(t);
  state.text = 'unrecognized paragraph';
  assert.equal((await deliver({})).notionState, 'blocked');
  assert.equal((await deliver({create: false, resume: true})).state, 'blocked');
  assert.equal(state.text, 'unrecognized paragraph');
  state.text = notionParagraph(0);
  assert.equal((await deliver({create: false})).state, 'blocked');
  assert.deepEqual(state.calls, ['GET', 'GET']);
  assert.deepEqual(state.sent, []);
  assert.equal((await deliver({create: false, resume: true})).state, 'confirmed');
  await assert.rejects(deliver({create: false, resume: true}));
  assert.deepEqual(state.sent, [1]);
});

test('operator CLI rejects extra flags, malformed and oversized input without echoing it', () => {
  const entry = fileURLToPath(new URL('./pilot.mjs', import.meta.url));
  for (const [flag, input] of [['--PRIVATE_TEST', ''], ['--deliver-synthetic', '{PRIVATE_TEST'],
      ['--deliver-synthetic', '{"approved":false,"token":"PRIVATE_TEST"}'],
      ['--deliver-synthetic', 'PRIVATE_TEST'.repeat(2000)]]) {
    const result = spawnSync(process.execPath, [entry, flag], {input, encoding: 'utf8', timeout: 10000, windowsHide: true});
    assert.equal(result.status, 2);
    assert.equal(result.stdout, '');
    assert.doesNotMatch(result.stderr, /PRIVATE_TEST/);
  }
});

test('default command rehearses the three phases with the active reader and no live connections', () => {
  const entry = fileURLToPath(new URL('./pilot.mjs', import.meta.url));
  const child = spawnSync(process.execPath, [entry], {encoding: 'utf8', timeout: 40000, windowsHide: true});
  assert.equal(child.status, 0);
  const report = JSON.parse(child.stdout);
  assert.equal(report.mode, 'offline');
  assert.equal(report.liveServices, false);
  assert.equal(report.finalAccess, 'revoked');
  assert.deepEqual(report.steps.map(s => s.revision), [1, 2, 3]);
  assert.match(report.steps[1].localReadback, /green/);
  assert.match(report.steps[2].simulatedTelegram, /removed/);
});
