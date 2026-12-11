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
CONVERGENCE_COLOUR = QColor(40, 160, 90)
GRADIENT_COLOUR_FAINT = QColor(230, 120, 20, 70)


class OptimisationGraph(QWidget):
    r"""Energy relative to the lowest one, gradient norm and convergence measure, all logarithmic on a
    single axis, against step of a geometry optimisation. Values that are not positive (such as the
    energy of the lowest point) can't be shown on a log axis, and are left out. The tick labels are
    drawn inside the plot, so that the widget needs hardly any space around it. Clicking or dragging
    selects the nearest step, announced through `stepSelected`; `set_step` moves the highlighted step
    without emitting it."""

    stepSelected = pyqtSignal(int)

    def __init__(self, energies: list, gradients: list, convergences: list = None, parent=None):
        super().__init__(parent)
        self.energies = list(energies)
        self.gradients = list(gradients)
        self.convergences = list(convergences) if convergences is not None else [None] * len(self.energies)
        self.step = len(self.energies) - 1
        self.setMinimumSize(160, 140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip('Click or drag to select a step')
        self.setCursor(Qt.PointingHandCursor)

    def set_data(self, energies: list, gradients: list, convergences: list = None):
        r"""Replace the data, eg when a running optimisation has taken more steps."""
        self.energies = list(energies)
        self.gradients = list(gradients)
        self.convergences = list(convergences) if convergences is not None else [None] * len(self.energies)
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
    def _log(values):
        r"""log10 of the positive entries of `values`, None for the others."""
        return [math.log10(v) if v is not None and not math.isnan(v) and v > 0 else None for v in values]

    def _series(self):
        r"""((energy, gradient, convergence) log10 series, lowest and highest decade of the shared axis)"""
        usable = [v for v in self.energies if v is not None and not math.isnan(v)]
        # an optimisation, of an excited state too, is a minimisation: measure from the lowest energy. The
        # spurious ground-state energy that can end the trajectory is already excluded by the parser.
        lowest = min(usable) if usable else 0.0
        series = [self._log([None if v is None else v - lowest for v in self.energies]),
                  self._log(self.gradients), self._log(self.convergences)]
        every = [v for one in series for v in one if v is not None]
        if not every:
            return series, None, None
        low, high = math.floor(min(every)), math.ceil(max(every))
        if high == low:
            high += 1
        return series, low, high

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
        (energies, gradients, convergences), g_low, g_high = self._series()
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

        draw_series(energies, g_low, g_high, ENERGY_COLOUR)
        draw_series(convergences, g_low, g_high, CONVERGENCE_COLOUR)
        draw_series(gradients, g_low, g_high, GRADIENT_COLOUR)

        # Tick labels sit inside the plot against its right edge, just above their ticks.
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
        # legend, each name in its curve's colour
        x = 2
        for name, colour in (('\u0394E', ENERGY_COLOUR), ('Gradient', GRADIENT_COLOUR),
                             ('Convergence', CONVERGENCE_COLOUR)):
            width = painter.fontMetrics().horizontalAdvance(name) + 8
            painter.setPen(QPen(colour))
            painter.drawText(QRectF(x, 0, width, 14), int(Qt.AlignLeft | Qt.AlignVCenter), name)
            x += width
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
