"""Read the native accessibility tree without expanding embedded web content."""
import faulthandler
import sys
sys.coinit_flags = 0
import win32gui
from pywinauto.uia_defines import IUIA


def main():
    faulthandler.dump_traceback_later(15, exit=True)
    handles = []
    win32gui.EnumWindows(lambda h, _: handles.append(h) if win32gui.GetClassName(h) == "kugou_ui" and "酷狗音乐" in win32gui.GetWindowText(h) and "桌面歌词" not in win32gui.GetWindowText(h) else None, None)
    uia = IUIA().iuia
    walker = uia.RawViewWalker
    pending = [(uia.ElementFromHandle(handles[0]), 0)]
    count = 0
    while pending and count < 400:
        element, depth = pending.pop()
        kind, name = element.CurrentControlType, element.CurrentName
        print(" " * depth, kind, repr(name), flush=True)
        count += 1
        if depth >= 12 or kind == 50030:
            continue
        children = []
        child = walker.GetFirstChildElement(element)
        while child and len(children) < 80:
            children.append((child, depth + 1))
            child = walker.GetNextSiblingElement(child)
        pending.extend(reversed(children))


if __name__ == "__main__":
    main()
