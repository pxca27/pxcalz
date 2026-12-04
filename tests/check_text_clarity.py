"""Compare projected cached glyphs against direct vector rendering."""
import json
import math
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

from app.core import Settings
from app.overlay import Overlay, _glyph_outline, _text_layer
from app.text_transform import lyric_transform


def error(image, reference):
    # Both are opaque RGBA images, so compare actual rendered RGB channels.
    return sum(abs(a-b) for a,b in zip(bytes(image.constBits()), bytes(reference.constBits())))


def main():
    app = QApplication([])
    output = Path(__file__).resolve().parents[1] / 'build/text-clarity'
    output.mkdir(parents=True, exist_ok=True)
    settings = Settings(font_family='华文隶书', font_size=22, scale=1.52,
                        color='#f4f424', normal_color='#81ff85', opacity=100)
    owner = Overlay(settings)
    owner.timer.stop()
    text = '编曲：韩贤平 和声：宋马超 Jackson'
    font = QFont(settings.font_family)
    font.setPixelSize(round(settings.font_size * settings.scale))
    font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    results = []
    for density in (1.0, 1.25, 1.5, 2.0):
        images = {}
        for mode in ('previous', 'current', 'vector'):
            image = QImage(math.ceil(552*density), math.ceil(120*density), QImage.Format.Format_ARGB32_Premultiplied)
            image.setDevicePixelRatio(density)
            image.fill(QColor('white'))
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setWorldTransform(lyric_transform(552, 0, 300, -30))
            painter.translate(18, 50)
            if mode == 'current':
                owner._draw_text(painter, text, 0, 0, font, settings.color)
                assert not painter.testRenderHint(QPainter.RenderHint.SmoothPixmapTransform), 'Row must restore painter hints'
            elif mode == 'previous':
                previous_density = math.ceil(max(1, density)*1.08*4)/4
                layer, origin = _text_layer(text, font.toString(), settings.color, previous_density, True)
                painter.drawImage(origin, layer)
            else:
                path = _glyph_outline(text, font.toString())
                stroke = max(.8, min(1.6, font.pixelSize() * .055))
                painter.setPen(QPen(QColor(0, 0, 0, 210), stroke, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.setBrush(QColor(0, 0, 0, 80))
                painter.drawPath(path)
                painter.fillPath(path, QColor(settings.color))
            painter.end()
            images[mode] = image
            image.save(str(output / f'{density}-{mode}.png'))
        old_error = error(images['previous'], images['vector'])
        new_error = error(images['current'], images['vector'])
        assert new_error < old_error * .8, (density, old_error, new_error)
        results.append(dict(screen_density=density, previous_error=old_error, current_error=new_error,
                            reduction=1-new_error/old_error))
    owner.close()
    (output/'results.json').write_text(json.dumps(results, indent=2), 'utf-8')
    print(json.dumps(results), flush=True)
    print('Clarity passed: projected thin strokes closer to native vector reference at 100/125/150/200% display scale.')


if __name__ == '__main__':
    main()
