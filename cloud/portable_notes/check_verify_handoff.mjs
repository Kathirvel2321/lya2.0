import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {DatabaseSync} from 'node:sqlite';
import {verifyHandoff} from './verify_handoff.mjs';
import {deliverFromVault} from './vault_delivery.mjs';
import {renderObsidianNote, sampleRevision, notionParagraph} from './tgcloud/lib/sample.js';
import {samplePage, blockResponse} from './offline_notion.mjs';
import {setup, task, readRevision, sent, values, key, enable} from './offline_bot.mjs';

async function fixture(t) {
  const home = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-readback-'));
  t.after(() => rmSync(home, {recursive: true, maxRetries: 3}));
  const vault = join(home, 'vault'), directory = join(home, 'queue');
  const file = join(vault, 'Projects', 'harbor.md');
  mkdirSync(join(vault, 'Projects'), {recursive: true});
  const notion = {pageId: '11111111-1111-4111-8111-111111111111',
    blockId: '22222222-2222-4222-8222-222222222222', token: 'FAKE_PAGE'};
  const telegram = {appId: 'app123', token: 'app123:FAKE_READBACK'};
  const flags = {approved: true, syntheticOnly: true};
  const input = {...flags, noChargeConfirmed: true, vault, directory, revision: 1,
    notion, telegram: {...telegram, ownerId: '41'}};
  setup();
  const state = {paragraph: notionParagraph(0), calls: []};
  async function fetchImpl(url, init) {
    state.calls.push(init.method);
    if (state.onFetch) {
      const response = await state.onFetch(state.calls.length);
      if (response) return response;
    }
    if (url === 'https://cloud.telegram.org/app123/manage/run') {
      const {args, module, sources} = JSON.parse(init.body);
      assert.equal(module, 'tasks/readRevision');
      assert.deepEqual(Object.keys(sources).sort(), ['lib/inspectSample', 'tasks/readRevision']);
      assert.equal(init.headers.Authorization, 'Bearer ' + telegram.token);
      assert.ok(!init.body.includes(notion.token));
      return Response.json({ok: true, result: {result: await readRevision(args)}});
    }
    assert.equal(init.headers.Authorization, 'Bearer ' + notion.token);
    if (url.endsWith('/pages/' + notion.pageId)) {
      return Response.json({...samplePage(notion.pageId), ...state.page});
    }
    if (init.method === 'PATCH') state.paragraph = JSON.parse(init.body).paragraph.rich_text[0].text.content;
    return blockResponse(init.method, {object: 'block', id: notion.blockId,
      parent: {type: 'page_id', page_id: notion.pageId}, type: 'paragraph', has_children: false,
      in_trash: false, paragraph: {rich_text: [{type: 'text', text: {content: state.paragraph}}]}});
  }
  async function deliver(revision, create = false) {
    input.revision = revision;
    if (revision === 3) unlinkSync(file);
    else writeFileSync(file, renderObsidianNote(sampleRevision(revision)).content);
    const outcome = await deliverFromVault({...flags, vault, directory, revision, create, resume: false,
      notion, telegram}, {fetchImpl, async run(_file, args) {
      return {stdout: '< ' + await task(JSON.parse(args.at(-1))) + '  1ms'};
    }});
    assert.equal(outcome.state, 'confirmed');
    state.calls.length = 0;
  }
  const verify = patch => verifyHandoff({...input, ...patch}, fetchImpl);
  await deliver(1, true);
  return {state, verify, input, deliver, file, db: join(directory, 'status.sqlite')};
}

test('verified reads leave both stores, the queue and outbox untouched on all revisions', async t => {
  const {input, state, verify, deliver, db} = await fixture(t);
  for (const revision of [1, 2, 3]) {
    if (revision > 1) await deliver(revision);
    const before = readFileSync(db), bot = new Map(values);
    assert.deepEqual(await verify(), {state: 'matched', revision});
    assert.deepEqual(state.calls, ['GET', 'GET', 'POST']);
    assert.deepEqual(values, bot);
    assert.equal(state.paragraph, notionParagraph(input.revision));
    assert.deepEqual(readFileSync(db), before);
    assert.deepEqual(sent, []);
  }
});

test('invalid approval, route, credentials or sample stops before any provider', async t => {
  const {input, state, verify, file} = await fixture(t);
  for (const patch of [{approved: false}, {noChargeConfirmed: false}, {syntheticOnly: 1},
    {extra: 'PRIVATE'}, {notion: {...input.notion, token: ''}}, {telegram: {...input.telegram, token: 'other'}},
    {notion: {...input.notion, token: input.telegram.token}}, {notion: {...input.notion, token: 'app555:FAKE'}},
    {telegram: {...input.telegram, ownerId: 41}}, {telegram: {...input.telegram, operation: 'enable'}},
    {telegram: {...input.telegram, appId: 'app456', token: 'app456:FAKE'}},
    {notion: {...input.notion, blockId: '33333333-3333-4333-8333-333333333333'}}]) {
    assert.deepEqual(await verify(patch), {state: 'blocked'});
  }
  assert.deepEqual(await verify({revision: 2}), {state: 'local_mismatch'});
  writeFileSync(file, 'PRIVATE');
  assert.deepEqual(await verify(), {state: 'local_mismatch'});
  assert.deepEqual(state.calls, []);
});

test('an uncertain or pending receipt stays offline and is never repaired by readback', async t => {
  const {verify, state, db} = await fixture(t);
  for (const change of ["UPDATE receipt SET state='uncertain'", "UPDATE receipt SET state='retry'",
                        "UPDATE progress SET blocked=1"]) {
    const conn = new DatabaseSync(db);
    try { conn.exec(change); } finally { conn.close(); }
    const before = readFileSync(db);
    assert.deepEqual(await verify(), {state: 'local_mismatch'});
    assert.deepEqual(readFileSync(db), before);
    assert.deepEqual(state.calls, []);
  }
});

test('changed page, replaced text, stale paragraph or throttling prevents Telegram access', async t => {
  const {state, verify} = await fixture(t);
  state.page = {public_url: 'https://example.invalid'};
  assert.deepEqual(await verify(), {state: 'notion_blocked'});
  state.page = {};
  state.paragraph = 'PRIVATE';
  assert.deepEqual(await verify(), {state: 'notion_blocked'});
  state.paragraph = notionParagraph(0);
  assert.deepEqual(await verify(), {state: 'notion_mismatch'});
  state.onFetch = () => new Response('', {status: 429, headers: {'Retry-After': '42'}});
  assert.deepEqual(await verify(), {state: 'notion_retry', retryAfter: 42});
  assert.deepEqual(state.calls, Array(6).fill('GET'));
});

test('detects stale Telegram revision, wrong owner, revoked access and invalid receipt', async t => {
  const {state, input, verify} = await fixture(t);
  values.set(key, 0);
  assert.deepEqual(await verify(), {state: 'telegram_mismatch'});
  values.set(key, 1);
  assert.deepEqual(await verify({telegram: {...input.telegram, ownerId: '42'}}), {state: 'telegram_blocked'});
  values.set(enable, 'revoked');
  assert.deepEqual(await verify(), {state: 'telegram_blocked'});
  state.calls.length = 0;
  state.onFetch = n => n === 3 ? Response.json({ok: true, result: {result: 'enabled'}}) : null;
  assert.deepEqual(await verify(), {state: 'telegram_blocked'});
  state.calls.length = 0;
  state.onFetch = n => { if (n === 3) throw Error('PRIVATE'); };
  assert.deepEqual(await verify(), {state: 'telegram_retry'});
  assert.equal(state.calls.length, 3);
});

test('a vault change during any request prevents a match or further requests', async t => {
  for (const step of [1, 2, 3]) {
    const {state, verify, file} = await fixture(t);
    state.onFetch = n => { if (n === step) writeFileSync(file, 'CHANGED'); };
    assert.deepEqual(await verify(), {state: 'local_mismatch'});
    assert.equal(state.calls.length, step);
  }
});

test('a new receipt even for the same revision invalidates the in-flight read', async t => {
  const {state, verify, deliver} = await fixture(t);
  state.onFetch = async () => {
    state.onFetch = null;
    await deliver(1);
  };
  assert.deepEqual(await verify(), {state: 'local_mismatch'});
  assert.deepEqual(state.calls, []);
});

test('pipe uses the pinned CLI request shape and rejects ambiguous input without disclosure', async t => {
  const {input} = await fixture(t);
  const raw = JSON.stringify(input);
  function pipe(data, mode, exit, result, args = ['--verify-synthetic']) {
    const env = {SAMPLE_FIXTURE: mode};
    if (process.platform === 'win32') env.SystemRoot = process.env.SystemRoot;
    const child = spawnSync(process.execPath, ['--no-warnings', '--import', './offline_read_probe.mjs',
      'verify_pipe.mjs', ...args], {cwd: fileURLToPath(new URL('./', import.meta.url)),
      env, input: data, encoding: 'utf8', timeout: 15000, windowsHide: true});
    assert.equal(child.status, exit, child.stderr);
    assert.equal(child.stderr.trim(), result ? '' : 'Synthetic verification stopped.');
    assert.equal(child.stdout.trim(), result ? JSON.stringify(result) : '');
  }
  pipe(raw, 'match', 0, {state: 'matched', revision: 1});
  pipe(raw, 'stale', 1, {state: 'telegram_mismatch'});
  pipe(JSON.stringify({...input, approved: false}), 'none', 1, {state: 'blocked'});
  pipe(raw, 'none', 2, null, []);
  pipe('{"approved":false,' + raw.slice(1), 'none', 2);
  pipe(Buffer.from([0xff]), 'none', 2);
  pipe(raw + ' '.repeat(16384), 'none', 2);
});
