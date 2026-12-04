"""Bounded diagnostics using the same monitor and lyric lookup as the desktop UI."""
from pathlib import Path
from dataclasses import asdict
import argparse
import json
import threading
import time

from PySide6.QtCore import QThreadPool,QTimer
from .build_info import VERSION
from .core import DATA_DIR,identity
from .lyrics import LyricProvider,Worker
from .media import MediaMonitor


def run_probe(application,arguments):
    parser=argparse.ArgumentParser()
    parser.add_argument('--connection-report',type=Path,required=True)
    parser.add_argument('--source',default='')
    args=parser.parse_args(arguments)
    monitor=MediaMonitor();monitor.preferred=args.source
    provider=LyricProvider();pool=QThreadPool();pool.setMaxThreadCount(2)
    state={};lyrics=None;error='';started=time.monotonic();cancel=threading.Event();key='';pending=False
    def receive(snapshot):
        nonlocal state,key,pending,cancel,lyrics,error
        state=dict(snapshot)
        if not snapshot.get('available'):
            return
        newkey=identity(snapshot.get('title',''),snapshot.get('artist','')+'|'+snapshot.get('source',''))
        if newkey==key:
            return
        cancel.set();cancel=threading.Event();key=newkey;pending=True;lyrics=None;error=''
        worker=Worker(provider.automatic_bounded,snapshot.get('title',''),snapshot.get('artist',''),
                      snapshot.get('recording_duration') or snapshot.get('duration',0),key,
                      snapshot.get('player')=='kugou',snapshot.get('source',''),cancel,10)
        request=newkey
        def done(result):
            nonlocal pending,lyrics
            if key==request:pending=False;lyrics=result
        def failed(message):
            nonlocal pending,error
            if key==request:pending=False;error=message
        worker.signals.done.connect(done);worker.signals.failed.connect(failed);pool.start(worker)
    def finish():
        cancel.set();monitor.stop();monitor.wait(7500);pool.waitForDone(5500)
        report=dict(version=VERSION,source=state.get('source',''),title=state.get('title',''),
                    artist=state.get('artist',''),position=state.get('position'),duration=state.get('duration'),
                    timeline_valid=state.get('timeline_valid',False),playing=state.get('playing'),
                    connections=state.get('connection_diagnostics',[]),
                    detected_sources=state.get('sources',[]),lyric_source=lyrics.source if lyrics else '',
                    lyric_lines=len(lyrics.lines) if lyrics else 0,lyric_error=error,
                    note='未重启播放器、未发送播放按键；缺少进度时不伪造时间轴。')
        args.connection_report.parent.mkdir(parents=True,exist_ok=True)
        args.connection_report.write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
        if lyrics:
            args.connection_report.with_suffix('.lyrics.json').write_text(json.dumps(lyrics.to_dict(),ensure_ascii=False,indent=2),'utf-8')
        application.exit(0)
    timer=QTimer()
    def check():
        elapsed=time.monotonic()-started
        if elapsed>=22 or (elapsed>=6 and state and not pending):
            timer.stop();finish()
    monitor.snapshot.connect(receive);timer.timeout.connect(check);timer.start(100);monitor.start()
    return application.exec()
