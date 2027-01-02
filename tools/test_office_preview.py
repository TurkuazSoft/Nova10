# Dosya Yolu: REPO_ROOT/tools/test_office_preview.py
# Amac: Gerçek OOXML baytları ve sınırlı önizleme güvenlik regresyonları
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import io
import unittest
import zipfile

from services.office_preview import (preview_office,MAX_EXPANDED,MAX_OFFICE_BYTES,MAX_STRING,
                                     W,S,R,P,REL_WORKSHEET)


def fixture_members(kind):
    main="/word/document.xml" if kind=="docx" else "/xl/workbook.xml"
    ctype=("application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml" if kind=="docx"
           else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    types=(f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
           f'<Override PartName="{main}" ContentType="{ctype}"/></Types>')
    if kind=="docx":
        return {"[Content_Types].xml":types,"word/document.xml":(
             f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:p><w:r><w:t>OEM 9807289880</w:t></w:r></w:p>'
             '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Ön kapı sağ çıtası</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
             '</w:body></w:document>')}
    return {"[Content_Types].xml":types,
        "xl/workbook.xml":(f'<workbook xmlns="{S[1:-1]}" xmlns:r="{R[1:-1]}"><sheets>'
             '<sheet name="Parça" sheetId="1" r:id="rId1"/><sheet name="Gizli" sheetId="2" r:id="rId2" state="hidden"/>'
             '</sheets></workbook>'),
        "xl/_rels/workbook.xml.rels":(f'<Relationships xmlns="{P[1:-1]}">'
             f'<Relationship Id="rId1" Type="{REL_WORKSHEET}" Target="worksheets/sheet1.xml"/>'
             f'<Relationship Id="rId2" Type="{REL_WORKSHEET}" Target="/xl/worksheets/sheet2.xml"/></Relationships>'),
        "xl/sharedStrings.xml":(f'<sst xmlns="{S[1:-1]}"><si><t>0012345</t></si>'
             '<si><r><t>Ön kapı</t></r><r><t> sağ çıtası</t></r></si></sst>'),
        "xl/worksheets/sheet1.xml":(f'<worksheet xmlns="{S[1:-1]}"><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
             '<c r="C1" t="inlineStr"><is><t>9807289880</t></is></c><c r="D1"><v>0</v></c>'
             '<c r="E1"><f>WEBSERVICE("https://invalid.example/")</f><v>999</v></c></row>'
             '</sheetData></worksheet>'),
        "xl/worksheets/sheet2.xml":f'<worksheet xmlns="{S[1:-1]}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>PRIVATE_HIDDEN</t></is></c></row></sheetData></worksheet>'}


def office_fixture(kind, changes=None, drop=()):
    members=fixture_members(kind)
    members.update(changes or {})
    for name in drop:members.pop(name,None)
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,value in members.items():z.writestr(name,value)
    return buffer.getvalue()


def parse(source,kind):
    return preview_office(source,kind=kind,expected_sha256=hashlib.sha256(source).hexdigest())


class OfficePreviewTests(unittest.TestCase):
    def test_word_main_text_table_and_exact_source(self):
        source=office_fixture("docx")
        result=parse(source,"docx")
        self.assertEqual(result["text"],"OEM 9807289880\nÖn kapı sağ çıtası")
        self.assertEqual(result["source_sha256"],hashlib.sha256(source).hexdigest())
        self.assertEqual(result["lines"],2)
        self.assertTrue(result["preview_only"])
        self.assertFalse(result["stored"])
        self.assertEqual(result["formula_cells"],0)

    def test_excel_order_exact_text_raw_value_and_formula_refused(self):
        result=parse(office_fixture("xlsx"),"xlsx")
        self.assertEqual(result["text"],"[Parça]\nA1: 0012345\nB1: Ön kapı sağ çıtası\nC1: 9807289880\nD1: 0\nE1: [formül; hesaplanmadı]")
        self.assertEqual(result["formula_cells"],1)
        for value in ("PRIVATE_HIDDEN","WEBSERVICE","999","invalid.example"):
            self.assertNotIn(value,result["text"])

    def test_invalid_source_and_wrong_type(self):
        source=office_fixture("docx")
        for data,kind,sha in ((source,"xlsx",hashlib.sha256(source).hexdigest()),(source,"docx","0"*64),
                             (b"notzip","docx",hashlib.sha256(b"notzip").hexdigest()),
                             (b"x"*(MAX_OFFICE_BYTES+1),"docx",None)):
            with self.assertRaisesRegex(ValueError,"OFFICE_PREVIEW_INVALID"):
                preview_office(data,kind=kind,expected_sha256=sha or hashlib.sha256(data).hexdigest())

    def test_zip_path_macro_embedding_and_bounded_expansion(self):
        for name,value in (("../evil.xml","x"),("/abs.xml","x"),("WORD/document.xml","x"),
                            ("word/vbaProject.bin","x"),("word/embeddings/a.bin","x"),
                            ("word/activeX/a.xml","x"),("word/large.xml",b"x"*(MAX_EXPANDED+1))):
            with self.assertRaisesRegex(ValueError,"OFFICE_PREVIEW_INVALID"):
                parse(office_fixture("docx",{name:value}),"docx")

    def test_xml_dtd_encoding_and_text_limits(self):
        for document in (
            '<!DOCTYPE x [<!ENTITY p "attack">]><x>&p;</x>',
            '<?xml version="1.0" encoding="utf-16"?><x/>',
            f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:p><w:t>'+"a"*(MAX_STRING+1)+'</w:t></w:p></w:body></w:document>',
            '<wrong/>'):
            with self.assertRaisesRegex(ValueError,"OFFICE_PREVIEW_INVALID"):
                parse(office_fixture("docx",{"word/document.xml":document}),"docx")

    def test_worksheet_relationship_and_invalid_reference(self):
        members=fixture_members("xlsx")
        for changes in (
            {"xl/_rels/workbook.xml.rels":members["xl/_rels/workbook.xml.rels"].replace("worksheets/sheet1.xml","https://evil.example")},
            {"xl/_rels/workbook.xml.rels":members["xl/_rels/workbook.xml.rels"].replace('Target="worksheets','TargetMode="External" Target="worksheets')},
            {"xl/worksheets/sheet1.xml":members["xl/worksheets/sheet1.xml"].replace('r="A1"','r="XFE1"')},
            {"xl/worksheets/sheet1.xml":members["xl/worksheets/sheet1.xml"].replace('<v>0</v>','<v>99999</v>',1)}):
            with self.assertRaisesRegex(ValueError,"OFFICE_PREVIEW_INVALID"):
                parse(office_fixture("xlsx",changes),"xlsx")


if __name__=="__main__":unittest.main()
