from PySide6.QtCore import Qt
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


def test_tab_reaches_hamiltonian_and_quality_in_screen_order(qtbot):
    parent = _Parent('geometry={o;h,o,1;h,o,1,h,104}\nbasis=cc-pvdz\n{rhf}\n')
    qtbot.addWidget(parent)
    pane = GuidedPane(parent)
    qtbot.addWidget(pane)
    pane.show()
    chooser = pane.basis_and_hamiltonian_chooser
    order = []
    widget = pane.guided_combo_job_type
    for _ in range(60):
        order.append(widget)
        widget = widget.nextInFocusChain()
    assert order.index(pane.guided_combo_method) < order.index(chooser.combo_hamiltonian) \
           < order.index(chooser.guided_combo_basis_quality) < order.index(pane.guided_combo_wave_fct_symm)


def test_tab_reaches_density_fitting_checkbox_after_orientation(qtbot):
    from PySide6.QtWidgets import QVBoxLayout
    parent = _Parent('geometry={o;h,o,1;h,o,1,h,104}\nbasis=cc-pvdz\n{df-rhf}\n')
    qtbot.addWidget(parent)
    pane = GuidedPane(parent)
    QVBoxLayout(parent).addWidget(pane)
    pane.refresh()
    parent.show()
    reachable = []
    widget = pane.guided_combo_job_type
    for _ in range(100):
        if widget.isVisible() and widget.isEnabled() and widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
            reachable.append(widget)
        widget = widget.nextInFocusChain()
    assert pane.checkbox_df.isEnabled()
    assert reachable.index(pane.guided_combo_orientation) + 1 == reachable.index(pane.checkbox_df)
    assert reachable.index(pane.checkbox_df) < reachable.index(pane.step_options_combo)


def test_step_options_edit_tolerates_step_missing_from_registry(qtbot, monkeypatch):
    """TDDFT is not in the Molpro procedures registry, but its existing options must still be editable."""
    import iMolpro.guided_pane as guided_pane
    seen = {}

    class _Dialog:
        def __init__(self, existing, available, **kwargs):
            seen['existing'], seen['available'] = existing, available

        def exec(self):
            return None

    monkeypatch.setattr(guided_pane, 'OptionsDialog', _Dialog)
    monkeypatch.setattr(guided_pane.pymolpro, 'procedures_registry', lambda: {})
    parent = _Parent('geometry={o;h,o,1;h,o,1,h,104}\nbasis=cc-pvdz\n{rks,lda}\n{tddft,gradvec=1}\n')
    qtbot.addWidget(parent)
    pane = GuidedPane(parent)
    qtbot.addWidget(pane)
    pane.refresh()
    assert pane.step_options_combo.itemText(2) == 'TDDFT'
    pane.step_options_edit(1)
    assert seen == {'existing': {'gradvec': '1'}, 'available': {}}


def test_tddft_shows_the_kohn_sham_method(qtbot):
    """A tddft step is presented as the Kohn-Sham method that precedes it, and the step is kept."""
    parent = _Parent('geometry={o;h,o,1;h,o,1,h,104}\nbasis=cc-pvdz\n{rks,pbe}\n{tddft,gradvec=1}\n')
    qtbot.addWidget(parent)
    pane = GuidedPane(parent)
    qtbot.addWidget(pane)
    pane.refresh()
    assert pane.guided_combo_method.currentText() == 'RKS'
    assert parent.input_specification['method'] == ['rks,pbe', 'tddft,gradvec=1']  # showing RKS changes nothing
    assert pane.guided_combo_functional.isVisibleTo(pane)
    pane.refresh()
    assert pane.guided_combo_method.currentText() == 'RKS'
    assert parent.input_specification['method'] == ['rks,pbe', 'tddft,gradvec=1']
