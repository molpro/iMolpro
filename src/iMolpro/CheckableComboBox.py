try:
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtGui import QPalette, QFontMetrics, QStandardItem
    from PySide6.QtWidgets import QApplication, QComboBox, QStyledItemDelegate
except ImportError:
    try:
        from PyQt6.QtCore import QEvent, QObject, Qt
        from PyQt6.QtGui import QPalette, QFontMetrics, QStandardItem
        from PyQt6.QtWidgets import QApplication, QComboBox, QStyledItemDelegate
    except ImportError:
        from PyQt5.QtCore import QEvent, QObject, Qt
        from PyQt5.QtGui import QPalette, QFontMetrics, QStandardItem
        from PyQt5.QtWidgets import QApplication, QComboBox, QStyledItemDelegate

from .theme import theme_manager

try:
    Base = QPalette.Base
    ItemFlag = Qt
    CheckState = Qt
    ItemDataRole = Qt
    TextElideMode = Qt
    QEventType = QEvent

except:
    Base = QPalette.ColorRole.Base
    ItemFlag = Qt.ItemFlag
    CheckState = Qt.CheckState
    ItemDataRole = Qt.ItemDataRole
    TextElideMode = Qt.TextElideMode
    QEventType = QEvent.Type

def _key(name):
    return getattr(getattr(Qt, 'Key', Qt), name)


#: Keys that, in the list of choices, tick or untick the highlighted one
_TOGGLE_KEYS = (_key('Key_Return'), _key('Key_Enter'), _key('Key_Space'))
#: Keys that open the list of choices, when the combo box has the focus
_OPEN_KEYS = _TOGGLE_KEYS + (_key('Key_Down'), _key('Key_Up'))


class _PopupKeys(QObject):
    r"""While the list of choices of a CheckableComboBox is open, Return and Space tick or untick the highlighted
    choice, instead of closing the list"""

    def __init__(self, combo):
        super().__init__(combo)
        self.combo = combo

    def eventFilter(self, object, event):
        if object == self.combo.view() and event.type() in (
                QEventType.KeyPress, QEventType.KeyRelease, QEventType.ShortcutOverride) \
                and event.key() in _TOGGLE_KEYS:
            # (the ShortcutOverride that precedes the key press is where Qt first closes the list)
            if event.type() == QEventType.KeyPress and not event.isAutoRepeat():
                self.combo.toggle_item(self.combo.view().currentIndex().row())
            return True  # Qt would close the list on the press, or the release, of Return
        return False


class CheckableComboBox(QComboBox):
    r"""
    https://gis.stackexchange.com/questions/350148/qcombobox-multiple-selection-pyqt5
    """

    def _update_lineedit_palette(self):
        palette = QPalette(self.palette())
        palette.setBrush(Base, self.palette().button())
        self.lineEdit().setPalette(palette)

    # Subclass Delegate to increase item height
    class Delegate(QStyledItemDelegate):
        def sizeHint(self, option, index):
            size = super().sizeHint(option, index)
            size.setHeight(20)
            return size

    def __init__(self, *args, null_text=None, padding=5, **kwargs):
        super().__init__(*args, **kwargs)

        # Make the combo editable to set a custom text, but readonly
        self.null_text = null_text
        self.setEditable(True)
        self.padding = padding
        self.lineEdit().setReadOnly(True)
        self.lineEdit().setStyleSheet('padding-left: ' + str(padding) + 'px')
        # Make the lineedit the same color as QPushButton, and keep it that
        # way if the app theme changes later (setPalette locks in an
        # explicit palette that no longer follows QApplication.setPalette).
        self._update_lineedit_palette()
        theme_manager.themeChanged.connect(lambda name: self._update_lineedit_palette())

        # Use custom delegate
        self.setItemDelegate(CheckableComboBox.Delegate())

        # Update the text when an item is toggled
        self.model().dataChanged.connect(self.updateText)

        # Hide and show popup when clicking the line edit
        self.lineEdit().installEventFilter(self)
        self.closeOnLineEditClick = False

        # Prevent popup from closing when clicking on an item
        self.view().viewport().installEventFilter(self)
        # Keyboard use of the list of choices
        self._popup_keys = _PopupKeys(self)

    def toggle_item(self, row):
        item = self.model().item(row)
        if item is not None:
            item.setCheckState(CheckState.Unchecked if item.checkState() == CheckState.Checked else CheckState.Checked)

    def resizeEvent(self, event):
        # Recompute text to elide as needed
        self.updateText()
        super().resizeEvent(event)

    def eventFilter(self, object, event):

        if object == self.lineEdit():
            if event.type() == QEventType.KeyPress and event.key() in _OPEN_KEYS \
                    and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
                self.showPopup()  # as a click would; then the arrow keys move and Return or Space ticks
                return True
            if event.type() == QEventType.MouseButtonRelease:
                if self.closeOnLineEditClick:
                    self.hidePopup()
                else:
                    self.showPopup()
                return True
            return False

        if object == self.view().viewport():
            if event.type() == QEventType.MouseButtonRelease:
                self.toggle_item(self.view().indexAt(event.pos()).row())
                return True
        return False

    def showPopup(self):
        super().showPopup()
        # Qt's own handling of Return in the list closes it, and would come before a filter installed on the
        # list, so while the list is open the keys are caught earlier, at the application
        QApplication.instance().installEventFilter(self._popup_keys)
        # When the popup is displayed, a click on the lineedit should close it
        self.closeOnLineEditClick = True

    def hidePopup(self):
        QApplication.instance().removeEventFilter(self._popup_keys)
        super().hidePopup()
        # Used to prevent immediate reopening when clicking on the lineEdit
        self.startTimer(100)
        # Refresh the display text when closing
        self.updateText()

    def timerEvent(self, event):
        # After timeout, kill timer, and reenable click on line edit
        self.killTimer(event.timerId())
        self.closeOnLineEditClick = False

    def updateText(self):
        texts = []
        for i in range(self.model().rowCount()):
            if self.model().item(i).checkState() == CheckState.Checked:
                texts.append(self.model().item(i).text())
        text = ", ".join(texts)

        # Compute elided text (with "...")
        metrics = QFontMetrics(self.lineEdit().font())
        elidedText = metrics.elidedText(text, TextElideMode.ElideRight, self.lineEdit().width() - 2 * self.padding)
        if not text and self.null_text is not None:
            elidedText = self.null_text
        self.lineEdit().setText(elidedText)

    def addItem(self, text, data=None):
        item = QStandardItem()
        item.setText(text)
        if data is None:
            item.setData(text)
        else:
            item.setData(data)
        item.setFlags(ItemFlag.ItemIsEnabled | ItemFlag.ItemIsUserCheckable)
        item.setData(CheckState.Unchecked, ItemDataRole.CheckStateRole)
        self.model().appendRow(item)

    def addItems(self, texts, datalist=None):
        for i, text in enumerate(texts):
            try:
                data = datalist[i]
            except (TypeError, IndexError):
                data = None
            self.addItem(text, data)

    def currentData(self):
        # Return the list of selected items data
        res = []
        for i in range(self.model().rowCount()):
            if self.model().item(i).checkState() == CheckState.Checked:
                res.append(self.model().item(i).data())
        return res
