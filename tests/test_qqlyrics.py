from pathlib import Path
import tempfile
import unittest
import zlib
from unittest.mock import patch

from app.core import Lyrics, LyricLine
from app.lyrics import LyricProvider
from app.qqlyrics import decode_qrc, parse_qrc, local_qq_lyrics


FIXTURE = bytes.fromhex('74d0afba9f629a1a29999fc8c9a4d1da996741fb659e86461ee817ebcfe7280cf71e15dd4863576553b2b58a84475fbc')


class QQLyricTests(unittest.TestCase):
    def test_fixed_qrc_fixture_retains_absolute_word_timing(self):
        text = decode_qrc(FIXTURE)
        self.assertEqual(text, '[10000,3000]甲乙(10000,1000)丙丁(12000,1000)')
        line = parse_qrc(text)[0]
        self.assertEqual(line.text, '甲乙丙丁')
        self.assertEqual(line.sung_characters(11.5, 20), 2)
        self.assertEqual(line.sung_characters(12.5, 20), 3)

    def test_xml_parentheses_and_offset(self):
        text = '<Lyric_1 LyricType="1" LyricContent="[offset:100]\n[1000,2000](Oh)(1000,1000)你&amp;我(2000,1000)"/>'
        line = parse_qrc(text)[0]
        self.assertEqual(line.text, '(Oh)你&我')
        self.assertAlmostEqual(line.time, 1.1)
        self.assertEqual([word.offset for word in line.words], [0, 1])

    def test_corrupt_or_partial_cache_is_rejected(self):
        for value in (b'', b'partial', bytes(16)):
            with self.assertRaises((ValueError, zlib.error)):
                decode_qrc(value)

    def test_local_exact_recording_replaces_online_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '歌手 - 歌曲 (Live) - 23 - _qm.qrc'
            path.write_bytes(FIXTURE)
            with patch('app.players.qq_lyric_directories', return_value=[Path(folder)]), patch('app.qqlyrics.qq_lyric_directories', return_value=[Path(folder)]):
                self.assertIsNone(local_qq_lyrics('歌曲', '歌手'))
                local = local_qq_lyrics('歌曲 (Live)', '歌手')
                self.assertEqual(local.source, 'QQ本地 QRC')
                provider = LyricProvider(Path(folder) / 'cache')
                provider.save('song', Lyrics('歌曲 (Live)', '歌手', [LyricLine(2, '错版')], source='酷狗在线歌词'))
                with patch.object(provider, 'kugou_search', side_effect=AssertionError('local first')):
                    result = provider.automatic('歌曲 (Live)', '歌手', 23, 'song', False, 'Tencent.QQMusic')
                self.assertEqual(result.lines[0].time, 10)

    def test_filename_sanitization_preserves_dj_version_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / '歌手 - 难却 (DJ版0_85x_待上浓妆好戏开场) - 235 - 专辑_qm.qrc').write_bytes(FIXTURE)
            with patch('app.players.qq_lyric_directories', return_value=[Path(folder)]), patch('app.qqlyrics.qq_lyric_directories', return_value=[Path(folder)]):
                self.assertIsNotNone(local_qq_lyrics('难却 (DJ版0.85x|待上浓妆好戏开场)', '歌手'))
                self.assertIsNone(local_qq_lyrics('难却 (原版)', '歌手'))

    def test_opaque_filename_is_found_by_embedded_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / '8a79bd-opaque.qrc').write_bytes(FIXTURE)
            with patch('app.players.qq_lyric_directories', return_value=[Path(folder)]), patch('app.qqlyrics.qq_lyric_directories', return_value=[Path(folder)]), patch('app.qqlyrics._cached_document', return_value=([LyricLine(10, '原始歌词')], '歌曲', '歌手')):
                result = local_qq_lyrics('歌曲', '歌手')
                self.assertEqual(result.lines[0].time, 10)
                self.assertIsNone(local_qq_lyrics('歌曲', '其他歌手'))


if __name__ == '__main__':
    unittest.main()
