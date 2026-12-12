"""Drag the two ends of an intensity range; the spin boxes own its values."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


class ThresholdSlider(QWidget):
    INSET = 10

    def __init__(self, lower, upper):
        super().__init__()
        self.lower, self.upper = lower, upper
        self._active = None
        self.setFixedHeight(24)
        self.setMinimumWidth(2 * self.INSET + 1)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setAccessibleName("Threshold range")
        for field in (lower, upper):
            field.valueChanged.connect(self.update)
        self.set_domain(0, 0)

    def set_domain(self, minimum, maximum):
        self.minimum = max(self.lower.minimum(), minimum)
        self.maximum = min(self.upper.maximum(), maximum)
        decimals = self.lower.decimals()
        has_range = round(self.minimum, decimals) < round(self.maximum, decimals)
        self._active = None
        self.setEnabled(has_range)
        self.setToolTip(
            f"Drag either handle to adjust the intensity range ({self.minimum:g} to "
            f"{self.maximum:g}), or enter a value below."
            if has_range
            else "No adjustable intensity range in this observation."
        )
        self.update()

    def _positions(self):
        span = self.maximum - self.minimum
        width = self.width() - 2 * self.INSET
        return [
            self.INSET + width * max(0, min(1, (field.value() - self.minimum) / span))
            for field in (self.lower, self.upper)
        ]

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            center = self.height() / 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#454c54"))
            track = QRectF(self.INSET, center - 2, self.width() - 2 * self.INSET, 4)
            painter.drawRoundedRect(track, 2, 2)
            if not self.isEnabled():
                return
            lower, upper = self._positions()
            if lower < upper:
                painter.setBrush(QColor("#508c83"))
                painter.drawRoundedRect(QRectF(lower, center - 2, upper - lower, 4), 2, 2)
            for index, position in enumerate((lower, upper)):
                painter.setPen(QColor("#181a1d"))
                painter.setBrush(QColor("#b1ded6" if index == self._active else "#92b9b4"))
                painter.drawEllipse(QPointF(position, center), 6, 6)

    def _nearest_handle(self, x, lower, upper):
        if lower == upper:
            return 0 if x <= lower else 1
        return 0 if abs(x - lower) <= abs(x - upper) else 1

    def _drag(self, x):
        if self._active is None:
            self._active = self._nearest_handle(x, *self._positions())
        fraction = (x - self.INSET) / (self.width() - 2 * self.INSET)
        value = self.minimum + max(0, min(1, fraction)) * (self.maximum - self.minimum)
        if self._active == 0:
            self.lower.setValue(min(value, self.upper.value()))
        else:
            self.upper.setValue(max(value, self.lower.value()))
        self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        lower, upper = self._positions()
        if lower == upper and abs(x - lower) <= 6:
            # Use the first drag direction when the handles overlap.
            return
        self._active = self._nearest_handle(x, lower, upper)
        if abs(x - (lower, upper)[self._active]) > 6:
            self._drag(x)
        self.update()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._drag(event.position().x())

    def mouseReleaseEvent(self, event):
        self._active = None
        self.update()
