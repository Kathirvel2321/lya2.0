"""About me: what LYA knows, and which facts normal chat may use."""
import threading

from PySide6.QtCore import Qt, QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

from brain import about_me, retention, spoken_memory

STARTERS = ('My name is', 'I am studying', 'I work as', 'I am building', 'My goal is', 'I like', 'I prefer', 'I am good at',
            'Something else')
STYLE = '''
QDialog {background:#12202d;}
QWidget {color:#edf4fa; font:14px "Segoe UI";}
QLabel {background:transparent;}
QLabel#title {font-size:24px; font-weight:600;}
QLabel#quiet {color:#a9bfcb;}
QLineEdit, QComboBox, QPushButton {background:#24394a; padding:8px 12px; border:1px solid #4f7180; border-radius:6px;}
QComboBox QAbstractItemView {background:#24394a; selection-background-color:#315168;}
QListWidget {background:#172836; border:1px solid #35505f; border-radius:8px; padding:4px; outline:0;}
QListWidget::item {padding:8px 6px; border-bottom:1px solid #22384a;}
QListWidget::item:selected {background:#22394b; color:#edf4fa;}
QListWidget::indicator {width:16px; height:16px; border:1px solid #89adba; border-radius:3px; background:#12202d;}
QListWidget::indicator:checked {background:#88d3df;}
QPushButton:hover {background:#2d475b;}
QPushButton#main {background:#2f6f80; border-color:#88d3df; font-weight:600;}
QPushButton:disabled, QPushButton#main:disabled, QLineEdit:disabled, QComboBox:disabled {color:#7f929f; background:#1b2d3b; border-color:#2f4756;}
QPushButton:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus {border:1px solid #a5edf2;}
'''


class _Signals(QObject):
    done = Signal(str, object, str)


class _Job(QRunnable):
    def __init__(self, operation, action, signals):
        super().__init__()
        self.operation, self.action, self.signals = operation, action, signals

    def run(self):
        try:
            result, error = self.action(), ''
        except (InterruptedError, PermissionError):
            result, error = None, 'Not approved, or owner access ended. Nothing was changed.'
        except ValueError as problem:
            result, error = None, str(problem)
        except Exception:
            result, error = None, 'That did not work. Nothing was changed. Try again.'
        try:
            self.signals.done.emit(self.operation, result, error)
        except RuntimeError:
            pass  # LYA closed first.


class AboutMeDialog(QDialog):
    def __init__(self, brain):
        super().__init__()
        self.brain = brain
        self.pool = QThreadPool.globalInstance()
        self.signals = _Signals(self)
        self.signals.done.connect(self.finished_job)
        self.busy, self.loaded, self.reload_after = False, False, ''
        self.shown_session = False  # Unknown, so the first update also shows a locked state.
        self.cancelled = threading.Event()
        self.rows = {}
        self.setWindowTitle('LYA · About me')
        self.resize(680, 680)
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(self.label('What LYA knows about you', 'title'))
        self.explain = self.label('')
        layout.addWidget(self.explain)
        row = QHBoxLayout()
        self.starter = QComboBox()
        self.starter.addItems(STARTERS)
        self.starter.setAccessibleName('How the fact starts')
        self.fact = QLineEdit()
        self.fact.setMaxLength(300)
        self.fact.setPlaceholderText('Type the rest, for example: robotics')
        self.fact.setAccessibleName('The fact')
        self.add = self.button('Tell LYA', self.add_fact)
        row.addWidget(self.starter)
        row.addWidget(self.fact, 1)
        row.addWidget(self.add)
        layout.addLayout(row)
        self.count = self.label('', 'quiet')
        layout.addWidget(self.count)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName('Facts about you')
        layout.addWidget(self.list, 1)
        self.status = self.label('', 'quiet')
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.load = self.button('Show my facts', self.load_facts)
        self.stop = self.button('Use none in chat', self.use_none)
        self.save = self.button('Save choices', self.save_choices, 'main')
        self.shut = self.button('Close', self.reject)
        row.addWidget(self.load)
        row.addWidget(self.stop)
        row.addStretch(1)
        row.addWidget(self.shut)
        row.addWidget(self.save)
        layout.addLayout(row)
        self.fact.textChanged.connect(self.update_controls)
        self.fact.returnPressed.connect(self.add_fact)
        self.list.itemChanged.connect(self.update_controls)
        self.guard = QTimer(self)
        self.guard.setInterval(1000)
        self.guard.timeout.connect(self.update_controls)
        self.update_controls()

    @staticmethod
    def label(text, name=''):
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    @staticmethod
    def button(text, action, name=''):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        return button

    def owner(self):
        session = self.brain.session
        return session if self.brain._identified() and session.role == 'admin' else None

    def ticked(self):
        items = (self.list.item(index) for index in range(self.list.count()))
        return {item.data(Qt.ItemDataRole.UserRole) for item in items if item.checkState() == Qt.CheckState.Checked}

    def update_controls(self):
        owner, name = self.owner(), about_me.provider(self.brain.client)
        if owner != self.shown_session:
            self.shown_session = owner
            self.cancelled.set()
            self.clear()
            self.status.setText('' if owner else 'Locked. Say "it\'s me" and approve on your phone to open this.')
        ready = owner is not None and not self.busy
        self.explain.setText(
            f'Everything here is encrypted on this laptop. Tick a fact to let {name} see that exact sentence when you chat, '
            'so answers fit you. Unticked facts stay on this laptop.' if name else
            'Everything here is encrypted on this laptop. To use facts in chat, choose Groq or OpenAI in Connections and restart LYA.')
        before, now = {key for key, row in self.rows.items() if row['shared']}, self.ticked()
        many = len(now - before) > about_me.BATCH
        self.count.setText('' if not self.loaded else
                           f'Tick up to {about_me.BATCH} new facts at a time, so your phone can show each one.' if many else
                           f'{len(self.rows)} fact{"" if len(self.rows) == 1 else "s"} · {len(now)} of {about_me.MAX_FACTS} ticked for chat'
                           + (' · not saved yet' if now != before else ''))
        for widget in (self.starter, self.fact):
            widget.setEnabled(ready)
        self.list.setEnabled(ready)
        self.add.setEnabled(ready and bool(self.fact.text().strip()))
        self.load.setEnabled(ready)
        self.load.setText('Refresh' if self.loaded else 'Show my facts')
        self.stop.setEnabled(ready and bool(before))
        self.save.setEnabled(ready and bool(name) and before != now and not many and len(now) <= about_me.MAX_FACTS)

    def clear(self):
        self.rows, self.loaded = {}, False
        self.list.clear()
        self.fact.clear()

    def begin(self, operation, message, action):
        if self.busy or self.owner() is None:
            return
        self.busy, self.cancelled = True, threading.Event()
        session, cancelled = self.brain.session, self.cancelled

        def check():
            if cancelled.is_set() or self.brain.session != session:
                raise InterruptedError('Cancelled.')
        self.status.setText(message)
        self.update_controls()
        self.pool.start(_Job(operation, lambda: action(check), self.signals))

    def read(self, check):
        person = self.brain._authorize('memory_read', 'show what LYA knows about me')
        check()
        return about_me.listing(person, about_me.provider(self.brain.client), db_path=self.brain.db_path, now=self.brain.clock())

    def load_facts(self):
        self.begin('load', 'Reading your facts…', self.read)

    def add_fact(self):
        if not self.add.isEnabled():
            return
        start, rest = self.starter.currentText(), ' '.join(self.fact.text().split())
        sentence = rest if start == STARTERS[-1] else f'{start} {rest}'

        def save(check):
            request = spoken_memory.parse('remember that ' + sentence, self.brain.clock())
            if request is None:
                raise ValueError('Write the fact as one plain sentence, without = or a question mark.')
            if request.action == 'credential':
                raise ValueError(spoken_memory.run(request, None)[0])
            person = self.brain._authorize('memory_write', f'remember {request.kept}: {request.label} = {request.value}')
            check()
            said, _ = spoken_memory.run(request, person, db_path=self.brain.db_path, now=self.brain.clock(), check=check)
            return said, self.read(check)
        self.begin('add', 'Saving on this laptop…', save)

    def save_choices(self):
        if not self.save.isEnabled():
            return
        ticked = self.ticked()
        added = {key: self.rows[key]['text'] for key in ticked if not self.rows[key]['shared']}
        removed = [key for key, row in self.rows.items() if row['shared'] and key not in ticked]

        def save(check):
            if removed:  # Withdraw first: it needs no approval and must not depend on one.
                person = self.brain._authorize('memory_read', 'stop using facts about me in chat')
                about_me.withdraw(person, removed, db_path=self.brain.db_path, check=check)
            if added:
                about_me.share(self.brain, added, check=check)
            return self.read(check)
        self.begin('save', 'Check your phone and approve the exact facts.' if added else 'Saving…', save)

    def use_none(self):
        def stop(check):
            person = self.brain._authorize('memory_read', 'stop using facts about me in chat')
            about_me.withdraw(person, db_path=self.brain.db_path, check=check)
            return self.read(check)
        self.begin('save', 'Saving…', stop)

    def finished_job(self, operation, result, error):
        self.busy = False
        if self.cancelled.is_set() or self.owner() != self.shown_session:
            self.update_controls()
            return
        if error:
            self.status.setText(error)
            if operation == 'save':
                self.reload_after = error  # Show what is really shared now, with the reason.
                self.load_facts()
                return
        elif operation == 'add':
            said, rows = result
            self.fill(rows)
            if said.startswith(('I will remember', 'I already remember')):
                self.fact.clear()
            self.status.setText(said)
        else:
            self.fill(result)
            name, used = about_me.provider(self.brain.client), sum(row['shared'] for row in result)
            kept, self.reload_after = self.reload_after, ''
            self.status.setText(kept or (f'{name} can now see {used} fact{"" if used == 1 else "s"} when you chat.' if used else
                                         'Chat uses no facts about you.' if operation == 'save' else
                                         'Tick the facts chat may use, then choose Save choices.' if result else
                                         'Nothing yet. Tell LYA your first fact above.'))
        self.update_controls()

    def fill(self, rows):
        self.list.blockSignals(True)
        self.list.clear()
        self.rows, self.loaded = {row['id']: row for row in rows}, True
        name, now = about_me.provider(self.brain.client), self.brain.clock()
        for row in sorted(rows, key=lambda row: (bool(row['reason']), -row['id'])):
            ending = f"  ·  until {retention.day_of(row['expires_at'], now)}" if row['expires_at'] is not None else ''
            item = QListWidgetItem(row['text'] + ending + (f"\nStays on this laptop: {row['reason']}" if row['reason'] else ''))
            item.setData(Qt.ItemDataRole.UserRole, row['id'])
            if row['reason'] or not name:
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                item.setForeground(Qt.GlobalColor.lightGray)
            else:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if row['shared'] else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.list.blockSignals(False)

    def showEvent(self, event):
        self.guard.start()
        self.update_controls()
        super().showEvent(event)
        if self.brain.session.owner_binding:
            self.load_facts()  # Reading needs no second approval in a phone-verified session.

    def done(self, result):
        self.guard.stop()
        self.cancelled.set()
        self.clear()
        super().done(result)
