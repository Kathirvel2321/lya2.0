import { api, kv } from 'sdk';
import { receive } from '../lib/receive.js';
import { readRevision } from '../lib/revisions.js';

export default async function message(update) {
  return receive(update, {
    owner: async () => {
      const id = await kv.get('owner_id', {consistent: true});
      return await kv.get('notes:harbor:enabled', {consistent: true}) === true ? id : null;
    },
    revision: () => readRevision(kv),
    send: payload => api.sendMessage(payload),
  });
}
