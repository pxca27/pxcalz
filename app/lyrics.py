from __future__ import annotations

import difflib
import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from .core import DATA_DIR, Lyrics, identity, normalize, parse_lrc
from .kugou import local_lyrics

log = logging.getLogger(__name__)


def get_json(url, params):
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={
        "User-Agent": "FloatingLyrics/1.0 (Windows desktop lyrics)",
        "Accept": "application/json", "Referer": "https://music.163.com/",
    })
    with urllib.request.urlopen(request, timeout=7) as response:
        return json.loads(response.read(4 * 1024 * 1024).decode("utf-8"))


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
            self.signals.done.emit(self.function(*self.args))
        except Exception as exc:
            log.exception("Background operation failed")
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class LyricProvider:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or DATA_DIR / "lyrics"

    def cached(self, key):
        try:
            return Lyrics.from_dict(json.loads((self.directory / f"{key}.json").read_text("utf-8")))
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def save(self, key, lyrics):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{key}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(lyrics.to_dict(), ensure_ascii=False), "utf-8")
        temporary.replace(path)

    @staticmethod
    def lrclib(item):
        return {
            "title": item.get("trackName", ""), "artist": item.get("artistName", ""),
            "duration": item.get("duration", 0), "source": "LRCLIB", "raw": item,
            "synced": bool(item.get("syncedLyrics")),
        }

    def search(self, query):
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
        if candidate["source"] == "酷狗在线歌词":
            raw = get_json("https://lyrics.kugou.com/download", {
                "ver": 1, "client": "pc", "id": candidate["id"], "accesskey": candidate["accesskey"],
                "fmt": "lrc", "charset": "utf8",
            })
            text = base64.b64decode(raw.get("content", ""), validate=True).decode("utf-8-sig")
            result = Lyrics(candidate["title"], candidate["artist"], parse_lrc(text), source="酷狗在线歌词")
        elif candidate["source"] == "LRCLIB":
            raw = candidate["raw"]
            result = Lyrics(candidate["title"], candidate["artist"],
                            parse_lrc(raw.get("syncedLyrics") or ""),
                            raw.get("plainLyrics") or "", "LRCLIB", raw.get("instrumental", False))
        else:
            data = get_json("https://music.163.com/api/song/lyric", {
                "id": candidate["id"], "lv": -1, "kv": -1, "tv": -1,
            })
            text = (data.get("lrc") or {}).get("lyric", "")
            result = Lyrics(candidate["title"], candidate["artist"], parse_lrc(text),
                            text if not parse_lrc(text) else "", candidate["source"], bool(data.get("nolyric")))
        if not result.lines and not result.plain and not result.instrumental:
            raise RuntimeError("这个版本没有可用歌词，请选择其他版本或导入 LRC。")
        return result

    @staticmethod
    def score(candidate, title, artist, duration):
        title_score = difflib.SequenceMatcher(None, normalize(title), normalize(candidate["title"])).ratio()
        artist_score = difflib.SequenceMatcher(None, normalize(artist), normalize(candidate["artist"])).ratio() if artist else 1
        if artist and normalize(artist) in normalize(candidate["artist"]):
            artist_score = 1
        gap = abs(candidate.get("duration", 0) - duration) if duration else 0
        return title_score * 0.64 + artist_score * 0.28 + max(0, 1 - gap / 15) * 0.08

    def kugou_search(self, query, duration=0):
        params = {"ver": 1, "man": "yes", "client": "pc", "keyword": query}
        if duration > 0:
            params["duration"] = round(duration * 1000)
        data = get_json("https://lyrics.kugou.com/search", params)
        return [dict(title=item.get("song", ""), artist=item.get("singer", ""),
                     duration=item.get("duration", 0) / 1000, id=item["id"], accesskey=item["accesskey"],
                     source="酷狗在线歌词", synced=True) for item in data.get("candidates", [])[:20]]

    def automatic(self, title, artist, duration, key, prefer_kugou=False):
        if prefer_kugou:
            local = local_lyrics(title, artist)
            if local:
                self.save(key, local)
                return local
        cached = self.cached(key)
        if cached and (not prefer_kugou or cached.source.startswith("酷狗") or cached.source == "本地导入"):
            return cached
        try:
            candidates = self.kugou_search((artist + " " + title).strip(), duration)
            for candidate in sorted(candidates, key=lambda c: self.score(c, title, artist, duration), reverse=True)[:3]:
                if self.score(candidate, title, artist, duration) >= .9 and (not duration or abs(candidate["duration"] - duration) <= 3):
                    result = self.fetch(candidate)
                    if result.lines:
                        self.save(key, result)
                        return result
        except Exception:
            log.debug("KuGou lyrics not available", exc_info=True)
        if artist:
            try:
                params = {"track_name": title, "artist_name": artist}
                if duration > 0:
                    params["duration"] = round(duration)
                raw = get_json("https://lrclib.net/api/get", params)
                if raw.get("syncedLyrics") or raw.get("instrumental"):
                    lyrics = self.fetch(self.lrclib(raw))
                    self.save(key, lyrics)
                    return lyrics
            except Exception:
                log.debug("Exact lyric match unavailable", exc_info=True)
        items = self.search((title + " " + artist).strip())
        ranked = sorted(items, key=lambda item: self.score(item, title, artist, duration), reverse=True)
        plain = None
        for candidate in ranked[:4]:
            if self.score(candidate, title, artist, duration) < 0.76:
                continue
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
        raise RuntimeError("没有找到匹配的同步歌词。可在设置中手动搜索或导入 LRC。")
