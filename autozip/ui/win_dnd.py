from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import ctypes
from ctypes import wintypes
import sys
import tkinter as tk

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4


class WindowsFileDropTarget:
    """Zero-dependency native Windows Explorer Drag & Drop handler using ctypes."""

    def __init__(self, window: tk.Tk, on_drop: Callable[[list[Path]], None]) -> None:
        self._window = window
        self._on_drop = on_drop
        self._hwnd: int | None = None
        self._prev_wndproc: int | None = None
        self._wndproc_ref = None
        self._attached = False

    def attach(self) -> bool:
        if sys.platform != "win32":
            return False
        if self._attached:
            return True

        try:
            self._window.update_idletasks()
            user32 = ctypes.windll.user32
            shell32 = ctypes.windll.shell32

            ptr_size = ctypes.sizeof(ctypes.c_void_p)
            set_long_name = "SetWindowLongPtrW" if ptr_size == 8 else "SetWindowLongW"
            set_window_long = getattr(user32, set_long_name)
            call_window_proc = user32.CallWindowProcW

            lresult_type = ctypes.c_ssize_t
            wparam_type = ctypes.c_size_t
            lparam_type = ctypes.c_ssize_t

            wndproc_factory = ctypes.WINFUNCTYPE(
                lresult_type,
                wintypes.HWND,
                wintypes.UINT,
                wparam_type,
                lparam_type,
            )

            user32.GetParent.argtypes = [wintypes.HWND]
            user32.GetParent.restype = wintypes.HWND

            set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            set_window_long.restype = ctypes.c_void_p

            call_window_proc.argtypes = [
                ctypes.c_void_p,
                wintypes.HWND,
                wintypes.UINT,
                wparam_type,
                lparam_type,
            ]
            call_window_proc.restype = lresult_type

            shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
            shell32.DragAcceptFiles.restype = None

            shell32.DragQueryFileW.argtypes = [
                ctypes.c_void_p,
                wintypes.UINT,
                wintypes.LPWSTR,
                wintypes.UINT,
            ]
            shell32.DragQueryFileW.restype = wintypes.UINT

            shell32.DragFinish.argtypes = [ctypes.c_void_p]
            shell32.DragFinish.restype = None

            child_hwnd = self._window.winfo_id()
            hwnd = user32.GetParent(child_hwnd) or child_hwnd
            self._hwnd = hwnd

            shell32.DragAcceptFiles(hwnd, True)

            def wndproc(h_wnd, msg, w_param, l_param):
                if msg == WM_DROPFILES:
                    paths = self._read_dropped_paths(shell32, w_param)
                    if paths:
                        self._window.after(0, self._on_drop, paths)
                    return 0
                if self._prev_wndproc:
                    return call_window_proc(self._prev_wndproc, h_wnd, msg, w_param, l_param)
                return 0

            self._wndproc_ref = wndproc_factory(wndproc)
            cb_ptr = ctypes.cast(self._wndproc_ref, ctypes.c_void_p)
            prev_ptr = set_window_long(hwnd, GWLP_WNDPROC, cb_ptr)
            self._prev_wndproc = prev_ptr or None
            self._attached = True
            self._window.bind("<Destroy>", self._on_destroy, add="+")
            return True
        except Exception:
            self._hwnd = None
            self._prev_wndproc = None
            self._wndproc_ref = None
            self._attached = False
            return False

    @staticmethod
    def _read_dropped_paths(shell32, h_drop: int) -> list[Path]:
        paths: list[Path] = []
        handle = ctypes.c_void_p(h_drop)
        try:
            count = shell32.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
            for idx in range(count):
                length = shell32.DragQueryFileW(handle, idx, None, 0)
                if length <= 0:
                    continue
                buffer = ctypes.create_unicode_buffer(length + 1)
                shell32.DragQueryFileW(handle, idx, buffer, length + 1)
                if buffer.value:
                    paths.append(Path(buffer.value))
        finally:
            try:
                shell32.DragFinish(handle)
            except Exception:
                pass
        return paths

    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is self._window:
            self.detach()

    def detach(self) -> None:
        if not self._attached or sys.platform != "win32":
            return
        try:
            if self._hwnd and self._prev_wndproc:
                user32 = ctypes.windll.user32
                ptr_size = ctypes.sizeof(ctypes.c_void_p)
                set_long_name = "SetWindowLongPtrW" if ptr_size == 8 else "SetWindowLongW"
                set_window_long = getattr(user32, set_long_name)
                set_window_long(self._hwnd, GWLP_WNDPROC, ctypes.c_void_p(self._prev_wndproc))
        except Exception:
            pass
        finally:
            self._attached = False
            self._prev_wndproc = None
            self._wndproc_ref = None
