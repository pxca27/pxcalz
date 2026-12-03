"""Switch ten shuffled tracks per player, briefly observe lyrics, then drag seek."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
import gc
import json
from pathlib import Path
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app.core import Settings, identity, Lyrics
from app.lyrics import LyricProvider
from app.media import MediaMonitor
from app.overlay import Overlay


def verify(app, source, count, folder):
    monitor = MediaMonitor()
    monitor.preferred = source
    monitor.auto_sync = True
    overlay = Overlay(Settings(perspective=0))
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.show()
    overlay.hovered = True
    overlay.allow_raise = lambda: False
    states = []
    notices = []
    monitor.snapshot.connect(lambda value: (states.append(value), setattr(overlay, 'snapshot', value)))
    monitor.notice.connect(notices.append)
    overlay.seek_requested.connect(lambda seconds: monitor.command('seek', seconds))
    pool = ThreadPoolExecutor(max_workers=3)
    provider = LyricProvider(folder / 'lyrics')
    results = []
    def pump(seconds=.03):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(.005)
    def until(predicate, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pump()
            if states and predicate(states[-1]):
                return states[-1]
        raise RuntimeError(str(states[-1] if states else 'No player state') + str(notices[-2:]))
    original = None
    monitor.start()
    try:
        original = until(lambda s: s.get('source') == source and s.get('timeline_valid') and s.get('can_repeat'), 16)
        monitor.command('repeat', '随机播放')
        until(lambda s: s.get('repeat_label') == '随机播放')
        seen = set()
        for number in range(1, count + 1):
            before = states[-1].get('title')
            monitor.command('next')
            started = time.monotonic()
            row = dict(player=source, number=number)
            try:
                song = until(lambda s: s.get('title') and s['title'] != before and s.get('timeline_valid'), 14)
                for _ in range(4):
                    key = song.get('title'), song.get('artist')
                    if key not in seen:
                        break
                    before = song['title']
                    monitor.command('next')
                    song = until(lambda s: s.get('title') and s['title'] != before and s.get('timeline_valid'))
                seen.add((song['title'], song.get('artist')))
                row.update(title=song['title'], artist=song.get('artist'), duration=song['duration'],
                           switch_seconds=round(time.monotonic() - started, 3))
                overlay.set_lyrics(Lyrics())
                if song.get('playing'):
                    monitor.command('toggle')
                    until(lambda s: not s.get('playing'))
                future = pool.submit(provider.automatic, song['title'], song.get('artist', ''), song['duration'],
                                     identity(song['title'], song.get('artist', '') + source), source == 'kugou', source)
                deadline = time.monotonic() + 16
                early_local = None
                while not future.done() and time.monotonic() < deadline:
                    if source in ('kugou', 'Tencent.QQMusic'):
                        from app.qqlyrics import local_qq_lyrics
                        from app.kugou import local_lyrics
                        from app.players import qq_cache_files
                        early_local = (local_qq_lyrics(song['title'], song.get('artist', '')) if source == 'Tencent.QQMusic' and qq_cache_files(song['title'], song.get('artist', ''))
                                       else local_lyrics(song['title'], song.get('artist', '')) if source == 'kugou' else None)
                        if early_local:
                            break
                    pump(.05)
                if future.done() or early_local:
                    try:
                        lyrics = early_local or future.result()
                    except Exception:
                        from app.qqlyrics import local_qq_lyrics
                        from app.kugou import local_lyrics
                        lyrics = None
                        while time.monotonic() < deadline and not lyrics:
                            lyrics = (local_qq_lyrics(song['title'], song.get('artist', '')) if source == 'Tencent.QQMusic'
                                      else local_lyrics(song['title'], song.get('artist', '')) if source == 'kugou' else None)
                            if source == 'cloudmusic.exe':
                                break
                            if not lyrics:
                                pump(.1)
                        if not lyrics:
                            raise
                    if source in ('kugou', 'Tencent.QQMusic') and lyrics.source not in ('酷狗本地 KRC', 'QQ本地 QRC'):
                        from app.qqlyrics import local_qq_lyrics
                        from app.kugou import local_lyrics
                        while time.monotonic() < deadline:
                            local = (local_qq_lyrics(song['title'], song.get('artist', '')) if source == 'Tencent.QQMusic'
                                     else local_lyrics(song['title'], song.get('artist', '')))
                            if local:
                                lyrics = local
                                break
                            pump(.1)
                    overlay.set_lyrics(lyrics)
                    row.update(lyrics_source=lyrics.source, lyric_lines=len(lyrics.lines),
                               word_lines=sum(bool(line.words) for line in lyrics.lines),
                               translated_lines=sum(bool(line.translation) for line in lyrics.lines),
                               lyric_load_seconds=round(time.monotonic() - started, 3))
                else:
                    row['lyrics_error'] = 'Lyrics not loaded within 16 seconds'
                # Drag the projected seek control through the actual overlay.
                song = until(lambda s: s.get('title') == song['title'] and s.get('timeline_valid') and s.get('can_seek'), 6)
                pump(.5)
                song = states[-1]
                row['duration'] = song['duration']
                overlay.hovered = True
                overlay.grab()
                rect = overlay._control_rects['seek']
                target = max(2, min(song['duration'] - 3, song['duration'] * (.27 if number % 2 else .58)))
                to = overlay._transform().map(QPointF(rect.left() + rect.width() * target / song['duration'], rect.center().y())).toPoint()
                from_point = overlay._transform().map(rect.center()).toPoint()
                QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=from_point)
                QTest.mouseMove(overlay, to)
                QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=to)
                pump(.03)
                held = overlay.position_seconds()
                row['seek_release_error'] = round(abs(held - target), 3)
                try:
                    seeked = until(lambda s: s.get('title') == song['title'] and abs(s.get('position', 0) - target) < 1.5, 5)
                except RuntimeError:
                    current = states[-1]
                    if current.get('title') != song['title'] or abs(current.get('duration', 0) - song['duration']) < 1.5:
                        raise
                    row['trial_window_changed_during_seek'] = True
                    overlay._pending_seek = None
                    overlay.hovered = True
                    overlay.grab()
                    rect = overlay._control_rects['seek']
                    target = current['duration'] * (.27 if number % 2 else .58)
                    to = overlay._transform().map(QPointF(rect.left() + rect.width() * target / current['duration'], rect.center().y())).toPoint()
                    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=overlay._transform().map(rect.center()).toPoint())
                    QTest.mouseMove(overlay, to)
                    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=to)
                    seeked = until(lambda s: s.get('title') == song['title'] and abs(s.get('position', 0) - target) < 1.5, 6)
                    row['duration'] = current['duration']
                row['seek_error'] = round(abs(seeked['position'] - target), 3)
                pump(.9)
                if not states[-1].get('playing'):
                    monitor.command('toggle')
                    until(lambda s: s.get('playing'))
                # Let the native paused->playing notification settle before
                # measuring steady playback, rather than treating that state
                # transition as spontaneous lyric drift.
                pump(1.5)
                if row.get('lyrics_error') and source in ('kugou', 'Tencent.QQMusic'):
                    from app.qqlyrics import local_qq_lyrics
                    from app.kugou import local_lyrics
                    local = (local_qq_lyrics(song['title'], song.get('artist', '')) if source == 'Tencent.QQMusic'
                             else local_lyrics(song['title'], song.get('artist', '')))
                    if local:
                        overlay.set_lyrics(local)
                        row.pop('lyrics_error', None)
                        row.update(lyrics_source=local.source, lyric_lines=len(local.lines),
                                   word_lines=sum(bool(line.words) for line in local.lines),
                                   translated_lines=sum(bool(line.translation) for line in local.lines),
                                   lyric_load_seconds=round(time.monotonic() - started, 3), cache_arrived_after_resume=True)
                # Only a few seconds per track. Measure frame-sized lyric
                # changes, not subjective audio/lyric correctness claims.
                positions = []
                frame_times = []
                words = []
                scrolls = []
                index_errors = []
                begin = time.monotonic()
                while time.monotonic() - begin < 2.6:
                    pump(.016)
                    pos = overlay.lyric_seconds()
                    frame_times.append(time.monotonic())
                    positions.append(pos)
                    overlay.tick()
                    scrolls.append(overlay._scroll)
                    lyrics = overlay.lyrics
                    index = lyrics.index_at(pos)
                    index_errors.append(overlay._index != index)
                    if 0 <= index < len(lyrics.lines):
                        line = lyrics.lines[index]
                        end = lyrics.lines[index + 1].time if index + 1 < len(lyrics.lines) else line.time + 8
                        words.append((index, line.sung_characters(pos, end)))
                steps = [b - a for a, b in zip(positions, positions[1:])]
                row['max_progress_step'] = round(max(steps, default=0), 3)
                row['max_observation_interval'] = round(max((b-a for a,b in zip(frame_times,frame_times[1:])),default=0),3)
                row['max_clock_step_error'] = round(max((abs((positions[i+1]-positions[i])-(frame_times[i+1]-frame_times[i])) for i in range(len(positions)-1)),default=0),3)
                row['max_progress_backstep'] = round(min(steps, default=0), 3)
                row['observation_start'] = round(positions[0], 3)
                row['observation_end'] = round(positions[-1], 3)
                row['playing_samples'] = sum(s.get('playing', False) for s in states[-20:])
                row['progress_advances'] = positions[-1] > positions[0] + 1
                row['max_word_step'] = round(max((b[1] - a[1] for a, b in zip(words, words[1:]) if a[0] == b[0]), default=0), 3)
                row['rendered_index_errors'] = sum(index_errors)
                row['max_scroll_step'] = round(max((abs(b - a) for a,b in zip(scrolls,scrolls[1:])), default=0), 3)
                row['vocal_alignment'] = 'not measured; compared with native player timestamps'
                row['passed'] = bool(row.get('lyric_lines') and row['seek_error'] < 1.5 and row['progress_advances']
                                     and row['rendered_index_errors'] == 0)
            except Exception as exc:
                row['error'] = str(exc)
                row['passed'] = False
            results.append(row)
            (folder / (source.replace('.', '_') + '.json')).write_text(json.dumps(results, ensure_ascii=False, indent=2), 'utf-8')
            print(json.dumps(row, ensure_ascii=False), flush=True)
            gc.collect()
    finally:
        if original and states:
            monitor.command('repeat', original['repeat_label'])
            try:
                until(lambda s: s.get('repeat_label') == original['repeat_label'])
                if states[-1].get('playing') != original.get('playing'):
                    monitor.command('toggle')
                    until(lambda s: s.get('playing') == original.get('playing'))
            except Exception as exc:
                print('Restore playback state:', exc, flush=True)
        overlay.hide()
        monitor.stop()
        assert monitor.wait(7500)
        pool.shutdown(wait=False, cancel_futures=True)
    return results


def main():
    gc.disable()
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', choices=('all', 'kugou', 'qqmusic', 'netease'), default='all')
    parser.add_argument('--count', type=int, default=10)
    args = parser.parse_args()
    folder = Path(__file__).resolve().parents[1] / 'build/30-song-regression'
    folder.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setStyle('Fusion')
    all_results = []
    for kind, source in (('kugou', 'kugou'), ('qqmusic', 'Tencent.QQMusic'), ('netease', 'cloudmusic.exe')):
        if args.source in ('all', kind):
            async def pause_others():
                from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
                manager = await Manager.request_async()
                for session in manager.get_sessions():
                    if session.source_app_user_model_id in ('kugou','Tencent.QQMusic','cloudmusic.exe') and session.source_app_user_model_id != source and int(session.get_playback_info().playback_status) == 4:
                        await session.try_toggle_play_pause_async()
            asyncio.run(pause_others())
            all_results.extend(verify(app, source, args.count, folder))
    print('TOTAL', len(all_results), 'PASSED', sum(row['passed'] for row in all_results), flush=True)


if __name__ == '__main__':
    main()
