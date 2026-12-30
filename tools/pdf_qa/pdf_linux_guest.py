# Dosya Yolu: REPO_ROOT/tools/pdf_qa/pdf_linux_guest.py
# Amac: Sabit PDF parser için Linux Landlock+seccomp sentetik aday testi.
# Modul - Python QA | BURAK DEV STANDARD
"""Trusted launcher, explicit QA fixture only. Not a product admission route."""
import ctypes as C
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import socket
import sys
import sysconfig

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"pypdf.whl"))
sys.path.insert(0, str(ROOT))
from pdf_text_worker import extract_pdf
# Preload trusted parser before any untrusted input. Do not load arbitrary code.
from pypdf import PdfReader, filters  # noqa: F401
import encodings.cp1252  # noqa: F401
import encodings.utf_16_be  # noqa: F401

FIXTURE_SHA = "f2c5aadf2b53ee2a80758bc79982eaf4bc3b7b43340dfefded425103d205172b"
libc = C.CDLL(None, use_errno=True)
libc.syscall.restype = C.c_long
SCMP = C.CDLL("libseccomp.so.2",use_errno=True)
SCMP.seccomp_init.argtypes=[C.c_uint32]
SCMP.seccomp_init.restype=C.c_void_p
SCMP.seccomp_syscall_resolve_name.argtypes=[C.c_char_p]
SCMP.seccomp_syscall_resolve_name.restype=C.c_int
SCMP.seccomp_rule_add.argtypes=[C.c_void_p,C.c_uint32,C.c_int,C.c_uint]
SCMP.seccomp_rule_add.restype=C.c_int
SCMP.seccomp_load.argtypes=[C.c_void_p]
SCMP.seccomp_load.restype=C.c_int
SCMP.seccomp_release.argtypes=[C.c_void_p]


class Ruleset(C.Structure):
    _fields_=[("fs",C.c_uint64),("net",C.c_uint64)]


class PathRule(C.Structure):
    # Linux UAPI landlock_path_beneath_attr is packed (u64 + s32).
    # Python 3.14 requires explicit layout when using _pack_ on Linux.
    _layout_="ms"
    _pack_=1
    _fields_=[("access",C.c_uint64),("parent_fd",C.c_int32)]


def need(condition, code):
    if not condition:
        raise SystemExit(code)


def limit_and_cage():
    need(platform.machine()=="x86_64" and os.geteuid()!=0,20)
    need(C.sizeof(PathRule)==12 and PathRule.parent_fd.offset==8,20)
    # Only this fixed x86_64 native child, no caller syscall numbers or paths.
    abi=libc.syscall(444,C.c_void_p(),C.c_size_t(0),C.c_uint(1))
    need(abi>=4,21)
    need(libc.prctl(38,1,0,0,0)==0 and libc.prctl(39,0,0,0,0)==1,22)
    need(libc.prctl(4,0,0,0,0)==0,23)
    for kind, cap in ((resource.RLIMIT_AS,256*1024**2),(resource.RLIMIT_CPU,5),
                      (resource.RLIMIT_NOFILE,32),(resource.RLIMIT_CORE,0)):
        resource.setrlimit(kind,(cap,cap))
    attrs=Ruleset((1<<15)-1 | ((1<<15) if abi>=5 else 0),3)
    ruleset=libc.syscall(444,C.byref(attrs),C.sizeof(attrs),0)
    need(ruleset>=0,24)
    try:
        # Read-only exact interpreter standard library and the pinned wheel, not
        # the parent stage, user's home, application runtime, or document path.
        stdlib=Path(sysconfig.get_path("stdlib")).resolve(strict=True)
        paths=((stdlib,(1<<2)|(1<<3)),(ROOT/"pypdf.whl",1<<2),
               (ROOT/"pdf_text_worker.py",1<<2))
        for path,access in paths:
            fd=os.open(path,os.O_PATH|os.O_CLOEXEC)
            try:
                rule=PathRule(access,fd)
                need(libc.syscall(445,ruleset,1,C.byref(rule),0)==0,25)
            finally:
                os.close(fd)
        need(libc.syscall(446,ruleset,0)==0,26)
    finally:
        os.close(ruleset)

    # Deny by default; only operations needed by fixed CPython/Flate/PDF
    # processing. No network, fork/clone/exec, ptrace, mount, or io_uring.
    context=SCMP.seccomp_init(0x00050000|errno.EPERM)
    need(bool(context),27)
    try:
        allowed=("read","write","readv","writev","close","fstat","newfstatat","statx",
                 "lseek","pread64","openat","getdents64","readlink","readlinkat","access",
                 "faccessat","faccessat2","getcwd","mmap","mprotect","munmap","madvise",
                 "brk","fcntl","ioctl","getrandom","clock_gettime","futex","rt_sigaction",
                 "rt_sigprocmask","rt_sigreturn","exit","exit_group","getpid","gettid",
                 "sched_yield","uname","getuid","geteuid","getgid","getegid","sigaltstack")
        for name in allowed:
            number=SCMP.seccomp_syscall_resolve_name(name.encode("ascii"))
            need(number>=0 and SCMP.seccomp_rule_add(context,0x7fff0000,number,0)==0,28)
        need(SCMP.seccomp_load(context)==0,29)
    finally:
        SCMP.seccomp_release(context)
    return abi


def denied(path, mode):
    try:
        with path.open(mode):
            pass
    except OSError:
        return True
    return False


def main():
    need(sys.platform=="linux" and len(sys.argv)==1,30)
    need((ROOT/"outside.txt").read_bytes()==b"synthetic host sentinel",31)
    abi=limit_and_cage()
    need(denied(ROOT/"outside.txt","rb") and denied(ROOT/"never-created.txt","xb")
         and denied(ROOT/"pdf_text_worker.py","rb+")
         and denied(ROOT.parent/"fixture.pdf","rb"),32)
    try:
        s=socket.socket()
    except OSError:
        pass
    else:
        s.close()
        raise SystemExit(33)
    # Check the kernel directly (fixed x86_64 fork number), avoiding a
    # language-wrapper warning that could obscure native denial evidence.
    C.set_errno(0)
    pid=libc.syscall(57)
    if pid==0:
        os._exit(91)
    if pid>0:
        os.waitpid(pid,0)
        raise SystemExit(34)
    need(pid==-1 and C.get_errno()==errno.EPERM,34)
    try:
        os.execve("/bin/true",["true"],{})
    except OSError as exc:
        need(exc.errno==errno.EPERM,34)
    else:
        raise SystemExit(34)
    data=sys.stdin.buffer.read(16*1024*1024+1)
    need(hashlib.sha256(data).hexdigest()==FIXTURE_SHA,35)
    result=extract_pdf(data)
    need(result["page_count"]==3 and result["text_pages"]==2
         and result["pages"][0]["text"].strip()=="OEM 9807289880"
         and result["pages"][1]["text"].strip()=="OEM 1610428480"
         and result["pages"][2]["state"]=="no_extractable_text",36)
    print(json.dumps({"schema":"nova10.pdf-native-linux-qa.v1","source_sha256":FIXTURE_SHA,
                      "pages":3,"text_pages":2,"ocr":False,"readonly":True,
                      "outside_denied":True,"socket_denied":True,"descendant_denied":True,
                      "landlock_abi":abi,"product_authority":False},sort_keys=True))


if __name__=="__main__":
    main()
