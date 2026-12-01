"""Private, short-lived LYA vault dialogs."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout


VAULT_STYLE = """
QDialog { background: #0e1d28; color: #eaf1f5; font: 14px 'Segoe UI'; }
QLabel { color: #eaf1f5; background: transparent; }
QLineEdit, QComboBox { background: #09141e; color: #eaf1f5; border: 1px solid #526f80;
    border-radius: 9px; padding: 9px; selection-background-color: #296882; }
QPushButton { background: #193747; color: #eaf1f5; border: 1px solid #618899;
    border-radius: 9px; padding: 9px 16px; }
QPushButton:hover, QLineEdit:focus, QComboBox:focus { border-color: #a9e3f1; }
QPushButton:disabled { color: #8195a0; border-color: #405560; }
QComboBox QAbstractItemView { background: #102431; color: #eaf1f5; selection-background-color: #296882; }
"""


class SecretDialog(QDialog):
    def __init__(self, parent, *, reveal=False, value=None):
        super().__init__(parent)
        self.setWindowTitle('LYA · Secret')
        self.setStyleSheet(VAULT_STYLE)
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        self.name.setPlaceholderText('Secret name')
        self.name.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText)
        self.value = QLineEdit()
        self.value.setMaxLength(2048)
        self.value.setPlaceholderText('Enter the secret')
        self.value.setEchoMode(QLineEdit.EchoMode.Password)
        self.value.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText)
        if value is None:
            layout.addWidget(QLabel('Which secret?' if reveal else 'Save or replace a secret'))
            layout.addWidget(self.name)
            if not reveal:
                layout.addWidget(self.value)
        else:
            layout.addWidget(QLabel('Your secret · closes in 30 seconds'))
            self.value.setEchoMode(QLineEdit.EchoMode.Normal)
            self.value.setReadOnly(True)
            self.value.setText(value)
            layout.addWidget(self.value)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Close' if value is not None else 'Continue')
        if value is not None:
            buttons.button(QDialogButtonBox.StandardButton.Cancel).hide()
            QTimer.singleShot(30000, self.reject)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.finished.connect(self._clear_on_close if value is not None else lambda _: None)

    def _clear_on_close(self, _):
        self.value.clear()
