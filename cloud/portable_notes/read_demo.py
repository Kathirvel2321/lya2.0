"""Read only the temporary demo vault with the active Markdown reader."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brain.obsidian import recall


def verify(revision):
    folder = Path.cwd()
    if folder.name != 'vault' or not folder.parent.name.startswith('lya-note-demo-'):
        raise ValueError('Expected the generated sample vault.')
    os.environ['LYA_OBSIDIAN_VAULT'] = str(folder)
    matches = recall('Harbor garden planters', lambda: None)
    if revision == '3':
        return not matches
    color, verb = {'1': ('blue', 'Label'), '2': ('green', 'Water')}[revision]
    return (len(matches) == 1 and matches[0].source == 'Projects/harbor.md'
            and f'The sample garden uses {color} planters.' in matches[0].excerpts
            and matches[0].next_step == f'{verb} the seedlings.')


if __name__ == '__main__':
    raise SystemExit(0 if verify(sys.argv[1]) else 1)
