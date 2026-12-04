"""Track-switch recovery without another user skip or network availability."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QThreadPool
from app.core import Lyrics, LyricLine
from app.main import Controller
from app.lyrics import LyricProvider, Worker, LookupCancelled, lookup_budget, get_json


class HeldPool:
    def __init__(self):
        self.jobs = []

    def start(self, worker):
        self.jobs.append(worker)

    def tryTake(self, worker):
        if worker in self.jobs:
            self.jobs.remove(worker)
            return True
        return False

    def finish(self):
        self.jobs.pop(0).run()


class LyricRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def controller(self):
        c = object.__new__(Controller)
        c._quitting = c._manual = False
        c._key = ''
        c._request = c._song_epoch = c._lookup_attempt = 0
        c._local_retry_at = c._online_retry_at = c._lookup_started_at = 0
        c._lookup_pending = c._local_retry_active = False
        c._lookup_worker = c._lookup_cancel = c._local_job = None
        c.lyric_pool, c.local_pool = HeldPool(), HeldPool()
        c.provider = SimpleNamespace(automatic_bounded=Mock(return_value=Lyrics()),
                                     local_available=Mock(return_value=None), save=Mock())
        c.overlay = SimpleNamespace(lyrics=Lyrics(), snapshot={}, status='', update=Mock())
        c.overlay.set_lyrics = lambda lyrics: setattr(c.overlay, 'lyrics', lyrics)
        c.dialog = SimpleNamespace(update_sources=Mock(), subtitle=SimpleNamespace(setText=Mock()))
        c.show_notice = Mock()
        return c

    def snapshot(self, title='下一首', source='Tencent.QQMusic'):
        return dict(available=True,title=title,artist='歌手',source=source,duration=60)

    def lyrics(self, text='迟到的歌词', source='QQ本地 QRC'):
        return Lyrics('下一首','歌手',[LyricLine(5,text)],source=source,revision=text)

    def test_late_cache_recovers_without_switch_and_clears_pending(self):
        c=self.controller();state=self.snapshot()
        c.on_snapshot(state)
        request=c._request
        self.assertTrue(c._lookup_pending)
        c.local_pool.finish()  # no file yet
        c.provider.local_available.return_value=self.lyrics()
        c._local_retry_at=0
        c.on_snapshot(state);c.local_pool.finish()
        self.assertEqual(c.overlay.lyrics.lines[0].text,'迟到的歌词')
        self.assertFalse(c._lookup_pending)
        c._lookup_failed(request,c._key,'旧网络请求失败')
        self.assertEqual(c.overlay.lyrics.lines[0].text,'迟到的歌词')
        self.assertEqual(c.lyric_pool.jobs,[])

    def test_every_player_retries_network_while_local_probe_is_due(self):
        for source in ('kugou','Tencent.QQMusic','cloudmusic.exe'):
            with self.subTest(source=source):
                c=self.controller();state=self.snapshot(source=source)
                c.on_snapshot(state)
                c.provider.automatic_bounded.side_effect=RuntimeError('临时网络失败')
                with self.assertLogs('app.lyrics',level='ERROR'):
                    c.lyric_pool.finish()
                c.local_pool.finish()
                c._online_retry_at=c._local_retry_at=0
                request=c._request
                c.on_snapshot(state)
                self.assertGreater(c._request,request)
                self.assertTrue(c._lookup_pending)
                self.assertEqual(len(c.local_pool.jobs),1)
                self.assertEqual(len(c.lyric_pool.jobs),1)
                c.provider.automatic_bounded.side_effect=None
                c.provider.automatic_bounded.return_value=self.lyrics(source='联网歌词')
                c.lyric_pool.finish()
                self.assertEqual(c.overlay.lyrics.source,'联网歌词')
                c.local_pool.finish()

    def test_a_b_a_rejects_first_a_native_result_and_cancels_old_network(self):
        c=self.controller()
        c.on_snapshot(self.snapshot('A'));first=c._lookup_cancel
        c.on_snapshot(self.snapshot('B'));second=c._lookup_cancel
        c.on_snapshot(self.snapshot('A'))
        self.assertTrue(first.is_set() and second.is_set())
        self.assertEqual(len(c.lyric_pool.jobs),1)
        c.provider.local_available.return_value=self.lyrics('第一次 A 的旧结果')
        c.local_pool.finish()
        self.assertEqual(c.overlay.lyrics.lines,[])
        c.provider.local_available.return_value=self.lyrics('最新 A')
        c._local_retry_at=0;c.on_snapshot(self.snapshot('A'));c.local_pool.finish()
        self.assertEqual(c.overlay.lyrics.lines[0].text,'最新 A')

    def test_watchdog_drops_stuck_request_and_retry_backoff_is_bounded(self):
        c=self.controller();state=self.snapshot(source='kugou')
        c.on_snapshot(state);old=c._request
        c._lookup_started_at=time.monotonic()-19
        c.on_snapshot(state)
        self.assertFalse(c._lookup_pending)
        c._lookup_done(old,c._key,self.lyrics('超时的旧结果'))
        self.assertEqual(c.overlay.lyrics.lines,[])
        self.assertEqual([setattr(c,'_lookup_attempt',n) or c._retry_delay() for n in (1,2,3,4,100)], [2,4,8,15,15])
        c.local_pool.finish()

    def test_busy_network_pool_does_not_delay_native_file(self):
        c=self.controller();c.lyric_pool=QThreadPool();c.lyric_pool.setMaxThreadCount(2)
        c.local_pool=QThreadPool();c.local_pool.setMaxThreadCount(1)
        release=threading.Event();running=[threading.Event(),threading.Event()]
        def block(event):
            event.set();release.wait(2)
        for event in running:
            c.lyric_pool.start(Worker(block,event))
        try:
            self.assertTrue(all(event.wait(1) for event in running))
            c.provider.local_available.return_value=self.lyrics()
            start=time.monotonic();c.on_snapshot(self.snapshot())
            while not c.overlay.lyrics.lines and time.monotonic()-start<1:
                self.app.processEvents();time.sleep(.002)
            self.assertTrue(c.overlay.lyrics.lines)
            self.assertLess(time.monotonic()-start,1)
            self.assertFalse(c._lookup_pending)
        finally:
            release.set();c.lyric_pool.waitForDone(3000);c.local_pool.waitForDone(3000)
            self.app.processEvents()

    def test_cancelled_request_does_not_fall_back_to_another_http_call(self):
        cancel=threading.Event()
        def fail(*args,**kwargs):
            cancel.set();raise urllib.error.URLError('offline')
        with patch('app.lyrics.urllib.request.urlopen',side_effect=fail), \
             patch('app.lyrics.urllib.request.build_opener') as fallback:
            with self.assertRaises(LookupCancelled), lookup_budget(cancel,12):
                get_json('https://example.com',{})
            fallback.assert_called_once()  # No connection is opened after cancellation.
            fallback.return_value.open.assert_not_called()

    def test_switch_after_worker_finished_before_queued_ui_callback(self):
        c=self.controller();c.lyric_pool=QThreadPool()
        c.provider.automatic_bounded.return_value=self.lyrics('第一次 A')
        c.on_snapshot(self.snapshot('A'))
        self.assertTrue(c.lyric_pool.waitForDone(1000))
        # Deliberately do not process the first task's queued completion yet.
        c.on_snapshot(self.snapshot('B'))
        c.provider.automatic_bounded.return_value=self.lyrics('最新 B')
        c.lyric_pool.waitForDone(1000)
        self.app.processEvents()
        self.assertEqual(c.overlay.snapshot['title'],'B')
        self.assertFalse(c._lookup_pending)
        c.local_pool.finish()

    def test_budget_expiry_makes_no_http_call(self):
        with patch('app.lyrics.urllib.request.urlopen') as request:
            with self.assertRaises(TimeoutError), lookup_budget(threading.Event(),0):
                get_json('https://example.com',{})
            request.assert_not_called()

    def test_network_exception_rechecks_new_native_cache_before_failing(self):
        with tempfile.TemporaryDirectory() as folder:
            provider=LyricProvider(Path(folder));late=self.lyrics()
            with patch.object(provider,'automatic',side_effect=RuntimeError('offline')), \
                 patch.object(provider,'local_available',return_value=late):
                result=provider.automatic_bounded('下一首','歌手',60,'key',False,'Tencent.QQMusic',threading.Event())
                self.assertIs(result,late)

    def test_user_import_during_lookup_survives_late_native_result(self):
        c=self.controller();c.on_snapshot(self.snapshot())
        imported=self.lyrics('我的歌词',source='本地导入')
        c.select_lyrics(imported)
        c.provider.local_available.return_value=self.lyrics()
        c.local_pool.finish()
        self.assertIs(c.overlay.lyrics,imported)
        self.assertFalse(c._lookup_pending)
