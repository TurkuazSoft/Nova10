# Dosya Yolu: REPO_ROOT/tools/collect_coding_notices.py
# Amac: Pinli C API ve CPython/WASI runtime icin upstream lisans bildirimlerini derle
# Modul - Python Build | BURAK DEV STANDARD
"""Conservative notice collection for exact upstream inputs, not legal clearance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path,PurePosixPath
import re
import tarfile
import tomllib
import urllib.request
import zipfile

LOCK=Path(__file__).with_name("coding-notices-lock.json")
SCHEMA="nova10.coding-runtime-notices.v1"
MAX_DOWNLOAD=150*1024**2
MAX_TEXT=2*1024**2
MAX_ENTRIES=1800
NAME=re.compile(r"^(license|licence|notice|copyright|copying|unlicense)(?:[._-]|$)",re.I)
SAFE_PACKAGE=re.compile(r"[A-Za-z0-9_-]+\Z")
VERSION=re.compile(r"[A-Za-z0-9.+_-]+\Z")
MISSING={"fxprof-processed-profile":["fxprof-apache","fxprof-mit"],"ittapi":["ittapi-bsd","ittapi-gpl"],"wast":["wast-license"]}


def sha(raw):return hashlib.sha256(raw).hexdigest()
def sha_file(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")+b"\n"
def require(ok,code):
    if not ok:raise RuntimeError(code)


def checked_fetch(url,digest,path,limit=MAX_DOWNLOAD):
    if path.is_file():
        require(not path.is_symlink() and path.stat().st_size<=limit and sha_file(path)==digest,"NOTICE_INPUT_HASH")
        return path
    require(url.startswith("https://") and re.fullmatch(r"[a-f0-9]{64}",digest),"NOTICE_INPUT_PIN")
    with urllib.request.urlopen(url,timeout=90) as response,path.open("xb") as out:
        require(response.geturl().startswith("https://"),"NOTICE_INPUT_REDIRECT")
        total=0
        while data:=response.read(65536):
            total+=len(data);require(total<=limit,"NOTICE_INPUT_LIMIT");out.write(data)
    require(sha_file(path)==digest,"NOTICE_INPUT_HASH")
    return path


def notice_name(path):
    parts=PurePosixPath(path).parts
    return bool(parts and (NAME.match(parts[-1]) or any(p.lower()=="licenses" for p in parts[:-1])
                           or parts[-1] in ("REUSE.toml","dep5")))


def read_member(tar,member):
    require(member.isfile() and 0<member.size<=MAX_TEXT,"NOTICE_MEMBER_LIMIT")
    reader=tar.extractfile(member);require(reader is not None,"NOTICE_MEMBER_READ")
    data=reader.read(MAX_TEXT+1);require(len(data)==member.size,"NOTICE_MEMBER_LENGTH")
    return data


def collect(inputs,cache,out):
    lock_raw=LOCK.read_bytes();lock=json.loads(lock_raw)
    require(lock["schema"]=="nova10.coding-notice-lock.v1","NOTICE_LOCK_SCHEMA")
    require(len(lock["packages"])==239 and sum("crate_sha256" in p for p in lock["packages"])==200,
            "NOTICE_LOCK_COUNT")
    require(not out.exists(),"NOTICE_OUTPUT_EXISTS")
    inputs.mkdir(parents=True,exist_ok=True)
    wasmtime=checked_fetch(lock["wasmtime"]["source_url"],lock["wasmtime"]["source_sha256"],
                           inputs/"wasmtime-v52.0.1-source.tar.gz")
    cpython=checked_fetch(lock["cpython"]["source_url"],lock["cpython"]["source_sha256"],
                          inputs/"Python-3.14.11.tar.xz")
    texts={};sources={};records=[];host_records=[];fixed={};sources_archive={}
    host=lock["nova10_host"]
    host_lock=LOCK.parents[1]/"Cargo.lock"
    require(sha_file(host_lock)==host["cargo_lock_sha256"] and len(host["packages"])==14,"NOTICE_HOST_LOCK")
    host_by={(p["name"],p["version"]):p for p in tomllib.loads(host_lock.read_text(encoding="utf-8"))["package"]}
    for p in host["packages"]:
        require(host_by[p["name"],p["version"]].get("checksum")==p["crate_sha256"],"NOTICE_HOST_CRATE_LOCK")
    def add(raw):
        require(0<len(raw)<=MAX_TEXT,"NOTICE_TEXT_LIMIT")
        digest=sha(raw);texts[digest]=raw
        return digest
    def rec(path,raw):return {"path":path,"sha256":add(raw)}
    # Exact source release and full CMake default feature closure from the
    # upstream release build. Validate graph identities/checksums against Cargo.lock.
    w=lock["wasmtime"];root=f"wasmtime-{w['version']}/"
    with tarfile.open(wasmtime,"r:gz") as tar:
        def exact(relative,pin):
            raw=read_member(tar,tar.getmember(root+relative))
            require(sha(raw)==pin,"NOTICE_WASMTIME_SOURCE_PIN")
            return raw
        cargo=tomllib.loads(exact("Cargo.lock",w["cargo_lock_sha256"]).decode("utf-8"))["package"]
        by={(x["name"],x["version"]):x for x in cargo}
        exact("ci/build-release-artifacts.sh",w["release_build_script_sha256"])
        cmake=exact("crates/c-api/cmake/features.cmake",w["feature_cmake_sha256"])
        require(re.findall(r"^feature\(([^ ]+) ON\)$",cmake.decode(),re.M)==w["features"],"NOTICE_WASMTIME_FEATURES")
        primary=rec("LICENSE",read_member(tar,tar.getmember(root+"LICENSE")))
        upstream=[rec(m.name.removeprefix(root),read_member(tar,m)) for m in tar.getmembers()
                  if m.isfile() and m.name.startswith(root) and notice_name(m.name) and m.size and m.size<=MAX_TEXT]
        sources["wasmtime"]={"source_url":w["source_url"],"source_sha256":w["source_sha256"],"source_commit":w["source_commit"],
                            "notices":sorted(upstream,key=lambda x:x["path"])}
        for p in lock["packages"]:
            ident=(p["name"],p["version"]);require(ident in by,"NOTICE_CRATE_UNKNOWN")
            item=by[ident]
            if "crate_sha256" in p:
                require(item.get("checksum")==p["crate_sha256"] and item.get("source","").startswith("registry+"),"NOTICE_CRATE_LOCK")
            else:
                require(not item.get("source"),"NOTICE_CRATE_LOCAL")
                path=p["upstream_path"]
                refs=[r for r in upstream if r["path"].startswith(path+"/")]
                records.append({**p,"source_url":w["source_url"],"notices":[primary,*refs]})
    # Upstream exact file notices: pinned SHA-256 and Git blob identity.
    fixed_dir=inputs/"notices-fixed";fixed_dir.mkdir(exist_ok=True)
    for item in lock["fixed_notices"]:
        path=checked_fetch(item["url"],item["sha256"],fixed_dir/(item["name"]+".txt"),MAX_TEXT)
        raw=path.read_bytes()
        require(len(raw)==item["size"] and hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()==item["git_blob"],
                "NOTICE_UPSTREAM_BLOB")
        fixed[item["name"]]={**item,"sha256":add(raw)}
    sources["wasi_sdk"]={**lock["wasi_sdk"],"notices":[r for n,r in fixed.items() if n.startswith(("wasi-","llvm-"))]}
    # CPython's doc/license.rst also carries bundled third-party notices (e.g.
    # expat, libmpdec, zlib, Unicode); preserve explicit HACL MIT headers.
    pyroot=f"Python-{lock['cpython']['version']}/"
    with tarfile.open(cpython,"r:xz") as tar:
        refs=[]
        for m in tar.getmembers():
            if not m.isfile() or not m.name.startswith(pyroot) or not m.size:continue
            relative=m.name.removeprefix(pyroot)
            if notice_name(relative) or relative=="Doc/license.rst":
                refs.append(rec(relative,read_member(tar,m)))
            elif relative.startswith("Modules/_hacl/") and relative.endswith((".c",".h")):
                with tar.extractfile(m) as f:prefix=f.read(4096)
                match=re.match(rb"\s*(/\* MIT License.*?\*/)",prefix,re.S)
                if match:refs.append(rec(relative+"#license-header",match[1]))
        require({"LICENSE","Doc/license.rst","Doc/copyright.rst","Modules/expat/COPYING"}<={x["path"] for x in refs},
                "NOTICE_PYTHON_PRIMARY")
        require(any("#license-header" in r["path"] for r in refs),"NOTICE_PYTHON_HACL")
        sources["cpython"]={**lock["cpython"],"notices":sorted(refs,key=lambda x:x["path"])}
    # Do not install or execute an upstream crate. Read its checked archive.
    crates=inputs/"crates";crates.mkdir(exist_ok=True)
    def archive_for(p):
        name,version=p["name"],p["version"]
        require(SAFE_PACKAGE.fullmatch(name) and VERSION.fullmatch(version),"NOTICE_CRATE_NAME")
        filename=f"{name}-{version}.crate"
        candidates=list(cache.glob("*/"+filename)) if cache is not None else []
        require(len(candidates)<=1,"NOTICE_CRATE_CACHE_AMBIGUOUS")
        url=f"https://static.crates.io/crates/{name}/{filename}"
        path=candidates[0] if candidates else crates/filename
        return p,url,checked_fetch(url,p["crate_sha256"],path)
    def collect_crates(pins,destination):
        with ThreadPoolExecutor(max_workers=8) as pool:
            for p,url,path in pool.map(archive_for,pins):
                prefix=f"{p['name']}-{p['version']}/"
                with tarfile.open(path,"r:gz") as tar:
                    refs=[rec(m.name.removeprefix(prefix),read_member(tar,m)) for m in tar.getmembers() if
                          m.name.startswith(prefix) and m.isfile() and m.size and notice_name(m.name)]
                if not refs:
                    require(p["name"] in MISSING,"NOTICE_CRATE_LICENSE_MISSING")
                    refs=[{"path":fixed[name]["url"],"sha256":fixed[name]["sha256"]} for name in MISSING[p["name"]]]
                require(bool(refs),"NOTICE_CRATE_LICENSE_MISSING")
                if p.get("include_source_archive"):
                    raw=path.read_bytes();require(sha(raw)==p["crate_sha256"],"NOTICE_MPL_SOURCE")
                    sources_archive[f"sources/{path.name}"]=raw
                destination.append({**p,"source_url":url,"notices":sorted(refs,key=lambda x:x["path"])})
    collect_crates([p for p in lock["packages"] if "crate_sha256" in p],records)
    collect_crates(host["packages"],host_records)
    require(len(records)==239 and len(host_records)==14 and len(texts)<=MAX_ENTRIES,"NOTICE_COLLECTION_COUNT")
    data={"schema":SCHEMA,"lock_sha256":sha(lock_raw),"scope":"conservative exact full C API normal/build target closure, plus upstream SDK and CPython source notices",
          "packages":sorted(records,key=lambda x:(x["name"],x["version"])),
          "nova10_host_packages":sorted(host_records,key=lambda x:(x["name"],x["version"])),"source_components":sources,
          "embedded_sources":[{"path":p,"sha256":sha(b)} for p,b in sorted(sources_archive.items())],
          "texts":[{"path":f"texts/{h}.txt","sha256":h,"size":len(b)} for h,b in sorted(texts.items())],
          "distribution_legal_clearance":False}
    payload={"NOTICE-INDEX.json":canonical(data),
        "README.txt":b"Nova10 coding runtime: exact upstream source and license notice inventory.\nSee NOTICE-INDEX.json for each package, SPDX declaration, source URL and text hash.\nThe ittapi packages use the upstream dual-license BSD-3-Clause alternative.\nMPL option-ext exact source archive included. Build-only and platform-only notices conservatively retained.\nThis inventory does not authorize production distribution or replace the product acceptance gate.\n",
        **{f"texts/{h}.txt":raw for h,raw in texts.items()},**sources_archive}
    with out.open("xb") as stream,zipfile.ZipFile(stream,"w",allowZip64=False) as archive:
        for name,raw in sorted(payload.items()):
            item=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            item.compress_type=zipfile.ZIP_DEFLATED;item.external_attr=0o100644<<16
            archive.writestr(item,raw)
    verify(out)
    return {"notice_archive_sha256":sha_file(out),"packages":len(records),"host_packages":len(host_records),"unique_texts":len(texts),
            "size":out.stat().st_size,"distribution_legal_clearance":False}


def verify(path,expected_sha256=None):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=16*1024**2,"NOTICE_ARCHIVE_LIMIT")
    if expected_sha256 is not None:
        require(re.fullmatch(r"[a-f0-9]{64}",expected_sha256) and sha_file(path)==expected_sha256,"NOTICE_ARCHIVE_SHA")
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist();require(len(names)==len(set(names)) and len(names)<=MAX_ENTRIES+3,"NOTICE_ARCHIVE_COUNT")
        infos=archive.infolist()
        require(all(0<=x.file_size<=MAX_TEXT and not x.is_dir() for x in infos)
                and sum(x.file_size for x in infos)<=16*1024**2,"NOTICE_ARCHIVE_EXPANDED")
        raw=archive.read("NOTICE-INDEX.json");index=json.loads(raw)
        require(raw==canonical(index),"NOTICE_INDEX_CANONICAL")
        lock=json.loads(LOCK.read_bytes())
        require(index["schema"]==SCHEMA and index["lock_sha256"]==sha(LOCK.read_bytes()) and
                index["distribution_legal_clearance"] is False and len(index["packages"])==239 and len(index["nova10_host_packages"])==14,"NOTICE_INDEX")
        expected={"README.txt","NOTICE-INDEX.json"}
        hashes=set()
        for row in index["texts"]+index["embedded_sources"]:
            p,digest=row["path"],row["sha256"]
            require(p not in expected and sha(archive.read(p))==digest,"NOTICE_ARCHIVE_TAMPER")
            expected.add(p);hashes.add(digest)
        require(expected==set(names),"NOTICE_ARCHIVE_EXTRA")
        for records,pins in ((index["packages"],lock["packages"]),(index["nova10_host_packages"],lock["nova10_host"]["packages"])):
            for package,pinned in zip(records,pins,strict=True):
                require(all(package.get(k)==v for k,v in pinned.items()),"NOTICE_INDEX_PACKAGE")
                require(package["notices"] and all(r["sha256"] in hashes for r in package["notices"]),"NOTICE_DANGLING")
        for component in index["source_components"].values():
            require(component["notices"] and all(r["sha256"] in hashes for r in component["notices"]),"NOTICE_COMPONENT_DANGLING")
        for notice in lock["fixed_notices"]:
            require(notice["sha256"] in hashes,"NOTICE_FIXED_MISSING")
    return index


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs",type=Path,required=True);p.add_argument("--crate-cache",type=Path)
    p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    result=collect(a.inputs.resolve(),a.crate_cache.resolve() if a.crate_cache else None,a.out.resolve())
    print("CODING_NOTICE_INVENTORY_RECEIPT",json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":main()
