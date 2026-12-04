import unittest
from app.qq_timeline import excerpt_origin, align_snapshot, merge_native, track_matches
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
