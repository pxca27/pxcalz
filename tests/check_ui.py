"""Exercise the actual Qt widgets, preview, native hotkey and profile lifecycle."""
from dataclasses import asdict
import ctypes
import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QAbstractSpinBox

from app.core import LyricLine, Lyrics, Settings
from app.fonts import load_fonts
from app.main import Controller
from app.widgets import DotSlider


app = QApplication([])
app.setStyle("Fusion")
app.setQuitOnLastWindowClosed(False)
families = load_fonts()
assert "Noto Sans SC" in families
assert "Noto Serif SC" in families

with tempfile.TemporaryDirectory() as temp:
    directory = Path(temp)
    Settings(shortcut="Ctrl+Alt+Shift+F12").save(directory / "settings.json")
    with patch("app.core.DATA_DIR", directory), patch("app.main.DATA_DIR", directory), patch("app.dialog.DATA_DIR", directory), patch("app.lyrics.DATA_DIR", directory):
        controller = Controller(app, demo=True)
        controller.overlay.timer.stop()
        controller.game_timer.stop()
        controller.open_settings()
        app.processEvents()
        dialog = controller.dialog
        # A delivered settings action must restore an already-minimized dialog.
        dialog.showMinimized()
        app.processEvents()
        assert dialog.isMinimized()
        controller.action("settings")
        app.processEvents()
        assert dialog.isVisible() and not dialog.isMinimized()
        assert not controller.overlay.allow_raise(), "The overlay must not cover the settings dialog"
        # Native visibility can differ from Qt's cached visible state. A
        # delivered settings action must restore that actual HWND as well.
        hwnd = int(dialog.winId())
        ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), 0)
        controller.action("settings")
        app.processEvents()
        assert ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(hwnd))
        dialog.close_preview()
        assert controller.overlay.allow_raise()
        controller.action("settings")
        app.processEvents()
        assert dialog.isVisible() and not dialog.isMinimized()
        for spin in dialog.findChildren(QAbstractSpinBox):
            assert spin in dialog._sliders and not spin.isHidden(), "Every numeric parameter must have an editable value beside slider/buttons"
        assert len(dialog._sliders) == 14
        less, label, more = dialog._step_controls[dialog.offset]
        more.click()
        assert dialog.offset.value() == .1 and label.text() == "0.1 秒"
        less.click()
        assert dialog.offset.value() == 0
        dialog._sliders[dialog.angle].setValue(125)
        assert dialog.angle.value() == 12.5
        dialog.angle.setValue(0)
        original = asdict(controller.settings)
        dialog.translation.setChecked(False)
        assert not controller.overlay.settings.translation
        assert not dialog.collect_values().translation
        dialog.auto_sync.setChecked(False)
        assert not controller.overlay.settings.auto_sync
        assert not dialog.collect_values().auto_sync
        dialog.translation.setChecked(True)
        dialog.auto_sync.setChecked(True)
        first = dialog.preview_canvas.grab().toImage()
        dialog.size.setValue(33)
        dialog.bold.setChecked(True)
        dialog.perspective.setValue(-28)
        dialog.vertical_perspective.setValue(20)
        app.processEvents()
        assert controller.overlay.settings.font_size == 33
        assert controller.overlay.settings.bold
        assert dialog.preview_canvas.settings.perspective == -28
        assert dialog.preview_canvas.settings.vertical_perspective == 20
        dialog.letter_spacing.setValue(2.5)
        assert controller.overlay.settings.letter_spacing == 2.5
        assert dialog.collect_values().letter_spacing == 2.5
        assert asdict(controller.settings) == original, "Preview must not mutate saved settings"
        assert dialog.preview_canvas.grab().toImage() != first
        old_size, old_scale = dialog.size.value(), dialog.scale.value()
        dialog.area_height.setValue(650)
        assert dialog.size.value() == old_size and dialog.scale.value() == old_scale
        assert controller.overlay.height() == 650
        slider = dialog._sliders[dialog.scale]
        slider.setValue(170)
        assert dialog.scale.value() == 170
        assert controller.overlay.settings.scale == 1.7
        dialog.close_preview()
        assert asdict(controller.overlay.settings) == original
        controller.open_settings()
        dialog.perspective.setValue(26)
        dialog.vertical_perspective.setValue(-17)
        dialog.apply()
        saved = Settings.load(directory / "settings.json")
        assert saved.perspective == 26 and saved.vertical_perspective == -17
        with patch("app.dialog.QInputDialog.getText", return_value=("测试配置", True)):
            dialog.save_profile()
        paths = list((directory / "profiles").glob("*.json"))
        assert len(paths) == 4
        before_selection = asdict(controller.settings)
        dialog.tabs.setCurrentIndex(3)
        images = []
        for i in range(dialog.profile_list.count()):
            dialog.profile_list.setCurrentRow(i)
            path = Path(dialog.profile_list.item(i).data(Qt.ItemDataRole.UserRole))
            expected = Settings.from_dict(json.loads(path.read_text("utf-8"))["settings"])
            app.processEvents()
            assert asdict(dialog.preview_canvas.settings) == asdict(expected)
            assert asdict(controller.settings) == before_selection
            images.append(dialog.preview_canvas.grab().toImage())
        assert any(image != images[0] for image in images[1:])
        dialog.tabs.setCurrentIndex(0)
        assert asdict(dialog.preview_canvas.settings) == asdict(dialog.collect_values())
        for i in range(dialog.profile_list.count()):
            if "测试配置" in dialog.profile_list.item(i).text():
                dialog.profile_list.setCurrentRow(i)
        dialog.perspective.setValue(-10)
        dialog.load_profile()
        assert controller.settings.perspective == 26
        # A real WM_HOTKEY event must toggle the overlay without focus.
        before = controller._visible
        ctypes.windll.user32.PostThreadMessageW(ctypes.windll.kernel32.GetCurrentThreadId(), 0x312, controller.hotkey.active_id, 0)
        for _ in range(4):
            app.processEvents()
        assert controller._visible != before, "Global hotkey event was not delivered"
        controller.toggle_visibility()
        # Verify the separate bottom-edge handle only changes display height.
        dialog.close_preview()
        overlay = controller.overlay
        controller.settings.locked = False
        original_size, original_scale = controller.settings.font_size, controller.settings.scale
        old_height = overlay.height()
        p = QPoint(overlay.width() // 2, old_height - 6)
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=p)
        QTest.mouseMove(overlay, p + QPoint(0, 45))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=p + QPoint(0, 45))
        assert overlay.height() == old_height + 45
        assert controller.settings.font_size == original_size and controller.settings.scale == original_scale
        overlay.hovered = True
        overlay.snapshot.update(can_seek=True, timeline_valid=True)
        overlay.grab()
        assert not overlay.toolbar.isVisible(), "Old opaque toolbar must remain hidden"
        for name in ("toggle", "seek", "volume", "settings"):
            rect = overlay._control_rects[name]
            mapped = overlay._transform().map(rect.center())
            assert overlay._control_at(mapped) == name, (name, mapped)
        seek_events = []
        overlay.seek_requested.connect(seek_events.append)
        rect = overlay._control_rects["seek"]
        target = overlay._transform().map(rect.center())
        overlay._seek_point(target)
        assert abs(seek_events[-1] - overlay.snapshot["duration"] / 2) < .01
        assert overlay.display_text("一個人眺望碧海和藍天") == "一个人眺望碧海和蓝天"
        # A KRC created after metadata arrival must recover automatically and
        # prevent an already-running online lookup from clearing the result.
        controller._key = "delayed-local"
        overlay.snapshot['source'] = 'kugou'
        overlay.set_lyrics(Lyrics())
        late = Lyrics("迟到的缓存", "歌手", [LyricLine(1, "自动同步")], source="酷狗本地 KRC")
        def finish_local_worker():
            pool = controller.local_pool
            pool.waitForDone(2000)
            deadline = time.monotonic() + 2
            while controller._local_retry_active and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(.005)
            assert not controller._local_retry_active
        with patch("app.lyrics.local_lyrics", side_effect=[None, late]):
            controller._retry_local_lyrics(controller._key, overlay.snapshot)
            finish_local_worker()
            assert not overlay.lyrics.lines
            old_request = controller._request
            controller._retry_local_lyrics(controller._key, overlay.snapshot)
            finish_local_worker()
            assert overlay.lyrics.lines[0].text == "自动同步"
            controller._lookup_failed(old_request, controller._key, "网络连接失败")
            assert overlay.lyrics.lines[0].text == "自动同步"
            assert controller.provider.cached(controller._key).lines == late.lines
        controller.cleanup()
        dialog.hide()
print("UI integration passed: bundled fonts, live preview, cancel/apply, height handle, circular slider, profiles, global hotkey.")
