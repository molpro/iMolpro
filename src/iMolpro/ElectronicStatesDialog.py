import logging

try:
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QTableWidget, \
        QTableWidgetItem, QPushButton, QLabel, QHeaderView
except ImportError:
    try:
        from PyQt6.QtGui import QKeySequence
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QTableWidget, \
            QTableWidgetItem, QPushButton, QLabel, QHeaderView
    except ImportError:
        from PyQt5.QtGui import QKeySequence
        from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QTableWidget, \
            QTableWidgetItem, QPushButton, QLabel, QHeaderView

logger = logging.getLogger(__name__)

#: Integer-valued fields of a state group in the 'states' item of the molpro_input schema, with column headings
INTEGER_FIELDS = {
    'charge': 'Charge',
    'spin': 'Spin (2S)',
    'symmetry': 'Symmetry',
    'number': 'Number',
}
#: The weights are a list of numbers, shown comma-separated
WEIGHT_FIELD = 'weight'
FIELDS = list(INTEGER_FIELDS) + [WEIGHT_FIELD]
HEADINGS = list(INTEGER_FIELDS.values()) + ['Weights']

TOOLTIPS = {
    'charge': 'Overall electrical charge; blank for the same as the job',
    'spin': 'Spin multiplicity minus 1, ie twice the spin quantum number; blank for the same as the job',
    'symmetry': 'Irreducible representation number; blank for the same as the job',
    'number': 'Number of states of this symmetry. For EOM-CCSD, CC2 and TDDFT the first state is the reference '
              'state, and counts towards the number',
    'weight': 'Comma-separated weights of the states in the state average; blank for the default',
}


def normalise_states(states) -> list:
    """The 'states' item can be absent, a single state group, or a list of them: return a list of dicts."""
    if not states:
        return []
    if isinstance(states, dict):
        return [dict(states)]
    return [dict(s) for s in states]


class ElectronicStatesDialog(QDialog):
    r"""
    Edit the 'states' item of the molpro_input schema: a table with one row per group of electronic states.
    """

    def __init__(self, states=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Electronic states')
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Groups of electronic states to be calculated. '
                                'Leave a field blank to use the value for the job as a whole.'))

        self.table = QTableWidget(0, len(FIELDS), self)
        self.table.setHorizontalHeaderLabels(HEADINGS)
        for column, field in enumerate(FIELDS):
            self.table.horizontalHeaderItem(column).setToolTip(TOOLTIPS[field])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        row_buttons = QHBoxLayout()
        add_button = QPushButton('Add')
        add_button.setShortcut(QKeySequence('Ctrl+N'))
        add_button.setToolTip('Ctrl+N')
        add_button.clicked.connect(lambda: self.add_row({}, select=True))
        remove_button = QPushButton('Remove')
        remove_button.setShortcut(QKeySequence('Ctrl+D'))
        remove_button.setToolTip('Remove the selected rows: Ctrl+D')
        remove_button.clicked.connect(self.remove_selected_rows)
        row_buttons.addWidget(add_button)
        row_buttons.addWidget(remove_button)
        row_buttons.addStretch()
        layout.addLayout(row_buttons)

        self.message = QLabel()
        layout.addWidget(self.message)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_button.setShortcut(QKeySequence('Ctrl+Return'))  # accept without leaving the keyboard
        ok_button.setToolTip('Ctrl+Return')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for state in normalise_states(states):
            self.add_row(state)
        self.resize(560, 320)

    def add_row(self, state: dict, select: bool = False):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, field in enumerate(FIELDS):
            value = state.get(field)
            if value is None:
                text = ''
            elif field == WEIGHT_FIELD:
                text = ', '.join(str(w) for w in value)
            else:
                text = str(value)
            self.table.setItem(row, column, QTableWidgetItem(text))
        if select:  # ready to type into
            self.table.setFocus()
            self.table.setCurrentCell(row, 0)

    def remove_selected_rows(self):
        rows = {i.row() for i in self.table.selectedIndexes()} or {self.table.currentRow()} - {-1}
        for row in sorted(rows, reverse=True):
            self.table.removeRow(row)

    def _cell(self, row, column) -> str:
        item = self.table.item(row, column)
        return item.text().strip() if item is not None else ''

    def states(self) -> list:
        """The states as edited. Raises ValueError, with a message for the user, if a field cannot be parsed."""
        result = []
        for row in range(self.table.rowCount()):
            state = {}
            for column, field in enumerate(FIELDS):
                text = self._cell(row, column)
                if not text:
                    continue
                try:
                    if field == WEIGHT_FIELD:
                        state[field] = [float(w) for w in text.replace(',', ' ').split()]
                    else:
                        state[field] = int(text)
                except ValueError:
                    raise ValueError(f'Row {row + 1}: invalid {HEADINGS[column]} "{text}"')
                if field == 'number' and state[field] < 1:
                    raise ValueError(f'Row {row + 1}: Number must be at least 1')
            if state:
                result.append(state)
        return result

    def accept(self):
        self.table.setFocus()  # commits a cell that is still being edited
        try:
            self.states()
        except ValueError as e:
            self.message.setText(str(e))
            return
        super().accept()
