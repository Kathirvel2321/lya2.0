// Optional staged handler. The original read-only lookup stays available separately.
import {api, kv} from 'sdk';
import lookup from '../lib/lookup.js';
import {propose} from '../lib/proposal.js';

export default async function message(update) {
  if (typeof update?.text !== 'string' || !update.text.startsWith('/suggest')) return lookup(update);
  const state = await propose(update, kv);
  if (!state) return;
  const text = state === 'queued' ? 'Suggestion saved for desktop review. The published note has not changed.'
    : state === 'conflict' ? 'Another suggestion is already waiting for this revision.'
    : 'Could not confirm the suggestion. Try again later.';
  return api.sendMessage({chat_id: update.chat.id, text, protect_content: true});
}
