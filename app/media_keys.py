"""Windows media keys: global controls, never a fabricated song timeline."""
import ctypes
from ctypes import wintypes

MEDIA_KEY_SOURCE='system-media-keys'
MEDIA_KEYS=dict(toggle=0xB3,next=0xB0,previous=0xB1)


def send_media_key(action):
    if action not in MEDIA_KEYS:
        return False
    pointer=ctypes.c_size_t
    class KEYBDINPUT(ctypes.Structure):
        _fields_=[('wVk',wintypes.WORD),('wScan',wintypes.WORD),('dwFlags',wintypes.DWORD),
                  ('time',wintypes.DWORD),('dwExtraInfo',pointer)]
    class MOUSEINPUT(ctypes.Structure):
        _fields_=[('dx',wintypes.LONG),('dy',wintypes.LONG),('mouseData',wintypes.DWORD),
                  ('dwFlags',wintypes.DWORD),('time',wintypes.DWORD),('dwExtraInfo',pointer)]
    class HARDWAREINPUT(ctypes.Structure):
        _fields_=[('uMsg',wintypes.DWORD),('wParamL',wintypes.WORD),('wParamH',wintypes.WORD)]
    class DATA(ctypes.Union):
        _fields_=[('ki',KEYBDINPUT),('mi',MOUSEINPUT),('hi',HARDWAREINPUT)]
    class INPUT(ctypes.Structure):
        _anonymous_=('data',)
        _fields_=[('type',wintypes.DWORD),('data',DATA)]
    events=(INPUT*2)()
    for event,flags in zip(events,(0,2)):
        event.type=1
        event.ki=KEYBDINPUT(MEDIA_KEYS[action],0,flags,0,0)
    send=ctypes.windll.user32.SendInput
    send.argtypes=[wintypes.UINT,ctypes.POINTER(INPUT),ctypes.c_int]
    send.restype=wintypes.UINT
    return send(2,events,ctypes.sizeof(INPUT))==2


def generic_snapshot(now,sources):
    return dict(source=MEDIA_KEY_SOURCE,connected=True,available=False,player='media_keys',
                sources=list(sources),at=now,timeline_valid=False,duration=0,position=0,
                can_toggle=True,can_next=True,can_previous=True,can_seek=False,
                can_repeat=False,can_volume=False,media_keys=True)
