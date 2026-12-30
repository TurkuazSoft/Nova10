# Dosya Yolu: REPO_ROOT/tools/verify_hf_gguf_conversion.py
# Amac: Sabit public Qwen3 source -> GGUF donusum QA (urun yetkisi degil)
# Modul - Python QA | Version: 0.1.0
# Bagimli Oldugu Katman: Model Provider
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
import stat
from pathlib import Path,PurePosixPath
from threading import Event

from services.hf_model_manifest import Snapshot,SnapshotFile
from services.hf_snapshot_download import stage_snapshot, _redirect

LLAMA_COMMIT="4762ad7316dcdec20016ab5985fb46a27902204d"
LLAMA_ARCHIVE_SHA="06b6a3a1c2d12becc05d02c701274ab1f6d033399b4a20a166b919289e19233c"
LLAMA_ARCHIVE_BYTES=25256607
PUBLIC_QWEN_GGUF=Snapshot("onnx-internal-testing/tiny-random-Qwen3ForCausalLM","8da63a21f5e9c57339f8d726b897d1d94eece596",(
    SnapshotFile("added_tokens.json",707,"git-blob-sha1","b54f9135e44c1e81047e8d05cb027af8bc039eed"),
    SnapshotFile("chat_template.jinja",4168,"git-blob-sha1","01be9b307daa2d425f7c168c9fb145a286e0afb4"),
    SnapshotFile("config.json",789,"git-blob-sha1","5d8462a7d6a84c9b4ce00506074882d9f01f5598"),
    SnapshotFile("generation_config.json",126,"git-blob-sha1","792948c4fc6ab7fa8cb5524818061c29da8e58f2"),
    SnapshotFile("merges.txt",1671853,"git-blob-sha1","31349551d90c7606f325fe0f11bbb8bd5fa0d7c7"),
    SnapshotFile("model.safetensors",19500288,"sha256","07bc30e304e104ee8674eb6fff8e7863116b5746254414fb4279c8cded509706"),
    SnapshotFile("special_tokens_map.json",613,"git-blob-sha1","ac23c0aaa2434523c494330aeb79c58395378103"),
    SnapshotFile("tokenizer.json",11422654,"sha256","aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"),
    SnapshotFile("tokenizer_config.json",5404,"git-blob-sha1","ddaf69808214a44fdd26d3785b66c1367c78277a"),
    SnapshotFile("vocab.json",2776833,"git-blob-sha1","4783fe10ac3adce15ac8f358ef5462739852c569"),
))

PUBLIC_GEMMA_GGUF=Snapshot("onnx-internal-testing/tiny-random-Gemma3ForConditionalGeneration","d9b652fa5a39faa97dd62d521ccc65e7db5d9547",(
    SnapshotFile("chat_template.jinja",1532,"git-blob-sha1","1117055ab8e8c90e1b200be00cddb78943616d9e"),
    SnapshotFile("config.json",2280,"git-blob-sha1","db6a1c345ce9bbcb0e5d06e963d8c5dbbb576fe5"),
    SnapshotFile("generation_config.json",239,"git-blob-sha1","d088975a0c1ae8fff8d190d528b9663283f8f7f4"),
    SnapshotFile("model.safetensors",67621368,"sha256","fb5803777e77b9b75df7dc36874af6fb3246120a5b1e5102a87420748ee94491"),
    SnapshotFile("preprocessor_config.json",482,"git-blob-sha1","b93992f4cd21c594fb98d1630bebc25cf006005b"),
    SnapshotFile("processor_config.json",556,"git-blob-sha1","311cd2b3dc246b2cd2f2a6fabf94ae5f2e409798"),
    SnapshotFile("tokenizer.json",20323105,"sha256","b472c7c2d1a2ac607daa53c794575e59504c06b39579a0f2399bb95cea6a4949"),
    SnapshotFile("tokenizer_config.json",2327,"git-blob-sha1","0c758698810651433af97bd3effdda30e5de943e"),
))


def _digest(path):
    h=hashlib.sha256()
    with path.open("rb") as stream:
        while block:=stream.read(1024*1024):h.update(block)
    return h.hexdigest()


def public_fixture_transport(key,snapshot,item,write,cancel,deadline):
    # Only for credential-free public QA. Product uses its own fixed TLS transport.
    if key is not None or (snapshot is not PUBLIC_QWEN_GGUF and snapshot is not PUBLIC_GEMMA_GGUF):
        raise RuntimeError("QA_GGUF_PUBLIC_SCOPE")
    class FixedRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,h,newurl):
            if (h.get("X-Repo-Commit")!=snapshot.revision or
                    h.get("X-Linked-Etag","").strip('"')!=item.digest or
                    h.get("X-Linked-Size")!=str(item.bytes)):
                raise RuntimeError("QA_GGUF_PUBLIC_IDENTITY")
            _redirect(newurl,snapshot,item)
            # No credential forwarding; only one known redirect.
            if getattr(req,"_nova_redirected",False):
                raise RuntimeError("QA_GGUF_PUBLIC_REDIRECT_LIMIT")
            result=super().redirect_request(req,fp,code,msg,h,newurl)
            result._nova_redirected=True
            return result
    url=f"https://huggingface.co/{snapshot.repo}/resolve/{snapshot.revision}/{item.name}"
    with urllib.request.build_opener(FixedRedirect).open(url,timeout=45) as response:
        while block:=response.read(1024*1024):write(block)


def prepare_source(work):
    archive=work/"llama-source.tar.gz"
    with urllib.request.urlopen("https://codeload.github.com/ggml-org/llama.cpp/tar.gz/"+LLAMA_COMMIT,timeout=60) as response,archive.open("xb") as target:
        written=0
        while block:=response.read(1024*1024):
            written+=len(block)
            if written>LLAMA_ARCHIVE_BYTES:raise RuntimeError("QA_GGUF_ARCHIVE_SIZE")
            target.write(block)
    if written!=LLAMA_ARCHIVE_BYTES or _digest(archive)!=LLAMA_ARCHIVE_SHA:
        raise RuntimeError("QA_GGUF_ARCHIVE_DIGEST")
    directory=work/"source";directory.mkdir()
    with tarfile.open(archive) as tar:
        members=tar.getmembers()
        if len(members)>20000 or sum(member.size for member in members)>300*1024*1024:
            raise RuntimeError("QA_GGUF_ARCHIVE_LIMIT")
        tar.extractall(directory,filter="data")
    return directory/("llama.cpp-"+LLAMA_COMMIT)


def _converter_failure(raw):
    """Bounded allowlisted categories, never provider paths or token text."""
    tail=raw[-16384:].decode("utf-8",errors="replace")
    for pattern,code in (("extra_special_tokens","TOKENIZER_COMPATIBILITY"),
                         ("WinError 126","DLL_MISSING"),("WinError 127","DLL_ENTRYPOINT"),
                         ("WinError 193","DLL_ARCHITECTURE"),("WinError 1114","DLL_INITIALIZATION"),
                         ("DLL load failed","DLL_LOAD"),("ModuleNotFoundError","MODULE_MISSING"),
                         ("ImportError","IMPORT_FAILED"),("FileNotFoundError","FILE_MISSING"),
                         ("MemoryError","MEMORY"),("KeyError","METADATA_KEY"),
                         ("TypeError","TYPE_ERROR"),("ValueError","VALUE_ERROR")):
        if pattern in tail:return code
    return "CONVERTER_REJECTED"


# Fixed public-fixture QA only. Report exception module identities and pinned
# payload-relative frames, never raw exception text or local absolute paths.
_PORTABLE_BOOT = r"""
import sys,runpy,os,re
deps=sys.argv.pop(1)
sys.argv=sys.argv[1:]
source=os.path.dirname(sys.argv[0])
sys.path.insert(0,deps)
sys.path.insert(0,source)
try:
    runpy.run_path(sys.argv[0],run_name='__main__')
except Exception as error:
    seen=set()
    while error is not None and id(error) not in seen and len(seen)<8:
        seen.add(id(error))
        exc_type=type(error).__name__
        name=getattr(error,'name',None)
        module=name if isinstance(name,str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*',name) and len(name)<=96 else 'unknown'
        if isinstance(error,ImportError):
            print('QA_GGUF_IMPORT_EXCEPTION',exc_type,module,flush=True)
        frames=[]
        tb=error.__traceback__
        while tb is not None:
            filename=os.path.abspath(tb.tb_frame.f_code.co_filename)
            for label,root in (('source',source),('deps',deps),('python',sys.prefix)):
                try:
                    if os.path.commonpath((filename,root))!=os.path.abspath(root):
                        continue
                    relative=os.path.relpath(filename,root).replace(os.sep,'/')
                    if re.fullmatch(r'[A-Za-z0-9_./+-]{1,180}',relative):
                        frames.append((label,relative,tb.tb_lineno))
                except ValueError:
                    pass
            tb=tb.tb_next
        for label,relative,line in frames[-5:]:
            print('QA_GGUF_PINNED_FRAME',label,relative,line,flush=True)
        error=error.__cause__ or error.__context__
    raise SystemExit(1) from None
"""


def _portable_diagnostic(raw):
    # Only structured records emitted by the fixed subprocess bootstrap.
    # Ignore arbitrary surrounding subprocess text.
    tail=raw[-16384:].decode("utf-8",errors="replace")
    pattern=re.compile(r"QA_GGUF_IMPORT_EXCEPTION (?:ModuleNotFoundError|ImportError) [A-Za-z_][A-Za-z0-9_.]{0,95}|QA_GGUF_PINNED_FRAME (?:source|deps|python) [A-Za-z0-9_./+-]{1,180} [0-9]{1,8}")
    return [line for line in tail.splitlines() if pattern.fullmatch(line)][-32:]


def _probe_arguments(python,source,output,arch,deps):
    if arch not in ("qwen3","gemma3"):raise RuntimeError("QA_GGUF_PUBLIC_SCOPE")
    # Compare against the selected architecture, not a Qwen-only literal.
    probe=("import sys;sys.path.insert(0,sys.argv[1]);from gguf import GGUFReader;"
           "r=GGUFReader(sys.argv[2]);"
           "assert bytes(r.fields['general.architecture'].parts[r.fields['general.architecture'].data[0]]).decode()==sys.argv[3];"
           "assert int(r.fields['general.file_type'].parts[r.fields['general.file_type'].data[0]][0])==1;"
           "assert len(r.tensors)>0")
    if deps is not None:
        probe="import sys;sys.path.insert(0,sys.argv.pop(1));"+probe
        return [str(python),"-I","-B","-c",probe,str(deps),str(source/"gguf-py"),str(output),arch]
    return [str(python),"-E","-s","-B","-c",probe,str(source/"gguf-py"),str(output),arch]


def convert_fixture(work,python,source,model,*,deps=None,snapshot=PUBLIC_QWEN_GGUF,converter_commit=LLAMA_COMMIT):
    if snapshot is PUBLIC_QWEN_GGUF:
        arch,model_name="qwen3","Nova10 QA Qwen3"
    elif snapshot is PUBLIC_GEMMA_GGUF:
        arch,model_name="gemma3","Nova10 QA Gemma3"
        if (model/"tokenizer.model").exists():raise RuntimeError("QA_GEMMA_JSON_ONLY")
    else:raise RuntimeError("QA_GGUF_PUBLIC_SCOPE")
    # QA only: pin subprocess to local snapshot, no API keys/ambient Python paths.
    home=work/"converter-home";home.mkdir()
    temp=work/"converter-temp";temp.mkdir()
    env={"PATH":str(python.parent)+os.pathsep+os.defpath,"HOME":str(home),
        "USERPROFILE":str(home),"LOCALAPPDATA":str(home),"APPDATA":str(home),
        "TEMP":str(temp),"TMP":str(temp),"TMPDIR":str(temp),
        "HF_HOME":str(home/"hf"),"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1",
        "HF_DATASETS_OFFLINE":"1","PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1",
        "CUDA_VISIBLE_DEVICES":""}
    if os.name=="nt":
        for name in ("SystemRoot","WINDIR","SystemDrive"):
            if name in os.environ:env[name]=os.environ[name]
        if env.get("SystemRoot"):env["PATH"]+=os.pathsep+str(Path(env["SystemRoot"])/"System32")
    output=work/(arch+"-tiny-f16.gguf")
    if output.exists():raise RuntimeError("QA_GGUF_OUTPUT_EXISTS")
    command=[str(python),"-E","-s","-B",str(source/"convert_hf_to_gguf.py")]
    if deps is not None:
        # Portable production-shaped interpreter with deterministic extracted wheel layout.
        command=[str(python),"-I","-B","-c",_PORTABLE_BOOT,str(deps),str(source/"convert_hf_to_gguf.py")]
    result=subprocess.run([*command,str(model),"--outfile",str(output),"--outtype","f16","--model-name",model_name],env=env,cwd=work,
        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    if result.returncode!=0:
        # Public fixture: report only bounded allowlisted error categories, no paths.
        code=_converter_failure(result.stdout)
        for line in _portable_diagnostic(result.stdout):print(line,flush=True)
        if deps is not None and any(line.startswith("QA_GGUF_IMPORT_EXCEPTION ModuleNotFoundError ") for line in _portable_diagnostic(result.stdout)):
            code="MODULE_MISSING"
        print("QA_GGUF_CONVERSION_FAILURE", "architecture",arch,"category",code,
              "exit",result.returncode,"output_bytes",len(result.stdout),flush=True)
        raise RuntimeError("QA_GGUF_"+code)
    with output.open("rb") as file:
        if file.read(4)!=b"GGUF" or int.from_bytes(file.read(4),"little")!=3:
            raise RuntimeError("QA_GGUF_OUTPUT_FORMAT")
    probe_args=_probe_arguments(python,source,output,arch,deps)
    verified=subprocess.run(probe_args,env=env,cwd=work,timeout=30,
                            stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if verified.returncode!=0:
        code=_converter_failure(verified.stdout)
        print("QA_GGUF_METADATA_FAILURE","architecture",arch,"category",code,
              "exit",verified.returncode,"output_bytes",len(verified.stdout),flush=True)
        raise RuntimeError("QA_GGUF_METADATA_"+code)
    receipt={"schema":"nova10.public-gguf-qa.v1","converter":converter_commit,"repo":snapshot.repo,
             "revision":snapshot.revision,"source_bytes":snapshot.size_bytes,
             "GGUF_sha256":_digest(output),"GGUF_bytes":output.stat().st_size,"architecture":arch,"format":"f16",
             "official_bilge":"NOT_RUN"}
    (work/"gguf-qa-receipt.json").write_text(json.dumps(receipt,sort_keys=True),encoding="utf-8")
    print("QA_PUBLIC_GGUF_CONVERSION_PASS",json.dumps(receipt,sort_keys=True),flush=True)
    return output


def verify_linux_native(work,output):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("QA_GGUF_LINUX_REQUIRED")
    root=work/"native-linux";root.mkdir()
    path=root/"llama.zip"
    size=13113111
    digest="66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5"
    url="https://github.com/ggml-org/llama.cpp/releases/download/b6000/llama-b6000-bin-ubuntu-x64.zip"
    with urllib.request.urlopen(url,timeout=60) as response,path.open("xb") as target:
        total=0
        while block:=response.read(1024*1024):
            total+=len(block)
            if total>size:raise RuntimeError("QA_GGUF_NATIVE_ARCHIVE_SIZE")
            target.write(block)
    if total!=size or _digest(path)!=digest:raise RuntimeError("QA_GGUF_NATIVE_ARCHIVE_DIGEST")
    out=root/"bin";out.mkdir()
    with zipfile.ZipFile(path) as archive:
        entries=archive.infolist()
        if len(entries)>256 or sum(x.file_size for x in entries)>128*1024*1024:
            raise RuntimeError("QA_GGUF_NATIVE_ARCHIVE_LIMIT")
        for info in entries:
            name=PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts or stat.S_ISLNK(info.external_attr>>16):
                raise RuntimeError("QA_GGUF_NATIVE_ARCHIVE_PATH")
        archive.extractall(out)
    executable=out/"build/bin/llama-cli"
    executable.chmod(0o755)
    result=subprocess.run([str(executable),"-m",str(output),"-p","Hello","-n","1","-c","128","-ngl","0",
                           "--no-conversation","--no-display-prompt"],env={"PATH":os.defpath,
                           "HOME":str(work/"converter-home"),"LD_LIBRARY_PATH":str(executable.parent)},
                           stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
    logs=result.stdout.decode("utf-8",errors="replace")
    import re
    if result.returncode!=0 or not re.search(r"eval time\s*=\s*[0-9.]+ ms /\s+1 runs",logs):
        raise RuntimeError("QA_GGUF_LINUX_INFERENCE_FAILED")
    print("QA_PUBLIC_QWEN_LLAMA_CPP_CPU_INFERENCE_PASS",flush=True)

def verify_portable_preflight(root):
    """Early native Windows check; no engine, user runtime, or provider token."""
    from tools.portable_gguf_converter import PortableGgufConverter, verify_payload
    if sys.platform!="win32":raise RuntimeError("QA_GGUF_WINDOWS_REQUIRED")
    root=Path(root).absolute()
    root.mkdir(exist_ok=False)
    installer=PortableGgufConverter(root)
    cancel=Event()
    installed=installer.prepare(cancel,lambda phase,done,total:None)
    verify_payload(installed,installer.manifest,cancel)
    print("QA_GGUF_PORTABLE_PREFLIGHT_PAYLOAD_PASS",flush=True)
    snapshot_root=root/"runtime/model-providers/huggingface"
    model=snapshot_root/stage_snapshot(snapshot_root,None,PUBLIC_QWEN_GGUF,cancel,lambda n:None,
                                     transport=public_fixture_transport)
    work=root/"conversion";work.mkdir()
    convert_fixture(work,installed/"python/python.exe",installed/"source",model,
                    deps=installed/"deps",converter_commit=installer.manifest["converter_commit"])
    print("QA_GGUF_PORTABLE_PREFLIGHT_QWEN_PASS",flush=True)


def main():
    if len(sys.argv)==3 and sys.argv[1]=="--portable-preflight":
        verify_portable_preflight(sys.argv[2]);return
    if len(sys.argv) not in (3,4) or (len(sys.argv)==4 and sys.argv[3]!="--linux-native") or sys.version_info[:2]!=(3,12):
        raise RuntimeError("QA_GGUF_ARGUMENTS")
    root=Path(sys.argv[1]).resolve()
    root.mkdir(exist_ok=False)
    python=Path(sys.argv[2]).absolute()
    source=prepare_source(root)
    stage_root=root/"runtime"/"model-providers"/"huggingface"
    model=stage_root/stage_snapshot(stage_root,None,PUBLIC_QWEN_GGUF,Event(),lambda n:None,
                                    transport=public_fixture_transport)
    output=convert_fixture(root,python,source,model)
    if len(sys.argv)==4:verify_linux_native(root,output)


if __name__=="__main__":
    main()
