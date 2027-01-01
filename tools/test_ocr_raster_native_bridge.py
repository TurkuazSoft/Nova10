# Dosya Yolu: REPO_ROOT/tools/test_ocr_raster_native_bridge.py
# Amac: Secili raster native wire, bound source and cancellation regression.
# Modul - Python Test | BURAK DEV STANDARD
# Version: 0.1.0
# Aciklama: Real subprocess synthetic transport; native CI separate.
# Bagimli Oldugu Katman: OCR Raster Native Bridge
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
import struct
import zlib

from services import ocr_raster_contract as contract
from services.ocr_raster_native_bridge import (InstalledRasterCandidate,
    RasterBridgeError, decode, exchange, packet)

SOURCE=b"%PDF-1.7 fixed synthetic transport"
SHA=hashlib.sha256(SOURCE).hexdigest()
SELECTION,_=contract.request_frame(SOURCE,SHA,2)

def chunk(kind,body):
    return struct.pack(">I",len(body))+kind+body+struct.pack(">I",zlib.crc32(kind+body))

PNG=(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
     +chunk(b"IDAT",zlib.compress(b"\x00\x01\x02\x03"))+chunk(b"IEND",b""))
HEADER=contract.READY.pack(b"N10P1",bytes.fromhex(SHA),2,3,1,1,200,len(PNG),hashlib.sha256(PNG).digest())

class RasterBridgeTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name).resolve()
        self.cancel=Event()

    def peer(self,mode):
        code=f"""import hashlib,sys
from pathlib import Path
i=sys.stdin.buffer;o=sys.stdout.buffer
h=i.read(45);size=int.from_bytes(h[9:13],'big');data=i.read(size)
assert h[:5]==b'N10R1' and int.from_bytes(h[5:9],'big')==2 and hashlib.sha256(data).digest()==h[13:]
o.write(b'NOVA10_RASTER_READY_V1 sha='+hashlib.sha256(data).hexdigest().encode()+b'\\n');o.flush()
assert i.read(1)==b'G'
Path({str(self.root/'granted')!r}).write_text('yes')
if {mode!r}=='cancel':
    assert i.read(1)==b'C'
    Path({str(self.root/'cancelled')!r}).write_text('yes')
    sys.exit(1)
o.write({HEADER!r}+({PNG!r} if {mode!r}=='success' else {PNG[:-1]+b'X'!r}));o.flush()
"""
        return subprocess.Popen([sys.executable,"-I","-B","-c",code],cwd=self.root,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

    def test_exact_and_wrong_receipt(self):
        proc=self.peer("success")
        self.assertEqual(exchange(proc,SOURCE,SELECTION,self.cancel,lambda:True,deadline=5),(HEADER,PNG))
        proc=self.peer("wrong")
        with self.assertRaisesRegex(RasterBridgeError,"RECEIPT"):
            exchange(proc,SOURCE,SELECTION,self.cancel,lambda:True,deadline=5)
        self.assertIsNotNone(proc.poll())
        for raw,errors in ((HEADER+PNG+b"x",b""),(HEADER+PNG,b"unexpected")):
            with self.assertRaises(RasterBridgeError):
                decode(SOURCE,SELECTION,SHA.encode(),raw,errors)

    def test_revoke_after_ready(self):
        proc=self.peer("cancel")
        with self.assertRaisesRegex(RasterBridgeError,"CANCELLED"):
            exchange(proc,SOURCE,SELECTION,self.cancel,lambda:not (self.root/"granted").exists(),deadline=5)
        self.assertIsNotNone(proc.poll())
        self.assertTrue((self.root/"cancelled").is_file())

    def test_packet_and_denied_spawn(self):
        bridge=InstalledRasterCandidate(self.root)
        with self.assertRaisesRegex(RasterBridgeError,"CANCELLED"):
            bridge.rasterize(SOURCE,SELECTION,self.cancel,lambda:False)
        with self.assertRaisesRegex(RasterBridgeError,"SOURCE"):
            packet(SOURCE+b"!",SELECTION)
        self.assertFalse(bridge.status())

if __name__=="__main__":unittest.main()
