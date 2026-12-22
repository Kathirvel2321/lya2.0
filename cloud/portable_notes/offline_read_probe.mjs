// Preload only in the synthetic pipe tests. All fetch calls stay in memory.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runFunction} from './node_modules/@tgcloud/cli/src/api/endpoints.js';
import {samplePage, blockResponse} from './offline_notion.mjs';
import {notionParagraph} from './tgcloud/lib/sample.js';
import {readRevision, setup, values, key, sent} from './offline_bot.mjs';

const page = '11111111-1111-4111-8111-111111111111';
const block = '22222222-2222-4222-8222-222222222222';
const mode = process.env.SAMPLE_FIXTURE;
const token = 'app123:FAKE_READBACK';
const name = 'tasks/readRevision';
const args = {operation: 'read-revision', ownerId: 41, approved: true, syntheticOnly: true};
const sources = Object.fromEntries([name, 'lib/inspectSample'].map(module => [module,
  readFileSync(new URL('./operator/' + module + '.js', import.meta.url), 'utf8').replaceAll('\r\n', '\n')]));

setup();
values.set(key, mode === 'stale' ? 0 : 1);
const initial = new Map(values);
let expected;
globalThis.fetch = async (url, init) => {
  expected = {url, method: init.method, headers: init.headers, body: JSON.parse(init.body)};
  return Response.json({ok: true, result: {result: 'revision-1'}});
};
await runFunction(token, name, sources, args, {});

let count = 0;
globalThis.fetch = async (url, init) => {
  count++;
  assert.equal(init.redirect, 'error');
  if (count <= 2) {
    assert.equal(init.method, 'GET');
    assert.equal(init.headers.Authorization, 'Bearer FAKE_PAGE');
    if (count === 1) {
      assert.equal(url, 'https://api.notion.com/v1/pages/' + page);
      return Response.json(samplePage(page));
    }
    assert.equal(url, 'https://api.notion.com/v1/blocks/' + page + '/children?page_size=2');
    return blockResponse('GET', {object: 'block', id: block, parent: {type: 'page_id', page_id: page},
      type: 'paragraph', has_children: false, in_trash: false,
      paragraph: {rich_text: [{type: 'text', text: {content: notionParagraph(1)}}]}});
  }
  assert.deepEqual({url, method: init.method, headers: init.headers, body: JSON.parse(init.body)}, expected);
  const result = await readRevision(JSON.parse(init.body).args);
  return Response.json({ok: true, result: {result, log: [{m: token + ' FAKE_PAGE'}]}});
};
process.on('exit', () => {
  assert.equal(count, mode === 'none' ? 0 : 3);
  assert.deepEqual(values, initial);
  assert.deepEqual(sent, []);
});
