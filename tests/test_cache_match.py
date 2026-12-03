from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from app.cache_match import content_overlap, find_cached_by_content
from app.core import Lyrics, LyricLine
from app.lyrics import LyricProvider
from app.songmatch import singer_matches, title_matches


def lyrics(title='展示歌名', artist='歌手甲', times=(0, 4, 8)):
    texts = ('让远方的灯火照亮我们的归途', '每一次相逢都藏着温柔的答案', '当最后一片晚霞落在我的窗前')
    return Lyrics(title, artist, [LyricLine(time, text) for time, text in zip(times, texts)], source='QQ本地 QRC')


class ContentCacheTests(unittest.TestCase):
    def test_chorus_only_cache_matches_middle_of_complete_song(self):
        excerpt = lyrics(times=(1, 5, 9))
        full = replace(lyrics(times=(100, 104, 108)), lines=[LyricLine(5, '完整歌曲前奏这里没有副歌的词句')] + lyrics(times=(100, 104, 108)).lines + [LyricLine(180, '最后的尾声走向安静远方')])
        self.assertEqual(content_overlap(full, excerpt), 1)
        records = [dict(path=Path('opaque.qrc'), title='旧文件名', artist='歌手甲', lyrics=excerpt)]
        with patch('app.cache_match._records', return_value=records):
            result = find_cached_by_content(full, '展示歌名 (片段)', '歌手甲', 'Tencent.QQMusic')
        self.assertEqual([line.time for line in result.lines], [1, 5, 9])

    def test_same_title_other_singer_is_rejected(self):
        reference = lyrics()
        records = [dict(path=Path('wrong.qrc'), title='展示歌名', artist='歌手乙', lyrics=lyrics(artist='歌手乙'))]
        with patch('app.cache_match._records', return_value=records):
            self.assertIsNone(find_cached_by_content(reference, '展示歌名', '歌手甲', 'Tencent.QQMusic'))
        self.assertFalse(singer_matches('王菲', '王菲菲'))
        self.assertFalse(singer_matches('SING女团', 'SNH48女团'))
        self.assertTrue(singer_matches('G.E.M.邓紫棋', '邓紫棋'))

    def test_identical_words_with_different_clocks_are_ambiguous(self):
        reference = lyrics()
        records = [dict(path=Path(str(index) + '.qrc'), title='旧名称', artist='歌手甲', lyrics=value)
                   for index, value in enumerate((lyrics(), lyrics(times=(30, 34, 38))))]
        with patch('app.cache_match._records', return_value=records):
            self.assertIsNone(find_cached_by_content(reference, '展示歌名', '歌手甲', 'Tencent.QQMusic'))

    def test_dj_timing_is_not_used_for_an_original_recording(self):
        with patch('app.cache_match._records', return_value=[dict(path=Path('dj.qrc'), title='展示歌名 (DJ版)', artist='歌手甲', lyrics=lyrics())]):
            self.assertIsNone(find_cached_by_content(lyrics(), '展示歌名', '歌手甲', 'Tencent.QQMusic'))

    def test_common_short_sentence_is_insufficient(self):
        short = Lyrics(lines=[LyricLine(0, '我爱你你爱我')])
        self.assertEqual(content_overlap(short, short), 0)

    def test_network_reference_skips_same_name_wrong_singer(self):
        first = dict(title='展示歌名', artist='歌手乙', source='酷狗在线歌词', id='wrong', duration=200)
        second = dict(title='展示歌名', artist='歌手甲', source='酷狗在线歌词', id='right', duration=200)
        native = lyrics(times=(1, 5, 9))
        with tempfile.TemporaryDirectory() as folder:
            provider = LyricProvider(Path(folder))
            with patch.object(provider, 'kugou_search', return_value=[first, second]), patch.object(provider, 'fetch', return_value=lyrics(times=(100, 104, 108))) as fetch, patch('app.lyrics.find_cached_by_content', return_value=native):
                result = provider._lookup_cache_by_online_text('展示歌名 (片段)', '歌手甲', 'Tencent.QQMusic')
                self.assertIs(result, native)
                self.assertEqual(fetch.call_args.args[0]['id'], 'right')

    def test_failed_reference_does_not_stop_other_source(self):
        wrong = dict(title='展示歌名', artist='歌手甲', source='酷狗在线歌词', id='cut', duration=200)
        right = dict(title='展示歌名', artist='歌手甲', source='网易云公开歌词', id='full', duration=200)
        native = lyrics(times=(1, 5, 9))
        with tempfile.TemporaryDirectory() as folder:
            provider = LyricProvider(Path(folder))
            with patch.object(provider, 'kugou_search', return_value=[wrong]), patch.object(provider, 'search', return_value=[right]), patch.object(provider, 'fetch', return_value=lyrics()) as fetch, patch('app.lyrics.find_cached_by_content', side_effect=[None, native]):
                self.assertIs(provider._lookup_cache_by_online_text('展示歌名', '歌手甲', 'Tencent.QQMusic'), native)
                self.assertEqual(fetch.call_count, 2)

    def test_title_normalizes_presentation_but_retains_version(self):
        self.assertTrue(title_matches('愛你（电视剧主题曲）', '爱你'))
        self.assertFalse(title_matches('爱你 (Live)', '爱你 (DJ版)'))
        self.assertFalse(title_matches('爱你', '爱你 (0.85x)'))


if __name__ == '__main__':
    unittest.main()
