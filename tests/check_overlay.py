"""Rendering and pointer regressions for the floating lyrics transport."""
from pathlib import Path
import math
import time
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from app.core import LyricLine, Lyrics, Settings
from app.overlay import Overlay


def main():
    app = QApplication([])
    overlay = Overlay(Settings(width=530, height=450, perspective=18, font_size=27))
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.show()
    app.processEvents()
    overlay.hovered = True
    overlay.snapshot = dict(title="沿着音乐的方向", artist="浮光歌词", position=18, duration=160,
                            playing=False, timeline_valid=True, rate=1, can_seek=True,
                            can_toggle=True, can_next=True, can_previous=True, can_repeat=True)
    texts = ["风经过城市的路口", "把晚霞轻轻留在身后", "让音乐陪着我向前走", "这一刻自由不需要理由", "总有星光落在你左右"]
    overlay.set_lyrics(Lyrics(lines=[LyricLine(8 + i * 4, text) for i, text in enumerate(texts)]))
    overlay._index = 2
    overlay._scroll = 2
    output = Path(__file__).resolve().parents[1] / "预览" / "修复验证"
    output.mkdir(parents=True, exist_ok=True)

    # Screen clipping protects every toolbar pixel even during transformed scroll.
    with patch("app.overlay.time.monotonic", return_value=100):
        first = overlay.grab().toImage()
        ratio = first.devicePixelRatio()
        header_height = math.ceil((overlay._transform().mapRect(overlay._control_rects["toolbar"]).bottom() + 6) * ratio)
        body_height = first.height() - header_height - math.ceil(26 * ratio)
        toolbar_path = QPainterPath()
        toolbar_path.addRect(overlay._control_rects["toolbar"])
        toolbar_path = overlay._transform().map(toolbar_path)
        def toolbar_pixels(value):
            result = QImage(value.size(), value.format())
            result.setDevicePixelRatio(ratio)
            result.fill(Qt.GlobalColor.transparent)
            painter = QPainter(result)
            painter.setClipPath(toolbar_path)
            painter.drawImage(0, 0, value)
            painter.end()
            return result
        overlay._scroll = 2.7
        second = overlay.grab().toImage()
        assert toolbar_pixels(first) == toolbar_pixels(second)
        assert first != second
        overlay._scroll = 2
        overlay.hovered = False
        hidden = overlay.grab().toImage()
        assert first.copy(0, header_height, first.width(), body_height) == hidden.copy(0, header_height, first.width(), body_height), "Toolbar visibility must not change the lyric area"
        assert not overlay._control_rects
        overlay.hovered = True
    overlay._scroll = 2
    preview = QImage(overlay.size(), QImage.Format.Format_ARGB32_Premultiplied)
    preview.fill(QColor("#21123B"))
    painter = QPainter(preview)
    painter.drawImage(0, 0, overlay.grab().toImage())
    painter.end()
    preview.save(str(output / "01-歌词与状态栏.png"))

    # Animation is determined by elapsed time, independent of frame frequency.
    overlay._scroll = overlay._scroll_from = 2
    overlay._scroll_target = 2
    overlay._advance_scroll(3, 10)
    overlay._advance_scroll(3, 10.24)
    assert abs(overlay._scroll - 2.5) < .001
    overlay._advance_scroll(3, 10.48)
    assert abs(overlay._scroll - 3) < .001
    overlay._advance_scroll(20, 11)
    assert overlay._scroll == 20

    # Intro metadata follows a separate visual schedule and reaches the first
    # sung line at its cue; later lines keep the existing 0.48-second animation.
    original_lyrics = overlay.lyrics
    original_snapshot = dict(overlay.snapshot)
    overlay.set_lyrics(Lyrics('歌曲','歌手',[LyricLine(0,'歌曲 - 歌手'),LyricLine(.1,'编曲：甲'),
                      LyricLine(20,'第一句演唱'),LyricLine(24,'第二句演唱')]))
    overlay.snapshot.update(position=20,playing=False)
    overlay.tick()
    assert overlay._index == 2 and overlay._scroll == 2
    overlay.snapshot.update(position=20.1)
    overlay.tick()
    assert overlay._scroll == 2
    overlay._advance_scroll(3,30)
    overlay._advance_scroll(3,30.24)
    assert abs(overlay._scroll-2.5)<.001
    overlay.set_lyrics(original_lyrics)
    overlay.snapshot = original_snapshot
    overlay.hovered = True

    # Active text paints the sung prefix, leaving the remaining glyphs white.
    image = QImage(240, 70, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    font = QFont("Arial")
    font.setPixelSize(36)
    overlay._draw_text(painter, "MMMM", 8, 48, font, "#FFFFFF", highlight=2)
    painter.end()
    def accent_count(left, right):
        return sum(1 for x in range(left, right) for y in range(70)
                   if (c := image.pixelColor(x, y)).alpha() > 100 and c.green() > c.red() + 30)
    assert accent_count(8, 60) > 100
    assert accent_count(76, 140) == 0

    overlay._scroll = 2
    overlay.grab()
    assert "rate" not in overlay._control_rects
    target = overlay._transform().map(overlay._control_rects["toggle"].center()).toPoint()
    events = []
    overlay.action.connect(events.append)
    QTest.mouseMove(overlay, target)
    overlay._feedback["toggle"] = 1
    hover = overlay.grab().toImage()
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=target)
    assert not events
    pressed = overlay.grab().toImage()
    assert hover != pressed
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=target)
    assert events == ["toggle"]
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=target)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 250))
    assert events == ["toggle"], "Dragging out cancels the click"
    overlay.snapshot["can_toggle"] = False
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=target)
    assert events == ["toggle"], "Disabled controls must not send commands"
    seek_events = []
    overlay.seek_requested.connect(seek_events.append)
    rect = overlay._control_rects["seek"]
    start = overlay._transform().map(rect.center()).toPoint()
    end = overlay._transform().map(rect.topLeft() + (rect.bottomRight() - rect.topLeft()) * .75).toPoint()
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, end)
    assert not seek_events
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
    assert len(seek_events) == 1 and abs(seek_events[0] - 120) < 1
    # A delayed player reply must not flash the old pre-seek position.
    held = overlay.position_seconds()
    assert abs(held - seek_events[0]) < .2
    overlay.snapshot.update(position=15, at=time.monotonic())
    assert abs(overlay.position_seconds() - held) < .2
    overlay.snapshot.update(position=seek_events[0], at=time.monotonic())
    assert abs(overlay.position_seconds() - held) < .2
    overlay.snapshot.update(can_volume=True, volume=68)
    overlay.grab()
    volumes = []
    overlay.volume_requested.connect(volumes.append)
    target = overlay._transform().map(overlay._control_rects["volume"].center()).toPoint()
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=target)
    app.processEvents()
    assert overlay._volume_menu.isVisible()
    assert overlay._volume_slider.value() == 68
    overlay._volume_slider.setValue(42)
    assert volumes == [42]
    slider = overlay._volume_slider
    menu = overlay._volume_menu
    assert slider.orientation() == Qt.Orientation.Vertical
    assert not menu.findChildren(QLabel), "Volume popup must have no text"
    assert menu.width() <= 22 and 68 <= menu.height() <= 80
    anchor_rect = overlay._control_rects["volume"]
    anchor = overlay.mapToGlobal(overlay._transform().map(QPointF(anchor_rect.center().x(), anchor_rect.top())).toPoint())
    assert abs(menu.geometry().center().x() - anchor.x()) <= 1
    assert menu.geometry().bottom() < anchor.y() - 4, "Volume track must sit above the speaker button"
    popup_image = menu.grab().toImage()
    assert popup_image.pixelColor(0, 0).alpha() <= 1, "Popup must have no opaque background"
    assert menu.windowFlags() & Qt.WindowType.NoDropShadowWindowHint
    def wheel(widget, point, amount):
        event = QWheelEvent(QPointF(point), QPointF(widget.mapToGlobal(point)), QPoint(), QPoint(0, amount),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(widget, event)
    wheel(slider, slider.rect().center(), 120)
    assert slider.value() == 47 and volumes[-1] == 47
    wheel(menu, menu.rect().center(), -120)
    assert slider.value() == 42 and volumes[-1] == 42
    # Direct track clicks and drags both work over the full vertical range.
    top = QPoint(slider.width() // 2, 1)
    bottom = QPoint(slider.width() // 2, slider.height() - 2)
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=top)
    assert slider.value() == 100
    QTest.mouseMove(slider, bottom)
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=bottom)
    assert slider.value() == 0 and volumes[-1] == 0
    slider.setValue(68)
    menu.grab().save(str(output / "02-竖向音量.png"))
    overlay._volume_menu.close()
    overlay.settings.locked = True
    overlay._volume_value = None
    wheel(overlay, target, 120)
    wheel(overlay, target, 120)
    assert volumes[-2:] == [73, 78], "Wheel updates must accumulate before the player snapshot catches up"
    # A tray wake can take longer than the normal seek timeout. Keep the
    # selected position until the real clock arrives; never flash the old one.
    overlay.snapshot=dict(source='Tencent.QQMusic',player='qqmusic',window_hidden=True,
                          title='歌曲',artist='歌手',duration=60,position=45,at=103,playing=True)
    overlay._pending_seek=12
    overlay._progress_drag=False
    overlay._seek_sent_at=100
    overlay._seek_was_playing=True
    overlay._seek_identity=tuple(overlay.snapshot.get(key) for key in ('source','title','artist','duration'))
    overlay._seek_settle=0
    with patch('app.overlay.time.monotonic',return_value=103):
        assert overlay.position_seconds()==12
        assert overlay._pending_seek==12
        overlay.snapshot.update(position=12.4)
        assert abs(overlay.position_seconds()-12)<.001
        assert overlay._pending_seek is None
    overlay._pending_seek=12
    overlay._seek_settle=0
    overlay.snapshot.update(position=45,at=106)
    with patch('app.overlay.time.monotonic',return_value=106):
        assert overlay.position_seconds()==45
        assert overlay._pending_seek is None, 'An ignored seek must eventually show the actual player clock'
    overlay.hide()
    print("Overlay passed: fixed toolbar, scrolling, lyric fill, pointer feedback, seeking and text-free vertical volume with dragging and wheel adjustment.")


if __name__ == "__main__":
    main()
