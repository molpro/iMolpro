from PySide6.QtWidgets import QPlainTextEdit, QWidget
from pymolpro.molpro_input import InputSpecification

from iMolpro.guided_pane import GuidedPane


class _Parent(QWidget):
    """The little of a project window that the guided pane needs."""

    def __init__(self, text):
        super().__init__()
        self.project = None
        self.input_pane = QPlainTextEdit()
        self.initialised_from_input = False
        self.input_specification = InputSpecification(text)

    @staticmethod
    def initial_point_group():
        return 'C2v'

    @staticmethod
    def available_functionals():
        return ['pbe']

    @staticmethod
    def guided_possible():
        return False


def test_charge_spin_and_core_correlation_are_greyed_out_when_overridden(qtbot):
    parent = _Parent('geometry={o;h,o,1;h,o,1,h,104}\nbasis=cc-pvdz\n{rhf}\n{ccsd}\n')
    qtbot.addWidget(parent)
    pane = GuidedPane(parent)
    qtbot.addWidget(pane)
    pane.refresh()
    assert pane.charge_line.isEnabled() and pane.spin_line.isEnabled()
    assert pane.guided_combo_core_correlation.isEnabled()

    parent.input_specification['states'] = [{'symmetry': 1}, {'symmetry': 3}]
    parent.input_specification['spaces'] = {'core': [1, 0, 0, 0]}
    pane.refresh()
    assert not pane.charge_line.isEnabled() and not pane.spin_line.isEnabled()
    assert not pane.guided_combo_core_correlation.isEnabled()
    assert pane.guided_combo_core_correlation.isVisibleTo(pane)  # still shown, but greyed out

    del parent.input_specification['states']
    del parent.input_specification['spaces']
    pane.refresh()
    assert pane.charge_line.isEnabled() and pane.spin_line.isEnabled()
    assert pane.guided_combo_core_correlation.isEnabled()
