"""Windows Phone Chat startup with fake owner metadata and Tailscale replies."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cloud import mobile_local as phone


HOST = 'lya.synthetic.ts.net'
ORIGIN = f'https://{HOST}'
NODE = {'BackendState': 'Running', 'Self': {'DNSName': f'{HOST}.'}}
SERVE = {
    'TCP': {'443': {'HTTPS': True}, '8443': {'HTTPS': True}},
    'Web': {
        f'{HOST}:443': {'Handlers': {'/': {'Proxy': 'http://127.0.0.1:8767'}}},
        f'{HOST}:8443': {'Handlers': {'/': {'Proxy': 'http://127.0.0.1:8768'}}},
    },
}
OWNER = dict(origin=ORIGIN, credential='fake-credential', user_handle='fake-handle',
             person_id='synthetic-owner', counter=0, backup_eligible=False)


def reply(data):
    return SimpleNamespace(stdout=json.dumps(data).encode())


class PhoneStartupTests(unittest.TestCase):
    def test_ready_connection_starts_without_waiting(self):
        with (patch.object(phone.subprocess, 'run', side_effect=[reply(NODE), reply(SERVE)]) as cli,
              patch.object(phone.time, 'sleep') as sleep):
            phone.wait_for_chat_proxy(ORIGIN)
        sleep.assert_not_called()
        self.assertEqual(cli.call_count, 2)

    def test_late_private_route_starts_the_service(self):
        # Windows brought its network up after the old three-minute deadline.
        responses = [reply({'BackendState': 'Starting'})] * 70
        gate_only = {'TCP': {'443': SERVE['TCP']['443']}, 'Web': {f'{HOST}:443': SERVE['Web'][f'{HOST}:443']}}
        responses += [reply(NODE), reply({}), reply(NODE), reply(gate_only), reply(NODE), reply(SERVE)]
        with (patch.object(phone.subprocess, 'run', side_effect=responses),
              patch.object(phone.time, 'sleep') as sleep,
              patch.object(phone.store, 'get_owner_passkey', return_value=OWNER),
              patch.object(phone.provider_credentials, 'read', return_value='GROQ_API_KEY'),
              patch.object(phone.local_whisper, 'available', return_value=False),
              patch.object(phone.ctypes, 'windll', create=True) as windows,
              patch.object(phone, 'PrivateHTTP') as listener,
              patch('builtins.print')):
            windows.shell32.IsUserAnAdmin.return_value = True
            self.assertIsNone(phone.main())
        self.assertEqual(sleep.call_count, 72)
        self.assertGreater(sleep.call_count * phone.PROXY_RETRY_INTERVAL, 180)
        self.assertEqual(listener.call_args.args[0], ('127.0.0.1', phone.PORT))
        listener.return_value.serve_forever.assert_called_once()
        listener.return_value.server_close.assert_called_once()

    def test_public_mapping_never_starts_the_listener(self):
        for port in (443, 8443):
            with self.subTest(port=port):
                public = dict(SERVE, AllowFunnel={f'{HOST}:{port}': True})
                with (patch.object(phone.subprocess, 'run', side_effect=[reply(NODE), reply(public)]),
                      patch.object(phone.time, 'sleep') as sleep,
                      patch.object(phone.store, 'get_owner_passkey', return_value=OWNER),
                      patch.object(phone, 'PrivateHTTP') as listener,
                      patch('builtins.print')):
                    self.assertEqual(phone.main(), 11)
                sleep.assert_not_called()
                listener.assert_not_called()

    def test_timeout_then_transient_cli_exit_can_recover(self):
        responses = [phone.subprocess.TimeoutExpired('tailscale', 3),
                     phone.subprocess.CalledProcessError(1, 'tailscale'), reply(NODE), reply(SERVE)]
        with (patch.object(phone.subprocess, 'run', side_effect=responses),
              patch.object(phone.time, 'sleep') as sleep):
            phone.wait_for_chat_proxy(ORIGIN)
        self.assertEqual(sleep.call_count, 2)

    def test_missing_executable_reports_a_route_error(self):
        with (patch.object(phone.subprocess, 'run', side_effect=FileNotFoundError),
              patch.object(phone.time, 'sleep') as sleep,
              patch.object(phone.store, 'get_owner_passkey', return_value=OWNER),
              patch.object(phone, 'PrivateHTTP') as listener,
              patch('builtins.print')):
            self.assertEqual(phone.main(), 11)
        sleep.assert_not_called()
        listener.assert_not_called()

    def test_missing_owner_and_missing_provider_report_distinct_results(self):
        with (patch.object(phone.store, 'get_owner_passkey', side_effect=[None, OWNER]),
              patch.object(phone, 'wait_for_chat_proxy') as wait,
              patch.object(phone.provider_credentials, 'read', return_value=''),
              patch.object(phone, 'PrivateHTTP') as listener,
              patch('builtins.print')):
            self.assertEqual(phone.main(), 10)
            wait.assert_not_called()
            self.assertEqual(phone.main(), 12)
        wait.assert_called_once_with(ORIGIN)
        listener.assert_not_called()

    def test_busy_local_port_reports_a_distinct_result(self):
        with (patch.object(phone.store, 'get_owner_passkey', return_value=OWNER),
              patch.object(phone, 'wait_for_chat_proxy'),
              patch.object(phone.provider_credentials, 'read', return_value='GROQ_API_KEY'),
              patch.object(phone.local_whisper, 'available', return_value=False),
              patch.object(phone.ctypes, 'windll', create=True) as windows,
              patch.object(phone, 'PrivateHTTP', side_effect=OSError('Port in use')),
              patch('builtins.print')):
            windows.shell32.IsUserAnAdmin.return_value = True
            self.assertEqual(phone.main(), 13)
