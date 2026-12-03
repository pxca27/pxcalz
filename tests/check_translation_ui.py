"""Verify bilingual painting, original karaoke fill and the translation switch."""
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication
from app.core import Settings, Lyrics, LyricLine, LyricWord
from app.lyric_layout import wrap_lyric
from app.overlay import Overlay


def main():
    app = QApplication([])
    settings = Settings(width=720, height=560, font_size=28, perspective=0, alignment='center')
    overlay = Overlay(settings)
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.show()
    overlay.timer.stop()
    overlay.hovered = True
    overlay.snapshot = dict(position=11, duration=180, playing=False, timeline_valid=True,
                            title='Bilingual example', artist='Floating Lyrics')
    overlay.set_lyrics(Lyrics(lines=[
        LyricLine(5, 'Every morning when I wake', translation='每天早晨我醒来'),
        LyricLine(10, 'I try to find my way', 3, [LyricWord(0, 3, 'I try to find my way')], '我尝试着找到我的路'),
        LyricLine(15, 'Keep on being strong', translation='继续坚强走下去'),
    ]))
    overlay._index = overlay._scroll = 1
    calls = []
    original = overlay._draw_text
    def record(painter, text, x, baseline, font, color, alpha=1, highlight=None):
        calls.append((text, font.pixelSize(), highlight, color, alpha))
        original(painter, text, x, baseline, font, color, alpha, highlight)
    with patch.object(overlay, '_draw_text', new=record):
        shot = overlay.grab()
    translation = next(item for item in calls if item[0] == '我尝试着找到我的路')
    sung = next(item for item in calls if item[0] == 'I try to find my way')
    assert translation[1] < sung[1]
    assert 0 < sung[2] < len(sung[0])
    assert abs(translation[2] / len(translation[0]) - sung[2] / len(sung[0])) < .0001
    assert translation[3:] == sung[3:]
    played = next(item for item in calls if item[0] == 'Every morning when I wake')
    played_translation = next(item for item in calls if item[0] == '每天早晨我醒来')
    assert played_translation[3:] == played[3:]
    background = QImage(shot.size(), QImage.Format.Format_ARGB32_Premultiplied)
    background.setDevicePixelRatio(shot.devicePixelRatio())
    background.fill(QColor('#172536'))
    painter = QPainter(background)
    painter.drawPixmap(0, 0, shot)
    painter.end()
    path = Path(__file__).resolve().parents[1] / 'build/translation-preview.png'
    assert background.save(str(path))
    calls.clear()
    settings.translation = False
    with patch.object(overlay, '_draw_text', new=record):
        overlay.grab()
    assert not any(item[0] == '我尝试着找到我的路' for item in calls)
    font = QFont(settings.font_family)
    font.setPixelSize(28)
    full = wrap_lyric('Hello', font, 200, '你好，欢迎回到音乐世界')
    assert full.height > wrap_lyric('Hello', font, 200).height
    overlay.hide()
    print('Translation UI passed: same played/unplayed color and opacity, synchronized fill, wrapping and switch.')


if __name__ == '__main__':
    main()
