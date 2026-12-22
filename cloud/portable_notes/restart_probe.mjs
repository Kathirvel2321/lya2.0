// Child of check_restart.mjs. Simulate two independent remote revisions on disk.
// The test controls the entire disposable working directory, including TEMP.
import {existsSync, readFileSync, writeFileSync} from 'node:fs';
import {basename, join} from 'node:path';
import {tmpdir} from 'node:os';
import {deliverFromVault} from './vault_delivery.mjs';
import {samplePage, blockResponse} from './offline_notion.mjs';
import {notionParagraph} from './tgcloud/lib/sample.js';
import {setup, key, values, task} from './offline_bot.mjs';

const root = process.cwd();
const [revision, mode] = process.argv.slice(2);
if (!basename(root).startsWith('lya-pair-test-') || tmpdir() !== root ||
    !['1','2','3'].includes(revision) || !['before','after','recover','lost'].includes(mode)) throw Error();
const notion = {pageId: '11111111-1111-4111-8111-111111111111',
  blockId: '22222222-2222-4222-8222-222222222222', token: 'SYNTHETIC_ONLY'};
const telegram = {appId: 'app123', token: 'app123:SYNTHETIC_ONLY'};
const directory = join(root, 'state');
const load = name => existsSync(name) ? Number(readFileSync(name, 'utf8')) : 0;
const save = (name, n) => writeFileSync(name, String(n), 'utf8');
setup();
values.set(key, load('bot'));
const outcome = await deliverFromVault({
  approved: true, syntheticOnly: true, create: !existsSync(directory), resume: false,
  revision: Number(revision), directory, vault: join(root, 'vault'), notion, telegram,
}, {
  async fetchImpl(url, options) {
    if (url.includes('/pages/')) return Response.json(samplePage(notion.pageId));
    if (options.method === 'PATCH') {
      const text = JSON.parse(options.body).paragraph.rich_text[0].text.content;
      if (text !== notionParagraph(Number(revision))) throw Error();
      save('notion', Number(revision));
      save('writes', load('writes') + 1);
    }
    return blockResponse(options.method, {
      object: 'block', id: notion.blockId, parent: {type: 'page_id', page_id: notion.pageId},
      type: 'paragraph', has_children: false, in_trash: false,
      paragraph: {rich_text: [{type: 'text', text: {content: notionParagraph(load('notion'))}}]},
    });
  },
  async run(_exe, args) {
    if (mode === 'before') process.exit(73);
    const previous = values.get(key);
    const result = await task(JSON.parse(args.at(-1)));
    if (values.get(key) !== previous) {
      save('bot', values.get(key));
      save('changes', load('changes') + 1);
    }
    if (mode === 'after') process.exit(74);
    if (mode === 'lost') throw Error('synthetic response loss');
    return {stdout: '< ' + result + '  0ms'};
  },
});
console.log(outcome.state);
