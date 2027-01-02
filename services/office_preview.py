# Dosya Yolu: REPO_ROOT/services/office_preview.py
# Amac: Seçili DOCX/XLSX paketinde sınırlı, salt okunur metin önizlemesi
# Modul - Python Service | BURAK DEV STANDARD
"""No extraction to disk, external resolution, formula execution or persistence."""
import hashlib
import io
import posixpath
import re
import stat
import zipfile
from xml.etree import ElementTree as ET

MAX_OFFICE_BYTES = 4 * 1024 * 1024
MAX_XML_BYTES = 2 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_MEMBERS = 256
MAX_TEXT = 32768
MAX_LINES = 1000
MAX_STRING = 4096
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
P = "{http://schemas.openxmlformats.org/package/2006/relationships}"
REL_WORKSHEET = R[1:-1] + "/worksheet"
CELL = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}\Z", re.ASCII)


def _fail():
    raise ValueError("OFFICE_PREVIEW_INVALID")


def _xml(archive, name):
    try:
        info = archive.getinfo(name)
        if info.file_size > MAX_XML_BYTES:
            _fail()
        with archive.open(info) as stream:
            raw = stream.read(MAX_XML_BYTES + 1)
        if len(raw) != info.file_size:
            _fail()
        # Only UTF-8 XML (BOM allowed). Reject DTD/entities before parsing;
        # ElementTree never resolves relationships or executes content.
        text = raw.decode("utf-8-sig", "strict")
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
            _fail()
        decl = re.match(r"\s*<\?xml\s+[^?]*\?>", text, re.I)
        if decl:
            encoding = re.search(r"\bencoding\s*=\s*(['\"])(.*?)\1", decl.group(), re.I)
            if encoding and encoding.group(2).lower() != "utf-8":
                _fail()
        return ET.fromstring(text)
    except (KeyError, ET.ParseError, UnicodeError, OSError, RuntimeError, zipfile.BadZipFile):
        _fail()


def _package(archive):
    entries = archive.infolist()
    if not entries or len(entries) > MAX_MEMBERS:
        _fail()
    seen = set()
    expanded = 0
    for info in entries:
        # No absolute/traversal, ambiguous duplicate, encrypted/stored link,
        # executable/macro/embedded object or external-link package.
        name = info.filename
        kind = stat.S_IFMT(info.external_attr >> 16)
        parts = name.rstrip("/").split("/")
        if (not name or info.orig_filename != name or not name.isascii() or "\\" in name
                or any(not p or p in (".", "..") for p in parts)
                or ":" in name or name.casefold() in seen or len(name) > 240
                or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                or info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or any(p.casefold() in ("embeddings", "externallinks", "activex") for p in parts)
                or "vbaproject" in name.casefold()
                or name.casefold().endswith((".exe",".dll",".vbs",".js"))):
            _fail()
        seen.add(name.casefold())
        expanded += info.file_size
        if info.file_size > MAX_EXPANDED or expanded > MAX_EXPANDED:
            _fail()
    types = _xml(archive, "[Content_Types].xml")
    prefix="{http://schemas.openxmlformats.org/package/2006/content-types}"
    if types.tag!=prefix+"Types":
        _fail()
    allowed = {"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml":"docx",
               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml":"xlsx"}
    declared = []
    for item in types:
        content = item.get("ContentType","")
        if "macroenabled" in content.lower() or "vba" in content.lower():
            _fail()
        if content in allowed:
            if item.tag!=prefix+"Override":
                _fail()
            declared.append((item.get("PartName"),allowed[content]))
    if len(declared)!=1:
        _fail()
    name,kind = declared[0]
    if name != ("/word/document.xml" if kind=="docx" else "/xl/workbook.xml"):
        _fail()
    return kind


class _Text:
    def __init__(self):
        self.lines = []
        self.used = 0

    def append(self, line):
        # Refuse partial/ambiguous previews instead of silently truncating.
        if type(line) is not str or "\x00" in line or len(line) > MAX_STRING or len(self.lines) >= MAX_LINES:
            _fail()
        units = len(line.encode("utf-8"))
        self.used += units + 1
        if self.used > MAX_TEXT:
            _fail()
        self.lines.append(line)

    def result(self):
        return "\n".join(self.lines)


def _word(archive, output):
    root = _xml(archive,"word/document.xml")
    if root.tag != W+"document":
        _fail()
    body = root.find(W+"body")
    if body is None:
        _fail()
    # Main document paragraphs only, in original order; includes table cells;
    # not a pagination/layout/footnote renderer.
    for paragraph in body.iter(W+"p"):
        values=[]
        for node in paragraph.iter():
            if node.tag == W+"t":
                values.append(node.text or "")
            elif node.tag in (W+"tab", W+"br"):
                values.append("\t" if node.tag==W+"tab" else "\n")
        line="".join(values)
        if line:
            output.append(line)


def _sheet_target(target):
    # Relationship targets are resolved inside xl/ only. Never open URLs.
    if not target or not target.isascii() or "\\" in target or ":" in target or "%" in target:
        _fail()
    if target.startswith("/"):
        path=target[1:]
    else:
        if any(p in ("", ".", "..") for p in target.split("/")):
            _fail()
        path=posixpath.join("xl",target)
    if not re.fullmatch(r"xl/worksheets/[A-Za-z0-9_.-]+\.xml",path):
        _fail()
    return path


def _spreadsheet(archive, output):
    workbook = _xml(archive,"xl/workbook.xml")
    rels = _xml(archive,"xl/_rels/workbook.xml.rels")
    if workbook.tag!=S+"workbook" or rels.tag!=P+"Relationships":
        _fail()
    targets={}
    for rel in rels:
        if rel.tag!=P+"Relationship":
            _fail()
        ident=rel.get("Id")
        if not ident or ident in targets:
            _fail()
        if rel.get("TargetMode","Internal")!="Internal":
            _fail()
        targets[ident]=_sheet_target(rel.get("Target","")) if rel.get("Type")==REL_WORKSHEET else None
    shared=[]
    if "xl/sharedStrings.xml" in archive.namelist():
        strings=_xml(archive,"xl/sharedStrings.xml")
        if strings.tag!=S+"sst":
            _fail()
        for item in strings:
            if item.tag!=S+"si" or len(shared)>=4096:
                _fail()
            text="".join(n.text or "" for n in item.iter(S+"t"))
            if len(text)>MAX_STRING:
                _fail()
            shared.append(text)
    sheets=workbook.find(S+"sheets")
    if sheets is None or not 1<=len(sheets)<=16:
        _fail()
    used=set()
    formulas=0
    for sheet in sheets:
        name=sheet.get("name",""); target=targets.get(sheet.get(R+"id"))
        if sheet.tag!=S+"sheet" or not name or len(name)>31 or target is None or target in used:
            _fail()
        used.add(target)
        # Hidden sheets must not be silently included in a visible preview.
        if sheet.get("state","visible")!="visible":
            continue
        output.append("["+name+"]")
        worksheet=_xml(archive,target)
        if worksheet.tag!=S+"worksheet":
            _fail()
        data=worksheet.find(S+"sheetData")
        if data is None:
            _fail()
        seen=set()
        for row in data:
            if row.tag!=S+"row":
                _fail()
            for cell in row:
                if cell.tag!=S+"c":
                    _fail()
                ref=cell.get("r",""); kind=cell.get("t","n")
                if not CELL.fullmatch(ref) or ref in seen:
                    _fail()
                column,number=re.fullmatch(r"([A-Z]+)([0-9]+)",ref).groups()
                index=0
                for ch in column:index=index*26+ord(ch)-64
                if index>16384 or int(number)>1048576 or row.get("r")!=number:
                    _fail()
                seen.add(ref)
                if len(seen)>MAX_LINES:
                    _fail()
                # Formula code is never displayed/evaluated; cached results
                # may be stale, so expose only a fixed warning marker.
                if cell.find(S+"f") is not None:
                    formulas+=1
                    output.append(ref+": [formül; hesaplanmadı]")
                    continue
                value=cell.findtext(S+"v",default="")
                if kind=="s":
                    if not re.fullmatch(r"[0-9]{1,5}",value) or int(value)>=len(shared):
                        _fail()
                    value=shared[int(value)]
                elif kind=="inlineStr":
                    inline=cell.find(S+"is")
                    if inline is None:
                        _fail()
                    value="".join(n.text or "" for n in inline.iter(S+"t"))
                elif kind not in ("n","str","b","e","d"):
                    _fail()
                if value:
                    output.append(ref+": "+value)
    return formulas


def preview_office(source, *, kind, expected_sha256):
    if (type(source) is not bytes or not 1<=len(source)<=MAX_OFFICE_BYTES
            or not source.startswith(b"PK\x03\x04")
            or kind not in ("docx","xlsx") or type(expected_sha256) is not str
            or hashlib.sha256(source).hexdigest()!=expected_sha256):
        _fail()
    try:
        with zipfile.ZipFile(io.BytesIO(source),"r") as archive:
            if _package(archive)!=kind:
                _fail()
            output=_Text()
            if kind=="docx":
                _word(archive,output)
                formulas=0
            else:
                formulas=_spreadsheet(archive,output)
            return {"schema":"nova10.office-preview.v1","kind":kind,"source_sha256":expected_sha256,
                    "text":output.result(),"lines":len(output.lines),"formula_cells":formulas,
                    "preview_only":True,"stored":False}
    except (zipfile.BadZipFile, OSError, RuntimeError, UnicodeError, NotImplementedError):
        _fail()
