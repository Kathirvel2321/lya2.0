"""Ring reminders on the desktop: a small card that waits for an answer, and LYA's voice.

The card needs no sign-in, like any alarm. Private reminders keep their words
hidden until the owner is signed in, and nothing is read out while Windows is locked.
"""
from pathlib import Path
import re
import sys
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from skills import reminders, when
from storage import store

CHECK = 5000   # Milliseconds between looks at the clock and the store's timestamp.
AGAIN = 300    # Seconds before an unanswered reminder is spoken once more.
DONE = re.compile(r"(?:(?:ok|okay|yes|lya)[, ]+)*(?:done|i(?:'ve| have)? (?:did|done) (?:it|that)|it'?s done|finished|dismiss(?: it)?|"
                  r"stop (?:the |my |this )?(?:reminder|alarm|timer))(?:[, ]+(?:thanks|thank you|lya))*", re.I)
STYLE = '''
QFrame#card {background:#12202d; border:1px solid #88d3df; border-radius:14px;}
QLabel {color:#edf4fa; background:transparent; font:14px "Segoe UI";}
QLabel#quiet {color:#a9bfcb; font-size:13px;}
QLabel#what {font-size:19px; font-weight:600;}
QPushButton {color:#edf4fa; background:#24394a; font:14px "Segoe UI"; padding:8px 14px; border:1px solid #4f7180; border-radius:6px;}
QPushButton:hover {background:#2d475b;}
QPushButton#main {background:#2f6f80; border-color:#88d3df; font-weight:600;}
QPushButton:focus {border:1px solid #a5edf2;}
QPushButton:disabled {color:#7f929f; background:#1b2d3b; border-color:#2f4756;}
'''


def locked():
    """True while Windows is locked, or when that cannot be checked."""
    if sys.platform != 'win32':
        return False
    try:
        from cloud.laptop_screen import WindowsDesktop
        return not WindowsDesktop().ready()
    except Exception:
        return True


class ReminderCard(QDialog):
    def __init__(self, answer):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle('LYA · Reminder')
        self.setStyleSheet(STYLE)
        self.setFixedWidth(380)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName('card')
        outer.addWidget(frame)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(8)
        self.time, self.what, self.more = (self.label(name) for name in ('quiet', 'what', 'quiet'))
        for label in (self.time, self.what, self.more):
            layout.addWidget(label)
        row = QHBoxLayout()
        self.buttons = [self.button(text, name, lambda _=False, wait=wait: answer(wait)) for text, name, wait in (
            ('Done', 'main', 0), ('In 10 minutes', '', 600), ('In 1 hour', '', 3600))]
        for button in self.buttons:
            row.addWidget(button)
        layout.addSpacing(6)
        layout.addLayout(row)

    @staticmethod
    def label(name):
        label = QLabel()
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    @staticmethod
    def button(text, name, action):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        return button

    def display(self, ringing, now, owner, ready):
        row = ringing[0]
        self.time.setText('Reminder · ' + when.say(row['due'], now))
        self.what.setText(row['text'] if owner or not row['private'] else 'Private reminder. Sign in to see it.')
        self.more.setText(f'{len(ringing) - 1} more after this')
        self.more.setVisible(len(ringing) > 1)
        for button in self.buttons:
            button.setEnabled(ready)
        self.adjustSize()
        if not self.isVisible():
            area = QApplication.primaryScreen().availableGeometry()
            self.move(area.right() - self.width() - 24, area.top() + 24)
            self.show()

    def reject(self):
        pass  # Escape must not lose a reminder. Only an answer closes the card.


class ReminderAlerts(QObject):
    ready = Signal(object, object)

    def __init__(self, owner, *, autostart=True):
        super().__init__(owner)
        self.owner, self.brain = owner, owner.brain
        self.rows, self.following = [], None
        self.seen = None      # The store's timestamp at the last read. Phone Chat writes the same file.
        self.said = {}        # For each reminder: (times spoken, when, True if Windows was locked).
        self.changes = []
        self.reading = self.closed = False
        self.card = ReminderCard(self.answer)
        self.ready.connect(self.on_ready)
        self.timer = QTimer(self)
        self.timer.setInterval(CHECK)
        self.timer.timeout.connect(self.tick)
        if autostart:
            QTimer.singleShot(8000, self.start)

    def start(self):
        if not self.closed:
            self.timer.start()
            self.tick()

    def stamp(self):
        try:
            found = Path(self.brain.db_path or store.get_data_dir() / 'lya.db.enc').stat()
        except OSError:
            return None
        return found.st_mtime_ns, found.st_size

    def tick(self):
        """Cheap on most calls: the encrypted store is opened only after a change or when something is due."""
        stamp = self.stamp()
        if self.closed or self.reading or stamp is None:
            return
        now = self.brain.clock()
        if stamp == self.seen and not self.changes and (self.following is None or now < self.following):
            self.tell()
            return
        self.seen, self.reading = stamp, True
        changes, self.changes = self.changes, []

        def read():
            try:
                for change in changes:
                    change()
                found = reminders.board(now, db_path=self.brain.db_path)
            except Exception:
                found = None, now + 60  # Keep what is on screen and look again in a minute.
            try:
                self.ready.emit(*found)
            except RuntimeError:
                pass  # LYA closed first.
        threading.Thread(target=read, daemon=True, name='LYA-Reminders').start()

    def on_ready(self, rows, following):
        self.reading = False
        if self.closed:
            return
        self.rows, self.following = self.rows if rows is None else rows, following
        self.tell()

    def signed_in(self):
        return self.brain._identified() and self.brain.session.role == 'admin'

    def free(self):
        """True when LYA can speak without interrupting a conversation or an approval."""
        owner, voice = self.owner, sys.modules.get('audio.voice')  # Loading it here would freeze the screen.
        dialogs = (getattr(owner, name, None) for name in ('owner_dialog', 'credential_dialog', 'registration_dialog', 'activation_dialog'))
        approval = getattr(getattr(owner, 'passkey_approval', None), 'dialog', None)
        return not (owner.brain_busy or owner.first_run_setup or owner.speech.busy or owner.speech.pending is not None
                    or owner.wake_timer.isActive() or voice is not None and voice._SPEAKING.is_set()
                    or owner.listener_phase in ('listening', 'hearing', 'transcribing', 'thinking', 'speaking')
                    or any(dialog is not None and dialog.isVisible() for dialog in (*dialogs, approval)))

    def tell(self):
        if not self.rows:
            self.said.clear()
            self.card.hide()
            return
        now, owner = self.brain.clock(), self.signed_in()
        self.card.display(self.rows, now, owner, not self.reading)
        moment, hidden, waiting = time.monotonic(), locked(), []
        for row in self.rows:
            times, last, masked = self.said.get((row['id'], row['due']), (0, 0, False))
            if not times or not hidden and (masked or times == 1 and moment - last >= AGAIN):
                waiting.append((row, 1 if masked else times + 1))
        if not waiting or not self.free():
            return
        for row, times in waiting:
            self.said[row['id'], row['due']] = times, moment, hidden
        waiting = [row for row, _ in waiting]
        if self.owner.spoken:
            self.owner.speak_reply(reminders.ring(waiting, now, locked=hidden, owner=owner))
        else:
            QApplication.beep()

    def answer(self, wait):
        """Finish the reminder on the card, or ring it again after this many seconds."""
        if not self.rows or self.reading or self.closed:
            return
        row, path, now = self.rows[0], self.brain.db_path, self.brain.clock()
        self.changes.append((lambda: reminders.reschedule(row['id'], now + wait, db_path=path)) if wait else
                            (lambda: reminders.finish(row, now, db_path=path)))
        self.tick()
        for button in self.card.buttons:
            button.setEnabled(False)

    def handle(self, text):
        """Accept "done" or "snooze" while a card is waiting, like its buttons. Returns LYA's reply, or ''."""
        if not self.card.isVisible() or not self.rows or self.reading:
            return ''
        said = text.strip().rstrip('.!')
        if DONE.fullmatch(said):
            self.answer(0)
            return 'Okay, done.'
        request = reminders.find(text, self.brain.clock(), {})
        if request is None or request.action != 'snooze':
            return ''
        now = self.brain.clock()
        try:
            due = when.settle(when.read(request.phrase), now).due if request.phrase else now + reminders.LATER
        except when.Unclear:
            return ''
        self.answer(due - now)
        return f'Okay, {when.say(due, now)}.'

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        self.card.hide()
        self.card.deleteLater()
