# Dosya Yolu: REPO_ROOT/tools/verify_approved_wasi_source.py
# Amac: Iki exact immutable revision, simulated owner one-shot approval ve gerçek guest output
# Modul - Python Test | BURAK DEV STANDARD
"""Fixed synthetic owner-approved source cases; never authorizes product execution."""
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
    guest.check(system in ("Linux","Windows"),"APPROVED_WASI_QA_PLATFORM")
    if system=="Linux":
        abi,_=linux.landlock_abi()
        guest.check(abi is not None and abi>=4,"APPROVED_WASI_QA_LANDLOCK_REQUIRED")
    output=[]
    for case in ("alpha","beta"):
        receipt=guest.run_fixed(archive,guest.GUEST_SHA256,guest.GUEST_SOURCE,sdk_archive,
                                linux_cage=system=="Linux",landlock=system=="Linux",
                                windows_cage=system=="Windows",rust_custody=True,approved_case=case)
        guest.check(receipt["product_authority"] is False and receipt["approved_guest_hash_verified"]=="PASS"
                    and receipt["synthetic_owner_one_shot"]=="PASS" and receipt["synthetic_stale_approval_refused"]=="PASS",
                    "APPROVED_WASI_QA_RECEIPT")
        output.append(receipt)
    guest.check(output[0]["guest_source_sha256"]!=output[1]["guest_source_sha256"]
                and output[0]["rust_plan_sha256"]!=output[1]["rust_plan_sha256"]
                and output[0]["guest_captured_stdout"]!=output[1]["guest_captured_stdout"],
                "APPROVED_WASI_QA_CASE_COLLISION")
    return output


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
                    and os.environ.get("GITHUB_SHA")==args.source_sha,"APPROVED_WASI_QA_CI_SCOPE")
        for receipt in run(args.archive):
            receipt["host_source_sha"]=args.source_sha
            print("APPROVED_WASI_SOURCE_QA_RECEIPT",json.dumps(receipt,sort_keys=True),flush=True)
        print("APPROVED_WASI_SOURCE_QA_COMPLETE cases=2 product_authority=false",flush=True)
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        code=str(exc)
        print("APPROVED_WASI_SOURCE_QA_FAILED",code if re.fullmatch(
            r"(?:APPROVED_WASI_QA|RUST_CUSTODY_QA|READONLY_QA|PYTHON_WASI_QA|WASI_QA)_[A-Z_]+",code) else type(exc).__name__)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
