"""Exercise the native protocol over loopback using generated passkeys and a screen fixture."""
import http.client
import json
import threading
import unittest
from unittest.mock import Mock

from cloud.mobile import COOKIE, PrivateHTTP, digest
from cloud.native_phone import NativePhone
import test_mobile as fixture


class NativePhoneChecks(unittest.TestCase):
    def setUp(self):
        mobile = fixture.MobileChecks()
        mobile.setUp()
        self.addCleanup(mobile.doCleanups)
        self.mobile = mobile
        self.app = mobile.app
        self.app.laptop_hosted = True
        self.app.native_phone = NativePhone(self.app)
        self.screen = self.app.screen_share = Mock()
        self.screen.request.return_value = 'f' * 32
        self.server = PrivateHTTP(('127.0.0.1', 0), self.app)
        worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)
        self.verifier = 'v' * 43

    def request(self, path, data=None, *, origin=fixture.ORIGIN, cookie=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        headers = {'Host': 'lya.synthetic.ts.net', 'Origin': origin}
        if cookie:
            headers['Cookie'] = cookie
        try:
            if data is None:
                conn.request('GET', path, headers=headers)
            else:
                headers['Content-Type'] = 'application/json'
                conn.request('POST', path, body=json.dumps(data), headers=headers)
            response = conn.getresponse()
            raw = response.read()
            if response.getheader('Content-Type') == 'application/json':
                raw = json.loads(raw)
            return response.status, raw, dict(response.getheaders())
        finally:
            conn.close()

    def start(self):
        code, body, _ = self.request('/native/start', {'challenge': digest(self.verifier)})
        self.assertEqual(code, 200)
        return body['flow']

    def prove(self, flow, **response_fields):
        ticket = self.app.native_phone.flows[digest(flow)]['options']['ticket']
        return self.request('/native/prove', {'flow': flow, 'response': self.mobile.response(ticket, **response_fields)})

    def exchange(self, flow, verifier=None):
        return self.request('/native/exchange', dict(flow=flow, verifier=verifier or self.verifier))

    def test_existing_owner_sign_in_and_screen_exchange_keep_browser_session_separate(self):
        browser_token = self.mobile.pair()
        flow = self.start()
        code, page, headers = self.request('/native/authorize')
        self.assertEqual(code, 200)
        self.assertIn(b'navigator.credentials', page)
        self.assertNotIn(b'__NONCE__', page)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        code, options, headers = self.request('/native/options', {'flow': flow})
        self.assertEqual((code, options['phase']), (200, 'get'))
        self.assertNotIn('ticket', options)
        self.assertNotIn('Set-Cookie', headers)
        code, options, headers = self.prove(flow)
        self.assertEqual((code, options['phase']), (200, 'get'))
        self.assertNotIn('Set-Cookie', headers)
        self.assertIsNotNone(self.app.store.credential())
        self.screen.request.assert_not_called()
        self.assertEqual(self.exchange(flow)[0], 403)
        code, ready, headers = self.prove(flow)
        self.assertEqual((code, ready), (200, {'ready': True}))
        self.assertNotIn('Set-Cookie', headers)
        self.assertIsNone(self.screen.request.call_args.kwargs['owner_stamp'])
        self.assertEqual(self.exchange(flow, 'x' * 43)[0], 403)
        code, answer, headers = self.exchange(flow)
        self.assertEqual((code, answer), (200, {'share': 'f' * 32}))
        self.assertTrue(headers['Set-Cookie'].startswith(COOKIE + '='))
        self.assertIn('Secure; HttpOnly; SameSite=Strict', headers['Set-Cookie'])
        cookie = headers['Set-Cookie'].split(';')[0]
        self.assertEqual(self.exchange(flow)[0], 403)

        def mocked_screen(path, token, data):
            self.assertEqual(self.app.session(token)['stamp'], self.app.store.credential()['stamp'])
            self.assertEqual(data['share'], 'f' * 32)
            if path == '/screen/frame':
                return b'fixture JPEG', 9
            if path == '/screen/input':
                self.assertEqual(data['revision'], 9)
                return {'phase': 'active', 'applied': True}
            return {'phase': 'ended'}

        self.screen.phone.side_effect = mocked_screen
        code, frame, headers = self.request('/screen/frame', {'share': 'f' * 32, 'after': 0}, cookie=cookie)
        self.assertEqual((code, frame, headers['X-LYA-Frame']), (200, b'fixture JPEG', '9'))
        self.assertEqual(self.request('/screen/input',
            {'share': 'f' * 32, 'x': 5000, 'y': 6000, 'gesture': 'click', 'revision': 9}, cookie=cookie)[1]['applied'], True)
        self.assertEqual(self.request('/screen/stop', {'share': 'f' * 32}, cookie=cookie)[1]['phase'], 'ended')
        self.assertEqual(self.request('/logout', {}, cookie=cookie)[0], 200)
        self.assertEqual(self.request('/screen/frame', {'share': 'f' * 32}, cookie=cookie)[0], 403)
        self.assertEqual(self.request('/session', {}, cookie=f'{COOKIE}={browser_token}')[0], 200)

    def test_cross_origin_and_invalid_webauthn_proof(self):
        self.mobile.pair()
        self.assertEqual(self.request('/native/start', {'challenge': digest(self.verifier)},
                                     origin='https://wrong.synthetic.ts.net')[0], 403)
        flow = self.start()
        self.assertIn(self.prove(flow, cross=True)[0], (400, 403))
        self.assertEqual(self.exchange(flow)[0], 403)
        self.screen.request.assert_not_called()

    def test_expired_or_revoked_session_never_exchanges(self):
        self.mobile.pair()
        flow = self.start()
        self.assertEqual(self.prove(flow)[0], 200)
        self.assertEqual(self.prove(flow)[0], 200)
        self.mobile.now += 10
        self.assertEqual(self.exchange(flow)[0], 403)
        flow = self.start()
        self.assertEqual(self.prove(flow)[0], 200)
        self.assertEqual(self.prove(flow)[0], 200)
        self.app.store.control('revoke', fixture.BINDING, self.mobile.now)
        self.assertEqual(self.exchange(flow)[0], 403)

    def test_hosted_service_hides_native_endpoints(self):
        self.app.laptop_hosted = False
        self.app.native_phone = None
        self.assertEqual(self.request('/native/authorize')[0], 404)
        self.assertEqual(self.request('/native/start', {'challenge': digest(self.verifier)})[0], 403)
        self.assertEqual(self.request('/')[0], 200)

    def test_without_existing_owner_native_pairing_cannot_enroll(self):
        invite = self.app.store.control('invite', fixture.BINDING, self.mobile.now)['token']
        self.assertEqual(self.request('/native/start', {'challenge': digest(self.verifier)})[0], 403)
        self.assertEqual(self.request('/native/start', {'challenge': digest(self.verifier), 'invite': invite})[0], 400)
        self.assertIsNone(self.app.store.credential())
