# Dosya Yolu: REPO_ROOT/tools/build_coding_runtime.py
# Amac: Pinli portable native WASI runtime adayi ve tam manifest (QA only).
# Modul - Python Build | BURAK DEV STANDARD
"""Prepare a native runtime candidate, never a release or product-execution grant."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import tempfile
from tools import verify_fixed_wasi as native
from tools import verify_python_wasi as python_qa
from tools import verify_python_readonly as guest

SCHEMA="nova10.coding-runtime-candidate.v1"
MANIFEST="runtime-manifest.json"
INVENTORY="runtime-inventory.tsv"


def require(ok,code):
    if not ok:
        raise RuntimeError(code)


def inventory(root):
    files={}
    folded=set()
    total=0
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink() and not getattr(path.stat(),"st_file_attributes",0)&0x400,
                "CODING_RUNTIME_NONPLAIN")
        if path.is_dir():
            continue
        relative=path.relative_to(root).as_posix()
        if relative==MANIFEST:
            continue
        require(path.is_file() and relative.casefold() not in folded
                and len(files)<1100 and 0<=path.stat().st_size<=64*1024**2,"CODING_RUNTIME_INVENTORY")
        total+=path.stat().st_size
        require(total<=256*1024**2,"CODING_RUNTIME_TOTAL")
        folded.add(relative.casefold())
        files[relative]={"size":path.stat().st_size,"sha256":python_qa.sha_file(path)}
    return files


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")+b"\n"


def verify(root,expected):
    require(re.fullmatch(r"[a-f0-9]{64}",expected) is not None and root.is_dir()
            and not root.is_symlink(),"CODING_RUNTIME_ROOT")
    manifest=root/MANIFEST
    require(manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size<=256*1024,
            "CODING_RUNTIME_MANIFEST")
    data=manifest.read_bytes()
    require(hashlib.sha256(data).hexdigest()==expected,"CODING_RUNTIME_MANIFEST_HASH")
    value=json.loads(data,object_pairs_hook=python_qa.unique_json)
    require(type(value) is dict and data==canonical(value) and value.get("schema")==SCHEMA and value.get("qa_only") is True
            and value.get("distribution_ready") is False and value.get("product_authority") is False,
            "CODING_RUNTIME_SCHEMA")
    require(value.get("files")==inventory(root),"CODING_RUNTIME_PAYLOAD")
    notice_path=root/"licenses/THIRD-PARTY-NOTICES.zip"
    notice_sha=value.get("notice_archive_sha256")
    require((notice_sha is None)==(not notice_path.exists()),"CODING_RUNTIME_NOTICE_MANIFEST")
    if notice_sha is not None:
        from tools.collect_coding_notices import verify as verify_notices
        verify_notices(notice_path,notice_sha)

    rows=root/INVENTORY
    require(rows.is_file() and python_qa.sha_file(rows)==value.get("runtime_inventory_sha256"),
            "CODING_RUNTIME_INVENTORY_HASH")
    payload={p:v for p,v in value["files"].items() if p!=INVENTORY}
    require(rows.read_bytes()==inventory_rows(payload),"CODING_RUNTIME_INVENTORY_ROWS")
    return value


def inventory_rows(files):
    return "".join(f"{meta['sha256']}\t{path}\n" for path,meta in sorted(files.items())).encode("ascii")


def build(guest_archive,sdk_archive,out,*,notice_archive=None,notice_sha256=None):
    system=platform.system()
    require((notice_archive is None)==(notice_sha256 is None),"CODING_RUNTIME_NOTICE_INPUT")
    if notice_archive is not None:
        from tools.collect_coding_notices import verify as verify_notices
        verify_notices(notice_archive,notice_sha256)
    require(system in ("Windows","Linux") and platform.machine().lower() in ("amd64","x86_64"),
            "CODING_RUNTIME_PLATFORM")
    require(not out.exists() and out.parent.is_dir(),"CODING_RUNTIME_DEST")
    with tempfile.TemporaryDirectory(prefix="nova10-runtime-build-") as temp:
        root=Path(temp).resolve()
        fixture=root/"fixture"
        manifest=python_qa.verify_and_extract(guest_archive,guest.GUEST_SHA256,guest.GUEST_SOURCE,fixture)
        zip_hash=guest.windows_stdlib_archive(fixture,manifest["payloads"])
        sdk=root/"sdk"
        native.extract_sdk(sdk_archive,system,sdk)
        exe=native.compile_fixed(root,sdk,system,readonly_guest=True,linux_cage=system=="Linux",
                                 landlock=system=="Linux",windows_cage=system=="Windows",
                                 rust_cage=True,approved_source=True,exec_report=True)
        candidate=root/"candidate"
        candidate.mkdir()
        shutil.copytree(fixture,candidate/"fixture")
        shutil.copyfile(exe,candidate/exe.name)
        dll="wasmtime.dll" if system=="Windows" else "libwasmtime.so"
        shutil.copyfile(root/dll,candidate/dll)
        if system=="Linux":
            (candidate/exe.name).chmod(0o700)
        notices=candidate/"licenses"
        notices.mkdir()
        shutil.copyfile(sdk/"LICENSE",notices/"LICENSE.wasmtime")
        shutil.copyfile(fixture/"runtime/LICENSE.cpython",notices/"LICENSE.cpython")
        if notice_archive is not None:
            shutil.copyfile(notice_archive,notices/"THIRD-PARTY-NOTICES.zip")
            require(python_qa.sha_file(notices/"THIRD-PARTY-NOTICES.zip")==notice_sha256,"CODING_RUNTIME_NOTICE_COPY")
        (notices/"NOTICE-CANDIDATE.txt").write_text(
            "QA-only native coding runtime candidate. CPython 3.14.11 and Wasmtime 52.0.1\n"
            "Official source and SDK licenses retained. " +
            ("Conservative target-closure notice inventory included.\n" if notice_archive is not None else
             "Transitive linked notice inventory pending.\n") +
            "No release, distribution or execution authority granted.\n",encoding="utf-8")
        files=inventory(candidate)
        row_bytes=inventory_rows(files)
        (candidate/INVENTORY).write_bytes(row_bytes)
        inventory_sha=hashlib.sha256(row_bytes).hexdigest()
        files=inventory(candidate)
        adapter=hashlib.sha256(f"nova10.fixed-wasi-adapter.v1\n{files[exe.name]['sha256']}\n{files[dll]['sha256']}".encode()).hexdigest()
        record={"schema":SCHEMA,"platform":system,"qa_only":True,"distribution_ready":False,
                "product_authority":False,"guest_archive_sha256":guest.GUEST_SHA256,
                "guest_source_sha":guest.GUEST_SOURCE,"stdlib_zip_sha256":zip_hash,
                "sdk_archive_sha256":native.verify_archive(sdk_archive,system),
                "adapter_composite_sha256":adapter,"runtime_inventory_sha256":inventory_sha,"files":files,
                "notice_archive_sha256":notice_sha256}
        raw=canonical(record)
        (candidate/MANIFEST).write_bytes(raw)
        digest=hashlib.sha256(raw).hexdigest()
        verify(candidate,digest)
        shutil.copytree(candidate,out)
        verify(out,digest)
    return {"manifest_sha256":digest,"runtime_inventory_sha256":inventory_sha,"file_count":len(files),"platform":system,"qa_only":True,
            "distribution_ready":False,"product_authority":False,"notice_archive_sha256":notice_sha256}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest",type=Path,required=True)
    parser.add_argument("--sdk",type=Path)
    parser.add_argument("--source-sha")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--notice-archive",type=Path)
    parser.add_argument("--notice-sha256")
    args=parser.parse_args()
    if args.source_sha is not None:
        python_qa.source_sha(args.source_sha)
        require(os.environ.get("GITHUB_ACTIONS")=="true"
                and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
                and os.environ.get("GITHUB_REF")=="refs/heads/feat/nova9-revision"
                and os.environ.get("GITHUB_SHA")==args.source_sha,"CODING_RUNTIME_CI_SCOPE")
    guest_archive=args.guest.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="nova10-coding-sdk-") as temp:
        sdk=args.sdk.resolve(strict=True) if args.sdk else native.download(Path(temp),platform.system())
        result=build(guest_archive,sdk,args.out.resolve(),notice_archive=args.notice_archive.resolve(strict=True) if args.notice_archive else None,
                     notice_sha256=args.notice_sha256)
    if args.source_sha:
        result["host_source_sha"]=args.source_sha
    print("CODING_RUNTIME_CANDIDATE_RECEIPT",json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":
    main()
