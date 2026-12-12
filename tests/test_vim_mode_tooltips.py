from iMolpro.utilities import QVimPlainTextEdit, VimMode


def test_emulated_vim_modes_have_tooltips_naming_vim(qtbot):
    editor = QVimPlainTextEdit()
    qtbot.addWidget(editor)
    for mode, text in [(VimMode.normal, 'NORMAL'), (VimMode.insert, 'INSERT')]:
        editor.enterMode(mode)
        assert text in editor.statusLine.text()
        assert 'Vim' in editor.statusLine.toolTip()
    editor.enterMode(VimMode.normal)
    assert 'Visual' not in editor.statusLine.toolTip()  # visual mode is not emulated
