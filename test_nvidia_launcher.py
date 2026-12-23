"""Launcher checks with fake keys, temporary paths and no live desktop/audio."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from tools import start_nvidia_lya as launcher


class NvidiaLauncherTests(unittest.TestCase):
    def setUp(self):
        self.read_configured_key = launcher.configured_key
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.prefix = self.root / '.venv-asr'
        (self.prefix / 'Lib/site-packages').mkdir(parents=True)
        riva = types.ModuleType('riva')
        riva.client = types.ModuleType('riva.client')
        for context in (patch.object(launcher, 'ROOT', self.root),
                        patch.object(sys, 'prefix', str(self.prefix)),
                        patch.object(sys, 'path', list(sys.path)),
                        patch.dict(sys.modules, {'riva': riva, 'riva.client': riva.client}),
                        patch.dict(os.environ, {'NVIDIA_API_KEY': ''}),
                        patch.object(launcher, 'gui_application'),
                        patch.object(launcher, 'unlock_bitwarden'),
                        patch('security.provider_credentials.read', return_value=''),
                        patch('security.bitwarden_secrets.get_password', return_value=''),
                        patch.object(launcher, 'configured_key', return_value='')):
            context.start()
            self.addCleanup(context.stop)
        desktop_patch = patch.object(launcher.runpy, 'run_path')
        self.desktop = desktop_patch.start()
        self.addCleanup(desktop_patch.stop)

    def run_launcher(self, gui=True, bitwarden=False, register_admin=False, local_hearing=False):
        argv = ['start_nvidia_lya.py', '--allow-nvidia-questions', '--show-panel']
        if gui:
            argv.append('--gui')
        if bitwarden:
            argv.append('--bitwarden')
        if local_hearing:
            argv.append('--local-hearing')
        if register_admin:
            argv.remove('--allow-nvidia-questions')
            argv.append('--register-admin')
        with patch.object(sys, 'argv', argv):
            return launcher.main()

    def test_gui_key_reaches_desktop_only_in_session_environment(self):
        def desktop(*args, **kwargs):
            self.assertEqual(os.environ['NVIDIA_API_KEY'], 'fake-key')
            self.assertNotIn('fake-key', sys.argv)
            self.assertNotIn('--gui', sys.argv)
            self.assertIn('--cloud-voice', sys.argv)
        self.desktop.side_effect = desktop
        with patch.object(launcher, 'gui_key', return_value='fake-key'), \
             patch.object(launcher.getpass, 'getpass', side_effect=AssertionError('Console input')):
            self.assertEqual(self.run_launcher(bitwarden=True), 0)
        self.desktop.assert_called_once()
        self.assertNotIn('NVIDIA_API_KEY', os.environ)
        for file in self.root.rglob('*'):
            if file.is_file():
                self.assertNotIn(b'fake-key', file.read_bytes())

    def test_local_hearing_unlocks_vault_without_loading_hosted_speech(self):
        chosen = []
        self.desktop.side_effect = lambda *args, **kwargs: chosen.append(sys.argv)
        for fast in (False, True):
            with patch('audio.local_whisper.available', return_value=True), \
                 patch('audio.local_parakeet.available', return_value=fast), \
                 patch.dict(sys.modules, {'riva.client': None}), \
                 patch.object(launcher, 'launch_error', side_effect=AssertionError('Launch failed')), \
                 patch.object(launcher, 'gui_key', side_effect=AssertionError('NVIDIA key prompt')):
                self.assertEqual(self.run_launcher(bitwarden=True, local_hearing=True), 0)
        self.assertEqual(chosen, [['app.py', '--skip-setup', '--command-asr', engine, '--show-panel']
                                  for engine in ('whisper', 'parakeet')])
        launcher.unlock_bitwarden.assert_called_with(True)

    def test_cancel_exits_before_desktop_launch(self):
        with patch.object(launcher, 'gui_key', return_value=''), \
             patch.object(launcher.getpass, 'getpass', side_effect=AssertionError('Console input')):
            self.assertEqual(self.run_launcher(bitwarden=True), 1)
        self.desktop.assert_not_called()

    def test_project_env_key_skips_input_and_remains_out_of_arguments(self):
        def desktop(*args, **kwargs):
            self.assertEqual(os.environ['NVIDIA_API_KEY'], 'fake-project-env-key')
            self.assertNotIn('fake-project-env-key', sys.argv)
        self.desktop.side_effect = desktop
        with patch.object(launcher, 'configured_key', return_value='fake-project-env-key'), \
             patch.object(launcher, 'gui_key') as prompt:
            self.assertEqual(self.run_launcher(), 0)
            prompt.assert_not_called()
        self.assertNotIn('NVIDIA_API_KEY', os.environ)

    def test_missing_project_env_key_keeps_the_existing_prompt(self):
        with patch.object(launcher, 'configured_key', return_value=''):
            self.assertEqual(self.read_configured_key(), '')

    def test_existing_session_key_skips_prompt(self):
        with patch.dict(os.environ, {'NVIDIA_API_KEY': 'fake-existing-key'}), \
             patch.object(launcher, 'configured_key', side_effect=self.read_configured_key), \
             patch.object(launcher, 'gui_key') as prompt:
            self.assertEqual(self.run_launcher(), 0)
            prompt.assert_not_called()

    def test_vault_key_is_used_by_speech_without_becoming_an_environment_value(self):
        from audio import nvidia_asr

        def desktop(*args, **kwargs):
            self.assertNotIn('NVIDIA_API_KEY', os.environ)
            self.assertNotIn('fake-vault-key', sys.argv)
            with patch.object(nvidia_asr, 'pcm_audio', return_value=b'fixture'), \
                 patch.object(nvidia_asr, '_recognize', return_value='answer') as recognize:
                self.assertEqual(nvidia_asr.transcribe(b'', remote_allowed=True), 'answer')
                self.assertEqual(recognize.call_args.args[1], 'fake-vault-key')

        self.desktop.side_effect = desktop
        with patch('security.bitwarden_secrets.get_password', return_value='fake-vault-key'), \
             patch('security.provider_credentials.read', return_value='fake-windows-key'), \
             patch.object(launcher, 'gui_key') as prompt:
            self.assertEqual(self.run_launcher(bitwarden=True), 0)
            launcher.unlock_bitwarden.assert_called_once_with(True)
            prompt.assert_not_called()
        self.desktop.assert_called_once()

    def test_standard_launch_uses_windows_key_without_unlock_or_export(self):
        from audio import nvidia_asr

        def desktop(*args, **kwargs):
            self.assertEqual(os.environ.get('NVIDIA_API_KEY'), '')
            with patch.object(nvidia_asr, 'pcm_audio', return_value=b'fixture'), \
                 patch.object(nvidia_asr, '_recognize', return_value='answer') as recognize:
                self.assertEqual(nvidia_asr.transcribe(b'', remote_allowed=True), 'answer')
                self.assertEqual(recognize.call_args.args[1], 'fake-windows-key')

        self.desktop.side_effect = desktop
        with patch('security.provider_credentials.read', return_value='fake-windows-key'), \
             patch('desktop.connections.ConnectionsDialog') as setup:
            self.assertEqual(self.run_launcher(), 0)
            setup.assert_not_called()
        launcher.unlock_bitwarden.assert_not_called()
        self.desktop.assert_called_once()

    def test_standard_launch_opens_connections_when_no_key_is_saved(self):
        with patch('desktop.connections.ConnectionsDialog') as setup, \
             patch('security.provider_credentials.read', side_effect=['', 'fake-windows-key']):
            self.assertEqual(self.run_launcher(), 0)
            setup.return_value.exec.assert_called_once()
        launcher.unlock_bitwarden.assert_not_called()
        self.desktop.assert_called_once()

    def test_register_admin_opens_owner_setup_without_hearing_credentials(self):
        def desktop(*args, **kwargs):
            self.assertEqual(sys.argv, ['app.py', '--no-voice', '--show-panel'])

        self.desktop.side_effect = desktop
        with patch.dict(os.environ, {'LYA_OWNER_PHONE_ORIGIN': 'https://fixture.example.ts.net'}), \
             patch.dict(sys.modules, {'riva.client': None}), \
             patch('security.provider_credentials.read') as read_key:
            self.assertEqual(self.run_launcher(register_admin=True, bitwarden=True), 0)
            read_key.assert_not_called()
        launcher.unlock_bitwarden.assert_not_called()
        launcher.configured_key.assert_not_called()
        self.desktop.assert_called_once()

    def test_register_admin_without_private_origin_explains_setup(self):
        with patch.dict(os.environ, {'LYA_OWNER_PHONE_ORIGIN': ''}), \
             patch.object(launcher, 'launch_error') as error:
            self.assertEqual(self.run_launcher(register_admin=True), 1)
        self.assertIn('LYA_OWNER_PHONE_ORIGIN', error.call_args.args[0])
        self.desktop.assert_not_called()

    def test_desktop_error_removes_key_and_does_not_display_exception_payload(self):
        self.desktop.side_effect = RuntimeError('fake-key must not be displayed')
        with patch.object(launcher, 'gui_key', return_value='fake-key'), \
             patch.object(launcher, 'launch_error') as error:
            self.assertEqual(self.run_launcher(bitwarden=True), 1)
            self.assertNotIn('fake-key', error.call_args.args[0])
        self.assertNotIn('NVIDIA_API_KEY', os.environ)

    def test_gui_password_is_masked_and_cleared_on_accept_and_cancel(self):
        from PySide6.QtWidgets import QLineEdit
        for accepted in (0, 1):
            dialog = Mock()
            dialog.exec.return_value = accepted
            dialog.textValue.return_value = ' fake-key '
            with patch('PySide6.QtWidgets.QInputDialog', return_value=dialog):
                self.assertEqual(launcher.gui_key(), 'fake-key' if accepted else '')
            dialog.setTextEchoMode.assert_called_once_with(QLineEdit.EchoMode.Password)
            dialog.setTextValue.assert_called_once_with('')

    def test_console_diagnostic_mode_keeps_hidden_input(self):
        with patch.object(launcher.getpass, 'getpass', return_value='fake-console-key') as prompt, \
             patch.object(launcher, 'gui_key') as gui, patch('builtins.print'):
            self.assertEqual(self.run_launcher(gui=False), 0)
            prompt.assert_called_once()
            gui.assert_not_called()

    def test_desktop_main_reuses_existing_qt_application(self):
        desktop_dir = Path(__file__).resolve().parent / 'desktop'
        sys.path.insert(0, str(desktop_dir))
        import app
        application = Mock()
        application.exec.return_value = 0
        lock = Mock()
        lock.tryLock.return_value = True
        with patch.object(sys, 'argv', ['app.py', '--no-voice', '--skip-setup']), \
             patch.object(app, 'QApplication') as qt, \
             patch.object(app, 'QLockFile', return_value=lock), \
             patch('experience.OrbDesktop') as desktop:
            qt.instance.return_value = application
            self.assertEqual(app.main(), 0)
            qt.assert_not_called()
            desktop.return_value.start_voice.assert_not_called()
            desktop.assert_called_once_with(application, False)

    def test_registration_startup_opens_first_owner_dialog_before_panel(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent / 'desktop'))
        import app

        application = Mock()
        application.exec.return_value = 0
        lock = Mock()
        lock.tryLock.return_value = True
        with patch.object(sys, 'argv', ['app.py', '--no-voice', '--show-panel']), \
             patch.object(app, 'QApplication') as qt, \
             patch.object(app, 'QLockFile', return_value=lock), \
             patch('experience.OrbDesktop') as desktop:
            qt.instance.return_value = application
            desktop.return_value.needs_owner_setup.return_value = True
            self.assertEqual(app.main(), 0)
        desktop.return_value.begin_owner_setup.assert_called_once()
        desktop.return_value.start_voice.assert_not_called()
        desktop.return_value.open_panel.assert_not_called()


if __name__ == '__main__':
    unittest.main()
