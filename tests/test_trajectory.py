import math

import lxml.etree
import pytest

from iMolpro.project import optimization_trajectory
from iMolpro.utilities import ANGSTROM_TO_BOHR, align_atoms, interpolate_atoms

NS = ('xmlns="http://www.molpro.net/schema/molpro-output" xmlns:cml="http://www.xml-cml.org/schema"')


def _atoms(z_oh, shift=0.0):
    return ('<cml:atomArray>'
            f'<cml:atom id="a1" elementType="O" x3="0.0" y3="0.0" z3="{shift}"/>'
            f'<cml:atom id="a2" elementType="H" x3="0.0" y3="0.0" z3="{z_oh + shift}"/>'
            '</cml:atomArray>')


def _optimisation_xml(bond_lengths, step_first=False, correlated=False, finished=True):
    r"""A cut-down Molpro output: a starting SCF, then an OPTG visiting bond_lengths, with a gradient
    norm of 10, 20, ... at each geometry, and the last one (the converged geometry) not having had its
    gradient evaluated. Each step is given a different rigid shift, as Molpro re-centres the molecule.
    The energy being optimised is -1.0, -1.1, ...

    Molpro lays an optimisation out in two ways: it either begins with the <opt> of the geometry it
    started from, and the SCF of each step follows its predecessor's <opt> (step_first=False); or it
    begins with a step at that geometry, which is followed by its <opt> (step_first=True).

    With correlated=True each step is a Hartree-Fock jobstep, which carries the geometry and has
    a different energy (-0.5, -0.6, ...), followed by a correlated jobstep with the energy being
    optimised but no geometry, as when a procedure is optimised. A finished optimisation ends with a
    molecule having the energy of the converged geometry."""
    def step(i):
        energy = -1.0 - 0.1 * i
        molecule = f'<cml:molecule>{_atoms(bond_lengths[i], shift=10.0 * i)}</cml:molecule>'
        if correlated:
            return (f'<jobstep command="DF-RHF-SCF">{molecule}<property name="Energy" method="RHF" '
                    f'value="{-0.5 - 0.1 * i}"/></jobstep><jobstep command="DF-MP2"><property name="total energy" '
                    f'method="DF-MP2" value="{energy}"/></jobstep>')
        return f'<jobstep command="HF-SCF">{molecule}<property name="Energy" value="{energy}"/></jobstep>'

    def opt(i):
        return f'<gradient/><opt energy="{-1.0 - 0.1 * i}" gradient="{10.0 * (i + 1)}" convergence="{i + 1}"/>'

    n = len(bond_lengths)
    start = f'<jobstep command="HF-SCF"><cml:molecule>{_atoms(bond_lengths[0])}</cml:molecule></jobstep>'
    if step_first:
        body = ''.join(step(i) + (opt(i) if i < n - 1 else '') for i in range(n))
    else:
        body = opt(0) + ''.join(step(i) + (opt(i) if i < n - 1 else '') for i in range(1, n))
    if finished:
        body += f'<molecule method="DF-MP2" energy="{-1.0 - 0.1 * (n - 1)}"/>'
    return lxml.etree.fromstring(
        f'<molpro {NS}><job>{start}<jobstep command="OPTG">{body}</jobstep></job></molpro>')


def test_trajectory_steps_and_energies():
    frames = optimization_trajectory(_optimisation_xml([2.0, 1.8, 1.5, 1.2]))
    assert len(frames) == 4
    assert [f['energy'] for f in frames] == pytest.approx([-1.0, -1.1, -1.2, -1.3])


def test_trajectory_frames_superposed_on_final():
    frames = optimization_trajectory(_optimisation_xml([2.0, 1.8, 1.5, 1.2]))
    for frame in frames:
        # whatever shift Molpro applied, every frame is centred on the same point
        centroid = [sum(a['xyz'][k] for a in frame['atoms']) / 2 for k in range(3)]
        assert centroid == pytest.approx([sum(a['xyz'][k] for a in frames[-1]['atoms']) / 2 for k in range(3)],
                                         abs=1e-9)
    bond = [math.dist(f['atoms'][0]['xyz'], f['atoms'][1]['xyz']) for f in frames]
    assert bond == pytest.approx([r * ANGSTROM_TO_BOHR for r in (2.0, 1.8, 1.5, 1.2)], rel=1e-9)


def test_trajectory_repeated_final_geometry_dropped():
    frames = optimization_trajectory(_optimisation_xml([2.0, 1.5, 1.2, 1.2]))
    assert len(frames) == 3


def test_no_optimisation_gives_none():
    root = lxml.etree.fromstring(
        f'<molpro {NS}><job><jobstep command="HF-SCF"><cml:molecule>{_atoms(1.0)}</cml:molecule></jobstep>'
        '</job></molpro>')
    assert optimization_trajectory(root) is None


def test_align_atoms_removes_rotation_and_translation():
    reference = [{'atomic_number': 8, 'xyz': [0.0, 0.0, 0.0]}, {'atomic_number': 1, 'xyz': [1.0, 0.0, 0.0]},
                 {'atomic_number': 1, 'xyz': [0.0, 1.5, 0.0]}]
    moved = [{'atomic_number': a['atomic_number'], 'xyz': [-a['xyz'][1] + 3.0, a['xyz'][0] - 2.0, a['xyz'][2] + 1.0]}
             for a in reference]
    aligned = align_atoms(moved, reference)
    for a, b in zip(aligned, reference):
        assert a['xyz'] == pytest.approx(b['xyz'], abs=1e-9)


def test_interpolate_atoms():
    a = [{'atomic_number': 1, 'xyz': [0.0, 0.0, 0.0]}]
    b = [{'atomic_number': 1, 'xyz': [2.0, 4.0, 6.0]}]
    assert interpolate_atoms(a, b, 0.25)[0]['xyz'] == pytest.approx([0.5, 1.0, 1.5])


def test_optimisation_graph_selection(qtbot):
    from PySide6.QtCore import QPointF, Qt, QEvent
    from PySide6.QtGui import QMouseEvent, QPointingDevice
    from iMolpro.optimisation_graph import OptimisationGraph
    graph = OptimisationGraph([-1.0, -1.5, -1.7, -1.7], [1.0, 0.1, 0.01, None], [2.0, 0.3, None, 1e-3])
    qtbot.addWidget(graph)
    graph.resize(400, 200)
    selected = []
    graph.stepSelected.connect(selected.append)
    assert graph.step == 3
    graph.set_step(1)  # programmatic: highlighted, but not announced
    assert graph.step == 1 and selected == []
    rect = graph._plot_rect()
    for target in (0, 2):
        event = QMouseEvent(QEvent.MouseButtonPress, QPointF(graph._x(rect, target) + 2, 50), QPointF(),
                            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier, QPointingDevice.primaryPointingDevice())
        graph.mousePressEvent(event)
    assert selected == [0, 2]
    graph.grab()  # paints, including a missing gradient and a single-valued series


def test_optimisation_graph_degenerate_data(qtbot):
    from iMolpro.optimisation_graph import OptimisationGraph
    for energies, gradients in (([None, None], [None, None]), ([-1.0, -1.0], [0.0, -1.0])):
        graph = OptimisationGraph(energies, gradients)
        qtbot.addWidget(graph)
        graph.grab()


MILESTONE_XML = ('<molpro xmlns="http://www.molpro.net/schema/molpro-output"><job>'
                 '<jobstep command="HF-SCF"/>'
                 '<jobstep command="OPTG"><jobstep command="HF-SCF"><molecule><orbitals id="step"/></molecule></jobstep>'
                 '<molecule><orbitals id="result"/></molecule></jobstep>'
                 '<jobstep command="FREQ"><vibrations/></jobstep>'
                 '<jobstep command="HESSIAN"><jobstep command="HF-SCF"/></jobstep>'
                 '</job></molpro>')


def test_milestone_jobstep_count_of_truncated_output(tmp_path):
    from iMolpro.project import milestone_jobstep_count
    f = tmp_path / 'job.xml'
    f.write_text(MILESTONE_XML)
    assert milestone_jobstep_count(f) == 3
    # Cut off part way through the optimisation: it has started, so counts; the later steps don't exist yet
    f.write_text(MILESTONE_XML[:MILESTONE_XML.index('<molecule><orbitals id="result"')])
    assert milestone_jobstep_count(f) == 1
    # Before the optimisation starts there is nothing to count
    f.write_text(MILESTONE_XML[:MILESTONE_XML.index('<jobstep command="OPTG"')])
    assert milestone_jobstep_count(f) == 0
    assert milestone_jobstep_count(tmp_path / 'missing.xml') == 0


def test_intermediate_optimisation_nodes():
    from iMolpro.project import is_intermediate_optimisation_node
    root = lxml.etree.fromstring(MILESTONE_XML)
    nodes = {n.get('id'): n for n in root.iter('{http://www.molpro.net/schema/molpro-output}orbitals')}
    assert is_intermediate_optimisation_node(nodes['step'])
    assert not is_intermediate_optimisation_node(nodes['result'])


@pytest.mark.parametrize('correlated', [False, True])
@pytest.mark.parametrize('step_first', [False, True])
def test_trajectory_pairs_each_geometry_with_its_own_gradient(step_first, correlated):
    frames = optimization_trajectory(_optimisation_xml([2.0, 1.8, 1.5, 1.2, 1.1], step_first, correlated))
    assert len(frames) == 5  # the starting geometry is not counted twice
    assert [f['energy'] for f in frames] == pytest.approx([-1.0, -1.1, -1.2, -1.3, -1.4])
    # only the converged geometry has no gradient
    assert [f['gradient'] for f in frames] == [10.0, 20.0, 30.0, 40.0, None]
    assert [f['convergence'] for f in frames] == [1.0, 2.0, 3.0, 4.0, None]
    bond = [math.dist(f['atoms'][0]['xyz'], f['atoms'][1]['xyz']) / ANGSTROM_TO_BOHR for f in frames]
    assert bond == pytest.approx([2.0, 1.8, 1.5, 1.2, 1.1])


@pytest.mark.parametrize('step_first', [False, True])
def test_trajectory_energy_is_of_the_optimised_method(step_first):
    r"""When a correlated method is optimised, each step has a Hartree-Fock reference jobstep with the
    geometry; the energies shown must be those of the method being optimised, not the reference ones."""
    frames = optimization_trajectory(_optimisation_xml([2.0, 1.8, 1.5, 1.2], step_first, correlated=True))
    assert [f['energy'] for f in frames] == pytest.approx([-1.0, -1.1, -1.2, -1.3])


def test_trajectory_energy_of_unfinished_optimisation():
    # while a step is still being computed there is as yet no <opt> for it, and nothing says what its
    # energy is at the level being optimised, so it has none rather than the reference energy
    frames = optimization_trajectory(_optimisation_xml([2.0, 1.8, 1.5, 1.2], correlated=True, finished=False))
    assert [f['energy'] for f in frames[:-1]] == pytest.approx([-1.0, -1.1, -1.2])
    assert frames[-1]['energy'] is None
