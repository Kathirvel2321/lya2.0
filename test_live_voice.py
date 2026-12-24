"""Live voice launcher checks with a fake provider, key and loopback requests."""
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch
import urllib.error

from cloud import live_voice

KEY = 'synthetic-key'


class LiveVoiceTests(unittest.TestCase):
    def serve(self, token):
        server = live_voice.create_server(KEY, token)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.origin = f'http://127.0.0.1:{server.server_port}'
        self.port = server.server_port

    def request(self, method, path, **headers):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        return response.status, response.read().decode(), response.headers

    def test_page_gets_a_token_and_never_the_key(self):
        keys = []
        self.serve(lambda key: keys.append(key) or 'auth_tokens/synthetic')
        for path in live_voice.ASSETS:
            status, text, headers = self.request('GET', path)
            self.assertEqual(status, 200)
            self.assertNotIn(KEY, text)
            self.assertIn('connect-src \'self\' wss://generativelanguage.googleapis.com', headers['Content-Security-Policy'])
        status, text, _ = self.request('POST', '/call', Origin=self.origin)
        self.assertEqual((status, keys), (201, [KEY]))
        self.assertNotIn(KEY, text)
        self.assertTrue(json.loads(text)['url'].endswith('?access_token=auth_tokens/synthetic'))

    def test_other_sites_and_hostnames_cannot_start_a_call(self):
        self.serve(lambda key: self.fail('token requested'))
        self.assertEqual(self.request('POST', '/call')[0], 403)
        self.assertEqual(self.request('POST', '/call', Origin='https://example.com')[0], 403)
        self.assertEqual(self.request('POST', '/call', Origin=self.origin, Host='example.com')[0], 403)
        self.assertEqual(self.request('GET', '/', Host='example.com')[0], 403)
        self.assertEqual(self.request('GET', '/live_voice.py')[0], 404)

    def test_token_fixes_the_free_model_and_instructions(self):
        sent = []

        def provider(request, timeout):
            sent.append(request)
            return io.BytesIO(b'{"name": "auth_tokens/synthetic"}')

        self.assertEqual(live_voice.create_token(KEY, provider), 'auth_tokens/synthetic')
        body = json.loads(sent[0].data)
        self.assertEqual(body['uses'], 1)
        self.assertEqual(body['bidiGenerateContentSetup']['model'], 'models/gemini-4-live')
        self.assertIn('My ears are the laptop microphone', json.dumps(body))
        self.assertNotIn(KEY, sent[0].full_url)

    def test_provider_failures_are_plain_and_hide_details(self):
        def failing(code, detail):
            def provider(request, timeout):
                raise urllib.error.HTTPError(request.full_url, code, 'x', {}, io.BytesIO(detail.encode()))
            return provider

        for code, detail, expected in ((400, 'API_KEY_INVALID', 'did not accept'), (429, 'secret detail', 'free limit'),
                                       (500, 'secret detail', 'HTTP 500')):
            with self.subTest(code=code), self.assertRaises(live_voice.LiveVoiceError) as caught:
                live_voice.create_token(KEY, failing(code, detail))
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn('secret detail', str(caught.exception))
        with self.assertRaises(live_voice.LiveVoiceError):
            live_voice.create_token(KEY, lambda request, timeout: io.BytesIO(b'{}'))

    def test_key_is_saved_only_after_yes(self):
        for answer, saved in (('', 0), ('y', 1)):
            with self.subTest(answer=answer), patch.dict('os.environ', {live_voice.KEY_NAME: ''}), \
                 patch.object(live_voice.provider_credentials, 'read', return_value=''), \
                 patch.object(live_voice.provider_credentials, 'write') as write, \
                 patch('getpass.getpass', return_value=KEY), patch('builtins.input', return_value=answer):
                self.assertEqual(live_voice.find_key(), KEY)
                self.assertEqual(write.call_count, saved)


if __name__ == '__main__':
    unittest.main()
