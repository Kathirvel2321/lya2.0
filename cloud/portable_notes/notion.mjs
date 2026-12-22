// Only the finite, synthetic revision sequence can leave this adapter.
import { createHash } from 'node:crypto';
import { notionParagraph, renderSyncDraftPayload } from './tgcloud/lib/sample.js';
import { matchesSamplePage, onlyChild, singlePlainText, isUuid } from './notion_target.mjs';

export const NOTION_VERSION = '2026-12-01';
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

  if (!isUuid(payload.id)) return null;
  if (payload.id.toLowerCase() !== expectedBlockId) return null;

  const parent = payload.parent;
  if (!parent || typeof parent !== 'object' || Array.isArray(parent)) return null;
  if (parent.type !== 'page_id') return null;
  if (!isUuid(parent.page_id)) return null;
  if (parent.page_id.toLowerCase() !== expectedPageId) return null;

  if (payload.type !== 'paragraph') return null;
  if (payload.has_children !== false) return null;
  if (payload.in_trash !== false) return null;
  if (payload.archived === true) return null;

  const paragraph = payload.paragraph;
  if (!paragraph || typeof paragraph !== 'object' || Array.isArray(paragraph)) return null;

  if (paragraph.color !== undefined && paragraph.color !== 'default') return null;
  return singlePlainText(paragraph.rich_text);
}

export function notionDestination(pageId, blockId) {
  if (!isUuid(pageId) || !isUuid(blockId) || blockId.toLowerCase() === pageId.toLowerCase()) {
    throw Error('Invalid sample destination.');
  }
  return createHash('sha256').update(pageId.toLowerCase() + '/' + blockId.toLowerCase()).digest('hex');
}

export function makeNotionAdapter({blockId, pageId, token, fetchImpl, approved, syntheticOnly} = {}) {
  if (approved !== true || syntheticOnly !== true || typeof fetchImpl !== 'function' ||
      typeof token !== 'string' || !/^[!-~]{1,4096}$/.test(token) ||
      ![blockId, pageId].every(isUuid) ||
      blockId.toLowerCase() === pageId.toLowerCase()) {
    throw new Error('Explicit synthetic authorization and one configured Notion block are required.');
  }
  blockId = blockId.toLowerCase();
  pageId = pageId.toLowerCase();
  const destination = notionDestination(pageId, blockId);
  const api = 'https://api.notion.com/v1/';
  const title = renderSyncDraftPayload().pages[0].properties.title;

  async function request(method, path, content) {
    const headers = {Authorization: 'Bearer ' + token, 'Notion-Version': NOTION_VERSION};
    const options = {method, headers, redirect: 'error', signal: AbortSignal.timeout(10000)};
    if (method === 'PATCH') {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify({paragraph: {rich_text: [{type: 'text', text: {content}}]}});
    }
    let response;
    try {
      response = await fetchImpl(api + path, options);
      if (response.redirected || response.status !== 200) {
        await response.body?.cancel().catch(() => {});
        if (!response.redirected && ([408, 409, 429].includes(response.status) || response.status >= 500)) {
          throw retry(response.headers.get('retry-after'));
        }
        throw BLOCKED;
      }
      return await boundedBody(response);
    } catch (error) {
      if (error === BLOCKED || error?.status === 'retry') throw error;
      throw retry();
    }
  }

  // The page check can detect web publication. Sharing and inherited permissions
  // still need separate review. Never scan further pages or return remote text.
  async function inspect() {
    try {
      const page = await request('GET', 'pages/' + pageId);
      if (!matchesSamplePage(page, pageId, title)) return BLOCKED;
      const list = await request('GET', 'blocks/' + pageId + '/children?page_size=2');
      const text = extractPlainParagraphText(onlyChild(list), blockId, pageId);
      const revision = [0, 1, 2, 3].find(n => notionParagraph(n) === text);
      return revision === undefined ? BLOCKED : {status: 'matched', revision};
    } catch (error) {
      return error?.status === 'retry' ? retry(String(error.retryAfter)) : BLOCKED;
    }
  }

  async function publish({confirmed, desired, attempted, beforePatch}) {
    if (![1, 2, 3].includes(desired) || !Number.isInteger(confirmed) || confirmed < 0 ||
        confirmed > desired || !Number.isInteger(attempted) || typeof beforePatch !== 'function') return BLOCKED;
    try {
      const current = await inspect();
      if (current.status !== 'matched') return current;
      const {revision} = current;
      if (revision === desired) return {status: 'confirmed'};
      // Replaying a completed export must never repair or overwrite a remote edit.
      if (confirmed === desired) return BLOCKED;
      if (revision < confirmed || revision >= desired ||
          (revision !== confirmed && !(attempted & (1 << revision)))) return BLOCKED;
      if (beforePatch() !== true) return {status: 'superseded'};
      const target = notionParagraph(desired);
      const written = await request('PATCH', 'blocks/' + blockId, target);
      if (extractPlainParagraphText(written, blockId, pageId) !== target) return BLOCKED;
      const verified = await inspect();
      if (verified.status !== 'matched') return verified;
      if (verified.revision === desired) return {status: 'confirmed'};
      return verified.revision === revision ? retry() : BLOCKED;
    } catch (error) {
      return error?.status === 'retry' ? retry(String(error.retryAfter)) : BLOCKED;
    }
  }

  return Object.freeze({destination, inspect, publish});
}
