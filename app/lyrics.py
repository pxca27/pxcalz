from __future__ import annotations

import difflib
import html
import base64
import json
import logging
import re
import tempfile
import threading
import time
from contextlib import contextmanager
from collections import defaultdict
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot
from shiboken6 import isValid

from .core import DATA_DIR, LyricLine, LyricWord, Lyrics, identity, normalize, parse_lrc
from .kugou import local_lyrics, decode_krc, parse_krc
from .players import netease_track, player_kind, qq_recording_duration
from .qqlyrics import local_qq_lyrics
from .translations import attach_translations
from .cache_match import find_cached_by_content
from .songmatch import singer_matches, text_key, title_matches

log = logging.getLogger(__name__)
_cache_write_locks = defaultdict(threading.Lock)
_lookup_context = threading.local()


class LookupCancelled(RuntimeError):
    pass


def check_lookup():
    cancel = getattr(_lookup_context, 'cancel', None)
    if cancel is not None and cancel.is_set():
        raise LookupCancelled('歌曲已切换，停止旧歌词请求')
    deadline = getattr(_lookup_context, 'deadline', None)
    remaining = deadline - time.monotonic() if deadline is not None else 5
    if remaining <= 0:
        raise TimeoutError('本轮歌词查找超时，将自动重试')
    return max(.05, min(5, remaining))


@contextmanager
def lookup_budget(cancel, seconds):
    previous = getattr(_lookup_context, 'cancel', None), getattr(_lookup_context, 'deadline', None)
    _lookup_context.cancel, _lookup_context.deadline = cancel, time.monotonic() + seconds
    try:
        check_lookup()
        yield
        check_lookup()
    finally:
        _lookup_context.cancel, _lookup_context.deadline = previous


def get_json(url, params):
    check_lookup()
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={
        "User-Agent": "FloatingLyrics/1.0 (Windows desktop lyrics)",
        "Accept": "application/json", "Referer": "https://music.163.com/",
    })
    try:
        response = urllib.request.urlopen(request, timeout=check_lookup())
    except (urllib.error.URLError, OSError):
        response = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=check_lookup())
    with response:
        data = response.read(4 * 1024 * 1024)
    check_lookup()
    return json.loads(data.decode("utf-8"))


def parse_yrc(text):
    lines = []
    for raw in text.splitlines():
        match = re.match(r"\[(\d+),(\d+)\](.*)", raw)
        if not match:
            continue
        start, duration = int(match[1]) / 1000, int(match[2]) / 1000
        words = [LyricWord(max(0, int(m[1]) / 1000 - start), int(m[2]) / 1000, m[3])
                 for m in re.finditer(r"\((\d+),(\d+),\d+\)(.*?)(?=\(\d+,\d+,\d+\)|$)", match[3])]
        content = "".join(w.text for w in words)
        if content.strip():
            lines.append(LyricLine(start, content, duration, words))
    return sorted(lines, key=lambda line: line.time)


class WorkerSignals(QObject):
    done = Signal(object)
    failed = Signal(str)
    finished = Signal()

    @Slot()
    def release(self):
        worker = self.worker
        Worker.active.discard(worker)
        self.worker = None
        self.deleteLater()


class Worker(QRunnable):
    active = set()

    def __init__(self, function, *args):
        super().__init__()
        self.function, self.args = function, args
        self.signals = WorkerSignals()
        # Fast local/cache reads can finish before queued UI callbacks run.
        # Retain the Python owner until those callbacks have been delivered.
        self.signals.worker = self
        self.signals.finished.connect(self.signals.release)
        Worker.active.add(self)

    def run(self):
        try:
            result = self.function(*self.args)
        except LookupCancelled:
            pass
        except Exception as exc:
            log.exception("Background operation failed")
            self._emit("failed", str(exc))
        else:
            self._emit("done", result)
        finally:
            self._emit("finished")

    def _emit(self, name, *args):
        try:
            getattr(self.signals, name).emit(*args)
        except RuntimeError:
            # QApplication teardown may delete the signal source while an
            # already-running network request is still completing.
            if isValid(self.signals):
                raise
            Worker.active.discard(self)
            self.signals.worker = None


class LyricProvider:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or DATA_DIR / "lyrics"
        self._save_lock = _cache_write_locks[str(self.directory.resolve())]

    def cached(self, key):
        try:
            return Lyrics.from_dict(json.loads((self.directory / f"{key}.json").read_text("utf-8")))
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def local_available(self, title, artist, key, source):
        """Read available lyrics without networking, including late native files."""
        cached = self.cached(key)
        if cached and cached.source == '本地导入':
            return cached
        kind = player_kind(source)
        if kind == 'netease' and cached and cached.revision != 'translation-v1':
            cached = None
        native = (local_qq_lyrics(title, artist) if kind == 'qqmusic' else
                  local_lyrics(title, artist) if kind == 'kugou' else None)
        return native or cached

    def automatic_bounded(self, title, artist, duration, key, prefer_kugou, source, cancel, seconds=12):
        try:
            with lookup_budget(cancel, seconds):
                return self.automatic(title, artist, duration, key, prefer_kugou, source)
        except Exception:
            if cancel.is_set():
                raise LookupCancelled('歌曲已切换，停止旧歌词请求')
            # A file may arrive while an online endpoint fails. Always give
            # it one final chance, even when search() raised rather than returned.
            local = self.local_available(title, artist, key, source)
            if local and (local.lines or local.instrumental or local.plain):
                return local
            raise

    def save(self, key, lyrics):
        check_lookup()
        temporary = None
        try:
            with self._save_lock:
                self.directory.mkdir(parents=True, exist_ok=True)
                path = self.directory / f"{key}.json"
                # Native-cache retry and online fetch can complete together.
                # Never share a fixed temporary filename between those jobs.
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.directory,
                                                 prefix=key + '.', suffix='.tmp', delete=False) as stream:
                    temporary = Path(stream.name)
                    json.dump(lyrics.to_dict(), stream, ensure_ascii=False)
                temporary.replace(path)
            return True
        except OSError:
            # Successfully fetched lyrics remain usable even if the portable
            # folder is temporarily locked or becomes unwritable.
            log.warning('Could not persist lyric cache', exc_info=True)
            return False
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def lrclib(item):
        return {
            "title": item.get("trackName", ""), "artist": item.get("artistName", ""),
            "duration": item.get("duration", 0), "source": "LRCLIB", "raw": item,
            "synced": bool(item.get("syncedLyrics")),
        }

    def search(self, query):
        check_lookup()
        items, errors = [], []
        try:
            items.extend(self.kugou_search(query))
        except Exception as exc:
            errors.append(str(exc))
        try:
            data = get_json("https://lrclib.net/api/search", {"q": query})
            if isinstance(data, list):
                items.extend(self.lrclib(item) for item in data[:20])
        except Exception as exc:
            errors.append(str(exc))
        try:
            data = get_json("https://music.163.com/api/search/get", {"s": query, "type": 1, "limit": 12})
            result = data.get("result")
            if not isinstance(result, dict):
                raise RuntimeError("公开歌词搜索服务暂不可用")
            for item in result.get("songs", []):
                items.append({
                    "title": item.get("name", ""),
                    "artist": " / ".join(a.get("name", "") for a in item.get("artists", [])),
                    "duration": item.get("duration", 0) / 1000,
                    "source": "网易云公开歌词", "id": item["id"], "synced": True,
                })
        except Exception as exc:
            errors.append(str(exc))
        if not items and len(errors) >= 3:
            raise RuntimeError("歌词服务连接失败，请检查网络，也可以导入本地 LRC。")
        return items

    def fetch(self, candidate):
        check_lookup()
        if candidate["source"] == "酷狗在线歌词":
            raw = get_json("https://lyrics.kugou.com/download", {
                "ver": 1, "client": "pc", "id": candidate["id"], "accesskey": candidate["accesskey"],
                "fmt": "krc", "charset": "utf8",
            })
            data = base64.b64decode(raw.get("content", ""), validate=True)
            lines = parse_krc(decode_krc(data)) if data.startswith(b"krc1") else parse_lrc(data.decode("utf-8-sig"))
            result = Lyrics(candidate["title"], candidate["artist"], lines, source="酷狗在线歌词")
        elif candidate["source"] == "LRCLIB":
            raw = candidate["raw"]
            result = Lyrics(candidate["title"], candidate["artist"],
                            parse_lrc(raw.get("syncedLyrics") or ""),
                            raw.get("plainLyrics") or "", "LRCLIB", raw.get("instrumental", False))
        else:
            data = get_json("https://music.163.com/api/song/lyric", {
                "id": candidate["id"], "lv": -1, "kv": -1, "tv": -1, "yv": -1,
            })
            text = html.unescape((data.get("lrc") or {}).get("lyric", ""))
            lines = parse_yrc(html.unescape((data.get("yrc") or {}).get("lyric", ""))) or parse_lrc(text)
            translated = (data.get("ytlrc") or {}).get("lyric") or (data.get("tlyric") or {}).get("lyric", "")
            lines = attach_translations(lines, parse_lrc(html.unescape(translated)))
            result = Lyrics(candidate["title"], candidate["artist"], lines,
                            text if not lines else "", candidate["source"], bool(data.get("nolyric")))
        if not result.lines and not result.plain and not result.instrumental:
            raise RuntimeError("这个版本没有可用歌词，请选择其他版本或导入 LRC。")
        return result

    @staticmethod
    def score(candidate, title, artist, duration):
        title_score = difflib.SequenceMatcher(None, normalize(title), normalize(candidate["title"])).ratio()
        def singers(value):
            return {normalize(part) for part in re.split(r"[/、&,，;；]+", value) if normalize(part)}
        target_singers, candidate_singers = singers(artist), singers(candidate["artist"])
        artist_score = len(target_singers & candidate_singers) / max(1, len(target_singers | candidate_singers)) if artist else 1
        if artist and not artist_score:
            artist_score = difflib.SequenceMatcher(None, normalize(artist), normalize(candidate["artist"])).ratio()
        if artist and normalize(artist) in normalize(candidate["artist"]):
            artist_score = 1
        gap = abs(candidate.get("duration", 0) - duration) if duration else 0
        return title_score * 0.64 + artist_score * 0.28 + max(0, 1 - gap / 15) * 0.08

    def kugou_search(self, query, duration=0):
        # The public endpoint treats singer separators literally. A duet such
        # as QQ's "甲 / 乙" must be searched as separate singer terms.
        query = " ".join(re.sub(r"[/、&,，;；]+", " ", query).split())
        params = {"ver": 1, "man": "yes", "client": "pc", "keyword": query}
        if duration > 0:
            params["duration"] = round(duration * 1000)
        data = get_json("https://lyrics.kugou.com/search", params)
        return [dict(title=item.get("song", ""), artist=item.get("singer", ""),
                     duration=item.get("duration", 0) / 1000, id=item["id"], accesskey=item["accesskey"],
                     source="酷狗在线歌词", synced=True) for item in data.get("candidates", [])[:20]]

    def automatic(self, title, artist, duration, key, prefer_kugou=False, source=""):
        check_lookup()
        kind = player_kind(source)
        if kind == "qqmusic":
            local = local_qq_lyrics(title, artist)
            if local:
                self.save(key, local)
                return local
        if prefer_kugou:
            local = local_lyrics(title, artist)
            if local:
                self.save(key, local)
                return local
        cached = self.cached(key)
        if cached and (not prefer_kugou or cached.source.startswith("酷狗") or cached.source == "本地导入"):
            if kind == "netease" and cached.source != "本地导入" and cached.revision != "translation-v1":
                cached = None
        if cached and (not prefer_kugou or cached.source.startswith("酷狗") or cached.source == "本地导入"):
            if (kind not in ('qqmusic', 'kugou') or cached.source == "本地导入"
                    or cached.source in ('QQ本地 QRC', '酷狗本地 KRC')):
                return cached
        if kind == "netease":
            native = netease_track(title, artist)
            if native and native.get("id"):
                try:
                    result = self.fetch(dict(title=title, artist=artist, id=native["id"], source="网易云公开歌词"))
                    result.revision = "translation-v1"
                    if result.lines or result.instrumental:
                        self.save(key, result)
                        return result
                except Exception:
                    log.debug("Native NetEase lyrics not available", exc_info=True)
        if kind == "qqmusic":
            full_duration = qq_recording_duration(title, artist)
            if full_duration:
                duration = full_duration
        if kind in ('qqmusic', 'kugou', 'netease'):
            native = self._lookup_cache_by_online_text(title, artist, source)
            if native:
                self.save(key, native)
                return native
        try:
            candidates = self.kugou_search((artist + " " + title).strip(), duration)
            for candidate in sorted(candidates, key=lambda c: self.score(c, title, artist, duration), reverse=True)[:3]:
                if (title_matches(title, candidate['title']) and singer_matches(artist, candidate['artist'])
                        and self.score(candidate, title, artist, duration) >= .9
                        and (not duration or abs(candidate["duration"] - duration) <= 3)):
                    result = self.fetch(candidate)
                    if result.lines:
                        self.save(key, result)
                        return result
        except Exception:
            log.debug("KuGou lyrics not available", exc_info=True)
        if cached and kind in ("qqmusic", "kugou"):
            return cached
        if artist:
            try:
                params = {"track_name": title, "artist_name": artist}
                if duration > 0:
                    params["duration"] = round(duration)
                raw = get_json("https://lrclib.net/api/get", params)
                if ((raw.get("syncedLyrics") or raw.get("instrumental")) and
                        title_matches(title, raw.get('trackName', '')) and singer_matches(artist, raw.get('artistName', ''))):
                    lyrics = self.fetch(self.lrclib(raw))
                    self.save(key, lyrics)
                    return lyrics
            except Exception:
                log.debug("Exact lyric match unavailable", exc_info=True)
        items = self.search((title + " " + artist).strip())
        ranked = sorted(items, key=lambda item: self.score(item, title, artist, duration), reverse=True)
        plain = None
        attempted = 0
        for candidate in ranked:
            check_lookup()
            if (self.score(candidate, title, artist, duration) < 0.76
                    or not singer_matches(artist, candidate['artist']) or not title_matches(title, candidate['title'])):
                continue
            if attempted >= 4:
                break
            attempted += 1
            try:
                lyrics = self.fetch(candidate)
                if lyrics.lines or lyrics.instrumental:
                    self.save(key, lyrics)
                    return lyrics
                plain = plain or lyrics
            except Exception:
                log.debug("Candidate unavailable", exc_info=True)
        if plain:
            self.save(key, plain)
            return plain
        if kind in ('qqmusic', 'kugou'):
            local = local_qq_lyrics(title, artist) if kind == 'qqmusic' else local_lyrics(title, artist)
            if local:
                self.save(key, local)
                return local
        raise RuntimeError("没有找到匹配的同步歌词。可在设置中手动搜索或导入 LRC。")

    def _lookup_cache_by_online_text(self, title, artist, source):
        """Online words identify a cache; only that cache supplies its clock."""
        base_title = re.sub(r'\([^)]*\)|（[^）]*）|【[^】]*】|\[[^]]*\]', '', title).strip()
        queries = list(dict.fromkeys(((artist + ' ' + title).strip(), (artist + ' ' + base_title).strip())))
        references = []
        for query in queries:
            check_lookup()
            try:
                references.extend(self.kugou_search(query))
            except Exception:
                log.debug('Content reference search unavailable', exc_info=True)
        seen = set()
        for phase in range(2):
            references.sort(key=lambda item: self.score(item, title, artist, 0), reverse=True)
            attempted = {}
            for candidate in references:
                check_lookup()
                identifier = candidate['source'], candidate.get('id', str(candidate.get('raw', {}).get('id', '')))
                if identifier in seen:
                    continue
                seen.add(identifier)
                candidate_base = re.sub(r'\([^)]*\)|（[^）]*）|【[^】]*】', '', candidate['title']).strip()
                if text_key(candidate_base) != text_key(base_title) or not singer_matches(artist, candidate['artist']):
                    continue
                provider = candidate['source']
                if attempted.get(provider, 0) >= 4:
                    continue
                attempted[provider] = attempted.get(provider, 0) + 1
                try:
                    # Fetch complete words; no fixed intro sample is assumed.
                    reference = self.fetch(candidate)
                    local = find_cached_by_content(reference, title, artist, source, self.directory)
                    if local:
                        return local
                except Exception:
                    log.debug('Content cache lookup unavailable', exc_info=True)
            if phase == 0:
                for query in queries:
                    try:
                        references.extend(self.search(query))
                    except Exception:
                        log.debug('Additional lyric reference source unavailable', exc_info=True)
        return None
