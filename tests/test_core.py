import json
import mmap
import os
from pathlib import Path
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from app.core import LyricLine, LyricWord, Lyrics, Settings, parse_lrc, is_credit_line
from app.lyrics import LyricProvider
from app.native import shortcut_parts
from app.rtss import read_layout, RtssOutput
from app.text_transform import lyric_transform
from PySide6.QtCore import QPointF


class LyricTests(unittest.TestCase):
    def test_two_short_repetitions_scroll_as_one_with_separate_word_cues(self):
        lyrics = Lyrics(lines=[LyricLine(10,'我爱你',1,[LyricWord(0,1,'我爱你')], 'I love you'),
                              LyricLine(12,'我爱你',1,[LyricWord(0,1,'我爱你')], 'I love you'),
                              LyricLine(16,'接下来这句继续唱')])
        self.assertEqual(len(lyrics.lines),2)
        line = lyrics.lines[0]
        self.assertEqual(line.text,'我爱你 我爱你')
        self.assertEqual(line.translation,'I love you I love you')
        self.assertEqual(lyrics.index_at(10.5),0)
        self.assertEqual(lyrics.index_at(12.5),0)
        self.assertEqual(line.sung_characters(10.5,16),1.5)
        self.assertEqual(line.sung_characters(11.5,16),3)
        self.assertEqual(line.sung_characters(12.5,16),5.5)
        self.assertEqual(Lyrics.from_dict(lyrics.to_dict()).lines,lyrics.lines)

    def test_repeated_phrases_far_apart_are_separate_sentences(self):
        lyrics = Lyrics(lines=[LyricLine(10,'我爱你'),LyricLine(30,'我爱你')])
        self.assertEqual(len(lyrics.lines),2)

    def test_native_and_online_jobs_can_save_same_song_concurrently(self):
        with tempfile.TemporaryDirectory() as tmp:
            providers = [LyricProvider(Path(tmp)), LyricProvider(Path(tmp))]
            lyrics = Lyrics('歌曲', '歌手', [LyricLine(1, '完整歌词')])
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda i: providers[i % 2].save('same-song', lyrics), range(24)))
            self.assertTrue(all(results))
            self.assertEqual(providers[0].cached('same-song').to_dict(), lyrics.to_dict())
            self.assertEqual(list(Path(tmp).glob('*.tmp')), [])
    def test_production_credits_are_identified_but_preserved(self):
        lines = [LyricLine(20.3, '混音/母带工作室：示例'), LyricLine(20.35, '企划：示例'),
                 LyricLine(20.4, '发行：示例'), LyricLine(20.56, '你的光芒闪耀像是 gold')]
        self.assertEqual([is_credit_line(line) for line in lines], [True,True,True,False])
        parsed = parse_lrc('[00:01]词：示例\n[00:03]故事开始在最初的那个梦中')
        self.assertEqual([line.text for line in parsed], ['词：示例','故事开始在最初的那个梦中'])
    def test_repeated_timestamps_precision_and_offset(self):
        lines = parse_lrc("\ufeff[ti:测试]\n[offset:-500]\n[00:01.50][01:02.123]同一句\n[00:03:25]下一句\n[00:99]忽略\n")
        self.assertEqual([(line.time, line.text) for line in lines], [(1.0, "同一句"), (2.75, "下一句"), (61.623, "同一句")])

    def test_translation_and_duplicate_lines(self):
        lines = parse_lrc("[00:01]Hello\n[00:01.000]你好\n[00:01.00]Hello\n[00:02]<00:02.100>世界")
        self.assertEqual(lines[0].text, "Hello / 你好")
        self.assertEqual(lines[1].text, "世界")

    def test_boundaries_seek_and_intro(self):
        lyrics = Lyrics(lines=[LyricLine(5, "第一句"), LyricLine(8.5, "第二句")])
        self.assertEqual(lyrics.index_at(0), -1)
        self.assertEqual(lyrics.index_at(5), 0)
        self.assertEqual(lyrics.index_at(8.5), 1)
        self.assertEqual(lyrics.index_at(6), 0)

    def test_persistence_and_manual_lyric_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = LyricProvider(Path(tmp))
            lyrics = Lyrics("测试", "歌手", [LyricLine(1, "歌词")], source="本地导入")
            provider.save("sample", lyrics)
            self.assertEqual(provider.cached("sample").to_dict(), lyrics.to_dict())
            # A saved manual choice must work without any network request.
            self.assertEqual(provider.automatic("ignored", "", 0, "sample").title, "测试")

    def test_bad_settings_and_full_opacity_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text("{bad", encoding="utf-8")
            self.assertEqual(Settings.load(path).font_size, 25)
            settings = Settings(opacity=0, color="#123456", angle=-12.5, shortcut="Ctrl+Shift+F10")
            settings.save(path)
            self.assertEqual(Settings.load(path).opacity, 0)
            self.assertEqual(Settings.load(path).color, "#123456")
            self.assertEqual(Settings.load(path).angle, -12.5)

    def test_automatic_match_rejects_wrong_recording(self):
        good = dict(title="测试歌曲", artist="某歌手", duration=180)
        bad = dict(title="完全不同的曲子", artist="其他人", duration=260)
        self.assertGreater(LyricProvider.score(good, "测试歌曲", "某歌手", 180), .95)
        self.assertLess(LyricProvider.score(bad, "测试歌曲", "某歌手", 180), .76)


class NativeProtocolTests(unittest.TestCase):
    def test_perspective_keeps_left_edge_upright(self):
        transform = lyric_transform(500, 100, 400, 14, 0)
        top_left = transform.map(QPointF(18, 100))
        bottom_left = transform.map(QPointF(18, 500))
        self.assertAlmostEqual(top_left.x(), bottom_left.x())
        self.assertGreater(transform.map(QPointF(500, 100)).y(), 100)
        self.assertLess(transform.map(QPointF(500, 500)).y(), 500)
        self.assertLess(transform.map(QPointF(500, 100)).x(), 500)
        self.assertAlmostEqual(transform.map(QPointF(250, 300)).y(), 300)

    def test_all_four_edges_can_recede(self):
        left = lyric_transform(500, 100, 400, -25, 0)
        self.assertGreater(left.map(QPointF(0, 100)).x(), 0)
        self.assertGreater(left.map(QPointF(0, 100)).y(),100)
        self.assertAlmostEqual(left.map(QPointF(500, 100)).x(), 500)
        self.assertAlmostEqual(left.map(QPointF(500, 100)).y(), 100)
        bottom = lyric_transform(500, 100, 400, 0, 0, 25)
        self.assertLess(bottom.map(QPointF(500, 500)).x(), 500)
        self.assertLess(bottom.map(QPointF(500, 500)).y(), 500)
        self.assertAlmostEqual(bottom.map(QPointF(0, 100)).y(), 100)
        top = lyric_transform(500, 100, 400, 0, 0, -25)
        self.assertGreater(top.map(QPointF(0, 100)).y(), 100)
        self.assertGreater(top.map(QPointF(0, 100)).x(),0)
        self.assertAlmostEqual(top.map(QPointF(500, 500)).y(), 500)
        identity = lyric_transform(500, 100, 400, 0, 0, 0)
        self.assertTrue(identity.isIdentity())

    def test_hotkey_validation(self):
        normalized, modifiers, key = shortcut_parts("Ctrl+Alt+L")
        self.assertEqual((normalized, key), ("Ctrl+Alt+L", ord("L")))
        self.assertEqual(modifiers & 0xF, 3)
        self.assertEqual(shortcut_parts("F10")[2], 0x79)
        for invalid in ("", "L", "Ctrl+K, Ctrl+L"):
            with self.assertRaises(ValueError):
                shortcut_parts(invalid)

    def test_rtss_sdk_header_bounds(self):
        header = struct.pack("<9I", 0x52545353, 0x20007, 0, 0, 0, 4608, 256, 8, 0)
        self.assertEqual(read_layout(header, 256 + 4608 * 8), (4608, 256, 8))
        with self.assertRaises(ValueError):
            read_layout(header, 1000)
        dead = struct.pack("<9I", 0xDEAD, 0x20007, 0, 0, 0, 4608, 256, 8, 0)
        with self.assertRaises(ValueError):
            read_layout(dead, 50000)

    def test_rtss_real_mapping_ownership_write_hide_and_release(self):
        mapping_name = f"FloatingLyrics.Test.{os.getpid()}"
        size, offset, count = 4608, 256, 4
        with mmap.mmap(-1, offset + size * count, tagname=mapping_name) as memory:
            memory[:36] = struct.pack("<9I", 0x52545353, 0x20007, 0, 0, 0, size, offset, count, 0)
            occupied = offset + size
            memory[occupied + 256:occupied + 265] = b"OtherApp\0"
            output = RtssOutput(mapping_name)
            try:
                self.assertTrue(output.write("第一句歌词\nsecond line"))
                target = offset + size * 2
                text = memory[target + 512:target + 4608].split(b"\0", 1)[0]
                self.assertEqual(text.decode("mbcs"), "第一句歌词\nsecond line")
                self.assertEqual(memory[occupied + 256:occupied + 265], b"OtherApp\0")
                self.assertGreater(struct.unpack("<I", memory[32:36])[0], 0)
                self.assertTrue(output.write(""))
                self.assertEqual(memory[target + 512], 0)
            finally:
                output.close()
            self.assertEqual(memory[target + 256], 0)


if __name__ == "__main__":
    unittest.main()
