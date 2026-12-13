r"""Keyboard accelerators for dialogs, so that they can be driven without the mouse.

The conventions throughout iMolpro are:

* Ctrl+Return (or Ctrl+Enter) presses OK
* Esc presses Cancel (this is standard in Qt)
* F1 presses Help
* Return, like a click, opens the list of choices of a combo box that has the focus
* Ctrl+N adds an item (or starts a new one), and Ctrl+D deletes the selected one(s)

The accelerator is shown in the tooltip of the button.
"""
import logging

try:
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtGui import QKeySequence, QShortcut
    from PySide6.QtWidgets import QDialogButtonBox, QComboBox
except ImportError:
    try:
        from PyQt6.QtCore import QEvent, QObject, Qt
        from PyQt6.QtGui import QKeySequence, QShortcut
        from PyQt6.QtWidgets import QDialogButtonBox, QComboBox
    except ImportError:
        from PyQt5.QtCore import QEvent, QObject, Qt
        from PyQt5.QtGui import QKeySequence
        from PyQt5.QtWidgets import QDialogButtonBox, QComboBox, QShortcut

try:
    _Ok, _Help = QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Help
except AttributeError:
    _Ok, _Help = QDialogButtonBox.Ok, QDialogButtonBox.Help


logger = logging.getLogger(__name__)


def bind(button, key: str, description: str = None):
    r"""Give a button an accelerator, announced in its tooltip, which also mentions description if given."""
    button.setShortcut(QKeySequence(key))
    button.setToolTip((description + ': ' if description else '') + key)


def bind_action(dialog, key: str, action):
    r"""Call action when key is pressed anywhere in dialog (for things that have no button)."""
    shortcut = QShortcut(QKeySequence(key), dialog)
    shortcut.activated.connect(action)
    return shortcut


def keyboard_friendly(dialog, buttonbox):
    r"""Add the standard accelerators to a dialog's QDialogButtonBox: Ctrl+Return for OK (as also Ctrl+Enter
    on the keypad), F1 for Help. Does nothing for a button that the box does not have."""
    ok = buttonbox.button(_Ok)
    if ok is not None:
        bind(ok, 'Ctrl+Return')
        bind_action(dialog, 'Ctrl+Enter', ok.click)
    help_button = buttonbox.button(_Help)
    if help_button is not None:
        bind(help_button, 'F1')
    return buttonbox


def _open_combo_owning(obj):
    r"""The combo box, if any, whose open list of choices obj is part of (the list, its viewport or its container)"""
    while obj is not None:
        if isinstance(obj, QComboBox):
            return obj if obj.view().isVisible() else None
        obj = QObject.parent(obj)  # (not obj.parent(): some of our widgets have an attribute of that name)
    return None


class ComboBoxReturnOpens(QObject):
    r"""Event filter, to be installed on the application, giving combo boxes these keys:

    * Return or Enter, in a combo box, opens its list of choices, just as a mouse click does. (Otherwise it does
      nothing, or presses the default button of a dialog.)
    * Return or Enter, in the open list, chooses the highlighted item and closes the list.
    * Tab or Shift+Tab, in the open list, closes it and moves on to the next or previous control.
    """

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.KeyPress or event.modifiers() & ~(
                Qt.KeyboardModifier.KeypadModifier | Qt.KeyboardModifier.ShiftModifier):
            return False
        key = event.key()
        if logger.isEnabledFor(logging.DEBUG) and _open_combo_owning(obj) is not None:
            logger.debug('key %#x pressed in %s, with a combo box list open', key, type(obj).__name__)
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            combo = _open_combo_owning(obj)
            if combo is not None:
                combo.hidePopup()
                combo.setFocus()
                combo.focusNextPrevChild(key == Qt.Key.Key_Tab)
                return True
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # The combo box itself, or the line edit of an editable one. (Not the other children: a key press that
            # was not accepted by the open list is passed on to its container, a child of the combo box.)
            owner = QObject.parent(obj)
            combo = obj if isinstance(obj, QComboBox) else owner \
                if isinstance(owner, QComboBox) and owner.lineEdit() == obj else None
            if combo is not None and combo.isEnabled() and not combo.view().isVisible():
                combo.showPopup()
                return True
            combo = _open_combo_owning(obj)
            if combo is not None and not hasattr(combo, 'toggle_item'):  # (those choose with Return themselves)
                row = combo.view().currentIndex().row()
                combo.hidePopup()  # first: whatever responds to the change below must not be able to keep the list open
                if row >= 0:
                    combo.setCurrentIndex(row)
                    combo.activated.emit(row)
                return True
        return False
