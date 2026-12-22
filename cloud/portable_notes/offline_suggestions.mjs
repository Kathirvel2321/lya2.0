// Disposable Windows rehearsal. All requests use generated identities and a local SDK.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {reviewPhoneChange} from './phone_review.mjs';
import {review, values, key, enable} from './offline_bot.mjs';
import {stageBotProject, reviewSources} from './stage_bot.mjs';
import {inspectHandoff} from './vault_delivery.mjs';
import {renderObsidianNote, sampleRevision} from './tgcloud/lib/sample.js';

const probe = readFileSync(new URL('./cold_probe.mjs', import.meta.url), 'utf8');

function simulate(cwd, text) {
  const child = spawnSync(process.execPath, ['--permission', '--allow-fs-read=' + cwd,
    '--input-type=module', '--eval', probe], {
    cwd, windowsHide: true, timeout: 15000, encoding: 'utf8',
    env: process.platform === 'win32' ? {SystemRoot: process.env.SystemRoot} : {},
    input: JSON.stringify({operation: 'suggest', state: [...values], text}),
  });
  assert.equal(child.status, 0, child.stderr);
  const {state, sent} = JSON.parse(child.stdout);
  values.clear();
  for (const [k,v] of state) values.set(k, v);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].protect_content, true);
  assert.equal(sent[0].chat_id, 41);
  return sent[0].text;
}

export async function preparePhone(home, route, telegram) {
  const cwd = await stageBotProject(home, 'suggestions');
  const expected = await reviewSources();
  const fetchImpl = async (url, request) => {
    const body = JSON.parse(request.body);
    assert.equal(url, 'https://cloud.telegram.org/' + telegram.appId + '/manage/run');
    assert.equal(body.module, 'tasks/reviewProposal');
    assert.deepEqual(body.sources, expected);
    assert.equal(request.headers.Authorization, 'Bearer ' + telegram.token);
    return Response.json({ok: true, result: {result: await review(body.args)}});
  };
  return async function change(target) {
    const base = target - 1;
    const operator = {...telegram, operation: 'review-' + base, ownerId: '41',
      approved: true, noChargeConfirmed: true, syntheticOnly: true};
    const reviewWith = approve => reviewPhoneChange(route, operator, {fetchImpl, approve});
    const text = target === 2 ? '/suggest harbor green 1' : '/suggest harbor remove 2';
    assert.match(simulate(cwd, text), /desktop review/);
    assert.match(simulate(cwd, '/note harbor'), base === 1 ? /blue planters/ : /green planters/);
    assert.equal(inspectHandoff(route).state, 'recorded');
    assert.equal(await reviewWith(() => false), 'declined');
    assert.equal(inspectHandoff(route).state, 'recorded');
    const preview = (p) => {
      assert.equal(p.base, base);
      assert.equal(p.target, target);
      assert.equal(p.current, renderObsidianNote(sampleRevision(base)).content);
      assert.equal(p.replacement, target === 3 ? null : renderObsidianNote(sampleRevision(2)).content);
      return true;
    };
    assert.equal(await reviewWith(preview), 'local_change');
    assert.equal(values.get(key), base);
    assert.equal(values.get(enable), true);
    assert.equal(inspectHandoff(route).state, 'source_changed');
    return {base, target, declinedFirst: true, acceptedLocally: true, publishedBeforeDelivery: base};
  };
}
