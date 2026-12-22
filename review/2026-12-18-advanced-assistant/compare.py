"""Replay the December 14 question sets through both authenticated desktop commands."""
import json
import os
from datetime import datetime
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE.parent / '2026-12-14-multilingual-recall')]
import evaluate as fixture
from cryptography.fernet import Fernet
from brain.workflow import Brain
from security import vault
from security.policy import Session
from storage import store


def answer(brain, query):
    out = brain.respond('Obsidian answer ' + query)
    assert out.route == 'obsidian', out.route
    state = out.stages[-2].removeprefix('dated_')
    title, *lines = out.text.splitlines()
    if state == 'matches':
        assert title.startswith('Obsidian · ')
        return dict(state=state, items=[(title.removeprefix('Obsidian · '), lines)])
    if state == 'clarify' and lines:
        return dict(state=state, items=[(src, []) for src in lines])
    return dict(state='absent' if state == 'absent' else 'error', items=[])


def compare(root):
    docs = fixture.fixtures()
    folder = root / 'vault'
    (folder / 'Projects').mkdir(parents=True)
    for src, content in docs.items():
        path = folder / src
        path.write_text(content, encoding='utf-8')
        os.utime(path, (1700000000, 1700000000))
    model = Mock(side_effect=AssertionError('Unexpected model request'))
    now = datetime(2026, 12, 14, 12).timestamp()
    db = root / 'owner.enc'
    report = {'synthetic': True, 'as_of': '2026-12-14'}
    with patch.dict(os.environ, {'LYA_OBSIDIAN_VAULT': str(folder), 'LYA_DATA_DIR': str(root),
                                 'LYA_OBSIDIAN_AUTO_CAPTURE': '0', 'LYA_PROJECT_MEMORY_AUTO': '0'}), \
            patch.object(vault, '_F', Fernet(Fernet.generate_key())), \
            patch('socket.socket.connect', side_effect=AssertionError('Network call')) as network:
        owner = store.create_person('Synthetic Owner', 'admin', db_path=db)
        brain = Brain(Session('admin', 'Test', 'fixture', owner, now+3600), approve=lambda *_: True,
                      client=model, local_client=model, clock=lambda: now, db_path=db)
        for file, keys in [('questions.json', fixture.EXPECTED), ('validation.json', fixture.VALIDATION)]:
            report[file] = {}
            for name, reader in [('search', fixture.desktop), ('dated', answer)]:
                rows = []
                for key, lang, category, query, gold in fixture.cases(docs, file, keys):
                    response = reader(brain, query)
                    for src, lines in response['items']:
                        assert src in docs and all(line in docs[src].splitlines() for line in lines)
                    rows.append(dict(id=key, language=lang, category=category, state=response['state'],
                                     **fixture.grade(gold, response)))
                report[file][name] = {**fixture.summarize(rows),
                                      'misses': [r['id'] for r in rows if not r['correct']]}
        model.assert_not_called()
        network.assert_not_called()
    assert all((folder / src).read_text(encoding='utf-8') == text for src, text in docs.items())
    return report


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        print(json.dumps(compare(Path(temp).resolve()), indent=2))
