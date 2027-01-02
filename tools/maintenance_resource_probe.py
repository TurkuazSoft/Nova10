# Dosya Yolu: REPO_ROOT/tools/maintenance_resource_probe.py
# Amac: Gozcu icin gercek yerel host toplamlari; process/listener/harici arac yok
# Modul - Python Tool | Version: 0.1.0
"""Only aggregate OS counters and the trusted data-root's filesystem size.

Keep this probe independent from the full GPU/resource inventory: that
adapter may invoke a GPU command, which this read-only scope does not need.
No optional global package is required on either native Windows or Linux.
"""
import ctypes
from pathlib import Path
import os
import shutil
import sys
import time

from services.owner_maintenance import MaintenanceMetrics,MIB


def _linux_cpu():
    with open("/proc/stat","rb") as stream:row=stream.readline(4096).split()
    if not 9<=len(row)<=11 or row[0]!=b"cpu":raise ValueError("MAINTENANCE_CPU_INVALID")
    values=[int(x) for x in row[1:]]
    if any(not 0<=v<2**63 for v in values):raise ValueError("MAINTENANCE_CPU_INVALID")
    # Linux guest times are already folded into user/nice. Don't count twice.
    return sum(values[:8]),values[3]+values[4]


def _linux_memory():
    with open("/proc/meminfo","rb") as stream:raw=stream.read(65537)
    if len(raw)>65536:raise ValueError("MAINTENANCE_MEMORY_INVALID")
    totals={}
    for line in raw.splitlines():
        key,_,rest=line.partition(b":")
        if key not in (b"MemTotal",b"MemAvailable"):continue
        parts=rest.split()
        if key in totals or len(parts)!=2 or parts[1]!=b"kB":raise ValueError("MAINTENANCE_MEMORY_INVALID")
        totals[key]=int(parts[0])*1024
    if set(totals)!={b"MemTotal",b"MemAvailable"}:raise ValueError("MAINTENANCE_MEMORY_INVALID")
    return totals[b"MemTotal"],totals[b"MemAvailable"]


def _windows_cpu():
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL("kernel32.dll",use_last_error=True,winmode=0x800)
    get=kernel.GetSystemTimes
    get.argtypes=[ctypes.POINTER(w.FILETIME)]*3;get.restype=w.BOOL
    idle,kernel_time,user=w.FILETIME(),w.FILETIME(),w.FILETIME()
    if not get(ctypes.byref(idle),ctypes.byref(kernel_time),ctypes.byref(user)):
        raise ValueError("MAINTENANCE_CPU_INVALID")
    ticks=lambda x:(x.dwHighDateTime<<32)|x.dwLowDateTime
    # Windows kernel time includes idle; total is kernel+user.
    return ticks(kernel_time)+ticks(user),ticks(idle)


class _MemoryStatus(ctypes.Structure):
    _fields_=[("length",ctypes.c_uint32),("load",ctypes.c_uint32)]+[
        (x,ctypes.c_uint64) for x in ("total_phys","avail_phys","total_page","avail_page",
                                     "total_virtual","avail_virtual","avail_extended")]


def _windows_memory():
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL("kernel32.dll",use_last_error=True,winmode=0x800)
    get=kernel.GlobalMemoryStatusEx
    get.argtypes=[ctypes.POINTER(_MemoryStatus)];get.restype=w.BOOL
    value=_MemoryStatus();value.length=ctypes.sizeof(value)
    if not get(ctypes.byref(value)):raise ValueError("MAINTENANCE_MEMORY_INVALID")
    return value.total_phys,value.avail_phys


def _utilization(before,after):
    total=after[0]-before[0];idle=after[1]-before[1]
    if not 0<=idle<=total or total<=0:raise ValueError("MAINTENANCE_CPU_INVALID")
    return round(100*(total-idle)/total)


def capture_maintenance_metrics(root):
    """Trusted native data-root only. Return numeric totals; never emit its path."""
    root=Path(root)
    if not root.is_absolute() or root.is_symlink() or root.resolve(strict=True)!=root or not root.is_dir():
        raise ValueError("MAINTENANCE_RESOURCE_ROOT")
    if os.name=="nt":cpu,memory=_windows_cpu,_windows_memory
    elif sys.platform.startswith("linux"):cpu,memory=_linux_cpu,_linux_memory
    else:raise ValueError("MAINTENANCE_PLATFORM_UNAVAILABLE")
    before=cpu()
    time.sleep(.1)
    percent=_utilization(before,cpu())
    total,available=memory()
    disk=shutil.disk_usage(root)
    return MaintenanceMetrics(os.cpu_count(),percent,total//MIB,available//MIB,disk.total//MIB,disk.free//MIB)
