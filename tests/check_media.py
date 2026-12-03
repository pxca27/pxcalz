"""Muted, local Windows SMTC integration. Optional test-only WinRT packages required."""
import asyncio
from datetime import timedelta
from pathlib import Path
import tempfile
import time
import wave

from PySide6.QtWidgets import QApplication
import winrt.windows.foundation
import winrt.windows.foundation.collections
from winrt.windows.foundation import Uri
from winrt.windows.media import MediaPlaybackType
from winrt.windows.media.playback import MediaPlayer
from winrt.windows.media.core import MediaSource
from app.media import MediaMonitor


app = QApplication([])
snapshots, notices = [], []
monitor = MediaMonitor()
monitor.snapshot.connect(snapshots.append)
monitor.notice.connect(notices.append)


def poll_until(predicate, seconds=6):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        app.processEvents()
        if snapshots and predicate(snapshots[-1]):
            return snapshots[-1]
        time.sleep(.04)
    raise AssertionError(f"Media state not reached: {snapshots[-2:]} / {notices}")


with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / "silent.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(b"\0" * 8000 * 2 * 60)
    player = MediaPlayer()
    player.volume = 0
    player.source = MediaSource.create_from_uri(Uri(path.as_uri()))
    player.play()
    time.sleep(.6)
    smtc = player.system_media_transport_controls
    smtc.display_updater.type = MediaPlaybackType.MUSIC
    smtc.display_updater.music_properties.title = "FloatingLyrics Integration Test"
    smtc.display_updater.music_properties.artist = "Muted local test"
    smtc.display_updater.update()
    monitor.start()
    try:
        snapshot = poll_until(lambda s: s.get("title") == "FloatingLyrics Integration Test")
        assert snapshot["playing"]
        assert snapshot["artist"] == "Muted local test"
        assert not snapshot["audible"]
        monitor.command("toggle")
        paused = poll_until(lambda s: s.get("title") == "FloatingLyrics Integration Test" and not s.get("playing"))
        monitor.command("toggle")
        playing = poll_until(lambda s: s.get("title") == "FloatingLyrics Integration Test" and s.get("playing"))
        monitor.command("seek", 12)
        sought = poll_until(lambda s: s.get("position", 0) >= 11)
        assert sought["duration"] >= 59
        print("Windows media integration passed: song metadata, playing, paused, remote resume, seek, duration, silent audio detection.")
    finally:
        monitor.stop()
        assert monitor.wait(7500)
        player.pause()
        player.close()
