"""Connection capabilities and process discovery, without machine-specific paths."""
from pathlib import Path

from .players import PLAYER_NAMES, PLAYER_SOURCES

EXECUTABLES = dict(kugou='kugou.exe',qqmusic='qqmusic.exe',netease='cloudmusic.exe')


class NativeClockHealth:
    def __init__(self):
        self.samples={}

    def update(self,source,native,playing,now):
        if not native or not native.get('timeline_valid') or not playing or native.get('window_hidden'):
            self.samples.pop(source,None)
            return False
        key=tuple(native.get(field) for field in ('title','artist','duration','position','lyric_offset'))
        previous=self.samples.get(source)
        if not previous or previous[0]!=key:
            self.samples[source]=(key,now)
            return False
        # Only native position labels/geometry are expected to tick. SMTC
        # clocks may intentionally provide a fixed anchor plus timestamp.
        return now-previous[1]>5


def running_client(kind):
    import psutil
    candidates=[]
    for process in psutil.process_iter(['pid','name','exe','cmdline','create_time','ppid']):
        try:
            info=process.info
            if (info['name'] or '').lower()!=EXECUTABLES[kind] or not info['exe']:
                continue
            if any(arg.startswith('--type=') for arg in info['cmdline'] or []):
                continue
            candidates.append(info)
        except (psutil.Error,OSError):
            continue
    return min(candidates,key=lambda p:p['create_time']) if candidates else None


def client_details(kind):
    client=running_client(kind)
    if not client:
        return dict(running=False,version='',elevated=None)
    version=''
    try:
        import win32api
        info=win32api.GetFileVersionInfo(client['exe'],'\\')
        version='.'.join(str(value) for value in (info['FileVersionMS']>>16,info['FileVersionMS']&65535,
                                                 info['FileVersionLS']>>16,info['FileVersionLS']&65535))
    except Exception:
        pass
    elevated=None
    try:
        import win32api,win32con,win32security
        process=win32api.OpenProcess(0x1000,False,client['pid'])
        try:
            token=win32security.OpenProcessToken(process,win32con.TOKEN_QUERY)
            try:
                elevated=bool(win32security.GetTokenInformation(token,win32security.TokenElevation))
            finally:
                token.Close()
        finally:
            process.Close()
    except Exception:
        pass
    return dict(running=True,version=version,elevated=elevated)


def diagnose(kind, running, system=None, native=None, details=None, own_elevated=None):
    system,native=system or {},native or {}
    result=dict(player=kind,name=PLAYER_NAMES[kind],source=PLAYER_SOURCES[kind],running=running,
                system_session=bool(system),native_connected=bool(native.get('connected')),
                timeline_valid=bool(system.get('timeline_valid') or native.get('timeline_valid')),
                controls={action:bool(system.get('can_'+action) or native.get('can_'+action))
                          for action in ('toggle','previous','next','seek','repeat','volume')},
                version=(details or {}).get('version',''), elevated=(details or {}).get('elevated'))
    if not running and not system:
        issue,message='not_running','未运行 · 打开播放器后自动连接'
    elif own_elevated is False and result['elevated'] is True and not result['timeline_valid']:
        issue,message='privilege_mismatch','权限不一致 · 请将播放器和浮光歌词都以普通权限运行'
    elif result['timeline_valid']:
        issue,message='ready','已连接 · 实时进度可用'
    elif native.get('connection_issue')=='accessibility_unavailable':
        issue,message='accessibility_unavailable','控件未开放 · 正在自动尝试恢复；仍无效可修复兼容启动'
    elif not (system.get('available') or native.get('available')):
        issue,message='waiting_track','已发现播放器 · 等待选择歌曲或开放控件'
    else:
        issue,message='timeline_unavailable','已读取歌名 · 未取得实时进度，正在重新检测'
    result.update(issue=issue,message=message)
    return result


def launch_client(kind, executable):
    import subprocess
    path=Path(executable).resolve()
    if path.name.lower()!=EXECUTABLES[kind] or not path.is_file():
        raise ValueError('请选择对应播放器的 '+EXECUTABLES[kind])
    if running_client(kind):
        return '播放器已运行，已请求重新连接。'
    args=[str(path)]
    if kind=='netease':
        args.append('--force-renderer-accessibility')
    subprocess.Popen(args,cwd=path.parent)
    return '已启动播放器，正在自动连接。'


def restore_main_window(kind):
    import win32gui,win32process,win32con
    client=running_client(kind)
    if not client:
        return False
    classes=dict(kugou='kugou_ui',qqmusic='TXGuiFoundation',netease='OrpheusBrowserHost')
    windows=[]
    def collect(hwnd,_):
        if win32gui.GetClassName(hwnd)==classes[kind] and win32process.GetWindowThreadProcessId(hwnd)[1]==client['pid']:
            windows.append(hwnd)
    win32gui.EnumWindows(collect,None)
    if not windows:
        return False
    hwnd=max(windows,key=lambda h:(win32gui.GetWindowRect(h)[2]-win32gui.GetWindowRect(h)[0])*(win32gui.GetWindowRect(h)[3]-win32gui.GetWindowRect(h)[1]))
    win32gui.ShowWindow(hwnd,win32con.SW_RESTORE)
    return True
