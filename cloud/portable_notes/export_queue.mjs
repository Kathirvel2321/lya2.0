// One durable, coalescing export queue per explicitly initialized synthetic block.
import {DatabaseSync} from 'node:sqlite';
import {initReceipt, beginReceipt, finishReceipt, snapshot} from './paired_receipt.mjs';
import {lstatSync, mkdirSync, realpathSync} from 'node:fs';
import {join, relative, resolve} from 'node:path';
import {sampleRevision, renderObsidianNote} from './tgcloud/lib/sample.js';

const LIMIT = 6;

function database(path, create, readOnly = false) {
  if (!create) {
    const file = lstatSync(path);
    if (!file.isFile() || file.nlink !== 1) throw Error('Unexpected export state file.');
  }
  const db = new DatabaseSync(path, {readOnly});
  db.exec('PRAGMA trusted_schema=OFF; PRAGMA busy_timeout=1000');
  if (!readOnly) db.exec('PRAGMA synchronous=FULL');
  return db;
}

export function readPairedStatus(directory, destination) {
  const db = database(join(directory, 'status.sqlite'), false, true);
  try {
    db.exec('BEGIN');
    const binding = db.prepare('SELECT destination FROM progress WHERE id=1').get();
    if (binding?.destination !== destination) throw Error('Export destination mismatch.');
    return snapshot(db);
  } finally {
    db.close();
  }
}

function transaction(db, update) {
  db.exec('BEGIN IMMEDIATE');
  try {
    const value = update();
    db.exec('COMMIT');
    return value;
  } catch (error) {
    db.exec('ROLLBACK');
    throw error;
  }
}

export function openExport({directory, adapter, approved, syntheticOnly, create = false, clock = Date.now}) {
  if (approved !== true || syntheticOnly !== true || typeof create !== 'boolean' ||
      !/^[a-f0-9]{64}$/.test(adapter?.destination) || typeof adapter.publish !== 'function') {
    throw Error('Only an explicitly approved sample destination is permitted.');
  }
  const root = resolve(directory);
  if (create) mkdirSync(root, {mode: 0o700});
  if (relative(root, realpathSync.native(root)) !== '' || !lstatSync(root).isDirectory()) {
    throw Error('Invalid state directory.');
  }
  const gate = join(root, 'worker.sqlite');
  const db = database(join(root, 'status.sqlite'), create);
  const row = () => db.prepare('SELECT * FROM progress WHERE id=1').get();
  try {
    if (create) {
      database(gate, true).close();
      db.exec(`CREATE TABLE progress(
        id INTEGER PRIMARY KEY CHECK(id=1), destination TEXT NOT NULL,
        desired INTEGER NOT NULL DEFAULT 0 CHECK(desired BETWEEN 0 AND 3),
        confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed BETWEEN 0 AND desired),
        attempted INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
        retry_at INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0
      ) STRICT`);
      db.prepare('INSERT INTO progress(id, destination) VALUES(1, ?)').run(adapter.destination);
    }
    if (row()?.destination !== adapter.destination) throw Error('Export destination mismatch.');
    if (adapter.paired === true) transaction(db, () => initReceipt(db));
  } catch (error) {
    db.close();
    throw error;
  }

  function status() {
    const {desired, confirmed, retry_at, blocked, failures} = row();
    const state = blocked ? 'blocked' : desired === 0 ? 'empty' : retry_at > clock() ? 'waiting'
      : desired === confirmed && !retry_at ? 'confirmed' : 'pending';
    return {state, desired, confirmed, failures, retryAt: retry_at};
  }

  function stage(revision, markdown, approval) {
    const note = sampleRevision(revision);
    if (approval !== true || markdown !== (note ? renderObsidianNote(note).content : null)) {
      throw Error('Expected the approved synthetic Markdown or an explicit removal.');
    }
    return transaction(db, () => {
      const {desired} = row();
      if (revision === desired) return status();
      if (revision !== desired + 1 && !(revision === 3 && desired === 1)) {
        throw Error('Stale or out-of-order revision.');
      }
      db.prepare('UPDATE progress SET desired=? WHERE id=1').run(revision);
      return status();
    });
  }

  // A separate SQLite writer lock spans only delivery. Local staging and status
  // stay available while the network is slow. Process exit releases the lock.
  async function deliver() {
    const worker = database(gate, false);
    try {
      worker.exec('PRAGMA busy_timeout=0');
      try {
        worker.exec('BEGIN IMMEDIATE');
      } catch (error) {
        if (error.errcode === 5) return {...status(), state: 'busy'};
        throw error;
      }
      const current = status();
      if (current.state !== 'pending' &&
          !(current.state === 'confirmed' && adapter.recheckConfirmed === true)) return current;
      const {confirmed, desired, attempted} = row();
      const beforePatch = () => {
        const mark = db.prepare('UPDATE progress SET attempted=attempted | ? WHERE id=1 AND desired=?');
        return mark.run(1 << desired, desired).changes === 1;
      };
      let outcome;
      try {
        outcome = await adapter.publish({confirmed, desired, attempted, beforePatch});
      } catch {
        outcome = {status: 'retry', retryAfter: 1};
      }
      return transaction(db, () => {
        if (outcome.status === 'confirmed') {
          db.prepare('UPDATE progress SET confirmed=?, failures=0, retry_at=0, blocked=0 WHERE id=1').run(desired);
        } else if (outcome.status === 'retry') {
          const failures = row().failures + 1;
          const wait = Math.max(2 ** (failures - 1), outcome.retryAfter);
          const deadline = clock() + wait * 1000;
          db.prepare('UPDATE progress SET failures=?, retry_at=?, blocked=? WHERE id=1')
            .run(failures, deadline, Number(failures >= LIMIT));
        } else if (outcome.status !== 'superseded') {
          db.exec('UPDATE progress SET blocked=1 WHERE id=1');
        }
        return status();
      });
    } finally {
      worker.close();
    }
  }

  function resume(approval) {
    if (approval !== true) throw Error('Review the blocked destination before retrying.');
    db.exec('UPDATE progress SET failures=0, blocked=0 WHERE id=1 AND blocked=1');
    return status();
  }

  const api = {status, stage, deliver, resume, close: () => db.close()};
  if (adapter.paired === true) {
    api.beginReceipt = revision => beginReceipt(db, revision);
    api.finishReceipt = (revision, attempt, state) => finishReceipt(db, revision, attempt, state);
  }
  return api;
}
