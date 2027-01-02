# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_private_root.py
# Amac: PostgreSQL icin yeni Windows private kok ve handle/lease sahipligi.
# Modul - Python Host | BURAK DEV STANDARD
"""Native directory custody for trusted application-owned parent paths.

New direct children receive protected current-user/SYSTEM-only ACLs at
creation. Existing roots are inspected by handle, never repaired. Caller
still owns the trusted ancestor path and must exclude same-account writers;
this is not application identity or an AppContainer boundary.
"""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import re
import struct

from tools.portable_postgresql import PortablePostgreSQLError, directory, plain, require
from tools.runtime_instance_lock import hold_runtime_instance, RuntimeInstanceBusyError, LOCK_FILE_NAME

SYSTEM_SID="S-1-5-18"
FULL_ACCESS=0x001F01FF
CHILD_NAMES=frozenset({"postgresql","cluster-fixture","job-abort-fixture","cluster","Nova10-PostgreSQL-QA"})


class _SecurityAttributes(c.Structure):
    _fields_=[("nLength",w.DWORD),("lpSecurityDescriptor",c.c_void_p),("bInheritHandle",w.BOOL)]


class _AclSize(c.Structure):
    _fields_=[("AceCount",w.DWORD),("AclBytesInUse",w.DWORD),("AclBytesFree",w.DWORD)]


class _FileInformation(c.Structure):
    _fields_=[("attributes",w.DWORD),("created",w.FILETIME),("accessed",w.FILETIME),
              ("written",w.FILETIME),("volume",w.DWORD),("size_high",w.DWORD),
              ("size_low",w.DWORD),("links",w.DWORD),("index_high",w.DWORD),("index_low",w.DWORD)]


def valid_user_sid(sid):
    # Native TokenUser only; never substitute a user-supplied SID or group.
    return (type(sid) is str and re.fullmatch(
        r"S-1-(?:5-21(?:-[0-9]{1,10}){4}|12-1(?:-[0-9]{1,10}){4})",sid) is not None
        and all(int(x)<=0xFFFFFFFF for x in sid.split("-")[1:]))


def validate_acl(owner, user, control, aces):
    require(valid_user_sid(user) and owner==user, "PG_ROOT_OWNER")
    require(type(control) is int and control&0x1000 and control&0x0004,
            "PG_ROOT_DACL_PROTECTED")
    expected={(0,3,FULL_ACCESS,user),(0,3,FULL_ACCESS,SYSTEM_SID)}
    require(type(aces) is list and len(aces)==2 and all(type(row) is tuple and len(row)==4 and
            type(row[0]) is int and type(row[1]) is int and type(row[2]) is int and
            type(row[3]) is str for row in aces) and set(aces)==expected,
            "PG_ROOT_DACL_EXACT")


def _api():
    require(os.name=="nt","PG_ROOT_WINDOWS_REQUIRED")
    k=c.WinDLL("kernel32.dll",use_last_error=True,winmode=0x800)
    a=c.WinDLL("advapi32.dll",use_last_error=True,winmode=0x800)
    ptr=c.c_void_p
    specs=(
        (k,"GetCurrentProcess",w.HANDLE,[]),
        (k,"CloseHandle",w.BOOL,[w.HANDLE]),
        (k,"LocalFree",ptr,[ptr]),
        (k,"CreateDirectoryW",w.BOOL,[w.LPCWSTR,c.POINTER(_SecurityAttributes)]),
        (k,"CreateFileW",w.HANDLE,[w.LPCWSTR,w.DWORD,w.DWORD,ptr,w.DWORD,w.DWORD,w.HANDLE]),
        (k,"GetFileInformationByHandle",w.BOOL,[w.HANDLE,c.POINTER(_FileInformation)]),
        (a,"OpenProcessToken",w.BOOL,[w.HANDLE,w.DWORD,c.POINTER(w.HANDLE)]),
        (a,"GetTokenInformation",w.BOOL,[w.HANDLE,c.c_int,ptr,w.DWORD,c.POINTER(w.DWORD)]),
        (a,"ConvertSidToStringSidW",w.BOOL,[ptr,c.POINTER(w.LPWSTR)]),
        (a,"ConvertStringSecurityDescriptorToSecurityDescriptorW",w.BOOL,[w.LPCWSTR,w.DWORD,c.POINTER(ptr),ptr]),
        (a,"GetSecurityInfo",w.DWORD,[w.HANDLE,c.c_int,w.DWORD,c.POINTER(ptr),ptr,c.POINTER(ptr),ptr,c.POINTER(ptr)]),
        (a,"GetSecurityDescriptorControl",w.BOOL,[ptr,c.POINTER(w.WORD),c.POINTER(w.DWORD)]),
        (a,"GetAclInformation",w.BOOL,[ptr,ptr,w.DWORD,c.c_int]),
        (a,"GetAce",w.BOOL,[ptr,w.DWORD,c.POINTER(ptr)]),
        (a,"IsValidSid",w.BOOL,[ptr]),
        (a,"GetLengthSid",w.DWORD,[ptr]),
    )
    for dll,name,restype,argtypes in specs:
        f=getattr(dll,name);f.restype=restype;f.argtypes=argtypes
    return k,a


def _sid(k,a,ptr):
    text=w.LPWSTR()
    require(bool(ptr) and a.IsValidSid(ptr) and a.ConvertSidToStringSidW(ptr,c.byref(text)),
            "PG_ROOT_SID")
    try:
        return text.value
    finally:
        k.LocalFree(c.cast(text,c.c_void_p))


def current_user_sid():
    k,a=_api()
    token=w.HANDLE();size=w.DWORD()
    require(a.OpenProcessToken(k.GetCurrentProcess(),8,c.byref(token)),"PG_ROOT_TOKEN")
    try:
        a.GetTokenInformation(token,1,None,0,c.byref(size))
        require(0<size.value<=4096,"PG_ROOT_TOKEN")
        buf=c.create_string_buffer(size.value)
        require(a.GetTokenInformation(token,1,buf,size,c.byref(size)),"PG_ROOT_TOKEN")
        sid=_sid(k,a,c.cast(buf,c.POINTER(c.c_void_p))[0])
        require(valid_user_sid(sid),"PG_ROOT_OWNER")
        return sid
    finally:
        k.CloseHandle(token)


def _read_acl(k,a,handle,user):
    owner=c.c_void_p();acl=c.c_void_p();sd=c.c_void_p()
    try:
        require(a.GetSecurityInfo(handle,1,5,c.byref(owner),None,c.byref(acl),None,c.byref(sd))==0,
                "PG_ROOT_SECURITY_INFO")
        require(bool(sd.value and owner.value and acl.value),"PG_ROOT_DACL_EXACT")
        control=w.WORD();revision=w.DWORD()
        require(a.GetSecurityDescriptorControl(sd,c.byref(control),c.byref(revision)),
                "PG_ROOT_DACL_PROTECTED")
        size=_AclSize()
        require(a.GetAclInformation(acl,c.byref(size),c.sizeof(size),2) and
                size.AceCount==2 and 8<size.AclBytesInUse<=4096,"PG_ROOT_DACL_EXACT")
        aces=[]
        for index in range(2):
            ace=c.c_void_p()
            require(a.GetAce(acl,index,c.byref(ace)) and bool(ace.value),"PG_ROOT_DACL_EXACT")
            kind,flags,length,mask=struct.unpack("<BBHI",c.string_at(ace,8))
            require(kind==0 and 16<=length<=size.AclBytesInUse,"PG_ROOT_DACL_EXACT")
            sidptr=ace.value+8
            require(a.IsValidSid(sidptr) and a.GetLengthSid(sidptr)==length-8,"PG_ROOT_DACL_EXACT")
            aces.append((kind,flags,mask,_sid(k,a,sidptr)))
        validate_acl(_sid(k,a,owner),user,control.value,aces)
    finally:
        if sd.value:k.LocalFree(sd)


def _local_directory(path):
    path=Path(path)
    require(path.is_absolute() and re.fullmatch(r"[A-Za-z]:",path.drive) is not None and
            ".." not in path.parts,"PG_ROOT_PATH")
    directory(path)
    return path


class PrivateDirectory:
    def __init__(self,path):
        require(os.name=="nt","PG_ROOT_WINDOWS_REQUIRED")
        self.path=_local_directory(path)
        self._k,self._a=_api()
        self._handle=self._k.CreateFileW(str(self.path),0x20000|0x80,3,None,3,
                                        0x02000000|0x00200000,None)
        if not self._handle or self._handle==c.c_void_p(-1).value:
            self._handle=None
            require(False,"PG_ROOT_OPEN")
        try:
            info=_FileInformation()
            require(self._k.GetFileInformationByHandle(self._handle,c.byref(info)) and
                    info.attributes&0x10 and not info.attributes&0x400,"PG_ROOT_PATH")
            _read_acl(self._k,self._a,self._handle,current_user_sid())
        except BaseException:
            self.close()
            raise

    def close(self):
        if self._handle:
            self._k.CloseHandle(self._handle)
            self._handle=None

    def __enter__(self):return self
    def __exit__(self,*_):self.close()


def create_private_directory(parent,name):
    require(os.name=="nt","PG_ROOT_WINDOWS_REQUIRED")
    require(type(name) is str and name in CHILD_NAMES,"PG_ROOT_CHILD")
    parent=_local_directory(parent)
    path=parent/name
    plain(path)
    require(not path.exists(),"PG_ROOT_EXISTS")
    user=current_user_sid()
    sddl=f"O:{user}D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{user})"
    k,a=_api();sd=c.c_void_p()
    require(a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl,1,c.byref(sd),None),
            "PG_ROOT_DESCRIPTOR")
    try:
        attrs=_SecurityAttributes(c.sizeof(_SecurityAttributes),sd,False)
        # CREATE_DIRECTORY only: existing directories are never re-ACLed.
        require(k.CreateDirectoryW(str(path),c.byref(attrs)),"PG_ROOT_CREATE")
    finally:
        k.LocalFree(sd)
    with PrivateDirectory(path):
        pass
    return path


@contextmanager
def private_root_lease(path):
    """Keep protected native directory handle and exclusive existing OS lock."""
    with PrivateDirectory(path) as protected:
        lock=protected.path/LOCK_FILE_NAME
        plain(lock)
        require(not lock.exists() or lock.is_file() and lock.stat().st_size==0,"PG_ROOT_LOCK_FORMAT")
        try:
            with hold_runtime_instance(protected.path):
                yield protected
        except RuntimeInstanceBusyError:
            raise PortablePostgreSQLError("PG_ROOT_LEASE_BUSY") from None
