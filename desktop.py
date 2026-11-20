import ctypes
import threading
from ctypes import wintypes

import webview
import webbrowser

from app import app, socketio


def _clipboard_functions():
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    return user32, kernel32


def read_clipboard_text():
    user32, kernel32 = _clipboard_functions()
    if not user32.OpenClipboard(None):
        raise RuntimeError("无法打开剪贴板")
    try:
        CF_UNICODETEXT = 13
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


class ClipboardApi:

    def read_clipboard(self):
        return read_clipboard_text()


def start_server():
    socketio.run(app, debug=False, use_reloader=False, allow_unsafe_werkzeug=True)   

def run_native_window():
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    # Create a webview window
    webview.create_window(
        '青草',
        'http://127.0.0.1:5000',
        width=600,
        height=750,
        min_size=(420,600),
        resizable=True,
        x=None,
        y=None,
        js_api=ClipboardApi(),
    )
    webview.start()

def run_browser_fallback():
    webbrowser.open("http://127.0.0.1:5000")
