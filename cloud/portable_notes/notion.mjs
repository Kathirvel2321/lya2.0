// Only the finite, synthetic revision sequence can leave this adapter.
import { createHash } from 'node:crypto';
import { notionParagraph } from './tgcloud/lib/sample.js';

export const NOTION_VERSION = '2026-12-01';
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_RESPONSE_BYTES = 64 * 1024;
const BLOCKED = Object.freeze({status: 'blocked'});

function retry(header = '') {
  const seconds = /^\d+$/.test(header) ? Number(header) : 1;
  if (!Number.isSafeInteger(seconds) || seconds > 86400) return BLOCKED;
  return {status: 'retry', retryAfter: Math.max(1, seconds)};
}

async function boundedBody(response) {
  if (!response.body || Number(response.headers.get('content-length')) > MAX_RESPONSE_BYTES) {
    await response.body?.cancel();
    throw BLOCKED;
  }
  const chunks = [];
  let bytes = 0;
  for await (const chunk of response.body) {
    bytes += chunk.byteLength;
    if (bytes > MAX_RESPONSE_BYTES) throw BLOCKED;
    chunks.push(chunk);
  }
  try {
    return JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(chunks)));
  } catch {
    throw BLOCKED;
  }
}

function extractPlainParagraphText(payload, expectedBlockId, expectedPageId) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return null;
  if (payload.object !== 'block') return null;

  if (typeof payload.id !== 'string' || !UUID_RE.test(payload.id)) return null;
  if (payload.id.toLowerCase() !== expectedBlockId) return null;

  const parent = payload.parent;
  if (!parent || typeof parent !== 'object' || Array.isArray(parent)) return null;
  if (parent.type !== 'page_id') return null;
  if (typeof parent.page_id !== 'string' || !UUID_RE.test(parent.page_id)) return null;
  if (parent.page_id.toLowerCase() !== expectedPageId) return null;

  if (payload.type !== 'paragraph') return null;
  if (payload.has_children !== false) return null;
  if (payload.in_trash !== false) return null;
  if (payload.archived === true) return null;

  const paragraph = payload.paragraph;
  if (!paragraph || typeof paragraph !== 'object' || Array.isArray(paragraph)) return null;

  const richText = paragraph.rich_text;
  if (!Array.isArray(richText) || richText.length !== 1) return null;

  const span = richText[0];
  if (!span || typeof span !== 'object' || Array.isArray(span)) return null;
  if (span.type !== 'text') return null;
  if (span.href !== undefined && span.href !== null) return null;
  if (span.mention !== undefined || span.equation !== undefined) return null;

  const textObj = span.text;
  if (!textObj || typeof textObj !== 'object' || Array.isArray(textObj)) return null;
  if (textObj.link !== undefined && textObj.link !== null) return null;
  if (typeof textObj.content !== 'string') return null;
  if (span.plain_text !== undefined && span.plain_text !== textObj.content) return null;

  if (span.annotations !== undefined) {
    const a = span.annotations;
    if (!a || typeof a !== 'object' || Array.isArray(a)) return null;
    if (a.bold || a.italic || a.strikethrough || a.underline || a.code) return null;
    if (a.color !== undefined && a.color !== 'default') return null;
  }

  if (paragraph.color !== undefined && paragraph.color !== 'default') return null;
  return textObj.content;
}

export function makeNotionAdapter({blockId, pageId, token, fetchImpl, approved, syntheticOnly} = {}) {
  if (approved !== true || syntheticOnly !== true || typeof fetchImpl !== 'function' ||
      typeof token !== 'string' || !/^[!-~]{1,4096}$/.test(token) ||
      ![blockId, pageId].every(id => typeof id === 'string' && UUID_RE.test(id)) ||
      blockId.toLowerCase() === pageId.toLowerCase()) {
    throw new Error('Explicit synthetic authorization and one configured Notion block are required.');
  }
  blockId = blockId.toLowerCase();
  pageId = pageId.toLowerCase();
  const destination = createHash('sha256').update(pageId + '/' + blockId).digest('hex');
  const url = 'https://api.notion.com/v1/blocks/' + blockId;

  async function request(method, content) {
    const headers = {Authorization: 'Bearer ' + token, 'Notion-Version': NOTION_VERSION};
    const options = {method, headers, redirect: 'error', signal: AbortSignal.timeout(10000)};
    if (method === 'PATCH') {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify({paragraph: {rich_text: [{type: 'text', text: {content}}]}});
    }
    let response;
    try {
      response = await fetchImpl(url, options);
      if (response.redirected || response.status !== 200) {
        await response.body?.cancel().catch(() => {});
        if (!response.redirected && ([408, 409, 429].includes(response.status) || response.status >= 500)) {
          throw retry(response.headers.get('retry-after'));
        }
        throw BLOCKED;
      }
      const data = await boundedBody(response);
      const text = extractPlainParagraphText(data, blockId, pageId);
      if (text === null) throw BLOCKED;
      return text;
    } catch (error) {
      if (error === BLOCKED || error?.status === 'retry') throw error;
      throw retry();
    }
  }

  async function publish({confirmed, desired, attempted, beforePatch}) {
    if (![1, 2, 3].includes(desired) || !Number.isInteger(confirmed) || confirmed < 0 ||
        confirmed > desired || !Number.isInteger(attempted) || typeof beforePatch !== 'function') return BLOCKED;
    try {
      const current = await request('GET');
      const target = notionParagraph(desired);
      if (current === target) return {status: 'confirmed'};
      // Replaying a completed export must never repair or overwrite a remote edit.
      if (confirmed === desired) return BLOCKED;
      const revision = [0, 1, 2, 3].find(n => notionParagraph(n) === current);
      if (revision === undefined || revision < confirmed || revision >= desired ||
          (revision !== confirmed && !(attempted & (1 << revision)))) return BLOCKED;
      if (!beforePatch()) return {status: 'superseded'};
      await request('PATCH', target);
      const verified = await request('GET');
      if (verified === target) return {status: 'confirmed'};
      return verified === current ? retry() : BLOCKED;
    } catch (error) {
      return error?.status === 'retry' ? retry(String(error.retryAfter)) : BLOCKED;
    }
  }

  return Object.freeze({destination, publish});
}
