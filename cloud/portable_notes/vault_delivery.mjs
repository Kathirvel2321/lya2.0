import {createHash} from 'node:crypto';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {lstatSync, realpathSync} from 'node:fs';
import {dirname, isAbsolute, join, relative, resolve, sep} from 'node:path';
import {openSampleSync, recordedStatus} from './sync.mjs';
import {readSample} from './vault_source.mjs';

const fail = () => {throw Error('Invalid synthetic delivery request.');};

function fields(value, allowed) {
  if (!value || Object.getPrototypeOf(value) !== Object.prototype ||
      Reflect.ownKeys(value).length !== allowed.length ||
      !allowed.every(k => Object.getOwnPropertyDescriptor(value, k)?.value !== undefined)) fail();
}

function local(path) {
  if (typeof path !== 'string' || !isAbsolute(path) || /^[\\/]{2}/.test(path) ||
      path.split(/[\\/]/).includes('..') || path !== resolve(path)) fail();
}

function folder(path) {
  const info = lstatSync(path, {bigint: true});
  if (!info.isDirectory() || !info.ino || relative(path, realpathSync.native(path)) !== '') fail();
  return [info.dev, info.ino].map(String);
}

function contains(parent, child) {
  const part = relative(parent, child);
  return !isAbsolute(part) && part !== '..' && !part.startsWith('..' + sep);
}

function source(vault) {
  const binding = [realpathSync.native(vault), ...folder(vault), ...folder(join(vault, 'Projects'))];
  return createHash('sha256').update(JSON.stringify(binding)).digest('hex');
}

// Offline inspection requires the same local folders and provider identifiers.
// No credentials, delivery, migration or implicit approval of a changed source.
export function inspectHandoff(input) {
  fields(input, ['approved', 'syntheticOnly', 'vault', 'directory', 'pageId', 'blockId', 'appId']);
  const {approved, syntheticOnly, vault, directory, pageId, blockId, appId} = input;
  if (approved !== true || syntheticOnly !== true) fail();
  local(vault);
  local(directory);
  if (contains(vault, directory) || contains(directory, vault)) fail();
  folder(directory);
  const sourceId = source(vault);
  const status = recordedStatus(directory, pageId, blockId, appId, sourceId);
  if (status.desired) {
    try {
      readSample(vault, status.desired);
      if (source(vault) !== sourceId) fail();
    } catch {
      return {...status, state: 'source_changed'};
    }
  }
  return status;
}

// A controller must explicitly select a synthetic version. A missing file can
// never trigger removal on its own. No directory discovery or vault writes.
export async function deliverFromVault(input, transport) {
  fields(input, ['approved', 'syntheticOnly', 'create', 'resume', 'vault', 'directory',
                 'revision', 'notion', 'telegram']);
  const {approved, syntheticOnly, create, resume, vault, directory, revision, notion, telegram} = input;
  if (approved !== true || syntheticOnly !== true || typeof create !== 'boolean' ||
      typeof resume !== 'boolean' || ![1, 2, 3].includes(revision) ||
      (create && (revision !== 1 || resume))) fail();
  fields(notion, ['pageId', 'blockId', 'token']);
  fields(telegram, ['appId', 'token']);
  local(vault);
  local(directory);
  if (contains(vault, directory) || contains(directory, vault)) fail();
  folder(create ? dirname(directory) : directory);
  const sourceId = source(vault);
  const content = readSample(vault, revision);
  if (sourceId !== source(vault)) fail();
  let changed = false;
  const verify = () => {
    try {
      if (sourceId !== source(vault) || readSample(vault, revision) !== content) fail();
    } catch {
      changed = true;
      fail();
    }
  };
  const {fetchImpl, run = promisify(execFile), clock} = transport;
  if (typeof fetchImpl !== 'function' || typeof run !== 'function') fail();
  const sync = openSampleSync({directory, sourceId, create, approved, syntheticOnly, notion, telegram}, {
    clock,
    fetchImpl: (...args) => { verify(); return fetchImpl(...args); },
    run: (...args) => { verify(); return run(...args); },
  });
  try {
    const prior = sync.notionStatus();
    if (resume && prior.state !== 'blocked') fail();
    sync.stage(revision, content, true);
    if (resume) sync.resume(true);
    const state = await sync.sync();
    const status = sync.notionStatus();
    try { verify(); } catch { /* An earlier provider write may already have succeeded. */ }
    return {state: changed ? 'source_changed' : state, revision,
            notionState: status.state, notionConfirmed: status.confirmed, retryAt: status.retryAt};
  } finally {
    sync.close();
  }
}
