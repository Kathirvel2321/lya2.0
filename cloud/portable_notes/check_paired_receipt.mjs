import test from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { initReceipt, beginReceipt, finishReceipt, readReceipt } from './paired_receipt.mjs';

function setupDb(desired = 0, confirmed = 0, retryAt = 0, blocked = 0) {
  const db = new DatabaseSync(':memory:');
  db.exec(
    'CREATE TABLE progress(id INTEGER PRIMARY KEY, desired INTEGER, confirmed INTEGER, retry_at INTEGER, blocked INTEGER) STRICT;'
  );
  db.prepare(
    'INSERT INTO progress(id, desired, confirmed, retry_at, blocked) VALUES(1, ?, ?, ?, ?)'
  ).run(desired, confirmed, retryAt, blocked);
  initReceipt(db);
  return db;
}

test('init and readReceipt exact shape on unconfirmed queue', (t) => {
  const db = setupDb(1, 0, 0, 0);
  t.after(() => db.close());

  const r = readReceipt(db);
  assert.deepEqual(Object.keys(r), [
    'desired',
    'confirmed',
    'retryAt',
    'blocked',
    'revision',
    'attempt',
    'state',
  ]);
  assert.deepEqual(r, {
    desired: 1,
    confirmed: 0,
    retryAt: 0,
    blocked: 0,
    revision: 0,
    attempt: 0,
    state: 'unknown',
  });
  assert.equal(Number.isInteger(r.blocked), true);
  assert.equal(beginReceipt(db, 1), 0);
});

test('begin and finish transitions across allowed states', (t) => {
  const db = setupDb(1, 1, 0, 0);
  t.after(() => db.close());

  assert.equal(beginReceipt(db, 1), 1);
  assert.equal(readReceipt(db).state, 'uncertain');
  assert.equal(finishReceipt(db, 1, 1, 'retry'), true);
  assert.equal(readReceipt(db).state, 'retry');

  assert.equal(beginReceipt(db, 1), 2);
  assert.equal(finishReceipt(db, 1, 2, 'confirmed'), true);

  db.prepare('UPDATE progress SET desired = 2, confirmed = 2 WHERE id = 1').run();
  assert.equal(beginReceipt(db, 2), 3);
  assert.equal(finishReceipt(db, 2, 3, 'superseded'), true);

  db.prepare('UPDATE progress SET desired = 3, confirmed = 3 WHERE id = 1').run();
  assert.equal(beginReceipt(db, 3), 4);
  assert.equal(finishReceipt(db, 3, 4, 'blocked'), true);

  assert.deepEqual(readReceipt(db), {
    desired: 3,
    confirmed: 3,
    retryAt: 0,
    blocked: 0,
    revision: 3,
    attempt: 4,
    state: 'blocked',
  });
});

test('rejects stale reply from earlier attempt', (t) => {
  const db = setupDb(1, 1, 0, 0);
  t.after(() => db.close());

  const a1 = beginReceipt(db, 1);
  const a2 = beginReceipt(db, 1);
  assert.equal(a1, 1);
  assert.equal(a2, 2);

  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);
  assert.equal(readReceipt(db).state, 'uncertain');
  assert.equal(readReceipt(db).attempt, 2);

  assert.equal(finishReceipt(db, 1, a2, 'confirmed'), true);
  assert.equal(readReceipt(db).state, 'confirmed');
});

test('rejects finish and begin when revision changes', (t) => {
  const db = setupDb(1, 1, 0, 0);
  t.after(() => db.close());

  const a1 = beginReceipt(db, 1);
  assert.equal(a1, 1);

  db.prepare('UPDATE progress SET desired = 2 WHERE id = 1').run();
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);
  assert.equal(beginReceipt(db, 2), 0);

  db.prepare('UPDATE progress SET confirmed = 2 WHERE id = 1').run();
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);
  assert.equal(beginReceipt(db, 1), 0);

  const a2 = beginReceipt(db, 2);
  assert.equal(a2, 2);
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);
  assert.equal(finishReceipt(db, 2, a2, 'confirmed'), true);
});

test('rejects begin and finish when blocked or retry_at is nonzero', (t) => {
  const blockedDb = setupDb(1, 1, 0, 1);
  t.after(() => blockedDb.close());
  assert.equal(beginReceipt(blockedDb, 1), 0);

  const retryDb = setupDb(1, 1, 500, 0);
  t.after(() => retryDb.close());
  assert.equal(beginReceipt(retryDb, 1), 0);

  const db = setupDb(1, 1, 0, 0);
  t.after(() => db.close());
  const a1 = beginReceipt(db, 1);
  assert.equal(a1, 1);

  db.prepare('UPDATE progress SET blocked = 1 WHERE id = 1').run();
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);
  assert.equal(readReceipt(db).blocked, 1);
  assert.equal(readReceipt(db).state, 'uncertain');

  db.prepare('UPDATE progress SET blocked = 0, retry_at = 1000 WHERE id = 1').run();
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);

  db.prepare('UPDATE progress SET retry_at = 0 WHERE id = 1').run();
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), true);
});

test('rejects double finish', (t) => {
  const db = setupDb(1, 1, 0, 0);
  t.after(() => db.close());

  const a1 = beginReceipt(db, 1);
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), true);
  assert.equal(finishReceipt(db, 1, a1, 'confirmed'), false);
  assert.equal(finishReceipt(db, 1, a1, 'retry'), false);
  assert.equal(finishReceipt(db, 1, a1, 'superseded'), false);
  assert.equal(readReceipt(db).state, 'confirmed');
});

test('rejects invalid inputs without mutating state', (t) => {
  const db = setupDb(0, 0, 0, 0);
  t.after(() => db.close());

  for (const badRev of [0, -1, 4, 1.5, '1', null, undefined, NaN]) {
    assert.equal(beginReceipt(db, badRev), 0);
  }
  assert.deepEqual(readReceipt(db), {
    desired: 0,
    confirmed: 0,
    retryAt: 0,
    blocked: 0,
    revision: 0,
    attempt: 0,
    state: 'unknown',
  });

  db.prepare('UPDATE progress SET desired = 1, confirmed = 1 WHERE id = 1').run();
  assert.equal(finishReceipt(db, 1, 1, 'confirmed'), false);

  const a1 = beginReceipt(db, 1);
  assert.equal(a1, 1);

  for (const badRev of [0, -1, 4, 1.5, '1', NaN]) {
    assert.equal(finishReceipt(db, badRev, a1, 'confirmed'), false);
  }
  for (const badAttempt of [0, -1, 1.5, '1', Infinity, NaN]) {
    assert.equal(finishReceipt(db, 1, badAttempt, 'confirmed'), false);
  }
  for (const badState of ['unknown', 'uncertain', 'done', '', null, 123]) {
    assert.equal(finishReceipt(db, 1, a1, badState), false);
  }

  assert.deepEqual(readReceipt(db), {
    desired: 1,
    confirmed: 1,
    retryAt: 0,
    blocked: 0,
    revision: 1,
    attempt: 1,
    state: 'uncertain',
  });
});

test('re-init is idempotent and preserves existing state', (t) => {
  const db = setupDb(2, 2, 0, 0);
  t.after(() => db.close());

  const a1 = beginReceipt(db, 2);
  assert.equal(finishReceipt(db, 2, a1, 'confirmed'), true);

  initReceipt(db);
  assert.deepEqual(readReceipt(db), {
    desired: 2,
    confirmed: 2,
    retryAt: 0,
    blocked: 0,
    revision: 2,
    attempt: 1,
    state: 'confirmed',
  });
});
