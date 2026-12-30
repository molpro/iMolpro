import pytest
from PySide6.QtTest import QTest
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialogButtonBox

from iMolpro.ElectronicStatesDialog import ElectronicStatesDialog
from iMolpro.OptionsDialog import OptionsDialog
from iMolpro.OrbitalSpacesDialog import OrbitalSpacesDialog


def _dialogs():
    return [
        OptionsDialog({'a': '1', 'b': '2'}, ['c', 'd'], help_uri='https://example.com'),
        ElectronicStatesDialog([]),
        OrbitalSpacesDialog({}, n_symmetries=4),
    ]


@pytest.mark.parametrize('index', range(3))
def test_ok_has_ctrl_return_and_help_has_f1(qtbot, index):
    dialog = _dialogs()[index]
    qtbot.addWidget(dialog)
    box = dialog.findChild(QDialogButtonBox)
    assert box.button(QDialogButtonBox.Ok).shortcut() == QKeySequence('Ctrl+Return')
    help_buttons = [b for b in box.buttons() if box.buttonRole(b) == QDialogButtonBox.HelpRole]
    for button in help_buttons:
        assert button.shortcut() == QKeySequence('F1')


def test_options_dialog_removes_current_entry_from_keyboard(qtbot):
    dialog = OptionsDialog({'a': '1', 'b': '2'}, ['c'])
    qtbot.addWidget(dialog)
    dialog.current.setCurrentCell(0, 0)
    dialog.remove_current()
    assert dialog.current.rowCount() == 1
    assert dialog.current.verticalHeaderItem(0).text() == 'b'
    dialog.remove_current()
    dialog.remove_current()  # nothing left: harmless
    assert dialog.current.rowCount() == 0


def test_options_dialog_tab_reaches_the_entry_chooser(qtbot):
    dialog = OptionsDialog({'a': '1', 'b': '2'}, ['c', 'd'])
    qtbot.addWidget(dialog)
    widget = dialog.current.cellWidget(1, 1)  # the last entry's Remove button
    assert widget.nextInFocusChain() is dialog.available
    dialog.available.setCurrentText('c')  # adds an entry; the chooser must still follow the last Remove button
    assert dialog.current.cellWidget(2, 1).nextInFocusChain() is dialog.available
    dialog.remove_current()
    last = dialog.current.rowCount() - 1
    assert dialog.current.cellWidget(last, 1).nextInFocusChain() is dialog.available


def _press(widget, key):
    QTest.keyClick(widget, key)


def _wait_until_closed(qtbot, combo):
    # not necessarily at once: eg the macOS style fades the list out
    qtbot.waitUntil(lambda: not combo.view().isVisible())


def test_return_opens_a_combo_box_and_arrows_and_return_choose(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox
    from iMolpro.dialog_keys import ComboBoxReturnOpens
    keys = ComboBoxReturnOpens(QApplication.instance())
    QApplication.instance().installEventFilter(keys)
    try:
        combo = QComboBox()
        combo.addItems(['a', 'b', 'c'])
        qtbot.addWidget(combo)
        combo.show()
        combo.setFocus()
        _press(combo, Qt.Key_Return)
        assert combo.view().isVisible()
        _press(combo.view(), Qt.Key_Down)
        _press(combo.view(), Qt.Key_Return)
        assert combo.currentText() == 'b'
        _wait_until_closed(qtbot, combo)
        QTest.qWait(100)
        assert not combo.view().isVisible()  # and is not reopened by the same key press
    finally:
        QApplication.instance().removeEventFilter(keys)


def test_checkable_combo_box_can_be_ticked_from_the_keyboard(qtbot):
    from PySide6.QtCore import Qt
    from iMolpro.CheckableComboBox import CheckableComboBox
    combo = CheckableComboBox(null_text='None')
    combo.addItems(['a', 'b', 'c'])
    qtbot.addWidget(combo)
    combo.show()
    combo.setFocus()
    _press(combo.lineEdit(), Qt.Key_Down)  # opens the list
    assert combo.view().isVisible()
    combo.view().setCurrentIndex(combo.model().index(1, 0))
    _press(combo.view(), Qt.Key_Return)  # ticks the highlighted choice
    assert combo.currentData() == ['b']
    assert combo.view().isVisible()  # stays open for further choices
    _press(combo.view(), Qt.Key_Space)  # unticks
    assert combo.currentData() == []


def test_tab_closes_the_open_list_and_moves_on(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox, QVBoxLayout, QWidget
    from iMolpro.dialog_keys import ComboBoxReturnOpens
    # which controls Tab visits is a desktop setting: macOS by default leaves out combo boxes like these
    hints = QApplication.styleHints()
    behaviour = hints.tabFocusBehavior()
    hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    keys = ComboBoxReturnOpens(QApplication.instance())
    QApplication.instance().installEventFilter(keys)
    try:
        window = QWidget()
        layout = QVBoxLayout(window)
        first, second, third = QComboBox(), QComboBox(), QComboBox()
        for combo in (first, second, third):
            combo.addItems(['a', 'b'])
            layout.addWidget(combo)
        qtbot.addWidget(window)
        window.show()
        qtbot.waitExposed(window)
        window.activateWindow()
        second.setFocus()
        _press(second, Qt.Key_Return)
        assert second.view().isVisible()
        _press(second.view(), Qt.Key_Tab)
        _wait_until_closed(qtbot, second)
        assert window.focusWidget() is third
        _press(third, Qt.Key_Return)
        _press(third.view(), Qt.Key_Backtab)
        _wait_until_closed(qtbot, third)
        assert window.focusWidget() is second
    finally:
        QApplication.instance().removeEventFilter(keys)
        hints.setTabFocusBehavior(behaviour)


def test_filter_survives_widgets_whose_parent_attribute_is_not_a_method(qtbot):
    r"""Some of our widgets (the project window, the guided pane) have a 'parent' attribute that hides the
    method, which the key filter must not depend on."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    from iMolpro.dialog_keys import ComboBoxReturnOpens

    class Awkward(QWidget):
        def __init__(self):
            super().__init__()
            self.parent = None

    keys = ComboBoxReturnOpens(QApplication.instance())
    widget = Awkward()
    qtbot.addWidget(widget)
    for key in (Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Return):
        for modifier in (Qt.NoModifier, Qt.ShiftModifier):
            from PySide6.QtCore import QEvent
            from PySide6.QtGui import QKeyEvent
            assert keys.eventFilter(widget, QKeyEvent(QEvent.KeyPress, key, modifier)) is False
