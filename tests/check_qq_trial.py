"""Observe the current real QQ excerpt clock, lyrics, seeking and metadata."""
import gc
import json
from pathlib import Path
import time
import asyncio

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from app.core import Settings
from app.media import MediaMonitor
from app.overlay import Overlay
from app.qqlyrics import local_qq_lyrics


def main():
    gc.disable()
    app=QApplication([])
    async def pause_qq():
        import winrt.windows.foundation
        import winrt.windows.foundation.collections
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
        manager=await M.request_async()
        session=next(s for s in manager.get_sessions() if s.source_app_user_model_id=='Tencent.QQMusic')
        await session.try_pause_async()
    asyncio.run(pause_qq())
    monitor=MediaMonitor();monitor.preferred='Tencent.QQMusic'
    overlay=Overlay(Settings(perspective=0,angle=0))
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.show();overlay.timer.stop()
    states=[]
    monitor.snapshot.connect(lambda s:(states.append(s),setattr(overlay,'snapshot',s)))
    overlay.seek_requested.connect(lambda v:monitor.command('seek',v))
    def pump(seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            app.processEvents();time.sleep(.005)
    def until(predicate,seconds=18):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            pump(.05)
            if states and predicate(states[-1]): return dict(states[-1])
        raise AssertionError(states[-1] if states else 'no state')
    original=None
    monitor.start()
    try:
        original=until(lambda s:s.get('can_seek') and s.get('lyric_alignment')=='QQ 片段元数据')
        print('INITIAL',json.dumps(original,ensure_ascii=True),flush=True)
        lyrics=local_qq_lyrics(original['title'],original.get('artist',''))
        assert lyrics and lyrics.lines
        overlay.set_lyrics(lyrics)
        assert original.get('trial'),original
        rows=[]
        for playing,fraction in ((False,.27),(True,.52)):
            if states[-1].get('playing')!=playing:
                monitor.command('toggle');until(lambda s:s.get('playing')==playing)
            pump(.5)
            state=states[-1];target=state['duration']*fraction
            overlay.hovered=True;overlay.grab()
            rect=overlay._control_rects['seek']
            point=rect.center();point.setX(rect.left()+rect.width()*fraction)
            QTest.mouseClick(overlay,Qt.MouseButton.LeftButton,pos=point.toPoint())
            start=time.monotonic();samples=[]
            while time.monotonic()-start<5:
                pump(.2)
                overlay.tick()
                current=states[-1]
                position=overlay.position_seconds();lyric=overlay.lyric_seconds()
                elapsed=time.monotonic()-start
                samples.append(dict(elapsed=elapsed,position=position,lyric=lyric,
                    origin=current.get('lyric_offset'),duration=current.get('duration'),
                    index=overlay._index,expected_index=lyrics.index_at(lyric),
                    title=current.get('title'),playing=current.get('playing')))
            stable=[s for s in samples if s['elapsed']>=3]
            assert all(s['title']==original['title'] and s['playing']==playing for s in stable)
            assert all(abs(s['lyric']-s['position']-original['lyric_offset'])<.01 for s in stable)
            assert all(s['index']==s['expected_index'] for s in stable)
            error=max(abs(s['position']-target-(s['elapsed'] if playing else 0)) for s in stable)
            print('SEEK',playing,target,error,json.dumps(stable,ensure_ascii=True),flush=True)
            assert error<2,error
            rows.append(dict(playing=playing,target=target,max_progress_error=error,samples=samples))
        output=Path('build/qq-trial-clock.json')
        output.write_text(json.dumps(dict(initial=original,rows=rows,scope='Native recording timestamps and metadata; no acoustic alignment measurement'),ensure_ascii=False,indent=2),'utf-8')
        print('QQ real trial clock passed',original['title'],'origin',original['lyric_offset'],[r['max_progress_error'] for r in rows],flush=True)
    finally:
        if original:
            monitor.command('seek',original['position']);pump(1)
            if states and states[-1].get('playing')!=original.get('playing'):
                monitor.command('toggle');pump(.5)
        monitor.stop();assert monitor.wait(7500)
        overlay.close()


if __name__=='__main__':
    main()
