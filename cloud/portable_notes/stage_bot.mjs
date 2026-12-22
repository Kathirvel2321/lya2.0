// Build a new local source tree for review only. No credentials or CLI invocation.
import {createHash} from 'node:crypto';
import {mkdir, readFile, realpath, writeFile} from 'node:fs/promises';
import {dirname, isAbsolute, join} from 'node:path';

const handler = {
  'handlers/message.js': 'ba5d6edf674bab863b3f4b9198997b86fae29d35ef5b31f2d18a29716e5661de',
  'lib/receive.js': '3f67bd285a5200aae7484bf0ad78e4e99deefac487d5e5c89c479df6067ba02a',
  'lib/revisions.js': 'bc31d51c44a7c754d0aa11d318e7cbad0d2e6d281455eafeb438bce887a8ac67',
  'lib/sample.js': '0df5058c5b24ed59a35c1faab85eba6b58da429f7fb3d47cce03cde86a7c06f1',
};
const operator = {
  'tasks/controlSample.js': 'c588fc7d12aa5beb8f131ab5df1f22076213ba6450ceebe0a6f7b112acd88afa',
};

async function reviewedSource(base, name, digest) {
  const body = (await readFile(new URL(base + name, import.meta.url), 'utf8')).replaceAll('\r\n', '\n');
  if (createHash('sha256').update(body).digest('hex') !== digest) throw Error('Unreviewed module.');
  return body;
}

// The operator transport has no directory scan and takes no source from the caller.
export function operatorSource() {
  const name = 'tasks/controlSample.js';
  return reviewedSource('./operator/', name, operator[name]);
}

// Readback is executed on demand. Neither module belongs in the deployed handler.
export async function revisionSources() {
  return {
    'tasks/readRevision': await reviewedSource('./operator/', 'tasks/readRevision.js',
      'ffd7e148910866558d64f77d014671d457ec5416b2389384b1ebfed6f6dd2925'),
    'lib/inspectSample': await reviewedSource('./operator/', 'lib/inspectSample.js',
      '0d4c28496dc46bfdca7794b0e1b890b2e3b6025d5d6045d6f8b99059dc7da458'),
  };
}

const proposalFiles = {
  'lib/proposal.js': 'b9c2e9d80da3108603a1f1ec1e8d05aaa2a69789f725ed4f696a2da3a6d02466',
  'tasks/reviewProposal.js': 'c73e4e01d38206ad1d054b9ba2484fe55c7aed6383078e386d7f89d3f3021215',
  'handlers/message.js': 'b6a1716b1209542213268d9b4c84e42d4b0f992e4924d020bb0b36891843e0da',
};

export async function reviewSources() {
  const source = name => reviewedSource('./proposals/', name, proposalFiles[name]);
  return {
    'tasks/reviewProposal': await source('tasks/reviewProposal.js'),
    'lib/proposal': await source('lib/proposal.js'),
  };
}

// Caller supplies a trusted, canonical local parent. A partial directory is unusable.
export async function stageBotProject(parent, role) {
  if (!['handler', 'operator', 'suggestions'].includes(role)) throw Error('Unknown project role.');
  if (!isAbsolute(parent) || parent.startsWith('\\\\') || await realpath(parent) !== parent)
    throw Error('Expected a canonical local directory.');
  const files = role === 'operator' ? operator : handler;
  const base = role === 'operator' ? './operator/' : './tgcloud/';
  const items = [];
  for (const [name, digest] of Object.entries(files)) {
    const body = await reviewedSource(base, name, digest);
    const lookup = role === 'suggestions' && name === 'handlers/message.js';
    items.push({name: lookup ? 'lib/lookup.js' : name, body});
  }
  if (role === 'suggestions') {
    for (const name of ['lib/proposal.js', 'handlers/message.js']) {
      items.push({name, body: await reviewedSource('./proposals/', name, proposalFiles[name])});
    }
  }
  const project = join(parent, role);
  await mkdir(project, {mode: 0o700});
  for (const {name, body} of items) {
    const path = join(project, 'tgcloud', name);
    await mkdir(dirname(path), {recursive: true, mode: 0o700});
    await writeFile(path, body, {flag: 'wx', mode: 0o600});
    if (await readFile(path, 'utf8') !== body) throw Error('Module readback failed.');
  }
  return project;
}
