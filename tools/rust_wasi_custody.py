# Dosya Yolu: REPO_ROOT/tools/rust_wasi_custody.py
# Amac: Sabit QA arşivini Rust native child sahibine bağlar
# Modul - Python Test | BURAK DEV STANDARD
"""Internal QA staging only. The pinned runtime and trusted fixture are not product authority."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
from services.coding_run_plan import CodingRunPlans
from tools import verify_python_wasi as python_qa

ROOT=Path(__file__).resolve().parents[1]
OUTPUT_LIMIT=4608


def require(ok,code):
    if not ok:
        raise RuntimeError(code)


def run(root,exe,system,port,service,cid,base,guest_sha,*,approved_case=None):
    stage=root/"rust-stage"
    stage.mkdir()
    shutil.copytree(root/"fixture",stage/"fixture")
    shutil.copyfile(exe,stage/exe.name)
    library="wasmtime.dll" if system=="Windows" else "libwasmtime.so"
    shutil.copyfile(root/library,stage/library)
    if system=="Linux":
        (stage/exe.name).chmod(0o700)
    files={p.relative_to(stage).as_posix():python_qa.sha_file(p)
           for p in sorted(stage.rglob("*")) if p.is_file()}
    require(len(files)<=1000 and "fixture/input/source.py" in files,"RUST_CUSTODY_QA_INVENTORY")
    table="".join(f"{sha}\t{path}\n" for path,sha in sorted(files.items())).encode("ascii")
    inventory=root/"rust-inventory.tsv"
    with inventory.open("xb") as f:
        f.write(table)
    stage_hash=hashlib.sha256(table).hexdigest()
    adapter_hash=hashlib.sha256(f"nova10.fixed-wasi-adapter.v1\n{files[exe.name]}\n{files[library]}".encode()).hexdigest()
    plan=CodingRunPlans(service).prepare(cid,base["revision"],base["manifest_sha256"],"source.py",
                                         runtime_sha256=guest_sha,adapter_sha256=adapter_hash)
    require(plan["product_authority"] is False and plan["execution"]=="NOT_RUN","RUST_CUSTODY_QA_PLAN")
    # This invocation is an ignored test, not a product executable API.
    env=dict(os.environ,NOVA10_RUST_WASI_QA="fixed-synthetic-qa-v1",
             NOVA10_RUST_QA_STAGE=str(stage),NOVA10_RUST_QA_INVENTORY_SHA=stage_hash,
             NOVA10_RUST_QA_GUEST_SHA=guest_sha,NOVA10_RUST_QA_CONVERSATION=cid,
             NOVA10_RUST_QA_REVISION=base["revision"],NOVA10_RUST_QA_MANIFEST_SHA=base["manifest_sha256"],
             NOVA10_RUST_QA_PLAN_SHA=plan["run_plan_sha256"],NOVA10_RUST_QA_PORT=str(port))
    if approved_case is not None:
        require(approved_case in ("alpha","beta","report-normal","report-exception","report-denied","report-output","report-fuel"),"RUST_CUSTODY_QA_APPROVED_CASE")
        # Deliberate synthetic owner confirmation of this exact passive plan,
        # not a product/UI owner authentication or a guest-issued permission.
        env["NOVA10_RUST_QA_APPROVED_CASE"]=approved_case
        env["NOVA10_RUST_QA_CONFIRMED_PLAN_SHA"]=plan["run_plan_sha256"]
    else:
        env.pop("NOVA10_RUST_QA_APPROVED_CASE",None)
        env.pop("NOVA10_RUST_QA_CONFIRMED_PLAN_SHA",None)
    cargo=shutil.which("cargo")
    require(cargo is not None,"RUST_CUSTODY_QA_CARGO")
    command=[cargo,"test","--locked","-p","nova10-runtime","--features","experimental-auth",
             "--test","rust_wasi_custody","--","--ignored","--exact","verified_fixed_guest_rust_owned","--nocapture"]
    result=subprocess.run(command,cwd=ROOT,env=env,capture_output=True,timeout=300)
    stdout=result.stdout
    # Read only bounded synthetic child receipts; do not publish raw paths/source.
    def bounded(name):
        path=root/name
        if not path.is_file():
            return b""
        require(path.stat().st_size<=OUTPUT_LIMIT,"RUST_CUSTODY_QA_OUTPUT_SIZE")
        return path.read_bytes()
    child_out,child_err=bounded("rust-stdout"),bounded("rust-stderr")
    if result.returncode:
        combined=result.stdout+result.stderr
        for line in combined.splitlines():
            if b"panicked at" in line or b"fixed " in line or b"error[" in line:
                if re.fullmatch(rb"[A-Za-z0-9_ .:'\[\](),-]{1,180}",line):
                    print("RUST_CUSTODY_QA_DIAGNOSTIC",line.decode("ascii"),flush=True)
        categories=sorted(set(re.findall(rb"(?:WINDOWS_CAGE_QA|PYTHON_WASI_QA|CAGE_QA)_[A-Z_]+(?: [0-9]{1,5})?",child_err)))
        print("RUST_CUSTODY_QA_NATIVE_DIAGNOSTIC",[v.decode("ascii") for v in categories],flush=True)
        marker=b"NOVA10_WASI_REPORT_V1 "
        offset=child_out.find(marker)
        if offset>=0:
            header,sep,payload=child_out[offset:].partition(b"\n")
            match=re.fullmatch(rb"NOVA10_WASI_REPORT_V1 kind=(EXIT|FUEL_LIMIT|OUTPUT_LIMIT|TRAP|ENGINE_ERROR) exit=(-1|[0-9]+) fuel=([0-9]+) stdout=([0-9]+) stderr=([0-9]+)",header)
            if sep and match:
                print("RUST_CUSTODY_QA_FIXED_REPORT_DIAGNOSTIC",header.decode("ascii"),flush=True)
                known=(b"ValueError",b"fixed test error",b"Traceback",b"AssertionError",b"ModuleNotFoundError",b"SystemExit",b"MemoryError",b"\x1b[")
                print("RUST_CUSTODY_QA_FIXED_REPORT_CATEGORIES",
                      [i for i,token in enumerate(known) if token in payload],flush=True)
        for line in child_out.splitlines()[:4]:
            if re.fullmatch(rb"OUTER_[A-Z_0-9= -]{1,120}|OUTER_APPCONTAINER_FIXED_PASS network=[A-Z_]+",line):
                print("RUST_CUSTODY_QA_NATIVE_OUTER",line.decode("ascii"),flush=True)
    require(result.returncode==0 and b"RUST_WASI_SNAPSHOT_BINDING_PASS" in stdout
            and b"RUST_WASI_FIXED_CUSTODY_RECEIPT_PASS" in stdout
            and (b"RUST_WASI_WINDOWS_CUSTODY_PASS" if system=="Windows" else b"RUST_WASI_LINUX_CUSTODY_PASS") in stdout,
            "RUST_CUSTODY_QA_NATIVE_FAILED")
    require(child_out and not child_err,"RUST_CUSTODY_QA_CHILD_RECEIPT")
    approval={}
    if approved_case is not None:
        require(b"RUST_WASI_OWNER_ONE_SHOT_PASS" in stdout and
                b"RUST_WASI_OWNER_CHANGED_REFUSED" in stdout,"RUST_CUSTODY_QA_APPROVAL_RECEIPT")
        approval={"synthetic_owner_one_shot":"PASS","synthetic_stale_approval_refused":"PASS"}
        if approved_case.startswith("report-"):
            require(b"RUST_WASI_NATIVE_RESULT_FRAME_PASS" in stdout,"RUST_CUSTODY_QA_RESULT_FRAME")
            approval["rust_native_result_frame"]="PASS"
    return subprocess.CompletedProcess(command,0,child_out,child_err),{
        "rust_custody":"PASS","rust_snapshot_binding":"PASS","rust_tampered_snapshot_refused":"PASS",
        "staged_inventory_sha256":stage_hash,"adapter_composite_sha256":adapter_hash,
        "rust_plan_sha256":plan["run_plan_sha256"],"rust_custody_exit":"PASS",**approval}
