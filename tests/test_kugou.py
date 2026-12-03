import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from app.chinese import simplified
from app.kugou import KRC_KEY, decode_krc, parse_krc, local_lyrics
from app.lyrics import LyricProvider


class KugouLyricsTests(unittest.TestCase):
    def test_translated_display_title_does_not_require_identical_krc_title(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            title, artist = "บักคนซั่ว (坏家伙)", "ทิดแอม"
            content = "[ti:บักคนซั่ว]\n[ar:ทิดแอม]\n[12000,2000]<0,2000,0>บักคนซั่ว"
            raw = zlib.compress(content.encode("utf-8"))
            encoded = b"krc1" + bytes(byte ^ KRC_KEY[i % 16] for i, byte in enumerate(raw))
            (directory / f"{artist} - {title}-{'a' * 32}-123-00000000.krc").write_bytes(encoded)
            with patch("app.kugou.lyric_directories", return_value=[directory]):
                result = local_lyrics(title, artist)
                self.assertIsNotNone(result)
                self.assertEqual(result.lines[0].time, 12)
                self.assertIsNone(local_lyrics("บักคนซั่ว (现场版)", artist))

    def test_title_only_cache_matches_embedded_artist_and_exact_version(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            title = "念张师 (怀念张雪峰老师)"
            text = f"[ti:{title}]\n[ar:luna]\n[15128,1000]<0,1000,0>你站在讲台上"
            raw = zlib.compress(text.encode("utf-8"))
            encoded = b"krc1" + bytes(byte ^ KRC_KEY[i % 16] for i, byte in enumerate(raw))
            (directory / (title + "-" + "a" * 32 + "-123-00000000.krc")).write_bytes(encoded)
            with patch("app.kugou.lyric_directories", return_value=[directory]):
                matched = local_lyrics(title, "luna")
                self.assertIsNotNone(matched)
                self.assertEqual(matched.lines[0].time, 15.128)
                self.assertIsNone(local_lyrics(title, "另一位歌手"))
                self.assertIsNone(local_lyrics("念张师 (现场版)", "luna"))

    def test_native_krc_timebase_and_words(self):
        text = "[offset:-50]\n[10600,3000]<0,1000,0>一個人<1000,2000,0>眺望碧海和藍天"
        compressed = zlib.compress(text.encode("utf-8"))
        raw = b"krc1" + bytes(byte ^ KRC_KEY[i % 16] for i, byte in enumerate(compressed))
        lines = parse_krc(decode_krc(raw))
        self.assertEqual(lines[0].time, 10.55)
        self.assertEqual(lines[0].duration, 3)
        self.assertEqual([word.offset for word in lines[0].words], [0, 1])
        self.assertEqual(simplified(lines[0].text), "一个人眺望碧海和蓝天")

    def test_word_highlight_holds_during_instrumental_gaps_and_roundtrips(self):
        from app.core import Lyrics
        line = parse_krc("[10000,4000]<0,1000,0>甲乙<2000,1000,0>丙丁")[0]
        self.assertEqual(line.sung_characters(9, 20), 0)
        self.assertEqual(line.sung_characters(10.5, 20), 1)
        self.assertEqual(line.sung_characters(11.5, 20), 2)
        self.assertEqual(line.sung_characters(12.5, 20), 3)
        self.assertEqual(line.sung_characters(15, 20), 4)
        lyrics = Lyrics(lines=[line])
        self.assertEqual(Lyrics.from_dict(lyrics.to_dict()), lyrics)

    def test_old_lrc_cache_uses_line_time_and_supports_backward_seek(self):
        from app.core import Lyrics
        line = Lyrics.from_dict({"lines": [{"time": 10, "text": "甲乙丙丁"}]}).lines[0]
        self.assertEqual(line.sung_characters(12, 14), 2)
        self.assertEqual(line.sung_characters(11, 14), 1)

    def test_kugou_search_download(self):
        candidate = {"id": "123", "accesskey": "public-test-token", "title": "心墙", "artist": "郭静", "source": "酷狗在线歌词"}
        content = base64.b64encode("[00:01.55]在心裏面".encode()).decode()
        with patch("app.lyrics.get_json", return_value={"content": content}):
            lyrics = LyricProvider().fetch(candidate)
        self.assertEqual(lyrics.source, "酷狗在线歌词")
        self.assertEqual(lyrics.lines[0].time, 1.55)

    def test_prefer_kugou_replaces_other_source_cache(self):
        from app.core import Lyrics, LyricLine
        with tempfile.TemporaryDirectory() as directory:
            p = LyricProvider(Path(directory))
            p.save("track", Lyrics("心墙", "郭静", [LyricLine(0, "错误版本")], source="LRCLIB"))
            exact = Lyrics("心墙", "郭静", [LyricLine(10.6, "一个人")], source="酷狗本地 KRC")
            with patch("app.lyrics.local_lyrics", return_value=exact):
                self.assertEqual(p.automatic("心墙", "郭静", 227, "track", True).lines[0].time, 10.6)
