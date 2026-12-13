import os
from types import SimpleNamespace

from PySide6.QtWidgets import QWidget

from iMolpro import output_tabs
from iMolpro.project import Structure


def _atoms(x):
    return [{'atomic_number': 1, 'charge': 1, 'xyz': (0.0, 0.0, 0.0)},
            {'atomic_number': 1, 'charge': 1, 'xyz': (x, 0.0, 0.0)}]


def test_input_structure_tab_stays_away_while_xml_output_is_rewritten(qtbot, tmp_path, monkeypatch):
    r"""When the input geometry is the one already shown as the initial structure, there is no
    separate 'input structure' tab. That must hold on every refresh -- including those when the xml
    output hasn't changed -- or the tab flickers in and out while a job is running."""

    class Display(QWidget):
        def __init__(self, *args, **kwargs):
            super().__init__()

    monkeypatch.setattr(output_tabs, 'MoleculeDisplay', Display)
    monkeypatch.setattr(output_tabs, 'milestone_jobstep_count', lambda filename: 0)

    xml = tmp_path / 'job.xml'
    xml.write_text('<molpro/>')
    xyz = tmp_path / 'input.xyz'
    xyz.write_text('2\n\nH 0 0 0\nH 0.5 0 0\n')
    initial = Structure(atoms=output_tabs.atoms_from_xyz(str(xyz)), vibrations=None)
    final = Structure(atoms=_atoms(3.0), vibrations=None)

    project = SimpleNamespace(
        run_directory=1, status='running', xpath=lambda path: [],
        filename=lambda suffix='', run=None: str(xml) if suffix == 'xml' else str(tmp_path / ('none.' + suffix)),
        structure=lambda require_frequencies=False, run=0, instance=-1: initial if instance == 0 else final)
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.project = project
    parent.initial_xyz_async = lambda: str(xyz)
    tabs = output_tabs.OutputTabWidget(parent)
    qtbot.addWidget(tabs)

    for tick in range(6):
        if tick % 2 == 0:  # the job writes to the xml file on alternate refreshes
            os.utime(xml, (1000 + tick, 1000 + tick))
        tabs.refresh()
        names = [tabs.tabText(i) for i in range(tabs.count())]
        assert 'input structure' not in names, f'tick {tick}: {names}'
        assert 'structure' in names


def test_new_input_structure_takes_the_structure_tab_and_focus(qtbot, tmp_path, monkeypatch):
    r"""A newly adopted structure is shown in the one 'structure' tab, which gets the focus, and gives
    way to the output's structure once the input matches the output again."""

    class Display(QWidget):
        def __init__(self, atoms, *args, **kwargs):
            super().__init__()
            self.atoms = atoms

    monkeypatch.setattr(output_tabs, 'MoleculeDisplay', Display)
    monkeypatch.setattr(output_tabs, 'milestone_jobstep_count', lambda filename: 0)

    xml = tmp_path / 'job.xml'
    xml.write_text('<molpro/>')
    out = tmp_path / 'job.out'
    out.write_text('output')
    xyz = tmp_path / 'input.xyz'
    xyz.write_text('2\n\nH 0 0 0\nH 0.5 0 0\n')
    initial = Structure(atoms=output_tabs.atoms_from_xyz(str(xyz)), vibrations=None)
    final = Structure(atoms=_atoms(3.0), vibrations=None)
    project = SimpleNamespace(
        run_directory=1, status='completed', xpath=lambda path: [],
        filename=lambda suffix='', run=None: str({'xml': xml, 'out': out}.get(suffix, tmp_path / ('none.' + suffix))),
        structure=lambda require_frequencies=False, run=0, instance=-1: initial if instance == 0 else final)
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.project = project
    parent.initial_xyz_async = lambda: str(xyz)
    tabs = output_tabs.OutputTabWidget(parent)
    qtbot.addWidget(tabs)
    tabs.refresh()
    tabs.setCurrentIndex(tabs.indexOfTab(tabs.label('out')))

    xyz.write_text('2\n\nH 0 0 0\nH 0.7 0 0\n')  # a new structure is adopted
    tabs.refresh()
    names = [tabs.tabText(i) for i in range(tabs.count())]
    assert names.count('structure') == 1 and 'input structure' not in names
    assert tabs.currentIndex() == tabs.indexOfTab('structure')
    assert tabs.widget(tabs.currentIndex()).atoms[1]['xyz'][0] != 3.0

    xyz.write_text('2\n\nH 0 0 0\nH 0.5 0 0\n')  # back to the computed one
    tabs.refresh()
    tabs.refresh()
    assert tabs.widget(tabs.indexOfTab('structure')).atoms is not None
    assert tabs._structure_source == 'output'
