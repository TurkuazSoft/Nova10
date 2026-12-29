# Dosya Yolu: REPO_ROOT/tools/verify_python_readonly.py
# Amac: Salt-okunur WASI Python sabit görev + host öneri onay sınırı
# Modul - Python Test | BURAK DEV STANDARD
"""QA only: fixed read-only source, fixed guest, explicit synthetic host revision approval."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import socket
import runpy
import subprocess
import sys
import tempfile
import zipfile
import hashlib

from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.workspace_repository import WorkspaceConflict
from services.coding_bundle import canonical, parse_proposal, read_plain, strict_json
from services.coding_workspace import CodingWorkspace
from services.web_workspace_data import WorkspaceData
from tools import verify_fixed_wasi as native
from tools import verify_python_wasi as python_qa

# On the real CI run these are pinned to the successful P0.57 source and
# artifact; do not use an arbitrary caller-selected guest archive/digest.
GUEST_SOURCE = "39136732918f3b5000c457d0ad8cb9d4fe5e4def"
GUEST_SHA256 = "95eca89b12118b6fbc95642b8a012fdd122b31bf152080614d165b5480e340e6"
MAX_OUTPUT = 4096
FUEL_LIMIT = 1_500_000_000
FIXED_SOURCE = "result = sum(i*i for i in range(10))\n"
APPROVED_CASES = {
    "alpha": ("result = sum(i*i for i in range(10))\nprint('alpha', result)\n","285\n","alpha 285\n"),
    "beta": ("result = sum(map(ord, 'Nova10'))\nprint('beta', result)\n","501\n","beta 501\n"),
}
REPORT_CASES = {
    "report-normal": "print('Nova10 code test')\n",
    "report-exception": "raise ValueError('fixed test error')\n",
    "report-denied": """for p,m in (('/outside.txt','rb'),('/input/source.py','wb')):
    try: open(p,m).close()
    except OSError: print('file denied')
    else: raise RuntimeError('unexpected access')
try:
    import socket
    socket.socket()
except (ImportError,OSError): print('socket denied')
else: raise RuntimeError('unexpected socket')
""",
    "report-output": "print('x' * 5000)\n",
    "report-fuel": "while True: pass\n",
}
NETWORK_STATUSES = {"MODULE_UNAVAILABLE","SOCKET_CREATION_DENIED","LOOPBACK_CONNECT_DENIED"}


def check(ok, code):
    if not ok:
        raise RuntimeError(code)


def parse_guest_proposal(raw,approved_case=None):
    # Only the bounded protocol, not guest commands/removals/host paths.
    check(type(raw) is bytes and 0 < len(raw) <= MAX_OUTPUT, "READONLY_QA_OUTPUT_SIZE")
    value = strict_json(raw.decode("utf-8", errors="strict"))
    fields={"network","files"} if approved_case is None else {"network","files","stdout","stderr","source_sha256"}
    check(type(value) is dict and set(value) == fields
          and type(value["network"]) is str and value["network"] in NETWORK_STATUSES,
          "READONLY_QA_OUTPUT_SCHEMA")
    if approved_case is not None:
        source,_,output=APPROVED_CASES[approved_case]
        check(value["source_sha256"]==hashlib.sha256(source.encode()).hexdigest()
              and value["stdout"]==output and value["stderr"]==""
              and len(value["stdout"].encode())<=1024,"READONLY_QA_APPROVED_RESULT")
    text = canonical({"files":value["files"]}).decode("utf-8")
    sources, removed = parse_proposal(text)
    check(not removed, "READONLY_QA_REMOVE_DENIED")
    return value["network"], sources, text


def parse_native_report(raw,case):
    check(type(raw) is bytes and 0<len(raw)<=MAX_OUTPUT+192,"READONLY_QA_REPORT_SIZE")
    header,sep,payload=raw.partition(b"\n")
    match=re.fullmatch(rb"NOVA10_WASI_REPORT_V1 kind=(EXIT|FUEL_LIMIT|OUTPUT_LIMIT|TRAP|ENGINE_ERROR) exit=(-1|0|[1-9][0-9]*) fuel=([1-9][0-9]*) stdout=(0|[1-9][0-9]*) stderr=(0|[1-9][0-9]*)",header)
    check(sep and match and len(header)<=191,"READONLY_QA_REPORT_HEADER")
    kind=match[1].decode("ascii")
    exit_code,fuel,stdout_n,stderr_n=map(int,match.groups()[1:])
    check((kind=="EXIT" and 0<=exit_code<=255 or kind!="EXIT" and exit_code==-1)
          and 0<fuel<=FUEL_LIMIT and stdout_n+stderr_n<=MAX_OUTPUT
          and len(payload)==stdout_n+stderr_n,"READONLY_QA_REPORT_LENGTH")
    stdout,stderr=payload[:stdout_n],payload[stdout_n:]
    if case=="report-normal":
        check(kind=="EXIT" and exit_code==0 and stdout==b"Nova10 code test\n" and not stderr,
              "READONLY_QA_REPORT_NORMAL")
    elif case=="report-exception":
        check(kind=="EXIT" and exit_code==1 and not stdout and b"ValueError: fixed test error" in stderr,
              "READONLY_QA_REPORT_EXCEPTION")
    elif case=="report-denied":
        check(kind=="EXIT" and exit_code==0 and stdout==b"file denied\nfile denied\nsocket denied\n" and not stderr,
              "READONLY_QA_REPORT_DENIED")
    elif case=="report-output":
        check(kind=="OUTPUT_LIMIT","READONLY_QA_REPORT_OUTPUT")
    elif case=="report-fuel":
        check(kind=="FUEL_LIMIT","READONLY_QA_REPORT_FUEL")
    else:
        raise RuntimeError("READONLY_QA_REPORT_CASE")
    return {"guest_exit_kind":kind,"guest_exit_code":exit_code if kind=="EXIT" else None,
            "fuel_consumed":fuel,"stdout_bytes":stdout_n,"stderr_bytes":stderr_n,
            "stdout_sha256":hashlib.sha256(stdout).hexdigest(),"stderr_sha256":hashlib.sha256(stderr).hexdigest()}


def seed_workspace(root,source_text=FIXED_SOURCE):
    package = root / "package"
    package.mkdir(mode=0o700)
    (package / "runtime").mkdir()
    repo = SQLiteWorkspace(package / "workspace.sqlite3")
    repo.initialize()
    cid = WorkspaceData(repo).create_conversation({"mode":"Ask"})["id"]
    service = CodingWorkspace(package, repo)
    seed = {"proposal": canonical({"files":[{"path":"source.py","source":source_text}]}).decode(),
            "base_revision":None}
    preview = service.preview_bundle(cid, seed)
    check(not (package / "workspace").exists(), "READONLY_QA_SEED_PREVIEW_WROTE")
    base = service.save_bundle(cid, {**seed, "preview_sha256":preview["preview_sha256"], "confirm":True})
    base_root = package / base["relative_path"]
    original = {p.relative_to(base_root).as_posix(): read_plain(p,65536)
                for p in base_root.rglob("*") if p.is_file()}
    check(read_plain(base_root/"files/source.py",16384) == source_text.encode(),
          "READONLY_QA_SOURCE_SEED")
    return service,cid,package,base,base_root,original


def mediated_save(service,cid,package,base,base_root,original,raw,approved_case=None):
    network, sources, proposal = parse_guest_proposal(raw,approved_case)
    source_text,expected_result,_=APPROVED_CASES[approved_case] if approved_case else (FIXED_SOURCE,"285\n","")
    check(sources == {"result.txt":expected_result}, "READONLY_QA_FIXED_PROPOSAL")
    fields = {"proposal":proposal,"base_revision":base["revision"]}
    check(not (base_root/"files/result.txt").exists(), "READONLY_QA_PREVIEW_ALREADY_WRITTEN")
    preview = service.preview_bundle(cid,fields)
    check(len(service.list_bundles(cid)["revisions"]) == 1 and
          not (base_root/"files/result.txt").exists(), "READONLY_QA_PREVIEW_WROTE")
    try:
        service.save_bundle(cid,{**fields,"preview_sha256":preview["preview_sha256"],"confirm":False})
    except ValueError:
        pass
    else:
        raise RuntimeError("READONLY_QA_CONFIRMATION_BYPASS")
    check(len(service.list_bundles(cid)["revisions"]) == 1, "READONLY_QA_CONFIRMATION_WROTE")
    changed = {**fields,"proposal":canonical({"files":[{"path":"result.txt","source":"changed"}]}).decode()}
    try:
        service.save_bundle(cid,{**changed,"preview_sha256":preview["preview_sha256"],"confirm":True})
    except WorkspaceConflict as error:
        check(str(error)=="CODING_PREVIEW_CHANGED","READONLY_QA_PREVIEW_ERROR")
    else:
        raise RuntimeError("READONLY_QA_STALE_APPROVAL_BYPASS")
    check(len(service.list_bundles(cid)["revisions"]) == 1,"READONLY_QA_STALE_APPROVAL_WROTE")
    # Deliberate synthetic test approval, never derived from guest output.
    saved = service.save_bundle(cid,{**fields,"preview_sha256":preview["preview_sha256"],"confirm":True})
    new = package / saved["relative_path"]
    check(read_plain(new/"files/result.txt",16384) == expected_result.encode() and
          read_plain(new/"files/source.py",16384) == source_text.encode(),
          "READONLY_QA_SAVED_BYTES")
    current = {p.relative_to(base_root).as_posix():read_plain(p,65536)
               for p in base_root.rglob("*") if p.is_file()}
    check(current == original and not (package/"runtime/workspace").exists()
          and len(service.list_bundles(cid)["revisions"]) == 2,
          "READONLY_QA_BASE_CHANGED")
    return network


def windows_stdlib_archive(fixture, payloads):
    """Derived QA ZIP of exact verified stdlib bytes, no new or external modules."""
    path=fixture/"runtime/lib/python314.zip"
    entries={name[len(python_qa.LIB_PREFIX):]:meta for name,meta in payloads.items()
             if name.startswith(python_qa.LIB_PREFIX)}
    check("encodings/__init__.py" in entries and "json/__init__.py" in entries
          and all(python_qa.valid_payload_path(python_qa.LIB_PREFIX+name) for name in entries),
          "READONLY_QA_WINDOWS_ZIP_ENTRIES")
    with path.open("xb") as output,zipfile.ZipFile(output,"w",allowZip64=False) as archive:
        for name,meta in sorted(entries.items()):
            data=(fixture/python_qa.LIB_PREFIX/name).read_bytes()
            check(len(data)==meta["size"] and hashlib.sha256(data).hexdigest()==meta["sha256"],
                  "READONLY_QA_WINDOWS_ZIP_SOURCE")
            info=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644 << 16
            # Stored entries need no optional zlib module during early startup.
            info.compress_type=zipfile.ZIP_STORED
            archive.writestr(info,data)
    with zipfile.ZipFile(path) as archive:
        check(archive.namelist()==sorted(entries),"READONLY_QA_WINDOWS_ZIP_INVENTORY")
        for item in archive.infolist():
            check(item.compress_type==zipfile.ZIP_STORED and
                  hashlib.sha256(archive.read(item)).hexdigest()==entries[item.filename]["sha256"],
                  "READONLY_QA_WINDOWS_ZIP_VERIFY")
    return python_qa.sha_file(path)


def run_fixed(archive,digest,guest_source,sdk_archive=None,*,linux_cage=False,landlock=False,windows_cage=False,rust_custody=False,approved_case=None,report_case=None):
    # Internally usable for local research with previously verified QA bytes.
    # CLI is separately bound to the one exact successful CI archive.
    system = platform.system()
    check(platform.machine().lower() in ("x86_64","amd64"),"READONLY_QA_PLATFORM")
    native.checked_pin(system)
    check(not linux_cage or system=="Linux","READONLY_QA_CAGE_PLATFORM")
    check(not landlock or linux_cage,"READONLY_QA_LANDLOCK_MODE")
    check(not windows_cage or system=="Windows","READONLY_QA_WINDOWS_CAGE_PLATFORM")
    check(not rust_custody or (windows_cage or linux_cage and landlock),"READONLY_QA_RUST_CUSTODY_MODE")
    check(approved_case is None or (rust_custody and approved_case in APPROVED_CASES),"READONLY_QA_APPROVED_CASE")
    check(report_case is None or (rust_custody and approved_case is None and report_case in REPORT_CASES),"READONLY_QA_REPORT_CASE")
    source_text=REPORT_CASES[report_case] if report_case else APPROVED_CASES[approved_case][0] if approved_case else FIXED_SOURCE
    with tempfile.TemporaryDirectory(prefix="nova10-python-readonly-") as temporary:
        root = Path(temporary).resolve()
        fixture = root / "fixture"
        manifest = python_qa.verify_and_extract(archive,digest,guest_source,fixture)
        runtime,inp = fixture/"runtime",fixture/"input"
        stdlib_zip_hash=windows_stdlib_archive(fixture,manifest["payloads"]) if windows_cage else None
        inp.mkdir()
        service,cid,package,base,base_root,original = seed_workspace(root,source_text)
        source = inp/"source.py"
        source.write_bytes(read_plain(base_root/"files/source.py",16384))
        outside,readonly = fixture/"outside.txt",runtime/"readonly.txt"
        outside.write_bytes(b"OUTSIDE")
        readonly.write_bytes(b"RO!!")
        for path,data in ((outside,b"OUTSIDE"),(readonly,b"RO!!"),(source,source_text.encode())):
            with path.open("r+b") as stream:
                stream.write(data)
        pinned_sdk = native.copy_pinned_archive(Path(sdk_archive),root,system) if sdk_archive else native.download(root,system)
        sdk = root/"sdk"
        native.extract_sdk(pinned_sdk,system,sdk)
        exe = native.compile_fixed(root,sdk,system,readonly_guest=True,linux_cage=linux_cage,landlock=landlock,windows_cage=windows_cage,rust_cage=rust_custody,approved_source=approved_case is not None or report_case is not None,exec_report=report_case is not None)
        # Harmless same-process loopback listener: affirmative host control
        # before guest execution, never a real user service or external host.
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1",0))
            listener.listen(1)
            listener.settimeout(2)
            port=listener.getsockname()[1]
            with socket.create_connection(("127.0.0.1",port),timeout=2) as client:
                connection,_=listener.accept()
                with connection:
                    connection.settimeout(2)
                    client.sendall(b"POSITIVE")
                    got=bytearray()
                    while len(got)<8:
                        chunk=connection.recv(8-len(got))
                        check(bool(chunk),"READONLY_QA_HOST_LOOPBACK")
                        got.extend(chunk)
                    check(bytes(got)==b"POSITIVE","READONLY_QA_HOST_LOOPBACK")
            child_env=({"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","NOVA10_WASI_QA_SYNTHETIC":"must-not-be-inherited"}
                       if linux_cage else dict(os.environ,NOVA10_WASI_QA_SYNTHETIC="must-not-be-inherited"))
            args=[str(exe),str(port)]
            if rust_custody:
                from tools import rust_wasi_custody as rust
                result,rust_receipt=rust.run(root,exe,system,port,service,cid,base,digest,approved_case=approved_case or report_case)
            elif linux_cage:
                import fcntl
                with outside.open("rb") as sentinel:
                    fd=fcntl.fcntl(sentinel.fileno(),fcntl.F_DUPFD,128)
                    try:
                        os.set_inheritable(fd,True)
                        check(os.get_inheritable(fd),"READONLY_QA_HANDLE_POSITIVE")
                        args.append(str(fd))
                        result=subprocess.run(args,cwd=root,env=child_env,close_fds=True,
                                              capture_output=True,timeout=30)
                    finally:
                        os.close(fd)
            elif windows_cage:
                launcher=runpy.run_path(str(Path(__file__).resolve().parents[1]/
                    "crates/nova10-runtime/tests/fixtures/windows_token_probe.py"))
                # Only this synthetic marker, and restore the previous environment.
                old=os.environ.get("NOVA10_TEST_HOST_SECRET")
                os.environ["NOVA10_TEST_HOST_SECRET"]="synthetic-host-only"
                try:
                    outer=launcher["qualify_suspended_appcontainer"](
                        run_fixture=True,file_fixture=True,wasi_fixture=root)
                finally:
                    if old is None:
                        os.environ.pop("NOVA10_TEST_HOST_SECRET",None)
                    else:
                        os.environ["NOVA10_TEST_HOST_SECRET"]=old
                result=subprocess.CompletedProcess(args,0,outer["stdout"],outer["stderr"])
            else:
                result=subprocess.run(args,cwd=root,env=child_env,close_fds=True,
                                      capture_output=True,timeout=30)
            if result.returncode:
                categories=sorted(set(re.findall(rb"\b(?:PYTHON_WASI_QA|CAGE_QA)_[A-Z_]+(?: [0-9]{1,3})?\b",result.stderr)))
                print("READONLY_QA_NATIVE_DIAGNOSTIC",[v.decode("ascii") for v in categories],flush=True)
            check(result.returncode==0 and not result.stderr and len(result.stdout)<=MAX_OUTPUT+512,
                  "READONLY_QA_NATIVE_FAILED")
            stdout=result.stdout
            native_network=None
            if windows_cage:
                if rust_custody:
                    line,sep,stdout=stdout.partition(b"\n")
                    check(sep and line.rstrip(b"\r")==b"OUTER_RUST_WINDOWS_TOKEN_EXACT_PASS","READONLY_QA_RUST_TOKEN")
                line,sep,stdout=stdout.partition(b"\n")
                normalization=re.fullmatch(rb"OUTER_WINDOWS_PATH_NORMALIZATION (\d+)\r?",line)
                check(sep and normalization,"READONLY_QA_WINDOWS_NORMALIZATION_RECEIPT")
                line,sep,stdout=stdout.partition(b"\n")
                match=re.fullmatch(rb"OUTER_APPCONTAINER_FIXED_PASS network=(SOCKET_CREATION_DENIED|LOOPBACK_CONNECT_DENIED|TIMEOUT_OBSERVED)\r?",line)
                check(sep and match,"READONLY_QA_WINDOWS_CAGE_RECEIPT")
                native_network=match[1].decode("ascii")
                line,sep,stdout=stdout.partition(b"\n")
                dir_status=re.fullmatch(rb"OUTER_WASI_ENCODING_PATH_STAT 0 OPEN 0 DIR 0 READDIR (0|2)\r?",line)
                check(sep and dir_status,"READONLY_QA_WINDOWS_ENCODING_RECEIPT")
            landlock_abi=None
            if landlock:
                line,sep,stdout=stdout.partition(b"\n")
                abi=re.fullmatch(rb"OUTER_LANDLOCK_FIXED_PASS ABI=(\d+)\r?",line)
                check(sep and abi and int(abi[1])>=4,"READONLY_QA_LANDLOCK_RECEIPT")
                landlock_abi=int(abi[1])
            if linux_cage:
                line,sep,stdout=stdout.partition(b"\n")
                check(sep and line.rstrip(b"\r")==b"OUTER_SECCOMP_FIXED_PASS",
                      "READONLY_QA_CAGE_RECEIPT")
            if report_case:
                native_report=parse_native_report(stdout,report_case)
                fuel=native_report["fuel_consumed"]
                raw=None
            else:
                header,sep,raw=stdout.partition(b"\n")
                match=re.fullmatch(rb"PYTHON_READONLY_PASS fuel_consumed=(\d+)\r?",header)
                check(sep and match and 0<int(match[1])<FUEL_LIMIT,"READONLY_QA_FUEL_RECEIPT")
                fuel=int(match[1])
            listener.settimeout(.2)
            try:
                connection,_=listener.accept()
            except TimeoutError:
                pass
            else:
                connection.close()
                raise RuntimeError("READONLY_QA_GUEST_LOOPBACK_REACHED")
        check(source.read_bytes()==source_text.encode() and list(inp.iterdir())==[source]
              and outside.read_bytes()==b"OUTSIDE" and readonly.read_bytes()==b"RO!!"
              and not (runtime/"new.txt").exists() and not (fixture/"scratch").exists(),
              "READONLY_QA_DIRECT_WRITE")
        payloads=manifest["payloads"]
        observed={p.relative_to(fixture).as_posix() for p in runtime.rglob("*") if p.is_file()}
        extras={"runtime/readonly.txt"} | ({"runtime/lib/python314.zip"} if windows_cage else set())
        check(observed==set(payloads)|extras,"READONLY_QA_RUNTIME_COUNT")
        if windows_cage:
            check(python_qa.sha_file(runtime/"lib/python314.zip")==stdlib_zip_hash,"READONLY_QA_WINDOWS_ZIP_CHANGED")
        for name,meta in payloads.items():
            path=fixture.joinpath(*PurePosixPath(name).parts)
            check(not path.is_symlink() and path.stat().st_size==meta["size"]
                  and python_qa.sha_file(path)==meta["sha256"],"READONLY_QA_RUNTIME_HASH")
        if report_case:
            current={p.relative_to(base_root).as_posix():read_plain(p,65536)
                     for p in base_root.rglob("*") if p.is_file()}
            check(current==original and len(service.list_bundles(cid)["revisions"])==1
                  and not (package/"runtime/workspace").exists(),"READONLY_QA_REPORT_BASE_CHANGED")
            network="SOCKET_CREATION_DENIED" if report_case=="report-denied" else "NOT_RUN"
        else:
            network=mediated_save(service,cid,package,base,base_root,original,raw,approved_case)
    check(not root.exists(),"READONLY_QA_CLEANUP")
    receipt={"status":"PASS","os":system,"guest_source_sha":guest_source,"archive_sha256":digest,
            "wasm_sha256":payloads[python_qa.WASM_PATH]["sha256"],"python_version":python_qa.VERSION,
            "fuel_consumed":fuel,"fuel_limit":FUEL_LIMIT,"memory_limit_bytes":128*1024**2,
            "fixed_source_exec":"PASS","readonly_source_runtime":"PASS","synthetic_outside_denial":"PASS",
            "guest_direct_write_denied":"PASS","writable_preopen":False,"stdout_cap_bytes":MAX_OUTPUT,
            "guest_proposal":"PASS","preview_no_write":"PASS","confirmation_required":"PASS","changed_preview_refused":"PASS",
            "new_revision_exact":"PASS","immutable_parent":"PASS","payloads_unchanged":"PASS",
            "host_loopback_positive":"PASS","guest_network_stage":network,"guest_reached_listener":False,
            "actual_guest_connect":"DENIED" if network=="LOOPBACK_CONNECT_DENIED" else "NOT_RUN",
            "external_network_probe":"NOT_RUN","disk_quota":"NOT_RUN","arbitrary_code":"NOT_RUN",
            "product_authority":False,"cleanup":"PASS"}
    if linux_cage:
        receipt.update(native_seccomp_tsync="PASS",native_socket_creation_denial="PASS",
                       native_descendant_denial="PASS",native_exec_denial="PASS",
                       native_thread_inherited_denial="PASS",native_inherited_fd_denial="PASS",native_environment_allowlist="PASS",
                       native_active_capabilities_empty="PASS",native_no_new_privileges="PASS",
                       native_cpu_limit_configured="PASS",native_core_disabled="PASS",
                       native_cpu_timeout_probe="NOT_RUN",native_full_filesystem_boundary="NOT_RUN",
                       native_landlock_fixed_paths="PASS" if landlock else "NOT_RUN",
                       native_landlock_abi=landlock_abi)
    if windows_cage:
        receipt.update(native_appcontainer_token="PASS",creation_time_job="PASS",
                       native_handle_inheritance="PASS",native_environment_exclusion="PASS",
                       native_readonly_source="PASS",native_synthetic_outside="PASS",
                       native_descendant_denial="PASS",native_memory_denial="PASS",
                       native_memory_limit_bytes=512*1024**2 if rust_custody else outer["job_limit_bytes"],
                       native_peak_memory_bytes=None if rust_custody else outer["peak_bytes"],
                       native_job_zero_active="PASS",native_loopback=native_network,
                       native_loopback_exemption_absent="PASS",native_loopback_positive="PASS",
                       native_encoding_stat_open="PASS",native_path_normalization_winerror=int(normalization[1]),
                       native_directory_enumeration="PASS" if dir_status[1]==b"0" else "ACCESS_DENIED",
                       stdlib_zip_sha256=stdlib_zip_hash,stdlib_zip_import="PASS",
                       native_timeout_probe="NOT_RUN",native_full_filesystem_boundary="NOT_RUN")
    if report_case:
        receipt.update(native_report,report_case=report_case,guest_proposal="NOT_RUN",
                       new_revision_exact="NOT_RUN",changed_preview_refused="NOT_RUN",
                       confirmation_required="PASS",preview_no_write="PASS",
                       guest_direct_write_denied="PASS" if report_case=="report-denied" else "NOT_RUN",
                       guest_source_sha256=hashlib.sha256(source_text.encode()).hexdigest(),
                       simulated_owner_confirmation=True,host_framed_output="PASS")
    if approved_case:
        receipt.update(approved_case=approved_case,approved_guest_hash_verified="PASS",
                       guest_source_sha256=hashlib.sha256(source_text.encode()).hexdigest(),
                       guest_captured_stdout=APPROVED_CASES[approved_case][2],
                       guest_result=APPROVED_CASES[approved_case][1],
                       simulated_owner_confirmation=True)
    if rust_custody:
        receipt.update(rust_receipt)
        if linux_cage:
            receipt.update(native_inherited_fd_denial="NOT_RUN",native_cloexec_fd_denial="PASS")
        if windows_cage:
            receipt.update(native_handle_inheritance="NOT_RUN",
                           native_explicit_standard_handle_list="PASS",native_job_zero_active="NOT_RUN",
                           native_loopback_exemption_absent="NOT_RUN",native_exact_token_before_guest="PASS")
    return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-sha",required=True)
    parser.add_argument("--archive",type=Path,required=True)
    args=parser.parse_args()
    try:
        python_qa.source_sha(args.source_sha)
        check(os.environ.get("GITHUB_ACTIONS")=="true"
              and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
              and os.environ.get("GITHUB_REF")=="refs/heads/feat/nova9-revision"
              and os.environ.get("GITHUB_SHA")==args.source_sha
              and python_qa.hex_sha(GUEST_SHA256),"READONLY_QA_CI_SCOPE")
        receipt=run_fixed(args.archive,GUEST_SHA256,GUEST_SOURCE)
        receipt["host_source_sha"]=args.source_sha
        print("PYTHON_READONLY_QA_RECEIPT",json.dumps(receipt,sort_keys=True))
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        code=str(exc)
        print("PYTHON_READONLY_QA_FAILED",code if re.fullmatch(r"(?:READONLY_QA|PYTHON_WASI_QA|WASI_QA)_[A-Z_]+",code) else type(exc).__name__)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
