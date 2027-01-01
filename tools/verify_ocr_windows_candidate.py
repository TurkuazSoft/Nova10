# Dosya Yolu: REPO_ROOT/tools/verify_ocr_windows_candidate.py
# Amac: Sabit raster PNG/PDF yerel Tesseract ve PDFium QA.
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sentetik kaynak; native product authority veya dagitim yok.
# Bagimli Oldugu Katman: QA Tool
"""Fixed synthetic OCR proof, not a product runtime or arbitrary file tool."""
import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from tools.verify_ocr_candidate import MODELS, REQUIRED_TEXT, need

FIXTURES=Path(__file__).resolve().parent/"ocr-qa"
SOURCE_HASHES={
    "synthetic-tr-en.png":"db6f93700c10ed732b176cae3f306247127e957f4b5fcf6e3d8e021959ed8f46",
    "synthetic-tr-en.pdf":"d9664e2e48d5bcf47adc6b9468163f2d3dd3c85764ac92732f9e646e4ef57992",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native_png_custody(exe, tessdata, engine_sha):
    """Run the explicit Rust custody test only for this exact CI-built engine."""
    env = dict(os.environ)
    env.update(
        NOVA10_OCR_NATIVE_QA="fixed-png-only",
        NOVA10_OCR_QA_ENGINE=str(exe),
        NOVA10_OCR_QA_MODELS=str(tessdata),
        NOVA10_OCR_QA_PNG=str(FIXTURES / "synthetic-tr-en.png"),
        NOVA10_OCR_QA_ENGINE_SHA256=engine_sha,
    )
    root = FIXTURES.parent.parent
    result = subprocess.run(
        ["cargo", "test", "--locked", "-p", "nova10-runtime", "--test",
         "ocr_windows_custody", "fixed_png_native_custody", "--",
         "--ignored", "--exact", "--nocapture"],
        cwd=root, env=env, timeout=900, check=False, capture_output=True,
    )
    if result.returncode != 0:
        # CI output contains only the fixed synthetic test/build diagnostics.
        print(result.stdout.decode("utf-8", errors="replace")[-12000:])
        print(result.stderr.decode("utf-8", errors="replace")[-12000:])
        raise RuntimeError("QA_OCR_NATIVE_CUSTODY_FAILED")
    need(b"QA_OCR_NATIVE_FIXED_PNG_CUSTODY_PASS" in result.stdout.splitlines()
         and re.search(rb"(?m)^test result: ok\. 1 passed; 0 failed;", result.stdout) is not None,
         "QA_OCR_NATIVE_RECEIPT")
    print("QA_OCR_NATIVE_FIXED_PNG_CUSTODY_PASS")


def native_verified_host(exe, tessdata, engine_sha):
    """Exercise the reusable (not product-admitted) Rust native byte host."""
    env = dict(os.environ, NOVA10_OCR_NATIVE_QA="verified-host-only",
               NOVA10_OCR_QA_ENGINE=str(exe), NOVA10_OCR_QA_MODELS=str(tessdata),
               NOVA10_OCR_QA_ENGINE_SHA256=engine_sha)
    result = subprocess.run(
        ["cargo", "test", "--locked", "-p", "nova10-runtime", "--features",
         "ocr-native-qa", "--test", "ocr_native_host", "verified_png_host_source_binding",
         "--", "--ignored", "--exact", "--nocapture"],
        cwd=FIXTURES.parent.parent, env=env, timeout=900, check=False, capture_output=True)
    if result.returncode != 0:
        print(result.stdout.decode("utf-8", errors="replace")[-12000:])
        print(result.stderr.decode("utf-8", errors="replace")[-12000:])
        raise RuntimeError("QA_OCR_VERIFIED_HOST_FAILED")
    need(b"QA_OCR_VERIFIED_PNG_HOST_PASS" in result.stdout.splitlines()
         and re.search(rb"(?m)^test result: ok\. 1 passed; 0 failed;", result.stdout) is not None,
         "QA_OCR_VERIFIED_HOST_RECEIPT")
    return {"status":"PASS", "source_binding":"PASS", "second_valid_png":"PASS",
            "pre_cancel":"PASS", "exact_tr_en_oem":"PASS", "product_authority":False}


def native_png_cancel(exe, tessdata, engine_sha):
    """Prove real owned OCR termination and a clean fresh-job restart."""
    env = dict(os.environ, NOVA10_OCR_NATIVE_QA="fixed-png-cancel",
               NOVA10_OCR_QA_ENGINE=str(exe), NOVA10_OCR_QA_MODELS=str(tessdata),
               NOVA10_OCR_QA_PNG=str(FIXTURES / "synthetic-tr-en.png"),
               NOVA10_OCR_QA_ENGINE_SHA256=engine_sha)
    result = subprocess.run(
        ["cargo", "test", "--locked", "-p", "nova10-runtime", "--test",
         "ocr_windows_custody", "fixed_png_native_cancel", "--",
         "--ignored", "--exact", "--nocapture"],
        cwd=FIXTURES.parent.parent, env=env, timeout=900, check=False,
        capture_output=True)
    if result.returncode != 0:
        print(result.stdout.decode("utf-8", errors="replace")[-12000:])
        print(result.stderr.decode("utf-8", errors="replace")[-12000:])
        raise RuntimeError("QA_OCR_NATIVE_CANCEL_FAILED")
    need(b"QA_OCR_NATIVE_FIXED_PNG_CANCEL_PASS" in result.stdout.splitlines()
         and re.search(rb"(?m)^test result: ok\. 1 passed; 0 failed;", result.stdout) is not None,
         "QA_OCR_NATIVE_CANCEL_RECEIPT")
    return {"active_process": "PASS", "job_exit": 79,
            "partial_output": "DISCARDED", "runtime_source_unchanged": "PASS",
            "fresh_job": "PASS", "scope": "fixed-png-incomplete-input"}


PDFIUM_WHEEL = {
    "filename": "pypdfium2-5.16.1-py3-none-win_amd64.whl",
    "url": "https://files.pythonhosted.org/packages/27/50/73023b28115d518e2e6a5b8f55e597bc6f64302bedc0fb80abb90fbe2e1c/pypdfium2-5.16.1-py3-none-win_amd64.whl",
    "size": 4294249,
    "sha256": "90e3484ee3eec10daddf2d1509e7d7bd06e845437b76941e870720633df13391",
}
PDFIUM_DLL_SHA = "8ce04d95762c702e1ca4ad22dc32cb3fbc196db80d77dfc9b5682059cb127eaa"


def accept_native_raster_receipt(result):
    if result.returncode != 0:
        print(result.stdout.decode("utf-8", errors="replace")[-12000:])
        print(result.stderr.decode("utf-8", errors="replace")[-12000:])
        raise RuntimeError("QA_OCR_NATIVE_RASTER_CUSTODY_FAILED")
    need(b"QA_OCR_NATIVE_FIXED_RASTER_CHAIN_PASS" in result.stdout.splitlines()
         and b"QA_OCR_NATIVE_FIXED_RASTER_CANCEL_PASS" in result.stdout.splitlines()
         and re.search(rb"(?m)^test result: ok\. 1 passed; 0 failed;", result.stdout) is not None,
         "QA_OCR_NATIVE_RASTER_RECEIPT")


def native_raster_custody(exe, tessdata, engine_sha, archive, source, tree):
    """Stage exact portable CPython and PDFium; launch two separate native guests."""
    from PIL import Image
    from tools.windows_qa_package import (pinned_inputs, obtain_inputs,
                                           extract_verified_zip, plain)
    root = FIXTURES.parent.parent
    cpython = pinned_inputs(root / "scripts/windows-qa-inputs.json")["cpython"]
    need(cpython["version"] == "3.14.11", "QA_RASTER_CPYTHON_PIN")
    with tempfile.TemporaryDirectory(prefix="nova10-raster-native-") as td:
        parent = Path(td).resolve(strict=True)
        need(plain(parent), "QA_RASTER_STAGE")
        downloads = obtain_inputs({"cpython": cpython, "pdfium": PDFIUM_WHEEL},
                                  parent / "downloads")
        runtime = parent / "runtime"
        extract_verified_zip(downloads["cpython"], runtime)
        extract_verified_zip(downloads["pdfium"], runtime, wheel=True)
        need(sha(runtime / "pypdfium2_raw/pdfium.dll") == PDFIUM_DLL_SHA,
             "QA_RASTER_DLL_PIN")
        with (runtime / "fixed_raster_guest.py").open("xb") as f:
            f.write((FIXTURES / "fixed_raster_guest.py").read_bytes())
        # Isolated portable interpreter; no global site, PATH or installed
        # Pillow dependency in the renderer guest.
        (runtime / "python314._pth").write_bytes(b"python314.zip\n.\n")
        # Reopen the portable renderer from the exact, independently pinned
        # archive into a second fresh stage. Native QA consumes this stage,
        # not the original download/extraction tree.
        from tools import build_ocr_runtime_raster as packaged
        package_receipt = packaged.build(runtime, archive, source, tree)
        parent = parent / "reopened"
        parent.mkdir()
        runtime = parent / "runtime"
        packaged.extract_verified(archive, package_receipt["archive_sha256"], source, tree, runtime)
        with (parent / "fixture.pdf").open("xb") as f:
            f.write((FIXTURES / "synthetic-tr-en.pdf").read_bytes())
        lines = []
        total = 0
        for path in sorted(runtime.rglob("*")):
            need(plain(path), "QA_RASTER_RUNTIME_REDIRECTED")
            if path.is_dir():
                continue
            need(path.is_file(), "QA_RASTER_RUNTIME_FILE")
            name = path.relative_to(runtime).as_posix()
            need(re.fullmatch(r"[A-Za-z0-9/._+-]{1,240}", name) is not None,
                 "QA_RASTER_RUNTIME_NAME")
            total += path.stat().st_size
            need(total <= 64 * 1024 * 1024 and len(lines) < 256,
                 "QA_RASTER_RUNTIME_LIMIT")
            lines.append(f"{sha(path)}\t{name}")
        inventory = ("\n".join(lines) + "\n").encode("ascii")
        need(len(inventory) <= 64 * 1024, "QA_RASTER_INVENTORY_LIMIT")
        with (parent / "inventory.tsv").open("xb") as f:
            f.write(inventory)
        env = dict(os.environ, NOVA10_OCR_NATIVE_QA="fixed-raster-only",
                   NOVA10_OCR_QA_RASTER_ROOT=str(parent),
                   NOVA10_OCR_QA_RASTER_INVENTORY_SHA=hashlib.sha256(inventory).hexdigest(),
                   NOVA10_OCR_QA_ENGINE=str(exe), NOVA10_OCR_QA_MODELS=str(tessdata),
                   NOVA10_OCR_QA_ENGINE_SHA256=engine_sha)
        result = subprocess.run(
            ["cargo", "test", "--locked", "-p", "nova10-runtime", "--test",
             "ocr_windows_custody", "fixed_pdf_raster_native_custody", "--",
             "--ignored", "--exact", "--nocapture"],
            cwd=root, env=env, timeout=900, check=False, capture_output=True)
        accept_native_raster_receipt(result)
        raster = parent / "raster.png"
        need(plain(raster) and 0 < raster.stat().st_size <= 8 * 1024 * 1024,
             "QA_RASTER_OUTPUT_LIMIT")
        with Image.open(raster) as image:
            need(image.format == "PNG" and image.size == (2000, 850) and image.mode == "RGB",
                 "QA_RASTER_OUTPUT_FORMAT")
            image.load()
        receipt = {"source_sha256": SOURCE_HASHES["synthetic-tr-en.pdf"],
                   "raster_sha256": sha(raster), "raster_bytes": raster.stat().st_size,
                   "pixels": 1_700_000, "page": 1,
                   "pdfium_sha256": PDFIUM_DLL_SHA, "pdfium_wheel_sha256": PDFIUM_WHEEL["sha256"],
                   "cpython_archive_sha256": cpython["sha256"],
                   "runtime_inventory_sha256": hashlib.sha256(inventory).hexdigest(),
                   "runtime_files": len(lines), "separate_native_ocr": "PASS",
                   "native_result_gate_cancel": "PASS", "cancel_job_exit": 79,
                   "no_image_after_cancel": "PASS", "cancel_scope": "post-render-pre-publication"}
        need(sha(archive) == package_receipt["archive_sha256"], "QA_RASTER_ARCHIVE_CHANGED")
        receipt["portable_renderer_candidate"] = {
            **package_receipt, "native_reopened_raster": "PASS",
            "distribution_ready": False, "product_authority": False}
        print("QA_OCR_NATIVE_FIXED_RASTER_CHAIN_PASS")
        return receipt


def verify(exe,tessdata,output,*,windows,expected_source=None,vcpkg_root=None):
    import pypdfium2 as pdfium
    from PIL import Image
    need(exe.is_absolute() and exe.is_file() and exe.resolve()==exe,"QA_OCR_ENGINE_PATH")
    need(tessdata.is_absolute() and tessdata.is_dir() and tessdata.resolve()==tessdata,"QA_OCR_MODELS_PATH")
    need(set(p.name for p in tessdata.iterdir())==set(MODELS),"QA_OCR_LANGUAGE_INVENTORY")
    for name,expected in MODELS.items():
        need(sha(tessdata/name)==expected,"QA_OCR_LANGUAGE_HASH")
    for name,expected in SOURCE_HASHES.items():
        need(sha(FIXTURES/name)==expected,"QA_OCR_FIXTURE_HASH")
    if windows:
        need(os.name=="nt","QA_OCR_WINDOWS_REQUIRED")
        need(type(expected_source) is str and re.fullmatch(r"[0-9a-f]{40}",expected_source) is not None,
             "QA_OCR_SOURCE_PIN")
        root=FIXTURES.parent.parent
        head,tree=subprocess.check_output(["git","rev-parse","HEAD","HEAD^{tree}"],cwd=root,timeout=10,text=True).split()
        need(head==expected_source,"QA_OCR_SOURCE_MISMATCH")
        need(vcpkg_root is not None and vcpkg_root.is_absolute(),"QA_OCR_VCPKG_PATH")
        vcpkg_pin=subprocess.check_output(["git","rev-parse","HEAD"],cwd=vcpkg_root,timeout=10,text=True).strip()
        need(vcpkg_pin=="76722a1eb383175d39e3e55a12ed675a64d3eb41","QA_OCR_VCPKG_PIN")
        need(version("pypdfium2")=="5.16.1" and version("Pillow")=="13.0.0","QA_OCR_RENDERER_VERSION")
        from tools.windows_qa_package import pe_imports
        imports=sorted(pe_imports(exe))
        # Static CRT and dependencies. No third-party install, DLL copy,
        # PATH fallback, or unrelated DLL loading. OS API sets are allowed.
        allowed={"kernel32.dll","user32.dll","advapi32.dll","gdi32.dll","shell32.dll",
                 "ole32.dll","oleaut32.dll","shlwapi.dll","ntdll.dll","bcrypt.dll",
                 "comdlg32.dll","version.dll","ws2_32.dll","msvcrt.dll","ucrtbase.dll",
                 "crypt32.dll","psapi.dll","normaliz.dll","secur32.dll"}
        need(all(i in allowed or i.startswith(("api-ms-win-","ext-ms-win-")) for i in imports),
             "QA_OCR_ENGINE_NON_SYSTEM_IMPORT")
    else:
        need(os.name=="posix","QA_OCR_LINUX_REFERENCE_REQUIRED")
        imports=[];head=tree=vcpkg_pin=None
    engine=subprocess.check_output([str(exe),"--version"],timeout=10,stderr=subprocess.DEVNULL).decode("utf-8").splitlines()[0]
    need(re.search(r"\b5\.5\.6\b" if windows else r"\b5\.5\.0\b",engine) is not None,
         "QA_OCR_ENGINE_VERSION")
    with tempfile.TemporaryDirectory(prefix="nova10-ocr-fixed-") as td:
        root=Path(td)
        doc=pdfium.PdfDocument((FIXTURES/"synthetic-tr-en.pdf").read_bytes())
        try:
            need(len(doc)==1,"QA_OCR_PDF_PAGE_COUNT")
            page=doc[0]
            try:
                text=page.get_textpage()
                try:need(not text.get_text_range().strip(),"QA_OCR_PDF_NOT_RASTER_ONLY")
                finally:text.close()
                bitmap=page.render(scale=200/72)
                try:
                    image=bitmap.to_pil()
                    need(image.width*image.height<=2_000_000,"QA_OCR_RASTER_LIMIT")
                    image.save(root/"raster.png")
                finally:bitmap.close()
            finally:page.close()
        finally:doc.close()
        fixture_images=(FIXTURES/"synthetic-tr-en.png",root/"raster.png")
        for source in fixture_images:
            with Image.open(source) as image:
                need(image.width*image.height<=2_000_000,"QA_OCR_IMAGE_LIMIT")
            result=subprocess.check_output([str(exe),str(source),"stdout","--tessdata-dir",
                str(tessdata),"-l","tur+eng","--psm","6"],timeout=30,stderr=subprocess.DEVNULL,cwd=root)
            need(len(result)<=8192,"QA_OCR_OUTPUT_LIMIT")
            decoded=result.decode("utf-8")
            need(all(line in decoded for line in REQUIRED_TEXT),"QA_OCR_SYNTHETIC_MISMATCH")
    engine_sha=sha(exe)
    raster_receipt = None
    cancel_receipt = None
    if windows:
        native_png_custody(exe,tessdata,engine_sha)
        raster_receipt = native_raster_custody(
            exe,tessdata,engine_sha,output.parent/"ocr-raster-runtime-qa.zip",head,tree)
        cancel_receipt = native_png_cancel(exe,tessdata,engine_sha)
        need(sha(exe)==engine_sha,"QA_OCR_ENGINE_CHANGED")
    receipt={"schema":"nova10.ocr-fixed-qa.v1","platform":"windows-x64" if windows else "linux-dev",
             "source_commit":head,"source_tree":tree,"vcpkg_commit":vcpkg_pin,
             "engine_version":engine,"engine_sha256":engine_sha,"pe_imports":imports,
             "renderer":version("pypdfium2"),"pillow":version("Pillow"),
             "sources":SOURCE_HASHES,"language_sha256":MODELS,
             "fixed_png":"PASS","fixed_raster_pdf":"PASS","exact_tr_en_oem":"PASS",
             "qa_only":True,"native_isolation":"FIXED_PNG_PASS" if windows else "NOT_RUN",
             "native_png_custody":"PASS" if windows else "NOT_RUN",
             "native_pdf_raster_custody":"PASS" if raster_receipt is not None else "NOT_RUN",
             "native_pdf_raster_receipt":raster_receipt,
             "native_png_cancel":"PASS" if cancel_receipt is not None else "NOT_RUN",
             "native_png_cancel_receipt":cancel_receipt,
             "native_cancel_revoke":"NOT_RUN",
             "product_authority":False,"release_authorized":False}
    if windows:
        # Build and reopen the actual pinned OCR runtime, then execute the
        # existing isolated native proof from its verified extracted bytes.
        # This is an independent QA payload, not an installed product.
        from tools import build_ocr_runtime as runtime
        from tools.windows_qa_package import obtain_inputs
        with tempfile.TemporaryDirectory(prefix="nova10-ocr-package-") as td:
            stage = Path(td).resolve()
            license_file = obtain_inputs({"license": runtime.LICENSE_INPUT}, stage/"inputs")["license"]
            installed = vcpkg_root.parent/"installed"
            archive = output.parent/"ocr-runtime-qa.zip"
            r = runtime.build(exe, tessdata, installed/"x64-windows-static/share",
                              installed/"vcpkg/status", license_file, archive, head, tree, engine_sha)
            _, payload = runtime.verify_archive(archive, r["archive_sha256"], head, tree, engine_sha)
            extracted = stage/"runtime"
            extracted.mkdir()
            for name, data in payload.items():
                target = extracted/name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as f:
                    f.write(data)
            native_png_custody(extracted/"tesseract.exe", extracted/"tessdata", engine_sha)
            receipt["native_verified_host"] = native_verified_host(
                extracted/"tesseract.exe", extracted/"tessdata", engine_sha)
            from tools.verify_ocr_selected_raster_windows import native_selected_raster
            raster_archive=output.parent/"ocr-raster-runtime-qa.zip"
            raster_sha=raster_receipt["portable_renderer_candidate"]["archive_sha256"]
            receipt["native_selected_pdf_raster_receipt"]=native_selected_raster(
                extracted/"tesseract.exe",extracted/"tessdata",engine_sha,raster_archive,raster_sha,head,tree)
            receipt["native_selected_pdf_raster"]="PASS"
            need(sha(archive)==r["archive_sha256"], "QA_OCR_RUNTIME_ARCHIVE_CHANGED")
            receipt["portable_engine_candidate"] = {**r, "native_reopened_png":"PASS",
                "distribution_ready":False, "product_authority":False}
    with output.open("x",encoding="utf-8",newline="\n") as f:
        json.dump(receipt,f,sort_keys=True,ensure_ascii=False,indent=2)
    print("QA_OCR_FIXED_IMAGE_AND_RASTER_PASS",receipt["platform"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tesseract",type=Path,required=True)
    p.add_argument("--tessdata",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--windows",action="store_true")
    p.add_argument("--expected-source")
    p.add_argument("--vcpkg-root",type=Path)
    a=p.parse_args()
    verify(a.tesseract.resolve(),a.tessdata.resolve(),a.receipt.resolve(),windows=a.windows,expected_source=a.expected_source,vcpkg_root=a.vcpkg_root.resolve() if a.vcpkg_root else None)
