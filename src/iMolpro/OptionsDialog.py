import webbrowser
from typing import Dict, List, Optional, Any

try:
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QDialog, QVBoxLayout, QTableWidget, QComboBox, QLabel, QDialogButtonBox, QTableWidgetItem, QLineEdit, QPushButton, QHeaderView, QWidget
except ImportError:
    try:
        from PyQt6.QtGui import QKeySequence
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTableWidget, QComboBox, QLabel, QDialogButtonBox, QTableWidgetItem, QLineEdit, QPushButton, QHeaderView, QWidget
    except ImportError:
        from PyQt5.QtGui import QKeySequence
        from PyQt5.QtWidgets import QDialog, QVBoxLayout, QTableWidget, QComboBox, QLabel, QDialogButtonBox, QTableWidgetItem, QLineEdit, QPushButton, QHeaderView, QWidget

from .dialog_keys import bind_action, keyboard_friendly


class OptionsDialog(QDialog):
    """
    Dialog for editing options/settings with add/remove functionality.
    """
    prompt_text = '- Select option -'

    def __init__(
        self,
        current_options: Dict[str, Any],
        available_options: List[str],
        title: Optional[str] = None,
        parent=None,
        help_uri: Optional[str] = None,
        width: int = 500
    ):
        super().__init__(parent)
        if title:
            self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self._init_ui(current_options, available_options, help_uri)

    def _init_ui(self, current_options: Dict[str, Any], available_options: List[str], help_uri: Optional[str]):
        layout = QVBoxLayout(self)
        self.current = QTableWidget(self)
        self.current.setColumnCount(2)
        self.current.setHorizontalHeaderLabels(['Value', ''])
        self.current.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.current.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.current.verticalHeader().setVisible(True)
        self.current.setTabKeyNavigation(False)  # Tab leaves the table, towards the chooser, instead of stepping between cells
        self.remove_buttons = []
        for k, v in current_options.items():
            self.add(k, v)
        layout.addWidget(self.current)

        self.available_options = {opt: None for opt in available_options if opt not in current_options}
        if self.available_options:
            self.available = QComboBox(self)
            self.available.addItem(self.prompt_text)
            self.available.addItems(self.available_options)
            self.available.currentTextChanged.connect(self.add_from_registry)
            layout.addWidget(QLabel('Add entry:'))
            layout.addWidget(self.available)
            self.available.setToolTip('Ctrl+N')
            bind_action(self, 'Ctrl+N', self._start_adding)  # choose an entry to add from the keyboard

        self.buttonbox = buttonbox = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttonbox.accepted.connect(self.accept)
        buttonbox.rejected.connect(self.reject)
        if help_uri:
            doc_button = buttonbox.addButton('Documentation', QDialogButtonBox.HelpRole)
            doc_button.clicked.connect(lambda: webbrowser.open(help_uri))
            doc_button.setShortcut(QKeySequence('F1'))
            doc_button.setToolTip('F1')
        keyboard_friendly(self, buttonbox)
        bind_action(self, 'Ctrl+D', self.remove_current)  # remove the entry being edited
        layout.addWidget(buttonbox)
        self._update_tab_order()

    def _update_tab_order(self):
        r"""Tab visits each entry's value and Remove button, then the chooser for adding another entry, then the buttons"""
        if not hasattr(self, 'buttonbox'):
            return
        chain = []
        for row in range(self.current.rowCount()):
            chain += [self.current.cellWidget(row, 0), self.current.cellWidget(row, 1)]
        if hasattr(self, 'available'):
            chain.append(self.available)
        chain += [b for b in self.buttonbox.buttons()]
        chain = [w for w in chain if w is not None]
        for first, second in zip(chain, chain[1:]):
            QWidget.setTabOrder(first, second)

    def _start_adding(self):
        if hasattr(self, 'available'):
            self.available.setFocus()
            self.available.showPopup()

    def remove_current(self):
        row = self.current.currentRow()
        if row != -1:
            self.current.removeRow(row)
            self._update_tab_order()
            self.current.setCurrentCell(min(row, self.current.rowCount() - 1), 0)
            if self.current.rowCount():
                widget = self.current.cellWidget(self.current.currentRow(), 0)
                if widget is not None:
                    widget.setFocus()

    def add(self, key: str, value: Any):
        row = self.current.rowCount()
        self.current.setRowCount(row + 1)
        self.current.setVerticalHeaderItem(row, QTableWidgetItem(key))
        self.current.setCellWidget(row, 0, QLineEdit(str(value)))
        remove_btn = QPushButton('Remove')
        remove_btn.setToolTip('Ctrl+D removes the entry being edited')
        self.remove_buttons.append(remove_btn)
        self.current.setCellWidget(row, 1, remove_btn)
        remove_btn.clicked.connect(lambda _, k=key: self.remove(k))
        self.current.setCurrentCell(row, 0)
        self._update_tab_order()

    def add_from_registry(self):
        key = self.available.currentText()
        if key == self.prompt_text or key not in self.available_options:
            return
        for row in range(self.current.rowCount()):
            if key == self.current.verticalHeaderItem(row).text():
                return
        self.add(key, self.available_options[key])
        self.current.cellWidget(self.current.rowCount() - 1, 0).setFocus()
        self.available.setCurrentText(self.prompt_text)

    def remove(self, key: str):
        for row in range(self.current.rowCount()):
            if key == self.current.verticalHeaderItem(row).text():
                self.current.removeRow(row)
                self._update_tab_order()
                return

    def exec(self) -> Optional[Dict[str, str]]:
        result = super().exec()
        if result == QDialog.Accepted:
            return {
                self.current.verticalHeaderItem(row).text(): self.current.cellWidget(row, 0).text()
                for row in range(self.current.rowCount())
            }
        return None
