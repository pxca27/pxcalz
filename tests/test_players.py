import base64
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from app.kugou import KRC_KEY
from app.lyrics import LyricProvider, parse_yrc
from app.players import netease_track, player_kind, player_name, qq_recording_duration, choose_media_source, running_player_sources
from types import SimpleNamespace


class PlayerTests(unittest.TestCase):
    def test_native_playing_client_is_selected_without_a_windows_session(self):
        sessions = {'kugou': False, 'Tencent.QQMusic': False}
        native = {'cloudmusic.exe': dict(available=True, title='Letting Go', playing=True)}
        self.assertEqual(choose_media_source(sessions, native, current='kugou'), 'cloudmusic.exe')
        self.assertEqual(choose_media_source(sessions, native, preferred='cloudmusic.exe'), 'cloudmusic.exe')
        self.assertEqual(choose_media_source(sessions, native, preferred='Tencent.QQMusic'), 'Tencent.QQMusic')
        self.assertIsNone(choose_media_source(sessions, native, preferred='missing'))

    def test_windows_state_overrides_a_stale_native_play_button(self):
        sessions = {'cloudmusic.exe': False, 'Tencent.QQMusic': True}
        native = {'cloudmusic.exe': dict(playing=True)}
        self.assertEqual(choose_media_source(sessions, native, current='cloudmusic.exe'), 'Tencent.QQMusic')
        self.assertEqual(choose_media_source(sessions, native, preferred='cloudmusic.exe'), 'cloudmusic.exe')
        self.assertEqual(choose_media_source({'kugou': False}, native, previous='cloudmusic.exe'), 'cloudmusic.exe')

    def test_running_player_sources_deduplicates_renderer_processes(self):
        processes = [SimpleNamespace(info={'name': name}) for name in
                     ('CloudMusic.exe', 'cloudmusic.exe', 'QQMusic.exe', 'unrelated.exe', None)]
        with patch('psutil.process_iter', return_value=processes):
            self.assertEqual(running_player_sources(), ['Tencent.QQMusic', 'cloudmusic.exe'])

    def test_player_identities(self):
        for source, kind in (("Tencent.QQMusic", "qqmusic"), ("cloudmusic.exe", "netease"), ("KuGou.exe", "kugou")):
            self.assertEqual(player_kind(source), kind)
            self.assertNotEqual(player_name(source), source)
        self.assertEqual(player_kind("browser.exe"), "")

    def test_yrc_absolute_words_and_instrumental_gap(self):
        lines = parse_yrc('{"t":0}\n[10000,4000](10000,1000,0)甲乙(12000,1000,0)丙丁')
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(line.time, 10)
        self.assertEqual(line.duration, 4)
        self.assertEqual([word.offset for word in line.words], [0, 2])
        self.assertEqual(line.sung_characters(11.5, 20), 2)
        self.assertEqual(line.sung_characters(12.5, 20), 3)

    def test_yrc_retains_sung_parentheses(self):
        line = parse_yrc('[1000,2000](1000,1000,0)(Oh)(2000,1000,0)你好')[0]
        self.assertEqual(line.text, '(Oh)你好')
        self.assertEqual([word.text for word in line.words], ['(Oh)', '你好'])

    def test_netease_yrc_preferred_and_lrc_fallback(self):
        candidate = dict(title="歌", artist="歌手", id="123", source="网易云公开歌词")
        payload = {"lrc": {"lyric": "[00:10]逐行歌词"}, "yrc": {"lyric": "[10000,2000](10000,1000,0)你(11000,1000,0)好"}}
        with patch("app.lyrics.get_json", return_value=payload):
            self.assertEqual(LyricProvider().fetch(candidate).lines[0].text, "你好")
        payload.pop("yrc")
        with patch("app.lyrics.get_json", return_value=payload):
            self.assertEqual(LyricProvider().fetch(candidate).lines[0].text, "逐行歌词")

    def test_krc_download_retains_word_times(self):
        content = "[10000,2000]<0,1000,0>你<1000,1000,0>好"
        compressed = zlib.compress(content.encode())
        encoded = b"krc1" + bytes(value ^ KRC_KEY[i % 16] for i, value in enumerate(compressed))
        candidate = dict(title="歌", artist="歌手", id="123", accesskey="test", source="酷狗在线歌词")
        with patch("app.lyrics.get_json", return_value={"content": base64.b64encode(encoded).decode()}):
            line = LyricProvider().fetch(candidate).lines[0]
            self.assertEqual(line.sung_characters(10.5, 20), .5)

    def test_duet_order_does_not_change_recording_match(self):
        candidate = dict(title="犯错", artist="顾峰、斯琴高丽", duration=194)
        self.assertAlmostEqual(LyricProvider.score(candidate, "犯错", "斯琴高丽 / 顾峰", 194), 1)

    def test_kugou_query_splits_duet_separators(self):
        with patch("app.lyrics.get_json", return_value={"candidates": []}) as request:
            LyricProvider().kugou_search("甲 / 乙 歌曲", 194)
        self.assertEqual(request.call_args.args[1]["keyword"], "甲 乙 歌曲")

    def test_native_playlist_requires_title_and_artist(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "NetEase/CloudMusic/webdata/file"
            root.mkdir(parents=True)
            (root / "playingList").write_text(json.dumps({"list": [{"track": {"id": 42, "name": "有些", "duration": 229523, "artists": [{"name": "颜人中"}]}}]}), encoding="utf-8")
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                self.assertEqual(netease_track("有些", "颜人中"), {"id": "42", "duration": 229.523})
                self.assertIsNone(netease_track("有些", "其他人"))

    def test_qq_trial_uses_full_recording_length(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "Tencent/QQMusic/QQMusicLyricNew"
            root.mkdir(parents=True)
            (root / "甲_乙 - 合唱 - 194 - 专辑_qm.qrc").touch()
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                self.assertEqual(qq_recording_duration("合唱", "乙 / 甲"), 194)


if __name__ == "__main__":
    unittest.main()
