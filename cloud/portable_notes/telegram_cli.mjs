// tgcloud run uploads its entire local module map. Stage only the reviewed
// task and the helper it imports, in a new project with no saved credentials.
import {execFile} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {promisify} from 'node:util';

const cli = fileURLToPath(new URL('./node_modules/@tgcloud/cli/bin/tgcloud.js', import.meta.url));
const modules = {
  'lib/revisions.js': 'bc31d51c44a7c754d0aa11d318e7cbad0d2e6d281455eafeb438bce887a8ac67',
  'tasks/publishSample.js': '800544636085c5d4ef34bbcfd7b9ee8f5a31e7c9f5c0b2db045a2e52078cb012',
};

async function stageModules(directory) {
  await mkdir(join(directory, '.tgcloud'));
  for (const [name, expected] of Object.entries(modules)) {
    const body = (await readFile(new URL('./tgcloud/' + name, import.meta.url), 'utf8')).replaceAll('\r\n', '\n');
    if (createHash('sha256').update(body).digest('hex') !== expected) throw Error('Module changed.');
    const path = join(directory, 'tgcloud', name);
    await mkdir(dirname(path), {recursive: true});
    await writeFile(path, body, {flag: 'wx', mode: 0o600});
  }
}

export function makeTelegramSender({appId, token, approved, syntheticOnly} = {}, run = promisify(execFile)) {
  if (approved !== true || syntheticOnly !== true ||
      typeof appId !== 'string' || !/^app[1-9]\d{0,19}$/.test(appId) ||
      typeof token !== 'string' || !/^app\d+:[a-zA-Z0-9_-]{1,4096}$/.test(token) ||
      !token.startsWith(appId + ':')) throw Error('Approved synthetic bot binding required.');
  return async function send(input) {
    const n = Object.getOwnPropertyDescriptor(input ?? {}, 'revision')?.value;
    if (![1, 2, 3].includes(n) || Reflect.ownKeys(input).length !== 1) return 'blocked';
    const root = resolve(tmpdir());
    const directory = await mkdtemp(join(root, 'lya-bot-'));
    try {
      try {
        await stageModules(directory);
      } catch {
        return 'harbor-' + n + '-blocked';
      }
      const env = {TGCLOUD_TOKEN: token, FORCE_COLOR: '0', CI: '1'};
      if (process.platform === 'win32') env.SystemRoot = process.env.SystemRoot;
      const args = [cli, 'run', 'tasks/publishSample', JSON.stringify({revision: n})];
      const {stdout} = await run(process.execPath, args, {
        cwd: directory, env, windowsHide: true, shell: false, timeout: 15000,
        killSignal: 'SIGKILL', maxBuffer: 32768, encoding: 'utf8',
      });
      const lines = stdout.trimEnd().split(/\r?\n/);
      const result = /^< (harbor-([123])-(?:confirmed|blocked|retry|superseded))(?:  \d+ms)?$/.exec(lines.at(-1));
      if (!result || Number(result[2]) !== n || lines.filter(s => s.startsWith('< ')).length !== 1) {
        return 'harbor-' + n + '-blocked';
      }
      return result[1];
    } catch {
      // execFile errors may carry CLI output. Never return that to a caller.
      return 'harbor-' + n + '-retry';
    } finally {
      if (dirname(directory) === root) await rm(directory, {recursive: true, maxRetries: 3});
    }
  };
}
