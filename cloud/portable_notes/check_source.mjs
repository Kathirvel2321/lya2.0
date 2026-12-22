import test from 'node:test';
import assert from 'node:assert/strict';
import { linkSync, mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { renderObsidianNote, sampleRevision } from './tgcloud/lib/sample.js';
import { readSample } from './vault_source.mjs';

const note = (rev) => renderObsidianNote(sampleRevision(rev)).content;
const dirLink = process.platform === 'win32' ? 'junction' : 'dir';

function withVault(fn) {
  const root = mkdtempSync(join(realpathSync.native(tmpdir()), 'vault-src-'));
  const vault = join(root, 'vault');
  const proj = join(vault, 'Projects');
  mkdirSync(proj, { recursive: true });
  try { fn({ root, vault, proj, file: join(proj, 'harbor.md') }); }
  finally { rmSync(root, { recursive: true, force: true }); }
}

function assertFails(fn, secret) {
  assert.throws(fn, (err) => {
    assert.equal(err.message, 'Invalid vault sample');
    if (secret) assert.ok(!err.message.includes(secret));
    return true;
  });
}

test('reads valid revision 1 LF and revision 2 CRLF as canonical LF', () => {
  withVault(({ vault, file }) => {
    writeFileSync(file, note(1), 'utf8');
    assert.equal(readSample(vault, 1), note(1));
    writeFileSync(file, note(2).replace(/\n/g, '\r\n'), 'utf8');
    assert.equal(readSample(vault, 2), note(2));
  });
});

test('revision 3 returns null only when file is absent in valid parent', () => {
  withVault(({ root, vault, proj, file }) => {
    assert.equal(readSample(vault, 3), null);
    writeFileSync(file, note(1), 'utf8');
    assertFails(() => readSample(vault, 3), 'harbor.md');
    rmSync(proj, { recursive: true, force: true });
    assertFails(() => readSample(vault, 3), vault);
    const target = join(root, 'other');
    mkdirSync(target);
    symlinkSync(target, proj, dirLink);
    assertFails(() => readSample(vault, 3));
  });
});

test('rejects invalid revisions, traversal, unknown content, utf8, size, types', () => {
  withVault(({ vault, file }) => {
    writeFileSync(file, note(1), 'utf8');
    for (const bad of [0, 4, '1', null, 1.5]) assertFails(() => readSample(vault, bad));
    assertFails(() => readSample('relative/vault', 1));
    assertFails(() => readSample(`${vault}/../vault`, 1));
    writeFileSync(file, 'unexpected secret text', 'utf8');
    assertFails(() => readSample(vault, 1), 'unexpected');
    writeFileSync(file, Buffer.from([0xff, 0xfe, 0x80]));
    assertFails(() => readSample(vault, 1));
    writeFileSync(file, 'a'.repeat(4097), 'utf8');
    assertFails(() => readSample(vault, 1));
    rmSync(file);
    mkdirSync(file);
    assertFails(() => readSample(vault, 1));
  });
});

test('rejects vault directory aliases', () => {
  withVault(({root, vault, file}) => {
    writeFileSync(file, note(1), 'utf8');
    const link = join(root, 'alias');
    symlinkSync(vault, link, dirLink);
    assertFails(() => readSample(link, 1));
  });
});

for (const kind of ['hard link', 'symlink']) {
  test('rejects a file ' + kind, t => {
    withVault(({root, vault, file}) => {
      const target = join(root, 'target.md');
      writeFileSync(target, note(1), 'utf8');
      try {
        if (kind === 'hard link') linkSync(target, file);
        else symlinkSync(target, file, 'file');
      } catch (error) {
        if (error.code === 'EPERM' || error.code === 'EACCES') return t.skip('Link creation denied');
        throw error;
      }
      assertFails(() => readSample(vault, 1));
      assertFails(() => readSample(vault, 3));
    });
  });
}
