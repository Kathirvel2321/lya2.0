// Exercise the installed, pinned CLI with a fake bot and a loopback-only API.
// The real task and message handler run against a shared in-memory SDK.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {key, enable, sent, values, task, setup, ask} from './offline_bot.mjs';
import {once} from 'node:events';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {existsSync, realpathSync} from 'node:fs';
import {mkdir, mkdtemp, readFile, rm, unlink, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {makeTelegramSender} from './telegram_cli.mjs';
import {openSampleSync} from './sync.mjs';
import {deliverFromVault} from './vault_delivery.mjs';
import {blockResponse, samplePage} from './offline_notion.mjs';
import {notionParagraph, renderObsidianNote, sampleRevision} from './tgcloud/lib/sample.js';

const approval = {approved: true, syntheticOnly: true};
const binding = {...approval, appId: 'app123', token: 'app123:SYNTHETIC_ONLY'};
const notion = {
  pageId: '11111111-1111-4111-8111-111111111111',
  blockId: '22222222-2222-4222-8222-222222222222',
  token: 'SYNTHETIC_NOTION_VALUE',
};
const markdown = n => n === 3 ? null : renderObsidianNote(sampleRevision(n)).content;
async function pilot(t, run) {
  const root = await mkdtemp(join(realpathSync.native(tmpdir()), 'lya-bridge-'));
  const options = {...approval, directory: join(root, 'state'), notion, telegram: binding};
  const store = {value: notionParagraph(0), requests: [], now: 1000};
  const fetchImpl = async (url, request) => {
    if (url === 'https://api.notion.com/v1/pages/' + notion.pageId) {
      return Response.json(samplePage(notion.pageId));
    }
    store.requests.push(request.method);
    if (store.rateLimited) return new Response(null, {status: 429, headers: {'Retry-After': '5'}});
    if (request.method === 'PATCH') {
      store.value = JSON.parse(request.body).paragraph.rich_text[0].text.content;
    }
    return blockResponse(request.method, {
      object: 'block', id: notion.blockId, parent: {type: 'page_id', page_id: notion.pageId},
      type: 'paragraph', has_children: false, in_trash: false,
      paragraph: {rich_text: [{type: 'text', text: {content: store.value}}]},
    });
  };
  t.after(async () => {
    store.sync?.close();
    await rm(root, {recursive: true, maxRetries: 3});
  });
  const transport = {fetchImpl, run, clock: () => store.now};
  store.open = extra => openSampleSync({...options, ...extra}, transport);
  store.deliver = async revision => {
    const vault = join(root, 'vault');
    const file = join(vault, 'Projects', 'harbor.md');
    if (revision === 1) await mkdir(join(vault, 'Projects'), {recursive: true});
    if (revision === 3) await unlink(file);
    else await writeFile(file, markdown(revision));
    return deliverFromVault({...options, telegram: {appId: binding.appId, token: binding.token},
      vault, revision, create: revision === 1, resume: false}, transport);
  };
  return store;
}

test('only an enabled bot with an existing owner and a closed input can advance', async () => {
  setup();
  for (const input of [null, [], {}, {revision: '2'}, {revision: 1, content: 'unexpected'}]) {
    await task(input);
    assert.equal(values.get(key), 0);
  }
  for (const [name, value] of [[enable, false], [enable, 1], ['owner_id', null], ['owner_id', '41']]) {
    setup();
    values.set(name, value);
    await task({revision: 1});
    assert.equal(values.get(key), 0);
    values.set(key, 1);
    await ask();
    assert.equal(sent.length, 0);
  }
});

test('transport requires a matching app and refuses ambiguous, stale or missing receipts', async () => {
  assert.throws(() => makeTelegramSender({...binding, approved: false}));
  assert.throws(() => makeTelegramSender({...binding, appId: 'app1234'}));
  for (const stdout of ['confirmed', '< harbor-2-confirmed', '< harbor-1-confirmed\n< harbor-1-confirmed',
                        '< harbor-1-confirmed\nunexpected', '']) {
    const send = makeTelegramSender(binding, async () => ({stdout}));
    assert.equal(await send({revision: 1}), 'harbor-1-blocked');
  }
  const send = makeTelegramSender(binding, async () => {throw Error(binding.token);});
  assert.equal(await send({revision: 1}), 'harbor-1-retry');
  assert.equal(await send({revision: 1, text: 'unexpected'}), 'blocked');
});

test('official CLI serializes only the approved modules and a number, and the bot reads the latest revision', async t => {
  setup();
  const requests = [];
  const dirs = [];
  const errors = [];
  const server = createServer(async (req, res) => {
    try {
      if (req.method === 'GET') {
        res.writeHead(404).end('{}');
        return;
      }
      assert.equal(req.method, 'POST');
      assert.equal(req.url, '/app123/manage/run');
      assert.equal(req.headers.authorization, 'Bearer ' + binding.token);
      let raw = '';
      for await (const chunk of req) raw += chunk;
      const {module, sources, args, ctx} = JSON.parse(raw);
      assert.equal(module, 'tasks/publishSample');
      assert.deepEqual(ctx, {});
      assert.deepEqual(Object.keys(sources).sort(), ['lib/revisions', 'tasks/publishSample']);
      for (const [name, code] of Object.entries(sources)) {
        const file = new URL('./tgcloud/' + name + '.js', import.meta.url);
        assert.equal(code, (await readFile(file, 'utf8')).replaceAll('\r\n', '\n'));
      }
      assert.deepEqual(args, {revision: requests.length + 1});
      requests.push(args.revision);
      res.end(JSON.stringify({ok: true, result: {result: await task(args), time: 0.004, log: []}}));
    } catch (error) {
      errors.push(error);
      res.writeHead(400).end('{}');
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const loopback = 'http://127.0.0.1:' + server.address().port;
  const store = await pilot(t, async (file, args, options) => {
    dirs.push(options.cwd);
    assert.equal(file, process.execPath);
    assert.equal(args.includes(binding.token), false);
    assert.equal(options.env.NODE_OPTIONS, undefined);
    assert.equal(options.env.TG_CLOUD_API_URL, undefined);
    assert.equal(options.env.TGCLOUD_TOKEN, binding.token);
    assert.equal(JSON.stringify(options.env).includes(notion.token), false);
    assert.equal(options.shell, false);
    return promisify(execFile)(file, args, {...options, env: {...options.env, TG_CLOUD_API_URL: loopback}});
  });
  for (const n of [1, 2, 3]) {
    const receipt = await store.deliver(n);
    if (errors.length) throw errors[0];
    assert.equal(receipt.state, 'confirmed');
    assert.equal(receipt.notionConfirmed, n);
    assert.equal(store.value, notionParagraph(n));
    await ask(99);
    await ask();
    assert.equal(sent.length, n);
    assert.equal(sent.at(-1).protect_content, true);
    assert.match(sent.at(-1).text, [/blue planters/, /green planters/, /removed/][n - 1]);
  }
  assert.deepEqual(requests, [1, 2, 3]);
  assert.equal(dirs.length, 3);
  assert.ok(dirs.every(path => !existsSync(path)));
});

test('restart binds both destinations, rechecks Notion and preserves provider delay on bot retry', async t => {
  setup();
  let attempts = 0;
  const store = await pilot(t, async (_file, args) => {
    const result = await task(JSON.parse(args.at(-1)));
    if (++attempts === 1) throw Error('lost bot reply');
    return {stdout: '< ' + result + '  4ms'};
  });
  store.sync = store.open({create: true});
  store.sync.stage(1, markdown(1), true);
  assert.equal(await store.sync.sync(), 'retry');
  assert.equal(store.sync.notionStatus().state, 'confirmed');
  assert.equal(values.get(key), 1);
  assert.throws(() => store.open({telegram: {appId: 'app987', token: 'app987:FAKE'}}));
  store.sync.close();
  store.sync = store.open();
  store.rateLimited = true;
  assert.equal(await store.sync.sync(), 'waiting');
  store.rateLimited = false;
  store.now += 4999;
  assert.equal(await store.sync.sync(), 'waiting');
  assert.equal(attempts, 1);
  store.now++;
  assert.equal(await store.sync.sync(), 'confirmed');
  assert.equal(attempts, 2);
  store.value = 'external change';
  assert.equal(await store.sync.sync(), 'blocked');
  assert.equal(attempts, 2);
  assert.equal(store.value, 'external change');
  assert.deepEqual(store.requests, ['GET', 'PATCH', 'GET', 'GET', 'GET', 'GET']);
});
