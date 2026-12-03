import unittest
from app.timeline import SampleClock, lyric_clock, playback_window, verified_system_position
from app.timeline import prelude_scroll
from app.core import Lyrics, LyricLine


class TimelineTests(unittest.TestCase):
    def test_intro_keeps_credits_and_arrives_at_first_sung_timestamp(self):
        lyrics = Lyrics('歌曲','歌手',[LyricLine(0,'歌曲 - 歌手'),LyricLine(.1,'制作人：甲'),
                        LyricLine(.2,'编曲：乙'),LyricLine(20,'第一句演唱'),LyricLine(24,'第二句演唱')])
        before = lyrics.to_dict()
        states = [prelude_scroll(lyrics, seconds) for seconds in (0,5,10,15,19.9,20)]
        self.assertEqual(states[0][:2], (0,0))
        self.assertTrue(all(a[0] <= b[0] for a,b in zip(states,states[1:])))
        self.assertEqual(states[-1], (3,3,3))
        self.assertLess(states[-2][1],3)
        self.assertIsNone(prelude_scroll(lyrics,20.01))
        self.assertEqual(lyrics.to_dict(),before)

    def test_intro_seek_and_pause_use_song_position_not_wall_clock(self):
        lyrics = Lyrics('Song','Singer',[LyricLine(0,'Song - Singer'),LyricLine(1,'作曲：甲'),LyricLine(10,'Hello')])
        later = prelude_scroll(lyrics,8)
        self.assertEqual(prelude_scroll(lyrics,8),later)
        self.assertLess(prelude_scroll(lyrics,2)[0],later[0])

    def test_song_without_intro_uses_existing_scroll(self):
        self.assertIsNone(prelude_scroll(Lyrics(lines=[LyricLine(5,'直接开唱')]),3))

    def test_sung_refrain_matching_song_title_is_not_a_credit(self):
        lyrics = Lyrics('喜欢你','歌手',[LyricLine(0,'喜欢你 - 歌手'),LyricLine(1,'编曲：甲'),
                        LyricLine(10,'喜欢你'),LyricLine(15,'后面继续演唱')])
        self.assertEqual(prelude_scroll(lyrics,10),(2,2,2))

    def test_system_clock_cannot_keep_pre_seek_time_after_native_jump(self):
        native = dict(position=30, at=10, timeline_valid=True)
        self.assertEqual(verified_system_position(80, native, True, 10.1), 30.1)
        self.assertEqual(verified_system_position(30.42, native, True, 10.1), 30.42)
        self.assertEqual(verified_system_position(80, native, False, 10.1), 30)
    def test_trial_origin_is_added_only_to_lyrics(self):
        for source in ('kugou', 'qqmusic', 'netease'):
            snapshot = playback_window(96, 80, 140)
            snapshot['source'] = source
            self.assertEqual(snapshot['position'], 16)
            self.assertEqual(snapshot['duration'], 60)
            self.assertEqual(lyric_clock(snapshot['position'], snapshot), 96)
            # Seeking to 20 seconds of this excerpt means 100 in the recording.
            self.assertEqual(lyric_clock(20, snapshot), 100)

    def test_short_track_is_not_stretched_to_full_recording(self):
        snapshot = playback_window(12, 0, 23)
        self.assertEqual(lyric_clock(12, snapshot), 12)
        self.assertEqual(snapshot['duration'], 23)

    def test_coarse_samples_move_continuously_and_never_backwards(self):
        clock = SampleClock()
        positions = []
        for index in range(31):
            now = index / 10
            raw = 20 + int(now) * 1.02
            sample = dict(source='cloudmusic.exe', title='歌', artist='歌手', playing=True,
                          duration=240, lyric_offset=0, timeline_valid=True, position=raw, at=now)
            positions.append(clock.apply(sample, now)['position'])
        self.assertGreater(positions[-1], positions[0] + 2.8)
        self.assertTrue(all(0 < b - a <= .13 for a, b in zip(positions, positions[1:])))

    def test_seek_and_pause_do_not_keep_old_interpolation(self):
        clock = SampleClock()
        state = dict(source='cloudmusic.exe', title='歌', playing=True, duration=240,
                     timeline_valid=True, position=80, at=0)
        clock.apply(state, 0)
        self.assertEqual(clock.apply(dict(state, position=20), .1)['position'], 20)
        self.assertEqual(clock.apply(dict(state, position=160), .2)['position'], 160)
        paused = clock.apply(dict(state, position=160, playing=False), .3)
        self.assertEqual(clock.apply(paused, 3)['position'], 160)

    def test_stale_native_clock_stops_extrapolating(self):
        clock = SampleClock()
        state = dict(source='cloudmusic.exe', title='歌', playing=True, duration=240,
                     timeline_valid=True, position=20, at=0)
        clock.apply(state, 0)
        for index in range(1, 30):
            result = clock.apply(state, index / 10)
        self.assertLessEqual(result['position'], 21.5)
