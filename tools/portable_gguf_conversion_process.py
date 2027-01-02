# Dosya Yolu: REPO_ROOT/tools/portable_gguf_conversion_process.py
# Amac: Pinli GGUF donusturucunun sahipli, iptal edilebilir Windows sureci
# Modul - Python Host | Version: 0.1.0
# Aciklama: Yalniz sabit model conversion/probe; shell veya genel komut yok
import ctypes
from ctypes import wintypes
from pathlib import Path
import os
import subprocess
import time

from tools.portable_gguf_converter import conversion_environment,ConverterError,VERSION
from tools.portable_ollama import _plain

# Only trusted converter source is loaded. The input directory contains only
# rehashed pinned snapshot files. No user prompt, network credential or args.
_BOOT = """import sys,runpy,os
sys.stdin=open(os.devnull,'r')
sys.stdout=open(os.devnull,'w')
sys.stderr=sys.stdout
sys.path.insert(0,sys.argv.pop(1))
sys.argv=sys.argv[1:]
sys.path.insert(0,os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0],run_name='__main__')
"""
_PROBE = """import sys
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,sys.argv[2])
from gguf import GGUFReader
r=GGUFReader(sys.argv[3])
assert bytes(r.fields['general.architecture'].parts[r.fields['general.architecture'].data[0]]).decode()==sys.argv[4]
assert int(r.fields['general.file_type'].parts[r.fields['general.file_type'].data[0]][0])==1
assert len(r.tensors)>0
"""


def _check(cancel,deadline):
    if cancel.is_set():raise ConverterError("CONVERTER_CANCELLED")
    if time.monotonic()>=deadline:raise ConverterError("CONVERTER_TIMEOUT")


def _run_fixed(exe,args,env,cwd,cancel,deadline):
    """Private fixed-argument native launch; never call with external commands."""
    _check(cancel,deadline)
    # Native runtime dependency is loaded only at actual Windows execution.
    from tools.portable_ollama_process import _kernel,_ExtendedLimits,_Startup,_ProcessInfo
    k=_kernel()
    k.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
    k.GetExitCodeProcess.restype=wintypes.BOOL
    job=k.CreateJobObjectW(None,None)
    if not job:raise ConverterError("CONVERTER_JOB_CREATE_FAILED")
    pi=_ProcessInfo()
    assigned=False
    try:
        limits=_ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(job,9,ctypes.byref(limits),ctypes.sizeof(limits)):
            raise ConverterError("CONVERTER_JOB_LIMITS_FAILED")
        startup=_Startup();startup.cb=ctypes.sizeof(startup)
        command=ctypes.create_unicode_buffer(subprocess.list2cmdline([str(exe),*args]))
        block=ctypes.create_unicode_buffer("\0".join(f"{key}={value}" for key,value in
                sorted(env.items(),key=lambda p:p[0].casefold()))+"\0\0")
        # Suspended, Unicode environment, no console; no inherited handles.
        flags=0x00000004|0x00000400|0x08000000
        if not k.CreateProcessW(str(exe),command,None,None,False,flags,block,
                               str(cwd),ctypes.byref(startup),ctypes.byref(pi)):
            raise ConverterError("CONVERTER_PROCESS_START_FAILED")
        if not k.AssignProcessToJobObject(job,pi.hProcess):
            raise ConverterError("CONVERTER_JOB_ASSIGN_FAILED")
        assigned=True
        _check(cancel,deadline)
        if k.ResumeThread(pi.hThread)==0xFFFFFFFF:
            raise ConverterError("CONVERTER_PROCESS_RESUME_FAILED")
        while True:
            _check(cancel,deadline)
            state=k.WaitForSingleObject(pi.hProcess,200)
            if state==0:break
            if state!=258:raise ConverterError("CONVERTER_PROCESS_WAIT_FAILED")
        code=wintypes.DWORD()
        if not k.GetExitCodeProcess(pi.hProcess,ctypes.byref(code)):
            raise ConverterError("CONVERTER_PROCESS_EXIT_FAILED")
        _check(cancel,deadline)
        return code.value
    finally:
        if pi.hProcess and not assigned:k.TerminateProcess(pi.hProcess,1)
        k.CloseHandle(job)
        if pi.hProcess:
            k.WaitForSingleObject(pi.hProcess,3000)
            k.CloseHandle(pi.hProcess)
        if pi.hThread:k.CloseHandle(pi.hThread)


def run_verified_conversion(installed,work,model,architecture,cancel,deadline,*,probe_only=False):
    """Paths are internally derived and verified by the conversion service."""
    if architecture not in ("qwen3","gemma3"):
        raise ConverterError("CONVERTER_ARCHITECTURE_DENIED")
    installed,work,model=Path(installed),Path(work),Path(model)
    if (not all(p.is_absolute() for p in (installed,work,model)) or installed.name!=VERSION or
        (model!=work if probe_only else model.parent!=work)):
        raise ConverterError("CONVERTER_PATH_INVALID")
    exe=installed/"python/python.exe"
    source=installed/"source"
    output=work/"model.gguf"
    for path in (installed,exe.parent,exe,source,source/"convert_hf_to_gguf.py",source/"gguf-py",
                 installed/"deps",work,model,output):
        _plain(path)
    if not exe.is_file() or not model.is_dir() or not work.is_dir():
        raise ConverterError("CONVERTER_PATH_INVALID")
    # Never execute caller-specified code, binaries, options or shell.
    home=work/"converter-home";home.mkdir()
    temp=work/"converter-temp";temp.mkdir()
    env=conversion_environment(exe,home,temp)
    if not probe_only:
        if output.exists():raise ConverterError("CONVERTER_OUTPUT_EXISTS")
        args=["-I","-B","-c",_BOOT,str(installed/"deps"),str(source/"convert_hf_to_gguf.py"),
              str(model),"--outfile",str(output),"--outtype","f16","--use-temp-file",
              "--model-name","Nova10 "+architecture]
        if _run_fixed(exe,args,env,work,cancel,deadline)!=0:
            raise ConverterError("CONVERTER_PROCESS_REJECTED")
    if not output.is_file():raise ConverterError("CONVERTER_OUTPUT_MISSING")
    _plain(output)
    args=["-I","-B","-c",_PROBE,str(installed/"deps"),str(source/"gguf-py"),str(output),architecture]
    if _run_fixed(exe,args,env,work,cancel,deadline)!=0:
        raise ConverterError("CONVERTER_METADATA_REJECTED")
