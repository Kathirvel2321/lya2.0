"""Exercise the scheduled alert with a fake subscription and no network."""
import unittest
from unittest.mock import patch

from pywebpush import WebPushException
from requests import Response
from requests.exceptions import ConnectionError, ReadTimeout, SSLError

from security import laptop_sign_in


class LaptopSignInChecks(unittest.TestCase):
    def setUp(self):
        self.owner = {'origin': 'https://laptop.example.test'}
        self.record = {'subscription': 'synthetic'}
        self.get_owner = self.enterContext(patch.object(laptop_sign_in, 'get_owner_passkey', return_value=self.owner))
        self.load = self.enterContext(patch.object(laptop_sign_in.owner_push, 'load', return_value=self.record))
        self.send = self.enterContext(patch.object(laptop_sign_in.owner_push, 'send_laptop_sign_in'))
        self.sleep = self.enterContext(patch.object(laptop_sign_in.time, 'sleep'))

    def test_sign_in_recovers_when_network_becomes_available(self):
        self.send.side_effect = [ConnectionError(), self.apple_error(503), None]
        self.assertEqual(laptop_sign_in.main(), 0)
        self.assertEqual(self.send.call_count, 3)
        self.send.assert_called_with(self.record, self.owner['origin'])
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [5, 10])

    def test_persistent_outage_has_a_bounded_retry_budget(self):
        self.send.side_effect = ConnectionError()
        self.assertEqual(laptop_sign_in.main(), laptop_sign_in.PUSH_UNREACHABLE)
        self.assertEqual(self.send.call_count, 4)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [5, 10, 20])

    def test_expired_subscription_and_ambiguous_failures_do_not_retry(self):
        for reason, expected in (
            (self.apple_error(410), laptop_sign_in.PHONE_SUBSCRIPTION_UNAVAILABLE),
            (self.apple_error(403), laptop_sign_in.PUSH_FAILED),
            (SSLError(), laptop_sign_in.PUSH_FAILED),
            (ReadTimeout(), laptop_sign_in.PUSH_FAILED),
        ):
            with self.subTest(reason=reason):
                self.send.reset_mock()
                self.send.side_effect = reason
                self.assertEqual(laptop_sign_in.main(), expected)
                self.send.assert_called_once()
        self.sleep.assert_not_called()

    def test_store_and_subscription_failures_have_distinct_results(self):
        self.load.return_value = None
        self.assertEqual(laptop_sign_in.main(), laptop_sign_in.PHONE_SUBSCRIPTION_UNAVAILABLE)
        self.get_owner.side_effect = TimeoutError()
        self.assertEqual(laptop_sign_in.main(), laptop_sign_in.STORE_UNAVAILABLE)
        self.send.assert_not_called()

    def test_unlock_keeps_the_existing_single_attempt(self):
        with patch.object(laptop_sign_in.owner_push, 'send_laptop_unlock', side_effect=ConnectionError()) as unlock:
            self.assertEqual(laptop_sign_in.main(unlock=True), 1)
        unlock.assert_called_once_with(self.record, self.owner['origin'])
        self.send.assert_not_called()
        self.sleep.assert_not_called()

    @staticmethod
    def apple_error(status):
        response = Response()
        response.status_code = status
        return WebPushException('Simulated Apple response', response=response)
