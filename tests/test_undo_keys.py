from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMainWindow, QVBoxLayout, QWidget, QSpinBox

from iMolpro.dialog_keys import UndoRouting
from iMolpro.utilities import EditFile


class _Window(QMainWindow):
    """The little of a project window that undo needs: an input pane, a menu with Undo and Redo, and other controls."""

    def __init__(self, path):
        super().__init__()
        self.input_pane = EditFile(path)
        self.line = QLineEdit()
        self.spin = QSpinBox()
        central = QWidget()
        layout = QVBoxLayout(central)
        for widget in (self.input_pane, self.line, self.spin):
            layout.addWidget(widget)
        self.setCentralWidget(central)
        menu = self.menuBar().addMenu('Edit')
        for name, slot, key in (('Undo', self.input_pane.undo, 'Ctrl+Z'), ('Redo', self.input_pane.redo, 'Shift+Ctrl+Z')):
            action = QAction(name, self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(slot)
            menu.addAction(action)


def _window(qtbot, tmp_path):
    (tmp_path / 'i.inp').write_text('start\n')
    window = _Window(str(tmp_path / 'i.inp'))
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.input_pane.setPlainText('one\n')
    window.input_pane.setPlainText('two\n')
    return window


def _press(widget, shift=False):
    widget.setFocus()
    widget = QApplication.focusWidget() or widget  # keys go to the focus widget, eg a spin box's line edit
    QTest.keyClick(widget, Qt.Key_Z, Qt.ControlModifier | (Qt.ShiftModifier if shift else Qt.NoModifier))


def test_undo_and_redo_keys_from_the_input_pane(qtbot, tmp_path):
    window = _window(qtbot, tmp_path)
    _press(window.input_pane)
    assert window.input_pane.toPlainText() == 'one\n'
    _press(window.input_pane, shift=True)
    assert window.input_pane.toPlainText() == 'two\n'


def test_undo_and_redo_keys_in_vim_normal_mode(qtbot, tmp_path):
    window = _window(qtbot, tmp_path)
    window.input_pane.setFocus()
    QTest.keyClick(window.input_pane, Qt.Key_Escape)  # to normal mode
    _press(window.input_pane)
    assert window.input_pane.toPlainText() == 'one\n'
    _press(window.input_pane, shift=True)
    assert window.input_pane.toPlainText() == 'two\n'


def test_undo_and_redo_keys_from_other_controls(qtbot, tmp_path, qapp):
    """A line edit would otherwise keep Ctrl+Z for its own (empty) history, and the shortcut never reached the menu."""
    routing = UndoRouting()
    qapp.installEventFilter(routing)
    try:
        window = _window(qtbot, tmp_path)
        for control in (window.line, window.spin):
            _press(control)
            assert window.input_pane.toPlainText() == 'one\n', control
            _press(control, shift=True)
            assert window.input_pane.toPlainText() == 'two\n', control
        # but a line edit with text of its own to undo keeps its own undo
        window.line.setFocus()
        QTest.keyClicks(window.line, 'abc')
        _press(window.line)
        assert window.input_pane.toPlainText() == 'two\n'
    finally:
        qapp.removeEventFilter(routing)
