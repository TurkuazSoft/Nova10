# Dosya Yolu: REPO_ROOT/tools/windows_memory_consent_dialog.py
# Amac: Native Windows task dialog ile yerel hafiza inceleme ve onay
# Modul - Python Tool | Windows Adapter
# Version: 0.1.0
# Aciklama: OS diyalogu, ret odagi, callback timer; model veya storage erisimi yok
# Bagimli Oldugu Katman: OS | View

import ctypes
import os
from collections.abc import Callable
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from views.memory_consent_view import DIALOG_TITLE, MemoryReviewPage

TDF_ALLOW_DIALOG_CANCELLATION = 0x0008
TDF_CALLBACK_TIMER = 0x0800
TDCBF_CANCEL_BUTTON = 0x0008
TDN_TIMER = 4
WM_USER = 0x0400
TDM_CLICK_BUTTON = WM_USER + 102
IDCANCEL = 2
ID_CONTINUE = 100
S_OK = 0
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x800


class _ActCtx(ctypes.Structure):
    _fields_ = [
        ('cbSize', ctypes.c_uint32), ('dwFlags', ctypes.c_uint32),
        ('lpSource', ctypes.c_wchar_p), ('wProcessorArchitecture', ctypes.c_uint16),
        ('wLangId', ctypes.c_uint16), ('lpAssemblyDirectory', ctypes.c_wchar_p),
        ('lpResourceName', ctypes.c_wchar_p), ('lpApplicationName', ctypes.c_wchar_p),
        ('hModule', ctypes.c_void_p),
    ]


@lru_cache(maxsize=1)
def _kernel():
    return ctypes.WinDLL('kernel32.dll', use_last_error=True, winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)


@contextmanager
def _common_controls_context():
    kernel = _kernel()
    create = kernel.CreateActCtxW
    create.argtypes, create.restype = [ctypes.POINTER(_ActCtx)], ctypes.c_void_p
    activate = kernel.ActivateActCtx
    activate.argtypes, activate.restype = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)], ctypes.c_int32
    deactivate = kernel.DeactivateActCtx
    deactivate.argtypes, deactivate.restype = [ctypes.c_uint32, ctypes.c_size_t], ctypes.c_int32
    release = kernel.ReleaseActCtx
    release.argtypes, release.restype = [ctypes.c_void_p], None
    manifest = Path(__file__).resolve().with_name('windows_memory_dialog.manifest')
    if not manifest.is_file() or manifest.resolve() != manifest:
        raise ValueError('PROJECT_MEMORY_DIALOG_UNAVAILABLE')
    config = _ActCtx()
    config.cbSize = ctypes.sizeof(config)
    config.lpSource = str(manifest)
    context = create(ctypes.byref(config))
    if context is None or context == ctypes.c_void_p(-1).value:
        raise OSError('PROJECT_MEMORY_DIALOG_UNAVAILABLE')
    try:
        cookie = ctypes.c_size_t()
        if not activate(context, ctypes.byref(cookie)):
            raise OSError('PROJECT_MEMORY_DIALOG_UNAVAILABLE')
        try:
            yield
        finally:
            if not deactivate(0, cookie):
                raise OSError('PROJECT_MEMORY_DIALOG_CLEANUP_FAILED')
    finally:
        release(context)


@lru_cache(maxsize=1)
def _dialog_libraries():
    # Only called inside the explicitly activated trusted assembly context.
    return (ctypes.WinDLL('comctl32.dll', use_last_error=True, winmode=LOAD_LIBRARY_SEARCH_SYSTEM32),
            ctypes.WinDLL('user32.dll', use_last_error=True, winmode=LOAD_LIBRARY_SEARCH_SYSTEM32))


class _TaskDialogButton(ctypes.Structure):
    _pack_ = 1
    _fields_ = [('nButtonID', ctypes.c_int32), ('pszButtonText', ctypes.c_wchar_p)]


class _TaskDialogConfig(ctypes.Structure):
    # Windows SDK TASKDIALOGCONFIG is packed to one byte, on both x86/x64.
    _pack_ = 1
    _fields_ = [
        ('cbSize', ctypes.c_uint32), ('hwndParent', ctypes.c_void_p),
        ('hInstance', ctypes.c_void_p), ('dwFlags', ctypes.c_uint32),
        ('dwCommonButtons', ctypes.c_uint32), ('pszWindowTitle', ctypes.c_wchar_p),
        ('mainIcon', ctypes.c_void_p), ('pszMainInstruction', ctypes.c_wchar_p),
        ('pszContent', ctypes.c_wchar_p), ('cButtons', ctypes.c_uint32),
        ('pButtons', ctypes.POINTER(_TaskDialogButton)), ('nDefaultButton', ctypes.c_int32),
        ('cRadioButtons', ctypes.c_uint32), ('pRadioButtons', ctypes.c_void_p),
        ('nDefaultRadioButton', ctypes.c_int32), ('pszVerificationText', ctypes.c_wchar_p),
        ('pszExpandedInformation', ctypes.c_wchar_p), ('pszExpandedControlText', ctypes.c_wchar_p),
        ('pszCollapsedControlText', ctypes.c_wchar_p), ('footerIcon', ctypes.c_void_p),
        ('pszFooter', ctypes.c_wchar_p), ('pfCallback', ctypes.c_void_p),
        ('lpCallbackData', ctypes.c_ssize_t), ('cxWidth', ctypes.c_uint32),
    ]


def _show_task_dialog(page: MemoryReviewPage, current: Callable[[], bool]) -> bool:
    common, user = _dialog_libraries()
    dialog = common.TaskDialogIndirect
    dialog.argtypes = [ctypes.POINTER(_TaskDialogConfig), ctypes.POINTER(ctypes.c_int32),
                       ctypes.c_void_p, ctypes.c_void_p]
    dialog.restype = ctypes.c_int32
    send_message = user.SendMessageW
    send_message.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
    send_message.restype = ctypes.c_ssize_t
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_ssize_t)
    invalid = False
    last_tick = -1000

    @callback_type
    def callback(hwnd, notification, elapsed, _lparam, _context):
        nonlocal invalid, last_tick
        if notification == TDN_TIMER and not invalid and elapsed - last_tick >= 1000:
            last_tick = elapsed
            try:
                invalid = current() is not True
            except Exception:
                invalid = True
            if invalid:
                # Cancel only; never synthesize an approving click.
                send_message(hwnd, TDM_CLICK_BUTTON, IDCANCEL, 0)
        return S_OK

    button = _TaskDialogButton(ID_CONTINUE, page.action)
    config = _TaskDialogConfig()
    config.cbSize = ctypes.sizeof(config)
    config.dwFlags = TDF_ALLOW_DIALOG_CANCELLATION | TDF_CALLBACK_TIMER
    config.dwCommonButtons = TDCBF_CANCEL_BUTTON
    config.pszWindowTitle = DIALOG_TITLE
    config.pszMainInstruction = page.heading
    config.pszContent = page.content
    config.cButtons = 1
    config.pButtons = ctypes.pointer(button)
    config.nDefaultButton = IDCANCEL
    config.pszFooter = 'İptal veya pencereyi kapatma paylaşımı reddeder.'
    config.pfCallback = ctypes.cast(callback, ctypes.c_void_p)
    config.cxWidth = 300
    selected = ctypes.c_int32(IDCANCEL)
    result = dialog(ctypes.byref(config), ctypes.byref(selected), None, None)
    return (result == S_OK and not invalid and selected.value == ID_CONTINUE
            and current() is True)


# @dev-id NOVA10-PROJECTMEM-371
# @purpose Native OS-controlled modal UI; no stdout, clipboard or HTML rendering.
# @contract No alternate CLI; missing common-controls v6 or any failure denies.
def show_windows_memory_review(page: MemoryReviewPage, current: Callable[[], bool]) -> bool:
    if os.name != 'nt' or not isinstance(page, MemoryReviewPage) or not callable(current):
        return False
    try:
        if current() is not True:
            return False
        with _common_controls_context():
            return _show_task_dialog(page, current)
    except Exception:
        return False
