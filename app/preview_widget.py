from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .core import Settings
from .overlay import Overlay
from .text_transform import lyric_transform, apply_lyric_spacing, perspective_line_gap
from .chinese import simplified
from .lyric_layout import prepare_blocks, cached_flow, scroll_anchor, paint_block, index_at_anchor
from .frame_clock import FrameClock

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
        self._background_key = None
        self._background_image = None
        self.setMinimumSize(330, 360)
        self.timer = FrameClock(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _tick(self):
        if self.isVisible() and (self.animate or self.use_current):
            self.update()

    def set_settings(self, settings):
        self.settings = settings
        self.timer.refresh()
        self._update_height()
        self.update()

    def _update_height(self):
        self.setMinimumHeight(330)

    def resizeEvent(self, event):
        self._update_height()
        super().resizeEvent(event)

    def _draw_text(self, *args, **kwargs):
        Overlay._draw_text(self, *args, **kwargs)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        # The background belongs to the preview viewport, never to the lyric
        # window dimensions. Tall display settings crop the lyrics, not the art.
        rect = QRectF(self.rect())
        rounded = QPainterPath()
        rounded.addRoundedRect(rect, 12, 12)
        painter.setClipPath(rounded)
        background_key = (self.width(), self.height(), self.devicePixelRatioF(), self.background_style)
        if background_key != self._background_key:
            density = self.devicePixelRatioF()
            image = QImage(math.ceil(self.width() * density), math.ceil(self.height() * density), QImage.Format.Format_ARGB32_Premultiplied)
            image.setDevicePixelRatio(density)
            image.fill(Qt.GlobalColor.transparent)
            static = QPainter(image)
            static.setRenderHint(QPainter.RenderHint.Antialiasing)
            background(static, rect, self.background_style)
            static.fillRect(rect, QColor(6, 15, 27, 44))
            static.end()
            self._background_image, self._background_key = image, background_key
        painter.drawImage(QPointF(0, 0), self._background_image)
        small = QFont("Microsoft YaHei UI")
        small.setPixelSize(11)
        painter.setFont(small)
        painter.setPen(QColor(245, 250, 255, 210))
        painter.drawText(16, 24, "歌词实时预览")
        dimension = f"{self.settings.width} × {self.settings.height} px"
        painter.drawText(QRectF(16, 9, self.width() - 32, 22), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, dimension)

        body_top = Overlay.HEADER
        body_height = self.settings.height - body_top - 26
        scale = min(1.15, (self.width() - 32) / self.settings.width)
        font = QFont(self.settings.font_family)
        font.setPixelSize(max(4, round(self.settings.font_size * self.settings.scale)))
        font.setBold(self.settings.bold)
        apply_lyric_spacing(font, self.settings)
        metrics = QFontMetrics(font)
        line_height = max(font.pixelSize() * self.settings.line_spacing, metrics.height() * 1.14)
        available = max(1, min(self.settings.lines, int(body_height / line_height)))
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
            index = max(0, self.source._index)
            scroll = max(0, self.source._scroll)
        translations = [""] * len(lines)
        if self.use_current and self.source and self.source.lyrics.lines and self.settings.translation:
            translations = [line.translation for line in self.source.lyrics.lines]
        texts, blocks, _ = prepare_blocks(tuple(zip(lines, translations)), font.toString(), (self.settings.width - 38) / 1.08, self.settings.simplified)
        max_height = max(1, min(body_height, (self.height() - 60) / scale))
        gap = max(font.pixelSize() * .18, line_height - metrics.height() * 1.08) + perspective_line_gap(font.pixelSize(), self.settings.vertical_perspective)
        centers, sizes = cached_flow(blocks, gap, max_height)
        intro_target = self.source._intro_target if self.use_current and self.source and self.source._intro_active else None
        anchor = scroll_anchor(centers, scroll, intro_target)
        if intro_target:
            scroll = index_at_anchor(centers,anchor)
        transform = lyric_transform(self.settings.width, body_top, body_height,
            self.settings.perspective, self.settings.angle, self.settings.vertical_perspective)
        local_center = QPointF(self.settings.width / 2, body_top + body_height / 2)
        projected_center = transform.map(local_center)
        plane_bounds = transform.mapRect(QRectF(0, body_top, self.settings.width, body_height))
        projected_center.setX(plane_bounds.center().x())
        scale = min(scale, (self.width() - 32) / max(1, plane_bounds.width()))
        painter.save()
        painter.setClipRect(QRectF(0, 40, self.width(), self.height() - 44), Qt.ClipOperation.IntersectClip)
        painter.translate(self.width() / 2, (self.height() + 40) / 2)
        painter.scale(scale, scale)
        painter.translate(-projected_center)
        painter.setWorldTransform(transform, combine=True)
        for i, block in enumerate(blocks):
            difference = i - scroll
            if available == 1 and i != index:
                continue
            window_alpha = max(0, min(1, (available + 1) / 2 - abs(difference)))
            if not window_alpha:
                continue
            emphasis = min(1 + .08 * max(0, 1 - abs(difference)), sizes[i] / max(1, block.height))
            center = local_center.y() + centers[i] - anchor
            bounds = QRectF(0, center - block.height * emphasis / 2, self.settings.width, block.height * emphasis)
            if not painter.worldTransform().mapRect(bounds).intersects(QRectF(0, 40, self.width(), self.height() - 44)):
                continue
            highlight = len(texts[i]) * progress if i == index else None
            if i == index and self.use_current and self.source and self.source.lyrics.lines:
                line = self.source.lyrics.lines[i]
                end = next((other.time for other in self.source.lyrics.lines[i + 1:] if other.time > line.time),
                           max(line.time + 5, self.source.snapshot.get("duration", 0) + self.source.snapshot.get("lyric_offset", 0)))
                highlight = line.sung_characters(self.source.lyric_seconds() + self.settings.offset, end)
            paint_block(self, painter, block, font, self.settings.width,
                center, emphasis,
                self.settings.color if i < index else self.settings.normal_color,
                window_alpha * (1 if i == index else max(.65, .91 - abs(difference) * .07)), highlight)
        painter.restore()
