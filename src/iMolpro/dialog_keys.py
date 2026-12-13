r"""Keyboard accelerators for dialogs, so that they can be driven without the mouse.

The conventions throughout iMolpro are:

* Ctrl+Return (or Ctrl+Enter) presses OK
* Esc presses Cancel (this is standard in Qt)
* F1 presses Help
* Return, like a click, opens the list of choices of a combo box that has the focus
* Ctrl+N adds an item (or starts a new one), and Ctrl+D deletes the selected one(s)

The accelerator is shown in the tooltip of the button.
"""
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


class ComboBoxReturnOpens(QObject):
    r"""Event filter, to be installed on the application, so that pressing Return or Enter in a combo box
    opens its list of choices, just as a mouse click does. Otherwise Return does nothing in a combo box, or
    presses the default button of the dialog. Having then chosen with the arrow keys, Return closes the list."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            combo = obj if isinstance(obj, QComboBox) else obj.parent() if isinstance(obj.parent(), QComboBox) else None
            if combo is not None and combo.isEnabled() and not combo.view().isVisible():
                combo.showPopup()
                return True
        return False
