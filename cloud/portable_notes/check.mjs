import test from 'node:test';
import assert from 'node:assert/strict';
import { receive } from './tgcloud/lib/receive.js';
import {
  SAMPLE_NOTE,
  assertSampleRecord,
  renderObsidianNote,
  renderNotionDraftPayload,
  renderTelegramReply,
} from './tgcloud/lib/sample.js';

test('SAMPLE_NOTE is frozen and matches the exact synthetic fixture', () => {
  assert.equal(Object.isFrozen(SAMPLE_NOTE), true);
  assert.deepEqual(SAMPLE_NOTE, {
    id: 'harbor',
    revision: 1,
    title: 'Harbor garden',
    summary: 'The sample garden uses blue planters.',
    next: 'Label the seedlings.',
  });
});

test('renderObsidianNote builds Projects/harbor.md with Next step and revision', () => {
  const reordered = {
    next: 'Label the seedlings.',
    summary: 'The sample garden uses blue planters.',
    title: 'Harbor garden',
    revision: 1,
    id: 'harbor',
  };
  const note = renderObsidianNote(reordered);
  assert.deepEqual(Object.keys(note), ['path', 'content']);
  assert.equal(note.path, 'Projects/harbor.md');
  assert.match(note.content, /^---\nid: harbor\nrevision: 1\n---/m);
  assert.match(note.content, /^Next step: Label the seedlings\.$/m);
  assert.doesNotMatch(note.content, /https?:\/\/|\[[^\]]*\]\([^)]+\)/i);
});

test('renderNotionDraftPayload builds a private draft payload with plain Markdown and no links', () => {
  const payload = renderNotionDraftPayload(SAMPLE_NOTE);
  assert.deepEqual(Object.keys(payload), ['creation_mode', 'pages']);
  assert.equal(payload.creation_mode, 'draft');
  assert.equal(payload.pages.length, 1);

  const [page] = payload.pages;
  assert.deepEqual(Object.keys(page), ['properties', 'content']);
  assert.deepEqual(page.properties, {
    title: 'LYA storage check · Harbor garden',
  });
  assert.equal(
    page.content,
    '# Harbor garden\n\nThe sample garden uses blue planters.\n\nNext step — Label the seedlings.\n\nRevision 1'
  );
  assert.doesNotMatch(page.content, /https?:\/\/|\[[^\]]*\]\([^)]+\)/i);
});

test('renderTelegramReply builds the /note harbor plain text reply', () => {
  const reply = renderTelegramReply(SAMPLE_NOTE);
  assert.equal(
    reply,
    '/note harbor — Harbor garden (rev 1)\nThe sample garden uses blue planters.\nNext step — Label the seedlings.'
  );
});

test('rejects extra user fields, altered contents, and invalid shapes', () => {
  assert.throws(
    () => renderObsidianNote({ ...SAMPLE_NOTE, userSecret: 'do-not-copy' }),
    TypeError
  );
  assert.throws(
    () => renderNotionDraftPayload({ ...SAMPLE_NOTE, [Symbol('extra')]: 'secret' }),
    TypeError
  );
  assert.throws(
    () => renderNotionDraftPayload({ ...SAMPLE_NOTE, summary: 'https://example.com' }),
    RangeError
  );
  assert.throws(
    () => renderTelegramReply({ id: 'harbor', revision: 1, title: 'Harbor garden', summary: 'x' }),
    TypeError
  );
  assert.throws(() => assertSampleRecord(null), TypeError);
  assert.throws(() => assertSampleRecord([]), TypeError);
  assert.throws(() => assertSampleRecord(Object.create(SAMPLE_NOTE)), TypeError);
});

test('only an exact configured owner can see the fixed sample in private chat', async () => {
  const request = {from: {id: 41}, chat: {id: 41, type: 'private'}, text: '/note harbor'};
  const sent = [];
  const adapter = {owner: async () => 41, revision: async () => 1, send: async payload => sent.push(payload)};
  for (const change of [
    {chat: {type: 'group', id: 41}}, {chat: {type: 'private', id: 42}},
    {from: {id: 41, is_bot: true}}, {from: {id: 42}}, {text: '/note personal'},
    {text: '/note harbor\nprivate'}, {text: 'private'}, {text: null},
  ]) await receive({...request, ...change}, adapter);
  for (const id of [42, '41', 0, null]) await receive(request, {...adapter, owner: async () => id});
  await receive(request, {...adapter, owner: async () => { throw Error('unavailable'); }});
  assert.equal(sent.length, 0);
  await receive(request, adapter);
  assert.deepEqual(sent, [{chat_id: 41, text: renderTelegramReply(), protect_content: true}]);
  await receive({...request, text: '/start'}, adapter);
  assert.match(sent[1].text, /\/note harbor/);
});

test('untrusted accessors are rejected without evaluating them', () => {
  let called = false;
  const note = {...SAMPLE_NOTE, get title() { called = true; return 'private'; }};
  assert.throws(() => renderNotionDraftPayload(note), RangeError);
  assert.equal(called, false);
});
