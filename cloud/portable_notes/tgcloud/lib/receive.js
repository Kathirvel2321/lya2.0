import { renderTelegramReply, sampleRevision } from './sample.js';

// Only the preconfigured owner's private chat can request the synthetic example.
// No forwarding, arbitrary text storage, account linking, model call or device actions.
export async function receive(message, {owner, revision, send}) {
  const id = message?.from?.id;
  if (!Number.isSafeInteger(id) || id <= 0 || message.from.is_bot ||
      message.chat?.type !== 'private' || message.chat.id !== id ||
      typeof message.text !== 'string' || message.text.length > 64) return;
  const command = message.text.trim();
  if (command !== '/start' && command !== '/note harbor') return;
  let expected;
  try {
    expected = await owner();
  } catch {
    return;
  }
  if (id !== expected) return;
  let text = 'LYA storage check. Send /note harbor to see the sample garden note.';
  if (command === '/note harbor') {
    try {
      const note = sampleRevision(await revision());
      text = note ? renderTelegramReply(note) : 'This sample note was removed.';
    } catch {
      return;
    }
  }
  // A consistent read before lookup does not cover a revocation during lookup.
  // Keep this last check next to the send. Already submitted sends cannot be recalled.
  if (command === '/note harbor') {
    try {
      if (await owner() !== id) return;
    } catch {
      return;
    }
  }
  await send({chat_id: id, text, protect_content: true});
}
