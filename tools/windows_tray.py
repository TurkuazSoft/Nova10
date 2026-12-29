# Dosya Yolu: REPO_ROOT/tools/windows_tray.py
# Amac: Windows portable Nova10 sistem tepsisi ve kontrollu kapanis
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Yalniz sabit Ac/Cikis komutlari; yeni yerel yetki vermez
# Bagimli Oldugu Katman: Tool | Runtime

"""Native Win32 notification icon with an owned message loop, no dependencies."""
import ctypes as C
from ctypes import wintypes as W
import os
import sys
from pathlib import Path
from threading import Event, Thread

CLASS_NAME = "Nova10DesktopTrayWindow"
WINDOW_NAME = "Nova10"
STARTUP_COMPLETE_PROP = "Nova10.TrayStartupComplete"
OPEN = 1001
QUIT = 1002
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_NULL = 0x0000
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_TRAY = 0x8001
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205


def _api(dll, name, result, *args):
    f = getattr(dll, name)
    f.restype, f.argtypes = result, args
    return f


def load_brand_icon(user32, shell32):
    """Return an owned icon from the portable EXE, not the Windows generic one."""
    app = Path(__file__).resolve().parents[1]
    exe = app.parent / "nova10.exe"
    expected_python=app.parent / "runtime/python/python.exe"
    if app.name=="app" and expected_python.is_file() and Path(sys.executable).resolve()==expected_python.resolve():
        if not exe.is_file():
            return None
        handle = W.HANDLE()
        extract = _api(shell32, "ExtractIconExW", W.UINT, W.LPCWSTR, C.c_int,
                       C.POINTER(W.HANDLE), C.POINTER(W.HANDLE), W.UINT)
        return handle.value if extract(str(exe), 0, None, C.byref(handle), 1) == 1 else None
    # Source checkout only; the signed portable package always uses the PE
    # resource, and a missing package icon is not silently disguised.
    source = app / "assets/branding/nova10.ico"
    if not source.is_file():
        return None
    size = _api(user32, "GetSystemMetrics", C.c_int, C.c_int)
    return _api(user32, "LoadImageW", W.HANDLE, W.HINSTANCE, W.LPCWSTR,
                W.UINT, C.c_int, C.c_int, W.UINT)(None, str(source), 1, size(49), size(50), 0x10)


def hide_owned_console():
    """Never hide a PowerShell/cmd window shared with an unrelated process."""
    if sys.platform != "win32":
        return False
    k = C.WinDLL("kernel32", use_last_error=True)
    u = C.WinDLL("user32", use_last_error=True)
    hwnd = _api(k, "GetConsoleWindow", W.HWND)()
    ids = (W.DWORD * 8)()
    count = _api(k, "GetConsoleProcessList", W.DWORD, C.POINTER(W.DWORD), W.DWORD)(ids, 8)
    if not hwnd or not 1 <= count <= 8 or set(ids[:count]) != {os.getpid(), os.getppid()}:
        return False
    _api(u, "ShowWindow", W.BOOL, W.HWND, C.c_int)(hwnd, 0)
    return not _api(u, "IsWindowVisible", W.BOOL, W.HWND)(hwnd)


class WindowsTray:
    def __init__(self, on_open, on_quit):
        self._open = on_open
        self._quit = on_quit
        self._ready = Event()
        self._closed = Event()
        self._thread = None
        self._hwnd = None
        self._registered = False
        self._failed = False

    def start(self):
        if sys.platform != "win32" or self._thread is not None:
            raise RuntimeError("NOVA10_TRAY_UNAVAILABLE")
        self._thread = Thread(target=self._run, name="nova10-tray", daemon=True)
        self._thread.start()
        if not self._ready.wait(8) or not self._registered:
            self.close()
            raise RuntimeError("NOVA10_TRAY_UNAVAILABLE")

    def mark_startup_complete(self):
        """Non-sensitive lifecycle marker; not a capability or readiness proof."""
        hwnd = self._hwnd
        if sys.platform != "win32" or not hwnd or not self._registered:
            return False
        u = C.WinDLL("user32", use_last_error=True)
        return bool(_api(u, "SetPropW", W.BOOL, W.HWND, W.LPCWSTR, W.HANDLE)(
            hwnd, STARTUP_COMPLETE_PROP, C.c_void_p(1)))

    def close(self):
        if self._thread is None:
            return
        if self._hwnd is not None and not self._closed.is_set():
            u = C.WinDLL("user32", use_last_error=True)
            _api(u, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)(
                self._hwnd, WM_CLOSE, 0, 0)
        self._thread.join(8)
        if self._thread.is_alive():
            raise RuntimeError("NOVA10_TRAY_STOP_FAILED")

    def _run(self):
        if sys.platform != "win32":
            self._ready.set()
            self._closed.set()
            return
        k = C.WinDLL("kernel32", use_last_error=True)
        u = C.WinDLL("user32", use_last_error=True)
        shell = C.WinDLL("shell32", use_last_error=True)
        proc_type = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

        class WindowClass(C.Structure):
            _fields_ = [("style", W.UINT), ("lpfnWndProc", proc_type),
                ("cbClsExtra", C.c_int), ("cbWndExtra", C.c_int), ("hInstance", W.HINSTANCE),
                ("hIcon", W.HANDLE), ("hCursor", W.HANDLE), ("hbrBackground", W.HANDLE),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]

        class IconData(C.Structure):
            _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT),
                ("uFlags", W.UINT), ("uCallbackMessage", W.UINT), ("hIcon", W.HANDLE),
                ("szTip", W.WCHAR * 128), ("dwState", W.DWORD), ("dwStateMask", W.DWORD),
                ("szInfo", W.WCHAR * 256), ("uVersion", W.UINT),
                ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", C.c_ubyte * 16), ("hBalloonIcon", W.HANDLE)]

        module = _api(k, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)(None)
        notify = _api(shell, "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(IconData))
        destroy = _api(u, "DestroyWindow", W.BOOL, W.HWND)
        default = _api(u, "DefWindowProcW", C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        post = _api(u, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        taskbar = _api(u, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)("TaskbarCreated")
        icon = IconData()
        registered_class = False
        brand_icon = None

        def add_icon(hwnd):
            icon.cbSize = C.sizeof(icon)
            icon.hWnd, icon.uID, icon.uFlags = hwnd, 1, 0x1 | 0x2 | 0x4
            icon.uCallbackMessage = WM_TRAY
            icon.hIcon = brand_icon
            icon.szTip = "Nova10"
            self._registered = bool(icon.hIcon and notify(0, C.byref(icon)))
            return self._registered

        def delete_icon():
            if self._registered:
                notify(2, C.byref(icon))
                self._registered = False

        def invoke(command):
            if command == OPEN:
                if not self._open():
                    # Visible bounded native error; do not change permissions or print secrets.
                    icon.szInfoTitle = "Nova10"
                    icon.szInfo = "Tarayıcı açılamadı. Aç seçeneğini tekrar deneyin."
                    icon.uFlags = 0x10
                    notify(1, C.byref(icon))
            elif command == QUIT:
                self._quit()
                destroy(self._hwnd)

        def menu(hwnd):
            popup = _api(u, "CreatePopupMenu", W.HMENU)()
            if not popup:
                return
            try:
                append = _api(u, "AppendMenuW", W.BOOL, W.HMENU, W.UINT, C.c_size_t, W.LPCWSTR)
                append(popup, 0, OPEN, "Nova10'u Aç")
                append(popup, 0x800, 0, None)
                append(popup, 0, QUIT, "Çıkış")
                point = W.POINT()
                if _api(u, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))(C.byref(point)):
                    _api(u, "SetForegroundWindow", W.BOOL, W.HWND)(hwnd)
                    command = _api(u, "TrackPopupMenu", W.UINT, W.HMENU, W.UINT, C.c_int,
                                   C.c_int, C.c_int, W.HWND, C.c_void_p)(
                                       popup, 0x100 | 0x2, point.x, point.y, 0, hwnd, None)
                    post(hwnd, WM_NULL, 0, 0)
                    invoke(command)
            finally:
                _api(u, "DestroyMenu", W.BOOL, W.HMENU)(popup)

        @proc_type
        def wndproc(hwnd, msg, wp, lp):
            try:
                if msg == WM_TRAY:
                    if lp == WM_LBUTTONDBLCLK:
                        invoke(OPEN)
                    elif lp == WM_RBUTTONUP:
                        menu(hwnd)
                    return 0
                if msg == WM_COMMAND:
                    invoke(wp & 0xFFFF)
                    return 0
                if taskbar and msg == taskbar:
                    add_icon(hwnd)
                    return 0
                if msg == WM_QUERYENDSESSION:
                    return 1
                if msg == WM_ENDSESSION and wp:
                    self._quit()
                    destroy(hwnd)
                    return 0
                if msg == WM_CLOSE:
                    self._quit()
                    destroy(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    _api(u, "RemovePropW", W.HANDLE, W.HWND, W.LPCWSTR)(hwnd, STARTUP_COMPLETE_PROP)
                    delete_icon()
                    self._hwnd = None
                    _api(u, "PostQuitMessage", None, C.c_int)(0)
                    return 0
            except Exception:
                self._failed = True
                self._quit()
                if self._hwnd:
                    destroy(hwnd)
                return 0
            return default(hwnd, msg, wp, lp)

        try:
            brand_icon = load_brand_icon(u, shell)
            if not brand_icon:
                return
            klass = WindowClass()
            klass.lpfnWndProc, klass.hInstance, klass.lpszClassName = wndproc, module, CLASS_NAME
            klass.hIcon = brand_icon
            registered_class = bool(_api(u, "RegisterClassW", W.WORD, C.POINTER(WindowClass))(C.byref(klass)))
            if not registered_class:
                return
            hwnd = _api(u, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                        C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)(
                            0, CLASS_NAME, WINDOW_NAME, 0, 0, 0, 0, 0, None, None, module, None)
            if not hwnd:
                return
            self._hwnd = hwnd
            if not add_icon(hwnd):
                destroy(hwnd)
                return
            self._ready.set()
            message = W.MSG()
            get = _api(u, "GetMessageW", C.c_int, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
            translate = _api(u, "TranslateMessage", W.BOOL, C.POINTER(W.MSG))
            dispatch = _api(u, "DispatchMessageW", C.c_ssize_t, C.POINTER(W.MSG))
            while get(C.byref(message), None, 0, 0) > 0:
                translate(C.byref(message))
                dispatch(C.byref(message))
        finally:
            delete_icon()
            if self._hwnd:
                destroy(self._hwnd)
                self._hwnd = None
            if registered_class:
                _api(u, "UnregisterClassW", W.BOOL, W.LPCWSTR, W.HINSTANCE)(CLASS_NAME, module)
            if brand_icon:
                _api(u, "DestroyIcon", W.BOOL, W.HANDLE)(brand_icon)
            self._ready.set()
            self._closed.set()
            self._quit()
