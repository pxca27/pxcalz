import unittest
import asyncio
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
from app.qq_timeline import excerpt_origin, align_snapshot, merge_native, track_matches, fetch_track, cached_track, save_track
from app.media import MediaMonitor
from app.timeline import lyric_clock, SampleClock


class QQExcerptTests(unittest.TestCase):
    def setUp(self):
        self.track=dict(name='歌曲',singer=[dict(name='歌手')],interval=233,
                        file=dict(b_30s=45000,e_30s=105000,try_begin=65000,try_end=95000))

    def test_nonzero_clip_origin_and_alternate_preview(self):
        self.assertEqual(excerpt_origin(self.track,60.055),45)
        self.assertEqual(excerpt_origin(self.track,30),65)
        state=align_snapshot(dict(position=12,duration=60),self.track)
        self.assertEqual(lyric_clock(12,state),57)
        self.assertEqual(state['position'],12)

    def test_zero_origin_explicit_intro_and_full_track(self):
        self.track['file'].update(b_30s=0,e_30s=60000)
        self.assertEqual(excerpt_origin(self.track,60),0)
        self.assertEqual(excerpt_origin(self.track,233),0)

    def test_unknown_and_conflicting_preview_never_guess_or_stretch(self):
        self.assertIsNone(excerpt_origin(self.track,45))
        self.track['file'].update(try_begin=65000,try_end=125000)
        self.assertIsNone(excerpt_origin(self.track,60))
        self.assertNotIn('lyric_offset',align_snapshot(dict(duration=60),self.track))

    def test_detail_page_full_duration_does_not_replace_sixty_second_window(self):
        system=dict(position=18.5,duration=60.055,at=10,timeline_valid=True,playing=True)
        native=dict(position=18,duration=233,at=9.8,timeline_valid=True,playing=False)
        result=merge_native(system,native,self.track)
        self.assertEqual(result['duration'],60.055)
        self.assertEqual(result['position'],18.5)
        self.assertTrue(result['playing'])
        self.assertEqual(result['lyric_offset'],45)

    def test_seek_correction_and_excerpt_switch_reset_clock(self):
        state=dict(source='Tencent.QQMusic',title='歌曲',playing=True,position=20,
                   duration=60,timeline_valid=True,at=0,lyric_offset=45)
        clock=SampleClock();clock.apply(state,0)
        updated=clock.apply(dict(state,position=5,lyric_offset=65),.1)
        self.assertEqual(updated['position'],5)
        self.assertEqual(lyric_clock(5,updated),70)

    def test_metadata_must_match_recording_singer_and_length(self):
        self.assertTrue(track_matches(self.track,'歌曲','歌手',233))
        self.assertFalse(track_matches(self.track,'歌曲 (Live)','歌手',233))
        self.assertFalse(track_matches(self.track,'歌曲','别人',233))
        self.assertFalse(track_matches(self.track,'歌曲','歌手',200))

    def test_smartbox_fallback_requires_verified_details_and_duration(self):
        def query(url,params):
            if '/soso/' in url:raise TimeoutError('legacy endpoint timeout')
            if '/smartbox_' in url:return dict(data=dict(song=dict(itemlist=[dict(mid='right',id='1',singer='歌手')])) )
            return dict(req=dict(data=dict(track_info=dict(self.track,mid='right'))))
        with tempfile.TemporaryDirectory() as folder,patch('app.qq_timeline.DATA_DIR',Path(folder)), \
             patch('app.qq_timeline.qq_recording_duration',return_value=233),patch('app.qq_timeline._json',side_effect=query):
            result=fetch_track('歌曲','歌手')
            self.assertEqual(result['mid'],'right')
            self.assertEqual(cached_track('歌曲','歌手'),result)

    def test_metadata_cache_is_reused_offline_but_rejects_other_recording(self):
        with tempfile.TemporaryDirectory() as folder,patch('app.qq_timeline.DATA_DIR',Path(folder)), \
             patch('app.qq_timeline.qq_recording_duration',return_value=233) as duration:
            save_track('歌曲','歌手',self.track)
            self.assertEqual(cached_track('歌曲','歌手'),self.track)
            duration.return_value=200
            self.assertIsNone(cached_track('歌曲','歌手'))

    def test_metadata_cache_expires_and_wrong_singer_is_not_written(self):
        with tempfile.TemporaryDirectory() as folder,patch('app.qq_timeline.DATA_DIR',Path(folder)), \
             patch('app.qq_timeline.qq_recording_duration',return_value=233):
            save_track('歌曲','其他人',self.track)
            self.assertIsNone(cached_track('歌曲','其他人'))
            save_track('歌曲','歌手',self.track)
            with patch('app.qq_timeline.time.time',return_value=time.time()+31*86400):
                self.assertIsNone(cached_track('歌曲','歌手'))

    def test_clip_state_cannot_be_disabled_by_absent_trial_banner(self):
        state=align_snapshot(dict(position=12,duration=60,trial=False,lyric_offset=45),self.track)
        self.assertTrue(state['trial'])
        self.assertEqual(state['lyric_offset'],45)

    def test_hidden_qq_native_label_cannot_pull_live_clock_backwards(self):
        system=dict(position=42.5,duration=60.055,at=20,timeline_valid=True,playing=True)
        native=dict(position=34,duration=60,at=20,timeline_valid=True,window_hidden=True)
        result=merge_native(system,native,self.track)
        self.assertEqual(result['position'],42.5)
        self.assertEqual(result['lyric_offset'],45)
        self.assertIn('托盘',result['timeline_source'])

    def test_monitor_retains_verified_metadata_across_a_b_a_switch(self):
        monitor=MediaMonitor();monitor._qq_tracks[('歌曲','歌手')]=self.track
        with patch('app.media.cached_track',return_value=None):
            self.assertIs(monitor._qq_track('歌曲','歌手'),self.track)
            # Another cached song avoids starting any network tasks in this test.
            monitor._qq_tracks[('B','歌手')]=dict(self.track,name='B')
            monitor._qq_track('B','歌手')
            self.assertIs(monitor._qq_track('歌曲','歌手'),self.track)

    def test_failed_metadata_retries_after_two_seconds_not_sixty(self):
        async def run():
            monitor=MediaMonitor();clock=[10]
            with patch('app.media.cached_track',return_value=None),patch('app.media.fetch_track',return_value=None), \
                 patch('app.media.time.monotonic',side_effect=lambda:clock[0]):
                monitor._qq_track('歌曲','歌手')
                await monitor._qq_metadata_task
                monitor._qq_track('歌曲','歌手')
                self.assertEqual(monitor._qq_metadata_retry,12)
                clock[0]=12.1;monitor._qq_track('歌曲','歌手')
                self.assertIsNotNone(monitor._qq_metadata_task)
                await monitor._qq_metadata_task
        asyncio.run(run())

    def test_slow_diagnostics_do_not_block_playback_poll_caller(self):
        async def run():
            monitor=MediaMonitor();release=threading.Event();entered=threading.Event()
            def slow(kind):
                entered.set();release.wait(2);return dict(version='test')
            with patch('app.media.client_details',side_effect=slow):
                start=time.perf_counter();monitor._refresh_details()
                self.assertLess(time.perf_counter()-start,.05)
                try:
                    for _ in range(100):
                        if entered.is_set():break
                        await asyncio.sleep(.001)
                    self.assertTrue(entered.is_set())
                    self.assertFalse(monitor._details_task.done())
                finally:release.set()
                await monitor._details_task
                monitor._refresh_details()
                self.assertEqual(monitor._client_details['qqmusic']['version'],'test')
        asyncio.run(run())
