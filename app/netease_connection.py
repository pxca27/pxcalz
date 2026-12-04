"""Portable NetEase connection recovery, independent of local shortcuts."""
from pathlib import Path
import subprocess


ACCESSIBILITY_FLAG = '--force-renderer-accessibility'


def merge_system_native(system, native):
    """An empty accessibility document cannot invalidate a working SMTC clock."""
    result = dict(system)
    direct = dict(native)
    direct.pop('playing', None)  # SMTC remains authoritative when present.
    if system.get('timeline_valid') and not native.get('timeline_valid'):
        for field in ('position','duration','lyric_offset','at','timeline_valid','timeline_source'):
            direct.pop(field,None)
    for action in ('toggle','next','previous','seek','repeat'):
        field = 'can_'+action
        direct[field] = bool(system.get(field) or native.get(field))
    result.update(direct)
    if result.get('timeline_valid'):
        result.pop('connection_issue',None)
    return result


def connection_message(snapshot):
    if snapshot.get('player') != 'netease' and 'cloudmusic' not in snapshot.get('source','').lower():
        return ''
    if snapshot.get('timeline_valid'):
        return '网易云已连接 · 已取得播放进度'
    if snapshot.get('connection_issue') == 'accessibility_unavailable':
        return '已读取歌名和歌词，但网易云未开放播放进度与控制。请点击“修复网易云连接”。'
    return '尚未取得网易云实时进度，可先恢复网易云主窗口；仍无效时修复连接。'


def running_client():
    import psutil
    clients=[]
    for process in psutil.process_iter(['pid','name','exe','ppid','cmdline','create_time']):
        try:
            info=process.info
            if (info['name'] or '').lower()!='cloudmusic.exe' or not info['exe']:
                continue
            if any(arg.startswith('--type=') for arg in info['cmdline'] or []):
                continue
            clients.append(info)
        except (psutil.Error,OSError):
            continue
    return min(clients,key=lambda p:p['create_time']) if clients else None


def restart_accessible(client):
    """User-triggered restart: ask the real main window to exit; never kill it."""
    import psutil
    import win32con
    import win32gui
    import win32process
    executable=Path(client['exe']).resolve()
    if executable.name.lower()!='cloudmusic.exe' or not executable.is_file():
        raise ValueError('无法确认网易云程序路径，请先打开网易云再修复。')
    process=psutil.Process(client['pid'])
    if abs(process.create_time()-client['create_time'])>.01 or Path(process.exe()).resolve()!=executable:
        raise ValueError('网易云进程已变化，请重新点击修复。')
    targets=[]
    def collect(hwnd,_):
        if win32process.GetWindowThreadProcessId(hwnd)[1]==process.pid and win32gui.GetClassName(hwnd)=='OrpheusBrowserHost':
            targets.append(hwnd)
    win32gui.EnumWindows(collect,None)
    if not targets:
        raise ValueError('未找到网易云主窗口。请先从托盘恢复主窗口后重试。')
    # WM_CLOSE may merely minimize to tray. WM_COMMAND/Exit is not a stable
    # cross-version API; use the native close policy and refuse force-killing.
    for hwnd in targets:
        win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
    try:
        process.wait(timeout=8)
    except psutil.TimeoutExpired:
        raise ValueError('网易云仍在托盘运行。请在网易云托盘菜单选择“退出”，再点击修复；不会强制结束进程。')
    subprocess.Popen([str(executable),ACCESSIBILITY_FLAG],cwd=executable.parent)
    return str(executable)


def launch_accessible(executable):
    executable=Path(executable).resolve()
    if executable.name.lower()!='cloudmusic.exe' or not executable.is_file():
        raise ValueError('请选择网易云安装目录中的 cloudmusic.exe。')
    if running_client():
        raise ValueError('网易云仍在运行，请先从网易云托盘选择“退出”，再进行修复。')
    subprocess.Popen([str(executable),ACCESSIBILITY_FLAG],cwd=executable.parent)
    return str(executable)
