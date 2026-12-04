"""Regress queued native input and stale QQ preview boundaries."""
from types import SimpleNamespace
import itertools
from contextlib import ExitStack
import unittest
from unittest.mock import patch

from app.desktop_player import DesktopPlayerBridge


class Rectangle:
    def __init__(self, left, top, right, bottom):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top


class NativeTransportTests(unittest.TestCase):
    def test_qq_tray_surface_restores_style_geometry_and_hidden_state_on_failure(self):
        import win32con
        placement=(0,2,(-32000,-32000),(-1,-1),(125,125,1658,1125))
        for fail in (False,True):
            bridge=object.__new__(DesktopPlayerBridge);bridge.window=SimpleNamespace(handle=123)
            with ExitStack() as stack:
                stack.enter_context(patch('win32gui.GetWindowPlacement',return_value=placement))
                stack.enter_context(patch('win32gui.GetWindowLong',return_value=0x200300))
                stack.enter_context(patch('win32gui.IsWindow',return_value=True))
                stack.enter_context(patch('win32gui.GetForegroundWindow',return_value=456))
                stack.enter_context(patch('win32gui.SetForegroundWindow'))
                stack.enter_context(patch('win32gui.SetWindowPos'))
                stack.enter_context(patch('win32process.GetWindowThreadProcessId',return_value=(0,0)))
                stack.enter_context(patch('psutil.Process',return_value=SimpleNamespace(name=lambda:'QQMusic.exe',exe=lambda:'QQMusic.exe')))
                stack.enter_context(patch('subprocess.Popen'))
                stack.enter_context(patch.object(bridge,'read',return_value=dict(playing=True)))
                stack.enter_context(patch('app.desktop_player.time.sleep'))
                style=stack.enter_context(patch('win32gui.SetWindowLong'))
                alpha=stack.enter_context(patch('win32gui.SetLayeredWindowAttributes'))
                show=stack.enter_context(patch('win32gui.ShowWindow'))
                restore=stack.enter_context(patch('win32gui.SetWindowPlacement'))
                try:
                    with bridge._qq_tray_surface():
                        self.assertTrue(bridge._tray_surface_active)
                        if fail:raise RuntimeError('Native dispatch failed')
                except RuntimeError:
                    self.assertTrue(fail)
                self.assertFalse(bridge._tray_surface_active)
                alpha.assert_called_once_with(123,0,1,win32con.LWA_ALPHA)
                self.assertEqual(show.call_args_list[0].args,(123,win32con.SW_SHOWNOACTIVATE))
                self.assertEqual(show.call_args_list[-1].args,(123,win32con.SW_HIDE))
                self.assertEqual(style.call_args_list[-1].args,(123,win32con.GWL_EXSTYLE,0x200300))
                restore.assert_called_once_with(123,(0,win32con.SW_HIDE,*placement[2:]))

    def test_qq_seek_uses_one_dispatch_and_retains_pause_after_readback(self):
        bridge=object.__new__(DesktopPlayerBridge);bridge.kind='qqmusic'
        bridge.window=SimpleNamespace(handle=123);bridge.refreshed=100;bridge._tray_surface_active=True
        state=dict(title='Current song',duration=60,position=12,playing=False)
        after=dict(state,position=35)
        with patch('win32gui.IsWindowVisible',return_value=True), \
             patch('app.desktop_player.time.monotonic',return_value=100), \
             patch('app.desktop_player.time.sleep'), \
             patch.object(bridge,'read',side_effect=[state,after]) as read, \
             patch.object(bridge,'progress_control',return_value=SimpleNamespace(rectangle=lambda:Rectangle(0,0,319,23))), \
             patch.object(bridge,'_click_qq') as click,patch.object(bridge,'_pause_qq',return_value=True) as pause:
            self.assertTrue(bridge.command('seek',dict(seconds=35,duration=60,title='Current song',playing=False)))
            self.assertEqual(read.call_count,2)
            click.assert_called_once();pause.assert_called_once()

    def test_slow_qq_confirmation_never_replays_the_seek(self):
        bridge = object.__new__(DesktopPlayerBridge)
        bridge.kind = 'qqmusic'
        bridge.window = SimpleNamespace(handle=123)
        bridge.refreshed = 100
        state = dict(title='Current song', duration=60, position=20, playing=False)
        with patch('app.desktop_player.time.monotonic', side_effect=itertools.count(100, .2)), \
             patch('win32gui.IsWindowVisible',return_value=True), \
             patch('app.desktop_player.time.sleep'), \
             patch.object(bridge, 'read', return_value=state), \
             patch.object(bridge, 'progress_control', return_value=SimpleNamespace(rectangle=lambda: Rectangle(0, 0, 319, 23))), \
             patch.object(bridge, '_click_qq') as click, \
             patch.object(bridge, '_pause_qq', return_value=True), \
             self.assertLogs('app.desktop_player', level='WARNING'):
            self.assertFalse(bridge.command('seek', dict(seconds=40, duration=60, title='Current song', playing=False)))
            click.assert_called_once()

    def test_qq_seek_preserves_system_pause_even_when_native_label_lags(self):
        bridge = object.__new__(DesktopPlayerBridge)
        bridge.kind = 'qqmusic'
        bridge.window = SimpleNamespace(handle=123)
        bridge.refreshed = 100
        # SMTC is already paused, while the accessible button still says pause.
        state = dict(title='Current song', duration=60, position=20, playing=True)
        after = dict(state, position=40)
        with patch('app.desktop_player.time.monotonic', return_value=100), \
             patch('win32gui.IsWindowVisible',return_value=True), \
             patch('app.desktop_player.time.sleep'), \
             patch.object(bridge, 'read', side_effect=[state, after]), \
             patch.object(bridge, 'progress_control', return_value=SimpleNamespace(rectangle=lambda: Rectangle(0, 0, 319, 23))), \
             patch.object(bridge, '_click_qq'), \
             patch.object(bridge, '_pause_qq', return_value=True) as pause:
            self.assertTrue(bridge.command('seek', dict(seconds=40, duration=60, title='Current song', playing=False)))
            pause.assert_called_once()

    def test_qq_queued_click_has_same_client_point_when_minimized(self):
        import win32con
        for minimized, origin in ((False, (125, 125)), (True, (-32000, -32000))):
            with self.subTest(minimized=minimized):
                left, top = origin
                pane = SimpleNamespace(rectangle=lambda: Rectangle(left, top+1000, left+1533, top+1096))
                control = SimpleNamespace(rectangle=lambda: Rectangle(left+562, top+1062, left+971, top+1085), parent=lambda: pane)
                pane.parent = lambda: None
                bounds = (left, top, left+(199 if minimized else 1533), top+(34 if minimized else 1000))
                events = []
                with patch('win32gui.GetWindowRect', return_value=bounds), \
                     patch('win32gui.IsIconic', return_value=minimized), \
                     patch('win32gui.GetWindowPlacement', return_value=(0, 2, (0, 0), (0, 0), (125, 125, 1658, 1125))), \
                     patch('win32gui.ScreenToClient', side_effect=lambda h, p: (p[0]-left, p[1]-top)), \
                     patch('win32gui.PostMessage', side_effect=lambda h, m, f, p: events.append((m, f, p))), \
                     patch('win32gui.SendMessageTimeout', side_effect=AssertionError('Synchronous input bypasses client translation')), \
                     patch('app.desktop_player.time.sleep'):
                    DesktopPlayerBridge._click_qq(control, 123, .4)
                self.assertEqual([event[0] for event in events], [win32con.WM_MOUSEMOVE, win32con.WM_LBUTTONDOWN, win32con.WM_MOUSEMOVE, win32con.WM_LBUTTONUP])
                self.assertEqual({event[2] for event in events}, {(977 << 16) | 725})

    def test_old_song_or_preview_range_is_rejected_before_input(self):
        bridge = object.__new__(DesktopPlayerBridge)
        bridge.kind='qqmusic'
        bridge.window = SimpleNamespace(handle=123)
        bridge.refreshed = 100
        state = dict(title='Current song', duration=60, position=20, playing=False)
        for request in (dict(seconds=20, duration=198, title='Current song'),
                        dict(seconds=20, duration=60, title='Old song'),
                        dict(seconds=90, duration=60, title='Current song')):
            with self.subTest(request=request), \
                 patch('app.desktop_player.time.monotonic', return_value=100), \
                 patch('win32gui.IsWindowVisible',return_value=True), \
                 patch.object(bridge, 'read', return_value=state), \
                 patch.object(bridge, '_click_qq', side_effect=AssertionError('Stale seek must not reach native controls')):
                self.assertFalse(bridge.command('seek', request))
