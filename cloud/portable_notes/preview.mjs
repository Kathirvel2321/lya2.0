import {
  renderNotionDraftPayload, renderObsidianNote, renderSyncDraftPayload,
  renderTelegramReply, sampleRevision, notionParagraph,
} from './tgcloud/lib/sample.js';
import {receive} from './tgcloud/lib/receive.js';

// No private vault access and no remote calls.
const args = process.argv.slice(2);
if (args.length > 1 || (args.length && !/^--revision=[123]$/.test(args[0]))) {
  throw Error('Use --revision=1, --revision=2 or --revision=3.');
}
const number = args.length ? Number(args[0].at(-1)) : 1;
const record = sampleRevision(number);
let reply;
await receive({from: {id: 1}, chat: {type: 'private', id: 1}, text: '/note harbor'}, {
  owner: async () => 1, revision: async () => number, send: ({text}) => { reply = text; },
});
if (record && reply !== renderTelegramReply(record)) throw Error('Unexpected bot preview.');
console.log(JSON.stringify({
  obsidian: record && renderObsidianNote(record),
  notion: record && renderNotionDraftPayload(record),
  syncDraft: renderSyncDraftPayload(),
  paragraph: notionParagraph(number),
  telegram: reply,
}));
