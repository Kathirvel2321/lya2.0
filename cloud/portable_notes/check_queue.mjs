import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, readFileSync, realpathSync, rmdirSync, unlinkSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {makeNotionAdapter, NOTION_VERSION} from './notion.mjs';
import {blockResponse, samplePage} from './offline_notion.mjs';
import {openExport} from './export_queue.mjs';
import {renderObsidianNote, sampleRevision, notionParagraph} from './tgcloud/lib/sample.js';
import {receive} from './tgcloud/lib/receive.js';
import {advanceRevision, readRevision} from './tgcloud/lib/revisions.js';

const pageId = '11111111-1111-4111-8111-111111111111';
const blockId = '22222222-2222-4222-8222-222222222222';
const token = 'FAKE_VALUE_SHOULD_NEVER_PERSIST';
const approval = {approved: true, syntheticOnly: true};
const markdown = n => renderObsidianNote(sampleRevision(n)).content;

function paragraph(content) {
  return {
    object: 'block', id: blockId, parent: {type: 'page_id', page_id: pageId},
    type: 'paragraph', has_children: false, in_trash: false,
    paragraph: {color: 'default', rich_text: [{type: 'text', text: {content, link: null}, plain_text: content}]},
  };
}

function fixture(t) {
  const directory = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-export-'));
  const state = {now: 10000, remote: notionParagraph(0), calls: [], patches: [], intercept: null};
  const transport = async (url, req) => {
    assert.equal(req.redirect, 'error');
    assert.equal(req.headers.Authorization, 'Bearer ' + token);
    assert.equal(req.headers['Notion-Version'], NOTION_VERSION);
    assert.ok(req.signal instanceof AbortSignal);
    if (url === 'https://api.notion.com/v1/pages/' + pageId) {
      assert.equal(req.method, 'GET');
      return Response.json(samplePage(pageId));
    }
    state.calls.push(req.method);
    assert.equal(url, 'https://api.notion.com/v1/blocks/' +
      (req.method === 'PATCH' ? blockId : pageId + '/children?page_size=2'));
    if (req.method === 'PATCH') {
      const body = JSON.parse(req.body);
      const content = body.paragraph.rich_text[0].text.content;
      assert.deepEqual(body, {paragraph: {rich_text: [{type: 'text', text: {content}}]}});
      state.patches.push(content);
      state.remote = content;
    }
    const injected = await state.intercept?.(req.method);
    return injected ?? blockResponse(req.method, paragraph(state.remote));
  };
  const fetchImpl = async (...args) => {
    try {
      return await transport(...args);
    } catch (error) {
      if (error instanceof assert.AssertionError) state.assertion = error;
      throw error;
    }
  };
  const adapter = makeNotionAdapter({...approval, blockId, pageId, token, fetchImpl});
  const options = {...approval, adapter, directory: join(directory, 'test'), clock: () => state.now};
  const db = openExport({...options, create: true});
  const handles = new Set([db]);
  function reopen() {
    const next = openExport(options);
    handles.add(next);
    return next;
  }
  t.after(() => {
    for (const handle of handles) handle.close();
    for (const name of ['worker.sqlite', 'status.sqlite']) {
      const path = join(options.directory, name);
      const bytes = readFileSync(path);
      assert.equal(bytes.includes(token), false);
      assert.equal(bytes.includes('planters'), false);
      unlinkSync(path);
    }
    rmdirSync(options.directory);
    rmdirSync(directory);
    if (state.assertion) throw state.assertion;
  });
  return {state, db, reopen, options, close(handle) {handle.close(); handles.delete(handle);}};
}

test('creation, correction and removal are ordered and verified on the same paragraph', async t => {
  const {db, state} = fixture(t);
  assert.equal(db.status().state, 'empty');
  assert.throws(() => db.stage(2, markdown(2), true));
  assert.throws(() => db.stage(1, markdown(1) + 'private', true));
  assert.throws(() => db.stage(1, markdown(1), 1));
  for (const n of [1, 2, 3]) {
    assert.equal(db.stage(n, n === 3 ? null : markdown(n), true).state, 'pending');
    const status = await db.deliver();
    assert.equal(status.confirmed, n);
    assert.equal(status.state, 'confirmed');
    assert.equal(state.remote, notionParagraph(n));
  }
  assert.deepEqual(state.calls, Array(3).fill(['GET', 'PATCH', 'GET']).flat());
  assert.doesNotMatch(state.remote, /planters|seedlings/);
  assert.throws(() => db.stage(1, markdown(1), true));
  assert.equal((await db.deliver()).confirmed, 3);
  assert.equal(state.calls.length, 9);
});

test('lost reply and restart reconcile without a second mutation', async t => {
  const {db, state, close, reopen} = fixture(t);
  db.stage(1, markdown(1), true);
  state.intercept = method => {if (method === 'PATCH') throw Error(token);};
  const failed = await db.deliver();
  assert.equal(failed.state, 'waiting');
  assert.ok(!JSON.stringify(failed).includes(token));
  close(db);
  state.now = failed.retryAt;
  const resumed = reopen();
  assert.equal((await resumed.deliver()).confirmed, 1);
  assert.deepEqual(state.calls, ['GET', 'PATCH', 'GET']);
});

test('429 waits across restart and never forwards an obsolete queued version', async t => {
  const {db, state, close, reopen} = fixture(t);
  db.stage(1, markdown(1), true);
  state.intercept = () => new Response(null, {status: 429, headers: {'Retry-After': '17'}});
  assert.equal((await db.deliver()).retryAt, state.now + 17000);
  close(db);
  const resumed = reopen();
  resumed.stage(2, markdown(2), true);
  state.intercept = null;
  state.now += 16999;
  assert.equal((await resumed.deliver()).state, 'waiting');
  assert.equal(state.calls.length, 1);
  state.now++;
  assert.equal((await resumed.deliver()).confirmed, 2);
  assert.deepEqual(state.patches, [notionParagraph(2)]);
});

test('removal during a slow GET prevents sending the old note, independent worker stays idle', async t => {
  const {db, state, reopen} = fixture(t);
  const other = reopen();
  db.stage(1, markdown(1), true);
  const {promise, resolve} = Promise.withResolvers();
  state.intercept = () => promise;
  const running = db.deliver();
  try {
    assert.equal((await other.deliver()).state, 'busy');
    assert.equal(other.stage(3, null, true).desired, 3);
  } finally {
    resolve();
  }
  assert.equal((await running).state, 'pending');
  assert.equal(state.patches.length, 0);
  assert.equal((await other.deliver()).confirmed, 3);
  assert.deepEqual(state.patches, [notionParagraph(3)]);
});

test('removal after an uncertain PATCH does not republish an intermediate revision', async t => {
  const {db, state} = fixture(t);
  db.stage(1, markdown(1), true);
  state.intercept = method => method === 'PATCH' ? new Response(null, {status: 529}) : null;
  state.now = (await db.deliver()).retryAt;
  state.intercept = null;
  db.stage(2, markdown(2), true);
  db.stage(3, null, true);
  assert.equal((await db.deliver()).confirmed, 3);
  assert.deepEqual(state.patches, [notionParagraph(1), notionParagraph(3)]);
});

test('different destination, hand edit, foreign block, child, link and oversized data cannot be overwritten', async t => {
  const {db, state, options} = fixture(t);
  assert.throws(() => openExport({...options, adapter: {...options.adapter, destination: 'a'.repeat(64)}}));
  const foreign = paragraph(notionParagraph(0));
  foreign.parent.page_id = blockId;
  const linked = paragraph(notionParagraph(0));
  linked.paragraph.rich_text[0].text.link = {url: 'https://example.invalid'};
  const nested = {...paragraph(notionParagraph(0)), has_children: true};
  db.stage(1, markdown(1), true);
  for (const value of [foreign, linked, nested, paragraph('HAND_EDIT'), paragraph('X'.repeat(70000)),
                       paragraph(notionParagraph(3)), {object: 'block'}]) {
    state.intercept = () => blockResponse('GET', value);
    assert.equal((await db.deliver()).state, 'blocked');
    assert.throws(() => db.resume(false));
    db.resume(true);
  }
  assert.equal(state.patches.length, 0);
});

test('repeated transient failures are finite, manual retry still honors the provider wait', async t => {
  const {db, state} = fixture(t);
  db.stage(1, markdown(1), true);
  state.intercept = () => new Response(null, {status: 503});
  for (const delay of [1, 2, 4, 8, 16]) {
    assert.equal((await db.deliver()).retryAt, state.now + delay * 1000);
    state.now += delay * 1000;
  }
  assert.equal((await db.deliver()).state, 'blocked');
  assert.equal(db.resume(true).state, 'waiting');
  assert.equal((await db.deliver()).state, 'waiting');
  assert.equal(state.calls.length, 6);
});

test('Telegram lookup reads only an explicit current revision and fails closed when missing', async () => {
  const sent = [];
  const message = {from: {id: 42}, chat: {id: 42, type: 'private'}, text: '/note harbor'};
  for (const version of [2, 3, null, '1', undefined, 4]) {
    await receive(message, {owner: async () => 42, revision: async () => version, send: p => sent.push(p.text)});
  }
  assert.equal(sent.length, 2);
  assert.match(sent[0], /green planters/);
  assert.match(sent[1], /removed/);
  assert.doesNotMatch(sent[1], /planters|seedlings/);
});

test('a stale readback cannot confirm a patch or trigger a duplicate write on recovery', async t => {
  const {db, state} = fixture(t);
  db.stage(1, markdown(1), true);
  state.intercept = () => state.calls.length === 3 ? blockResponse('GET', paragraph(notionParagraph(0))) : null;
  const waiting = await db.deliver();
  assert.equal(waiting.state, 'waiting');
  assert.equal(waiting.confirmed, 0);
  state.now = waiting.retryAt;
  assert.equal((await db.deliver()).confirmed, 1);
  assert.deepEqual(state.patches, [notionParagraph(1)]);
});

test('authorization, redirects and permanent failures block before any write', async t => {
  const {db, state, options} = fixture(t);
  for (const flags of [{approved: 1}, {syntheticOnly: false}]) {
    assert.throws(() => openExport({...options, ...flags}));
    assert.throws(() => makeNotionAdapter({...approval, blockId, pageId, token, fetchImpl: fetch, ...flags}));
  }
  db.stage(1, markdown(1), true);
  for (const status of [301, 401, 403, 404]) {
    state.intercept = () => new Response(token, {status});
    assert.equal((await db.deliver()).state, 'blocked');
    assert.equal((await db.deliver()).state, 'blocked');
    db.resume(true);
  }
  assert.deepEqual(state.calls, Array(4).fill('GET'));
});

test('verified Notion revisions drive matching synthetic Telegram replies through removal', async t => {
  const {db, state} = fixture(t);
  let current = 0;
  const kv = {
    get: async () => current,
    async compareAndSwap(key, expected, next) {
      const ok = current === expected;
      if (ok) current = next;
      return {ok, value: current};
    },
  };
  const replies = [];
  const request = () => receive({from: {id: 41}, chat: {type: 'private', id: 41}, text: '/note harbor'}, {
    owner: async () => 41, revision: () => readRevision(kv), send: entry => replies.push(entry.text),
  });
  await request();
  assert.equal(replies.length, 0);
  for (const n of [1, 2, 3]) {
    db.stage(n, n === 3 ? null : markdown(n), true);
    const progress = await db.deliver();
    assert.equal(progress.state, 'confirmed');
    assert.equal(await advanceRevision(kv, progress.confirmed, approval), 'confirmed');
    await request();
    assert.equal(replies.length, n);
    const expected = sampleRevision(n)?.summary ?? 'removed';
    assert.ok(state.remote.includes(expected));
    assert.ok(replies.at(-1).includes(expected));
  }
  assert.equal(await advanceRevision(kv, 1, approval), 'superseded');
  await request();
  assert.doesNotMatch(replies.at(-1), /planters|seedlings/);
});
