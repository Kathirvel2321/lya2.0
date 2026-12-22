"""Local invariants, independent of question list and expected answers."""
from datetime import date
import unicodedata
import unittest
from candidate import find

DAY = date(2026, 11, 30)
DOCS = {
    'River.md': '# River\nAliases: ஆறு\n2026-08-05 | Count | 12\n2026-06-04 | Count | 10\n',
    'River Park.md': '# River Park\nAliases: கோட்டை\n2026-08-01 | Count | 21\n',
    'Stone.md': '# Stone\nAliases: கல்\n2026-07-10 | Count | 50\n',
}


class Checks(unittest.TestCase):
    def test_reordered_facts_and_date_boundary(self):
        for text, value in [('River count on 2026-08-05', '12'), ('River count on 2026-08-04', '10')]:
            reply = find(text, DOCS, DAY)
            self.assertEqual(reply['state'], 'matches')
            self.assertEqual(reply['items'][0][0], 'River.md')
            self.assertTrue(reply['items'][0][1][0].endswith(' | ' + value))

    def test_two_entities_keep_separate_meanings(self):
        self.assertEqual(find('River Park count', DOCS, DAY)['items'][0][0], 'River Park.md')
        self.assertEqual(find('River Park or Stone count', DOCS, DAY),
                         {'state': 'clarify', 'items': [('River Park.md', []), ('Stone.md', [])]})

    def test_composed_and_decomposed_tamil(self):
        query = 'கோட்டை எண்ணிக்கை'
        self.assertEqual(find(query, DOCS, DAY)['state'], 'matches')
        self.assertEqual(find(query, DOCS, DAY), find(unicodedata.normalize('NFD', query), DOCS, DAY))

    def test_unsupported_or_unavailable(self):
        for query in ('River count 2026-02-31', 'River count 2027-04-01', 'River count in 2025',
                      'River count 2026-04-05', 'River count 2026-07-01 2026-08-01', 'Stone location',
                      'Stone colour and count', 'Stonework count', 'River count in 2026-01-03 or 2025'):
            with self.subTest(query=query):
                self.assertEqual(find(query, DOCS, DAY), {'state': 'absent', 'items': []})

    def test_inflected_qualifier_never_falls_back_to_parent(self):
        docs = {'A.md': '# Pine\nAliases: பனி\n2026-01-01 | Count | 10\n',
                'B.md': '# Pine Lab\nAliases: பனி மையம்\n2026-01-01 | Count | 20\n'}
        self.assertEqual(find('பனி மையத்தின் எண்ணிக்கை', docs, DAY)['items'][0][0], 'B.md')
        for q in ('பனி மையங்களின் எண்ணிக்கை', 'Pine Labs count', 'Pine Laboratory count'):
            with self.subTest(query=q):
                self.assertEqual(find(q, docs, DAY), {'state': 'absent', 'items': []})

    def test_disputed_same_date_values(self):
        docs = {**DOCS, 'River.md': DOCS['River.md'] + '2026-08-05 | Count | 18\n'}
        self.assertEqual(find('River count', docs, DAY), {'state': 'absent', 'items': []})


if __name__ == '__main__':
    unittest.main()
