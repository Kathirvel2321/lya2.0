const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ANN_DEFAULTS = {
  bold: false, italic: false, strikethrough: false,
  underline: false, code: false, color: 'default',
};

const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
export const isUuid = (v) => typeof v === 'string' && UUID_RE.test(v);

function isDefaultAnnotations(ann) {
  if (ann === undefined) return true;
  if (!isObj(ann)) return false;
  return Object.entries(ann).every(
    ([k, v]) => Object.hasOwn(ANN_DEFAULTS, k) && v === ANN_DEFAULTS[k],
  );
}

function hasOnlyPlainTitle(props, expectedTitle) {
  if (!isObj(props)) return false;
  const keys = Object.keys(props);
  if (keys.length !== 1 || keys[0] !== 'title') return false;
  const prop = props.title;
  if (!isObj(prop) || prop.id !== 'title' || prop.type !== 'title') return false;
  return singlePlainText(prop.title) === expectedTitle;
}

export function singlePlainText(spans) {
  if (!Array.isArray(spans) || spans.length !== 1) return null;
  const span = spans[0];
  if (!isObj(span) || span.type !== 'text' || span.mention !== undefined ||
      span.equation !== undefined || !isObj(span.text) || typeof span.text.content !== 'string' ||
      span.text.link != null || span.href != null || !isDefaultAnnotations(span.annotations)) return null;
  if (span.plain_text !== undefined && span.plain_text !== span.text.content) return null;
  return span.text.content;
}

export function matchesSamplePage(page, expectedPageId, expectedTitle) {
  if (!isObj(page) || typeof expectedTitle !== 'string') return false;
  if (page.object !== 'page' || !isUuid(expectedPageId) || !isUuid(page.id)) return false;
  const id = page.id.toLowerCase();
  if (id !== expectedPageId.toLowerCase()) return false;
  if (page.in_trash !== false || page.public_url !== null) return false;
  if (page.custom_page !== undefined) return false;
  if (page.archived !== undefined && page.archived !== false) return false;
  if (page.is_locked !== undefined && page.is_locked !== false) return false;
  const p = page.parent;
  const parentOk = isObj(p) && (
    (p.type === 'workspace' && p.workspace === true) ||
    (p.type === 'page_id' && isUuid(p.page_id) && p.page_id.toLowerCase() !== id)
  );
  return parentOk && hasOnlyPlainTitle(page.properties, expectedTitle);
}

export function onlyChild(payload) {
  if (!isObj(payload) || payload.object !== 'list' || payload.type !== 'block') return null;
  if (!isObj(payload.block) || payload.has_more !== false || payload.next_cursor !== null) return null;
  if (!Array.isArray(payload.results) || payload.results.length !== 1) return null;
  const child = payload.results[0];
  return isObj(child) && child.object === 'block' ? child : null;
}
