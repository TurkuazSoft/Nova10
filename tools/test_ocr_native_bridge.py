# Dosya Yolu: REPO_ROOT/tools/test_ocr_native_bridge.py
# Amac: Secili PNG protokolu, gercek subprocess ve iptal regresyonu.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from services.ocr_native_bridge import (ENGINE, InstalledOcrCandidate, OcrBridgeError,
                                       exchange, source_packet, decode)
from services.ocr_preview_contract import verify_png,verify_preview
from tools.verify_postgresql_ocr_preview import PNG,SOURCE_SHA,TEXT


class OcrTransportTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.cancel=Event()

    def peer(self,mode):
        # Real owned process, deliberately synthetic renderer. Only actual
        # Windows CI may certify native engine behavior.
        code=f"""import hashlib,sys
from pathlib import Path
i=sys.stdin.buffer;o=sys.stdout.buffer
assert i.read(len(b'NOVA10_OCR_OWNER_V1\\n'))==b'NOVA10_OCR_OWNER_V1\\n'
sha=i.read(64); size=int.from_bytes(i.read(4),'big'); source=i.read(size)
assert hashlib.sha256(source).hexdigest().encode()==sha
o.write(b'NOVA10_OCR_READY_V1 sha='+sha+b'\\n');o.flush()
assert i.read(1)==b'G'
Path({str(self.root/'granted')!r}).write_text('yes')
if {mode!r}=='cancel':
    assert i.read(1)==b'C'
    Path({str(self.root/'cancelled')!r}).write_text('yes')
    sys.exit(1)
engine={ENGINE.encode()!r}
if {mode!r}=='wrong':engine=b'0'*64
body={TEXT.encode()!r}
o.write(b'NOVA10_OCR_RECEIPT_V1 sha='+sha+b' engine='+engine+b' width=2000 height=850 length='+str(len(body)).encode()+b'\\n'+body);o.flush()
"""
        return subprocess.Popen([sys.executable,"-I","-B","-c",code],cwd=self.root,
                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

    def test_exact_receipt(self):
        proc=self.peer("success")
        wire=exchange(proc,PNG,self.cancel,lambda:True,deadline=5)
        result=verify_preview(verify_png(PNG,SOURCE_SHA),wire,ENGINE)
        self.assertEqual(result["text"],TEXT)
        self.assertFalse(result["verified"])
        self.assertEqual(proc.poll(),0)

    def test_wrong_engine_and_shape(self):
        proc=self.peer("wrong")
        with self.assertRaisesRegex(OcrBridgeError,"FRAME"):
            exchange(proc,PNG,self.cancel,lambda:True,deadline=5)
        self.assertIsNotNone(proc.poll())
        body=TEXT.encode()
        sha=SOURCE_SHA.encode()
        head=(f"NOVA10_OCR_RECEIPT_V1 sha={SOURCE_SHA} engine={ENGINE} width=2001 height=850 length={len(body)}\n").encode()
        with self.assertRaisesRegex(OcrBridgeError,"RECEIPT"):
            decode(PNG,sha,head+body,b"")

    def test_revoke_after_ready(self):
        proc=self.peer("cancel")
        with self.assertRaisesRegex(OcrBridgeError,"CANCELLED"):
            exchange(proc,PNG,self.cancel,lambda:not (self.root/"granted").exists(),deadline=5)
        self.assertIsNotNone(proc.poll())
        self.assertTrue((self.root/"cancelled").is_file())

    def test_denied_before_spawn(self):
        bridge=InstalledOcrCandidate(self.root)
        with self.assertRaisesRegex(OcrBridgeError,"CANCELLED"):
            bridge.recognize(PNG,self.cancel,lambda:False)
        with self.assertRaisesRegex(OcrBridgeError,"SOURCE"):
            source_packet(b"invalid")
        packet,sha=source_packet(PNG)
        self.assertEqual(sha,SOURCE_SHA.encode())
        self.assertTrue(packet.endswith(PNG))
        self.assertFalse(bridge.status())


if __name__=="__main__":unittest.main()
