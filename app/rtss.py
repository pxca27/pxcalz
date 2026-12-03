"""Optional RTSS shared-memory OSD client. Does not inject into a game process.

Uses the public V2 header and first 512 bytes of each OSD entry. Extended
entry fields are deliberately left untouched for compatibility with V2+.
"""
from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenFileMappingW.restype = wintypes.HANDLE
kernel32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def read_layout(header, mapped_size):
    signature, version, _, _, _, entry_size, offset, count, _ = struct.unpack("<9I", header)
    if signature != 0x52545353 or version < 0x00020000:
        raise ValueError("不支持的 RTSS 共享内存版本")
    if entry_size < 512 or not 2 <= count <= 1024 or offset < 36 or offset + entry_size * count > mapped_size:
        raise ValueError("RTSS 共享内存布局无效")
    return entry_size, offset, count


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD),
                ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD)]


kernel32.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
kernel32.VirtualQuery.restype = ctypes.c_size_t


class RtssOutput:
    OWNER = b"FloatingLyrics.Desktop"

    def __init__(self, mapping_name="RTSSSharedMemoryV2"):
        self.mapping_name = mapping_name
        self.handle = None
        self.pointer = None
        self.slot = None
        self.last_text = None
        self.text_pointer = None
        self.text_capacity = 256
        self.status = "未启用"

    def connect(self):
        if self.pointer:
            return True
        self.handle = kernel32.OpenFileMappingW(0x0006, False, self.mapping_name)
        if not self.handle:
            self.status = "未检测到 RTSS，请先安装并运行 RivaTuner Statistics Server"
            return False
        self.pointer = kernel32.MapViewOfFile(self.handle, 0x0006, 0, 0, 0)
        if not self.pointer:
            self.close()
            self.status = "无法访问 RTSS 共享内存"
            return False
        try:
            region = MEMORY_BASIC_INFORMATION()
            if not kernel32.VirtualQuery(self.pointer, ctypes.byref(region), ctypes.sizeof(region)):
                raise ValueError("无法读取 RTSS 内存大小")
            size, offset, count = read_layout(ctypes.string_at(self.pointer, 36), region.RegionSize)
            version = ctypes.c_uint32.from_address(self.pointer + 4).value
            for index in range(1, count):
                candidate = self.pointer + offset + index * size
                owner = ctypes.string_at(candidate + 256, 256).split(b"\0", 1)[0]
                if owner in (b"", self.OWNER):
                    self.slot = candidate
                    self.text_capacity = 4096 if version >= 0x20007 and size >= 4608 else 256
                    self.text_pointer = candidate + 512 if self.text_capacity == 4096 else candidate
                    ctypes.memset(self.text_pointer, 0, self.text_capacity)
                    ctypes.memset(candidate + 256, 0, 256)
                    ctypes.memmove(candidate + 256, self.OWNER, len(self.OWNER))
                    self.status = "已连接 RTSS；游戏兼容性及 OSD 位置、字体请在 RTSS 中设置"
                    return True
            raise ValueError("RTSS 没有空闲的 OSD 栏位")
        except (ValueError, struct.error) as exc:
            self.close()
            self.status = str(exc)
            return False

    def write(self, text):
        if not self.connect():
            return False
        if ctypes.c_uint32.from_address(self.pointer).value != 0x52545353:
            self.close()
            self.status = "RTSS 已停止，请重新运行 RTSS"
            return False
        # Public legacy OSD uses the Windows system ANSI codepage, not UTF-8.
        # Trim by character to keep multibyte Chinese characters intact.
        text = text.replace("<", "〈").replace(">", "〉")
        encoded = text.encode("mbcs", errors="replace")
        while len(encoded) >= self.text_capacity:
            text = text[:-1]
            encoded = text.encode("mbcs", errors="replace")
        if encoded != self.last_text:
            owner = ctypes.string_at(self.slot + 256, 256).split(b"\0", 1)[0]
            if owner != self.OWNER:
                self.close()
                return False
            ctypes.memset(self.text_pointer, 0, self.text_capacity)
            ctypes.memmove(self.text_pointer, encoded, len(encoded))
            frame = ctypes.c_uint32.from_address(self.pointer + 32)
            frame.value = (frame.value + 1) & 0xFFFFFFFF
            self.last_text = encoded
        return True

    def close(self):
        if self.pointer:
            if self.slot:
                owner = ctypes.string_at(self.slot + 256, 256).split(b"\0", 1)[0]
                if owner == self.OWNER:
                    ctypes.memset(self.text_pointer, 0, self.text_capacity)
                    ctypes.memset(self.slot, 0, 512)
                    frame = ctypes.c_uint32.from_address(self.pointer + 32)
                    frame.value = (frame.value + 1) & 0xFFFFFFFF
            kernel32.UnmapViewOfFile(self.pointer)
        if self.handle:
            kernel32.CloseHandle(self.handle)
        self.handle = self.pointer = self.slot = None
        self.text_pointer = None
        self.last_text = None
