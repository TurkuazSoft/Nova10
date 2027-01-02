# Dosya Yolu: REPO_ROOT/services/project_notes.py
# Amac: Projeye ait notlar, kaynak secimi, ozet kaynagi
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace
import hashlib,json,re
from services.chat_file_context import validate_selection, EXCERPT_BYTES

NOTE_LIMIT=200
PROJECT_NOTE_LIMIT=32
NOTE_BYTES=8192
_ID=re.compile(r"[A-Za-z0-9_-]{32}")
_SHA=re.compile(r"[a-f0-9]{64}")
def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))
def validate_note(title,body):
    if type(title) is not str or type(body) is not str:raise ValueError("NOTE_INVALID")
    title,body=title.strip(),body.strip()
    if (not title or len(title)>120 or any(ord(c)<32 or 127<=ord(c)<=159 for c in title)
        or not body or len(body.encode("utf-8"))>NOTE_BYTES
        or any((ord(c)<32 and c not in "\n\t") or 127<=ord(c)<=159 for c in body)):
        raise ValueError("NOTE_INVALID")
    digest=hashlib.sha256(canonical([title,body]).encode()).hexdigest()
    return title,title.casefold(),body,digest
def note_snapshot(row,expected):
    title,key,body,digest=validate_note(row["title"],row["body"])
    if (title!=row["title"] or key!=row["title_key"] or body!=row["body"] or digest!=row["sha256"] or digest!=expected):
        raise ValueError("NOTE_CHANGED")
    blob=body.encode();excerpt=blob[:EXCERPT_BYTES].decode("utf-8",errors="ignore");size=len(excerpt.encode())
    return {"id":row["id"],"project_id":row["project_id"],"title":title,"sha256":digest,
            "size":len(blob),"excerpt_bytes":size,"truncated":size<len(blob)},excerpt
def encode_note_refs(values):
    validate_selection([{"id":r["id"],"sha256":r["sha256"]} for r in values])
    for r in values:
        if (set(r)!={"id","project_id","title","sha256","size","excerpt_bytes","truncated"}
            or type(r["project_id"]) is not str or not _ID.fullmatch(r["project_id"])
            or validate_note(r["title"],"x")[0]!=r["title"]
            or type(r["size"]) is not int or not 0<r["size"]<=NOTE_BYTES
            or type(r["excerpt_bytes"]) is not int or not 0<r["excerpt_bytes"]<=min(r["size"],EXCERPT_BYTES)
            or type(r["truncated"]) is not bool or r["truncated"]!=(r["excerpt_bytes"]<r["size"])):
            raise ValueError("NOTE_REF_INVALID")
    return canonical(values)
def decode_note_refs(raw):
    if type(raw) is not str or len(raw.encode())>4096:raise ValueError("NOTE_REF_INVALID")
    values=json.loads(raw)
    if type(values) is not list or encode_note_refs(values)!=raw:raise ValueError("NOTE_REF_INVALID")
    return values
def decode_summary_origin(raw):
    if raw=="":return None
    if type(raw) is not str or len(raw)>512:raise ValueError("SUMMARY_ORIGIN_INVALID")
    o=json.loads(raw)
    if (type(o) is not dict or set(o)!={"branch_id","answer_sha256","approved_sha256","copied_count"}
        or type(o["branch_id"]) is not str or not _ID.fullmatch(o["branch_id"])
        or any(type(o[k]) is not str or not _SHA.fullmatch(o[k]) for k in ("answer_sha256","approved_sha256"))
        or type(o["copied_count"]) is not int or not 0<o["copied_count"]<=14 or o["copied_count"]%2
        or canonical(o)!=raw):raise ValueError("SUMMARY_ORIGIN_INVALID")
    return o
