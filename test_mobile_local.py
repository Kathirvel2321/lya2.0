"""Offline owner-passkey and private-origin checks; no real store or network."""
import base64
import hashlib
import io
import os
import unittest
import wave
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.utils import websafe_decode, websafe_encode
from fido2.webauthn import AttestedCredentialData, AuthenticatorData, CollectedClientData

from cloud.mobile import Connection, checked_origin
from cloud.mobile_local import check_chat_proxy, create_app


class LocalPhoneChecks(unittest.TestCase):
    def test_phone_hearing_loads_once_on_first_audio(self):
        from cloud import mobile_local
        from threading import Event
        with patch.object(mobile_local, '_hearing_pending', True), \
             patch.object(mobile_local, 'hearing', mobile_local.local_whisper), \
             patch.object(mobile_local, 'load_hearing', return_value=True) as load, \
             patch.object(mobile_local.local_whisper, 'transcribe', return_value='Hi'):
            cancelled = Event()
            cancelled.set()
            with self.assertRaises(InterruptedError):
                mobile_local.transcribe(b'', cancelled)
            load.assert_not_called()
            for _ in range(2):
                self.assertEqual(mobile_local.transcribe(b'fake', Event()), 'Hi')
            load.assert_called_once()

    def test_explicit_whisper_model_is_used_for_phone_hearing(self):
        from cloud import mobile_local
        with patch.object(mobile_local, 'hearing'), patch.dict(os.environ, {'LYA_WHISPER_MODEL': 'fixture-model'}), \
             patch.object(mobile_local.local_whisper, 'available', return_value=True), \
             patch.object(mobile_local.local_whisper, 'load') as load, \
             patch.object(mobile_local.local_parakeet, 'available') as fast:
            self.assertTrue(mobile_local.load_hearing())
            self.assertIs(mobile_local.hearing, mobile_local.local_whisper)
            load.assert_called_once_with('fixture-model')
            fast.assert_not_called()

    def test_existing_passkey_authenticates_and_owner_revocation_ends_session(self):
        key = ec.generate_private_key(ec.SECP256R1())
        credential = AttestedCredentialData.create(bytes(16), b'fake-key', ES256.from_cryptography_key(key.public_key()))
        owner = {'person_id': 'fake', 'credential': websafe_encode(bytes(credential)),
                 'user_handle': websafe_encode(b'fake-handle'), 'counter': 0,
                 'backup_eligible': False, 'origin': 'https://device.example.ts.net'}
        with patch('cloud.mobile_local.store.get_owner_passkey', return_value=owner) as get_owner, \
             patch('cloud.mobile_local.store.get_person', return_value={'role':'owner'}), \
             patch('cloud.mobile_local.store.accept_passkey_assertion') as accept:
            app = create_app(owner['origin'], 'GROQ_API_KEY', voice=True)
            with self.assertRaises(PermissionError):
                app.begin('pair', 'x' * 43)
            def signed(mode, session=None):
                ticket = app.begin(mode, session_token=session)['ticket']
                challenge = websafe_decode(app.ceremonies[ticket]['state']['challenge'])
                client = CollectedClientData.create('webauthn.get', challenge, owner['origin'] + ':8443', cross_origin=False)
                auth = AuthenticatorData.create(hashlib.sha256(b'device.example.ts.net').digest(), 0x05, 1, b'')
                credential_id = websafe_encode(credential.credential_id)
                return ticket, {'id': credential_id, 'rawId': credential_id, 'type': 'public-key',
                    'response': {'clientDataJSON': websafe_encode(bytes(client)),
                    'authenticatorData': websafe_encode(bytes(auth)),
                    'signature': websafe_encode(key.sign(bytes(auth) + client.hash, ec.ECDSA(hashes.SHA256()))),
                    'userHandle': owner['user_handle']}}

            _, token = app.complete(*signed('login'))
            self.assertTrue(app.status(token)['owner_verified'])
            accept.assert_called_once_with(owner, 1, False, None)
            self.assertTrue(app.status(token)['voice_available'])
            recording = io.BytesIO()
            with wave.open(recording, 'wb') as wav:
                wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                wav.writeframes(bytes(3200))
            with patch('cloud.mobile_local.local_whisper.transcribe', return_value='Hi') as recognize:
                self.assertEqual(app.transcribe(token, 'b' * 32, recording.getvalue())['text'], 'Hi')
                recognize.assert_called_once_with(recording.getvalue())
            reply_audio = io.BytesIO()
            with wave.open(reply_audio, 'wb') as wav:
                wav.setparams((1, 2, 22050, 0, 'NONE', 'not compressed'))
                wav.writeframes(bytes(4410))
            with patch('cloud.desktop_connections.provider_credentials.read', return_value='fake-key'), \
                 patch('cloud.desktop_connections._json', return_value={'choices': [{'message': {'content': 'Hello!'}}]}), \
                 patch('cloud.mobile_local.synthesize', return_value=reply_audio.getvalue()):
                reply = app.chat(token, 'a' * 32, 'Hi', spoken=True)
                self.assertEqual(reply['text'], 'Hello!')
                self.assertEqual(base64.b64decode(reply['audio']), reply_audio.getvalue())
            with patch.object(app, 'lock_workstation', return_value=True) as lock:
                with self.assertRaises(PermissionError):
                    app.begin('lock-laptop')
                with self.assertRaises(PermissionError):
                    app.complete(*signed('lock-laptop', token))
                with self.assertRaises(PermissionError):
                    app.complete(*signed('lock-laptop', token), lock_session='b' * 43)
                with self.assertRaises(PermissionError):
                    app.complete(*signed('owner', token), lock_session=token)
                lock.assert_not_called()
                proof = signed('lock-laptop', token)
                self.assertEqual(app.complete(*proof, lock_session=token), ({'lock_requested': True}, None))
                with self.assertRaises(PermissionError):
                    app.complete(*proof, lock_session=token)
                lock.assert_called_once_with()
            with self.assertRaises(PermissionError):
                app.begin('share-screen', session_token=token)
            app.screen_share = Mock()
            app.screen_share.request.return_value = 'fake-share'
            self.assertTrue(app.status(token)['laptop_screen_available'])
            for proof, route in ((signed('share-screen', token), {}),
                                 (signed('share-screen', token), {'screen_session': 'b' * 43}),
                                 (signed('owner', token), {'screen_session': token})):
                with self.assertRaises(PermissionError):
                    app.complete(*proof, **route)
            app.screen_share.request.assert_not_called()
            proof = signed('share-screen', token)
            self.assertEqual(app.complete(*proof, screen_session=token), ({'share': 'fake-share'}, None))
            with self.assertRaises(PermissionError):
                app.complete(*proof, screen_session=token)
            app.screen_share.request.assert_called_once()
            get_owner.return_value = None
            with self.assertRaises(PermissionError):
                app.status(token)
            with self.assertRaises(PermissionError):
                app.screen_request('/screen/frame', token, {'share': 'fake-share'})
            app.screen_share.stop.assert_called_once_with(token)

    def test_only_explicit_private_port_is_accepted(self):
        self.assertEqual(checked_origin('https://device.example.ts.net:8443'), 'https://device.example.ts.net:8443')
        for bad in ('https://device.example.ts.net:443', 'https://device.example.ts.net:8444',
                    'https://device.example.ts.net:8443/path', 'https://example.com:8443'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                checked_origin(bad)

    def test_private_proxy_required_and_public_funnel_rejected(self):
        host = 'device.example.ts.net'
        good = {'TCP': {'8443': {'HTTPS': True}}, 'Web': {host + ':8443': {
            'Handlers': {'/': {'Proxy': 'http://127.0.0.1:8768'}}}}, 'AllowFunnel': {}}
        with patch('cloud.mobile_local.check_phone_proxy', return_value=good):
            check_chat_proxy('https://' + host)
            good['AllowFunnel'][host + ':8443'] = True
            with self.assertRaises(PermissionError):
                check_chat_proxy('https://' + host)

    def test_screen_and_input_require_visible_per_request_consent(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtGui import QImage, QPixmap
        from PySide6.QtWidgets import QApplication
        from cloud.laptop_screen import HEARTBEAT, LaptopScreen

        qt = QApplication.instance() or QApplication([])
        bounds = QRect(0, 0, 1920, 1080)
        pixmap = QPixmap(bounds.size())
        pixmap.fill('navy')
        display = Mock()
        display.geometry.return_value = display.availableGeometry.return_value = bounds
        display.grabWindow.return_value = pixmap
        desktop = Mock()
        desktop.ready.return_value = True
        clock = Mock(return_value=1)
        controller = LaptopScreen(Mock(primaryScreen=Mock(return_value=display)), desktop, clock=clock)
        controller.timer.stop()
        self.addCleanup(controller.window.close)

        def frame(token='first', **fields):
            return controller.phone('/screen/frame', token, {'share': share, **fields})

        def command(**fields):
            return controller.phone('/screen/input', 'first', {'share': share, **fields})

        share = controller.request('first', remaining=500)
        self.assertEqual(frame(token='second'), {'phase': 'ended'})
        self.assertEqual(frame(), {'phase': 'pending'})
        with self.assertRaises(InterruptedError):
            command(x=9000, y=9000)
        controller._tick()
        self.assertTrue(controller.window.isVisible())
        display.grabWindow.assert_not_called()
        controller.approve.click()
        qt.processEvents()
        controller._tick()
        self.assertEqual(controller.cancel.text(), 'Stop sharing')
        first_image, revision = frame()
        self.assertTrue(first_image.startswith(b'\xff\xd8'))
        first_picture = QImage.fromData(first_image)
        self.assertEqual((first_picture.width(), first_picture.height()), (1280, 720))
        self.assertEqual(frame(after=revision), {'phase': 'live'})
        controller._tick()
        self.assertEqual(frame(after=revision), {'phase': 'live'})
        display.grabWindow.return_value = QPixmap(bounds.size())
        display.grabWindow.return_value.fill('teal')
        controller._tick()
        changed_image, changed_revision = frame(after=revision)
        self.assertNotEqual(changed_image, first_image)
        self.assertEqual(changed_revision, revision + 1)
        self.assertEqual(frame(after=revision), (changed_image, changed_revision))
        with self.assertRaises(ValueError):
            frame(after=True)
        with self.assertRaises(ValueError):
            command(text='a\n')
        with self.assertRaises(ValueError):
            command(x=True, y=2)
        click = command(x=9000, y=9000)
        self.assertFalse(click.done())
        controller._tick()
        self.assertEqual(click.result(), {'phase': 'active', 'applied': True})
        desktop.click.assert_called_once_with(QPoint(1728, 972))
        with patch.object(controller.window, 'isActiveWindow', return_value=False):
            typing = command(text='Synthetic text')
            controller._tick()
            self.assertTrue(typing.result()['applied'])
            desktop.type_text.return_value = False
            blocked = command(text='Blocked text')
            controller._tick()
            self.assertEqual(blocked.result(), {'phase': 'active', 'applied': False})
            self.assertEqual(frame(after=changed_revision), {'phase': 'live'})
        self.assertEqual([call.args for call in desktop.type_text.call_args_list],
                         [('Synthetic text',), ('Blocked text',)])
        expired = command(x=9500, y=9500)
        self.assertTrue(expired.cancel())
        controller._tick()
        desktop.click.assert_called_once()
        pending = command(x=9500, y=9500)
        controller.cancel.click()
        controller._tick()
        self.assertEqual(pending.result(), {'phase': 'ended', 'reason': 'stopped'})
        self.assertEqual(frame(), {'phase': 'ended', 'reason': 'stopped'})
        desktop.click.assert_called_once()
        self.assertFalse(controller.window.isVisible())

        share = controller.request('first', remaining=500)
        controller._tick()
        controller.approve.click()
        qt.processEvents()
        controller._tick()
        command(x=9000, y=9000)
        desktop.ready.return_value = False
        controller._tick()
        self.assertEqual(frame(), {'phase': 'ended', 'reason': 'desktop-unavailable'})
        desktop.click.assert_called_once()

        desktop.ready.return_value = True
        old_share = controller.request('first', remaining=2)
        controller._tick()
        clock.return_value = 4
        share = controller.request('first', remaining=500)
        self.assertNotEqual(old_share, share)
        controller.approve.click()  # A stale prompt cannot approve the new request.
        self.assertEqual(frame(), {'phase': 'pending'})
        clock.return_value += HEARTBEAT
        self.assertEqual(frame(), {'phase': 'ended', 'reason': 'connection-lost'})

        share = controller.request('first', remaining=500)
        controller._tick()
        controller.approve.click()
        qt.processEvents()
        controller._tick()
        _, revision = frame()
        for fields in ({'app': 'powershell'}, {'key': 'ctrl+l'}, {'key': 'close-window'},
                       {'x': 9000, 'y': 9000, 'gesture': 'open', 'revision': True}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                command(**fields)
        self.assertEqual(command(x=9000, y=9000, gesture='open', revision=revision-1),
                         {'phase': 'active', 'applied': False, 'stale': True})
        wrong_phone = controller.phone('/screen/input', 'second', {'share': share, 'app': 'notepad'})
        self.assertEqual(wrong_phone, {'phase': 'ended'})
        for fields in ({'x': 9000, 'y': 9000, 'gesture': 'open', 'revision': revision},
                       {'x': 9000, 'y': 9000, 'text': 'Synthetic search', 'revision': revision},
                       {'app': 'notepad'}, {'key': 'enter'}, {'key': 'close-window', 'revision': revision}):
            with patch.object(controller.window, 'isActiveWindow', return_value=False):
                pending = command(**fields)
                controller._tick()
                self.assertTrue(pending.result()['applied'])
        desktop.click.assert_called_with(QPoint(1728, 972), twice=True)
        desktop.type_at.assert_called_once_with(QPoint(1728, 972), 'Synthetic search')
        desktop.open_app.assert_called_once_with('notepad')
        self.assertEqual([call.args for call in desktop.press.call_args_list], [('enter',), ('close-window',)])

    def test_point_typing_sends_the_click_and_unicode_as_one_batch(self):
        from PySide6.QtCore import QPoint
        from cloud.laptop_screen import WindowsDesktop

        desktop = WindowsDesktop.__new__(WindowsDesktop)
        desktop._send = Mock(return_value=True)
        point = QPoint(200, 100)
        with patch('cloud.laptop_screen.QCursor') as cursor:
            cursor.pos.return_value = point
            self.assertTrue(desktop.type_at(point, 'ஆ'))
            cursor.setPos.assert_called_once_with(point)
        events = desktop._send.call_args.args[0]
        self.assertEqual([event.kind for event in events], [0, 0, 1, 1])
        self.assertEqual([event.data.mouse.flags for event in events[:2]], [2, 4])
        self.assertEqual([event.data.key.scan for event in events[2:]], [ord('ஆ')] * 2)
        self.assertEqual([event.data.key.flags for event in events[2:]], [4, 6])

    def test_browser_handoff_requires_an_unlocked_windows_desktop(self):
        from cloud.laptop_screen import WindowsDesktop

        desktop = WindowsDesktop.__new__(WindowsDesktop)
        desktop.ready = Mock(return_value=False)
        url = 'https://docs.example.org/'
        with patch('brain.website_action.open_in_windows', return_value=True) as launch:
            with self.assertRaisesRegex(ValueError, 'Unlock'):
                desktop.open_website(url)
            launch.assert_not_called()
            desktop.ready.return_value = True
            self.assertTrue(desktop.open_website(url))
            launch.assert_called_once_with(url)


if __name__ == '__main__':
    unittest.main()
