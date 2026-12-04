"""Deadline-based frame pacing; display refresh and lyric time stay independent."""
import math
import time

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal

FRAME_RATES = (0, 30, 60, 90, 120, 144, 165, 180, 240)


def target_rate(selected, refresh):
    if selected in FRAME_RATES and selected:
        return float(selected)
    return max(30.0, min(360.0, refresh)) if math.isfinite(refresh) and refresh > 0 else 60.0


class FrameClock(QObject):
    timeout = Signal()

    def __init__(self, widget):
        super().__init__(widget)
        self.widget = widget
        self.rate = 60.0
        self._screen = None
        self._window = None
        self._deadline = 0.0
        self._active = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._fire)
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Hide:
            self._timer.stop()
        elif event.type() == QEvent.Type.Show and self._active:
            self.refresh()
            self._deadline = time.perf_counter() + 1 / self.rate
            self._schedule()
        return False

    def refresh(self, *_):
        window = self.widget.window().windowHandle()
        if window is not self._window:
            if self._window:
                self._window.screenChanged.disconnect(self.refresh)
            self._window = window
            if window:
                window.screenChanged.connect(self.refresh)
        screen = self.widget.screen()
        if screen is not self._screen:
            if self._screen:
                self._screen.refreshRateChanged.disconnect(self.refresh)
            self._screen = screen
            if screen:
                screen.refreshRateChanged.connect(self.refresh)
        rate = target_rate(self.widget.settings.frame_rate, screen.refreshRate() if screen else 60)
        if rate != self.rate:
            self.rate = rate
            self._deadline = time.perf_counter() + 1 / rate
            if self._active:
                self._schedule()

    def start(self):
        self._active = True
        self.refresh()
        self._deadline = time.perf_counter() + 1 / self.rate
        self._schedule()

    def stop(self):
        self._active = False
        self._timer.stop()

    def isActive(self):
        return self._active

    def _schedule(self):
        if self.widget.isVisible():
            self._timer.start(max(1, math.ceil((self._deadline - time.perf_counter()) * 1000)))

    def _fire(self):
        self.refresh()
        self.timeout.emit()
        if not self._active:
            return
        period = 1 / self.rate
        self._deadline += period
        now = time.perf_counter()
        if self._deadline <= now:
            self._deadline += (math.floor((now - self._deadline) / period) + 1) * period
        self._schedule()
