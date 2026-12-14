import pathlib

try:
    from PySide6.QtCore import QTimer, Signal as pyqtSignal
    from PySide6.QtWidgets import QLabel
except ImportError:
    try:
        from PyQt6.QtCore import QTimer, pyqtSignal
        from PyQt6.QtWidgets import QLabel
    except ImportError:
        from PyQt5.QtCore import QTimer, pyqtSignal
        from PyQt5.QtWidgets import QLabel

from .job_state import status_words, FAILED_COLOUR
from .project import Project


class StatusBar(QLabel):
    #: The status of the run being shown has changed, from the first argument to the second. The first is empty if
    #: this is the first time the status is seen, or the run being shown has changed, since then it is not a change
    #: that happened while the job was being watched.
    status_changed = pyqtSignal(str, str, name='statusChanged')

    def __init__(self, project: Project, run_actions: list, kill_actions: list, latency=1000, run_lock=None):
        super().__init__()
        self.project = project
        self.run_actions = run_actions
        self.kill_actions = kill_actions
        # Held by ProjectWindow while a job submission is running on a background thread, so
        # this timer-driven refresh doesn't call into the (not known to be thread-safe) sjef
        # project object concurrently with that submission.
        self.run_lock = run_lock
        self._seen = None  # (run directory, status) at the last refresh
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.start(latency)

    def forget_status(self):
        r"""Treat the next status as the first seen, eg once something that is to hear about it is connected."""
        self._seen = None

    def refresh(self):
        if self.run_lock is not None and not self.run_lock.acquire(blocking=False):
            return
        try:
            status = self.project.status
            self.setText('Status: ' + ('run ' + pathlib.Path(
                self.project.filename()).stem + ' ' if self.project.filename() != self.project.filename(
                run=-1) else '') + status_words(status))
            self.setStyleSheet('color: ' + FAILED_COLOUR if status == 'failed' else '')
            run = self.project.run_directory
            previous = self._seen
            self._seen = (run, status)
            if previous is None or previous[0] != run:
                self.status_changed.emit('', status)
            elif previous[1] != status:
                self.status_changed.emit(previous[1], status)
            for run_action in self.run_actions:
                run_action.setDisabled(not self.project.run_needed())
            for kill_action in self.kill_actions:
                kill_action.setDisabled(self.project.status != 'running' and self.project.status != 'waiting')
        except:
            pass
        finally:
            if self.run_lock is not None:
                self.run_lock.release()
