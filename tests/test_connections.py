import asyncio
import ctypes
from types import SimpleNamespace
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock,patch

from app.connections import diagnose,running_client,launch_client,NativeClockHealth
from app.netease_connection import merge_system_native,launch_accessible
from app.media_keys import send_media_key,generic_snapshot,MEDIA_KEY_SOURCE
from app.media import MediaMonitor
from app.players import choose_media_source
from app.netease_connection import restart_accessible


class ConnectionTests(unittest.TestCase):
    def test_disappearing_session_does_not_interrupt_other_player(self):
        from datetime import datetime,timedelta,timezone
        good=SimpleNamespace(source_app_user_model_id='Tencent.QQMusic',
            get_playback_info=lambda:SimpleNamespace(playback_status=4,controls=SimpleNamespace(is_playback_position_enabled=True)),
            get_timeline_properties=lambda:SimpleNamespace(start_time=timedelta(),end_time=timedelta(seconds=60),last_updated_time=datetime.now(timezone.utc)))
        empty=SimpleNamespace(source_app_user_model_id='empty',get_playback_info=lambda:None)
        no_timeline=SimpleNamespace(source_app_user_model_id='no_clock',get_playback_info=good.get_playback_info,get_timeline_properties=lambda:None)
        broken=Mock();broken.get_playback_info.side_effect=OSError('Session closed')
        states=MediaMonitor._system_states([empty,broken,no_timeline,good])
        self.assertTrue(states['Tencent.QQMusic']['timeline_valid'])
        self.assertTrue(states['Tencent.QQMusic']['can_seek'])
        self.assertFalse(states['no_clock']['timeline_valid'])
        self.assertNotIn('empty',states)

    def test_empty_native_tree_cannot_disable_valid_system_clock_or_buttons(self):
        system=dict(timeline_valid=True,position=30.5,duration=240,playing=True,at=10,
                    can_toggle=True,can_seek=True,timeline_source='Windows')
        native=dict(timeline_valid=False,position=0,duration=0,can_toggle=False,can_seek=False,
                    connection_issue='accessibility_unavailable')
        result=merge_system_native(system,native)
        for field in ('timeline_valid','position','duration','playing','at','can_toggle','can_seek','timeline_source'):
            self.assertEqual(result[field],system[field],field)
        self.assertNotIn('connection_issue',result)

    def test_native_clock_preserves_smtc_play_state(self):
        result=merge_system_native(dict(playing=False,timeline_valid=False),dict(playing=True,timeline_valid=True,position=16,duration=60))
        self.assertFalse(result['playing']);self.assertEqual(result['position'],16)

    def test_all_players_report_real_connection_requirements(self):
        for kind in ('kugou','qqmusic','netease'):
            self.assertEqual(diagnose(kind,False)['issue'],'not_running')
            self.assertEqual(diagnose(kind,True,native=dict(available=True))['issue'],'timeline_unavailable')
            self.assertEqual(diagnose(kind,True,system=dict(timeline_valid=True))['issue'],'ready')
            self.assertEqual(diagnose(kind,True,details=dict(elevated=True),own_elevated=False)['issue'],'privilege_mismatch')
        self.assertEqual(diagnose('netease',True,native=dict(connection_issue='accessibility_unavailable'))['issue'],'accessibility_unavailable')

    def test_process_discovery_ignores_renderers_and_uses_this_computers_path(self):
        main=dict(name='cloudmusic.exe',exe='E:/Programs/CloudMusic/cloudmusic.exe',pid=22,cmdline=['cloudmusic.exe'],create_time=10,ppid=1)
        renderer=dict(main,pid=23,cmdline=['cloudmusic.exe','--type=renderer'],create_time=11)
        with patch('psutil.process_iter',return_value=[SimpleNamespace(info=renderer),SimpleNamespace(info=main)]) as processes:
            self.assertEqual(running_client('netease')['exe'],main['exe'])
            self.assertIn('pid',processes.call_args.args[0])

    def test_native_clock_stall_is_detected_without_misclassifying_pause_or_smtc(self):
        health=NativeClockHealth();state=dict(title='Song',position=12,duration=240,timeline_valid=True)
        self.assertFalse(health.update('player',state,True,0))
        self.assertTrue(health.update('player',state,True,6))
        self.assertFalse(health.update('player',state,False,7))
        self.assertFalse(health.update('player',state,True,8))
        self.assertFalse(health.update('player',dict(state,position=13),True,12))
        self.assertFalse(health.update('other',None,True,20))
        self.assertFalse(health.update('tray',dict(state,window_hidden=True),True,0))
        self.assertFalse(health.update('tray',dict(state,window_hidden=True),True,20))

    def test_launch_uses_argv_without_shell_and_netease_compatibility_flag(self):
        for kind,filename in (('netease','cloudmusic.exe'),('qqmusic','QQMusic.exe'),('kugou','KuGou.exe')):
            with tempfile.TemporaryDirectory() as folder:
                executable=Path(folder)/filename;executable.touch()
                with patch('app.connections.running_client',return_value=None),patch('subprocess.Popen') as launch:
                    launch_client(kind,executable)
                    argv=launch.call_args.args[0]
                    self.assertEqual(argv[0],str(executable.resolve()))
                    self.assertEqual('--force-renderer-accessibility' in argv,kind=='netease')
                    self.assertNotIn('shell',launch.call_args.kwargs)

    def test_no_force_restart_if_netease_still_running(self):
        with tempfile.TemporaryDirectory() as folder:
            executable=Path(folder)/'cloudmusic.exe';executable.touch()
            with patch('app.netease_connection.running_client',return_value=dict(pid=5)),patch('subprocess.Popen') as launch:
                with self.assertRaises(ValueError):launch_accessible(executable)
                launch.assert_not_called()

    def test_repair_does_not_launch_second_copy_when_close_only_hides_to_tray(self):
        import psutil
        with tempfile.TemporaryDirectory() as folder:
            executable=Path(folder)/'cloudmusic.exe';executable.touch()
            process=SimpleNamespace(pid=22,create_time=lambda:10,exe=lambda:str(executable),
                                    wait=Mock(side_effect=psutil.TimeoutExpired(8)))
            client=dict(pid=22,create_time=10,exe=str(executable))
            def windows(callback,_):callback(123,None)
            with patch('psutil.Process',return_value=process),patch('win32gui.EnumWindows',side_effect=windows), \
                 patch('win32gui.GetClassName',return_value='OrpheusBrowserHost'), \
                 patch('win32process.GetWindowThreadProcessId',return_value=(1,22)), \
                 patch('win32gui.PostMessage') as post,patch('subprocess.Popen') as launch:
                with self.assertRaisesRegex(ValueError,'托盘'):restart_accessible(client)
                post.assert_called_once();launch.assert_not_called()

    def test_repair_validates_process_identity_before_closing_any_window(self):
        with tempfile.TemporaryDirectory() as folder:
            executable=Path(folder)/'cloudmusic.exe';executable.touch()
            process=SimpleNamespace(create_time=lambda:30)
            with patch('psutil.Process',return_value=process),patch('win32gui.PostMessage') as post:
                with self.assertRaisesRegex(ValueError,'进程已变化'):
                    restart_accessible(dict(pid=22,exe=str(executable),create_time=10))
                post.assert_not_called()

    def test_auto_recovery_backoff_and_reset_do_not_restart_music_process(self):
        monitor=MediaMonitor();bridge=SimpleNamespace(close=Mock())
        monitor._bridges['netease']=bridge
        row=diagnose('netease',True,native=dict(available=True))
        with patch('app.media.time.monotonic',return_value=0):monitor._recover_connections([row])
        bridge.close.assert_not_called()
        with patch('app.media.time.monotonic',return_value=11):monitor._recover_connections([row])
        bridge.close.assert_called_once()
        with patch('app.media.time.monotonic',return_value=12):monitor._recover_connections([row])
        bridge.close.assert_called_once()
        monitor._recover_connections([diagnose('netease',True,system=dict(timeline_valid=True))])
        self.assertFalse(monitor._connection_recovery)

    def test_generic_media_keys_do_not_fabricate_track_or_timeline(self):
        state=generic_snapshot(10,[MEDIA_KEY_SOURCE])
        self.assertFalse(state['available']);self.assertFalse(state['timeline_valid'])
        self.assertNotIn('title',state);self.assertFalse(state['can_seek'])
        self.assertTrue(state['can_toggle'] and state['can_next'] and state['can_previous'])

    def test_media_keys_emit_down_up_pairs_with_correct_windows_structure(self):
        for action,key in (('toggle',0xB3),('next',0xB0),('previous',0xB1)):
            def send(count,events,size):
                self.assertEqual(count,2)
                self.assertEqual(size,40 if ctypes.sizeof(ctypes.c_void_p)==8 else 28)
                self.assertEqual([(e.type,e.ki.wVk,e.ki.dwFlags) for e in events],[(1,key,0),(1,key,2)])
                return 2
            with patch('app.media_keys.ctypes.windll.user32.SendInput',side_effect=send):self.assertTrue(send_media_key(action))
        with patch('app.media_keys.ctypes.windll.user32.SendInput') as send:
            self.assertFalse(send_media_key('seek'));send.assert_not_called()

    def test_generic_mode_only_sends_keys_after_explicit_action(self):
        monitor=MediaMonitor();monitor._native_source=MEDIA_KEY_SOURCE
        with patch('app.media.send_media_key',return_value=True) as send:
            send.assert_not_called()
            asyncio.run(monitor._execute('next',None));send.assert_called_once_with('next')

    def test_unknown_smtc_player_can_be_selected_without_native_adapter(self):
        sessions={'OtherPlayer.exe':True,'kugou':False}
        self.assertEqual(choose_media_source(sessions,{},current='OtherPlayer.exe'),'OtherPlayer.exe')
        self.assertEqual(choose_media_source(sessions,{},preferred='OtherPlayer.exe'),'OtherPlayer.exe')
        self.assertEqual(choose_media_source(dict(sessions,kugou=True),{},current='OtherPlayer.exe'),'OtherPlayer.exe')

    def test_netease_seek_falls_back_to_smtc_when_native_controls_missing(self):
        class Session:
            source_app_user_model_id='cloudmusic.exe'
            def get_timeline_properties(self):
                from datetime import timedelta
                return SimpleNamespace(start_time=timedelta(),end_time=timedelta(seconds=240))
            async def try_change_playback_position_async(self,value):
                self.position=value;return True
        monitor=MediaMonitor();session=Session();monitor._session=session
        bridge=SimpleNamespace(snapshot=dict(can_seek=False),command=Mock())
        monitor._bridge=Mock(return_value=bridge)
        asyncio.run(monitor._execute('seek',30))
        self.assertEqual(session.position,300_000_000);bridge.command.assert_not_called()
