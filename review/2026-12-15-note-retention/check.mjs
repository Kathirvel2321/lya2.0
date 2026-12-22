// Run only the disposable rehearsal, with an in-memory bot and fake destinations.
import assert from 'node:assert/strict';
import {rehearse} from '../../cloud/portable_notes/rehearse.mjs';
import {ask, control, kv, sent, values, key, enable} from '../../cloud/portable_notes/offline_bot.mjs';
import {propose, readProposal} from '../../cloud/portable_notes/proposals/lib/proposal.js';

if (process.argv.length !== 2) throw Error('No arguments accepted.');
globalThis.fetch = async () => { throw Error('Live fetch forbidden.'); };

async function audit(phoneChanges) {
  const result = await rehearse({phoneChanges});
  assert.equal(result.liveServices, false);
  assert.equal(result.finalAccess, 'revoked');
  assert.deepEqual(result.steps.map(s => s.simulatedNotion), Array(3).fill('confirmed'));
  assert.equal(result.steps[2].localReadback, 'Removed');
  assert.equal(sent.length, 3);
  assert.match(sent[0].text, /blue planters/);
  assert.match(sent[1].text, /green planters/);
  assert.equal(sent[2].text, 'This sample note was removed.');
  assert.ok(sent.every(message => message.protect_content === true && message.chat_id === 41));

  const expected = new Map([['owner_id', 41], [enable, 'revoked'], [key, 3]]);
  if (phoneChanges) {
    expected.set('notes:harbor:proposal:1', 2);
    expected.set('notes:harbor:proposal:2', 3);
  }
  assert.deepEqual(values, expected);
  const prior = structuredClone(sent);
  for (const ownerId of [41, 98]) {
    await ask(ownerId);
    for (const base of [1, 2]) {
      assert.equal(await readProposal(kv, ownerId, base), null);
      assert.equal(await propose({
        from: {id: ownerId, is_bot: false}, chat: {id: ownerId, type: 'private'},
        text: '/suggest harbor remove ' + base,
      }, kv), null);
    }
    const manage = operation => control({operation, ownerId, approved: true, syntheticOnly: true});
    assert.equal(await manage('enable'), 'blocked');
    assert.equal(await manage('inspect'), ownerId === 41 ? 'revoked' : 'blocked');
  }
  assert.deepEqual(values, expected);
  assert.deepEqual(sent, prior);
  return {
    phoneChanges, retainedKeys: values.size, ownerIdRetained: values.has('owner_id'),
    revision: values.get(key), access: values.get(enable),
    proposalCount: [...values.keys()].filter(k => k.startsWith('notes:harbor:proposal:')).length,
    earlierNoteRepliesInFakeOutbox: prior.length - 1, newRepliesAfterRevocation: sent.length - prior.length,
  };
}

const runs = [];
for (const suggestions of [false, true]) runs.push(await audit(suggestions));
console.log(JSON.stringify({liveServices: false, runs}, null, 2));
