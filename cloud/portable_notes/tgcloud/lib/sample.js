export const SAMPLE_NOTE = Object.freeze({
  id: 'harbor',
  revision: 1,
  title: 'Harbor garden',
  summary: 'The sample garden uses blue planters.',
  next: 'Label the seedlings.',
});

export const UPDATED_NOTE = Object.freeze({
  ...SAMPLE_NOTE,
  revision: 2,
  summary: 'The sample garden uses green planters.',
  next: 'Water the seedlings.',
});

// Return the frozen fixture, never the caller's object.
export function assertSampleRecord(record) {
  if (!record || Object.getPrototypeOf(record) !== Object.prototype ||
      Reflect.ownKeys(record).length !== Object.keys(SAMPLE_NOTE).length) {
    throw new TypeError('Expected only the sample fields.');
  }
  const fixture = Object.getOwnPropertyDescriptor(record, 'revision')?.value === 2
    ? UPDATED_NOTE : SAMPLE_NOTE;
  for (const [key, value] of Object.entries(fixture)) {
    if (Object.getOwnPropertyDescriptor(record, key)?.value !== value)
      throw new RangeError('Expected only the sample values.');
  }
  return fixture;
}

// All providers use the same synthetic revision numbers. Revision 3 is terminal.
export function sampleRevision(number) {
  if (number === 1) return SAMPLE_NOTE;
  if (number === 2) return UPDATED_NOTE;
  if (number === 3) return null;
  throw new RangeError('Unknown sample revision.');
}

export function notionParagraph(number) {
  if (number === 0) return 'LYA synthetic demo · harbor · ready';
  const note = sampleRevision(number);
  if (!note) return 'LYA synthetic demo · harbor · revision 3 · removed';
  return [
    `LYA synthetic demo · ${note.id} · revision ${number}`,
    note.title, note.summary, `Next step — ${note.next}`,
  ].join('\n');
}

export function renderObsidianNote(record = SAMPLE_NOTE) {
  const { id, revision, title, summary, next } = assertSampleRecord(record);
  const content = [
      '---',
      `id: ${id}`,
      `revision: ${revision}`,
      '---',
      '',
      `# ${title}`,
      '',
      summary,
      '',
      `Next step: ${next}`,
    ].join('\n');

  return {
    path: `Projects/${id}.md`,
    content,
  };
}

// This separate draft has one paragraph for the single-block delivery pilot.
export function renderSyncDraftPayload() {
  return {
    creation_mode: 'draft',
    pages: [{properties: {title: 'LYA synthetic demo · harbor'}, content: notionParagraph(0)}],
  };
}

export function renderNotionDraftPayload(record = SAMPLE_NOTE) {
  const { revision, title, summary, next } = assertSampleRecord(record);
  const content = [
      `# ${title}`,
      '',
      summary,
      '',
      `Next step — ${next}`,
      '',
      `Revision ${revision}`,
    ].join('\n');

  return {
    creation_mode: 'draft',
    pages: [
      {
        properties: {
          title: `LYA storage check · ${title}`,
        },
        content,
      },
    ],
  };
}

export function renderTelegramReply(record = SAMPLE_NOTE) {
  const { id, revision, title, summary, next } = assertSampleRecord(record);
  return [
      `/note ${id} — ${title} (rev ${revision})`,
      summary,
      `Next step — ${next}`,
    ].join('\n');
}
