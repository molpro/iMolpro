from iMolpro.job_state import first_error, status_words, JobNotifier


def test_status_words():
    assert status_words('running') == 'running'
    assert status_words('waiting') == 'queued'
    assert status_words('completed') == 'finished'
    assert 'FAILED' in status_words('failed')
    assert status_words('something-new') == 'something-new'


def test_first_error_is_the_first_run_of_question_mark_lines():
    text = '\n'.join([
        ' PROGRAM * RHF',
        ' ? Warning',
        ' ? There are occupied orbitals with positive energy',
        ' more output',
        ' ? Error',
        ' ? Illegal basis set',
        ' ? The problem occurs in check_input',
        ' ',
        ' ? Error',
        ' ? a second one',
    ])
    assert first_error(text) == (4, 6)  # the warning before it is passed over


def test_a_warning_is_reported_when_there_is_nothing_worse():
    assert first_error('x\n ? Warning\n ? mild\ny\n') == (1, 2)


def test_no_error():
    assert first_error('') is None
    assert first_error(' just\n output\n') is None
    assert first_error(' ? Warning: only this\n') is None  # a lone warning with nothing else is not worth jumping to


def test_error_with_detail_on_one_line():
    assert first_error(' a\n ? Error: Unknown command BAD-METHOD in check_commands\n b') == (1, 1)


def test_notifier_stays_quiet_for_the_window_in_use(qtbot):
    from PySide6.QtWidgets import QWidget
    window = QWidget()
    qtbot.addWidget(window)
    window.isActiveWindow = lambda: True
    assert JobNotifier().notify(window, 'title', 'message') is False
