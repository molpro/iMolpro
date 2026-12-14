import os.path

from iMolpro.utilities import EditFile
import time


def ensure_trailing_newline(txt: str):
    return txt if txt and txt[-1] == '\n' else str(txt + '\n')


def test_content(qtbot, tmpdir):
    test_file = tmpdir / 'test-Editfile.txt'
    test_text = 'hello'
    with open(test_file, 'w') as f:
        f.write(test_text)
    editor = EditFile(test_file)
    qtbot.addWidget(editor)
    assert editor.toPlainText() == ensure_trailing_newline(test_text)

    for test_text in [
        '', ' ', 'one line', 'one line with newline\n', 'more\nlines', 'more\nlines\nwith\nnewline\n',
        'trailing space ',
        ' leading and trailing space with newline \n',
        'three newlines\n\n\n',
        'two newlines\n\n',
    ]:
        editor.setPlainText(test_text)
        assert editor.toPlainText() == ensure_trailing_newline(test_text)
        editor.sync()
        with open(test_file, 'r') as f:
            assert f.read() == ensure_trailing_newline(test_text)

        replacement_text = 'new stuff\n' + test_text
        from time import sleep
        sleep(0.1) # to give filesystem a chance to record different time
        with open(test_file, 'w') as f:
            f.write(replacement_text)
        file_written_time = os.path.getmtime(test_file)
        editor.sync()
        assert editor.toPlainText() == ensure_trailing_newline(replacement_text)
        assert os.path.getmtime(test_file) == file_written_time # editor should not have written unnecessarily


def test_undo_redo_across_replacements(qtbot, tmpdir):
    """Replacing the text, as the guided pane and structure import do, is a step that can be undone and redone."""
    test_file = tmpdir / 'test-undo.txt'
    test_file.write('start\n')
    editor = EditFile(test_file)
    qtbot.addWidget(editor)
    assert not editor.document().isUndoAvailable()  # nothing to undo straight after loading
    versions = ['one\n', 'two\n', 'three\nlines\n']
    for text in versions:
        editor.setPlainText(text)
    editor.insertPlainText('typed ')
    assert editor.document().isUndoAvailable()
    typed = editor.toPlainText()
    for expected in ['three\nlines\n', 'two\n', 'one\n', 'start\n']:
        editor.undo()
        assert editor.toPlainText() == expected
    assert not editor.document().isUndoAvailable()
    for expected in ['one\n', 'two\n', 'three\nlines\n']:
        editor.redo()
        assert editor.toPlainText() == expected
    editor.redo()
    assert editor.toPlainText() == typed
    assert not editor.document().isRedoAvailable()


def test_undo_survives_sync_and_keeps_file_in_step(qtbot, tmpdir):
    test_file = tmpdir / 'test-undo-sync.txt'
    test_file.write('start\n')
    editor = EditFile(test_file)
    qtbot.addWidget(editor)
    editor.setPlainText('no trailing newline')  # sync() adds one, without making a separate undo step
    editor.sync()
    assert editor.toPlainText() == 'no trailing newline\n'
    editor.setPlainText('second\n')
    editor.undo()
    assert editor.toPlainText() == 'no trailing newline\n'
    editor.undo()
    assert editor.toPlainText() == 'start\n'
    editor.sync()
    assert test_file.read() == 'start\n'  # an undo reaches the file too
