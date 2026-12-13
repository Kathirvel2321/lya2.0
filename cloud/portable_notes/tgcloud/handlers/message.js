import { api, kv } from 'sdk';
import { receive } from '../lib/receive.js';
import { readRevision } from '../lib/revisions.js';

export default async function message(update) {
  return receive(update, {
    owner: async () => {
      if (await kv.get('notes:harbor:enabled', {consistent: true}) !== true) return null;
      return kv.get('owner_id', {consistent: true});
    },
    revision: () => readRevision(kv),
    send: payload => api.sendMessage(payload),
  });
}
