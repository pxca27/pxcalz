"""Run the full controller across a real next track and natural end transition."""
import argparse
import gc
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from app.core import Settings
from app.main import Controller


def main():
    gc.disable()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',default='kugou')
    args=parser.parse_args()
    app=QApplication([]);app.setStyle('Fusion');app.setQuitOnLastWindowClosed(False)
    rows=[];original=None;switches=0
    with tempfile.TemporaryDirectory() as folder:
        directory=Path(folder)
        Settings(shortcut='Ctrl+Alt+Shift+F10').save(directory/'settings.json')
        with patch('app.main.DATA_DIR',directory),patch('app.core.DATA_DIR',directory), \
             patch('app.dialog.DATA_DIR',directory),patch('app.lyrics.DATA_DIR',directory):
            controller=Controller(app,demo=True)
            controller.overlay.hide();controller.tray.hide()
            controller.monitor.preferred=args.source
            controller.monitor.start()
            def pump(seconds=.03):
                end=time.monotonic()+seconds
                while time.monotonic()<end:
                    app.processEvents();time.sleep(.005)
            def until(predicate,timeout=20):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    pump()
                    state=controller.overlay.snapshot
                    if predicate(state):return dict(state)
                raise AssertionError((controller.overlay.snapshot,controller.overlay.status))
            try:
                original=until(lambda s:s.get('source')==args.source and s.get('timeline_valid') and s.get('can_seek'))
                assert original.get('repeat_label')=='列表循环',original
                print('ORIGINAL',json.dumps(original,ensure_ascii=True),flush=True)
                if not original.get('playing'):
                    controller.monitor.command('toggle');until(lambda s:s.get('playing'))
                for mode in ('next','natural-end'):
                    before=dict(controller.overlay.snapshot)
                    if mode=='next':
                        controller.monitor.command('next')
                    else:
                        controller.monitor.command('seek',max(0,before['duration']-2))
                    trigger=time.monotonic()
                    state=until(lambda s:s.get('title') and s.get('title')!=before['title'] and s.get('available'))
                    switches+=1
                    identified=time.monotonic()
                    until(lambda s:bool(controller.overlay.lyrics.lines or controller.overlay.lyrics.instrumental),20)
                    row=dict(mode=mode,title=state['title'],metadata_seconds=identified-trigger,
                             lyric_seconds=time.monotonic()-identified,source=controller.overlay.lyrics.source,
                             lines=len(controller.overlay.lyrics.lines),pending=controller._lookup_pending)
                    assert not controller._lookup_pending,row
                    pump(3)
                    assert controller.overlay.snapshot['title']==state['title']
                    assert controller.overlay.lyrics.lines or controller.overlay.lyrics.instrumental
                    rows.append(row)
                    print('RECOVERY',json.dumps(row,ensure_ascii=True),flush=True)
            finally:
                if original:
                    for _ in range(switches):
                        before=controller.overlay.snapshot.get('title')
                        controller.monitor.command('previous')
                        until(lambda s:s.get('title')!=before)
                    until(lambda s:s.get('title')==original['title'])
                    controller.monitor.command('seek',original['position'])
                    until(lambda s:abs(s.get('position',0)-original['position'])<2)
                    if controller.overlay.snapshot.get('playing')!=original.get('playing'):
                        controller.monitor.command('toggle');until(lambda s:s.get('playing')==original.get('playing'))
                controller.cleanup();controller.dialog.hide()
    path=Path('build/lyric-switch-recovery.json')
    path.write_text(json.dumps(dict(source=args.source,rows=rows,restored=True),ensure_ascii=False,indent=2),'utf-8')
    print('Full controller recovery passed; original track, position and play state restored.',flush=True)


if __name__=='__main__':
    main()
