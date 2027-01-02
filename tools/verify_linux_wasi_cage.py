# Dosya Yolu: REPO_ROOT/tools/verify_linux_wasi_cage.py
# Amac: Sabit Python WASI icin Linux native savunma katmani QA
# Modul - Python Test | BURAK DEV STANDARD
"""Test-only combined native seccomp and fixed Python guest; no product authority."""
import argparse
import ctypes
import errno
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tools import verify_python_readonly as guest
from tools import verify_python_wasi as python_qa


def landlock_abi():
    # Linux x86_64 UAPI syscall number. Read-only version query only.
    libc = ctypes.CDLL(None,use_errno=True)
    libc.syscall.restype = ctypes.c_long
    ctypes.set_errno(0)
    result = libc.syscall(444,ctypes.c_void_p(),ctypes.c_size_t(0),ctypes.c_uint(1))
    code = ctypes.get_errno()
    if result < 0:
        guest.check(code in (errno.ENOSYS,errno.EOPNOTSUPP,errno.EPERM,errno.EACCES),
                    "CAGE_QA_LANDLOCK_QUERY")
        return None, errno.errorcode.get(code,"UNAVAILABLE")
    return int(result),None


def run(archive,sdk_archive=None):
    guest.check(platform.system()=="Linux" and platform.machine().lower()=="x86_64",
                "CAGE_QA_PLATFORM")
    abi,blocker=landlock_abi()
    use=abi is not None and abi>=4
    result=guest.run_fixed(archive,guest.GUEST_SHA256,guest.GUEST_SOURCE,sdk_archive,
                           linux_cage=True,landlock=use)
    result["landlock_qualification"]="FIXED_PATHS_PASS" if use else "NOT_RUN"
    result["landlock_observed_abi"]=abi
    result["landlock_blocker"]=None if use else (blocker or "ABI_LT_4")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--source-sha",required=True)
    args=parser.parse_args()
    try:
        python_qa.source_sha(args.source_sha)
        guest.check(os.environ.get("GITHUB_ACTIONS")=="true"
                    and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
                    and os.environ.get("GITHUB_REF")=="refs/heads/feat/nova9-revision"
                    and os.environ.get("GITHUB_SHA")==args.source_sha,"CAGE_QA_CI_SCOPE")
        result=run(args.archive)
        result["host_source_sha"]=args.source_sha
        print("LINUX_WASI_CAGE_QA_RECEIPT",json.dumps(result,sort_keys=True))
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        code=str(exc)
        print("LINUX_WASI_CAGE_QA_FAILED",code if re.fullmatch(r"(?:CAGE_QA|READONLY_QA|PYTHON_WASI_QA|WASI_QA)_[A-Z_]+",code) else type(exc).__name__)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
