import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync, realpathSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {makeNotionAdapter} from './notion.mjs';
import {samplePage, sampleChildren} from './offline_notion.mjs';
import {notionParagraph, renderObsidianNote} from './tgcloud/lib/sample.js';
import {openSampleSync} from './sync.mjs';

const flags = {approved: true, syntheticOnly: true};
const pageId = 'aaaaaaaa-1111-4111-8111-111111111111';
const blockId = 'bbbbbbbb-2222-4222-8222-222222222222';
const token = 'GENERATED_TEST_ONLY';
const config = {pageId, blockId, token};
const pageUrl = 'https://api.notion.com/v1/pages/' + pageId;
const childrenUrl = 'https://api.notion.com/v1/blocks/' + pageId + '/children?page_size=2';
const writeUrl = 'https://api.notion.com/v1/blocks/' + blockId;
const block = revision => ({
  object: 'block', id: blockId, parent: {type: 'page_id', page_id: pageId},
  type: 'paragraph', has_children: false, in_trash: false,
  paragraph: {rich_text: [{type: 'text', text: {content: notionParagraph(revision)}}]},
});

function fixture() {
  const f = {calls: [], page: samplePage(pageId), children: sampleChildren(block(0)), afterWrite: null};
  f.fetchImpl = async (url, request) => {
    const {method, headers, body, redirect} = request;
    f.calls.push({url, method, headers, body, redirect});
    if (url === pageUrl && method === 'GET') return Response.json(f.page);
    if (url === childrenUrl && method === 'GET') return Response.json(f.children);
    if (url === writeUrl && method === 'PATCH') {
      f.children = sampleChildren(block(1));
      f.afterWrite?.();
      return Response.json(block(1));
    }
    throw Error('Unexpected request');
  };
  f.adapter = makeNotionAdapter({...flags, ...config, fetchImpl: f.fetchImpl});
  return f;
}

test('read-only inspection accepts only known revisions and returns no remote data', async () => {
  for (const revision of [0, 1, 2, 3]) {
    const f = fixture();
    f.children = sampleChildren(block(revision));
    assert.deepEqual(await f.adapter.inspect(), {status: 'matched', revision});
    assert.deepEqual(f.calls.map(c => c.url), [pageUrl, childrenUrl]);
    for (const c of f.calls) {
      assert.equal(c.method, 'GET');
      assert.equal(c.headers.Authorization, 'Bearer ' + token);
      assert.equal(c.headers['Notion-Version'], '2026-12-01');
      assert.equal(c.body, undefined);
      assert.equal(c.redirect, 'error');
    }
  }
});

test('published, renamed, moved to a database or ambiguous destinations stop before write reservation', async () => {
  for (const mutate of [
    f => {f.page.public_url = 'https://example.invalid';},
    f => {delete f.page.public_url;},
    f => {f.page.properties.title.title[0].text.content = 'Different title';},
    f => {f.page.parent = {type: 'data_source_id'};},
    f => {f.page.id = blockId;},
    f => {f.page.in_trash = true;},
    f => {f.children = sampleChildren(block(0), block(1));},
    f => {f.children.has_more = true;},
    f => {f.children.results[0].id = pageId;},
    f => {f.children.results[0].paragraph.rich_text[0].text.content = 'private fixture';},
  ]) {
    const f = fixture();
    mutate(f);
    let reserved = false;
    const outcome = await f.adapter.publish({confirmed: 0, attempted: 0, desired: 1,
      beforePatch: () => {reserved = true; return true;}});
    assert.deepEqual(outcome, {status: 'blocked'});
    assert.equal(reserved, false);
    assert.ok(f.calls.every(c => c.method === 'GET'));
  }
});

test('read-only checks bound page and list responses, suppress errors and respect service delays', async () => {
  for (const failureUrl of [pageUrl, childrenUrl]) {
    for (const [response, outcome] of [
      [() => new Response('limit', {status: 529, headers: {'Retry-After': '93'}}), {status: 'retry', retryAfter: 93}],
      [() => new Response('no', {status: 403}), {status: 'blocked'}],
      [() => new Response('X'.repeat(65537)), {status: 'blocked'}],
      [() => new Response('{'), {status: 'blocked'}],
      [() => {throw Error(token);}, {status: 'retry', retryAfter: 1}],
    ]) {
      const f = fixture();
      const adapter = makeNotionAdapter({...flags, ...config,
        fetchImpl: (url, options) => url === failureUrl ? response() : f.fetchImpl(url, options)});
      assert.deepEqual(await adapter.inspect(), outcome);
    }
  }
});

test('publication detected after PATCH blocks Telegram until explicit review and fresh readback', async t => {
  const root = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-notion-'));
  const f = fixture();
  let sends = 0;
  const options = {...flags, directory: join(root, 'state'), notion: config,
    telegram: {appId: 'app123', token: 'app123:SAMPLE'}};
  const io = {fetchImpl: f.fetchImpl, run: async () => {
    sends++;
    return {stdout: '< harbor-1-confirmed'};
  }};
  let sync;
  t.after(() => {sync?.close(); rmSync(root, {recursive: true, maxRetries: 3});});
  sync = openSampleSync({...options, create: true}, io);
  f.afterWrite = () => {f.page.public_url = 'https://example.invalid/published';};
  sync.stage(1, renderObsidianNote().content, true);
  assert.equal(await sync.sync(), 'blocked');
  assert.equal(sends, 0);
  assert.deepEqual(f.calls.map(c => c.url), [pageUrl, childrenUrl, writeUrl, pageUrl]);
  assert.equal(JSON.parse(f.calls[2].body).paragraph.rich_text[0].text.content, notionParagraph(1));
  sync.close();
  sync = openSampleSync(options, io);
  f.page.public_url = null;
  assert.equal(await sync.sync(), 'blocked');
  assert.equal(f.calls.length, 4);
  sync.resume(true);
  assert.equal(await sync.sync(), 'confirmed');
  assert.equal(sends, 1);
  f.children.has_more = true;
  assert.equal(await sync.sync(), 'blocked');
  assert.equal(sends, 1);
  assert.equal(f.calls.filter(c => c.method === 'PATCH').length, 1);
});

test('inspection CLI takes only the authorized Notion input and omits IDs, text and token', () => {
  // Guaranteed local transport even when the child receives a syntactically valid request.
  const fake = 'globalThis.fetch = async (url,r) => {' +
    'if(r.method !== "GET") throw Error("Unexpected write");' +
    'if(url===' + JSON.stringify(pageUrl) + ') return Response.json(' + JSON.stringify(samplePage(pageId)) + ');' +
    'if(url===' + JSON.stringify(childrenUrl) + ') return Response.json(' + JSON.stringify(sampleChildren(block(0))) + ');' +
    'throw Error("Unknown target")};';
  const entry = fileURLToPath(new URL('./pilot.mjs', import.meta.url));
  for (const changes of [null, {approved: 1}, {syntheticOnly: false}, {telegram: {}},
                         {notion: {...config, extra: 'other'}}]) {
    const result = spawnSync(process.execPath,
      ['--import', 'data:text/javascript,' + encodeURIComponent(fake), entry, '--inspect-synthetic'],
      {input: JSON.stringify({...flags, notion: config, ...changes}), encoding: 'utf8',
       env: process.platform === 'win32' ? {SystemRoot: process.env.SystemRoot} : {},
       windowsHide: true, timeout: 10000});
    assert.equal(result.status, changes ? 2 : 0, result.stderr);
    if (!changes) assert.deepEqual(JSON.parse(result.stdout),
      {mode: 'synthetic-inspection', status: 'matched', revision: 0});
    for (const value of [pageId, blockId, token, 'harbor']) assert.ok(!(result.stdout + result.stderr).includes(value));
  }
});
