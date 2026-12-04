from __future__ import annotations

import math
import time
from functools import lru_cache
from collections import OrderedDict

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontMetrics, QFontMetricsF, QIcon, QImage, QLinearGradient, QPainter,
                          QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QSlider, QStyle, QStyleOptionSlider, QToolButton, QVBoxLayout, QWidget, QWidgetAction

from .core import Lyrics, Settings, format_time
from .native import click_through, raise_overlay
from .text_transform import lyric_transform, apply_lyric_spacing, perspective_line_gap
from .chinese import simplified
from .lyric_layout import prepare_blocks, cached_flow, scroll_anchor, paint_block, index_at_anchor
from .timeline import prelude_scroll
from .frame_clock import FrameClock


@lru_cache(maxsize=2048)
def _glyph_outline(text, font_key):
    font = QFont()
    font.fromString(font_key)
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, text)
    return path


_text_layers = OrderedDict()
_text_layer_bytes = 0
_TEXT_CACHE_LIMIT = 48 * 1024 * 1024


def _text_layer(text, font_key, color, density, outline):
    global _text_layer_bytes
    key = (text, font_key, color, density, outline)
    if key in _text_layers:
        _text_layers.move_to_end(key)
        return _text_layers[key]
    font = QFont()
    font.fromString(font_key)
    path = _glyph_outline(text, font_key)
    bounds = path.boundingRect().adjusted(-3, -3, 3, 3)
    image = QImage(max(1, math.ceil(bounds.width() * density)),
                   max(1, math.ceil(bounds.height() * density)), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(density)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(-bounds.left(), -bounds.top())
    if outline:
        stroke = max(.8, min(1.6, font.pixelSize() * .055))
        painter.setPen(QPen(QColor(0, 0, 0, 210), stroke, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QColor(0, 0, 0, 80))
        painter.drawPath(path)
    painter.fillPath(path, QColor(color))
    painter.end()
    result = image, bounds.topLeft()
    cost = image.sizeInBytes()
    if cost <= _TEXT_CACHE_LIMIT:
        while _text_layers and _text_layer_bytes + cost > _TEXT_CACHE_LIMIT:
            _, (old_image, _) = _text_layers.popitem(last=False)
            _text_layer_bytes -= old_image.sizeInBytes()
        _text_layers[key] = result
        _text_layer_bytes += cost
    return result


def draw_icon(painter, name, color="#DDE5F0"):
    """Paint paths at the destination resolution, including perspective and DPI."""
    painter.save()
    painter.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if name in ("play", "next", "previous"):
        if name == "previous":
            painter.translate(24, 0)
            painter.scale(-1, 1)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([QPointF(8, 5), QPointF(18, 12), QPointF(8, 19)]))
        if name != "play":
            painter.drawLine(20, 5, 20, 19)
    elif name == "pause":
        painter.drawLine(8, 5, 8, 19)
        painter.drawLine(16, 5, 16, 19)
    elif name in ("repeat", "repeat_one"):
        painter.drawRoundedRect(QRectF(4, 7, 16, 10), 3, 3)
        painter.drawPolyline(QPolygonF([QPointF(16, 3), QPointF(20, 7), QPointF(16, 10)]))
        painter.drawPolyline(QPolygonF([QPointF(8, 21), QPointF(4, 17), QPointF(8, 14)]))
        if name == "repeat_one":
            label_font = QFont("Arial")
            label_font.setPixelSize(8)
            label_font.setBold(True)
            painter.setFont(label_font)
            painter.drawText(QRectF(7, 7, 10, 10), Qt.AlignmentFlag.AlignCenter, "1")
    elif name == "shuffle":
        painter.drawPolyline(QPolygonF([QPointF(3, 6), QPointF(7, 6), QPointF(16, 18), QPointF(21, 18)]))
        painter.drawPolyline(QPolygonF([QPointF(3, 18), QPointF(7, 18), QPointF(16, 6), QPointF(21, 6)]))
        for y in (6, 18):
            painter.drawPolyline(QPolygonF([QPointF(18, y - 3), QPointF(21, y), QPointF(18, y + 3)]))
    elif name in ("volume", "muted"):
        painter.drawPolygon(QPolygonF([QPointF(4, 9), QPointF(8, 9), QPointF(13, 5), QPointF(13, 19), QPointF(8, 15), QPointF(4, 15)]))
        if name == "muted":
            painter.drawLine(17, 9, 22, 15)
            painter.drawLine(22, 9, 17, 15)
        else:
            painter.drawArc(QRectF(12, 7, 7, 10), -70 * 16, 140 * 16)
            painter.drawArc(QRectF(12, 3, 11, 18), -70 * 16, 140 * 16)
    elif name in ("lock", "unlock"):
        painter.drawRoundedRect(QRectF(5, 10, 14, 11), 2, 2)
        path = QPainterPath(QPointF(8, 10))
        path.lineTo(8, 7)
        path.cubicTo(8, 1, 17, 1, 17, 7)
        if name == "lock":
            path.lineTo(17, 10)
        painter.drawPath(path)
        painter.drawLine(12, 14, 12, 17)
    elif name == "settings":
        painter.drawEllipse(QRectF(8, 8, 8, 8))
        for n in range(8):
            angle = n * math.pi / 4
            painter.drawLine(QPointF(12 + 7 * math.cos(angle), 12 + 7 * math.sin(angle)),
                             QPointF(12 + 10 * math.cos(angle), 12 + 10 * math.sin(angle)))
    elif name == "hide":
        painter.drawLine(6, 12, 18, 12)
    elif name == "app":
        painter.setPen(QPen(QColor("#81F4D0"), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x, top, bottom in [(4, 10, 14), (8, 6, 18), (12, 3, 21), (16, 7, 17), (20, 10, 14)]:
            painter.drawLine(x, top, x, bottom)
    painter.restore()


def icon(name, color="#DDE5F0", size=22):
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    draw_icon(painter, name, color)
    painter.end()
    return QIcon(pixmap)


class VolumeSlider(QSlider):
    """Compact vertical volume track with absolute dragging and 5% wheel steps."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self.setRange(0, 100)
        self.setFixedSize(12, 68)
        self.setAccessibleName("音量")
        self._pointer_drag = False
        self._wheel_remainder = 0

    def _move_to(self, point):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        groove = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self)
        handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self)
        span = max(1, groove.height() - handle.height())
        position = round(point.y() - groove.top() - handle.height() / 2)
        self.setValue(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), max(0, min(span, position)), span, option.upsideDown))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pointer_drag = True
            self.setSliderDown(True)
            self._move_to(event.position())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pointer_drag:
            self._move_to(event.position())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._pointer_drag:
            self._move_to(event.position())
            self._pointer_drag = False
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y() * 3
        self._wheel_remainder += delta / 120
        steps = math.trunc(self._wheel_remainder)
        self._wheel_remainder -= steps
        if steps:
            self.setValue(self.value() + steps * 5)
        event.accept()


class VolumeMenu(QMenu):
    def wheelEvent(self, event):
        self.slider.wheelEvent(event)


class Overlay(QWidget):
    action = Signal(str)
    geometry_changed = Signal()
    font_changed = Signal(int)
    seek_requested = Signal(float)
    volume_requested = Signal(float)

    HEADER = 104

    def __init__(self, settings: Settings):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setWindowTitle("浮光歌词")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.settings = settings
        self.setMinimumSize(350, 210)
        self.setGeometry(settings.x, settings.y, settings.width, settings.height)
        self.lyrics = Lyrics()
        self.snapshot = {}
        self.status = "等待音乐响起"
        self.hovered = False
        self._drag = None
        self._resize = None
        self._height_resize = None
        self._index = -1
        self._scroll = -1.0
        self._scroll_from = -1.0
        self._scroll_target = -1
        self._scroll_started = 0
        self._intro_active = False
        self._intro_target = 0
        self._active_paint_rect = None
        self._last_raise = 0
        self.allow_raise = lambda: True
        self._last_progress = 0
        self._plain_index = 0
        self._notice = ""
        self._notice_until = 0
        self._control_rects = {}
        self._progress_drag = False
        self._pending_seek = None
        self._seek_sent_at = 0
        self._seek_identity = None
        self._seek_settle = 0
        self._seek_settle_at = 0
        self._seek_settle_duration = .25
        self._seek_was_playing = False
        self._hover_control = None
        self._pressed_control = None
        self._feedback = {}
        self._released_control = None
        self._released_at = 0
        self._last_frame = time.monotonic()
        self._volume_menu = None
        self._volume_slider = None
        self._volume_value = None
        self._volume_value_at = 0
        self._volume_wheel_remainder = 0
        self._build_toolbar()
        self.timer = FrameClock(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def _build_toolbar(self):
        self.toolbar = QWidget(self)
        self.toolbar.setObjectName("toolbar")
        self.toolbar.setStyleSheet("""
            QWidget#toolbar { background: transparent; border: none; }
            QLabel { color:#E9F0F8; background:transparent; border:none; font-family:'Microsoft YaHei UI'; }
            QToolButton { border:0; border-radius:7px; background:transparent; padding:4px; }
            QToolButton:hover { background:rgba(129,244,208,35); }
            QToolButton:disabled { opacity:0.3; }
            QSlider::groove:horizontal {height:3px;background:#34404F;border-radius:1px;}
            QSlider::sub-page:horizontal {background:#81F4D0;border-radius:1px;}
            QSlider::handle:horizontal {width:8px;margin:-3px 0;background:#B4FFE9;border-radius:4px;}
        """)
        layout = QVBoxLayout(self.toolbar)
        layout.setContentsMargins(13, 9, 10, 7)
        layout.setSpacing(3)
        self.title = QLabel("浮光歌词")
        self.title.setStyleSheet("font-size:13px;font-weight:600;")
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.title)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.buttons = {}
        for action, image, tooltip in [
            ("previous", "previous", "上一首"), ("toggle", "play", "播放 / 暂停"),
            ("next", "next", "下一首"), ("repeat", "repeat", "切换循环模式"),
        ]:
            row.addWidget(self._button(action, image, tooltip))
        row.addStretch()
        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setStyleSheet("color:#94A3B7;font-size:10px;")
        row.addWidget(self.time_label)
        row.addSpacing(3)
        for action, image, tooltip in [("lock", "unlock", "锁定位置并穿透鼠标"),
                                       ("settings", "settings", "设置、搜索与导入歌词"),
                                       ("hide", "hide", "隐藏歌词（快捷键可恢复）")]:
            row.addWidget(self._button(action, image, tooltip))
        layout.addLayout(row)
        self.progress = QSlider(Qt.Orientation.Horizontal)
        self.progress.setRange(0, 10000)
        self.progress.setFixedHeight(10)
        self.progress.sliderReleased.connect(self._seek)
        layout.addWidget(self.progress)
        self.toolbar.hide()

    def _button(self, action, image, tooltip):
        button = QToolButton()
        button.setFixedSize(29, 29)
        button.setIcon(icon(image))
        button.setToolTip(tooltip)
        button.clicked.connect(lambda checked=False, a=action: self.action.emit(a))
        self.buttons[action] = button
        return button

    def _seek(self):
        self.seek_requested.emit(self.progress.value() / 10000 * self.snapshot.get("duration", 0))

    def set_lyrics(self, lyrics):
        self.lyrics = lyrics
        self._active_paint_rect = None
        self._index = -1
        self._scroll = -1
        self._scroll_from = -1
        self._scroll_target = -1
        self._plain_index = 0
        self._intro_active = False
        self.update()

    def notify(self, text):
        self._notice = text
        self._notice_until = time.monotonic() + 5
        self.update()

    def position_seconds(self):
        now = time.monotonic()
        result = self.snapshot.get("position", 0)
        if self.snapshot.get("playing") and self.snapshot.get("timeline_valid", True):
            result += max(0, now - self.snapshot.get("at", now)) * self.snapshot.get("rate", 1)
        duration = self.snapshot.get("duration", 0)
        identity = tuple(self.snapshot.get(key) for key in ('source', 'title', 'artist', 'duration'))
        if self._pending_seek is not None:
            if self._progress_drag:
                return self._pending_seek
            age = now - self._seek_sent_at
            tray_seek=self.snapshot.get('player')=='qqmusic' and self.snapshot.get('window_hidden')
            optimistic = self._pending_seek + (max(0, age) * self.snapshot.get('rate', 1) if self._seek_was_playing and not tray_seek else 0)
            if identity != self._seek_identity or age > (5 if tray_seek else 2.5):
                self._pending_seek = None
            elif abs(result - optimistic) <= 1.5 and self.snapshot.get('at', 0) >= self._seek_sent_at:
                self._pending_seek = None
                self._seek_settle = optimistic - result
                self._seek_settle_at = now
                self._seek_settle_duration = max(.25, abs(self._seek_settle) * 3)
            else:
                return max(0, min(optimistic, duration)) if duration else max(0, optimistic)
        fraction = min(1, max(0, (now - self._seek_settle_at) / self._seek_settle_duration))
        result += self._seek_settle * (1 - fraction) ** 2
        return min(result, duration) if duration else result

    def lyric_seconds(self):
        from .timeline import lyric_clock
        return lyric_clock(self.position_seconds(), self.snapshot)

    def _advance_scroll(self, index, now):
        if index != self._scroll_target:
            self._scroll_from = self._scroll
            self._scroll_target = index
            self._scroll_started = now
            if self._scroll < 0 or abs(index - self._scroll) > 5:
                self._scroll_from = self._scroll = float(index)
        fraction = max(0, min(1, (now - self._scroll_started) / .48))
        eased = fraction ** 3 * (10 - 15 * fraction + 6 * fraction ** 2)
        self._scroll = self._scroll_from + (index - self._scroll_from) * eased

    def _control_enabled(self, action):
        return bool(self.snapshot.get("can_" + action, False)) if action in ("previous", "toggle", "next", "repeat", "seek", "volume") else action not in (None, "toolbar")

    def _update_hover(self, point):
        control = self._control_at(point) if self.hovered else None
        if control == "toolbar":
            control = None
        if control != self._hover_control:
            self._hover_control = control
            labels = {"previous": "上一首", "toggle": "暂停" if self.snapshot.get("playing") else "播放",
                      "next": "下一首", "repeat": (self.snapshot.get("repeat_label") or "播放模式") + " · 点击切换列表循环 / 随机播放 / 单曲循环",
                      "volume": f"酷狗音量 {self.snapshot.get('volume', 0):.0f}% · 点击调节", "lock": "解锁歌词" if self.settings.locked else "锁定歌词位置",
                      "settings": "歌词与外观设置", "hide": "隐藏歌词", "seek": "拖动调整播放进度"}
            label = labels.get(control, "")
            if label and not self._control_enabled(control):
                label += " · 播放器暂不支持"
            self.setToolTip(label)
        if control:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self._control_enabled(control) else Qt.CursorShape.ForbiddenCursor)

    def tick(self):
        if not self.isVisible():
            return
        previous_visual = (self._index, self._scroll, self.hovered, self._intro_active)
        local = self.mapFromGlobal(QCursor.pos())
        inside = self.rect().contains(local)
        if self._drag is not None or self._resize or self._height_resize or self._pressed_control or self._progress_drag or (self._volume_menu and self._volume_menu.isVisible()):
            inside = True
        if inside != self.hovered:
            self.hovered = inside
            self.toolbar.hide()
            self.update()
        interacting = self._progress_drag or self._pressed_control is not None
        click_through(int(self.winId()), self.settings.locked and not interacting and not (inside and self._control_at(local) is not None))
        now = time.monotonic()
        self._update_hover(local)
        dt = min(.1, max(0, now - self._last_frame))
        self._last_frame = now
        for action in ("previous", "toggle", "next", "repeat", "volume", "lock", "settings", "hide", "seek"):
            target = float(action == self._hover_control and self._control_enabled(action))
            self._feedback[action] = self._feedback.get(action, 0) + (target - self._feedback.get(action, 0)) * (1 - math.exp(-dt * 20))
        if now - self._last_raise > 2 and self.allow_raise():
            raise_overlay(int(self.winId()))
            self._last_raise = now
        position = self.lyric_seconds() + self.settings.offset
        index = self.lyrics.index_at(position) if self.lyrics.lines else self._plain_index
        intro = prelude_scroll(self.lyrics, position) if self.lyrics.lines else None
        if not self.snapshot.get("timeline_valid", True):
            index = -1
            intro = None
        if intro:
            self._scroll, index, self._intro_target = intro
            self._intro_active = True
            self._scroll_from = self._scroll
            self._scroll_target = index
        else:
            if self._intro_active:
                self._scroll = self._scroll_from = float(self._intro_target)
                self._scroll_target = self._intro_target
                self._scroll_started = now - .48
                self._intro_active = False
            self._advance_scroll(index, now)
        self._index = index
        if inside and now - self._last_progress > .2:
            self._last_progress = now
            title = self.snapshot.get("title") or "浮光歌词"
            artist = self.snapshot.get("artist") or ""
            label = f"{title}  ·  {artist}" if artist else title
            self.title.setText(QFontMetrics(self.title.font()).elidedText(label, Qt.TextElideMode.ElideRight, self.width() - 45))
            self.title.setToolTip(label)
            self.time_label.setText(f"{format_time(self.position_seconds())} / {format_time(self.snapshot.get('duration', 0))}")
            self.buttons["toggle"].setIcon(icon("pause" if self.snapshot.get("playing") else "play", "#81F4D0"))
            self.buttons["lock"].setIcon(icon("lock" if self.settings.locked else "unlock", "#81F4D0" if self.settings.locked else "#DDE5F0"))
            repeat = self.snapshot.get("repeat", 0)
            self.buttons["repeat"].setIcon(icon("repeat", "#81F4D0" if repeat else "#DDE5F0"))
            self.buttons["repeat"].setToolTip({0: "不循环", 1: "单曲循环", 2: "列表循环"}.get(repeat, "循环") + " · 点击切换")
            for action in ("repeat", "next", "previous", "toggle"):
                self.buttons[action].setEnabled(bool(self.snapshot.get("can_" + action, False)))
            self.progress.setEnabled(bool(self.snapshot.get("can_seek", False)))
            if not self.progress.isSliderDown():
                duration = self.snapshot.get("duration", 0)
                self.progress.setValue(int(self.position_seconds() / duration * 10000) if duration else 0)
        if previous_visual == (self._index, self._scroll, self.hovered, self._intro_active) and self._active_paint_rect is not None:
            # Once a line has settled, only its karaoke fill and the controls
            # change. Avoid re-projecting all the already-painted neighbours.
            self.update(self._active_paint_rect)
            toolbar = self._control_rects.get('toolbar')
            if self.hovered and toolbar:
                self.update(self._transform().mapRect(toolbar).adjusted(-3, -3, 3, 3).toAlignedRect())
        else:
            self.update()

    def resizeEvent(self, event):
        self.toolbar.setGeometry(4, 4, self.width() - 8, self.HEADER - 12)
        super().resizeEvent(event)

    def _draw_text(self, painter, text, x, baseline, font, color, alpha=1, highlight=None):
        alpha *= self.settings.opacity / 100
        font = QFont(font)
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        # Supersample the contours at twice the physical pixel density. Nearest
        # sampling of a barely oversized layer makes projected fine strokes
        # jagged; smooth sampling must remain enabled for both color layers.
        density = math.ceil(max(1, painter.device().devicePixelRatioF()) * 2 * 4) / 4
        layer, origin = _text_layer(text, font.toString(), QColor(color).name(), density, True)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(painter.opacity() * max(0, min(1, alpha)))
        painter.drawImage(QPointF(x, baseline) + origin, layer)
        if highlight is not None and highlight > 0:
            metrics = QFontMetricsF(font)
            whole = min(len(text), int(highlight))
            edge = metrics.horizontalAdvance(text[:whole])
            if whole < len(text):
                edge += (metrics.horizontalAdvance(text[:whole + 1]) - edge) * (highlight - whole)
            played, _ = _text_layer(text, font.toString(), self.settings.color, density, False)
            painter.setClipRect(QRectF(x + origin.x(), baseline + origin.y(),
                                      max(0, edge - origin.x()), layer.height() / density), Qt.ClipOperation.IntersectClip)
            painter.drawImage(QPointF(x, baseline) + origin, played)
        painter.restore()

    def display_text(self, text):
        return simplified(text) if self.settings.simplified else text

    def _transform(self):
        return lyric_transform(self.width(), self.HEADER, self.height() - self.HEADER - 26,
            self.settings.perspective, self.settings.angle, self.settings.vertical_perspective)

    def _control_at(self, position):
        inverse, valid = self._transform().inverted()
        if valid:
            point = inverse.map(QPointF(position))
            for name, rect in self._control_rects.items():
                if rect.contains(point):
                    return name
        return None

    def _control_layout(self, first_top, actual_size, width):
        ratio = min(1.45, max(.8, actual_size / 25))
        left = 18.0
        control_width = min(self.width() - 38, max(300, width))
        unit = min(29 * ratio, control_width / 9)
        y = max(8, first_top - (unit + 52 * ratio + 6))
        progress_y = y + 22 * ratio + unit + 10 * ratio
        return ratio, left, control_width, unit, y, progress_y, QRectF(left - 4, y - 4, control_width + 8, progress_y - y + 20)

    def _draw_controls(self, painter, first_top, actual_size, width):
        self._control_rects = {}
        ratio, left, control_width, unit, y, progress_y, toolbar_rect = self._control_layout(first_top, actual_size, width)
        # Layered Windows windows pass clicks through alpha-zero pixels. A
        # barely visible hit surface makes the whole control area draggable.
        painter.save()
        painter.setOpacity(1)
        painter.fillRect(toolbar_rect, QColor(0, 0, 0, 1))
        painter.restore()
        font = QFont(self.settings.font_family)
        font.setPixelSize(max(11, round(actual_size * .52)))
        font.setBold(self.settings.bold)
        title = self.snapshot.get("title") or "浮光歌词"
        artist = self.snapshot.get("artist", "")
        title = self.display_text(f"{title} · {artist}" if artist else title)
        title = QFontMetrics(font).elidedText(title, Qt.TextElideMode.ElideRight, int(control_width))
        self._draw_text(painter, title, left, y + QFontMetrics(font).ascent(), font, self.settings.normal_color)
        row_y = y + 22 * ratio
        current = self.snapshot
        actions = [("previous", "previous"), ("toggle", "pause" if current.get("playing") else "play"),
                   ("next", "next"), ("repeat", "shuffle" if current.get("repeat") == 3 else "repeat_one" if current.get("repeat") == 1 else "repeat"),
                   ("volume", "volume" if current.get("volume", 0) > 0 else "muted"),
                   ("lock", "lock" if self.settings.locked else "unlock"), ("settings", "settings"), ("hide", "hide")]
        for index, (action, glyph) in enumerate(actions):
            rect = QRectF(left + index * unit, row_y, unit, unit)
            self._control_rects[action] = rect
            enabled = self._control_enabled(action)
            painter.save()
            painter.setOpacity(self.settings.opacity / 100 * (1 if enabled else .38))
            hover = self._feedback.get(action, 0)
            pressed = action == self._pressed_control and action == self._hover_control and enabled
            release = max(0, 1 - (time.monotonic() - self._released_at) / .25) if action == self._released_control else 0
            if hover > .01 or pressed or release > 0:
                fill = QColor(self.settings.color)
                fill.setAlpha(round(25 * hover + (55 if pressed else 0) + 30 * release))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill)
                painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 8, 8)
            if pressed:
                center = rect.center()
                painter.translate(center)
                painter.scale(.9, .9)
                painter.translate(-center)
            color = self.settings.color if action == "toggle" or (action == "lock" and self.settings.locked) or (action == "repeat" and current.get("repeat")) else self.settings.normal_color
            margin = unit * .16
            target = rect.adjusted(margin, margin, -margin, -margin)
            painter.translate(target.topLeft())
            painter.scale(target.width() / 24, target.height() / 24)
            draw_icon(painter, glyph, color)
            painter.restore()
        progress_rect = QRectF(left, progress_y - 11, control_width, 22)
        self._control_rects["seek"] = progress_rect
        painter.setOpacity(self.settings.opacity / 100)
        painter.setPen(QPen(QColor(self.settings.normal_color), 1.4))
        painter.drawLine(QPointF(left, progress_y), QPointF(left + control_width, progress_y))
        duration = current.get("duration", 0)
        shown_position = self.position_seconds()
        progress = min(1, max(0, shown_position / duration)) if duration else 0
        painter.setPen(QPen(QColor(self.settings.color), 2))
        painter.drawLine(QPointF(left, progress_y), QPointF(left + control_width * progress, progress_y))
        painter.setBrush(QColor(self.settings.color))
        painter.drawEllipse(QPointF(left + control_width * progress, progress_y), 2.5 + 1.5 * self._feedback.get("seek", 0), 2.5 + 1.5 * self._feedback.get("seek", 0))
        time_font = QFont(font)
        time_font.setPixelSize(max(9, round(10 * ratio)))
        status = f"{format_time(shown_position)} / {format_time(duration)}" if current.get("timeline_valid", True) else "等待播放器实时进度"
        status_width = QFontMetrics(time_font).horizontalAdvance(status)
        self._draw_text(painter, status, left + control_width - status_width, progress_y + 15 * ratio,
                        time_font, self.settings.normal_color, .95)
        painter.setOpacity(1)
        self._control_rects["toolbar"] = toolbar_rect

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        font = QFont(self.settings.font_family)
        actual_size = max(4, round(self.settings.font_size * self.settings.scale))
        font.setPixelSize(actual_size)
        font.setBold(self.settings.bold)
        apply_lyric_spacing(font, self.settings)
        metrics = QFontMetrics(font)
        line_height = max(actual_size * self.settings.line_spacing, metrics.height() * 1.14)
        body_height = self.height() - self.HEADER - 26
        available = max(1, min(self.settings.lines, int(body_height / line_height)))
        center_y = self.HEADER + body_height / 2
        lines = self.lyrics.lines
        plain = [line.strip() for line in self.lyrics.plain.splitlines() if line.strip()]
        half = (available - 1) // 2
        row_height = QFontMetricsF(font).height() * 1.08
        gap = max(actual_size * .18, line_height - metrics.height() * 1.08) + perspective_line_gap(actual_size, self.settings.vertical_perspective)
        flow_step = row_height * 1.08 + gap
        first_top = center_y - half * flow_step - row_height / 2
        content = tuple((line.text, line.translation if self.settings.translation else '') for line in lines) if lines else tuple((text, '') for text in plain)
        texts, blocks, controls_width = prepare_blocks(content, font.toString(), (self.width() - 38) / 1.08, self.settings.simplified)
        toolbar_rect = self._control_layout(first_top - 8, actual_size, controls_width)[-1]
        # The fixed controls and moving lyrics share one projected plane.
        # Adjacent local clip regions stay separate even with perspective.
        clip_top = max(float(self.HEADER), first_top, toolbar_rect.bottom() + 4)
        center_y = self.HEADER + body_height / 2
        center_y += max(0, clip_top - first_top)
        self._lyric_clip_top = clip_top
        if self.hovered:
            if event.region().intersects(self._transform().mapRect(toolbar_rect).adjusted(-3, -3, 3, 3).toAlignedRect()):
                painter.save()
                painter.setWorldTransform(self._transform(), combine=True)
                self._draw_controls(painter, first_top - 8, actual_size, controls_width)
                painter.restore()
            # Keep the original toolbar's layout and perspective. Clip scrolling
            # text below its screen bounds so it cannot obscure the controls.
        else:
            self._control_rects = {}
        painter.save()
        painter.setClipRect(QRectF(0, 0, self.width(), self.height() - 26))
        painter.setWorldTransform(self._transform(), combine=True)
        painter.setClipRect(QRectF(8, clip_top, self.width() - 16, max(0, self.height() - 26 - clip_top)), Qt.ClipOperation.IntersectClip)
        if lines or plain:
            max_block_height = max(1, self.height() - 26 - clip_top)
            centers, sizes = cached_flow(blocks, gap, max_block_height)
            visible_center = max(0, self._scroll)
            anchor = scroll_anchor(centers, visible_center, self._intro_target if self._intro_active else None)
            if self._intro_active:
                visible_center = index_at_anchor(centers,anchor)
            focus = self._intro_target if self._intro_active else max(0,self._index)
            focus = min(focus, len(blocks) - 1)
            center_y = max(clip_top + sizes[focus] / 2,
                           min(self.height() - 26 - sizes[focus] / 2, center_y))
            # Very tall wrapped sentences fit the viewport without dropping
            # their tail; normal sentences retain the configured font size.
            for i, block in enumerate(blocks):
                difference = i - visible_center
                if available == 1 and i != focus:
                    continue
                window_alpha = max(0, min(1, (available + 1) / 2 - abs(difference)))
                if window_alpha <= 0:
                    continue
                y = center_y + centers[i] - anchor
                emphasis = 1 + .08 * max(0, 1 - abs(difference)) if self._index >= 0 else 1
                text_scale = min(emphasis, sizes[i] / max(1, block.height))
                top, bottom = y - block.height * text_scale / 2, y + block.height * text_scale / 2
                if bottom < clip_top or top > self.height() - 26:
                    continue
                screen_bounds = self._transform().mapRect(QRectF(8, top, self.width() - 16, bottom - top)).adjusted(-4, -4, 4, 4).toAlignedRect()
                if i == self._index:
                    self._active_paint_rect = screen_bounds
                if not event.region().intersects(screen_bounds):
                    continue
                edge_alpha = max(0, min(1, (bottom - clip_top) / max(8, actual_size * .4),
                                        (self.height() - 26 - top) / max(8, actual_size * .4)))
                current = i == self._index
                alpha = (1 if current else max(.65, .91 - abs(difference) * .07)) * window_alpha * edge_alpha
                highlight = None
                if current and lines:
                    line = lines[i]
                    end = next((other.time for other in lines[i + 1:] if other.time > line.time),
                               max(line.time + 5, self.snapshot.get("duration", 0) + self.snapshot.get("lyric_offset", 0)))
                    highlight = line.sung_characters(self.lyric_seconds() + self.settings.offset, end)
                color = self.settings.color if i < self._index else self.settings.normal_color
                paint_block(self, painter, block, font, self.width(), y, text_scale, color, alpha, highlight)
        else:
            title = "纯音乐，静静聆听" if self.lyrics.instrumental else self.status
            idle_font = QFont(self.settings.font_family)
            idle_font.setPixelSize(min(23, self.settings.font_size))
            idle_metrics = QFontMetrics(idle_font)
            title = idle_metrics.elidedText(title, Qt.TextElideMode.ElideRight, self.width() - 38)
            title_width = idle_metrics.horizontalAdvance(title)
            x = (self.width()-18-title_width if self.settings.alignment=='right' else
                 (self.width()-title_width)/2 if self.settings.alignment=='center' else 18)
            self._draw_text(painter, title, x, center_y, idle_font, self.settings.normal_color, .65)
        painter.restore()
        if self.hovered and not self.settings.locked:
            painter.setPen(QPen(QColor("#81F4D0"), 1.5))
            painter.drawLine(self.width() // 2 - 18, self.height() - 4, self.width() // 2 + 18, self.height() - 4)
            for n in (0, 5, 10):
                painter.drawLine(self.width() - 6 - n, self.height() - 6, self.width() - 6, self.height() - 6 - n)

    def mousePressEvent(self, event):
        control = self._control_at(event.position()) if self.hovered else None
        if event.button() == Qt.MouseButton.LeftButton and control:
            self._update_hover(event.position())
            if self._control_enabled(control):
                self._pressed_control = control
            if control == "seek":
                if self.snapshot.get("can_seek"):
                    self._progress_drag = True
                    self._seek_point(event.position())
            self.update()
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.action.emit("menu")
            return
        if event.button() == Qt.MouseButton.LeftButton and not self.settings.locked:
            if event.position().x() > self.width() - 25 and event.position().y() > self.height() - 25:
                self._resize = (event.globalPosition().toPoint(), self.size(), self.settings.scale)
            elif event.position().y() > self.height() - 16:
                self._height_resize = (event.globalPosition().toPoint(), self.height())
            else:
                self._drag = event.globalPosition().toPoint() - self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        self._update_hover(event.position())
        if self._progress_drag:
            self._seek_point(event.position())
            return
        if self._resize:
            point, size, original_scale = self._resize
            delta = event.globalPosition().toPoint() - point
            factor = 1 + (delta.x() * size.width() + delta.y() * size.height()) / (size.width() ** 2 + size.height() ** 2)
            factor = max(.25 / original_scale, min(3 / original_scale, factor))
            self.settings.scale = original_scale * factor
            self.resize(max(350, round(size.width() * factor)), max(210, round(size.height() * factor)))
        elif self._height_resize:
            point, height = self._height_resize
            self.resize(self.width(), max(210, min(1600, height + event.globalPosition().toPoint().y() - point.y())))
        elif self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)
        elif not self.settings.locked and not self._hover_control:
            cursor = Qt.CursorShape.SizeAllCursor
            if event.position().y() > self.height() - 16:
                cursor = Qt.CursorShape.SizeVerCursor
            if event.position().x() > self.width() - 25 and event.position().y() > self.height() - 25:
                cursor = Qt.CursorShape.SizeFDiagCursor
            self.setCursor(cursor)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pressed = self._pressed_control
        self._pressed_control = None
        if self._progress_drag:
            self._progress_drag = False
            self._seek_point(event.position())
            self._released_control, self._released_at = "seek", time.monotonic()
            self.update()
            return
        if pressed:
            if self._control_at(event.position()) == pressed and self._control_enabled(pressed):
                self._released_control, self._released_at = pressed, time.monotonic()
                if pressed == "volume":
                    self._open_volume()
                else:
                    self.action.emit(pressed)
            self.update()
            event.accept()
            return
        if self._drag is not None or self._resize is not None or self._height_resize is not None:
            self._drag = self._resize = self._height_resize = None
            self.geometry_changed.emit()

    def _seek_point(self, point):
        inverse, valid = self._transform().inverted()
        rect = self._control_rects.get("seek")
        if valid and rect and rect.width():
            local = inverse.map(QPointF(point))
            ratio = max(0, min(1, (local.x() - rect.x()) / rect.width()))
            seconds = ratio * self.snapshot.get("duration", 0)
            if self._progress_drag:
                self._pending_seek = seconds
                self.update()
            else:
                self._pending_seek = seconds
                self._seek_sent_at = time.monotonic()
                self._seek_identity = tuple(self.snapshot.get(key) for key in ('source', 'title', 'artist', 'duration'))
                self._seek_was_playing = bool(self.snapshot.get('playing'))
                self._seek_settle = 0
                self.seek_requested.emit(seconds)

    def _open_volume(self):
        if self._volume_menu:
            self._volume_menu.close()
            self._volume_menu.deleteLater()
        menu = VolumeMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Alpha 1 preserves the mouse hit surface on Windows layered windows
        # while leaving the desktop visible without a panel or shadow.
        menu.setStyleSheet("QMenu {background:rgba(0,0,0,1);border:none;padding:1px;} QWidget {background:transparent;} QSlider::groove:vertical {width:2px;background:#768594;margin:3px 0;border-radius:1px;} QSlider::sub-page:vertical {background:#768594;border-radius:1px;} QSlider::add-page:vertical {background:" + self.settings.color + ";border-radius:1px;} QSlider::handle:vertical {height:6px;margin:0 -2px;background:#E5FFF5;border-radius:3px;} QSlider::handle:vertical:hover {background:#FFFFFF;}")
        body = QWidget(menu)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 3, 2, 3)
        slider = VolumeSlider()
        slider.setValue(self._current_volume())
        slider.valueChanged.connect(self._set_volume)
        layout.addWidget(slider)
        action = QWidgetAction(menu)
        action.setDefaultWidget(body)
        menu.addAction(action)
        self._volume_menu, self._volume_slider = menu, slider
        menu.slider = slider
        rect = self._control_rects["volume"]
        menu.ensurePolished()
        menu.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        anchor = self.mapToGlobal(self._transform().map(QPointF(rect.center().x(), rect.top())).toPoint())
        popup_size = menu.sizeHint()
        menu.popup(anchor - QPoint(popup_size.width() // 2, popup_size.height() + 6))

    def _current_volume(self):
        if self._volume_value is not None and time.monotonic() - self._volume_value_at < .5:
            return self._volume_value
        return round(self.snapshot.get("volume", 0))

    def _set_volume(self, value):
        value = max(0, min(100, int(value)))
        self._volume_value, self._volume_value_at = value, time.monotonic()
        self.volume_requested.emit(value)

    def wheelEvent(self, event):
        if self.hovered and self._control_at(event.position()) == "volume" and self._control_enabled("volume"):
            delta = event.angleDelta().y() or event.pixelDelta().y() * 3
            self._volume_wheel_remainder += delta / 120
            steps = math.trunc(self._volume_wheel_remainder)
            self._volume_wheel_remainder -= steps
            if steps:
                self._set_volume(self._current_volume() + steps * 5)
            event.accept()
            return
        if self.settings.locked:
            return
        delta = 1 if event.angleDelta().y() > 0 else -1
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.font_changed.emit(max(14, min(64, self.settings.font_size + delta * 2)))
        elif self.lyrics.plain and not self.lyrics.lines:
            count = len([line for line in self.lyrics.plain.splitlines() if line.strip()])
            self._plain_index = max(0, min(count - 1, self._plain_index - delta))

    def closeEvent(self, event):
        event.ignore()
        self.action.emit("hide")
