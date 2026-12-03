"""Use complete online lyric content to locate native, including excerpt, caches."""
from dataclasses import replace
import difflib
import json
import re

from .core import Lyrics
from .players import player_kind
from .songmatch import singer_matches, text_key, version_tags


def _content(lyrics):
    result = []
    for line in lyrics.lines:
        text = line.text.strip()
        if re.match(r'^(?:(?:作?词|作?曲|编曲|制作人|制作|录音|混音|发行|出品|监制|吉他|和声|原唱|版权)\s*[:：]|lyrics?\s*(?:by|:)|composer\s*:|arranger\s*:)', text, re.I):
            continue
        key = text_key(text)
        if len(key) < 4 or (text_key(lyrics.title) and text_key(lyrics.artist) and key == text_key(lyrics.title + lyrics.artist)):
            continue
        result.append(key)
    if not result and lyrics.plain:
        result = [text_key(line) for line in lyrics.plain.splitlines() if len(text_key(line)) >= 4]
    return result


def content_overlap(reference, local):
    """Compare all lines, allowing either recording to be a short excerpt."""
    online_lines, cache_lines = _content(reference), _content(local)
    online, cached = ''.join(online_lines), ''.join(cache_lines)
    smaller = min(len(online), len(cached))
    if smaller < 18 or min(len(online_lines), len(cache_lines)) < 2:
        return 0
    matcher = difflib.SequenceMatcher(None, online, cached, autojunk=False)
    blocks = [block for block in matcher.get_matching_blocks() if block.size >= 4]
    matched = sum(block.size for block in blocks)
    coverage = matched / smaller
    # One common refrain or a few generic words are insufficient evidence.
    evidence_lines = cache_lines if len(cached) <= len(online) else online_lines
    haystack = online if len(cached) <= len(online) else cached
    continuous_lines = sum(len(line) >= 6 and line in haystack for line in evidence_lines)
    return coverage if coverage >= .84 and matched >= 18 and continuous_lines >= 2 else 0


def _records(source, directory):
    kind = player_kind(source)
    if kind == 'qqmusic':
        from .qqlyrics import qq_cache_records
        yield from qq_cache_records()
    elif kind == 'kugou':
        from .kugou import krc_cache_records
        yield from krc_cache_records()
    if directory:
        for path in directory.glob('*.json'):
            try:
                if path.stat().st_size > 4 * 1024 * 1024:
                    continue
                lyrics = Lyrics.from_dict(json.loads(path.read_text('utf-8')))
                # A previously downloaded different recording is unsuitable as
                # proof of the active native player's timing.
                if kind == 'qqmusic' and lyrics.source != 'QQ本地 QRC':
                    continue
                if kind == 'kugou' and lyrics.source != '酷狗本地 KRC':
                    continue
                yield dict(path=path, title=lyrics.title, artist=lyrics.artist, duration=0, lyrics=lyrics)
            except (OSError, ValueError, TypeError, KeyError):
                continue


def find_cached_by_content(reference, title, artist, source, directory=None):
    matches = []
    for record in _records(source, directory):
        if artist and not singer_matches(artist, record['artist']):
            continue
        # Excerpt/full length can differ. Explicitly conflicting recording
        # types still cannot share a time axis just because words are equal.
        requested = version_tags(title) - {'excerpt'}
        native = version_tags(record['title']) - {'excerpt'}
        if native and requested != native:
            continue
        score = content_overlap(reference, record['lyrics'])
        if score:
            matches.append((score, record))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0], reverse=True)
    best = matches[0][1]
    # Same lyrics can belong to multiple cuts or speeds. Keep an uncertain
    # result unresolved unless all strongest matches have the same time axis.
    clock = [(round(line.time, 3), text_key(line.text)) for line in best['lyrics'].lines]
    for score, other in matches[1:]:
        if matches[0][0] - score > .05:
            break
        other_clock = [(round(line.time, 3), text_key(line.text)) for line in other['lyrics'].lines]
        if clock != other_clock:
            return None
    return replace(best['lyrics'], title=title, artist=artist)
