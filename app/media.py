from __future__ import annotations

import asyncio
import logging
import queue
import time
from datetime import datetime, timezone

from PySide6.QtCore import QThread, Signal
from .players import player_kind, player_name, running_player_sources, choose_media_source
from .core import normalize
from .timeline import SampleClock, verified_system_position
from .qq_timeline import fetch_track, cached_track, align_snapshot, merge_native
from .netease_connection import merge_system_native
from .connections import diagnose, client_details, NativeClockHealth
from .players import PLAYER_SOURCES
from .media_keys import MEDIA_KEY_SOURCE, send_media_key, generic_snapshot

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
        self._bridges = {}
        self._native_clock = SampleClock()
        self.auto_sync = True
        self._seeking_until = 0
        self._native_source = None
        self._previous_source = None
        self._running_sources = []
        self._source_scan_at = 0
        self._qq_metadata_key = None
        self._qq_metadata_task = None
        self._qq_metadata = None
        self._qq_metadata_retry = 0
        self._qq_metadata_attempt=0
        self._qq_tracks={}
        self._client_details = {}
        self._details_at = 0
        self._details_task=None
        self._connection_recovery = {}
        self._clock_health=NativeClockHealth()

    def command(self, action, value=None):
        self.commands.put((action, value))

    def _qq_track(self, title, artist):
        key = (title,artist)
        if key != self._qq_metadata_key:
            if self._qq_metadata_task:
                self._qq_metadata_task.cancel()
            self._qq_metadata_key=key
            self._qq_metadata=self._qq_tracks.get(key) or cached_track(title,artist)
            self._qq_metadata_task, self._qq_metadata_retry = None, 0
            self._qq_metadata_attempt=0
        if self._qq_metadata_task and self._qq_metadata_task.done():
            try:
                self._qq_metadata = self._qq_metadata_task.result()
                if self._qq_metadata:
                    self._qq_tracks[key]=self._qq_metadata
            except Exception:
                log.debug('QQ excerpt metadata unavailable',exc_info=True)
            self._qq_metadata_task = None
            self._qq_metadata_attempt+=1
            self._qq_metadata_retry = time.monotonic()+(2,4,8,15)[min(3,self._qq_metadata_attempt-1)]
        if not self._qq_metadata_task and self._qq_metadata is None and time.monotonic()>=self._qq_metadata_retry:
            self._qq_metadata_task = asyncio.create_task(asyncio.to_thread(fetch_track,title,artist))
        return self._qq_metadata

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
            for bridge in self._bridges.values():
                bridge.close()

    def _bridge(self, source):
        from .kugou_worker import KugouClient
        kind = player_kind(source)
        if kind == "kugou":
            if self._kugou is None:
                self._kugou = KugouClient()
            return self._kugou
        if kind:
            if kind not in self._bridges:
                self._bridges[kind] = KugouClient(kind)
            return self._bridges[kind]
        return None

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
        if action == 'reconnect':
            if value==MEDIA_KEY_SOURCE:
                self.preferred=value
                return
            kind=player_kind(value)
            bridge=self._kugou if kind=='kugou' else self._bridges.get(kind)
            if bridge:
                bridge.close()
            self.preferred=value or ''
            self._properties=None
            self._source_scan_at=0
            self._details_at=0
            self._native_clock=SampleClock()
            return
        if not session and self._native_source==MEDIA_KEY_SOURCE:
            if not send_media_key(action):
                self.notice.emit('系统媒体键只支持播放/暂停、上一曲和下一曲；请检查播放器是否接收媒体键。')
            return
        if action == "sync":
            self.auto_sync = bool(value)
            self._native_clock = SampleClock()
            return
        if action == "seek":
            self._native_clock = SampleClock()
            self._seeking_until = time.monotonic() + .8
        if not session:
            bridge = self._bridge(self._native_source) if self._native_source else None
            if bridge and action in ('toggle', 'next', 'previous', 'seek', 'repeat', 'volume'):
                if not bridge.command(action, value):
                    self.notice.emit("播放器当前界面未开放这项控制，请恢复播放器主窗口。")
                return
            self.notice.emit("没有可控制的播放器，请先打开音乐播放器并播放歌曲。")
            return
        bridge = self._bridge(session.source_app_user_model_id)
        native = (bridge.snapshot or {}) if bridge else {}
        use_native = (player_kind(session.source_app_user_model_id) != 'netease'
                      or native.get('can_'+action,False) or action=='volume')
        if bridge and use_native and action in ("seek", "repeat", "volume"):
            if action == 'seek' and player_kind(session.source_app_user_model_id) == 'qqmusic':
                native = bridge.snapshot or {}
                if native.get('duration', 0) > 0:
                    value = dict(seconds=value, duration=native['duration'], title=native.get('title'),
                                 playing=int(session.get_playback_info().playback_status) == 4)
            if bridge.command(action, value):
                return
            self.notice.emit("播放器当前界面未开放这项控制，请恢复播放器主窗口。")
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
                if time.monotonic() >= self._source_scan_at:
                    self._running_sources = running_player_sources()
                    self._source_scan_at = time.monotonic() + 2
                self._refresh_details()
                native = {}
                for source in self._running_sources:
                    direct = self._bridge(source).read()
                    if direct and (direct.get('available') or direct.get('connected')):
                        native[source] = direct
                sources = list(dict.fromkeys([s.source_app_user_model_id for s in sessions] + self._running_sources+[MEDIA_KEY_SOURCE]))
                current = manager.get_current_session() if manager else None
                system_states = self._system_states(sessions)
                selected = MEDIA_KEY_SOURCE if self.preferred==MEDIA_KEY_SOURCE else choose_media_source(
                    {source: state['playing'] for source,state in system_states.items()},
                    native, self.preferred, current.source_app_user_model_id if current else None, self._previous_source)
                session = next((s for s in sessions if s.source_app_user_model_id == selected), None)
                self._session = session
                self._native_source = selected if session is None else None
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
                    result["lyric_offset"] = max(0, timeline.start_time.total_seconds()) if valid_timeline else 0
                    qq_track = self._qq_track(props.title,props.artist or '') if player_kind(source)=='qqmusic' else None
                    if qq_track:
                        result=align_snapshot(result,qq_track)
                    bridge = self._bridge(source)
                    if bridge:
                        direct = bridge.read()
                        if direct and normalize(direct.get("title", "")) == normalize(props.title):
                            direct = dict(direct)
                            if player_kind(source) in ("qqmusic", "netease"):
                                # The native document can lag a pause/track
                                # notification; SMTC owns playback state.
                                direct.pop("playing", None)
                            if player_kind(source) == "qqmusic" and valid_timeline:
                                result = merge_native(result,direct,qq_track)
                            elif player_kind(source)=='netease':
                                result=merge_system_native(result,direct)
                            else:
                                result.update(direct)
                        result["player"] = player_kind(source)
                        if self.auto_sync:
                            result = self._native_clock.apply(result)
                        result["auto_sync"] = self.auto_sync
                        while bridge.command_results:
                            action, succeeded = bridge.command_results.pop(0)
                            if not succeeded:
                                self.notice.emit(player_name(source) + "没有接受这项操作，请确认主窗口可用。")
                elif selected==MEDIA_KEY_SOURCE:
                    result=generic_snapshot(time.monotonic(),sources)
                elif selected in native:
                    result.update(native[selected])
                    result.update(source=selected, player=player_kind(selected), rate=1.0, auto_sync=self.auto_sync,
                                  media_session=False)
                    if player_kind(selected)=='qqmusic':
                        result=align_snapshot(result,self._qq_track(result.get('title',''),result.get('artist','')))
                    if self.auto_sync:
                        result = self._native_clock.apply(result)
                    bridge = self._bridge(selected)
                    while bridge.command_results:
                        action, succeeded = bridge.command_results.pop(0)
                        if not succeeded:
                            self.notice.emit(player_name(selected) + "没有接受这项操作，请确认主窗口可用。")
                if result.get('available'):
                    self._previous_source = result.get('source')
                import ctypes
                own_elevated=bool(ctypes.windll.shell32.IsUserAnAdmin())
                result['connection_diagnostics']=[diagnose(kind,source in self._running_sources,
                    system_states.get(source),native.get(source),self._client_details.get(kind),own_elevated)
                    for kind,source in PLAYER_SOURCES.items()]
                for source,state in system_states.items():
                    if player_kind(source):
                        continue
                    result['connection_diagnostics'].append(dict(player='smtc',name=source,source=source,
                        running=True,system_session=True,native_connected=False,version='',elevated=None,
                        timeline_valid=state['timeline_valid'],
                        controls={action:bool(state.get('can_'+action)) for action in ('toggle','previous','next','seek','repeat','volume')},
                        issue='ready' if state['timeline_valid'] else 'system_timeline_unavailable',
                        message='通用 Windows 媒体会话已连接' if state['timeline_valid'] else '系统媒体会话未公开时间轴；可按能力控制播放'))
                for row in result['connection_diagnostics']:
                    source=row['source'];direct=native.get(source)
                    playing=system_states.get(source,{}).get('playing',(direct or {}).get('playing',False))
                    if self._clock_health.update(source,direct,playing,time.monotonic()):
                        row.update(issue='clock_stalled',message='播放器显示播放中，但原生进度超过 5 秒未变化，正在重新连接')
                self._recover_connections(result['connection_diagnostics'])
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
            await asyncio.sleep(.08 if (self._session and player_kind(self._session.source_app_user_model_id)) or self._native_source else .3)

    @staticmethod
    def _system_states(sessions):
        # A closing session may return None or throw even while another player
        # remains healthy. Diagnostics must not reset that player's connection.
        states={}
        for item in sessions:
            try:
                info=item.get_playback_info()
                if info is None:
                    continue
                controls=info.controls
                timeline=item.get_timeline_properties()
                states[item.source_app_user_model_id]=dict(
                    playing=int(info.playback_status)==4,
                    timeline_valid=bool(timeline and timeline.end_time>timeline.start_time and timeline.last_updated_time.year>2000),
                    **{'can_'+action:bool(getattr(controls,field,False)) for action,field in (
                        ('toggle','is_play_pause_toggle_enabled'),('seek','is_playback_position_enabled'),
                        ('next','is_next_enabled'),('previous','is_previous_enabled'),('repeat','is_repeat_enabled'))})
            except Exception:
                log.debug('Closing media session unavailable',exc_info=True)
        return states

    def _recover_connections(self,rows):
        """Retry isolated helpers with backoff; never restart a music player."""
        now=time.monotonic()
        for row in rows:
            source=row['source']
            if row['player']=='smtc':
                continue
            if row['issue'] in ('ready','not_running','privilege_mismatch'):
                self._connection_recovery.pop(source,None)
                continue
            recovery=self._connection_recovery.setdefault(source,dict(at=now+10,attempts=0))
            if now>=recovery['at']:
                kind=row['player']
                bridge=self._kugou if kind=='kugou' else self._bridges.get(kind)
                if bridge:
                    bridge.close()
                recovery['attempts']+=1
                recovery['at']=now+(15,30,60)[min(2,recovery['attempts']-1)]
            row['automatic_reconnect_attempts']=recovery['attempts']

    def _refresh_details(self):
        # Version/permission diagnostics are slow OS queries. They must never
        # suspend the playback clock poll or delay a seek confirmation.
        if self._details_task and self._details_task.done():
            try:
                self._client_details=self._details_task.result()
            except Exception:
                log.debug('Player diagnostics unavailable',exc_info=True)
            self._details_task=None
            self._details_at=time.monotonic()+10
        if not self._details_task and time.monotonic()>=self._details_at:
            def collect():return {kind:client_details(kind) for kind in PLAYER_SOURCES}
            self._details_task=asyncio.create_task(asyncio.to_thread(collect))
