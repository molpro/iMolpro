import re

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTableWidget, QTableWidgetItem, QLabel, \
        QHeaderView
except ImportError:
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QKeySequence
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTableWidget, QTableWidgetItem, QLabel, \
            QHeaderView
    except ImportError:
        from PyQt5.QtCore import Qt
        from PyQt5.QtGui import QKeySequence
        from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTableWidget, QTableWidgetItem, QLabel, \
            QHeaderView

#: The orbital spaces that can be defined, as keys of the 'spaces' item of the molpro_input schema, with a description
SPACES = {
    'frozen': 'Frozen orbitals: not correlated, and not optimised in multiconfigurational calculations',
    'core': 'Core orbitals: not correlated (but optimised)',
    'closed': 'Closed-shell orbitals: doubly occupied in all configurations, but optimised',
    'mcclosed': 'Closed-shell orbitals of the preceding MCSCF calculation',
    'mcocc': 'Occupied orbitals of the preceding MCSCF calculation',
    'occ': 'Occupied orbitals: closed plus active',
}
#: The spaces that are relevant to the multiconfigurational and multireference methods
_MULTIREFERENCE_METHODS = ('mrci', 'nevpt2', 'caspt2')
_SINGLE_DETERMINANT_METHODS = ('rhf', 'uhf', 'rks', 'uks')


def relevant_spaces(method=None) -> list:
    """The keys of SPACES that are relevant to a method: for MCSCF, frozen, closed and occ; for MRCI, NEVPT2 and
    CASPT2, which follow an MCSCF calculation, frozen, core, closed, occ, mcclosed and mcocc; for the single-determinant
    methods, closed and occ, and for others core, closed and occ."""
    method = re.sub('^(df-|ldf-|pno-)', '', (method or '').strip().lower())
    if method == 'mcscf':
        return ['frozen', 'closed', 'occ']
    if method in _MULTIREFERENCE_METHODS:
        return ['frozen', 'core', 'closed', 'occ', 'mcclosed', 'mcocc']
    if method in _SINGLE_DETERMINANT_METHODS:
        return ['closed', 'occ']
    return ['core', 'closed', 'occ']


#: The width of a column, enough for the three digits of an orbital count
COLUMN_WIDTH = 44
#: The maximum number of symmetries, ie of orbital counts in one space, which is used if the actual number is not known
MAX_SYMMETRIES = 8


class OrbitalSpacesDialog(QDialog):
    r"""
    Edit the 'spaces' item of the molpro_input schema: a table with one row for each kind of orbital space, and a
    column for each irreducible representation, holding the number of orbitals of that symmetry. Counts must be given
    for the first n symmetries, with the remaining columns left blank, where n is the number of symmetries of the
    molecule.
    """

    def __init__(self, spaces=None, n_symmetries=None, parent=None, method=None):
        """
        :param spaces: The current spaces.
        :param method: The method, which determines which spaces are offered.
        :param n_symmetries: The number of symmetries of the molecule, or None if that is not known, in which case
            the maximum is offered. More are offered if the current spaces need them.
        """
        super().__init__(parent)
        spaces = spaces or {}
        self.keys = relevant_spaces(method)
        n_symmetries = min(max([n_symmetries or MAX_SYMMETRIES] + [len(v) for v in spaces.values()]), MAX_SYMMETRIES)
        self.n_symmetries = n_symmetries
        self.setWindowTitle('Orbital spaces')
        layout = QVBoxLayout(self)
        label = QLabel('Highest orbital number in each symmetry in each orbital space. '
                                'If a number is omitted, it will be assumed to be zero.  '
                       'If an entire row is empty, that space will get default dimensions.')
        label.setWordWrap(True)
        layout.addWidget(label)

        self.table = QTableWidget(len(self.keys), n_symmetries, self)
        self.table.setHorizontalHeaderLabels([str(i + 1) for i in range(n_symmetries)])
        self.table.setVerticalHeaderLabels([k.upper() for k in self.keys])
        for row, key in enumerate(self.keys):
            self.table.verticalHeaderItem(row).setToolTip(SPACES[key])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().setDefaultSectionSize(COLUMN_WIDTH)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # just big enough for the headers and cells
        self.table.setFixedSize(
            self.table.verticalHeader().sizeHint().width() + n_symmetries * COLUMN_WIDTH + 2 * self.table.frameWidth(),
            self.table.horizontalHeader().sizeHint().height() + len(self.keys) * self.table.verticalHeader()
            .defaultSectionSize() + 2 * self.table.frameWidth())
        layout.addWidget(self.table)

        self.message = QLabel()
        layout.addWidget(self.message)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_button.setShortcut(QKeySequence('Ctrl+Return'))  # accept without leaving the keyboard
        ok_button.setToolTip('Ctrl+Return')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for row, key in enumerate(self.keys):
            for column in range(n_symmetries):
                values = spaces.get(key, [])
                item = QTableWidgetItem(str(values[column]) if column < len(values) else '')
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, column, item)

    def _cell(self, row, column) -> str:
        item = self.table.item(row, column)
        return item.text().strip() if item is not None else ''

    def spaces(self) -> dict:
        """The spaces as edited. Raises ValueError, with a message for the user, if the table is not valid."""
        result = {}
        for row, key in enumerate(self.keys):
            texts = [self._cell(row, column) for column in range(self.n_symmetries)]
            filled = [i for i, text in enumerate(texts) if text]
            if not filled:
                continue
            if filled != list(range(len(filled))):
                raise ValueError(f'{key.upper()}: fill in the symmetries from 1 without gaps')
            values = []
            for i, text in enumerate(texts[:len(filled)]):
                try:
                    values.append(int(text))
                except ValueError:
                    values.append(-1)
                if values[-1] < 0:
                    raise ValueError(f'{key.upper()}, symmetry {i + 1}: "{text}" is not a non-negative integer')
            result[key] = values
        return result

    def accept(self):
        self.table.setFocus()  # commits a cell that is still being edited
        try:
            self.spaces()
        except ValueError as e:
            self.message.setText(str(e))
            return
        super().accept()
