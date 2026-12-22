import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {retry} from './handlers.mjs';

const observations = JSON.parse(fs.readFileSync(new URL('./windows.json', import.meta.url), 'utf8'));

test('recorded immediate retry responses trigger sign-in despite verified session', async () => {
  assert.equal(observations.length, 4);
  for (const row of observations) {
    assert.equal(row.session_verified, true);
    assert.equal(row.immediate_text_status, 403);
    assert.deepEqual(await retry(row.immediate_text_status),
      {state: 'locked', authShown: true, chatHidden: true, composerHidden: true, signIn: true});
  }
});

test('hypothetical conflict keeps the composer open without resending', async () => {
  assert.deepEqual(await retry(409),
    {state: 'paused', authShown: false, chatHidden: false, composerHidden: false, signIn: false});
});

test('genuine sign-in failures still lock, and a successful response stays in chat', async () => {
  for (const code of [401, 403]) assert.equal((await retry(code)).state, 'locked');
  assert.deepEqual(await retry(200),
    {state: 'ready', authShown: false, chatHidden: false, composerHidden: false, signIn: false});
});
