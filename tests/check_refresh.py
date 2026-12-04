"""Measure real Qt paint callbacks, distinct from compositor/display delivery."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import statistics
import time
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication
from app.core import Settings, Lyrics, LyricLine, LyricWord
from app.dialog import SettingsDialog
from app.lyrics import LyricProvider
from app.overlay import Overlay
from app.preview_widget import LyricPreview
from PySide6.QtCore import QThreadPool


class MeasuredOverlay(Overlay):
    def paintEvent(self, event):
        started = time.perf_counter()
        super().paintEvent(event)
        self.samples.append((time.perf_counter(), (time.perf_counter() - started) * 1000))


class MeasuredPreview(LyricPreview):
    def paintEvent(self, event):
        started = time.perf_counter()
        super().paintEvent(event)
        self.samples.append((time.perf_counter(), (time.perf_counter() - started) * 1000))


def pump(seconds):
    loop = QEventLoop()
    QTimer.singleShot(round(seconds * 1000), loop.quit)
    loop.exec()


def measure(widget, label, seconds):
    widget.samples = []
    pump(seconds)
    samples = widget.samples
    samples = [item for item in samples if item[0] >= samples[0][0] + .8]
    assert len(samples) >= 10, (label, len(samples))
    row = dict(label=label, target=widget.timer.rate, frames=len(samples),
               paint_fps=(len(samples)-1)/(samples[-1][0]-samples[0][0]),
               paint_mean_ms=statistics.mean(item[1] for item in samples),
               paint_p95_ms=sorted(item[1] for item in samples)[int(len(samples)*.95)])
    print(json.dumps(row, ensure_ascii=True), flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--seconds', type=float, default=3.5)
    parser.add_argument('--output', type=Path, default=Path('build/refresh-regression.json'))
    args = parser.parse_args()
    app = QApplication([])
    app.setStyle('Fusion')
    settings = Settings.load(args.settings) if args.settings else Settings()
    settings = replace(settings, x=20, y=20)
    overlay = MeasuredOverlay(settings)
    overlay.samples = []
    overlay.allow_raise = lambda: False
    overlay.snapshot = dict(source='test', title='Refresh benchmark', playing=True,
                            position=35, at=time.monotonic(), duration=400, timeline_valid=True)
    text = '把故事唱给明天听 Jackson 每段旅程都有回声'
    overlay.set_lyrics(Lyrics(lines=[LyricLine(i*3, text, 3, [LyricWord(0, 3, text)],
                        'Let every journey echo through the night') for i in range(120)]))
    overlay.show()
    results = []
    for rate in (60, 180, 0):
        overlay.settings = replace(settings, frame_rate=rate)
        overlay.timer.refresh()
        results.append(measure(overlay, f'overlay-{rate or "auto"}', args.seconds))
    class TestScreen(QObject):
        refreshRateChanged = Signal(float)
        hz = 144.0
        def refreshRate(self):
            return self.hz
    fake_screen = TestScreen()
    with patch.object(overlay, 'screen', return_value=fake_screen):
        overlay.timer.refresh()
        assert overlay.timer.rate == 144
        fake_screen.hz = 165
        fake_screen.refreshRateChanged.emit(165)
        assert overlay.timer.rate == 165
        overlay.settings = replace(settings, frame_rate=90)
        fake_screen.refreshRateChanged.emit(165)
        assert overlay.timer.rate == 90
    overlay.settings = replace(settings, frame_rate=0)
    overlay.timer.refresh()
    # Settings changes are live, persist in profiles, and refresh back correctly.
    dialog = SettingsDialog(settings, LyricProvider(), QThreadPool.globalInstance())
    for rate in (30, 60, 90, 120, 144, 165, 180, 240, 0):
        dialog.frame_rate.setCurrentIndex(dialog.frame_rate.findData(rate))
        assert dialog.collect_values().frame_rate == rate
        assert abs(dialog.preview_canvas.timer.rate - (rate or dialog.preview_canvas.screen().refreshRate())) < .01
    dialog.refresh(replace(settings, frame_rate=144), {})
    assert dialog.frame_rate.currentData() == 144
    dialog.close()
    # Hidden windows stop scheduling paints and resume with no accumulated debt.
    overlay.hide()
    before = len(overlay.samples)
    pump(.15)
    assert not overlay.timer._timer.isActive() and len(overlay.samples) == before
    overlay.show()
    pump(.15)
    assert len(overlay.samples) > before
    preview = MeasuredPreview(replace(settings, frame_rate=0))
    preview.samples = []
    preview.resize(550, 520)
    preview.move(650, 20)
    preview.source = overlay
    preview.use_current = True
    preview.show()
    overlay.samples = []
    results.append(measure(preview, 'preview-with-overlay', args.seconds))
    samples = overlay.samples
    samples = [item for item in samples if item[0] >= samples[0][0] + .8]
    results.append(dict(label='overlay-with-preview', target=overlay.timer.rate,
                        frames=len(samples), paint_fps=(len(samples)-1)/(samples[-1][0]-samples[0][0]),
                        paint_mean_ms=statistics.mean(item[1] for item in samples)))
    overlay.hide()
    results.append(measure(preview, 'preview-alone', args.seconds))
    preview.close()
    overlay.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(dict(screen_hz=app.primaryScreen().refreshRate(),
        results=results, scope='Qt paint callbacks; compositor presentation was not measured'),
        ensure_ascii=False, indent=2), 'utf-8')
    print('Refresh controls, profiles, hidden-window suspension and resumed painting passed.', flush=True)


if __name__ == '__main__':
    main()
