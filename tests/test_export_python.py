import pathlib

import pytest

from iMolpro.export_python import project_options, python_script

XYZ = '2\nhydrogen\nH 0 0 0\nH 0 0 0.74\n'


def arguments(script):
    """The arguments that a script passes to pymolpro.Project()"""
    captured = {}

    class Pymolpro:
        @staticmethod
        def Project(name, **kwargs):
            captured.update(name=name, **kwargs)

    exec(script.replace('import pymolpro\n', ''), {'pymolpro': Pymolpro})
    return captured


def test_parsable_input_gives_options_without_defaults(tmp_path):
    (tmp_path / 'h2.xyz').write_text(XYZ)
    result = arguments(python_script('geometry=h2.xyz\nbasis=cc-pVTZ\nhf\nccsd', str(tmp_path), 'new'))
    assert result['name'] == 'new'
    assert result['geometry'] == XYZ.rstrip()
    assert result['basis'] == {'default': 'cc-pVTZ'}
    assert 'input' not in result and 'files' not in result
    assert result['hamiltonian'] == 'AE'  # not the default, which is pseudopotential
    assert not {'charge', 'job_type', 'density_fitting'} & set(result)


def test_unparsable_input_is_injected_verbatim(tmp_path):
    (tmp_path / 'h2.xyz').write_text(XYZ)
    text = 'geometry=h2.xyz\ndo i=1,2\n  hf\nenddo\n'
    assert project_options(text, str(tmp_path)) is None
    result = arguments(python_script(text, str(tmp_path), 'new'))
    assert result == {'name': 'new', 'input': text, 'files': [str(tmp_path / 'h2.xyz')]}


@pytest.mark.parametrize('text', ["a='x'''\ndo i=1,2\nenddo", 'do i=1,2 ! \\n\nenddo\n', "do i=1,2\nenddo\n!'"])
def test_awkward_input_survives_quoting(tmp_path, text):
    assert arguments(python_script(text, str(tmp_path), 'new'))['input'] == text


def test_script_stops_if_the_project_exists(tmp_path, monkeypatch):
    (tmp_path / 'mol.molpro').mkdir()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match='already exists'):
        arguments(python_script('hf\n', str(tmp_path), 'mol'))
