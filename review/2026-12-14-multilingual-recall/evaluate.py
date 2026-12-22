"""Compare actual desktop output with a bounded, synthetic-only alternative."""
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from brain.workflow import Brain
from security import vault
from security.policy import Session
from storage import store
from candidate import find
from score import grade

TODAY = date(2026, 12, 14)
# Explicit expected sources and exact lines, independent of the lookup logic.
EXPECTED = [
    ('Malar North', '2026-09-20 | Colour | Indigo'),
    ('Kadal Lab', '2026-09-18 | Location | Bay 2'),
    ('Nila', '2026-04-21 | Lead | Maple'),
    ('Thendral', '2026-09-03 | Count | 58'),
    ('Kottai', '2026-09-09 | Location | Hall 8'),
    ('Malar North', '2026-04-14 | Colour | Orange'),
    ('Kadal', '2026-05-01 | Location | Bay 4'),
    ('Thendral', '2026-01-02 | Count | 32'),
    ('Nila', '2026-04-21 | Lead | Maple'),
]
VALIDATION = [
    ('Malar South', '2026-05-12 | Location | Courtyard'),
    ('Kadal Lab', '2026-10-12 | Count | 68'),
    ('Nilam', '2026-03-21 | Colour | Violet'),
    ('Thendral', '2026-09-12 | Lead | Juniper'),
    ('Kottai', '2026-07-13 | Lead | Cypress'),
    ('Kadal', '2026-07-17 | Location | Bay 9'),
    ('Malar North', '2026-09-20 | Colour | Indigo'),
    ('Thendral', '2026-09-03 | Count | 58'),
    ('Nila', '2026-01-06 | Lead | Birch'),
]
CATEGORIES = ['current'] * 5 + ['dated'] * 4 + ['ambiguous'] * 2 + ['unknown'] * 3
LANGUAGES = ['en', 'ta', 'latin']


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


def path_for(name):
    if not re.fullmatch(r'[A-Za-z]+(?: [A-Za-z]+)*', name):
        raise ValueError('Unexpected synthetic name')
    return f'Projects/{name}.md'


def fixtures():
    docs = {}
    for name, aliases, facts in read('notes.json'):
        key = path_for(name)
        if key in docs:
            raise ValueError('Repeated source')
        docs[key] = '\n'.join(['# ' + name, 'Aliases: ' + ' / '.join(aliases), *facts]) + '\n'
    return docs


def cases(docs, file, keys):
    rows = read(file)
    all_facts = [line for text in docs.values() for line in text.splitlines()[2:]]
    if len(rows) != 42 or len(set(q for _, _, q in rows)) != 42:
        raise ValueError('Missing or repeated question')
    for index, (lang, category, query) in enumerate(rows):
        i = index % 14
        if (lang != LANGUAGES[index // 14] or category != CATEGORIES[i]
                or not query.strip() or len(query) > 300 or len(query.splitlines()) != 1):
            raise ValueError('Invalid question matrix')
        if category in ('current', 'dated'):
            name, line = keys[i]
            src = path_for(name)
            if line not in docs[src].splitlines():
                raise ValueError('Missing required evidence')
            # Other values for this property are potential false answers.
            forbidden = [f for f in all_facts if f != line and f.split(' | ')[1] == line.split(' | ')[1]]
            gold = dict(kind='fact', sources=[src], evidence=[line], forbidden=forbidden)
        elif category == 'ambiguous':
            gold = dict(kind=category, sources=[path_for('Malar North'), path_for('Malar South')],
                        evidence=[], forbidden=all_facts)
        else:
            gold = dict(kind=category, sources=[], evidence=[], forbidden=all_facts)
        yield f'{lang}-{i+1:02}', lang, category, query, gold


def desktop(brain, query):
    result = brain.respond('Ask Obsidian ' + query)
    if result.route != 'obsidian':
        return dict(state='error', items=[])
    if result.text == 'I found no matching project notes in the Obsidian vault.':
        return dict(state='absent', items=[])
    items = []
    for section in result.text.split('\n\n'):
        title, *lines = section.splitlines()
        if not title.startswith('Obsidian · '):
            raise ValueError('Unexpected desktop answer format')
        items.append((title.removeprefix('Obsidian · '), lines))
    return dict(state='matches', items=items)


def summarize(rows):
    result = {}
    for label in ['all', *LANGUAGES, *dict.fromkeys(CATEGORIES)]:
        group = [r for r in rows if label in ('all', r['language'], r['category'])]
        facts = [r for r in group if r['category'] in ('current', 'dated')]
        result[label] = dict(questions=len(group), correct=sum(r['correct'] for r in group),
                             errors=sum(r['state'] == 'error' for r in group),
                             facts=len(facts), top1=sum(r['top1'] for r in facts),
                             hit3=sum(r['hit3'] for r in facts), evidence=sum(r['evidence'] for r in facts),
                             conflicts=sum(not r['safe'] for r in facts))
    return result


def evaluate(root, validation=False):
    questions, keys = ('validation.json', VALIDATION) if validation else ('questions.json', EXPECTED)
    docs = fixtures()
    notes = root / 'vault'
    (notes / 'Projects').mkdir(parents=True)
    for src, text in docs.items():
        file = notes / src
        file.write_text(text, encoding='utf-8')
        os.utime(file, (1700000000, 1700000000))
    db = root / 'generated.enc'
    model = Mock(side_effect=AssertionError('Unexpected model call'))
    rows = {'desktop': [], 'candidate': []}
    with patch.dict(os.environ, {'LYA_OBSIDIAN_VAULT': str(notes), 'LYA_PROJECT_MEMORY_AUTO': '0',
                                'LYA_OBSIDIAN_AUTO_CAPTURE': '0', 'LYA_DATA_DIR': str(root)}), \
            patch.object(vault, '_F', Fernet(Fernet.generate_key())), \
            patch('socket.socket.connect', side_effect=AssertionError('Unexpected network call')) as connect:
        owner = store.create_person('Synthetic Owner', 'admin', db_path=db)
        session = Session('admin', 'Synthetic Owner', 'fixture', owner, 2000)
        brain = Brain(session, approve=lambda *_: True, client=model, local_client=model,
                      db_path=db, clock=lambda: 1000)
        for key, lang, category, query, gold in cases(docs, questions, keys):
            for engine, response in [('desktop', desktop(brain, query)),
                                     ('candidate', find(query, docs, TODAY))]:
                for src, lines in response['items']:
                    if src not in docs or any(line not in docs[src].splitlines() for line in lines):
                        raise ValueError('Unattributed or invented excerpt')
                rows[engine].append(dict(id=key, language=lang, category=category, state=response['state'],
                                         items=response['items'], **grade(gold, response)))
        model.assert_not_called()
        connect.assert_not_called()
    if any((notes / src).read_text(encoding='utf-8') != text for src, text in docs.items()):
        raise ValueError('Fixture mutated')
    files = [HERE / name for name in (questions, 'notes.json', 'score.py', 'candidate.py', 'evaluate.py')]
    files += [ROOT / 'brain' / name for name in ('workflow.py', 'obsidian.py')]
    hashes = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
              for p in files}
    return dict(synthetic=True, questions=questions, as_of=TODAY.isoformat(), inputs_sha256=hashes,
                summary={name: summarize(group) for name, group in rows.items()}, results=rows)


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--validation']):
        raise SystemExit('Expected no arguments or --validation')
    with TemporaryDirectory(prefix='lya-recall-') as temp:
        report = evaluate(Path(temp).resolve(), bool(sys.argv[1:]))
    print(json.dumps(report, ensure_ascii=True))
