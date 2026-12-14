"""How a job's state is described to the user, how to find what went wrong when it fails, and how to tell the user,
who may be looking at another window or application, that it has finished."""
import logging
import re

try:
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
except ImportError:
    try:
        from PyQt6.QtCore import QTimer
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
    except ImportError:
        from PyQt5.QtCore import QTimer
        from PyQt5.QtGui import QIcon
        from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

logger = logging.getLogger(__name__)

#: What each status that sjef reports is called in the status line
STATUS_WORDS = {
    'waiting': 'queued',
    'running': 'running',
    'completed': 'finished',
    'failed': 'FAILED - see the first error in the output',
    'killed': 'stopped',
    'unevaluated': 'not yet run',
}

ACTIVE = ('running', 'waiting')
#: The states in which a job that was active has ended
ENDED = ('completed', 'failed', 'killed')

FAILED_COLOUR = '#c0392b'


def status_words(status: str) -> str:
    return STATUS_WORDS.get(status, status)


def first_error(text: str):
    r"""Where the first error is in Molpro output.

    Molpro marks an error with a line beginning ``? Error`` followed by more lines beginning ``?`` that say what and where.
    Warnings begin the same way and are only reported if there is nothing worse.

    :return: the (first, last) line numbers, counting from 0, of the first run of lines beginning ``?``
      that contains an error, or failing that a warning; None if there is none.
    """
    lines = text.splitlines()
    runs = []
    start = None
    for number, line in enumerate(lines + ['']):
        if re.match(r'\s*\?', line):
            if start is None:
                start = number
        elif start is not None:
            runs.append((start, number - 1))
            start = None
    for first, last in runs:
        if any(re.match(r'\s*\?\s*error', line, re.IGNORECASE) or re.search(r'\bError\b', line)
               for line in lines[first:last + 1]):
            return first, last
    for first, last in runs:
        if not all(re.match(r'\s*\?\s*warning', line, re.IGNORECASE) for line in lines[first:last + 1]):
            return first, last
    return None


def notifications_enabled() -> bool:
    from .settings import settings
    value = settings['notify_when_job_ends'] if 'notify_when_job_ends' in settings else True
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


class JobNotifier:
    r"""Tells the user that a job has ended when they are not looking at its window: it asks for attention in the way the
    desktop does (bouncing the Dock icon on macOS, flashing the taskbar button on Windows and most Linux desktops), and
    shows a notification where the desktop supports them."""

    #: How long the notification icon stays in the menu bar or tray, for the notification to be shown from it
    TRAY_DURATION_MS = 10000

    def __init__(self):
        self._tray = None

    def notify(self, window, title: str, message: str, failed: bool = False) -> bool:
        r"""Do nothing, and return False, if the window is the one the user is looking at."""
        if window.isActiveWindow():
            return False
        QApplication.alert(window, 0 if failed else 3000)  # until looked at, for a failure
        self._show_message(title, message, failed)
        return True

    def _show_message(self, title, message, failed):
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
                return
            if self._tray is None:
                icon = QApplication.windowIcon()
                if icon.isNull():
                    icon = QIcon()
                self._tray = QSystemTrayIcon(icon)
            self._tray.show()
            self._tray.showMessage(title, message,
                                   QSystemTrayIcon.Critical if failed else QSystemTrayIcon.Information,
                                   self.TRAY_DURATION_MS)
            QTimer.singleShot(self.TRAY_DURATION_MS, self._tray.hide)
        except Exception:
            logger.debug('Could not show a notification', exc_info=True)
