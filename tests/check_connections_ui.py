"""Verify portable diagnostics, export, source routing and template invocation."""
from pathlib import Path
import json
import tempfile
from unittest.mock import patch,Mock

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication
from app.connection_widget import ConnectionPanel
from app.connections import diagnose
from app.media_keys import MEDIA_KEY_SOURCE
from auto_connect import main as script_main


def main():
    app=QApplication([]);pool=QThreadPool();repair=Mock()
    panel=ConnectionPanel(pool,repair);panel.resize(470,600);panel.show();app.processEvents()
    rows=[diagnose('netease',True,native=dict(available=True,connection_issue='accessibility_unavailable')),
          diagnose('kugou',True,system=dict(timeline_valid=True,can_toggle=True))]
    panel.set_snapshot(dict(source='cloudmusic.exe',connection_diagnostics=rows))
    assert '控件未开放' in panel.summary.text()
    requested=[];reconnect=[]
    panel.source_requested.connect(requested.append)
    panel.reconnect_requested.connect(reconnect.append)
    panel.source_requested.emit(MEDIA_KEY_SOURCE);assert requested==[MEDIA_KEY_SOURCE]
    panel.player.setCurrentIndex(panel.player.findData('netease'))
    panel.repair();repair.assert_called_once()
    panel.player.setCurrentIndex(panel.player.findData('kugou'))
    with patch('app.connection_widget.running_client',return_value=dict(pid=12)), \
         patch('app.connection_widget.restore_main_window',return_value=True) as restore:
        panel.repair();restore.assert_called_once_with('kugou')
        assert reconnect==['kugou']
    with tempfile.TemporaryDirectory() as folder:
        report=Path(folder)/'diagnostics.json'
        with patch('app.connection_widget.QFileDialog.getSaveFileName',return_value=(str(report),'')):
            panel.export()
        data=json.loads(report.read_text('utf-8'))
        assert data['connections']==rows and 'executable' not in str(data)
        template=Path(folder)/'template.json'
        template.write_text(json.dumps(dict(connection='smtc',source='OtherPlayer.exe')),'utf-8')
        with patch('sys.argv',['auto_connect.py','--diagnose','--template',str(template),'--report',str(Path(folder)/'probe.json')]), \
             patch('auto_connect.subprocess.run',return_value=Mock(returncode=0)) as run:
            assert script_main()==0
            command=run.call_args.args[0]
            assert '--connection-report' in command and command[-1]=='OtherPlayer.exe'
            assert 'shell' not in run.call_args.kwargs
        template.write_text(json.dumps(dict(connection='media_keys')),'utf-8')
        with patch('sys.argv',['auto_connect.py','--template',str(template)]), \
             patch('auto_connect.subprocess.run',return_value=Mock(returncode=0)) as run:
            script_main();assert run.call_args.args[0][-1]==MEDIA_KEY_SOURCE
    panel.close()
    print('Connection UI passed: capability feedback, native reconnect/compatibility route, report export, external SMTC and media-key templates.')


if __name__=='__main__':main()
