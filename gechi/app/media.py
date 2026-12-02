from __future__ import annotations

import asyncio
import logging
import queue
import time
from datetime import datetime, timezone

from PySide6.QtCore import QThread, Signal

log = logging.getLogger(__name__)


class MediaMonitor(QThread):
    snapshot = Signal(object)
    notice = Signal(str)

    def __init__(self):
        super().__init__()
        self.commands = queue.Queue()
        self.stopping = False
        self.preferred = ""
        self._session = None
        self._track = None
        self._properties = None
        self._properties_at = 0
        self._kugou = None

    def command(self, action, value=None):
        self.commands.put((action, value))

    def stop(self):
        self.stopping = True

    def run(self):
        try:
            asyncio.run(self._loop())
        except Exception:
            log.exception("Media monitor stopped")
            self.notice.emit("Windows 媒体服务不可用，仍可手动导入歌词。")
        finally:
            if self._kugou:
                self._kugou.close()

    def _peak(self):
        # No comtypes pointers may enter this process: lyric pool threads can
        # otherwise collect and release apartment-bound COM objects, crashing Qt.
        if self._kugou is None:
            from .kugou_worker import KugouClient
            self._kugou = KugouClient()
        self._kugou.read()
        return self._kugou.audible

    async def _execute(self, action, value):
        from winrt.windows.media import MediaPlaybackAutoRepeatMode
        session = self._session
        if action == "source":
            self.preferred = value or ""
            return
        if not session:
            self.notice.emit("没有可控制的播放器，请先打开音乐播放器并播放歌曲。")
            return
        if "kugou" in session.source_app_user_model_id.lower() and self._kugou and action in ("seek", "repeat", "volume"):
            if self._kugou.command(action, value):
                return
            self.notice.emit("酷狗当前界面未开放这项控制，请在酷狗中设置。")
            return
        result = True
        if action == "toggle":
            result = await session.try_toggle_play_pause_async()
        elif action == "next":
            result = await session.try_skip_next_async()
        elif action == "previous":
            result = await session.try_skip_previous_async()
        elif action == "repeat":
            info = session.get_playback_info()
            current = info.auto_repeat_mode
            target = {MediaPlaybackAutoRepeatMode.NONE: MediaPlaybackAutoRepeatMode.LIST,
                      MediaPlaybackAutoRepeatMode.LIST: MediaPlaybackAutoRepeatMode.TRACK,
                      MediaPlaybackAutoRepeatMode.TRACK: MediaPlaybackAutoRepeatMode.NONE}.get(current, MediaPlaybackAutoRepeatMode.LIST)
            result = await session.try_change_auto_repeat_mode_async(target)
        elif action == "seek":
            timeline = session.get_timeline_properties()
            start = timeline.start_time.total_seconds()
            end = timeline.end_time.total_seconds()
            result = await session.try_change_playback_position_async(int(max(start, min(end, start + value)) * 10_000_000))
        if not result:
            self.notice.emit("当前播放器没有接受这项操作。")

    async def _loop(self):
        import winrt.windows.foundation
        import winrt.windows.foundation.collections
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        manager = None
        retry_at = 0
        last_error = ""
        while not self.stopping:
            try:
                if manager is None and time.monotonic() >= retry_at:
                    manager = await asyncio.wait_for(Manager.request_async(), 6)
                while not self.commands.empty():
                    action, value = self.commands.get_nowait()
                    try:
                        await asyncio.wait_for(self._execute(action, value), 3)
                    except Exception:
                        log.exception("Media command failed")
                        self.notice.emit("播放器暂时没有响应这项操作。")
                sessions = list(manager.get_sessions()) if manager else []
                sources = [s.source_app_user_model_id for s in sessions]
                session = None
                if self.preferred:
                    session = next((s for s in sessions if s.source_app_user_model_id == self.preferred), None)
                else:
                    current = manager.get_current_session() if manager else None
                    playing = [s for s in sessions if int(s.get_playback_info().playback_status) == 4]
                    session = next((s for s in playing if "kugou" in s.source_app_user_model_id.lower()), None)
                    session = session or next((s for s in playing if current and s.source_app_user_model_id == current.source_app_user_model_id), None)
                    session = session or (playing[0] if playing else current)
                self._session = session
                result = {"available": False, "sources": sources, "audible": self._peak(), "at": time.monotonic()}
                if session:
                    source = session.source_app_user_model_id
                    # Poll the clock quickly without querying artwork/metadata
                    # on every frame. Metadata still refreshes while paused.
                    now = time.monotonic()
                    if self._properties is None or self._track != source or now - self._properties_at >= .4:
                        self._properties = await asyncio.wait_for(session.try_get_media_properties_async(), 3)
                        self._properties_at = time.monotonic()
                        self._track = source
                    props = self._properties
                    info = session.get_playback_info()
                    timeline = session.get_timeline_properties()
                    duration = max(0, (timeline.end_time - timeline.start_time).total_seconds())
                    position = max(0, (timeline.position - timeline.start_time).total_seconds())
                    playing = int(info.playback_status) == 4
                    rate = info.playback_rate if info.playback_rate is not None else 1.0
                    valid_timeline = duration > 0 and timeline.last_updated_time.year > 2000
                    if playing and valid_timeline:
                        age = (datetime.now(timezone.utc) - timeline.last_updated_time).total_seconds()
                        if 0 <= age < 86400:
                            position += age * rate
                    controls = info.controls
                    result.update(available=bool(props.title), title=props.title, artist=props.artist or "",
                                  source=source, duration=duration, position=min(position, duration) if duration else position,
                                  playing=playing, rate=rate, repeat=int(info.auto_repeat_mode) if info.auto_repeat_mode is not None else 0,
                                  timeline_valid=valid_timeline, timeline_source="Windows 媒体进度" if valid_timeline else "播放器未提供进度",
                                  can_repeat=controls.is_repeat_enabled, can_seek=controls.is_playback_position_enabled,
                                  can_next=controls.is_next_enabled, can_previous=controls.is_previous_enabled,
                                  can_toggle=controls.is_play_pause_toggle_enabled, at=time.monotonic())
                    if "kugou" in source.lower():
                        if self._kugou is None:
                            from .kugou_worker import KugouClient
                            self._kugou = KugouClient()
                        direct = self._kugou.read()
                        if direct:
                            result.update(direct)
                        while self._kugou.command_results:
                            action, succeeded = self._kugou.command_results.pop(0)
                            if not succeeded:
                                self.notice.emit("酷狗没有接受这项操作，请确认酷狗窗口可用。")
                self.snapshot.emit(result)
                last_error = ""
            except Exception as exc:
                if str(exc) != last_error:
                    log.exception("Media poll failed")
                    last_error = str(exc)
                self.snapshot.emit({"available": False, "sources": [], "audible": self._peak(), "at": time.monotonic(), "error": str(exc)})
                manager = None
                self._session = None
                retry_at = time.monotonic() + 5
            await asyncio.sleep(.08 if self._session and "kugou" in self._session.source_app_user_model_id.lower() else .3)
