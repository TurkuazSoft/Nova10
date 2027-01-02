# Dosya Yolu: REPO_ROOT/services/conversation_variants.py
# Amac: Sohbet etiketi ve dal kaynak bilgisi sinirlari
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace
import json

KINDS = ("fork", "edit", "regenerate", "continue")

def validate_tags(values):
    if type(values) is not list or len(values) > 8:
        raise ValueError("CHAT_TAGS_INVALID")
    out=[]; seen=set()
    for v in values:
        if type(v) is not str:
            raise ValueError("CHAT_TAGS_INVALID")
        v=v.strip()
        if (not v or "," in v or len(v)>32 or any(ord(c)<32 or 127<=ord(c)<=159 for c in v)
                or len(v.encode("utf-8"))>128 or v.casefold() in seen):
            raise ValueError("CHAT_TAGS_INVALID")
        out.append(v); seen.add(v.casefold())
    return out

def encode_tags(values):
    return json.dumps(validate_tags(values),ensure_ascii=False,separators=(",",":"))

def decode_tags(raw):
    values=json.loads(raw)
    if encode_tags(values)!=raw: raise ValueError("CHAT_TAGS_INVALID")
    return values
