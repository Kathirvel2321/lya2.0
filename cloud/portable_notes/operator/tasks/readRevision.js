import {kv} from 'sdk';
import {inspect} from '../lib/inspectSample.js';

export default async function readRevision(input) {
  return inspect(input, kv);
}
