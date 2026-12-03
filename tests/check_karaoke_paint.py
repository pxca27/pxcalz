"""Raster regression for a single karaoke boundary across projected font runs."""
from pathlib import Path
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter
from app.core import Settings
from app.overlay import Overlay
from app.text_transform import lyric_transform


def main():
    app = QApplication([])
    settings = Settings(font_family='华文隶书', opacity=100,
                        color='#FFFF00', normal_color='#00FF00')
    owner = Overlay(settings)
    owner.timer.stop()
    font = QFont(settings.font_family)
    font.setPixelSize(40)
    output = Path(__file__).resolve().parents[1] / 'build/karaoke-paint'
    output.mkdir(parents=True, exist_ok=True)
    cases = [('你说 - 易烊千玺 (Jackson)', 2), ('我爱你 我爱你', 1.5),
             ('白灯下银杏落叶', 2.5)]
    checks = 0
    for perspective, vertical in [(-30, 0), (30, 0), (0, -25), (0, 25), (0, 0)]:
        transform = lyric_transform(800, 0, 500, perspective, 0, vertical)
        inverse, valid = transform.inverted()
        assert valid
        for index, (text, highlight) in enumerate(cases):
            image = QImage(800, 500, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(QColor('#192335'))
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setWorldTransform(transform)
            owner._draw_text(painter, text, 20, 220, font, settings.normal_color, 1, highlight)
            painter.end()
            metrics = QFontMetricsF(font)
            whole = int(highlight)
            edge = 20 + metrics.horizontalAdvance(text[:whole])
            edge += (metrics.horizontalAdvance(text[:whole + 1]) - metrics.horizontalAdvance(text[:whole])) * (highlight - whole)
            sung_pixels = 0
            for y in range(image.height()):
                for x in range(image.width()):
                    color = image.pixelColor(x, y)
                    if color.red() > 160 and color.green() > 160 and color.blue() < 60:
                        local = inverse.map(QPointF(x + .5, y + .5))
                        assert local.x() <= edge + 4, (text, perspective, vertical, local.x(), edge)
                        sung_pixels += 1
            assert sung_pixels > 0
            image.save(str(output / f'{perspective}_{vertical}_{index}.png'))
            checks += 1
    owner.close()
    print(f'Karaoke paint passed: {checks} raster cases, one projected highlight boundary across Chinese/Latin and repeated text.')


if __name__ == '__main__':
    main()
