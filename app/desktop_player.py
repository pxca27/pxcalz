"""QQ/NetEase native transport adapters. Import only in the COM helper process."""
from collections import deque
import logging
import re
import time
from contextlib import contextmanager

from .kugou import KugouBridge
from .players import PLAYER_NAMES, netease_track

REPEAT_LABELS = {"列表循环": 2, "随机播放": 3, "单曲循环": 1, "顺序播放": 0}
NETEASE_MODES = {"loop": "列表循环", "listloop": "列表循环", "shuffle": "随机播放", "singleloop": "单曲循环", "order": "顺序播放"}
log = logging.getLogger(__name__)


class DesktopPlayerBridge:
    def __init__(self, kind):
        import ctypes
        # UIA rectangles use physical pixels. Match the Win32 input coordinate
        # space in this isolated helper, including monitors with mixed scaling.
        ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        self.kind = kind
        self.window = None
        self.controls = []
        self.refreshed = 0
        self.retry_at = 0
        self.metadata = {}
        self.caption = ""
        self.volumes = []
        self.volumes_at = 0
        self.last = None
        self.buttons = []
        self.times = []
        self.progress = None
        self.progress_range = None
        self.play = None
        self.mode = None
        self.metadata_at = 0
        self.browser_hwnd = None
        self.minimized = False
        self.error_at = 0
        self.accessibility_probe_at = 0

    def _keep_background_document(self):
        import win32gui
        import win32con
        minimized = bool(win32gui.IsIconic(self.window.handle))
        if self.kind == "netease" and minimized and not self.minimized:
            # CEF suspends its accessible transport on WM_SIZE/SIZE_MINIMIZED.
            # Resume document layout without restoring or activating the window.
            rect = win32gui.GetWindowPlacement(self.window.handle)[4]
            size = ((rect[3] - rect[1]) << 16) | ((rect[2] - rect[0]) & 65535)
            win32gui.PostMessage(self.window.handle, win32con.WM_SIZE, 0, size)
            win32gui.PostMessage(self.window.handle, win32con.WM_SHOWWINDOW, 1, 0)
        if minimized != self.minimized:
            self.refreshed = 0
        self.minimized = minimized

    @staticmethod
    def walk(window, limit=420):
        from pywinauto.uia_defines import IUIA
        from pywinauto.uia_element_info import UIAElementInfo
        from pywinauto.controls.uiawrapper import UIAWrapper
        walker = IUIA().iuia.RawViewWalker
        pending = deque([(window.element_info.element, 0)])
        count = 0
        while pending and count < limit:
            element, depth = pending.popleft()
            count += 1
            kind = element.CurrentControlType
            yield UIAWrapper(UIAElementInfo(element)), depth
            # The transport is above these virtual song lists and grids.
            if depth >= 14 or kind in (50008, 50023, 50028, 50036):
                continue
            child = walker.GetFirstChildElement(element)
            for _ in range(40):
                if not child:
                    break
                pending.append((child, depth + 1))
                child = walker.GetNextSiblingElement(child)

    def discover(self):
        import win32gui
        import win32process
        import psutil
        from pywinauto.uia_element_info import UIAElementInfo
        from pywinauto.controls.uiawrapper import UIAWrapper
        now = time.monotonic()
        if now < self.retry_at:
            return False
        if self.window is None or not win32gui.IsWindow(self.window.handle):
            handles = []
            def collect(hwnd, _):
                classname = win32gui.GetClassName(hwnd)
                caption = win32gui.GetWindowText(hwnd).strip()
                qq_main = classname == "TXGuiFoundation" and (" - " in caption or caption in ('QQ音乐', 'QQMusic', 'QQ Music'))
                if (self.kind == "qqmusic" and qq_main) or (self.kind == "netease" and classname == "OrpheusBrowserHost"):
                    try:
                        process = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1])
                        if process.name().lower() == ("qqmusic.exe" if self.kind == "qqmusic" else "cloudmusic.exe"):
                            handles.append(hwnd)
                    except psutil.Error:
                        pass
            win32gui.EnumWindows(collect, None)
            if not handles:
                self.retry_at = now + 2
                return False
            hwnd = max(handles, key=lambda h: (win32gui.GetWindowRect(h)[2]-win32gui.GetWindowRect(h)[0]) * (win32gui.GetWindowRect(h)[3]-win32gui.GetWindowRect(h)[1]))
            self.window = UIAWrapper(UIAElementInfo(hwnd))
        self._keep_background_document()
        root = self.window
        if self.kind == "netease":
            renderers = []
            win32gui.EnumChildWindows(self.window.handle, lambda h, _: renderers.append(h) if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND" else None, None)
            if not renderers:
                # CEF reparents its renderer to a hidden thread window while
                # minimized. The accessible document is still alive there.
                thread = win32process.GetWindowThreadProcessId(self.window.handle)[0]
                hosts = []
                win32gui.EnumThreadWindows(thread, lambda h, _: hosts.append(h) if win32gui.GetClassName(h) == "Chrome_WidgetWin_0" else None, None)
                for host in hosts:
                    win32gui.EnumChildWindows(host, lambda h, _: renderers.append(h) if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND" else None, None)
            if renderers:
                self.browser_hwnd = renderers[0]
                root = UIAWrapper(UIAElementInfo(self.browser_hwnd))
        self.controls = [item for item, _ in self.walk(root)]
        if self.kind=='netease' and len(self.controls)<=3 and self.browser_hwnd and now-self.accessibility_probe_at>10:
            # Standard bounded accessibility requests can wake Chromium's
            # native provider without restarting the player or touching shortcuts.
            self.accessibility_probe_at=now
            for object_id in (-4,-25):
                try:
                    win32gui.SendMessageTimeout(self.browser_hwnd,0x003D,0,object_id,2,150)
                except Exception:
                    pass
            self.controls = [item for item, _ in self.walk(root)]
        self.buttons = []
        self.times = []
        panes = []
        self.progress = self.play = self.mode = None
        self.progress_range = None
        for item in self.controls:
            name, kind = item.window_text(), item.element_info.control_type
            if kind in ("Button", "MenuItem", "CheckBox"):
                self.buttons.append(item)
                if name in ("播放", "暂停", "play", "pause"):
                    self.play = item
                if name in tuple(REPEAT_LABELS) + tuple(NETEASE_MODES):
                    self.mode = item
            if kind == "Text" and re.fullmatch(r"\s*\d+:\d{2}\s*", name):
                self.times.append(item)
            if name == "播放进度调节":
                self.progress = item
            if kind == "Pane" and not name:
                panes.append(item)
        self.times.sort(key=lambda i: i.rectangle().left)
        if self.kind == "qqmusic" and len(self.times) >= 2:
            first = self.times[0].rectangle()
            self.progress = next((i for i in panes if i.rectangle().width() > 100 and i.rectangle().height() < 35
                                  and first.right <= i.rectangle().left <= first.right + 20
                                  and abs(i.rectangle().top - (first.top + first.bottom) / 2) < 20), None)
        if self.kind == "netease" and self.progress:
            slider = next((item for item, _ in self.walk(self.progress, 40)
                           if item.element_info.control_type == "Slider"), None)
            if slider:
                try:
                    pattern = slider.iface_range_value
                    if pattern.CurrentMaximum > pattern.CurrentMinimum:
                        self.progress_range = (pattern.CurrentMinimum, pattern.CurrentMaximum)
                except Exception:
                    # Some 3.x CEF versions expose a Slider without RangeValue.
                    # Continue with actual fill geometry/text, not a failed read.
                    pass
        self.refreshed = time.monotonic()
        return True

    def button(self, names):
        for item in self.buttons:
            if item.window_text() in names:
                return item
        return None

    def _volume(self):
        try:
            if time.monotonic() - self.volumes_at > 3 or not self.volumes:
                from pycaw.pycaw import AudioUtilities
                executable = "qqmusic.exe" if self.kind == "qqmusic" else "cloudmusic.exe"
                self.volumes = [s.SimpleAudioVolume for s in AudioUtilities.GetAllSessions() if s.Process and s.Process.name().lower() == executable]
                self.volumes_at = time.monotonic()
            return round(self.volumes[0].GetMasterVolume() * 100) if self.volumes else None
        except Exception:
            self.volumes = []
            return None

    def progress_control(self):
        return self.progress

    def read(self):
        import win32gui
        try:
            if self.window is not None:
                self._keep_background_document()
            if self.window is None or time.monotonic() - self.refreshed > 3:
                if not self.discover():
                    return None
            caption = win32gui.GetWindowText(self.window.handle).strip()
            title, artist = caption.rsplit(" - ", 1) if " - " in caption else ("", "")
            if caption != self.caption:
                self.caption = caption
                self.metadata = (netease_track(title, artist) or {}) if self.kind == "netease" and title else {}
                self.metadata_at = time.monotonic()
                self.discover()
                self.last = None
            result = dict(available=bool(title), connected=True, title=title, artist=artist, player=self.kind,
                          at=time.monotonic(), timeline_valid=False, can_seek=False,
                          can_toggle=self.play is not None,
                          can_next=self.button(("下一曲", "下一首", "next")) is not None,
                          can_previous=self.button(("上一曲", "上一首", "pre")) is not None)
            play = self.play
            if play:
                result["playing"] = play.window_text() in ("暂停", "pause")
            mode = self.mode
            if mode:
                label = NETEASE_MODES.get(mode.window_text(), mode.window_text())
                result.update(repeat=REPEAT_LABELS.get(label, 0), repeat_label=label, can_repeat=label in REPEAT_LABELS)
            else:
                result["can_repeat"] = False
            if self.kind == "qqmusic":
                result['window_hidden']=not bool(win32gui.IsWindowVisible(self.window.handle))
                result['trial'] = any('正在试听' in item.window_text() for item in self.controls)
                times = self.times
                if len(times) >= 2:
                    def seconds(value):
                        minutes, secs = value.strip().split(":")
                        return int(minutes) * 60 + int(secs)
                    result.update(position=seconds(times[0].window_text()), duration=seconds(times[1].window_text()), timeline_valid=True)
            else:
                if title and not self.metadata and time.monotonic() - self.metadata_at > 1:
                    self.metadata = netease_track(title, artist) or {}
                    self.metadata_at = time.monotonic()
                result.update(self.metadata)
                track = self.progress_control()
                duration = self.metadata.get("duration", 0)
                origin = 0
                if self.progress_range:
                    minimum, maximum = self.progress_range
                    if minimum > 0 or abs(maximum - duration) > 1.5:
                        origin, duration = minimum, maximum - minimum
                result.update(duration=duration, lyric_offset=origin)
                if track and duration:
                    from pywinauto.uia_defines import IUIA
                    walker = IUIA().iuia.RawViewWalker
                    rect = track.rectangle()
                    element = walker.GetFirstChildElement(track.element_info.element)
                    fraction = None
                    index = 0
                    while element:
                        child = element.CurrentBoundingRectangle
                        # CEF exposes overlay, track, fill, then thumb. The fill
                        # can have zero width or cover the whole track at end.
                        if index == 2 and (child.right == child.left or (abs(child.left - rect.left) <= 2 and abs(child.top - rect.top) <= 2 and abs(child.bottom - rect.bottom) <= 2)):
                            fraction = 0 if child.right == child.left else (child.right - rect.left) / max(1, rect.width())
                        element = walker.GetNextSiblingElement(element)
                        index += 1
                    if fraction is not None:
                        result.update(position=max(0, min(duration, fraction * duration)), timeline_valid=True)
                if not result.get('timeline_valid') and len(self.times)>=2:
                    # Older desktop builds expose time text even when the fill
                    # node layout differs. Require a same-row clock pair and
                    # recording-length agreement, never a playlist duration.
                    first,last=self.times[0],self.times[-1]
                    a,b=first.rectangle(),last.rectangle()
                    if abs(a.top-b.top)<=8:
                        def clock_seconds(item):
                            minutes,seconds=item.window_text().strip().split(':')
                            return int(minutes)*60+int(seconds)
                        position,total=clock_seconds(first),clock_seconds(last)
                        if 0<=position<=total and total>0 and (not duration or abs(total-duration)<2):
                            result.update(position=position,duration=total,timeline_valid=True)
            result["can_seek"] = bool(result.get("timeline_valid") and self.progress_control())
            if self.kind=='netease' and not self.play and not self.progress:
                result['connection_issue']='accessibility_unavailable'
            result["timeline_source"] = PLAYER_NAMES[self.kind] + "实时进度"
            # Preserve the original sample when an integer-second clock hasn't
            # advanced, allowing the renderer to interpolate at display rate.
            if self.last and result.get("position") == self.last.get("position") and result.get("title") == self.last.get("title") and result.get("playing") == self.last.get("playing") and result["at"] - self.last["at"] < 1.3:
                result["at"] = self.last["at"]
            volume = self._volume()
            result.update(can_volume=volume is not None, volume=volume or 0)
            if self.kind == "netease" and self.metadata.get("id"):
                result["track_id"] = self.metadata["id"]
            self.last = result
            return dict(result)
        except Exception:
            if time.monotonic() - self.error_at > 5:
                log.warning("%s native transport unavailable", self.kind, exc_info=True)
                self.error_at = time.monotonic()
            self.window = None
            self.minimized = False
            return None

    def _activate(self, item, hwnd=None):
        # NetEase's CEF provider implements Invoke; QQ's provider doesn't.
        if self.kind == "netease" and hwnd is None:
            item.iface_invoke.Invoke()
        elif self.kind == 'qqmusic':
            self._click_qq(item, hwnd or self.window.handle)
        else:
            KugouBridge._click(item, hwnd or self.window.handle)

    @staticmethod
    def _click_qq(item, hwnd, fraction=.5, inset=0, hover_delay=.02):
        import win32gui
        import win32con
        rect = item.rectangle()
        x = round(rect.left + inset + (rect.width() - 1 - 2 * inset) * fraction)
        y = (rect.top + rect.bottom) // 2
        # QQ's expanded lyric page reports its bottom transport pane below
        # the main window by exactly the pane's height. Body text is correct.
        # Anchor only that full-width pane back inside the real client bounds.
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        if win32gui.IsIconic(hwnd):
            # A minimized HWND is only a 199x34 icon, while QQ keeps reporting
            # its full UIA document at the virtual -32000 origin.
            normal = win32gui.GetWindowPlacement(hwnd)[4]
            right, bottom = left + normal[2] - normal[0], top + normal[3] - normal[1]
        ancestor = item
        immersive_transport = False
        for _ in range(8):
            area = ancestor.rectangle()
            if (abs(area.left - left) < 3 and abs(area.right - right) < 3
                    and 0 < area.height() < 200 and abs(area.top - bottom) < 3):
                y += bottom - area.bottom
                immersive_transport = True
                break
            try:
                ancestor = ancestor.parent()
            except Exception:
                break
            if ancestor is None:
                break
        point = win32gui.ScreenToClient(hwnd, (x, y))
        packed = ((point[1] & 65535) << 16) | (point[0] & 65535)
        for message, flags in ((win32con.WM_MOUSEMOVE, 0), (win32con.WM_LBUTTONDOWN, 1),
                               (win32con.WM_MOUSEMOVE, 1), (win32con.WM_LBUTTONUP, 0)):
            # These clients translate queued input before dispatch.
            win32gui.PostMessage(hwnd, message, flags, packed)
            time.sleep(max(hover_delay,.18 if immersive_transport else .02) if message == win32con.WM_MOUSEMOVE and not flags else .02)

    @contextmanager
    def _qq_tray_surface(self):
        """Wake QQ's own playing transport, then restore the tray state.

        Alpha one keeps the input surface alive. Restore the original style,
        placement and hidden state even when native input fails.
        """
        import win32gui
        import win32con
        hwnd=self.window.handle
        placement=win32gui.GetWindowPlacement(hwnd)
        style=win32gui.GetWindowLong(hwnd,win32con.GWL_EXSTYLE)
        foreground=win32gui.GetForegroundWindow()
        layered=None
        if style & win32con.WS_EX_LAYERED:
            layered=win32gui.GetLayeredWindowAttributes(hwnd)
        try:
            win32gui.SetWindowLong(hwnd,win32con.GWL_EXSTYLE,style|win32con.WS_EX_LAYERED)
            win32gui.SetLayeredWindowAttributes(hwnd,0,1,win32con.LWA_ALPHA)
            win32gui.ShowWindow(hwnd,win32con.SW_SHOWNOACTIVATE)
            time.sleep(.35)
            self._tray_surface_active=True
            self.refreshed=0
            self.last=None
            # Win32 visibility alone does not clear QQ's internal close-to-tray
            # state: its first seek can be discarded. Its single-instance entry
            # point wakes the existing client without guessing private messages.
            import subprocess,win32process,psutil
            process=psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1])
            if process.name().lower()!='qqmusic.exe':
                raise RuntimeError('QQ window no longer belongs to QQMusic')
            subprocess.Popen([process.exe()],creationflags=subprocess.CREATE_NO_WINDOW)
            time.sleep(.7)
            self.refreshed=0
            yield
        finally:
            if win32gui.IsWindow(hwnd):
                win32gui.ShowWindow(hwnd,win32con.SW_HIDE)
                win32gui.SetWindowPlacement(hwnd,(placement[0],win32con.SW_HIDE,placement[2],placement[3],placement[4]))
                if layered is not None:
                    win32gui.SetLayeredWindowAttributes(hwnd,*layered)
                win32gui.SetWindowLong(hwnd,win32con.GWL_EXSTYLE,style)
            self.refreshed=0
            self.last=None
            self._tray_surface_active=False
            if foreground and win32gui.IsWindow(foreground):
                try:win32gui.SetForegroundWindow(foreground)
                except Exception:pass

    def command(self,action,value=None):
        import win32gui
        if self.kind=='qqmusic' and action=='seek' and isinstance(value,dict) and value.get('playing'):
            if self.window is None and not self.discover():
                return False
            if not win32gui.IsWindowVisible(self.window.handle):
                with self._qq_tray_surface():
                    return self._command(action,value)
        return self._command(action,value)

    def _command(self, action, value=None):
        if self.window is None or time.monotonic() - self.refreshed > 1:
            if not self.discover():
                return False
        if self.window is None:
            return False
        if action == "volume":
            self._volume()
            if not self.volumes:
                return False
            target = max(0, min(1, float(value) / 100))
            for volume in self.volumes:
                volume.SetMasterVolume(target, None)
                if target:
                    volume.SetMute(False, None)
            return all(abs(v.GetMasterVolume() - target) < .015 for v in self.volumes)
        if action == "seek":
            state = self.read()
            if isinstance(value, dict):
                if state and value.get('title') and value['title'] != state.get('title'):
                    return False
                if state and value.get('duration') and abs(value['duration'] - state.get('duration', 0)) > 1.5:
                    return False
                if state and float(value['seconds']) > state.get('duration', 0) + 1.5:
                    # A trial boundary changed after the mouse press. Reaching
                    # that new end would skip the track instead of seeking.
                    return False
                if state and 'playing' in value:
                    state = dict(state, playing=value['playing'])
                value = value['seconds']
            if self.kind == "netease" and any("将云音乐设置为默认播放器" in item.window_text() for item in self.controls):
                # This first-run banner overlaps the right half of the native
                # progress hit area. Dismiss it without changing default apps.
                close = self.button(("close",))
                if close:
                    self._activate(close)
                    time.sleep(.1)
            control = self.progress_control()
            if not state or not control or not state.get("duration"):
                return False
            if float(value) < 0 or float(value) > state['duration']:
                return False
            target = float(value)
            requested_at = time.monotonic()
            hwnd = self.window.handle
            if self.kind == "netease":
                import win32gui
                inputs = []
                win32gui.EnumChildWindows(hwnd, lambda h, _: inputs.append(h) if win32gui.GetClassName(h) == "Chrome_WidgetWin_0" else None, None)
                if not inputs and self.browser_hwnd:
                    inputs.append(win32gui.GetParent(self.browser_hwnd))
                if not inputs:
                    return False
                hwnd = inputs[0]
            if self.kind == "netease":
                import win32con
                rect = control.rectangle()
                fraction = max(0, min(1, float(value) / state["duration"]))
                point = win32gui.ScreenToClient(hwnd, (round(rect.left + (rect.width() - 1) * fraction), (rect.top + rect.bottom) // 2))
                packed = (point[1] << 16) | (point[0] & 65535)
                # CEF caches its last pointer position; down/up alone can
                # report success without moving the actual audio decoder.
                for message, flags in ((win32con.WM_MOUSEMOVE, 0), (win32con.WM_LBUTTONDOWN, 1),
                                       (win32con.WM_MOUSEMOVE, 1), (win32con.WM_LBUTTONUP, 0)):
                    win32gui.PostMessage(hwnd, message, flags, packed)
                    time.sleep(.02)
                win32gui.PostMessage(hwnd, win32con.WM_MOUSELEAVE, 0, 0)
                deadline = time.monotonic() + 1.5
                accepted = False
                while time.monotonic() < deadline:
                    time.sleep(.06)
                    after = self.read()
                    expected = target + (time.monotonic() - requested_at if state.get('playing') else 0)
                    if after and after.get('title') == state.get('title') and abs(after.get('position', 0) - expected) < 1.5:
                        accepted = True
                        break
                if not accepted:
                    log.warning('%s seek not confirmed: target=%.3f, duration=%.3f', self.kind, target, state['duration'])
                    return False
            else:
                # The time pane includes the thumb's radius at either end.
                # Scale that inset with the native control height/DPI, rather
                # than using the whole pane as the playable track.
                try:
                    self._click_qq(control, hwnd, max(0, min(1, float(value) / state["duration"])),
                                   inset=control.rectangle().height() * .3,
                                   hover_delay=.2 if getattr(self,'_tray_surface_active',False) else .02)
                finally:
                    pause_restored = self._pause_qq() if not state.get('playing') else True
                target = max(0, min(state['duration'], float(value)))
                deadline = time.monotonic() + 2
                accepted = False
                while time.monotonic() < deadline:
                    time.sleep(.06)
                    after = self.read()
                    expected = target + (time.monotonic() - requested_at if after and after.get('playing') else 0)
                    if after and after.get('title') == state.get('title') and abs(after.get('position', 0) - expected) < 1.5:
                        accepted = True
                        break
                # A late UIA label is not permission to seek a second time.
                # Replaying the input would reset audio already advancing.
                if not accepted:
                    log.warning('%s seek not confirmed: target=%.3f, duration=%.3f', self.kind, target, state['duration'])
                accepted = accepted and pause_restored
            self.last = None
            return accepted
        if action == "repeat":
            state = self.read()
            if not state or not state.get("can_repeat"):
                return False
            target = value or {2: "随机播放", 3: "单曲循环", 1: "列表循环"}.get(state.get("repeat"), "列表循环")
            for _ in range(5):
                mode = self.button(tuple(REPEAT_LABELS) + tuple(NETEASE_MODES))
                if state.get("repeat_label") == target:
                    return True
                self._activate(mode)
                time.sleep(.1)
                if self.kind == "qqmusic":
                    import win32gui
                    from pywinauto.uia_element_info import UIAElementInfo
                    from pywinauto.controls.uiawrapper import UIAWrapper
                    hwnd = win32gui.FindWindow("TXGuiFoundation", "播放模式选择")
                    if not hwnd:
                        return False
                    entry = next((i for i, _ in self.walk(UIAWrapper(UIAElementInfo(hwnd)), 80) if i.window_text() == target), None)
                    if not entry:
                        return False
                    self._activate(entry, hwnd)
                    time.sleep(.1)
                self.discover()
                state = self.read() or {}
            return state.get("repeat_label") == target
        names = {"toggle": ("播放", "暂停", "play", "pause"), "next": ("下一曲", "下一首", "next"), "previous": ("上一曲", "上一首", "pre")}.get(action, ())
        item = self.button(names)
        if item:
            self._activate(item)
            self.refreshed = 0
            return True
        return False

    @staticmethod
    def _pause_qq():
        import asyncio
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
        async def pause():
            manager = await Manager.request_async()
            session = next((item for item in manager.get_sessions()
                            if item.source_app_user_model_id == 'Tencent.QQMusic'), None)
            if session is not None:
                # Restore before waiting for coarse UIA time labels, otherwise
                # the resumed decoder can advance several seconds past target.
                deadline = time.monotonic() + .6
                while time.monotonic() < deadline:
                    await session.try_pause_async()
                    await asyncio.sleep(.06)
                return int(session.get_playback_info().playback_status) == 5
            return False
        return asyncio.run(asyncio.wait_for(pause(), 2))
