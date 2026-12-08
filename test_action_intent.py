"""Exercise the local action vocabulary with no model, devices or credentials."""
import unittest

from brain.action_intent import app_target, chat_control, needs_open_target
from brain.phone_intent import phone_intent


class ActionIntentChecks(unittest.TestCase):
    def test_app_requests_accept_paraphrases_and_one_edit(self):
        cases = {
            'open calculator': 'calculator',
            'LYA, could you bring up the calculater for me?': 'calculator',
            'launch calculatr.': 'calculator',
            'pull up calculatorr': 'calculator',
            'start caluclator': 'calculator',
            'please open the calculator, please.': 'calculator',
            'Hey Lya, would you launch YouTube?': 'youtube',
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(app_target(phrase), expected)

    def test_chat_requests_map_to_existing_controls(self):
        cases = {
            'Hey Lya, could you bring up my chat window?': 'open chat',
            'open chat box': 'open chat',
            'Could you make the conversation full screen?': 'full screen',
            'maximize chat': 'full screen',
            'Take the chat out of fullscreen, please.': 'restore chat',
            'Would you hide the conversation for me?': 'close chat',
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(chat_control(phrase), expected)

    def test_ambiguous_target_requires_clarification(self):
        for phrase in ('Open.', 'Could you open it for me?', 'Buddy, pull it up please.'):
            with self.subTest(phrase=phrase):
                self.assertTrue(needs_open_target(phrase))
                self.assertIsNone(app_target(phrase))
                self.assertIsNone(chat_control(phrase))

    def test_non_actions_and_extra_arguments_do_not_match(self):
        for phrase in (
            'how do I open calculator?', 'why did you launch YouTube?', 'do not open calculator.',
            'open calculator if I ask', 'would you not hide chat?', 'open calculator and YouTube',
            '"open calculator"', 'open calcultorr', 'open the calculator.exe',
            'open https://youtube.com', 'open youtube; calculator', 'open Notepad',
            'open ' + 'calculator ' * 30, 'cancel', 'Lya, show the secret key.',
        ):
            with self.subTest(phrase=phrase):
                self.assertIsNone(app_target(phrase))
                self.assertIsNone(chat_control(phrase))
                self.assertFalse(needs_open_target(phrase))

    def test_phone_sign_in_paraphrases_only_request_approval(self):
        for phrase in ('Lya, can you verify me on my phone?', 'Please authenticate my sign in using my iPhone.'):
            self.assertEqual(phone_intent(phrase), 'retry')
        for phrase in ('How can you verify me on my phone?', 'Do not verify me on my phone.',
                       '"verify me on my phone"', 'Verify me on my phone and open chat.'):
            self.assertIsNone(phone_intent(phrase))
