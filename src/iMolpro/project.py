import glob
import logging
import os
from dataclasses import dataclass

import lxml
from pymolpro import Project as BaseProject

from .utilities import MOLPRO_XML_NAMESPACES, VibrationSetXML, atoms_from_atom_array_node, align_atoms

logger = logging.getLogger(__name__)

# Pseudo-suffix for filename(): the output file written by a Slurm batch job. Slurm's naming
# isn't known to sjef, so unlike the other suffixes it can't be looked up via the normal
# suffix->filename mapping and has to be found by globbing the run directory instead.
SLURM_OUTPUT_SUFFIX = 'slurm_out'


def sidecar_files(xml_file) -> list[str]:
    r"""
    Sidecar files referenced by a Molpro XML output file.

    Newer Molpro versions can write orbital coefficients to a binary sidecar file next to the
    XML instead of inline (``<orbitals sidecar="name.xml-sidecar">`` with a ``sidecar_offset``
    on each ``<orbital>``). The sidecar is looked up relative to the XML's directory, so it
    must be imported into a project together with the XML or the orbitals can't be read.

    :param xml_file: path to a Molpro XML output file
    :return: paths of the referenced sidecar files that exist next to it, in document order,
        without duplicates. Unreadable or non-XML input gives an empty list.
    """
    import pathlib
    from lxml import etree
    xml_path = pathlib.Path(xml_file)
    try:
        names = etree.parse(str(xml_path)).xpath("//*[local-name()='orbitals']/@sidecar")
    except (OSError, etree.Error):
        return []
    result = []
    for name in names:
        name = str(name)
        # Only plain file names: pymolpro resolves the attribute against the project's run
        # directory, so anything with a directory part couldn't be found there anyway.
        if not name or pathlib.Path(name).name != name:
            continue
        candidate = xml_path.parent / name
        if candidate.is_file() and str(candidate) not in result:
            result.append(str(candidate))
    return result


def with_sidecar_files(files: list[str]) -> list[str]:
    r"""
    `files` with the sidecar files of any Molpro XML output among them appended (see
    :func:`sidecar_files`), so that importing them into a project keeps the orbitals readable.
    The original files keep their order, in particular the first one, which names the project.
    """
    result = list(files)
    for file in files:
        if isinstance(file, (str, os.PathLike)) and str(file).endswith('.xml') and os.path.isfile(file):
            for sidecar in sidecar_files(file):
                if sidecar not in result:
                    result.append(sidecar)
    return result


@dataclass
class Structure:
    atoms: list[dict]
    vibrations: VibrationSetXML = None
    #: The geometries visited by the (last) geometry optimisation in the output, in order, or None
    #: if there wasn't one. Each is a dict with keys 'atoms' (superposed on the final geometry),
    #: 'energy', 'gradient' and 'convergence' (floats, or None where Molpro didn't report them).
    trajectory: list[dict] = None

    def __str__(self):
        return 'atoms: ' + str(self.atoms) + '\nvibrations: ' + str(self.vibrations)


#: Commands of the Molpro jobsteps for which the structure is the thing to look at
MILESTONE_COMMANDS = ('OPTG', 'FREQ', 'HESSIAN')


def milestone_jobstep_count(xml_filename) -> int:
    r"""
    How many jobsteps with a command in MILESTONE_COMMANDS (geometry optimisations, frequency and
    Hessian evaluations) a Molpro XML output file contains, including one that is still being
    written. The file itself may end part way through an element. Unreadable files count as zero.
    """
    count = 0
    try:
        for _, element in lxml.etree.iterparse(str(xml_filename), events=('start',),
                                               tag='{%s}jobstep' % MOLPRO_XML_NAMESPACES['molpro-output']):
            if element.get('command') in MILESTONE_COMMANDS:
                count += 1
    except (lxml.etree.XMLSyntaxError, OSError):
        pass  # the end of a file still being written: what came before has been counted
    return count


def is_intermediate_optimisation_node(node) -> bool:
    r"""
    Whether an element of a Molpro XML output (eg an <orbitals> node) was written by one of the
    intermediate steps of a geometry optimisation, as opposed to by the optimisation as a whole
    (whose result is a direct child of the OPTG jobstep) or by something outside it. Steps are
    jobsteps nested inside the OPTG jobstep.
    """
    jobsteps = [a for a in node.iterancestors() if lxml.etree.QName(a).localname == 'jobstep']
    return any(a.get('command') == 'OPTG' for a in jobsteps[1:])


def _float_or_none(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def optimization_trajectory(root) -> list[dict] | None:
    r"""
    The geometries visited by the last geometry optimisation (an ``OPTG`` jobstep) in a parsed
    Molpro XML output.

    The first geometry is the one in force when the optimisation started, followed by the
    geometry of each of its steps. A final step that merely repeats the previous geometry
    (Molpro re-evaluates the converged geometry) is dropped. Every geometry is rigidly superposed
    on the last one, so that a sequence of frames doesn't jump about when Molpro re-centres the
    molecule at each step.

    :param root: root element of the parsed XML
    :return: list of dicts with keys 'atoms', 'energy', 'gradient', 'convergence'; or None if
        there is no optimisation with at least two geometries.
    """
    ns = MOLPRO_XML_NAMESPACES
    optimisations = root.xpath("//molpro-output:jobstep[@command='OPTG']", namespaces=ns)
    if not optimisations:
        return None
    optimisation = optimisations[-1]

    # Walk the optimisation in document order. Each <opt> element, written after a gradient
    # evaluation, describes the most recent geometry before it. Which that is depends on how the
    # job is laid out: usually the first <opt> precedes every step, and describes the geometry the
    # optimisation started from (the last one in the output before it), but with eg procedures the
    # optimisation begins with a step at that very geometry, and the first <opt> follows it.
    frames = []
    current = None  # the frame the next <opt> describes
    start = optimisation.xpath('preceding::cml:atomArray[1]', namespaces=ns)
    if start:
        current = {'atoms': atoms_from_atom_array_node(start[0]), 'energy': None, 'gradient': None,
                   'convergence': None, 'listed': False}
    for child in optimisation:
        if not isinstance(child.tag, str):
            continue
        tag = lxml.etree.QName(child).localname
        if tag == 'jobstep':
            arrays = child.xpath('.//cml:atomArray', namespaces=ns)
            if not arrays:
                continue
            # The energy is not taken from this jobstep: when the optimisation is of a correlated method,
            # it is only the step's (Hartree-Fock) reference calculation, and the energy being optimised
            # comes from a following jobstep. The <opt> element after the step gives it.
            current = {'atoms': atoms_from_atom_array_node(arrays[0]), 'energy': None,
                       'gradient': None, 'convergence': None, 'listed': True}
            frames.append(current)
        elif tag == 'opt' and current is not None:
            if not current['listed']:  # the starting geometry, when no step is made at it
                frames.append(current)
                current['listed'] = True
            current['energy'] = _float_or_none(child.get('energy'))  # of the method being optimised
            current['gradient'] = _float_or_none(child.get('gradient'))
            current['convergence'] = _float_or_none(child.get('convergence'))
    # The converged geometry has no <opt>, as it is not differentiated; its energy is that of the
    # molecule that the optimisation ends with, which is again of the method being optimised.
    if frames and frames[-1]['energy'] is None:
        for child in optimisation.xpath('./molpro-output:molecule', namespaces=ns)[-1:]:
            energy = _float_or_none(child.get('energy'))
            # This final molecule may be a re-evaluation of a different state (eg the ground state, when an
            # excited state is optimised). The converged step moves the energy hardly more than the steps before
            # it did, so a value far from that of the step before is not the energy being optimised.
            energies = [f['energy'] for f in frames[:-1] if f['energy'] is not None]
            allowed = 1e-3
            if len(energies) > 1:
                allowed = max(allowed, 10 * abs(energies[-1] - energies[-2]))
            if energy is not None and (not energies or abs(energy - energies[-1]) < allowed):
                frames[-1]['energy'] = energy
    for frame in frames:
        del frame['listed']

    if not frames:
        return None
    n_atoms = len(frames[0]['atoms'])
    frames = [f for f in frames if len(f['atoms']) == n_atoms]
    reference = frames[-1]['atoms']
    for frame in frames:
        frame['atoms'] = align_atoms(frame['atoms'], reference)
    if len(frames) >= 2:
        previous, last = frames[-2], frames[-1]
        if all(abs(a['xyz'][k] - b['xyz'][k]) < 1e-4 for a, b in zip(previous['atoms'], last['atoms'])
               for k in range(3)):
            # keep the final geometry, with the energy and convergence data of the step it repeats. The
            # energy of the re-evaluation is not used, as it can be of a different state (eg the
            # ground state when an excited state is being optimised).
            last['gradient'], last['convergence'] = previous['gradient'], previous['convergence']
            if previous['energy'] is not None:
                last['energy'] = previous['energy']
            del frames[-2]
    return frames if len(frames) >= 2 else None


class Project(BaseProject):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def filename(self, suffix="", name="", run=0):
        if type(self.run_directory) != int:
            raise Exception('run_directory must be an integer ' + str(self.run_directory))
        # print('filename', suffix, 'name=',name, 'run=', run, 'self.run_directory=',self.run_directory)
        run = self.run_directory if run == 0 else run
        if suffix == SLURM_OUTPUT_SUFFIX and not name:
            return self._slurm_output_filename(run)
        filename = super().filename(suffix, name, run)
        # print('evaluated filename',filename)
        return filename

    def _slurm_output_filename(self, run) -> str:
        """
        Find the file written by a Slurm batch job's output redirection for the given run, if
        any. Its name is controlled by the user's own job-submission script, not by sjef or
        iMolpro, so the only thing that can be assumed about it is that it contains 'slurm'
        somewhere in the name (including the suffix). If the project's own name also contains
        'slurm', that alone isn't enough to tell a real Slurm output file apart from any other
        run-directory file that happens to start with the project name, so in that case require
        'slurm' to appear twice.
        """
        run_directory = os.path.dirname(super().filename('out', '', run))
        minimum_occurrences = 2 if 'slurm' in self.name else 1
        matches = [
            f for f in glob.glob(os.path.join(run_directory, '*slurm*'))
            if os.path.isfile(f) and os.path.basename(f).count('slurm') >= minimum_occurrences
        ]
        return max(matches, key=os.path.getmtime) if matches else ''

    @property
    def run_directory_names(self) -> list[str]:
        result = []
        dirs = self.property_get('run_directories')
        if dirs and 'run_directories' in dirs:
            result = [''] + dirs['run_directories'].strip().split(' ')
        return result

    def structure(self, require_frequencies=False, run=0, instance=-1) -> Structure:
        r'''
        Get a structure of the molecule from the output. If require_frequencies is True, the
        returned Structure's vibrations attribute is populated when the output has associated
        vibrational frequency data; otherwise (including when require_frequencies is True but no
        frequency data is present) a plain-geometry Structure with vibrations=None is returned.
        :param require_frequencies: If True, populate vibrational frequency data when available
        :param run: The run number for which the output will be analysed.
        :param instance: The instance number in the output of the geometry. If negative, count from the end.
        :return: The structure of the molecule
        '''
        namespaces_ = MOLPRO_XML_NAMESPACES
        # sjef's xml() closes the elements still open in an output that Molpro is part way
        # through writing, so a running job can be read like a finished one, and the structure
        # (eg the optimisation trajectory so far) is available while it runs. It gives a
        # placeholder '<root/>' when there is no output yet.
        xml = self.xml_run(self.run_directory if run == 0 else run)
        if not xml:
            return None
        try:
            root = lxml.etree.fromstring(xml)
        except lxml.etree.XMLSyntaxError:
            # Not repairable, eg the file has only just been created.
            return None
        if not root.xpath('//cml:atomArray', namespaces=namespaces_):
            return None

        vibrations = None
        if require_frequencies:
            try:
                # Reparses xml itself rather than accepting the already-parsed root above, but
                # since that parse just succeeded on this exact content, this one won't fail
                # with XMLSyntaxError -- only with a real "no frequency data here" reason (eg
                # IndexError, no <vibrations> element in a non-FREQ job's output), which the
                # broad except below is for.
                vibrations = VibrationSetXML(xml, instance=instance)
            except Exception:
                logger.debug('No vibrational frequency data available for %s (run=%s, instance=%s)',
                             self.filename('xml', run=run), run, instance, exc_info=True)
        trajectory = None
        if instance == -1:
            # The optimisation history belongs with the final structure only.
            try:
                trajectory = optimization_trajectory(root)
            except Exception:
                logger.debug('Could not extract optimisation trajectory from %s', self.filename('xml', run=run),
                             exc_info=True)
        if vibrations:
            return Structure(vibrations.atoms, vibrations, trajectory)
        else:
            coords = root.xpath('(//cml:atomArray)', namespaces=namespaces_)
            return Structure(atoms_from_atom_array_node(coords[instance]), trajectory=trajectory)


if __name__ == '__main__':
    p = Project(geometry='F;H,F,1.7', method='hf', job_type='OPT+FREQ')
    p = Project()
    p.write_input('geometry={F;H,F,1.7};df-hf;optg;freq;df-hf;df-mp2;optg;freq')
    p.run(wait=True)
    # print(p.out)
    # print(p.xml)
    # print(VibrationSetXML(p.xml))
    # print(VibrationSetXML(p.xml,instance=0))
    # print(VibrationSetXML(p.xml,instance=1))
    # print(VibrationSetXML(p.xml,instance=-1))
    # print(VibrationSetXML(p.xml,instance=-2))
    print(p.structure(True))
    # print(p.structure(True).vibrations)
    print(p.structure(True, instance=-1))
    print(p.structure(False))
    print(p.structure(False, instance=0))
