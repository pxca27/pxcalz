"""Connect to already-paused clients and control them without initial playback."""
import argparse
from pathlib import Path
import json
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core import Settings, identity
from app.lyrics import LyricProvider
from app.media import MediaMonitor
from app.overlay import Overlay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=('netease', 'qqmusic', 'kugou'), default='netease')
    parser.add_argument('--output', type=Path, default=Path('build/native-connection.json'))
    args = parser.parse_args()
    args.output.unlink(missing_ok=True)
    source = {'netease':'cloudmusic.exe', 'qqmusic':'Tencent.QQMusic', 'kugou':'kugou'}[args.source]
    app = QApplication([])
    monitor = MediaMonitor()
    monitor.preferred = source
    overlay = Overlay(Settings(perspective=0))
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.allow_raise = lambda: False
    overlay.show()
    states, notices = [], []
    monitor.snapshot.connect(lambda state: (states.append(state), setattr(overlay, 'snapshot', state)))
    monitor.notice.connect(notices.append)
    overlay.action.connect(lambda action: monitor.command(action))

    def until(predicate, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if states and predicate(states[-1]):
                return dict(states[-1])
            time.sleep(.01)
        raise AssertionError((states[-1] if states else None, notices))

    original = None
    result = {}
    monitor.start()
    try:
        original = until(lambda state: state.get('source') == source and state.get('can_toggle'))
        if original.get('playing'):
            monitor.command('toggle')
            until(lambda state: not state.get('playing'))
        # Reconnect from scratch while paused; no user must press native play.
        monitor.stop()
        assert monitor.wait(7500)
        states.clear()
        monitor = MediaMonitor()
        monitor.preferred = source
        monitor.snapshot.connect(lambda state: (states.append(state), setattr(overlay, 'snapshot', state)))
        monitor.notice.connect(notices.append)
        monitor.start()
        paused = until(lambda state: state.get('source') == source and state.get('can_toggle') and not state.get('playing'))
        result.update(source=source, title=paused.get('title'), connected_while_paused=True,
                      media_session=paused.get('media_session', True), sources=paused.get('sources'))
        overlay.hovered = True
        overlay.grab()
        button = overlay._transform().map(overlay._control_rects['toggle'].center()).toPoint()
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=button)
        started = until(lambda state: state.get('playing') and state.get('timeline_valid'))
        advanced = until(lambda state: state.get('playing') and
                         (state.get('position', 0) > started['position'] + 1 or state.get('title') != started.get('title')))
        changed = advanced.get('title') != started.get('title')
        result.update(overlay_play_accepted=True, track_transition=changed,
                      real_clock_advanced=None if changed else advanced['position']-started['position'])
        if paused.get('title'):
            lyrics = LyricProvider().automatic(paused['title'], paused.get('artist', ''), paused.get('duration', 0),
                        identity(paused['title'], paused.get('artist', '')+'|'+source), source=='kugou', source)
            assert lyrics.lines
            result.update(lyric_source=lyrics.source, lyric_lines=len(lyrics.lines))
        result['passed'] = True
    finally:
        if original and states and states[-1].get('playing') != original.get('playing'):
            monitor.command('toggle')
            until(lambda state: state.get('playing') == original.get('playing'))
        monitor.stop()
        assert monitor.wait(7500)
        overlay.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), 'utf-8')
    print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()
