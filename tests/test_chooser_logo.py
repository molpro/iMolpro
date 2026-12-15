from PySide6.QtWidgets import QLabel

from iMolpro import Chooser as chooser_module
from iMolpro.Chooser import Chooser
from iMolpro.WindowManager import WindowManager


def _logo(chooser):
    return next(label for label in chooser.findChildren(QLabel) if hasattr(label, '_dark_pixmap'))


def _make(qtbot, monkeypatch, theme):
    monkeypatch.setitem(chooser_module.settings, 'theme', theme)
    chooser = Chooser(WindowManager())
    qtbot.addWidget(chooser)
    return chooser, _logo(chooser)


def test_the_brightened_logo_is_not_made_in_the_light_theme(qtbot, monkeypatch):
    chooser, logo = _make(qtbot, monkeypatch, 'light')
    assert logo._dark_pixmap is None
    assert not logo.pixmap().isNull()


def test_the_brightened_logo_is_made_when_the_theme_turns_dark(qtbot, monkeypatch):
    chooser, logo = _make(qtbot, monkeypatch, 'light')
    light = logo._light_pixmap
    monkeypatch.setitem(chooser_module.settings, 'theme', 'dark')
    logo._update_pixmap()
    dark = logo._dark_pixmap
    assert dark is not None and dark.size() == light.size()
    assert dark.devicePixelRatio() == light.devicePixelRatio() == logo.RENDER_RATIO
    light_image, dark_image = light.toImage(), dark.toImage()
    x, y = next((x, y) for y in range(light.height()) for x in range(light.width())
                if light_image.pixelColor(x, y).alpha() == 255)  # a pixel that is actually drawn
    plain, brighter = light_image.pixelColor(x, y), dark_image.pixelColor(x, y)
    assert brighter.red() + brighter.green() + brighter.blue() > plain.red() + plain.green() + plain.blue()


def test_the_dark_theme_logo_is_there_from_the_start(qtbot, monkeypatch):
    chooser, logo = _make(qtbot, monkeypatch, 'dark')
    assert logo._dark_pixmap is not None
