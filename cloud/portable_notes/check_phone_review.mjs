import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {deliverFromVault, inspectHandoff} from './vault_delivery.mjs';
import {reviewPhoneChange} from './phone_review.mjs';
import {review, values, enable, setup, task} from './offline_bot.mjs';
import {samplePage, blockResponse} from './offline_notion.mjs';
import {renderObsidianNote, sampleRevision, notionParagraph} from './tgcloud/lib/sample.js';
import {rehearse} from './rehearse.mjs';

async function fixture(t) {
  const root = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-phone-review-'));
  t.after(() => rmSync(root, {recursive: true, maxRetries: 3}));
  const vault = join(root, 'vault');
  const directory = join(root, 'queue');
  const pageId = '11111111-1111-4111-8111-111111111111';
  const blockId = '22222222-2222-4222-8222-222222222222';
  const telegram = {appId: 'app123', token: 'app123:SAMPLE'};
  const route = {vault, directory, pageId, blockId, approved: true, syntheticOnly: true, appId: telegram.appId};
  const operator = {...telegram, approved: true, syntheticOnly: true, noChargeConfirmed: true,
    operation: 'review-1', ownerId: '41'};
  setup();
  mkdirSync(join(vault, 'Projects'), {recursive: true});
  const file = join(vault, 'Projects', 'harbor.md');
  const original = renderObsidianNote(sampleRevision(1)).content;
  writeFileSync(file, original);
  const deliver = create => deliverFromVault({vault, directory, revision: 1, create, resume: false,
    notion: {pageId, blockId, token: 'FAKE'}, telegram, approved: true, syntheticOnly: true}, {
    async fetchImpl(url, options) {
      if (url.includes('/pages/')) return Response.json(samplePage(pageId));
      return blockResponse(options.method, {object: 'block', id: blockId, type: 'paragraph',
        parent: {type: 'page_id', page_id: pageId}, has_children: false, in_trash: false,
        paragraph: {rich_text: [{type: 'text', text: {content: notionParagraph(1)}}]}});
    },
    async run(_exe, args) {
      return {stdout: '< ' + await task(JSON.parse(args.at(-1))) + '  1ms'};
    },
  });
  assert.equal((await deliver(true)).state, 'confirmed');
  const proposal = 'notes:harbor:proposal:1';
  values.set(proposal, 2);
  const calls = [];
  const fetchImpl = async (url, options) => {
    const {args} = JSON.parse(options.body);
    calls.push(args.operation);
    return Response.json({ok: true, result: {result: await review(args)}});
  };
  const decide = (approve, beforeCommit) => reviewPhoneChange(route, operator, {fetchImpl, approve, beforeCommit});
  return {decide, file, proposal, route, operator, calls, deliver, original};
}

test('staged phone correction and removal complete separate local and paired approvals', async () => {
  const result = await rehearse({phoneChanges: true});
  assert.equal(result.liveServices, false);
  assert.equal(result.finalAccess, 'revoked');
  assert.deepEqual(result.suggestions.map(s => s.publishedBeforeDelivery), [1, 2]);
  assert.deepEqual(result.steps.map(s => s.revision), [1, 2, 3]);
});

test('mistyped target, wrong owner, incorrect app and absent consent cannot update the note', async t => {
  const f = await fixture(t);
  for (const change of [{operation: 'review-2'}, {appId: 'app567'}, {noChargeConfirmed: false}]) {
    const original = {...f.operator};
    Object.assign(f.operator, change);
    assert.equal(await f.decide(() => true), 'blocked');
    Object.assign(f.operator, original);
  }
  assert.deepEqual(f.calls, []);
  f.operator.ownerId = '42';
  assert.equal(await f.decide(() => true), 'blocked');
  f.operator.ownerId = '41';
  assert.equal(await f.decide(() => 1), 'declined');
  assert.equal(readFileSync(f.file, 'utf8'), f.original);
});

test('revocation or changed suggestion during desktop approval stops the local edit', async t => {
  const f = await fixture(t);
  assert.equal(await f.decide(() => {values.set(f.proposal, 3); return true;}), 'blocked');
  assert.equal(await f.decide(() => {values.set(enable, 'revoked'); return true;}), 'blocked');
  assert.equal(readFileSync(f.file, 'utf8'), f.original);
  assert.equal(inspectHandoff(f.route).state, 'recorded');
});

test('new send attempt or concurrent local edit invalidates an open review', async t => {
  const f = await fixture(t);
  assert.equal(await f.decide(async () => {await f.deliver(false); return true;}), 'blocked');
  assert.equal(readFileSync(f.file, 'utf8'), f.original);
  assert.equal(await f.decide(() => {writeFileSync(f.file, 'another generated note'); return true;}), 'blocked');
  assert.equal(readFileSync(f.file, 'utf8'), 'another generated note');
});

test('final confirmation binds the frozen preview and rechecks the note after the callback', async t => {
  const f = await fixture(t);
  assert.equal(await f.decide(() => true, 1), 'blocked');
  assert.deepEqual(f.calls, []);
  let preview, final;
  assert.equal(await f.decide(p => {preview = p; return true;}, p => {final = p; return 1;}), 'blocked');
  assert.equal(f.calls.length, 2);
  assert.ok(preview && Object.isFrozen(preview));
  assert.equal(final, preview);
  assert.equal(readFileSync(f.file, 'utf8'), f.original);
  assert.equal(await f.decide(() => true, () => {
    writeFileSync(f.file, 'edited during confirmation');
    return true;
  }), 'blocked');
  assert.equal(readFileSync(f.file, 'utf8'), 'edited during confirmation');
});

test('approved direct removal from revision one stays local pending explicit delivery', async t => {
  const f = await fixture(t);
  values.set(f.proposal, 3);
  assert.equal(await f.decide(p => p.base === 1 && p.target === 3 && p.replacement === null), 'local_change');
  assert.equal(existsSync(f.file), false);
  assert.equal(inspectHandoff(f.route).state, 'source_changed');
  assert.equal(values.get('notes:harbor:revision'), 1);
  assert.equal(await f.decide(() => true), 'blocked');
});
