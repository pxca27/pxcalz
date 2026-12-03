"""Real QQ/NetEase controls through the same monitor and overlay as KuGou."""
import argparse
import ctypes
from pathlib import Path
import tempfile
import time

from PySide6.QtCore import Qt, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app.core import Settings
from app.lyrics import LyricProvider
from app.media import MediaMonitor
from app.overlay import Overlay


def verify(app, source):
    monitor = MediaMonitor()
    overlay = Overlay(Settings())
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.show()
    overlay.hovered = True
    states = []
    notices = []
    def receive(state):
        states.append(state)
        overlay.snapshot = state
    monitor.snapshot.connect(receive)
    monitor.notice.connect(notices.append)
    overlay.seek_requested.connect(lambda value: monitor.command("seek", value))
    overlay.volume_requested.connect(lambda value: monitor.command("volume", value))
    overlay.action.connect(lambda action: monitor.command(action))
    monitor.command("source", source)
    original = None
    def until(predicate, timeout=15):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if states and predicate(states[-1]):
                return states[-1]
            time.sleep(.01)
        raise AssertionError((states[-1] if states else None, notices))
    def click(action):
        overlay.grab()
        point = overlay._transform().map(overlay._control_rects[action].center()).toPoint()
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=point)
    monitor.start()
    try:
        original = until(lambda s: s.get("source") == source and s.get("timeline_valid") and s.get("can_repeat") and s.get("can_volume"))
        print("PLAYER", source, original, flush=True)
        if original.get("playing"):
            click("toggle")
            until(lambda s: not s.get("playing") and s.get("timeline_valid"))
        click("toggle")
        playing = until(lambda s: s.get("playing") and s.get("timeline_valid"))
        initial = playing["position"]
        until(lambda s: s.get("position", 0) > initial + .7)
        click("toggle")
        until(lambda s: not s.get("playing"))
        # Draw and drag the same projected progress control that users see.
        overlay.grab()
        rect = overlay._control_rects["seek"]
        target = max(5, min(original["duration"] - 8, original["duration"] * .4))
        point = overlay._transform().map(QPointF(rect.left() + rect.width() * target / original["duration"], rect.center().y())).toPoint()
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=overlay._transform().map(rect.center()).toPoint())
        QTest.mouseMove(overlay, point)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=point)
        seeked = until(lambda s: abs(s.get("position", 0) - target) < 1.5)
        print("SEEK", source, seeked["position"], "target", target, flush=True)
        for fraction in (.7, .2, .85):
            next_target = original["duration"] * fraction
            print("SEEK AGAIN", source, next_target, flush=True)
            monitor.command("seek", next_target)
            until(lambda s: abs(s.get("position", 0) - next_target) < 1.5)
        if not states[-1].get("playing"):
            click("toggle")
        resumed = until(lambda s: s.get("playing"))
        until(lambda s: s.get("position", 0) > resumed["position"] + .7)
        click("toggle")
        until(lambda s: not s.get("playing"))
        monitor.command("repeat", "列表循环")
        until(lambda s: s.get("repeat_label") == "列表循环")
        for label in ("随机播放", "单曲循环", "列表循环"):
            click("repeat")
            until(lambda s: s.get("repeat_label") == label)
        click("volume")
        app.processEvents()
        assert overlay._volume_menu.isVisible()
        overlay._volume_slider.setValue(70 if original["volume"] != 70 else 80)
        until(lambda s: s.get("volume") == overlay._volume_slider.value())
        overlay._volume_menu.close()
        with tempfile.TemporaryDirectory() as folder:
            lyrics = LyricProvider(Path(folder)).automatic(original["title"], original["artist"], original["duration"], "integration", False, source)
            assert lyrics.lines
            overlay.set_lyrics(lyrics)
            overlay._index = max(0, lyrics.index_at(target))
            overlay._scroll = overlay._index
            overlay.grab()
            print("LYRICS", source, lyrics.source, len(lyrics.lines), "lines; word timings", sum(bool(line.words) for line in lyrics.lines), flush=True)
        print("PASSED", source, "advancing clock, pause/resume, overlay seek, list/shuffle/single, volume and karaoke", flush=True)
    finally:
        if overlay._volume_menu:
            overlay._volume_menu.close()
        if original and states:
            monitor.command("repeat", original["repeat_label"])
            until(lambda s: s.get("repeat_label") == original["repeat_label"])
            monitor.command("volume", original["volume"])
            until(lambda s: s.get("volume") == original["volume"])
            monitor.command("seek", original["position"])
            until(lambda s: abs(s.get("position", 0) - original["position"]) < 1.5)
            if states[-1].get("playing") != original.get("playing"):
                monitor.command("toggle")
                until(lambda s: s.get("playing") == original.get("playing"))
        overlay.hide()
        monitor.stop()
        assert monitor.wait(7500)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=("qqmusic", "netease", "all"), default="all")
    parser.add_argument("--minimized", action="store_true", help="Verify transport while the native player is minimized")
    args = parser.parse_args()
    app = QApplication([])
    for name, source in (("qqmusic", "Tencent.QQMusic"), ("netease", "cloudmusic.exe")):
        if args.source in (name, "all"):
            import win32gui
            import win32con
            windows = []
            classname = "OrpheusBrowserHost" if name == "netease" else "TXGuiFoundation"
            win32gui.EnumWindows(lambda h, _: windows.append(h) if win32gui.GetClassName(h) == classname and " - " in win32gui.GetWindowText(h) else None, None)
            window = windows[0] if windows else None
            minimized = window and win32gui.IsIconic(window)
            if args.minimized and window:
                ctypes.windll.user32.ShowWindowAsync(window, win32con.SW_MINIMIZE)
            try:
                verify(app, source)
                if args.minimized and window:
                    assert win32gui.IsIconic(window), "Adapter must not restore the player"
            finally:
                if args.minimized and window and not minimized:
                    ctypes.windll.user32.ShowWindowAsync(window, win32con.SW_SHOWNOACTIVATE)


if __name__ == "__main__":
    main()
