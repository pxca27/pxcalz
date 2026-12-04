"""Portable connection/diagnosis UI shared by all supported players."""
from pathlib import Path
import json
import platform
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
                              QTextBrowser,QFileDialog,QComboBox)

from .core import DATA_DIR
from .build_info import VERSION
from .players import PLAYER_NAMES,PLAYER_SOURCES
from .connections import running_client,client_details,launch_client,restore_main_window
from .lyrics import Worker
from .media_keys import MEDIA_KEY_SOURCE


class ConnectionPanel(QWidget):
    reconnect_requested=Signal(str)
    source_requested=Signal(str)

    def __init__(self,pool,repair_netease,parent=None):
        super().__init__(parent)
        self.pool=pool;self.repair_netease=repair_netease;self.snapshot={};self.rows=[]
        layout=QVBoxLayout(self);layout.setContentsMargins(16,16,16,16)
        title=QLabel('播放器连接与自动诊断')
        title.setStyleSheet('font-size:17px;font-weight:600;color:#167E6D;')
        layout.addWidget(title)
        description=QLabel('自动发现运行中的播放器并检测进度、控制能力。修复按本机进程定位，无需固定安装路径。')
        description.setWordWrap(True);layout.addWidget(description)
        self.summary=QLabel('正在检测…');self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.player=QComboBox()
        for kind,name in PLAYER_NAMES.items():self.player.addItem(name,kind)
        layout.addWidget(self.player)
        row=QHBoxLayout()
        for label,fn in (('连接',self.connect_player),('重新诊断',self.inspect),('修复连接',self.repair)):
            button=QPushButton(label);button.clicked.connect(fn);row.addWidget(button)
        layout.addLayout(row)
        self.report=QTextBrowser();self.report.setOpenExternalLinks(False)
        self.report.setStyleSheet('QTextBrowser {background:#F8FAFC;border:1px solid #DDE5EE;border-radius:8px;padding:8px;}')
        layout.addWidget(self.report,1)
        row=QHBoxLayout()
        export=QPushButton('导出诊断报告');export.clicked.connect(self.export);row.addWidget(export)
        generic=QPushButton('通用：系统媒体键');generic.clicked.connect(lambda:self.source_requested.emit(MEDIA_KEY_SOURCE));row.addWidget(generic)
        layout.addLayout(row)
        self.feedback=QLabel('系统媒体键由 Windows 决定控制对象；只提供播放/暂停、上一曲、下一曲，不能提供歌词时间轴。')
        self.feedback.setWordWrap(True);layout.addWidget(self.feedback)
        self._diagnostic_key=None

    def set_snapshot(self,snapshot):
        self.snapshot=snapshot
        rows=snapshot.get('connection_diagnostics',[])
        self.rows=rows
        key=json.dumps(rows,ensure_ascii=False,sort_keys=True)
        if key!=self._diagnostic_key:
            self._diagnostic_key=key
            self.summary.setText('\n'.join(row['name']+'：'+row['message'] for row in rows) or '等待自动检测结果…')
            self.render()

    def render(self):
        lines=['浮光歌词 '+VERSION,'系统：'+platform.platform()]
        for row in self.rows:
            controls=row.get('controls',{})
            names=dict(toggle='播放/暂停',previous='上一曲',next='下一曲',seek='进度拖动',repeat='循环',volume='音量')
            lines.extend(['',row['name']+' '+(row.get('version') or '版本未取得'),row['message'],
                '系统媒体会话：'+('有' if row.get('system_session') else '无'),
                '原生控件连接：'+('已连接' if row.get('native_connected') else '未连接'),
                '实时进度：'+('可用' if row.get('timeline_valid') else '不可用'),
                '控制：'+' / '.join(name+(' ✓' if controls.get(action) else ' ×') for action,name in names.items())])
        lines+=['','若歌词有内容但进度不可用，属于播放器连接问题；不会伪造计时继续滚动。',
                '不同版本可能更改控件。网易云可使用兼容启动；权限不一致时请将两个程序都以普通权限运行。']
        self.report.setPlainText('\n'.join(lines))

    def connect_player(self):
        kind=self.player.currentData()
        if running_client(kind):
            self.reconnect_requested.emit(PLAYER_SOURCES[kind]);self.feedback.setText('正在重新检测并连接'+PLAYER_NAMES[kind])
        else:
            self.launch(kind)

    def launch(self,kind):
        path=DATA_DIR/'player-connections.json'
        try:stored=json.loads(path.read_text('utf-8'))
        except (OSError,ValueError):stored={}
        if not isinstance(stored,dict):stored={}
        executable=stored.get(kind,'')
        if not executable or not Path(executable).is_file():
            executable,_=QFileDialog.getOpenFileName(self,'选择'+PLAYER_NAMES[kind]+'程序','','Windows 程序 (*.exe)')
        if not executable:return
        try:
            message=launch_client(kind,executable)
            stored[kind]=executable;DATA_DIR.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(stored,ensure_ascii=False),'utf-8')
            self.feedback.setText(message);self.reconnect_requested.emit(PLAYER_SOURCES[kind])
        except (OSError,ValueError) as exc:self.feedback.setText(str(exc))

    def inspect(self):
        self.feedback.setText('正在重新检测播放器进程、版本和权限…')
        def collect():return {kind:client_details(kind) for kind in PLAYER_NAMES}
        worker=Worker(collect)
        def done(details):
            self.report.setPlainText(self.report.toPlainText()+'\n\n本机进程复核：\n'+json.dumps(details,ensure_ascii=False,indent=2))
            self.feedback.setText('诊断已刷新，可导出报告。自动检测会继续更新连接状态。')
        worker.signals.done.connect(done);worker.signals.failed.connect(self.feedback.setText);self.pool.start(worker)

    def repair(self):
        kind=self.player.currentData()
        if kind=='netease':
            self.repair_netease();return
        if not running_client(kind):self.launch(kind);return
        restored=restore_main_window(kind)
        self.reconnect_requested.emit(PLAYER_SOURCES[kind])
        self.feedback.setText(('已恢复播放器主窗口，' if restored else '')+'正在重建原生连接；若仍不可用，请导出诊断报告检查版本和权限。')

    def export(self):
        filename,_=QFileDialog.getSaveFileName(self,'导出播放器诊断报告','浮光歌词-连接诊断.json','JSON (*.json)')
        if not filename:return
        report=dict(version=VERSION,time=datetime.now().astimezone().isoformat(),system=platform.platform(),
                    connections=self.rows,selected_source=self.snapshot.get('source',''),
                    timeline_valid=self.snapshot.get('timeline_valid',False),
                    lyric_alignment=self.snapshot.get('lyric_alignment',''))
        try:
            Path(filename).write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
            self.feedback.setText('诊断报告已导出。报告不包含账号、完整安装路径和歌词缓存。')
        except OSError as exc:self.feedback.setText('导出失败：'+str(exc))
