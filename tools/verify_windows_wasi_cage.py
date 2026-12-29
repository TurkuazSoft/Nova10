# Dosya Yolu: REPO_ROOT/tools/verify_windows_wasi_cage.py
# Amac: Windows AppContainer + Job icinde sabit CPython WASI QA
# Modul - Python Test | BURAK DEV STANDARD
"""Pinned, fixed synthetic QA only; never grants product execution authority."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tools import verify_python_readonly as guest
from tools import verify_python_wasi as python_qa


def run(archive, sdk_archive=None):
    guest.check(platform.system()=="Windows" and platform.machine().lower() in ("x86_64","amd64"),
                "WINDOWS_CAGE_QA_PLATFORM")
    return guest.run_fixed(archive,guest.GUEST_SHA256,guest.GUEST_SOURCE,sdk_archive,windows_cage=True)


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
                    and os.environ.get("GITHUB_SHA")==args.source_sha,"WINDOWS_CAGE_QA_CI_SCOPE")
        result=run(args.archive)
        result["host_source_sha"]=args.source_sha
        print("WINDOWS_WASI_CAGE_QA_RECEIPT",json.dumps(result,sort_keys=True))
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        code=str(exc)
        print("WINDOWS_WASI_CAGE_QA_FAILED",code if re.fullmatch(
            r"(?:WINDOWS_CAGE_QA|READONLY_QA|PYTHON_WASI_QA|WASI_QA)_[A-Z_]+",code) else type(exc).__name__)
        # Preserve the fixed harness diagnostic category only, never paths.
        if isinstance(exc,OSError):
            print("WINDOWS_WASI_CAGE_NATIVE_ERROR",getattr(exc,"winerror",None))
        elif re.fullmatch(r"[a-zA-Z 0-9_:-]{1,110}",code):
            print("WINDOWS_WASI_CAGE_FIXED_STAGE",code)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
