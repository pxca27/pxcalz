"""Drag the actual overlay through MediaMonitor into KuGou, then restore time."""
import time
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app.core import Settings
from app.kugou import local_lyrics
from app.media import MediaMonitor
from app.overlay import Overlay


def main():
    app = QApplication([])
    overlay = Overlay(Settings())
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.show()
    overlay.hovered = True
    monitor = MediaMonitor()
    states = []
    def receive(state):
        states.append(state)
        overlay.snapshot = state
    monitor.snapshot.connect(receive)
    overlay.seek_requested.connect(lambda seconds: monitor.command("seek", seconds))
    def until(predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if states and predicate(states[-1]):
                return states[-1]
            time.sleep(.01)
        raise AssertionError(states[-1] if states else "No media snapshot")
    original = None
    monitor.command("source", "kugou")
    monitor.start()
    try:
        original = until(lambda s: s.get("source") == "kugou" and s.get("timeline_valid"))
        original_at = time.monotonic()
        lyrics = local_lyrics(original["title"], original.get("artist", ""))
        if lyrics:
            overlay.set_lyrics(lyrics)
        overlay.grab()
        target = original["position"] + 8
        if target > original["duration"] - 5:
            target = max(3, original["position"] - 8)
        rect = overlay._control_rects["seek"]
        start = overlay._transform().map(rect.center()).toPoint()
        end = overlay._transform().map(QPointF(rect.left() + rect.width() * target / original["duration"], rect.center().y())).toPoint()
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(overlay, end)
        assert overlay._pending_seek is not None
        assert overlay.pos().x() == overlay.settings.x
        released_at = time.monotonic()
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
        state = until(lambda s: abs(s.get("position", 0) - target) < 1.5)
        print(f"Actual overlay drag accepted by KuGou: {original['position']:.2f} -> {state['position']:.2f}; response {time.monotonic()-released_at:.3f}s", flush=True)
        # A paused decoder must also accept the seek, with its state preserved.
        if state.get("playing"):
            monitor.command("toggle")
            until(lambda s: not s.get("playing") and s.get("timeline_valid"))
        target = max(1, min(original["duration"]-2, target - 4))
        monitor.command("seek", target)
        until(lambda s: abs(s.get("position", 0) - target) < 1)
        print("Paused seek accepted; restoring the original playback state.", flush=True)
    finally:
        if original and states:
            target = min(original["duration"] - 1, original["position"] + (time.monotonic() - original_at if original.get("playing") else 0))
            monitor.command("seek", target)
            until(lambda s: abs(s.get("position", 0) - target) < 1.5)
            if states[-1].get("playing") != original.get("playing"):
                monitor.command("toggle")
                until(lambda s: s.get("playing") == original.get("playing"))
        overlay.hide()
        monitor.stop()
        assert monitor.wait(7500)


if __name__ == "__main__":
    main()
