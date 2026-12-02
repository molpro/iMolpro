from pymolpro import molpro_input
from pymolpro.molpro_input import InputSpecification

from iMolpro.guided_pane import GuidedPane


def test_virtual_orbitals_command_recognised():
    for line in ['put,xml,,noskipvirt', 'PUT, XML,, NOSKIPVIRT', 'put,xml,,noskipvirt;']:
        assert GuidedPane._is_virtual_orbitals_command(line)
    assert not GuidedPane._is_virtual_orbitals_command('put,xml')


def test_virtual_orbitals_command_round_trips_as_epilogue():
    # needs pymolpro >= 1.21.19, which keeps trailing commands after a single-point method
    text = 'geometry={he}\nbasis=cc-pvdz\nhf\n' + GuidedPane.VIRTUAL_ORBITALS_COMMAND + '\n'
    spec = InputSpecification(text)
    assert spec['epilogue'] == [GuidedPane.VIRTUAL_ORBITALS_COMMAND]
    assert molpro_input.equivalent(text, spec)
