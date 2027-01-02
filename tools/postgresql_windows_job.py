# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_job.py
# Amac: Sabit portable PostgreSQL postmaster surec agacinin sahipligi.
# Modul - Python Host | BURAK DEV STANDARD
"""Host-only Windows database lifecycle, not a worker execution capability.

Caller must own the private runtime/data roots and their host instance lease.
The stopped/running metadata checks assume no same-OS-account concurrent
writer can replace files between checks and the fixed pg_ctl call.
No service/registry, elevation, arbitrary command, external PID termination,
or real product startup authority. A failed stop never signals a replacement
PID: only this instance's own Job may be force-closed as abnormal cleanup.
"""
from contextlib import ExitStack
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path, PureWindowsPath
import re
import select
import socket
import struct
import subprocess
import tempfile
import time

from tools.portable_ollama_process import (_kernel, _ExtendedLimits, _Startup,
    _ProcessInfo, loopback_port_free)
from tools.portable_postgresql import PortablePostgreSQLInstaller, require, plain, directory
from tools.postgresql_cluster_layout import open_prepared_cluster


class _StartupEx(c.Structure):
    _fields_ = [("startup", _Startup), ("attributes", c.c_void_p)]


class _Accounting(c.Structure):
    _fields_ = [("TotalUserTime", c.c_longlong), ("TotalKernelTime", c.c_longlong),
                ("ThisPeriodTotalUserTime", c.c_longlong), ("ThisPeriodTotalKernelTime", c.c_longlong),
                ("TotalPageFaultCount", w.DWORD), ("TotalProcesses", w.DWORD),
                ("ActiveProcesses", w.DWORD), ("TotalTerminatedProcesses", w.DWORD)]


def parse_postmaster(raw, pgdata, port):
    """Bounded metadata; does not grant ownership."""
    require(type(raw) is bytes and 0 < len(raw) <= 8192, "PG_JOB_PID_FORMAT")
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError:
        require(False, "PG_JOB_PID_FORMAT")
    require(len(lines) == 8 and re.fullmatch(r"[1-9][0-9]{0,9}", lines[0]) is not None
            and re.fullmatch(r"[1-9][0-9]{0,15}", lines[2]) is not None
            and PureWindowsPath(lines[1]) == PureWindowsPath(pgdata)
            and lines[3] == str(port) and lines[5].strip() == "127.0.0.1"
            and lines[7].strip() == "ready", "PG_JOB_PID_FORMAT")
    pid = int(lines[0])
    require(pid <= 0xFFFFFFFF, "PG_JOB_PID_FORMAT")
    return pid


def port_rows(raw, port):
    """Bounded OWNER_PID IPv4 snapshot; retain all rows for exact local port."""
    require(type(raw) is bytes and 4 <= len(raw) <= 16*1024*1024,
            "PG_JOB_TCP_TABLE")
    count, = struct.unpack_from("<I", raw)
    require(len(raw) == 4 + 24*count, "PG_JOB_TCP_TABLE")
    return [(state,address,remote,owner)
            for state,address,local_port,remote,_,owner in struct.iter_unpack("<6I",raw[4:])
            if socket.ntohs(local_port & 0xFFFF)==port]


def matching_listener(raw, port, pid):
    """Exact IPv4 OWNER_PID_LISTENER snapshot. No network connection."""
    loopback = int.from_bytes(socket.inet_aton("127.0.0.1"), "little")
    return [(state,address,owner) for state,address,_,owner in port_rows(raw,port)]==[(2,loopback,pid)]


def closed_port_state(raw,port,*,bind_error):
    """Separate live socket absence from TCP's residual TIME_WAIT state.

    Never waive an active or non-loopback row, inaccessible TCP table, or
    unexplained exclusive bind error. TIME_WAIT is not a reusable port.
    The native abort already proved every owned process was drained.
    """
    require(type(bind_error) is int and 0<=bind_error<=0xFFFFFFFF,"PG_JOB_TCP_TABLE")
    rows=port_rows(raw,port)
    loopback=int.from_bytes(socket.inet_aton("127.0.0.1"),"little")
    if any(state!=11 or address!=loopback or remote!=loopback
           for state,address,remote,_ in rows):
        return "LIVE_OR_UNKNOWN"
    if bind_error==0:
        return "FREE"
    if bind_error in (10013,10048) and rows:
        return "TIME_WAIT_NOT_REUSABLE"
    return "BIND_UNEXPLAINED"


def _tcp_table(*, all_states=False):
    require(type(all_states) is bool,"PG_JOB_TCP_TABLE")
    api = c.WinDLL("iphlpapi.dll", winmode=0x800)
    call = api.GetExtendedTcpTable
    call.argtypes = [c.c_void_p, c.POINTER(w.DWORD), w.BOOL, w.ULONG, c.c_int, w.ULONG]
    call.restype = w.DWORD
    size = w.DWORD(0)
    for _ in range(4):
        require(size.value <= 16*1024*1024, "PG_JOB_TCP_TABLE")
        buf = c.create_string_buffer(size.value) if size.value else None
        capacity = size.value
        code = call(buf, c.byref(size), False, 2, 5 if all_states else 3, 0) # AF_INET, OWNER_PID_ALL/LISTENER
        if code == 0:
            require(buf is not None and size.value <= capacity and capacity >= 4, "PG_JOB_TCP_TABLE")
            count, = struct.unpack_from("<I", buf.raw)
            end = 4+24*count
            require(end <= capacity, "PG_JOB_TCP_TABLE")
            return buf.raw[:end]
        require(code == 122 and size.value > capacity, "PG_JOB_TCP_TABLE")
    require(False, "PG_JOB_TCP_TABLE")



def _exclusive_bind_error(port):
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:
            probe.bind(("127.0.0.1",port))
        except OSError as exc:
            return exc.winerror or exc.errno or 1
    return 0


def _independent_refusal_probe(port, timeout):
    """Use a distinct explicit source port; never connect a socket to itself."""
    for _ in range(8):
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            probe.bind(("127.0.0.1",0))
            if probe.getsockname()[1]==port:
                continue
            # On Windows CPython's timed connect_ex uses WSAEWOULDBLOCK
            # for both its local timeout and the initial nonblocking result.
            # Explicit Winsock readiness and SO_ERROR distinguish completion.
            probe.setblocking(False)
            result=probe.connect_ex(("127.0.0.1",port))
            if result!=10035:
                return result
            _,writable,exceptional=select.select([], [probe], [probe], timeout)
            if not writable and not exceptional:
                return 10060
            result=probe.getsockopt(socket.SOL_SOCKET,socket.SO_ERROR)
            # A zero error with only an exceptional notification is not
            # positive evidence of an accepted connection or refusal.
            if result==0 and not writable:
                return 10022
            return result
    return None


def verify_refusal_probe_control():
    """Native synthetic positive/negative control, before any database work."""
    require(os.name=="nt","PG_JOB_WINDOWS_REQUIRED")
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as target:
        target.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        target.bind(("127.0.0.1",0))
        port=target.getsockname()[1]
        # Our own bound, non-listening socket prevents other clients from
        # taking the destination; require an actual Windows refusal.
        result=_independent_refusal_probe(port,8.0)
        require(result==10061,_refusal_error("PG_QA_JOB_PROBE_CONTROL_REFUSAL",result))
        target.listen(1)
        result=_independent_refusal_probe(port,8.0)
        require(result==0,_refusal_error("PG_QA_JOB_PROBE_CONTROL_ACCEPT",result))
        target.settimeout(2.0)
        connection,_=target.accept()
        with connection:
            pass
    return "PASS"


# Only fixed Winsock status values from this controlled socket operation;
# no addresses, exception text, system state or generic integers leave QA.
_REFUSAL_STATUS_CODES=frozenset({0,10004,10013,10022,10024,10035,10036,10037,
    10038,10045,10048,10049,10050,10051,10052,10053,10054,10055,10056,
    10057,10058,10060,10061,10064,10065,10091,10092,10093})


def _refusal_error(reason,result):
    if type(result) is int and result in _REFUSAL_STATUS_CODES:
        return f"{reason},PG_DIAG_WSA_{result}"
    return reason


def verify_aborted_port(port):
    """Native test evidence after the owned Job has drained, not port reuse.

    An old two-stage test classified the bind snapshot before a separate
    one-shot TCP probe, conflating the two later failure gates. Recheck the
    strict state in one bounded interval with an independent source socket,
    and require actual refusal plus a fresh exclusive-bind/table snapshot.
    Never accept a connection, a timeout, unexplained bind or live row as
    proof. Diagnostics expose fixed error classes, not addresses or PIDs.
    """
    require(os.name=="nt" and type(port) is int and 1024<=port<=65535,
            "PG_JOB_WINDOWS_REQUIRED")
    deadline=time.monotonic()+16
    reason="PG_QA_JOB_ABORT_BIND_UNEXPLAINED"
    while time.monotonic()<deadline:
        bind_error=_exclusive_bind_error(port)
        state=closed_port_state(_tcp_table(all_states=True),port,bind_error=bind_error)
        if state not in ("FREE","TIME_WAIT_NOT_REUSABLE"):
            reason="PG_QA_JOB_ABORT_"+state
        else:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                break
            # Do not repeatedly cancel a valid Windows connect before
            # the TCP stack has time to finish its refusal handshake.
            result=_independent_refusal_probe(port,min(8.0,remaining))
            if result==0:
                require(False,"PG_QA_JOB_ABORT_CONNECT_ACCEPTED")
            if result==10061:
                # Fresh independently measured state after the probe closes,
                # not a fabricated bind_error=0. TIME_WAIT never means reusable.
                post_bind=_exclusive_bind_error(port)
                after=closed_port_state(_tcp_table(all_states=True),port,bind_error=post_bind)
                if after in ("FREE","TIME_WAIT_NOT_REUSABLE"):
                    return after
                reason="PG_QA_JOB_ABORT_POST_"+after
            elif result is None:
                reason="PG_QA_JOB_ABORT_PROBE_SOURCE"
            elif result==10060:
                reason=_refusal_error("PG_QA_JOB_ABORT_CONNECT_TIMEOUT",result)
            else:
                reason=_refusal_error("PG_QA_JOB_ABORT_CONNECT_ERROR",result)
        time.sleep(min(.1,max(0,deadline-time.monotonic())))
    require(False,reason)


def _native_kernel():
    k = _kernel()
    size = c.c_size_t
    signatures = {
        "InitializeProcThreadAttributeList": ([c.c_void_p,w.DWORD,w.DWORD,c.POINTER(size)], w.BOOL),
        "UpdateProcThreadAttribute": ([c.c_void_p,w.DWORD,size,c.c_void_p,size,c.c_void_p,c.c_void_p], w.BOOL),
        "DeleteProcThreadAttributeList": ([c.c_void_p], None),
        "GetExitCodeProcess": ([w.HANDLE,c.POINTER(w.DWORD)],w.BOOL),
        "OpenProcess": ([w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
        "IsProcessInJob": ([w.HANDLE,w.HANDLE,c.POINTER(w.BOOL)],w.BOOL),
        "QueryFullProcessImageNameW": ([w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)],w.BOOL),
        "QueryInformationJobObject": ([w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.c_void_p],w.BOOL),
        "TerminateJobObject": ([w.HANDLE,w.UINT],w.BOOL),
    }
    for name,(args,result) in signatures.items():
        fn=getattr(k,name)
        fn.argtypes,fn.restype=args,result
    return k


def _fixed_environment(binary, root):
    k=c.WinDLL("kernel32.dll",winmode=0x800)
    get_dir=k.GetSystemWindowsDirectoryW
    get_dir.argtypes=[w.LPWSTR,w.UINT]
    get_dir.restype=w.UINT
    buf=c.create_unicode_buffer(32768)
    count=get_dir(buf,len(buf))
    require(0<count<len(buf),"PG_JOB_SYSTEM_ROOT")
    system=Path(buf.value)
    require(system.is_absolute() and (system/"System32").is_dir(), "PG_JOB_SYSTEM_ROOT")
    return {"SystemRoot":str(system),"WINDIR":str(system),"SystemDrive":system.drive,
            "PATH":os.pathsep.join((str(binary),str(system/"System32"))),
            "TEMP":str(root),"TMP":str(root),"LC_ALL":"C","PGCLIENTENCODING":"UTF8"}


def _member(k,job,handle):
    value=w.BOOL()
    return bool(k.IsProcessInJob(handle,job,c.byref(value)) and value.value)


def _run_owned_command(k,job,binary,root,environment,args):
    """Internal fixed PostgreSQL child launch. Callers validate exact argv."""
    require(args[0] in ("pg_ctl","initdb"),"PG_JOB_COMMAND")
    import msvcrt
    exe=binary/(args[0]+".exe")
    plain(exe)
    # PostgreSQL's Windows restricted-token child uses STARTF_USESTDHANDLES.
    # Supply exactly two valid private file handles (never pipe EOF or
    # arbitrary ambient stdio). The Job handle itself is non-inheritable.
    with tempfile.TemporaryFile(dir=root) as inp, tempfile.TemporaryFile(dir=root) as out:
        handles=(w.HANDLE*2)(msvcrt.get_osfhandle(inp.fileno()),msvcrt.get_osfhandle(out.fileno()))
        size=c.c_size_t()
        k.InitializeProcThreadAttributeList(None,2,0,c.byref(size))
        require(0<size.value<=65536,"PG_JOB_ATTRIBUTES")
        storage=c.create_string_buffer(size.value)
        require(k.InitializeProcThreadAttributeList(storage,2,0,c.byref(size)),"PG_JOB_ATTRIBUTES")
        pi=_ProcessInfo()
        try:
            jobs=(w.HANDLE*1)(job)
            # Windows 10/Server 2016+: assignment during process creation,
            # membership checked while the initial thread is suspended.
            require(k.UpdateProcThreadAttribute(storage,0,0x0002000D,jobs,c.sizeof(jobs),None,None),
                    "PG_JOB_ATTRIBUTE_BIND")
            startup=_StartupEx()
            startup.startup.cb=c.sizeof(startup)
            startup.attributes=c.cast(storage,c.c_void_p)
            startup.startup.dwFlags=0x100 # STARTF_USESTDHANDLES
            startup.startup.hStdInput=handles[0]
            startup.startup.hStdOutput=handles[1]
            startup.startup.hStdError=handles[1]
            cmd=c.create_unicode_buffer(subprocess.list2cmdline([str(exe),*args[1:]]))
            block=c.create_unicode_buffer("\0".join(f"{key}={value}" for key,value in
                     sorted(environment.items(),key=lambda item:item[0].casefold()))+"\0\0")
            try:
                for handle in handles:os.set_handle_inheritable(handle,True)
                require(k.UpdateProcThreadAttribute(storage,0,0x00020002,handles,c.sizeof(handles),None,None),
                        "PG_JOB_STDIO_BIND")
                require(k.CreateProcessW(str(exe),cmd,None,None,True,
                        0x00080000|0x00000004|0x00000400|0x08000000,block,str(binary),
                        c.cast(c.byref(startup),c.POINTER(_Startup)),c.byref(pi)),"PG_JOB_CTL_START")
            finally:
                for handle in handles:os.set_handle_inheritable(handle,False)
            if not _member(k,job,pi.hProcess):
                # Only the original newly created suspended handle is used.
                require(k.TerminateProcess(pi.hProcess,1) and
                        k.WaitForSingleObject(pi.hProcess,10000)==0,"PG_JOB_CTL_UNBOUND_CLEANUP")
                require(False,"PG_JOB_CTL_MEMBERSHIP")
            require(k.ResumeThread(pi.hThread)!=0xFFFFFFFF,"PG_JOB_CTL_RESUME")
            require(k.WaitForSingleObject(pi.hProcess,70000)==0,"PG_JOB_CTL_TIMEOUT")
            code=w.DWORD()
            require(k.GetExitCodeProcess(pi.hProcess,c.byref(code)) and code.value==0,
                    "PG_JOB_CTL_EXIT")
        finally:
            if pi.hThread:k.CloseHandle(pi.hThread)
            if pi.hProcess:k.CloseHandle(pi.hProcess)
            k.DeleteProcThreadAttributeList(storage)


class WindowsPostgresJob:
    """Retain the dedicated Job and original postmaster handle through stop."""

    def __init__(self, app_root, prepared, port):
        require(os.name=="nt","PG_JOB_WINDOWS_REQUIRED")
        require(type(port) is int and 1024<=port<=65535,"PG_JOB_PORT")
        self._job=None
        self._postmaster=None
        self._pid=None
        self._prepared=prepared
        self.port=port
        from tools.postgresql_windows_private_root import private_root_lease
        self._leases=ExitStack()
        self._installer=PortablePostgreSQLInstaller(app_root)
        try:
            # Lock order is immutable runtime then isolated data root.
            base=self._installer.base
            require(prepared.root != base and prepared.root not in base.parents and
                    base not in prepared.root.parents,"PG_JOB_CLUSTER")
            self._leases.enter_context(private_root_lease(base))
            self._leases.enter_context(private_root_lease(prepared.root))
            installed=self._installer.verify()
            self._binary=installed.binary_dir
            require(open_prepared_cluster(prepared.root)==prepared and
                    prepared.read_bootstrap(), "PG_JOB_CLUSTER")
            require(loopback_port_free(port),"PG_JOB_PORT_BUSY")
            self._start_args=tuple(prepared.start_args(port,windows=True))
            self._stop_args=("pg_ctl","-D",str(prepared.pgdata),"-m","fast","-w","stop")
            self._env=_fixed_environment(self._binary,prepared.root)
            self._k=_native_kernel()
            k=self._k
            self._job=k.CreateJobObjectW(None,None)
            require(bool(self._job),"PG_JOB_CREATE")
            limits=_ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE, no breakaway
            require(k.SetInformationJobObject(self._job,9,c.byref(limits),c.sizeof(limits)),"PG_JOB_LIMITS")
            self._ctl(self._start_args)
            self._pid=self._read_pid()
            self._postmaster=k.OpenProcess(0x00101000,False,self._pid) # SYNCHRONIZE | QUERY_LIMITED
            require(bool(self._postmaster),"PG_JOB_HANDLE")
            self.assert_running()
        except BaseException:
            self.abort()
            raise

    def _member(self, handle):
        return _member(self._k,self._job,handle)

    def _ctl(self, args):
        # Call sites are fixed start_args and verified graceful stop.
        require(tuple(args) in (self._start_args,self._stop_args),"PG_JOB_COMMAND")
        _run_owned_command(self._k,self._job,self._binary,self._prepared.root,self._env,args)

    def _read_pid(self):
        directory(self._prepared.pgdata)
        path=self._prepared.pgdata/"postmaster.pid"
        plain(path)
        require(path.is_file(),"PG_JOB_PID_FORMAT")
        with path.open("rb") as stream:
            return parse_postmaster(stream.read(8193),self._prepared.pgdata,self.port)

    def assert_running(self):
        k=self._k
        require(bool(self._job and self._postmaster) and
                k.WaitForSingleObject(self._postmaster,0)==258 and self._member(self._postmaster),
                "PG_JOB_CUSTODY")
        path=c.create_unicode_buffer(32768)
        size=w.DWORD(len(path))
        require(k.QueryFullProcessImageNameW(self._postmaster,0,path,c.byref(size)) and
                Path(path.value)==self._binary/"postgres.exe","PG_JOB_IMAGE")
        require(self._read_pid()==self._pid and matching_listener(_tcp_table(),self.port,self._pid)
                and k.WaitForSingleObject(self._postmaster,0)==258,"PG_JOB_LISTENER")

    def assert_workspace_target(self, prepared):
        """The currently owned cluster must be the host's exact prepared target."""
        require(prepared == self._prepared, "PG_JOB_CLUSTER")
        self.assert_running()
        return self._binary

    def _active(self):
        row=_Accounting()
        require(self._k.QueryInformationJobObject(self._job,1,c.byref(row),c.sizeof(row),None),
                "PG_JOB_QUERY")
        return row.ActiveProcesses

    def _drain(self):
        deadline=time.monotonic()+10
        while self._active():
            require(time.monotonic()<deadline,"PG_JOB_DRAIN")
            time.sleep(.05)

    def _release(self):
        if self._postmaster:
            self._k.CloseHandle(self._postmaster)
            self._postmaster=None
        if self._job:
            self._k.CloseHandle(self._job)
            self._job=None
        self._leases.close()

    def stop(self):
        require(bool(self._job),"PG_JOB_NOT_RUNNING")
        try:
            self.assert_running() # refuse stale/mismatched pid or external listener
            require(self._installer.verify().binary_dir==self._binary,"PG_JOB_IMAGE")
            self.assert_running()
            self._ctl(self._stop_args)
            require(self._k.WaitForSingleObject(self._postmaster,10000)==0,"PG_JOB_STOP_WAIT")
            self._drain()
            self._prepared.verify_stopped()
            self._release()
        except BaseException:
            self.abort()
            raise

    def abort(self):
        """Abnormal cleanup of our job only; never removes a pidfile."""
        if not self._job:
            self._release()
            return
        try:
            if self._active():
                require(self._k.TerminateJobObject(self._job,1),"PG_JOB_TERMINATE")
                self._drain()
            if self._postmaster:
                require(self._k.WaitForSingleObject(self._postmaster,10000)==0,"PG_JOB_ABORT_WAIT")
        finally:
            self._release()
