import test from 'node:test';
import assert from 'node:assert/strict';
import { matchesSamplePage, onlyChild } from './notion_target.mjs';

const ID = 'abc11111-2222-4333-8444-555555555555';
const PID = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';
const TITLE = 'Pilot Sample';
const ANN = { bold: false, italic: false, strikethrough: false, underline: false, code: false, color: 'default' };

const mkPage = (o = {}) => JSON.parse(JSON.stringify({
  object: 'page', id: ID, in_trash: false, public_url: null,
  parent: { type: 'workspace', workspace: true },
  properties: {
    title: {
      id: 'title', type: 'title',
      title: [{ type: 'text', text: { content: TITLE, link: null }, href: null, plain_text: TITLE, annotations: ANN }],
    },
  },
  ...o,
}));

const mkList = (o = {}) => JSON.parse(JSON.stringify({
  object: 'list', type: 'block', block: {}, has_more: false, next_cursor: null,
  results: [{ object: 'block', id: PID, type: 'paragraph' }],
  ...o,
}));

test('matchesSamplePage accepts valid workspace and page_id parents', () => {
  assert.equal(matchesSamplePage(mkPage({ is_locked: false, archived: false }), ID.toUpperCase(), TITLE), true);
  assert.equal(matchesSamplePage(mkPage({ parent: { type: 'page_id', page_id: PID.toUpperCase() } }), ID, TITLE), true);
  const min = mkPage();
  delete min.properties.title.title[0].annotations;
  delete min.properties.title.title[0].plain_text;
  assert.equal(matchesSamplePage(min, ID, TITLE), true);
});

test('matchesSamplePage rejects invalid metadata, parent, title, and shapes', () => {
  const span = (s) => ({ properties: { title: { id: 'title', type: 'title', title: [s] } } });
  const bad = [
    mkPage({ custom_page: {} }), mkPage({ object: 'database' }), mkPage({ id: 'bad' }), mkPage({ in_trash: true }),
    mkPage({ public_url: 'https://example.invalid' }), mkPage({ public_url: undefined }),
    mkPage({ archived: true }), mkPage({ is_locked: true }),
    mkPage({ parent: { type: 'database_id', database_id: PID } }),
    mkPage({ parent: { type: 'page_id', page_id: ID.toUpperCase() } }),
    mkPage({ properties: { title: mkPage().properties.title, extra: {} } }),
    mkPage({ properties: { title: { id: 'x', type: 'title', title: [] } } }),
    mkPage(span({ type: 'text', text: { content: TITLE }, equation: {} })),
    mkPage(span({ type: 'mention', text: { content: TITLE } })),
    mkPage(span({ type: 'text', text: { content: TITLE, link: { url: 'https://example.invalid' } } })),
    mkPage(span({ type: 'text', text: { content: TITLE }, href: 'https://example.invalid' })),
    mkPage(span({ type: 'text', text: { content: TITLE }, annotations: { bold: true } })),
    mkPage(span({ type: 'text', text: { content: TITLE }, plain_text: 'Other' })),
    null, [], 'bad',
  ];
  for (const p of bad) assert.equal(matchesSamplePage(p, ID, TITLE), false);
  assert.equal(matchesSamplePage(mkPage(), 'bad-uuid', TITLE), false);
});

test('onlyChild returns single block or null on invalid payloads', () => {
  assert.deepEqual(onlyChild(mkList()), { object: 'block', id: PID, type: 'paragraph' });
  const bad = [
    mkList({ object: 'page' }), mkList({ type: 'page' }), mkList({ block: null }),
    mkList({ has_more: true }), mkList({ next_cursor: 'cur' }), mkList({ results: [] }),
    mkList({ results: [{ object: 'block' }, { object: 'block' }] }),
    mkList({ results: [{ object: 'page' }] }), null, [], 42,
  ];
  for (const p of bad) assert.equal(onlyChild(p), null);
});
