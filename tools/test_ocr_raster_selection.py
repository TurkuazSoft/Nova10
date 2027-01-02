# Dosya Yolu: REPO_ROOT/tools/test_ocr_raster_selection.py
# Amac: PDF sayfa seciminden OCR'a kaynak zinciri ve negatif kontroller.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

from services import ocr_raster_contract as contract
from services.ocr_preview_contract import digest
from tools.verify_pdf_text_qa import pdf_fixture

ROOT = Path(__file__).resolve().parent / "ocr-qa"
SOURCE = (ROOT/"synthetic-tr-en.pdf").read_bytes()
SHA = digest(SOURCE)
sys.path.insert(0, str(ROOT))
try:
    import selected_raster_guest as guest
finally:
    sys.path.remove(str(ROOT))


def mixed_pdf():
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    w.add_page(PdfReader(io.BytesIO(pdf_fixture(["SOURCE TEXT"],compressed=False))).pages[0])
    w.add_page(PdfReader(io.BytesIO(SOURCE)).pages[0])
    w.add_blank_page(width=612,height=792)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def run(frame, release=b"G"):
    return subprocess.run([sys.executable,"-B",str(ROOT/"selected_raster_guest.py")],
                          input=frame+release,capture_output=True,timeout=20)


class RasterSelectionTests(unittest.TestCase):
    def test_request_and_preflight_limits(self):
        sel, frame = contract.request_frame(SOURCE,SHA,1)
        self.assertEqual(guest.read_request(io.BytesIO(frame)),(1,bytes.fromhex(SHA),SOURCE))
        self.assertEqual(sel.page,1)
        for page in (0,101,True,1.0):
            with self.subTest(page=page), self.assertRaises(contract.RasterContractError):
                contract.request_frame(SOURCE,SHA,page)
        with self.assertRaises(contract.RasterContractError):
            contract.request_frame(SOURCE,"0"*64,1)
        for bad in (frame[:20],frame[:-1],frame[:-1]+b"X",b"X"+frame[1:]):
            with self.assertRaises(ValueError):
                guest.read_request(io.BytesIO(bad))
        for dimensions in ((0,1),(float("inf"),1),(10000,10000)):
            with self.assertRaises(ValueError):
                guest.select_dimensions(*dimensions)
        dpi,w,h=guest.select_dimensions(612,792)
        self.assertLess(dpi,200)
        self.assertLessEqual(w*h,contract.MAX_PIXELS)

    def test_receipt_binding_and_ocr_provenance(self):
        from fixed_raster_guest import rgb_png
        png = rgb_png(1,1,4,b"\x01\x02\x03\x00")
        sel,_ = contract.request_frame(SOURCE,SHA,1)
        row=[b"N10P1",bytes.fromhex(SHA),1,1,1,1,200,len(png),hashlib.sha256(png).digest()]
        ready=contract.verify_ready(sel,contract.READY.pack(*row))
        self.assertEqual(contract.verify_raster(ready,png),ready.png)
        for index,value in ((0,b"BAD!!"),(1,bytes(32)),(2,2),(3,101),(4,5000),(6,99),(7,0)):
            changed=row.copy();changed[index]=value
            with self.assertRaises(contract.RasterContractError):
                contract.verify_ready(sel,contract.READY.pack(*changed))
        for bad in (png[:-1],png[:-1]+b"X"):
            with self.assertRaises(ValueError):
                contract.verify_raster(ready,bad)
        engine,renderer="1"*64,"2"*64
        wire=json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":digest(png),
                         "engine_sha256":engine,"width":1,"height":1,"text":"Örnek"}).encode()
        out=contract.verify_raster_preview(ready,png,wire,engine,renderer)
        self.assertEqual(out["source_sha256"],SHA)
        self.assertEqual(out["raster"]["sha256"],digest(png))
        self.assertEqual(out["raster"]["renderer_sha256"],renderer)
        self.assertFalse(out["verified"] or out["persisted"])
        self.assertIsNone(out["confidence"])
        with self.assertRaises(ValueError):
            contract.verify_raster_preview(ready,png,wire,engine,"invalid")

    @unittest.skipUnless(importlib.util.find_spec("pypdfium2") and importlib.util.find_spec("pypdf"),
                         "explicit real PDFium and fixture builder")
    def test_actual_multi_page_selection_and_release(self):
        data=mixed_pdf()
        sha=digest(data)
        sel,frame=contract.request_frame(data,sha,2)
        done=run(frame)
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertEqual(done.stderr,b"")
        header=done.stdout[:contract.READY.size]
        ready=contract.verify_ready(sel,header)
        png=done.stdout[contract.READY.size:]
        self.assertEqual(ready.page_count,3)
        self.assertEqual(ready.dpi,200)
        self.assertEqual((ready.png.width,ready.png.height),(2000,850))
        self.assertEqual(contract.verify_raster(ready,png),ready.png)
        # Native result is identical to the existing one-page fixed scan.
        one=guest.render_selected(SOURCE,1)[-1]
        self.assertEqual(one,png)
        for release in (b"",b"C",b"X"):
            rejected=run(frame,release)
            self.assertEqual(rejected.returncode,64)
            self.assertEqual(rejected.stdout,header)
        for bad_page in (1,4):
            _,wrong=contract.request_frame(data,sha,bad_page)
            rejected=run(wrong)
            self.assertEqual(rejected.returncode,64)
            self.assertEqual(rejected.stdout,b"")
        other,other_frame=contract.request_frame(data,sha,3)
        different=run(other_frame)
        self.assertEqual(different.returncode,0)
        other_ready=contract.verify_ready(other,different.stdout[:contract.READY.size])
        self.assertLess(other_ready.dpi,200)
        self.assertNotEqual(other_ready.png.sha256,ready.png.sha256)
        contract.verify_raster(other_ready,different.stdout[contract.READY.size:])
        with self.assertRaises(contract.RasterContractError):
            contract.verify_ready(sel,different.stdout[:contract.READY.size])
        self.assertEqual(digest(data),sha)

    @unittest.skipUnless(importlib.util.find_spec("pypdfium2") and importlib.util.find_spec("pypdf"),
                         "explicit real PDFium and fixture builder")
    def test_encrypted_and_oversized_page_rejected(self):
        from pypdf import PdfWriter
        for password in ("synthetic-password","",None):
            w=PdfWriter()
            w.add_blank_page(width=612 if password is not None else 10000,
                             height=792 if password is not None else 10000)
            if password is not None:w.encrypt(password)
            out=io.BytesIO();w.write(out);data=out.getvalue()
            _,frame=contract.request_frame(data,digest(data),1)
            result=run(frame)
            self.assertEqual(result.returncode,64)
            self.assertEqual(result.stdout,b"")
        too_many=pdf_fixture([None]*101,compressed=False)
        _,frame=contract.request_frame(too_many,digest(too_many),1)
        result=run(frame)
        self.assertEqual(result.returncode,64)
        self.assertEqual(result.stdout,b"")


if __name__=="__main__":
    unittest.main()
