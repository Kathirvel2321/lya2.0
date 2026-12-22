// The default pilot never loads a credential or calls a live provider.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdirSync, mkdtempSync, realpathSync, rmSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {deliverFromVault} from './vault_delivery.mjs';
import {blockResponse, samplePage} from './offline_notion.mjs';
import {task, control, values, ask, sent} from './offline_bot.mjs';
import {notionParagraph, sampleRevision, renderObsidianNote, renderTelegramReply} from './tgcloud/lib/sample.js';

const root = fileURLToPath(new URL('../../', import.meta.url));
const python = join(root, '.venv-ui', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const reader = fileURLToPath(new URL('./read_demo.py', import.meta.url));

export async function rehearse({phoneChanges = false} = {}) {
  // Windows can supply an 8.3 alias for TEMP. Only expand our own temporary root.
  const home = mkdtempSync(join(realpathSync.native(tmpdir()), 'lya-note-demo-'));
  const vault = join(home, 'vault');
  const note = join(vault, 'Projects', 'harbor.md');
  const directory = join(home, 'queue');
  const notion = {pageId: '11111111-1111-4111-8111-111111111111',
    blockId: '22222222-2222-4222-8222-222222222222', token: 'SYNTHETIC_NOTION'};
  const telegram = {appId: 'app123', token: 'app123:SAMPLE'};
  const steps = [];
  let paragraph = notionParagraph(0);
  const transport = {
    async fetchImpl(url, options) {
      if (url === 'https://api.notion.com/v1/pages/' + notion.pageId) {
        return Response.json(samplePage(notion.pageId));
      }
      if (options.method === 'PATCH') {
        paragraph = JSON.parse(options.body).paragraph.rich_text[0].text.content;
      }
      return blockResponse(options.method, {
        object: 'block', id: notion.blockId, parent: {type: 'page_id', page_id: notion.pageId},
        type: 'paragraph', has_children: false, in_trash: false,
        paragraph: {rich_text: [{type: 'text', text: {content: paragraph}}]},
      });
    },
    async run(_file, args) {
      const receipt = await task(JSON.parse(args.at(-1)));
      return {stdout: '< ' + receipt + '  0ms'};
    },
  };
  try {
    mkdirSync(join(vault, 'Projects'), {recursive: true});
    values.clear();
    sent.length = 0;
    const manage = operation => control({operation, ownerId: 41, approved: true, syntheticOnly: true});
    assert.equal(await manage('prepare'), 'prepared');
    await ask();
    assert.equal(sent.length, 0);
    assert.equal(await manage('enable'), 'enabled');
    const change = phoneChanges ? await (await import('./offline_suggestions.mjs')).preparePhone(home, {
      approved: true, syntheticOnly: true, vault, directory, pageId: notion.pageId,
      blockId: notion.blockId, appId: telegram.appId,
    }, telegram) : null;
    const suggestions = [];
    for (const revision of [1, 2, 3]) {
      const sample = sampleRevision(revision);
      if (change && revision > 1) suggestions.push(await change(revision));
      else if (sample) writeFileSync(note, renderObsidianNote(sample).content, 'utf8');
      else unlinkSync(note);
      execFileSync(python, ['-I', '-B', reader, String(revision)], {
        cwd: vault, windowsHide: true, timeout: 10000, stdio: ['ignore', 'pipe', 'pipe'],
      });
      const result = await deliverFromVault({approved: true, syntheticOnly: true,
        create: revision === 1, resume: false, revision, vault, directory, notion, telegram}, transport);
      assert.equal(result.state, 'confirmed');
      assert.equal(result.notionConfirmed, revision);
      assert.equal(paragraph, notionParagraph(revision));
      await ask(98);
      assert.equal(sent.length, revision - 1);
      await ask();
      assert.equal(sent.length, revision);
      const reply = sent.at(-1).text;
      if (sample) assert.equal(reply, renderTelegramReply(sample));
      else {
        assert.match(reply, /removed/);
        assert.doesNotMatch(reply, /planters|seedlings/);
      }
      steps.push({revision, localReadback: sample ? sample.summary : 'Removed',
                  simulatedNotion: result.state, simulatedTelegram: reply});
    }
    const finalAccess = await manage('revoke');
    assert.equal(finalAccess, 'revoked');
    await ask();
    assert.equal(sent.length, steps.length);
    return {mode: 'offline', liveServices: false, steps, finalAccess, ...(change ? {suggestions} : {})};
  } finally {
    rmSync(home, {recursive: true, maxRetries: 3});
  }
}
