"""Verify quarter-turn spatial controls, stable tracking and joint glyph tilt."""
from dataclasses import replace
from pathlib import Path
import json
import statistics
import time

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QFont, QFontMetricsF
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from app.core import Settings
from app.dialog import SettingsDialog
from app.lyrics import LyricProvider
from app.preview_widget import LyricPreview
from app.overlay import Overlay
from app.text_transform import apply_lyric_spacing
from app.lyric_layout import prepare_blocks, cached_flow


def main():
    app=QApplication([])
    app.setStyle('Fusion')
    settings=Settings(font_size=28,scale=1.1,width=552,height=650,lines=7)
    dialog=SettingsDialog(settings,LyricProvider(),QThreadPool.globalInstance())
    dialog.show()
    app.processEvents()
    # Every displayed number is the actual bounded editor, including values
    # outside the appearance tab. Enter/Tab commit through live preview.
    for spin in dialog._sliders:
        target = spin.minimum() + (spin.maximum()-spin.minimum())*.4
        target = round(target, spin.decimals()) if hasattr(spin,'decimals') else round(target)
        editor = spin.lineEdit()
        QTest.mouseClick(editor, Qt.MouseButton.LeftButton)
        spin.selectAll()
        QTest.keyClicks(editor, str(target))
        QTest.keyClick(editor, Qt.Key.Key_Return)
        assert abs(spin.value()-target)<.0001,(spin,spin.value(),target)
        factor=10**spin.decimals() if hasattr(spin,'decimals') else 1
        assert dialog._sliders[spin].value()==round(target*factor)
        assert dialog.isVisible(), 'Entering a number must not close settings'
    dialog.refresh(settings,{})
    dialog.alignment.setCurrentIndex(dialog.alignment.findData('right'))
    assert dialog.collect_values().alignment=='right'
    assert dialog.preview_canvas.settings.alignment=='right'
    dialog.refresh(replace(settings,alignment='right'),{})
    assert dialog.alignment.currentData()=='right'
    from app.updates import REPO_URL,ASSET_NAME
    dialog.set_update_result(dict(kind='source',title='代码已更新',notes='修复歌词',url=''))
    assert not dialog.download_update_button.isEnabled()
    dialog.set_update_result(dict(kind='release',title='新版',notes='修复试听',
        url=REPO_URL+'/releases/download/v1.2.0/'+ASSET_NAME))
    assert dialog.download_update_button.isEnabled()
    assert dialog.update_notes.toPlainText()=='修复试听'
    dialog.refresh(settings,{})
    for spin,zero in dialog._zero_buttons.items():
        spin.setValue(25)
        other={control:control.value() for control in dialog._zero_buttons if control!=spin}
        zero.click()
        assert spin.value()==0
        assert all(control.value()==value for control,value in other.items())
    for control,field in ((dialog.perspective,'perspective'),(dialog.vertical_perspective,'vertical_perspective'),(dialog.angle,'angle')):
        for value in (-90,-60,0,60,90):
            control.setValue(value)
            assert getattr(dialog.collect_values(),field)==value
    dialog.angle.setValue(18.5)
    dialog.letter_spacing.setValue(3.5)
    for yaw,pitch in ((55,0),(0,-55),(0,55)):
        dialog.set_spatial_view(yaw,pitch)
        values=dialog.collect_values()
        assert (values.perspective,values.vertical_perspective)==(yaw,pitch)
        assert values.angle==18.5 and values.letter_spacing==3.5
        assert dialog.preview_canvas.settings==values
    dialog.refresh(replace(settings,angle=-25.5,perspective=75,vertical_perspective=-90,letter_spacing=4.5),{})
    assert dialog.collect_values().letter_spacing==4.5
    assert dialog.angle.value()==-25.5 and dialog.perspective.value()==75
    dialog.reset_perspective()
    assert dialog.angle.value()==dialog.perspective.value()==dialog.vertical_perspective.value()==0
    assert dialog.letter_spacing.value()==4.5
    dialog.close()
    font=QFont('Microsoft YaHei UI');font.setPixelSize(28)
    apply_lyric_spacing(font,settings)
    base=QFontMetricsF(font).horizontalAdvance('歌词每个字的间距')
    apply_lyric_spacing(font,replace(settings,letter_spacing=3))
    assert QFontMetricsF(font).horizontalAdvance('歌词每个字的间距')>base+20
    preview=LyricPreview(settings);preview.timer.stop();preview.resize(550,520);preview.show()
    output=Path(__file__).resolve().parents[1]/'build/spatial-ui'
    output.mkdir(parents=True,exist_ok=True)
    for name,yaw,pitch,roll in (('wall',65,0,0),('floor',0,-65,0),('ceiling',0,65,0),
                                ('tilt',0,0,20),('wall-tilted',65,0,-18),('floor-tilted',0,-65,-12),
                                ('front',0,0,0),('side-90',90,0,0)):
        preview.set_settings(replace(settings,perspective=yaw,vertical_perspective=pitch,angle=roll))
        app.processEvents()
        image=preview.grab().toImage()
        assert not image.isNull()
        image.save(str(output/(name+'.png')))
    preview.close()
    # Warm static layout, then sweep each real slider while painting the
    # preview. Camera changes must not rewrap the lyrics or rebuild the flow.
    dialog.show()
    dialog.preview_canvas.timer.stop()
    dialog.refresh(settings,{})
    dialog.preview_canvas.grab()
    before=prepare_blocks.cache_info().misses,cached_flow.cache_info().misses
    samples=[]
    for control in (dialog.perspective,dialog.vertical_perspective,dialog.angle):
        for degree in range(-90,91):
            started=time.perf_counter()
            factor=10**control.decimals() if hasattr(control,'decimals') else 1
            dialog._sliders[control].setValue(degree*factor)
            dialog.preview_canvas.grab()
            samples.append((time.perf_counter()-started)*1000)
        control.setValue(0)
    after=prepare_blocks.cache_info().misses,cached_flow.cache_info().misses
    assert after==before,(before,after)
    result=dict(samples=len(samples),mean_ms=statistics.mean(samples),
                p95_ms=sorted(samples)[int(len(samples)*.95)],
                layout_rebuilds=after[0]-before[0],flow_rebuilds=after[1]-before[1])
    (output/'drag-results.json').write_text(json.dumps(result,indent=2),'utf-8')
    print('Slider update + synchronous preview paint:',result)
    dialog.close()
    overlay=Overlay(settings)
    overlay.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    overlay.timer.stop()
    overlay.show()
    overlay.snapshot=dict(can_toggle=True,playing=False,position=0,duration=240,timeline_valid=True)
    actions=[]
    overlay.action.connect(actions.append)
    for yaw,pitch,roll in ((65,0,20),(0,-65,-12),(0,65,12),(45,0,35),(0,45,-35),(-55,0,-25),(0,0,0)):
        overlay.settings=replace(settings,perspective=yaw,vertical_perspective=pitch,angle=roll)
        overlay.hovered=True
        overlay.grab()
        point=overlay._transform().map(overlay._control_rects['toggle'].center()).toPoint()
        assert overlay.rect().contains(point),(yaw,pitch,roll,point)
        QTest.mouseClick(overlay,Qt.MouseButton.LeftButton,pos=point)
        assert actions[-1]=='toggle'
    overlay.close()
    print('Spatial UI passed: 14 editable numeric fields, 3 individual resets, quarter-turn sliders, tilt, tracking, profiles, 7 projected button clicks; 8 renders saved.')


if __name__=='__main__':
    main()
