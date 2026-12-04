"""Player identities and read-only track metadata, safe in the UI process."""
import json
import os
from pathlib import Path
import re
import sqlite3

from .core import normalize
from .songmatch import singer_matches, title_matches

PLAYER_NAMES = {"kugou": "酷狗音乐", "qqmusic": "QQ音乐", "netease": "网易云音乐"}
PLAYER_SOURCES = {"kugou": "kugou", "qqmusic": "Tencent.QQMusic", "netease": "cloudmusic.exe"}


def running_player_sources():
    """Discover known clients even when they have not registered an SMTC session."""
    import psutil
    names = {"kugou.exe": "kugou", "qqmusic.exe": "Tencent.QQMusic", "cloudmusic.exe": "cloudmusic.exe"}
    present = set()
    for process in psutil.process_iter(['name']):
        name = (process.info.get('name') or '').lower()
        if name in names:
            present.add(names[name])
    return [source for source in names.values() if source in present]


def choose_media_source(sessions, native, preferred="", current=None, previous=None):
    """Prefer actual playing clients, including those missing from Windows SMTC."""
    sources = list(dict.fromkeys([*sessions, *native]))
    if preferred:
        return preferred if preferred in sources else None
    playing = [source for source in sources if
               sessions.get(source, native.get(source, {}).get('playing', False))]
    if current in playing:
        return current
    if previous in playing:
        return previous
    if playing:
        return playing[0]
    if previous in sources:
        return previous
    active = [source for source in sessions if sessions[source]]
    return (current if current in active else active[0] if active else current if current in sources else
            next((source for source in sources if player_kind(source)), sources[0] if sources else None))


def player_kind(source):
    value = (source or "").lower()
    if "kugou" in value:
        return "kugou"
    if "qqmusic" in value:
        return "qqmusic"
    if "cloudmusic" in value or value == "netease":
        return "netease"
    return ""


def player_name(source):
    if source=='system-media-keys':
        return '系统媒体键（通用）'
    return PLAYER_NAMES.get(player_kind(source), source)


def netease_track(title, artist):
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "NetEase" / "CloudMusic"
    def matches(track):
        names = track.get("artists") or track.get("ar") or []
        singer = " / ".join(item.get("name", "") for item in names)
        return title_matches(title, track.get("name", "")) and singer_matches(artist, singer)
    try:
        path = root / "webdata" / "file" / "playingList"
        data = json.loads(path.read_text("utf-8"))
        for item in data.get("list", []):
            track = item.get("track", {})
            if matches(track):
                return {"id": str(track.get("id", item.get("id", ""))),
                        "duration": float(track.get("duration", track.get("dt", 0))) / 1000}
    except (OSError, ValueError, TypeError):
        pass
    path = root / "Library" / "webdb.dat"
    try:
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.3) as connection:
            for identifier, raw in connection.execute("SELECT id,jsonStr FROM dbTrack WHERE jsonStr LIKE ? LIMIT 100", ("%" + title + "%",)):
                track = json.loads(raw)
                if matches(track):
                    return {"id": str(identifier), "duration": float(track.get("duration", track.get("dt", 0))) / 1000}
    except (OSError, ValueError, sqlite3.Error):
        pass
    return None


def qq_lyric_directories():
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Tencent" / "QQMusic" / "QQMusicLyricNew"]
    for letter in "CDEFGHI":
        roots.append(Path(letter + ":/QQMusicCache/QQMusicLyricNew"))
    return roots


def qq_cache_files(title, artist):
    found = []
    for root in qq_lyric_directories():
        if not root.is_dir():
            continue
        for path in root.glob("*_qm.qrc"):
            match = re.match(r"(.+?) - (.+?) - (\d+) - .*_qm\.qrc$", path.name)
            if not match or not title_matches(title, match[2]):
                continue
            if singer_matches(artist.replace('_', ' / '), match[1].replace('_', ' / ')):
                found.append((path, float(match[3])))
    return sorted(found, key=lambda item: item[0].stat().st_mtime, reverse=True)


def qq_recording_duration(title, artist):
    # This is recording duration, never the lyric clock's scale or offset.
    matches = qq_cache_files(title, artist)
    return matches[0][1] if matches else 0
