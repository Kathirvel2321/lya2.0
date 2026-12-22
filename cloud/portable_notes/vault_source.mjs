import { closeSync, constants, fstatSync, lstatSync, openSync, readSync, realpathSync } from 'node:fs';
import { isAbsolute, join, relative } from 'node:path';
import { renderObsidianNote, sampleRevision } from './tgcloud/lib/sample.js';

const MAX_BYTES = 4096;
const MSG = 'Invalid vault sample';
const dec = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });

function fail() {
  throw new Error(MSG);
}

function sameId(a, b) {
  return a.dev === b.dev && a.ino === b.ino && a.nlink === 1n && b.nlink === 1n && a.size === b.size && a.mtimeNs === b.mtimeNs;
}

function assertDir(dir, base, expectedRel) {
  const st = lstatSync(dir, { bigint: true });
  if (st.isSymbolicLink() || !st.isDirectory() || !st.ino) fail();
  const real = realpathSync(dir);
  if (relative(dir, real) !== '' || (base && relative(base, real) !== expectedRel)) fail();
  return { st, real };
}

function assertFileStat(st) {
  if (st.isSymbolicLink() || !st.isFile() || !st.ino || st.nlink !== 1n || st.size > BigInt(MAX_BYTES)) fail();
}

export function readSample(vault, revision) {
  if (typeof vault !== 'string' || !vault || vault.includes('\0') || !isAbsolute(vault) || /^[\\/]{2}/.test(vault)) fail();
  if (/(?:^|[\\/])\.\.(?:$|[\\/])/.test(vault)) fail();
  if (revision !== 1 && revision !== 2 && revision !== 3) fail();
  let fd;
  try {
    const v = assertDir(vault);
    const proj = join(vault, 'Projects');
    const p = assertDir(proj, v.real, 'Projects');
    const file = join(proj, 'harbor.md');
    if (revision === 3) {
      let gone = false;
      try {
        lstatSync(file, { bigint: true });
      } catch (err) {
        if (err?.code !== 'ENOENT') fail();
        gone = true;
      }
      if (!gone) fail();
      const pAfter = assertDir(proj, v.real, 'Projects');
      if (pAfter.st.dev !== p.st.dev || pAfter.st.ino !== p.st.ino) fail();
      return null;
    }
    const pre = lstatSync(file, { bigint: true });
    assertFileStat(pre);
    if (relative(p.real, realpathSync(file)) !== 'harbor.md') fail();
    fd = openSync(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
    const fst = fstatSync(fd, { bigint: true });
    assertFileStat(fst);
    if (!sameId(pre, fst)) fail();
    const buf = Buffer.allocUnsafe(MAX_BYTES + 1);
    let total = 0;
    while (total <= MAX_BYTES) {
      const n = readSync(fd, buf, total, buf.length - total, total);
      if (n === 0) break;
      total += n;
    }
    if (total > MAX_BYTES || BigInt(total) !== fst.size) fail();
    const after = fstatSync(fd, { bigint: true });
    if (!sameId(fst, after)) fail();
    const post = lstatSync(file, { bigint: true });
    assertFileStat(post);
    if (!sameId(fst, post)) fail();
    const pAfter = assertDir(proj, v.real, 'Projects');
    if (pAfter.st.dev !== p.st.dev || pAfter.st.ino !== p.st.ino) fail();
    const text = dec.decode(buf.subarray(0, total)).replace(/\r\n/g, '\n');
    const expected = renderObsidianNote(sampleRevision(revision)).content;
    if (typeof expected !== 'string' || text !== expected) fail();
    return expected;
  } catch (err) {
    if (err instanceof Error && err.message === MSG) throw err;
    fail();
  } finally {
    if (fd !== undefined) try { closeSync(fd); } catch {}
  }
}
