// A read-only operator task. Never included in the phone handler project.
import {kv} from 'sdk';
import {readProposal} from '../lib/proposal.js';

export default async function reviewProposal(input) {
  if (!input || input.approved !== true || input.syntheticOnly !== true ||
      Object.keys(input).sort().join(',') !== 'approved,operation,ownerId,syntheticOnly') return 'blocked';
  const base = input.operation === 'review-1' ? 1 : input.operation === 'review-2' ? 2 : 0;
  if (!base) return 'blocked';
  const target = await readProposal(kv, input.ownerId, base);
  if (base === 1 && target === 2) return 'green-1';
  return target === 3 ? 'remove-' + base : 'blocked';
}
