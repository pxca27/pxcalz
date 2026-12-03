from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFontComboBox, QSlider


class ChevronMixin:
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#74899A"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 16, self.height() / 2
        painter.drawLine(QPointF(x - 3, y - 1), QPointF(x, y + 2))
        painter.drawLine(QPointF(x, y + 2), QPointF(x + 3, y - 1))


class ChoiceBox(ChevronMixin, QComboBox):
    pass


class FontChoiceBox(ChevronMixin, QFontComboBox):
    pass


class DotSlider(QSlider):
    """A thin track with a circular handle, including keyboard support."""
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right, y = 10.0, self.width() - 10.0, self.height() / 2
        ratio = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        x = left + ratio * max(0, right - left)
        painter.setPen(QPen(QColor("#DFE7EE"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(left, y), QPointF(right, y))
        painter.setPen(QPen(QColor("#219A84"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(left, y), QPointF(x, y))
        painter.setPen(QPen(QColor("#198C78"), 2))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QPointF(x, y), 7, 7)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(25, 140, 120, 65), 2))
            painter.drawEllipse(QPointF(x, y), 10, 10)

    def _set_from_x(self, x):
        ratio = max(0, min(1, (x - 10) / max(1, self.width() - 20)))
        self.setValue(round(self.minimum() + ratio * (self.maximum() - self.minimum())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.setSliderDown(True)
            self._set_from_x(event.position().x())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._set_from_x(event.position().x())
            event.accept()

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)
        event.accept()
