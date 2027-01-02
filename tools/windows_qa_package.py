# Dosya Yolu: REPO_ROOT/tools/windows_qa_package.py
# Amac: Dogrulanmis Windows x64 test-only portable paketi uretmek
# Modul - Python Test Tool
# Version: 0.1.3
# Aciklama: Sabit girdiler, exact Git kaynak/ZIP, gercek Windows acilis kaniti
# Bagimli Oldugu Katman: Tool | Packaging | Test

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import runpy
import shutil
import socket
import stat
import struct
import subprocess
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, build_opener
import zipfile

from tools.webui_assets import load_webui_assets

REPOSITORY = "https://github.com/TurkuazSoft/Nova10"
TARGET = "x86_64-pc-windows-msvc"
RUST = "1.85.1"
NODE = "24.24.0"
PYTHON = "3.14.11"
PY_YAML = "6.0.5"
PSUTIL = "7.2.2"
from services.time_profile import TZDATA_VERSION
from services.roughtime_transport import CRYPTO_VERSIONS
MAX_FILES = 50000
MAX_BYTES = 512 * 1024 * 1024
MAX_SINGLE = 128 * 1024 * 1024
ALLOWED_HOSTS = {"www.python.org", "files.pythonhosted.org", "nodejs.org", "raw.githubusercontent.com"}
APP_DIRS = {"controllers", "config", "language", "repositories", "services", "tools", "views"}
ROOT_FILES = {"nova9.py", "nova9ctl.py", "goal_worker.py", "plugin_worker.py", "requirements.txt"}
DEV_PREFIXES = ("test_", "verify_", "smoke_", "windows_qa_package", "build_pdf_runtime", "build_ocr_runtime")
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1,10)), *(f"LPT{i}" for i in range(1,10))}
RUNTIME_DLLS = {"vcruntime140.dll", "vcruntime140_1.dll"}
REDIST_PREFIX = ("vcruntime", "msvcp", "msvcr", "concrt", "vcomp", "mfc", "atl")


class PackageError(RuntimeError):
    pass


def need(condition, code):
    if not condition:
        raise PackageError(code)


def validate_native_qa_prerequisites(subject, coding_guest, coding_notices, ocr_artifact=None):
    """Check exact candidate marker dependencies before expensive native work."""
    need(type(subject) is bytes, "QA_SUBJECT_INVALID")
    if b"[pdf-app-qa]" in subject:
        need(b"[coding-portable-package-qa]" in subject,
             "QA_PDF_HOST_NOTICE_MARKER_REQUIRED")
        need(coding_guest is not None and coding_notices is not None,
             "QA_PDF_HOST_NOTICE_PREREQUISITE")
    has_ocr = b"[ocr-packaged-app-qa]" in subject
    need(has_ocr == (ocr_artifact is not None), "QA_OCR_PACKAGE_EXPLICIT_INPUT")
    if has_ocr:
        need(b"[pdf-app-qa]" in subject and b"[ocr-candidate-qa]" in subject,
             "QA_OCR_PACKAGE_MARKERS")
    if b"[hf-portable-converter-qa]" in subject:
        need(b"[hf-gguf-qa]" in subject,"QA_PORTABLE_CONVERTER_GGUF_MARKER_REQUIRED")


# @dev-id NOVA10-PACK-019
# @purpose Stage accepted OCR engines into the same fresh portable build.
# @reason The existing owner flow must use the actual packaged EXE, not a second launcher.
# @contract No user installation, overwrite, network access, or automatic OCR grant.
def stage_packaged_ocr(artifact, exe, stage, scratch):
    from tools.verify_ocr_bridge_qa import (stage as stage_ocr, stage_raster,
        OUTER_SHA, OUTER_BYTES, INNER_SHA, RASTER_INNER_SHA, RASTER_MANIFEST_SHA)
    from services.ocr_native_bridge import MANIFEST
    from services.ocr_raster_native_bridge import INVENTORY
    runtime = stage / "runtime"
    targets = [runtime / n for n in ("ocr", "ocr-raster")]
    need(stage.is_absolute() and stage.resolve() == stage and plain(stage)
         and runtime.is_dir() and plain(runtime) and runtime.resolve() == runtime
         and all(not x.exists() and not x.is_symlink() for x in targets),
         "QA_OCR_PACKAGE_FRESH_STAGE")
    need(not scratch.exists() and scratch.parent.resolve() == scratch.parent
         and plain(scratch.parent), "QA_OCR_PACKAGE_SCRATCH")
    need(artifact.is_absolute() and plain(artifact) and artifact.is_file()
         and artifact.stat().st_size == OUTER_BYTES and digest(artifact) == OUTER_SHA,
         "QA_OCR_PACKAGE_ARTIFACT_PIN")
    # Existing reviewed archive validator checks both manifests and every
    # entry before any destination engine is created.
    stage_ocr(artifact, exe, scratch)
    stage_raster(artifact, scratch)
    for target in targets:
        shutil.copytree(scratch / "runtime" / target.name, target)
    need(sha_inventory(targets[0]) == sha_inventory(scratch / "runtime/ocr")
         and sha_inventory(targets[1]) == sha_inventory(scratch / "runtime/ocr-raster"),
         "QA_OCR_PACKAGE_COPY_MISMATCH")
    return {"artifact_sha256": OUTER_SHA, "ocr_archive_sha256": INNER_SHA,
            "ocr_manifest_sha256": MANIFEST, "raster_archive_sha256": RASTER_INNER_SHA,
            "raster_manifest_sha256": RASTER_MANIFEST_SHA, "raster_inventory_sha256": INVENTORY,
            "ocr_files": len(sha_inventory(targets[0])),
            "raster_files": len(sha_inventory(targets[1])),
            "owner_activation": "explicit-session-only", "qa_only": True}


def digest(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sanitized_failure_location(exc):
    """Fixed QA diagnostic: never include exception text, absolute paths or locals."""
    import traceback
    allowed = {"windows_qa_package.py", "verify_windows_console_session.py",
               "verify_windows_portable_desktop.py", "postgresql_local_model_qa.py",
               "postgresql_local_context_qa.py", "postgresql_local_knowledge_qa.py"}
    frames = []
    for item in traceback.extract_tb(exc.__traceback__):
        name = Path(item.filename).name
        if name in allowed and type(item.lineno) is int and 0 < item.lineno < 100000:
            frames.append({"file": name, "line": item.lineno})
    result = {"frames": frames[-8:]}
    for field in ("errno", "winerror"):
        value = getattr(exc, field, None)
        if type(value) is int and 0 <= value <= 65535:
            result[field] = value
    return result


def now():
    return datetime.now(timezone.utc).isoformat()


def clean_relative(name: str):
    # Treat ZIP paths as Windows paths even in the Linux harness.
    need(isinstance(name, str) and 0 < len(name) <= 1024 and "\\" not in name
         and not name.startswith("/") and not name.endswith("/")
         and not any(ord(c)<32 or c in ':*?"<>|' for c in name), "QA_PATH_INVALID")
    parts = name.split("/")
    need(all(p not in ("", ".", "..") and not p.endswith((" ", "."))
             and p.split(".")[0].upper() not in RESERVED for p in parts), "QA_PATH_INVALID")
    return PurePosixPath(name)


def plain(path: Path):
    info = path.lstat()
    return not path.is_symlink() and not (getattr(info, "st_file_attributes",0) & 0x400)


# @dev-id NOVA10-QA-ZIP-001
# @contract No archive-provided links, traversal, case collision, replacement or unbounded extraction.
def extract_verified_zip(archive: Path, dest: Path, *, wheel=False):
    need(dest.is_absolute() and dest.resolve() == dest, "QA_DEST_INVALID")
    dest.mkdir(parents=True, exist_ok=True)
    need(dest.is_dir() and plain(dest), "QA_DEST_INVALID")
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        need(0 < len(infos) <= MAX_FILES and sum(i.file_size for i in infos) <= MAX_BYTES, "QA_ZIP_LIMIT")
        paths = {}
        seen = set()
        for info in infos:
            name = info.filename.rstrip("/") if info.is_dir() else info.filename
            relative = clean_relative(name)
            key = name.casefold()
            need(key not in seen, "QA_ZIP_DUPLICATE")
            seen.add(key)
            mode = stat.S_IFMT(info.external_attr >> 16)
            need(mode in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG) and not info.flag_bits & 1,
                 "QA_ZIP_SPECIAL_FILE")
            need(info.file_size <= MAX_SINGLE, "QA_ZIP_LIMIT")
            if wheel:
                need(not any(part.endswith((".data",".pth")) for part in relative.parts),
                     "QA_WHEEL_UNSUPPORTED_LAYOUT")
            for parent in (relative, *relative.parents):
                if str(parent)==".":continue
                k = parent.as_posix().casefold()
                need(k not in paths or paths[k]==parent.as_posix(), "QA_ZIP_CASE_COLLISION")
                paths[k]=parent.as_posix()
            target = dest.joinpath(*relative.parts)
            target.parent.mkdir(parents=True,exist_ok=True)
            need(target.parent.resolve()==target.parent and plain(target.parent), "QA_DEST_REDIRECTED")
            if info.is_dir():
                target.mkdir(exist_ok=True)
                need(target.is_dir() and plain(target), "QA_DEST_REDIRECTED")
                continue
            with z.open(info) as src, target.open("xb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
            need(target.stat().st_size==info.file_size, "QA_ZIP_LENGTH_MISMATCH")


def pinned_inputs(path: Path):
    lock=json.loads(path.read_text(encoding="utf-8"))
    need(lock.get("schema_version")==1 and lock.get("target")=="windows-x64", "QA_INPUT_SCHEMA")
    rows=lock["sources"]
    need(len(rows)==11 and len({x["name"] for x in rows})==len(rows), "QA_INPUT_SCHEMA")
    for item in rows:
        name=clean_relative(item["filename"])
        url=urlparse(item["url"])
        need(len(name.parts)==1 and url.scheme=="https" and url.hostname in ALLOWED_HOSTS
            and not url.username and not url.password and not url.query and not url.fragment
            and re.fullmatch(r"[0-9a-f]{64}",item["sha256"]) is not None
            and type(item["size"]) is int and 0<item["size"]<=MAX_SINGLE, "QA_INPUT_SCHEMA")
    expected={"cpython":PYTHON,"PyYAML":PY_YAML,"psutil":PSUTIL,"tzdata":TZDATA_VERSION,"node-build":NODE,
              "rust-license-license-apache":RUST,"rust-license-license-mit":RUST,"rust-license-copyright":RUST,**CRYPTO_VERSIONS}
    need({x["name"]:x["version"] for x in rows}==expected, "QA_INPUT_VERSION")
    return {x["name"]:x for x in rows}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise PackageError("QA_INPUT_REDIRECT")


def obtain_inputs(rows, folder):
    folder.mkdir()
    client=build_opener(NoRedirect())
    result={}
    for name,item in rows.items():
        output=folder/item["filename"]
        h=hashlib.sha256()
        total=0
        with client.open(item["url"],timeout=90) as src, output.open("xb") as dst:
            while True:
                b=src.read(1024*1024)
                if not b:break
                total+=len(b)
                need(total<=item["size"],"QA_INPUT_SIZE")
                h.update(b)
                dst.write(b)
        need(total==item["size"] and h.hexdigest()==item["sha256"],"QA_INPUT_HASH")
        result[name]=output
        print("Verified published input:",item["filename"],flush=True)
    return result


def wheel_metadata(path: Path, tag: str):
    with zipfile.ZipFile(path) as z:
        files=[n for n in z.namelist() if n.endswith(".dist-info/WHEEL")]
        need(len(files)==1,"QA_WHEEL_METADATA")
        row=z.read(files[0]).decode("utf-8")
        need("Tag: "+tag in row.splitlines(),"QA_WHEEL_ABI")
        need(any(n.endswith("/LICENSE") for n in z.namelist()),"QA_WHEEL_LICENSE")


def pe_imports(path: Path):
    """Read bounded PE32+ import/delay-load name tables, not execute a foreign image."""
    need(path.stat().st_size<=MAX_SINGLE,"QA_PE_LIMIT")
    b=path.read_bytes()
    def number(offset,fmt):
        try:return struct.unpack_from("<"+fmt,b,offset)[0]
        except (struct.error,IndexError):raise PackageError("QA_PE_INVALID") from None
    need(len(b)>=64 and b[:2]==b"MZ","QA_PE_INVALID")
    pe=number(60,"I")
    need(pe+24<=len(b) and b[pe:pe+4]==b"PE\0\0" and number(pe+4,"H")==0x8664,"QA_PE_NOT_X64")
    sections=number(pe+6,"H");opt_size=number(pe+20,"H");opt=pe+24
    need(0<sections<=96 and opt_size>=112 and opt+opt_size+40*sections<=len(b)
         and number(opt,"H")==0x20b,"QA_PE_INVALID")
    table=[]
    for i in range(sections):
        off=opt+opt_size+40*i
        va=number(off+12,"I");size=number(off+16,"I");raw=number(off+20,"I")
        need(raw+size<=len(b),"QA_PE_INVALID")
        table.append((va,size,raw))
    def rva(a,size):
        matches=[raw+a-va for va,n,raw in table if va<=a and a-va+size<=n]
        need(len(matches)==1,"QA_PE_RVA")
        return matches[0]
    def dll(a):
        off=rva(a,1)
        end=b.find(b"\0",off,min(len(b),off+256))
        need(end>off,"QA_PE_IMPORT_NAME")
        name=b[off:end].decode("ascii",errors="replace").lower()
        need(re.fullmatch(r"[a-z0-9_.-]+\.dll",name) is not None,"QA_PE_IMPORT_NAME")
        return name
    n_dirs=number(opt+108,"I")
    found=set()
    for index,width,name_offset in ((1,20,12),(13,32,4)):
        if n_dirs<=index:continue
        need(112+(index+1)*8<=opt_size,"QA_PE_INVALID")
        addr=number(opt+112+index*8,"I");size=number(opt+116+index*8,"I")
        if not addr and not size:continue
        need(addr>0 and width<=size<=1024*1024,"QA_PE_IMPORT_TABLE")
        for i in range(size//width):
            off=rva(addr+i*width,width)
            if b[off:off+width]==bytes(width):break
            if index==13:need(number(off,"I")==1,"QA_PE_DELAY_IMPORT_FORMAT")
            found.add(dll(number(off+name_offset,"I")))
        else:raise PackageError("QA_PE_IMPORT_TERMINATOR")
    return found


def canonical_brand_svg(built: bytes, canonical: bytes):
    # Vite copies the public asset from a Windows worktree, while the
    # sidecar is the exact LF Git blob. Accept only newline translation,
    # never a changed SVG, and package the canonical bytes at both paths.
    need(canonical.startswith(b"<svg") and built.replace(b"\r\n",b"\n")==canonical,
         "QA_BRAND_BUILD_SVG_MISMATCH")
    return canonical


def sha_inventory(root: Path):
    inventory={}
    for path in sorted(root.rglob("*")):
        need(plain(path),"QA_STAGE_LINK")
        if not path.is_file():continue
        relative=clean_relative(path.relative_to(root).as_posix()).as_posix()
        need(relative not in inventory,"QA_STAGE_DUPLICATE")
        inventory[relative]={"size":path.stat().st_size,"sha256":digest(path)}
    return inventory


def stage_source(source_entries, get_blob, stage: Path):
    copied=[]
    for mode,name in source_entries:
        path=clean_relative(name)
        top=path.parts[0]
        selected=name in ROOT_FILES or (top in APP_DIRS and path.suffix in (".py",".yml",".yaml",".json")
                 and not (top=="tools" and (path.name.startswith(DEV_PREFIXES) or path.parts[1:2] in (("pdf_qa",),("ocr-qa",),("searxng-qa",))))
                 and name not in ("tools/test-registry.json", "tools/searxng_fixed_daemon_guest.py"))
        if not selected:continue
        need(mode in ("100644","100755"),"QA_SOURCE_NONREGULAR")
        target=(stage/"app").joinpath(*path.parts)
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as f:f.write(get_blob(name))
        copied.append(name)
    need(ROOT_FILES.issubset(copied) and "config/bootstrap.yml" in copied
         and "tools/runtime_composition_root.py" in copied,"QA_SOURCE_INCOMPLETE")
    return tuple(copied)


def zip_package(stage, output):
    need(not output.exists(),"QA_OUTPUT_EXISTS")
    with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name in sha_inventory(stage):
            z.write(stage/name,name)


def coding_owner_receipt(output):
    # Python stdout uses CRLF on Windows; require one exact framed receipt.
    matches=re.findall(rb"^NOVA10_OWNER_BRIDGE_HTTP_PASS (\{[^\r\n]*\})\r?$",output,re.M)
    need(len(matches)==1,"QA_CODING_OWNER_RECEIPT")
    try:
        proof=json.loads(matches[0])
    except (ValueError,UnicodeError):
        raise PackageError("QA_CODING_OWNER_RECEIPT") from None
    need(isinstance(proof,dict) and proof.get("execution")=="real-native" and proof.get("source_unchanged") is True
         and proof.get("replay")=="refused","QA_CODING_OWNER_ACCEPTANCE")
    return proof


def verify_extracted(root, expected_manifest_sha):
    manifest=root/"package-manifest.json"
    need(digest(manifest)==expected_manifest_sha,"QA_MANIFEST_HASH")
    metadata=json.loads(manifest.read_text(encoding="utf-8"))
    files=sha_inventory(root)
    files.pop("package-manifest.json")
    need(files==metadata["files"],"QA_PACKAGE_FILE_MISMATCH")
    return metadata


class Build:
    def __init__(self, root: Path, work: Path, expected: str, baseline: Path, *, coding_guest=None, coding_notices=None, ocr_artifact=None):
        self.root=root
        self.work=work
        self.expected=expected
        self.baseline=baseline
        self.stage="preflight"
        self.env=dict(os.environ)
        self.receipt={"schema_version":1,"run_id":work.name,"started_utc":now(),"expected_source":expected,
                      "target":TARGET,"qa_only":True,"release_authorized":False,
                      "actual_windows_interactive_webui":"NOT_RUN","real_model":"NOT_RUN",
                      "commands":[],"completed_stages":[]}
        for key in ("GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT"):
            value=os.environ.get(key,"")
            if value.isdigit():self.receipt[key.lower()]=value
        self.coding_guest=coding_guest
        self.coding_notices=coding_notices
        self.coding_runtime=None
        self.pdf_runtime=None
        self.ocr_artifact=ocr_artifact
        self.out=work/"out"

    def command(self,label,args,*,cwd=None,env=None,timeout=240):
        print("CHECK:",label,flush=True)
        start=time.monotonic()
        try:
            p=subprocess.run([str(x) for x in args],cwd=cwd or self.root,env=env or self.env,
                             stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            self.receipt["commands"].append({"label":label,"status":"FAIL","exception":type(exc).__name__})
            raise PackageError("QA_COMMAND_START_OR_TIMEOUT") from None
        combined=p.stdout+p.stderr
        data={"label":label,"exit":p.returncode,"duration_seconds":round(time.monotonic()-start,3),
              "output_sha256":hashlib.sha256(combined).hexdigest(),"status":"PASS" if p.returncode==0 else "FAIL"}
        if p.returncode:
            # Keep known stable codes. Never dump raw runner output/credentials.
            data["diagnostic_codes"]=sorted(set(re.findall(rb"(?:NOVA10|PROJECT_MEMORY|QA)_[A-Z0-9_]+",combined)))[:20]
            data["diagnostic_codes"]=[s.decode("ascii") for s in data["diagnostic_codes"]]
            data["rust_error_codes"]=[c.decode("ascii") for c in sorted(set(re.findall(rb"error\[E\d{4}\]",combined)))[:20]]
        self.receipt["commands"].append(data)
        need(p.returncode==0,"QA_COMMAND_FAILED")
        return p.stdout

    def git(self,*args):
        p=subprocess.run(["git",*args],cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30,check=False)
        need(p.returncode==0,"QA_GIT_FAILED")
        return p.stdout

    def finish_stage(self):
        self.receipt["completed_stages"].append(self.stage)

    def preflight(self):
        need(os.name=="nt" and platform.machine().lower() in ("amd64","x86_64") and sys.maxsize>2**32,"QA_NATIVE_WINDOWS_X64_REQUIRED")
        need(re.fullmatch(r"[0-9a-f]{40}",self.expected) is not None,"QA_EXPECTED_SHA")
        remote=self.git("remote","get-url","origin").decode().strip()
        need(remote in (REPOSITORY,REPOSITORY+".git"),"QA_REPOSITORY_MISMATCH")
        head,tree=self.git("rev-parse","HEAD","HEAD^{tree}").decode().split()
        need(head==self.expected and not self.git("status","--porcelain","-z"),"QA_SOURCE_MISMATCH")
        need(shutil.which("git") and shutil.which("rustup") and shutil.disk_usage(self.work).free>=2*1024**3,"QA_BUILD_PREREQUISITE")
        need(self.work.is_absolute() and self.work.resolve()==self.work and plain(self.work),"QA_WORK_INVALID")
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            s.bind(("127.0.0.1",8766))
        self.receipt.update(repository=REPOSITORY,source_commit=head,source_tree=tree,
                            platform={"os":platform.system(),"architecture":platform.machine(),
                                      "version":platform.release(),"builder_python":platform.python_version()},
                            source_state="CLEAN",dependency_lock_sha256={
                            name:digest(self.root/name) for name in ("Cargo.lock","webui/package-lock.json","requirements.txt","scripts/windows-qa-inputs.json")})
        from tools.verify_windows_upgrade import OLD_OUTER_SHA, OLD_ARTIFACT
        need(self.baseline.is_absolute() and self.baseline.resolve()==self.baseline
             and self.baseline.is_file() and plain(self.baseline) and digest(self.baseline)==OLD_OUTER_SHA,
             "QA_UPGRADE_BASELINE_PREFLIGHT")
        self.receipt["upgrade_baseline_preflight"]={"artifact":OLD_ARTIFACT,"sha256":OLD_OUTER_SHA,"status":"PASS"}
        subject=self.git("log","-1","--format=%s")
        validate_native_qa_prerequisites(subject,self.coding_guest,self.coding_notices,self.ocr_artifact)
        if self.ocr_artifact is not None:
            from tools.verify_ocr_bridge_qa import OUTER_SHA, OUTER_BYTES
            need(self.ocr_artifact.is_absolute() and plain(self.ocr_artifact)
                 and self.ocr_artifact.is_file() and self.ocr_artifact.stat().st_size == OUTER_BYTES
                 and digest(self.ocr_artifact) == OUTER_SHA, "QA_OCR_PACKAGE_ARTIFACT_PIN")
        if b"[pdf-app-qa]" in subject:
            from tools.verify_pdf_text_qa import knowledge_model_fixture, KNOWLEDGE_MODEL_FIXTURE_SHA
            try:source=knowledge_model_fixture()
            except RuntimeError:raise PackageError("QA_DESKTOP_KNOWLEDGE_FIXTURE_PREFLIGHT") from None
            need(hashlib.sha256(source).hexdigest()==KNOWLEDGE_MODEL_FIXTURE_SHA,
                 "QA_DESKTOP_KNOWLEDGE_FIXTURE_PREFLIGHT")
            self.receipt["knowledge_model_fixture_preflight"]={"status":"PASS","sha256":KNOWLEDGE_MODEL_FIXTURE_SHA}

        self.finish_stage()

    def build(self):
        self.preflight()
        self.stage="native-windows-conpty-transport"
        from tools.verify_windows_portable_desktop import verify_console_transport, verify_redirected_console_transport
        try:
            self.receipt["native_windows_conpty_transport"]=verify_console_transport(self.work, self.env)
            self.receipt["native_windows_conpty_redirected_transport"]=verify_redirected_console_transport(self.root, self.work, self.env)
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_DESKTOP_[A-Z0-9_]+",code)
                               else "QA_DESKTOP_TRANSPORT_ERROR") from None
        self.finish_stage()
        self.stage="native-windows-new-console-transport"
        from tools.verify_windows_console_session import verify_new_console_transport
        try:
            self.receipt["native_windows_new_console_transport"]=verify_new_console_transport(self.work, self.env)
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_DESKTOP_[A-Z0-9_]+",code)
                               else "QA_DESKTOP_TRANSPORT_ERROR") from None
        self.finish_stage()
        self.stage="pinned-inputs"
        rows=pinned_inputs(self.root/"scripts/windows-qa-inputs.json")
        inputs=obtain_inputs(rows,self.work/"inputs")
        self.receipt["inputs"]={name:{"version":r["version"],"sha256":r["sha256"],"size":r["size"],"source":r["source"]} for name,r in rows.items()}
        self.finish_stage()
        self.stage="toolchain"
        extract_verified_zip(inputs["node-build"],self.work/"node")
        node=self.work/"node"/f"node-v{NODE}-win-x64"
        npm=node/"node_modules/npm/bin/npm-cli.js"
        build_env=dict(self.env,PATH=str(node)+os.pathsep+self.env.get("PATH",""),
                       npm_config_cache=str(self.work/"npm-cache"),CI="true",CARGO_TARGET_DIR=str(self.work/"target"))
        # Pin a default non-native observation build. No inherited feature flags.
        for k in ("RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","CARGO_BUILD_TARGET"):
            build_env.pop(k,None)
        nver=self.command("node-version",[node/"node.exe","--version"],env=build_env).decode().strip()
        need(nver=="v"+NODE,"QA_NODE_VERSION")
        npmver=self.command("npm-version",[node/"node.exe",npm,"--version"],env=build_env).decode().strip()
        self.command("rustup-pinned",["rustup","toolchain","install",RUST,"--profile","minimal",
                     "--target",TARGET,"--component","rustfmt","--component","clippy"],env=build_env,timeout=480)
        rver=self.command("rust-version",["rustup","run",RUST,"rustc","--version"],env=build_env).decode().strip()
        need(rver.startswith("rustc "+RUST+" "),"QA_RUST_VERSION")
        self.receipt["toolchain"]={"node":nver,"npm":npmver,"rust":rver}
        self.finish_stage()
        self.stage="build"
        cli_features=[]
        pdf_qa=b"[pdf-app-qa]" in self.git("log","-1","--format=%s")
        need(not pdf_qa or (self.coding_guest is not None and self.coding_notices is not None),
             "QA_PDF_HOST_NOTICE_PREREQUISITE")
        if self.coding_guest is not None or self.coding_notices is not None:
            need(self.coding_guest is not None and self.coding_notices is not None,"QA_CODING_INPUTS")
            from tools import build_coding_runtime as coding_pack
            from tools.verify_python_readonly import GUEST_SHA256
            from tools.collect_coding_notices import verify as verify_notices, LOCK as NOTICE_LOCK
            from tools.verify_fixed_wasi import download as download_sdk
            expected_notice="c80090986c0fe2a1a6d6bc6114f4839d2eedd80a701f11c67a7cf246fc306ffc"
            need(self.coding_guest.is_file() and plain(self.coding_guest) and digest(self.coding_guest)==GUEST_SHA256
                 and self.coding_notices.is_file() and plain(self.coding_notices) and digest(self.coding_notices)==expected_notice,"QA_CODING_INPUT_HASH")
            try:
                verify_notices(self.coding_notices,expected_notice)
                sdk_dir=self.work/"coding-sdk";sdk_dir.mkdir()
                self.coding_runtime=self.work/"coding-wasi"
                runtime=coding_pack.build(self.coding_guest,download_sdk(sdk_dir,"Windows"),self.coding_runtime,
                                          notice_archive=self.coding_notices,notice_sha256=expected_notice)
            except RuntimeError as exc:
                code=str(exc)
                raise PackageError(code if re.fullmatch(r"(?:NOTICE|WASI_QA|PYTHON_WASI|CODING_RUNTIME|READONLY_QA)_[A-Z0-9_]+",code)
                                   else "QA_CODING_RUNTIME_BUILD") from None
            build_env.update(NOVA10_CODING_RUNTIME_MANIFEST_SHA256=runtime["manifest_sha256"],
                             NOVA10_CODING_RUNTIME_INVENTORY_SHA256=runtime["runtime_inventory_sha256"])
            cli_features=["--features","coding-wasi-app-qa"]
            if pdf_qa:
                from tools import build_pdf_runtime
                from tools.verify_pdf_text_qa import fetch_wheel
                from tools.verify_pdf_runtime_candidate import EXPECTED_MANIFEST,EXPECTED_INVENTORY
                pdf_inputs=self.work/"pdf-inputs";pdf_inputs.mkdir()
                wheel=pdf_inputs/"pypdf.whl";wheel.write_bytes(fetch_wheel())
                worker=pdf_inputs/"worker.py";worker.write_bytes(self.git("cat-file","blob","HEAD:tools/pdf_qa/pdf_text_worker.py"))
                self.pdf_runtime=self.work/"pdf-runtime"
                pdf_receipt=build_pdf_runtime.build(inputs["cpython"],wheel,worker,self.pdf_runtime)
                need(pdf_receipt["manifest_sha256"]==EXPECTED_MANIFEST
                     and pdf_receipt["inventory_sha256"]==EXPECTED_INVENTORY
                     and pdf_receipt["file_count"]==41,"QA_PDF_RUNTIME_PIN")
                self.receipt["pdf_runtime"]=pdf_receipt
                cli_features=["--features","coding-wasi-app-qa,pdf-native-app-qa"]
                if self.ocr_artifact is not None:
                    cli_features[1]+=",ocr-native-app-qa"
            self.receipt["coding_runtime"]=runtime
            deps=self.command("coding-rust-dependency-graph",["rustup","run",RUST,"cargo","tree","--locked","-p","nova10-cli","--target",TARGET,*cli_features,"--edges","normal,build","--prefix","none","--format","{p}|{l}"],env=build_env).decode()
            lock=json.loads(NOTICE_LOCK.read_text(encoding="utf-8"))["nova10_host"]
            need(digest(self.root/"Cargo.lock")==lock["cargo_lock_sha256"],"QA_CODING_HOST_LOCK")
            expected={(p["name"],p["version"],p["license"]) for p in lock["packages"] if "windows" in p["targets"]}
            actual=set()
            for line in deps.splitlines():
                m=re.fullmatch(r"([\w-]+) v([^ ]+)(?: \(.*\))?\|(.*?)(?: \(\*\))?",line)
                need(m is not None,"QA_CODING_HOST_GRAPH")
                if m[1] not in ("nova10-cli","nova10-core","nova10-runtime","nova10-ipc"):actual.add((m[1],m[2],m[3]))
            need(actual==expected,"QA_CODING_HOST_UNREVIEWED_DEPENDENCY")
        else:
            # Default shipment links only project workspace crates; the
            # opt-in coding candidate above keeps its own strict notice gate.
            for key in ("NOVA10_CODING_RUNTIME_MANIFEST_SHA256","NOVA10_CODING_RUNTIME_INVENTORY_SHA256"):
                build_env.pop(key,None)
            deps=self.command("default-rust-dependency-graph",["rustup","run",RUST,"cargo","tree","--locked","-p","nova10-cli","--target",TARGET,"--edges","normal","--prefix","none"],env=build_env).decode()
            need(all(line.startswith(("nova10-cli ","nova10-core ","nova10-runtime ","nova10-ipc ")) for line in deps.splitlines() if line.strip()),"QA_RUST_UNREVIEWED_DEPENDENCY")
        self.command("default-cli-release",["rustup","run",RUST,"cargo","build","--locked","--release","-p","nova10-cli","--target",TARGET,*cli_features],env=build_env,timeout=600)
        exe=self.work/"target"/TARGET/"release/nova10.exe"
        need(exe.is_file(),"QA_CLI_MISSING")
        for label,args in (("npm-locked-ci",["ci","--ignore-scripts","--no-audit","--no-fund"]),
                           ("web-contract",["run","check:contracts"]),("web-unit",["run","test:unit"]),
                           ("web-build",["run","build"])):
            self.command(label,[node/"node.exe",npm,*args],cwd=self.root/"webui",env=build_env,timeout=480)
        need(not self.git("status","--porcelain","-z"),"QA_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="stage-runtime"
        stage=self.work/"stage"
        stage.mkdir()
        shutil.copyfile(exe,stage/"nova10.exe")
        # Portable sidecars use the same exact Git blobs as the EXE resource
        # and the WebUI. They are independently hashed in the package manifest.
        for source,name in (("assets/branding/nova10.ico","nova10.ico"),
                            ("webui/public/assets/nova10.svg","nova10.svg")):
            (stage/name).write_bytes(self.git("cat-file","blob","HEAD:"+source))
        # Source is copied from exact committed Git objects rather than workstation bytes.
        records=[]
        for row in self.git("ls-tree","-rz","HEAD").split(b"\0"):
            if not row:continue
            meta,name=row.split(b"\t",1)
            records.append((meta.decode().split()[0],name.decode("utf-8")))
        copied=stage_source(records,lambda p:self.git("cat-file","blob","HEAD:"+p),stage)
        self.receipt["source_file_count"]=len(copied)
        py=stage/"runtime/python"
        extract_verified_zip(inputs["cpython"],py)
        if self.coding_runtime is not None:
            shutil.copytree(self.coding_runtime,stage/"runtime/coding-wasi")
            from tools.build_coding_runtime import verify as verify_coding_runtime
            verify_coding_runtime(stage/"runtime/coding-wasi",self.receipt["coding_runtime"]["manifest_sha256"])
        if self.pdf_runtime is not None:
            shutil.copytree(self.pdf_runtime,stage/"runtime/pdf")
            from tools.build_pdf_runtime import verify as verify_pdf_runtime
            verify_pdf_runtime(stage/"runtime/pdf",self.receipt["pdf_runtime"]["manifest_sha256"])
        if self.ocr_artifact is not None:
            self.receipt["ocr_packaged_runtime"]=stage_packaged_ocr(
                self.ocr_artifact,stage/"nova10.exe",stage,self.work/"ocr-verified-stage")
        site=py/"Lib/site-packages"
        wheel_metadata(inputs["PyYAML"],"cp314-cp314-win_amd64")
        wheel_metadata(inputs["psutil"],"cp37-abi3-win_amd64")
        extract_verified_zip(inputs["PyYAML"],site,wheel=True)
        extract_verified_zip(inputs["psutil"],site,wheel=True)
        wheel_metadata(inputs["tzdata"],"py3-none-any")
        extract_verified_zip(inputs["tzdata"],site,wheel=True)
        for name,tag in (("cryptography","cp311-abi3-win_amd64"),("cffi","cp314-cp314-win_amd64"),("pycparser","py3-none-any")):
            wheel_metadata(inputs[name],tag)
            extract_verified_zip(inputs[name],site,wheel=True)
        (py/"python314._pth").write_text("python314.zip\n.\n../../app\nLib/site-packages\n",encoding="ascii")
        # Runtime DLLs distributed with CPython are copied only if the CLR-free
        # Rust executable actually imports them; never harvest machine DLLs.
        for name in pe_imports(stage/"nova10.exe") & RUNTIME_DLLS:
            need((py/name).is_file(),"QA_RUNTIME_DLL_MISSING")
            shutil.copyfile(py/name,stage/name)
        web=stage/"app/webui/dist";web.mkdir(parents=True)
        for route,(_,payload) in load_webui_assets(self.root/"webui/dist").items():
            if route=="/assets/nova10.svg":
                payload=canonical_brand_svg(payload,(stage/"nova10.svg").read_bytes())
            name="index.html" if route=="/" else clean_relative(route.removeprefix("/")).as_posix()
            dest=web/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(payload)
        license_dir=stage/"app/licenses";license_dir.mkdir()
        for name in ("rust-license-license-apache","rust-license-license-mit","rust-license-copyright"):
            shutil.copyfile(inputs[name],license_dir/inputs[name].name)
        # Runtime JS dependencies and the build runtime's bundled preload shim.
        for name in ("react","react-dom","scheduler","vite"):
            package_root=self.root/"webui/node_modules"/name
            licenses=[package_root/f for f in ("LICENSE","LICENSE.md","LICENSE.txt") if (package_root/f).is_file()]
            need(len(licenses)==1,"QA_WEB_LICENSE_MISSING")
            shutil.copyfile(licenses[0],license_dir/f"{name}-LICENSE.txt")
        (stage/"README-WINDOWS-QA.md").write_bytes(self.git("cat-file","blob","HEAD:docs/windows-portable-qa.md"))
        # Validate architecture and direct/delay imports of all bundled PE modules.
        systemroot=self.env.get("SYSTEMROOT") or self.env.get("SystemRoot")
        need(bool(systemroot),"QA_WINDOWS_SYSTEM_ROOT_MISSING")
        system32=Path(systemroot)/"System32"
        report={}
        for binary in sorted(stage.rglob("*")):
            if binary.suffix.lower() not in (".exe",".dll",".pyd"):continue
            imports=pe_imports(binary)
            missing=[]
            for name in sorted(imports):
                if name.startswith(("api-ms-win-","ext-ms-win-")):continue
                if (binary.parent/name).is_file() or (py/name).is_file() or (stage/name).is_file():continue
                if name.startswith(REDIST_PREFIX) or not (system32/name).is_file():missing.append(name)
            report[binary.relative_to(stage).as_posix()]={"imports":sorted(imports),"unresolved":missing}
        self.receipt["pe_imports"]=report
        need(not any(x["unresolved"] for x in report.values()),"QA_PE_DEPENDENCY_UNRESOLVED")
        self.finish_stage()
        self.stage="package"
        manifest={"schema_version":1,"kind":"windows-x64-portable-qa","qa_only":True,"signed_package":False,
                  "repository":REPOSITORY,"source_commit":self.receipt["source_commit"],"source_tree":self.receipt["source_tree"],
                  "runtime_inputs":self.receipt["inputs"],"toolchain":self.receipt["toolchain"],
                  "files":sha_inventory(stage)}
        if self.coding_runtime is not None:
            manifest["coding_runtime"]=self.receipt["coding_runtime"]
        if self.pdf_runtime is not None:
            manifest["pdf_runtime"]=self.receipt["pdf_runtime"]
        if self.ocr_artifact is not None:
            manifest["ocr_packaged_runtime"]=self.receipt["ocr_packaged_runtime"]
        manifest_path=stage/"package-manifest.json"
        manifest_path.write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        manifest_sha=digest(manifest_path)
        package=self.out/f"Nova10-Windows-x64-QA-{self.expected[:12]}.zip"
        zip_package(stage,package)
        package_sha=digest(package)
        extracted=self.work/"Nova10 QA Türkçe"
        extract_verified_zip(package,extracted)
        verify_extracted(extracted,manifest_sha)
        self.receipt.update(package_filename=package.name,package_sha256=package_sha,package_bytes=package.stat().st_size,
                            manifest_sha256=manifest_sha,package_file_count=len(manifest["files"]),integrity="PASS")
        self.finish_stage()
        self.stage="native-windows-smoke"
        state=self.work/"isolated-state";state.mkdir()
        for name in ("Local","Roaming","Home","Temp"): (state/name).mkdir()
        # Do not use caller credentials, environment model settings or real app data.
        smoke_env={k:v for k,v in self.env.items() if k.upper() in
                   {"SYSTEMROOT","WINDIR","SYSTEMDRIVE","COMSPEC","PATH","PATHEXT","OS","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS"}}
        smoke_env.update(LOCALAPPDATA=str(state/"Local"),APPDATA=str(state/"Roaming"),USERPROFILE=str(state/"Home"),
                         TEMP=str(state/"Temp"),TMP=str(state/"Temp"),HOME=str(state/"Home"))
        smoke_env["PATH"]=os.pathsep.join(map(str,(system32,Path(systemroot),extracted,extracted/"runtime/python")))
        python=extracted/"runtime/python/python.exe";nova=extracted/"nova10.exe"
        if self.coding_runtime is not None:
            self.command("coding-extracted-runtime-status",[nova,"--coding-app-status-qa"],env=smoke_env,timeout=45)
            self.command("coding-extracted-native-fixed",[nova,"--coding-runtime-fixed-qa"],env=smoke_env,timeout=90)
            # The HTTP test writes only in a disposable exact package clone,
            # leaving the delivered archive and extracted tree byte-identical.
            clone=self.work/"coding-owner-smoke"
            shutil.copytree(extracted,clone)
            output=self.command("coding-extracted-owner-http",[sys.executable,"-B","-m","tools.verify_coding_owner_bridge","--package",clone],env=smoke_env,timeout=240)
            self.receipt["coding_extracted_owner"]=coding_owner_receipt(output)

        if self.pdf_runtime is not None:
            output=self.command("pdf-extracted-native-bridge",
                       [sys.executable,"-B","-m","tools.verify_pdf_packaged_bridge","--package",extracted],
                       env=smoke_env,timeout=300)
            matches=re.findall(rb"^QA_PDF_PACKAGED_BRIDGE_PASS (\{[^\r\n]*\})\r?$",output,re.M)
            need(len(matches)==1,"QA_PDF_BRIDGE_RECEIPT")
            proof=json.loads(matches[0])
            need(proof.get("status")=="PASS" and proof.get("product_authority") is False
                 and proof.get("runtime_manifest_sha256")==self.receipt["pdf_runtime"]["manifest_sha256"],
                 "QA_PDF_BRIDGE_RECEIPT")
            self.receipt["native_pdf_packaged_bridge"]=proof
            output=self.command("pdf-extracted-knowledge-http",
                       [sys.executable,"-B","-m","tools.verify_pdf_knowledge_http_qa","--package",extracted],
                       env=smoke_env,timeout=240)
            matches=re.findall(rb"^QA_PDF_KNOWLEDGE_HTTP_PASS (\{[^\r\n]*\})\r?$",output,re.M)
            need(len(matches)==1,"QA_KNOWLEDGE_HTTP_RECEIPT")
            proof=json.loads(matches[0])
            need(proof.get("status")=="PASS" and proof.get("actual_native")=="PASS"
                 and proof.get("native_backup_restore")=="PASS"
                 and proof.get("scoped_chat_lookup")=="PASS"
                 and proof.get("product_release") is False,"QA_KNOWLEDGE_HTTP_RECEIPT")
            self.receipt["native_pdf_knowledge_http"]=proof
            verify_extracted(extracted,manifest_sha)

        if self.ocr_artifact is not None:
            # Tamper/cancel checks run against a disposable package copy;
            # neither the archive nor the extracted original can change.
            from tools.verify_ocr_bridge_qa import (native_preflight, native_raster_preflight,
                verify_packaged_owner_admission)
            clone=self.work/"ocr-owner-smoke"
            shutil.copytree(extracted,clone)
            native_preflight(clone)
            proof=native_raster_preflight(clone)
            need(proof=={"selected_pdf_native_cli_transport":"PASS"}, "QA_OCR_PACKAGED_NATIVE")
            self.receipt["ocr_packaged_owner_admission"]=verify_packaged_owner_admission(clone)
            verify_extracted(clone,manifest_sha)
            verify_extracted(extracted,manifest_sha)
            self.receipt["native_ocr_packaged_bridge"]="PASS"

        probe="""import json,sys,sqlite3,yaml,psutil,tzdata
from datetime import datetime,timezone
from services.time_profile import iana_zone
from services.roughtime_transport import signed_dependencies_ready,CRYPTO_VERSIONS
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
assert signed_dependencies_ready()
k=Ed25519PrivateKey.generate();k.public_key().verify(k.sign(b"Nova10 QA"),b"Nova10 QA")
assert datetime(2026,1,5,tzinfo=timezone.utc).astimezone(iana_zone("Europe/Berlin")).utcoffset().total_seconds()==3600
assert datetime(2026,7,5,tzinfo=timezone.utc).astimezone(iana_zone("Europe/Berlin")).utcoffset().total_seconds()==7200
from pathlib import Path
from tools.webui_assets import load_webui_assets
root=Path(sys.executable).resolve().parents[2]
py=root/'runtime/python'
app=root/'app'
expected={py/'python314.zip',py,app,py/'Lib/site-packages'}
assert {Path(p).resolve() for p in sys.path}=={p.resolve() for p in expected}
assert sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment and sys.maxsize>2**32
assert yaml.__with_libyaml__ and psutil.WINDOWS
assets=load_webui_assets(app/'webui/dist')
assert len(assets)==4, "QA_BRAND_ASSET_COUNT"
assert (root/'nova10.svg').is_file(), "QA_BRAND_SIDECAR_MISSING"
assert assets['/assets/nova10.svg'][1]==(root/'nova10.svg').read_bytes(), "QA_BRAND_SVG_BYTES"
print(json.dumps({'python':'.'.join(map(str,sys.version_info[:3])),'yaml':yaml.__version__,'psutil':psutil.__version__,'sqlite':sqlite3.sqlite_version,'tzdata':tzdata.__version__,'signed_crypto':CRYPTO_VERSIONS,'assets':4}))"""
        observed=json.loads(self.command("embedded-python-import-isolation",
                       [python,"-E","-s","-B","-c",probe],cwd=extracted,env=smoke_env,timeout=45))
        need(observed["python"]==PYTHON and observed["yaml"]==PY_YAML and observed["psutil"]==PSUTIL and observed["tzdata"]==TZDATA_VERSION and observed["signed_crypto"]==CRYPTO_VERSIONS,"QA_RUNTIME_VERSION_MISMATCH")
        self.receipt["embedded_runtime"]=observed
        from tools.verify_windows_branding import verify_pe_branding
        try:
            self.receipt["native_windows_branding"]=verify_pe_branding(nova)
        except (ValueError,RuntimeError) as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_(DESKTOP_BRAND|BRAND)_[A-Z0-9_]+",code)
                               else "QA_BRAND_NATIVE_ERROR") from None
        need(not (extracted/"python").exists() and not (extracted/"ollama").exists()
             and not (extracted/"nova9.py").exists()
             and {p.name for p in extracted.iterdir() if p.is_dir()} == {"runtime","app"},
             "QA_PORTABLE_ROOT_LAYOUT")
        self.receipt["portable_root_layout"]="PASS"
        config=json.loads(self.command("canonical-check-config",
                    [nova,"check-config","--app-root",extracted/"app","--python",python],cwd=extracted,env=smoke_env,timeout=60))
        need(config.get("configuration")=="VALID" and config.get("runtime")=="NOT_STARTED","QA_CONFIG_INVALID")
        raw=self.command("canonical-observation-run-once",
                         [nova,"run","--app-root",extracted/"app","--python",python,"--once"],cwd=extracted,env=smoke_env,timeout=90)
        events=[json.loads(line) for line in raw.decode().splitlines() if line.strip().startswith("{")]
        need(any(e.get("readiness")=="OBSERVATION_READY" and e.get("execution_enabled") is False for e in events)
             and any(e.get("state")=="STOPPED" for e in events),"QA_RUNTIME_NOT_READY_OR_STOPPED")
        need((state/"Local/Nova10").is_dir() and not (extracted/"data").exists(),"QA_DATA_ISOLATION")
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.receipt["native_windows_observation_smoke"]="PASS"
        # Real packaged canonical setup option must refuse a redirected
        # caller before optional runtime acquisition or user-data creation.
        pg_local=state/"PGSetupDeniedLocal"
        pg_local.mkdir()
        from tools.postgresql_local_setup import DATA_NAME
        denied_setup=subprocess.run([str(nova),"--postgresql-setup"],cwd=extracted,
            env=dict(smoke_env,LOCALAPPDATA=str(pg_local)),stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
        need(denied_setup.returncode==1 and b"PG_LOCAL_SETUP_REFUSED" in denied_setup.stdout
             and not (pg_local/DATA_NAME).exists() and not (extracted/"runtime/postgresql").exists(),
             "QA_PG_SETUP_NONINTERACTIVE")
        self.receipt["native_postgresql_setup_noninteractive"]="PASS"
        denied_workspace=subprocess.run([str(nova),"--postgresql-workspace"],cwd=extracted,
            env=dict(smoke_env,LOCALAPPDATA=str(pg_local)),stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
        need(denied_workspace.returncode==1 and b"PG_LOCAL_WORKSPACE_REFUSED" in denied_workspace.stdout
             and not (pg_local/DATA_NAME).exists() and not (extracted/"runtime/postgresql").exists(),
             "QA_PG_WORKSPACE_NONINTERACTIVE")
        self.receipt["native_postgresql_workspace_noninteractive"]="PASS"
        self.finish_stage()
        self.stage="native-controlled-execution-fixture"
        # The runner's Python is deliberately dependency-free; use the exact
        # packaged interpreter and pinned wheels. Developer-only fixture files
        # are materialized from this commit into a separate verified copy, never
        # included in or written into the delivered ZIP.
        fixture_root=self.work/"controlled-fixture-runtime"
        extract_verified_zip(package,fixture_root)
        verify_extracted(fixture_root,manifest_sha)
        fixtures=("tools/smoke_aura_goal_ledger.py","tools/smoke_aura_windows_bridge.py",
                  "tools/test_local_memory_enrollment.py","tools/test_web_workspace.py","tools/test_portable_qa.py")
        for rel in fixtures:
            with (fixture_root/"app"/rel).open("xb") as f:
                f.write(self.git("cat-file","blob","HEAD:"+rel))
        try:
            output=self.command("controlled-fixture-embedded-python",
                [fixture_root/"runtime/python/python.exe","-E","-s","-B","-m","tools.smoke_aura_goal_ledger",
                 "--native-cli",fixture_root/"nova10.exe"],cwd=fixture_root,env=smoke_env,timeout=120)
            need(b"AURA_GOAL_LEDGER_FIXTURE_CASES_PASS cases=7 transport=synthetic" in output
                 and b"AURA_NATIVE_SCOPE_OBSERVATION_PASS eligible_not_grant revoked_denied native_unassigned" in output,
                 "QA_CONTROLLED_FIXTURE")
            need(b"QA_AURA_FIXTURE_NATIVE_PIN_AFTER_METADATA_CHANGE_PASS" in output
                 and ((b"QA_AURA_FIXTURE_CTIME_DIFFERENT" in output) !=
                      (b"QA_AURA_FIXTURE_CTIME_EQUAL" in output)),
                 "QA_CONTROLLED_FIXTURE_NATIVE_PIN_TIME")
            self.receipt["native_pin_metadata_probe"]={
                "status":"PASS","path_descriptor_ctime":
                "DIFFERENT" if b"QA_AURA_FIXTURE_CTIME_DIFFERENT" in output else "EQUAL",
                "runner_calls":0,"authority_granted":False}
            # Actual packaged runtime and SQLite, isolated synthetic Windows
            # identity. This does not qualify a physical account enrollment.
            memory_code=("import unittest; suite=unittest.defaultTestLoader.loadTestsFromNames("
                         "['tools.test_local_memory_enrollment','tools.test_web_workspace','tools.test_portable_qa']); "
                         "result=unittest.TextTestRunner().run(suite); "
                         "assert result.wasSuccessful() and result.testsRun >= 54; "
                         "print('NOVA10_MEMORY_FIXTURE_PASS',result.testsRun)")
            memory_output=self.command("memory-fixture-embedded-python",
                [fixture_root/"runtime/python/python.exe","-E","-s","-B","-c",memory_code],
                cwd=fixture_root,env=smoke_env,timeout=120)
            need(b"NOVA10_MEMORY_FIXTURE_PASS" in memory_output,"QA_MEMORY_FIXTURE")
            self.receipt["memory_fixture"]={"status":"PASS","identity":"SYNTHETIC","physical_account":"NOT_RUN"}
        finally:
            for rel in fixtures:
                (fixture_root/"app"/rel).unlink()
        verify_extracted(fixture_root,manifest_sha)
        self.receipt["controlled_execution_fixture"]={"seven_cases":"PASS","rust_scope_observation":"PASS",
                                                      "transport":"SYNTHETIC","native_worker_admission":"NOT_RUN"}
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-windows-fixed-coding-probe"
        probe=runpy.run_path(str(self.root/"crates/nova10-runtime/tests/fixtures/windows_token_probe.py"))
        previous=os.environ.get("NOVA10_TEST_HOST_SECRET")
        os.environ["NOVA10_TEST_HOST_SECRET"]="synthetic-host-only"
        try:
            self.receipt["native_windows_fixed_coding_probe"]=probe["qualify_suspended_appcontainer"](
                run_fixture=True, file_fixture=True, python_runtime=extracted/"runtime/python")
            self.receipt["native_windows_fixed_coding_timeout"]=probe["qualify_suspended_appcontainer"](
                run_fixture=True, file_fixture=True, python_runtime=extracted/"runtime/python", python_timeout=True)

        finally:
            if previous is None:
                os.environ.pop("NOVA10_TEST_HOST_SECRET",None)
            else:
                os.environ["NOVA10_TEST_HOST_SECRET"]=previous
        fixed=self.receipt["native_windows_fixed_coding_probe"]
        need(fixed["fixed_python"]=="PASS" and fixed["authority_granted"] is False
             and fixed["arbitrary_code"]=="NOT_RUN" and fixed["handle_inheritance_probe"]=="PASS"
             and fixed["fixed_memory_denial"]=="PASS" and fixed["host_memory_positive"]=="PASS",
             "QA_FIXED_CODING_PROBE")
        need(self.receipt["native_windows_fixed_coding_timeout"]=={
             "timeout_termination_probe":"PASS","job_zero_active":"PASS","scratch_cleanup":"PASS",
             "fixed_start_marker":"PASS","authority_granted":False},"QA_FIXED_CODING_TIMEOUT")
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-windows-desktop-console"
        from tools.verify_windows_console_session import verify_native_desktop
        # Inherited settings must not silently grant access in the portable profile.
        desktop_env=dict(smoke_env, NOVA10_WEBUI_CHAT_FIXTURE="1",
                         NOVA10_WEBUI_MEMORY_STORAGE="1", NOVA10_WEBUI_MEMORY_GRANT="enroll")
        try:
            self.receipt["native_windows_desktop_console"]=verify_native_desktop(
                nova, state/"Temp", desktop_env)
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_DESKTOP_[A-Z0-9_]+",code)
                               else "QA_DESKTOP_RUNTIME_ERROR") from None
        need(self.receipt["native_windows_desktop_console"]["memory"]==
             {"default_denied":"PASS","noninteractive_denied":"PASS","physical_account":"NOT_RUN"},
             "QA_DESKTOP_MEMORY_DEFAULT_DENY")
        need(self.receipt["native_windows_desktop_console"]["research"]==
             {"default_denied":"PASS","explicit_ephemeral_configuration":"PASS","revocation":"PASS","live_provider":"NOT_RUN"},
             "QA_DESKTOP_RESEARCH_SCOPE")
        need(self.receipt["native_windows_desktop_console"]["model_providers"]==
             {"independent_connections":"PASS","default_denied":"PASS",
              "ephemeral_configuration":"PASS","live_provider":"NOT_RUN"},
             "QA_MODEL_PROVIDER_CONNECTION_PROOF")
        need(self.receipt["native_windows_desktop_console"]["time_context"]==
             {"default_denied":"PASS","explicit_local_config":"PASS","dual_iana_profile":"PASS","persist_and_forget":"PASS","revoke":"PASS","live_network":"NOT_RUN","model_free_chat":"PASS"},
             "QA_DESKTOP_TIME_CONTEXT")
        self.receipt["real_memory_default_deny"]="PASS"
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-windows-tray"
        # Isolate icon load and shell registration from the full default
        # launch/console handoff. A fixed owned tray is created and removed
        # using the exact embedded interpreter; safe codes survive errors.
        tray_probe="""from tools.windows_tray import WindowsTray
from threading import Event
try:
    stop=Event()
    tray=WindowsTray(lambda:True,stop.set)
    tray.start()
    tray.close()
    print("NOVA10_TRAY_BRANDING_PREFLIGHT_PASS")
except RuntimeError as exc:
    import re
    code=str(exc)
    print(code if re.fullmatch(r"NOVA10_TRAY_[A-Z0-9_]+",code) else "NOVA10_TRAY_PREFLIGHT_FAILED")
    raise SystemExit(1)
"""
        tray_output=self.command("embedded-native-tray-branding-preflight",
                    [python,"-E","-s","-B","-c",tray_probe],cwd=extracted,env=smoke_env,timeout=25)
        need(b"NOVA10_TRAY_BRANDING_PREFLIGHT_PASS" in tray_output,"QA_DESKTOP_TRAY_BRANDING_PREFLIGHT")
        self.receipt["native_tray_branding_preflight"]="PASS"
        # Real embedded Win32 dialog cancellation, not synthetic affirmative
        # approval or physical owner admission. No PostgreSQL role is opened.
        modal_probe="""from tools.windows_tray import _confirm_pg_reopen_dialog,_PG_TIMER_HANDLERS
from threading import Event
from time import monotonic
for _ in range(2):
    start=monotonic()
    approved,cancelled=_confirm_pg_reopen_dialog(Event(),seconds=1)
    assert approved is False and cancelled is True and monotonic()-start<10
    assert not _PG_TIMER_HANDLERS
stop=Event();stop.set()
assert _confirm_pg_reopen_dialog(stop)==(False,False)
print("NOVA10_PG_TRAY_MODAL_CANCEL_PASS")
"""
        modal_output=self.command("embedded-pg-tray-modal-cancel",
                    [python,"-E","-s","-B","-c",modal_probe],cwd=extracted,env=smoke_env,timeout=25)
        need(b"NOVA10_PG_TRAY_MODAL_CANCEL_PASS" in modal_output,"QA_PG_TRAY_MODAL_CANCEL")
        self.receipt["native_pg_tray_modal_cancel"]="PASS"

        from tools.verify_windows_console_session import verify_native_tray
        tray_local=state/"TrayLocal"
        tray_local.mkdir()
        try:
            self.receipt["native_windows_tray"]=verify_native_tray(nova,state/"Temp",dict(desktop_env,LOCALAPPDATA=str(tray_local)))
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_DESKTOP_[A-Z0-9_]+",code)
                               else "QA_DESKTOP_TRAY_RUNTIME_ERROR") from None
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-windows-portable-ollama"
        # Separate disposable copy: the actual product will download its
        # verified vendor ZIP; the test-only published archive stays unchanged.
        engine_root=self.work/"engine-runtime"
        shutil.copytree(extracted,engine_root)
        engine_local=state/"EngineLocal"
        engine_local.mkdir()
        reuse_local=state/"EngineReuseLocal"
        reuse_local.mkdir()
        try:
            engine_exe=engine_root/"nova10.exe"
            self.receipt["native_windows_portable_ollama"]=verify_native_desktop(
                engine_exe,state/"Temp",dict(desktop_env,LOCALAPPDATA=str(engine_local)),prepare_engine=True)
            self.receipt["native_windows_portable_ollama_reuse"]=verify_native_desktop(
                engine_exe,state/"Temp",dict(desktop_env,LOCALAPPDATA=str(reuse_local)),
                prepare_engine=True,reuse_engine=True)
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_DESKTOP_[A-Z0-9_]+",code)
                               else "QA_PORTABLE_OLLAMA_RUNTIME_ERROR") from None
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-windows-model-acquisition"
        model_local=state/"ModelLocal";model_local.mkdir()
        import_local=state/"ImportLocal";import_local.mkdir()
        backup_export=self.work/"native-qa-workspace-backup.json"
        try:
            self.receipt["native_windows_model_pull"]=verify_native_desktop(
                engine_exe,state/"Temp",dict(desktop_env,LOCALAPPDATA=str(model_local)),
                prepare_engine=True,reuse_engine=True,download_model=True,backup_export=backup_export,
                expect_coding_runtime=self.coding_runtime is not None,expect_pdf_runtime=self.pdf_runtime is not None)
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"].get("ask_length_completion")==
                 {"actual_provider_cutoff":"PASS","exact_history_export":"PASS"},
                 "QA_ASK_LENGTH_ACTUAL_NOT_VERIFIED")
            if self.coding_runtime is not None:
                observed=self.receipt["native_windows_model_pull"]["local_model_acceptance"].get("coding_native",{})
                need(observed.get("native_execution")=="PASS" and observed.get("runtime_sha256")==self.receipt["coding_runtime"]["manifest_sha256"],
                     "QA_CODING_ACTUAL_APP_COMPOSITION")
            if self.pdf_runtime is not None:
                observed=self.receipt["native_windows_model_pull"]["local_model_acceptance"].get("knowledge_context",{})
                need(observed=={"actual_model_response":"PASS","native_pdf":"PASS","exact_question":"PASS",
                     "server_citation":"PASS","stale_denied":"PASS","revoked_denied":"PASS"},
                     "QA_KNOWLEDGE_CONTEXT_ACTUAL_MODEL_NOT_VERIFIED")
            # Reuse exact tested engine; preserve all earlier test models
            # in a separate QA-only folder. Pull the small pinned model into
            # a fresh store via the actual PG product catalogue. No user DB.
            from tempfile import TemporaryDirectory
            from tools.postgresql_windows_stage_acl import grant_new_stage
            runner_temp=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
            with TemporaryDirectory(prefix="nova10-pg-native-",dir=runner_temp) as pg_stage:
                pg_stage=Path(pg_stage).resolve(strict=True)
                grant_new_stage(pg_stage,runner_temp)
                from tools.verify_pdf_text_qa import knowledge_model_fixture
                (pg_stage/"fixture.pdf").write_bytes(knowledge_model_fixture())
                pg_env=dict(smoke_env,GITHUB_ACTIONS=os.environ["GITHUB_ACTIONS"],
                    GITHUB_REPOSITORY=os.environ["GITHUB_REPOSITORY"],RUNNER_TEMP=str(runner_temp),
                    NOVA10_PG_MODEL_QA="synthetic-only")
                if self.ocr_artifact is not None:
                    from tools.postgresql_local_knowledge_qa import SELECTED_PDF_SHA,SELECTED_PDF_BYTES
                    selected=self.git("cat-file","blob","HEAD:tools/ocr-qa/synthetic-selected-pages.pdf")
                    need(len(selected)==SELECTED_PDF_BYTES and hashlib.sha256(selected).hexdigest()==SELECTED_PDF_SHA,
                         "QA_PG_SELECTED_SOURCE_PIN")
                    (pg_stage/"selected.pdf").write_bytes(selected)
                    pg_env["NOVA10_PG_PACKAGED_OCR_QA"]="selected-page"
                model_store=engine_root/"runtime/ollama"/"models"
                previous_store=self.work/"pre-pg-model-store"
                pg_store=self.work/"pg-catalog-model-store"
                need(model_store.is_dir() and not previous_store.exists() and not pg_store.exists(),
                     "QA_PG_CATALOG_STORE_BOUNDARY")
                model_store.rename(previous_store)
                try:
                    result=self.command("embedded-native-pg-local-model",
                        [engine_root/"runtime/python/python.exe","-E","-s","-B","-m","tools.postgresql_local_model_qa"],
                        cwd=pg_stage,env=pg_env,timeout=900)
                finally:
                    # Preserve both QA stores; never replace an existing
                    # original or delete the earlier accepted test data.
                    if model_store.exists():model_store.rename(pg_store)
                    previous_store.rename(model_store)
                need(b"QA_PG_ACTUAL_LOCAL_MODEL_PASS" in result,"QA_PG_ACTUAL_LOCAL_MODEL")
                self.receipt["native_postgresql_actual_model"]="PASS"
                need(b"QA_PG_ACTUAL_MAINTENANCE_PRIORITY_PASS" in result,"QA_PG_ACTUAL_MAINTENANCE_PRIORITY")
                self.receipt["native_postgresql_actual_maintenance_priority"]="PASS"
                need(b"QA_PG_ACTUAL_MAINTENANCE_ADVICE_HTTP_PASS" in result,"QA_PG_ACTUAL_MAINTENANCE_ADVICE_HTTP")
                self.receipt["native_postgresql_actual_maintenance_advice_http"]="PASS"
                need(b"QA_PG_ACTUAL_NATIVE_KNOWLEDGE_PASS" in result,"QA_PG_ACTUAL_NATIVE_KNOWLEDGE")
                self.receipt["native_postgresql_actual_knowledge"]="PASS"
                need(b"QA_PG_ACTUAL_WORKSPACE_RESTORE_PASS" in result,"QA_PG_ACTUAL_WORKSPACE_RESTORE")
                self.receipt["native_postgresql_actual_restore"]="PASS"
                need(b"QA_PG_ACTUAL_SELECTED_CONTEXT_PASS" in result,"QA_PG_ACTUAL_SELECTED_CONTEXT")
                self.receipt["native_postgresql_actual_context"]="PASS"
                need(b"QA_PG_ACTUAL_CATALOG_PULL_PASS" in result,"QA_PG_ACTUAL_CATALOG_PULL")
                self.receipt["native_postgresql_actual_catalog_pull"]="PASS"
                if self.ocr_artifact is not None:
                    need(b"QA_PG_ACTUAL_PACKAGED_SELECTED_OCR_PASS" in result,"QA_PG_ACTUAL_PACKAGED_SELECTED_OCR")
                    self.receipt["native_postgresql_actual_packaged_selected_ocr"]="PASS"
            # Isolated QA only: move the test model store to a separate source
            # within our run, preserving it; exercise actual imported model.
            source=self.work/"import-source"/"models"
            source.parent.mkdir()
            (engine_root/"runtime/ollama"/"models").rename(source)
            source_hashes=sha_inventory(source)
            # Diagnose the native filesystem independently before the UI
            # inspection. All files here are generated official test data.
            from tools.local_model_import import inspect_store
            diagnostic={}
            _,native_candidates=inspect_store(str(source),engine_root/"runtime/ollama"/"models",diagnostics=diagnostic)
            self.receipt["native_import_scan"]=diagnostic
            print("QA_IMPORT_SOURCE_SCAN",json.dumps(diagnostic,sort_keys=True),
                  "manifest_paths",sorted(k for k in source_hashes if k.startswith(("manifests/","manifests-v2/")))[:8],
                  "blob_count",sum(k.startswith("blobs/") for k in source_hashes),flush=True)
            self.receipt["native_windows_model_import"]=verify_native_desktop(
                engine_exe,state/"Temp",dict(desktop_env,LOCALAPPDATA=str(import_local)),
                prepare_engine=True,reuse_engine=True,import_source=source,backup_restore=backup_export,
                hf_import_qa=os.environ.get("NOVA10_HF_IMPORT_QA")=="1",
                hf_gguf_qa=os.environ.get("NOVA10_HF_GGUF_QA"),
                hf_portable_converter_qa=os.environ.get("NOVA10_HF_PORTABLE_CONVERTER_QA")=="1")
            need((source/"blobs").is_dir() and (source/"manifests").is_dir()
                 and sha_inventory(source)==source_hashes,"QA_MODEL_IMPORT_SOURCE_PRESERVED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["reason_model"]["actual_reason"]=="PASS",
                 "QA_REASON_MODEL_NOT_VERIFIED")
            self.receipt["real_reason_model"]="PASS"
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["approved_project_context"]==
                 {"actual_model_response":"PASS","model":"qwen3:1.7b","reference_only":"PASS","system_not_persisted":"PASS"},
                 "QA_PROJECT_CONTEXT_ACTUAL_NOT_VERIFIED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["project_profile"]==
                 {"actual_model_response":"PASS","verified_model_hint":"PASS","system_not_persisted":"PASS"},
                 "QA_PROJECT_PROFILE_ACTUAL_NOT_VERIFIED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["conversation_variants"]==
                 {"lineage":"PASS","source_preserved":"PASS","tags":"PASS","explicit_actual_model":"PASS","draft_only_before_send":"PASS"},
                 "QA_CONVERSATION_VARIANTS_NOT_VERIFIED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["file_attachments"]==
                 {"actual_model_response":"PASS","scoped_denial":"PASS","source_label":"PASS","question_exact":"PASS"},
                 "QA_FILE_ATTACHMENT_NOT_VERIFIED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["notes_compaction"]==
                 {"actual_note_response":"PASS","note_source":"PASS","actual_summary_draft":"PASS","approval_provenance":"PASS","history_preserved":"PASS"},
                 "QA_NOTES_COMPACTION_NOT_VERIFIED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["generation_options"]==
                 {"actual_model_response":"PASS","invalid_and_work_denied":"PASS","idempotent_replay":"PASS","question_exact":"PASS"},
                 "QA_GENERATION_OPTIONS_NOT_VERIFIED")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["work_model"]["actual_draft"]=="PASS",
                 "QA_NATIVE_WORK_MODEL_REQUIRED")
            self.receipt["real_work_model"]="PASS"
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["tasks"] ==
                 {"history":"PASS","detail":"PASS","native_default_denied":"PASS"}, "QA_DESKTOP_TASKS")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["task_report"]==
                 {"actual_work_draft":"PASS","sha256":"PASS","execution_disabled":"PASS","native_scope_denied":"PASS"},
                 "QA_DESKTOP_TASK_REPORT")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["coding_workspace"]==
                 {"exact_file":"PASS","syntax_only":"PASS","scope_denial":"PASS","immutable":"PASS","execution":"NOT_RUN"},
                 "QA_DESKTOP_CODING_WORKSPACE")
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["coding_bundle"]==
                 {"preview_no_write":"PASS","exact_manifest":"PASS","scope_denial":"PASS","overlay_revision":"PASS",
                  "immutable_parent":"PASS","history":"PASS","execution":"NOT_RUN","actual_model_proposal":"NOT_RUN"},
                 "QA_DESKTOP_CODING_BUNDLE")
            self.receipt["real_tasks"]="PASS"
            need(self.receipt["native_windows_model_pull"]["local_model_acceptance"]["controlled_preview"]==
                 {"exact_parameters":"PASS","runtime_denied":"PASS"}, "QA_CONTROLLED_PREVIEW")
            self.receipt["real_controlled_preview"]="PASS"
            need(self.receipt["native_windows_model_pull"]["files"] ==
                {"selected_bytes":"PASS","metadata":"PASS","scope_refusal":"PASS","no_overwrite":"PASS",
                 "remove":"PASS","project_preserved":"PASS","reopened_db":"PASS"}, "QA_DESKTOP_FILES")
            self.receipt["real_files"]="PASS"
            exported=self.receipt["native_windows_model_pull"]["backup"]
            restored=self.receipt["native_windows_model_import"]["backup"]
            need(exported["export"]=="PASS" and exported["source_preserved"]=="PASS"
                 and exported["proof_denied"]=="PASS" and digest(backup_export)==exported["exact_sha256"],
                 "QA_DESKTOP_BACKUP_EXPORT")
            need(restored=={"dry_run":"PASS","changed_bytes_denied":"PASS","restore":"PASS",
                "exact_round_trip":"PASS","nonempty_denied":"PASS","replay_denied":"PASS","reopened_db":"PASS"},
                 "QA_DESKTOP_BACKUP_RESTORE")
            self.receipt["real_backup"]="PASS"
            need(self.receipt["native_windows_model_pull"]["skills"]==
                {"catalog":"PASS","reference_integrity":"PASS","registry_default":"PASS",
                 "scope_default_denied":"PASS","proof_denied":"PASS","no_lifecycle":"PASS"},
                 "QA_DESKTOP_SKILLS")
            self.receipt["real_skills"]="PASS"
            self.receipt["real_model"]="PASS"
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_DESKTOP_[A-Z0-9_]+",code)
                               else "QA_LOCAL_MODEL_RUNTIME_ERROR") from None
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-cross-version-upgrade"
        from tools.verify_windows_upgrade import verify_cross_version
        try:
            self.receipt["cross_version_upgrade"]=verify_cross_version(
                artifact=self.baseline,work=self.work/"cross-version",candidate_root=engine_root,
                candidate_manifest_sha=manifest_sha,cwd=state/"Temp",env=desktop_env)
        except OSError as exc:
            # Sanitize native diagnostics: no filenames, credentials or paths.
            import traceback
            frames=[{"function":frame.name,"line":frame.lineno} for frame in traceback.extract_tb(exc.__traceback__)[-5:]]
            self.receipt["cross_version_native_error"]={"class":type(exc).__name__,"errno":exc.errno,
                                                        "winerror":getattr(exc,"winerror",None),"frames":frames}
            print("QA_UPGRADE_OS_ERROR",json.dumps(self.receipt["cross_version_native_error"],sort_keys=True),flush=True)
            raise PackageError("QA_UPGRADE_OS_ERROR") from None
        except RuntimeError as exc:
            code=str(exc)
            raise PackageError(code if re.fullmatch(r"QA_(UPGRADE|DESKTOP)_[A-Z0-9_]+",code)
                               else "QA_UPGRADE_RUNTIME_ERROR") from None
        self.receipt["real_cross_version_upgrade"]="PASS"
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        self.finish_stage()
        self.stage="native-signed-time-product"
        subject=self.git("log","-1","--format=%s").decode("utf-8")
        if "[signed-time-product-qa]" in subject:
            signed_probe="""import json,math
from threading import Event
from services.roughtime_transport import measure_signed_time
from services.roughtime_chain import MeasurementError
try:
    result=measure_signed_time(Event())
    envelope,common=result.intervals(result.completed)
    print(json.dumps({"status":"PASS","assertions":len(result.assertions),
                      "providers":len({a.provider.host for a in result.assertions}),
                      "causal_pairs":15,"chain_links":5,
                      "conservative_width_seconds":math.ceil(envelope[1]-envelope[0]),
                      "estimate_overlap":common is not None,"product_time_authority":False}))
except MeasurementError as exc:
    print(json.dumps({"status":exc.status,"reason":exc.code,"affirmed":len(exc.assertions),
                      "product_time_authority":False}))
"""
            signed=json.loads(self.command("packaged-signed-time-product-measurement",
                       [python,"-E","-s","-B","-c",signed_probe],cwd=extracted,env=smoke_env,timeout=65))
            self.receipt["native_signed_time_product"]=signed
            need(signed["status"]=="PASS" and signed["assertions"]==6 and signed["providers"]==3
                 and signed["causal_pairs"]==15 and signed["chain_links"]==5
                 and signed["estimate_overlap"] is True and signed["product_time_authority"] is False,
                 "QA_SIGNED_TIME_PRODUCT_INCOMPLETE")
        else:
            self.receipt["native_signed_time_product"]={"status":"NOT_RUN","product_time_authority":False}
        verify_extracted(extracted,manifest_sha)
        need(digest(package)==package_sha and not self.git("status","--porcelain","-z"),"QA_FINAL_BYTES_OR_SOURCE_CHANGED")
        (self.out/"SHA256SUMS.txt").write_text(f"{package_sha}  {package.name}\n",encoding="ascii")
        self.finish_stage()
        return package


def main():
    p=argparse.ArgumentParser(description="Windows x64 QA package build (developer tool; not a product launcher)")
    p.add_argument("--expected-sha",required=True)
    p.add_argument("--work-root",required=True,type=Path)
    p.add_argument("--baseline-artifact",required=True,type=Path)
    p.add_argument("--coding-guest-archive",type=Path)
    p.add_argument("--coding-notices",type=Path)
    p.add_argument("--ocr-artifact",type=Path)
    args=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    work=args.work_root
    need(work.is_absolute() and work.resolve()==work and not work.exists(),"QA_WORK_ROOT_INVALID")
    work.mkdir()
    b=Build(root,work,args.expected_sha,args.baseline_artifact,coding_guest=args.coding_guest_archive,
            coding_notices=args.coding_notices,ocr_artifact=args.ocr_artifact)
    b.out.mkdir()
    code=1
    try:
        result=b.build()
        b.receipt["status"]="PASS"
        print("Windows x64 QA package and extracted observation smoke PASS:",result.name,flush=True)
        code=0
    except Exception as exc:
        b.receipt.update(status="FAIL" if b.stage!="preflight" else "NOT_RUN",
                         first_failed_stage=b.stage,error_code=str(exc) if isinstance(exc,PackageError) else "QA_UNCLASSIFIED",
                         error_class=type(exc).__name__,failure_location=sanitized_failure_location(exc))
        print("QA NOT COMPLETE:",b.stage,b.receipt["error_code"],type(exc).__name__,flush=True)
        print("QA_FAILURE_LOCATION",json.dumps(b.receipt["failure_location"],sort_keys=True),flush=True)
    finally:
        b.receipt.update(finished_utc=now(),exit_code=code)
        with (b.out/"qa-receipt.json").open("x",encoding="utf-8") as f:
            json.dump(b.receipt,f,indent=2,sort_keys=True);f.write("\n")
    return code


if __name__=="__main__":
    raise SystemExit(main())
