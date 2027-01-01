# Dosya Yolu: REPO_ROOT/tools/verify_searxng_stdio_candidate.py
# Amac: Izole WSGI tek sorgu stdio protokolunu gercek upstream ile Linux QA.
# Modul - Python QA | BURAK DEV STANDARD
"""Explicit Linux-only fixed fixture. Not native Windows or product search."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile

from tools.verify_searxng_daemon_candidate import stage, QUERY, EXPECTED, dependencies, pin
from tools.verify_searxng_windows_inputs import verify as verify_stage, SOURCE, VALKEY_AFTER

ROOT=Path(__file__).resolve().parents[1]
GUEST=ROOT/"tools/searxng-qa/fixed_stdio_guest.py"

def need(ok,code):
    if not ok:raise RuntimeError(code)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(upstream,staged,manifest_sha,receipt):
    need(sys.platform=="linux" and platform.machine()=="x86_64" and
         sys.version_info[:2]==(3,12) and sys.prefix!=sys.base_prefix,"SEARX_STDIO_PLATFORM")
    pin(upstream)
    verify_stage(staged,manifest_sha)
    patched=staged/"upstream"
    count=dependencies()
    need(not receipt.exists() and receipt.parent.is_dir(),"SEARX_STDIO_RECEIPT")
    with tempfile.TemporaryDirectory(prefix="nova10-stdio-qa-") as td:
        d=Path(td).resolve()
        db=stage(d,upstream,0)
        old=digest(db)
        env={"PATH":str(d),"HOME":str(d),"TMPDIR":str(d),"SEARXNG_SETTINGS_PATH":str(d/"settings.yml"),
             "SEARXNG_DISABLE_ETC_SETTINGS":"1","PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1",
             "PYTHONPATH":str(ROOT)+":"+str(patched)}
        checks=[]
        for query in (QUERY,"missing fixture"):
            body=query.encode("utf-8")
            result=subprocess.run([sys.executable,"-B","-s",str(GUEST)],cwd=patched,env=env,
                input=struct.pack(">I",len(body))+body,capture_output=True,timeout=40)
            # Never publish raw process text/paths in the receipt.
            need(result.returncode==0 and len(result.stderr)<=65536,"SEARX_STDIO_CHILD")
            need(4<=len(result.stdout)<=65540 and struct.unpack(">I",result.stdout[:4])[0]==len(result.stdout)-4,
                 "SEARX_STDIO_FRAME")
            parsed=json.loads(result.stdout[4:])
            entries=[dict(title=r["title"],url=r["url"],snippet=r["content"]) for r in parsed["results"]]
            need(entries==([EXPECTED] if query==QUERY else []),"SEARX_STDIO_RESULT")
            need(b"Error while getting the version" not in result.stderr and
                 b"Error while getting the git URL" not in result.stderr,"SEARX_STDIO_FROZEN")
            if query==QUERY:
                need(b"TRACKER_PATTERNS: failed fetching ClearURL rule lists" in result.stderr,"SEARX_STDIO_EGRESS")
            need(digest(db)==old,"SEARX_STDIO_SOURCE_CHANGED")
            checks.append({"query_kind":"exact" if query==QUERY else "missing","records":len(entries),
                           "kernel_egress":"PASS","kernel_execve":"PASS","frozen_version_no_git":"PASS","source_unchanged":True})
        for raw in (b"",b"\x00\x00\x00\x01",struct.pack(">I",3)+b"bad",struct.pack(">I",257)+b"X"*257):
            result=subprocess.run([sys.executable,"-B","-s",str(GUEST)],cwd=patched,env=env,
                                  input=raw,capture_output=True,timeout=5)
            need(result.returncode!=0 and not result.stdout and len(result.stderr)<=65536,
                 "SEARX_STDIO_MALFORMED")
        need(digest(db)==old,"SEARX_STDIO_SOURCE_CHANGED")
        result={"source_sha":SOURCE,"stage_manifest_sha256":manifest_sha,
                "patched_valkey_sha256":VALKEY_AFTER,"linux_wheels":count,
                "guest_sha256":digest(GUEST),"fixture_sha256":old,"stdio_direct_wsgi":checks,
                "malformed_frames_refused":4,"windows_native":"NOT_RUN","product_authority":False}
    with receipt.open("x",encoding="utf-8",newline="\n") as out:
        json.dump(result,out,sort_keys=True,ensure_ascii=True);out.write("\n")
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--upstream",type=Path,required=True)
    p.add_argument("--staged",type=Path,required=True)
    p.add_argument("--manifest-sha",required=True)
    p.add_argument("--receipt",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(verify(a.upstream.resolve(),a.staged.resolve(),a.manifest_sha,a.receipt.absolute()),sort_keys=True))

if __name__=="__main__":main()
