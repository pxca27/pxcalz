"""Observe a playing NetEase session without changing player state."""
import time
import asyncio
import argparse
from PySide6.QtWidgets import QApplication
from app.media import MediaMonitor


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--play-for-test', action='store_true')
    args = parser.parse_args()
    async def playback(restore=None):
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        manager = await Manager.request_async()
        session = next(s for s in manager.get_sessions() if s.source_app_user_model_id == 'cloudmusic.exe')
        playing = int(session.get_playback_info().playback_status) == 4
        wanted = True if restore is None else restore
        if playing != wanted:
            assert await session.try_toggle_play_pause_async()
        return playing
    original = asyncio.run(playback()) if args.play_for_test else None
    app = QApplication([])
    monitor = MediaMonitor()
    monitor.preferred = 'cloudmusic.exe'
    states = []
    monitor.snapshot.connect(states.append)
    monitor.start()
    deadline = time.monotonic() + 6
    try:
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.005)
    finally:
        monitor.stop()
        assert monitor.wait(7500)
        if original is not None:
            asyncio.run(playback(original))
    valid = [state for state in states if state.get('timeline_valid') and state.get('playing')]
    assert len(valid) > 15, 'Play NetEase before checking the live clock'
    valid = valid[-15:]
    for before, after in zip(valid, valid[1:]):
        assert before['title'] == after['title'], 'Track changed during observation'
        step = after['position'] - before['position']
        assert 0 < step < .4, (before, after)
    print('NetEase clock passed: continuous frame samples without backward fill or one-second word jumps.')


if __name__ == '__main__':
    main()
