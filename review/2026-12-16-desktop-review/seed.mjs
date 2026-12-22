// Create only the generated base revision in a disposable test folder.
import assert from 'node:assert/strict';
import {mkdirSync, writeFileSync, realpathSync} from 'node:fs';
import {basename, dirname, join} from 'node:path';
import {tmpdir} from 'node:os';
import {deliverFromVault} from '../../cloud/portable_notes/vault_delivery.mjs';
import {renderObsidianNote, sampleRevision, notionParagraph} from '../../cloud/portable_notes/tgcloud/lib/sample.js';
import {samplePage, blockResponse} from '../../cloud/portable_notes/offline_notion.mjs';
import {task, setup} from '../../cloud/portable_notes/offline_bot.mjs';

const root = realpathSync.native('.');
assert.ok(basename(root).startsWith('lya-drill-'));
assert.equal(dirname(root), realpathSync.native(tmpdir()));
const vault = join(root, 'vault'), directory = join(root, 'queue');
const pageId = '11111111-1111-4111-8111-111111111111';
const blockId = '22222222-2222-4222-8222-222222222222';
const base = Number(process.argv[2]);
assert.ok(base === 1 || base === 2);
mkdirSync(vault);
mkdirSync(join(vault, 'Projects'));
setup();
for (let revision = 1; revision <= base; revision++) {
  writeFileSync(join(vault, 'Projects', 'harbor.md'), renderObsidianNote(sampleRevision(revision)).content);
  const result = await deliverFromVault({
    approved: true, syntheticOnly: true, vault, directory, revision, create: revision === 1, resume: false,
    notion: {pageId, blockId, token: 'FAKE'}, telegram: {appId: 'app123', token: 'app123:SAMPLE'},
  }, {
    async fetchImpl(url, req) {
      if (url.includes('/pages/')) return Response.json(samplePage(pageId));
      return blockResponse(req.method, {object: 'block', type: 'paragraph', id: blockId, has_children: false,
        parent: {type: 'page_id', page_id: pageId}, in_trash: false,
        paragraph: {rich_text: [{type: 'text', text: {content: notionParagraph(revision)}}]}});
    },
    async run(_exe, args) {
      return {stdout: '< ' + await task(JSON.parse(args.at(-1))) + '  1ms'};
    },
  });
  assert.equal(result.state, 'confirmed');
}
