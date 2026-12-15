import pathlib
import os
import platform
import sys
import time

_START = time.perf_counter()  # for the timings of the start-up phases, logged in main()

from ._paths import app_root

# The frozen Windows app is started from a console window, which is only freed in main(), once the (large) Qt and
# VTK imports below have been done. On the first start after installation those can take a long time, since Windows
# has to scan every newly installed file, so tell the user that this is expected. This is printed before anything
# else is imported. After the first start the files are cached and the console is gone in a few seconds.
if hasattr(sys, '_MEIPASS') and platform.uname().system == 'Windows':
    try:
        print('Starting iMolpro...\n\n'
              'The first start after installation can take a minute or more, while Windows checks the newly\n'
              'installed files. This is expected, and later starts are much faster.\n\n'
              'Please wait: this window will close, and the iMolpro window will appear.', flush=True)
    except Exception:  # no usable console, so nobody to tell
        pass

# This must run before importing any iMolpro submodule that transitively
# imports pymolpro/pysjef (.Chooser, .ProjectWindow, .WindowManager below):
# the compiled sjef library appears to resolve/cache PATH-dependent state
# (eg where to find the bundled Molpro executable) the first time it's
# touched, so a PATH fixup applied any later -- even at the top of main(),
# let alone per-window in ProjectWindow.ensure_local_molpro() -- arrives too
# late to take effect. Symptom when it's too late: job submission fails with
# (on Windows) "CreateProcess failed: The system cannot find the path
# specified" even though os.environ['PATH'] itself, inspected afterwards,
# looks correct.
try:
    if platform.uname().system == 'Windows':
        os.environ['PATH'] = str(app_root()) + os.pathsep + os.environ['PATH']
        if 'CONDA_PREFIX' not in os.environ:
            os.environ['CONDA_PREFIX'] = str(app_root())
        os.environ['PATH'] = str(pathlib.Path(os.environ['CONDA_PREFIX']) / 'bin') + os.pathsep + os.environ['PATH']
    elif 'PATH' in os.environ and 'SHELL' in os.environ:
        os.environ['PATH'] = os.popen(os.environ['SHELL'] + " -l -c 'echo $PATH'").read().strip() + os.pathsep + \
                             os.environ['PATH']  # make PATH just as if running from shell
    molpro_bin = app_root() / 'molpro' / 'bin'
    if molpro_bin.is_dir():
        s = str(molpro_bin)
        if s not in os.environ.get('PATH', '').split(os.pathsep):
            # Append, so that a full Molpro installed elsewhere on PATH
            # (eg /usr/local/bin) takes precedence over the embedded teaching version
            os.environ['PATH'] = os.environ.get('PATH', '') + os.pathsep + s
except Exception as _e:
    # Too early for a QMessageBox (no QApplication yet) -- this mirrors the
    # equivalent fallback that used to live in main(), just downgraded to a
    # plain stderr print since it can no longer show a dialog here.
    print(f'Error in setting PATH: {_e}', file=sys.stderr)

try:
    from PySide6.QtCore import QEvent, qInstallMessageHandler, QtMsgType
    from PySide6.QtWidgets import QApplication, QWidget, QPushButton
except ImportError:
    try:
        from PyQt6.QtCore import QEvent, qInstallMessageHandler, QtMsgType
        from PyQt6.QtWidgets import QApplication, QWidget, QPushButton
    except ImportError:
        from PyQt5.QtCore import QEvent, qInstallMessageHandler, QtMsgType
        from PyQt5.QtWidgets import QApplication, QWidget, QPushButton

try:
    QEvent_Type = QEvent.Type
except:
    QEvent_Type = QEvent

from .Chooser import Chooser
from .ProjectWindow import ProjectWindow
from .WindowManager import WindowManager
import logging

from .utilities import writable_directory
from .settings import settings

_IMPORTED = time.perf_counter()


OPENABLE_EXTENSIONS = ['.molpro', '.out', '.inp', '.xml']


def openable_path(path):
    """The path of a file-open request if iMolpro can open it, otherwise None.

    Qt 6.11 and later give the path of a directory, such as a .molpro project, with a trailing slash, which
    would hide its extension, so the path is normalised first.
    """
    path = os.path.normpath(path)
    return path if os.path.splitext(path)[1] in OPENABLE_EXTENSIONS else None


def main():
    class App(QApplication):
        def event(self, e):
            if e.type() == QEvent_Type.FileOpen and openable_path(e.file()):
                window_manager.register(ProjectWindow(openable_path(e.file()), window_manager))
            else:
                return super().event(e)
            return True

    logger = logging.getLogger(__name__)
    log_level = logging.INFO
    if 'LOGGING_LEVEL' in os.environ and os.environ['LOGGING_LEVEL'] == 'NOTSET': log_level = logging.NOTSET
    if 'LOGGING_LEVEL' in os.environ and os.environ['LOGGING_LEVEL'] == 'DEBUG': log_level = logging.DEBUG
    if 'LOGGING_LEVEL' in os.environ and os.environ['LOGGING_LEVEL'] == 'INFO': log_level = logging.INFO
    if 'LOGGING_LEVEL' in os.environ and os.environ['LOGGING_LEVEL'] == 'WARNING': log_level = logging.WARNING
    if 'LOGGING_LEVEL' in os.environ and os.environ['LOGGING_LEVEL'] == 'ERROR': log_level = logging.ERROR
    if 'LOGGING_LEVEL' in os.environ and os.environ['LOGGING_LEVEL'] == 'CRITICAL': log_level = logging.CRITICAL
    if hasattr(sys, '_MEIPASS'):
        tmpdir = writable_directory()
        filename = str(tmpdir / 'iMolpro.log')
        if os.path.exists(filename):
            os.remove(filename)
        logging.basicConfig(filename=filename,
                            level=log_level,
                            format='%(asctime)s %(levelname)-8s %(name)s %(funcName)s() %(pathname)s:%(lineno)d %(message)s',
                            datefmt='%Y-%m-%d %H:%M:%S')
        sys.stdout = open(str(tmpdir / 'iMolpro.stdout'), 'w')
        sys.stderr = open(str(tmpdir / 'iMolpro.stderr'), 'w')
    else:
        logging.basicConfig(level=log_level,
                            format='%(asctime)s %(levelname)-8s %(name)s %(funcName)s() %(pathname)s:%(lineno)d %(message)s',
                            datefmt='%Y-%m-%d %H:%M:%S')
    logger.debug('iMolpro starting...')

    def phase(name):
        logger.debug(f'start-up: {name} at {time.perf_counter() - _START:.1f} s since the start of __main__')

    logger.debug(f'start-up: imports took {_IMPORTED - _START:.1f} s')
    from . import registry_warmup
    registry_warmup.start()
    logger.debug(f'PATH={os.environ.get("PATH", "")}')

    if platform.uname().system == 'Linux':
        if 'FONTCONFIG_PATH' not in os.environ:
            os.environ['FONTCONFIG_PATH'] = '/etc/fonts'
        if 'FONTCONFIG_FILE' not in os.environ:
            os.environ['FONTCONFIG_FILE'] = '/etc/fonts/fonts.conf'
        if 'QT_QPA_PLATFORM' not in os.environ:
            # VTK's OpenGL rendering (vtkXOpenGLRenderWindow) is Xlib-based
            # and does raw X11 window calls; under Qt's native Wayland
            # platform plugin there is no X11 window for it to get a handle
            # to at all, causing a fatal X11 protocol error (BadWindow) the
            # moment a VTK-containing window is opened. Forcing xcb runs
            # through XWayland instead, like a normal X11 app, which VTK's
            # X11 backend can actually interoperate with.
            os.environ['QT_QPA_PLATFORM'] = 'xcb'

    if platform.uname().system == 'Windows' and os.environ.get('IMOLPRO_KEEP_CONSOLE') != '1':
        import ctypes
        import ctypes.wintypes

        console_window = ctypes.windll.kernel32.GetConsoleWindow()
        if console_window:
            process_id = ctypes.windll.kernel32.GetCurrentProcessId()
            console_process_id = ctypes.wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(console_window, ctypes.byref(console_process_id))
            console_process_id = console_process_id.value
            if process_id == console_process_id:
                # Free the console entirely rather than just minimising it.
                # sys.stdout/sys.stderr are already redirected to log files
                # above, so iMolpro has no further use for this console --
                # and leaving the process attached to it (even minimised)
                # is a plausible source of unexpected behaviour in spawned
                # child processes (e.g. the MSYS2-based nohup/bash used for
                # local job submission), which was only ever observed when
                # this console was freshly auto-allocated (a double-clicked
                # frozen exe with no parent terminal to inherit from) and
                # not when launched from an existing terminal.
                ctypes.windll.kernel32.FreeConsole()

    # Suppress a known-benign Qt/Windows cosmetic warning
    # ("QWindowsWindow::setGeometry: Unable to set geometry...") that Qt
    # logs whenever it has to adjust a *native* child widget's geometry
    # (e.g. a QSplitter promoted to a native window by containing VTK/
    # OpenGL content) to fit Windows' own constraints. This is an internal
    # Qt layout/platform interaction, unrelated to and unaffected by any
    # application-level window sizing -- harmless, but noisy on every
    # startup. Append to any existing rules rather than overwriting them.
    existing_qt_logging_rules = os.environ.get('QT_LOGGING_RULES', '')
    qpa_window_suppression = 'qt.qpa.window=false'
    os.environ['QT_LOGGING_RULES'] = (
        existing_qt_logging_rules + ';' + qpa_window_suppression
        if existing_qt_logging_rules else qpa_window_suppression
    )

    phase('before QApplication')
    app = App(sys.argv)
    phase('QApplication created')
    # Let Tab reach every control (combo boxes, buttons, check boxes), not only text fields as macOS
    # would by default, so that the whole interface can be driven from the keyboard
    try:
        from PySide6.QtCore import Qt as _Qt
        app.styleHints().setTabFocusBehavior(_Qt.TabFocusBehavior.TabFocusAllControls)
    except Exception:
        logger.debug('could not set the tab focus behaviour', exc_info=True)
    from .dialog_keys import ComboBoxReturnOpens, UndoRouting
    app._combo_box_return_opens = ComboBoxReturnOpens(app)
    app.installEventFilter(app._combo_box_return_opens)
    app._undo_routing = UndoRouting(app)
    app.installEventFilter(app._undo_routing)

    # QT_LOGGING_RULES above cannot actually suppress the
    # QWindowsWindow::setGeometry warning: qCWarning-level messages are
    # always emitted regardless of category rules (only qCDebug/qCInfo can
    # be filtered that way). Install a message handler to filter it
    # directly instead, passing every other message through unchanged.
    _default_qt_message_handler = qInstallMessageHandler(None)

    def _filtering_qt_message_handler(msg_type, context, message):
        if 'QWindowsWindow::setGeometry: Unable to set geometry' in message:
            return
        if _default_qt_message_handler is not None:
            _default_qt_message_handler(msg_type, context, message)
        else:
            print(message, file=sys.stderr)

    qInstallMessageHandler(_filtering_qt_message_handler)

    from .theme import apply_theme, detect_system_theme
    default_theme = settings['theme'] if 'theme' in settings else detect_system_theme(app)
    theme_name = os.environ.get('IMOLPRO_THEME', default_theme)
    apply_theme(app, theme_name)
    if platform.uname().system == 'Windows':
        font = app.font()
        font.setPointSize(7)
        app.setFont(font)

    phase('theme applied')
    window_manager = WindowManager()
    chooser = Chooser(window_manager)
    chooser.quitButton.clicked.connect(app.quit)
    window_manager.set_empty_action(chooser.activate)
    window_manager.set_full_action(chooser.hide)

    phase('chooser built')
    for arg in sys.argv[1:]:
        window_manager.register(ProjectWindow(arg, window_manager))

    phase('entering the event loop')
    app.exec()
    logger.debug('... iMolpro stopping')


if __name__ == '__main__':
    main()
