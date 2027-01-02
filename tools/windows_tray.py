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
from threading import Event, Thread, get_native_id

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


def load_brand_icon(user32, shell32=None):
    """Load the canonical local ICO (native QA proves equality with the PE icon)."""
    app = Path(__file__).resolve().parents[1]
    if app.name.casefold()=="app" and (app.parent/"package-manifest.json").is_file():
        source=app.parent/"nova10.ico"
    else:
        # Source checkout only, with the same authored asset.
        source=app/"assets/branding/nova10.ico"
    if not source.is_file():
        return None
    size = _api(user32, "GetSystemMetrics", C.c_int, C.c_int)
    return _api(user32, "LoadImageW", W.HANDLE, W.HINSTANCE, W.LPCWSTR,
                W.UINT, C.c_int, C.c_int, W.UINT)(None, str(source), 1, size(49), size(50), 0x10)


def _set_owned_console_visible(visible):
    """Never change a PowerShell/cmd window shared with an unrelated process."""
    if sys.platform != "win32":
        return False
    k = C.WinDLL("kernel32", use_last_error=True)
    u = C.WinDLL("user32", use_last_error=True)
    hwnd = _api(k, "GetConsoleWindow", W.HWND)()
    ids = (W.DWORD * 8)()
    count = _api(k, "GetConsoleProcessList", W.DWORD, C.POINTER(W.DWORD), W.DWORD)(ids, 8)
    if not hwnd or not 1 <= count <= 8 or set(ids[:count]) != {os.getpid(), os.getppid()}:
        return False
    _api(u, "ShowWindow", W.BOOL, W.HWND, C.c_int)(hwnd, 5 if visible else 0)
    return bool(_api(u, "IsWindowVisible", W.BOOL, W.HWND)(hwnd))==visible


def hide_owned_console():
    return _set_owned_console_visible(False)


def show_owned_console():
    return _set_owned_console_visible(True)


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
        self._startup_error = "NOVA10_TRAY_UNAVAILABLE"

    def start(self):
        if sys.platform != "win32" or self._thread is not None:
            raise RuntimeError("NOVA10_TRAY_UNAVAILABLE")
        self._thread = Thread(target=self._run, name="nova10-tray", daemon=True)
        self._thread.start()
        if not self._ready.wait(8) or not self._registered:
            self.close()
            raise RuntimeError(self._startup_error)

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
                self._startup_error="NOVA10_TRAY_BRAND_ICON_LOAD_FAILED"
                return
            klass = WindowClass()
            klass.lpfnWndProc, klass.hInstance, klass.lpszClassName = wndproc, module, CLASS_NAME
            klass.hIcon = brand_icon
            registered_class = bool(_api(u, "RegisterClassW", W.WORD, C.POINTER(WindowClass))(C.byref(klass)))
            if not registered_class:
                self._startup_error="NOVA10_TRAY_CLASS_REGISTER_FAILED"
                return
            hwnd = _api(u, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                        C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)(
                            0, CLASS_NAME, WINDOW_NAME, 0, 0, 0, 0, 0, None, None, module, None)
            if not hwnd:
                self._startup_error="NOVA10_TRAY_WINDOW_CREATE_FAILED"
                return
            self._hwnd = hwnd
            if not add_icon(hwnd):
                self._startup_error="NOVA10_TRAY_NOTIFY_ICON_FAILED"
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

# KillTimer does not remove a previously queued WM_TIMER. Keep the one
# callback alive for the process and remove its per-dialog handler before
# Killing the timer. A stale callback cannot touch freed ctypes state.
_PG_TIMER_CALLBACK=None
_PG_TIMER_HANDLERS={}


def _pg_timer_callback():
    global _PG_TIMER_CALLBACK
    if _PG_TIMER_CALLBACK is None:
        @C.WINFUNCTYPE(None,W.HWND,W.UINT,C.c_size_t,W.DWORD)
        def dispatch(_hwnd,_message,timer_id,_tick):
            handler=_PG_TIMER_HANDLERS.get((get_native_id(),timer_id))
            if handler is not None:handler()
        _PG_TIMER_CALLBACK=dispatch
    return _PG_TIMER_CALLBACK


# @dev-id NOVA10-TRAY-001
# @purpose An explicit, cancelable native approval for re-pairing the running PG owner.
# @reason Shell messages merely queue an intent; they cannot authorize a data session.
# @contract No password or pairing code in the dialog. Only this calling thread's
# fixed-caption dialog may be canceled; no synthetic affirmative input.
def _confirm_pg_reopen_dialog(stop, *, seconds=30):
    import time
    if sys.platform!="win32" or stop.is_set() or not 0<seconds<=30:
        return False,False
    u=C.WinDLL("user32",use_last_error=True)
    k=C.WinDLL("kernel32",use_last_error=True)
    title="Nova10 - PostgreSQL"
    thread_id=_api(k,"GetCurrentThreadId",W.DWORD)()
    deadline=time.monotonic()+seconds
    cancelled=False
    enum_proc=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    get_class=_api(u,"GetClassNameW",C.c_int,W.HWND,W.LPWSTR,C.c_int)
    get_text=_api(u,"GetWindowTextW",C.c_int,W.HWND,W.LPWSTR,C.c_int)
    get_tid=_api(u,"GetWindowThreadProcessId",W.DWORD,W.HWND,C.POINTER(W.DWORD))
    post=_api(u,"PostMessageW",W.BOOL,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
    @enum_proc
    def cancel_dialog(hwnd,_):
        nonlocal cancelled
        name=C.create_unicode_buffer(32);caption=C.create_unicode_buffer(64);pid=W.DWORD()
        if (get_tid(hwnd,C.byref(pid))==thread_id and pid.value==os.getpid()
                and get_class(hwnd,name,len(name)) and name.value=="#32770"
                and get_text(hwnd,caption,len(caption)) and caption.value==title
                and post(hwnd,WM_COMMAND,2,0)):
            cancelled=True
            return False
        return True

    enumerate_windows=_api(u,"EnumThreadWindows",W.BOOL,W.DWORD,enum_proc,W.LPARAM)
    def timer_tick():
        if stop.is_set() or time.monotonic()>=deadline:
            enumerate_windows(thread_id,cancel_dialog,0)

    callback=_pg_timer_callback()
    timer=_api(u,"SetTimer",C.c_size_t,W.HWND,C.c_size_t,W.UINT,type(callback))(None,0,200,callback)
    if not timer:
        return False,False
    key=(thread_id,timer)
    _PG_TIMER_HANDLERS[key]=timer_tick
    try:
        # OK/Cancel, default Cancel. No automatic affirmative result.
        result=_api(u,"MessageBoxW",C.c_int,W.HWND,W.LPCWSTR,W.LPCWSTR,W.UINT)(
            None,"Bu çalışan PostgreSQL kullanıcı alanını tarayıcıda yeniden açmak istiyor musun? "
                 "Önceki tarayıcı oturumu kapanır. Yeni izin verilmez.",title,
            0x1|0x40|0x100|0x10000)
        return result==1 and not cancelled and not stop.is_set() and time.monotonic()<deadline,cancelled
    finally:
        _PG_TIMER_HANDLERS.pop(key,None)
        _api(u,"KillTimer",W.BOOL,W.HWND,C.c_size_t)(None,timer)


def confirm_pg_tray_reopen(stop):
    return _confirm_pg_reopen_dialog(stop)[0]
