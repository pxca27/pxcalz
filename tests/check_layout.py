"""Long lyrics, stationary preview backgrounds and compact control placement."""
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.core import LyricLine, Lyrics, Settings
from app.lyric_layout import block_flow, paint_block, scroll_anchor, wrap_lyric, index_at_anchor
from app.overlay import Overlay
from app.preview_widget import LyricPreview
from app.text_transform import apply_lyric_spacing


def main():
    app = QApplication([])
    output = Path(__file__).resolve().parents[1] / "预览" / "修复验证"
    output.mkdir(parents=True, exist_ok=True)
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(34)
    text = "今生的爱情故事 不会再改变 一直到很久以后依然记得我们最初的约定"
    block = wrap_lyric(text, font, 320)
    assert len(block.rows) > 1
    assert "".join(row.text for row in block.rows) == text
    assert max(row.width for row in block.rows) < 322
    emoji = "把星光✨和月亮🌙留给你 一直到所有故事都有回声"
    wrapped = wrap_lyric(emoji, font, 200)
    assert "".join(row.text for row in wrapped.rows) == emoji
    for row in wrapped.rows:
        assert emoji[row.start:row.start + len(row.text)] == row.text
    centers, sizes = block_flow([block, wrapped], 10, 600)
    assert centers[1] - sizes[1] / 2 >= centers[0] + sizes[0] / 2 + 9.99
    assert abs(scroll_anchor(centers, .5) - (centers[0] + centers[1]) / 2) < .0001
    # A tall production row must not abruptly change intro velocity when its
    # row boundary is crossed. Progress maps to pixel distance across the intro.
    irregular = (10,40,210,240)
    anchors = [scroll_anchor(irregular,position,3) for position in (0,.75,1.5,2.25,3)]
    assert anchors == [10,67.5,125,182.5,240]
    assert index_at_anchor(irregular,125) > 1
    assert scroll_anchor(irregular,index_at_anchor(irregular,125)) == 125

    # Inspect each wrapped row's highlight, including the transition into row 2.
    calls = []
    class Recorder:
        settings = Settings()
        def _draw_text(self, painter, text, x, baseline, font, color, alpha, highlight):
            calls.append((text, highlight))
    image = QImage(500, 500, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    sung = block.rows[1].start + 1.5
    paint_block(Recorder(), painter, block, font, 400, 250, 1, "#FFFFFF", 1, sung)
    painter.end()
    assert calls[0][1] == len(block.rows[0].text)
    assert calls[1][1] == 1.5
    assert "".join(value for value, _ in calls) == text

    # Original and translated wrapped rows share the right margin even while
    # the active sentence is enlarged; highlighting remains left-to-right.
    aligned=[]
    class RightRecorder:
        settings=Settings(alignment='right')
        def _draw_text(self,painter,text,x,baseline,font,color,alpha,highlight):
            origin=painter.worldTransform().map(QPointF(0,0)).x()
            from PySide6.QtGui import QFontMetricsF
            end=origin+QFontMetricsF(font).horizontalAdvance(text)*1.08
            aligned.append((end,highlight))
    dual=wrap_lyric(text,font,320,'Every journey has an echo through the night')
    painter=QPainter(image)
    paint_block(RightRecorder(),painter,dual,font,400,250,1.08,'#FFFFFF',1,5)
    painter.end()
    assert all(abs(end-382)<.01 for end,_ in aligned),aligned

    overlay = Overlay(Settings(width=552, height=850, font_size=22, scale=1.52,
                               line_spacing=2.2, perspective=-30, lines=9))
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.show()
    overlay.hovered = True
    overlay.snapshot = dict(title="界面效果示例", artist="浮光歌词", position=25, duration=180,
                            playing=False, timeline_valid=True, can_toggle=True, can_seek=True)
    texts = ["想你时 你在脑海", "想你时 你在心田", text, "我一直在你身旁 从未走远", "水有多长"]
    overlay.set_lyrics(Lyrics(lines=[LyricLine(10 + index * 6, value) for index, value in enumerate(texts)]))
    overlay._index = overlay._scroll = 2
    seen = []
    original = overlay._draw_text
    def record(painter, value, *args, **kwargs):
        seen.append(value)
        return original(painter, value, *args, **kwargs)
    # A Mock stores arguments and would retain the active QPainter after
    # paintEvent returns. Replace the callback without retaining native objects.
    with patch.object(overlay, "_draw_text", new=record):
        shot = overlay.grab()
    actual_font = QFont(overlay.settings.font_family)
    actual_font.setPixelSize(round(overlay.settings.font_size * overlay.settings.scale))
    apply_lyric_spacing(actual_font,overlay.settings)
    expected = wrap_lyric(text, actual_font, (overlay.width() - 38) / 1.08)
    assert all(row.text in seen for row in expected.rows), "Every part of the active sentence must be painted"
    assert not any("…" in value for value in seen)
    result = QImage(shot.size(), QImage.Format.Format_ARGB32_Premultiplied)
    result.setDevicePixelRatio(shot.devicePixelRatio())
    result.fill(QColor("#152533"))
    painter = QPainter(result)
    painter.drawPixmap(0, 0, shot)
    painter.end()
    result.save(str(output / "03-长歌词完整换行.png"))
    # The gap is measured on their shared plane, before perspective projection.
    assert 0 < overlay._lyric_clip_top - overlay._control_rects["toolbar"].bottom() < 36
    overlay.hide()

    preview = LyricPreview(Settings(width=552, height=430))
    preview.timer.stop()
    preview.resize(550, 430)
    preview.show()
    app.processEvents()
    first = preview.grab().toImage()
    preview.set_settings(replace(preview.settings, height=1000, scale=1.52, perspective=-30))
    app.processEvents()
    second = preview.grab().toImage()
    assert first.size() == second.size()
    ratio = first.devicePixelRatio()
    # Side strips contain only background; height, scale and perspective must
    # leave every pixel untouched instead of resizing it into a narrow column.
    for x, y in [(3, 50), (3, 200), (3, 350), (547, 100), (547, 300)]:
        assert first.pixelColor(round(x * ratio), round(y * ratio)) == second.pixelColor(round(x * ratio), round(y * ratio))
    assert first != second
    second.save(str(output / "04-铺满固定背景.png"))
    preview.hide()
    print("Layout passed: complete wrapping, Unicode offsets, per-row karaoke fill, reserved line heights, compact toolbar and fixed full-viewport background.")


if __name__ == "__main__":
    main()
