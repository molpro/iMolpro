import logging
import os

import pikepdf
from pikepdf import PdfImage
from PIL import Image as PILImage
import math
import numpy as np
from pymolpro import Orbital

from .project import Structure
from .theme import LIGHT_GREY_WINDOW, DARK_GREY_WINDOW, THEMES, theme_manager
from .settings import settings
from .utilities import ANGSTROM_TO_BOHR, displace_coordinate, interpolate_atoms
from .optimisation_graph import OptimisationGraph

logger = logging.getLogger(__name__)

try:
    from PySide6.QtGui import QColor, QPalette, QIcon, QPixmap, QPainter, QPen, QFontDatabase, QCursor
    from PySide6.QtWidgets import QFileDialog, QPushButton, QColorDialog, QWidget, QLabel, QGridLayout, QHBoxLayout, \
        QVBoxLayout, QSlider, QSizePolicy, QComboBox, QLayout, QCheckBox, QToolButton, QToolTip, \
        QListWidget, QListWidgetItem, QAbstractItemView, QStyledItemDelegate, QStyle, QApplication
    from PySide6.QtCore import Qt, QSize, QRect, QTimer, QElapsedTimer, QObject, QRunnable, QThreadPool, \
        Signal as pyqtSignal
except ImportError:
    try:
        from PyQt6.QtGui import QColor, QPalette, QIcon, QPixmap, QPainter, QPen, QFontDatabase, QCursor
        from PyQt6.QtWidgets import QFileDialog, QPushButton, QColorDialog, QWidget, QLabel, QGridLayout, QHBoxLayout, \
            QVBoxLayout, QSlider, QSizePolicy, QComboBox, QLayout, QCheckBox, QToolButton, QToolTip, \
            QListWidget, QListWidgetItem, QAbstractItemView, QStyledItemDelegate, QStyle, QApplication
        from PyQt6.QtCore import Qt, QSize, QRect, QTimer, QElapsedTimer, QObject, QRunnable, QThreadPool, pyqtSignal
    except ImportError:
        from PyQt5.QtGui import QColor, QPalette, QIcon, QPixmap, QPainter, QPen, QFontDatabase, QCursor
        from PyQt5.QtWidgets import QFileDialog, QPushButton, QColorDialog, QWidget, QLabel, QGridLayout, QHBoxLayout, \
            QVBoxLayout, QSlider, QSizePolicy, QComboBox, QLayout, QCheckBox, QToolButton, QToolTip, \
            QListWidget, QListWidgetItem, QAbstractItemView, QStyledItemDelegate, QStyle, QApplication
        from PyQt5.QtCore import Qt, QSize, QRect, QTimer, QElapsedTimer, QObject, QRunnable, QThreadPool, pyqtSignal

try:
    ColorRole = QPalette.ColorRole
except:
    ColorRole = QPalette

from pymolpro.cube_data import CubeData
from ase.data import colors, covalent_radii, chemical_symbols
from pymolpro.elements import periodic_table
from vtkmodules.vtkCommonColor import vtkNamedColors
from vtkmodules.vtkCommonCore import vtkStringArray, vtkIntArray, vtkPoints, vtkFloatArray, vtkMath, \
    vtkMinimalStandardRandomSequence
from vtkmodules.vtkCommonDataModel import vtkPolyData, vtkImageData
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkCommonTransforms import vtkTransform
from vtkmodules.vtkFiltersCore import vtkGlyph3D, vtkContourFilter
from vtkmodules.vtkRenderingCore import vtkActor
from .QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from .opengl_check import warn_if_opengl_unavailable

from enum import Enum

from vtkmodules.vtkFiltersSources import vtkSphereSource, vtkCylinderSource
from vtkmodules.vtkIOExportGL2PS import vtkGL2PSExporter
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkRenderingAnnotation import vtkCubeAxesActor
from vtkmodules.vtkRenderingCore import vtkRenderer, vtkLightKit, vtkActor2D, vtkActorCollection, vtkPolyDataMapper, \
    vtkColorTransferFunction, vtkTextProperty
from vtkmodules.vtkRenderingLabel import vtkPointSetToLabelHierarchy, vtkLabelPlacementMapper

# On VTK builds where they're compiled in (e.g. the official PyPI wheels),
# vtkContourFilter can be silently swapped at runtime for a Viskores
# (formerly VTK-m) accelerated implementation via VTK's object factory.
# That accelerated path logs an "INFO| Using flying edges" line to stderr
# every time CubeActor's vtkContourFilter runs, which is harmless but
# noisy. Explicitly disabling the override keeps vtkContourFilter on its
# ordinary (non-Viskores) code path, which doesn't emit that message.
# Older/minimal VTK builds don't ship this module at all, hence the guard.
try:
    from vtkmodules.vtkAcceleratorsVTKmFilters import vtkmFilterOverrides

    vtkmFilterOverrides.SetEnabled(False)
except ImportError:
    pass


class ColourScheme(Enum):
    dark = DARK_GREY_WINDOW.red(), DARK_GREY_WINDOW.green(), DARK_GREY_WINDOW.blue(),
    light = LIGHT_GREY_WINDOW.red(), LIGHT_GREY_WINDOW.green(), LIGHT_GREY_WINDOW.blue(),
    black = 0, 0, 0,
    white = 255, 255, 255,
    red = 255, 0, 0,
    green = 0, 255, 0,
    blue = 0, 0, 255,
    yellow = 255, 255, 0,
    cyan = 0, 255, 255,
    magenta = 255, 0, 255,
    orange = 255, 165, 0,
    purple = 128, 0, 128,
    brown = 165, 42, 42,


class StyledWidget(QWidget):
    def __init__(self, parent=None, background_colour: tuple | ColourScheme = ColourScheme.dark,
                 follow_theme: bool | None = None,
                 ):
        QWidget.__init__(self, parent)
        # True if this widget's background should track the app theme.
        # Defaults to auto-detecting from background_colour when not given
        # explicitly: True only if it's a ColourScheme member whose name is
        # itself a theme name (ColourScheme.dark/.light, as opposed to e.g.
        # ColourScheme.black). Callers that derive a plain RGB tuple from
        # some other theme-linked source (e.g. a snapshot of the parent's
        # current palette colour) should instead pass follow_theme
        # explicitly, since the tuple alone can't be told apart from a
        # deliberately-chosen fixed colour that just happens to match.
        if follow_theme is None:
            follow_theme = isinstance(background_colour, ColourScheme) and background_colour.name in THEMES
        self.follow_theme = follow_theme
        colour = background_colour.value if isinstance(background_colour, ColourScheme) else background_colour
        self._apply_background_colour(colour)
        theme_manager.themeChanged.connect(self._on_theme_changed)

    def _apply_background_colour(self, colour):
        self.background_colour = colour
        self.dark = sum(self.background_colour) / 3.0 < 128
        self.dark = (self.background_colour[0] * 0.299 + self.background_colour[1] * 0.587 + self.background_colour[
            2] * 0.114) / 255.0 < 0.5
        palette = QPalette()
        palette.setColor(ColorRole.Window, QColor(*self.background_colour))
        self.setAutoFillBackground(True)
        self.setPalette(palette)
        if self.dark:
            self.setStyleSheet("* { color: rgb(255,255,255); font-size: 10px }\n")
        else:
            self.setStyleSheet("* { color: rgb(0,0,0); font-size: 10px }\n")

    def _on_theme_changed(self, theme_name):
        if self.follow_theme and theme_name in THEMES:
            self._apply_background_colour(ColourScheme[theme_name].value)


class FixedLabel(QLabel):
    def __init__(self, text, parent=None):
        QLabel.__init__(self, text, parent)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class ItemLayout(QGridLayout):
    def __init__(self, parent=None):
        QGridLayout.__init__(self, parent)
        self.setContentsMargins(0, 0, 0, 0)
        # self.setSpacing(0)
        self.row = 0

    def add(self, title, content):
        self.addWidget(FixedLabel((title + ':') if title else ''), self.row, 0)
        if isinstance(content, QWidget):
            self.addWidget(content, self.row, 1)
        elif isinstance(content, QLayout):
            self.addLayout(content, self.row, 1, )
        self.row += 1
        return self.row - 1

    def add_wide(self, title, content: QWidget):
        r"""A title on its own row, followed by `content` spanning both columns below it."""
        self.addWidget(FixedLabel(title + ':'), self.row, 0, 1, 2)
        self.addWidget(content, self.row + 1, 0, 1, 2)
        self.row += 2
        return self.row - 1


_USER_ROLE = getattr(Qt, 'ItemDataRole', Qt).UserRole


_PARTS_ROLE = _USER_ROLE + 1


class _OrbitalDelegate(QStyledItemDelegate):
    r"""Draws each line of an OrbitalList as three columns -- name, [occupation], (energy) -- in the
    ordinary font. Each column is right-justified, so the names and the decimal points line up
    as they would in a fixed-width font."""
    PADDING = 4

    def __init__(self, parent, parts: list):
        super().__init__(parent)
        metrics = parent.fontMetrics()
        self.gap = metrics.horizontalAdvance(' ')
        self.column_widths = [max((metrics.horizontalAdvance(row[i]) for row in parts), default=0) for i in range(3)]

    def text_width(self):
        return sum(self.column_widths) + self.gap * sum(1 for w in self.column_widths[1:] if w > 0)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setWidth(self.PADDING * 2 + option.decorationSize.width() + self.text_width())
        return size

    def paint(self, painter, option, index):
        opt = type(option)(option)
        self.initStyleOption(opt, index)
        opt.text = ''  # background, selection and icon only; the columns are drawn below
        widget = option.widget
        (widget.style() if widget is not None else QApplication.style()).drawControl(
            QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setPen(opt.palette.color(ColorRole.HighlightedText if selected else ColorRole.Text))
        right = option.rect.left() + self.PADDING + option.decorationSize.width() + self.PADDING
        for width, part in zip(self.column_widths, index.data(_PARTS_ROLE)):
            if width == 0:
                continue
            right += width
            column = QRect(right - width, option.rect.top(), width, option.rect.height())
            painter.drawText(column, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), part)
            right += self.gap
        painter.restore()


class OrbitalList(QListWidget):
    r"""Scrollable list of orbitals, about `visible_rows` lines high, one line per orbital
    (see orbital_label), drawn as aligned columns by _OrbitalDelegate. Each line carries the
    orbital's key (see orbital_key) as item data, and an icon slot used to mark orbitals already computed."""

    def __init__(self, orbitals: list, parent=None, visible_rows: int = 10):
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setIconSize(QSize(12, 12))
        id_width = max((len(orbital_name(orbital)) for orbital in orbitals), default=0)
        parts = [orbital_label_parts(orbital) for orbital in orbitals]
        self.setItemDelegate(_OrbitalDelegate(self, parts))
        for orbital, orbital_parts in zip(orbitals, parts):
            item = QListWidgetItem(_check_mark_icon(False), orbital_label(orbital, id_width))
            item.setData(_USER_ROLE, orbital_key(orbital))
            item.setData(_PARTS_ROLE, orbital_parts)
            self.addItem(item)
        row_height = self.sizeHintForRow(0) if orbitals else self.fontMetrics().height()
        frame = 2 * self.frameWidth()
        self.setFixedHeight(row_height * min(visible_rows, max(len(orbitals), 1)) + frame)
        self.setMinimumWidth(self.sizeHintForColumn(0) + self.verticalScrollBar().sizeHint().width() + frame)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        # QListWidget's default preferred width (256) ignores its contents; ask for just what the lines need.
        return QSize(self.minimumWidth(), super().sizeHint().height())

    def orbital_id(self, row: int):
        item = self.item(row)
        return None if item is None else item.data(_USER_ROLE)

    def set_marked(self, row: int, marked: bool):
        self.item(row).setIcon(_check_mark_icon(marked))

    def select_row(self, row: int):
        r"""Make `row` the current line and scroll it to the middle of the list."""
        self.setCurrentRow(row)
        self._scroll_to_current()

    def _scroll_to_current(self):
        item = self.currentItem()
        if item is not None:
            self.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def showEvent(self, event):
        super().showEvent(event)
        # The viewport only gets its final size once the list is first shown, so the selection
        # is scrolled into the middle again then; later showings keep the user's scrolling.
        if not getattr(self, '_shown', False):
            self._shown = True
            self._scroll_to_current()



def orbital_key(orbital) -> str:
    r"""Identifier of an orbital in the selector: its ID, with a minus sign marking beta-spin orbitals
    (eg. '-1.1' is the lowest beta orbital of symmetry 1, '1.1' the alpha one), so that
    alpha and beta sets can be shown together. Molpro's XML already writes beta IDs with
    the leading minus, but it is added here if absent."""
    label = str(orbital.ID)
    if orbital_spin(orbital) == 'beta' and not label.startswith('-'):
        label = '-' + label
    return label


def orbital_spin(orbital):
    r"""'alpha' or 'beta' for an orbital of a spin-resolved (eg. UHF) orbital set, taken from the
    `spin` attribute of its <orbitals> node; None otherwise, including spin-free sets such as UHF
    natural orbitals (spin="closed")."""
    node = getattr(orbital, 'node', None)
    parent = node.getparent() if node is not None else None
    spin = str(parent.get('spin', '')).lower() if parent is not None else ''
    return spin if spin in ('alpha', 'beta') else None


_SPIN_SUFFIX = {'alpha': '\u03b1', 'beta': '\u03b2'}  # Greek alpha, beta


def orbital_name(orbital) -> str:
    r"""Name of an orbital as shown in the selector. For spin-resolved orbitals it is the ID
    followed by a Greek alpha or beta, eg. '3.1α' and '3.1β', without the minus sign that
    :func:`orbital_key` uses to tell beta orbitals apart; otherwise it is just the key."""
    spin = orbital_spin(orbital)
    if spin is None:
        return orbital_key(orbital)
    return str(orbital.ID).lstrip('-') + _SPIN_SUFFIX[spin]


def evaluable_at_any_occupation(orbital):
    r"""
    `orbital`, made able to evaluate itself on a grid whatever its occupation.

    pymolpro's Orbital.evaluate() (as of 1.21.16) finds its orbital again through
    grid.evaluateOrbitals() without passing its occupation cut, so that function's default
    (minocc=1e-10) applies and an unoccupied (virtual) orbital isn't found -- it fails with a bare
    AssertionError. For such an orbital, evaluate() is replaced on this instance by the same call
    with no occupation cut; occupied orbitals are left alone.
    """
    node = getattr(orbital, 'node', None)
    if node is None or getattr(orbital, 'occupation', 1.0) >= 1.0e-10:
        return orbital
    import pymolpro.grid

    def evaluate(points, values=False):
        return pymolpro.grid.evaluateOrbitals(node.xpath('./parent::*/parent::*')[-1], points, ID=orbital.ID,
                                              values=values, directory=orbital.directory,
                                              orbital_set=node.getparent(), minocc=float('-inf'))

    orbital.evaluate = evaluate
    return orbital


class _CubeWorkerSignals(QObject):
    # (key, CubeData) / (key, error message) -- key identifies which (orbital,
    # grid_points, contour_value) request this result belongs to, so the
    # receiver can tell a stale in-flight computation from the current one.
    finished = pyqtSignal(object, object)
    failed = pyqtSignal(object, str)


# Padding (bohr) added around the atoms' bounding box before evaluating the
# orbital, in every direction. Fixed rather than user-configurable: it only
# ever adds GRID_BORDER/resolution extra points per axis (small next to
# grid_points), and exists to make sure the contour of a diffuse orbital
# isn't clipped right at the atoms.
GRID_BORDER = 6.0


def _grid_resolution(orbital, grid_points: int, border: float = GRID_BORDER) -> float:
    r"""Bohr grid spacing that puts `grid_points` points along the longest side
    of `orbital`'s atoms' bounding box (+border). Orbital.cube_data() narrows
    that box further (down to where the orbital is non-negligible, see its
    threshold parameter), so this is an upper bound: the resulting cube never
    has more than `grid_points` points along any axis. Since the memory
    (and time) cube_data() needs is dominated by (grid points) x (number of
    basis functions), deriving resolution from a fixed point budget like this
    -- rather than a fixed absolute spacing -- keeps that cost bounded
    regardless of molecule size, at the expense of coarsening the grid for
    large molecules."""
    xyz = np.array([atom['xyz'] for atom in orbital.atoms])
    extent = xyz.max(axis=0) - xyz.min(axis=0) + 2 * border
    return float(extent.max()) / grid_points


def orbitals_in_display_order(orbitals: list) -> list:
    r"""`orbitals` in the order of the selector: by increasing occupation, and among equal
    occupations by decreasing energy -- so for a set of doubly occupied canonical orbitals the
    HOMO comes first, and for natural orbitals the least occupied one. Orbitals equal in both
    keep their given order."""
    return sorted(orbitals, key=lambda orbital: (getattr(orbital, 'occupation', 0.0),
                                                 -getattr(orbital, 'energy', 0.0)))


def orbital_label_parts(orbital) -> tuple[str, str, str]:
    r"""The parts of an orbital's line in the selector: its name (number.symmetry, plus spin if
    resolved, see :func:`orbital_name`), '[occupation]' and '(energy in hartree)'; the last two
    are empty if not known."""
    occupation = getattr(orbital, 'occupation', None)
    energy = getattr(orbital, 'energy', None)
    return (orbital_name(orbital),
            '' if occupation is None else f'[{occupation:.3f}]',
            '' if energy is None else f'({energy:.3f})')


def orbital_label(orbital, id_width: int = 0) -> str:
    r"""Text for an orbital in the selector, eg. '102.1 [1.307] (-0.292)'. The name is
    right-justified to `id_width` characters, as it is in the list's name column."""
    name, occupation, energy = orbital_label_parts(orbital)
    return ' '.join(part for part in (name.rjust(id_width), occupation, energy) if part)


FRONTIER_OCCUPATION = 0.5


def initial_orbital(orbitals: list):
    r"""The orbital shown first: the highest occupied one, ie. the first in the selector's order
    (see orbitals_in_display_order) whose occupation is at least FRONTIER_OCCUPATION. That is the
    HOMO (or SOMO) of canonical orbitals, the higher-energy one of the alpha and beta HOMOs of UHF
    orbitals, and the least occupied of the strongly occupied natural orbitals; virtual and weakly
    occupied orbitals, at the top of the selector, are skipped. If there is no such orbital, the
    top one."""
    ordered = orbitals_in_display_order(orbitals)
    return next((orbital for orbital in ordered
                 if getattr(orbital, 'occupation', 0.0) >= FRONTIER_OCCUPATION), ordered[0])


def contour_cube_key_usable(key, orbital, grid_points, contour_value) -> bool:
    r"""Whether a cube computed for `key` = (orbital, grid_points, contour value) can be reused to
    display `orbital` at `grid_points` and `contour_value`. A cube's box is trimmed to where the
    orbital exceeds a tenth of the contour value it was computed for (see _CubeWorker), so it
    also contains the (smaller) surface of any higher contour value, but not that of a lower one."""
    cube_orbital, cube_grid_points, cube_contour_value = key
    return (cube_orbital is orbital and cube_grid_points == grid_points
            and cube_contour_value <= contour_value * (1 + 1e-9))


_check_mark_icons = {}


def _check_mark_icon(visible: bool) -> QIcon:
    r"""A small, light green check mark (or a blank of the same size, so labels stay aligned)
    for marking orbitals whose cube is already computed."""
    if visible not in _check_mark_icons:
        size = 12
        pixmap = QPixmap(size, size)
        pixmap.fill(QColor(0, 0, 0, 0))
        if visible:
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(110, 190, 110))
            pen.setWidthF(1.6)
            painter.setPen(pen)
            painter.drawLine(2, 6, 5, 9)
            painter.drawLine(5, 9, 10, 3)
            painter.end()
        _check_mark_icons[visible] = QIcon(pixmap)
    return _check_mark_icons[visible]


class _CubeWorker(QRunnable):
    r"""Computes Orbital.cube_data() -- pure numpy/Python, no Qt or VTK objects
    touched -- on a QThreadPool worker thread, so evaluating the orbital on
    its grid (the expensive step for a large molecule/basis) doesn't stall
    the GUI thread. Only the CubeData result crosses back to the GUI thread;
    building VTK actors from it still happens there."""

    def __init__(self, orbital, grid_points, contour_value, key):
        super().__init__()
        self.orbital = orbital
        self.grid_points = grid_points
        self.contour_value = contour_value
        self.key = key
        self.signals = _CubeWorkerSignals()

    def run(self):
        try:
            evaluable_at_any_occupation(self.orbital)
            resolution = _grid_resolution(self.orbital, self.grid_points)
            try:
                cube_data = self.orbital.cube_data(resolution=resolution, threshold=self.contour_value * .1,
                                                   border=GRID_BORDER)
            except RuntimeError as e:
                # cube_data()'s adaptive threshold search (pymolpro's
                # find_bounding_box) seeds itself with a coarse grid over the
                # atoms+border box and can fail to find any point there for a
                # compact orbital with a node at/near the seed centre (eg. a p
                # orbital on a single atom) -- it then only widens the search
                # radius, which makes a centred node worse, not better, and it
                # eventually gives up with "No point inside". Fall back to the
                # fixed atoms+border box with no threshold narrowing: grid_points
                # already keeps that bounded regardless of molecule size, so
                # this is always a safe retry.
                logger.debug('orbital %s: threshold search failed (%s), retrying with threshold=None',
                            self.orbital.ID, e)
                cube_data = self.orbital.cube_data(resolution=resolution, threshold=None, border=GRID_BORDER)
            logger.debug(
                'orbital %s: grid_points=%d contour_value=%s -> resolution=%.4f bohr, dims=%s (%s points)',
                self.orbital.ID, self.grid_points, self.contour_value, resolution, cube_data.dimensions,
                f'{np.prod(cube_data.dimensions):,}')
            self.signals.finished.emit(self.key, cube_data)
        except Exception as e:
            self.signals.failed.emit(self.key, f'{type(e).__name__}: {e}')


class MoleculeDisplay(QWidget):
    # Number of grid points along the longest axis of the atoms' bounding box
    # (see _grid_resolution): a fixed point budget rather than a fixed Bohr
    # spacing, so the memory/time cube_data() needs stays bounded regardless
    # of how physically large the molecule is, at the cost of a coarser grid
    # for large molecules. Min/max clamp what the '+'/'-' buttons (see
    # set_grid_points) can reach, so repeated clicks can't reintroduce an
    # unbounded grid for a large molecule.
    GRID_POINTS_DEFAULT = 38
    GRID_POINTS_MINIMUM = 15
    GRID_POINTS_MAXIMUM = 150

    def __init__(self, source: Structure | str | list, parent=None, axes: bool = False,
                 background_colour: tuple | ColourScheme | None = None,
                 contour_value=None, contour_opacity=None,
                 grid_points: int = None,
                 metadata: dict = {},
                 ):
        settings.add_default('contour_value', .1)
        settings.add_default('contour_opacity', .7)
        settings.add_default('grid_points', self.GRID_POINTS_DEFAULT)
        settings.add_default('vibrational_frequency_scaling', 1.0)
        if contour_value is None:
            contour_value = settings['contour_value']
            # print('MoleculeDisplay() sets contour_value',contour_value)
        else:
            settings['contour_value'] = contour_value
        if contour_opacity is None:
            contour_opacity = settings['contour_opacity']
        else:
            settings['contour_opacity'] = contour_opacity
        if grid_points is None:
            grid_points = settings['grid_points']
        else:
            settings['grid_points'] = grid_points
        follow_theme = True if background_colour is None else None
        if background_colour is None:
            rgb = parent.palette().color(QPalette.Window).rgb()
            background_colour = (((rgb >> 16) & 0xFF), ((rgb >> 8) & 0xFF), (rgb & 0xFF))
        QWidget.__init__(self, parent)
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self.parent = parent

        # Copy: `metadata` defaults to a dict shared by every call, and is added to below
        metadata = dict(metadata)
        self.metadata = metadata
        self.vibrational_mode = 0
        self.vibration_animating = False
        self._vibration_timer = None
        self.trajectory_step = None
        self.trajectory_playing = False
        self._trajectory_timer = None

        if isinstance(source, list) and len(source) > 0 and isinstance(source[-1], dict):
            data = source
        elif isinstance(source, Structure):
            data = source
            if source.vibrations and source.vibrations.modes:
                metadata['vibrations'] = source.vibrations
                self._equilibrium_atoms = source.atoms
            if source.trajectory and len(source.trajectory) > 1:
                metadata['trajectory'] = source.trajectory
                self.trajectory_step = len(source.trajectory) - 1  # the final geometry, as displayed initially
        elif isinstance(source, list) and len(source) > 0 and isinstance(source[-1], Orbital):
            self.cubes = {}
            self.orbitals = source
            self.grid_points = grid_points
            self.orbital = initial_orbital(source)
            self._pending_cube_key = None
            # Keep in-flight workers referenced -- QThreadPool.start() does not
            # protect a QRunnable's Python wrapper (and its signals QObject)
            # from garbage collection the way QObject parent/child ownership
            # would, so a purely-local worker variable can be collected (and
            # its finished/failed signal silently dropped) while still running.
            self._cube_workers = {}
            # Show the nuclei/bonds immediately; the (potentially slow) orbital
            # cube is computed asynchronously below and dropped in once ready,
            # rather than blocking widget construction on it.
            data = self.orbital.atoms
        else:
            raise ValueError('source must be a list of Orbitals or a dict of atoms or an xyz filename')

        self.molecule_widget = MoleculeWidget(data, self, background_colour=background_colour, sliders=False,
                                              contour_value=contour_value,
                                              contour_opacity=contour_opacity, follow_theme=follow_theme)
        layout.addWidget(self.molecule_widget)

        self.right_panel = ControlPanel(self, metadata=metadata)
        layout.addWidget(self.right_panel)

        if hasattr(self, 'orbitals'):
            self._request_cube(contour_value)

    def _request_cube(self, contour_value):
        r"""Ensure self.cubes has the CubeData for (self.orbital, self.grid_points,
        contour_value), computing it on a background thread if necessary, and apply
        it (or a previously cached result) to the display once available. Any
        request superseded by a later one (eg. the user flipped to a different
        orbital while a computation was still running) is left to finish -- its
        result is cached for later reuse -- but is not applied to the display."""
        key = (self.orbital, self.grid_points, contour_value)
        self._pending_cube_key = key
        cached_key = self.cached_cube_key(self.orbital, contour_value)
        if cached_key is not None:
            self._apply_cube(cached_key)
            return
        self.right_panel.set_status('Computing orbital …')
        worker = _CubeWorker(self.orbital, self.grid_points, contour_value, key)
        worker.signals.finished.connect(self._on_cube_ready)
        worker.signals.failed.connect(self._on_cube_failed)
        self._cube_workers[key] = worker
        QThreadPool.globalInstance().start(worker)

    def cached_cube_key(self, orbital, contour_value=None):
        r"""Key of an already computed cube that can display `orbital` at the current grid and
        `contour_value` (default: the current setting), or None."""
        if contour_value is None:
            contour_value = settings['contour_value']
        for key in self.cubes:
            if contour_cube_key_usable(key, orbital, self.grid_points, contour_value):
                return key
        return None

    def _on_cube_ready(self, key, cube_data):
        self._cube_workers.pop(key, None)
        self.cubes[key] = cube_data
        try:
            if key == self._pending_cube_key:
                self._apply_cube(key)
            self.right_panel.update_computed_marks()
        except RuntimeError:
            # This widget (eg its tab was cleared by OutputTabWidget.clear() when the run
            # directory changed) has already been deleted at the Qt/C++ level while this
            # background cube computation was still in flight -- nothing left to update.
            pass

    def _on_cube_failed(self, key, message):
        self._cube_workers.pop(key, None)
        print('orbital cube computation failed:', message)
        if key == self._pending_cube_key:
            self._pending_cube_key = None
            try:
                self.right_panel.set_status(f'Failed to compute orbital: {message}')
            except RuntimeError:
                pass

    def _apply_cube(self, key):
        self._pending_cube_key = None
        self.right_panel.set_status(None)
        self.molecule_widget.refresh_model(self.cubes[key])

    def set_atom_labels(self, atom_labels: bool):
        self.molecule_widget.show_nucleus_labels(atom_labels)

    def set_orbital(self, orbital_id):
        # print('set_orbital', orbital_id)
        self.orbital = self.orbitals[[orbital_key(orbital) for orbital in self.orbitals].index(orbital_id)]
        self.right_panel.refresh()
        self._request_cube(settings['contour_value'])

    def set_vibration(self, mode_index):
        self.vibrational_mode = mode_index
        self.right_panel.refresh()
        if self.vibration_animating:
            self._start_vibration_animation()

    # Per-atom displacement (bohr) at the peak of the oscillation. Chosen to
    # be a visible fraction of a typical bond length without atoms swinging
    # through each other, regardless of the (implementation-defined) scale
    # of the raw normal-coordinate vectors coming from the XML.
    VIBRATION_PEAK_DISPLACEMENT = 0.4
    VIBRATION_FRAME_INTERVAL_MS = 33
    # Range of the 'Speed' slider (a multiplier on the nominal 1000cm-1 <-> 1Hz mapping).
    # Capped at 1.0 -- the slider is there to slow the animation down to something the
    # renderer can keep up with, not to speed it up further.
    VIBRATION_SPEED_SLIDER_MINIMUM = 0.05
    VIBRATION_SPEED_SLIDER_MAXIMUM = 1.0
    # Sphere tessellation while animating: dropped right down, since vtkGlyph3D pays this
    # cost fresh on every frame (see NucleiActor.set_source). Restored to
    # NucleiActor.STATIC_SPHERE_RESOLUTION -- full quality -- as soon as animation stops,
    # eg. for a static-structure image export.
    VIBRATION_ANIMATING_SPHERE_RESOLUTION = 24

    def set_vibration_animate(self, animate: bool):
        self.vibration_animating = animate
        if animate:
            self._start_vibration_animation()
        else:
            self._stop_vibration_animation()

    def set_vibration_frequency_scaling(self, slider_value: int):
        r"""Live-adjust the animation speed (see the 'Speed' slider, values 0-100), without resetting amplitude or restarting the timer. Re-baselines the oscillation phase against the new frequency so the motion doesn't jump when the scaling changes mid-animation."""
        scaling = self.VIBRATION_SPEED_SLIDER_MINIMUM * math.exp(
            slider_value * 0.01 * math.log(
                self.VIBRATION_SPEED_SLIDER_MAXIMUM / self.VIBRATION_SPEED_SLIDER_MINIMUM))
        settings['vibrational_frequency_scaling'] = scaling
        if self.vibration_animating and hasattr(self, '_vibration_base_omega'):
            self._vibration_phase0 = self._current_vibration_phase()
            self._vibration_t0 = self._vibration_clock.elapsed() / 1000.0
            self._vibration_omega = self._vibration_base_omega * scaling

    def _current_vibration_phase(self):
        t = self._vibration_clock.elapsed() / 1000.0
        return self._vibration_phase0 + self._vibration_omega * (t - self._vibration_t0)

    def _start_vibration_animation(self):
        vibrations = self.metadata.get('vibrations')
        if not vibrations or not vibrations.modes or not hasattr(self, '_equilibrium_atoms'):
            return
        mode = vibrations.modes[self.vibrational_mode]
        vector = mode['vector']
        n_atoms = len(vector) // 3
        peak_norm = max(
            (math.sqrt(sum(vector[3 * i + k] ** 2 for k in range(3))) for i in range(n_atoms)),
            default=0.0,
        )
        self._vibration_vector = vector
        self._vibration_amplitude = self.VIBRATION_PEAK_DISPLACEMENT / peak_norm if peak_norm > 1e-8 else 0.0
        # 1000 cm-1 <-> 1 oscillation/sec, i.e. frequency_Hz = wavenumber / 1000, further
        # scaled by the user-adjustable 'Speed' slider (settings['vibrational_frequency_scaling'])
        self._vibration_base_omega = 2 * math.pi * mode['wavenumber'] / 1000.0
        self._vibration_omega = self._vibration_base_omega * float(settings['vibrational_frequency_scaling'])
        self._vibration_phase0 = 0.0
        self._vibration_t0 = 0.0
        self._vibration_clock = QElapsedTimer()
        self._vibration_clock.start()
        self.molecule_widget.model.geometry.set_sphere_resolution(self.VIBRATION_ANIMATING_SPHERE_RESOLUTION)
        if self._vibration_timer is None:
            self._vibration_timer = QTimer(self)
            self._vibration_timer.timeout.connect(self._advance_vibration_animation)
        self._vibration_timer.start(self.VIBRATION_FRAME_INTERVAL_MS)

    def _advance_vibration_animation(self):
        displacement = self._vibration_amplitude * math.sin(self._current_vibration_phase())
        atoms = displace_coordinate(self._equilibrium_atoms, self._vibration_vector, displacement)
        self.molecule_widget.update_geometry(atoms)

    def _stop_vibration_animation(self):
        if self._vibration_timer is not None:
            self._vibration_timer.stop()
        if hasattr(self, '_equilibrium_atoms'):
            self.molecule_widget.model.geometry.set_sphere_resolution(NucleiActor.STATIC_SPHERE_RESOLUTION)
            self.molecule_widget.update_geometry(self._equilibrium_atoms)

    # Playback of an optimisation: steps shown per second. Positions between steps are linearly
    # interpolated, so the motion is smooth whatever the number of steps; the final geometry is
    # held for one step's time before the loop restarts.
    TRAJECTORY_STEPS_PER_SECOND = 2.0

    def set_trajectory_step(self, step: int):
        r"""Show the geometry of one step of the optimisation (0 is the starting geometry), stopping any playback."""
        self._stop_trajectory_playback()
        frames = self.metadata['trajectory']
        step = max(0, min(len(frames) - 1, int(step)))
        self.trajectory_step = step
        if step != len(frames) - 1 and self.vibration_animating:
            # Vibrations belong to the final geometry only
            self.set_vibration_animate(False)
        self.molecule_widget.update_geometry(frames[step]['atoms'], reconnect=True)
        self.right_panel.refresh()

    def set_trajectory_play(self, play: bool):
        if play:
            self._start_trajectory_playback()
        else:
            self._stop_trajectory_playback()
        self.right_panel.refresh()

    def update_trajectory(self, structure: Structure) -> bool:
        r"""Take in a longer version of the optimisation trajectory already displayed (as a running
        job takes more steps), keeping the selected step, any playback and the camera. If the user
        was looking at the latest geometry, follow it. Returns False, changing nothing, if
        `structure` isn't such an update, in which case the caller should make a new display."""
        old = self.metadata.get('trajectory')
        new = structure.trajectory
        if not old or not new or 'vibrations' in self.metadata or (structure.vibrations and structure.vibrations.modes):
            return False
        if len(new[0]['atoms']) != len(old[0]['atoms']) or any(
                a['atomic_number'] != b['atomic_number'] for a, b in zip(new[0]['atoms'], old[0]['atoms'])):
            return False
        following = self.trajectory_step == len(old) - 1
        self.metadata['trajectory'] = new
        self.trajectory_step = len(new) - 1 if following else min(self.trajectory_step, len(new) - 1)
        self.right_panel.set_trajectory(new)
        if not self.trajectory_playing:
            self.molecule_widget.update_geometry(new[self.trajectory_step]['atoms'], reconnect=True)
        self.right_panel.refresh()
        return True

    def _start_trajectory_playback(self):
        frames = self.metadata.get('trajectory')
        if not frames or self.trajectory_playing:
            return
        if self.vibration_animating:
            self.set_vibration_animate(False)
        self.trajectory_playing = True
        self._trajectory_position = 0.0 if self.trajectory_step >= len(frames) - 1 else float(self.trajectory_step)
        self._trajectory_clock = QElapsedTimer()
        self._trajectory_clock.start()
        self._trajectory_t = 0.0
        self.molecule_widget.model.geometry.set_sphere_resolution(self.VIBRATION_ANIMATING_SPHERE_RESOLUTION)
        if self._trajectory_timer is None:
            self._trajectory_timer = QTimer(self)
            self._trajectory_timer.timeout.connect(self._advance_trajectory_playback)
        self._trajectory_timer.start(self.VIBRATION_FRAME_INTERVAL_MS)

    def _advance_trajectory_playback(self):
        frames = self.metadata['trajectory']
        n = len(frames)
        t = self._trajectory_clock.elapsed() / 1000.0
        self._trajectory_position = (self._trajectory_position +
                                     (t - self._trajectory_t) * self.TRAJECTORY_STEPS_PER_SECOND) % n
        self._trajectory_t = t
        position = self._trajectory_position
        lower = int(position)
        if lower >= n - 1:
            atoms = frames[-1]['atoms']
        else:
            atoms = interpolate_atoms(frames[lower]['atoms'], frames[lower + 1]['atoms'], position - lower)
        self.molecule_widget.update_geometry(atoms, reconnect=True)
        step = min(n - 1, int(round(position)))
        if step != self.trajectory_step:
            self.trajectory_step = step
            self.right_panel.refresh()

    def _stop_trajectory_playback(self):
        if not self.trajectory_playing:
            return
        self.trajectory_playing = False
        if self._trajectory_timer is not None:
            self._trajectory_timer.stop()
        # Settle on the nearest whole step, at full quality
        self.molecule_widget.model.geometry.set_sphere_resolution(NucleiActor.STATIC_SPHERE_RESOLUTION)
        self.molecule_widget.update_geometry(self.metadata['trajectory'][self.trajectory_step]['atoms'],
                                             reconnect=True)
        self.right_panel.refresh()

    def hideEvent(self, event):
        # Pause the animation timer while this tab isn't visible so a
        # replaced/hidden MoleculeDisplay (see MyTabWidget.removeTab, which
        # doesn't delete the old widget) doesn't keep re-rendering forever.
        if self._vibration_timer is not None:
            self._vibration_timer.stop()
        if self._trajectory_timer is not None:
            self._trajectory_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.trajectory_playing and self._trajectory_timer is not None:
            # hideEvent only paused the timer; don't count the time spent hidden
            self._trajectory_t = self._trajectory_clock.elapsed() / 1000.0
            self._trajectory_timer.start(self.VIBRATION_FRAME_INTERVAL_MS)
        if self.vibration_animating and self._vibration_timer is not None:
            # Re-baseline the phase against the current (not-yet-reset) clock before
            # restarting it -- same technique as set_vibration_frequency_scaling -- so the
            # oscillation continues smoothly instead of jumping/restarting at phase 0, since
            # hideEvent only paused the timer, not the clock (self._vibration_clock.elapsed()
            # kept advancing the whole time this widget was hidden).
            self._vibration_phase0 = self._current_vibration_phase()
            self._vibration_t0 = 0.0
            self._vibration_clock.start()
            self._vibration_timer.start(self.VIBRATION_FRAME_INTERVAL_MS)

    def set_grid_points(self, grid_points):
        shift_factor = 1.25
        if type(grid_points) is str and grid_points == '+':
            grid_points = round(self.grid_points * shift_factor)
        elif type(grid_points) is str and grid_points == '-':
            grid_points = round(self.grid_points / shift_factor)
        grid_points = max(self.GRID_POINTS_MINIMUM, min(self.GRID_POINTS_MAXIMUM, grid_points))

        self.grid_points = grid_points
        self.set_orbital(orbital_key(self.orbital))


class MoleculeWidget(StyledWidget):
    def _on_theme_changed(self, theme_name):
        super()._on_theme_changed(theme_name)
        if self.follow_theme and theme_name in THEMES:
            self.scene.SetBackground(*[c / 255.0 for c in self.background_colour])
            self.scene.GetRenderWindow().GetInteractor().Render()

    def refresh_model(self, source):
        # Switching orbitals only ever changes the contour data, never the underlying
        # nuclei/bond geometry -- update (or add) the contour actor in place rather than
        # building a whole new MolecularModel, which used to rebuild (and then discard,
        # since only the contour was ever re-added to the scene) the full-resolution
        # nuclei/bond geometry on every single orbital switch.
        if hasattr(self.model, 'contour'):
            self.model.contour.cube(source)
        else:
            self.model.contour = CubeActor(source, contour_value=settings['contour_value'],
                                           opacity=settings['contour_opacity'])
            self.model.AddItem(self.model.contour)
            self.scene.Add(self.model.contour)
        self.scene.GetRenderWindow().GetInteractor().Render()

    def show_nucleus_labels(self, show: bool):
        self.nucleus_labels.SetVisibility(show)
        self.scene.GetRenderWindow().GetInteractor().Render()

    def update_geometry(self, atoms: list[dict], reconnect: bool = False):
        r"""Reposition the nuclei/bond actors (and, if shown, the atom-label actor) to a new set of atomic coordinates, without rebuilding the whole model. Used for vibrational-mode animation, where the bonds stay as they were, and, with `reconnect`, for the steps of an optimisation, where the connectivity is evaluated afresh so that bonds form and break."""
        for actor in self.model.geometry.update(atoms, reconnect):
            self.model.AddItem(actor)
            self.scene.Add(actor)
        if self.nucleus_labels.GetVisibility():
            self.nucleus_labels.update(atoms)
        self.scene.GetRenderWindow().GetInteractor().Render()

    def __init__(self, source, parent=None, axes: bool = False,
                 background_colour: tuple | ColourScheme = ColourScheme.dark,
                 contour_value=.1, contour_opacity=.7,
                 sliders: bool = True, follow_theme: bool | None = None,
                 ):
        StyledWidget.__init__(self, parent, background_colour=background_colour, follow_theme=follow_theme)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self.scene = MoleculeScene(self)
        self.model = MolecularModel(source, contour_value=contour_value, contour_opacity=contour_opacity,
                                    bond_colour=(0.8, 0.8, 0.8) if self.dark else (0.6, 0.6, 0.6))
        self.scene.Add(self.model)
        if isinstance(source, Structure):
            source_ = source.atoms
        else:
            source_ = source
        self.nucleus_labels = NucleusLabelsActor(source_)
        self.show_nucleus_labels(False)
        self.scene.Add(self.nucleus_labels)
        self.scene.SetBackground(*[c / 255.0 for c in self.background_colour])
        if axes:
            self.add_axes(self.scene)

        layout.addWidget(self.scene)

        self.contour_slider_minimum = 0.003
        self.contour_slider_maximum = 0.5
        if sliders and hasattr(self.model, 'contour'):
            slider_layout = QGridLayout()
            slider_layout.addWidget(QLabel('Contour:'), 0, 0)
            layout.addLayout(slider_layout)
            opacity_slider = mySlider(self)
            opacity_slider.valueChanged.connect(self.set_contour_opacity)
            opacity_slider.setValue(int(self.model.contour.opacity * 100))
            slider_layout.addWidget(QLabel('Opacity'), 0, 1)
            slider_layout.addWidget(opacity_slider, 0, 2)

            contour_slider = mySlider(self)
            contour_slider.valueChanged.connect(self.set_contour_value)
            contour_slider.setValue(
                int(100 * math.log(self.model.contour_value / self.contour_slider_minimum) / math.log(
                    self.contour_slider_maximum / self.contour_slider_minimum)))
            slider_layout.addWidget(QLabel('Value'), 0, 3)
            slider_layout.addWidget(contour_slider, 0, 4)

        self.show()

        self.scene.start()

    @property
    def contour_opacity(self):
        return self.model.contour.opacity

    def set_contour_opacity(self, value):
        r"""Slider handler: `value` in 0..100."""
        self.apply_contour_opacity(value * 0.01)

    def apply_contour_opacity(self, opacity: float):
        # Guard for the interval before the first orbital cube has arrived
        # (model is atoms-only, no contour yet): just remember the value in
        # settings, which MolecularModel reads when the contour is built.
        if hasattr(self.model, 'contour'):
            self.model.set_contour_opacity(opacity)
            self.scene.GetRenderWindow().GetInteractor().Render()
        settings['contour_opacity'] = opacity

    @property
    def contour_value(self):
        return self.model.contour_value

    def set_contour_value(self, value):
        r"""Slider handler: `value` in 0..100, mapped logarithmically onto
        contour_slider_minimum..contour_slider_maximum."""
        self.apply_contour_value(self.contour_slider_minimum * math.exp(
            value * 0.01 * math.log(self.contour_slider_maximum / self.contour_slider_minimum)))

    def contour_slider_position(self, contour_value: float) -> int:
        r"""Inverse of the mapping in set_contour_value(), clamped to the slider's range."""
        position = round(100 * math.log(contour_value / self.contour_slider_minimum) /
                         math.log(self.contour_slider_maximum / self.contour_slider_minimum))
        return max(0, min(100, position))

    def apply_contour_value(self, contour_value: float):
        if hasattr(self.model, 'contour'):
            self.model.set_contour_value(contour_value)
            self.scene.GetRenderWindow().GetInteractor().Render()
        settings['contour_value'] = contour_value

    def set_background_colour(self, colour: QColor | int | tuple[float, float, float], follow_theme: bool = False):
        # print('set_background_colour', colour,type(colour))
        if type(colour) is int:
            colour = QColor(colour)
        if type(colour) is QColor:
            if not colour.isValid(): return
            rgb = colour.rgb()
            blue = rgb & 0xFF
            green = (rgb >> 8) & 0xFF
            red = (rgb >> 16) & 0xFF
            # print('set_background_colour', rgb,red,green,blue)
            return self.set_background_colour((red, green, blue), follow_theme=follow_theme)
        self.follow_theme = follow_theme
        self.background_colour = colour
        self.scene.SetBackground(*[c / 255.0 for c in self.background_colour])
        self.scene.GetRenderWindow().GetInteractor().Render()

    def add_axes(self, scene):
        axes = vtkCubeAxesActor()

        # 2. Configure the bounds (e.g., -10 to 10 for X, Y, and Z)
        # This ensures the axes "pass through" the origin contextually
        axes.SetBounds(-4, 4, -4, 4, -4, 4)

        # 3. Set the Camera (Required for label orientation)
        # renderer = vtk.vtkRenderer()
        renderer = scene.renderer
        axes.SetCamera(renderer.GetActiveCamera())

        # 4. Customise Ticks and Labels
        axes.SetXTitle("X")
        axes.SetYTitle("Y")
        axes.SetZTitle("Z")
        axes.GetTitleTextProperty(0).SetColor(1, 0, 0)  # Red X title
        axes.SetTickLocationToBoth()  # Ticks on both sides of the line
        axes.DrawXGridlinesOn()
        axes.DrawYGridlinesOn()
        axes.DrawZGridlinesOn()
        scene.Add(axes)


class ControlPanel(QWidget):
    def __init__(self, parent, metadata={}):
        super().__init__(parent)
        self.parent = parent
        self.setContentsMargins(0, 0, 0, 0)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self.layout = QVBoxLayout()
        self.setLayout(self.layout)
        self.setup(metadata=metadata)
        self.refresh()

    def refresh(self):
        if hasattr(self, 'traj_step_slider'):
            self._refresh_trajectory()
        if hasattr(self, 'resolution_widget'):
            grid_points = self.parent.grid_points
            self.resolution_widget.setText(str(grid_points))
            tooltip = f'{grid_points} grid points along the longest axis of the molecule'
            try:
                tooltip += f' (spacing {_grid_resolution(self.parent.orbital, grid_points):.3f} bohr)'
            except Exception:
                pass
            self.resolution_widget.setToolTip(tooltip)
        self.update_computed_marks()

    def update_computed_marks(self):
        r"""Marks the orbitals in the selector whose cube is already computed for the current
        resolution and contour value, ie. that will show without waiting."""
        if not hasattr(self, 'orbital_selector') or not hasattr(self.parent, 'cubes'):
            return
        for row, orbital in enumerate(self.orbital_order):
            self.orbital_selector.set_marked(row, self.parent.cached_cube_key(orbital) is not None)

    def set_trajectory(self, frames: list):
        r"""Show a (longer) trajectory in the optimisation controls."""
        self.traj_graph.set_data([f.get('energy') for f in frames], [f.get('gradient') for f in frames],
                                 [f.get('convergence') for f in frames])
        self.traj_step_slider.blockSignals(True)
        self.traj_step_slider.setMaximum(len(frames) - 1)
        self.traj_step_slider.blockSignals(False)

    def _refresh_trajectory(self):
        r"""Bring the optimisation controls (and the vibration controls, which only apply to the final geometry) in step with the display's state."""
        parent = self.parent
        frames = parent.metadata['trajectory']
        step = parent.trajectory_step
        frame = frames[step]
        for widget, value in ((self.traj_step_slider, step), (self.traj_play_checkbox, parent.trajectory_playing)):
            widget.blockSignals(True)
            if widget is self.traj_step_slider:
                widget.setValue(value)
            else:
                widget.setChecked(value)
            widget.blockSignals(False)
        self.traj_graph.set_step(step)
        self.traj_step_label.setText(f'{step}/{len(frames) - 1}')
        # While a job runs, the newest frame has not been differentiated yet, so show the last values computed
        for label, key, fmt in ((self.traj_energy_label, 'energy', '{:.8f}'),
                                (self.traj_gradient_label, 'gradient', '{:.2e}'),
                                (self.traj_convergence_label, 'convergence', '{:.2e}')):
            value = next((f[key] for f in reversed(frames[:step + 1]) if f.get(key) is not None), None)
            label.setText('\u2014' if value is None else fmt.format(value))
        if hasattr(self, 'vibration_widgets'):
            enabled = not parent.trajectory_playing and step == len(frames) - 1
            for widget in self.vibration_widgets:
                widget.setEnabled(enabled)
            self.vibration_animate_checkbox.blockSignals(True)
            self.vibration_animate_checkbox.setChecked(parent.vibration_animating)
            self.vibration_animate_checkbox.blockSignals(False)

    def set_status(self, text: str | None):
        r"""Shows/hides a status line (eg. while an orbital cube is being computed
        on a background thread) below the rest of the control panel. Kept below
        the stretch added in setup() -- rather than above the content, where its
        appearing/disappearing would shift every row beneath it -- so toggling it
        only grows/shrinks the empty space above it, leaving the rest of the
        panel still."""
        # Plain orange is hard to read on a light background; use a darker shade there and
        # keep the brighter one for dark themes. Decided on each call, so it follows theme changes.
        dark_background = self.palette().color(ColorRole.Window).lightness() < 128
        self.status_widget.setStyleSheet('color: orange;' if dark_background else 'color: rgb(190, 90, 0);')
        self.status_widget.setText(text or '')
        self.status_widget.setVisible(bool(text))

    def setup(self, metadata={}):

        while w := self.findChild(QWidget):
            w.setParent(None)

        if 'trajectory' in metadata:
            self.layout.addWidget(QLabel('Optimisation'), alignment=Qt.AlignCenter)
        elif 'vibrations' in metadata:
            self.layout.addWidget(QLabel('Vibrations'),
                                  alignment=Qt.AlignCenter)
        if 'method' in metadata and 'type' in metadata:
            self.layout.addWidget(QLabel(f'{metadata["method"]}/{metadata["type"]} orbitals'),
                                  alignment=Qt.AlignCenter)
            if 'state_symmetry' in metadata and 'stateID' in metadata:
                title = 'State ' + metadata['state_symmetry'] + '.' + str(metadata['stateID'])
                if 'state_ms2' in metadata:
                    ms2 = int(metadata['state_ms2'])
                    title = title + ', spin ' + (str(ms2 // 2) if ms2 % 2 == 0 else str(ms2) + '/2')
                self.layout.addWidget(QLabel(title), alignment=Qt.AlignCenter)

        self.control_layout = ItemLayout()
        self.layout.addLayout(self.control_layout)
        self.layout.addStretch()
        # self.control_layout.addWidget(QLabel('Orbitals'),0,0)

        if 'trajectory' in metadata:
            n_steps = len(metadata['trajectory'])
            step_slider = mySlider(self)
            step_slider.setMaximum(n_steps - 1)
            step_slider.setValue(self.parent.trajectory_step)
            step_slider.valueChanged.connect(self.parent.set_trajectory_step)
            self.traj_step_slider = step_slider
            self.traj_step_label = QLabel()
            self.traj_step_label.setMinimumWidth(self.traj_step_label.fontMetrics().horizontalAdvance(
                f'{n_steps - 1}/{n_steps - 1}') + 4)
            step_row = QHBoxLayout()
            step_row.setContentsMargins(0, 0, 0, 0)
            step_row.addWidget(step_slider)
            step_row.addWidget(self.traj_step_label)
            self.control_layout.add('Step', step_row)
            self.traj_energy_label = QLabel()
            self.control_layout.add('Energy', self.traj_energy_label)
            self.traj_gradient_label = QLabel()
            self.control_layout.add('Gradient', self.traj_gradient_label)
            self.traj_convergence_label = QLabel()
            self.control_layout.add('Convergence', self.traj_convergence_label)
            self.traj_play_checkbox = QCheckBox()
            self.traj_play_checkbox.toggled.connect(self.parent.set_trajectory_play)
            self.control_layout.add('Animate', self.traj_play_checkbox)
            self.traj_graph = OptimisationGraph([f.get('energy') for f in metadata['trajectory']],
                                                [f.get('gradient') for f in metadata['trajectory']],
                                                [f.get('convergence') for f in metadata['trajectory']])
            self.traj_graph.set_step(self.parent.trajectory_step)
            self.traj_graph.stepSelected.connect(self.parent.set_trajectory_step)
            self.control_layout.addWidget(self.traj_graph, self.control_layout.row, 0, 1, 2)
            self.control_layout.row += 1
            if 'vibrations' in metadata and metadata['vibrations'].modes:
                self.control_layout.addWidget(QLabel('Vibrations'), self.control_layout.row, 0, 1, 2,
                                              alignment=Qt.AlignCenter)
                self.control_layout.row += 1

        if 'vibrations' in metadata and metadata['vibrations'].modes:
            vibration_selector = QComboBox()
            for i, mode in enumerate(metadata['vibrations'].modes):
                vibration_selector.addItem(f'{i + 1}: {mode["wavenumber"]} cm-1')
            vibration_selector.setCurrentIndex(self.parent.vibrational_mode)
            vibration_selector.currentIndexChanged.connect(self.parent.set_vibration)
            self.control_layout.add('Normal mode', vibration_selector)
            self.vibration_widgets = [vibration_selector]

            animate_checkbox = QCheckBox()
            self.vibration_animate_checkbox = animate_checkbox
            self.vibration_widgets.append(animate_checkbox)
            animate_checkbox.setChecked(self.parent.vibration_animating)
            animate_checkbox.toggled.connect(self.parent.set_vibration_animate)
            self.control_layout.add('Animate', animate_checkbox)

            speed_slider = mySlider(self)
            speed_slider.setValue(int(100 * math.log(
                float(settings['vibrational_frequency_scaling']) / self.parent.VIBRATION_SPEED_SLIDER_MINIMUM) /
                                     math.log(self.parent.VIBRATION_SPEED_SLIDER_MAXIMUM /
                                             self.parent.VIBRATION_SPEED_SLIDER_MINIMUM)))
            speed_slider.valueChanged.connect(self.parent.set_vibration_frequency_scaling)
            self.vibration_widgets.append(speed_slider)
            self.control_layout.add('Speed', speed_slider)
        if hasattr(self.parent, 'orbitals'):
            self.orbital_order = orbitals_in_display_order(self.parent.orbitals)
            orbital_selector = OrbitalList(self.orbital_order, self)
            self.orbital_selector = orbital_selector
            orbital_selector.setToolTip('Orbital (number.symmetry; \u03b1/\u03b2 for alpha/beta spin), [occupation]'
                                        ' and (energy in hartree), sorted by increasing occupation, then decreasing energy; click a line to show'
                                        ' that orbital. A check mark means it is already computed and shows'
                                        ' without waiting')
            orbital_selector.select_row(self.orbital_order.index(self.parent.orbital))
            orbital_selector.currentRowChanged.connect(
                lambda row: row >= 0 and self.parent.set_orbital(orbital_selector.orbital_id(row)))
            self.control_layout.add_wide('Orbitals', orbital_selector)

            # self.control_layout.addWidget(FixedLabel('Contour:'), row, 0)
            # The actual values are shown in the sliders' tooltips, which are refreshed (and shown at the
            # slider, so that they are visible while dragging) whenever a slider moves.
            molecule_widget = self.parent.molecule_widget
            slider_width = orbital_selector.minimumWidth()

            def show_value_tooltip(slider, text):
                slider.setToolTip(text)
                if slider.isSliderDown():
                    QToolTip.showText(QCursor.pos(), text, slider)

            contour_slider = mySlider(self)
            contour_slider.setMaximumWidth(slider_width)
            contour_slider.setValue(molecule_widget.contour_slider_position(float(settings['contour_value'])))

            def contour_from_slider(position):
                molecule_widget.set_contour_value(position)
                show_value_tooltip(contour_slider,
                                   'Contour value: ' + format(float(settings['contour_value']), '.4f'))
                self.update_computed_marks()

            contour_slider.valueChanged.connect(contour_from_slider)
            contour_slider.setToolTip('Contour value: ' + format(float(settings['contour_value']), '.4f'))
            self.control_layout.add('Contour value', contour_slider)

            opacity_slider = mySlider(self)
            opacity_slider.setMaximumWidth(slider_width)
            opacity_slider.setValue(round(float(settings['contour_opacity']) * 100))

            def opacity_from_slider(position):
                molecule_widget.set_contour_opacity(position)
                show_value_tooltip(opacity_slider, 'Opacity: ' + format(position * 0.01, '.2f'))

            opacity_slider.valueChanged.connect(opacity_from_slider)
            opacity_slider.setToolTip('Opacity: ' + format(opacity_slider.value() * 0.01, '.2f'))
            self.control_layout.add('Opacity', opacity_slider)

            if False:
                resolution_slider = mySlider(self)
                resolution_slider.valueChanged.connect(self.parent.set_grid_points)
                resolution_slider.setMaximumWidth(orbital_selector.minimumWidth())
                resolution_slider.setValue(self.parent.grid_points)
                resolution_label = FixedLabel('Resolution:')
                self.control_layout.addWidget(resolution_label, row, 0)
                self.control_layout.addWidget(resolution_slider, row, 1)
                row += 1

            resolution_layout = QHBoxLayout()
            # resolution_layout.setContentsMargins(0,0,0,0)
            # resolution_layout.setSpacing(0)
            coarser_button = QToolButton()
            coarser_button.setText('-')
            resolution_layout.addWidget(coarser_button)
            coarser_button.clicked.connect(lambda: self.parent.set_grid_points('-'))
            # The current number of grid points (see MoleculeDisplay.GRID_POINTS_DEFAULT);
            # set by refresh(), which also puts the grid spacing in its tooltip.
            self.resolution_widget = QLabel('', alignment=Qt.AlignCenter)
            self.resolution_widget.setMinimumWidth(30)
            resolution_layout.addWidget(self.resolution_widget)
            finer_button = QToolButton()
            finer_button.setText('+')
            resolution_layout.addWidget(finer_button)
            finer_button.clicked.connect(lambda: self.parent.set_grid_points('+'))
            self.control_layout.add('Resolution', resolution_layout)

        # self.control_layout.add('',None)
        # print('adding stretch to row',self.control_layout.row)
        # self.control_layout.setRowStretch(self.control_layout.row, 999)
        atom_labels_checkbox = QCheckBox()
        self.control_layout.add('Atom labels', atom_labels_checkbox)
        atom_labels_checkbox.clicked.connect(lambda: self.parent.set_atom_labels(atom_labels_checkbox.isChecked()))

        colour_selection = QWidget(self)
        colour_selection_layout = QVBoxLayout()
        colour_selection_layout.setContentsMargins(0, 0, 0, 0)
        colour_selection.setLayout(colour_selection_layout)
        colour_selection_layout2 = QHBoxLayout()
        colour_selection_layout2.setContentsMargins(0, 0, 0, 0)
        colour_selection_layout.addLayout(colour_selection_layout2)
        # Every key in THEMES must have a matching ColourScheme member (see
        # ColourScheme[name] below) -- adding a new theme to theme.py also
        # needs a same-named entry added to ColourScheme.
        for i, name in enumerate(list(THEMES.keys()) + ['black', 'white']):
            # print('ColourScheme', name, ': ', ColourScheme[name].value)
            # button = QPushButton('')
            button = QToolButton(self)
            button.setMaximumSize(QSize(15, 15))
            mid = button.palette().color(ColorRole.Mid)
            button.setStyleSheet(
                f'background-color: rgb{str(ColourScheme[name].value)}; '
                f'border: 1px solid rgb({mid.red()},{mid.green()},{mid.blue()});')
            colour_selection_layout2.addWidget(button)
            button.clicked.connect(
                lambda checked, name=name: self.parent.molecule_widget.set_background_colour(
                    ColourScheme[name].value, follow_theme=(name in THEMES)))
        button = QPushButton('Other...')
        i += 1
        colour_selection_layout.addWidget(button)
        button.clicked.connect(lambda: self.parent.molecule_widget.set_background_colour(
            QColorDialog.getColor(initial=QColor(*self.parent.molecule_widget.background_colour), parent=self,
                                  title='Choose background colour')))
        self.control_layout.add('Background', colour_selection)

        export_button = QPushButton('Export')
        self.control_layout.add('PDF', export_button)
        export_button.clicked.connect(lambda: self.parent.molecule_widget.scene.export_image())

        # self.control_layout.addStretch()

        # Added after the stretch above (not before the content), so that
        # showing/hiding it doesn't shift the rows above it -- see set_status().
        self.status_widget = QLabel('', alignment=Qt.AlignCenter)
        self.status_widget.setStyleSheet('color: orange;')
        # Long messages (eg. an exception string) must wrap within the panel's
        # existing width rather than stretch it -- self's size policy is Fixed
        # horizontally, which locks the panel to sizeHint(), so an unwrapped
        # long label would otherwise widen the whole window every time it
        # appeared. Word wrap alone still lets a label's own sizeHint prefer
        # a wide single-ish line; capping maximumWidth to whatever the rest of
        # the panel already needs (control_layout's sizeHint, now that every
        # row has been added) forces it to wrap within that instead.
        self.status_widget.setWordWrap(True)
        self.status_widget.setMaximumWidth(max(150, self.control_layout.sizeHint().width()))
        self.status_widget.setVisible(False)
        self.layout.addWidget(self.status_widget)


class MoleculeScene(QVTKRenderWindowInteractor):

    def __init__(self, parent=None):
        warn_if_opengl_unavailable(parent)
        QVTKRenderWindowInteractor.__init__(self, parent)
        self.renderer = vtkRenderer()
        self.renderer.AutomaticLightCreationOff()
        light_kit = vtkLightKit()
        light_kit.AddLightsToRenderer(self.renderer)
        light_kit.SetKeyLightWarmth(0.5)
        light_kit.SetKeyLightIntensity(0.9)
        # light_kit.SetKeyToFillRatio(2.0)
        self.GetRenderWindow().AddRenderer(self.renderer)
        self.SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        self.Initialize()

    def Add(self, source):
        if isinstance(source, vtkActor2D):
            self.renderer.AddViewProp(source)
        elif isinstance(source, vtkActor):
            self.renderer.AddActor(source)
        elif isinstance(source, vtkActorCollection):
            for actor in source:
                self.Add(actor)

    def Remove(self, source: vtkActor):
        self.renderer.RemoveActor(source)

    def SetBackground(self, r, g, b):
        self.renderer.SetBackground(r, g, b)

    def start(self):
        self.renderer.ResetCamera()
        self.GetRenderWindow().Render()
        self.Start()

    def export_image(self, filename: str = None):
        pdf_exporter = vtkGL2PSExporter()
        pdf_exporter.SetRenderWindow(self.GetRenderWindow())
        pdf_exporter.SetFileFormatToPDF()
        if filename is None:
            filename = os.path.splitext(QFileDialog.getSaveFileName(self, 'Export image', '', 'PDF (*.pdf)')[0])[0]
            if filename is None or filename == '':
                return
        pdf_exporter.SetFilePrefix(filename)
        renderer = self.GetRenderWindow().GetRenderers().GetFirstRenderer()
        background_rgb = tuple(round(c * 255) for c in renderer.GetBackground())
        pdf_exporter.Write()
        # vtkOpenGLGL2PSExporter always draws the background regardless of
        # DrawBackground (confirmed by VTK's own runtime warning) -- and,
        # for a 3D scene like this, the exported PDF turns out to contain
        # the whole rendered frame as a single embedded raster image, not
        # vector geometry with a separately-removable background rectangle
        # (GL2PS's vector capture only works with old fixed-function
        # OpenGL; VTK's modern OpenGL2 backend falls back to a raster
        # embed). Colour-key that image against the actual background
        # colour to build an alpha channel instead, and attach it as a
        # proper PDF soft mask.
        pdf_path = filename + '.pdf'
        if os.path.isfile(pdf_path):
            _make_pdf_background_transparent(pdf_path, background_rgb)


def _make_pdf_background_transparent(pdf_path, background_rgb, tol=10):
    """Make a GL2PS-exported PDF's background transparent.

    The exported PDF contains the whole rendered frame as a single embedded
    raster image (confirmed by inspecting a real export's content stream:
    just 'gs', 'q', 'cm', 'Do', 'Q' -- one image XObject scaled to cover the
    page, no vector background rectangle to strip). Colour-keys that image
    against `background_rgb` (an (r, g, b) tuple, 0-255) to build an 8-bit
    grayscale alpha channel -- background-coloured pixels (within `tol`)
    become transparent, everything else stays opaque -- and attaches it to
    the image XObject as a PDF soft mask (/SMask), which PDF viewers use to
    render per-pixel transparency for that image.

    Also declares the page as an isolated transparency group (/Group with
    /S /Transparency and /I true). Without this, some standalone PDF
    viewers (confirmed: macOS Preview, GIMP/poppler) still show an opaque
    white page background despite the image's own alpha being correct --
    they composite the page against an assumed opaque-white backdrop unless
    the page itself declares that its own backdrop should be treated as
    transparent. Other applications (confirmed: PowerPoint, Keynote) render
    the transparency correctly either way, apparently treating a
    single-image PDF more like importing a transparent picture regardless
    of this declaration.

    Best-effort: any exception, or no embedded image found on the page,
    leaves the PDF unchanged and returns False rather than risk corrupting
    the file.
    """
    try:
        with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
            page = pdf.pages[0]
            images = page.images
            if not images:
                return False
            _, raw_image_obj = next(iter(images.items()))
            pil_img = PdfImage(raw_image_obj).as_pil_image().convert('RGB')
            arr = np.array(pil_img)
            r, g, b = background_rgb
            mask = (
                    (np.abs(arr[:, :, 0].astype(int) - r) <= tol) &
                    (np.abs(arr[:, :, 1].astype(int) - g) <= tol) &
                    (np.abs(arr[:, :, 2].astype(int) - b) <= tol)
            )
            alpha = np.where(mask, 0, 255).astype(np.uint8)
            alpha_img = PILImage.fromarray(alpha, mode='L')

            smask_stream = pdf.make_stream(alpha_img.tobytes())
            smask_stream.Type = pikepdf.Name('/XObject')
            smask_stream.Subtype = pikepdf.Name('/Image')
            smask_stream.Width = alpha_img.width
            smask_stream.Height = alpha_img.height
            smask_stream.ColorSpace = pikepdf.Name('/DeviceGray')
            smask_stream.BitsPerComponent = 8

            raw_image_obj.SMask = smask_stream

            page.Group = pikepdf.Dictionary(
                Type=pikepdf.Name('/Group'),
                S=pikepdf.Name('/Transparency'),
                CS=pikepdf.Name('/DeviceRGB'),
                I=True,
            )

            pdf.save(pdf_path)
            return True
    except Exception:
        return False


class mySlider(QSlider):
    def __init__(self, parent=None):
        QSlider.__init__(self, parent)
        self.setMinimum(0)
        self.setMaximum(100)
        self.setOrientation(Qt.Horizontal)
        self.setStyleSheet("""
        mySlider::groove:horizontal {
border: 1px solid #bbb;
background: white;
height: 3px;
border-radius: 4px;
}

mySlider::sub-page:horizontal {
background: qlineargradient(x1: 0, y1: 0,    x2: 0, y2: 1,
    stop: 0 #66e, stop: 1 #bbf);
background: qlineargradient(x1: 0, y1: 0.2, x2: 1, y2: 1,
    stop: 0 #bbf, stop: 1 #55f);
border: 1px solid #777;
height: 10px;
border-radius: 4px;
}

mySlider::add-page:horizontal {
background: #fff;
border: 1px solid #777;
height: 10px;
border-radius: 4px;
}

mySlider::handle:horizontal {
background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
    stop:0 #eee, stop:1 #ccc);
border: 1px solid #777;
width: 13px;
margin-top: -2px;
margin-bottom: -2px;
border-radius: 4px;
}

mySlider::handle:horizontal:hover {
background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
    stop:0 #fff, stop:1 #ddd);
border: 1px solid #444;
border-radius: 4px;
}

mySlider::sub-page:horizontal:disabled {
background: #bbb;
border-color: #999;
}

mySlider::add-page:horizontal:disabled {
background: #eee;
border-color: #999;
}

mySlider::handle:horizontal:disabled {
background: #eee;
border: 1px solid #aaa;
border-radius: 4px;
}
        """)


class MolecularModel(vtkActorCollection):
    r"""
    A collection of VTK Actors containing a representation of a molecular model. Always represented are the nuclei and connecting bonds; an optional additional Actor is a contour of an orbital or other data.
    """

    def __init__(self, source: dict | CubeData | str | list[str],
                 radius_scale: float = 0.4, bond_radius: float = .15,
                 bond_colour: tuple[float, float, float] = (1.0, 1.0, 1.0),
                 contour_value: float = .1,
                 contour_colours: list[tuple[float, float, float]] = [(1.0, 0.0, 0.0), (0.0, 0.0, 1.0)],
                 contour_opacity: float = 0.7):
        """

        :param source:  Either a list of atoms represented as a dict with keys atomic_number, charge, xyz, the latter being a tuple of floats, or a CubeData object, or an xyz represented as a list of lines, or a string, or a path to an xyz file ending in .xyz.
        :param radius_scale: How much to scale the covalent radii of atoms for drawing their representative sphere.
        :param bond_radius: Radius of the cylinders representing bonds.
        :param contour_value:
        :param contour_colours:
        :param contour_opacity:
        """
        source_ = source
        if isinstance(source, str):
            source_ = xyz_to_atoms(source)
        if isinstance(source, Structure):
            source_ = source.atoms
        self.geometry = GeometryActorCollection(source_, radius_scale=radius_scale, bond_radius=bond_radius,
                                                bond_colour=bond_colour)
        for item in self.geometry:
            self.AddItem(item)

        if isinstance(source_, CubeData):
            contour_value = settings['contour_value']
            contour_opacity = settings['contour_opacity']
            self.contour = CubeActor(source, contour_value=contour_value, colours=contour_colours,
                                     opacity=contour_opacity)
            self.AddItem(self.contour)

    @property
    def contour_value(self):
        return self.contour.contour_value

    @contour_value.setter
    def contour_value(self, value):
        self.contour.contour_value = value

    @property
    def opacity(self):
        return self.contour.opacity

    @opacity.setter
    def opacity(self, value: float):
        self.contour.opacity = value

    def set_contour_opacity(self, opacity: float):
        self.contour.opacity = opacity

    def set_contour_value(self, value: float):
        self.contour.contour_value = value


class NucleiActor(vtkActor):
    def __init__(self, source: list[dict] | CubeData, atomic_number=None, radius_scale=.5, bond_radius=.1):
        vtkActor.__init__(self)
        self.radius_scale = radius_scale
        self.atomic_number = atomic_number
        self.set_source(source)

    def update_data(self, source: list[dict] | CubeData):
        if isinstance(source, CubeData):
            self.update_data(source.atoms)
            return
        filtered_xyz = [atom['xyz'] for atom in source
                        if self.atomic_number is None or atom['atomic_number'] == self.atomic_number]
        if hasattr(self, 'points') and self.points.GetNumberOfPoints() == len(filtered_xyz):
            # Same atom count for this element as before (the normal case during
            # vibrational-mode animation, where only positions change) -- move the
            # existing points in place rather than handing the glyph filter a brand new
            # input polydata (and forcing a full GPU re-upload) every frame.
            for i, xyz in enumerate(filtered_xyz):
                self.points.SetPoint(i, xyz)
            self.points.Modified()
        else:
            self.points = vtkPoints()
            for xyz in filtered_xyz:
                self.points.InsertNextPoint(xyz)
            polydata = vtkPolyData()
            polydata.SetPoints(self.points)
            self.glyph.SetInputData(polydata)
        self.glyph.Update()

    # Full resolution (~20000 triangles/sphere): used whenever not animating, including
    # for a static-structure image export, where quality matters and cost is paid once.
    STATIC_SPHERE_RESOLUTION = 100

    def set_source(self, source: list[dict] | CubeData):
        angstrom = ANGSTROM_TO_BOHR
        # vtkGlyph3D fully regenerates its whole output mesh from scratch on every
        # Update() -- it has no notion of "only positions changed" -- so during
        # vibrational-mode animation, where every atom moves every frame, sphere
        # resolution directly sets the dominant per-frame cost (confirmed: ~5-10ms per
        # element per frame at resolution 100, vs ~0.2-0.4ms at resolution 20). Kept
        # high here by default; set_sphere_resolution() below drops it while animating
        # and restores it afterwards (see MoleculeDisplay._start/_stop_vibration_animation).
        self.sphere_source = vtkSphereSource(phi_resolution=self.STATIC_SPHERE_RESOLUTION,
                                             theta_resolution=self.STATIC_SPHERE_RESOLUTION)
        self.sphere_source.SetRadius(0.2)
        if self.atomic_number is not None:
            self.sphere_source.SetRadius(self.radius_scale * angstrom * covalent_radii[self.atomic_number])
        self.glyph = vtkGlyph3D()
        self.glyph.SetSourceConnection(self.sphere_source.GetOutputPort())
        mapper = vtkPolyDataMapper()
        self.update_data(source)
        mapper.SetInputConnection(self.glyph.GetOutputPort())
        self.SetMapper(mapper)
        self.GetProperty().SetColor(vtkNamedColors().GetColor3d('Salmon'))
        if self.atomic_number is not None:
            self.GetProperty().SetColor(colors.cpk_colors[self.atomic_number])
        self.SetOrigin(0.0, 0.0, 0.0)

    def set_sphere_resolution(self, resolution: int):
        self.sphere_source.SetPhiResolution(resolution)
        self.sphere_source.SetThetaResolution(resolution)


class NucleusLabelsActor(vtkActor2D):
    def __init__(self, source: list[dict] | CubeData, radius_scale=.5, bond_radius=.1):
        vtkActor2D.__init__(self)
        self.radius_scale = radius_scale
        self.set_source(source)

    def set_source(self, source: list[dict] | CubeData):
        if isinstance(source, CubeData):
            self.set_source(source.atoms)
            return
        polydata = atoms_to_polydata(source)
        labels = vtkStringArray(name='labels')
        labels.SetNumberOfValues(len(source))
        for i, atom in enumerate(source):
            labels.SetValue(i, periodic_table[atom['atomic_number'] - 1] + str(i + 1))
        polydata.GetPointData().AddArray(labels)
        sizes = vtkIntArray(name='sizes')
        sizes.SetNumberOfValues(len(source))
        for i, atom in enumerate(source):
            sizes.SetValue(i, 1)
        polydata.GetPointData().AddArray(sizes)
        point_set_to_label_hierarchy_filter = vtkPointSetToLabelHierarchy(
            label_array_name='labels',
            size_array_name='sizes',
        )
        point_set_to_label_hierarchy_filter.SetInputData(polydata)

        # Label colour needs to survive being drawn over any CPK sphere
        # colour (red, white, grey, and others -- but never a dark colour).
        # vtkLabelPlacementMapper takes its text colour from the
        # vtkTextProperty attached to the hierarchy filter, NOT from this
        # actor's own vtkProperty2D -- so a plain self.GetProperty().SetColor()
        # here (as previously attempted) has no visible effect and the text
        # always renders in VTK's default white. Instead, give the text
        # property a dark, semi-transparent background box behind black
        # text: since atom colours are never dark, this halo is legible
        # against any sphere colour without having to guess a single "safe"
        # foreground colour.
        text_property = vtkTextProperty()
        text_property.SetColor(0.0, 0.0, 0.0)
        text_property.SetBackgroundColor(1.0, 1.0, 1.0)
        text_property.SetBackgroundOpacity(0.75)
        text_property.SetBold(True)
        point_set_to_label_hierarchy_filter.SetTextProperty(text_property)

        mapper = vtkLabelPlacementMapper()
        mapper.SetInputConnection(point_set_to_label_hierarchy_filter.GetOutputPort())
        self.SetMapper(mapper)

    def update(self, source: list[dict] | CubeData):
        self.set_source(source)


def atoms_to_polydata(atoms: list[dict], atomic_number=None) -> vtkPolyData:
    points = vtkPoints()
    for i, atom in enumerate(atoms):
        if atomic_number is not None and atom['atomic_number'] != atomic_number:
            continue
        points.InsertNextPoint(atom['xyz'])
    polydata = vtkPolyData()
    polydata.SetPoints(points)
    return polydata


#: Largest H-H distance, in Angstrom, that is still drawn as a bond (H2 is 0.74; H...H within CH2, NH3, H2O is over 1.4).
HYDROGEN_PAIR_BOND_LIMIT = 1.0


def bonded_pairs(atoms: list[dict]) -> list[tuple[int, int]]:
    r"""The pairs (i, j), i > j, of atoms that are close enough to be drawn as bonded: closer than
    1/0.9 times the sum of their covalent radii. The covalent radius of hydrogen is too small for that to
    include H2 at its equilibrium bond length, so a pair of hydrogens is bonded when closer than
    `HYDROGEN_PAIR_BOND_LIMIT` (Angstrom) if that is more generous."""
    if len(atoms) < 2:
        return []
    xyz = np.array([atom['xyz'] for atom in atoms], dtype=float)
    radii = np.array([covalent_radii[atom['atomic_number']] for atom in atoms], dtype=float)
    distance = np.linalg.norm(xyz[:, None, :] - xyz[None, :, :], axis=-1)
    limit = (radii[:, None] + radii[None, :]) / 0.9
    hydrogen = np.array([atom['atomic_number'] == 1 for atom in atoms])
    limit = np.where(hydrogen[:, None] & hydrogen[None, :], np.maximum(limit, HYDROGEN_PAIR_BOND_LIMIT), limit)
    bonded = distance / ANGSTROM_TO_BOHR < limit
    i, j = np.nonzero(np.tril(bonded, -1))
    return [(int(a), int(b)) for a, b in zip(i, j)]


class BondActorCollection(vtkActorCollection):
    def __init__(self, source: list[dict] | CubeData, bond_radius=.3, bond_colour=(1.0, 1.0, 1.0)):
        self.bond_colour = bond_colour
        self.bond_radius = bond_radius
        self.set_source(source)

    def set_source(self, source: list[dict] | CubeData):
        if isinstance(source, CubeData):
            self.set_source(source.atoms)
            return
        # Bonds are stored as atom indices, not the atom dicts themselves, so that
        # update() can move them to follow a new (distinct) list of atom coordinates
        # -- eg an animation frame -- while keeping the connectivity computed here.
        # An actor, once made for a pair of atoms, is kept (hidden when the atoms are not bonded)
        # and reused if they become bonded again.
        self.bonds = []
        self.actors = {}
        self.atoms = source
        self._connect(bonded_pairs(source))

    def _connect(self, pairs: list[tuple[int, int]]) -> list:
        r"""Show the bonds between `pairs` of atoms (positioned from self.atoms), hiding any others.
        Returns the actors newly made."""
        new_actors = []
        wanted = set(pairs)
        for key, actor in self.actors.items():
            actor.SetVisibility(key in wanted)
        self.bonds = []
        for i, j in pairs:
            actor = self.actors.get((i, j))
            if actor is None:
                actor = BondActor(self.atoms[i]['xyz'], self.atoms[j]['xyz'], radius=self.bond_radius,
                                  colour=self.bond_colour)
                self.actors[(i, j)] = actor
                self.AddItem(actor)
                new_actors.append(actor)
            self.bonds.append((i, j, actor))
        return new_actors

    def update(self, source: list[dict] | CubeData, reconnect: bool = False) -> list:
        r"""Move the bonds to follow new atomic coordinates. With `reconnect`, the connectivity is evaluated
        afresh for the new geometry, so that bonds form and break; the actors newly made for this
        are returned, for the caller to add to the scene."""
        if isinstance(source, CubeData):
            return self.update(source.atoms, reconnect)
        self.atoms = source
        new_actors = self._connect(bonded_pairs(source)) if reconnect else []
        for i, j, actor in self.bonds:
            actor.update(source[i]['xyz'], source[j]['xyz'])
        return new_actors


class CubeActor(vtkActor):
    def __init__(self, cube_data: CubeData, contour_value: float = .05,
                 colours: list[tuple[float, float, float]] = [(1.0, 0.0, 0.0), (0.0, 0.0, 1.0)], opacity: float = 0.7):
        vtkActor.__init__(self)
        self.SetMapper(vtkPolyDataMapper())
        self._contour_value = contour_value
        self.cube(cube_data)
        self.colours = colours
        self.opacity = opacity

    def cube(self, cube_data: CubeData):
        self.contour_filter = vtkContourFilter()
        self.contour_filter.SetInputData(create_vtk_image_data(cube_data))
        self.update_contour_value()
        self.SetOrigin(0.0, 0.0, 0.0)

    def update_contour_value(self):
        self.contour_filter.GenerateValues(2, [-self.contour_value, self.contour_value])
        self.contour_filter.Update()
        self.GetMapper().SetInputConnection(self.contour_filter.GetOutputPort())

    @property
    def opacity(self, value: float = None):
        if value is not None:
            self.GetProperty().SetOpacity(value)
        return self.GetProperty().GetOpacity()

    @opacity.setter
    def opacity(self, value: float):
        self.GetProperty().SetOpacity(value)

    @property
    def contour_value(self, value: float = None):
        if value is not None:
            self._contour_value = value
            self.update_contour_value()
        return self._contour_value

    @contour_value.setter
    def contour_value(self, value: float):
        self._contour_value = value
        self.update_contour_value()

    @property
    def colours(self, value: list[tuple[float, float, float]] = None):
        if value is not None:
            self._colours = value
            self.update_colours()
        return self._colours

    @colours.setter
    def colours(self, value: list[tuple[float, float, float]]):
        self._colours = value
        self.update_colours()

    def update_colours(self):
        color_tf = vtkColorTransferFunction()
        color_tf.AddRGBPoint(-0.000000001, *self.colours[0])
        if len(self.colours) > 1:
            color_tf.AddRGBPoint(0.000000001, *self.colours[1])
        self.GetMapper().SetLookupTable(color_tf)


def create_vtk_image_data(cube_data: CubeData) -> vtkImageData:
    vtk_image_data = vtkImageData()
    vtk_image_data.SetDimensions(*cube_data.dimensions)
    if np.any(cube_data.cells != np.diagflat(np.diagonal(cube_data.cells))):
        raise ValueError('Rotated or non-orthogonal cells not yet supported')
    vtk_image_data.SetSpacing(*np.diagonal(cube_data.cells))
    vtk_image_data.SetOrigin(*cube_data.origin)
    scalars = vtkFloatArray()
    scalars.SetName(cube_data.title[0])
    data = np.asfortranarray(cube_data.data)
    scalars.SetNumberOfValues(cube_data.data.size)
    i = 0
    for iz in range(cube_data.dimensions[2]):
        for iy in range(cube_data.dimensions[1]):
            for ix in range(cube_data.dimensions[0]):
                scalars.SetValue(i, data[ix, iy, iz])
                i += 1

    # for i, val in enumerate(data.flatten()):
    #     scalars.SetValue(i, val)
    vtk_image_data.GetPointData().SetScalars(scalars)
    return vtk_image_data


class GeometryActorCollection(vtkActorCollection):
    def __init__(self, source: dict | CubeData, atomic_number=None, radius_scale=.5, bond_radius=.1,
                 bond_colour=(1.0, 1.0, 1.0)):
        geom = source.atoms if isinstance(source, CubeData) else source
        assert isinstance(geom, list)
        vtkActorCollection.__init__(self)
        for atomic_number in {d['atomic_number'] for d in geom}:
            self.AddItem(NucleiActor(source, atomic_number=atomic_number, radius_scale=radius_scale))
        self.bond_actor_collection = BondActorCollection(source, bond_radius=bond_radius, bond_colour=bond_colour)
        for actor in self.bond_actor_collection:
            self.AddItem(actor)
        if False:
            geom2 = [d for d in geom]
            for d in geom2:
                d['xyz'] = [d['xyz'][i] * 1.5 for i in range(3)]
            self.update(geom2)

    def update(self, source: dict | CubeData, reconnect: bool = False) -> list:
        r"""Move the nuclei and bonds to new atomic coordinates; see BondActorCollection.update() for
        `reconnect`. Returns any bond actors newly made, which are also added to this collection."""
        geom = source.atoms if isinstance(source, CubeData) else source
        for item in self:
            if isinstance(item, NucleiActor):
                item.update_data(geom)
        new_actors = []
        if hasattr(self, 'bond_actor_collection'):
            new_actors = self.bond_actor_collection.update(geom, reconnect)
        for actor in new_actors:
            self.AddItem(actor)
        return new_actors

    def set_sphere_resolution(self, resolution: int):
        for item in self:
            if isinstance(item, NucleiActor):
                item.set_sphere_resolution(resolution)


class BondActor(vtkActor):
    def __init__(self, startPoint: list[int], endPoint: list[int], radius: float = 1.0,
                 resolution: int = 30, colour=(1.0, 1.0, 1.0)):
        vtkActor.__init__(self)
        self.GetProperty().SetColor(colour)
        self.radius = radius
        self.resolution = resolution
        # A single unit cylinder (radius 1, height 1) is built once and reused for the
        # actor's lifetime; update() repositions/resizes it purely via the actor's own
        # vtkUserTransform, never touching the mesh. This matters for vibrational-mode
        # animation, where update() runs every frame: the previous approach rebuilt the
        # cylinder source, transform filter and mapper from scratch each call, forcing a
        # full geometry re-upload to the GPU per bond per frame -- the dominant cause of
        # animation jank. Moving the per-frame work to a small transform matrix update
        # instead is orders of magnitude cheaper.
        cylinder_source = vtkCylinderSource()
        cylinder_source.SetResolution(resolution)
        cylinder_source.SetRadius(1.0)
        cylinder_source.SetHeight(1.0)
        mapper = vtkPolyDataMapper()
        mapper.SetInputConnection(cylinder_source.GetOutputPort())
        self.SetMapper(mapper)
        self.user_transform = vtkTransform()
        self.SetUserTransform(self.user_transform)
        self.update(startPoint, endPoint)

    def update(self, startPoint: list[int], endPoint: list[int]):
        set_bond_transform(self.user_transform, startPoint, endPoint, radius=self.radius)


def set_bond_transform(transform: vtkTransform, startPoint: list[int], endPoint: list[int], radius: float = 1.0):
    """
    Set `transform` (mutated in place) to place a unit cylinder (radius 1, height 1,
    centred on the origin, axis along Y) so that it joins startPoint to endPoint with
    the given radius. Adapted from
    https://examples.vtk.org/site/Python/GeometricObjects/OrientedCylinder, which built
    a fresh vtkPolyDataMapper for this each call; here the same maths instead updates an
    existing vtkTransform, so it can be called every animation frame cheaply.
    """
    # Compute a basis
    normalizedX = [0] * 3
    normalizedY = [0] * 3
    normalizedZ = [0] * 3

    # The X axis is a vector from start to end
    vtkMath.Subtract(endPoint, startPoint, normalizedX)
    length = vtkMath.Norm(normalizedX)
    vtkMath.Normalize(normalizedX)

    # The Z axis is an arbitrary vector cross X
    arbitrary = [0] * 3
    rng = vtkMinimalStandardRandomSequence()
    rng.SetSeed(8775070)  # For testing.
    for i in range(0, 3):
        rng.Next()
        arbitrary[i] = rng.GetRangeValue(-10, 10)
    vtkMath.Cross(normalizedX, arbitrary, normalizedZ)
    vtkMath.Normalize(normalizedZ)

    # The Y axis is Z cross X
    vtkMath.Cross(normalizedZ, normalizedX, normalizedY)
    matrix = vtkMatrix4x4()

    # Create the direction cosine matrix
    matrix.Identity()
    for i in range(0, 3):
        matrix.SetElement(i, 0, normalizedX[i])
        matrix.SetElement(i, 1, normalizedY[i])
        matrix.SetElement(i, 2, normalizedZ[i])

    # Apply the transforms
    transform.Identity()
    transform.Translate(startPoint)  # translate to starting point
    transform.Concatenate(matrix)  # apply direction cosines
    transform.RotateZ(-90.0)  # align cylinder to x axis
    transform.Scale(radius, length, radius)  # scale to bond radius and length
    transform.Translate(0, .5, 0)  # translate to start of cylinder


def xyz_to_atoms(xyz: str | list[str]):
    angstrom = ANGSTROM_TO_BOHR
    if isinstance(xyz, str) and xyz.endswith('.xyz'):
        try:
            with open(xyz, 'r') as f:
                return xyz_to_atoms(f.readlines())
        except:
            pass
    if isinstance(xyz, str):
        return xyz_to_atoms(xyz.splitlines())
    assert isinstance(xyz, list)
    atoms = []
    for line in xyz[2:]:
        line = line.strip().split()
        element = line[0]
        atomic_number = chemical_symbols.index(element) + 0
        atoms.append({'atomic_number': atomic_number, 'charge': atomic_number,
                      'xyz': tuple([float(line[k + 1]) * angstrom for k in range(3)])})
    return atoms
