# Dosya Yolu: REPO_ROOT/tools/verify_wasi_execution_report.py
# Amac: Sabit sentetik kodlar için gerçek native exit/trace/output/fuel sonuçları
# Modul - Python Test | BURAK DEV STANDARD
"""Fixed five-case QA; a native framed result is data, never user authority."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
from tools import verify_python_readonly as guest
from tools import verify_python_wasi as python_qa
from tools import verify_linux_wasi_cage as linux
from tools import verify_fixed_wasi as native


def run(archive,sdk_archive=None):
    system=platform.system()
    guest.check(system in ("Linux","Windows"),"REPORT_WASI_QA_PLATFORM")
    if system=="Linux":
        abi,_=linux.landlock_abi()
        guest.check(abi is not None and abi>=4,"REPORT_WASI_QA_LANDLOCK_REQUIRED")
    results=[]
    with tempfile.TemporaryDirectory(prefix="nova10-report-sdk-") as sdk_temp:
        sdk_path=Path(sdk_archive) if sdk_archive else native.download(Path(sdk_temp),system)
        native.verify_archive(sdk_path,system)
        for name in ("report-normal","report-exception","report-denied","report-output","report-fuel"):
            print("REPORT_WASI_CASE_START",name,flush=True)
            result=guest.run_fixed(archive,guest.GUEST_SHA256,guest.GUEST_SOURCE,sdk_path,
                                   linux_cage=system=="Linux",landlock=system=="Linux",
                                   windows_cage=system=="Windows",rust_custody=True,report_case=name)
            guest.check(result["product_authority"] is False and result["rust_native_result_frame"]=="PASS"
                        and result["host_framed_output"]=="PASS","REPORT_WASI_QA_RECEIPT")
            results.append(result)
            print("REPORT_WASI_CASE_COMPLETE",name,result["guest_exit_kind"],flush=True)
    return results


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
                    and os.environ.get("GITHUB_SHA")==args.source_sha,"REPORT_WASI_QA_CI_SCOPE")
        for receipt in run(args.archive):
            receipt["host_source_sha"]=args.source_sha
            print("REPORT_WASI_QA_RECEIPT",json.dumps(receipt,sort_keys=True),flush=True)
        print("REPORT_WASI_QA_COMPLETE cases=5 product_authority=false",flush=True)
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        code=str(exc)
        print("REPORT_WASI_QA_FAILED",code if re.fullmatch(
            r"(?:REPORT_WASI_QA|RUST_CUSTODY_QA|READONLY_QA|PYTHON_WASI_QA|WASI_QA)_[A-Z_]+",code) else type(exc).__name__)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
