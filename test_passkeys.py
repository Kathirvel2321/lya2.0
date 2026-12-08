"""Synthetic WebAuthn keys/temp encrypted stores only; never opens owner sensors/browser."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).parent / 'desktop'))
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.utils import websafe_decode, websafe_encode
from fido2.webauthn import AttestedCredentialData, AttestationObject, AuthenticatorData, CollectedClientData
from security import vault
from security.approval import ApprovalGate, Challenge
from security.passkeys import PasskeyCeremony
from storage import store


class SyntheticPasskeys:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'identity.enc'
        self.fake_key = patch.object(vault, '_F', Fernet(Fernet.generate_key()))
        self.fake_key.start()
        self.addCleanup(self.fake_key.stop)
        self.addCleanup(self.tmp.cleanup)
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential = AttestedCredentialData.create(bytes(16), b'synthetic-credential',
                            ES256.from_cryptography_key(self.key.public_key()))
        self.ceremonies = []
        self.addCleanup(lambda: [c.close() for c in self.ceremonies])

    def ceremony(self, **kwargs):
        c = PasskeyCeremony(db_path=self.db, **kwargs)
        self.ceremonies.append(c)
        return c

    def response(self, c, *, create=False, origin=None, challenge=None, rp='localhost',
                 flags=None, counter=0, key=None, handle=None, cross_origin=False):
        client = CollectedClientData.create('webauthn.create' if create else 'webauthn.get',
            challenge or websafe_decode(c.state['challenge']), origin or c.origin, cross_origin=cross_origin)
        auth = AuthenticatorData.create(hashlib.sha256(rp.encode()).digest(),
            flags if flags is not None else (0x4d if create else 0x0d), counter,
            self.credential if create else b'')
        response = dict(clientDataJSON=websafe_encode(bytes(client)))
        if create:
            response['attestationObject'] = websafe_encode(bytes(AttestationObject.create('none', auth, {})))
        else:
            response.update(authenticatorData=websafe_encode(bytes(auth)),
                signature=websafe_encode((key or self.key).sign(bytes(auth) + client.hash, ec.ECDSA(hashes.SHA256()))),
                userHandle=websafe_encode(c.user_handle if handle is None else handle))
        return dict(id=websafe_encode(self.credential.credential_id),
                    rawId=websafe_encode(self.credential.credential_id), type='public-key', response=response)

    def enroll(self, *, counter=0):
        c = self.ceremony(name='Synthetic owner')
        self.assertEqual(c.complete(self.response(c, create=True)), {'confirm': True})
        self.assertIsNone(store.get_primary_admin(self.db))
        self.assertEqual(c.complete(self.response(c, counter=counter)), {'verified': True})
        return c.result

    def request(self, c, path='/options', data=None, **headers):
        # The details endpoint runs the real scrypt verifier even in this fixture.
        connection = http.client.HTTPConnection('127.0.0.1', c.http.server_port,
                                                timeout=15 if path == '/details' else 3)
        base = {'Host': c.origin[7:], 'Origin': c.origin, 'X-LYA-Ceremony': c.token,
                'Content-Type': 'application/json'}
        base.update(headers)
        # A rejected Transfer-Encoding header needs no body. Unread bytes can reset
        # the Windows test connection before it receives the rejection.
        body = None if 'Transfer-Encoding' in base else json.dumps({} if data is None else data)
        connection.request('POST', path, body, base)
        response = connection.getresponse()
        code, body = response.status, response.read()
        connection.close()
        return code, body

class PasskeyChecks(SyntheticPasskeys, unittest.TestCase):
    direct_origin = 'https://laptop.private-test.ts.net'
    fake_phrase = 'test-only-phrase-for-lya'

    def direct_ceremony(self, **kwargs):
        return self.ceremony(phone_origin=self.direct_origin, phone_port=0, **kwargs)

    def test_notification_setup_returning_owner_and_sensitive_action(self):
        from security import owner_push
        from security.policy import PROCESS_SESSION_END
        from brain.workflow import Brain
        c = self.direct_ceremony()
        self.confirm_phone_setup(c)
        c.finish_registration({'skip':True})
        setup = self.direct_ceremony(notification_setup=True)
        receiver = ec.generate_private_key(ec.SECP256R1())
        subscription = {'endpoint':'https://web.push.apple.com/opaque-test',
                        'keys':{'p256dh':owner_push.public_key(receiver), 'auth':websafe_encode(bytes(16))}}
        with self.assertRaises(PermissionError):
            setup.subscribe(subscription)
        code = setup.setup_code
        self.assertEqual(self.phone_request(setup, '/push/claim', {'code':code}, **{'X-LYA-Ceremony':''})[0], 200)
        self.assertEqual(self.phone_request(setup, '/push/claim', {'code':code}, **{'X-LYA-Ceremony':''})[0], 400)
        setup.submit_details({'phrase':self.fake_phrase})
        result = setup.complete(self.response(setup,rp=setup.host))
        self.assertTrue(result['notifications'])
        self.assertIsNone(setup.result)
        self.assertEqual(self.phone_request(setup, '/push/subscribe', subscription)[0], 200)
        self.assertNotIn(subscription['endpoint'].encode(),self.db.read_bytes())

        opening = self.direct_ceremony(prefer_push=True)
        self.assertEqual(opening.phase,'authenticate')
        self.assertIsNotNone(opening.push_record)
        self.assertEqual(opening.complete(self.response(opening,rp=opening.host)),{'verified':True})
        self.assertEqual(opening.result.verified_until,PROCESS_SESSION_END)
        self.assertTrue(opening.result.owner_binding)
        brain = Brain(db_path=self.db, client=lambda _: 'Public answer')
        brain.request_phone_owner = True
        self.assertEqual(brain.respond('hello').text,'Public answer')
        self.assertEqual(brain.respond('what is my name').route,'owner-sign-in')
        brain.bind_session(opening.result)
        self.assertNotEqual(brain.respond('what is my name').route,'blocked')
        self.assertEqual(brain.respond('forget name').route,'blocked')

        sensitive = Challenge('synthetic-delete',opening.result,'memory_forget','forget name',time.monotonic()+60)
        approval = self.direct_ceremony(approval=sensitive,prefer_push=True)
        self.assertEqual(approval.phase,'unlock')
        with self.assertRaises(PermissionError):
            approval.complete({})
        approval.submit_details({'phrase':self.fake_phrase})
        self.assertEqual(approval.complete(self.response(approval,rp=approval.host)),{'verified':True})
        self.assertEqual(approval.result,sensitive)

        response = Mock(status_code=201, text='', headers={})
        with patch('requests.Session.post', return_value=response) as post:
            owner_push.send(opening.push_record,opening.origin,opening.token)
        args, kwargs = post.call_args
        self.assertEqual(args,(subscription['endpoint'],))
        self.assertFalse(kwargs['allow_redirects'])
        self.assertEqual(kwargs['headers']['Urgency'],'high')
        self.assertNotIn(opening.token.encode(),kwargs['data'])
        from security import laptop_sign_in
        with (patch.object(laptop_sign_in, 'get_owner_passkey', return_value=opening.owner),
              patch.object(owner_push, 'load', return_value=opening.push_record),
              patch('pywebpush.webpush', return_value=response) as push):
            self.assertEqual(laptop_sign_in.main(), 0)
            self.assertEqual(json.loads(push.call_args.kwargs['data']), {'event': 'laptop-sign-in'})
            self.assertEqual(push.call_args.kwargs['headers']['Urgency'], 'normal')
            self.assertEqual(laptop_sign_in.main(unlock=True), 0)
            self.assertEqual(json.loads(push.call_args.kwargs['data']), {'event': 'laptop-unlock'})
            self.assertEqual(push.call_args.kwargs['headers']['Urgency'], 'high')
        with self.assertRaises(ValueError):
            owner_push.checked_subscription(dict(subscription,endpoint='https://web.push.apple.com.invalid/'))

    def test_private_phone_proxy_requires_own_hostname_https_and_no_funnel(self):
        from security.passkeys import check_phone_proxy
        host = self.direct_origin.removeprefix('https://')
        node = {'BackendState':'Running', 'Self':{'DNSName':host+'.'}}
        mapping = {'TCP':{'443':{'HTTPS':True}},
                   'Web':{host+':443':{'Handlers':{'/':{'Proxy':'http://127.0.0.1:8767'}}}}}
        def reply(*args, **kwargs):
            return Mock(stdout=json.dumps(mapping if 'serve' in args[0] else node).encode())
        with patch('security.passkeys.subprocess.run', side_effect=reply):
            check_phone_proxy(self.direct_origin)
            with self.assertRaises(PermissionError):
                check_phone_proxy('https://other.private-test.ts.net')
            mapping['AllowFunnel'] = {host+':443':True}
            with self.assertRaises(PermissionError):
                check_phone_proxy(self.direct_origin)

    def phone_request(self, c, path='/options', data=None, **headers):
        return self.request(c, path, data, **({'Host': c.host} | headers))

    def confirm_phone_setup(self, c):
        rp = c.host
        self.assertEqual(c.complete(self.response(c, create=True, rp=rp)), {'details': True})
        self.assertIsNone(c.options_json()['publicKey'])
        with self.assertRaises(PermissionError):
            c.complete({})
        self.assertIsNone(store.get_owner_passkey(self.db))
        code = c.pairing_code
        invitation = c.token
        self.assertEqual(self.phone_request(c, '/details',
            dict(name='Synthetic direct owner', code=code, phrase=self.fake_phrase))[0], 200)
        self.assertNotEqual(c.token, invitation)
        self.assertEqual(self.phone_request(c, **{'X-LYA-Ceremony':invitation})[0], 403)
        self.assertEqual(c.pairing_code, '')
        self.assertIsNone(store.get_owner_passkey(self.db))
        self.assertEqual(c.complete(self.response(c, rp=rp)), {'profiles': True})
        self.assertIsNone(store.get_owner_passkey(self.db))

    def test_private_phone_enrollment_and_signin_require_distinct_proofs(self):
        c = self.direct_ceremony()
        conn = http.client.HTTPConnection('127.0.0.1', c.http.server_port, timeout=3)
        try:
            conn.request('GET', '/', headers={'Host': c.host})
            page = conn.getresponse()
            self.assertEqual(page.status, 200)
            self.assertEqual(page.getheader('Cache-Control'), 'no-store')
            self.assertIn(b'What should LYA call you?', page.read())
        finally:
            conn.close()
        self.confirm_phone_setup(c)
        self.assertEqual(self.phone_request(c, '/finish', {'skip':False})[0], 400)
        self.assertIsNone(store.get_owner_passkey(self.db))
        self.assertEqual(self.phone_request(c, '/finish', {'skip':True})[0], 200)
        self.assertEqual(c.result.person, 'Synthetic direct owner')
        owner = store.get_owner_passkey(self.db)
        self.assertEqual(owner['origin'], self.direct_origin)
        self.assertNotIn(self.fake_phrase, owner['phrase_verifier'])
        self.assertNotIn(self.fake_phrase.encode(), self.db.read_bytes())
        with self.assertRaises(PermissionError):
            self.ceremony()
        with self.assertRaises(PermissionError):
            self.ceremony(phone_origin='https://other.private-test.ts.net', phone_port=0)

        bad = self.direct_ceremony()
        self.assertEqual(bad.options_json()['phase'], 'unlock')
        self.assertEqual(self.phone_request(bad, '/details', {'phrase':'synthetic wrong phrase'})[0], 400)
        self.assertIsNone(bad.result)
        self.assertEqual(self.phone_request(bad, '/details', {'phrase':self.fake_phrase})[0], 400)

        signin = self.direct_ceremony()
        self.assertEqual(self.phone_request(signin, '/details', {'phrase':self.fake_phrase})[0], 200)
        self.assertIsNone(signin.result)
        self.assertEqual(signin.complete(self.response(signin, rp=signin.host)), {'verified': True})
        self.assertEqual(signin.result.person_id, c.result.person_id)
        challenge = Challenge('synthetic-nonce', signin.result, 'memory_read', 'Read one note', time.monotonic()+60)
        approval = self.ceremony(phone_origin=self.direct_origin, phone_port=0, approval=challenge)
        self.assertIn('Read one note', approval.options_json()['context'])
        self.assertEqual(approval.complete(self.response(approval, rp=approval.host)), {'verified': True})
        self.assertIs(approval.result, challenge)

    def test_private_phone_pairing_code_wrong_origin_and_unsigned_finish(self):
        c = self.direct_ceremony()
        self.assertEqual(self.phone_request(c, Origin='http://localhost')[0], 403)
        self.assertEqual(self.phone_request(c, Host='other.private-test.ts.net')[0], 403)
        self.assertEqual(self.phone_request(c, **{'X-LYA-Ceremony':'wrong'})[0], 403)
        c.complete(self.response(c, create=True, rp=c.host))
        bad_code = '00000000' if c.pairing_code != '00000000' else '99999999'
        self.assertEqual(self.phone_request(c, '/details',
            dict(name='Synthetic name', code=bad_code, phrase=self.fake_phrase))[0], 400)
        with self.assertRaises(PermissionError):
            c.complete({})
        self.assertIsNone(store.get_owner_passkey(self.db))

        c = self.direct_ceremony()
        c.complete(self.response(c, create=True, rp=c.host))
        self.assertEqual(self.phone_request(c, '/details',
            dict(name='Synthetic name', code=c.pairing_code, phrase=self.fake_phrase))[0], 200)
        with self.assertRaises(ValueError):
            c.complete(self.response(c, rp=c.host, origin='https://other.private-test.ts.net'))
        self.assertIsNone(store.get_owner_passkey(self.db))

    def test_private_phone_media_requires_proof_and_review_then_commits_vectors_only(self):
        from security import phone_profiles
        vectors = {'face': [[1.] + [0.]*127 for _ in range(3)],
                   'voice': [[1.] + [0.]*255 for _ in range(3)]}
        c = self.direct_ceremony()
        def upload(body):
            conn = http.client.HTTPConnection('127.0.0.1', c.http.server_port, timeout=3)
            headers = {'Host':c.host, 'Origin':c.origin, 'X-LYA-Ceremony':c.token,
                       'Content-Type':'application/octet-stream', 'Content-Length':str(phone_profiles.UPLOAD_BYTES)}
            try:
                conn.request('POST', '/profiles', body, headers)
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()
        self.assertEqual(upload(b'')[0], 403)
        self.assertEqual(self.phone_request(c, '/finish', {'skip':True})[0], 400)
        self.confirm_phone_setup(c)
        raw = b'only synthetic media'.ljust(phone_profiles.UPLOAD_BYTES, b'\0')
        with (patch.object(phone_profiles, 'available', return_value=True),
              patch.object(phone_profiles, 'process', return_value=vectors) as mocked):
            self.assertEqual(upload(raw)[0], 200)
            deadline = time.monotonic() + 3
            while c.phase == 'processing_profiles' and time.monotonic() < deadline:
                time.sleep(.01)
            mocked.assert_called_once()
            self.assertEqual(c.phase, 'review_profiles')
            self.assertIsNone(store.get_owner_passkey(self.db))
            self.assertEqual(self.phone_request(c, '/finish', {'skip':False})[0], 200)
        self.assertEqual(store.owner_profiles(c.result, self.db), vectors)
        self.assertNotIn(b'only synthetic media', self.db.read_bytes())

    def test_enroll_confirm_signin_encrypted_public_storage(self):
        session = self.enroll()
        record = store.get_owner_passkey(self.db)
        self.assertEqual(record['person_id'], session.person_id)
        self.assertNotIn(b'Synthetic owner', self.db.read_bytes())
        self.assertNotIn(self.credential.credential_id, self.db.read_bytes())
        self.assertEqual(store.list_face_templates(session.person_id, self.db), [])
        self.assertEqual(store.list_voice_templates(session.person_id, self.db), [])
        c = self.ceremony()
        c.complete(self.response(c))
        self.assertEqual(c.result.person_id, session.person_id)
        self.assertNotEqual(c.result.id, session.id)
        self.assertTrue(290 < c.result.verified_until - time.time() <= 300)

    def test_bad_registration_never_creates_owner(self):
        for bad in ({'origin': 'https://evil.test'}, {'challenge': b'x'*32},
                    {'rp': 'evil.test'}, {'flags': 0x49}, {'flags': 0x4c}, {'cross_origin': True}):
            with self.subTest(bad=bad):
                c = self.ceremony()
                with self.assertRaises(Exception):
                    c.complete(self.response(c, create=True, **bad))
                self.assertIsNone(store.get_primary_admin(self.db))
                self.assertIsNone(c.result)
                self.assertTrue(c.done.is_set())

    def test_failed_confirmation_does_not_commit_public_key(self):
        c = self.ceremony()
        c.complete(self.response(c, create=True))
        wrong = ec.generate_private_key(ec.SECP256R1())
        with self.assertRaises(Exception):
            c.complete(self.response(c, key=wrong))
        self.assertIsNone(store.get_primary_admin(self.db))

    def test_registration_rejects_unoffered_algorithm_and_wrong_credential_id(self):
        c = self.ceremony()
        self.assertEqual(c.options_json()['publicKey']['pubKeyCredParams'], [{'type': 'public-key', 'alg': -7}])
        response = self.response(c, create=True)
        response['id'] = response['rawId'] = websafe_encode(b'different-id')
        with self.assertRaises(ValueError):
            c.complete(response)
        from fido2.cose import RS256
        from cryptography.hazmat.primitives.asymmetric import rsa
        self.credential = AttestedCredentialData.create(bytes(16), b'synthetic-rsa',
            RS256.from_cryptography_key(rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()))
        c = self.ceremony()
        with self.assertRaises(ValueError):
            c.complete(self.response(c, create=True))
        self.assertIsNone(store.get_primary_admin(self.db))

    def test_signin_rejects_forgery_wrong_origin_rp_challenge_uv_handle(self):
        self.enroll()
        for bad in ({'key': ec.generate_private_key(ec.SECP256R1())}, {'origin': 'http://localhost:1'},
                    {'rp': 'other'}, {'challenge': b'b'*32}, {'flags': 0x09},
                    {'flags': 0x0c}, {'handle': b'other-user'}, {'cross_origin': True}, {'flags': 0x15}):
            with self.subTest(bad=bad):
                c = self.ceremony()
                with self.assertRaises(Exception):
                    c.complete(self.response(c, **bad))
                self.assertIsNone(c.result)

    def test_expiry_cancellation_replay_fail_closed(self):
        c = self.ceremony()
        reply = self.response(c, create=True)
        c.deadline = time.monotonic() - 1
        with self.assertRaises(PermissionError):
            c.complete(reply)
        c.close()
        self.assertFalse(c.thread.is_alive())
        self.assertIsNone(store.get_primary_admin(self.db))
        self.enroll()
        c = self.ceremony()
        reply = self.response(c)
        c.complete(reply)
        with self.assertRaises(PermissionError):
            c.complete(reply)
        other = self.ceremony()
        with self.assertRaises(Exception):
            other.complete(reply)
        cancelled = self.ceremony()
        reply = self.response(cancelled)
        cancelled.close()
        with self.assertRaises(PermissionError):
            cancelled.complete(reply)

    def test_legacy_and_ambiguous_owners_cannot_be_claimed(self):
        before = store.register_device_admin('Legacy synthetic', self.db)
        original = self.db.read_bytes()
        with self.assertRaises(PermissionError):
            self.ceremony()
        self.assertEqual(self.db.read_bytes(), original)
        with store.store_connection(self.db) as db:
            db.execute("INSERT INTO people VALUES('another','Other','admin','now',1)")
        with self.assertRaises(PermissionError):
            self.ceremony()
        self.assertEqual(store.get_person(before, self.db)['display_name'], 'Legacy synthetic')

    def test_two_enrollments_cannot_overwrite_first_owner(self):
        first, second = self.ceremony(), self.ceremony()
        first.complete(self.response(first, create=True))
        second.complete(self.response(second, create=True))
        first.complete(self.response(first))
        with self.assertRaises(PermissionError):
            second.complete(self.response(second))
        self.assertEqual(store.get_primary_admin(self.db)['person_id'], first.result.person_id)

    def test_revoked_owner_and_counter_rollback_are_rejected(self):
        session = self.enroll(counter=1)
        c = self.ceremony()
        with self.assertRaises(PermissionError):
            c.complete(self.response(c, counter=1))
        c = self.ceremony()
        c.complete(self.response(c, counter=2))
        c = self.ceremony()
        with store.store_connection(self.db) as db:
            db.execute('UPDATE people SET active=0 WHERE person_id=?', (session.person_id,))
        with self.assertRaises(PermissionError):
            c.complete(self.response(c, counter=3))
        self.assertIsNone(c.result)

    def test_http_capability_origin_host_content_boundaries(self):
        c = self.ceremony()
        self.assertEqual(self.request(c)[0], 200)
        for headers in ({'Origin': 'https://evil.test'}, {'Host': 'evil.test'},
                        {'X-LYA-Ceremony': ''}, {'X-LYA-Ceremony': 'fake'}, {'X-LYA-Ceremony': 'é'},
                        {'Content-Type': 'text/plain'}, {'Transfer-Encoding': 'chunked'}):
            self.assertEqual(self.request(c, **headers)[0], 403)
        self.assertEqual(self.request(c, data=['bad'])[0], 400)
        oversized = http.client.HTTPConnection('127.0.0.1', c.http.server_port)
        oversized.putrequest('POST', '/options', skip_host=True)
        for header, value in {'Host': c.origin[7:], 'Origin': c.origin, 'X-LYA-Ceremony': c.token,
                              'Content-Type': 'application/json', 'Content-Length': '65537'}.items():
            oversized.putheader(header, value)
        oversized.endheaders()
        rejection = oversized.getresponse()
        self.assertEqual(rejection.status, 413)
        rejection.read()
        oversized.close()
        self.assertEqual(c.http.server_address[0], '127.0.0.1')
        connection = http.client.HTTPConnection('127.0.0.1', c.http.server_port)
        connection.request('GET', '/', headers={'Host': c.origin[7:]})
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader('Cache-Control'), 'no-store')
        self.assertIn("frame-ancestors 'none'", response.getheader('Content-Security-Policy'))
        page = response.read().decode()
        self.assertNotIn(c.token, page)
        self.assertNotIn(c.user_handle.hex(), page)
        self.assertNotIn('/art', page)
        self.assertNotIn('<img', page)
        self.assertIn('aria-label="Continue with phone"', page)
        self.assertIn('prefers-reduced-motion', page)
        connection.close()
        art = http.client.HTTPConnection('127.0.0.1', c.http.server_port)
        art.request('GET', '/art', headers={'Host': c.origin[7:]})
        response = art.getresponse()
        self.assertEqual(response.status, 404)
        response.read()
        art.close()
        self.assertEqual(self.request(c, path='/cancel', **{'X-LYA-Ceremony': 'wrong'})[0], 403)
        self.assertFalse(c.done.is_set())
        self.assertEqual(self.request(c, path='/cancel')[0], 200)
        self.assertTrue(c.done.is_set())
        self.assertIsNone(c.result)

    def test_exact_action_gate_needs_fresh_assertion_and_invalidates(self):
        session = self.enroll()
        proofs = []
        def verifier(challenge):
            c = self.ceremony(approval=challenge)
            proofs.append(self.response(c))
            self.assertIn(challenge.parameters, c.options_json()['context'])
            c.complete(proofs[-1])
            return c.result
        gate = ApprovalGate(verifier)
        self.assertTrue(gate('memory_write', 'remember private synthetic fact', session))
        def replay(challenge):
            c = self.ceremony(approval=challenge)
            c.complete(proofs[0])
            return c.result
        gate.verifier = replay
        self.assertFalse(gate('memory_write', 'remember DIFFERENT fact', session))
        def revoked(challenge):
            c = self.ceremony(approval=challenge)
            c.complete(self.response(c))
            gate.invalidate()
            return c.result
        gate.verifier = revoked
        self.assertFalse(gate('memory_read', 'recall synthetic', session))

    def test_cancelled_action_and_expiry_during_store_do_not_grant_access(self):
        session = self.enroll()
        challenge = Challenge('synthetic-nonce', session, 'memory_read', 'recall synthetic', time.monotonic()+60)
        c = self.ceremony(approval=challenge, approval_valid=lambda: False)
        with self.assertRaises(PermissionError):
            c.complete(self.response(c))
        self.assertIsNone(c.result)
        c = self.ceremony()
        real = store.accept_passkey_assertion
        def expires(*args):
            real(*args)
            c.deadline = time.monotonic()-1
        with patch.object(store, 'accept_passkey_assertion', side_effect=expires):
            with self.assertRaises(PermissionError):
                c.complete(self.response(c))
        self.assertIsNone(c.result)


class OwnerUIChecks(SyntheticPasskeys, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.speech_patch = patch('desktop.setup_speech.SetupSpeech.say')
        self.say = self.speech_patch.start()
        self.addCleanup(self.speech_patch.stop)

    def dialog(self, **kwargs):
        from desktop.owner_setup import OwnerSetupDialog
        kwargs.setdefault('reduced_motion', True)
        dialog = OwnerSetupDialog(db_path=self.db, **kwargs)
        self.addCleanup(dialog.reject)
        dialog.show()
        self.app.processEvents()
        return dialog

    def wait_for_worker(self, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.01)
        self.assertTrue(predicate(), 'Timed out waiting for the Qt worker')

    def notification_desktop(self):
        from experience import OrbDesktop
        from security import owner_push
        origin = PasskeyChecks.direct_origin
        phrase = PasskeyChecks.fake_phrase
        c = self.ceremony(phone_origin=origin,phone_port=0)
        c.complete(self.response(c,create=True,rp=c.host))
        c.submit_details({'name':'Synthetic owner','code':c.pairing_code,'phrase':phrase})
        c.complete(self.response(c,rp=c.host))
        c.finish_registration({'skip':True})
        owner = store.get_owner_passkey(self.db)
        receiver = ec.generate_private_key(ec.SECP256R1())
        owner_push.save(owner,c.result,owner_push.private_key(),{
            'endpoint':'https://web.push.apple.com/opaque-test',
            'keys':{'p256dh':owner_push.public_key(receiver),'auth':websafe_encode(bytes(16))}}, self.db)
        c.close()
        with patch.dict(os.environ,{'LYA_DATA_DIR':self.tmp.name},clear=False):
            desktop=OrbDesktop(self.app,reduced_motion=True)
        self.addCleanup(desktop.quit)
        desktop.brain.db_path=self.db
        desktop.brain.request_phone_owner=True
        desktop.spoken=False
        return desktop

    def test_notification_signin_resumes_request_and_panel_close_ends_session(self):
        from brain.workflow import Answer
        from PySide6.QtTest import QTest
        desktop = self.notification_desktop()
        desktop.pending_question='what is my name'
        with (patch('security.passkeys.check_phone_proxy'),
              patch('security.passkeys.PasskeyCeremony',side_effect=lambda **opts:PasskeyCeremony(phone_port=0,**opts)),
              patch('security.owner_push.send') as send,
              patch.object(desktop.speech,'say'),
              patch.object(desktop,'ask_brain') as resumed):
            desktop.on_brain(desktop.generation,Answer('Approve on phone.','owner-sign-in'))
            dialog=desktop.owner_dialog
            self.assertEqual(dialog.stage,'waiting')
            self.assertFalse(dialog.phone_qr.isVisible())
            self.assertFalse(desktop.brain.session.owner_binding)
            for _ in range(30):
                if send.called:
                    break
                QTest.qWait(10)
            send.assert_called_once()
            proof=dialog.ceremony
            proof.complete(self.response(proof,rp=proof.host))
            dialog.check_result()
            self.app.processEvents()
            resumed.assert_called_once_with('what is my name')
            self.assertTrue(desktop.brain.session.owner_binding)
            desktop.close_panel()
            self.assertFalse(desktop.brain.session.owner_binding)

    def test_its_me_signin_uses_notification_and_crystal_without_a_dialog(self):
        desktop = self.notification_desktop()
        with (patch('security.passkeys.check_phone_proxy'),
              patch('security.passkeys.PasskeyCeremony',
                    side_effect=lambda **opts: PasskeyCeremony(phone_port=0, **opts)),
              patch('security.owner_push.send') as send):
            desktop.on_voice("It's me, LYA")
            dialog = desktop.owner_dialog
            self.wait_for_worker(lambda: send.called)
            send.assert_called_once()
            self.wait_for_worker(lambda: desktop.orb.toolTip().startswith('Approval request sent.'))
            self.assertTrue(dialog.notification_pending)
            self.assertFalse(dialog.isVisible())
            self.assertFalse(dialog.phone_qr.isVisible())
            self.assertFalse(desktop.panel.isVisible())
            self.assertEqual(desktop.orb.task, 'approval')
            self.assertFalse(desktop.brain.session.owner_binding)
            desktop.command("It's me")
            self.assertIs(desktop.owner_dialog, dialog)
            proof = dialog.ceremony
            proof.complete(self.response(proof, rp=proof.host))
            dialog.check_result()
            self.assertTrue(desktop.brain.session.owner_binding)
            self.assertEqual(desktop.orb.task, 'verified')
            self.assertFalse(desktop.panel.isVisible())

            desktop.command('Buddy can you send the phon aproval agin.')
            next_dialog = desktop.owner_dialog
            self.assertTrue(next_dialog.notification_pending)
            self.assertIsNot(next_dialog, dialog)
            desktop.on_voice('cancel')
            self.assertIsNone(next_dialog.ceremony)
            self.assertFalse(desktop.brain.session.owner_binding)
            self.assertEqual(desktop.orb.task, 'idle')

            send.reset_mock()
            desktop.command('LYA, can you verify me on my phone?')
            paraphrase_dialog = desktop.owner_dialog
            self.wait_for_worker(lambda: send.called)
            self.assertTrue(paraphrase_dialog.notification_pending)
            self.assertFalse(desktop.brain.session.owner_binding)
            desktop.command('Could you authenticate me with my iPhone?')
            self.assertIs(desktop.owner_dialog, paraphrase_dialog)
            send.assert_called_once()
            desktop.on_voice('cancel')
            self.assertIsNone(paraphrase_dialog.ceremony)
            self.assertFalse(desktop.brain.session.owner_binding)

    def test_its_me_without_notification_subscription_fails_without_qr(self):
        desktop = self.notification_desktop()
        with (patch('security.passkeys.check_phone_proxy'),
              patch('security.passkeys.PasskeyCeremony',
                    side_effect=lambda **opts: PasskeyCeremony(phone_port=0, **opts)),
              patch('security.owner_push.load', return_value=None),
              patch('security.owner_push.send') as send):
            desktop.command("It's me")
            self.assertFalse(desktop.owner_dialog.isVisible())
            self.assertFalse(desktop.owner_dialog.phone_qr.isVisible())
            self.assertIsNone(desktop.owner_dialog.ceremony)
            self.assertEqual(desktop.orb.task, 'error')
            self.assertFalse(desktop.brain.session.owner_binding)
            send.assert_not_called()

    def test_nvidia_key_requires_fresh_phone_proof_and_bypasses_chat(self):
        from PySide6.QtWidgets import QLineEdit
        from security import bitwarden_secrets
        desktop = self.notification_desktop()

        with (patch('security.passkeys.check_phone_proxy'),
              patch('security.passkeys.PasskeyCeremony', side_effect=lambda **opts: PasskeyCeremony(phone_port=0, **opts)),
              patch('security.owner_push.send') as send,
              patch.object(bitwarden_secrets, 'has_session', return_value=True),
              patch.object(bitwarden_secrets, 'save_nvidia_key', return_value='Fixture saved') as save,
              patch.object(desktop, 'ask_brain') as model):
            desktop.brain.private_mode = True
            desktop.command('Add NVIDIA key')
            self.assertIn('Turn off private mode', desktop.panel.answer.toPlainText())
            send.assert_not_called()
            desktop.brain.private_mode = False
            desktop.command('I want to safely store this')
            self.assertIsNone(desktop.credential_dialog)
            sign_in = desktop.owner_dialog
            sign_in.ceremony.complete(self.response(sign_in.ceremony, rp=sign_in.ceremony.host))
            sign_in.check_result()
            self.wait_for_worker(lambda: desktop.credential_dialog is not None)
            form = desktop.credential_dialog
            self.assertEqual(form.textEchoMode(), QLineEdit.EchoMode.Password)
            form.setTextValue('fake-nvidia-key')
            form.accept()
            self.wait_for_worker(lambda: desktop.passkey_approval.dialog is not None and desktop.passkey_approval.dialog.stage == 'waiting')
            approval = desktop.passkey_approval.dialog
            proof = approval.ceremony
            self.assertEqual(proof.approval.action, 'save_nvidia_api_key')
            self.assertNotIn('fake-nvidia-key', proof.approval.parameters)
            self.assertIsNotNone(proof.push_record)
            save.assert_not_called()
            proof.complete(self.response(proof, rp=proof.host))
            approval.check_result()
            self.wait_for_worker(lambda: desktop.credential_cancel is None)
            save.assert_called_once()
            self.assertEqual(save.call_args.args[0], 'fake-nvidia-key')
            self.assertNotIn('fake-nvidia-key', str(send.call_args_list) + str(desktop.transcript))
            save.reset_mock()

            desktop.command('Add NVIDIA key')
            desktop.credential_dialog.setTextValue('fake-cancelled-key')
            desktop.credential_dialog.accept()
            self.wait_for_worker(lambda: desktop.passkey_approval.dialog is not approval and desktop.passkey_approval.dialog.stage == 'waiting')
            desktop.close_panel()
            self.wait_for_worker(lambda: desktop.credential_cancel is None)
            save.assert_not_called()
            model.assert_not_called()

    def test_voice_setup_name_confirmation_cancel_no_forms(self):
        from PySide6.QtWidgets import QLineEdit
        d = self.dialog(open_browser=lambda _: self.fail('Unexpected browser'))
        self.assertEqual(d.findChildren(QLineEdit), [])
        d.handle_voice('I agree')
        self.assertEqual(d.stage, 'name')
        d.handle_voice('My name is Synthetic buddy')
        self.assertEqual(d.stage, 'confirm_name')
        d.handle_voice('try again')
        self.assertEqual(d.stage, 'name')
        d.handle_voice('My name is Synthetic owner')
        d.handle_voice('yes, that is my name')
        self.assertEqual(d.stage, 'recovery')
        self.assertIn('separate', d.body.text())
        d.handle_voice('cancel')
        self.assertTrue(d.closed)
        self.assertFalse(d.isVisible())
        self.assertIsNone(store.get_primary_admin(self.db))

    def test_native_private_qr_to_verified_owner_without_laptop_sensors(self):
        origin = PasskeyChecks.direct_origin
        listener = Mock()
        listener.quitting = False
        listener.voice_thread.is_alive.return_value = True
        with (patch.dict(os.environ, {'LYA_OWNER_PHONE_ORIGIN':origin}),
              patch('security.passkeys.check_phone_proxy'),
              patch('security.passkeys.PasskeyCeremony', side_effect=lambda **kwargs:
                    PasskeyCeremony(phone_port=0, **kwargs))):
            d = self.dialog(profile_setup=True, listener=listener,
                            open_browser=lambda _: self.fail('Desktop browser opened'))
            self.assertEqual(d.title.text(), 'Register admin through phone')
            d.advance()
            self.assertEqual(d.stage, 'phone_pausing')
            self.assertFalse(d.phone_qr.isVisible())
            listener.stop_voice.assert_called_once()
            listener.voice_thread.is_alive.return_value = False
            d.wait_listener()
            self.assertEqual(d.stage, 'waiting')
            self.assertTrue(d.phone_qr.isVisible())
            self.assertGreater(d.phone_qr.pixmap().width(), 150)
            c = d.ceremony
            self.assertIn(c.pairing_code, d.phone_caption.text())
            results = []
            d.authenticated.connect(results.append)
            c.complete(self.response(c, create=True, rp=c.host))
            c.submit_details(dict(name='Synthetic direct owner', code=c.pairing_code,
                                  phrase=PasskeyChecks.fake_phrase))
            d.check_result()
            self.assertFalse(d.phone_qr.isVisible())
            c.complete(self.response(c, rp=c.host))
            d.check_result()
            self.assertEqual(results, [])
            c.finish_registration({'skip':True})
            d.check_result()
            self.assertEqual(results, [c.result])
            self.assertIsNone(d.capture_worker)
            listener.start_voice.assert_called_once_with(listener.cloud_voice)

    def test_ui_real_crypto_result_and_closed_sensorless_ceremony(self):
        opened = []
        d = self.dialog(open_browser=lambda url: opened.append(url) or True)
        authenticated = []
        d.authenticated.connect(authenticated.append)
        d.advance()
        d.advance()
        d.advance()
        c = d.ceremony
        self.ceremonies.append(c)
        self.assertEqual(d.stage, 'waiting')
        c.complete(self.response(c, create=True))
        self.say.reset_mock()
        d.check_result()
        self.say.assert_called_once()
        self.assertIn('once more', self.say.call_args.args[0])
        d.check_result()
        self.say.assert_called_once()
        self.assertIsNone(store.get_primary_admin(self.db))
        c.complete(self.response(c))
        d.check_result()
        self.assertEqual(len(authenticated), 1)
        self.assertEqual(authenticated[0].person, 'Owner')
        self.assertFalse(c.thread.is_alive())
        self.assertTrue(d.closed)
        self.assertEqual(len(opened), 1)

    def test_hide_before_phone_stops_guidance_and_timers(self):
        from desktop.owner_setup import OwnerSetupDialog
        for stage in ('intro', 'name', 'recovery'):
            with self.subTest(stage=stage):
                d = OwnerSetupDialog(db_path=self.db, reduced_motion=False)
                self.addCleanup(d.reject)
                d.stage = stage
                self.say.reset_mock()
                d.show()
                d.hide()  # Hide before the queued first guidance can start.
                self.app.processEvents()
                self.assertTrue(d.closed)
                self.assertFalse(d.expire.isActive())
                self.assertFalse(d.mark.timer.isActive())
                self.say.assert_not_called()
                self.assertIsNone(store.get_primary_admin(self.db))

    def test_hide_cancels_and_legacy_screen_stays_locked(self):
        d = self.dialog(open_browser=lambda _: True)
        d.advance(); d.advance(); d.advance()
        c = d.ceremony
        d.hide()
        self.app.processEvents()
        self.assertTrue(c.done.is_set())
        self.assertIsNone(c.result)
        self.assertFalse(c.thread.is_alive())
        store.register_device_admin('Legacy synthetic', self.db)
        other = self.dialog()
        self.assertEqual(other.stage, 'blocked')
        self.assertFalse(other.next.isEnabled())

    def test_long_action_review_reaches_browser_and_minimize_cancels(self):
        from PySide6.QtCore import Qt
        session = self.enroll()
        challenge = Challenge('synthetic-long', session, 'memory_write', 'synthetic line\n'*200,
                              time.monotonic()+60)
        d = self.dialog(approval=challenge, open_browser=lambda _: True)
        self.assertIn(challenge.parameters, d.body.text())
        self.assertIn('Review the exact request in your browser', d.prompt)
        self.assertEqual(d.title.textFormat(), Qt.TextFormat.PlainText)
        d.advance()
        c = d.ceremony
        self.assertIn(challenge.parameters, c.options_json()['context'])
        from security.passkeys import PAGE
        self.assertIn('max-height:50vh;overflow:auto', PAGE)
        d.showMinimized()
        self.app.processEvents()
        self.assertTrue(d.closed)
        self.assertTrue(c.done.is_set())
        self.assertIsNone(c.result)

    def test_voice_only_particles_phases_accessibility_and_minimum_layout(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QLabel, QPushButton
        d = self.dialog()
        self.assertFalse(hasattr(d.mark, 'art'))
        self.assertEqual([label for label in d.findChildren(QLabel) if label.isVisible()], [])
        for button in d.findChildren(QPushButton):
            self.assertEqual(button.text(), '')
            self.assertTrue(button.accessibleName())
        self.assertEqual(d.accessibleDescription(), d.prompt)
        self.assertFalse(d.mark.timer.isActive())
        self.assertEqual(d.mark.mode, 'ready')
        ready = d.mark.grab().toImage()
        d.set_input_phase('hearing')
        self.assertEqual(d.mark.mode, 'hearing')
        self.assertEqual(d.mark.accessibleDescription(), 'hearing')
        d._speaking(True)
        self.assertEqual(d.mark.mode, 'speaking')
        self.assertNotEqual(ready, d.mark.grab().toImage())
        d._speaking(False)
        d.set_input_phase('transcribing')
        self.assertEqual(d.mark.mode, 'thinking')
        d.set_input_phase('listening')
        self.assertEqual(d.mark.mode, 'listening')
        d.resize(320, 280)
        self.app.processEvents()
        for button in (d.repeat, d.next, d.cancel):
            bottom = button.mapTo(d, QPoint(0, button.height())).y()
            self.assertLessEqual(bottom, d.height())
            self.assertGreaterEqual(button.mapTo(d, QPoint(0, 0)).x(), 0)
        d.handle_voice('I agree')
        self.assertIn('What should I call you', d.accessibleDescription())
        d.reject()
        self.assertFalse(d.mark.timer.isActive())
        moving = self.dialog(reduced_motion=False)
        self.assertTrue(moving.mark.timer.isActive())
        moving.hide()
        self.app.processEvents()
        self.assertFalse(moving.mark.timer.isActive())

    def test_registration_stays_on_screen_and_near_the_existing_lya_orb(self):
        from PySide6.QtCore import QPoint, Qt
        from experience import OrbDesktop
        desktop = OrbDesktop(self.app, reduced_motion=True)
        desktop.brain.db_path = self.db
        self.addCleanup(desktop.quit)
        area = self.app.primaryScreen().availableGeometry()
        desktop.orb.show()
        desktop.orb.move(area.right()-desktop.orb.width()-12, area.top()+12)
        desktop.open_owner_access()
        dialog = desktop.owner_dialog
        self.app.processEvents()
        self.assertTrue(area.contains(dialog.geometry()))
        self.assertLessEqual(dialog.geometry().right(), desktop.orb.x()-1)
        self.assertTrue(dialog.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        for width, height in ((320, 280), (460, 390), (600, 500)):
            dialog.resize(width, height)
            self.app.processEvents()
            self.assertGreater(dialog.mark.height(), 100)
            for button in (dialog.repeat, dialog.next, dialog.cancel):
                self.assertTrue(dialog.rect().contains(button.mapTo(dialog, QPoint(0, 0))))
                self.assertTrue(dialog.rect().contains(button.mapTo(dialog, QPoint(button.width()-1, button.height()-1))))
        dialog.reject()
        desktop.orb.hide()
        desktop.open_owner_access()
        self.app.processEvents()
        self.assertTrue(area.contains(desktop.owner_dialog.geometry()))

    def test_native_voice_dispatch_and_passkey_session_handoff(self):
        from experience import OrbDesktop
        desktop = OrbDesktop(self.app, reduced_motion=True)
        desktop.brain.db_path = self.db
        self.addCleanup(desktop.quit)
        with patch.object(desktop.speech, 'say'), patch('desktop.setup_speech.SetupSpeech.say'):
            desktop.command('register admin')
            self.assertTrue(desktop.owner_dialog.isVisible())
            desktop.on_voice('I agree')
            self.assertEqual(desktop.owner_dialog.stage, 'name')
            desktop.on_voice('open camera')
            self.assertFalse(hasattr(desktop, 'vision_dialog'))
            desktop.on_voice('cancel')
            session = self.enroll()
            desktop.on_passkey_authenticated(session)
            self.app.processEvents()
            self.assertEqual(desktop.brain.session, session)
            self.assertIsNotNone(desktop.brain.approve.verifier)
            self.assertIn('phone passkey', desktop.panel.answer.toPlainText())

    def test_native_worker_exact_approval_memory_and_camera_gate(self):
        from experience import OrbDesktop
        with patch.dict(os.environ, {'LYA_DATA_DIR': self.tmp.name}):
            desktop = OrbDesktop(self.app, reduced_motion=True)
        desktop.brain.db_path = self.db
        self.addCleanup(desktop.quit)
        session = self.enroll()
        desktop.spoken = False
        desktop.on_passkey_authenticated(session)
        self.app.processEvents()
        self.assertEqual(desktop.brain._authorize('camera_view', 'open camera'), session.person_id)
        answer = []
        worker = threading.Thread(target=lambda: answer.append(desktop.brain.respond(
            'remember short Synthetic topic = Synthetic value')))
        with patch('desktop.owner_setup.webbrowser.open', return_value=True):
            # Default browser callable is bound at definition; replace start only for test.
            worker.start()
            self.wait_for_worker(lambda: desktop.passkey_approval.dialog is not None)
            dialog = desktop.passkey_approval.dialog
            self.assertIsNotNone(dialog)
            self.assertIn('remember short Synthetic topic = Synthetic value', dialog.body.text())
            dialog.open_browser = lambda _: True
            dialog.advance()
            c = dialog.ceremony
            self.ceremonies.append(c)
            c.complete(self.response(c))
            dialog.check_result()
            worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(answer), 1)
        self.assertIn('Saved note', answer[0].text)
        self.assertEqual(len(store.recall(session.person_id, '', db_path=self.db)), 1)
        # Cancellation invalidates the pending UI as well as the Brain's grant.
        desktop.passkey_approval.dialog = None
        answer.clear()
        worker = threading.Thread(target=lambda: answer.append(desktop.brain.respond('recall Synthetic topic')))
        worker.start()
        self.wait_for_worker(lambda: desktop.passkey_approval.dialog is not None)
        desktop.brain.approve.invalidate()
        desktop.passkey_approval.dialog.check_approval()
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertNotIn('Synthetic value', answer[0].text)


if __name__ == '__main__':
    unittest.main()
