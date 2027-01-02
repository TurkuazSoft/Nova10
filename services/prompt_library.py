# Dosya Yolu: REPO_ROOT/services/prompt_library.py
# Amac: Yerel tekrar kullanilabilir sohbet taslaklari
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace
import re

PROMPT_LIMIT = 100

def validate_template(title, shortcut, body):
    if any(type(v) is not str for v in (title, shortcut, body)):
        raise ValueError("PROMPT_INVALID")
    title, shortcut, body = title.strip(), shortcut.strip().lower(), body.strip()
    if (not title or len(title)>120 or
        any(ord(c)<32 or 127<=ord(c)<=159 for c in title) or
        not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", shortcut) or
        not body or len(body.encode("utf-8"))>4096 or
        any((ord(c)<32 and c not in "\n\t") or 127<=ord(c)<=159 for c in body)):
        raise ValueError("PROMPT_INVALID")
    title.encode("utf-8")
    return title, shortcut, body
