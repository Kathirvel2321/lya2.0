"""Exercise typed commands in the Windows Qt panel using a temporary owner and notes."""
from datetime import datetime
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'desktop'), str(ROOT)]
os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from cryptography.fernet import Fernet
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from brain.workflow import Brain
from experience import OrbDesktop
from security import vault
from security.policy import Session
from storage import store


class DesktopRecall(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, {
            'LYA_DATA_DIR': str(root), 'LYA_OBSIDIAN_VAULT': str(root / 'vault'),
            'LYA_TECH_NEWS_ENABLED': '0', 'LYA_OBSIDIAN_AUTO_CAPTURE': '0',
            'LYA_PROJECT_MEMORY_AUTO': '1', 'LYA_OWNER_PHONE_ORIGIN': ''}))
        self.enterContext(patch.object(vault, '_F', Fernet(Fernet.generate_key())))
        self.network = self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('network')))
        self.enterContext(patch('security.provider_credentials.read', return_value=None))
        self.enterContext(patch('brain.research.default_researcher', return_value=None))
        self.enterContext(patch('storage.store.get_owner_passkey', return_value=None))
        self.enterContext(patch('desktop.news.NewsController'))
        db = root / 'temp.enc'
        owner = store.create_person('Sample Owner', 'admin', db_path=db)
        now = datetime(2026, 3, 1, 12).timestamp()
        session = Session('admin', 'Sample Owner', 'demo', owner, now + 600)
        self.model = Mock(side_effect=AssertionError('model'))
        self.approve = Mock(return_value=True)
        brain = Brain(session, client=self.model, local_client=self.model, db_path=db,
                      approve=self.approve, clock=lambda: now)
        note = root / 'vault' / 'Projects' / 'Harbor Lab.md'
        note.parent.mkdir(parents=True)
        note.write_text('# Harbor Lab\nAliases: Port / துறைமுகம்\n'
                        '2026-02-28 | Status | Prototype\n2026-03-01 | Status | Testing\n'
                        '2026-03-01 | Blocker | Replace cable\n', encoding='utf-8')
        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        with patch('brain.workflow.Brain', return_value=brain):
            self.desktop = OrbDesktop(self.app, True)
        self.desktop.spoken = False

    def tearDown(self):
        self.desktop.pool.waitForDone(3000)
        self.desktop.quit()
        self.app.processEvents()
        self.model.assert_not_called()
        self.network.assert_not_called()

    def type_request(self, text):
        panel = self.desktop.panel
        self.desktop.command('open chat')
        panel.entry.setText(text)
        QTest.keyClick(panel.entry, Qt.Key.Key_Return)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.app.processEvents()
            if not self.desktop.brain_busy and not panel.reveal.isActive():
                break
            time.sleep(0.01)
        self.assertFalse(self.desktop.brain_busy)
        self.assertTrue(panel.isVisible())
        return panel.answer.toPlainText()

    def test_desktop_round_trip(self):
        snapshot = self.type_request('Obsidian snapshot துறைமுகம் as of yesterday')
        self.assertIn('2026-02-28 Prototype', snapshot)
        self.assertNotIn('Testing', snapshot)
        change = self.type_request('What changed in Obsidian for Harbor Lab since yesterday?')
        self.assertIn('Prototype → 2026-03-01 Testing', change)
        self.assertIn('Replace cable', change)
        self.assertEqual([call.args[0] for call in self.approve.call_args_list],
                         ['memory_read', 'memory_read'])
        self.assertEqual(self.desktop.brain.history, [])
        self.desktop.command('guest mode')
        locked = self.type_request('Obsidian snapshot Port')
        self.assertNotIn('Replace cable', locked)
        self.assertNotIn('Prototype', locked)
        self.assertIn('locked', locked.lower())


if __name__ == '__main__':
    unittest.main()
