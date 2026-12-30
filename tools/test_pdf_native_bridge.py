# Dosya Yolu: REPO_ROOT/tools/test_pdf_native_bridge.py
# Amac: PDF native owner transport, deadline ve permission revocation fixture.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from services.pdf_native_bridge import (
    _exchange_process,InstalledPdfCandidate,PdfBridgeError,source_packet,
)
from services.pdf_document_contract import verify_pdf_receipt
from tools.test_pdf_document_contract import SOURCE,fixture


class PdfNativeTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.cancel=threading.Event()

    def peer(self,mode):
        frame=json.dumps(fixture()).encode()
        # Fixed local protocol test double, not an actual PDF parser.
        code=f"""import hashlib,sys
from pathlib import Path
i=sys.stdin.buffer;o=sys.stdout.buffer
assert i.read(len(b'NOVA10_PDF_OWNER_V1\\n'))==b'NOVA10_PDF_OWNER_V1\\n'
sha=i.read(64); size=int.from_bytes(i.read(4),'big'); data=i.read(size)
assert hashlib.sha256(data).hexdigest().encode()==sha
o.write(b'NOVA10_PDF_READY_V1 sha='+sha+b'\\n');o.flush()
assert i.read(1)==b'G'
Path({str(self.root/'granted')!r}).write_text('yes')
if {mode!r}=='cancel':
    assert i.read(1)==b'C'
    Path({str(self.root/'cancelled')!r}).write_text('yes')
    sys.exit(1)
frame={frame!r}
if {mode!r}=='bad': sha=b'0'*64
o.write(b'NOVA10_PDF_RECEIPT_V1 sha='+sha+b' length='+str(len(frame)).encode()+b'\\n'+frame);o.flush()
"""
        return subprocess.Popen([sys.executable,"-I","-B","-c",code],cwd=self.root,
                                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

    def test_actual_fixture_process_transport(self):
        proc=self.peer("good")
        frame=_exchange_process(proc,SOURCE,self.cancel,lambda:True,deadline=5)
        self.assertEqual(verify_pdf_receipt(SOURCE,frame).sha256,hashlib.sha256(SOURCE).hexdigest())
        self.assertEqual(proc.poll(),0)
        self.assertTrue((self.root/"granted").is_file())

    def test_wrong_receipt_digest_rejected(self):
        proc=self.peer("bad")
        with self.assertRaisesRegex(PdfBridgeError,"FRAME"):
            _exchange_process(proc,SOURCE,self.cancel,lambda:True,deadline=5)
        self.assertIsNotNone(proc.poll())

    def test_permission_revocation_after_gate_cancels_and_reaps(self):
        proc=self.peer("cancel")
        def allowed():
            return not (self.root/"granted").exists()
        with self.assertRaisesRegex(PdfBridgeError,"CANCELLED"):
            _exchange_process(proc,SOURCE,self.cancel,allowed,deadline=5)
        self.assertIsNotNone(proc.poll())
        self.assertTrue((self.root/"cancelled").is_file())

    def test_permission_and_invalid_pdf_denied_before_spawn(self):
        bridge=InstalledPdfCandidate(self.root)
        with self.assertRaisesRegex(PdfBridgeError,"CANCELLED"):
            bridge.extract(SOURCE,self.cancel,lambda:False)
        self.cancel.set()
        with self.assertRaisesRegex(PdfBridgeError,"CANCELLED"):
            bridge.extract(SOURCE,self.cancel,lambda:True)
        with self.assertRaisesRegex(PdfBridgeError,"SOURCE"):source_packet(b"x")


if __name__=="__main__":
    unittest.main()
