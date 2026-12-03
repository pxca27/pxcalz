from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtGui import QKeySequence

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]


def click_through(hwnd: int, enabled: bool):
    style = user32.GetWindowLongPtrW(hwnd, -20)
    updated = (style | 0x20) if enabled else (style & ~0x20)
    if updated != style:
        user32.SetWindowLongPtrW(hwnd, -20, updated)


def raise_overlay(hwnd: int):
    # SWP_NOACTIVATE: keep keyboard focus in the game.
    user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def reveal_settings(hwnd: int):
    # Qt's visible flag can remain true after the native window was hidden.
    # Restore the actual HWND on every explicit request, including tray clicks.
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
    user32.SetForegroundWindow(hwnd)


def shortcut_parts(text):
    text = QKeySequence(text).toString(QKeySequence.SequenceFormat.PortableText)
    if not text or "," in text:
        raise ValueError("请设置一组快捷键，例如 Ctrl+Alt+L。")
    parts = text.split("+")
    modifiers = 0x4000  # MOD_NOREPEAT
    for part in parts[:-1]:
        if part not in {"Ctrl", "Alt", "Shift", "Meta"}:
            raise ValueError("快捷键格式无效。")
        modifiers |= {"Ctrl": 2, "Alt": 1, "Shift": 4, "Meta": 8}[part]
    key = parts[-1].upper()
    names = {"SPACE": 0x20, "HOME": 0x24, "END": 0x23, "INSERT": 0x2D, "DELETE": 0x2E,
             "PGUP": 0x21, "PGDOWN": 0x22, "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
             "PAUSE": 0x13, "SCROLLLOCK": 0x91}
    if len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key)
    elif key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif key in names:
        vk = names[key]
    else:
        raise ValueError("支持字母、数字、F1–F24、方向键和空格等按键。")
    if not (modifiers & 0xF) and not key.startswith("F"):
        raise ValueError("请加上 Ctrl、Alt 或 Shift，避免影响游戏操作。")
    return text, modifiers, vk


class HotkeyEvents(QObject):
    activated = Signal()


class GlobalHotkey(QAbstractNativeEventFilter):
    def __init__(self, application):
        super().__init__()
        self.events = HotkeyEvents()
        self.active_id = None
        self.sequence = ""
        self.application = application
        application.installNativeEventFilter(self)

    def register(self, sequence):
        normalized, modifiers, vk = shortcut_parts(sequence)
        if normalized == self.sequence:
            return normalized
        new_id = 0x4610 if self.active_id != 0x4610 else 0x4611
        if not user32.RegisterHotKey(None, new_id, modifiers, vk):
            raise ValueError("这组快捷键已被其他程序占用，请换一组。")
        if self.active_id is not None:
            user32.UnregisterHotKey(None, self.active_id)
        self.active_id = new_id
        self.sequence = normalized
        return normalized

    def nativeEventFilter(self, event_type, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x312 and msg.wParam == self.active_id:
            self.events.activated.emit()
            return True, 0
        return False, 0

    def close(self):
        if self.active_id is not None:
            user32.UnregisterHotKey(None, self.active_id)
        self.application.removeNativeEventFilter(self)

