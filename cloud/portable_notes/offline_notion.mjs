// In-memory responses for the offline pilot only. No account or provider accesses.
import {renderSyncDraftPayload} from './tgcloud/lib/sample.js';

export function samplePage(id) {
  const {title} = renderSyncDraftPayload().pages[0].properties;
  return {
    object: 'page', id, parent: {type: 'workspace', workspace: true},
    in_trash: false, public_url: null,
    properties: {title: {type: 'title', id: 'title', title: [
      {type: 'text', text: {content: title, link: null}, plain_text: title, href: null},
    ]}},
  };
}

export function sampleChildren(...results) {
  return {object: 'list', type: 'block', block: {}, has_more: false, next_cursor: null, results};
}

export function blockResponse(method, block) {
  return Response.json(method === 'GET' ? sampleChildren(block) : block);
}
