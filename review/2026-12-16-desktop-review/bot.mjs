// Loaded by a test process before review_worker. Never contact a provider.
import assert from 'node:assert/strict';
import {review, setup, values, key, enable, sent} from '../../cloud/portable_notes/offline_bot.mjs';

const mode = process.env.REVIEW_FIXTURE;
let count = 0;
setup();
globalThis.fetch = async (url, options) => {
  assert.equal(url, 'https://cloud.telegram.org/app123/manage/run');
  assert.equal(options.headers.Authorization, 'Bearer app123:SAMPLE');
  const {module, args} = JSON.parse(options.body);
  assert.equal(module, 'tasks/reviewProposal');
  assert.equal(args.ownerId, 41);
  assert.ok(['review-1', 'review-2'].includes(args.operation));
  const base = Number(args.operation.at(-1));
  count++;
  assert.ok(count <= 2);
  values.set(key, base);
  if (mode === 'revoked' && count === 2) values.set(enable, 'revoked');
  if (mode === 'lost' && count === 2) throw Error('SAMPLE');
  values.set('notes:harbor:proposal:' + base, mode === 'remove' || (mode === 'changed' && count === 2) ? 3 : 2);
  const result = await review(args);
  assert.equal(sent.length, 0);
  return Response.json({ok: true, result: {result}});
};
