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
import tempfile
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


# The independently accepted outer archive contains both portable runtimes.
# Preserve the existing 128-file archive exactly and add the pinned selected
# guest only in a fresh, explicitly staged sibling runtime.
RASTER_INNER_SHA="9e7a15cc3e452adcbc3ad91857b27296ec90a4a3a8a02fe6cff5208f1d3719b3"
RASTER_MANIFEST_SHA="43c4db5c5ef0896d15a6ad1a9d33aa295a7b15104432751afe936315e6d50eb4"
RASTER_GUEST_SHA="7c96be3c769ec23b3130584570d73a4cddcc4ac1f0e8b0049a6e7c59d4e09918"
FIXTURES=Path(__file__).resolve().parent/"ocr-qa"


def stage_raster(artifact,root):
    from tools.build_ocr_runtime_raster import verify_archive as verify_raster_archive
    from services.ocr_raster_native_bridge import INVENTORY
    require(artifact.is_absolute() and plain(artifact) and artifact.is_file()
            and artifact.stat().st_size==OUTER_BYTES,"RASTER_BRIDGE_ARTIFACT")
    raw=artifact.read_bytes()
    require(len(raw)==OUTER_BYTES and sha(raw)==OUTER_SHA,"RASTER_BRIDGE_ARTIFACT_PIN")
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        require(len(outer.infolist())==5 and outer.getinfo("ocr-raster-runtime-qa.zip").file_size==16593601,
                "RASTER_BRIDGE_ARCHIVE")
        inner=outer.read("ocr-raster-runtime-qa.zip")
    require(sha(inner)==RASTER_INNER_SHA,"RASTER_BRIDGE_INNER_PIN")
    with tempfile.TemporaryDirectory(prefix="nova10-raster-input-") as td:
        archive=Path(td).resolve()/"accepted.zip"
        with archive.open("xb") as f:f.write(inner)
        manifest,payload=verify_raster_archive(archive,RASTER_INNER_SHA,SOURCE,TREE)
    require(sha(canonical(manifest))==RASTER_MANIFEST_SHA,"RASTER_BRIDGE_MANIFEST")
    guest=(FIXTURES/"selected_raster_guest.py").read_bytes()
    require(sha(guest)==RASTER_GUEST_SHA and "selected_raster_guest.py" not in payload,"RASTER_BRIDGE_GUEST")
    payload["selected_raster_guest.py"]=guest
    inventory="".join(f"{sha(payload[name])}\t{name}\n" for name in sorted(payload)).encode("ascii")
    require(len(payload)==129 and sha(inventory)==INVENTORY,"RASTER_BRIDGE_INVENTORY")
    runtime=root/"runtime"
    require(root.is_absolute() and root.resolve()==root and plain(root) and root.is_dir()
            and runtime.resolve()==runtime and plain(runtime) and runtime.is_dir(),"RASTER_BRIDGE_ROOT")
    dest=runtime/"ocr-raster"
    dest.mkdir() # No existing target, no overwrite.
    try:
        for name,data in sorted(payload.items()):
            target=dest.joinpath(*name.split("/"))
            target.parent.mkdir(parents=True,exist_ok=True)
            require(target.parent.resolve()==target.parent and plain(target.parent),"RASTER_BRIDGE_DEST")
            with target.open("xb") as f:f.write(data)
    except Exception:
        shutil.rmtree(dest)
        raise
    return dest


def native_raster_preflight(root):
    from threading import Event
    from services.ocr_raster_native_bridge import InstalledRasterCandidate, RasterBridgeError
    from services.ocr_raster_contract import request_frame,verify_ready,verify_raster_preview
    from tools.verify_ocr_selected_raster_windows import SOURCE_SHA as PDF_SHA
    raster=InstalledRasterCandidate(root)
    ocr=InstalledOcrCandidate(root)
    require(raster.status() and ocr.status(),"RASTER_BRIDGE_NATIVE_STATUS")
    # Alter only a disposable QA runtime byte and restore exact content.
    guest=root/"runtime"/"ocr-raster"/"selected_raster_guest.py"
    original=guest.read_bytes()
    try:
        guest.write_bytes(original+b" ")
        require(not raster.status(),"RASTER_BRIDGE_TAMPER_ACCEPTED")
    finally:
        guest.write_bytes(original)
    require(raster.status(),"RASTER_BRIDGE_NATIVE_RESTORE")
    fixture=(FIXTURES/"synthetic-selected-pages.pdf").read_bytes()
    require(sha(fixture)==PDF_SHA,"RASTER_BRIDGE_FIXTURE")
    selection,packet=request_frame(fixture,PDF_SHA,2)
    env=_portable_native_environment(raster.root,raster.exe)
    denied=subprocess.run([str(raster.exe),"--ocr-raster-read-stdio-qa"],cwd=raster.root,
        env=env,input=packet+b"C",capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    require(denied.returncode!=0 and denied.stdout.splitlines()==[
        ("NOVA10_RASTER_READY_V1 sha="+PDF_SHA).encode("ascii")]
        and b"NOVA10_RASTER_BRIDGE_REFUSED CANCELLED" in denied.stderr,"RASTER_BRIDGE_CANCEL_GATE")
    header,png=raster.rasterize(fixture,selection,Event(),lambda:True)
    ready=verify_ready(selection,header)
    require(ready.page_count==3 and ready.dpi==200 and (ready.png.width,ready.png.height)==(2000,850),
            "RASTER_BRIDGE_GEOMETRY")
    wire=ocr.recognize(png,Event(),lambda:True)
    preview=verify_raster_preview(ready,png,wire,ocr.engine_sha256,raster.renderer_sha256)
    require(preview["text"].splitlines()==["OEM 9807289880","Türkçe: Ön kapı sağ çıtası","İngilizce: FRONT RIGHT DOOR TRIM"]
            and not preview["verified"] and not preview["persisted"],"RASTER_BRIDGE_NATIVE_TEXT")
    for page in (1,4):
        refused,_=request_frame(fixture,PDF_SHA,page)
        try:raster.rasterize(fixture,refused,Event(),lambda:True)
        except RasterBridgeError:pass
        else:raise RuntimeError("RASTER_BRIDGE_NON_SCAN_OR_RANGE")
    require(sha(fixture)==PDF_SHA and raster.status(),"RASTER_BRIDGE_CHANGED")
    return {"selected_pdf_native_cli_transport":"PASS"}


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


def verify_packaged_owner_admission(root):
    """Existing foreground consent with real packaged native statuses; synthetic identity."""
    from unittest.mock import patch
    from services.pdf_native_bridge import InstalledPdfCandidate
    from services.ocr_raster_native_bridge import InstalledRasterCandidate
    from services.project_memory_session import WindowsAccountObservation
    from tools.postgresql_local_workspace import select_installed_ocr, select_installed_raster
    from tools.portable_postgresql import PortablePostgreSQLError

    class FixtureTty(io.StringIO):
        def isatty(self):
            return True

    pdf=InstalledPdfCandidate(root)
    require(pdf.status(),"OCR_PACKAGE_PDF_STATUS")
    owner=WindowsAccountObservation("a"*64,(1,2),1)
    other=WindowsAccountObservation("b"*64,(3,4),2)
    def args(answer):
        return dict(app_root=root,before=owner,source=FixtureTty(answer),output=FixtureTty())
    with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe:
        require(select_installed_ocr(pdf_bridge=None,**args("EVET\n")) is None,"OCR_PACKAGE_NO_PDF")
        require(select_installed_ocr(pdf_bridge=pdf,**args("HAYIR\n")) is None,"OCR_PACKAGE_DECLINE")
        ocr=select_installed_ocr(pdf_bridge=pdf,**args("EVET\n"))
        require(isinstance(ocr,InstalledOcrCandidate) and ocr.exe==pdf.exe,"OCR_PACKAGE_OWNER_OCR")
        require(select_installed_raster(ocr_bridge=None,**args("EVET\n")) is None,"OCR_PACKAGE_NO_OCR")
        require(select_installed_raster(ocr_bridge=ocr,**args("HAYIR\n")) is None,"OCR_PACKAGE_RASTER_DECLINE")
        raster=select_installed_raster(ocr_bridge=ocr,**args("EVET\n"))
        require(isinstance(raster,InstalledRasterCandidate) and raster.exe==pdf.exe,"OCR_PACKAGE_OWNER_RASTER")
        observe.side_effect=[owner,other]
        try:
            select_installed_raster(ocr_bridge=ocr,**args("EVET\n"))
        except PortablePostgreSQLError:
            pass
        else:
            raise RuntimeError("OCR_PACKAGE_OWNER_CHANGE")
    return {"status":"PASS","identity":"synthetic","native_status":"PASS",
            "activation":"explicit-session-only","physical_owner":"NOT_RUN"}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--artifact",type=Path,required=True)
    p.add_argument("--cli",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    stage(a.artifact.resolve(strict=True),a.cli.resolve(strict=True),a.out.resolve())
    stage_raster(a.artifact.resolve(strict=True),a.out.resolve())
    native_preflight(a.out.resolve())
    print("OCR_BRIDGE_PINNED_RUNTIME_READY_QA_ONLY")
