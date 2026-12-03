import base64
import json
import unittest
from unittest.mock import patch
from app.core import LyricLine, Lyrics, LyricWord, Settings, parse_lrc
from app.kugou import parse_krc
from app.lyrics import LyricProvider
from app.translations import attach_translations


class TranslationTests(unittest.TestCase):
    def test_translation_does_not_change_original_karaoke(self):
        original = LyricLine(10, 'Hello', 2, [LyricWord(0, 2, 'Hello')])
        lines = attach_translations([original], parse_lrc('[00:10.01]你好\n[00:00]//'))
        self.assertEqual(lines[0].translation, '你好')
        self.assertEqual(lines[0].sung_characters(11, 20), 2.5)
        self.assertEqual(original.translation, '')
        self.assertEqual(Lyrics.from_dict(Lyrics(lines=lines).to_dict()).lines, lines)

    def test_translation_outside_sentence_is_not_attached(self):
        lines = attach_translations([LyricLine(10, 'Hello'), LyricLine(20, 'World')],
                                    parse_lrc('[00:15]错位译文\n[00:20]世界'))
        self.assertEqual([line.translation for line in lines], ['', '世界'])

    def test_netease_prefers_translation_matching_yrc(self):
        payload = dict(yrc={'lyric': '[10000,2000](10000,2000,0)Hello'},
                       tlyric={'lyric': '[00:12]旧时间轴'}, ytlrc={'lyric': '[00:10]你好'})
        with patch('app.lyrics.get_json', return_value=payload):
            result = LyricProvider().fetch(dict(id='123', title='Song', artist='Singer', source='网易云公开歌词'))
        self.assertEqual(result.lines[0].translation, '你好')
        self.assertTrue(result.lines[0].words)

    def test_kugou_language_translation_array(self):
        language = base64.b64encode(json.dumps({'content': [
            {'type': 0, 'lyricContent': [['romanization']]},
            {'type': 1, 'lyricContent': [['你好'], ['世界']]},
        ]}).encode()).decode()
        result = parse_krc('[language:' + language + ']\n[1000,1000]<0,1000,0>Hello\n[2000,1000]<0,1000,0>World')
        self.assertEqual([line.translation for line in result], ['你好', '世界'])
        self.assertEqual(result[0].sung_characters(1.5, 2), 2.5)

    def test_settings_defaults_and_switches_roundtrip(self):
        settings = Settings.from_dict({'translation': False, 'auto_sync': False})
        self.assertFalse(settings.translation)
        self.assertFalse(settings.auto_sync)
        self.assertTrue(Settings.from_dict({}).translation)


if __name__ == '__main__':
    unittest.main()
