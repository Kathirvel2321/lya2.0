// The caller supplies the owner and model connection explicitly.
export async function answerMessage(message, ownerId, generate) {
  if (!Number.isSafeInteger(ownerId) || ownerId <= 0) return null;
  if (message?.chat?.type !== 'private' || message.from?.id !== ownerId) return null;
  if (message.chat.id !== ownerId || typeof message.text !== 'string') return null;

  const text = message.text.trim();
  if (!text) return null;
  if (text.length > 4000) return 'Please send a shorter message.';
  if (text === '/start') return 'Hello! Send me a message to begin.';

  try {
    const answer = await generate(text);
    if (typeof answer !== 'string' || !answer.trim()) throw new Error('Empty answer');
    return answer.trim().slice(0, 4000);
  } catch {
    return 'I could not reach the AI service. Please try again later.';
  }
}
