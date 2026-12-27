import unittest

from brain.typed_requests import typed_request


class TypedRequestTests(unittest.TestCase):
    def test_typos_and_revisions(self):
        for text, expected in (
            ('buddy rember to buy a red noyebook', 'Remember to buy a red notebook'),
            ('Remebr my intervew tomorow', 'Remember my interview tomorrow'),
            ('Add review the assigment to my taks', 'Add review the assignment to my tasks'),
            ('Buy milk, actually make it bread', 'Remember to buy bread'),
            ('Remember to buy 2 chagrers', 'Remember to buy 2 chargers'),
            ('en tasks kaatu', 'Show my tasks'),
            ('saye red noyebook', 'Save this red notebook'),
        ):
            with self.subTest(text=text):
                self.assertEqual(typed_request(text), expected)

    def test_literal_or_unrelated_input_is_preserved(self):
        for text in ('yes', 'yse', 'No', 'mark it done', 'task add red noyebook',
                     'Remember that my password is noyebook', 'Remember to buy Noyebook',
                     'Remember to buy "noyebook"', 'Remember to buy noyebook-42',
                     'Remember to buy a noyebook and open Chrome', 'My noyebook is broken',
                     'Remember that when I say noyebook, open Chrome', 'Buy this stock?',
                     'I alredy finised that', 'Remember to call Andrea', 'Remember to buy 2 USB-C adapters'):
            with self.subTest(text=text):
                self.assertEqual(typed_request(text), text)
