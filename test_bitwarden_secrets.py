"""Exercise vault writes with synthetic CLI responses and no real vault access."""
import base64
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from security import bitwarden_secrets as vault


class PublicChatVaultChecks(unittest.TestCase):
    def test_unlocked_vault_supplies_missing_provider_key(self):
        from cloud.desktop_connections import PublicModel
        with patch('cloud.desktop_connections.provider_credentials.read', return_value=''), \
             patch.object(vault, 'get_password', return_value='synthetic-vault-key') as get_key, \
             patch('cloud.desktop_connections._json', return_value={
                 'choices': [{'message': {'content': 'Synthetic reply'}}]}) as request:
            self.assertEqual(PublicModel('GROQ_API_KEY').invoke(
                [{'role': 'user', 'content': 'Hello'}], sensitivity='public'), 'Synthetic reply')
            get_key.assert_called_once_with('GROQ_API_KEY')
            self.assertEqual(request.call_args.args[1], 'synthetic-vault-key')

    def test_existing_windows_key_keeps_priority(self):
        from cloud.desktop_connections import PublicModel
        with patch('cloud.desktop_connections.provider_credentials.read', return_value='synthetic-windows-key'), \
             patch.object(vault, 'get_password') as get_key, \
             patch('cloud.desktop_connections._json', return_value={
                 'choices': [{'message': {'content': 'Synthetic reply'}}]}):
            PublicModel('GROQ_API_KEY').invoke([{'role': 'user', 'content': 'Hello'}], sensitivity='public')
            get_key.assert_not_called()


class NamedVaultChecks(unittest.TestCase):
    def setUp(self):
        for context in (patch.object(vault, '_session', 'fake-vault-session'),
                        patch.object(vault, 'sync', return_value=True)):
            context.start()
            self.addCleanup(context.stop)

    def test_named_secret_save_uses_stdin_and_preserves_existing_item(self):
        item = {'id': 'ab9d1625-93f5-4795-9141-deba37954855', 'name': 'LYA secret: Example',
                'type': 1, 'notes': 'preserve notes', 'login': {'username': 'synthetic', 'password': 'old'}}
        def fake_run(args, **options):
            if args[0] == 'list':
                return json.dumps([item])
            self.assertEqual(args[:2], ['edit', 'item'])
            self.assertNotIn('fake-value', str(args))
            value = json.loads(base64.b64decode(options['stdin']))
            self.assertEqual(value['notes'], 'preserve notes')
            self.assertEqual(value['login']['password'], 'fake-value')
            return json.dumps(value)
        with patch.object(vault, '_run', side_effect=fake_run):
            self.assertEqual(vault.save_named_secret('Example', 'fake-value', authorized=lambda: True),
                             'Secret saved in Bitwarden.')

    def test_provider_names_reuse_existing_vault_items(self):
        self.assertEqual(vault._secret_title('Groq'), 'LYA GROQ_API_KEY')
        self.assertEqual(vault._secret_title('OpenAI API key'), 'LYA OPENAI_API_KEY')
        self.assertEqual(vault._secret_title('NVIDIA'), 'LYA NVIDIA_API_KEY')

    def test_reveal_requires_approval_and_exact_personal_item(self):
        item = {'id': 'ab9d1625-93f5-4795-9141-deba37954855', 'name': 'LYA secret: Example',
                'type': 1, 'login': {}}
        with patch.object(vault, '_run', side_effect=[json.dumps([item]), 'fake-value']) as call:
            self.assertEqual(vault.reveal_named_secret('Example', authorized=lambda: True), 'fake-value')
            self.assertEqual(call.call_args.args[0][2], item['id'])
        with patch.object(vault, '_run') as call, self.assertRaises(PermissionError):
            vault.reveal_named_secret('Example', authorized=lambda: False)
        call.assert_not_called()
        with patch.object(vault, '_run', return_value=json.dumps([item, item])), self.assertRaises(ValueError):
            vault.reveal_named_secret('Example', authorized=lambda: True)
        with patch.object(vault, '_run', return_value=json.dumps([item])) as call, self.assertRaises(PermissionError):
            vault.reveal_named_secret('Example', authorized=Mock(side_effect=[True, False]))
        call.assert_called_once()


class BitwardenSaveChecks(unittest.TestCase):
    title = 'LYA NVIDIA_API_KEY'
    item_id = 'ab9d1625-93f5-4795-9141-deba37954855'
    value = 'fake-nvidia-credential'

    def setUp(self):
        for context in (patch.object(vault, '_session', 'fake-vault-session'),
                        patch.object(vault, '_cache', {'NVIDIA_API_KEY': 'old-fake-key'}),
                        patch.object(vault, 'sync', return_value=True),
                        patch.object(vault, '_command', return_value=['fixture-bw'])):
            context.start()
            self.addCleanup(context.stop)

    def test_write_payload_uses_stdin_and_preserves_metadata_on_edit(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                old = dict(id=self.item_id, name=self.title, type=1, notes='keep these notes',
                           login={'username': 'LYA', 'password': 'old-fake-key'})

                def cli(args, **options):
                    self.assertNotIn(self.value, str(args) + str(options['env']))
                    if args[1] == 'list':
                        result = [old] if existing else []
                    elif args[1] == 'get':
                        result = {'username': 'LYA'} if args[3] == 'item.login' else {'type': 1}
                    else:
                        self.assertEqual(args[1], 'edit' if existing else 'create')
                        result = json.loads(base64.b64decode(options['input']))
                        self.assertEqual(result['login']['password'], self.value)
                        if existing:
                            self.assertEqual(args[3], self.item_id)
                            self.assertEqual(result['notes'], old['notes'])
                    return SimpleNamespace(stdout=json.dumps(result), returncode=0)

                with patch.object(vault.subprocess, 'run', side_effect=cli):
                    result = vault.save_nvidia_key(self.value, authorized=lambda: True)
                    self.assertEqual(result, 'NVIDIA API key saved in Bitwarden.')
                    self.assertEqual(vault.get_password('NVIDIA_API_KEY'), self.value)

    def test_cancellation_after_lookup_and_duplicate_titles_prevent_writes(self):
        old = dict(id=self.item_id, name=self.title, type=1, login={})
        for records, expected in (([old], 'cancelled'), ([old, old], 'same title')):
            with self.subTest(expected=expected), patch.object(vault, '_run', return_value=json.dumps(records)) as run:
                result = vault.save_nvidia_key(self.value, authorized=Mock(side_effect=[True, False]))
                self.assertIn(expected, result)
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0][0], 'list')
                self.assertEqual(vault.get_password('NVIDIA_API_KEY'), 'old-fake-key')
