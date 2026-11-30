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
        assert 'current structure' in names
