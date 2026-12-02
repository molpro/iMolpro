import copy
from typing import Callable, Optional, Dict, List, Any
from functools import partial

from pymolpro.elements import mixed_core_correlation_assert

try:
    from PySide6.QtWidgets import QComboBox, QWidget, QLabel, QInputDialog, QGridLayout, QPushButton
except ImportError:
    try:
        from PyQt6.QtWidgets import QComboBox, QWidget, QLabel, QInputDialog, QGridLayout, QPushButton
    except ImportError:
        from PyQt5.QtWidgets import QComboBox, QWidget, QLabel, QInputDialog, QGridLayout, QPushButton


class BasisSelector(QWidget):
    """
    Widget for selecting basis sets.
    """
    new_elementRange = '- new element or range -'
    delete_elementRange = '- delete element or range -'

    def __init__(self, changed_action: Callable[[Dict[str, Any]], None], null_prompt: str):
        super().__init__()
        self.changed_action = changed_action
        self.null_prompt = null_prompt
        layout = QGridLayout()
        self.setLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.current_spec: Dict[str, Any] = {}
        self.possible_basis_sets: List[str] = []
        self.mixed_core_correlation = False

    def reload(self, current_spec: Optional[Dict[str, Any]] = None, possible_basis_sets: Optional[List[str]] = None,
               mixed_core_correlation: Optional[bool] = None):
        if mixed_core_correlation is not None:
            self.mixed_core_correlation = mixed_core_correlation
        if possible_basis_sets is not None:
            self.possible_basis_sets = possible_basis_sets
        if current_spec is not None:
            self.current_spec = copy.deepcopy(current_spec)

        # Remove all widgets from layout safely
        for i in reversed(range(self.layout().count())):
            item = self.layout().itemAt(i)
            widget = item.widget()
            if widget is not None:
                self.layout().removeWidget(widget)
                # Hide before reparenting: a visible widget that is reparented to
                # None becomes its own top-level window instead of disappearing.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        # Default selector
        self.layout().addWidget(QLabel('Default'), 0, 0)
        default_selector = QComboBox(self)
        default_selector.clear()
        select_ = self.current_spec.get('default', self.null_prompt)
        # Keep the current basis visible even if the filters (quality, core correlation) exclude it
        default_choices = list(self.possible_basis_sets)
        if select_ != self.null_prompt and select_ not in default_choices:
            default_choices.append(select_)
        default_selector.addItems([self.null_prompt] + default_choices)
        default_selector.setCurrentText(select_)
        default_selector.currentTextChanged.connect(partial(self.changed_code, default_selector, 'default'))
        self.layout().addWidget(default_selector, 0, 1)

        # Element selectors
        count = 1
        elements = self.current_spec.get('elements', {})
        for k, v in elements.items():
            self.layout().addWidget(QLabel(k), count, 0)
            code_selector = QComboBox(self)
            try:
                core_correlation_wanted = mixed_core_correlation_assert(k)
                core_correlation_not_wanted = mixed_core_correlation_assert(k, False)
            except ValueError:
                core_correlation_wanted = k.lower() == 'heavy'
                core_correlation_not_wanted = k.lower() != 'heavy'
            possible_basis_sets = [set for set in self.possible_basis_sets if
                                   not self.mixed_core_correlation or (core_correlation_wanted and ('CV' in set)) or (
                                           core_correlation_not_wanted and ('CV' not in set))]
            if v and v != self.null_prompt and v not in possible_basis_sets:
                possible_basis_sets.append(v)  # keep the current basis visible
            code_selector.addItems([self.null_prompt] + possible_basis_sets + [self.delete_elementRange])
            select_ = v if v in possible_basis_sets else self.null_prompt
            code_selector.setCurrentText(select_)
            code_selector.currentTextChanged.connect(partial(self.changed_code, code_selector, k))
            self.layout().addWidget(code_selector, count, 1)
            count += 1

        # Add new element/range button
        new_element_button = QPushButton('Element or range')
        self.layout().addWidget(new_element_button, count, 0, 1, 2)
        new_element_button.clicked.connect(self.new_element)

    def new_element(self):
        range_str, ok = QInputDialog.getText(self, 'New element range',
                                             'Give chemical symbol of element, or a range such as Li-Ne')
        if ok and range_str:
            if 'elements' not in self.current_spec:
                self.current_spec['elements'] = {}
            self.current_spec['elements'][range_str] = self.current_spec.get('default', self.null_prompt)
            self.reload()

    def changed_code(self, selector: QComboBox, code: str, selected_text: Optional[str] = None):
        if selected_text is None:
            selected_text = selector.currentText()
        if selected_text == self.delete_elementRange:
            if 'elements' in self.current_spec and code in self.current_spec['elements']:
                self.current_spec['elements'].pop(code)
                self.changed_action(self.current_spec)
                self.reload()
        else:
            if code == 'default':
                self.current_spec['default'] = selected_text
            else:
                if 'elements' not in self.current_spec:
                    self.current_spec['elements'] = {}
                self.current_spec['elements'][code] = selected_text
            self.changed_action(self.current_spec)
