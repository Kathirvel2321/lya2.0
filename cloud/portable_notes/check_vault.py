"""Verify the fixture via LYA's active Markdown reader inside a temporary vault."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from brain.obsidian import recall


def render(number):
    output = subprocess.run(['node', 'preview.mjs', f'--revision={number}'], cwd=HERE,
                            check=True, capture_output=True, timeout=10, encoding='utf-8')
    return json.loads(output.stdout)


class VaultCheck(unittest.TestCase):
    def test_same_synthetic_revision_across_all_renderers(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LYA_OBSIDIAN_VAULT=folder):
            path = Path(folder) / 'Projects' / 'harbor.md'
            path.parent.mkdir()
            for revision, color, verb in [(1, 'blue', 'Label'), (2, 'green', 'Water')]:
                preview = render(revision)
                note = preview['obsidian']
                self.assertEqual(note['path'], 'Projects/harbor.md')
                self.assertEqual(preview['notion']['creation_mode'], 'draft')
                self.assertEqual(preview['syncDraft']['creation_mode'], 'draft')
                page, = preview['syncDraft']['pages']
                self.assertEqual(page['content'], 'LYA synthetic demo · harbor · ready')
                path.write_text(note['content'], encoding='utf-8')
                matches = recall(f'Harbor garden {color} planters', lambda: None)
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0].source, note['path'])
                self.assertEqual(matches[0].next_step, f'{verb} the seedlings.')
                summary = f'The sample garden uses {color} planters.'
                self.assertIn(summary, matches[0].excerpts)
                notion = preview['notion']['pages'][0]['content']
                for text in [notion, preview['paragraph'], preview['telegram']]:
                    self.assertIn(matches[0].next_step, text)
                    self.assertIn(summary, text)
                self.assertIn(f'revision: {revision}', note['content'])
                self.assertIn(f'Revision {revision}', notion)
                self.assertIn(f'revision {revision}', preview['paragraph'])
                self.assertIn(f'rev {revision}', preview['telegram'])
            removed = render(3)
            self.assertIsNone(removed['obsidian'])
            self.assertIsNone(removed['notion'])
            path.unlink()
            self.assertFalse(recall('Harbor garden planters', lambda: None))
            for text in [removed['paragraph'], removed['telegram']]:
                self.assertIn('removed', text)
                self.assertNotRegex(text, 'planters|seedlings')


if __name__ == '__main__':
    unittest.main()
