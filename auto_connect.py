"""Start portable/source app or run a read-only universal connection diagnosis."""
from pathlib import Path
import argparse
import subprocess
import sys
import json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--diagnose',action='store_true',help='Detect media sessions, native connections and matching lyrics')
    parser.add_argument('--source',default='',help='Exact Windows media source ID; empty means automatic')
    parser.add_argument('--report',type=Path,default=Path('connection-report.json'))
    parser.add_argument('--template',type=Path,help='Use a player connection JSON template')
    args=parser.parse_args()
    if args.template:
        config=json.loads(args.template.read_text('utf-8-sig'))
        if not isinstance(config,dict) or config.get('connection') not in ('smtc','media_keys'):
            parser.error('模板 connection 必须为 smtc 或 media_keys')
        source=config.get('source','')
        if not isinstance(source,str) or len(source)>300:
            parser.error('模板 source 必须为 Windows 媒体来源 ID 字符串')
        args.source='system-media-keys' if config['connection']=='media_keys' else args.source or source
    root=Path(__file__).resolve().parent
    executable=root/'浮光歌词.exe'
    command=[str(executable)] if executable.is_file() else [str(root/'.venv/Scripts/python.exe') if (root/'.venv/Scripts/python.exe').is_file() else sys.executable,str(root/'run.py')]
    if args.diagnose:
        command+=['--connection-report',str(args.report.resolve())]
    if args.source:
        command+=['--source',args.source]
    result=subprocess.run(command,cwd=root)
    if args.diagnose and args.report.exists():
        print(args.report.read_text('utf-8'))
    return result.returncode


if __name__=='__main__':
    raise SystemExit(main())
