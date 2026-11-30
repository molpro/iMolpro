import math

try:
    from PySide6.QtCore import Qt, QPointF, QRectF, QSize, Signal as pyqtSignal
    from PySide6.QtGui import QPainter, QPen, QColor, QPalette
    from PySide6.QtWidgets import QWidget, QSizePolicy
except ImportError:
    try:
        from PyQt6.QtCore import Qt, QPointF, QRectF, QSize, pyqtSignal
        from PyQt6.QtGui import QPainter, QPen, QColor, QPalette
        from PyQt6.QtWidgets import QWidget, QSizePolicy
    except ImportError:
        from PyQt5.QtCore import Qt, QPointF, QRectF, QSize, pyqtSignal
        from PyQt5.QtGui import QPainter, QPen, QColor, QPalette
        from PyQt5.QtWidgets import QWidget, QSizePolicy

ENERGY_COLOUR = QColor(40, 110, 220)
GRADIENT_COLOUR = QColor(230, 120, 20)
GRADIENT_COLOUR_FAINT = QColor(230, 120, 20, 70)


class OptimisationGraph(QWidget):
    r"""Energy relative to the lowest one (linear, left axis) and gradient norm (logarithmic, right
    axis) against step of a geometry optimisation. The tick labels are drawn inside the plot, so
    that the widget needs hardly any space around it. Clicking or dragging selects the nearest step, announced through
    `stepSelected`; `set_step` moves the highlighted step without emitting it."""

    stepSelected = pyqtSignal(int)

    def __init__(self, energies: list, gradients: list, parent=None):
        super().__init__(parent)
        self.energies = list(energies)
        self.gradients = list(gradients)
        self.step = len(self.energies) - 1
        self.setMinimumSize(160, 140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip('Click or drag to select a step')
        self.setCursor(Qt.PointingHandCursor)

    def set_data(self, energies: list, gradients: list):
        r"""Replace the data, eg when a running optimisation has taken more steps."""
        self.energies = list(energies)
        self.gradients = list(gradients)
        self.step = min(self.step, len(self.energies) - 1)
        self.update()

    def set_step(self, step: int):
        if step != self.step:
            self.step = step
            self.update()

    def sizeHint(self):
        return QSize(240, 160)

    # -- geometry -------------------------------------------------------------------------
    MARGIN = 7  # room for the markers at the edges of the plot

    def _plot_rect(self) -> QRectF:
        m = self.MARGIN
        return QRectF(m, 16, max(10, self.width() - 2 * m), max(10, self.height() - 16 - 18))

    def _x(self, rect, i):
        n = len(self.energies)
        return rect.left() + (rect.width() * i / (n - 1) if n > 1 else rect.width() / 2)

    @staticmethod
    def _scaled(values, transform):
        r"""(transformed values or None, lowest, highest) of the usable entries of `values`."""
        usable = [transform(v) for v in values if v is not None and not math.isnan(v)]
        if not usable:
            return [None] * len(values), None, None
        low, high = min(usable), max(usable)
        if high - low < 1e-12:
            low, high = low - 0.5, high + 0.5
        return [None if v is None or math.isnan(v) else transform(v) for v in values], low, high

    def _series(self):
        # energies relative to the lowest, so that the axis starts at zero
        usable = [v for v in self.energies if v is not None and not math.isnan(v)]
        lowest = min(usable) if usable else 0.0
        energies, e_low, e_high = self._scaled(
            [None if v is None else v - lowest for v in self.energies], lambda v: v)
        if e_low is not None:
            e_low, e_high = 0.0, max(max(v for v in energies if v is not None), 1e-12)
        # log10 of the gradient; entries that are not positive can't be shown on a log axis
        gradients, g_low, g_high = self._scaled([v if v is not None and v > 0 else None for v in self.gradients],
                                                math.log10)
        if g_low is not None:
            g_low, g_high = math.floor(g_low), math.ceil(g_high)
            if g_high == g_low:
                g_high += 1
        return (energies, e_low, e_high), (gradients, g_low, g_high)

    # -- painting -------------------------------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        text_colour = self.palette().color(QPalette.WindowText)
        axis_pen = QPen(text_colour)
        axis_pen.setWidthF(1.0)
        faint = QColor(text_colour)
        faint.setAlpha(50)
        rect = self._plot_rect()
        (energies, e_low, e_high), (gradients, g_low, g_high) = self._series()
        n = len(self.energies)

        font = painter.font()
        font.setPointSizeF(max(7.0, font.pointSizeF() * 0.85))
        painter.setFont(font)
        painter.setPen(QPen(faint))
        painter.drawRect(rect)

        # step marker
        if 0 <= self.step < n:
            x = self._x(rect, self.step)
            painter.setPen(QPen(faint, 2))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))

        def y(value, low, high):
            return rect.bottom() - rect.height() * (value - low) / (high - low)

        def draw_series(values, low, high, colour):
            if low is None:
                return
            points = [(self._x(rect, i), y(v, low, high), i) for i, v in enumerate(values) if v is not None]
            painter.setPen(QPen(colour, 1.5))
            for a, b in zip(points, points[1:]):
                painter.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))
            painter.setBrush(colour)
            for px, py, i in points:
                radius = 4.5 if i == self.step else 2.5
                painter.drawEllipse(QPointF(px, py), radius, radius)

        draw_series(energies, e_low, e_high, ENERGY_COLOUR)
        draw_series(gradients, g_low, g_high, GRADIENT_COLOUR)

        # Gradient tick labels sit inside the plot against its right edge, just above their ticks (the
        # energy axis is described by the title, as its curve starts where its labels would go).
        if g_low is not None:
            stride = max(1, math.ceil(int(g_high - g_low) / 4))
            for exponent in range(int(g_low), int(g_high) + 1, stride):
                py = y(exponent, g_low, g_high)
                painter.setPen(QPen(GRADIENT_COLOUR_FAINT, 1, Qt.DotLine))
                painter.drawLine(QPointF(rect.left(), py), QPointF(rect.right(), py))
                painter.setPen(QPen(GRADIENT_COLOUR))
                painter.drawText(QRectF(rect.right() - rect.width() / 2 - 3, py - 14 if py - 14 > rect.top() else py + 1,
                                        rect.width() / 2, 14),
                                 int(Qt.AlignRight | Qt.AlignVCenter), f'1e{exponent}')
        # x axis and legend
        painter.setPen(axis_pen)
        painter.drawText(QRectF(rect.left(), rect.bottom() + 3, rect.width(), 16),
                         int(Qt.AlignHCenter | Qt.AlignVCenter), 'step')
        painter.drawText(QRectF(rect.left(), rect.bottom() + 3, 30, 16),
                         int(Qt.AlignLeft | Qt.AlignVCenter), '0')
        painter.drawText(QRectF(rect.right() - 30, rect.bottom() + 3, 30, 16),
                         int(Qt.AlignRight | Qt.AlignVCenter), str(n - 1))
        painter.setPen(QPen(ENERGY_COLOUR))
        painter.drawText(QRectF(2, 0, self.width() / 2, 14), int(Qt.AlignLeft | Qt.AlignVCenter),
                         '\u0394E / Eh' if e_low is None else f'\u0394E / Eh (0\u2013{e_high:.3g})')
        painter.setPen(QPen(GRADIENT_COLOUR))
        painter.drawText(QRectF(self.width() / 2, 0, self.width() / 2 - 2, 14), int(Qt.AlignRight | Qt.AlignVCenter),
                         'Gradient norm')
        painter.end()

    # -- interaction ----------------------------------------------------------------------
    def _select_at(self, event):
        n = len(self.energies)
        if n < 2:
            return
        rect = self._plot_rect()
        px = event.position().x() if hasattr(event, 'position') else event.pos().x()
        step = max(0, min(n - 1, round((px - rect.left()) / rect.width() * (n - 1))))
        self.stepSelected.emit(step)

    def mousePressEvent(self, event):
        self._select_at(event)

    def mouseMoveEvent(self, event):
        self._select_at(event)
