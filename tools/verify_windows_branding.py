# Dosya Yolu: REPO_ROOT/tools/verify_windows_branding.py
# Amac: Gercek native EXE kaynagi, yan ikon ve tepsi sinifi kimligini dogrula.
# Modul - Python QA | Version: 0.1.0
# Bagimli Oldugu Katman: Windows SDK | QA

"""Verify native icon pixels against the portable sidecar; no desktop edits."""
import ctypes as C
from ctypes import wintypes as W
import hashlib
import os
from pathlib import Path
import struct

SIZES = (16,20,24,32,40,48,64,128,256)


def check_ico(data):
    if len(data)<6 or struct.unpack_from("<HHH",data)!=(0,1,len(SIZES)):
        raise ValueError("QA_BRAND_ICO_HEADER")
    seen=[]
    intervals=[]
    for i in range(len(SIZES)):
        width,height,_,reserved,planes,bits,size,offset=struct.unpack_from("<BBBBHHII",data,6+i*16)
        width,height=width or 256,height or 256
        if (width!=height or reserved or planes not in (0,1) or bits not in (0,32)
                or offset<6+16*len(SIZES) or size<33 or offset+size>len(data)):
            raise ValueError("QA_BRAND_ICO_ENTRY")
        item=data[offset:offset+size]
        if item[:8]!=b"\x89PNG\r\n\x1a\n" or item[12:16]!=b"IHDR" or struct.unpack_from(">II",item,16)!=(width,height):
            raise ValueError("QA_BRAND_ICO_FRAME")
        seen.append(width);intervals.append((offset,offset+size))
    if sorted(seen)!=list(SIZES) or any(a[1]>b[0] for a,b in zip(sorted(intervals),sorted(intervals)[1:])):
        raise ValueError("QA_BRAND_ICO_OVERLAP")
    return tuple(sorted(seen))


def _api(dll,name,restype,*argtypes):
    function=getattr(dll,name)
    function.restype,function.argtypes=restype,argtypes
    return function


def _require(value,code):
    if not value:
        raise RuntimeError("QA_DESKTOP_BRAND_"+code)


def _render_icon(user32,gdi,icon,width,height):
    """Draw at a single known size into an initialized top-down 32-bit DIB."""
    class InfoHeader(C.Structure):
        _fields_=[("size",W.DWORD),("width",W.LONG),("height",W.LONG),
                  ("planes",W.WORD),("bit_count",W.WORD),("compression",W.DWORD),
                  ("size_image",W.DWORD),("x",W.LONG),("y",W.LONG),
                  ("used",W.DWORD),("important",W.DWORD)]
    header=InfoHeader(C.sizeof(InfoHeader),width,-height,1,32,0,width*height*4,0,0,0,0)
    dc=_api(gdi,"CreateCompatibleDC",W.HDC,W.HDC)(None)
    _require(dc,"DC")
    bitmap=old=None
    try:
        pixels=C.c_void_p()
        bitmap=_api(gdi,"CreateDIBSection",W.HANDLE,W.HDC,C.POINTER(InfoHeader),W.UINT,
                    C.POINTER(C.c_void_p),W.HANDLE,W.DWORD)(dc,C.byref(header),0,C.byref(pixels),None,0)
        _require(bitmap and pixels.value,"DIB")
        old=_api(gdi,"SelectObject",W.HANDLE,W.HDC,W.HANDLE)(dc,bitmap)
        _require(old and old!=C.c_void_p(-1).value,"SELECT")
        C.memset(pixels,0,width*height*4)
        draw=_api(user32,"DrawIconEx",W.BOOL,W.HDC,C.c_int,C.c_int,W.HANDLE,C.c_int,C.c_int,
                  W.UINT,W.HANDLE,W.UINT)
        _require(draw(dc,0,0,icon,width,height,0,None,3),"DRAW")
        _api(gdi,"GdiFlush",W.BOOL)()
        result=C.string_at(pixels,width*height*4)
        _require(any(result),"EMPTY")
        return result
    finally:
        if old and old!=C.c_void_p(-1).value:
            _api(gdi,"SelectObject",W.HANDLE,W.HDC,W.HANDLE)(dc,old)
        if bitmap:
            _api(gdi,"DeleteObject",W.BOOL,W.HANDLE)(bitmap)
        _api(gdi,"DeleteDC",W.BOOL,W.HDC)(dc)


def verify_pe_branding(exe, hwnd=None):
    _require(os.name=="nt","WINDOWS")
    exe=Path(exe).resolve(strict=True)
    icon_file=exe.with_suffix(".ico")
    svg_file=exe.with_suffix(".svg")
    icon_data=icon_file.read_bytes()
    frames=check_ico(icon_data)
    svg=svg_file.read_bytes()
    _require(svg.startswith(b"<svg") and b"<title id=\"title\">Nova10</title>" in svg,"SVG")
    u=C.WinDLL("user32",use_last_error=True)
    s=C.WinDLL("shell32",use_last_error=True)
    g=C.WinDLL("gdi32",use_last_error=True)
    metrics=_api(u,"GetSystemMetrics",C.c_int,C.c_int)
    width,height=metrics(49),metrics(50)
    _require(16<=width<=96 and 16<=height<=96,"SIZE")
    extract=_api(s,"ExtractIconExW",W.UINT,W.LPCWSTR,C.c_int,C.POINTER(W.HANDLE),C.POINTER(W.HANDLE),W.UINT)
    _require(extract(str(exe),-1,None,None,0)==1,"RESOURCE_GROUP")
    embedded=W.HANDLE()
    side=None
    try:
        _require(extract(str(exe),0,None,C.byref(embedded),1)==1 and embedded.value,"EXTRACT")
        side=_api(u,"LoadImageW",W.HANDLE,W.HINSTANCE,W.LPCWSTR,W.UINT,C.c_int,C.c_int,W.UINT)(
            None,str(icon_file),1,width,height,0x10)
        _require(side,"SIDECAR_LOAD")
        expected=_render_icon(u,g,side,width,height)
        actual=_render_icon(u,g,embedded.value,width,height)
        _require(actual==expected,"PE_PIXEL_MISMATCH")
        generic=_api(u,"LoadIconW",W.HANDLE,W.HINSTANCE,C.c_void_p)(None,C.c_void_p(32512))
        _require(generic and _render_icon(u,g,generic,width,height)!=actual,"GENERIC_ICON")
        result={"pe_embedded":"PASS","sidecar_match":"PASS","not_generic":"PASS",
                "frames":list(frames),"ico_sha256":hashlib.sha256(icon_data).hexdigest(),
                "svg_sha256":hashlib.sha256(svg).hexdigest()}
        if hwnd is not None:
            class_icon=_api(u,"GetClassLongPtrW",C.c_void_p,W.HWND,C.c_int)(hwnd,-14)
            _require(class_icon and _render_icon(u,g,class_icon,width,height)==actual,"TRAY_CLASS_PIXEL")
            result["tray_class_match"]="PASS"
        return result
    finally:
        if side:
            _api(u,"DestroyIcon",W.BOOL,W.HANDLE)(side)
        if embedded.value:
            _api(u,"DestroyIcon",W.BOOL,W.HANDLE)(embedded.value)
