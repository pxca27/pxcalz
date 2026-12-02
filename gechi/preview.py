"""Render the real UI on a neutral background for visual review."""
from pathlib import Path
import struct
import sys
import tempfile

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRect, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QFont
from PySide6.QtWidgets import QApplication

from app import core

# Isolate every setting and profile touched by Controller, including cleanup.
preview_data = tempfile.TemporaryDirectory(prefix="floatinglyrics-preview-")
core.DATA_DIR = Path(preview_data.name)

from app.main import Controller
from app.overlay import icon
from app.fonts import load_fonts


app = QApplication(sys.argv)
app.setStyle("Fusion")
load_fonts()
app.setQuitOnLastWindowClosed(False)
controller = Controller(app, demo=True)
controller.overlay.timer.stop()
controller.game_timer.stop()
controller.overlay.resize(550, 500)
controller.overlay.settings.opacity = 95
controller.overlay.settings.font_size = 25
controller.overlay._index = 3
controller.overlay._scroll = 3
controller.overlay.snapshot.update(can_repeat=True, repeat=2, repeat_label="列表循环", can_volume=True, volume=70)
directory = Path(__file__).parent / "预览"
directory.mkdir(exist_ok=True)


def capture():
    overlay = controller.overlay
    for hovered, name in [(False, "01-仅显示歌词.png"), (True, "02-悬停控制栏.png")]:
        overlay.hovered = hovered
        overlay.toolbar.hide()
        overlay.title.setText("沿途的光（界面演示）  ·  浮光歌词")
        overlay.time_label.setText("00:35 / 03:00")
        overlay.progress.setValue(1944)
        overlay.repaint()
        image = QImage(750, 660, QImage.Format.Format_ARGB32)
        painter = QPainter(image)
        gradient = QLinearGradient(0, 0, 750, 660)
        gradient.setColorAt(0, QColor("#233746"))
        gradient.setColorAt(1, QColor("#080E17"))
        painter.fillRect(image.rect(), gradient)
        painter.setPen(QColor("#81F4D0"))
        painter.setFont(QFont("Microsoft YaHei UI", 11))
        painter.drawText(40, 38, "浮光歌词  /  " + ("鼠标靠近时" if hovered else "日常显示"))
        painter.drawPixmap(70, 75, overlay.grab())
        painter.end()
        image.save(str(directory / name))
    overlay._open_volume()
    app.processEvents()
    image = QImage(750, 660, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    painter.fillRect(image.rect(), QColor("#142330"))
    painter.drawPixmap(70, 75, overlay.grab())
    popup_offset = overlay._volume_menu.pos() - overlay.pos() + QPoint(70, 75)
    painter.drawPixmap(popup_offset, overlay._volume_menu.grab())
    painter.end()
    image.save(str(directory / "08-音量调节.png"))
    overlay._volume_menu.close()
    controller.dialog.refresh(controller.settings, controller.overlay.snapshot)
    controller.dialog.show()
    for index, name in [(0, "03-外观与快捷键.png"), (1, "04-歌词搜索.png"), (2, "05-游戏显示.png"), (3, "06-配置管理.png")]:
        controller.dialog.tabs.setCurrentIndex(index)
        app.processEvents()
        controller.dialog.grab().save(str(directory / name))
    controller.dialog.tabs.setCurrentIndex(0)
    controller.dialog.tabs.widget(0).ensureWidgetVisible(controller.dialog.perspective, 0, 100)
    app.processEvents()
    controller.dialog.grab().save(str(directory / "07-四向透视.png"))
    assets = Path(__file__).parent / "assets"
    assets.mkdir(exist_ok=True)
    png = QBuffer()
    png.open(QIODevice.OpenModeFlag.WriteOnly)
    icon("app", size=256).pixmap(256, 256).save(png, "PNG")
    data = bytes(png.data())
    (assets / "app.ico").write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(data), 22) + data)
    app.exit(0)


QTimer.singleShot(300, capture)
app.exec()
preview_data.cleanup()
