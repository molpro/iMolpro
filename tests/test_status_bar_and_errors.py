import pathlib

from iMolpro.output_tabs import ViewProjectOutput
from iMolpro.status_bar import StatusBar


class _Project:
    def __init__(self, directory):
        self.status = 'unevaluated'
        self.run_directory = 0
        self.directory = pathlib.Path(directory)

    def filename(self, suffix='', run=None):
        return str(self.directory / ('p.' + (suffix or 'inp')))

    def run_needed(self):
        return True


def test_status_bar_reports_changes_and_words(qtbot, tmp_path):
    project = _Project(tmp_path)
    bar = StatusBar(project, [], [], latency=100000)
    qtbot.addWidget(bar)
    seen = []
    bar.status_changed.connect(lambda old, new: seen.append((old, new)))
    bar.refresh()
    assert seen == [('', 'unevaluated')]  # the first sight of a status is not a change
    project.status = 'running'
    bar.refresh()
    project.status = 'running'
    bar.refresh()
    project.status = 'failed'
    bar.refresh()
    assert seen[1:] == [('unevaluated', 'running'), ('running', 'failed')]
    assert 'FAILED' in bar.text()
    assert 'red' in bar.styleSheet() or '#c0392b' in bar.styleSheet()
    project.status = 'completed'
    bar.refresh()
    assert 'finished' in bar.text() and bar.styleSheet() == ''


def test_a_different_run_is_not_a_change(qtbot, tmp_path):
    project = _Project(tmp_path)
    bar = StatusBar(project, [], [], latency=100000)
    qtbot.addWidget(bar)
    project.status = 'running'
    bar.refresh()
    seen = []
    bar.status_changed.connect(lambda old, new: seen.append((old, new)))
    project.run_directory = 1  # looking at another run, whose status happens to be different
    project.status = 'completed'
    bar.refresh()
    assert seen == [('', 'completed')]


def test_output_view_highlights_first_error(qtbot, tmp_path):
    (tmp_path / 'p.out').write_text('\n'.join(
        [f' line {i}' for i in range(60)] + [' ? Error', ' ? Illegal basis', ' tail'] + [' more'] * 60) + '\n')
    project = _Project(tmp_path)
    view = ViewProjectOutput(project)
    qtbot.addWidget(view)
    assert view.show_first_error() is None  # not read yet
    view.refresh()
    assert view.show_first_error() is True
    selection = view.extraSelections()[0]
    assert selection.cursor.selectedText().split(' ') == [' ? Error', ' ? Illegal basis']
    assert view.textCursor().blockNumber() == 60
    # reloaded text is highlighted again
    view.modtime = 0.0
    view.refresh()
    assert view.extraSelections()


def test_output_view_without_error(qtbot, tmp_path):
    (tmp_path / 'p.out').write_text(' fine\n output\n')
    view = ViewProjectOutput(_Project(tmp_path))
    qtbot.addWidget(view)
    view.refresh()
    assert view.show_first_error() is False
    assert not view.extraSelections()
