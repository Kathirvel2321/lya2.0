const OWNER_KEY = 'owner_id';
const REVISION_KEY = 'notes:harbor:revision';
const ENABLED_KEY = 'notes:harbor:enabled';
const PROPOSAL_PREFIX = 'notes:harbor:proposal:';
const CONSISTENT = Object.freeze({ consistent: true });

const COMMANDS = new Map([
  ['/suggest harbor green 1', { base: 1, target: 2 }],
  ['/suggest harbor remove 1', { base: 1, target: 3 }],
  ['/suggest harbor remove 2', { base: 2, target: 3 }],
]);

const VALID_TARGETS = new Map([
  [1, new Set([2, 3])],
  [2, new Set([3])],
]);

const FORBIDDEN_FIELDS = [
  'forward_origin',
  'forward_from',
  'forward_from_chat',
  'forward_from_message_id',
  'forward_signature',
  'forward_sender_name',
  'forward_date',
  'sender_chat',
  'via_bot',
  'business_connection_id',
  'sender_business_bot',
];

function isPositiveSafeInt(value) {
  return Number.isSafeInteger(value) && value > 0;
}

function parseAuthorizedCommand(message) {
  if (!message || typeof message !== 'object' || Array.isArray(message)) return null;
  const cmd = typeof message.text === 'string' ? COMMANDS.get(message.text) : undefined;
  if (!cmd) return null;
  const { chat, from } = message;
  if (!chat || typeof chat !== 'object' || chat.type !== 'private') return null;
  if (!from || typeof from !== 'object' || from.is_bot !== false) return null;
  if (!isPositiveSafeInt(from.id) || from.id !== chat.id) return null;
  if (message.is_automatic_forward != null && message.is_automatic_forward !== false) return null;
  for (const field of FORBIDDEN_FIELDS) {
    if (message[field] != null) return null;
  }
  return { ownerId: from.id, ...cmd };
}

async function readVerifiedState(kv, ownerId, base, proposalKey) {
  try {
    // Check access last, including when revocation overtakes proposal readback.
    const proposal = proposalKey === undefined ? undefined : await kv.get(proposalKey, CONSISTENT);
    const storedOwner = await kv.get(OWNER_KEY, CONSISTENT);
    const revision = await kv.get(REVISION_KEY, CONSISTENT);
    const enabled = await kv.get(ENABLED_KEY, CONSISTENT);
    if (storedOwner !== ownerId || revision !== base || enabled !== true) {
      return { ok: false, proposal: undefined };
    }
    return { ok: true, proposal };
  } catch {
    return { ok: false, proposal: undefined };
  }
}

export async function propose(message, kv) {
  if (!kv || typeof kv.get !== 'function' || typeof kv.add !== 'function') return null;
  const parsed = parseAuthorizedCommand(message);
  if (!parsed) return null;
  const { ownerId, base, target } = parsed;

  const pre = await readVerifiedState(kv, ownerId, base);
  if (!pre.ok) return null;

  const proposalKey = PROPOSAL_PREFIX + base;
  try {
    await kv.add(proposalKey, target);
  } catch {
    // Lost reply or existing key: verify via consistent read-back below.
  }

  const post = await readVerifiedState(kv, ownerId, base, proposalKey);
  if (!post.ok) return null;

  const { proposal } = post;
  if (proposal === undefined || proposal === null) return 'retry';
  if (proposal === target) return 'queued';
  if (VALID_TARGETS.get(base)?.has(proposal)) return 'conflict';
  return null;
}

export async function readProposal(kv, ownerId, base) {
  if (!kv || typeof kv.get !== 'function') return null;
  if (!isPositiveSafeInt(ownerId) || !VALID_TARGETS.has(base)) return null;
  const state = await readVerifiedState(kv, ownerId, base, PROPOSAL_PREFIX + base);
  if (!state.ok) return null;
  return VALID_TARGETS.get(base).has(state.proposal) ? state.proposal : null;
}
