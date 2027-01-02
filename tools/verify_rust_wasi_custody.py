# Dosya Yolu: REPO_ROOT/tools/verify_rust_wasi_custody.py
# Amac: Rust sahipli native QA, sabit ve pinli CPython WASI
# Modul - Python Test | BURAK DEV STANDARD
"""No product execution approval; actual native custody test of fixed synthetic input."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from tools import verify_python_readonly as guest
from tools import verify_python_wasi as python_qa
from tools import verify_linux_wasi_cage as linux


def run(archive,sdk_archive=None):
    system=platform.system()
    guest.check(system in ("Linux","Windows"),"RUST_CUSTODY_QA_PLATFORM")
    if system=="Linux":
        abi,_=linux.landlock_abi()
        guest.check(abi is not None and abi>=4,"RUST_CUSTODY_QA_LANDLOCK_REQUIRED")
    return guest.run_fixed(archive,guest.GUEST_SHA256,guest.GUEST_SOURCE,sdk_archive,
                           linux_cage=system=="Linux",landlock=system=="Linux",
                           windows_cage=system=="Windows",rust_custody=True)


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
                    and os.environ.get("GITHUB_SHA")==args.source_sha,"RUST_CUSTODY_QA_CI_SCOPE")
        receipt=run(args.archive)
        receipt["host_source_sha"]=args.source_sha
        print("RUST_WASI_CUSTODY_QA_RECEIPT",json.dumps(receipt,sort_keys=True))
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        code=str(exc)
        print("RUST_WASI_CUSTODY_QA_FAILED",code if re.fullmatch(
            r"(?:RUST_CUSTODY_QA|READONLY_QA|PYTHON_WASI_QA|WASI_QA)_[A-Z_]+",code) else type(exc).__name__)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
