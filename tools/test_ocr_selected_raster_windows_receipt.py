# Dosya Yolu: REPO_ROOT/tools/test_ocr_selected_raster_windows_receipt.py
# Amac: Native selected raster sonucunun sabit baglam ve kabul sinirlari.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import unittest
from tools import verify_ocr_selected_raster_windows as native
from tools.build_ocr_runtime_raster import PDFIUM_DLL_SHA

ENGINE="1"*64


def receipt():
    return {"schema":"nova10.ocr-selected-raster-windows-qa.v1",
            "source_sha256":native.SOURCE_SHA,"selected_page":2,"page_count":3,"dpi":200,
            "dimensions":[2000,850],"renderer_sha256":PDFIUM_DLL_SHA,"engine_sha256":ENGINE,
            "runtime_inventory_sha256":native.INVENTORY_SHA,"runtime_files":129,
            "guest_sha256":native.GUEST_SHA,"native_selected_render":"PASS","native_reusable_selected_host":"PASS","native_cancel_gate":"PASS",
            "no_image_before_release":"PASS","native_text_page_refused":"PASS","native_range_refused":"PASS",
            "separate_native_ocr":"PASS","source_unchanged":True,"product_authority":False,"persisted":False,
            "png_sha256":"2"*64,"png_size":37404,
            "text_sha256":"94f5fc5b21f72e74482bef3b879dce7953022635552f2b736292e410adbd470f"}


class SelectedNativeReceiptTests(unittest.TestCase):
    def test_fixture_guest_pin(self):
        fixture=(native.FIXTURES/"synthetic-selected-pages.pdf").read_bytes()
        self.assertEqual(len(fixture),18579)
        self.assertEqual(hashlib.sha256(fixture).hexdigest(),native.SOURCE_SHA)
        self.assertEqual(native.digest((native.FIXTURES/"selected_raster_guest.py").read_bytes()),native.GUEST_SHA)

    def test_strict_receipt(self):
        self.assertTrue(native.validate_receipt(receipt(),ENGINE))
        for changed in ({"native_reusable_selected_host":"NOT_RUN"},{"native_cancel_gate":"NOT_RUN"},{"source_unchanged":1},
                        {"product_authority":True},{"persisted":True},{"selected_page":1},
                        {"page_count":True},{"runtime_files":128},{"png_size":True},
                        {"png_sha256":"bad"},{"text_sha256":"0"*64},{"engine_sha256":"3"*64},
                        {"extra":"unexpected"}):
            with self.subTest(changed=changed),self.assertRaises(RuntimeError):
                native.validate_receipt(receipt()|changed,ENGINE)

    def test_text_crlf_is_exact_fixture(self):
        r=receipt()
        r["text_sha256"]=native.digest("OEM 9807289880\r\nTürkçe: Ön kapı sağ çıtası\r\nİngilizce: FRONT RIGHT DOOR TRIM\r\n".encode())
        self.assertTrue(native.validate_receipt(r,ENGINE))


if __name__=="__main__":
    unittest.main()
