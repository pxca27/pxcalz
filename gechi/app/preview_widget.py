from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .core import Settings
from .overlay import Overlay
from .text_transform import lyric_transform
from .chinese import simplified

DEMO_LINES = ["风经过城市的路口", "把晚霞轻轻留在身后", "让音乐陪着我向前走", "这一刻自由不需要理由", "沿着心跳穿过漫长黑夜", "总有星光落在你左右", "把故事唱给明天听", "让每段旅程都有回声"]


def background(painter, rect, style):
    painter.save()
    painter.setClipRect(rect)
    painter.translate(rect.x(), rect.y())
    width, height = rect.width(), rect.height()
    gradient = QLinearGradient(0, 0, width, height)
    colors = [("#354D67", "#101F32"), ("#A4DBF1", "#F9ECD3"), ("#14243F", "#57436D"), ("#90C5ED", "#D6DFD1")][style]
    gradient.setColorAt(0, QColor(colors[0]))
    gradient.setColorAt(1, QColor(colors[1]))
    painter.fillRect(QRectF(0, 0, width, height), gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    if style == 0:
        painter.setBrush(QColor(151, 207, 219, 15))
        painter.drawEllipse(QRectF(width * .34, -height * .2, width * 1.5, width * 1.5))
        painter.setBrush(QColor(80, 143, 178, 24))
        painter.drawEllipse(QRectF(-width * .65, height * .5, width * 1.6, width * 1.6))
    elif style == 1:
        painter.setBrush(QColor("#FFF7DC"))
        painter.drawEllipse(QPointF(width * .78, height * .17), 29, 29)
        for fraction, color in [(.46, "#B3CECB"), (.62, "#8FB7B4"), (.82, "#6E9993")]:
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(-40, height), QPointF(width * .15, height * fraction),
                QPointF(width * .34, height * (fraction + .12)), QPointF(width * .62, height * (fraction - .08)),
                QPointF(width + 60, height * .91), QPointF(width + 60, height)]))
    elif style == 2:
        painter.setBrush(QColor("#E5E9E4"))
        painter.drawEllipse(QPointF(width * .81, height * .14), 20, 20)
        for i in range(32):
            x = ((i * 97 + 17) % 997) / 997 * width
            y = ((i * 53 + 71) % 613) / 613 * height * .55
            painter.drawEllipse(QPointF(x, y), .9, .9)
        for i in range(11):
            x = i * width / 10 - 10
            building_height = height * (.22 + ((i * 7) % 11) / 35)
            painter.setBrush(QColor("#162538") if i % 2 else QColor("#203049"))
            painter.drawRect(QRectF(x, height - building_height, width / 9, building_height))
            painter.setBrush(QColor(255, 214, 141, 130))
            for row in range(int(building_height / 18)):
                if (row + i) % 3:
                    painter.drawRect(QRectF(x + 8, height - building_height + row * 18 + 9, 4, 6))
    else:
        painter.setBrush(QColor("#95AD8B"))
        painter.drawPolygon(QPolygonF([QPointF(0, height * .6), QPointF(width * .3, height * .39),
            QPointF(width * .65, height * .5), QPointF(width, height * .35), QPointF(width, height), QPointF(0, height)]))
        painter.setBrush(QColor("#6A7658"))
        painter.drawRect(QRectF(0, height * .63, width, height))
        painter.setBrush(QColor("#666E76"))
        painter.drawPolygon(QPolygonF([QPointF(width * .43, height * .63), QPointF(width * .61, height * .63),
            QPointF(width * 1.45, height), QPointF(-width * .35, height)]))
        painter.setPen(QPen(QColor("#F7E9AC"), 3, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(width * .52, height * .64), QPointF(width * .61, height))
        painter.setPen(QPen(QColor("#E6E7E3"), 2))
        painter.drawLine(QPointF(width * .43, height * .64), QPointF(-width * .35, height))
        painter.drawLine(QPointF(width * .61, height * .64), QPointF(width * 1.45, height))
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(4):
            x = width * (.12 + i * .22)
            y = height * (.57 + (i % 2) * .025)
            painter.setBrush(QColor("#3F624C"))
            painter.drawEllipse(QPointF(x, y), 12, 26)
    painter.restore()


class LyricPreview(QWidget):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.background_style = 3
        self.source = None
        self.use_current = False
        self.animate = False
        self.started = time.monotonic()
        self.setMinimumSize(330, 360)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.start(16)

    def _tick(self):
        if self.isVisible() and (self.animate or self.use_current):
            self.update()

    def set_settings(self, settings):
        self.settings = settings
        self._update_height()
        self.update()

    def _update_height(self):
        self.setMinimumHeight(330)

    def resizeEvent(self, event):
        self._update_height()
        super().resizeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#F3F6F9"))
        body_top = Overlay.HEADER
        body_height = self.settings.height - body_top - 26
        scale = min((self.width() - 30) / self.settings.width, (self.height() - 70) / max(1, body_height))
        area_width = self.settings.width * scale
        area_height = body_height * scale
        rect = QRectF((self.width() - area_width) / 2, 37, area_width, area_height)
        painter.setPen(QColor("#68768A"))
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(11)
        painter.setFont(font)
        painter.drawText(15, 22, f"{self.settings.width} × {self.settings.height} px   /   缩略预览")
        background(painter, rect, self.background_style)
        painter.setPen(QPen(QColor("#A9BAC9"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 6, 6)
        painter.save()
        painter.setClipRect(rect.adjusted(4, 4, -4, -4))
        painter.translate(rect.x(), rect.y())
        painter.scale(scale, scale)
        painter.translate(0, -body_top)
        font = QFont(self.settings.font_family)
        font.setPixelSize(max(4, round(self.settings.font_size * self.settings.scale)))
        font.setBold(self.settings.bold)
        metrics = QFontMetrics(font)
        line_height = max(font.pixelSize() * self.settings.line_spacing, metrics.height() * 1.14)
        available = max(1, min(self.settings.lines, int(body_height / line_height)))
        center_y = body_top + body_height / 2 + (metrics.ascent() - metrics.descent()) * .54
        lines = DEMO_LINES
        elapsed = time.monotonic() - self.started
        index = int(elapsed / 3) % len(lines) if self.animate else 3
        scroll = float(index)
        progress = (elapsed % 3) / 3 if self.animate else .48
        if self.animate and index > 0:
            fraction = min(1, (elapsed % 3) / .48)
            eased = fraction ** 3 * (10 - 15 * fraction + 6 * fraction ** 2)
            scroll = index - 1 + eased
        if self.use_current and self.source and self.source.lyrics.lines:
            lines = [line.text for line in self.source.lyrics.lines]
            index = max(0, self.source.lyrics.index_at(self.source.position_seconds() + self.settings.offset))
            scroll = max(0, self.source._scroll)
        painter.setClipRect(QRectF(8, body_top, self.settings.width - 16, body_height), Qt.ClipOperation.IntersectClip)
        painter.setWorldTransform(lyric_transform(self.settings.width, body_top, body_height,
            self.settings.perspective, self.settings.angle, self.settings.vertical_perspective), combine=True)
        half = (available - 1) // 2
        for i in range(max(0, int(scroll) - available), min(len(lines), int(scroll) + available + 2)):
            difference = i - scroll
            text = simplified(lines[i]) if self.settings.simplified else lines[i]
            emphasis = 1 + .08 * max(0, 1 - abs(difference))
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int((self.settings.width - 38) / emphasis))
            x = 18 if self.settings.alignment == "left" else (self.settings.width - metrics.horizontalAdvance(text) * emphasis) / 2
            highlight = len(text) * progress if i == index else None
            if i == index and self.use_current and self.source and self.source.lyrics.lines:
                line = self.source.lyrics.lines[i]
                end = next((other.time for other in self.source.lyrics.lines[i + 1:] if other.time > line.time),
                           self.source.snapshot.get("duration") or line.time + 5)
                highlight = line.sung_characters(self.source.position_seconds() + self.settings.offset, end)
            painter.save()
            painter.translate(x, center_y + difference * line_height)
            painter.scale(emphasis, emphasis)
            Overlay._draw_text(self, painter, text, 0, 0, font,
                self.settings.color if i < index else self.settings.normal_color,
                1 if i == index else max(.65, .91 - abs(difference) * .07), highlight)
            painter.restore()
        painter.restore()
