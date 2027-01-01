# Dosya Yolu: REPO_ROOT/tools/verify_ocr_bridge_qa.py
# Amac: Daha once kabul edilen Windows OCR runtime ile kanonik CLI adayini hazirlamak.
# Modul - Python QA | BURAK DEV STANDARD
"""Only the immutable accepted QA artifact; never install into a user runtime."""
import argparse
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import zipfile

from services.ocr_native_bridge import ENGINE, MANIFEST, InstalledOcrCandidate, source_packet
from services.pdf_native_bridge import _portable_native_environment
from tools.build_ocr_runtime import canonical, verify_archive
from tools.windows_qa_package import plain

OUTER_SHA="483bda5e39abd4e3b4bd88f6b5fc6d51468621bce347aa6acf84e046360fc788"
OUTER_BYTES=23210637
INNER_SHA="e316246b6d6631cff8b7f22da45558821d72bea28989dc6be72602cbf876bbf5"
SOURCE="e23861acb06acbdfced4c8626bf51984d2d600eb"
TREE="dbc43bedd5485b5358eb64d9cf247f56f4517f47"


def require(ok,code):
    if not ok:raise RuntimeError(code)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stage(artifact,cli,root):
    require(artifact.is_absolute() and plain(artifact) and artifact.is_file()
            and artifact.stat().st_size==OUTER_BYTES,"OCR_BRIDGE_ARTIFACT")
    raw=artifact.read_bytes()
    require(len(raw)==OUTER_BYTES and sha(raw)==OUTER_SHA,"OCR_BRIDGE_ARTIFACT_PIN")
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        require(len(outer.infolist())==5 and set(outer.namelist())=={
            "ocr-fixed-receipt.json","vcpkg-notice-inventory.json","vcpkg-package-status.txt",
            "ocr-runtime-qa.zip","ocr-raster-runtime-qa.zip"},"OCR_BRIDGE_ARTIFACT_MEMBERS")
        require(outer.getinfo("ocr-runtime-qa.zip").file_size==6667855,"OCR_BRIDGE_INNER_SIZE")
        inner=outer.read("ocr-runtime-qa.zip")
    require(sha(inner)==INNER_SHA,"OCR_BRIDGE_INNER_PIN")
    require(root.is_absolute() and root.resolve()==root and not root.exists()
            and plain(root.parent),"OCR_BRIDGE_STAGE")
    require(cli.is_absolute() and cli.resolve()==cli and plain(cli) and cli.is_file(),
            "OCR_BRIDGE_CLI")
    root.mkdir()
    archive=root/"verified-input.zip"
    with archive.open("xb") as f:f.write(inner)
    manifest,payload=verify_archive(archive,INNER_SHA,SOURCE,TREE,ENGINE)
    require(sha(canonical(manifest))==MANIFEST,"OCR_BRIDGE_MANIFEST_PIN")
    runtime=root/"runtime"/"ocr"
    runtime.mkdir(parents=True)
    for name,data in {**payload,"runtime-manifest.json":canonical(manifest)}.items():
        path=runtime.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as out:out.write(data)
    exe=root/"nova10.exe"
    with cli.open("rb") as src,exe.open("xb") as dst:shutil.copyfileobj(src,dst)
    archive.unlink()
    return runtime


def native_preflight(root):
    bridge=InstalledOcrCandidate(root)
    require(bridge.status(),"OCR_BRIDGE_NATIVE_STATUS")
    # Alter only a disposable copy, prove that even a matching source is not
    # processed with a changed engine manifest.
    mf=root/"runtime"/"ocr"/"runtime-manifest.json"
    original=mf.read_bytes()
    try:
        mf.write_bytes(original+b" ")
        require(not bridge.status(),"OCR_BRIDGE_TAMPER_ACCEPTED")
    finally:
        mf.write_bytes(original)
    require(bridge.status(),"OCR_BRIDGE_NATIVE_RESTORE")
    # Real canonical executable handshake with explicitly denied launch
    # and changed-source refusal; no result may cross the gate.
    from tools.verify_postgresql_ocr_preview import PNG,SOURCE_SHA
    packet,_=source_packet(PNG)
    env=_portable_native_environment(bridge.root,bridge.exe)
    def invoke(raw):
        return subprocess.run([str(bridge.exe),"--ocr-read-stdio-qa"],cwd=bridge.root,
                env=env,input=raw,capture_output=True,timeout=25,
                creationflags=subprocess.CREATE_NO_WINDOW)
    denied=invoke(packet+b"C")
    require(denied.returncode!=0 and denied.stdout.splitlines()==[
        ("NOVA10_OCR_READY_V1 sha="+SOURCE_SHA).encode("ascii")]
        and b"NOVA10_OCR_BRIDGE_REFUSED CANCELLED" in denied.stderr,
        "OCR_BRIDGE_PRE_GATE_DENIAL")
    bad=bytearray(packet)
    bad[-1]^=1
    denied=invoke(bytes(bad)+b"G")
    require(denied.returncode!=0 and not denied.stdout
            and b"NOVA10_OCR_BRIDGE_REFUSED PACKET_SOURCE" in denied.stderr,
            "OCR_BRIDGE_SOURCE_DENIAL")
    return bridge


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--artifact",type=Path,required=True)
    p.add_argument("--cli",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    stage(a.artifact.resolve(strict=True),a.cli.resolve(strict=True),a.out.resolve())
    native_preflight(a.out.resolve())
    print("OCR_BRIDGE_PINNED_RUNTIME_READY_QA_ONLY")
