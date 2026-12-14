import logging
import os

try:
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QMainWindow, QApplication, QTabWidget, QWidget, QLabel, QVBoxLayout, QTextEdit
    from PySide6.QtGui import QFont, QColor, QTextCursor, QTextFormat
except ImportError:
    try:
        from PyQt6.QtCore import QTimer, Qt
        from PyQt6.QtWidgets import QMainWindow, QApplication, QTabWidget, QWidget, QLabel, QVBoxLayout, QTextEdit
        from PyQt6.QtGui import QFont, QColor, QTextCursor, QTextFormat
    except ImportError:
        from PyQt5.QtCore import QTimer, Qt
        from PyQt5.QtWidgets import QMainWindow, QApplication, QTabWidget, QWidget, QLabel, QVBoxLayout, QTextEdit
        from PyQt5.QtGui import QFont, QColor, QTextCursor, QTextFormat

try:
    South = QTabWidget.TabPosition.South
except:
    South = QTabWidget.South

from .draggabletabwidget import DraggableTabWidget
from .job_state import first_error
from .project import milestone_jobstep_count, is_intermediate_optimisation_node, SLURM_OUTPUT_SUFFIX
from .utilities import ViewFile, atoms_from_xyz
from .vtk_molecule_widget import MoleculeDisplay, orbital_key

logger = logging.getLogger(__name__)


class ViewProjectOutput(ViewFile):
    def __init__(self, project, suffix='out', width=132, latency=100, filename_latency=500, point_size=8, instance=0):
        self.project = project
        self.suffix = suffix
        self.instance = instance
        self._error_shown = False  # whether the first error is highlighted
        minimum_point_size = point_size - 2
        # print('ViewProjectOutput',suffix,self.instance,self.project.filename(suffix,run=self.instance))
        self.character_width = width
        super().__init__(self.project.filename(suffix, run=self.instance), latency=latency, point_size=point_size)
        target_width = self.fontMetrics().size(0, ''.join(['M' for k in range(width)])).width()
        self.setFont(QFont(self.font().family(), minimum_point_size))
        minimum_width = self.fontMetrics().size(0, ''.join(['M' for k in range(width)])).width()
        super().setMinimumWidth(minimum_width)
        self.resize(target_width, 900)
        # self.resize(target_width, self.minimumHeight())
        self.refresh_output_file_timer = QTimer(self)
        self.refresh_output_file_timer.timeout.connect(self.refresh_output_file)
        self.refresh_output_file_timer.start(filename_latency)  # find a better way

    def refresh_output_file(self):
        try:
            latest_filename = self.project.filename(self.suffix, run=self.instance)
            if latest_filename != self.filename:
                self.reset(latest_filename)
        except:
            pass

    def refresh(self):
        modtime = self.modtime
        super().refresh()
        if self._error_shown and self.modtime != modtime:
            self._highlight_error()  # the text has been loaded again

    def show_first_error(self):
        r"""Scroll to the first error in the output, and highlight it.

        :return: True if there is an error, False if there is none, or None if the output has not been loaded yet."""
        if not self.toPlainText().strip():
            return None
        self._error_shown = self._highlight_error(scroll=True)
        return self._error_shown

    def _highlight_error(self, scroll=False) -> bool:
        found = first_error(self.toPlainText())
        if found is None:
            self.setExtraSelections([])
            return False
        first, last = found
        cursor = QTextCursor(self.document().findBlockByNumber(first))
        cursor.movePosition(QTextCursor.StartOfBlock)
        end = QTextCursor(self.document().findBlockByNumber(last))
        end.movePosition(QTextCursor.EndOfBlock)
        cursor.setPosition(end.position(), QTextCursor.KeepAnchor)
        selection = QTextEdit.ExtraSelection()
        selection.cursor = cursor
        selection.format.setBackground(QColor(220, 60, 50, 90))  # translucent, so the text can be read in either theme
        selection.format.setProperty(QTextFormat.FullWidthSelection, True)
        self.setExtraSelections([selection])
        if scroll:
            at_start = QTextCursor(self.document().findBlockByNumber(first))
            self.setTextCursor(at_start)
            self.centerCursor()
        return True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        contingency = 4
        for size in range(100, 1, -1):
            self.setFont(QFont(self.font().family(), size))
            f_metrics = self.fontMetrics()
            if f_metrics.size(0,
                              ''.join(['M' for k in range(
                                  self.character_width)])).width() + contingency < self.size().width():
                break


def _orbital_set_identity(orbitals, metadata):
    r"""What two orbital sets must share for one to stand in for the other: method, type and
    state, and the geometry of the molecule they belong to."""
    try:
        geometry = tuple(tuple(round(x, 5) for x in atom['xyz']) for atom in orbitals[0].atoms)
    except Exception:
        geometry = None
    orbital_type = metadata.get('type')
    # A localisation step labels its own (occupied only) orbitals with its own method, eg. IBBA, but a later
    # put,xml labels the same orbitals, with the virtual ones, with the method of the underlying wavefunction
    method = None if str(orbital_type).upper().startswith('LOCAL') else metadata.get('method')
    return method, orbital_type, metadata.get('stateID'), geometry


def _orbital_signatures(orbitals) -> frozenset:
    return frozenset((orbital_key(orbital), round(getattr(orbital, 'energy', 0.0), 6),
                      round(getattr(orbital, 'occupation', 0.0), 6)) for orbital in orbitals)


def drop_contained_orbital_sets(sets: list) -> list:
    r"""
    `sets` (each a list starting with [orbitals, metadata, ...]) without those whose orbitals are
    all contained in another set of the same method, type, state and geometry.

    Molpro can write the same orbitals more than once, eg. the occupied orbitals of an SCF
    jobstep and, from a later ``put,xml``, the same orbitals together with the virtual ones. Only
    the most complete copy is kept (of identical copies, the first), in its original place.
    """
    described = [(_orbital_set_identity(s[0], s[1]), _orbital_signatures(s[0])) for s in sets]

    def contained(i):
        identity, signatures = described[i]
        return any(j != i and other_identity == identity and signatures <= other_signatures
                   and (len(signatures) < len(other_signatures) or j < i)
                   for j, (other_identity, other_signatures) in enumerate(described))

    return [s for i, s in enumerate(sets) if not contained(i)]


class LazyOrbitalTab(QWidget):
    r"""Tab page standing in for an orbital-set MoleculeDisplay.

    Building a MoleculeDisplay for orbitals starts an (async, see
    vtk_molecule_widget._CubeWorker) orbital cube computation and sets up a
    whole VTK render window/interactor -- real cost that's wasted if the user
    never looks at that particular orbital set. A project's output can contain
    several orbital sets (canonical, natural, state-specific, ...), all
    discovered and added as tabs together in OutputTabWidget.refresh() as soon
    as they appear in the XML, so paying that cost eagerly for all of them
    means paying it for tabs that may never be selected. This placeholder
    defers building the real MoleculeDisplay until Qt actually shows this tab
    page, ie. the user selects it.
    """

    def __init__(self, orbitals, parent, metadata):
        super().__init__()
        self._orbitals = orbitals
        self._owner = parent
        self._metadata = metadata
        self.molecule_display = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel('Loading orbitals …', alignment=Qt.AlignCenter))

    def ensure_built(self):
        if self.molecule_display is not None:
            return
        layout = self.layout()
        while (item := layout.takeAt(0)) is not None:
            if item.widget():
                item.widget().deleteLater()
        self.molecule_display = MoleculeDisplay(self._orbitals, self._owner, metadata=self._metadata)
        layout.addWidget(self.molecule_display)

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_built()


def force_render_vtk_widget(widget):
    if isinstance(widget, LazyOrbitalTab):
        widget.ensure_built()
        widget = widget.molecule_display
    if isinstance(widget, MoleculeDisplay):
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QMainWindow):
                w.resize(w.width() + 1, w.height())
                w.repaint()
                w.resize(w.width() - 1, w.height())


class MyTabWidget(DraggableTabWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_names = set()
        self.currentChanged.connect(lambda: force_render_vtk_widget(self.currentWidget()))
        self.setTabBarAutoHide(True)
        self.setDocumentMode(True)
        self.setTabPosition(South)

    def addTab(self, widget, QWidget=None, *args, **kwargs):
        super().addTab(widget, QWidget, *args, **kwargs)
        if type(QWidget) is str:
            self.tab_names.add(QWidget)

    def indexOfTab(self, tab_name):
        for i in range(self.count()):
            if self.tabText(i) == tab_name:
                return i
        return -1

    def clear(self):
        self.tab_names.clear()
        super().clear()

    def __len__(self):
        return self.count()


class OutputTabWidget(MyTabWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.run_directory = None
        self._focus_pending = True  # whether to choose a tab to show
        self._out_focused = False  # whether the output tab has been shown while waiting for the structure
        self._structure_source = None  # what the structure tab shows: 'output' or 'input'
        self._input_stale = False  # whether the input geometry differs from the one the output was computed from
        self._milestone_steps = 0  # optimisations etc in the output, see project.MILESTONE_COMMANDS
        self._error_pending = False  # whether to show the first error in the output, as soon as it can be found
        self.suffixes = {'inp', 'out', }
        self.refresh()

    def add_suffix(self, suffix):
        self.suffixes.add(suffix)
        self.refresh()
        self.setCurrentIndex(self.indexOfTab(self.label(suffix)))

    def del_suffix(self, suffix):
        self.suffixes.remove(suffix)

    def show_first_error(self):
        r"""Show the output text at the first error in it, taking the focus from the structure, as soon as the output
        can be read. If it contains no error, nothing changes."""
        self._error_pending = True
        self._try_show_error()

    def _try_show_error(self):
        index = self.indexOfTab(self.label('out'))
        if index == -1:
            return
        widget = self.widget(index)
        shown = widget.show_first_error() if hasattr(widget, 'show_first_error') else False
        if shown is None:
            return  # not loaded yet, try again at the next refresh
        self._error_pending = False
        if shown:
            self._focus_pending = False  # an error matters more than which structure to show
            self._out_focused = False
            self.setCurrentIndex(index)

    def refresh(self):
        # Keep the Runs menus in step with the project's run directories. (This is the only
        # periodic hook; the menus don't exist yet while this widget is first constructed.)
        run_directory_menus = getattr(self.parent, 'run_directory_menus', None)
        if run_directory_menus is not None:
            run_directory_menus.refresh()
        tab_names = [self.tabText(i) for i in range(self.count())]
        if self.run_directory != self.parent.project.run_directory:
            self.clear()
            self.run_directory = self.parent.project.run_directory
            self._xml_mtime = None
            self._last_initial_structure = None
            self._focus_pending = True  # see the end of this method
            self._focus_attempts = 0
            self._out_focused = False
            self._structure_source = None
            self._input_stale = False
            self._milestone_steps = 0
        # print('discover_tab_sources', run_directory)

        self.output_panes = {}
        for suffix in self.suffixes:
            if os.path.exists(filename := self.parent.project.filename(suffix, run=(
                    self.parent.project.run_directory))) and os.path.getsize(filename) > 0:
                label = self.label(suffix)
                # print('found',filename, label,os.path.getsize(filename) )
                if label not in tab_names:
                    self.addTab(ViewProjectOutput(self.parent.project, suffix, point_size=12 if suffix == 'inp' else 9,
                                                  width=80 if suffix == 'inp' else 132), label)

        # This method runs on a 1-second GUI-thread QTimer (see ProjectWindow.timer_output_tabs),
        # so re-parsing the whole XML file and re-enumerating every orbital set below (both
        # non-trivial for a large output) unconditionally on every tick was a periodic
        # ~1-second GUI-thread stall -- most noticeable as a stutter in the vibrational-mode
        # animation, since that's the one thing on screen fast enough to make a once-a-second
        # hitch obvious. Guard on the XML file's mtime (a cheap stat()) so that work only
        # actually happens when the file has changed since the last tick.
        xml_filename = self.parent.project.filename('xml', run=(self.parent.project.run_directory))
        xml_exists = os.path.exists(xml_filename) and os.path.getsize(xml_filename) > 0
        xml_mtime = os.path.getmtime(xml_filename) if xml_exists else None
        xml_changed = xml_mtime != getattr(self, '_xml_mtime', None)
        self._xml_mtime = xml_mtime

        if xml_exists and xml_changed:
            if self._focus_pending:
                self._milestone_steps = milestone_jobstep_count(xml_filename)
            try:
                # get input geometry maybe
                # get final geometry
                final_structure = self.parent.project.structure(True)
                initial_structure = self.parent.project.structure(instance=0)
            except Exception as e:
                # Runs on a 1-second GUI-thread QTimer whenever the xml output file's mtime
                # changes, so while a job is actively running (output written incrementally) a
                # parse failure here could otherwise repeat every tick -- log a given failure
                # once rather than spamming an identical traceback on every retry.
                error_key = (type(e), str(e))
                if error_key != getattr(self, '_last_structure_parse_error', None):
                    self._last_structure_parse_error = error_key
                    logger.exception('Failed to parse structure(s) from %s', xml_filename)
                if 'initial_structure' not in locals(): initial_structure = None
                if 'final_structure' not in locals(): final_structure = None
            else:
                self._last_structure_parse_error = None
            # print('initial structure',initial_structure)
            # print('final structure',final_structure)
            if initial_structure is not None:
                # Remembered across ticks: the input-structure tab below needs it on the ticks when the
                # xml file has not changed, or could not be read, and so initial_structure is not set.
                self._last_initial_structure = initial_structure
            final_structure_tab_label = self.STRUCTURE_TAB
            initial_structure_tab_label = 'initial structure'
            if final_structure is not None and (not hasattr(self,
                                                            'final_structure') or self.final_structure != final_structure or final_structure_tab_label not in tab_names
                                                or (self._structure_source != 'output' and not self._input_stale)):
                existing = self.widget(self.indexOfTab(final_structure_tab_label)) \
                    if final_structure_tab_label in tab_names else None
                self.final_structure = final_structure
                # A running optimisation grows its trajectory: extend the display in place, rather than
                # replacing it, so that the user's selected step, playback and view are kept.
                if not (self._structure_source == 'output' and isinstance(existing, MoleculeDisplay)
                        and existing.update_trajectory(final_structure)):
                    if not self._input_stale:
                        self._set_structure_tab(MoleculeDisplay(final_structure, self.parent), 'output')
            # Whether a final-structure tab exists *right now* -- not final_structure is None
            # (only this tick's read, which stays None on this run_directory once a final
            # structure has been read successfully in the past, so wrongly permits an
            # initial-structure tab alongside a final-structure tab added on an earlier tick;
            # nor the stale pre-tick tab_names snapshot (only reflects tabs added before this
            # tick, so wrongly permits both tabs on the very tick the final-structure tab is
            # first added above).
            final_structure_tab_present = self.indexOfTab(final_structure_tab_label) != -1
            if initial_structure is not None and not final_structure_tab_present and initial_structure != final_structure and (
                    not hasattr(self,
                                'initial_structure') or self.initial_structure != initial_structure or initial_structure_tab_label not in tab_names):
                self.initial_structure = initial_structure
                if initial_structure_tab_label in tab_names:
                    self.removeTab(self.indexOfTab(initial_structure_tab_label))
                # print('new tab','initial structure', initial_structure_tab_label)
                self.addTab(MoleculeDisplay(initial_structure, self.parent), initial_structure_tab_label)

        # get input geometry from the input (non-blocking: this refresh() runs on a 1-second
        # GUI-thread QTimer, so we must never invoke Molpro synchronously here)
        input_xyz = self.parent.initial_xyz_async()
        if input_xyz:
            try:
                atoms = atoms_from_xyz(input_xyz)
                # Whether the input geometry is the one the output was computed from, and so already shown
                # by the structure tab. This must not depend on whether the xml file happened to change on
                # this tick: the tab would otherwise change on those ticks and back on the others,
                # flickering while a job runs.
                last_initial_structure = getattr(self, '_last_initial_structure', None)
                test = last_initial_structure is not None and atoms is not None
                if test:
                    for i, atom in enumerate(atoms):
                        test = test and all(
                            [abs(last_initial_structure.atoms[i]['xyz'][k] - atom['xyz'][k]) < 1e-7 for k in range(3)])
                self._input_stale = not test
                if test:
                    if self._structure_source == 'input':
                        # Go back to showing the output's structure, which is read again on the next tick
                        self._xml_mtime = None
                        self._structure_source = None
                else:
                    if self._structure_source != 'input' or getattr(self, 'input_atoms', None) != atoms \
                            or self.indexOfTab(self.STRUCTURE_TAB) == -1:
                        self.input_atoms = atoms
                        # A newly adopted structure is what the user will want to look at, except that
                        # an existing project that has just been opened chooses its own tab
                        focus = not (self._focus_pending and self.indexOfTab(self.label('out')) != -1)
                        self._set_structure_tab(MoleculeDisplay(atoms, self.parent, metadata={'label': 'Input geometry'}),
                                                'input', focus=focus)
            except:
                # raise Exception('Could not read input xyz file')
                pass

        if xml_exists and xml_changed:
            labels = {}
            # Collect the orbital sets first: for UHF the alpha and beta orbitals arrive as two
            # separate <orbitals> nodes, which are shown together in a single tab.
            sets = []  # [orbitals, metadata, (instance, spin, method, stateID) while awaiting a partner, else None]

            def collect(instance):
                for index in range(10000):  # get orbital sets of this molecule node
                    try:
                        # every orbital, including virtual and weakly occupied ones
                        orbitals = self.parent.project.orbitals(instance, orbital_instance=index,
                                                                minocc=float('-inf'))
                    except (IndexError, AttributeError):
                        break
                    if not orbitals:
                        continue
                    orbitals_node = orbitals[0].node.getparent()
                    if is_intermediate_optimisation_node(orbitals_node):
                        continue  # not of interest: only the result of the optimisation is shown
                    metadata = dict(orbitals_node.attrib)
                    spin = metadata.get('spin', '').lower()
                    if spin in ('alpha', 'beta'):
                        key = (instance, spin, metadata.get('method'), metadata.get('stateID'))
                        partner = next((s for s in sets if s[2] is not None and s[2][0] == instance
                                        and s[2][1] != spin and s[2][2:] == key[2:]), None)
                        if partner is not None:
                            # beta first, so that the alpha orbitals are the default (last) selection
                            partner[0] = orbitals + partner[0] if spin == 'beta' else partner[0] + orbitals
                            partner[1]['type'] = 'ALPHA+BETA'
                            partner[1].pop('spin', None)
                            partner[2] = None
                            continue
                        sets.append([orbitals, metadata, key])
                    else:
                        sets.append([orbitals, metadata, None])

            try:
                for instance in range(len(self.parent.project.xpath('//*/molecule'))):
                    collect(instance)
            except Exception as e:
                if not isinstance(e, (IndexError, AttributeError)):
                    print('Orbitals except', str(e) + ' ' + str(type(e)))
            sets = drop_contained_orbital_sets(sets)
            # spin-resolved (UHF) orbitals first, so they are what is shown by default
            sets.sort(key=lambda s: s[1].get('type') not in ('ALPHA', 'BETA', 'ALPHA+BETA'))
            for orbitals, metadata, _ in sets:
                label = metadata['method'] + '/' + metadata['type'] + ' orbitals'
                if label in labels:
                    labels[label] += 1
                    label = label + ': ' + str(labels[label])
                else:
                    labels[label] = 1
                if label not in tab_names:
                    self.addTab(LazyOrbitalTab(orbitals, self, metadata=metadata), label)

        if self._focus_pending:
            self._choose_focus()
        if self._error_pending:
            self._try_show_error()

    #: The tab showing the molecular structure: the input geometry or, once there is output, the result
    STRUCTURE_TAB = 'structure'

    def _set_structure_tab(self, widget, source, focus=False):
        r"""Put widget in the structure tab, in the place of the old one, which keeps the user's attention
        if it had it, or if focus is True."""
        old_index = self.indexOfTab(self.STRUCTURE_TAB)
        was_current = old_index != -1 and self.currentIndex() == old_index
        if old_index != -1:
            self.removeTab(old_index)
        self.addTab(widget, self.STRUCTURE_TAB)
        self._structure_source = source
        index = self.count() - 1
        if old_index != -1:
            self.tabBar().moveTab(index, old_index)
            index = old_index
        if focus or was_current:
            self.setCurrentIndex(index)

    # How many refresh() calls to wait for the structure tab to appear, before giving up on it
    FOCUS_STRUCTURE_PATIENCE = 5

    def _choose_focus(self):
        r"""Choose which tab to show, once for each run directory so as not to override what the user
        chooses afterwards. After a geometry optimisation or Hessian evaluation (or while one is
        running, as soon as it starts) that is the structure; otherwise it is the output text,
        once the job has finished (or straight away, for an existing project)."""
        running = getattr(self.parent.project, 'status', None) in ('running', 'waiting')
        out_index = self.indexOfTab(self.label('out'))
        structure_index = self.indexOfTab(self.STRUCTURE_TAB)
        wants_structure = self._milestone_steps > 0
        if wants_structure and structure_index != -1:
            self._finish_focus(structure_index)
            return
        if out_index == -1:
            return  # nothing to show yet
        # The structure has nothing to show (yet), so show the output text, but only once so as not to
        # override what the user chooses afterwards. The structure keeps priority: while the job is
        # running, or while the structure is expected, stay pending so that it takes over when it appears.
        if not self._out_focused:
            self._out_focused = True
            self.setCurrentIndex(out_index)
        if wants_structure:
            self._focus_attempts += 1
            if self._focus_attempts <= self.FOCUS_STRUCTURE_PATIENCE or running:
                return
        elif running:
            return
        self._finish_focus(out_index)

    def _finish_focus(self, index):
        shown = self._out_focused and index == self.indexOfTab(self.label('out'))
        self._focus_attempts = 0
        self._focus_pending = False
        self._out_focused = False
        if not shown:  # don't override a choice made since the output was shown
            self.setCurrentIndex(index)

    #: The tab label for each file suffix. The project is named in the status line, so the file's name is not needed.
    SUFFIX_LABELS = {'inp': 'input', 'out': 'output', 'xml': 'xml', 'log': 'log', 'stdout': 'stdout',
                     'stderr': 'stderr', SLURM_OUTPUT_SUFFIX: 'Slurm output'}

    def label(self, suffix: str) -> str:
        return self.SUFFIX_LABELS.get(suffix) or os.path.basename(
            self.parent.project.filename(suffix, run=(self.parent.project.run_directory)))
