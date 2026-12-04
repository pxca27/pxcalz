import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.media import MediaMonitor
from app.desktop_player import DesktopPlayerBridge
from app.main import Controller


class NativeMediaFallbackTests(unittest.TestCase):
    def test_player_without_a_song_title_can_connect_before_playing(self):
        bridge = DesktopPlayerBridge('netease')
        bridge.window = SimpleNamespace(handle=123)
        bridge.refreshed = 100
        bridge.play = SimpleNamespace(window_text=lambda: 'play')
        with patch('app.desktop_player.time.monotonic', return_value=100), \
             patch('win32gui.GetWindowText', return_value='网易云音乐'), \
             patch.object(bridge, '_keep_background_document'), \
             patch.object(bridge, 'discover', return_value=True), \
             patch.object(bridge, '_volume', return_value=None):
            state = bridge.read()
        self.assertTrue(state['connected'])
        self.assertTrue(state['can_toggle'])
        self.assertFalse(state['available'])
        self.assertFalse(state['playing'])
        self.assertFalse(state['timeline_valid'])

    def test_connected_idle_client_replaces_old_lyrics_and_enables_controls(self):
        controller = object.__new__(Controller)
        controller._quitting = controller._manual = False
        controller._key = 'old-song'
        controller._request = 1
        controller.dialog = SimpleNamespace(update_sources=Mock())
        controller.overlay = SimpleNamespace(set_lyrics=Mock())
        state = dict(connected=True, available=False, source='cloudmusic.exe', sources=['cloudmusic.exe'], can_toggle=True)
        controller.on_snapshot(state)
        self.assertIs(controller.overlay.snapshot, state)
        self.assertEqual(controller._key, '')
        self.assertEqual(controller._request, 2)
        self.assertEqual(controller.overlay.status, '已连接网易云音乐 · 点击播放')
        controller.overlay.set_lyrics.assert_called_once()

    def test_controls_are_dispatched_without_smtc(self):
        monitor = MediaMonitor()
        monitor._native_source = 'cloudmusic.exe'
        bridge = SimpleNamespace(command=Mock(return_value=True))
        monitor._bridge = Mock(return_value=bridge)
        for action, value in [('toggle', None), ('next', None), ('previous', None),
                              ('seek', 45), ('repeat', None), ('volume', 30)]:
            asyncio.run(monitor._execute(action, value))
            bridge.command.assert_called_with(action, value)
        monitor._bridge.assert_called_with('cloudmusic.exe')
