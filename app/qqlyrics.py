"""Read QQ's own local lyrics without changing the player's files.

QRC DES and mask adaptations: MIT; credits and full notices in THIRD_PARTY.md.
"""
from functools import lru_cache
import html
import re
import zlib

from .qdes_tables import IP, INV_IP, KEY_COMPRESSION, KEY_PERM_C, KEY_PERM_D, KEY_RND_SHIFT, P, SBOXES
from .core import LyricLine, LyricWord
from .core import Lyrics, parse_lrc
from .players import qq_cache_files, qq_lyric_directories
from .translations import attach_translations
from .songmatch import singer_matches, title_matches


def _byte_bits(data, indices):
    result = 0
    for bit in indices:
        result = (result << 1) | ((data[bit // 32 * 4 + 3 - (bit % 32) // 8] >> (7 - bit % 8)) & 1)
    return result


@lru_cache(maxsize=6)
def _keys(key, decrypt):
    left, right = (_byte_bits(key, indices) << 4 for indices in (KEY_PERM_C, KEY_PERM_D))
    keys = []
    for shift in KEY_RND_SHIFT:
        left = ((left << shift) | (left >> (28 - shift))) & 0xfffffff0
        right = ((right << shift) | (right >> (28 - shift))) & 0xfffffff0
        value = 0
        for index, bit in enumerate(KEY_COMPRESSION):
            value = (value << 1) | (((left if index < 24 else right) >> (31 - (bit if index < 24 else bit - 27))) & 1)
        keys.append(value)
    return tuple(reversed(keys)) if decrypt else tuple(keys)


def _round(value, key):
    expanded = 0
    for index in range(8):
        # Standard DES expansion, with the QRC-specific substitution tables.
        bit = index * 4
        six = ((value >> (32 - ((bit - 1) % 32) - 1)) & 1) << 5
        for step in range(5):
            six |= ((value >> (31 - ((bit + step) % 32))) & 1) << (4 - step)
        six ^= (key >> ((7 - index) * 6)) & 63
        sub = SBOXES[index][(six & 32) | ((six & 1) << 4) | ((six & 31) >> 1)]
        expanded = (expanded << 4) | sub
    result = 0
    for bit in P:
        result = (result << 1) | ((expanded >> (31 - bit)) & 1)
    return result


def _des(data, keys):
    output = bytearray(len(data))
    for offset in range(0, len(data), 8):
        block = data[offset:offset + 8]
        left, right = (_byte_bits(block, indices) for indices in IP)
        for key in keys[:-1]:
            left, right = right, _round(right, key) ^ left
        left ^= _round(right, keys[-1])
        state = (left, right)
        for index, mapping in INV_IP:
            output[offset + index] = sum(((state[side] >> (31 - bit)) & 1) << shift for side, bit, shift in mapping)
    return bytes(output)


def _unmask(data):
    # QMC's fixed mask is used here only for the QRC lyric container.
    matrix = ((0x4a,0xd6,0xca,0x90,0x67,0xf7,0x52), (0x5e,0x95,0x23,0x9f,0x13,0x11,0x7e),
              (0x47,0x74,0x3d,0x90,0xaa,0x3f,0x51), (0xc6,0x09,0xd5,0x9f,0xfa,0x66,0xf9),
              (0xf3,0xd6,0xa1,0x90,0xa0,0xf7,0xf0), (0x1d,0x95,0xde,0x9f,0x84,0x11,0xf4),
              (0x0e,0x74,0xbb,0x90,0xbc,0x3f,0x92), (0x00,0x09,0x5b,0x9f,0x62,0x66,0xa1))
    x, y, direction, position = -1, 8, 1, -1
    result = bytearray()
    for value in data:
        while True:
            position += 1
            if x < 0:
                direction, y, mask = 1, (8 - y) % 8, 0xc3
            elif x > 6:
                direction, y, mask = -1, 7 - y, 0xd8
            else:
                mask = matrix[y][x]
            x += direction
            if position != 0x8000 and not (position > 0x8000 and (position + 1) % 0x8000 == 0):
                break
        result.append(value ^ mask)
    return bytes(result)


def decode_qrc(data):
    if data.startswith(bytes.fromhex('9825b0ace3028368e8fc6c')):
        data = _unmask(data)[11:]
    if not data or len(data) % 8 or len(data) > 262144:
        raise ValueError('无效的 QQ 歌词缓存')
    for key, decrypt in ((b'!@#)(NHL', True), (b'123ZXC!@', False), (b'!@#)(*$%', True)):
        data = _des(data, _keys(key, decrypt))
    inflater = zlib.decompressobj()
    result = inflater.decompress(data, 4 * 1024 * 1024)
    if not inflater.eof:
        raise ValueError('QQ 歌词缓存不完整')
    return result.decode('utf-8-sig')


def parse_qrc(text):
    match = re.search(r'LyricContent="(.*?)"\s*/>', text, re.S)
    if match:
        text = html.unescape(match[1])
    lines = []
    shift = re.search(r'\[offset:([+-]?\d+)\]', text, re.I)
    shift = int(shift[1]) / 1000 if shift else 0
    for raw in text.splitlines():
        match = re.match(r'\[(\d+),(\d+)\](.*)', raw)
        if not match:
            continue
        start, duration = int(match[1]) / 1000 + shift, int(match[2]) / 1000
        words = [LyricWord(max(0, int(m[2]) / 1000 + shift - start), int(m[3]) / 1000, m[1])
                 for m in re.finditer(r'(.*?)\((\d+),(\d+)\)', match[3])]
        content = ''.join(word.text for word in words)
        if content.strip():
            lines.append(LyricLine(start, content, duration, words))
    return sorted(lines, key=lambda line: line.time)


@lru_cache(maxsize=2048)
def _cached_document(path, modified, size):
    from pathlib import Path
    text = decode_qrc(Path(path).read_bytes())
    title = re.search(r'\[ti:([^\]\r\n]*)\]', text, re.I)
    artist = re.search(r'\[ar:([^\]\r\n]*)\]', text, re.I)
    return parse_qrc(text) or parse_lrc(text), title[1] if title else '', artist[1] if artist else ''


def local_qq_lyrics(title, artist):
    exact = [path for path, _ in qq_cache_files(title, artist)]
    for path in exact:
        lyrics = _read_qq(path, title, artist)
        if lyrics:
            return lyrics
    # Some cache files are renamed or use an internal identifier. Their own
    # title/artist tags can still identify the recording without online search.
    for record in qq_cache_records():
        if (record['path'] not in exact and any(title_matches(title, alias) for alias in record.get('aliases', (record['title'],)))
                and singer_matches(artist, record['artist'])):
            lyrics = record['lyrics']
            return Lyrics(title, artist, lyrics.lines, source=lyrics.source, revision=lyrics.revision)
    return None


def _read_qq(path, title, artist):
    try:
        info = path.stat()
        if info.st_size > 262155:
            return None
        lines, _, _ = _cached_document(str(path), info.st_mtime_ns, info.st_size)
        if lines:
            revision = str(path.name) + ':' + str(info.st_mtime_ns)
            translated = path.with_name(path.name.removesuffix('_qm.qrc') + '_qmts.qrc')
            if translated.is_file():
                stat = translated.stat()
                revision += ':' + str(stat.st_mtime_ns)
                try:
                    lines = attach_translations(lines, _translated_lines(str(translated), stat.st_mtime_ns, stat.st_size))
                except (OSError, ValueError, zlib.error, UnicodeError):
                    pass
            return Lyrics(title, artist, lines, source="QQ本地 QRC", revision=revision)
    except (OSError, ValueError, zlib.error, UnicodeError):
        pass
    return None


def qq_cache_records():
    for directory in qq_lyric_directories():
        for path in directory.glob('*.qrc'):
            if path.name.endswith(('_qmts.qrc', '_qmRoma.qrc')):
                continue
            try:
                stat = path.stat()
                if stat.st_size > 262155:
                    continue
                lines, title, artist = _cached_document(str(path), stat.st_mtime_ns, stat.st_size)
                filename = re.match(r'(.+?) - (.+?) - (\d+) - .*_qm\.qrc$', path.name)
                file_title = filename[2] if filename else ''
                file_artist = filename[1].replace('_', ' / ') if filename else ''
                # Prefer the full filename's version, as internal tags can
                # omit the DJ/Live subtitle, just as KuGou's KRC tags can.
                display_title = file_title or title
                display_artist = file_artist or artist
                lyrics = _read_qq(path, display_title, display_artist)
                if lyrics:
                    from .songmatch import version_tags
                    aliases = (display_title, title) if version_tags(display_title) == version_tags(title) else (display_title,)
                    yield dict(path=path, title=display_title, artist=display_artist, aliases=aliases,
                               duration=float(filename[3]) if filename else 0, lyrics=lyrics)
            except (OSError, ValueError, zlib.error, UnicodeError):
                continue


@lru_cache(maxsize=32)
def _translated_lines(path, modified, size):
    from pathlib import Path
    text = decode_qrc(Path(path).read_bytes())
    return parse_qrc(text) or parse_lrc(text)
