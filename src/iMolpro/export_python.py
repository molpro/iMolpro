r"""
Export a Molpro input as a python script that creates an equivalent pymolpro.Project
"""
import json
import pathlib
import re

from pymolpro import molpro_input
from pymolpro.molpro_input import InputSpecification


def project_options(input_text: str, directory: str) -> dict | None:
    r"""
    The pymolpro.Project() keyword arguments that reproduce an input, with defaults removed.

    :param input_text: Molpro input
    :param directory: project directory, where any files referred to by the input are
    :return: None if the input can't be represented in that way, ie guided mode is not possible
    """
    try:
        specification = InputSpecification(input_text, directory=directory)
        if not len(specification) or not molpro_input.equivalent(input_text, specification):
            return None
        options = json.loads(json.dumps(dict(specification.without_defaults)))
        for key in ['basis', 'geometry_basis']:
            if key in options and not options[key].get('elements', True):
                del options[key]['elements']
        # guard against the removal of defaults changing the meaning of the input
        regenerated = InputSpecification(specification=options, directory=directory)
        if not molpro_input.equivalent(input_text, regenerated):
            options = json.loads(json.dumps(dict(specification)))
        return options
    except Exception:
        return None


def _literal(value) -> str:
    r"""Python source for a value, keeping multi-line strings readable"""
    if (isinstance(value, str) and '\n' in value and "'''" not in value and not value.endswith("'")
            and '\\' not in value and '\r' not in value):
        return "'''" + value + "'''"
    return repr(value)


def python_script(input_text: str, directory: str, name: str) -> str:
    r"""
    A python script that creates a new pymolpro.Project for an input.

    A geometry that is in an xyz file is written into the script. Any other file that the input needs is
    copied from its present location when the script is run.

    :param input_text: Molpro input
    :param directory: project directory, where any files referred to by the input are
    :param name: name of the project that the script creates
    """
    directory = pathlib.Path(directory)
    options = project_options(input_text, str(directory))
    if options is None:
        arguments = {'input': input_text}
        referenced = input_text
    else:
        arguments = options
        geometry = options.get('geometry', '').strip()
        if geometry.lower().endswith('.xyz') and (directory / geometry).is_file():
            arguments['geometry'] = (directory / geometry).read_text().rstrip()
        referenced = json.dumps(arguments)

    files = []
    for filename in re.findall(r'[\w.+/-]+\.(?:xyz|h5|inc|dat|basis)\b', referenced, flags=re.IGNORECASE):
        path = directory / filename
        if path.is_file() and str(path) not in files:
            files.append(str(path))
    if files:
        arguments['files'] = files

    bundle = name + '.molpro'
    return ('import pathlib\n\n'
            'import pymolpro\n\n'
            'if pathlib.Path(' + repr(bundle) + ').exists():\n'
            '    raise SystemExit(' + repr(bundle + ' already exists, so it has been left alone') + ')\n\n'
            'project = pymolpro.Project(\n'
            '    ' + repr(name) + ',\n'
            + ''.join('    ' + key + '=' + _literal(value) + ',\n' for key, value in arguments.items())
            + ')\n')
