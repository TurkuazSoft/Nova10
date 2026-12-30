# Dosya Yolu: REPO_ROOT/tools/test_pdf_packaged_bridge.py
# Amac: PDF paket transport çerçevesi, digest ve strict receipt testleri.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import json
import unittest

from tools.test_pdf_document_contract import SOURCE,fixture
from tools.verify_pdf_packaged_bridge import MAGIC,packet,verify_ready,decode_receipt


class PdfBridgeFrames(unittest.TestCase):
    def test_packet_exact_source_and_digest(self):
        raw=packet(SOURCE)
        self.assertTrue(raw.startswith(MAGIC))
        off=len(MAGIC)
        self.assertEqual(raw[off:off+64],hashlib.sha256(SOURCE).hexdigest().encode("ascii"))
        self.assertEqual(int.from_bytes(raw[off+64:off+68],"big"),len(SOURCE))
        self.assertEqual(raw[off+68:],SOURCE)

    def test_ready_bound_to_exact_source(self):
        sha=hashlib.sha256(SOURCE).hexdigest().encode("ascii")
        verify_ready(b"NOVA10_PDF_READY_V1 sha="+sha+b"\r\n",sha)
        for bad in (b"",b"NOVA10_PDF_READY_V1 sha="+b"0"*64+b"\n",
                    b"NOVA10_PDF_READY_V1 sha="+sha+b"\nextra"):
            with self.assertRaisesRegex(RuntimeError,"READY"):verify_ready(bad,sha)

    def test_receipt_exact_and_refuses_trailing(self):
        sha=hashlib.sha256(SOURCE).hexdigest()
        frame=json.dumps(fixture()).encode()
        raw=f"NOVA10_PDF_RECEIPT_V1 sha={sha} length={len(frame)}\n".encode()+frame
        self.assertEqual(decode_receipt(SOURCE,raw,b"").sha256,sha)
        for bad in (raw+b"x",raw.replace(sha.encode(),b"0"*64,1),raw[:-1],b"bad"):
            with self.assertRaises(RuntimeError):decode_receipt(SOURCE,bad,b"")
        with self.assertRaisesRegex(RuntimeError,"OUTPUT"):decode_receipt(SOURCE,raw,b"unexpected")

    def test_receipt_internal_source_mismatch_denied(self):
        sha=hashlib.sha256(SOURCE).hexdigest()
        wrong=fixture();wrong["source_sha256"]="0"*64
        frame=json.dumps(wrong).encode()
        raw=f"NOVA10_PDF_RECEIPT_V1 sha={sha} length={len(frame)}\n".encode()+frame
        with self.assertRaisesRegex(ValueError,"SOURCE"):decode_receipt(SOURCE,raw,b"")


if __name__=="__main__":
    unittest.main()
