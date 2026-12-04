"""KuGou desktop bridge using its accessible controls and own lyric cache.

No process-memory access, injected code or guessed playback clock.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from collections import deque
import logging
import json
import os
from pathlib import Path
import re
import time
import zlib

from .core import LyricLine, LyricWord, Lyrics, normalize
from .timeline import playback_window
from .songmatch import title_matches, singer_matches

log = logging.getLogger(__name__)
KRC_KEY = bytes([64, 71, 97, 119, 94, 50, 116, 71, 81, 54, 49, 45, 206, 210, 110, 105])


def decode_krc(data):
    if not data.startswith(b"krc1"):
        raise ValueError("不是酷狗 KRC 歌词")
    raw = bytes(byte ^ KRC_KEY[i % 16] for i, byte in enumerate(data[4:]))
    decoder = zlib.decompressobj()
    text = decoder.decompress(raw, 4 * 1024 * 1024)
    if decoder.unconsumed_tail or not decoder.eof:
        raise ValueError("KRC 文件损坏或过大")
    return text.decode("utf-8-sig")


def parse_krc(text):
    offset = re.search(r"\[offset:([+-]?\d+)\]", text, re.I)
    shift = int(offset[1]) if offset else 0
    lines = []
    for raw in text.splitlines():
        match = re.match(r"\[(\d+),(\d+)\](.*)", raw)
        if not match:
            continue
        content = re.sub(r"<\d+,\d+,\d+>", "", match[3]).strip()
        if content:
            words = [LyricWord(int(word[1]) / 1000, int(word[2]) / 1000, word[3])
                     for word in re.finditer(r"<(\d+),(\d+),\d+>([^<]*)", match[3])]
            if "".join(word.text for word in words) != content:
                words = []
            lines.append(LyricLine((int(match[1]) + shift) / 1000, content,
                                  int(match[2]) / 1000, words))
    language = re.search(r"\[language:([^\]]+)\]", text)
    if language:
        try:
            data = json.loads(base64.b64decode(language[1]).decode('utf-8'))
            translated = next((item['lyricContent'] for item in data.get('content', []) if item.get('type') == 1), [])
            # KRC translation arrays correspond to lyric rows in file order.
            for line, values in zip(lines, translated):
                value = ' '.join(values) if isinstance(values, list) else str(values)
                if value.strip() and value.strip() != line.text.strip():
                    line.translation = value.strip()
        except (ValueError, TypeError, KeyError, UnicodeError):
            log.debug('KRC translation unavailable', exc_info=True)
    return sorted(lines, key=lambda line: line.time)


def lyric_directories():
    paths = []
    config = Path(os.environ.get("APPDATA", "")) / "KuGou8" / "KuGou.ini"
    try:
        raw = config.read_bytes()
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("gb18030", errors="replace")
        for value in re.findall(r"^LyricPath=(.+)$", text, re.M | re.I):
            path = Path(value.strip())
            if path.is_dir() and path not in paths:
                paths.append(path)
    except OSError:
        pass
    return paths


def local_lyrics(title, artist):
    target, singer = normalize(title), normalize(artist)
    candidates = []
    for directory in lyric_directories():
        for path in directory.glob("*.krc"):
            # KuGou's filename is singer - title-hash-id-version.krc.
            filename = re.sub(r"-[0-9a-fA-F]{32}-.*$", "", path.stem)
            parts = filename.split(" - ", 1)
            file_artist, file_title = parts if len(parts) == 2 else ("", filename)
            # Some KuGou caches omit the artist entirely. Keep the full title
            # (including version text) exact, then verify the KRC metadata.
            if normalize(file_title) == target and (not file_artist or not singer or singer in normalize(file_artist)):
                candidates.append(path)
    for path in sorted(candidates, key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            if path.stat().st_size > 4 * 1024 * 1024:
                continue
            content = decode_krc(path.read_bytes())
            native_artist = re.search(r"\[ar:([^\]\r\n]*)\]", content, re.I)
            # The exact cache filename already includes the displayed version
            # or translated subtitle. KRC's [ti:] often omits those additions.
            if singer and native_artist and native_artist[1].strip() and singer not in normalize(native_artist[1]):
                continue
            # A title-only filename needs an artist inside the file to avoid
            # selecting a different singer's recording with the same title.
            filename = re.sub(r"-[0-9a-fA-F]{32}-.*$", "", path.stem)
            if " - " not in filename and singer and (not native_artist or not native_artist[1].strip()):
                continue
            lines = parse_krc(content)
            if lines:
                return Lyrics(title, artist, lines, source="酷狗本地 KRC")
        except (OSError, ValueError, zlib.error, UnicodeError):
            log.debug("Unreadable local KRC", exc_info=True)
    for record in krc_cache_records():
        if title_matches(title, record['title']) and singer_matches(artist, record['artist']):
            lyrics = record['lyrics']
            return Lyrics(title, artist, lyrics.lines, source=lyrics.source, revision=lyrics.revision)
    return None


@lru_cache(maxsize=512)
def _krc_document(path, modified, size):
    content = decode_krc(Path(path).read_bytes())
    title = re.search(r'\[ti:([^\]\r\n]*)\]', content, re.I)
    artist = re.search(r'\[ar:([^\]\r\n]*)\]', content, re.I)
    return parse_krc(content), title[1] if title else '', artist[1] if artist else ''


def krc_cache_records():
    for directory in lyric_directories():
        for path in directory.glob('*.krc'):
            try:
                stat = path.stat()
                if stat.st_size > 4 * 1024 * 1024:
                    continue
                lines, title, artist = _krc_document(str(path), stat.st_mtime_ns, stat.st_size)
                filename = re.sub(r'-[0-9a-fA-F]{32}-.*$', '', path.stem)
                parts = filename.split(' - ', 1)
                file_artist, file_title = parts if len(parts) == 2 else ('', '')
                if lines:
                    lyrics = Lyrics(file_title or title, file_artist or artist, lines, source='酷狗本地 KRC',
                                    revision=path.name + ':' + str(stat.st_mtime_ns))
                    yield dict(path=path, title=lyrics.title, artist=lyrics.artist, duration=0, lyrics=lyrics)
            except (OSError, ValueError, zlib.error, UnicodeError):
                continue


class KugouBridge:
    def __init__(self):
        self.window = None
        self.slider = None
        self.buttons = {}
        self._refreshed = 0
        self._last_position = None
        self._last_at = None
        self._last_snapshot = None
        self._audio_volumes = []
        self._audio_at = 0

    @staticmethod
    def _native_controls(window):
        """Walk native controls only; virtual lists/web views can make FindAll hang."""
        from pywinauto.uia_defines import IUIA
        from pywinauto.controls.uiawrapper import UIAWrapper
        from pywinauto.uia_element_info import UIAElementInfo
        walker = IUIA().iuia.RawViewWalker
        pending = deque([(window.element_info.element, 0)])
        visited = 0
        while pending and visited < 256:
            element, depth = pending.popleft()
            visited += 1
            kind = element.CurrentControlType
            if kind in (50000, 50002, 50011, 50015):
                yield UIAWrapper(UIAElementInfo(element))
            # The transport is outside virtual collections and browser content.
            if depth >= 14 or kind in (50004, 50008, 50023, 50028, 50030):
                continue
            child = walker.GetFirstChildElement(element)
            siblings = 0
            while child and siblings < 48:
                pending.append((child, depth + 1))
                child = walker.GetNextSiblingElement(child)
                siblings += 1

    def _discover(self):
        import win32gui
        if self.window is None or not win32gui.IsWindow(self.window.handle):
            handles = []
            def collect(hwnd, _):
                if win32gui.GetClassName(hwnd) == "kugou_ui":
                    title = win32gui.GetWindowText(hwnd)
                    if "酷狗音乐" in title and "桌面歌词" not in title:
                        handles.append(hwnd)
            win32gui.EnumWindows(collect, None)
            if not handles:
                return False
            hwnd = max(handles, key=lambda h: (lambda r: (r[2] - r[0]) * (r[3] - r[1]))(win32gui.GetWindowRect(h)))
            from pywinauto.controls.uiawrapper import UIAWrapper
            from pywinauto.uia_element_info import UIAElementInfo
            self.window = UIAWrapper(UIAElementInfo(hwnd))
            self.slider = None
        controls = self._native_controls(self.window)
        self.buttons = {}
        for item in controls:
            name = item.window_text()
            kind = item.element_info.control_type
            if kind == "Slider" and name == "进度":
                self.slider = item
            if kind in ("Button", "MenuItem", "CheckBox") and name:
                rect = item.rectangle()
                if rect.width() > 0 and rect.height() > 0:
                    self.buttons[name] = item
        self._refreshed = time.monotonic()
        return bool(self.slider is not None or self.buttons)

    def read(self):
        try:
            import win32gui
            if self.slider is None or time.monotonic() - self._refreshed > 2:
                if not self._discover():
                    return None
            caption_before = win32gui.GetWindowText(self.window.handle)
            value = self.slider.iface_range_value if self.slider is not None else None
            sampled_at = time.monotonic()
            # KuGou exposes hundredths of a second, not milliseconds.
            absolute_position = value.CurrentValue / 100 if value is not None else 0
            window = playback_window(absolute_position, value.CurrentMinimum / 100, value.CurrentMaximum / 100) if value is not None else playback_window(0, 0, 0)
            position, duration = window["position"], window["duration"]
            # Button names reflect the available operation: 播放 means paused.
            names = {item.window_text() for name, item in self.buttons.items() if name in ("暂停", "播放", "列表循环", "单曲循环", "顺序播放", "随机播放", "单曲播放")}
            playing = "暂停" in names
            if "暂停" not in names and "播放" not in names:
                playing = None
            repeat = next((name for name in names if name in ("列表循环", "单曲循环", "顺序播放", "随机播放", "单曲播放")), "")
            result = dict(position=position, duration=duration, at=sampled_at,
                          connected=True, timeline_valid=duration > 0, timeline_source="酷狗实时进度", can_seek=bool(duration > 0 and value is not None and not value.CurrentIsReadOnly),
                          can_toggle='播放' in names or '暂停' in names,
                          can_next='下一首' in self.buttons or '下一曲' in self.buttons,
                          can_previous='上一首' in self.buttons or '上一曲' in self.buttons,
                          can_repeat=bool(repeat), repeat={"单曲循环": 1, "列表循环": 2, "随机播放": 3}.get(repeat, 0),
                          repeat_label=repeat)
            result["lyric_offset"] = window["lyric_offset"]
            if playing is not None:
                result["playing"] = playing
            caption_after = win32gui.GetWindowText(self.window.handle)
            if caption_before != caption_after:
                self._refreshed = 0
                return None
            caption = re.sub(r"\s*-\s*酷狗音乐\s*$", "", caption_after).strip()
            if " - " in caption:
                result["artist"], result["title"] = caption.split(" - ", 1)
            result['available'] = bool(result.get('title'))
            previous = self._last_snapshot or {}
            # KuGou rounds its accessibility clock. Re-reading the same tick
            # must not reset interpolation and pull the karaoke fill backward.
            if (playing and previous.get("playing") and position == self._last_position
                    and result.get("title") == previous.get("title")
                    and self._last_at is not None
                    and sampled_at - self._last_at < .25):
                result["at"] = self._last_at
            else:
                self._last_at = sampled_at
            self._last_position = position
            volume = self._read_volume()
            result.update(can_volume=volume is not None, volume=volume if volume is not None else 0)
            self._last_snapshot = result
            return result
        except Exception:
            log.debug("KuGou accessibility poll unavailable", exc_info=True)
            self.slider = None
            self.window = None
            return None

    def command(self, action, value=None):
        if not self._discover():
            return False
        if action == "seek":
            if self.slider is None:
                return False
            interface = self.slider.iface_range_value
            if interface.CurrentIsReadOnly:
                return False
            minimum, maximum = interface.CurrentMinimum, interface.CurrentMaximum
            if maximum <= minimum:
                return False
            target = max(minimum, min(maximum, minimum + float(value) * 100))
            # 20.1.01 accepts RangeValue.SetValue but never seeks the decoder.
            # Its real track responds to native mouse messages, even minimized.
            self._click(self.slider, self.window.handle, (target - minimum) / (maximum - minimum))
            return True
        if action == "repeat":
            current = next((name for name in self.buttons if name in ("列表循环", "单曲循环", "顺序播放", "随机播放", "单曲播放")), None)
            if not current:
                return False
            target = value or {"顺序播放": "列表循环", "列表循环": "随机播放", "随机播放": "单曲循环", "单曲循环": "列表循环", "单曲播放": "列表循环"}[current]
            import win32gui
            from pywinauto.controls.uiawrapper import UIAWrapper
            from pywinauto.uia_element_info import UIAElementInfo
            hwnd = win32gui.FindWindow("kugou_ui", "播放模式")
            if not hwnd or not win32gui.IsWindowVisible(hwnd):
                self._click(self.buttons[current])
                time.sleep(.12)
                hwnd = win32gui.FindWindow("kugou_ui", "播放模式")
            if hwnd:
                window = UIAWrapper(UIAElementInfo(hwnd))
                button = next((item for item in self._native_controls(window) if item.window_text() == target), None)
                if button:
                    self._click(button, hwnd)
                    for _ in range(8):
                        time.sleep(.04)
                        self._refreshed = 0
                        state = self.read()
                        if state and state.get("repeat_label") == target:
                            return True
            return False
        if action == "volume":
            self._read_volume()
            if not self._audio_volumes:
                return False
            target = max(0, min(1, float(value) / 100))
            for volume in self._audio_volumes:
                volume.SetMasterVolume(target, None)
                if target > 0:
                    volume.SetMute(False, None)
            return all(abs(volume.GetMasterVolume() - target) < .015 for volume in self._audio_volumes)
        names = {"toggle": ("暂停", "播放"), "next": ("下一首",), "previous": ("上一首",),
                 "repeat": ("列表循环", "单曲循环", "顺序播放", "随机播放")}.get(action, ())
        for name in names:
            if name in self.buttons:
                self._click(self.buttons[name])
                self._refreshed = 0
                return True
        return False

    def _read_volume(self):
        try:
            if time.monotonic() - self._audio_at > 3 or not self._audio_volumes:
                from pycaw.pycaw import AudioUtilities
                self._audio_volumes = [session.SimpleAudioVolume for session in AudioUtilities.GetAllSessions()
                                       if session.Process and session.Process.name().lower() == "kugou.exe"]
                self._audio_at = time.monotonic()
            if self._audio_volumes:
                return round(self._audio_volumes[0].GetMasterVolume() * 100)
        except Exception:
            self._audio_volumes = []
        return None

    @staticmethod
    def _click(item, hwnd=None, fraction=.5):
        import win32gui
        import win32con
        hwnd = hwnd or item.top_level_parent().handle
        rect = item.rectangle()
        point = win32gui.ScreenToClient(hwnd, (round(rect.left + (rect.right - rect.left - 1) * fraction), (rect.top + rect.bottom) // 2))
        packed = (point[1] << 16) | (point[0] & 65535)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, 1, packed)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, packed)

