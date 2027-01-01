# Dosya Yolu: REPO_ROOT/tools/verify_ocr_selected_raster_windows.py
# Amac: Secilen sabit PDF sayfasi icin gercek native Windows custody QA.
# Modul - Python QA | BURAK DEV STANDARD
"""Independent exact selected-page proof; not an installed product or route."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from services import ocr_raster_contract as contract
from tools import build_ocr_runtime_raster as packaged
from tools.verify_ocr_candidate import need
from tools.windows_qa_package import plain

ROOT=Path(__file__).resolve().parent.parent
FIXTURES=ROOT/"tools/ocr-qa"
SOURCE_SHA="e2520f9420388b8edd30ea550c334d76a05a029467cfd21621e244e6689b6fc8"
GUEST_SHA="7c96be3c769ec23b3130584570d73a4cddcc4ac1f0e8b0049a6e7c59d4e09918"
INVENTORY_SHA="d585e9883c47935a106fd1c7e8e8a64d2a9cd94a959fb27f377329778552fedd"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path, cap):
    need(path.is_file() and plain(path) and path.stat().st_size<=cap,"QA_SELECTED_FILE")
    with path.open("rb") as stream:
        data=stream.read(cap+1)
    need(len(data)<=cap and len(data)==path.stat().st_size,"QA_SELECTED_FILE_SIZE")
    return data


def stage(parent, archive, archive_sha, source, tree):
    runtime=parent/"runtime"
    packaged.extract_verified(archive,archive_sha,source,tree,runtime)
    guest=read(FIXTURES/"selected_raster_guest.py",16384)
    need(digest(guest)==GUEST_SHA,"QA_SELECTED_GUEST_PIN")
    with (runtime/"selected_raster_guest.py").open("xb") as stream:
        stream.write(guest)
    fixture=read(FIXTURES/"synthetic-selected-pages.pdf",4*1024*1024)
    need(len(fixture)==18579 and digest(fixture)==SOURCE_SHA,"QA_SELECTED_FIXTURE_PIN")
    with (parent/"selected.pdf").open("xb") as stream:
        stream.write(fixture)
    files={}
    total=0
    for item in runtime.rglob("*"):
        need(plain(item),"QA_SELECTED_STAGE_REDIRECT")
        if item.is_dir():continue
        name=item.relative_to(runtime).as_posix()
        need(re.fullmatch(r"[A-Za-z0-9/._+-]{1,240}",name) is not None,"QA_SELECTED_STAGE_NAME")
        data=read(item,32*1024*1024)
        total+=len(data)
        need(total<=64*1024*1024 and len(files)<256,"QA_SELECTED_STAGE_LIMIT")
        files[name]=digest(data)
    raw=("\n".join(f"{files[name]}\t{name}" for name in sorted(files))+"\n").encode("ascii")
    need(len(files)==129 and digest(raw)==INVENTORY_SHA,"QA_SELECTED_INVENTORY_PIN")
    with (parent/"inventory.tsv").open("xb") as stream:
        stream.write(raw)
    return fixture


def verify_result(parent, fixture, engine_sha):
    selection,_=contract.request_frame(fixture,SOURCE_SHA,2)
    raw=read(parent/"release-result",contract.READY.size+contract.MAX_IMAGE)
    header,png=raw[:contract.READY.size],raw[contract.READY.size:]
    ready=contract.verify_ready(selection,header)
    need(ready.page_count==3 and ready.dpi==200 and
         (ready.png.width,ready.png.height)==(2000,850),"QA_SELECTED_PAGE_GEOMETRY")
    need(read(parent/"cancel-result",contract.READY.size)==header,"QA_SELECTED_CANCEL_IMAGE")
    need(not read(parent/"text-result",0) and not read(parent/"range-result",0),"QA_SELECTED_REJECT_OUTPUT")
    text=read(parent/"selected-text",8192).decode("utf-8")
    need(text.splitlines()==["OEM 9807289880","Türkçe: Ön kapı sağ çıtası",
                            "İngilizce: FRONT RIGHT DOOR TRIM"],"QA_SELECTED_TEXT")
    wire=json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":ready.png.sha256,
                     "engine_sha256":engine_sha,"width":ready.png.width,"height":ready.png.height,
                     "text":text}).encode()
    result=contract.verify_raster_preview(ready,png,wire,engine_sha,packaged.PDFIUM_DLL_SHA)
    need(result["source_sha256"]==SOURCE_SHA and result["page"]==2
         and not result["persisted"] and not result["verified"],"QA_SELECTED_PROVENANCE")
    need(read(parent/"selected.pdf",4*1024*1024)==fixture,"QA_SELECTED_SOURCE_CHANGED")
    receipt={"schema":"nova10.ocr-selected-raster-windows-qa.v1","source_sha256":SOURCE_SHA,
            "selected_page":2,"page_count":3,"dpi":200,"dimensions":[2000,850],
            "png_sha256":ready.png.sha256,"png_size":ready.size,
            "renderer_sha256":packaged.PDFIUM_DLL_SHA,"engine_sha256":engine_sha,
            "text_sha256":result["text_sha256"],"runtime_inventory_sha256":INVENTORY_SHA,
            "runtime_files":129,"guest_sha256":GUEST_SHA,
            "native_selected_render":"PASS","native_reusable_selected_host":"PASS","native_cancel_gate":"PASS",
            "no_image_before_release":"PASS","native_text_page_refused":"PASS",
            "native_range_refused":"PASS","separate_native_ocr":"PASS",
            "source_unchanged":True,"product_authority":False,"persisted":False}
    validate_receipt(receipt,engine_sha)
    return receipt


def validate_receipt(receipt,engine_sha):
    """Independent artifact checker for the exact native fixed candidate."""
    fixed={"schema":"nova10.ocr-selected-raster-windows-qa.v1","source_sha256":SOURCE_SHA,
           "selected_page":2,"page_count":3,"dpi":200,"dimensions":[2000,850],
           "renderer_sha256":packaged.PDFIUM_DLL_SHA,"engine_sha256":engine_sha,
           "runtime_inventory_sha256":INVENTORY_SHA,"runtime_files":129,"guest_sha256":GUEST_SHA,
           "native_selected_render":"PASS","native_reusable_selected_host":"PASS","native_cancel_gate":"PASS",
           "no_image_before_release":"PASS","native_text_page_refused":"PASS",
           "native_range_refused":"PASS","separate_native_ocr":"PASS",
           "source_unchanged":True,"product_authority":False,"persisted":False}
    need(type(receipt) is dict and set(receipt)==set(fixed)|{"png_sha256","png_size","text_sha256"},
         "QA_SELECTED_RECEIPT_FIELDS")
    need(json.dumps({k:receipt[k] for k in fixed},sort_keys=True)==json.dumps(fixed,sort_keys=True),
         "QA_SELECTED_RECEIPT_BOUNDARY")
    need(type(engine_sha) is str and re.fullmatch(r"[a-f0-9]{64}",engine_sha) is not None
         and type(receipt["png_sha256"]) is str and re.fullmatch(r"[a-f0-9]{64}",receipt["png_sha256"]) is not None
         and type(receipt["png_size"]) is int and 34<=receipt["png_size"]<=contract.MAX_IMAGE,
         "QA_SELECTED_RECEIPT_IMAGE")
    lines=["OEM 9807289880","Türkçe: Ön kapı sağ çıtası","İngilizce: FRONT RIGHT DOOR TRIM"]
    text_hashes={digest((sep.join(lines)+suffix).encode("utf-8")) for sep in ("\n","\r\n")
                 for suffix in ("",sep)}
    need(type(receipt["text_sha256"]) is str and receipt["text_sha256"] in text_hashes,
         "QA_SELECTED_RECEIPT_TEXT")
    return True


def native_selected_raster(exe,tessdata,engine_sha,archive,archive_sha,source,tree):
    need(os.name=="nt","QA_SELECTED_WINDOWS_REQUIRED")
    with tempfile.TemporaryDirectory(prefix="nova10-selected-raster-") as td:
        parent=Path(td).resolve(strict=True)
        fixture=stage(parent,archive,archive_sha,source,tree)
        env=dict(os.environ,NOVA10_OCR_NATIVE_QA="selected-raster-only",
                 NOVA10_OCR_QA_RASTER_ROOT=str(parent),NOVA10_OCR_QA_ENGINE=str(exe),
                 NOVA10_OCR_QA_MODELS=str(tessdata),NOVA10_OCR_QA_ENGINE_SHA256=engine_sha)
        result=subprocess.run(["cargo","test","--locked","-p","nova10-runtime","--features",
                               "ocr-native-qa","--test","ocr_windows_custody",
                               "ocr_selected_raster::fixed_selected_pdf_native_custody",
                               "--","--ignored","--exact","--nocapture"],
                              cwd=ROOT,env=env,timeout=900,check=False,capture_output=True)
        if result.returncode!=0:
            _diagnose(result)
            raise RuntimeError("QA_SELECTED_NATIVE_TEST_FAILED")
        need(b"QA_OCR_REUSABLE_SELECTED_HOST_PASS" in result.stdout.splitlines()
         and b"QA_OCR_NATIVE_SELECTED_RASTER_PASS" in result.stdout.splitlines()
             and re.search(rb"(?m)^test result: ok\. 1 passed; 0 failed;",result.stdout) is not None,
             "QA_SELECTED_NATIVE_RECEIPT")
        receipt=verify_result(parent,fixture,engine_sha)
        need(digest(read(archive,64*1024*1024))==archive_sha,"QA_SELECTED_ARCHIVE_CHANGED")
        print("QA_OCR_NATIVE_SELECTED_RASTER_PASS")
        return receipt


def _diagnose(result):
    # Only fixed synthetic QA compiler/test coordinates and categories;
    # never dump worker output, file paths or source bytes.
    text=(result.stdout+result.stderr).decode("utf-8",errors="replace")
    print("QA_SELECTED_NATIVE_FAILED",result.returncode,
          "rust_codes",sorted(set(re.findall(r"error\[E[0-9]{4}\]",text))),
          "test_lines",sorted(set(re.findall(r"ocr_selected_raster\.rs:[0-9]+:[0-9]+",text))),
          "markers",sorted(set(re.findall(r"QA_SELECTED_[A-Z_]+",text))))
