# Dosya Yolu: REPO_ROOT/tools/test_pdf_document_contract.py
# Amac: PDF source/sayfa receipt ve OEM araması negatif kontroller.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import json
import unittest
from services.pdf_document_contract import (verify_pdf_receipt,find_exact_oem,PdfContractError)

SOURCE=b"%PDF-1.4\nsynthetic contract fixture"
SHA=hashlib.sha256(SOURCE).hexdigest()
TEXT1="OEM 9807289880; 19807289880 98072898801 A-123 a-123-4"
TEXT2="OEM 1610428480\nA-123 /A-123 ABCé9807289880 9807289880é"


def fixture():
    return {"ok":True,"schema":"nova10.pdf-text.v1","state":"partial_text",
            "source_sha256":SHA,"parser_version":"7.4.2","page_count":3,"text_pages":2,
            "ocr_performed":False,"pages":[{"page":1,"state":"text","text":TEXT1},
                                       {"page":2,"state":"text","text":TEXT2},
                                       {"page":3,"state":"no_extractable_text","text":" "}]}


def bind(obj=None):
    return verify_pdf_receipt(SOURCE,json.dumps(fixture() if obj is None else obj).encode())


class TestPdfContract(unittest.TestCase):
    def test_exact_source_pages_and_codes(self):
        receipt=bind(); self.assertEqual(receipt.sha256,SHA)
        self.assertEqual(receipt.text_pages,2)
        first=find_exact_oem(receipt,"9807289880")
        self.assertEqual([(p.page,p.matched_text) for p in first],[(1,"9807289880")])
        self.assertEqual(find_exact_oem(receipt,"1610428480")[0].page,2)
        self.assertEqual([p.page for p in find_exact_oem(receipt,"a-123")],[1,2])
        self.assertEqual(len(find_exact_oem(receipt,"a-123",limit=1)),1)
        self.assertEqual(find_exact_oem(receipt,"000000000"),())
    def test_source_bytes_not_substituted(self):
        with self.assertRaisesRegex(PdfContractError,"SOURCE"):
            verify_pdf_receipt(SOURCE+b"x",json.dumps(fixture()).encode())
    def test_state_and_provenance(self):
        for key,value in (("ocr_performed",True),("parser_version","0"),("page_count",True),
                          ("page_count",4),("text_pages",True),("state","text_extracted"),
                          ("source_sha256","f"*64),("ok",1)):
            with self.subTest(key=key),self.assertRaises(PdfContractError):
                obj=fixture();obj[key]=value;bind(obj)
    def test_extra_metadata_rejected(self):
        obj=fixture();obj["execute"]="untrusted document";self.assertRaises(PdfContractError,bind,obj)
    def test_duplicate_and_nonfinite(self):
        for wire in (b'{"ok":true,"ok":true}',b'{"x":NaN}',b'{"x":Infinity}'):
            with self.subTest(wire=wire),self.assertRaises(PdfContractError):
                verify_pdf_receipt(SOURCE,wire)
    def test_parse_errors(self):
        for wire in (b"",b"\xff",b"[]",b"{" , b"["*4000):
            with self.subTest(wire=wire[:20]),self.assertRaises(PdfContractError):
                verify_pdf_receipt(SOURCE,wire)
    def test_reorder_skip_or_duplicate(self):
        for pages in ([fixture()["pages"][1],fixture()["pages"][0],fixture()["pages"][2]],
                      [fixture()["pages"][0]]*3):
            with self.assertRaises(PdfContractError):
                obj=fixture();obj["pages"]=pages;bind(obj)
    def test_strict_text_and_limit(self):
        for text in ("A"*32769,"\x00","\u0081","\ud800"):
            with self.subTest(text=text[:10]),self.assertRaises(PdfContractError):
                obj=fixture();obj["pages"][0]["text"]=text;bind(obj)
    def test_aggregate_limit(self):
        obj=fixture();obj["page_count"]=17;obj["state"]="text_extracted";obj["text_pages"]=17
        obj["pages"]=[{"page":n,"text":"A"*32768,"state":"text"} for n in range(1,18)]
        self.assertRaisesRegex(PdfContractError,"TEXT_LIMIT",bind,obj)
    def test_no_text_and_no_ocr(self):
        obj=fixture();obj["page_count"]=1;obj["text_pages"]=0;obj["state"]="no_extractable_text"
        obj["pages"]=[{"page":1,"text":" ","state":"no_extractable_text"}]
        self.assertEqual(find_exact_oem(bind(obj),"9807289880"),())
    def test_query_validation(self):
        for query in ("AB","ABC","%9807289880","../foo1","A\n123",123,"A"*65,"A*123"," A123"):
            with self.subTest(query=query),self.assertRaises(PdfContractError):find_exact_oem(bind(),query)
        for limit in (0,51,True):
            with self.assertRaises(PdfContractError):find_exact_oem(bind(),"A-123",limit=limit)


if __name__=="__main__":
    unittest.main()
