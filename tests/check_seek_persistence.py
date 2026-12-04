"""Observe real decoder timelines well after an overlay seek is first accepted."""
import argparse
import json
from pathlib import Path
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core import Settings
from app.media import MediaMonitor
from app.overlay import Overlay
from app.players import player_kind


def verify(app, source, observe, playing_only=False):
    monitor = MediaMonitor()
    monitor.preferred = source
    overlay = Overlay(Settings(perspective=0))
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.allow_raise = lambda: False
    overlay.timer.stop()
    overlay.show()
    states, notices, rows = [], [], []
    monitor.snapshot.connect(lambda state: (states.append(state), setattr(overlay, 'snapshot', state)))
    monitor.notice.connect(notices.append)
    overlay.seek_requested.connect(lambda value: monitor.command('seek', value))

    def pump(seconds=.03):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.005)

    def until(predicate, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pump()
            if states and predicate(states[-1]):
                return dict(states[-1])
        raise AssertionError((states[-1] if states else None, notices))

    def mode(playing):
        if states[-1].get('playing') != playing:
            monitor.command('toggle')
            until(lambda state: state.get('playing') == playing)
        pump(2 if playing else .6)

    original = None
    monitor.start()
    try:
        original = until(lambda state: state.get('source') == source and state.get('can_seek') and state.get('timeline_valid'))
        print('SOURCE', source, json.dumps(original, ensure_ascii=True), flush=True)
        for playing, fraction in (((True,.15),(True,.52)) if playing_only else ((False,.27),(True,.52))):
            mode(playing)
            current = dict(states[-1])
            target = min(current['duration'] - observe - 4, current['duration'] * fraction)
            target = max(2, target)
            if abs(target-current['position']) < 6:
                target = min(current['duration']-observe-4,current['duration']*(.15 if fraction>.4 else .52))
            assert abs(target-current['position']) >= 4, 'Seek must move far enough to detect ignored input'
            overlay.hovered = True
            overlay.grab()
            rect = overlay._control_rects['seek']
            point = QPointF(rect.left() + rect.width() * target / current['duration'], rect.center().y())
            QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=overlay._transform().map(rect.center()).toPoint())
            QTest.mouseMove(overlay, overlay._transform().map(point).toPoint())
            QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=overlay._transform().map(point).toPoint())
            started = time.monotonic()
            samples = []
            while time.monotonic() - started < observe:
                pump(.15)
                state = dict(states[-1])
                bridge = monitor._kugou if player_kind(source) == 'kugou' else monitor._bridges.get(player_kind(source))
                native = dict(bridge.snapshot or {}) if bridge else {}
                samples.append(dict(elapsed=round(time.monotonic()-started,3),
                                    position=state.get('position'), rendered=overlay.position_seconds(),
                                    playing=state.get('playing'), title=state.get('title'),
                                    duration=state.get('duration'), native_position=native.get('position'),
                                    native_at=native.get('at')))
            stable = [sample for sample in samples if sample['elapsed'] >= 3]
            errors = [abs(sample['position'] - (target + (sample['elapsed'] if playing else 0))) if sample['position'] is not None else float('inf') for sample in stable]
            arrived=next((sample for sample in samples if sample['elapsed']<=5 and
                sample['position'] is not None and abs(sample['position']-target)<2 and abs(sample['position']-(current['position']+(sample['elapsed'] if playing else 0)))>3),None)
            sustained=[sample for sample in samples if arrived and sample['elapsed']>=arrived['elapsed']]
            drift=[abs(sample['position']-(arrived['position']+(sample['elapsed']-arrived['elapsed'] if playing else 0))) if sample['position'] is not None else float('inf') for sample in sustained]
            passed=bool(arrived and sustained and sustained[-1]['elapsed']-arrived['elapsed']>=6) and max(drift,default=99)<1.5 and all(sample['playing']==playing and sample['title']==current['title'] for sample in sustained)
            row = dict(source=source, title=current['title'], playing=playing, target=target,
                       observe_seconds=observe, passed=passed, max_persistent_error=max(errors,default=None),
                       seek_response_seconds=arrived['elapsed'] if arrived else None,
                       max_playback_drift=max(drift,default=None),
                       samples=samples, notices=list(notices))
            rows.append(row)
            print('PERSISTENCE',source,'playing',playing,'target',round(target,3),'passed',passed,'response',row['seek_response_seconds'],'drift',row['max_playback_drift'],flush=True)
    finally:
        if original and states:
            print('RESTORING',source,'original playback position and state',flush=True)
            mode(bool(playing_only))
            monitor.command('seek', original['position'])
            restore_ok = True
            try:
                until(lambda state: abs(state.get('position',0)-original['position']) < 2, 5)
            except AssertionError as exc:
                restore_ok = False
                print('RESTORE FAILED',str(exc),flush=True)
            finally:
                mode(original.get('playing',False))
            for row in rows:
                row['restore_ok'] = restore_ok
        overlay.hide()
        monitor.stop()
        assert monitor.wait(7500)
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',choices=('all','qqmusic','kugou','netease'),default='all')
    parser.add_argument('--observe',type=float,default=10)
    parser.add_argument('--playing-only',action='store_true')
    parser.add_argument('--window-mode',choices=('keep','normal','minimized','tray'),default='keep')
    parser.add_argument('--output',type=Path,default=Path('build/seek-persistence.json'))
    args=parser.parse_args()
    app=QApplication([])
    all_rows=[]
    args.output.parent.mkdir(parents=True,exist_ok=True)
    for kind,source in (('qqmusic','Tencent.QQMusic'),('kugou','kugou'),('netease','cloudmusic.exe')):
        if args.source in ('all',kind):
            import win32gui
            import win32con
            windows=[]
            classname={'qqmusic':'TXGuiFoundation','netease':'OrpheusBrowserHost','kugou':'kugou_ui'}[kind]
            def collect(hwnd, _):
                if win32gui.GetClassName(hwnd)==classname and (kind!='qqmusic' or ' - ' in win32gui.GetWindowText(hwnd)):
                    windows.append(hwnd)
            win32gui.EnumWindows(collect,None)
            window=max(windows,key=lambda h:(win32gui.GetWindowRect(h)[2]-win32gui.GetWindowRect(h)[0])*(win32gui.GetWindowRect(h)[3]-win32gui.GetWindowRect(h)[1])) if windows else None
            placement=win32gui.GetWindowPlacement(window) if window else None
            visible=win32gui.IsWindowVisible(window) if window else None
            if window and args.window_mode!='keep':
                if args.window_mode=='tray':
                    win32gui.PostMessage(window,win32con.WM_CLOSE,0,0)
                    deadline=time.monotonic()+4
                    while win32gui.IsWindowVisible(window) and time.monotonic()<deadline:
                        app.processEvents();time.sleep(.02)
                    if win32gui.IsWindowVisible(window):
                        raise AssertionError('WM_CLOSE did not hide the player to tray; this is not a valid tray test')
                else:
                    win32gui.ShowWindow(window,win32con.SW_MINIMIZE if args.window_mode=='minimized' else win32con.SW_SHOWNOACTIVATE)
            try:
                rows=verify(app,source,args.observe,args.playing_only)
                for row in rows:row['window_mode']=args.window_mode
                all_rows.extend(rows)
            except Exception as exc:
                all_rows.append(dict(source=source,passed=False,error=str(exc)))
                print('FAILED',source,str(exc),flush=True)
            finally:
                if window and args.window_mode!='keep' and win32gui.IsWindow(window):
                    win32gui.SetWindowPlacement(window,placement)
                    if not visible:win32gui.ShowWindow(window,win32con.SW_HIDE)
            args.output.write_text(json.dumps(all_rows,ensure_ascii=False,indent=2),'utf-8')
    passed=sum(row['passed'] and row.get('restore_ok', True) for row in all_rows)
    print('TOTAL',len(all_rows),'PASSED',passed,flush=True)
    raise SystemExit(0 if all_rows and passed==len(all_rows) else 1)


if __name__=='__main__':
    main()
