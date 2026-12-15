import pytest

pytest.importorskip('PySide6')
from iMolpro.__main__ import openable_path


@pytest.mark.parametrize('path, expected', [
    ('/tmp/mr4.molpro', '/tmp/mr4.molpro'),
    ('/tmp/mr4.molpro/', '/tmp/mr4.molpro'),  # Qt 6.11 and later give directories a trailing slash
    ('/tmp/a.inp', '/tmp/a.inp'),
    ('/tmp/a.out', '/tmp/a.out'),
    ('/tmp/a.xml', '/tmp/a.xml'),
    ('/tmp/a.txt', None),
    ('/tmp/a.txt/', None),
])
def test_openable_path(path, expected):
    assert openable_path(path) == expected
