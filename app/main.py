from __future__ import annotations

import logging
import gc
import faulthandler
import json
from dataclasses import asdict, replace
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import time
import threading

from PySide6.QtCore import QThreadPool, QTimer, Qt
from PySide6.QtGui import QAction, QCursor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .core import DATA_DIR, LyricLine, Lyrics, Settings, identity, parse_lrc
from .dialog import SettingsDialog
from .lyrics import LyricProvider, Worker
from .kugou import local_lyrics
from .qqlyrics import local_qq_lyrics
from .players import player_kind, player_name
from .media import MediaMonitor
from .native import GlobalHotkey, click_through, reveal_settings
from .overlay import Overlay, icon
from .rtss import RtssOutput
from .fonts import load_fonts
from .updates import check_updates

log = logging.getLogger(__name__)
_fault_stream = None


class Controller:
    def __init__(self, application, server=None, demo=False):
        self.application = application
        self.server = server
        self.settings = Settings.load()
        self.ensure_initial_profiles()
        self.provider = LyricProvider()
        self.pool = QThreadPool(application)
        self.pool.setMaxThreadCount(3)
        # Cached/native files must never queue behind a previous song's HTTP
        # requests. Keep this lane independent of searches and update checks.
        self.local_pool = QThreadPool(application)
        self.local_pool.setMaxThreadCount(1)
        self.lyric_pool = QThreadPool(application)
        self.lyric_pool.setMaxThreadCount(2)
        # Qt's Windows accessibility wrappers must be finalized on the UI
        # thread. Network/import allocations in lyric workers can otherwise
        # trigger Python's automatic collector on a different thread.
        self.gc_timer = QTimer(application)
        self.gc_timer.timeout.connect(gc.collect)
        self.gc_timer.start(2000)
        self.overlay = Overlay(self.settings)
        self.overlay.setWindowIcon(icon("app", size=64))
        self.overlay.action.connect(self.action)
        self.overlay.geometry_changed.connect(self.save_geometry)
        self.overlay.font_changed.connect(self.font_size)
        self.overlay.seek_requested.connect(self.seek)
        self.overlay.volume_requested.connect(lambda volume: self.monitor.command("volume", volume))
        self.dialog = SettingsDialog(self.settings, self.provider, self.pool)
        self.dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.overlay.allow_raise = lambda: not self.dialog.isVisible()
        self.dialog.preview_canvas.source = self.overlay
        self.dialog.setWindowIcon(icon("app", size=64))
        self.dialog.apply_requested.connect(self.apply_settings)
        self.dialog.lyric_selected.connect(self.select_lyrics)
        self.dialog.import_requested.connect(self.import_lyrics)
        self.dialog.reset_requested.connect(self.reset_position)
        self.dialog.preview_requested.connect(self.preview_settings)
        self.dialog.preview_finished.connect(self.cancel_preview)
        self.dialog.source_selected.connect(lambda source: self.monitor.command("source", source))
        self.dialog.reconnect_requested.connect(lambda source:self.monitor.command('reconnect',source))
        self.dialog.update_requested.connect(lambda:self.check_for_updates(manual=True))
        self.dialog.auto_update_changed.connect(self.set_auto_update)
        self.hotkey = GlobalHotkey(application)
        self.hotkey.events.activated.connect(self.toggle_visibility)
        try:
            self.settings.shortcut = self.hotkey.register(self.settings.shortcut)
        except ValueError as exc:
            message = str(exc)
            for alternative in ("Ctrl+Alt+F11", "Ctrl+Alt+Shift+F12"):
                try:
                    self.settings.shortcut = self.hotkey.register(alternative)
                    self.settings.save()
                    message = f"原快捷键已被占用，已改用 {alternative} 显示/隐藏；可在设置中修改。"
                    break
                except (ValueError, OSError):
                    continue
            QTimer.singleShot(1200, lambda message=message: self.show_notice(message, tray=True))
        self.rtss = RtssOutput()
        self._key = ""
        self._request = 0
        self._local_retry_at = 0
        self._local_retry_active = False
        self._lookup_pending = False
        self._online_retry_at = 0
        self._lookup_cancel = None
        self._lookup_worker = None
        self._lookup_started_at = 0
        self._lookup_attempt = 0
        self._song_epoch = 0
        self._local_job = None
        self._manual = False
        self._missing_at = 0
        self._visible = True
        self._quitting = False
        self._rtss_retry_at = 0
        self._update_busy=False
        self._update_notified=''
        self._update_state={}
        try:
            self._update_state=json.loads((DATA_DIR/'updates.json').read_text('utf-8'))
            if not isinstance(self._update_state,dict):
                self._update_state={}
        except (OSError,ValueError):
            pass
        self.dialog.auto_update.setChecked(self._update_state.get('enabled',True) is not False)
        self.update_timer=QTimer(application)
        self.update_timer.timeout.connect(self.check_for_updates)
        self.update_timer.start(6*60*60*1000)
        self.monitor = MediaMonitor()
        self.monitor.command("sync", self.settings.auto_sync)
        self.monitor.snapshot.connect(self.on_snapshot)
        self.monitor.notice.connect(self.show_notice)
        self.tray = QSystemTrayIcon(icon("app", size=64), application)
        self.tray.setToolTip("浮光歌词 · " + self.settings.shortcut + " 显示/隐藏")
        self.menu = self.create_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.messageClicked.connect(self.open_update_details)
        self.tray.show()
        self.restore_to_screen()
        self.overlay.show()
        self.game_timer = QTimer(application)
        self.game_timer.timeout.connect(self.update_rtss)
        self.game_timer.start(400)
        application.aboutToQuit.connect(self.cleanup)
        if server:
            server.newConnection.connect(self.accept_connection)
        if demo:
            self.load_demo()
        else:
            self.monitor.start()
            QTimer.singleShot(1800, lambda: self.show_notice("软件已启动。鼠标靠近歌词可显示歌名和控制栏；托盘图标可打开设置。", tray=True))
            if '--smoke-test' not in sys.argv:
                QTimer.singleShot(5000,self.check_for_updates)

    def set_auto_update(self, enabled):
        self._update_state=getattr(self,'_update_state',{})
        self._update_state['enabled']=enabled
        try:
            (DATA_DIR/'updates.json').write_text(json.dumps(self._update_state,ensure_ascii=False),'utf-8')
        except OSError:
            log.warning('Could not save update preferences',exc_info=True)

    def open_update_details(self):
        if self._update_notified:
            self.open_settings()
            self.dialog.tabs.setCurrentIndex(4)

    def check_for_updates(self, manual=False):
        if self._quitting or self._update_busy or (not manual and not self.dialog.auto_update.isChecked()):
            return
        self._update_busy=True
        self.dialog.check_update_button.setEnabled(False)
        self.dialog.update_status.setText('正在检查 GitHub 更新…')
        worker=Worker(check_updates)
        def done(result):
            self._update_busy=False
            if self._quitting:
                return
            self.dialog.set_update_result(result)
            identifier=result['id']
            if result['kind'] in ('release','source') and self._update_state.get('notified')!=identifier:
                self._update_notified=identifier
                self._update_state['notified']=identifier
                self.set_auto_update(self.dialog.auto_update.isChecked())
                self.tray.showMessage('浮光歌词 · '+result['title'],result['notes'][:220],
                                      QSystemTrayIcon.MessageIcon.Information,8000)
        def failed(message):
            self._update_busy=False
            if not self._quitting:
                self.dialog.set_update_result(dict(kind='error',title='检查更新失败，可稍后重试',notes=message,url=''))
        worker.signals.done.connect(done)
        worker.signals.failed.connect(failed)
        self.pool.start(worker)

    def create_menu(self):
        menu = QMenu()
        menu.setStyleSheet("QMenu {background:#FFFFFF;color:#30455B;border:1px solid #CCD8E4;padding:6px;} QMenu::item {padding:8px 22px;} QMenu::item:selected {background:#E4F5EF;}")
        for text, action in [("显示 / 隐藏歌词", "visibility"), ("锁定 / 解锁歌词位置", "lock"),
                             ("设置、搜索与导入歌词", "settings"), ("将歌词移回主屏幕", "reset"),
                             ("重新匹配当前歌词", "retry"), ("游戏内显示设置", "game")]:
            item = menu.addAction(text)
            item.triggered.connect(lambda checked=False, a=action: self.action(a))
        menu.addSeparator()
        menu.addAction("检查更新", lambda:(self.open_update_details_from_menu()))
        menu.addAction("退出浮光歌词", self.quit)
        return menu

    def open_update_details_from_menu(self):
        self.open_settings()
        self.dialog.tabs.setCurrentIndex(4)
        self.check_for_updates(manual=True)

    def ensure_initial_profiles(self):
        directory = DATA_DIR / "profiles"
        if directory.exists():
            return
        try:
            directory.mkdir(parents=True, exist_ok=True)
            presets = [
                ("01-日常桌面", "日常桌面 · 清晰多行", Settings(angle=0, font_family="Noto Sans SC")),
                ("02-游戏左侧", "游戏左侧 · 右侧后转", Settings(angle=0, perspective=18, locked=True, font_family="Noto Sans SC", font_size=24, opacity=95, height=500)),
                ("03-极简一行", "极简一行 · 底部居中", Settings(angle=0, lines=1, height=230, alignment="center", font_family="Noto Sans SC", font_size=28)),
            ]
            for filename, name, settings in presets:
                (directory / f"{filename}.json").write_text(json.dumps({"name": name, "settings": asdict(settings)}, ensure_ascii=False, indent=2), "utf-8")
        except OSError:
            log.exception("Could not initialize presets")

    def accept_connection(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.disconnectFromServer()
            socket.deleteLater()
        self._visible = True
        self.overlay.show()
        self.open_settings()

    def restore_to_screen(self):
        rect = self.overlay.frameGeometry()
        screens = self.application.screens()
        if not any(screen.availableGeometry().intersects(rect) and
                   screen.availableGeometry().intersected(rect).width() > 100 and
                   screen.availableGeometry().intersected(rect).height() > 80 for screen in screens):
            self.reset_position()

    def reset_position(self):
        area = self.application.primaryScreen().availableGeometry()
        self.overlay.move(area.x() + 35, area.y() + min(200, max(0, area.height() - self.overlay.height())))
        self.save_geometry()
        if self._visible:
            self.overlay.show()

    def save_geometry(self):
        self.settings.x, self.settings.y = self.overlay.x(), self.overlay.y()
        self.settings.width, self.settings.height = self.overlay.width(), self.overlay.height()
        self.safe_save()

    def safe_save(self):
        try:
            self.settings.save()
        except OSError:
            log.exception("Could not save settings")
            self.show_notice("设置保存失败，请检查用户目录的写入权限。")

    def font_size(self, value):
        self.settings.font_size = value
        self.safe_save()

    def apply_settings(self, settings):
        old_shortcut = self.settings.shortcut
        try:
            settings.shortcut = self.hotkey.register(settings.shortcut)
            settings.save()
        except (ValueError, OSError) as exc:
            try:
                self.hotkey.register(old_shortcut)
            except ValueError:
                pass
            self.dialog.message.setText("无法保存：" + str(exc))
            return
        self.settings = settings
        self.monitor.command("sync", settings.auto_sync)
        self.overlay.settings = settings
        self.overlay.resize(settings.width, settings.height)
        self.overlay.move(settings.x, settings.y)
        self.save_geometry()
        self.dialog.settings = settings
        self.overlay.setCursor(QCursor())
        self.overlay.update()
        self.tray.setToolTip("浮光歌词 · " + settings.shortcut + " 显示/隐藏")
        self.dialog.message.setText("已保存，设置立即生效。")
        if not settings.rtss:
            self.rtss.close()
            self.dialog.rtss_status.setText("未启用")

    def preview_settings(self, settings):
        if self.overlay.settings.auto_sync != settings.auto_sync:
            self.monitor.command("sync", settings.auto_sync)
        self.overlay.settings = settings
        self.overlay.move(settings.x, settings.y)
        self.overlay.resize(settings.width, settings.height)
        self.overlay.update()

    def cancel_preview(self):
        if self.overlay.settings.auto_sync != self.settings.auto_sync:
            self.monitor.command("sync", self.settings.auto_sync)
        self.overlay.settings = self.settings
        self.overlay.move(self.settings.x, self.settings.y)
        self.overlay.resize(self.settings.width, self.settings.height)
        self.overlay.update()
        if not self.settings.rtss:
            self.rtss.close()


    def toggle_visibility(self):
        self._visible = not self._visible
        if self._visible:
            self.overlay.show()
        else:
            click_through(int(self.overlay.winId()), False)
            self.overlay.hide()
            if self.rtss.pointer:
                self.rtss.write("")

    def action(self, action):
        if action in ("visibility", "hide"):
            if action == "hide" and not self._visible:
                return
            self.toggle_visibility()
        elif action == "lock":
            self.settings.locked = not self.settings.locked
            self.overlay.setCursor(QCursor())
            self.safe_save()
            self.show_notice("已锁定，歌词区域鼠标穿透。" if self.settings.locked else "已解锁，可拖动和缩放。")
        elif action in ("settings", "game"):
            self.open_settings(2 if action == "game" else None)
        elif action == "reset":
            self.reset_position()
        elif action == "retry":
            if self._key and not self._manual:
                self.lookup(self._key, force=True)
            else:
                self.open_settings(1)
        elif action == "menu":
            self.menu.popup(QCursor.pos())
        elif self._manual and action == "toggle":
            snapshot = self.overlay.snapshot
            snapshot.update(position=self.overlay.position_seconds(), playing=not snapshot.get("playing"), at=time.monotonic())
        else:
            self.monitor.command(action)

    def seek(self, seconds):
        if self._manual:
            self.overlay.snapshot.update(position=seconds, at=time.monotonic())
        else:
            self.monitor.command("seek", seconds)

    def open_settings(self, tab=None):
        log.info("Opening settings (visible=%s, minimized=%s)", self.dialog.isVisible(), self.dialog.isMinimized())
        self.dialog.refresh(self.settings, self.overlay.snapshot)
        screen = self.dialog.screen() or self.application.primaryScreen()
        area = screen.availableGeometry()
        self.dialog.resize(min(self.dialog.width(), area.width() - 30), min(self.dialog.height(), area.height() - 55))
        if not area.contains(self.dialog.frameGeometry()):
            self.dialog.move(area.x() + max(0, (area.width() - self.dialog.width()) // 2),
                             area.y() + max(0, (area.height() - self.dialog.height()) // 2))
        if tab is not None:
            self.dialog.tabs.setCurrentIndex(tab)
        # show() preserves Qt's minimized window state: a successful button
        # click used to leave the settings window invisible in the taskbar.
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()
        reveal_settings(int(self.dialog.winId()))
        log.info("Settings shown (visible=%s, minimized=%s)", self.dialog.isVisible(), self.dialog.isMinimized())

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_settings()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_visibility()

    def show_notice(self, message, tray=False):
        self.overlay.notify(message)
        if self.dialog.isVisible():
            self.dialog.message.setText(message)
        if tray:
            self.tray.showMessage("浮光歌词", message, QSystemTrayIcon.MessageIcon.Information, 4500)

    def on_snapshot(self, snapshot):
        if self._quitting:
            return
        self.dialog.update_sources(snapshot.get("sources", []))
        if hasattr(self.dialog,'update_connection'):
            self.dialog.update_connection(snapshot)
        if snapshot.get("available"):
            self._missing_at = 0
            self._manual = False
            self.overlay.snapshot = snapshot
            # Duration can fluctuate slightly; stable identity follows title/artist/source.
            key = identity(snapshot["title"], snapshot.get("artist", "") + "|" + snapshot.get("source", ""))
            if key != self._key:
                self._cancel_lookup()
                self._song_epoch += 1
                self._lookup_attempt = 0
                self._online_retry_at = 0
                self._local_retry_at = 0
                self._key = key
                self.overlay.set_lyrics(Lyrics())
                self.lookup(key)
            if ((self.overlay.lyrics.source != "酷狗本地 KRC" or player_kind(snapshot.get("source", "")) == "qqmusic")
                  and self.overlay.lyrics.source != "本地导入"
                  and not self._local_retry_active and time.monotonic() >= self._local_retry_at):
                self._retry_local_lyrics(key, snapshot)
            # Local probing and online retry are independent. Neither may
            # suppress the other, including KuGou and native-cache success.
            if self._lookup_pending and time.monotonic() - self._lookup_started_at > 18:
                self._cancel_lookup()
                self._request += 1
                self._online_retry_at = time.monotonic() + 2
                self.overlay.status = "正在等待歌词缓存 · 稍后自动重试…"
            if (not self.overlay.lyrics.lines and not self.overlay.lyrics.instrumental
                  and self.overlay.lyrics.source != '本地导入'
                  and not self._lookup_pending and time.monotonic() >= self._online_retry_at):
                self.lookup(key)
        elif snapshot.get('connected') and not self._manual:
            self._missing_at = 0
            if self._key:
                self._cancel_lookup()
                self._song_epoch = getattr(self, '_song_epoch', 0) + 1
                self._key = ""
                self._request += 1
                self.overlay.set_lyrics(Lyrics())
            self.overlay.snapshot = snapshot
            name = player_name(snapshot.get('source', ''))
            self.overlay.status = ('系统媒体键 · 跟随 Windows 当前媒体对象，无歌词时间轴' if snapshot.get('media_keys') else
                                   f"已连接{name} · 点击播放" if snapshot.get('can_toggle') else f"已连接{name} · 等待播放器开放控制")
        elif not self._manual:
            if not self._missing_at:
                self._missing_at = time.monotonic()
                self.overlay.snapshot.update(position=self.overlay.position_seconds(), playing=False, at=time.monotonic())
            if time.monotonic() - self._missing_at > 3 or not self._key:
                if self._key:
                    self._cancel_lookup()
                    self._song_epoch += 1
                    self._key = ""
                    self._request += 1
                    self.overlay.set_lyrics(Lyrics())
                self.overlay.snapshot = snapshot
                self.overlay.status = "检测到系统声音，等待播放器歌曲信息" if snapshot.get("audible") else "等待音乐响起"

    def _cancel_lookup(self):
        cancel = getattr(self, '_lookup_cancel', None)
        if cancel is not None:
            cancel.set()
        worker = getattr(self, '_lookup_worker', None)
        if worker is not None and self.lyric_pool.tryTake(worker):
            worker._emit('finished')
        self._lookup_worker = None
        self._lookup_pending = False

    def lookup(self, key, force=False):
        self._cancel_lookup()
        self._request += 1
        self._lookup_pending = True
        self._lookup_started_at = time.monotonic()
        self._lookup_attempt += 1
        cancel = self._lookup_cancel = threading.Event()
        request = self._request
        snapshot = self.overlay.snapshot
        self.overlay.status = "正在寻找这首歌的歌词…"
        if force:
            try:
                (self.provider.directory / f"{key}.json").unlink(missing_ok=True)
            except OSError:
                pass
        worker = Worker(self.provider.automatic_bounded, snapshot.get("title", ""), snapshot.get("artist", ""),
                        snapshot.get("recording_duration") or snapshot.get("duration", 0), key,
                        "kugou" in snapshot.get("source", "").lower(), snapshot.get("source", ""), cancel)
        # Cancellation may run after run() returned but before queued signals
        # reach the UI. Keep the QRunnable alive until Python releases it so
        # tryTake cannot dereference an auto-deleted native object.
        worker.setAutoDelete(False)
        self._lookup_worker = worker
        worker.signals.done.connect(lambda lyrics: self._lookup_done(request, key, lyrics))
        worker.signals.failed.connect(lambda message: self._lookup_failed(request, key, message))
        self.lyric_pool.start(worker)

    def _lookup_done(self, request, key, lyrics):
        if not self._quitting and request == self._request and key == self._key:
            self._lookup_worker = None
            self._lookup_pending = False
            self._online_retry_at = time.monotonic() + self._retry_delay()
            self.overlay.set_lyrics(lyrics)
            self.dialog.subtitle.setText(f"当前歌词来源：{lyrics.source or '本地'}")

    def _retry_delay(self):
        return (2, 4, 8, 15)[min(3, max(0, self._lookup_attempt - 1))]

    def _lookup_failed(self, request, key, message):
        if not self._quitting and request == self._request and key == self._key:
            self._lookup_worker = None
            self._lookup_pending = False
            self._online_retry_at = time.monotonic() + self._retry_delay()
            log.info('Lyric lookup will retry for %s: %s', self.overlay.snapshot.get('title'), message)
            self.overlay.status = "暂未取得歌词 · 正在等待缓存并自动重试…"
            self.overlay.update()

    def _retry_local_lyrics(self, key, snapshot):
        """Native files and player metadata can arrive after a track notification."""
        self._local_retry_at = time.monotonic() + (.5 if not self.overlay.lyrics.lines else 2)
        self._local_retry_active = True
        epoch = self._song_epoch
        token = self._local_job = object()
        worker = Worker(self.provider.local_available, snapshot.get("title", ""), snapshot.get("artist", ""),
                        key, snapshot.get("source", ""))
        def complete(lyrics):
            if self._quitting or epoch != self._song_epoch or key != self._key or not lyrics:
                return
            if not (lyrics.lines or lyrics.instrumental or lyrics.plain):
                return
            current = self.overlay.lyrics
            if current.source == '本地导入' or (current.source == lyrics.source and current.revision == lyrics.revision):
                return
            if current.lines and lyrics.source not in ('酷狗本地 KRC', 'QQ本地 QRC'):
                return
            self._cancel_lookup()
            self._request += 1  # Ignore a slower network failure for this song.
            if self.overlay.lyrics.source == lyrics.source:
                self.overlay.lyrics = lyrics
                self.overlay.update()
            else:
                self.overlay.set_lyrics(lyrics)
            self.dialog.subtitle.setText(f"当前歌词来源：{lyrics.source}")
            try:
                self.provider.save(key, lyrics)
            except OSError:
                log.exception("Could not cache local lyrics")
        worker.signals.done.connect(complete)
        def finished():
            if self._local_job is token:
                self._local_job = None
                self._local_retry_active = False
        worker.signals.finished.connect(finished)
        self.local_pool.start(worker)

    def select_lyrics(self, lyrics):
        self._cancel_lookup()
        self._song_epoch += 1
        self._request += 1
        if not self.overlay.snapshot.get("available") and not self._manual:
            self._manual = True
            duration = lyrics.lines[-1].time + 10 if lyrics.lines else 300
            self.overlay.snapshot = dict(available=False, title=lyrics.title or "本地歌词", artist=lyrics.artist,
                playing=True, position=0, at=time.monotonic(), duration=duration,
                can_toggle=True, can_seek=True, rate=1, source="手动计时")
        self.overlay.set_lyrics(lyrics)
        if self._key and not self._manual:
            try:
                self.provider.save(self._key, lyrics)
            except OSError:
                log.exception("Could not cache user lyrics")
        self.dialog.subtitle.setText(f"当前歌词来源：{lyrics.source or '本地'}" + (" · 手动计时" if self._manual else ""))
        self.show_notice("已加载歌词。" + ("手动计时已开始，请与歌曲开头对齐。" if self._manual else ""))

    def import_lyrics(self, filename):
        try:
            path = Path(filename)
            if path.stat().st_size > 4 * 1024 * 1024:
                raise ValueError("歌词文件过大，请选择 4 MB 以内的文本文件。")
            raw = path.read_bytes()
            text = None
            for encoding in ("utf-8-sig", "utf-16", "gb18030"):
                try:
                    text = raw.decode(encoding)
                    break
                except UnicodeError:
                    pass
            if text is None or not text.strip():
                raise ValueError("无法读取歌词，请使用 UTF-8 或 GBK 编码的 LRC / TXT 文件。")
            lines = parse_lrc(text)
            self.select_lyrics(Lyrics(self.overlay.snapshot.get("title") or path.stem,
                self.overlay.snapshot.get("artist", ""), lines, text if not lines else "", "本地导入"))
        except (OSError, ValueError) as exc:
            self.show_notice(str(exc), tray=not self.dialog.isVisible())

    def update_rtss(self):
        settings = self.overlay.settings
        if not settings.rtss:
            if self.rtss.pointer:
                self.rtss.close()
            return
        now = time.monotonic()
        if not self.rtss.pointer and now < self._rtss_retry_at:
            return
        lyrics = self.overlay.lyrics
        content = ""
        if self._visible and lyrics.lines:
            index = lyrics.index_at(self.overlay.lyric_seconds() + settings.offset)
            count = settings.rtss_lines
            first = max(0, index - count // 2)
            content = "\n".join(("▶ " if i == index else "  ") + line.text +
                      ("\n  " + line.translation if settings.translation and line.translation else "")
                      for i, line in enumerate(lyrics.lines[first:first + count], first))
        success = self.rtss.write(content)
        self.dialog.rtss_status.setText(self.rtss.status)
        if not success:
            self._rtss_retry_at = now + 5

    def load_demo(self):
        lines = ["风经过城市的路口", "把晚霞轻轻留在身后", "让音乐陪着我向前走", "这一刻自由不需要理由", "沿着心跳穿过漫长黑夜", "总有星光落在你左右", "把故事唱给明天听", "让每段旅程都有回声"]
        self._manual = True
        self.overlay.snapshot = dict(title="沿途的光（界面演示）", artist="浮光歌词", available=False,
            playing=False, position=35, at=time.monotonic(), duration=180, can_toggle=True, can_seek=True, rate=1,
            can_next=False, can_previous=False, can_repeat=False, repeat=0)
        self.overlay.set_lyrics(Lyrics("沿途的光", "浮光歌词", [LyricLine(i * 10, line) for i, line in enumerate(lines)], source="内置界面演示"))

    def quit(self):
        self.cleanup()
        self.application.exit(0)

    def cleanup(self):
        if self._quitting:
            return
        self._quitting = True
        self._cancel_lookup()
        log.info("Closing desktop application")
        self.cancel_preview()
        self.game_timer.stop()
        self.update_timer.stop()
        self.gc_timer.stop()
        self.rtss.close()
        self.hotkey.close()
        self.save_geometry()
        self.tray.hide()
        self.overlay.hide()
        self.monitor.stop()
        self.monitor.wait(7500)
        self.pool.clear()
        self.pool.waitForDone(1500)
        self.lyric_pool.waitForDone(5500)
        self.local_pool.waitForDone(1500)
        if self.server:
            self.server.close()


def main():
    global _fault_stream
    gc.disable()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _fault_stream = (DATA_DIR / "crash.log").open("a", encoding="utf-8")
    faulthandler.enable(file=_fault_stream, all_threads=True)
    handler = RotatingFileHandler(DATA_DIR / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(handlers=[handler], level=logging.DEBUG if "--diagnostics" in sys.argv else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    def log_ui_exception(exc_type, exc_value, traceback):
        log.error("Unhandled UI callback error", exc_info=(exc_type, exc_value, traceback))
    sys.excepthook = log_ui_exception
    log.info("Starting desktop application")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    load_fonts()
    app.setApplicationName("浮光歌词")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icon("app", size=64))
    if '--connection-report' in sys.argv:
        from .connection_probe import run_probe
        return run_probe(app,sys.argv[1:])
    demo = "--demo" in sys.argv
    server = None
    if not demo and "--smoke-test" not in sys.argv:
        socket = QLocalSocket()
        socket.connectToServer("FloatingLyrics.Desktop.v1")
        if socket.waitForConnected(350):
            socket.disconnectFromServer()
            return 0
        server = QLocalServer()
        QLocalServer.removeServer("FloatingLyrics.Desktop.v1")
        if not server.listen("FloatingLyrics.Desktop.v1"):
            QMessageBox.critical(None, "浮光歌词", "无法启动本地单实例服务，请重试。")
            return 1
    controller = Controller(app, server, demo=demo)
    if '--source' in sys.argv:
        index=sys.argv.index('--source')
        if index+1<len(sys.argv):
            controller.monitor.command('source',sys.argv[index+1])
    if "--settings" in sys.argv:
        QTimer.singleShot(100, controller.open_settings)
    if "--smoke-test" in sys.argv:
        def finish_smoke():
            if "--diagnostics" in sys.argv:
                report = dict(controller.overlay.snapshot)
                report.update(lyric_source=controller.overlay.lyrics.source, lyric_lines=len(controller.overlay.lyrics.lines), lyric_status=controller.overlay.status,
                              translated_lines=sum(bool(line.translation) for line in controller.overlay.lyrics.lines),
                              word_timed_lines=sum(bool(line.words) for line in controller.overlay.lyrics.lines),
                              translation_enabled=controller.settings.translation, auto_sync_enabled=controller.settings.auto_sync)
                (DATA_DIR / "diagnostics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
            app.exit(0)
        QTimer.singleShot(9000 if "--diagnostics" in sys.argv else 4500, finish_smoke)
    return app.exec()
