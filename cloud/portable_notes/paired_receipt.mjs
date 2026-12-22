const FINISH_STATES = new Set(['confirmed', 'retry', 'blocked', 'superseded']);

function assertDb(db) {
  if (!db || typeof db.exec !== 'function' || typeof db.prepare !== 'function') {
    throw new TypeError('db must be a node:sqlite DatabaseSync instance');
  }
}

const isValidRevision = (rev) => Number.isInteger(rev) && rev >= 1 && rev <= 3;

export function initReceipt(db) {
  assertDb(db);
  db.exec(`
    CREATE TABLE IF NOT EXISTS receipt(
      id INTEGER PRIMARY KEY CHECK(id = 1),
      revision INTEGER NOT NULL CHECK(revision BETWEEN 0 AND 3),
      attempt INTEGER NOT NULL CHECK(attempt BETWEEN 0 AND 9007199254740991),
      state TEXT NOT NULL CHECK(state IN ('unknown', 'uncertain', 'confirmed', 'retry', 'blocked', 'superseded'))
    ) STRICT;
  `);
  db.prepare(
    "INSERT OR IGNORE INTO receipt(id, revision, attempt, state) VALUES(1, 0, 0, 'unknown')"
  ).run();
}

export function beginReceipt(db, revision) {
  assertDb(db);
  if (!isValidRevision(revision)) return 0;
  const row = db.prepare(`
    UPDATE receipt
    SET revision = ?, attempt = attempt + 1, state = 'uncertain'
    WHERE id = 1 AND attempt < 9007199254740991
      AND EXISTS (
        SELECT 1 FROM progress
        WHERE id = 1 AND desired = ? AND confirmed = ? AND blocked = 0 AND retry_at = 0
      )
    RETURNING attempt
  `).get(revision, revision, revision);
  return row ? Number(row.attempt) : 0;
}

export function finishReceipt(db, revision, attempt, state) {
  assertDb(db);
  if (
    !isValidRevision(revision) ||
    !Number.isSafeInteger(attempt) ||
    attempt < 1 ||
    typeof state !== 'string' ||
    !FINISH_STATES.has(state)
  ) {
    return false;
  }
  const res = db.prepare(`
    UPDATE receipt
    SET state = ?
    WHERE id = 1
      AND revision = ?
      AND attempt = ?
      AND state = 'uncertain'
      AND EXISTS (
        SELECT 1 FROM progress
        WHERE id = 1 AND desired = ? AND confirmed = ? AND blocked = 0 AND retry_at = 0
      )
  `).run(state, revision, attempt, revision, revision);
  return Number(res.changes) === 1;
}

export function readReceipt(db) {
  assertDb(db);
  const row = db.prepare(`
    SELECT
      p.desired AS desired,
      p.confirmed AS confirmed,
      p.retry_at AS retryAt,
      p.blocked AS blocked,
      r.revision AS revision,
      r.attempt AS attempt,
      r.state AS state
    FROM progress p
    INNER JOIN receipt r ON r.id = p.id
    WHERE p.id = 1
  `).get();
  if (!row) throw Error('Missing paired receipt.');
  return {...row};
}

// Only sanitized metadata goes to the local controller. A recorded receipt
// describes a past reply, never current reachability or a phone read.
export function snapshot(db) {
  const present = db.prepare("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='receipt'").get();
  const entry = present ? readReceipt(db) : {
    ...db.prepare('SELECT desired, confirmed, retry_at AS retryAt, blocked FROM progress WHERE id=1').get(),
    revision: 0, attempt: 0, state: 'unknown',
  };
  const {desired, confirmed, retryAt, blocked, revision, attempt, state: telegramState} = entry;
  if (![desired, confirmed, retryAt, revision, attempt].every(n => Number.isSafeInteger(n) && n >= 0) ||
      ![0, 1].includes(blocked) || desired > 3 || confirmed > desired || revision > confirmed ||
      (revision === 0) !== (attempt === 0) || (attempt === 0) !== (telegramState === 'unknown') ||
      (!FINISH_STATES.has(telegramState) && !['unknown', 'uncertain'].includes(telegramState))) {
    throw Error('Inconsistent handoff metadata.');
  }
  const state = blocked ? 'notion_blocked'
    : desired === 0 ? 'empty'
    : retryAt > Date.now() ? 'notion_waiting'
    : retryAt || confirmed !== desired ? 'notion_pending'
    : revision !== desired ? 'telegram_pending'
    : telegramState === 'confirmed' ? 'recorded' : 'telegram_' + telegramState;
  return {state, desired, notionConfirmed: confirmed, retryAt, telegramRevision: revision, telegramState, attempt};
}
